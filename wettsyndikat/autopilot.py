"""Autopilot: läuft ohne Klick, auch wenn niemand am PC sitzt.

Pro Takt (alle 30 s aus dem Zeitplan):
 1. Spieltag von heute einmal am Tag selbst laden (bei Fehler später erneut versuchen).
 2. ``analyse_minuten_vor_anpfiff`` vor Anpfiff (Standard 150) die Analyse starten: Runden 1–3 in Ruhe,
    Runde 4 sobald die offiziellen Aufstellungen da sind (normaler Ablauf, kein Kaltstart mit 6 % Mindest-Edge).
    Fehlt die Referenzquote („warte_quote“), erst nach ``QUOTE_PAUSE_S`` (15 Min.) erneut versuchen.
 3. Ist die Analyse fertig: ``einsatz`` (Standard 1 €) auf den Tipp setzen –
      modus "alle":  auf jedes analysierte Spiel, Tipp mit dem größten Edge (bei Grün die Empfehlung),
      modus "gruen": nur bei grüner Ampel.
    Mindestquote = aktuelle Tipico-Quote abzüglich ``mindestquote_toleranz``.

Ist ``tipico_ausfuehrung`` aus, wird nichts an Tipico gegeben: Der Prognose-Tipp (wahrscheinlichster Ausgang;
im Modus „gruen“ die Empfehlung) landet als Papier-Tipp (Status „papier“) mit der aktuellen Tipico-Quote in der
Datenbank und zählt in der Auswertung.

Gesetzt wird über denselben Weg wie von Hand (Bestätigung + Tipico-Ausführung): alle harten Sperren aus
Abschnitt 7.1 gelten unverändert (Maximaleinsatz, Tageseinsatz, Verlustlimits, eine Wette pro Spiel,
Anpfiff > 5 Min., Abbruch bei Login-Seite/Captcha/Abweichung). Der Probelauf-Schalter gilt ebenfalls:
Ist er an, füllt der Autopilot den Wettschein nur aus. Ohne Konsens (Modell fehlt, Analyse unvollständig)
wird nicht gesetzt.
"""
from __future__ import annotations

import logging
import math
import time

from . import ampel, zeit
from .db import jetzt_utc
from .notaus import NotAusAktiv

log = logging.getLogger(__name__)

# Fehlt die Referenzquote, startet der Autopilot die Analyse höchstens so oft neu (jeder Versuch öffnet Tipico)
QUOTE_PAUSE_S = 15 * 60


