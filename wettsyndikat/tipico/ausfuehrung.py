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
from collections.abc import Callable

from .. import zeit
from ..browser.chrome import Chrome, ChromeNichtVerbunden
from ..browser.sicherheit import SeitenProblem
from ..config import Konfig
from ..db import DB
from ..notaus import NotAus, NotAusAktiv
from ..sperren import SperreVerletzt, pruefe_wette, pruefe_wettfenster
from ..teams import TeamZuordnung
from .seite import TIPP_TEXT, Abbruch, TipicoSeite, VorKlickGestoppt
from .sitzung import TipicoSitzung

log = logging.getLogger(__name__)


class TipicoAusfuehrung:
    def __init__(self, cfg: Konfig, db: DB, chrome: Chrome, notaus: NotAus, teams: TeamZuordnung):
        self.cfg = cfg
        self.db = db
        self.chrome = chrome
        self.notaus = notaus
        self.teams = teams
        self._lock = asyncio.Lock()  # immer nur eine Wette gleichzeitig
        self._sitzung = TipicoSitzung()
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
        echt_bestaetigt = not bool(w["probelauf"])
        tipp, einsatz, mindestquote = w["tipp"], float(w["einsatz"]), float(w["mindestquote"])
        steuer = float(self.cfg.e("wettsteuer", 0.0) or 0.0)
        self.db.setze_wette(wette_id, status="vorbereitung", grund="Wettschein wird vorbereitet")
        page = None
        seite: TipicoSeite | None = None
        # True, sobald „uebermittlung“ dauerhaft gespeichert ist (vor dem Platzierungsklick)
        uebermittlung = False

        def probelauf_jetzt() -> bool:
            """Wirksamer Modus: Probelauf bei der Bestätigung ODER der aktuelle globale Schalter."""
            return not echt_bestaetigt or bool(self.cfg.e("probelauf"))

        def klick_offen() -> bool:
            """Kann eine echte Wette übermittelt worden sein?"""
            return uebermittlung and (seite is None or seite.klick_begonnen)

        def ende(status: str, grund: str | None = None, **felder) -> dict:
            self.db.setze_wette(wette_id, status=status, grund=grund, **felder)
            self.db.protokoll("tipico", f"Wette #{wette_id}: {status}" + (f" – {grund}" if grund else ""),
                              stufe="info" if status in ("platziert", "probelauf_ok") else "warnung",
                              spiel_id=spiel["id"], wette_id=wette_id)
            return {"status": status, "grund": grund, **felder}

        def unklar(grund: str, **felder) -> dict:
            return ende("unklar", f"{grund} – Ausgang offen: in „Meine Wetten“ anhand der Wett-ID prüfen, "
                                  "nicht erneut setzen", **felder)

        try:
            if self.cfg.e("tipico_ausfuehrung", True) is False:
                # Hauptschalter aus: Tipico wird für Wetten gar nicht geöffnet (kein Login, kein Wettschein)
                return ende("nicht_platziert", "Tipico-Ausführung ist ausgeschaltet (Einstellungen) – nur Papier")
            # 1. Prüfen (harte Sperren und gewähltes Wettfenster, erneut direkt vor der Ausführung)
            pruefe_wette(self.db, self.cfg, spiel_id=spiel["id"], tipp=tipp, einsatz=einsatz,
                         mindestquote=mindestquote, probelauf=probelauf_jetzt(), ausser_wette_id=wette_id)
            pruefe_wettfenster(self.cfg, spiel, w["zeitpunkt"])
            # 2. Tipico öffnen
            page = await self.chrome.neue_seite()
            seite = TipicoSeite(page, self.cfg, self.db, self.notaus, self.teams, spiel_id=spiel["id"], wette_id=wette_id)
            seite.zusatz_pruefungen = [self._vor_klick_pruefung(w, spiel)]
            seite.log(f"Start Wette #{wette_id}: {spiel['heim']} – {spiel['auswaerts']}, {TIPP_TEXT[tipp]}, "
                      f"{einsatz:.2f} €, Mindestquote {mindestquote:.2f}{' (PROBELAUF)' if probelauf_jetzt() else ''}")
            await seite.gehe_zu(self.cfg.sel("tipico.start_url"))
            if not await seite.eingeloggt():
                # abgelaufene Sitzung einmal über „Anmelden“ wiederaufnehmen (nie mit Passwort)
                if not (await self._wiederaufnehmen(seite)).get("eingeloggt"):
                    raise Abbruch("Bitte bei tipico.de neu einloggen", art="login")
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
            # 8. Probelauf – der AKTUELLE Modus zählt, nicht nur der Stand bei der Bestätigung
            if probelauf_jetzt():
                await seite.wettschein_leeren()
                if echt_bestaetigt:
                    return ende("nicht_platziert", "Probelauf wurde nach der Bestätigung eingeschaltet – "
                                                   "Wettschein ausgefüllt, vor der Übermittlung gestoppt")
                return ende("probelauf_ok", "Probelauf: Wettschein ausgefüllt und geprüft, nicht platziert",
                            quote_erhalten=None)
            # 9. Platzieren – vorher ein letztes Mal alle harten Sperren, dann den Übermittlungsversuch
            #    DAUERHAFT speichern: stirbt der Prozess ab hier, gilt die Wette beim Neustart als „unklar“.
            pruefe_wette(self.db, self.cfg, spiel_id=spiel["id"], tipp=tipp, einsatz=einsatz,
                         mindestquote=mindestquote, probelauf=False, ausser_wette_id=wette_id)
            seite.vor_echter_aktion("Klick auf „Wette platzieren“")
            # unmittelbar vor dem Klick: Spiel, Markt, Tipp, Quote und Einsatz noch einmal aus der Wettzeile
            await seite.pruefe_auswahl_zeile(spiel=spiel, tipp=tipp, einsatz=einsatz, quote=q_schein)
            self.db.setze_wette(wette_id, status="uebermittlung",
                                grund=f"Übermittlung begonnen {zeit.uhrzeit_text(zeit.jetzt())}")
            uebermittlung = True
            await seite.platzieren(mindestquote)
            await asyncio.sleep(2.0)
            quote_final = q_schein
            quote_zu_niedrig = False
            for _ in range(3):
                aend = await seite.quotenaenderung(mindestquote, tipp, quote_final)
                if aend is None or aend == "mehrdeutig":
                    break                                 # mehrdeutig: Bestätigungsprüfung entscheidet
                if aend == "zu_niedrig":
                    # Tipico verlangt die Annahme der neuen Quote – sie wurde nicht angenommen
                    quote_zu_niedrig = True
                    break
                quote_final = getattr(seite, "angenommene_quote", quote_final)
                await asyncio.sleep(2.0)
            # 10. Sichern: platziert nur mit Bestätigung UND Wett-ID; eindeutige Ablehnung -> nicht platziert
            best = await seite.bestaetigung_abwarten(timeout=5 if quote_zu_niedrig else None)
            bild_nach = await seite.bild(f"bestaetigung_{wette_id}")
            if not best.get("bestaetigt"):
                if best.get("abgelehnt"):                 # nur eine eindeutige Ablehnung gibt das Spiel frei
                    return ende("nicht_platziert", f"Tipico hat abgelehnt: {best['abgelehnt']}", screenshot_nach=bild_nach)
                if quote_zu_niedrig and best.get("fehler") == "keine Bestätigung erkannt":
                    await seite.wettschein_leeren()
                    return ende("nicht_platziert", "Quote gefallen (neue Quote unter der Mindestquote, nicht angenommen)",
                                screenshot_nach=bild_nach)
                if best.get("fehler") and best["fehler"] != "keine Bestätigung erkannt":
                    return unklar(f"Meldung nach dem Klick: „{best['fehler']}“", screenshot_nach=bild_nach)
                return unklar("Keine Bestätigung erkannt", screenshot_nach=bild_nach)
            if not best.get("wett_id"):
                return unklar("Bestätigung ohne Wett-ID", screenshot_nach=bild_nach, quote_erhalten=quote_final)
            jetzt = zeit.iso(zeit.jetzt())
            self.db.setze_wette(wette_id, wett_id=best["wett_id"], quote_erhalten=quote_final,
                                zeit_platziert=jetzt, screenshot_nach=bild_nach)
            nachweis = await seite.in_meine_wetten(spiel, best["wett_id"])
            hinweis = None if nachweis["wett_id"] else "Bestätigt mit Wett-ID, in „Meine Wetten“ noch nicht gefunden"
            return ende("platziert", hinweis, quote_erhalten=quote_final, wett_id=best["wett_id"],
                        zeit_platziert=jetzt)

        except VorKlickGestoppt as pa:
            # vor_echter_aktion hat VOR dem Klick gestoppt -> sicher nicht übermittelt
            if seite:
                try:
                    await seite.wettschein_leeren()
                except Exception:  # noqa: BLE001
                    pass
            return ende("nicht_platziert", str(pa))
        except SperreVerletzt as sp:
            return ende("nicht_platziert", f"Sperre {sp.code}: {sp.grund}")
        except NotAusAktiv:
            if klick_offen():
                return unklar("NOT-AUS während der Übermittlung")
            return ende("nicht_platziert", "NOT-AUS gedrückt")
        except asyncio.CancelledError:
            if klick_offen():
                self.db.setze_wette(wette_id, status="unklar", grund="Abgebrochen (NOT-AUS) während der Übermittlung – "
                                    "Ausgang offen: in „Meine Wetten“ anhand der Wett-ID prüfen, nicht erneut setzen")
            else:
                self.db.setze_wette(wette_id, status="nicht_platziert", grund="Abgebrochen (NOT-AUS)")
            raise
        except SeitenProblem as sp:
            bild = await seite.bild(f"problem_{wette_id}") if seite else None
            self.wartet_auf_nutzer = sp.grund
            if seite:
                seite.log(f"Sofort abgebrochen: {sp.grund}", "fehler", bild)
            if klick_offen():
                return unklar(sp.grund, screenshot_nach=bild)
            return ende("nicht_platziert", f"{sp.grund} – bitte selbst prüfen", screenshot_nach=bild)
        except Abbruch as ab:
            bild = await seite.bild(f"abbruch_{wette_id}") if seite else None
            if seite:
                seite.log(f"Abbruch: {ab.grund}", "warnung", bild)
                if not klick_offen():
                    try:
                        await seite.wettschein_leeren()
                    except Exception:  # noqa: BLE001
                        pass
            if ab.art == "login":
                self.wartet_auf_nutzer = ab.grund
            if klick_offen():
                return unklar(ab.grund, screenshot_nach=bild)
            return ende("nicht_platziert", ab.grund, screenshot_nach=bild)
        except ChromeNichtVerbunden as ex:
            if klick_offen():
                return unklar(f"Verbindung zu Chrome verloren ({ex})")
            return ende("nicht_platziert", str(ex))
        except Exception as ex:  # noqa: BLE001 – z. B. Timeout oder Verbindungsabbruch mitten im Klick
            log.exception("Unerwarteter Fehler bei Wette %s", wette_id)
            bild = await seite.bild(f"fehler_{wette_id}") if seite else None
            if klick_offen():
                return unklar(f"{type(ex).__name__} während der Übermittlung", screenshot_nach=bild)
            return ende("nicht_platziert", f"Unerwarteter Fehler: {type(ex).__name__}: {str(ex)[:150]}",
                        screenshot_nach=bild)
        finally:
            await self.chrome.schliessen(page)

    def _vor_klick_pruefung(self, w: dict, spiel: dict):
        """Zusatzprüfungen direkt vor jedem echten Klick: gewähltes Wettfenster, Autopilot noch an."""
        def pruefen(was: str) -> None:
            try:
                pruefe_wettfenster(self.cfg, spiel, w["zeitpunkt"])
            except SperreVerletzt as sp:
                raise VorKlickGestoppt(f"{sp.grund} – {was} nicht ausgeführt, nichts übermittelt")
            if w.get("automatisch") and not self.cfg.e("autopilot.aktiv"):
                raise VorKlickGestoppt(f"Autopilot wurde ausgeschaltet – {was} nicht ausgeführt, nichts übermittelt")
        return pruefen

    # -- Anmeldung -----------------------------------------------------------------------
    def wiederaufnahme_erlaubt(self) -> bool:
        """Sitzung über „Anmelden“ wiederaufnehmen nur im eigenen Wettsyndikat-Chrome und wenn eingeschaltet."""
        return (self.cfg.e("vorbereitung.tipico_anmeldung") is True
                and self.cfg.e("tipico_ausfuehrung", True) is not False
                and self.cfg.e("chrome.cdp_url") == "http://127.0.0.1:9222")

    async def _wiederaufnehmen(self, seite: TipicoSeite) -> dict:
        if not self.wiederaufnahme_erlaubt():
            return {"eingeloggt": False, "grund": "Wiederaufnahme ausgeschaltet"}
        self._sitzung._pause = None                # jeder geplante Versuch darf einmal „Anmelden“ klicken
        try:
            erg = await self._sitzung.pruefen(seite, self.wiederaufnahme_erlaubt)
        except SeitenProblem as sp:
            erg = {"eingeloggt": False, "grund": sp.grund}
        seite.log(f"Tipico-Sitzung: {'wieder aktiv' if erg.get('eingeloggt') else erg.get('grund') or 'nicht angemeldet'}",
                  "info" if erg.get("eingeloggt") else "warnung")
        return erg

    async def anmeldung_pruefen(self) -> dict:
        """Geplante Prüfung kurz vor dem Setzen: angemeldet? Sonst Sitzung wiederaufnehmen.
        Nie gleichzeitig mit einer Wette, im Hintergrund-Tab, gibt nie ein Passwort ein."""
        if self._lock.locked():
            return {"eingeloggt": None, "grund": "Wette läuft gerade"}
        async with self._lock:
            page = await self.chrome.neue_seite(hintergrund=True)
            try:
                seite = TipicoSeite(page, self.cfg, self.db, self.notaus, self.teams)
                await seite.gehe_zu(self.cfg.sel("tipico.start_url"))
                if await seite.eingeloggt():
                    return {"eingeloggt": True, "kontostand": await seite.kontostand(), "grund": "eingeloggt"}
                return await self._wiederaufnehmen(seite)
            except SeitenProblem as sp:
                return {"eingeloggt": False, "grund": sp.grund}
            finally:
                await self.chrome.schliessen(page)

    # -- Lesende Hilfen -------------------------------------------------------------
    async def lese_quoten(self, spiel: dict, *, hintergrund: bool = False) -> dict | None:
        """Tipico-Quote für das Datenpaket (nur lesen, nichts anklicken außer Navigation)."""
        page = await self.chrome.neue_seite(hintergrund=hintergrund)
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

    async def selbsttest(self, spiele: dict[str, dict | None]) -> list[dict]:
        async with self._lock:   # nie gleichzeitig mit einer Wette
            return await self._selbsttest(spiele)

    async def _selbsttest(self, spiele: dict[str, dict | None]) -> list[dict]:
        """Prüft je Liga die Tipico-Adresse, ob Spiele verlinkt sind und – mit einem anstehenden Spiel –
        Spielsuche und 3-Weg-Markt. Nur lesen: kein Klick auf Quoten, kein Wettschein."""
        from urllib.parse import urlparse
        from .seite import _JS_LINKS
        aus = []
        for liga, url in (self.cfg.sel("tipico.liga_urls") or {}).items():
            self.notaus.pruefen()
            erg: dict = {"liga": liga, "url": url, "seite_ok": False, "spiele_links": 0, "testspiel": None,
                         "spiel_ok": None, "markt_ok": None, "quoten": None, "fehler": None}
            page = await self.chrome.neue_seite()
            try:
                seite = TipicoSeite(page, self.cfg, self.db, self.notaus, self.teams)
                await seite.gehe_zu(url)
                end = page.url or ""
                erg["endadresse"] = end
                erg["seite_ok"] = urlparse(end).path.rstrip("/") == urlparse(url).path.rstrip("/")
                if not erg["seite_ok"]:
                    erg["fehler"] = "Tipico hat auf eine andere Seite umgeleitet – Adresse prüfen"
                links = await page.evaluate(_JS_LINKS)
                erg["spiele_links"] = len({l["href"].split("#")[0] for l in links if "/event/" in l["href"]})
                sp = spiele.get(liga)
                if sp and erg["seite_ok"]:
                    erg["testspiel"] = f"{sp['heim']} – {sp['auswaerts']}"
                    try:
                        await seite.finde_spiel(sp, tagesteams=self._tagesteams(sp))
                        erg["spiel_ok"] = True
                        erg["quoten"] = await seite.lese_markt()
                        erg["markt_ok"] = True
                    except Abbruch as ab:
                        erg["fehler"] = ab.grund
                        erg["spiel_ok"] = erg["spiel_ok"] or False
                        erg["markt_ok"] = False if erg["spiel_ok"] else None
            except NotAusAktiv:
                raise
            except SeitenProblem as sp_:
                erg["fehler"] = getattr(sp_, "grund", str(sp_))
            except Exception as ex:  # noqa: BLE001
                erg["fehler"] = f"{type(ex).__name__}: {ex}"[:200]
            finally:
                await self.chrome.schliessen(page)
            erg["ok"] = bool(erg["seite_ok"] and erg["spiele_links"] and erg["spiel_ok"] is not False and erg["markt_ok"] is not False)
            self.db.protokoll("tipico", f"Selbsttest {liga}: {'in Ordnung' if erg['ok'] else erg['fehler'] or 'keine Spiele verlinkt'}",
                              stufe="info" if erg["ok"] else "warnung")
            aus.append(erg)
        return aus

    async def status(self, *, anmelden: Callable[[], bool] | None = None) -> dict:
        """Nur die Vorbereitung darf die Sitzung wiederaufnehmen. Die Diagnose bleibt lesend."""
        self.notaus.pruefen()
        erneuern = anmelden is not None and anmelden() and not self._lock.locked()
        vorhanden = None if erneuern else self.chrome.vorhandener_tab("tipico.de")
        if vorhanden is not None:
            # offenen Tab des Nutzers nur ansehen – keine Navigation, kein neuer Tab
            seite = TipicoSeite(vorhanden, self.cfg, self.db, self.notaus, self.teams)
            ok = await seite.eingeloggt()
            return {"eingeloggt": ok, "kontostand": await seite.kontostand() if ok else None}
        page = await self.chrome.neue_seite()
        try:
            seite = TipicoSeite(page, self.cfg, self.db, self.notaus, self.teams)
            if erneuern:
                return await self._sitzung.pruefen(seite, lambda: anmelden() and not self._lock.locked())
            await seite.gehe_zu(self.cfg.sel("tipico.start_url"))
            ok = await seite.eingeloggt()
            stand = await seite.kontostand() if ok else None
            return {"eingeloggt": ok, "kontostand": stand}
        except SeitenProblem as sp:
            return {"eingeloggt": False, "kontostand": None, "grund": sp.grund}
        finally:
            await self.chrome.schliessen(page)

    async def pruefe_unklare(self, wette_id: int) -> dict:
        """Nach Absturz/Unklarheit: nur in „Meine Wetten“ nachsehen, nie neu setzen.
        Geklärt wird automatisch NUR über die Tipico-Wett-ID; beide Teamnamen sind kein Nachweis."""
        w = self.db.wette(wette_id)
        spiel = self.db.spiel(w["spiel_id"])
        page = await self.chrome.neue_seite()
        try:
            seite = TipicoSeite(page, self.cfg, self.db, self.notaus, self.teams, spiel_id=spiel["id"], wette_id=wette_id)
            await seite.gehe_zu(self.cfg.sel("tipico.start_url"))
            if not await seite.eingeloggt():
                return {"geklaert": False, "grund": "Bitte bei tipico.de neu einloggen"}
            nachweis = await seite.in_meine_wetten(spiel, w.get("wett_id"))
            bild = await seite.bild(f"meine_wetten_{wette_id}")
            if nachweis["wett_id"]:
                self.db.setze_wette(wette_id, status="platziert", grund="In „Meine Wetten“ anhand der Wett-ID bestätigt",
                                    zeit_platziert=w["zeit_platziert"] or zeit.iso(zeit.jetzt()),
                                    quote_erhalten=w["quote_erhalten"] or w["quote_gelesen"])
                seite.log(f"Wette #{wette_id} anhand der Wett-ID {w['wett_id']} als platziert bestätigt", bild=bild)
                return {"geklaert": True, "status": "platziert", "screenshot": bild}
            hinweis = ("Beide Teams stehen in „Meine Wetten“ – das reicht nicht als Nachweis. Bitte die Wette selbst "
                       "prüfen und das Ergebnis eintragen.") if nachweis["teams"] else (
                "In „Meine Wetten“ nichts zu diesem Spiel gefunden. Bitte selbst prüfen und das Ergebnis eintragen.")
            seite.log(f"„Meine Wetten“ geprüft, nicht geklärt: {hinweis}", bild=bild)
            return {"geklaert": False, "teams": nachweis["teams"], "grund": hinweis, "screenshot": bild}
        except SeitenProblem as sp:
            return {"geklaert": False, "grund": sp.grund}
        finally:
            await self.chrome.schliessen(page)
