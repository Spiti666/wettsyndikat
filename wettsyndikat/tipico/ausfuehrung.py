"""Tipico-Ausführung (Abschnitt 7).

Die App setzt nur Wetten, die der Nutzer im Wettzettel ausgewählt und im
Bestätigungsdialog freigegeben hat. Ablauf pro Wette (7.2):

 1. Prüfen: Auswahl gültig, Anpfiff > 5 Min. entfernt, Limits frei (harte Sperren)
 2. Tipico in eigenem Tab öffnen, Login prüfen (nicht eingeloggt -> Abbruch)
 3. Spiel finden: Liga, beide Teams, Datum, Anstoßzeit exakt – im Zweifel Abbruch
 4. Markt 3-Weg öffnen, aktuelle Quote ablesen
 5. Quote unter Mindestquote -> nicht setzen, Grund „Quote gefallen"
 6. Wettschein: alte Auswahlen entfernen, nur diese Auswahl, Einzelwette, Einsatz
 7. Kontrolle: Spiel, Tipp, Quote, Einsatz, möglicher Gewinn – Abweichung -> Abbruch, Screenshot
 8. Probelauf: hier stoppen und Wettschein leeren
 9. Platzieren; Quotenänderung nur annehmen, wenn >= Mindestquote
10. Sichern: Bestätigung mit Wett-ID, Screenshot, „Meine Wetten" gegenprüfen, Logbuch

Stürzt die App während einer Wette ab, steht sie beim Neustart auf „unklar":
dann zuerst „Meine Wetten" prüfen, nie blind erneut setzen (9.2).
"""
from __future__ import annotations

import asyncio
import logging

from .. import zeit
from ..browser.chrome import Chrome, ChromeNichtVerbunden
from ..browser.sicherheit import SeitenProblem
from ..config import Konfig
from ..db import DB
from ..notaus import NotAus, NotAusAktiv
from ..sperren import SperreVerletzt, pruefe_wette
from ..teams import TeamZuordnung
from .seite import TIPP_TEXT, Abbruch, TipicoSeite

log = logging.getLogger(__name__)


