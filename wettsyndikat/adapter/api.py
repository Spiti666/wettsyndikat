"""Anbindung über die offiziellen Schnittstellen (Abschnitt 4.4).

Schlüssel werden NICHT von der App gespeichert, sondern aus Umgebungs-
variablen gelesen: ANTHROPIC_API_KEY, OPENAI_API_KEY, GEMINI_API_KEY.
Der Gesprächsverlauf wird aus der Datenbank (bisherige Runden dieses Spiels)
wieder aufgebaut, damit jedes Modell seinen eigenen Verlauf kennt.

Benötigte Pakete (optional): ``pip install -r requirements-api.txt``
"""
from __future__ import annotations

import asyncio
import logging
import os

from ..config import Konfig
from ..db import DB
from ..notaus import NotAus
from .base import AdapterFehler, Analyst

log = logging.getLogger(__name__)

SCHLUESSEL = {"Claude": "ANTHROPIC_API_KEY", "GPT": "OPENAI_API_KEY", "Gemini": "GEMINI_API_KEY"}


class ApiAdapter(Analyst):
    art = "api"

    def __init__(self, modell: str, cfg: Konfig, db: DB, notaus: NotAus):
        super().__init__(modell)
        self.cfg = cfg
        self.db = db
        self.notaus = notaus
        self.api_modell = str(cfg.e(f"api_modelle.{modell}"))
        self.websuche = bool(cfg.e("api_modelle.websuche", True))

    def _verlauf(self) -> list[tuple[str, str]]:
        """Bisherige (Prompt, Antwort)-Paare dieses Spiels und Modells,
        inklusive einer eventuellen Nachfrage nach dem Datenblock."""
        paare = []
        nachfrage = self.cfg.prompt("datenblock_nachfrage").strip()
        for r in self.db.runden_von(self.spiel_id):
            if r["modell"] == self.modell and r["prompt"] and r["antwort"] and r["status"] != "laeuft":
                paare.append((r["prompt"], r["antwort"]))
                if r["nachgefragt"] and r["nachfrage_antwort"]:
                    paare.append((nachfrage, r["nachfrage_antwort"]))
        return paare

    async def oeffnen(self, spiel_id: str, chat_url: str | None = None) -> None:
        self.spiel_id = spiel_id
        var = SCHLUESSEL[self.modell]
        if not os.environ.get(var) and not (self.modell == "Gemini" and os.environ.get("GOOGLE_API_KEY")):
            raise AdapterFehler("login", f"Umgebungsvariable {var} fehlt – siehe Anleitung „API statt Browser“")
        self.chat_url = chat_url or f"api://{self.modell}/{spiel_id}"
        self.modellname_ui = self.api_modell

    async def senden(self, text: str, timeout_s: float) -> str:
        self.notaus.pruefen()
        try:
            antwort = await asyncio.wait_for(self._anfrage(self._verlauf(), text), timeout=timeout_s)
        except asyncio.TimeoutError:
            raise AdapterFehler("timeout", f"Zeitlimit von {int(timeout_s)} s überschritten")
        except AdapterFehler:
            raise
        except ImportError as ex:
            raise AdapterFehler("fehler", f"Paket fehlt ({ex.name}) – bitte requirements-api.txt installieren")
        except Exception as ex:  # noqa: BLE001
            text_fehler = str(ex)
            art = "limit" if ("429" in text_fehler or "rate" in text_fehler.lower() or "quota" in text_fehler.lower()) else "fehler"
            raise AdapterFehler(art, f"API-Fehler: {type(ex).__name__}: {text_fehler[:200]}")
        self.db.protokoll(f"chat:{self.modell}", f"API-Antwort erhalten ({len(antwort)} Zeichen)", spiel_id=self.spiel_id)
        return antwort

    async def _anfrage(self, verlauf: list[tuple[str, str]], text: str) -> str:  # pragma: no cover
        raise NotImplementedError


class ClaudeApi(ApiAdapter):
    async def _anfrage(self, verlauf, text):
        import anthropic

        client = anthropic.AsyncAnthropic()
        messages: list = []
        for p, a in verlauf:
            messages += [{"role": "user", "content": p}, {"role": "assistant", "content": a}]
        messages.append({"role": "user", "content": text})
        tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": 5}] if self.websuche else []
        while True:
            kwargs = dict(
                model=self.api_modell,
                max_tokens=64000,
                thinking={"type": "adaptive"},
                output_config={"effort": "high"},
                messages=messages,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            if tools:
                kwargs["tools"] = tools
            async with client.beta.messages.stream(**kwargs) as stream:
                resp = await stream.get_final_message()
            if resp.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": resp.content})
                continue
            break
        if resp.stop_reason == "refusal":
            raise AdapterFehler("fehler", "Claude hat die Anfrage abgelehnt")
        return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()


class GptApi(ApiAdapter):
    async def _anfrage(self, verlauf, text):
        from openai import AsyncOpenAI

        client = AsyncOpenAI()
        eingabe: list = []
        for p, a in verlauf:
            eingabe += [{"role": "user", "content": p}, {"role": "assistant", "content": a}]
        eingabe.append({"role": "user", "content": text})
        kwargs = {"model": self.api_modell, "input": eingabe}
        if self.websuche:
            kwargs["tools"] = [{"type": "web_search"}]
        resp = await client.responses.create(**kwargs)
        return (resp.output_text or "").strip()


class GeminiApi(ApiAdapter):
    async def _anfrage(self, verlauf, text):
        from google import genai
        from google.genai import types

        client = genai.Client()
        inhalte = []
        for p, a in verlauf:
            inhalte.append(types.Content(role="user", parts=[types.Part(text=p)]))
            inhalte.append(types.Content(role="model", parts=[types.Part(text=a)]))
        inhalte.append(types.Content(role="user", parts=[types.Part(text=text)]))
        konfig = None
        if self.websuche:
            konfig = types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())])
        resp = await client.aio.models.generate_content(model=self.api_modell, contents=inhalte, config=konfig)
        return (resp.text or "").strip()


def api_adapter(modell: str, cfg: Konfig, db: DB, notaus: NotAus) -> ApiAdapter:
    klasse = {"Claude": ClaudeApi, "GPT": GptApi, "Gemini": GeminiApi}[modell]
    return klasse(modell, cfg, db, notaus)
