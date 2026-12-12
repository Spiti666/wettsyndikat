"""Webserver und Oberfläche: API-Abläufe und alle Bildschirme im echten Chrome."""
import asyncio
import json
import socket
import threading
import time
from unittest.mock import AsyncMock

import pytest
import uvicorn
from conftest import spiel_anlegen
from fastapi.testclient import TestClient
from playwright.async_api import async_playwright

from wettsyndikat.app import App
from wettsyndikat.config import MODELLE
from wettsyndikat.db import jetzt_utc
from wettsyndikat.server import erstelle_app


def bewertet_gruen(db, sid):
    """Legt fertige Runden an, sodass das Spiel grün ist."""
    from conftest import block
    from fakes import GRUND, P, REF, TIPICO
    from wettsyndikat import datenblock
    db.speichere_quoten(sid, "referenz", REF, anbieter="Pinnacle", quelle="oddsportal.com", anlass="analyse")
    db.speichere_quoten(sid, "tipico", TIPICO, anbieter="Tipico", quelle="tipico.de", anlass="analyse")
    for m in MODELLE:
        for r in ("1", "2", "3", "4"):
            daten = None
            if r != "2":
                pr = datenblock.pruefe(block(m, int(r), P[m], anpassungen=[GRUND] if m != "Gemini" else []), modell=m,
                                       erlaubte_runden=(int(r),), fair_prozent=None)
                daten = json.dumps(pr.daten)
            db.schreibe_runde(sid, m, r, status="fertig", gueltig=1, prompt="p", antwort="a", datenblock=daten)
    db.setze_spiel(sid, analyse_status="fertig", aufstellungen_offiziell=1)


@pytest.fixture
def client(cfg, db):
    kern = App(cfg, db)
    kern.chrome.verbinden = AsyncMock(return_value=False)
    with TestClient(erstelle_app(kern)) as c:
        c.kern = kern
        yield c


def test_status_und_erststart(client):
    s = client.get("/api/status").json()
    assert s["probelauf"] is True and s["erststart_hinweise"] is True
    assert set(s["ki"]["modelle"]) == set(MODELLE)
    assert s["notaus"]["aktiv"] is False
    assert client.post("/api/erststart").json() == {"ok": True}
    assert client.get("/api/status").json()["erststart_hinweise"] is False


def test_einstellungen_lockern_braucht_zusatzbestaetigung(client):
    r = client.post("/api/einstellungen", json={"aenderungen": {"grenzen.max_einsatz": 3}})
    assert r.status_code == 409 and r.json()["lockerungen"][0]["feld"] == "grenzen.max_einsatz"
    r = client.post("/api/einstellungen", json={"aenderungen": {"probelauf": False}})
    assert r.status_code == 409
    r = client.post("/api/einstellungen", json={"aenderungen": {"grenzen.max_einsatz": 1.5}})  # strenger: ok
    assert r.status_code == 200
    r = client.post("/api/einstellungen", json={"aenderungen": {"grenzen.max_einsatz": 2}, "bestaetigt": True})
    assert r.status_code == 200 and r.json()["werte"]["grenzen"]["max_einsatz"] == 2
    r = client.post("/api/einstellungen", json={"aenderungen": {"grenzen.standardeinsatz": 5}, "bestaetigt": True})
    assert r.status_code == 400  # Standardeinsatz über Maximaleinsatz
    r = client.post("/api/einstellungen", json={"aenderungen": {"grenzen.passwort": "x"}})
    assert r.status_code == 400
    r = client.post("/api/einstellungen", json={"aenderungen": {"adapter.GPT": "lokal"}})
    assert r.status_code == 400


def test_gewichte_vor_dem_modellwechsel_sind_nicht_uebernehmbar(client):
    client.kern.db.setze_zustand("gewichte_vorschlag", {
        "gewichte": {"Claude": 0.3, "Gemini": 0.4, "GPT": 0.3}, "status": "offen",
    })
    assert client.get("/api/einstellungen").json()["gewichte_vorschlag"] is None
    assert client.post("/api/gewichte/uebernehmen").status_code == 400


def test_wettzettel_gegen_empfehlung_und_sperren(client):
    db = client.kern.db
    spiel_anlegen(db, sid="1001")
    spiel_anlegen(db, sid="1002", heim="Hertha BSC", gast="Hannover 96", status="fehler")
    bewertet_gruen(db, "1001")
    w = client.post("/api/wettzettel", json={"spiel_id": "1001"}).json()
    assert w["tipp"] == "1" and w["uebersteuert"] == 0
    r = client.post("/api/wettzettel", json={"spiel_id": "1001"})
    assert r.status_code == 400  # zweimal dasselbe Spiel
    r = client.post("/api/wettzettel", json={"spiel_id": "1002"})
    assert r.status_code == 409 and r.json()["warnung"] == "gegen_empfehlung"
    w2 = client.post("/api/wettzettel", json={"spiel_id": "1002", "uebersteuern": True}).json()
    assert w2["uebersteuert"] == 1
    assert client.patch(f"/api/wettzettel/{w['id']}", json={"einsatz": "2,50"}).status_code == 400
    assert client.post("/api/bestaetigen", json={"wette_ids": [w["id"]], "probelauf": True}).status_code == 400
    # Tageslimit: bereits 7,50 € echte Einsätze heute
    for i in range(3):
        spiel_anlegen(db, sid=f"9{i}", heim=f"H{i}", gast=f"G{i}")
        db.ausfuehren("INSERT INTO wetten(spiel_id, tipp, einsatz, mindestquote, status, probelauf, erstellt, zeit_platziert)"
                      " VALUES(?,?,?,?,?,?,?,?)", (f"9{i}", "1", 2.5 if i < 3 else 0, 2.0, "platziert", 0, jetzt_utc(), jetzt_utc()))
    r = client.post("/api/bestaetigen", json={"wette_ids": [w["id"]], "probelauf": True, "haken": True})
    assert r.status_code == 409 and "Tageseinsatz" in r.json()["fehler"]


