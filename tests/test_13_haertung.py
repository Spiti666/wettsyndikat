"""Härtung vor Echtgeld: Einstellungen, Abrechnung nach Klärung, Wettfenster bei der Rückfrage,
Autopilot-Mindestquote, lokale Schnittstelle, Datenqualität, ausgelieferte Konfiguration."""
import json
import math
import os
import shutil

import pytest
from conftest import PROJEKT, spiel_anlegen
from fastapi.testclient import TestClient

from wettsyndikat import datenblock
from wettsyndikat.app import App, AppFehler
from wettsyndikat.config import Konfig
from wettsyndikat.db import jetzt_utc
from wettsyndikat.sperren import SperreVerletzt, limit_status, pruefe_wette


def wette(db, sid, **f):
    werte = {"tipp": "1", "einsatz": 2.0, "mindestquote": 2.0, "status": "platziert", "probelauf": 0,
             "zeitpunkt": "sofort", **f}
    spalten = ["spiel_id", "erstellt", *werte]
    return db.ausfuehren(f"INSERT INTO wetten({', '.join(spalten)}) VALUES({', '.join('?' * len(spalten))})",
                         (sid, jetzt_utc(), *werte.values()))


# -- 3. Einstellungen ----------------------------------------------------------------------------
def test_schreibfehler_aendert_die_laufenden_einstellungen_nicht(cfg, monkeypatch):
    assert cfg.e("probelauf") is True

    def kaputt(*a, **k):
        raise OSError("Datenträger voll")
    monkeypatch.setattr(os, "replace", kaputt)
    with pytest.raises(OSError):
        cfg.speichern({"probelauf": False})
    assert cfg.e("probelauf") is True                     # im laufenden Prozess unverändert


@pytest.mark.parametrize("wert", ["nan", "inf", float("nan"), "-inf"])
def test_nicht_endliche_werte_werden_abgelehnt(cfg, wert):
    with pytest.raises(ValueError):
        cfg.pruefe_aenderungen({"grenzen.max_tageseinsatz": wert})


def test_ungueltiger_grenzwert_sperrt(cfg, db):
    spiel_anlegen(db)
    k = cfg.kopie_mit({"grenzen.max_tageseinsatz": float("nan")})   # z. B. von Hand in die Datei geschrieben
    assert limit_status(db, k).gesperrt
    with pytest.raises(SperreVerletzt):
        pruefe_wette(db, k, spiel_id="1001", tipp="1", einsatz=1.0, mindestquote=2.0, probelauf=False)


# -- 4. Abrechnung nach nachträglicher Klärung ---------------------------------------------------
def test_manuelle_klaerung_rechnet_sofort_ab_und_zaehlt_ins_verlustlimit(cfg, db):
    a = App(cfg, db)
    for i in range(2):                                     # 4 € Verlust heute
        spiel_anlegen(db, sid=f"8{i}", heim=f"H{i}", gast=f"G{i}")
        wette(db, f"8{i}", gewinn=-2.0, ergebnis="verloren")
    spiel_anlegen(db, sid="1001")
    a.ergebnis_manuell("1001", 0, 2)                        # Endstand zuerst: Auswärtssieg
    wid = wette(db, "1001", status="unklar")
    a.unklar_aufloesen(wid, True, "TIP-1", 2.1)             # danach als platziert geklärt
    w = db.wette(wid)
    assert w["gewinn"] == -2.0 and w["ergebnis"] == "verloren"
    assert limit_status(db, cfg).tagesverlust_erreicht      # 6 € erreicht


def test_nachberechnung_beim_start(cfg, db):
    spiel_anlegen(db)
    db.setze_spiel("1001", ergebnis="X", tore_heim=1, tore_auswaerts=1)
    wid = wette(db, "1001", quote_erhalten=3.4)             # platziert, aber nie abgerechnet
    assert App(cfg, db).nachberechnen() == 1
    assert db.wette(wid)["gewinn"] == -2.0


# -- 5. Rückfrage und Wettfenster ------------------------------------------------------------------
def test_rueckfrage_respektiert_das_gewaehlte_wettfenster(cfg, db):
    cfg.speichern({"wettfenster.min_minuten_vor_anpfiff": 2})
    a = App(cfg, db)
    spiel_anlegen(db, minuten=4, status="fertig")
    wid = wette(db, "1001", status="rueckfrage", zeitpunkt="fenster", einsatz=1.0, probelauf=1)
    with pytest.raises(AppFehler) as ex:
        a.rueckfrage(wid, "setzen")
    assert ex.value.code == 409 and "Wettfenster" in ex.value.text
    assert db.wette(wid)["status"] == "rueckfrage"


# -- Autopilot: Mindestquote im Modus „nur grün“ ----------------------------------------------------
async def test_autopilot_gruen_mindestquote_nicht_unter_der_ampel(cfg, db, monkeypatch):
    from test_12_autopilot import fertig_bewertet
    from wettsyndikat import ampel, zeit
    cfg.speichern({"autopilot.aktiv": True, "autopilot.modus": "gruen", "autopilot.mindestquote_toleranz": 0.05})
    a = App(cfg, db)
    monkeypatch.setattr(a, "wette_starten", lambda wid: True)
    db.setze_zustand("autopilot_spieltag", zeit.heute_lokal().isoformat())
    spiel_anlegen(db, sid="1", minuten=30)
    fertig_bewertet(db, "1")
    ampel_mq = ampel.bewerte(db, cfg, "1")["mindestquoten"]["1"]
    await a.autopilot.takt()
    w = db.eine("SELECT * FROM wetten WHERE spiel_id='1'")
    assert w["mindestquote"] >= ampel_mq                    # 2,15 × 0,95 = 2,04 wäre darunter


