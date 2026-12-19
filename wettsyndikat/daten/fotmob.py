"""FotMob: Spielplan, Tabelle, Form, xG, Heim-/Auswärtsbilanz, Verletzte,
Aufstellungen und Ergebnisse (Abschnitt 2, Schritte 1, 2, 5 und 9).

FotMob liefert die Daten als JSON im HTML der Seite (Next.js, ``__NEXT_DATA__``).
Die App liest sie direkt per HTTP; schlägt das fehl, über einen Tab im
verbundenen Chrome. Fehlende Angaben werden als „nicht gefunden" markiert.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import date, timedelta
from typing import Any

import httpx

from .. import zeit
from ..config import Konfig

log = logging.getLogger(__name__)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
_NEXT = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)



def _note(p: dict) -> float | None:
    """FotMob-Saisonnote eines Spielers (0–10), falls vorhanden."""
    try:
        n = float(((p.get("performance") or {}).get("seasonRating")))
    except (TypeError, ValueError):
        return None
    return n if 0 < n <= 10 else None


def _bewertung(t: dict) -> dict | None:
    """Spielerbewertungen einer Startelf laut FotMob: Ø Saisonnote, beste Spieler, Marktwert, Alter."""
    elf = t.get("starters") or []
    noten = [(p.get("name"), _note(p)) for p in elf]
    mit = [(n, x) for n, x in noten if x is not None]
    if not mit and not t.get("totalStarterMarketValue"):
        return None
    return {
        "schnitt": round(sum(x for _, x in mit) / len(mit), 2) if mit else None,
        "mit_note": len(mit),
        "beste": [{"name": n, "note": x} for n, x in sorted(mit, key=lambda v: v[1], reverse=True)[:3]],
        "schwaechste": [{"name": n, "note": x} for n, x in sorted(mit, key=lambda v: v[1])[:2]],
        "marktwert": t.get("totalStarterMarketValue"),
        "alter": t.get("averageStarterAge"),
    }

class FotMobFehler(Exception):
    pass


def _next_data(html: str) -> dict:
    m = _NEXT.search(html)
    if not m:
        raise FotMobFehler("Keine Daten auf der FotMob-Seite gefunden")
    return json.loads(m.group(1))["props"]["pageProps"]


class FotMob:
    def __init__(self, cfg: Konfig, chrome=None):
        self.cfg = cfg
        self.chrome = chrome
        self._cache: dict[str, tuple[float, dict]] = {}

    def _sel(self, schluessel: str, standard=None):
        return self.cfg.sel(f"fotmob.{schluessel}", standard)

    async def seite(self, url: str, *, max_alter: float = 0) -> dict:
        """pageProps einer FotMob-Seite (mit kurzem Cache)."""
        if max_alter and url in self._cache and time.monotonic() - self._cache[url][0] < max_alter:
            return self._cache[url][1]
        fehler = None
        try:
            async with httpx.AsyncClient(headers={"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9"},
                                         follow_redirects=True, timeout=25) as c:
                r = await c.get(url)
                r.raise_for_status()
                daten = _next_data(r.text)
                self._cache[url] = (time.monotonic(), daten)
                return daten
        except Exception as ex:  # noqa: BLE001
            fehler = ex
            log.info("FotMob per HTTP fehlgeschlagen (%s), versuche Chrome", ex)
        if self.chrome is not None:
            page = None
            try:
                page = await self.chrome.neue_seite()
                await page.goto(url, wait_until="domcontentloaded", timeout=45000)
                daten = _next_data(await page.content())
                self._cache[url] = (time.monotonic(), daten)
                return daten
            except Exception as ex:  # noqa: BLE001
                fehler = ex
            finally:
                if page is not None:
                    await self.chrome.schliessen(page)
        raise FotMobFehler(f"FotMob nicht erreichbar: {fehler}")

    # -- Spielplan -------------------------------------------------------------
    def _liga_url(self, liga: str, vorlage: str) -> str:
        info = self._sel("ligen")[liga]
        return self._sel(vorlage).format(id=info["id"], slug=info["slug"])

    async def spieltag(self, datum: date) -> list[dict]:
        """Alle Spiele der konfigurierten Ligen am (lokalen) Datum, mit Anpfiffzeit."""
        spiele = []
        for liga in self._sel("ligen"):
            pp = await self.seite(self._liga_url(liga, "liga_url"), max_alter=300)
            for m in (pp.get("fixtures") or {}).get("allMatches", []):
                st = m.get("status") or {}
                utc = st.get("utcTime")
                if not utc:
                    continue
                anpfiff = zeit.parse(utc)
                if zeit.datum_lokal(anpfiff) != datum or st.get("cancelled"):
                    continue
                spiele.append({
                    "id": str(m["id"]),
                    "liga": liga,
                    "heim": m["home"]["name"],
                    "auswaerts": m["away"]["name"],
                    "heim_id": str(m["home"].get("id", "")),
                    "auswaerts_id": str(m["away"].get("id", "")),
                    "anpfiff": zeit.iso(anpfiff),
                    # Die ID-Adresse zeigt immer genau dieses Spiel (die Slug-Adresse
                    # zeigt nur die nächste Begegnung der beiden Teams).
                    "url": self._sel("spiel_url").format(id=m["id"]),
                    "gestartet": bool(st.get("started")),
                    "beendet": bool(st.get("finished")),
                })
        spiele.sort(key=lambda s: (s["anpfiff"], s["liga"], s["id"]))
        return spiele

    async def kalender(self, von: date, bis: date) -> tuple[dict[str, dict[str, dict]], dict[str, str]]:
        """Spiele je Tag und Liga im Zeitraum (aus dem Saison-Spielplan der Ligaseiten).

        Gibt ``({datum: {liga: {"anzahl", "beendet"}}}, {liga: fehler})`` zurück; eine nicht
        erreichbare Liga fehlt dann nur, die anderen bleiben sichtbar.
        """
        tage: dict[str, dict[str, dict]] = {}
        fehler: dict[str, str] = {}
        for liga in self._sel("ligen"):
            try:
                pp = await self.liga(liga)
            except Exception as ex:  # noqa: BLE001
                fehler[liga] = str(ex)
                continue
            for m in (pp.get("fixtures") or {}).get("allMatches", []):
                st = m.get("status") or {}
                if not st.get("utcTime") or st.get("cancelled"):
                    continue
                tag = zeit.datum_lokal(zeit.parse(st["utcTime"]))
                if not von <= tag <= bis:
                    continue
                eintrag = tage.setdefault(tag.isoformat(), {}).setdefault(liga, {"anzahl": 0, "beendet": 0})
                eintrag["anzahl"] += 1
                eintrag["beendet"] += bool(st.get("finished"))
        return tage, fehler

    async def team(self, team_id: str) -> dict:
        """Teamseite (alle Wettbewerbe: Liga, Pokal, Europapokal), eine Stunde zwischengespeichert."""
        url = self._sel("team_url", "https://www.fotmob.com/teams/{id}/overview/team").format(id=team_id)
        pp = await self.seite(url, max_alter=3600)
        fb = pp.get("fallback") or {}
        return fb.get(f"team-{team_id}") or pp

    @staticmethod
    def belastung(team_pp: dict, anpfiff: str, spiel_id: str | None = None) -> dict | None:
        """Belastung vor einem Spiel: Ruhetage, Pflichtspiele der letzten 14 Tage, nächstes Spiel danach.

        Testspiele zählen nicht. Alle Wettbewerbe (Liga, Pokal, Europapokal) zählen mit."""
        fx = (((team_pp.get("fixtures") or {}).get("allFixtures") or {}).get("fixtures")) or []
        ziel = zeit.parse(anpfiff)
        if ziel is None:
            return None
        pflicht = []
        for f in fx:
            st = f.get("status") or {}
            t = f.get("tournament") or {}
            name = str(t.get("name") or "")
            if not st.get("utcTime") or st.get("cancelled") or "friendl" in name.lower() or str(f.get("id")) == str(spiel_id):
                continue
            pflicht.append((zeit.parse(st["utcTime"]), name, f))
        pflicht.sort(key=lambda x: x[0])
        vorher = [p for p in pflicht if p[0] < ziel - timedelta(hours=3)]
        nachher = [p for p in pflicht if p[0] > ziel + timedelta(hours=3)]
        if not vorher and not nachher:
            return None
        letzte = vorher[-1] if vorher else None
        naechste = nachher[0] if nachher else None
        return {
            "ruhetage": round((ziel - letzte[0]).total_seconds() / 86400, 1) if letzte else None,
            "letztes": {"wettbewerb": letzte[1], "datum": zeit.iso(letzte[0]),
                        "gegner": ((letzte[2].get("opponent") or {}).get("name"))} if letzte else None,
            "spiele_14_tage": sum(1 for p in vorher if p[0] >= ziel - timedelta(days=14)),
            "naechstes": {"wettbewerb": naechste[1], "datum": zeit.iso(naechste[0]),
                          "gegner": ((naechste[2].get("opponent") or {}).get("name")),
                          "tage": round((naechste[0] - ziel).total_seconds() / 86400, 1)} if naechste else None,
        }

    async def spiel(self, spiel_id: str, url: str | None = None, *, max_alter: float = 0) -> dict:
        return await self.seite(url or self._sel("spiel_url").format(id=spiel_id), max_alter=max_alter)

    async def liga(self, liga: str) -> dict:
        return await self.seite(self._liga_url(liga, "liga_url"), max_alter=600)

    # -- Auswertung der Seiten ---------------------------------------------------
    def aufstellung(self, pp: dict) -> dict:
        lu = ((pp.get("content") or {}).get("lineup")) or {}
        typ = str(lu.get("lineupType") or "")
        offiziell = {str(x).lower() for x in self._sel("offizielle_aufstellungstypen", ["standard"])}
        startelfen = [(lu.get(t) or {}).get("starters") or [] for t in ("homeTeam", "awayTeam")]
        def vollstaendig(elf):
            namen = [str(p.get("name") or "").strip().casefold() for p in elf]
            kennungen = [str(p.get("id") or name) for p, name in zip(elf, namen)]
            return len(elf) == 11 and all(namen) and len(set(kennungen)) == 11

        hat = all(vollstaendig(elf) for elf in startelfen)
        aus = {"vorhanden": hat, "typ": typ, "offiziell": hat and typ.lower() in offiziell, "quelle": lu.get("source")}
        for seite in ("homeTeam", "awayTeam"):
            t = lu.get(seite) or {}
            fehlend = []
            for p in t.get("unavailable") or []:
                u = p.get("unavailability") or {}
                art = {"injury": "Verletzung", "suspension": "Sperre", "international": "Länderspiel"}.get(
                    str(u.get("type", "")).lower(), str(u.get("type") or "unbekannt"))
                fehlend.append({"name": p.get("name"), "art": art, "rueckkehr": u.get("expectedReturn"),
                                "note": _note(p)})
            aus["heim" if seite == "homeTeam" else "auswaerts"] = {
                "name": t.get("name"),
                "formation": t.get("formation"),
                "startelf": [p.get("name") for p in t.get("starters") or []],
                "trainer": (t.get("coach") or {}).get("name") if isinstance(t.get("coach"), dict) else None,
                "fehlend": fehlend,
                "bewertung": _bewertung(t),
            }
        return aus

    @staticmethod
    def ergebnis(pp: dict) -> dict:
        hd = pp.get("header") or {}
        st = hd.get("status") or {}
        teams = hd.get("teams") or []
        aus = {"beendet": bool(st.get("finished")), "abgesagt": bool(st.get("cancelled")),
               "gestartet": bool(st.get("started")), "tore_heim": None, "tore_auswaerts": None, "ergebnis": None}
        reason = ((st.get("reason") or {}).get("short") or "").upper()
        if aus["beendet"] and len(teams) == 2:
            # Nur reguläre Spielzeit: In Liga-Spielen gibt es keine Verlängerung.
            th, ta = teams[0].get("score"), teams[1].get("score")
            if th is not None and ta is not None:
                aus.update(tore_heim=int(th), tore_auswaerts=int(ta))
                aus["ergebnis"] = "1" if th > ta else ("2" if ta > th else "X")
        aus["status_kurz"] = reason
        return aus

    @staticmethod
    def tabelle(liga_pp: dict) -> dict:
        """Tabellen (all/home/away/form/xg) und Form je Team-ID."""
        try:
            t0 = (liga_pp.get("table") or [])[0]
            data = t0["data"]
        except (IndexError, KeyError, TypeError):
            return {}
        tabellen = data.get("table") or {}
        aus: dict[str, Any] = {k: {str(r.get("id")): r for r in tabellen.get(k, [])} for k in ("all", "home", "away", "form", "xg")}
        aus["teamForm"] = {str(k): v for k, v in (t0.get("teamForm") or {}).items()}
        return aus
