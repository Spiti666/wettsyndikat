"""Frühquoten: Spiele der nächsten Tage laden, Quoten unter der Woche lesen, Bewegungen markieren,
Auswertung „Bester Zeitpunkt“ – und keine alten Frühquoten in einer Analyse."""
import asyncio
from datetime import date, datetime, timedelta, timezone

import pytest
from conftest import spiel_anlegen

from wettsyndikat import auswertung, fruehquoten, zeit
from wettsyndikat.app import App
from wettsyndikat.db import jetzt_utc


def _app(cfg, db, **extra):
    a = App(cfg.kopie_mit({"fruehquoten.aktiv": True, **extra}), db)
    return a


def _quote(db, sid, art, q, stunden_alt, anlass="frueh"):
    db.speichere_quoten(sid, art, dict(zip("1X2", q)), anbieter="Pinnacle" if art == "referenz" else "Tipico",
                        quelle="t", anlass=anlass, zeit=zeit.iso(zeit.jetzt() - timedelta(hours=stunden_alt)))


def test_faellige_abfragen(cfg, db):
    spiel_anlegen(db, sid="w3", minuten=3 * 24 * 60)                 # in drei Tagen: nur Referenz
    spiel_anlegen(db, sid="w1", heim="Mainz", gast="Union", minuten=20 * 60)   # in 20 Stunden: Referenz und Tipico
    spiel_anlegen(db, sid="fa", heim="Köln", gast="Bremen", minuten=20 * 60, status="fertig")   # analysiert: nicht hier
    spiel_anlegen(db, sid="kn", heim="Kiel", gast="Bochum", minuten=30)          # zu knapp
    spiel_anlegen(db, sid="fr", heim="Hertha", gast="Schalke", minuten=30 * 60)
    _quote(db, "fr", "referenz", (2.0, 3.4, 3.8), 2)                             # gerade erst gelesen
    a = _app(cfg, db)
    f = {(s["id"], art) for s, art in a.fruehquoten.faellige()}
    assert ("w3", "referenz") in f and ("w3", "tipico") not in f
    assert {("w1", "referenz"), ("w1", "tipico")} <= f
    assert not any(sid in ("fa", "kn") for sid, _ in f)
    assert ("fr", "referenz") not in f and ("fr", "tipico") in f
    a.fruehquoten._fehler[("w3", "referenz")] = 3                               # noqa: SLF001 – dreimal nicht gefunden
    assert ("w3", "referenz") not in {(s["id"], art) for s, art in a.fruehquoten.faellige()}


def test_schritt_speichert_fruehquote_und_markiert_bewegung(cfg, db):
    spiel_anlegen(db, sid="b1", minuten=2 * 24 * 60)
    _quote(db, "b1", "referenz", (2.20, 3.40, 3.30), 30)                         # erste Quote: Heim ~44 % fair
    a = _app(cfg, db)
    a.fruehquoten.vorausladen = _nichts

    class Op:
        async def referenzquote(self, liga, heim, gast, anpfiff, hintergrund=False):
            assert hintergrund                                       # Frühquoten öffnen Tabs im Hintergrund
            return {"quoten": {"1": 1.80, "X": 3.70, "2": 4.60}, "anbieter": "Pinnacle", "quelle": "oddsportal.com",
                    "zeit": zeit.iso(zeit.jetzt())}
    a.oddsportal = Op()
    r = asyncio.run(a.fruehquoten.schritt())
    assert r == {"spiel_id": "b1", "art": "referenz", "ok": True}
    assert db.letzte_quoten("b1", "referenz")["anlass"] == "frueh"
    b = db.zustand("bewegung:b1")
    assert b["ausgang"] == "1" and b["pp"] > 4 and b["nach"] > b["von"]
    assert db.wert("SELECT COUNT(*) FROM protokoll WHERE stufe='warnung' AND nachricht LIKE 'Starke Quotenbewegung%'") == 1
    # gleiche Stufe noch einmal: keine zweite Warnung
    fruehquoten.bewegung_pruefen(db, a.cfg, "b1")
    assert db.wert("SELECT COUNT(*) FROM protokoll WHERE nachricht LIKE 'Starke Quotenbewegung%'") == 1
    sp = {s["id"]: s for s in a.spieltag(db.spiel("b1")["datum"])}
    assert sp["b1"]["bewegung"]["ausgang"] == "1" and sp["b1"]["fruehquoten"] == 2
    assert any("Quotenbewegung" in w for w in a.tagesbericht()["warnungen"])


async def _nichts():
    return None


def test_kleine_bewegung_ohne_markierung(cfg, db):
    spiel_anlegen(db, sid="k1", minuten=2 * 24 * 60)
    _quote(db, "k1", "referenz", (2.20, 3.40, 3.30), 30)
    _quote(db, "k1", "referenz", (2.15, 3.45, 3.35), 1)
    assert fruehquoten.bewegung_pruefen(db, cfg, "k1") is None and db.zustand("bewegung:k1") is None