class Autopilot:
    def __init__(self, app):
        self.app = app
        self.cfg = app.cfg
        self.db = app.db
        self._naechster_ladeversuch = 0.0
        self._quote_warten: dict[str, float] = {}
        self.letzte_meldung: str | None = None

    @property
    def aktiv(self) -> bool:
        return bool(self.cfg.e("autopilot.aktiv", False))

    def _log(self, text: str, stufe: str = "info", spiel_id: str | None = None) -> None:
        self.letzte_meldung = text
        self.db.protokoll("autopilot", text, stufe=stufe, spiel_id=spiel_id)

    def _erledigt(self, sid: str) -> bool:
        return sid in (self.db.zustand("autopilot_erledigt", []) or [])

    def _merke(self, sid: str) -> None:
        liste = self.db.zustand("autopilot_erledigt", []) or []
        if sid not in liste:
            liste = (liste + [sid])[-500:]
            self.db.setze_zustand("autopilot_erledigt", liste)

    async def takt(self) -> None:
        if not self.aktiv or self.app.notaus.aktiv:
            return
        await self._spieltag_sicherstellen()
        heute = zeit.heute_lokal().isoformat()
        for s in self.db.spiele_am(heute):
            try:
                self._analyse_starten(s)
                await self._setzen(self.db.spiel(s["id"]))
            except NotAusAktiv:
                return
            except Exception as ex:  # noqa: BLE001 – ein Spiel darf den Autopilot nicht stoppen
                log.exception("Autopilot-Fehler bei %s", s["id"])
                self._log(f"Fehler bei {s['heim']} – {s['auswaerts']}: {type(ex).__name__}: {ex}", "fehler", s["id"])

    async def _spieltag_sicherstellen(self) -> None:
        heute = zeit.heute_lokal()
        if self.db.zustand("autopilot_spieltag") == heute.isoformat():
            return
        if time.monotonic() < self._naechster_ladeversuch:
            return
        try:
            spiele = await self.app.analyse.spieltag_laden(heute)
        except NotAusAktiv:
            raise
        except Exception as ex:  # noqa: BLE001
            self._naechster_ladeversuch = time.monotonic() + 15 * 60
            self._log(f"Spieltag konnte nicht geladen werden ({ex}) – neuer Versuch in 15 Minuten", "warnung")
            return
        self.db.setze_zustand("autopilot_spieltag", heute.isoformat())
        offen = [s for s in spiele if zeit.minuten_bis(s["anpfiff"]) > 0]
        self._log(f"Spieltag {heute:%d.%m.%Y} geladen: {len(spiele)} Spiele, davon {len(offen)} noch vor Anpfiff")

    def _analyse_starten(self, s: dict) -> None:
        bis = zeit.minuten_bis(s["anpfiff"])
        start = float(self.cfg.e("autopilot.analyse_minuten_vor_anpfiff", 150))
        min_vor = self.cfg.f("wettfenster.min_minuten_vor_anpfiff")
        if not s["ausgewaehlt"] or not (min_vor + 5 < bis <= start):
            return
        if s["analyse_status"] not in ("neu", "abgebrochen", "warte_quote"):
            return
        if self.app.analyse.laeuft(s["id"]):
            return
        neuer_versuch = s["analyse_status"] == "warte_quote"
        if neuer_versuch:
            # Ohne Referenzquote nicht bei jedem Takt neu starten: erst nach einer Pause wieder versuchen
            ab = self._quote_warten.get(s["id"])
            if ab is None:
                self._quote_warten[s["id"]] = time.monotonic() + QUOTE_PAUSE_S
                self._log(f"Referenzquote fehlt: {s['heim']} – {s['auswaerts']} – neuer Versuch in "
                          f"{QUOTE_PAUSE_S // 60} Minuten", "warnung", s["id"])
                return
            if time.monotonic() < ab:
                return
            self._quote_warten[s["id"]] = time.monotonic() + QUOTE_PAUSE_S
        if self.app.analyse.starte([s["id"]]):
            self._log(f"Analyse {'erneut ' if neuer_versuch else ''}gestartet: {s['heim']} – {s['auswaerts']} "
                      f"({bis:.0f} Min. vor Anpfiff)", spiel_id=s["id"])

    async def _setzen(self, s: dict) -> None:
        sid = s["id"]
        if s["analyse_status"] != "fertig" or self._erledigt(sid):
            return
        # schon erledigt: eigene (automatische) Wette oder eine echte Wette von Hand – manuelle Probeläufe zählen nicht
        if self.db.eine("SELECT id FROM wetten WHERE spiel_id=? AND status != 'entwurf' "
                        "AND (automatisch=1 OR (probelauf=0 AND status != 'nicht_platziert'))", (sid,)):
            self._merke(sid)
            return
        paarung = f"{s['heim']} – {s['auswaerts']}"
        bew = ampel.bewerte(self.db, self.cfg, sid)
        modus = str(self.cfg.e("autopilot.modus", "alle"))
        if modus == "gruen" and bew.get("ampel") != "gruen":
            self._merke(sid)
            self._log(f"Keine Wette auf {paarung}: Ampel {bew.get('ampel')} ({bew.get('grund')})", spiel_id=sid)
            return
        papier = self.cfg.e("tipico_ausfuehrung", True) is False
        tipp = bew.get("empfehlung") or bew.get("bester_tipp")
        if papier and modus != "gruen":
            # Nur Papier: der Prognose-Tipp (wahrscheinlichster Ausgang) – so misst die Auswertung, wie die
            # vorhergesagten Tipps ausgehen, statt Außenseiter mit dem größten (oft unplausiblen) Edge
            tipp = (bew.get("prognose") or {}).get("tipp") or tipp
        quoten = (bew.get("tipico") or {}).get("quoten") or {}
        if not tipp or not quoten.get(tipp):
            self._merke(sid)
            self._log(f"Keine Wette auf {paarung}: kein Konsens oder keine Tipico-Quote ({bew.get('grund')})",
                      "warnung", sid)
            return
        q = float(quoten[tipp])
        toleranz = float(self.cfg.e("autopilot.mindestquote_toleranz", 0.02))
        mindestquote = max(1.01, math.floor(q * (1 - toleranz) * 100) / 100)
        ampel_mq = (bew.get("mindestquoten") or {}).get(tipp)
        if modus == "gruen" and ampel_mq:
            mindestquote = max(mindestquote, float(ampel_mq))   # Toleranz höchstens bis zur Ampel-Mindestquote
        einsatz = float(self.cfg.e("autopilot.einsatz", 1.0))
        probelauf = bool(self.cfg.e("probelauf"))
        uebersteuert = 1 if bew.get("ampel") != "gruen" else 0
        edge = bew.get("edge", {}).get(tipp) if bew.get("edge") else None
        if papier:
            # Nur Papier: Tipp mit der aktuellen Tipico-Quote festhalten, Tipico wird nicht geöffnet
            self.db.ausfuehren(
                "INSERT INTO wetten(spiel_id, tipp, einsatz, mindestquote, mindestquote_empfohlen, zeitpunkt, uebersteuert,"
                " status, grund, probelauf, automatisch, quote_gelesen, erstellt) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (sid, tipp, einsatz, mindestquote, (bew.get("mindestquoten") or {}).get(tipp), "sofort", uebersteuert,
                 "papier", "Papier-Tipp – Tipico-Ausführung ausgeschaltet", 1, 1, q, jetzt_utc()),
            )
            self._merke(sid)
            self._log(f"Papier-Tipp {tipp} auf {paarung} (Tipico {q:.2f}, Edge "
                      f"{'–' if edge is None else f'{edge * 100:.1f} %'}, Ampel {bew.get('ampel')}) – nicht gesetzt",
                      spiel_id=sid)
            return
        wid = self.db.ausfuehren(
            "INSERT INTO wetten(spiel_id, tipp, einsatz, mindestquote, mindestquote_empfohlen, zeitpunkt, uebersteuert,"
            " status, probelauf, automatisch, erstellt) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (sid, tipp, einsatz, mindestquote, (bew.get("mindestquoten") or {}).get(tipp), "sofort", uebersteuert,
             "entwurf", 1 if probelauf else 0, 1, jetzt_utc()),
        )
        self._merke(sid)
        try:
            self.app.bestaetigen([wid], probelauf=probelauf, haken=True)
        except Exception as ex:  # noqa: BLE001 – z. B. harte Sperre (Tageseinsatz, Verlustlimit)
            grund = getattr(ex, "text", str(ex))
            self.db.setze_wette(wid, status="nicht_platziert", grund=f"Autopilot: {grund}")
            self._log(f"Wette auf {paarung} nicht gesetzt: {grund}", "warnung", sid)
            return
        self._log(f"{'PROBELAUF – ' if probelauf else ''}Setze {einsatz:.2f} € auf {paarung}, Tipp {tipp} "
                  f"(Tipico {q:.2f}, Mindestquote {mindestquote:.2f}, Edge "
                  f"{'–' if edge is None else f'{edge * 100:.1f} %'}, Ampel {bew.get('ampel')})", spiel_id=sid)
