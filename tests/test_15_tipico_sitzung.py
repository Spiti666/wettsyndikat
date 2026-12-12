"""Reine Testseiten für die Wiederanmeldung. Kein Kontakt mit einem Wettkonto."""
from contextlib import asynccontextmanager
from unittest.mock import Mock

import pytest
from mockseiten import MockChrome

from wettsyndikat.app import App
from wettsyndikat.notaus import NotAusAktiv


START = "https://sports.tipico.de/de/"
LOGIN = "https://account.tipico.de/de/login"
KONTO = '<header><button data-testid="account-balance-button">25,00 €</button></header>'
KNOPF = f'<button data-testid="MobileLoginButton" onclick="location.href=\'{LOGIN}\'">Anmelden</button>'
SPORT = f"<header>{KNOPF}</header>"


@asynccontextmanager
async def simulation(cfg, db, start=SPORT, ziel="<input type=password>"):
    app = App(cfg.kopie_mit({"vorbereitung.aktiv": True, "vorbereitung.tipico_anmeldung": True}), db)
    app.erststart_bestaetigen()
    aufrufe = []
    seiten = {START: start, LOGIN: ziel}

    async def route(r):
        adresse = r.request.url
        aufrufe.append((r.request.method, adresse))
        if adresse not in seiten or r.request.method != "GET":
            await r.abort()
            return
        await r.fulfill(body="<!doctype html><meta charset=utf-8>" + seiten[adresse], content_type="text/html")

    async with MockChrome(app.cfg, app.notaus) as chrome:
        app.chrome = app.tipico.chrome = chrome
        await chrome.context.route("**/*", route)
        yield app, aufrufe, seiten
        assert not chrome.offene_tabs
        assert not db.wert("SELECT count(*) FROM wetten")
        assert all(m == "GET" and url in seiten for m, url in aufrufe)


async def test_gueltige_sitzung_trotz_altem_tab(cfg, db):
    async with simulation(cfg, db) as (app, aufrufe, seiten):
        tab = await app.chrome.context.new_page()
        await tab.goto(START)
        seiten[START] = KONTO
        ergebnis = await app.tipico.status(anmelden=app.vorbereitung.anmeldung_erlaubt)
        assert ergebnis["eingeloggt"] and ergebnis["kontostand"] == 25
        assert await tab.get_by_role("button", name="Anmelden").is_visible()
        assert aufrufe == [("GET", START), ("GET", START)]


async def test_sitzung_kehrt_ueber_anmelden_zurueck(cfg, db):
    async with simulation(cfg, db, ziel=f"<script>location.replace('{START}')</script>") as (app, aufrufe, seiten):
        # Die Sportseite erscheint nach dem Besuch der Loginseite angemeldet.
        seiten[START] += f"""<script>if (document.referrer.startsWith('https://account.tipico.de/'))
            document.body.innerHTML = '{KONTO}'</script>"""
        ergebnis = await app.tipico.status(anmelden=app.vorbereitung.anmeldung_erlaubt)
        assert ergebnis["eingeloggt"] and ergebnis["grund"] == "Sitzung wiederhergestellt"
        assert aufrufe == [("GET", START), ("GET", LOGIN), ("GET", START)]


@pytest.mark.parametrize("feld,hinweis", [
    ("<input type=password>", "Anmeldung"),
    ("<p>Captcha</p>", "Sicherheitsprüfung"),
    ('<input autocomplete="one-time-code">', "Sicherheitsprüfung"),
    ('<div role=dialog>Unklarer Dialog</div>', "nicht eindeutig"),
])
async def test_stopp_ohne_absenden_oder_wiederholung(cfg, db, feld, hinweis):
    ziel = f'<form method="post">{feld}<button type="submit">Anmelden</button></form>'
    async with simulation(cfg, db, ziel=ziel) as (app, aufrufe, seiten):
        for _ in range(2):
            e = await app.tipico.status(anmelden=app.vorbereitung.anmeldung_erlaubt)
            assert not e["eingeloggt"] and e["kontostand"] is None and hinweis in e["grund"]
        assert aufrufe.count(("GET", LOGIN)) == 1
        seiten[START] = KONTO
        assert (await app.tipico.status(anmelden=app.vorbereitung.anmeldung_erlaubt))["eingeloggt"]