def test_vorausladen_nur_spieltage_ohne_anzeige_wechsel(cfg, db):
    zeit.setze_uhr(lambda: datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc))
    a = _app(cfg, db, **{"fruehquoten.tage_voraus": 4})
    db.setze_zustand("spieltag", "2026-12-15")
    geladen = []

    async def kalender(tage=15):
        return {"tage": [{"datum": f"2026-12-{d}", "anzahl": n} for d, n in ((16, 0), (17, 2), (18, 0), (19, 9))], "fehler": {}}

    async def laden(tag, anzeigen=True):
        geladen.append((tag.isoformat(), anzeigen))
        return [{}]
    a.kalender, a.analyse.spieltag_laden = kalender, laden
    r = asyncio.run(a.fruehquoten.vorausladen())
    assert geladen == [("2026-12-17", False), ("2026-12-19", False)] and r["spiele"] == 2
    assert db.zustand("spieltag") == "2026-12-15"
    assert asyncio.run(a.fruehquoten.vorausladen()) is None            # heute schon erledigt


def test_takt_wartet_auf_chrome_analyse_und_pause(cfg, db, monkeypatch):
    a = _app(cfg, db)
    gestartet = []
    a.fruehquoten.schritt = lambda: gestartet.append(1) or _nichts()
    verbunden = {"ja": False}
    monkeypatch.setattr(type(a.chrome), "verbunden", property(lambda self: verbunden["ja"]))   # wird danach zurückgesetzt

    async def lauf():
        a.fruehquoten.takt()                                            # Chrome nicht verbunden
        assert not gestartet
        verbunden["ja"] = True
        a.fruehquoten.takt()
        assert gestartet == [1]
        await asyncio.sleep(0)
        a.fruehquoten._letzte_abfrage = __import__("time").monotonic()   # noqa: SLF001
        a.fruehquoten.takt()                                            # Pause läuft noch
        assert gestartet == [1]
    asyncio.run(lauf())


def test_takt_aus_in_tests_und_einstellung(cfg, db):
    a = App(cfg, db)
    assert not a.fruehquoten.aktiv


def test_analyse_nutzt_keine_alten_fruehquoten(cfg, db):
    spiel_anlegen(db, sid="a1", minuten=180)
    _quote(db, "a1", "referenz", (2.0, 3.4, 3.8), 50)                    # alt
    _quote(db, "a1", "tipico", (1.9, 3.3, 3.7), 1)                       # frisch genug
    a = App(cfg, db)

    class Kaputt:
        async def referenzquote(self, *args):
            raise RuntimeError("offline")

        async def lese_quoten(self, spiel):
            return None
    a.analyse.oddsportal = a.analyse.tipico = Kaputt()
    ref, tip = asyncio.run(a.analyse.quoten_lesen(db.spiel("a1"), "analyse"))
    assert ref is None and tip["quoten"]["1"] == 1.9
    db.speichere_quoten("a1", "referenz", {"1": 2.1, "X": 3.3, "2": 3.6}, anbieter="manuell", quelle="manuell eingetragen",
                        anlass="manuell", zeit=zeit.iso(zeit.jetzt() - timedelta(hours=20)))
    ref, _ = asyncio.run(a.analyse.quoten_lesen(db.spiel("a1"), "analyse"))
    assert ref["quoten"]["1"] == 2.1                                     # manuelle Quote gilt weiter


def test_bester_zeitpunkt(db):
    anpfiff = datetime(2026, 12, 13, 14, 30, tzinfo=timezone.utc)
    db.ausfuehren("INSERT INTO spiele(id, datum, liga, heim, auswaerts, anpfiff, analyse_status, erstellt, schluss_q1, schluss_qx, schluss_q2)"
                  " VALUES('z1','2026-12-13','1. Bundesliga','A','B',?,'fertig',?,1.80,3.80,4.60)", (zeit.iso(anpfiff), jetzt_utc()))
    for std, q1, art in ((96, 2.10, "referenz"), (30, 2.00, "tipico"), (30, 2.02, "referenz"), (3, 1.85, "tipico")):
        db.speichere_quoten("z1", art, {"1": q1, "X": 3.6, "2": 4.0}, anbieter="x", quelle="t", anlass="frueh",
                            zeit=zeit.iso(anpfiff - timedelta(hours=std)))
    e = [{"spiel_id": "z1", "anpfiff": zeit.iso(anpfiff), "prognose": {"tipp": "1"},
          "schluss": {"fair": {"1": 0.535, "X": 0.25, "2": 0.215}}}]
    z = auswertung.bester_zeitpunkt(db, e)
    f = {x["name"]: x for x in z["fenster"]}
    assert z["spiele"] == 1
    assert f["über 72 h"]["referenz_clv"] == pytest.approx(2.10 * 0.535 - 1)
    assert f["24–48 h"]["tipico_clv"] == pytest.approx(2.00 * 0.535 - 1) and f["1–6 h"]["tipico_clv"] == pytest.approx(1.85 * 0.535 - 1)
    assert f["über 72 h"]["bewegung"] > 0 and f["6–24 h"]["tipico_n"] == 0
    assert z["bestes_tipico"] is None                                    # erst ab fünf Spielen je Fenster
    assert date(2026, 12, 13)