# -- Lokale Schnittstelle ----------------------------------------------------------------------------
@pytest.fixture
def client(cfg, db):
    from unittest.mock import AsyncMock
    kern = App(cfg, db)
    kern.chrome.verbinden = AsyncMock(return_value=False)
    with TestClient(__import__("wettsyndikat.server", fromlist=["x"]).erstelle_app(kern)) as c:
        yield c


def test_fremder_host_und_fremde_herkunft_werden_abgelehnt(client):
    assert client.get("/api/status", headers={"host": "boese.example:8765"}).status_code == 403
    r = client.post("/api/notaus", headers={"origin": "https://boese.example"})
    assert r.status_code == 403
    r = client.post("/api/einstellungen", json={"aenderungen": {"probelauf": False}, "bestaetigt": True},
                    headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403


def test_bestaetigung_verlangt_echte_booleans(client):
    db = client.app.state.kern.db
    spiel_anlegen(db)
    wid = wette(db, "1001", status="entwurf", einsatz=1.0, probelauf=1)
    r = client.post("/api/bestaetigen", json={"wette_ids": [wid], "probelauf": True, "haken": "true"})
    assert r.status_code == 400                             # "true" als Text zählt nicht
    r = client.post("/api/bestaetigen", json={"wette_ids": [wid], "probelauf": "false", "haken": True})
    assert r.status_code == 400
    r = client.post("/api/einstellungen", json={"aenderungen": {"grenzen.max_einsatz": 3}, "bestaetigt": "ja"})
    assert r.status_code == 409                             # keine Zusatzbestätigung


# -- Datenqualität ----------------------------------------------------------------------------------
def test_datenblock_mit_anderer_paarung_wird_abgelehnt():
    from conftest import block
    from wettsyndikat.teams import TeamZuordnung
    pr = datenblock.pruefe(block("Claude", 1, (45.4, 28.1, 26.5), spiel="Bayern München – VfB Stuttgart"),
                           modell="Claude", erlaubte_runden=(1,), fair_prozent=None,
                           paarung_ok=lambda t: "Schalke" in t and "Dortmund" in t)
    assert not pr.gueltig and "passt nicht zur analysierten Paarung" in pr.fehlertext


def test_offizielle_aufstellung_braucht_beide_teams_vollstaendig(cfg):
    from wettsyndikat.daten.fotmob import FotMob
    fm = FotMob(cfg)
    elf = [{"name": f"S{i}"} for i in range(11)]
    halb = {"content": {"lineup": {"lineupType": "standard", "homeTeam": {"starters": [{"name": "A"}]},
                                   "awayTeam": {"starters": elf}}}}
    assert fm.aufstellung(halb)["offiziell"] is False
    voll = {"content": {"lineup": {"lineupType": "standard", "homeTeam": {"starters": elf}, "awayTeam": {"starters": elf}}}}
    assert fm.aufstellung(voll)["offiziell"] is True


async def test_verlegtes_spiel_bekommt_das_neue_datum(cfg, db):
    from datetime import date, datetime, timedelta, timezone
    from fakes import FakeFotMob
    from wettsyndikat import zeit
    from wettsyndikat.analyse import Analyse
    from wettsyndikat.notaus import NotAus
    alt = spiel_anlegen(db, sid="55", minuten=120)
    neu = (datetime.now(timezone.utc) + timedelta(days=1, hours=2)).replace(second=0, microsecond=0)
    fm = FakeFotMob()
    fm.spiele = [{"id": "55", "liga": "1. Bundesliga", "heim": alt["heim"], "auswaerts": alt["auswaerts"],
                  "anpfiff": zeit.iso(neu), "url": "u", "gestartet": False}]
    an = Analyse(cfg, db, None, NotAus(), fm, None, None, None)
    await an.spieltag_laden(zeit.datum_lokal(neu))
    assert db.spiel("55")["datum"] == zeit.datum_lokal(neu).isoformat()
    assert [s["id"] for s in db.spiele_am(zeit.datum_lokal(neu).isoformat())] == ["55"]


# -- Ausgelieferte Konfiguration (nicht die festen Testwerte) ---------------------------------------
def test_ausgelieferte_mindestabstand_grenze_wirkt(tmp_path, db):
    ziel = tmp_path / "ausgeliefert"
    shutil.copytree(PROJEKT / "config", ziel)
    k = Konfig(ziel)
    grenze = k.f("wettfenster.min_minuten_vor_anpfiff")
    assert math.isfinite(grenze) and grenze > 0
    spiel_anlegen(db, sid="1", minuten=grenze + 1.5)
    pruefe_wette(db, k, spiel_id="1", tipp="1", einsatz=1.0, mindestquote=2.0, probelauf=True)   # erlaubt
    spiel_anlegen(db, sid="2", minuten=max(grenze - 0.5, 0.1), heim="A", gast="B")
    with pytest.raises(SperreVerletzt):
        pruefe_wette(db, k, spiel_id="2", tipp="1", einsatz=1.0, mindestquote=2.0, probelauf=True)
