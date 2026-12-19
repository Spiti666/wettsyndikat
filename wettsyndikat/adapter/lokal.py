"""Analysten über die lokale KI-Brücke (Taktwerk-Muster): Claude und Gemini über ihre lokalen
Account-Logins – kein Browser, kein API-Key, keine Werkzeuge.

Jeder Aufruf ist sitzungslos (ephemeral). Damit das Modell trotzdem „im selben Chat“ arbeitet (Abschnitt 4.1),
schickt der Adapter den bisherigen Verlauf dieses Spiels (eigene frühere Aufträge und Antworten) mit.
Die Brücke liefert schema-geprüftes JSON; der Adapter setzt daraus wieder Begründung + Datenblock zusammen,
damit die fachliche Prüfung in ``datenblock.py`` (Summe, ±4 Pp, ±8 Pp, einmal nachfragen) unverändert gilt.
"""
from __future__ import annotations

import json
import time

from ..config import Konfig
from ..db import DB
from ..ki import KIFehler, bruecke
from ..notaus import NotAus
from .base import AdapterFehler, Analyst

# Live-Denktext je (Spiel, Modell) – die Oberfläche liest ihn über /api/denken
DENKEN: dict[tuple[str, str], dict] = {}

FORMAT_HINWEIS = ("Technischer Hinweis: Deine Antwort ist ein JSON-Objekt mit den Feldern „begruendung“ (die kurze "
                  "Begründung) und „datenblock“ (genau der oben beschriebene Datenblock mit denselben Feldern).")


class LokalAdapter(Analyst):
    art = "lokal"

    def __init__(self, modell: str, cfg: Konfig, db: DB, notaus: NotAus):
        super().__init__(modell)
        self.cfg = cfg
        self.db = db
        self.notaus = notaus
        self.bruecke = bruecke(cfg)

    async def oeffnen(self, spiel_id: str, chat_url: str | None = None) -> None:
        self.notaus.pruefen()
        self.spiel_id = spiel_id
        mdl, effort = self.bruecke.modell(self.modell)
        self.chat_url = chat_url or f"lokal://{self.modell}/{spiel_id}"
        self.modellname_ui = f"{mdl} · {effort}"

    def _verlauf(self) -> str:
        """Eigene frühere Aufträge und Antworten dieses Spiels (inkl. Nachfrage der laufenden Runde)."""
        teile = []
        nachfrage = self.cfg.prompt("datenblock_nachfrage").strip()
        for r in self.db.runden_von(self.spiel_id):
            if r["modell"] != self.modell or not r["prompt"] or not r["antwort"]:
                continue
            teile.append(f"--- Auftrag (Runde {r['runde']}) ---\n{r['prompt']}\n--- Deine Antwort ---\n{r['antwort']}")
            if r["nachgefragt"] and r["nachfrage_antwort"]:
                teile.append(f"--- Auftrag ---\n{nachfrage}\n--- Deine Antwort ---\n{r['nachfrage_antwort']}")
        if not teile:
            return ""
        return ("BISHERIGER VERLAUF DIESES SPIELS (deine eigenen früheren Runden):\n\n" + "\n\n".join(teile)
                + "\n\n=== NEUER AUFTRAG ===\n")

    def _denken(self, text: str, art: str = "denken") -> None:
        alt = DENKEN.get((self.spiel_id, self.modell)) or {}
        DENKEN[(self.spiel_id, self.modell)] = {**alt, "text": text[-6000:], "art": art, "zeit": time.time(),
                                                "fertig": False}

    def _fertig(self, info: dict) -> None:
        """Dauer und Denk-Tokens (Gemini meldet sie am Ende, den Denktext selbst gibt die CLI nicht heraus)."""
        eintrag = DENKEN.setdefault((self.spiel_id, self.modell), {"text": "", "zeit": time.time()})
        usage = info.get("usage") or {}
        eintrag["dauer_s"] = round((info.get("ms") or 0) / 1000) or None
        eintrag["denk_tokens"] = usage.get("thinking_tokens")

    async def senden(self, text: str, timeout_s: float, *, datenblock_erwartet: bool = True) -> str:
        self.notaus.pruefen()
        task = "analyse" if datenblock_erwartet else "kritik"
        prompt = self._verlauf() + text + (f"\n\n{FORMAT_HINWEIS}" if task == "analyse" else "")
        system = self.cfg.prompt("system").strip()
        DENKEN[(self.spiel_id, self.modell)] = {"text": "", "art": None, "zeit": time.time(), "start": time.time(),
                                                "fertig": False}
        self.db.protokoll(f"ki:{self.modell}", f"Auftrag an {self.modellname_ui} ({task}, {len(prompt)} Zeichen)",
                          spiel_id=self.spiel_id)
        t0 = time.monotonic()
        try:
            data = await self.bruecke.auftrag(self.modell, task, system, prompt, timeout_s=timeout_s,
                                              on_think=self._denken, on_fertig=self._fertig)
        except KIFehler as ex:
            grund = str(ex)
            art = "timeout" if "rechtzeitig" in grund else (
                "limit" if any(w in grund.lower() for w in ("limit", "quota", "rate")) else (
                    "login" if any(w in grund.lower() for w in ("login", "auth", "sign in", "credential")) else "fehler"))
            self.db.protokoll(f"ki:{self.modell}", f"Fehler: {grund}", stufe="fehler", spiel_id=self.spiel_id)
            raise AdapterFehler(art, f"{self.modell}: {grund}")
        finally:
            eintrag = DENKEN.get((self.spiel_id, self.modell))
            if eintrag:
                eintrag["fertig"] = True
        self.db.protokoll(f"ki:{self.modell}", f"Antwort erhalten ({int(time.monotonic() - t0)} s)", spiel_id=self.spiel_id)
        if task == "kritik":
            return str(data.get("kritik", "")).strip()
        return (f"{str(data.get('begruendung', '')).strip()}\n\nDATENBLOCK START\n"
                f"{json.dumps(data.get('datenblock', {}), ensure_ascii=False)}\nDATENBLOCK ENDE")
