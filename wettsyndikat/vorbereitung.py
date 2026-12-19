"""Spieltage und Analysen vorbereiten. Nur lokale Entwürfe, keine Freigabe."""
from __future__ import annotations

import asyncio
import logging
import time

from . import ampel, zeit
from .config import MODELLE
from .notaus import NotAusAktiv

log = logging.getLogger(__name__)


class Vorbereitung:
    def __init__(self, app):
        self.app = app
        self.db = app.db
        self.cfg = app.cfg
        self._tag = None
        self._laden_ab = 0.0
        self._login_ab = 0.0
        self._wiederholen = {}
        self._quoten_ab = {}
        self._quoten_aufgaben = {}
        self._dienst = None
        self.letzte_meldung = None

    @property
    def aktiv(self) -> bool:
        return (bool(self.cfg.e("vorbereitung.aktiv")) and bool(self.db.zustand("erststart_bestaetigt"))
                and not self.app.autopilot.aktiv and not self.app.notaus.aktiv)

    def starten(self) -> None:
        if self._dienst is None or self._dienst.done():
            self._dienst = self.app.notaus.starte(self._verbindungen(), name="verbindungen")

    def anmeldung_erlaubt(self) -> bool:
        return (self.aktiv and self.cfg.e("vorbereitung.tipico_anmeldung") is True
                and self.cfg.e("tipico_ausfuehrung", True) is not False
                and self.cfg.e("chrome.cdp_url") == "http://127.0.0.1:9222"
                and not self.app._laufende_wetten)

    async def _verbindungen(self) -> None:
        """Langsame Browser- und Loginprüfungen dürfen die Anpfiffzeiten nicht blockieren."""
        while True:
            try:
                if self.aktiv:
                    await self.spieltag_laden()
                    verbunden = self.app.chrome.verbunden
                    if not verbunden:
                        self.app.kontostand = None
                        self.app.login_status["Tipico"] = {"ok": None, "grund": "Chrome wird verbunden"}
                        if await self.app.chrome.wiederverbinden():
                            self._login_ab = 0
                    if any(self.cfg.e(f"adapter.{m}") == "lokal" for m in MODELLE):
                        if not await self.app.bruecke.laeuft():
                            await self.app._bruecke_starten()
                    if (self.app.chrome.verbunden and time.monotonic() >= self._login_ab
                            and not self.app._laufende_wetten and not self.app._status_lock.locked()):
                        self._login_ab = time.monotonic() + 15 * 60
                        await self.app.login_pruefen()
            except (asyncio.CancelledError, NotAusAktiv):
                raise
            except Exception:
                log.exception("Verbindungen werden beim nächsten Durchlauf erneut geprüft")
            await asyncio.sleep(30)

    async def spieltag_laden(self) -> None:
        heute = zeit.heute_lokal()
        if self._tag == heute or time.monotonic() < self._laden_ab:
            return
        try:
            spiele = await self.app.analyse.spieltag_laden(heute, anzeigen=False)
        except (asyncio.CancelledError, NotAusAktiv):
            raise
        except Exception as ex:
            self._laden_ab = time.monotonic() + 300
            self.letzte_meldung = f"Spielplan nicht erreichbar ({type(ex).__name__}). Neuer Versuch in 5 Minuten."
            self.db.protokoll("vorbereitung", self.letzte_meldung, stufe="warnung")
            return
        self._tag = heute
        self._wiederholen.clear()
        self._quoten_ab.clear()
        if (self.db.zustand("spieltag") or "") < heute.isoformat():
            self.db.setze_zustand("spieltag", heute.isoformat())
        self.letzte_meldung = f"{len(spiele)} Spiele am {heute:%d.%m.} geladen"

    def takt(self, s: dict) -> None:
        sid = s["id"]
        if zeit.minuten_bis(s["anpfiff"]) <= self.cfg.f("wettfenster.min_minuten_vor_anpfiff"):
            wid = self.db.zustand(f"vorgelegt:{sid}")
            if isinstance(wid, int):
                self.db.ausfuehren("UPDATE wetten SET status='verworfen', grund='Entwurf abgelaufen' "
                                   "WHERE id=? AND spiel_id=? AND status='entwurf'", (wid, sid))
                self.db.setze_zustand(f"vorgelegt:{sid}", "abgelaufen")
            return
        if (not self.aktiv or not s["ausgewaehlt"] or s["datum"] != zeit.heute_lokal().isoformat()
                or s["ergebnis"] or self.app.analyse.laeuft(sid)):
            return
        status = s["analyse_status"]
        if status == "fertig":
            self._entwurf(s)
            return
        if status == "abgebrochen" and "NOT-AUS" in (s.get("hinweis") or ""):
            return
        if status not in ("neu", "abgebrochen", "warte_quote", "fehler") or self.app.analyse.limit_modelle:
            return
        if not self.app.chrome.verbunden:
            return
        if status in ("fehler", "warte_quote"):
            # Keine Dauerschleife bei ausbleibender Quote, Anmeldung oder Modellfehler.
            n, ab = self._wiederholen.setdefault(sid, (0, time.monotonic() + 90))
            if n >= 3 or time.monotonic() < ab:
                return
            self._wiederholen[sid] = (n + 1, time.monotonic() + 180 * (n + 1))
        if self.app.analyse.starte([sid]):
            self.db.protokoll("vorbereitung", f"Analyse gestartet ({status})", spiel_id=sid)

    def _entwurf(self, s: dict) -> None:
        """Nur frische grüne Ergebnisse einmalig lokal vorlegen. Entfernen bleibt wirksam."""
        sid = s["id"]
        if (not s["aufstellungen_offiziell"] or not s["aufstellungen_zeit"] or self.db.zustand(f"vorgelegt:{sid}")
                or self.db.wert("SELECT 1 FROM wetten WHERE spiel_id=?", (sid,))):
            return
        # Bei einer Ersatzquote aus dem Datenpaket keine alte Empfehlung vorlegen.
        for art in ("tipico", "referenz"):
            q = self.db.letzte_quoten(sid, art)
            if not q or zeit.parse(q["zeit"]) < zeit.parse(s["aufstellungen_zeit"]):
                laufend = self._quoten_aufgaben.get(sid)
                if (self.app.chrome.verbunden and time.monotonic() >= self._quoten_ab.get(sid, 0)
                        and (not laufend or laufend.done())):
                    self._quoten_ab[sid] = time.monotonic() + 180
                    self._quoten_aufgaben[sid] = self.app.notaus.starte(
                        self.app.quoten_neu_lesen(sid), name=f"quoten:{sid}")
                return
        bew = ampel.bewerte(self.db, self.cfg, sid, speichern=False)
        if bew["ampel"] != "gruen" or not bew.get("empfehlung"):
            return
        with self.db.transaktion():
            w = self.app.wettzettel_hinzufuegen(sid, bew["empfehlung"])
            self.db.setze_zustand(f"vorgelegt:{sid}", w["id"])
            self.db.protokoll("vorbereitung", "Lokaler Entwurf zur manuellen Prüfung", spiel_id=sid, wette_id=w["id"])
        if self.anmeldung_erlaubt():
            self._login_ab = 0  # vor der manuellen Entscheidung zeitnah erneut prüfen
