"""KI-Anbindung über die lokale Node-Brücke (Taktwerk-Muster).

Claude (Claude Agent SDK, Claude-Code-Login) und Gemini (Antigravity-CLI,
Google-Login) laufen als reine Analysten ohne Werkzeuge und ohne API-Key. Python spricht per WebSocket mit der
Brücke (nur 127.0.0.1), bekommt den Denktext live und am Ende schema-geprüftes JSON.

Zeitlimits sind gestaffelt: Die Brücke bricht nach ``timeout_ms`` ab und meldet einen klaren Fehler, Python
wartet etwas länger. Wird die Python-Aufgabe abgebrochen (NOT-AUS), schließt sich die Verbindung und die Brücke
beendet den Kindprozess des Analysten sofort.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import uuid
from typing import Callable

from websockets.asyncio.client import connect

from .config import DATEN_DIR, PROJEKT, Konfig

log = logging.getLogger(__name__)

BRIDGE_DIR = PROJEKT / "bridge"
ANBIETER = {"Claude": "claude", "Gemini": "gemini"}
LOGIN_NAME = {"claude": "Claude-Code-Login", "gemini": "Google-Login (Antigravity-CLI)"}
PROTOKOLL_VERSION = 2
_API_KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN",
             "OPENAI_API_KEY", "CODEX_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS")


class KIFehler(Exception):
    pass


class Bruecke:
    def __init__(self, cfg: Konfig):
        self.cfg = cfg
        self._proc: subprocess.Popen | None = None
        self._lock = asyncio.Lock()
        self.letzter_fehler: str | None = None

    @property
    def port(self) -> int:
        return int(self.cfg.e("ki.bruecke_port", 8767))

    @property
    def url(self) -> str:
        return f"ws://127.0.0.1:{self.port}"

    async def laeuft(self) -> bool:
        try:
            async with connect(self.url, open_timeout=1.5, close_timeout=0.5):
                return True
        except Exception:  # noqa: BLE001
            return False

    async def starten(self) -> None:
        async with self._lock:
            if self._proc is not None and self._proc.poll() is None and await self.laeuft():
                return
            if await self.laeuft():
                try:
                    async with connect(self.url, open_timeout=2, close_timeout=0.5) as ws:
                        await ws.send(json.dumps({"op": "version"}))
                        version = json.loads(await asyncio.wait_for(ws.recv(), timeout=2)).get("version")
                except Exception:  # noqa: BLE001
                    version = None
                if version != PROTOKOLL_VERSION:
                    raise KIFehler("Auf dem KI-Port läuft eine alte oder fremde Brücke – beenden und App neu starten")
                return
            node = shutil.which("node")
            if not node:
                raise KIFehler("Node.js nicht gefunden – bitte Node.js installieren (siehe Anleitung)")
            if not (BRIDGE_DIR / "node_modules").exists():
                raise KIFehler("KI-Brücke nicht installiert – installieren.bat erneut ausführen")
            env = {k: v for k, v in os.environ.items() if k.upper() not in _API_KEYS}
            env["WETTSYNDIKAT_BRIDGE_PORT"] = str(self.port)
            DATEN_DIR.mkdir(parents=True, exist_ok=True)
            logdatei = open(DATEN_DIR / "bruecke.log", "a", encoding="utf-8")
            extra: dict = {}
            if os.name == "nt":
                # Eigene, verdeckte Konsole für die lokale KI-Brücke und ihre Kindprozesse.
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = 0                      # SW_HIDE
                extra = {"creationflags": subprocess.CREATE_NEW_CONSOLE, "startupinfo": si}
            self._proc = subprocess.Popen([node, "server.mjs"], cwd=BRIDGE_DIR, env=env, stdout=logdatei,
                                          stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **extra)
            for _ in range(80):
                if await self.laeuft():
                    self.letzter_fehler = None
                    log.info("KI-Brücke läuft auf %s", self.url)
                    return
                if self._proc.poll() is not None:
                    break
                await asyncio.sleep(0.25)
            self.letzter_fehler = "KI-Brücke startet nicht – siehe daten/bruecke.log"
            raise KIFehler(self.letzter_fehler)

    def stoppen(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()

    async def beenden(self) -> None:
        """NOT-AUS: Brücke beenden – auch wenn sie nicht von dieser App gestartet wurde."""
        try:
            async with connect(self.url, open_timeout=2, close_timeout=0.5) as ws:
                await ws.send(json.dumps({"id": uuid.uuid4().hex, "op": "beenden"}))
                await asyncio.wait_for(ws.recv(), timeout=3)
        except Exception:  # noqa: BLE001
            pass
        self.stoppen()

    async def status(self) -> dict:
        """Brücke + Login je Anbieter (keine Fenster, keine Tabs)."""
        try:
            await self.starten()
        except KIFehler as ex:
            return {"laeuft": False, "fehler": str(ex), "anbieter": {}}
        rid = uuid.uuid4().hex
        try:
            async with connect(self.url, open_timeout=3, close_timeout=0.5) as ws:
                await ws.send(json.dumps({"id": rid, "op": "status"}))
                antwort = json.loads(await asyncio.wait_for(ws.recv(), timeout=40))
        except Exception as ex:  # noqa: BLE001
            return {"laeuft": True, "fehler": f"Status nicht abrufbar: {ex}", "anbieter": {}}
        return {"laeuft": True, "fehler": None, "anbieter": antwort.get("status") or {}}

    def modell(self, modell: str) -> tuple[str, str]:
        """Modell-ID und Reasoning-Stufe aus den Einstellungen."""
        return str(self.cfg.e(f"ki.{modell}.modell")), str(self.cfg.e(f"ki.{modell}.effort", "medium"))

    async def auftrag(self, modell: str, task: str, system: str, prompt: str, *, timeout_s: float,
                      on_think: Callable[..., None] | None = None,
                      on_fertig: Callable[[dict], None] | None = None) -> dict:
        """Ein Auftrag an Claude oder Gemini. Liefert das schema-geprüfte JSON (dict).

        ``on_think(text, art)``: laufender Text – art „denken“ (Claude: Denk-Kurzfassung) oder „antwort“
        (Gemini gibt keinen Denktext heraus, nur die entstehende Antwort). ``on_fertig``: Dauer und Verbrauch."""
        if modell not in ANBIETER:
            raise KIFehler(f"Unbekannter Analyst: {modell}")
        await self.starten()
        mdl, effort = self.modell(modell)
        rid = uuid.uuid4().hex
        msg = {"id": rid, "provider": ANBIETER[modell], "task": task, "system": system, "prompt": prompt,
               "model": mdl, "effort": effort, "timeout_ms": int(timeout_s * 1000)}
        try:
            async with connect(self.url, open_timeout=5, max_size=20 * 2**20, close_timeout=1) as ws:
                await ws.send(json.dumps(msg))
                frist = asyncio.get_running_loop().time() + timeout_s + 40   # Python wartet länger als die Brücke
                while True:
                    rest = frist - asyncio.get_running_loop().time()
                    if rest <= 0:
                        raise asyncio.TimeoutError
                    teil = json.loads(await asyncio.wait_for(ws.recv(), timeout=rest))
                    if "thinking" in teil and "ok" not in teil:
                        if on_think:
                            on_think(teil["thinking"], "denken")
                        continue
                    if "antwort" in teil and "ok" not in teil:
                        if on_think:
                            on_think(teil["antwort"], "antwort")
                        continue
                    break
        except asyncio.TimeoutError as ex:
            raise KIFehler(f"{modell} antwortet nicht rechtzeitig") from ex
        except asyncio.CancelledError:
            raise
        except KIFehler:
            raise
        except Exception as ex:  # noqa: BLE001
            raise KIFehler(f"KI-Brücke nicht erreichbar: {ex}") from ex
        if not teil.get("ok"):
            raise KIFehler(teil.get("error") or "unbekannter Fehler")
        if on_fertig:
            try:
                on_fertig({"ms": teil.get("ms"), "usage": teil.get("usage") or {}})
            except Exception:  # noqa: BLE001 – nur Anzeige
                pass
        return teil["data"]


_BRUECKEN: dict[int, Bruecke] = {}


def bruecke(cfg: Konfig) -> Bruecke:
    """Eine Brücke je Konfiguration (in der App genau eine)."""
    if id(cfg) not in _BRUECKEN:
        _BRUECKEN[id(cfg)] = Bruecke(cfg)
    return _BRUECKEN[id(cfg)]