def test_notaus_und_freigabe(client):
    r = client.post("/api/notaus").json()
    assert "gestoppt" in r
    assert client.get("/api/status").json()["notaus"]["aktiv"] is True
    assert client.post("/api/analyse/starten", json={}).status_code == 423
    client.post("/api/notaus/freigeben")
    assert client.get("/api/status").json()["notaus"]["aktiv"] is False


def test_csv_und_seiten(client):
    db = client.kern.db
    spiel_anlegen(db, sid="1001")
    bewertet_gruen(db, "1001")
    client.get("/api/spiel/1001")
    r = client.get("/api/logbuch.csv")
    assert r.status_code == 200 and "Schalke 04 – Borussia Dortmund" in r.text
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/screenshots/../config/einstellungen.yaml").status_code == 404


# ---------------------------------------------------------------------------------------------
def freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def test_alle_bildschirme_ohne_javascript_fehler(cfg, tmp_path):
    from wettsyndikat.db import DB
    db = DB(tmp_path / "ui.sqlite")
    kern = App(cfg, db)
    kern.chrome.verbinden = AsyncMock(return_value=False)
    spiel_anlegen(db, sid="1001")
    spiel_anlegen(db, sid="1002", heim="Hertha BSC", gast="Hannover 96")
    bewertet_gruen(db, "1001")
    db.setze_zustand("spieltag", db.spiel("1001")["datum"])
    port = freier_port()
    server = uvicorn.Server(uvicorn.Config(erstelle_app(kern), host="127.0.0.1", port=port, log_level="warning"))
    faden = threading.Thread(target=server.run, daemon=True)
    faden.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    fehler = []
    try:
        async with async_playwright() as pw:
            try:
                browser = await pw.chromium.launch(channel="chrome", headless=True)
            except Exception as ex:  # noqa: BLE001
                pytest.skip(f"Chrome nicht startbar: {ex}")
            page = await browser.new_page(locale="de-DE")
            page.on("pageerror", lambda e: fehler.append(str(e)))
            page.on("console", lambda m: fehler.append(m.text) if m.type == "error" else None)
            basis = f"http://127.0.0.1:{port}/"
            await page.goto(basis + "#/start")
            await page.get_by_text("Zwei wichtige Hinweise").wait_for()
            await page.get_by_label("Ich habe beide Hinweise gelesen.").check()
            await page.get_by_role("button", name="Verstanden").click()
            await page.locator("#modal").wait_for(state="hidden")
            await page.set_viewport_size({"width": 390, "height": 844})
            await page.locator(".vorschau").wait_for()
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            await page.set_viewport_size({"width": 1366, "height": 820})
            for route, text in [("spieltag", "Bester Edge"), ("spiel/1001", "Regel-Check"), ("wettzettel", "Wettzettel"),
                                ("ausfuehrung", "Ausführung"), ("logbuch", "Logbuch"), ("auswertung", "Durchschnittlicher CLV"),
                                ("einstellungen", "Seiten-Diagnose")]:
                await page.goto(basis + "#/" + route)
                await page.get_by_text(text).first.wait_for(timeout=8000)
            # Spieldetail -> Wettzettel -> Bestätigungsdialog
            await page.goto(basis + "#/spiel/1001")
            await page.get_by_role("button", name="Auf den Wettzettel").click()
            await page.get_by_role("button", name="Weiter zur Bestätigung").click()
            knopf = page.get_by_role("button", name="Jetzt bei Tipico setzen")
            assert await knopf.is_disabled()
            await page.get_by_label("Ich bestätige diese Wetten").check()
            assert await knopf.is_enabled()
            await page.get_by_role("button", name="Abbrechen").click()
            # Serverausfall und Wiederkehr in einer geöffneten Seite ohne automatische Freigabe.
            await page.route("**/api/status", lambda route: route.fulfill(json={}))
            await page.evaluate("takt()")
            await page.locator("#offline").wait_for(timeout=5000)
            assert await page.locator("#inhalt").evaluate("el => el.inert")
            await page.unroute("**/api/status")
            await page.evaluate("takt()")
            await page.locator("#offline").wait_for(state="hidden", timeout=5000)
            assert not await page.locator("#inhalt").evaluate("el => el.inert")
            assert len(db.wetten_mit_status("entwurf")) == 1
            # NOT-AUS ist auf jedem Bildschirm sichtbar und funktioniert
            await page.get_by_role("button", name="NOT-AUS").click()
            await page.get_by_text("NOT-AUS aktiv.").wait_for()
            await page.screenshot(path=str(tmp_path / "oberflaeche.png"), full_page=True)
            await browser.close()
    finally:
        server.should_exit = True
        faden.join(timeout=10)
    assert fehler == [], fehler
