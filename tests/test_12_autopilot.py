"""Autopilot: läuft ohne Klick – Spieltag laden, 45 Min. vor Anpfiff analysieren, danach 1 € setzen."""
import json
import math
from datetime import datetime, timedelta, timezone

import pytest
from conftest import block, spiel_anlegen
from fakes import GRUND, P, REF, TIPICO, FakeFotMob

from wettsyndikat import datenblock, zeit
from wettsyndikat.app import App
from wettsyndikat.config import MODELLE
from wettsyndikat.db import jetzt_utc


def fertig_bewertet(db, sid, p=P, tipico=TIPICO):
    db.speichere_quoten(sid, "referenz", REF, anbieter="Pinnacle", quelle="oddsportal.com", anlass="analyse")
    db.speichere_quoten(sid, "tipico", tipico, anbieter="Tipico", quelle="tipico.de", anlass="analyse")
    for m in MODELLE:
        for r in ("1", "2", "3", "4"):
            daten = None
            if r != "2":
                pr = datenblock.pruefe(block(m, int(r), p[m], anpassungen=[GRUND] if m != "Gemini" else []),
                                       modell=m, erlaubte_runden=(int(r),), fair_prozent=None)
                daten = json.dumps(pr.daten)
            db.schreibe_runde(sid, m, r, status="fertig", gueltig=1, prompt="p", antwort="a", datenblock=daten)
    db.setze_spiel(sid, analyse_status="fertig", aufstellungen_offiziell=1)


@pytest.fixture
def app(cfg, db, monkeypatch):
    cfg.speichern({"autopilot.aktiv": True, "autopilot.modus": "alle", "autopilot.einsatz": 1.0})
    a = App(cfg, db)
    a.gestartet = []
    monkeypatch.setattr(a, "wette_starten", lambda wid: a.gestartet.append(wid) or True)
    db.setze_zustand("autopilot_spieltag", zeit.heute_lokal().isoformat())   # Laden hier nicht testen
    return a


async def test_spieltag_wird_einmal_am_tag_selbst_geladen(cfg, db):
    cfg.speichern({"autopilot.aktiv": True})
    a = App(cfg, db)
    fm = FakeFotMob()
    a.analyse.fotmob = fm
    anpfiff = datetime.now(timezone.utc).replace(second=0, microsecond=0) + timedelta(hours=5)
    fm.spiele = [{"id": "77", "liga": "1. Bundesliga", "heim": "Schalke 04", "auswaerts": "Borussia Dortmund",
                  "anpfiff": zeit.iso(anpfiff), "url": "u", "gestartet": False}]
    aufrufe = []
    orig = fm.spieltag

    async def zaehlen(d):
        aufrufe.append(d)
        return await orig(d)
    fm.spieltag = zaehlen
    await a.autopilot.takt()
    await a.autopilot.takt()
    assert len(aufrufe) == 1 and db.spiel("77") is not None
    assert db.zustand("autopilot_spieltag") == zeit.heute_lokal().isoformat()


async def test_analyse_startet_erst_45_minuten_vor_anpfiff(app, db, monkeypatch):
    gestartet = []
    monkeypatch.setattr(app.analyse, "starte", lambda ids: gestartet.extend(ids) or ids)
    spiel_anlegen(db, sid="1", minuten=60)
    spiel_anlegen(db, sid="2", minuten=44, heim="Hertha BSC", gast="Hannover 96")
    spiel_anlegen(db, sid="3", minuten=8, heim="Bochum", gast="Magdeburg")       # zu spät
    await app.autopilot.takt()
    assert gestartet == ["2"]


async def test_fehlende_referenzquote_nur_alle_15_minuten_neu_versuchen(app, db, monkeypatch):
    from wettsyndikat import autopilot as AP
    gestartet = []
    monkeypatch.setattr(app.analyse, "starte", lambda ids: gestartet.extend(ids) or ids)
    uhr = [1000.0]
    monkeypatch.setattr(AP.time, "monotonic", lambda: uhr[0])
    spiel_anlegen(db, sid="1", minuten=40, status="warte_quote")
    for _ in range(20):                      # zehn Minuten Takte zu 30 s: kein Neustart
        await app.autopilot.takt()
        uhr[0] += 30
    assert gestartet == []
    uhr[0] = 1000.0 + AP.QUOTE_PAUSE_S
    await app.autopilot.takt()
    await app.autopilot.takt()
    assert gestartet == ["1"]                # nach der Pause genau ein neuer Versuch
    uhr[0] += AP.QUOTE_PAUSE_S
    await app.autopilot.takt()
    assert gestartet == ["1", "1"]


async def test_setzt_1_euro_auf_jedes_analysierte_spiel(app, db):
    spiel_anlegen(db, sid="1", minuten=30)
    fertig_bewertet(db, "1")
    await app.autopilot.takt()
    w = db.eine("SELECT * FROM wetten WHERE spiel_id='1'")
    assert w["automatisch"] == 1 and w["einsatz"] == 1.0 and w["tipp"] == "1"
    assert w["mindestquote"] == math.floor(TIPICO["1"] * 0.98 * 100) / 100
    assert w["status"] == "bestaetigt" and w["probelauf"] == 1          # Probelauf-Schalter gilt
    assert app.gestartet == [w["id"]]
    await app.autopilot.takt()                                          # keine zweite Wette
    assert db.wert("SELECT COUNT(*) FROM wetten WHERE spiel_id='1'") == 1


