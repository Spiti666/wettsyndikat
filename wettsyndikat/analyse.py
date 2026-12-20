"""Ablauf der Analyse pro Spiel (Abschnitt 2, Schritte 1–6, und 2.1 Kaltstart).

Normal:   Runde 1 (Analyse) -> Runde 2 (Kritik) -> Runde 3 (Revision)
          -> warten auf offizielle Aufstellungen -> Runde 4 (Update)
Kaltstart (< 90 Min. bis Anpfiff): Runde 1+4 zusammen, Runde 2+3 zusammen,
          Mindest-Edge 6 %. Reicht die Zeit nicht: Rot „Analyse unvollständig".

Beide Modelle arbeiten pro Runde parallel. ``max_parallele_spiele`` begrenzt die gleichzeitig verarbeiteten Spiele.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from . import ampel, datenblock, fruehquoten, nachbetrachtung, zeit
from .adapter import AdapterFehler, erzeuge_adapter
from .browser.chrome import Chrome, ChromeNichtVerbunden
from .browser.sicherheit import aktionsaufforderungen
from .config import MODELLE, Konfig
from .daten.fotmob import FotMob
from .daten.kicker import Kicker
from .daten.oddsportal import Oddsportal
from .daten.paket import baue_paket, update_text
from .db import DB, jetzt_utc
from .notaus import NotAus, NotAusAktiv
from .rechnung import AUSGAENGE, faire_wahrscheinlichkeiten
from .teams import TeamZuordnung
from .daten.referenzmaerkte import Referenzmaerkte
from .daten.openmatchday import OpenMatchday

log = logging.getLogger(__name__)

LAUFEND = ("daten", "r1", "r2", "r3", "r1+4", "r2+3", "r4")



def _ligaprofil(cfg, liga: str) -> str | None:
    """Ligaprofil aus dem Zwischenspeicher des Historischen Checks (lädt nichts nach)."""
    try:
        from . import historie
        return historie.profil_text(cfg, liga)
    except Exception:  # noqa: BLE001 – das Profil ist nur eine Zusatzinformation
        return None

def _elo_info(cfg, teams, liga: str, heim: str, gast: str, tabelle: dict | None) -> dict | None:
    """Elo beider Teams aus dem Zwischenspeicher des Historischen Checks (lädt nichts nach)."""
    try:
        from . import elo as E
        from . import historie
        st = historie.elo_stand(cfg, liga)
    except Exception:  # noqa: BLE001 – Elo ist eine Zusatzinformation
        return None
    if not st or teams is None:
        return None
    def wert(name: str) -> float | None:
        return next((w for t, w in st["wertung"].items() if teams.gleich(t, name)), None)
    wh, wg = wert(heim), wert(gast)
    if wh is None or wg is None:
        return None
    gespielt = [float(r.get("played") or 0) for r in ((tabelle or {}).get("all") or {}).values()]
    spiele = int(min(gespielt)) if gespielt else 0
    diff = wh - wg + st["heimvorteil"]
    return {"heim": wh, "gast": wg, "diff": round(diff, 1), "p": E.wahrscheinlichkeiten(diff, st["parameter"]),
            "anteil": E.elo_anteil(spiele, float(cfg.e("modell.elo_anteil", 0.5) or 0.0)), "spiele_saison": spiele}


class Analyse:
    def __init__(self, cfg: Konfig, db: DB, chrome: Chrome, notaus: NotAus, fotmob: FotMob,
                 oddsportal: Oddsportal, tipico, teams: TeamZuordnung):
        self.cfg = cfg
        self.db = db
        self.chrome = chrome
        self.notaus = notaus
        self.fotmob = fotmob
        self.kicker = Kicker(cfg, chrome, teams)
        self.oddsportal = oddsportal
        self.tipico = tipico
        self.teams = teams
        self.referenzmaerkte = Referenzmaerkte(cfg, teams) if teams is not None else None
        self.openmatchday = OpenMatchday(cfg, teams) if teams is not None else None
        self.sem = asyncio.Semaphore(int(cfg.e("ablauf.max_parallele_spiele", 2)))
        self.aufgaben: dict[str, asyncio.Task] = {}
        limits = db.zustand("limit_modelle", {}) or {}
        self.limit_modelle: dict[str, str] = {m: limits[m] for m in MODELLE if m in limits}
        self.login_probleme: dict[str, str] = {}

    # -- Hilfen ------------------------------------------------------------------
    def _log(self, spiel_id: str | None, text: str, stufe: str = "info") -> None:
        self.db.protokoll("analyse", text, stufe=stufe, spiel_id=spiel_id)

    def _status(self, spiel_id: str, status: str, hinweis: str | None = None) -> None:
        felder: dict[str, Any] = {"analyse_status": status}
        if hinweis is not None:
            felder["hinweis"] = hinweis
        self.db.setze_spiel(spiel_id, **felder)
        try:
            ampel.bewerte(self.db, self.cfg, spiel_id)
        except Exception as ex:  # noqa: BLE001
            log.warning("Bewertung fehlgeschlagen: %r", ex)

    def laeuft(self, spiel_id: str) -> bool:
        t = self.aufgaben.get(spiel_id)
        return t is not None and not t.done()

    # -- Schritt 1: Spieltag laden --------------------------------------------------
    async def spieltag_laden(self, datum, *, anzeigen: bool = True) -> list[dict]:
        spiele = await self.fotmob.spieltag(datum)
        jetzt = jetzt_utc()
        for i, s in enumerate(spiele):
            vorhanden = self.db.spiel(s["id"])
            if vorhanden is None:
                self.db.ausfuehren(
                    "INSERT INTO spiele(id, datum, liga, heim, auswaerts, anpfiff, fotmob_url, reihenfolge, advocatus, erstellt)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (s["id"], datum.isoformat(), s["liga"], s["heim"], s["auswaerts"], s["anpfiff"], s["url"], i,
                     MODELLE[i % len(MODELLE)], jetzt),
                )
            else:
                # Anstoßzeit kann sich verschieben – Daten aktualisieren
                self.db.setze_spiel(s["id"], anpfiff=s["anpfiff"], reihenfolge=i, fotmob_url=s["url"],
                                    datum=zeit.datum_lokal(s["anpfiff"]).isoformat())
            if s["gestartet"] and (vorhanden is None or vorhanden["analyse_status"] == "neu"):
                self.db.setze_spiel(s["id"], ausgewaehlt=0, hinweis="bereits angepfiffen")
        if anzeigen:
            self.db.setze_zustand("spieltag", datum.isoformat())
        self._log(None, f"Spieltag {datum:%d.%m.%Y} geladen: {len(spiele)} Spiele")
        return self.db.spiele_am(datum.isoformat())

    # -- Schritt 2: Datenpaket ----------------------------------------------------------
    async def quoten_lesen(self, spiel: dict, anlass: str) -> tuple[dict | None, dict | None]:
        ref = tip = None
        try:
            ref = await self.oddsportal.referenzquote(spiel["liga"], spiel["heim"], spiel["auswaerts"], spiel["anpfiff"])
        except (NotAusAktiv, asyncio.CancelledError):
            raise
        except Exception as ex:  # noqa: BLE001
            self._log(spiel["id"], f"Referenzquote nicht gelesen: {type(ex).__name__}: {ex}", "warnung")
        if ref:
            self.db.speichere_quoten(spiel["id"], "referenz", ref["quoten"], anbieter=ref["anbieter"],
                                     quelle=ref["quelle"], anlass=anlass, zeit=ref["zeit"])
        else:
            self._log(spiel["id"], "Referenzquote: nicht gefunden", "warnung")
        try:
            tip = await self.tipico.lese_quoten(spiel)
        except (NotAusAktiv, asyncio.CancelledError):
            raise
        except Exception as ex:  # noqa: BLE001
            self._log(spiel["id"], f"Tipico-Quote nicht gelesen: {type(ex).__name__}: {ex}", "warnung")
        if tip:
            self.db.speichere_quoten(spiel["id"], "tipico", tip["quoten"], anbieter="Tipico", quelle=tip["quelle"],
                                     anlass=anlass, zeit=tip["zeit"])
        # Fallback: zuletzt gespeicherte Quoten – nur manuell eingetragene oder höchstens drei Stunden alte
        # (Frühquoten vom Wochenanfang dürfen nie als aktuelle Quote in eine Analyse rutschen)
        def frisch(row: dict | None) -> bool:
            return bool(row) and (row["anlass"] == "manuell"
                                  or (zeit.jetzt() - zeit.parse(row["zeit"])).total_seconds() <= 3 * 3600)
        if not ref:
            r = self.db.letzte_quoten(spiel["id"], "referenz")
            if frisch(r):
                ref = {"quoten": {"1": r["q1"], "X": r["qx"], "2": r["q2"]}, "anbieter": r["anbieter"],
                       "quelle": r["quelle"], "zeit": r["zeit"]}
        if not tip:
            t = self.db.letzte_quoten(spiel["id"], "tipico")
            if frisch(t):
                tip = {"quoten": {"1": t["q1"], "X": t["qx"], "2": t["q2"]}, "anbieter": "Tipico",
                       "quelle": t["quelle"], "zeit": t["zeit"]}
        return ref, tip

    async def aufstellung_lesen(self, spiel: dict) -> tuple[dict | None, dict | None, str]:
        stand = jetzt_utc()
        try:
            pp = await self.fotmob.spiel(spiel["id"], spiel.get("fotmob_url"))
            auf = self.fotmob.aufstellung(pp)
            return pp, auf, stand
        except (NotAusAktiv, asyncio.CancelledError):
            raise
        except Exception as ex:  # noqa: BLE001
            self._log(spiel["id"], f"FotMob-Spielseite nicht erreichbar: {ex}", "warnung")
            return None, None, stand

    async def _kicker_aufstellung(self, spiel: dict, pp: dict | None, *, offiziell: bool = False) -> dict | None:
        allgemein = (pp or {}).get("general") or {}
        spieltag = allgemein.get("matchRound") or allgemein.get("leagueRoundName")
        try:
            return await self.kicker.aufstellung(spiel, spieltag, offiziell=offiziell)
        except (NotAusAktiv, asyncio.CancelledError):
            raise
        except Exception as ex:  # noqa: BLE001
            self._log(spiel["id"], f"Kicker-Aufstellung nicht erreichbar: {ex}", "warnung")
            return None

    async def offizielle_aufstellung_lesen(self, spiel: dict) -> tuple[dict | None, str]:
        pp, fotmob, stand = await self.aufstellung_lesen(spiel)
        if fotmob and fotmob.get("offiziell"):
            return fotmob, stand
        kicker = await self._kicker_aufstellung(spiel, pp, offiziell=True)
        if kicker and kicker.get("offiziell"):
            return kicker, kicker["stand"]
        return None, stand

    async def datenpaket(self, spiel: dict) -> tuple[str, dict]:
        tabelle, tab_zeit = None, None
        try:
            tabelle = self.fotmob.tabelle(await self.fotmob.liga(spiel["liga"]))
            tab_zeit = jetzt_utc()
        except (NotAusAktiv, asyncio.CancelledError):
            raise
        except Exception as ex:  # noqa: BLE001
            self._log(spiel["id"], f"FotMob-Tabelle nicht erreichbar: {ex}", "warnung")
        pp, auf, sp_zeit = await self.aufstellung_lesen(spiel)
        if auf and auf.get("offiziell"):
            self.db.setze_spiel(spiel["id"], aufstellungen_offiziell=1, aufstellungen_zeit=sp_zeit)
        else:
            # Voraussichtliche Startelf: Kicker zuerst (Wunsch des Nutzers), sonst FotMobs Prognose bzw. letzte Startelf.
            # Alles andere (Ausfälle, Spielerbewertungen) kommt immer von FotMob.
            fotmob = auf or {}
            fm = {**fotmob, "quelle": "fotmob.com", "stand": sp_zeit} if fotmob.get("vorhanden") else None
            kicker = await self._kicker_aufstellung(spiel, pp)
            if kicker and kicker.get("vorhanden"):
                auf = kicker
            else:
                auf = fm or kicker or {"offiziell": False, "vorhanden": False, "quelle": "kicker.de",
                                       "stand": jetzt_utc()}
            for seite in ("heim", "auswaerts"):
                auf.setdefault(seite, {})["fehlend"] = (fotmob.get(seite) or {}).get("fehlend")
                auf[seite]["bewertung"] = (fotmob.get(seite) or {}).get("bewertung")
        ref, tip = await self.quoten_lesen(spiel, "analyse")
        belastung = await self._belastung(spiel, pp) if self.cfg.e("zusatzdaten.belastung", True) else None
        weitere = None
        if self.referenzmaerkte is not None and self.cfg.e("zusatzdaten.weitere_maerkte", True):
            try:
                weitere = await asyncio.to_thread(self.referenzmaerkte.fuer_spiel, spiel)
            except Exception as ex:  # noqa: BLE001
                self._log(spiel["id"], f"Weitere Märkte (football-data) nicht lesbar: {ex}", "warnung")
        xg_form = None
        if self.openmatchday is not None and self.cfg.e("zusatzdaten.xg_form", True):
            try:
                xg_form = await asyncio.to_thread(self.openmatchday.fuer_spiel, spiel, None,
                                                  self._erster_anpfiff(spiel["liga"], spiel["datum"]) or spiel["anpfiff"])
            except Exception as ex:  # noqa: BLE001
                self._log(spiel["id"], f"xG-Form (open-matchday) nicht lesbar: {ex}", "warnung")
        heim_id = auswaerts_id = None
        if pp:
            gen = pp.get("general") or {}
            heim_id = str((gen.get("homeTeam") or {}).get("id") or "")
            auswaerts_id = str((gen.get("awayTeam") or {}).get("id") or "")
        text, daten = baue_paket(
            spiel={**spiel, "heim_id": heim_id, "auswaerts_id": auswaerts_id}, referenz=ref, tipico=tip,
            tabelle=tabelle, tabelle_zeit=tab_zeit, spielseite=pp, spielseite_zeit=sp_zeit, aufstellung=auf,
            ligaprofil=_ligaprofil(self.cfg, spiel["liga"]),
            elo=_elo_info(self.cfg, self.teams, spiel["liga"], spiel["heim"], spiel["auswaerts"], tabelle),
            belastung=belastung, weitere_maerkte=weitere, xg_form=xg_form,
            quotenverlauf=self._sicher(lambda: fruehquoten.verlauf_text(self.db, spiel["id"])),
            rueckblick=self._sicher(lambda: nachbetrachtung.rueckblick_text(self.db, spiel)),
        )
        self.db.ausfuehren("INSERT INTO datenpakete(spiel_id, art, text, json, zeit) VALUES(?,?,?,?,?)",
                           (spiel["id"], "paket", text, json.dumps(daten, ensure_ascii=False, default=str), jetzt_utc()))
        return text, daten

    def _erster_anpfiff(self, liga: str, datum: str | None) -> str | None:
        """Erster Anpfiff einer Liga an einem Spieltag (für den Abrufzeitpunkt der xG-Form)."""
        if not datum:
            return None
        return self.db.wert("SELECT MIN(anpfiff) FROM spiele WHERE liga = ? AND datum = ?", (liga, datum))

    async def xg_form_vorladen(self) -> None:
        """Zeitplan: je Liga mit Spielen heute die xG-Daten einmal holen, drei Stunden vor dem ersten Anpfiff."""
        if self.openmatchday is None or not self.cfg.e("zusatzdaten.xg_form", True):
            return
        heute = zeit.heute_lokal().isoformat()
        for r in self.db.alle("SELECT liga, MIN(anpfiff) AS erster FROM spiele WHERE datum = ? GROUP BY liga", (heute,)):
            try:
                await asyncio.to_thread(self.openmatchday.vorladen, r["liga"], r["erster"])
            except Exception as ex:  # noqa: BLE001
                log.info("xG-Form für %s nicht vorgeladen: %s", r["liga"], ex)

    def _sicher(self, f):
        """Zusatzabschnitt fürs Datenpaket – ein Fehler darf die Analyse nie aufhalten."""
        try:
            return f()
        except Exception as ex:  # noqa: BLE001
            log.warning("Zusatzabschnitt fürs Datenpaket fehlgeschlagen: %r", ex)
            return None

    async def _belastung(self, spiel: dict, pp: dict | None) -> dict | None:
        """Ruhetage, Spiele der letzten 14 Tage und nächstes Pflichtspiel beider Teams (FotMob-Teamseiten)."""
        gen = (pp or {}).get("general") or {}
        ids = {"heim": (gen.get("homeTeam") or {}).get("id"), "auswaerts": (gen.get("awayTeam") or {}).get("id")}
        aus = {}
        for seite, tid in ids.items():
            if not tid:
                continue
            try:
                aus[seite] = self.fotmob.belastung(await self.fotmob.team(str(tid)), spiel["anpfiff"], spiel["id"])
            except (NotAusAktiv, asyncio.CancelledError):
                raise
            except Exception as ex:  # noqa: BLE001
                self._log(spiel["id"], f"FotMob-Teamseite nicht erreichbar: {ex}", "warnung")
        return aus or None

    # -- Prompts --------------------------------------------------------------------------
    def _fuelle(self, vorlage: str, **werte: Any) -> str:
        text = vorlage
        for k, v in werte.items():
            text = text.replace("{" + k + "}", str(v))
        return text.strip()

    def _anweisung(self, modell: str, spiel_text: str, runde: int, fair: dict | None) -> str:
        fp = {a: f"{fair[a] * 100:.1f}".replace(".", ",") if fair else "nicht gefunden" for a in AUSGAENGE}
        return self._fuelle(self.cfg.prompt("datenblock_anweisung"), MODELL=modell, SPIEL=spiel_text, RUNDE=runde,
                            FAIR_1=fp["1"], FAIR_X=fp["X"], FAIR_2=fp["2"])

    @staticmethod
    def _spiel_text(spiel: dict) -> str:
        return f"{spiel['heim']} – {spiel['auswaerts']}"

    def _antwort_des_anderen(self, spiel_id: str, modell: str, runde: str, titel: str) -> str:
        anderes_modell = next(m for m in MODELLE if m != modell)
        r = self.db.runde(spiel_id, anderes_modell, runde)
        if not r or not r["antwort"]:
            return ""
        text = r["antwort"]
        if r["nachgefragt"] and r["nachfrage_antwort"]:
            text += "\n\n(Korrigierter Datenblock)\n" + r["nachfrage_antwort"]
        return f"\n\n=== {titel} von {anderes_modell} ===\n{text}\n=== Ende {anderes_modell} ===\n\n"

    # -- Eine Runde für ein Modell ------------------------------------------------------------
    async def _modell_runde(self, spiel: dict, modell: str, runde: str, prompt: str, *,
                            datenblock_runden: tuple[int, ...] | None, fair: dict | None) -> bool:
        sid = spiel["id"]
        vorhanden = self.db.runde(sid, modell, runde)
        if vorhanden and vorhanden["status"] == "fertig":
            return True
        self.db.schreibe_runde(sid, modell, runde, status="laeuft", prompt=prompt, antwort=None, datenblock=None,
                               gueltig=0, fehler=None, nachgefragt=0, nachfrage_antwort=None, start=jetzt_utc(), ende=None)
        if modell in self.limit_modelle:
            self.db.schreibe_runde(sid, modell, runde, status="fehlgeschlagen", fehler=self.limit_modelle[modell],
                                   ende=jetzt_utc())
            return False
        timeout = float(self.cfg.e("ablauf.runden_timeout_sek", 360))
        adapter = erzeuge_adapter(modell, self.cfg, self.chrome, self.db, self.notaus)
        chat = self.db.chat(sid, modell)
        try:
            await self._oeffnen_mit_login(adapter, sid, chat["url"] if chat and chat["url"] else None)
            antwort = await adapter.senden(prompt, timeout, datenblock_erwartet=datenblock_runden is not None)
            self.db.setze_chat(sid, modell, url=adapter.chat_url, modellname_ui=adapter.modellname_ui, adapter=adapter.art)
            self.db.schreibe_runde(sid, modell, runde, antwort=antwort)
            for fund in aktionsaufforderungen(antwort, self.cfg):
                self._log(sid, f"{modell} fordert in der Antwort zu einer Aktion auf ({fund}) – wird NICHT ausgeführt",
                          "warnung")
            if datenblock_runden is None:
                self.db.schreibe_runde(sid, modell, runde, status="fertig", gueltig=1, ende=jetzt_utc())
                return True
            pr = self._pruefe(antwort, modell, datenblock_runden, fair, spiel)
            if not pr.gueltig:
                self._log(sid, f"{modell}, Runde {runde}: Datenblock ungültig ({pr.fehlertext}) – frage einmal nach",
                          "warnung")
                nach = await adapter.senden(self.cfg.prompt("datenblock_nachfrage").strip(), timeout)
                self.db.schreibe_runde(sid, modell, runde, nachgefragt=1, nachfrage_antwort=nach)
                pr = self._pruefe(nach, modell, datenblock_runden, fair, spiel)
                if not pr.gueltig:
                    self.db.schreibe_runde(sid, modell, runde, status="fehlgeschlagen",
                                           fehler=f"Datenblock ungültig: {pr.fehlertext}", ende=jetzt_utc())
                    return False
            self.db.schreibe_runde(sid, modell, runde, status="fertig", gueltig=1,
                                   datenblock=json.dumps(pr.daten, ensure_ascii=False), ende=jetzt_utc())
            return True
        except AdapterFehler as af:
            if af.art == "limit":
                self.limit_modelle[modell] = af.grund
                self.db.setze_zustand("limit_modelle", self.limit_modelle)
            self.db.schreibe_runde(sid, modell, runde, status="fehlgeschlagen", fehler=af.grund, ende=jetzt_utc())
            return False
        except ChromeNichtVerbunden as ex:
            self.db.schreibe_runde(sid, modell, runde, status="fehlgeschlagen", fehler=str(ex)[:300], ende=jetzt_utc())
            return False
        except (NotAusAktiv, asyncio.CancelledError):
            self.db.schreibe_runde(sid, modell, runde, status="abgebrochen", fehler="NOT-AUS", ende=jetzt_utc())
            raise
        except Exception as ex:  # noqa: BLE001
            log.exception("Fehler in Runde %s/%s", modell, runde)
            self.db.schreibe_runde(sid, modell, runde, status="fehlgeschlagen",
                                   fehler=f"{type(ex).__name__}: {str(ex)[:200]}", ende=jetzt_utc())
            return False
        finally:
            try:
                await adapter.schliessen()
            except Exception:  # noqa: BLE001
                pass

    def _pruefe(self, antwort: str, modell: str, runden: tuple[int, ...], fair: dict | None,
                spiel: dict | None = None) -> datenblock.Pruefung:
        paarung_ok = None
        if spiel and self.teams is not None:
            paarung_ok = lambda text: self.teams.paarung_im_text(spiel["heim"], spiel["auswaerts"], text)  # noqa: E731
        return datenblock.pruefe(
            antwort, modell=modell, erlaubte_runden=runden, paarung_ok=paarung_ok,
            fair_prozent={a: fair[a] * 100 for a in AUSGAENGE} if fair else None,
            max_pp_pro_grund=self.cfg.f("regeln.max_pp_pro_grund"),
            max_pp_vom_markt=self.cfg.f("regeln.max_pp_vom_markt"),
            toleranz_markt_pp=self.cfg.f("regeln.toleranz_markt_pp"),
            summen_toleranz=self.cfg.f("regeln.summen_toleranz"),
        )

    async def _oeffnen_mit_login(self, adapter, spiel_id: str, chat_url: str | None) -> None:
        """Ist eine Sitzung abgelaufen: „Bitte bei [Seite] neu einloggen" anzeigen
        und warten, bis der Nutzer das selbst erledigt hat (Abschnitt 1.2)."""
        max_warten = float(self.cfg.e("ablauf.login_warten_max_min", 15)) * 60
        start = asyncio.get_event_loop().time()
        while True:
            try:
                await adapter.oeffnen(spiel_id, chat_url)
                self.login_probleme.pop(adapter.modell, None)
                return
            except AdapterFehler as af:
                if af.art not in ("login", "captcha") or adapter.art != "browser":
                    raise
                self.login_probleme[adapter.modell] = af.grund
                await adapter.schliessen()
                if asyncio.get_event_loop().time() - start > max_warten:
                    raise
                self._log(spiel_id, f"{af.grund} – die App wartet", "warnung")
                await asyncio.sleep(20)

    async def _runde_alle(self, spiel: dict, runde: str, prompts: dict[str, str], *,
                          datenblock_runden: tuple[int, ...] | None, fair: dict | None) -> bool:
        self._log(spiel["id"], f"Runde {runde} startet für {', '.join(prompts)}")
        ergebnisse = await asyncio.gather(*[
            self._modell_runde(spiel, m, runde, p, datenblock_runden=datenblock_runden, fair=fair)
            for m, p in prompts.items()
        ])
        ok = all(ergebnisse)
        self._log(spiel["id"], f"Runde {runde} {'abgeschlossen' if ok else 'mit Fehlern beendet'}",
                  "info" if ok else "fehler")
        return ok

    # -- Gesamtablauf pro Spiel -----------------------------------------------------------------
    def vorbereiten_modellwechsel(self) -> list[str]:
        """Archiviere die alte Debatte anstehender Spiele und bestimme, welche Analysen weiterlaufen."""
        fortsetzen = []
        min_vor = self.cfg.f("wettfenster.min_minuten_vor_anpfiff")
        with self.db.transaktion():
            spiele = self.db.alle(
                "SELECT s.* FROM spiele s WHERE s.ergebnis IS NULL AND s.anpfiff > ? AND EXISTS ("
                "SELECT 1 FROM runden r WHERE r.spiel_id=s.id AND r.modell='GPT' AND r.runde NOT LIKE 'archiv:%') "
                "ORDER BY s.anpfiff",
                (zeit.iso(zeit.jetzt()),),
            )
            for spiel in spiele:
                sid = spiel["id"]
                for r in self.db.runden_von(sid):
                    erste = (r["modell"] in MODELLE and r["runde"] in ("1", "1+4")
                             and r["status"] == "fertig" and r["gueltig"]
                             and self.cfg.e(f"adapter.{r['modell']}") != "browser")
                    if not erste:
                        self.db.ausfuehren("UPDATE runden SET runde=? WHERE id=?",
                                           (f"archiv:{r['id']}:{r['runde']}", r["id"]))
                for modell in MODELLE:
                    chat = self.db.chat(sid, modell)
                    if chat and (chat["adapter"] == "browser" or self.cfg.e(f"adapter.{modell}") == "browser"):
                        self.db.setze_chat(sid, modell, url=None)
                alt = spiel["analyse_status"]
                zeit_reicht = zeit.minuten_bis(spiel["anpfiff"]) > min_vor
                status = alt if alt in ("neu", "abgewaehlt") else ("abgebrochen" if zeit_reicht else "unvollstaendig")
                self.db.setze_spiel(sid, analyse_status=status,
                                    advocatus=MODELLE[spiel["reihenfolge"] % len(MODELLE)],
                                    hinweis="Modellwechsel: Debatte wird mit Claude und Gemini neu gerechnet")
                ampel.bewerte(self.db, self.cfg, sid)
                self._log(sid, "Alte Debatte für den Modellwechsel archiviert")
                if zeit_reicht and spiel["ausgewaehlt"] and alt in (*LAUFEND, "warte_aufstellung", "fertig"):
                    fortsetzen.append(sid)
        return fortsetzen

    def starte(self, spiel_ids: list[str]) -> list[str]:
        gestartet = []
        for sid in spiel_ids:
            spiel = self.db.spiel(sid)
            if spiel is None or self.laeuft(sid):
                continue
            if spiel["analyse_status"] in ("fertig", "warte_aufstellung"):
                continue
            self.aufgaben[sid] = self.notaus.starte(self.analysiere(sid), name=f"analyse:{sid}")
            gestartet.append(sid)
        return gestartet

    async def analysiere(self, spiel_id: str) -> None:
        spiel = self.db.spiel(spiel_id)
        bis = zeit.minuten_bis(spiel["anpfiff"])
        min_vor = self.cfg.f("wettfenster.min_minuten_vor_anpfiff")
        if bis <= min_vor:
            self._status(spiel_id, "unvollstaendig", "Analyse unvollständig: zu kurz vor Anpfiff")
            return
        normal_begonnen = any(self.db.runde(spiel_id, m, "1") for m in MODELLE)
        kalt = bool(spiel["kaltstart"]) or (not normal_begonnen and bis < self.cfg.f("ablauf.kaltstart_minuten"))
        if kalt and not spiel["kaltstart"]:
            self.db.setze_spiel(spiel_id, kaltstart=1)
            self._log(spiel_id, f"Kaltstart: nur {bis:.0f} Minuten bis Anpfiff – Runden werden zusammengelegt, Mindest-Edge 6 %")
        restzeit = (bis - min_vor) * 60
        try:
            await asyncio.wait_for(self._ablauf(spiel_id, kalt), timeout=restzeit)
        except asyncio.TimeoutError:
            self._status(spiel_id, "unvollstaendig", "Analyse unvollständig: Zeit bis zum Anpfiff reichte nicht")
        except (NotAusAktiv, asyncio.CancelledError):
            sp = self.db.spiel(spiel_id)
            if sp and sp["analyse_status"] in LAUFEND:
                hinweis = "Server beendet" if self.notaus.grund == "Server beendet" else "durch NOT-AUS gestoppt"
                self.db.setze_spiel(spiel_id, analyse_status="abgebrochen", hinweis=hinweis)
            raise
        except Exception as ex:  # noqa: BLE001
            log.exception("Analyse %s fehlgeschlagen", spiel_id)
            self._status(spiel_id, "fehler", f"{type(ex).__name__}: {str(ex)[:200]}")

    async def _ablauf(self, spiel_id: str, kalt: bool) -> None:
        spiel = self.db.spiel(spiel_id)
        st = spiel["analyse_status"]
        # Datenpaket (einmal; beim Wiederaufnehmen das gespeicherte nehmen)
        paket_row = self.db.eine("SELECT * FROM datenpakete WHERE spiel_id=? AND art='paket' ORDER BY id DESC LIMIT 1",
                                 (spiel_id,))
        neu_starten = st in ("neu", "warte_quote", "fehler", "abgebrochen", "unvollstaendig") and not self.db.runden_von(spiel_id)
        if paket_row is None or neu_starten:
            async with self.sem:
                self._status(spiel_id, "daten", "Datenpaket wird geschnürt")
                text, daten = await self.datenpaket(spiel)
        else:
            text, daten = paket_row["text"], json.loads(paket_row["json"] or "{}")
        fair = daten.get("fair")
        if not fair:
            ref = self.db.letzte_quoten(spiel_id, "referenz")
            if ref:
                fair = faire_wahrscheinlichkeiten({"1": ref["q1"], "X": ref["qx"], "2": ref["q2"]})
        if not fair:
            self._status(spiel_id, "warte_quote",
                         "Referenzquote nicht gefunden – bitte im Spieldetail manuell eintragen und Analyse erneut starten")
            return
        spiel = self.db.spiel(spiel_id)
        if kalt:
            await self._ablauf_kalt(spiel, text, fair, daten)
        else:
            await self._ablauf_normal(spiel, text, fair)

    def _runde1_prompts(self, spiel: dict, paket: str, fair: dict, *, kalt: bool) -> dict[str, str]:
        out = {}
        for m in MODELLE:
            teile = [self._fuelle(self.cfg.prompt("runde_1"), MODELL=m, SPIEL=self._spiel_text(spiel), DATENPAKET=paket)]
            if kalt:
                teile.append(self.cfg.prompt("kaltstart_zusatz_runde_1_4").strip())
            teile.append(self._anweisung(m, self._spiel_text(spiel), 1, fair))
            out[m] = "\n\n".join(teile)
        return out

    async def _ablauf_normal(self, spiel: dict, paket: str, fair: dict) -> None:
        sid = spiel["id"]
        # Runde 1
        async with self.sem:
            self._status(sid, "r1", "Runde 1 – Analyse")
            if not await self._runde_alle(spiel, "1", self._runde1_prompts(spiel, paket, fair, kalt=False),
                                          datenblock_runden=(1,), fair=fair):
                self._status(sid, "fehler", "Modell fehlt")
                return
        # Runde 2 – Kritik (mit Advocatus Diaboli)
        async with self.sem:
            self._status(sid, "r2", "Runde 2 – Kritik")
            prompts = {}
            advocatus = spiel["advocatus"]
            if advocatus not in MODELLE:
                advocatus = MODELLE[spiel["reihenfolge"] % len(MODELLE)]
                self.db.setze_spiel(sid, advocatus=advocatus)
            for m in MODELLE:
                p = self._fuelle(self.cfg.prompt("runde_2"),
                                 ANTWORTEN=self._antwort_des_anderen(sid, m, "1", "Analyse (Runde 1)"))
                if advocatus == m:
                    p += "\n\n" + self.cfg.prompt("advocatus_diaboli").strip()
                prompts[m] = p
            if not await self._runde_alle(spiel, "2", prompts, datenblock_runden=None, fair=fair):
                self._status(sid, "fehler", "Modell fehlt")
                return
        # Runde 3 – Revision
        async with self.sem:
            self._status(sid, "r3", "Runde 3 – Revision")
            prompts = {
                m: self._fuelle(self.cfg.prompt("runde_3"),
                                KRITIKEN=self._antwort_des_anderen(sid, m, "2", "Kritik (Runde 2)"))
                + "\n\n" + self._anweisung(m, self._spiel_text(spiel), 3, fair)
                for m in MODELLE
            }
            if not await self._runde_alle(spiel, "3", prompts, datenblock_runden=(3,), fair=fair):
                self._status(sid, "fehler", "Modell fehlt")
                return
        self._status(sid, "warte_aufstellung", "Warte auf offizielle Aufstellungen (Runde 4)")
        if self.db.spiel(sid)["aufstellungen_offiziell"]:
            await self.runde_4(sid, innerhalb=True)

    async def _ablauf_kalt(self, spiel: dict, paket: str, fair: dict, daten: dict) -> None:
        sid = spiel["id"]
        offiziell = bool((daten.get("aufstellung") or {}).get("offiziell"))
        async with self.sem:
            self._status(sid, "r1+4", "Kaltstart mit Startelfen" if offiziell else "Kaltstart ohne offizielle Startelfen")
            self.db.setze_spiel(sid, r1_mit_aufstellung=1 if offiziell else 0)
            if not await self._runde_alle(spiel, "1+4", self._runde1_prompts(spiel, paket, fair, kalt=offiziell),
                                          datenblock_runden=(1, 4) if offiziell else (1,), fair=fair):
                self._status(sid, "fehler", "Modell fehlt")
                return
        async with self.sem:
            self._status(sid, "r2+3", "Kaltstart: Runde 2+3 – Kritik und Revision")
            prompts = {
                m: self._fuelle(self.cfg.prompt("kaltstart_runde_2_3"),
                                ANTWORTEN=self._antwort_des_anderen(sid, m, "1+4", "Analyse (Runde 1)"))
                + "\n\n" + self._anweisung(m, self._spiel_text(spiel), 3, fair)
                for m in MODELLE
            }
            if not await self._runde_alle(spiel, "2+3", prompts, datenblock_runden=(3,), fair=fair):
                self._status(sid, "fehler", "Modell fehlt")
                return
        if offiziell:
            self._status(sid, "fertig", "Analyse vollständig (Kaltstart)")
        else:
            self._status(sid, "warte_aufstellung", "Kaltstart: warte auf offizielle Aufstellungen (Runde 4)")
            if self.db.spiel(sid)["aufstellungen_offiziell"]:
                await self.runde_4(sid, innerhalb=True)

    # -- Runde 4 ---------------------------------------------------------------------------------
    def starte_runde_4(self, spiel_id: str) -> bool:
        if self.laeuft(spiel_id):
            return False
        self.aufgaben[spiel_id] = self.notaus.starte(self.runde_4(spiel_id), name=f"runde4:{spiel_id}")
        return True

    async def runde_4(self, spiel_id: str, *, innerhalb: bool = False) -> None:
        spiel = self.db.spiel(spiel_id)
        if spiel["analyse_status"] != "warte_aufstellung":
            return
        bis = zeit.minuten_bis(spiel["anpfiff"])
        restzeit = (bis - self.cfg.f("wettfenster.min_minuten_vor_anpfiff")) * 60
        if restzeit <= 0:
            return
        try:
            await asyncio.wait_for(self._runde_4(spiel), timeout=restzeit)
        except asyncio.TimeoutError:
            if spiel["kaltstart"]:
                self._status(spiel_id, "unvollstaendig", "Analyse unvollständig: Runde 4 nicht rechtzeitig fertig")
            else:
                self._status(spiel_id, "warte_aufstellung", "Runde 4 nicht rechtzeitig fertig")
        except (NotAusAktiv, asyncio.CancelledError):
            sp = self.db.spiel(spiel_id)
            if sp and sp["analyse_status"] in ("r4", "warte_aufstellung"):
                hinweis = "Server beendet" if self.notaus.grund == "Server beendet" else "Runde 4 durch NOT-AUS gestoppt"
                self.db.setze_spiel(spiel_id, analyse_status="abgebrochen", hinweis=hinweis)
            raise
        except Exception as ex:  # noqa: BLE001
            log.exception("Runde 4 für %s fehlgeschlagen", spiel_id)
            self._status(spiel_id, "fehler", f"Runde 4: {type(ex).__name__}: {str(ex)[:200]}")

    async def _runde_4(self, spiel: dict) -> None:
        sid = spiel["id"]
        async with self.sem:
            auf, stand = await self.offizielle_aufstellung_lesen(spiel)
            if not (auf and auf.get("offiziell")):
                self.db.setze_spiel(sid, aufstellungen_offiziell=0, aufstellungen_zeit=None)
                self._status(sid, "warte_aufstellung", "Warte auf offizielle Aufstellungen (Runde 4)")
                return
            self.db.setze_spiel(sid, aufstellungen_offiziell=1, aufstellungen_zeit=stand)
            self._status(sid, "r4", "Runde 4 – Aufstellungen und aktuelle Quoten")
            ref, tip = await self.quoten_lesen(spiel, "update")
            upd = update_text(spiel=spiel, aufstellung=auf, referenz=ref, tipico=tip, zeitpunkt=stand)
            self.db.ausfuehren("INSERT INTO datenpakete(spiel_id, art, text, json, zeit) VALUES(?,?,?,?,?)",
                               (sid, "update", upd, json.dumps({"aufstellung": auf, "referenz": ref, "tipico": tip},
                                                               ensure_ascii=False, default=str), jetzt_utc()))
            fair = faire_wahrscheinlichkeiten(ref["quoten"]) if ref else None
            prompts = {
                m: self._fuelle(self.cfg.prompt("runde_4"), UPDATE="\n" + upd + "\n")
                + "\n\n" + self._anweisung(m, self._spiel_text(spiel), 4, fair)
                for m in MODELLE
            }
            ok = await self._runde_alle(spiel, "4", prompts, datenblock_runden=(4,), fair=fair)
        if ok:
            self._status(sid, "fertig", "Analyse vollständig")
        else:
            self._status(sid, "fehler", "Modell fehlt (Runde 4)")
