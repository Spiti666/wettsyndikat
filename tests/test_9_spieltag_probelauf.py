"""Abnahmetest 4: einen kompletten Spieltag bis zum ausgefüllten Wettschein
durchspielen, ohne zu platzieren – durch die ganze App (Analyse mit
simulierten Modellen, echte Ausführung gegen die nachgebaute Tipico-Seite)."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fakes import Drehbuch, FakeAdapter, FakeFotMob, FakeOdds, FakeTipico
from mockseiten import TipicoSzenario, tipico_route
from playwright.async_api import async_playwright

from wettsyndikat import analyse as analyse_modul
from wettsyndikat import zeit
from wettsyndikat.app import App, AppFehler
from wettsyndikat.config import SCREENSHOT_DIR


async def test_kompletter_spieltag_im_probelauf(cfg, db, monkeypatch):
    buch = Drehbuch()
    monkeypatch.setattr(analyse_modul, "erzeuge_adapter", lambda m, *a, **k: FakeAdapter(m, buch))
    app = App(cfg, db)
    fm = FakeFotMob()
    app.analyse.fotmob = fm
    app.analyse.oddsportal = FakeOdds()
    app.analyse.tipico = FakeTipico()
    basis = (datetime.now(timezone.utc) + timedelta(hours=3)).replace(second=0, microsecond=0)
    fm.spiele = [
        {"id": "1001", "liga": "1. Bundesliga", "heim": "Schalke 04", "auswaerts": "Borussia Dortmund",
         "anpfiff": zeit.iso(basis), "url": "u", "gestartet": False},
        {"id": "1002", "liga": "1. Bundesliga", "heim": "Hamburger SV", "auswaerts": "Werder Bremen",
         "anpfiff": zeit.iso(basis + timedelta(minutes=0)), "url": "u", "gestartet": False},
    ]

    # 1. Spieltag laden, 2.-6. Analyse aller Spiele bis Runde 4
    spiele = await app.spieltag_laden(zeit.datum_lokal(basis))
    assert len(spiele) == 2
    assert app.analyse_starten() == ["1001", "1002"]
    await asyncio.gather(*app.analyse.aufgaben.values())
    fm.offiziell = True
    for sid in ("1001", "1002"):
        db.setze_spiel(sid, aufstellungen_offiziell=1)
        await app.analyse.runde_4(sid)
    tabelle = app.spieltag()
    assert [s["ampel"] for s in tabelle] == ["gruen", "gruen"], [s["grund"] for s in tabelle]

    # 7. Auswahl: beide Spiele auf den Wettzettel, Einsatz anpassen
    w1 = app.wettzettel_hinzufuegen("1001", None)
    w2 = app.wettzettel_hinzufuegen("1002", None)
    assert w1["tipp"] == "1" and w1["mindestquote"] == 2.11
    app.wettzettel_aendern(w2["id"], {"einsatz": "1,50"})
    with pytest.raises(AppFehler):
        app.wettzettel_aendern(w2["id"], {"einsatz": "2,50"})   # über MAX_EINSATZ
    with pytest.raises(AppFehler):
        app.bestaetigen([w1["id"], w2["id"]], probelauf=True, haken=False)  # ohne Haken nicht
    with pytest.raises(AppFehler):
        app.bestaetigen([w1["id"], w2["id"]], probelauf=False, haken=True)  # Probelauf ist an

    # 8. Ausführung im Probelauf gegen die nachgebaute Tipico-Seite
    szenarien = {}

    async def route(r):
        await tipico_route(r, szenarien["aktuell"])

    async with async_playwright() as pw:
        try:
            browser = await pw.chromium.launch(channel="chrome", headless=True)
        except Exception as ex:  # noqa: BLE001
            pytest.skip(f"Chrome nicht startbar: {ex}")
        ctx = await browser.new_context(locale="de-DE", timezone_id="Europe/Berlin")
        app.chrome.browser, app.chrome.context = browser, ctx
        await ctx.route("https://sports.tipico.de/**", route)
        ergebnisse = []
        for w, (heim, gast) in ((w1, ("Schalke 04", "Borussia Dortmund")), (w2, ("Hamburger SV", "Werder Bremen"))):
            szenarien["aktuell"] = TipicoSzenario(heim=heim, gast=gast, anpfiff=db.spiel(w["spiel_id"])["anpfiff"],
                                                  quoten=("2,15", "3,30", "3,50"))
            app.bestaetigen([w["id"]], probelauf=True, haken=True)
            for _ in range(200):
                await asyncio.sleep(0.2)
                if db.wette(w["id"])["status"] not in ("bestaetigt", "laeuft", "vorbereitung", "uebermittlung"):
                    break
            ergebnisse.append((db.wette(w["id"]), szenarien["aktuell"].platziert))
        await browser.close()
    app.chrome.browser = app.chrome.context = None

    for wette, platziert in ergebnisse:
        assert wette["status"] == "probelauf_ok", wette["grund"]
        assert platziert == []
        assert (SCREENSHOT_DIR / wette["screenshot_vor"]).exists()
    assert ergebnisse[1][0]["einsatz"] == 1.5

    # 9. Logbuch: jedes Spiel steht drin, Probelauf zählt nicht als „gesetzt"
    lb = app.logbuch(None, None)
    assert len(lb) == 2 and all(e["entscheidung"] == "nicht gesetzt" for e in lb)
    assert all(e["schatten"] for e in lb)
    assert app.status()["limits"]["tageseinsatz"] == 0
    csv = app.csv(None, None)
    assert "Schalke 04 – Borussia Dortmund" in csv and ";" in csv