async def test_auch_rotes_spiel_wird_gesetzt_und_als_uebersteuert_markiert(app, db):
    spiel_anlegen(db, sid="1", minuten=30)
    fertig_bewertet(db, "1", tipico={"1": 2.0, "X": 3.3, "2": 3.5})   # Edge negativ -> Rot E
    await app.autopilot.takt()
    w = db.eine("SELECT * FROM wetten WHERE spiel_id='1'")
    assert w["uebersteuert"] == 1 and w["status"] == "bestaetigt"


async def test_modus_gruen_setzt_nicht_auf_rote_spiele(app, cfg, db):
    cfg.speichern({"autopilot.modus": "gruen"})
    spiel_anlegen(db, sid="1", minuten=30)
    fertig_bewertet(db, "1", tipico={"1": 2.0, "X": 3.3, "2": 3.5})
    await app.autopilot.takt()
    assert db.wert("SELECT COUNT(*) FROM wetten") == 0
    assert "Keine Wette" in app.autopilot.letzte_meldung


async def test_harte_sperre_gilt_auch_fuer_den_autopiloten(app, db):
    for i in range(4):                                                  # 8 € heute schon gesetzt
        spiel_anlegen(db, sid=f"9{i}", heim=f"H{i}", gast=f"G{i}")
        db.ausfuehren("INSERT INTO wetten(spiel_id, tipp, einsatz, mindestquote, status, probelauf, erstellt, zeit_platziert)"
                      " VALUES(?,?,?,?,?,?,?,?)", (f"9{i}", "1", 2.0, 2.0, "platziert", 0, jetzt_utc(), jetzt_utc()))
    spiel_anlegen(db, sid="1", minuten=30)
    fertig_bewertet(db, "1")
    app.cfg.speichern({"probelauf": False})
    await app.autopilot.takt()
    w = db.eine("SELECT * FROM wetten WHERE spiel_id='1'")
    assert w["status"] == "nicht_platziert" and "Tageseinsatz" in w["grund"]
    assert app.gestartet == []


async def test_ohne_konsens_keine_wette(app, db):
    spiel_anlegen(db, sid="1", minuten=30, status="fertig")            # keine Runden, keine Quoten
    await app.autopilot.takt()
    assert db.wert("SELECT COUNT(*) FROM wetten") == 0


async def test_autopilot_aus_macht_nichts(app, cfg, db, monkeypatch):
    cfg.speichern({"autopilot.aktiv": False})
    gestartet = []
    monkeypatch.setattr(app.analyse, "starte", lambda ids: gestartet.extend(ids) or ids)
    spiel_anlegen(db, sid="1", minuten=40)
    spiel_anlegen(db, sid="2", minuten=30, heim="A", gast="B")
    fertig_bewertet(db, "2")
    await app.autopilot.takt()
    assert gestartet == [] and db.wert("SELECT COUNT(*) FROM wetten") == 0


def test_einschalten_verlangt_zusatzbestaetigung(cfg, db):
    from wettsyndikat.app import AppFehler
    a = App(cfg, db)
    with pytest.raises(AppFehler) as ex:
        a.einstellungen_speichern({"autopilot.aktiv": True}, bestaetigt=False)
    assert ex.value.code == 409 and ex.value.daten["lockerungen"][0]["feld"] == "autopilot.aktiv"
    a.einstellungen_speichern({"autopilot.aktiv": True}, bestaetigt=True)
    assert cfg.e("autopilot.aktiv") is True
    with pytest.raises(AppFehler):
        a.einstellungen_speichern({"autopilot.einsatz": 5}, bestaetigt=True)   # über Maximaleinsatz


async def test_manuelle_probelaeufe_blockieren_den_autopiloten_nicht(app, db):
    spiel_anlegen(db, sid="1", minuten=30)
    fertig_bewertet(db, "1")
    db.ausfuehren("INSERT INTO wetten(spiel_id, tipp, einsatz, mindestquote, status, probelauf, erstellt)"
                  " VALUES('1','1',1.0,2.0,'probelauf_ok',1,?)", (jetzt_utc(),))
    await app.autopilot.takt()
    assert db.wert("SELECT COUNT(*) FROM wetten WHERE spiel_id='1' AND automatisch=1") == 1


async def test_notaus_schliesst_alles(cfg, db, monkeypatch):
    """NOT-AUS: Autopilot aus, KI-Brücke beendet, Wettsyndikat-Chrome geschlossen, App beendet."""
    import asyncio
    cfg.speichern({"autopilot.aktiv": True, "notaus.alles_schliessen": True})
    a = App(cfg, db)
    ereignisse = []

    async def bruecke_beenden():
        ereignisse.append("bruecke")

    async def chrome_schliessen():
        ereignisse.append("chrome")
        return True
    monkeypatch.setattr(a.bruecke, "beenden", bruecke_beenden)
    monkeypatch.setattr(a.chrome, "browser_schliessen", chrome_schliessen)
    monkeypatch.setattr(a, "beenden", lambda: ereignisse.append("app"))
    aus = await a.not_aus()
    assert aus["geschlossen"] is True and aus["chrome_geschlossen"] is True
    assert cfg.e("autopilot.aktiv") is False
    await asyncio.sleep(1.2)                       # App beendet sich kurz nach der Antwort
    assert ereignisse == ["bruecke", "chrome", "app"]