@pytest.mark.parametrize("inhalt", [
    f"<header><form>{KNOPF}</form></header>", f"<header>{KNOPF}{KNOPF}</header>",
    SPORT + "<p>Captcha</p>", SPORT + "<input type=password>",
    SPORT + '<input autocomplete="one-time-code">',
    SPORT + KONTO,
    f'<header><div data-testid="betslip">{KNOPF}</div></header>',
])
async def test_keine_unsichere_navigation(cfg, db, inhalt):
    async with simulation(cfg, db, start=inhalt) as (app, aufrufe, _):
        assert not (await app.tipico.status(anmelden=app.vorbereitung.anmeldung_erlaubt))["eingeloggt"]
        assert aufrufe == [("GET", START)]


async def test_offene_loginseite_bleibt_unveraendert(cfg, db):
    async with simulation(cfg, db) as (app, aufrufe, _):
        tab = await app.chrome.context.new_page()
        await tab.goto(LOGIN)
        assert not (await app.tipico.status(anmelden=app.vorbereitung.anmeldung_erlaubt))["eingeloggt"]
        assert await tab.locator('input[type="password"]').is_visible()
        assert aufrufe == [("GET", LOGIN), ("GET", START)]


async def test_unerwartetes_ziel_gilt_nicht_als_angemeldet(cfg, db):
    fremd = "https://sports.tipico.de.example.test/de/?privat=geheim"
    async with simulation(cfg, db, ziel=f"<script>location.replace('{fremd}')</script>") as (app, aufrufe, seiten):
        seiten[fremd] = KONTO + SPORT
        ergebnis = await app.tipico.status(anmelden=app.vorbereitung.anmeldung_erlaubt)
        assert not ergebnis["eingeloggt"] and ergebnis["kontostand"] is None
        assert "geheim" not in str(ergebnis) + str(app.protokoll())
        assert aufrufe == [("GET", START), ("GET", LOGIN), ("GET", fremd)]


async def test_keine_navigation_bei_umstellung_waehrend_laden(cfg, db):
    async with simulation(cfg, db) as (app, aufrufe, _):
        erlaubt = Mock(side_effect=[True, False])
        assert not (await app.tipico.status(anmelden=erlaubt))["eingeloggt"]
        assert aufrufe == [("GET", START)]


async def test_diagnose_bestaetigt_nichts_und_notaus_verhindert_abruf(cfg, db):
    async with simulation(cfg, db) as (app, aufrufe, _):
        assert not (await app.tipico.status())["eingeloggt"]
        await app.notaus.ausloesen()
        with pytest.raises(NotAusAktiv):
            await app.tipico.status(anmelden=app.vorbereitung.anmeldung_erlaubt)
        assert aufrufe == [("GET", START)]


def test_freigabe_nur_fuer_lokale_vorbereitung_ohne_auftrag(cfg, db):
    app = App(cfg.kopie_mit({"vorbereitung.aktiv": True, "vorbereitung.tipico_anmeldung": True}), db)
    assert not app.vorbereitung.anmeldung_erlaubt()
    app.erststart_bestaetigen()
    assert app.vorbereitung.anmeldung_erlaubt()
    app._laufende_wetten.add(1)
    assert not app.vorbereitung.anmeldung_erlaubt()
    app._laufende_wetten.clear()
    for feld, wert in (("vorbereitung.tipico_anmeldung", False), ("vorbereitung.aktiv", False),
                       ("autopilot.aktiv", True), ("chrome.cdp_url", "http://127.0.0.1:9333")):
        alt = app.cfg.e(feld)
        app.cfg.speichern({feld: wert})
        assert not app.vorbereitung.anmeldung_erlaubt()
        app.cfg.speichern({feld: alt})
