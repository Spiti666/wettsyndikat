"""Zeitpläne (Abschnitt 2, Schritte 5, 8 und 9; Abschnitt 7.2 Wettfenster).

- Ab 75 Minuten vor Anpfiff alle 3 Minuten FotMob und bei Bedarf Kicker auf
  offizielle Aufstellungen prüfen; dann automatisch Runde 4 starten.
- Analysen, die bis kurz vor Anpfiff nicht fertig sind: „Analyse unvollständig".
- Wetten „im Wettfenster": warten, bis Runde 4 durch ist und die Ampel noch
  grün ist, dann zwischen WETTFENSTER setzen. Springt die Ampel vorher auf Rot,
  wird der Nutzer erneut gefragt.
- Beim Anpfiff die Schlussquote der Referenz sichern, nach Abpfiff das Ergebnis.
- Tipico-Anmeldung je Anstoßzeit 10 Minuten vor dem frühesten Setzen prüfen (Sitzung ggf. wiederaufnehmen).
- Quotenverlauf: analysierte Spiele der nächsten 24 Stunden regelmäßig neu lesen
  (nur lesen, nichts setzen) und Kombi-Vorschläge als Papier-Kombis mitschreiben.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta

from . import ampel, kombibuch, zeit
from . import rechnung as R
from .analyse import LAUFEND
from .notaus import NotAusAktiv

from .fruehquoten import bewegung_pruefen
log = logging.getLogger(__name__)


class Zeitplan:
    def __init__(self, app):
        self.app = app
        self.cfg = app.cfg
        self.db = app.db
        self._task: asyncio.Task | None = None
        self._aufstellung_geprueft: dict[str, float] = {}
        self._ergebnis_geprueft: dict[str, float] = {}
        self._schluss_versuche: dict[str, int] = {}
        self._quoten_gelesen: dict[str, float] = {}
        self.letzte_pruefung: dict[str, str] = {}
        self.letzter_takt: str | None = None

    def starten(self) -> None:
        if self._task is None or self._task.done():
            self._task = self.app.notaus.starte(self._schleife(), name="zeitplan")

    @property
    def aktiv(self) -> bool:
        return self._task is not None and not self._task.done()

    async def _schleife(self) -> None:
        while True:
            try:
                await self.takt()
            except (NotAusAktiv, asyncio.CancelledError):
                raise
            except Exception:  # noqa: BLE001
                log.exception("Fehler im Zeitplan")
            await asyncio.sleep(30)

    def _relevante_spiele(self) -> list[dict]:
        # heute und die letzten sieben Tage (für nachzutragende Ergebnisse)
        ab = zeit.heute_lokal() - timedelta(days=7)
        return self.db.alle("SELECT * FROM spiele WHERE datum >= ? ORDER BY anpfiff", (ab.isoformat(),))

    async def takt(self) -> None:
        self.letzter_takt = zeit.iso(zeit.jetzt())
        await asyncio.gather(*(self._pruefen(s) for s in self._relevante_spiele()))
        try:
            await self.tipico_anmeldung()
        except (NotAusAktiv, asyncio.CancelledError):
            raise
        except Exception:  # noqa: BLE001
            log.exception("Tipico-Anmeldeprüfung fehlgeschlagen")
        await self.wettfenster()
        try:
            self.app.kombis_merken()
        except Exception:  # noqa: BLE001
            log.exception("Papier-Kombis nicht gespeichert")
        try:
            self.app.taegliche_pflege()
        except Exception:  # noqa: BLE001
            log.exception("Tägliche Pflege fehlgeschlagen")
        try:
            await self.app.analyse.xg_form_vorladen()
        except (NotAusAktiv, asyncio.CancelledError):
            raise
        except Exception:  # noqa: BLE001
            log.exception("xG-Form nicht vorgeladen")
        try:
            self.app.fruehquoten.takt()
        except Exception:  # noqa: BLE001
            log.exception("Frühquoten fehlgeschlagen")
        try:
            await self.app.autopilot.takt()
        except (NotAusAktiv, asyncio.CancelledError):
            raise
        except Exception:  # noqa: BLE001
            log.exception("Fehler im Autopilot")

    async def _pruefen(self, s: dict) -> None:
        try:
            self.app.vorbereitung.takt(s)
            await self._spiel(s)
        except (NotAusAktiv, asyncio.CancelledError):
            raise
        except Exception as ex:
            log.exception("Zeitplan für %s fehlgeschlagen", s["id"])
            self.db.protokoll("zeitplan", f"Prüfung fehlgeschlagen ({type(ex).__name__})",
                              spiel_id=s["id"], stufe="warnung")

    async def _spiel(self, s: dict) -> None:
        jetzt = time.monotonic()
        min_vor = self.cfg.f("wettfenster.min_minuten_vor_anpfiff")
        ab_min = self.cfg.f("ablauf.aufstellung_pruefen_ab_min")
        intervall = self.cfg.f("ablauf.aufstellung_intervall_min") * 60
        sid = s["id"]
        bis = zeit.minuten_bis(s["anpfiff"])
        analysiert = s["analyse_status"] not in ("neu", "abgewaehlt")

        # Aufstellungen ab dem eingestellten Zeitpunkt prüfen
        if (analysiert and s["ausgewaehlt"] and not s["aufstellungen_offiziell"] and min_vor < bis <= ab_min
                and jetzt - self._aufstellung_geprueft.get(sid, -intervall) >= intervall):
            self._aufstellung_geprueft[sid] = jetzt
            self.letzte_pruefung[sid] = zeit.iso(zeit.jetzt())
            auf, stand = await asyncio.wait_for(self.app.analyse.offizielle_aufstellung_lesen(s), 75)
            s = self.db.spiel(sid)
            bis = zeit.minuten_bis(s["anpfiff"])
            if auf and auf.get("offiziell"):
                self.db.setze_spiel(sid, aufstellungen_offiziell=1, aufstellungen_zeit=stand)
                quelle = "Kicker" if auf.get("quelle") == "kicker.de" else "FotMob"
                self.db.protokoll("zeitplan", f"Offizielle Aufstellungen von {quelle}: {s['heim']} – {s['auswaerts']}",
                                  spiel_id=sid)
                s = self.db.spiel(sid)

        if (s["ausgewaehlt"] and s["analyse_status"] == "warte_aufstellung" and s["aufstellungen_offiziell"]
                and not self.app.analyse.laeuft(sid) and bis > min_vor):
            self.app.analyse.starte_runde_4(sid)

        # Frist: laufende Analyse kurz vor Anpfiff -> unvollständig
        if bis <= min_vor and s["analyse_status"] in LAUFEND:
            task = self.app.analyse.aufgaben.get(sid)
            if task and not task.done():
                task.cancel()
            self.db.setze_spiel(sid, analyse_status="unvollstaendig", hinweis="Analyse unvollständig: Anpfiff zu nah")
            ampel.bewerte(self.db, self.cfg, sid)
        if bis <= min_vor and s["analyse_status"] == "warte_aufstellung":
            self.db.setze_spiel(sid, analyse_status="unvollstaendig",
                                hinweis="Analyse unvollständig: offizielle Aufstellungen kamen zu spät")
            ampel.bewerte(self.db, self.cfg, sid)

        # Quotenverlauf: in Ruhe neu lesen, solange das Spiel noch nicht im Wettfenster-Endspurt ist
        q_iv = float(self.cfg.e("ablauf.quoten_verlauf_intervall_min", 60) or 0) * 60
        if (q_iv > 0 and analysiert and s["ausgewaehlt"] and s["analyse_status"] == "fertig"
                and ab_min < bis <= 60 * 24 and self.app.chrome.verbunden and not self.app.analyse.laeuft(sid)
                and jetzt - self._quoten_gelesen.setdefault(sid, jetzt) >= q_iv):
            self._quoten_gelesen[sid] = jetzt
            await asyncio.wait_for(self.app.analyse.quoten_lesen(s, "verlauf"), 120)
            ampel.bewerte(self.db, self.cfg, sid)
            bewegung_pruefen(self.db, self.cfg, sid)

        # Schlussquote beim Anpfiff
        schluss_min = self.cfg.f("ablauf.schlussquote_minuten_vor_anpfiff")
        if (analysiert and s["schluss_zeit"] is None and -10 < bis <= schluss_min
                and self._schluss_versuche.get(sid, 0) < 4):
            self._schluss_versuche[sid] = self._schluss_versuche.get(sid, 0) + 1
            await self.schlussquote(s)

        # Ergebnis nach Abpfiff
        ab = self.cfg.f("ablauf.ergebnis_pruefen_ab_min")
        iv = self.cfg.f("ablauf.ergebnis_intervall_min") * 60
        if analysiert and s["ergebnis"] is None and bis <= -ab and bis > -60 * 24 * 7 \
                and jetzt - self._ergebnis_geprueft.get(sid, 0) >= iv:
            self._ergebnis_geprueft[sid] = jetzt
            await self.ergebnis(s)

    def anmeldung_faellig(self) -> str | None:
        """Anstoßzeit (ISO), für die jetzt die Tipico-Anmeldung zu prüfen ist – oder ``None``.

        Geprüft wird je Anstoßzeit einmal, ``tipico_login.minuten_vor_wette`` (Standard 10) Minuten bevor die
        App für diese Spiele frühestens setzt. Frühester Setzzeitpunkt = Beginn der Aufstellungsprüfung
        (``ablauf.aufstellung_pruefen_ab_min``): danach folgen Runde 4 und gleich die Wette."""
        if (not self.cfg.e("tipico_login.aktiv", True) or self.cfg.e("tipico_ausfuehrung", True) is False
                or not self.app.chrome.verbunden):
            return None
        if not (self.cfg.e("autopilot.aktiv") or self.db.wetten_mit_status("wartet_fenster")):
            return None
        vor = float(self.cfg.e("tipico_login.minuten_vor_wette", 10) or 10)
        setzen_ab = self.cfg.f("ablauf.aufstellung_pruefen_ab_min")
        min_vor = self.cfg.f("wettfenster.min_minuten_vor_anpfiff")
        geprueft = self.db.zustand("tipico_login_geprueft", []) or []
        for s in self.db.spiele_am(zeit.heute_lokal().isoformat()):
            if not s["ausgewaehlt"] or s["analyse_status"] in ("abgewaehlt", "unvollstaendig") or s["ergebnis"]:
                continue
            bis = zeit.minuten_bis(s["anpfiff"])
            if min_vor < bis <= setzen_ab + vor and s["anpfiff"] not in geprueft:
                return s["anpfiff"]
        return None

    async def tipico_anmeldung(self) -> None:
        anpfiff = self.anmeldung_faellig()
        if not anpfiff or self.app._laufende_wetten:
            return
        erg = await self.app.tipico.anmeldung_pruefen()
        if erg.get("eingeloggt") is None:
            return                                   # Wette läuft gerade – beim nächsten Takt erneut
        liste = ((self.db.zustand("tipico_login_geprueft", []) or []) + [anpfiff])[-50:]
        self.db.setze_zustand("tipico_login_geprueft", liste)
        ok = bool(erg.get("eingeloggt"))
        self.app.login_status["Tipico"] = {"ok": ok, "grund": erg.get("grund") or ("eingeloggt" if ok else
                                                                                  "Bitte bei tipico.de neu einloggen")}
        if ok:
            if erg.get("kontostand") is not None:
                self.app.kontostand = erg["kontostand"]
            self.app.tipico.wartet_auf_nutzer = None
            self.db.protokoll("tipico", f"Anmeldung vor den Spielen um {zeit.uhrzeit_text(anpfiff)} geprüft: angemeldet")
        else:
            grund = "Bitte bei tipico.de im Wettsyndikat-Chrome anmelden"
            self.app.tipico.wartet_auf_nutzer = grund
            self.db.protokoll("tipico", f"Vor den Spielen um {zeit.uhrzeit_text(anpfiff)}: Tipico nicht angemeldet – "
                                        f"{(erg.get('grund') or grund).rstrip('.')}. Die App gibt kein Passwort ein.", stufe="warnung")

    async def schlussquote(self, s: dict) -> None:
        try:
            ref = await self.app.oddsportal.referenzquote(s["liga"], s["heim"], s["auswaerts"], s["anpfiff"])
        except (NotAusAktiv, asyncio.CancelledError):
            raise
        except Exception as ex:  # noqa: BLE001
            self.db.protokoll("zeitplan", f"Schlussquote nicht gelesen: {ex}", stufe="warnung", spiel_id=s["id"])
            return
        if not ref:
            self.db.protokoll("zeitplan", "Schlussquote: nicht gefunden", stufe="warnung", spiel_id=s["id"])
            return
        q = ref["quoten"]
        self.db.speichere_quoten(s["id"], "referenz", q, anbieter=ref["anbieter"], quelle=ref["quelle"], anlass="schluss",
                                 zeit=ref["zeit"])
        self.db.setze_spiel(s["id"], schluss_q1=q["1"], schluss_qx=q["X"], schluss_q2=q["2"],
                            schluss_anbieter=ref["anbieter"], schluss_zeit=ref["zeit"])
        self.db.protokoll("zeitplan", f"Schlussquote gesichert ({ref['anbieter']})", spiel_id=s["id"])
        self.clv_berechnen(s["id"])

    def clv_berechnen(self, spiel_id: str) -> None:
        s = self.db.spiel(spiel_id)
        if s["schluss_q1"] is None:
            return
        q = {"1": s["schluss_q1"], "X": s["schluss_qx"], "2": s["schluss_q2"]}
        for w in self.db.alle("SELECT * FROM wetten WHERE spiel_id=? AND status='platziert' AND quote_erhalten IS NOT NULL",
                              (spiel_id,)):
            clv = R.clv(w["quote_erhalten"], R.faire_quote(q, w["tipp"]))
            self.db.setze_wette(w["id"], clv=clv)

    async def ergebnis(self, s: dict) -> None:
        try:
            pp = await self.app.fotmob.spiel(s["id"], s.get("fotmob_url"))
        except (NotAusAktiv, asyncio.CancelledError):
            raise
        except Exception as ex:  # noqa: BLE001
            self.db.protokoll("zeitplan", f"Ergebnis nicht gelesen: {ex}", stufe="warnung", spiel_id=s["id"])
            return
        erg = self.app.fotmob.ergebnis(pp)
        if erg.get("abgesagt"):
            self.db.setze_spiel(s["id"], hinweis="Spiel abgesagt/verlegt")
            return
        if not erg.get("ergebnis"):
            return
        self.ergebnis_eintragen(s["id"], erg["tore_heim"], erg["tore_auswaerts"])

    def ergebnis_eintragen(self, spiel_id: str, tore_heim: int, tore_auswaerts: int) -> None:
        erg = "1" if tore_heim > tore_auswaerts else ("2" if tore_auswaerts > tore_heim else "X")
        self.db.setze_spiel(spiel_id, ergebnis=erg, tore_heim=tore_heim, tore_auswaerts=tore_auswaerts)
        s = self.db.spiel(spiel_id)
        self.db.protokoll("zeitplan", f"Ergebnis: {s['heim']} {tore_heim}:{tore_auswaerts} {s['auswaerts']}", spiel_id=spiel_id)
        self.abrechnen(spiel_id)
        kombibuch.abrechnen(self.db, self.cfg.f("wettfenster.min_minuten_vor_anpfiff"))

    def abrechnen(self, spiel_id: str) -> int:
        """Platzierte, noch nicht abgerechnete Wetten eines Spiels abrechnen, sobald der Endstand vorliegt –
        auch wenn eine Wette erst nachträglich (unklar -> platziert) geklärt wurde. Liefert die Anzahl."""
        s = self.db.spiel(spiel_id)
        if not s or not s["ergebnis"]:
            return 0
        n = 0
        for w in self.db.alle("SELECT * FROM wetten WHERE spiel_id=? AND status='platziert' AND gewinn IS NULL",
                              (spiel_id,)):
            quote = w["quote_erhalten"] or w["quote_gelesen"]
            gewonnen = w["tipp"] == s["ergebnis"]
            if gewonnen and not quote:
                continue                                   # Gewinn ohne Quote nicht berechenbar
            self.db.setze_wette(w["id"], ergebnis="gewonnen" if gewonnen else "verloren",
                                gewinn=R.gewinn(w["einsatz"], quote or 1.0, gewonnen))
            n += 1
        return n

    async def wettfenster(self) -> None:
        start = self.cfg.f("wettfenster.start_minuten_vor_anpfiff")
        ende = self.cfg.f("wettfenster.ende_minuten_vor_anpfiff")
        for w in self.db.wetten_mit_status("wartet_fenster"):
            s = self.db.spiel(w["spiel_id"])
            bis = zeit.minuten_bis(s["anpfiff"])
            if bis <= ende:
                self.db.setze_wette(w["id"], status="nicht_platziert",
                                    grund="Wettfenster verpasst (Runde 4 nicht rechtzeitig abgeschlossen)")
                self.db.protokoll("zeitplan", f"Wette #{w['id']}: Wettfenster verpasst", stufe="warnung", spiel_id=s["id"])
                continue
            bew = ampel.bewerte(self.db, self.cfg, s["id"])
            if bew["ampel"] == "rot" and not w["uebersteuert"]:
                self.db.setze_wette(w["id"], status="rueckfrage",
                                    grund=f"Ampel ist auf Rot gesprungen ({bew['grund']}) – bitte erneut entscheiden")
                self.db.protokoll("zeitplan", f"Wette #{w['id']}: Rückfrage, Ampel Rot", stufe="warnung", spiel_id=s["id"])
                continue
            if s["analyse_status"] != "fertig":
                continue  # Runde 4 noch nicht durch
            if bis > start:
                continue  # Fenster noch nicht offen
            if bew["ampel"] != "gruen" and not w["uebersteuert"]:
                self.db.setze_wette(w["id"], status="rueckfrage",
                                    grund=f"Ampel nach Runde 4: {bew['ampel']} ({bew['grund']}) – bitte erneut entscheiden")
                continue
            self.app.wette_starten(w["id"])
