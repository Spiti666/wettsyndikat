"""Laufender Kalender in der Übersicht: heute in der Mitte, ±15 Tage, Ligen (Länder) je Tag."""
import asyncio
from datetime import date, datetime, timezone

from wettsyndikat import zeit
from wettsyndikat.app import App
from wettsyndikat.daten.fotmob import FotMob
from wettsyndikat.db import jetzt_utc


def _match(mid, utc, finished=False, cancelled=False):
    return {"id": mid, "home": {"name": "H"}, "away": {"name": "A"},
            "status": {"utcTime": utc, "finished": finished, "cancelled": cancelled}}


SAISON = {
    "1. Bundesliga": [_match(1, "2026-12-12T14:30:00Z", finished=True), _match(2, "2026-12-12T17:30:00Z", finished=True),
                      _match(3, "2026-12-19T14:30:00Z"), _match(4, "2027-03-01T14:30:00Z")],
    "2. Bundesliga": [_match(5, "2026-12-19T12:00:00Z")],
    "Premier League": [_match(6, "2026-12-19T15:00:00Z"), _match(7, "2026-12-26T23:30:00Z"),   # 00:30 Ortszeit → 27.12.
                       _match(8, "2026-12-20T15:00:00Z", cancelled=True)],
    "Serie A": [],
    "LaLiga": [_match(9, "2026-11-01T20:00:00Z")],                                               # außerhalb
}


class FakeFotMob(FotMob):
    def __init__(self, cfg, saison=SAISON, kaputt=()):
        super().__init__(cfg)
        self.saison, self.kaputt, self.abrufe = saison, set(kaputt), 0

    async def liga(self, liga):
        self.abrufe += 1
        if liga in self.kaputt:
            raise RuntimeError("offline")
        return {"fixtures": {"allMatches": self.saison.get(liga, [])}}


def _uhr(tag="2026-12-15"):
    zeit.setze_uhr(lambda: datetime.fromisoformat(f"{tag}T11:00:00+00:00"))


def test_fotmob_kalender_zaehlt_spiele_je_tag_und_liga(cfg):
    fm = FakeFotMob(cfg)
    tage, fehler = asyncio.run(fm.kalender(date(2026, 11, 30), date(2026, 12, 30)))
    assert fehler == {}
    assert tage["2026-12-12"] == {"1. Bundesliga": {"anzahl": 2, "beendet": 2}}
    assert set(tage["2026-12-19"]) == {"1. Bundesliga", "2. Bundesliga", "Premier League"}
    assert "2026-12-20" not in tage            # abgesagt zählt nicht
    assert "2026-12-27" in tage and "2026-12-26" not in tage   # Ortszeit entscheidet
    assert all("LaLiga" not in v for v in tage.values())


def test_kalender_heute_in_der_mitte_und_31_tage(cfg, db):
    _uhr()
    app = App(cfg, db)
    app.fotmob = FakeFotMob(cfg)
    k = asyncio.run(app.kalender())
    assert len(k["tage"]) == 31
    assert k["tage"][15]["datum"] == k["heute"] == "2026-12-15"
    assert k["von"] == "2026-11-30" and k["bis"] == "2026-12-30"
    tag = {t["datum"]: t for t in k["tage"]}
    # Reihenfolge der Ligen wie in der Konfiguration (BL1, BL2, PL, …)
    assert [l["liga"] for l in tag["2026-12-19"]["ligen"]] == ["1. Bundesliga", "2. Bundesliga", "Premier League"]
    assert tag["2026-12-19"]["anzahl"] == 3 and tag["2026-12-19"]["geladen"] == 0
    assert tag["2026-12-16"]["ligen"] == [] and tag["2026-12-16"]["anzahl"] == 0


def test_kalender_verschiebt_sich_taeglich(cfg, db):
    _uhr("2026-12-15")
    app = App(cfg, db)
    app.fotmob = FakeFotMob(cfg)
    asyncio.run(app.kalender())
    asyncio.run(app.kalender())
    assert app.fotmob.abrufe == 5               # zweiter Aufruf aus dem Zwischenspeicher
    _uhr("2026-12-16")
    k = asyncio.run(app.kalender())
    assert app.fotmob.abrufe == 10              # neuer Tag → neues Fenster, neu geholt
    assert k["tage"][15]["datum"] == "2026-12-16" and k["von"] == "2026-12-01" and k["bis"] == "2026-12-31"


def test_kalender_markiert_geladene_spiele_und_hilft_ohne_fotmob(cfg, db):
    _uhr()
    db.ausfuehren("INSERT INTO spiele(id, datum, liga, heim, auswaerts, anpfiff, reihenfolge, advocatus, analyse_status, kaltstart, erstellt)"
                  " VALUES('x1','2026-12-18','Serie A','Inter','Milan','2026-12-18T19:45:00Z',0,'Claude','neu',0,?)", (jetzt_utc(),))
    app = App(cfg, db)
    app.fotmob = FakeFotMob(cfg, kaputt={"Serie A", "LaLiga", "1. Bundesliga", "2. Bundesliga", "Premier League"})
    k = asyncio.run(app.kalender())
    assert set(k["fehler"]) == {"Serie A", "LaLiga", "1. Bundesliga", "2. Bundesliga", "Premier League"}
    tag = {t["datum"]: t for t in k["tage"]}
    assert tag["2026-12-18"]["geladen"] == 1 and tag["2026-12-18"]["ligen"][0]["liga"] == "Serie A"
    # Fehlschlag wird nicht zwischengespeichert: der nächste Aufruf versucht es erneut
    app.fotmob.kaputt = set()
    k2 = asyncio.run(app.kalender())
    assert k2["fehler"] == {} and {t["datum"]: t for t in k2["tage"]}["2026-12-19"]["anzahl"] == 3


def test_kalender_api_und_oberflaeche(cfg, db):
    from pathlib import Path
    web = Path(__file__).resolve().parent.parent / "wettsyndikat" / "web"
    js = (web / "app.js").read_text(encoding="utf-8")
    assert "/api/kalender" in js and "kalenderHtml()" in js and "data-kdatum" in js
    srv = (web.parent / "server.py").read_text(encoding="utf-8")
    assert '@api.get("/api/kalender")' in srv