class TipicoAusfuehrung:
    def __init__(self, cfg: Konfig, db: DB, chrome: Chrome, notaus: NotAus, teams: TeamZuordnung):
        self.cfg = cfg
        self.db = db
        self.chrome = chrome
        self.notaus = notaus
        self.teams = teams
        self._lock = asyncio.Lock()  # immer nur eine Wette gleichzeitig
        self.wartet_auf_nutzer: str | None = None

    def _tagesteams(self, spiel: dict) -> list[str]:
        teams = []
        for s in self.db.spiele_am(spiel["datum"]):
            teams += [s["heim"], s["auswaerts"]]
        return teams

    async def setze(self, wette_id: int) -> dict:
        async with self._lock:
            return await self._setze(wette_id)

    async def _setze(self, wette_id: int) -> dict:
        w = self.db.wette(wette_id)
        if w is None:
            raise KeyError(wette_id)
        spiel = self.db.spiel(w["spiel_id"])
        probelauf = bool(w["probelauf"])
        tipp, einsatz, mindestquote = w["tipp"], float(w["einsatz"]), float(w["mindestquote"])
        steuer = float(self.cfg.e("wettsteuer", 0.0) or 0.0)
        self.db.setze_wette(wette_id, status="laeuft", grund=None)
        page = None
        seite: TipicoSeite | None = None
        klick_erfolgt = False

        def ende(status: str, grund: str | None = None, **felder) -> dict:
            self.db.setze_wette(wette_id, status=status, grund=grund, **felder)
            self.db.protokoll("tipico", f"Wette #{wette_id}: {status}" + (f" – {grund}" if grund else ""),
                              stufe="info" if status in ("platziert", "probelauf_ok") else "warnung",
                              spiel_id=spiel["id"], wette_id=wette_id)
            return {"status": status, "grund": grund, **felder}

        try:
            # 1. Prüfen (harte Sperren, erneut direkt vor der Ausführung)
            pruefe_wette(self.db, self.cfg, spiel_id=spiel["id"], tipp=tipp, einsatz=einsatz,
                         mindestquote=mindestquote, probelauf=probelauf, ausser_wette_id=wette_id)
            # 2. Tipico öffnen
            page = await self.chrome.neue_seite()
            seite = TipicoSeite(page, self.cfg, self.db, self.notaus, self.teams, spiel_id=spiel["id"], wette_id=wette_id)
            seite.log(f"Start Wette #{wette_id}: {spiel['heim']} – {spiel['auswaerts']}, {TIPP_TEXT[tipp]}, "
                      f"{einsatz:.2f} €, Mindestquote {mindestquote:.2f}{' (PROBELAUF)' if probelauf else ''}")
            await seite.gehe_zu(self.cfg.sel("tipico.start_url"))
            if not await seite.eingeloggt():
                raise Abbruch("Bitte bei tipico.de neu einloggen", art="login")
            # 3. Spiel finden
            tagesteams = self._tagesteams(spiel)
            await seite.finde_spiel(spiel, tagesteams=tagesteams)
            # 4. Markt öffnen, Quote ablesen
            quoten = await seite.lese_markt()
            self.db.speichere_quoten(spiel["id"], "tipico", quoten, anbieter="Tipico", quelle="tipico.de", anlass="ausfuehrung")
            q = quoten[tipp]
            self.db.setze_wette(wette_id, quote_gelesen=q)
            # 5. Quote prüfen
            if q < mindestquote - 1e-9:
                return ende("nicht_platziert", f"Quote gefallen ({q:.2f} < {mindestquote:.2f})")
            # 6. Wettschein
            await seite.wettschein_leeren()
            await seite.klicke_tipp(tipp)
            await seite.einzelwette()
            await seite.einsatz_eintragen(einsatz)
            # 7. Kontrolle
            q_schein = await seite.kontrolle(spiel=spiel, tipp=tipp, einsatz=einsatz, mindestquote=mindestquote,
                                             quote_markt=q, wettsteuer=steuer, tagesteams=tagesteams)
            bild_vor = await seite.bild(f"wettschein_vor_{wette_id}")
            seite.log("Screenshot Wettschein vor dem Klick", bild=bild_vor)
            self.db.setze_wette(wette_id, screenshot_vor=bild_vor, quote_gelesen=q_schein)
            # 8. Probelauf
            if probelauf:
                await seite.wettschein_leeren()
                return ende("probelauf_ok", "Probelauf: Wettschein ausgefüllt und geprüft, nicht platziert",
                            quote_erhalten=None)
            # 9. Platzieren – vorher ein letztes Mal alle harten Sperren
            pruefe_wette(self.db, self.cfg, spiel_id=spiel["id"], tipp=tipp, einsatz=einsatz,
                         mindestquote=mindestquote, probelauf=False, ausser_wette_id=wette_id)
            await seite.platzieren(mindestquote)
            klick_erfolgt = True
            self.db.setze_wette(wette_id, grund="Klick auf „Wette platzieren“ erfolgt – warte auf Bestätigung")
            await asyncio.sleep(2.0)
            quote_final = q_schein
            for _ in range(3):
                aend = await seite.quotenaenderung(mindestquote, tipp, quote_final)
                if aend is None:
                    break
                if aend is False:
                    await seite.wettschein_leeren()
                    bild = await seite.bild(f"quote_gefallen_{wette_id}")
                    return ende("nicht_platziert", "Quote gefallen (Quotenänderung beim Platzieren)",
                                screenshot_nach=bild)
                quote_final = getattr(seite, "angenommene_quote", quote_final)
                await asyncio.sleep(2.0)
            # 10. Sichern
            best = await seite.bestaetigung_abwarten()
            bild_nach = await seite.bild(f"bestaetigung_{wette_id}")
            if not best.get("bestaetigt"):
                grund = best.get("fehler") or "keine Bestätigung"
                if best.get("fehler") and best["fehler"] != "keine Bestätigung erkannt":
                    return ende("nicht_platziert", f"Tipico meldet: {grund}", screenshot_nach=bild_nach)
                return ende("unklar", "Keine Bestätigung erkannt – bitte in „Meine Wetten“ prüfen. Nicht erneut setzen!",
                            screenshot_nach=bild_nach)
            jetzt = zeit.iso(zeit.jetzt())
            self.db.setze_wette(wette_id, wett_id=best.get("wett_id"), quote_erhalten=quote_final,
                                zeit_platziert=jetzt, screenshot_nach=bild_nach)
            gefunden = await seite.in_meine_wetten(spiel, best.get("wett_id"))
            hinweis = None if gefunden else "Bestätigt, aber in „Meine Wetten“ nicht gefunden – bitte prüfen"
            return ende("platziert", hinweis, quote_erhalten=quote_final, wett_id=best.get("wett_id"),
                        zeit_platziert=jetzt)

        except SperreVerletzt as sp:
            return ende("nicht_platziert", f"Sperre {sp.code}: {sp.grund}")
        except NotAusAktiv:
            if klick_erfolgt:
                return ende("unklar", "NOT-AUS nach dem Klick – bitte in „Meine Wetten“ prüfen")
            return ende("nicht_platziert", "NOT-AUS gedrückt")
        except asyncio.CancelledError:
            self.db.setze_wette(wette_id, status="unklar" if klick_erfolgt else "nicht_platziert",
                                grund="Abgebrochen (NOT-AUS)" + (" nach dem Klick – bitte „Meine Wetten“ prüfen" if klick_erfolgt else ""))
            raise
        except SeitenProblem as sp:
            bild = await seite.bild(f"problem_{wette_id}") if seite else None
            self.wartet_auf_nutzer = sp.grund
            if seite:
                seite.log(f"Sofort abgebrochen: {sp.grund}", "fehler", bild)
            status = "unklar" if klick_erfolgt else "nicht_platziert"
            return ende(status, f"{sp.grund} – bitte selbst prüfen", screenshot_nach=bild)
        except Abbruch as ab:
            bild = await seite.bild(f"abbruch_{wette_id}") if seite else None
            if seite:
                seite.log(f"Abbruch: {ab.grund}", "warnung", bild)
                if not klick_erfolgt:
                    try:
                        await seite.wettschein_leeren()
                    except Exception:  # noqa: BLE001
                        pass
            if ab.art == "login":
                self.wartet_auf_nutzer = ab.grund
            status = "unklar" if klick_erfolgt else "nicht_platziert"
            return ende(status, ab.grund, screenshot_nach=bild)
        except ChromeNichtVerbunden as ex:
            return ende("nicht_platziert", str(ex))
        except Exception as ex:  # noqa: BLE001
            log.exception("Unerwarteter Fehler bei Wette %s", wette_id)
            bild = await seite.bild(f"fehler_{wette_id}") if seite else None
            status = "unklar" if klick_erfolgt else "nicht_platziert"
            return ende(status, f"Unerwarteter Fehler: {type(ex).__name__}: {str(ex)[:150]}", screenshot_nach=bild)
        finally:
            await self.chrome.schliessen(page)

    # -- Lesende Hilfen -------------------------------------------------------------
    async def lese_quoten(self, spiel: dict) -> dict | None:
        """Tipico-Quote für das Datenpaket (nur lesen, nichts anklicken außer Navigation)."""
        page = await self.chrome.neue_seite()
        try:
            seite = TipicoSeite(page, self.cfg, self.db, self.notaus, self.teams, spiel_id=spiel["id"])
            await seite.gehe_zu(self.cfg.sel("tipico.start_url"))
            await seite.finde_spiel(spiel, tagesteams=self._tagesteams(spiel))
            quoten = await seite.lese_markt()
            return {"quoten": quoten, "quelle": "tipico.de", "zeit": zeit.iso(zeit.jetzt())}
        except (Abbruch, SeitenProblem) as ex:
            self.db.protokoll("tipico", f"Tipico-Quote nicht gelesen: {getattr(ex, 'grund', ex)}", stufe="warnung",
                              spiel_id=spiel["id"])
            return None
        finally:
            await self.chrome.schliessen(page)

    async def status(self) -> dict:
        """Login-Status und Kontostand (nur gelesen) für den Start-Bildschirm."""
        vorhanden = self.chrome.vorhandener_tab("tipico.de")
        if vorhanden is not None:
            # offenen Tab des Nutzers nur ansehen – keine Navigation, kein neuer Tab
            seite = TipicoSeite(vorhanden, self.cfg, self.db, self.notaus, self.teams)
            ok = await seite.eingeloggt()
            return {"eingeloggt": ok, "kontostand": await seite.kontostand() if ok else None}
        page = await self.chrome.neue_seite()
        try:
            seite = TipicoSeite(page, self.cfg, self.db, self.notaus, self.teams)
            await seite.gehe_zu(self.cfg.sel("tipico.start_url"))
            ok = await seite.eingeloggt()
            stand = await seite.kontostand() if ok else None
            return {"eingeloggt": ok, "kontostand": stand}
        except SeitenProblem as sp:
            return {"eingeloggt": False, "kontostand": None, "grund": sp.grund}
        finally:
            await self.chrome.schliessen(page)

    async def pruefe_unklare(self, wette_id: int) -> dict:
        """Nach Absturz/Unklarheit: nur in „Meine Wetten“ nachsehen. Setzt nie neu."""
        w = self.db.wette(wette_id)
        spiel = self.db.spiel(w["spiel_id"])
        page = await self.chrome.neue_seite()
        try:
            seite = TipicoSeite(page, self.cfg, self.db, self.notaus, self.teams, spiel_id=spiel["id"], wette_id=wette_id)
            await seite.gehe_zu(self.cfg.sel("tipico.start_url"))
            if not await seite.eingeloggt():
                return {"gefunden": None, "grund": "Bitte bei tipico.de neu einloggen"}
            gefunden = await seite.in_meine_wetten(spiel, w.get("wett_id"))
            bild = await seite.bild(f"meine_wetten_{wette_id}")
            seite.log(f"„Meine Wetten“ geprüft: {'Wette gefunden' if gefunden else 'nicht gefunden'}", bild=bild)
            return {"gefunden": gefunden, "screenshot": bild}
        except SeitenProblem as sp:
            return {"gefunden": None, "grund": sp.grund}
        finally:
            await self.chrome.schliessen(page)
