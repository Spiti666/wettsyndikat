"""Zentrale App: verbindet Datenbank, Chrome, Analyse, Zeitplan und Tipico."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import date, timedelta

import httpx

from . import ampel, auswertung, historie, kombibuch, nachbetrachtung, sicherung, tipps, zeit
from . import rechnung as R
from .adapter import AdapterFehler, erzeuge_adapter
from . import ki
from .adapter.lokal import DENKEN
from .analyse import LAUFEND, Analyse
from .browser import finder
from .browser.chrome import ANLEITUNG, Chrome, ChromeNichtVerbunden
from .config import DB_PFAD, MODELLE, Konfig
from .daten.fotmob import UA, FotMob
from .daten.oddsportal import Oddsportal
from .db import DB, jetzt_utc
from .notaus import NotAus, NotAusAktiv
from .sperren import (SperreVerletzt, limit_status, pruefe_bestaetigung, pruefe_einsatz, pruefe_wette,
                      pruefe_wettfenster)
from .teams import TeamZuordnung
from .tipico.ausfuehrung import TipicoAusfuehrung
from .autopilot import Autopilot
from .vorbereitung import Vorbereitung
from .fruehquoten import Fruehquoten
from .zeitplan import Zeitplan

log = logging.getLogger(__name__)

SEITEN = (*MODELLE, "Tipico", "FotMob")


def _std_alt(iso: str | None) -> float:
    if not iso:
        return 1e9
    return (zeit.jetzt() - zeit.parse(iso)).total_seconds() / 3600



class _TipicoAus(Exception):
    """Interner Sprung: Tipico-Ausführung ausgeschaltet, Anmeldung nicht prüfen."""

class AppFehler(Exception):
    def __init__(self, text: str, code: int = 400, daten: dict | None = None):
        super().__init__(text)
        self.text = text
        self.code = code
        self.daten = daten or {}


class App:
    def __init__(self, cfg: Konfig | None = None, db: DB | None = None):
        self.cfg = cfg or Konfig()
        self.db = db or DB(DB_PFAD)
        self.notaus = NotAus()
        self.chrome = Chrome(self.cfg, self.notaus)
        self.teams = TeamZuordnung(self.cfg)
        self.fotmob = FotMob(self.cfg, self.chrome)
        self.oddsportal = Oddsportal(self.cfg, self.chrome, self.teams)
        self.tipico = TipicoAusfuehrung(self.cfg, self.db, self.chrome, self.notaus, self.teams)
        self.analyse = Analyse(self.cfg, self.db, self.chrome, self.notaus, self.fotmob, self.oddsportal, self.tipico,
                               self.teams)
        self.zeitplan = Zeitplan(self)
        self.autopilot = Autopilot(self)
        self.vorbereitung = Vorbereitung(self)
        self.fruehquoten = Fruehquoten(self)
        self.bruecke = ki.bruecke(self.cfg)
        self.ki_status: dict = {"laeuft": False, "fehler": "noch nicht geprüft", "anbieter": {}}
        self._laufende_wetten: set[int] = set()
        self.login_status: dict[str, dict] = {s: {"ok": None, "grund": "noch nicht geprüft"} for s in SEITEN}
        self.kontostand: float | None = None
        self.status_zeit: str | None = None
        self._status_lock = asyncio.Lock()

    # -- Start / Wiederherstellung -----------------------------------------------------
    def wiederherstellen(self) -> None:
        """9.2: Absturz während einer Wette -> beim Neustart nie blind erneut setzen.
        „uebermittlung“ (Platzierungsklick war begonnen) -> unklar, Spiel bleibt gesperrt.
        „laeuft“ (Altstatus früherer Versionen, auch nach dem Klick möglich) -> vorsichtshalber unklar.
        „vorbereitung“ (Wettschein wurde nur vorbereitet, kein Klick) -> nicht platziert."""
        for w in self.db.wetten_mit_status("laeuft"):
            self.db.setze_wette(w["id"], status="unklar",
                                grund="Ausführung einer früheren App-Version wurde unterbrochen – Ausgang offen: in "
                                      "„Meine Wetten“ anhand der Wett-ID prüfen, nie blind erneut setzen")
            self.db.protokoll("start", f"Wette #{w['id']} (Altstatus „laeuft“) nach Neustart auf „unklar“ gesetzt",
                              stufe="warnung", spiel_id=w["spiel_id"], wette_id=w["id"])
        for w in self.db.wetten_mit_status("uebermittlung"):
            self.db.setze_wette(w["id"], status="unklar",
                                grund="App wurde während der Übermittlung beendet – Ausgang offen: in „Meine Wetten“ "
                                      "anhand der Wett-ID prüfen, nie blind erneut setzen")
            self.db.protokoll("start", f"Wette #{w['id']} nach Neustart auf „unklar“ gesetzt (Übermittlung begonnen)",
                              stufe="warnung", spiel_id=w["spiel_id"], wette_id=w["id"])
        for w in self.db.wetten_mit_status("vorbereitung"):
            self.db.setze_wette(w["id"], status="nicht_platziert",
                                grund="App wurde vor der Übermittlung beendet – nicht übermittelt")
            self.db.protokoll("start", f"Wette #{w['id']} nach Neustart: vor der Übermittlung abgebrochen",
                              stufe="warnung", spiel_id=w["spiel_id"], wette_id=w["id"])

    def nachberechnen(self) -> int:
        """Beim Start: platzierte Wetten mit vorhandenem Endstand, die noch nicht abgerechnet sind
        (z. B. nachträglich geklärte), abrechnen."""
        n = 0
        for s in self.db.alle("SELECT DISTINCT w.spiel_id FROM wetten w JOIN spiele s ON s.id = w.spiel_id "
                              "WHERE w.status='platziert' AND w.gewinn IS NULL AND s.ergebnis IS NOT NULL"):
            n += self.zeitplan.abrechnen(s["spiel_id"])
        if n:
            self.db.protokoll("start", f"{n} Wette(n) nachträglich abgerechnet")
        kombibuch.abrechnen(self.db, self.cfg.f("wettfenster.min_minuten_vor_anpfiff"))
        return n

    async def start(self) -> None:
        self.wiederherstellen()
        self.nachberechnen()
        for w in self.db.wetten_mit_status("bestaetigt"):
            self.db.setze_wette(w["id"], status="rueckfrage", grund="App wurde neu gestartet – bitte erneut bestätigen")
        fortsetzen = self.analyse.vorbereiten_modellwechsel()
        for s in self.db.alle(f"SELECT id FROM spiele WHERE analyse_status IN ({','.join('?' * len(LAUFEND))})", LAUFEND):
            self.db.setze_spiel(s["id"], analyse_status="abgebrochen", hinweis="App wurde neu gestartet – Analyse fortsetzen")
        if self.db.zustand("probelauf_erststart_gesetzt") is None:
            # [PROBELAUF] beim ersten Start an
            if not self.cfg.e("probelauf"):
                self.cfg.speichern({"probelauf": True})
            self.db.setze_zustand("probelauf_erststart_gesetzt", True)
        self.zeitplan.starten()
        self.vorbereitung.starten()
        if not self.vorbereitung.aktiv:
            self.notaus.starte(self.chrome.verbinden(), name="chrome")
            if any(self.cfg.e(f"adapter.{m}") == "lokal" for m in MODELLE):
                self.notaus.starte(self._bruecke_starten(), name="ki")
        self.analyse.starte(fortsetzen)

    async def _bruecke_starten(self) -> None:
        try:
            await self.bruecke.starten()
            self.ki_status = await self.bruecke.status()
        except ki.KIFehler as ex:
            self.ki_status = {"laeuft": False, "fehler": str(ex), "anbieter": {}}
            self.db.protokoll("ki", f"KI-Brücke: {ex}", stufe="fehler")

    async def stopp(self) -> None:
        await self.notaus.ausloesen("Server beendet")
        self.bruecke.stoppen()
        await self.chrome.trennen()

    # -- Status (Start-Bildschirm) --------------------------------------------------------
    @property
    def tipico_ausfuehrung(self) -> bool:
        """Hauptschalter: Darf die App bei Tipico Wettscheine ausfüllen, setzen und die Anmeldung prüfen?
        Aus = nur Quoten lesen; der Autopilot schreibt seine Tipps auf Papier mit."""
        return self.cfg.e("tipico_ausfuehrung", True) is not False

    def _tipico_still(self) -> None:
        """Bei ausgeschalteter Ausführung keine Anmelde-Hinweise zu Tipico."""
        if not self.tipico_ausfuehrung:
            self.login_status["Tipico"] = {"ok": None, "grund": "Ausführung aus – nur Quoten lesen"}
            self.tipico.wartet_auf_nutzer = None

    def status(self) -> dict:
        st = limit_status(self.db, self.cfg)
        unklar = self.db.wetten_mit_status("unklar")
        self._tipico_still()
        return {
            "zeit": jetzt_utc(),
            "chrome": {"verbunden": self.chrome.verbunden, "fehler": self.chrome.letzter_fehler,
                       "anleitung": None if self.chrome.verbunden else ANLEITUNG, "tabs": self.chrome.offene_tabs},
            "login": self.login_status,
            "login_hinweise": {**self.analyse.login_probleme,
                               **({"Tipico": self.tipico.wartet_auf_nutzer} if self.tipico.wartet_auf_nutzer else {})},
            "modell_limits": self.analyse.limit_modelle,
            "kontostand": self.kontostand,
            "status_zeit": self.status_zeit,
            "limits": {**st.als_dict(),
                       "max_tageseinsatz": self.cfg.f("grenzen.max_tageseinsatz"),
                       "tagesverlustlimit": self.cfg.f("grenzen.tagesverlustlimit"),
                       "wochenverlustlimit": self.cfg.f("grenzen.wochenverlustlimit"),
                       "tagesverlust_rest": round(max(0.0, self.cfg.f("grenzen.tagesverlustlimit") + min(0.0, st.tagesergebnis)), 2),
                       "wochenverlust_rest": round(max(0.0, self.cfg.f("grenzen.wochenverlustlimit") + min(0.0, st.wochenergebnis)), 2)},
            "probelauf": bool(self.cfg.e("probelauf")),
            "notaus": {"aktiv": self.notaus.aktiv, "grund": self.notaus.grund},
            "aufgaben": self.notaus.laufende_aufgaben,
            "zeitplan": {"aktiv": self.zeitplan.aktiv, "letzter_takt": self.zeitplan.letzter_takt,
                         "vorlauf": self.cfg.f("ablauf.aufstellung_pruefen_ab_min"),
                         "intervall": self.cfg.f("ablauf.aufstellung_intervall_min"),
                         "fenster_ende": self.cfg.f("wettfenster.ende_minuten_vor_anpfiff")},
            "vorbereitung": {"aktiv": self.vorbereitung.aktiv, "meldung": self.vorbereitung.letzte_meldung},
            "heute": zeit.heute_lokal().isoformat(),
            "spieltage": self.db.alle("SELECT datum, COUNT(*) AS anzahl FROM spiele GROUP BY datum ORDER BY datum DESC LIMIT 14"),
            "erststart_hinweise": not bool(self.db.zustand("erststart_bestaetigt")),
            "unklare_wetten": len(unklar),
            "rueckfragen": len(self.db.wetten_mit_status("rueckfrage")),
            "wettzettel": len(self.db.wetten_mit_status("entwurf")),
            "laufende_wetten": len(self._laufende_wetten),
            "spieltag": self.db.zustand("spieltag"),
            "adapter": {m: self.cfg.e(f"adapter.{m}") for m in MODELLE},
            "ki": self._ki_uebersicht(),
            "autopilot": {"aktiv": self.autopilot.aktiv, "modus": self.cfg.e("autopilot.modus"),
                          "einsatz": self.cfg.e("autopilot.einsatz"),
                          "analyse_minuten": self.cfg.e("autopilot.analyse_minuten_vor_anpfiff"),
                          "letzte_meldung": self.autopilot.letzte_meldung},
        }

    def _ki_uebersicht(self) -> dict:
        """Anbieter, Login-Art, Modell, Stufe und Status je Analyst – für Start-Bildschirm und Einstellungen."""
        aus = {"laeuft": self.ki_status.get("laeuft"), "fehler": self.ki_status.get("fehler"), "modelle": {}}
        for m in MODELLE:
            p = ki.ANBIETER[m]
            st = (self.ki_status.get("anbieter") or {}).get(p) or {}
            mdl, eff = self.bruecke.modell(m)
            aus["modelle"][m] = {"adapter": self.cfg.e(f"adapter.{m}"), "anbieter": p, "login": ki.LOGIN_NAME[p],
                                 "modell": mdl, "effort": eff, "ok": st.get("ok"), "detail": st.get("detail")}
        return aus

    def denken(self, spiel_id: str) -> dict:
        """Live-Denktext der Analysten für ein Spiel."""
        import time as _t
        jetzt = _t.time()
        return {m: {**DENKEN[(spiel_id, m)], "alter_s": round(jetzt - DENKEN[(spiel_id, m)]["zeit"]),
                    "seit_s": round(jetzt - DENKEN[(spiel_id, m)]["start"]) if DENKEN[(spiel_id, m)].get("start") else None}
                for m in MODELLE if (spiel_id, m) in DENKEN}

    async def login_pruefen(self) -> dict:
        """Prüft je Seite, ob der Nutzer eingeloggt ist (öffnet nur neue, leere
        Chat-Seiten – es wird nichts gesendet und kein Chat angelegt)."""
        async with self._status_lock:
            self.notaus.pruefen()
            lokal = [m for m in MODELLE if self.cfg.e(f"adapter.{m}") == "lokal"]
            if lokal:
                # Lokale Logins über die KI-Brücke – öffnet keine Tabs und keine Fenster
                self.ki_status = await self.bruecke.status()
                for m in lokal:
                    st = (self.ki_status.get("anbieter") or {}).get(ki.ANBIETER[m]) or {}
                    if not self.ki_status.get("laeuft"):
                        self.login_status[m] = {"ok": False, "grund": self.ki_status.get("fehler") or "KI-Brücke läuft nicht"}
                    else:
                        self.login_status[m] = {"ok": bool(st.get("ok")),
                                                "grund": f"{ki.LOGIN_NAME[ki.ANBIETER[m]]}: {st.get('detail') or ''}".strip(": ")}
            if not await self.chrome.verbinden():
                for m in MODELLE:
                    if self.cfg.e(f"adapter.{m}") == "browser":
                        self.login_status[m] = {"ok": False, "grund": "Chrome nicht verbunden"}
                self.login_status["Tipico"] = {"ok": False, "grund": "Chrome nicht verbunden"}
                self.kontostand = None
                self._tipico_still()
            else:
                async def modell(m: str):
                    if self.cfg.e(f"adapter.{m}") == "lokal":
                        return
                    if self.cfg.e(f"adapter.{m}") == "api":
                        ad = erzeuge_adapter(m, self.cfg, self.chrome, self.db, self.notaus)
                        try:
                            await ad.oeffnen("status")
                            self.login_status[m] = {"ok": True, "grund": f"API ({ad.modellname_ui})"}
                        except AdapterFehler as af:
                            self.login_status[m] = {"ok": False, "grund": af.grund}
                        return
                    ad = erzeuge_adapter(m, self.cfg, self.chrome, self.db, self.notaus)
                    tab = self.chrome.vorhandener_tab(self.cfg.sel(f"chat.{m}.seite", ""))
                    if tab is not None:
                        # vorhandenen Tab nur ansehen – kein neuer Tab, kein Fokuswechsel
                        try:
                            name = await ad.status_im_tab(tab)
                            self.login_status[m] = {"ok": True, "grund": name or "eingeloggt"}
                            self.analyse.login_probleme.pop(m, None)
                        except AdapterFehler as af:
                            self.login_status[m] = {"ok": False, "grund": af.grund}
                        except Exception as ex:  # noqa: BLE001
                            self.login_status[m] = {"ok": False, "grund": f"{type(ex).__name__}"}
                        return
                    try:
                        await ad.oeffnen("status")
                        self.login_status[m] = {"ok": True, "grund": ad.modellname_ui or "eingeloggt"}
                        self.analyse.login_probleme.pop(m, None)
                    except AdapterFehler as af:
                        self.login_status[m] = {"ok": False, "grund": af.grund}
                    except Exception as ex:  # noqa: BLE001
                        self.login_status[m] = {"ok": False, "grund": f"{type(ex).__name__}"}
                    finally:
                        await ad.schliessen()

                await asyncio.gather(*(modell(m) for m in MODELLE))
                try:
                    if not self.tipico_ausfuehrung:
                        raise _TipicoAus
                    t = await self.tipico.status(anmelden=self.vorbereitung.anmeldung_erlaubt)
                    self.kontostand = t.get("kontostand")
                    self.login_status["Tipico"] = {"ok": bool(t.get("eingeloggt")),
                                                   "grund": t.get("grund") or ("eingeloggt" if t.get("eingeloggt")
                                                                               else "Bitte bei tipico.de neu einloggen")}
                    if t.get("eingeloggt"):
                        self.tipico.wartet_auf_nutzer = None
                except NotAusAktiv:
                    raise
                except _TipicoAus:
                    self.kontostand = None
                    self._tipico_still()
                except Exception as ex:  # noqa: BLE001
                    self.kontostand = None
                    self.login_status["Tipico"] = {"ok": False, "grund": f"Sitzung nicht prüfbar ({type(ex).__name__})"}
            try:
                async with httpx.AsyncClient(headers={"User-Agent": UA}, timeout=15, follow_redirects=True) as c:
                    r = await c.get(self.cfg.sel("fotmob.basis_url"))
                    self.login_status["FotMob"] = {"ok": r.status_code < 400, "grund": f"erreichbar (HTTP {r.status_code})"}
            except Exception as ex:  # noqa: BLE001
                self.login_status["FotMob"] = {"ok": False, "grund": f"nicht erreichbar ({type(ex).__name__})"}
            self.status_zeit = jetzt_utc()
            return self.login_status

    # -- Spieltag ----------------------------------------------------------------------------------
    async def spieltag_laden(self, datum: date) -> list[dict]:
        self.notaus.pruefen()
        await self.analyse.spieltag_laden(datum)
        return self.spieltag(datum.isoformat())

    def _fortschritt(self, spiel_id: str, kalt: bool) -> dict:
        runden = self.db.runden_von(spiel_id)
        reihen = ("1+4", "2+3", "4") if kalt else ("1", "2", "3", "4")
        out = {}
        for r in reihen:
            st = {x["modell"]: x["status"] for x in runden if x["runde"] == r}
            out[r] = {m: st.get(m) for m in MODELLE}
        return out

    def spieltag(self, datum: str | None = None) -> list[dict]:
        datum = datum or self.db.zustand("spieltag") or zeit.heute_lokal().isoformat()
        aus = []
        start_fenster = self.cfg.f("wettfenster.start_minuten_vor_anpfiff")
        opts_je_liga: dict[str, dict] = {}
        knapp_ab = float(self.cfg.e("regeln.knapp_ab_edge", 0.0) or 0.0)
        for s in self.db.spiele_am(datum):
            b = self.db.letzte_bewertung(s["id"])
            if b is None and s["analyse_status"] != "neu":
                try:
                    ampel.bewerte(self.db, self.cfg, s["id"])
                    b = self.db.letzte_bewertung(s["id"])
                except Exception:  # noqa: BLE001
                    b = None
            d = b["daten"] if b else {}
            bis = zeit.minuten_bis(s["anpfiff"])
            aus.append({
                **s,
                "anpfiff_text": zeit.uhrzeit_text(s["anpfiff"]),
                "minuten_bis_anpfiff": round(bis, 1),
                "minuten_bis_fenster": round(bis - start_fenster, 1),
                "laeuft": self.analyse.laeuft(s["id"]),
                "letzte_pruefung": self.zeitplan.letzte_pruefung.get(s["id"]),
                "tipico": d.get("tipico"),
                "mindestquote": d.get("mindestquote"),
                "entwurf": bool(self.db.wert("SELECT 1 FROM wetten WHERE spiel_id=? AND status='entwurf'", (s["id"],))),
                "fortschritt": self._fortschritt(s["id"], bool(s["kaltstart"])),
                "konsens": d.get("konsens"),
                "bester_tipp": d.get("bester_tipp"),
                "bester_edge": d.get("bester_edge"),
                "empfehlung": d.get("empfehlung"),
                "prognose": tipps.prognose(d, **opts_je_liga.setdefault(s["liga"], tipps.optionen(self.db, self.cfg, s["liga"]))),
                "ampel": b["ampel"] if b else ("gelb" if s["analyse_status"] != "neu" else None),
                "code": b["code"] if b else None,
                "grund": b["grund"] if b else ("Analyse noch nicht gestartet" if s["analyse_status"] == "neu" else None),
                "anzeige": ampel.anzeige(b["ampel"], b["code"], {**d, "grund": b["grund"]}, knapp_ab) if b else None,
                "bewegung": self.db.zustand(f"bewegung:{s['id']}"),
                "fruehquoten": self.db.wert("SELECT COUNT(*) FROM quoten WHERE spiel_id=? AND anlass='frueh'", (s["id"],)) or 0,
            })
        return aus

    def tipps(self, datum: str | None = None) -> dict:
        """Prognose-Tipp für jedes analysierte Spiel und Kombi-Vorschläge (nur Anzeige, setzt nichts)."""
        datum = datum or self.db.zustand("spieltag") or zeit.heute_lokal().isoformat()
        spiele = self.spieltag(datum)
        grenze = self.cfg.f("wettfenster.min_minuten_vor_anpfiff")
        for s in spiele:
            pg = s.get("prognose")
            if pg:
                pg["trend"] = tipps.quoten_trend(
                    self.db.alle("SELECT * FROM quoten WHERE spiel_id=? AND art='tipico' ORDER BY zeit, id", (s["id"],)),
                    self.db.alle("SELECT * FROM quoten WHERE spiel_id=? AND art='referenz' ORDER BY zeit, id", (s["id"],)),
                    pg["tipp"])
        offen = [s for s in spiele if s["minuten_bis_anpfiff"] > grenze]
        vorschlaege = tipps.kombis(offen)
        kombibuch.merken(self.db, datum, vorschlaege, grenze)
        return {
            "datum": datum,
            "spiele": spiele,
            "kombis": vorschlaege,
            "papier_kombis": kombibuch.liste(self.db, 20),
            "papier_bilanz": kombibuch.bilanz(self.db),
            "standardeinsatz": self.cfg.f("grenzen.standardeinsatz"),
            "max_einsatz": self.cfg.f("grenzen.max_einsatz"),
            "modell_gewicht": tipps.optionen(self.db, self.cfg)["modell_gewicht"],
        }

    def taegliche_pflege(self) -> None:
        """Einmal am Tag: Datenbank sichern und (im Hintergrund) die Spielzeiten für Elo und Ligaprofil auffrischen."""
        sicherung.taeglich(self.db)
        heute = zeit.heute_lokal().isoformat()
        if (not self.cfg.e("zusatzdaten.historie_auffrischen", True) or self.db.zustand("historie_datum") == heute
                or getattr(self, "_historie_aufgabe", None)):
            return

        def auffrischen() -> None:
            for liga in (self.cfg.sel("historie.ligen") or {}):
                try:
                    historie.lade(self.cfg, liga)
                except Exception as ex:  # noqa: BLE001
                    log.info("Historie %s nicht aufgefrischt: %s", liga, ex)

        async def lauf() -> None:
            try:
                await asyncio.to_thread(auffrischen)
                self.db.setze_zustand("historie_datum", heute)
            finally:
                self._historie_aufgabe = None

        try:
            self._historie_aufgabe = asyncio.get_running_loop().create_task(lauf())
        except RuntimeError:
            self._historie_aufgabe = None

    def sicherungen(self) -> dict:
        return {"liste": sicherung.liste(), "letzte": self.db.zustand("sicherung_datum"), "ordner": str(sicherung.ORDNER)}

    def sicherung_anlegen(self) -> dict:
        return sicherung.sichern(self.db, zusatz="manuell")

    def sicherung_wiederherstellen(self, name: str) -> dict:
        if self.analyse.aufgaben and any(not t.done() for t in self.analyse.aufgaben.values()):
            raise AppFehler("Während Analysen laufen, kann keine Sicherung zurückgespielt werden.")
        try:
            return sicherung.wiederherstellen(self.db, name)
        except FileNotFoundError:
            raise AppFehler("Sicherung nicht gefunden", 404)
        except ValueError as ex:
            raise AppFehler(str(ex))

    def kombis_merken(self) -> None:
        """Zeitplan: Kombi-Vorschläge der kommenden Spieltage als Papier-Kombis mitschreiben."""
        tage = {s["datum"] for s in self.db.alle("SELECT datum, anpfiff FROM spiele WHERE analyse_status != 'neu'")
                if -5 < zeit.minuten_bis(s["anpfiff"]) <= 60 * 48}
        for d in sorted(tage):
            self.tipps(d)

    def auswahl_setzen(self, spiel_id: str, ausgewaehlt: bool) -> None:
        self.db.setze_spiel(spiel_id, ausgewaehlt=1 if ausgewaehlt else 0)

    def analyse_starten(self, spiel_ids: list[str] | None = None) -> list[str]:
        self.notaus.pruefen()
        if spiel_ids is None:
            datum = self.db.zustand("spieltag") or zeit.heute_lokal().isoformat()
            spiel_ids = [s["id"] for s in self.db.spiele_am(datum) if s["ausgewaehlt"]]
        # nach Anpfiff sortiert: nähere Spiele zuerst
        spiele = sorted((self.db.spiel(i) for i in spiel_ids), key=lambda s: s["anpfiff"])
        return self.analyse.starte([s["id"] for s in spiele if s and zeit.minuten_bis(s["anpfiff"]) > 0])

    def spiel_detail(self, spiel_id: str) -> dict:
        s = self.db.spiel(spiel_id)
        if s is None:
            raise AppFehler("Spiel nicht gefunden", 404)
        bew = ampel.bewerte(self.db, self.cfg, spiel_id) if s["analyse_status"] != "neu" else None
        runden = self.db.runden_von(spiel_id)
        chats = {c["modell"]: c for c in self.db.alle("SELECT * FROM chats WHERE spiel_id=?", (spiel_id,))}
        pakete = self.db.alle("SELECT art, text, zeit FROM datenpakete WHERE spiel_id=? ORDER BY id", (spiel_id,))
        roh = self.db.wert("SELECT json FROM datenpakete WHERE spiel_id=? ORDER BY id DESC LIMIT 1", (spiel_id,))
        try:
            elf = json.loads(roh or "{}").get("aufstellung")
        except (ValueError, AttributeError):
            elf = None
        # Voraussichtliche Elf nur mit bekannter Quelle (FotMob-Prognose oder Kicker)
        if not isinstance(elf, dict) or (not elf.get("offiziell") and elf.get("quelle") not in ("kicker.de", "fotmob.com")):
            elf = None
        quoten = self.db.alle("SELECT * FROM quoten WHERE spiel_id=? ORDER BY zeit DESC, id DESC LIMIT 40", (spiel_id,))
        wetten = self.db.alle("SELECT * FROM wetten WHERE spiel_id=? ORDER BY id DESC", (spiel_id,))
        prot = self.db.alle("SELECT * FROM protokoll WHERE spiel_id=? ORDER BY id DESC LIMIT 80", (spiel_id,))
        wetten, prot = self._ohne_anmeldehinweise(wetten, prot)
        return {"spiel": {**s, "anpfiff_text": zeit.uhrzeit_text(s["anpfiff"])}, "bewertung": bew, "runden": runden,
                "letzte_pruefung": self.zeitplan.letzte_pruefung.get(spiel_id), "aufstellung": elf,
                "chats": chats, "pakete": pakete, "quoten": quoten, "wetten": wetten, "protokoll": prot,
                "laeuft": self.analyse.laeuft(spiel_id), "fortschritt": self._fortschritt(spiel_id, bool(s["kaltstart"])),
                "regel_texte": ampel.REGEL_TEXT, "verlauf": self.verlauf(spiel_id),
                "bewegung": self.db.zustand(f"bewegung:{spiel_id}"),
                "nachbetrachtung": nachbetrachtung.fuer_spiel(self.db, spiel_id),
                "rueckblick": [n for t in (s["heim"], s["auswaerts"])
                               for n in nachbetrachtung.fuer_team(self.db, t, s["anpfiff"], 2)]}

    def verlauf(self, spiel_id: str) -> dict:
        """Wie sich die Einschätzung von Runde zu Runde und die Quoten bis zum Anpfiff bewegt haben."""
        reihenfolge = ["1", "1+4", "2", "2+3", "3", "4"]
        gewichte = {m: float(self.cfg.e(f"konsens.gewichte.{m}", 1.0) or 0.0) for m in MODELLE}
        je_runde: dict[str, dict[str, dict]] = {}
        for r in self.db.runden_von(spiel_id):
            if r["modell"] in MODELLE and r["status"] == "fertig" and r["gueltig"] and r["datenblock"]:
                try:
                    je_runde.setdefault(r["runde"], {})[r["modell"]] = ampel._anteile(json.loads(r["datenblock"]))  # noqa: SLF001
                except (KeyError, TypeError, ValueError, ZeroDivisionError):
                    continue
        runden = []
        for rd in sorted(je_runde, key=lambda x: reihenfolge.index(x) if x in reihenfolge else 99):
            m = je_runde[rd]
            g = {k: gewichte.get(k, 0.0) for k in m}
            summe = sum(g.values()) or float(len(m))
            konsens = {a: sum((g[k] if sum(g.values()) else 1.0) * m[k][a] for k in m) / summe for a in R.AUSGAENGE}
            runden.append({"runde": rd, "modelle": m, "konsens": konsens})
        quoten = {"tipico": [], "fair": []}
        for q in self.db.alle("SELECT * FROM quoten WHERE spiel_id=? ORDER BY zeit, id", (spiel_id,)):
            if q["q1"] is None:
                continue
            werte = {"1": q["q1"], "X": q["qx"], "2": q["q2"]}
            if q["art"] == "tipico":
                quoten["tipico"].append({"zeit": q["zeit"], "anlass": q["anlass"], **werte})
            else:
                try:
                    quoten["fair"].append({"zeit": q["zeit"], "anlass": q["anlass"], "anbieter": q["anbieter"],
                                           **R.faire_wahrscheinlichkeiten(werte)})
                except (TypeError, ValueError, ZeroDivisionError):
                    continue
        return {"runden": runden, "quoten": quoten}

    async def team(self, name: str) -> dict:
        """Teamseite: Tabelle und Form (FotMob), Elo, Belastung, alle analysierten Spiele und die Trefferquote der Tipps."""
        spiele = self.db.alle("SELECT * FROM spiele WHERE heim=? OR auswaerts=? ORDER BY anpfiff DESC", (name, name))
        if not spiele:
            raise AppFehler("Zu diesem Team gibt es noch keine Spiele", 404)
        liga = spiele[0]["liga"]
        zeilen, treffer, mit_erg, abw_kons, abw_modell = [], 0, 0, [], []
        naechstes = None
        for s in spiele:
            heim = s["heim"] == name
            b = self._bewertung(s) if s["analyse_status"] != "neu" else None
            d = b["daten"] if b else {}
            pg = d.get("prognose") or {}
            team_ausgang = "1" if heim else "2"
            kons, fair = d.get("konsens") or {}, d.get("fair") or {}
            mp = (d.get("modell") or {}).get("p") or {}
            if kons.get(team_ausgang) is not None and fair.get(team_ausgang) is not None:
                abw_kons.append(float(kons[team_ausgang]) - float(fair[team_ausgang]))
            if mp.get(team_ausgang) is not None and fair.get(team_ausgang) is not None:
                abw_modell.append(float(mp[team_ausgang]) - float(fair[team_ausgang]))
            getroffen = None
            if s["ergebnis"] and pg.get("tipp"):
                getroffen = pg["tipp"] == s["ergebnis"]
                mit_erg += 1
                treffer += getroffen
            if s["ergebnis"] is None and zeit.minuten_bis(s["anpfiff"]) > 0:
                naechstes = s
            zeilen.append({"id": s["id"], "datum": s["datum"], "anpfiff": s["anpfiff"], "liga": s["liga"], "heim": heim,
                           "gegner": s["auswaerts"] if heim else s["heim"], "endstand":
                           f"{s['tore_heim']}:{s['tore_auswaerts']}" if s["tore_heim"] is not None else None,
                           "ergebnis": s["ergebnis"], "team_ergebnis": None if not s["ergebnis"] else
                           ("S" if s["ergebnis"] == team_ausgang else "U" if s["ergebnis"] == "X" else "N"),
                           "tipp": pg.get("tipp"), "stufe": pg.get("stufe"), "getroffen": getroffen,
                           "p_team": kons.get(team_ausgang), "fair_team": fair.get(team_ausgang),
                           "anzeige": ampel.anzeige(b["ampel"], b["code"], {**d, "grund": b["grund"]},
                                                    float(self.cfg.e("regeln.knapp_ab_edge", 0.0) or 0.0)) if b else None})
        tabelle = None
        try:
            tab = self.fotmob.tabelle(await self.fotmob.liga(liga))
            row = next((r for r in (tab.get("all") or {}).values() if self.teams.gleich(str(r.get("name", "")), name)), None)
            if row:
                tid = str(row.get("id"))
                form = [{"S": "S", "W": "S", "D": "U", "L": "N"}.get(f.get("resultString"), "?")
                        for f in (tab.get("teamForm") or {}).get(tid) or []]
                xg = (tab.get("xg") or {}).get(tid) or {}
                tabelle = {"platz": row.get("idx"), "punkte": row.get("pts"), "spiele": row.get("played"),
                           "tore": row.get("scoresStr"), "tordifferenz": row.get("goalConDiff"), "form": form,
                           "xg": xg.get("xg"), "xga": xg.get("xgConceded"), "team_id": tid, "teams": len(tab.get("all") or {})}
        except Exception as ex:  # noqa: BLE001
            log.info("Teamseite: Tabelle nicht lesbar: %s", ex)
        elo_wert = None
        st = historie.elo_stand(self.cfg, liga)
        if st:
            rang = sorted(st["wertung"].items(), key=lambda kv: kv[1], reverse=True)
            for i, (t, w) in enumerate(rang, 1):
                if self.teams.gleich(t, name):
                    elo_wert = {"wert": w, "rang": i, "teams": len(rang)}
                    break
        belastung = None
        if naechstes:
            paket = ampel._paket_json(self.db, naechstes["id"])  # noqa: SLF001
            belastung = (paket.get("belastung") or {}).get("heim" if naechstes["heim"] == name else "auswaerts")
        return {"name": name, "liga": liga, "tabelle": tabelle, "elo": elo_wert, "belastung": belastung,
                "naechstes": {"id": naechstes["id"], "gegner": naechstes["auswaerts"] if naechstes["heim"] == name else naechstes["heim"],
                              "anpfiff": naechstes["anpfiff"], "heim": naechstes["heim"] == name} if naechstes else None,
                "spiele": zeilen, "tipps": {"mit_ergebnis": mit_erg, "getroffen": treffer,
                                            "trefferquote": treffer / mit_erg if mit_erg else None},
                "abweichung": {"analysten": R.mittel(abw_kons), "modell": R.mittel(abw_modell), "spiele": len(abw_kons)}}

    def tagesbericht(self) -> dict:
        """Morgenkarte: heute geplante Spiele, gestrige Bilanz, KI-Läufe und Warnungen."""
        heute = zeit.heute_lokal()
        gestern = (heute - timedelta(days=1)).isoformat()
        h = heute.isoformat()
        spiele_heute = self.db.spiele_am(h)
        je_liga: dict[str, int] = {}
        for s in spiele_heute:
            je_liga[s["liga"]] = je_liga.get(s["liga"], 0) + 1
        offen = [s for s in spiele_heute if s["analyse_status"] == "neu" and s["ausgewaehlt"]]
        kommende = sorted((s for s in spiele_heute if zeit.minuten_bis(s["anpfiff"]) > 0), key=lambda s: s["anpfiff"])
        plan = None
        k = getattr(self, "_kalender_cache", None)
        if k:
            tag = (k[2] or {}).get(h) or {}
            plan = sum(v["anzahl"] for v in tag.values())
        # Gestern
        g_spiele = self.db.spiele_am(gestern)
        tipps_g = []
        for s in g_spiele:
            b = self._bewertung(s)
            pg = (b["daten"].get("prognose") if b else None) or {}
            if s["ergebnis"] and pg.get("tipp"):
                tipps_g.append(pg["tipp"] == s["ergebnis"])
        wetten_g = self.db.alle("SELECT w.* FROM wetten w JOIN spiele s ON s.id=w.spiel_id WHERE s.datum=? AND w.probelauf=0 "
                                "AND w.status='platziert'", (gestern,))
        kombis_g = self.db.alle("SELECT status, gewinn_voll FROM papier_kombis WHERE datum=? AND status != 'offen'", (gestern,))
        ki = auswertung.ki_laufzeit(self.db, von=gestern, bis=h)
        warnungen = []
        unklar = len(self.db.wetten_mit_status("unklar"))
        if unklar:
            warnungen.append(f"{unklar} Wette(n) mit unklarem Ausgang – unter Ausführung prüfen")
        st = limit_status(self.db, self.cfg)
        if st.gesperrt:
            warnungen.append(f"Limit greift: {st.grund}")
        letzte_sicherung = max([x["datum"] for x in sicherung.liste()] + [self.db.zustand("sicherung_datum") or ""]) or None
        if letzte_sicherung not in (h, gestern):
            warnungen.append("Seit mehr als einem Tag keine Datenbank-Sicherung")
        fehl = [m for m in ki["modelle"] if m["fehlgeschlagen"]]
        for m in fehl:
            warnungen.append(f"{m['name']}: {m['fehlgeschlagen']} fehlgeschlagene Runde(n) seit gestern"
                             + (f", davon {m['limit']} wegen Limit" if m["limit"] else ""))
        if not self.chrome.verbunden:
            warnungen.append("Chrome ist nicht verbunden")
        tl = self.login_status.get("Tipico") or {}
        if tl.get("ok") is False and self.tipico_ausfuehrung:
            warnungen.append(f"Tipico: nicht angemeldet ({tl.get('grund') or 'bitte im Wettsyndikat-Chrome anmelden'})")
        warn_prot = self.db.wert("SELECT COUNT(*) FROM protokoll WHERE stufe='warnung' AND zeit >= ?",
                                 (zeit.iso(zeit.jetzt() - timedelta(hours=24)),)) or 0
        bewegt = []
        for s in self.db.alle("SELECT * FROM spiele WHERE ergebnis IS NULL AND datum >= ?", (h,)):
            b_ = self.db.zustand(f"bewegung:{s['id']}")
            if b_ and _std_alt(b_.get("zeit")) <= 24 and zeit.minuten_bis(s["anpfiff"]) > 0:
                bewegt.append(f"{s['heim']} – {s['auswaerts']} ({R.AUSGANG_NAME[b_['ausgang']]} {b_['pp']:+.1f} Pp)")
        if bewegt:
            warnungen.append("Starke Quotenbewegung seit der ersten Quote: " + "; ".join(bewegt[:4])
                             + (f" und {len(bewegt) - 4} weitere" if len(bewegt) > 4 else ""))
        selbsttest = self.db.zustand("tipico_selbsttest")
        if selbsttest and any(not x.get("ok") for x in selbsttest.get("ligen", [])):
            warnungen.append("Tipico-Selbsttest: " + ", ".join(x["liga"] for x in selbsttest["ligen"] if not x.get("ok"))
                             + " nicht in Ordnung")
        return {
            "datum": h,
            "heute": {"spiele": len(spiele_heute), "geplant": plan, "je_liga": je_liga, "noch_offen": len(offen),
                      "naechster_anpfiff": kommende[0]["anpfiff"] if kommende else None,
                      "naechstes_spiel": f"{kommende[0]['heim']} – {kommende[0]['auswaerts']}" if kommende else None},
            "gestern": {"datum": gestern, "spiele": len(g_spiele), "tipps": len(tipps_g), "tipps_getroffen": sum(tipps_g),
                        "wetten": len(wetten_g), "gewinn": round(sum(float(w["gewinn"] or 0) for w in wetten_g), 2),
                        "kombis": len(kombis_g), "kombis_gewonnen": sum(1 for x in kombis_g if x["status"] == "gewonnen"),
                        "kombis_gewinn": round(sum(float(x["gewinn_voll"] or 0) for x in kombis_g), 2)},
            "ki": {"laeufe": ki["laeufe"], "modelle": ki["modelle"]},
            "warnungen": warnungen, "warnungen_protokoll": warn_prot,
            "sicherung": letzte_sicherung,
        }

    def _bewertung(self, s: dict) -> dict | None:
        """Letzte gespeicherte Bewertung – bei analysierten Spielen notfalls jetzt berechnet."""
        b = self.db.letzte_bewertung(s["id"])
        if b is None and s["analyse_status"] != "neu":
            try:
                ampel.bewerte(self.db, self.cfg, s["id"])
                b = self.db.letzte_bewertung(s["id"])
            except Exception:  # noqa: BLE001
                b = None
        return b

    async def spieltage_laden(self, von: date, bis: date) -> dict:
        """Mehrere Tage auf einmal laden (z. B. das Wochenende) – nur Tage, an denen laut Spielplan gespielt wird."""
        if bis < von:
            von, bis = bis, von
        if (bis - von).days > 9:
            raise AppFehler("Höchstens zehn Tage auf einmal laden")
        plan = None
        try:
            k = await self.kalender()
            plan = {t["datum"]: t["anzahl"] for t in k["tage"]} if not k.get("fehler") else None
        except Exception:  # noqa: BLE001
            plan = None
        aus = []
        tag = von
        while tag <= bis:
            self.notaus.pruefen()
            d = tag.isoformat()
            if plan is not None and d in plan and not plan[d]:
                aus.append({"datum": d, "anzahl": 0, "uebersprungen": True})
            else:
                try:
                    aus.append({"datum": d, "anzahl": len(await self.spieltag_laden(tag))})
                except (NotAusAktiv, asyncio.CancelledError):
                    raise
                except Exception as ex:  # noqa: BLE001 – ein Tag darf die anderen nicht aufhalten
                    aus.append({"datum": d, "anzahl": 0, "fehler": getattr(ex, "text", None) or str(ex)[:200]})
            tag += timedelta(days=1)
        return {"tage": aus, "gesamt": sum(t["anzahl"] for t in aus)}

    async def tipico_selbsttest(self) -> dict:
        self.notaus.pruefen()
        if not self.chrome.verbunden and not await self.chrome.verbinden():
            raise AppFehler("Chrome ist nicht verbunden – Selbsttest nicht möglich")
        spiele = {}
        for liga in (self.cfg.sel("tipico.liga_urls") or {}):
            spiele[liga] = next((s for s in self.db.alle(
                "SELECT * FROM spiele WHERE liga=? AND ergebnis IS NULL ORDER BY anpfiff", (liga,))
                if zeit.minuten_bis(s["anpfiff"]) > 30), None)
        ligen = await self.tipico.selbsttest(spiele)
        erg = {"zeit": jetzt_utc(), "ligen": ligen, "ok": all(x.get("ok") for x in ligen)}
        self.db.setze_zustand("tipico_selbsttest", erg)
        return erg

    def quoten_manuell(self, spiel_id: str, art: str, q: dict) -> None:
        if art not in ("referenz", "tipico"):
            raise AppFehler("Art muss referenz oder tipico sein")
        try:
            quoten = {a: float(str(q[a]).replace(",", ".")) for a in R.AUSGAENGE}
        except (KeyError, ValueError):
            raise AppFehler("Bitte drei Quoten eingeben (z. B. 2,10)")
        if any(v <= 1.0 for v in quoten.values()):
            raise AppFehler("Quoten müssen größer als 1,00 sein")
        summe = sum(1 / v for v in quoten.values())
        if not 0.95 <= summe <= 1.3:
            raise AppFehler(f"Quoten unplausibel (Summe der Kehrwerte {summe:.2f})")
        self.db.speichere_quoten(spiel_id, art, quoten, anbieter="manuell" if art == "referenz" else "Tipico",
                                 quelle="manuell eingetragen", anlass="manuell")
        self.db.protokoll("analyse", f"{art.capitalize()}-Quote manuell eingetragen", spiel_id=spiel_id)
        s = self.db.spiel(spiel_id)
        if s["analyse_status"] == "warte_quote":
            self.db.setze_spiel(spiel_id, analyse_status="neu", hinweis="Referenzquote manuell eingetragen")
        ampel.bewerte(self.db, self.cfg, spiel_id)

    async def quoten_neu_lesen(self, spiel_id: str) -> dict:
        self.notaus.pruefen()
        s = self.db.spiel(spiel_id)
        await self.analyse.quoten_lesen(s, "update")
        return ampel.bewerte(self.db, self.cfg, spiel_id)

    # -- Wettzettel (3.4) --------------------------------------------------------------------------
    def wettzettel(self) -> dict:
        eintraege = []
        for w in self.db.alle("SELECT * FROM wetten WHERE status='entwurf' ORDER BY id"):
            s = self.db.spiel(w["spiel_id"])
            b = self.db.letzte_bewertung(w["spiel_id"])
            eintraege.append({**w, "spiel": {**s, "anpfiff_text": zeit.uhrzeit_text(s["anpfiff"])},
                              "vorbereitet": self.db.zustand(f"vorgelegt:{s['id']}") == w["id"],
                              "ampel": b["ampel"] if b else None, "grund": b["grund"] if b else None,
                              "mindestquoten": (b["daten"].get("mindestquoten") if b else None),
                              "tipico": (b["daten"].get("tipico") if b else None)})
        st = limit_status(self.db, self.cfg)
        return {"eintraege": eintraege, "limits": st.als_dict(),
                "max_einsatz": self.cfg.f("grenzen.max_einsatz"),
                "standardeinsatz": self.cfg.f("grenzen.standardeinsatz"),
                "max_tageseinsatz": self.cfg.f("grenzen.max_tageseinsatz"),
                "probelauf": bool(self.cfg.e("probelauf"))}

    def wettzettel_hinzufuegen(self, spiel_id: str, tipp: str | None, uebersteuern: bool = False,
                               prognose: bool = False) -> dict:
        s = self.db.spiel(spiel_id)
        if s is None:
            raise AppFehler("Spiel nicht gefunden", 404)
        if self.db.eine("SELECT id FROM wetten WHERE spiel_id=? AND status='entwurf'", (spiel_id,)):
            raise AppFehler("Dieses Spiel liegt schon auf dem Wettzettel (höchstens eine Wette pro Spiel)")
        bew = ampel.bewerte(self.db, self.cfg, spiel_id) if s["analyse_status"] != "neu" else {"ampel": None}
        pg = tipps.prognose(bew, **tipps.optionen(self.db, self.cfg, s["liga"])) if prognose else None
        if prognose and not pg:
            raise AppFehler("Für dieses Spiel liegt noch kein Prognose-Tipp vor")
        if bew.get("ampel") != "gruen" and not uebersteuern and not pg:
            raise AppFehler("Gegen die Empfehlung: Die Ampel ist nicht grün. Wirklich auf den Wettzettel legen?", 409,
                            {"warnung": "gegen_empfehlung", "ampel": bew.get("ampel"), "grund": bew.get("grund")})
        if pg:
            tipp = tipp or pg["tipp"]
        tipp = tipp or bew.get("empfehlung") or bew.get("bester_tipp") or "1"
        mq_alle = bew.get("mindestquoten") or {}
        mq = mq_alle.get(tipp)
        tq_alle = (bew.get("tipico") or {}).get("quoten") or {}
        if pg and not (bew.get("ampel") == "gruen" and tipp == bew.get("empfehlung")) and tq_alle.get(tipp):
            # Prognose-Tipp: Mindestquote knapp unter der aktuellen Tipico-Quote statt Value-Mindestquote
            toleranz = self.cfg.f("autopilot.mindestquote_toleranz")
            mq = max(1.01, R.runden(float(tq_alle[tipp]) * (1 - toleranz), 2))
        if mq is None:
            tq = (bew.get("tipico") or {}).get("quoten") or {}
            mq = tq.get(tipp, 1.01)
        einsatz = self.cfg.f("grenzen.standardeinsatz")
        if pg and pg.get("tipp") == tipp and pg.get("einsatz_vorschlag"):
            try:   # Einsatzvorschlag nach Stärke – immer innerhalb der festen Grenzen
                einsatz = pruefe_einsatz(self.cfg, float(pg["einsatz_vorschlag"]))
            except SperreVerletzt:
                einsatz = self.cfg.f("grenzen.standardeinsatz")
        wid = self.db.ausfuehren(
            "INSERT INTO wetten(spiel_id, tipp, einsatz, mindestquote, mindestquote_empfohlen, zeitpunkt, uebersteuert,"
            " status, probelauf, erstellt) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (spiel_id, tipp, einsatz, mq, mq_alle.get(tipp), "sofort", 1 if bew.get("ampel") != "gruen" else 0,
             "entwurf", 1, jetzt_utc()),
        )
        self.db.protokoll("wettzettel", f"Auf den Wettzettel: {s['heim']} – {s['auswaerts']}, Tipp {tipp}"
                          + (" (Prognose-Tipp)" if pg else " (gegen die Empfehlung)" if bew.get("ampel") != "gruen" else ""), spiel_id=spiel_id, wette_id=wid)
        return self.db.wette(wid)

    def wettzettel_aendern(self, wette_id: int, felder: dict) -> dict:
        w = self.db.wette(wette_id)
        if w is None or w["status"] != "entwurf":
            raise AppFehler("Nur Einträge auf dem Wettzettel lassen sich ändern")
        neu = {}
        if "tipp" in felder:
            if felder["tipp"] not in R.AUSGAENGE:
                raise AppFehler("Tipp muss 1, X oder 2 sein")
            neu["tipp"] = felder["tipp"]
            b = self.db.letzte_bewertung(w["spiel_id"])
            mq = (b["daten"].get("mindestquoten") or {}).get(felder["tipp"]) if b else None
            neu["mindestquote_empfohlen"] = mq
            if mq and "mindestquote" not in felder:
                neu["mindestquote"] = mq
            if b and b["daten"].get("empfehlung") != felder["tipp"]:
                neu["uebersteuert"] = 1
            elif b and b["ampel"] == "gruen":
                neu["uebersteuert"] = 0
        if "einsatz" in felder:
            try:
                neu["einsatz"] = pruefe_einsatz(self.cfg, float(str(felder["einsatz"]).replace(",", ".")))
            except SperreVerletzt as sp:
                raise AppFehler(sp.grund)
        if "mindestquote" in felder:
            mq = float(str(felder["mindestquote"]).replace(",", "."))
            if mq <= 1.0:
                raise AppFehler("Mindestquote muss größer als 1,00 sein")
            neu["mindestquote"] = round(mq, 2)
        if "zeitpunkt" in felder:
            if felder["zeitpunkt"] not in ("sofort", "fenster"):
                raise AppFehler("Zeitpunkt: sofort oder fenster")
            neu["zeitpunkt"] = felder["zeitpunkt"]
        self.db.setze_wette(wette_id, **neu)
        if neu and self.db.zustand(f"vorgelegt:{w['spiel_id']}") == wette_id:
            # Manuell geänderte Entwürfe verbleiben bis zur Entscheidung im Wettzettel.
            self.db.setze_zustand(f"vorgelegt:{w['spiel_id']}", "bearbeitet")
        return self.db.wette(wette_id)

    def wettzettel_entfernen(self, wette_id: int) -> None:
        w = self.db.wette(wette_id)
        if w and w["status"] == "entwurf":
            self.db.ausfuehren("DELETE FROM wetten WHERE id=?", (wette_id,))

    # -- Bestätigung (3.5) und Ausführung (3.6) ------------------------------------------------------
    def bestaetigen(self, wette_ids: list[int], *, probelauf: bool, haken: bool) -> list[dict]:
        self.notaus.pruefen()
        if not haken:
            raise AppFehler("Bitte den Haken „Ich bestätige diese Wetten“ setzen")
        if not probelauf and self.cfg.e("probelauf"):
            raise AppFehler("Der Probelauf ist in den Einstellungen eingeschaltet. Zum echten Setzen dort zuerst bewusst ausschalten.")
        auswahl = []
        for wid in wette_ids:
            w = self.db.wette(int(wid))
            if w is None or w["status"] != "entwurf":
                raise AppFehler(f"Wette #{wid} ist nicht (mehr) auf dem Wettzettel")
            if self.db.zustand(f"vorgelegt:{w['spiel_id']}") == w["id"]:
                bew = ampel.bewerte(self.db, self.cfg, w["spiel_id"])
                if (bew.get("empfehlung") != w["tipp"] or bew["ampel"] != "gruen"
                        or bew.get("mindestquote") != w["mindestquote"]):
                    raise AppFehler("Die Empfehlung hat sich geändert. Bitte den Entwurf erneut prüfen.", 409)
            auswahl.append(w)
        try:
            with self.db.transaktion():
                pruefe_bestaetigung(self.db, self.cfg, auswahl, probelauf=probelauf)
                for w in auswahl:
                    status = "wartet_fenster" if w["zeitpunkt"] == "fenster" else "bestaetigt"
                    self.db.con.execute(
                        "UPDATE wetten SET status=?, probelauf=?, bestaetigt_um=? WHERE id=?",
                        (status, 1 if probelauf else 0, jetzt_utc(), w["id"]),
                    )
        except SperreVerletzt as sp:
            raise AppFehler(f"Gesperrt ({sp.code}): {sp.grund}", 409)
        for w in auswahl:
            self.db.protokoll("bestaetigung", f"Wette #{w['id']} bestätigt ({'Probelauf' if probelauf else 'ECHT'}, "
                              f"{w['einsatz']:.2f} €, Tipp {w['tipp']}, Mindestquote {w['mindestquote']:.2f})",
                              spiel_id=w["spiel_id"], wette_id=w["id"])
        for w in auswahl:
            if w["zeitpunkt"] != "fenster":
                self.wette_starten(w["id"])
        return [self.db.wette(w["id"]) for w in auswahl]

    def wette_starten(self, wette_id: int) -> bool:
        if wette_id in self._laufende_wetten or self.notaus.aktiv:
            return False
        self._laufende_wetten.add(wette_id)

        async def lauf():
            try:
                await self.tipico.setze(wette_id)
            finally:
                self._laufende_wetten.discard(wette_id)
                try:
                    ampel.bewerte(self.db, self.cfg, self.db.wette(wette_id)["spiel_id"])
                except Exception:  # noqa: BLE001
                    pass

        self.notaus.starte(lauf(), name=f"wette:{wette_id}")
        return True

    def ausfuehrung(self) -> dict:
        wetten = self.db.alle("SELECT * FROM wetten WHERE status != 'entwurf' ORDER BY id DESC LIMIT 60")
        for w in wetten:
            s = self.db.spiel(w["spiel_id"])
            w["spiel"] = {"heim": s["heim"], "auswaerts": s["auswaerts"], "liga": s["liga"],
                          "anpfiff_text": zeit.uhrzeit_text(s["anpfiff"])}
            w["laeuft_jetzt"] = w["id"] in self._laufende_wetten
        prot = self.db.alle("SELECT * FROM protokoll WHERE bereich IN ('tipico','bestaetigung','zeitplan') "
                            "ORDER BY id DESC LIMIT 120")
        wetten, prot = self._ohne_anmeldehinweise(wetten, prot)
        return {"wetten": wetten, "protokoll": prot, "wartet_auf_nutzer": self.tipico.wartet_auf_nutzer,
                "ausfuehrung_aus": not self.tipico_ausfuehrung}

    _ANMELDE_TEXTE = ("einloggen", "anmeldung", "anmelden", "tipico-sitzung", "nicht angemeldet")

    def _ohne_anmeldehinweise(self, wetten: list[dict], prot: list[dict]) -> tuple[list[dict], list[dict]]:
        """Bei ausgeschalteter Tipico-Ausführung keine Anmelde-Hinweise zeigen – auch nicht aus alten Einträgen
        (die Datenbank bleibt unverändert)."""
        if self.tipico_ausfuehrung:
            return wetten, prot
        def anmeldung(text: str | None) -> bool:
            return any(k in (text or "").lower() for k in self._ANMELDE_TEXTE)
        for w in wetten:
            if anmeldung(w.get("grund")):
                w["grund"] = "nicht an Tipico gegeben"
                w["neutral"] = True
        return wetten, [p for p in prot if not anmeldung(p.get("nachricht"))]

    def rueckfrage(self, wette_id: int, aktion: str) -> dict:
        w = self.db.wette(wette_id)
        if w is None or w["status"] != "rueckfrage":
            raise AppFehler("Keine offene Rückfrage")
        if aktion == "verwerfen":
            self.db.setze_wette(wette_id, status="nicht_platziert", grund="Vom Nutzer nach Rückfrage verworfen")
            return self.db.wette(wette_id)
        if aktion != "setzen":
            raise AppFehler("Aktion: setzen oder verwerfen")
        self.notaus.pruefen()
        if not w["probelauf"] and self.cfg.e("probelauf"):
            raise AppFehler("Probelauf ist eingeschaltet – echte Wette nicht möglich")
        bew = ampel.bewerte(self.db, self.cfg, w["spiel_id"])
        try:
            pruefe_wette(self.db, self.cfg, spiel_id=w["spiel_id"], tipp=w["tipp"], einsatz=w["einsatz"],
                         mindestquote=w["mindestquote"], probelauf=bool(w["probelauf"]), ausser_wette_id=wette_id)
        except SperreVerletzt as sp:
            raise AppFehler(f"Gesperrt ({sp.code}): {sp.grund}", 409)
        ueber = 1 if bew.get("ampel") != "gruen" else w["uebersteuert"]
        s = self.db.spiel(w["spiel_id"])
        try:
            pruefe_wettfenster(self.cfg, s, w["zeitpunkt"])
        except SperreVerletzt as sp:
            raise AppFehler(f"Gesperrt ({sp.code}): {sp.grund}", 409)
        fenster_offen = zeit.minuten_bis(s["anpfiff"]) <= self.cfg.f("wettfenster.start_minuten_vor_anpfiff")
        if w["zeitpunkt"] == "fenster" and (s["analyse_status"] != "fertig" or not fenster_offen):
            self.db.setze_wette(wette_id, status="wartet_fenster", uebersteuert=ueber, grund=None)
        else:
            self.db.setze_wette(wette_id, status="bestaetigt", uebersteuert=ueber, grund=None)
            self.wette_starten(wette_id)
        self.db.protokoll("bestaetigung", f"Rückfrage zu Wette #{wette_id}: setzen" + (" (übersteuert)" if ueber else ""),
                          spiel_id=w["spiel_id"], wette_id=wette_id)
        return self.db.wette(wette_id)

    async def unklar_pruefen(self, wette_id: int) -> dict:
        self.notaus.pruefen()
        erg = await self.tipico.pruefe_unklare(wette_id)
        if erg.get("geklaert"):
            spiel_id = self.db.wette(wette_id)["spiel_id"]
            self.zeitplan.clv_berechnen(spiel_id)
            self.zeitplan.abrechnen(spiel_id)
        return erg

    def unklar_aufloesen(self, wette_id: int, platziert: bool, wett_id: str | None, quote: float | None) -> dict:
        w = self.db.wette(wette_id)
        if w is None or w["status"] != "unklar":
            raise AppFehler("Wette ist nicht unklar")
        if platziert:
            if not quote:
                raise AppFehler("Bitte die erhaltene Quote aus „Meine Wetten“ eintragen")
            self.db.setze_wette(wette_id, status="platziert", wett_id=wett_id or w["wett_id"], quote_erhalten=float(quote),
                                zeit_platziert=w["zeit_platziert"] or w["bestaetigt_um"] or jetzt_utc(),
                                grund="Vom Nutzer in „Meine Wetten“ bestätigt")
            self.zeitplan.clv_berechnen(w["spiel_id"])
            self.zeitplan.abrechnen(w["spiel_id"])            # Endstand schon da? -> sofort ins Verlustlimit
        else:
            self.db.setze_wette(wette_id, status="nicht_platziert", grund="Vom Nutzer geprüft: nicht in „Meine Wetten“")
        return self.db.wette(wette_id)

    # -- NOT-AUS ----------------------------------------------------------------------------------
    async def not_aus(self) -> dict:
        n = await self.notaus.ausloesen("vom Nutzer gedrückt")
        for w in self.db.wetten_mit_status("bestaetigt", "wartet_fenster", "rueckfrage"):
            self.db.setze_wette(w["id"], status="nicht_platziert", grund="NOT-AUS gedrückt")
        for s in self.db.alle(f"SELECT id FROM spiele WHERE analyse_status IN ({','.join('?' * len(LAUFEND))})", LAUFEND):
            self.db.setze_spiel(s["id"], analyse_status="abgebrochen", hinweis="durch NOT-AUS gestoppt")
        self._laufende_wetten.clear()
        self.db.protokoll("notaus", f"NOT-AUS ausgelöst: {n} Aufgaben gestoppt, alle App-Tabs geschlossen", stufe="fehler")
        aus = {"gestoppt": n, "geschlossen": False}
        if self.cfg.e("notaus.alles_schliessen", True):
            aus.update(await self.alles_schliessen())
        return aus

    async def alles_schliessen(self) -> dict:
        """NOT-AUS, zweiter Teil: Autopilot aus, KI-Brücke, Wettsyndikat-Chrome und die App selbst beenden."""
        if self.cfg.e("autopilot.aktiv"):
            self.cfg.speichern({"autopilot.aktiv": False})        # nach dem Neustart setzt nichts von selbst
        await self.bruecke.beenden()
        chrome = False
        if self.cfg.e("notaus.chrome_schliessen", True):
            chrome = await self.chrome.browser_schliessen()
        self.db.protokoll("notaus", "NOT-AUS: Autopilot aus, KI-Brücke beendet"
                          + (", Wettsyndikat-Chrome geschlossen" if chrome else "") + ", App wird beendet", stufe="fehler")
        asyncio.get_running_loop().call_later(1.0, self.beenden)
        return {"geschlossen": True, "chrome_geschlossen": chrome}

    def beenden(self) -> None:
        """Beendet den App-Prozess (in Tests ersetzt)."""
        import os
        os._exit(0)

    def freigeben(self) -> None:
        self.notaus.freigeben()
        self.zeitplan.starten()
        self.vorbereitung.starten()
        self.db.protokoll("notaus", "NOT-AUS freigegeben – App arbeitet wieder")

    # -- Einstellungen -------------------------------------------------------------------------------
    def einstellungen(self) -> dict:
        return {"werte": self.cfg.alle_einstellungen(), "gewichte_vorschlag": auswertung.aktueller_gewichte_vorschlag(self.db),
                "modell_limits": self.analyse.limit_modelle, "config_ordner": str(self.cfg.verzeichnis)}

    def einstellungen_speichern(self, aenderungen: dict, bestaetigt: bool) -> dict:
        try:
            sauber = self.cfg.pruefe_aenderungen(aenderungen)
        except ValueError as ex:
            raise AppFehler(str(ex))
        locker = self.cfg.lockerungen(sauber)
        if locker and not bestaetigt:
            raise AppFehler("Diese Änderungen lockern Grenzwerte und brauchen eine zusätzliche Bestätigung.", 409,
                            {"lockerungen": locker})
        self.cfg.speichern(sauber)
        self.db.protokoll("einstellungen", "Einstellungen geändert: " + ", ".join(f"{k}={v}" for k, v in sauber.items())
                          + (" (Lockerung bestätigt)" if locker else ""), stufe="warnung" if locker else "info")
        return self.einstellungen()

    def gewichte_uebernehmen(self) -> dict:
        v = auswertung.aktueller_gewichte_vorschlag(self.db)
        if not v or v.get("status") != "offen":
            raise AppFehler("Kein offener Gewichte-Vorschlag")
        g = v["gewichte"]
        werte = {f"konsens.gewichte.{m}": round(float(g[m]), 6) for m in MODELLE}
        rest = round(1.0 - sum(werte.values()), 6)
        werte["konsens.gewichte.Gemini"] = round(werte["konsens.gewichte.Gemini"] + rest, 6)
        self.cfg.speichern(werte)
        v["status"] = "übernommen"
        self.db.setze_zustand("gewichte_vorschlag", v)
        self.db.protokoll("einstellungen", f"Gewichte übernommen: {werte}")
        return self.einstellungen()

    def modell_limit_zuruecksetzen(self, modell: str) -> None:
        if modell not in MODELLE:
            raise AppFehler(f"Unbekannter Analyst: {modell}")
        self.analyse.limit_modelle.pop(modell, None)
        self.db.setze_zustand("limit_modelle", self.analyse.limit_modelle)

    def erststart_bestaetigen(self) -> None:
        self.db.setze_zustand("erststart_bestaetigt", jetzt_utc())

    # -- Logbuch / Auswertung --------------------------------------------------------------------------
    def logbuch(self, von: str | None, bis: str | None) -> list[dict]:
        return auswertung.logbuch(self.db, von=von, bis=bis)

    def csv(self, von: str | None, bis: str | None) -> str:
        return auswertung.csv_export(auswertung.logbuch(self.db, von=von, bis=bis))

    async def kalender(self, tage: int = 15) -> dict:
        """Laufender Kalender: heute in der Mitte, je ``tage`` davor und danach.

        Welche Ligen an welchem Tag spielen, kommt aus dem FotMob-Saisonspielplan (30 Minuten
        zwischengespeichert); geladene Spieltage aus der eigenen Datenbank. Ist FotMob nicht
        erreichbar, zeigt der Kalender wenigstens die geladenen Spiele.
        """
        heute = zeit.heute_lokal()
        von, bis = heute - timedelta(days=tage), heute + timedelta(days=tage)
        schluessel = (von, bis)
        c = getattr(self, "_kalender_cache", None)
        if c and c[0] == schluessel and time.monotonic() - c[1] < 1800:
            plan, fehler = c[2], c[3]
        else:
            try:
                plan, fehler = await self.fotmob.kalender(von, bis)
            except Exception as ex:  # noqa: BLE001
                plan, fehler = {}, {"FotMob": str(ex)}
            if plan or not fehler:
                self._kalender_cache = (schluessel, time.monotonic(), plan, fehler)
        geladen: dict[str, dict[str, int]] = {}
        for r in self.db.alle("SELECT datum, liga, COUNT(*) AS anzahl FROM spiele WHERE datum BETWEEN ? AND ? "
                              "GROUP BY datum, liga", (von.isoformat(), bis.isoformat())):
            geladen.setdefault(r["datum"], {})[r["liga"]] = r["anzahl"]
        reihe = list(self.cfg.sel("fotmob.ligen") or {})
        rang = lambda liga: reihe.index(liga) if liga in reihe else len(reihe)  # noqa: E731
        liste = []
        for i in range(2 * tage + 1):
            d = (von + timedelta(days=i)).isoformat()
            ligen = {l: dict(v) for l, v in plan.get(d, {}).items()}
            for l, n in geladen.get(d, {}).items():   # Spiele aus der DB ergänzen (z. B. FotMob offline)
                ligen.setdefault(l, {"anzahl": n, "beendet": 0})
            liste.append({
                "datum": d,
                "ligen": [{"liga": l, **ligen[l]} for l in sorted(ligen, key=rang)],
                "anzahl": sum(v["anzahl"] for v in ligen.values()),
                "geladen": sum(geladen.get(d, {}).values()),
            })
        return {"heute": heute.isoformat(), "von": von.isoformat(), "bis": bis.isoformat(),
                "tage": liste, "fehler": fehler}

    def historie(self, liga: str, neu: bool = False) -> dict:
        """Historischer Check einer Liga (football-data.co.uk, nur lesen, auf dem Papier)."""
        return historie.check(self.cfg, liga, neu=neu)

    def auswertung(self, von: str | None, bis: str | None) -> dict:
        auswertung.gewichte_vorschlagen(self.db, self.cfg)
        return auswertung.auswertung(self.db, self.cfg, von=von, bis=bis)

    def ergebnis_manuell(self, spiel_id: str, tore_heim: int, tore_auswaerts: int) -> None:
        self.zeitplan.ergebnis_eintragen(spiel_id, int(tore_heim), int(tore_auswaerts))

    def protokoll(self, nach_id: int = 0, limit: int = 200) -> list[dict]:
        return self.db.alle("SELECT * FROM protokoll WHERE id > ? ORDER BY id DESC LIMIT ?", (nach_id, limit))

    # -- Seiten-Diagnose (Selektoren testen, nur lesend) ---------------------------------------------------
    async def diagnose(self) -> list[dict]:
        self.notaus.pruefen()
        bericht: list[dict] = []
        try:
            heute = zeit.heute_lokal()
            spiele = await self.fotmob.spieltag(heute)
            bericht.append({"seite": "FotMob", "test": "Spielplan heute", "ok": True, "info": f"{len(spiele)} Spiele"})
        except Exception as ex:  # noqa: BLE001
            bericht.append({"seite": "FotMob", "test": "Spielplan", "ok": False, "info": str(ex)[:150]})
        if not await self.chrome.verbinden():
            bericht.append({"seite": "Chrome", "test": "Verbindung", "ok": False, "info": self.chrome.letzter_fehler})
            return bericht
        bericht.append({"seite": "Chrome", "test": "Verbindung", "ok": True, "info": "verbunden"})
        for m in MODELLE:
            if self.cfg.e(f"adapter.{m}") != "browser":
                continue
            sel = self.cfg.sel(f"chat.{m}")
            page = await self.chrome.neue_seite()
            try:
                await page.goto(sel["neuer_chat_url"], wait_until="domcontentloaded", timeout=45000)
                await asyncio.sleep(3)
                for teil in ("eingabe", "senden", "stopp", "antwort", "modellname"):
                    el = await finder.finde(page, sel.get(teil), timeout=4 if teil == "eingabe" else 1)
                    info = (await finder.text_von(el))[:60] if el is not None else "nicht sichtbar"
                    erwartet_sichtbar = teil in ("eingabe", "modellname")
                    bericht.append({"seite": m, "test": teil, "ok": (el is not None) if erwartet_sichtbar else None,
                                    "info": info if el is not None else ("nicht sichtbar (normal, solange keine Antwort läuft)"
                                                                         if not erwartet_sichtbar else "NICHT GEFUNDEN")})
            except Exception as ex:  # noqa: BLE001
                bericht.append({"seite": m, "test": "laden", "ok": False, "info": str(ex)[:150]})
            finally:
                await self.chrome.schliessen(page)
        try:
            t = await self.tipico.status()
            bericht.append({"seite": "Tipico", "test": "Login / Kontostand", "ok": bool(t.get("eingeloggt")),
                            "info": f"Kontostand {t.get('kontostand')}" if t.get("eingeloggt") else (t.get("grund") or "nicht eingeloggt")})
        except Exception as ex:  # noqa: BLE001
            bericht.append({"seite": "Tipico", "test": "Login", "ok": False, "info": str(ex)[:150]})
        return bericht
