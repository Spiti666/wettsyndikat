"""Abnahmetest 3 – Sperren: über dem Maximaleinsatz, über dem Tageslimit und
zweimal auf dasselbe Spiel setzen; die App verweigert jedes Mal."""
import pytest
from conftest import spiel_anlegen

from wettsyndikat.db import jetzt_utc
from wettsyndikat.sperren import SperreVerletzt, limit_status, pruefe_bestaetigung, pruefe_wette


def wette(db, spiel_id, *, einsatz=1.0, status="platziert", probelauf=0, gewinn=None, tipp="1"):
    return db.ausfuehren(
        "INSERT INTO wetten(spiel_id, tipp, einsatz, mindestquote, status, probelauf, erstellt, bestaetigt_um, zeit_platziert, gewinn)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        (spiel_id, tipp, einsatz, 2.0, status, probelauf, jetzt_utc(), jetzt_utc(), jetzt_utc(), gewinn),
    )


def test_ueber_maximaleinsatz(cfg, db):
    spiel_anlegen(db)
    with pytest.raises(SperreVerletzt) as ex:
        pruefe_wette(db, cfg, spiel_id="1001", tipp="1", einsatz=2.01, mindestquote=2.0, probelauf=False)
    assert "Maximaleinsatz" in ex.value.grund
    pruefe_wette(db, cfg, spiel_id="1001", tipp="1", einsatz=2.00, mindestquote=2.0, probelauf=False)  # genau 2 € ok


def test_ueber_tageslimit(cfg, db):
    for i in range(5):
        spiel_anlegen(db, sid=str(2000 + i), heim=f"H{i}", gast=f"G{i}")
    for i in range(3):
        wette(db, str(2000 + i), einsatz=2.0)  # 6 € gesetzt
    spiel_anlegen(db, sid="3000", heim="X", gast="Y")
    pruefe_wette(db, cfg, spiel_id="3000", tipp="1", einsatz=2.0, mindestquote=2.0, probelauf=False)  # 8 € ok
    wette(db, "3000", einsatz=2.0)  # jetzt 8 € gesetzt
    spiel_anlegen(db, sid="3001", heim="X2", gast="Y2")
    with pytest.raises(SperreVerletzt) as ex:
        pruefe_wette(db, cfg, spiel_id="3001", tipp="1", einsatz=0.10, mindestquote=2.0, probelauf=False)
    assert "Tageseinsatz wäre 8.10" in ex.value.grund
    db.ausfuehren("DELETE FROM wetten WHERE spiel_id='3000'")
    with pytest.raises(SperreVerletzt) as ex:
        pruefe_bestaetigung(db, cfg, [
            {"spiel_id": "2003", "tipp": "1", "einsatz": 1.5, "mindestquote": 2.0},
            {"spiel_id": "2004", "tipp": "X", "einsatz": 1.0, "mindestquote": 3.0},
        ], probelauf=False)
    assert "Tageseinsatz wäre 8.50" in ex.value.grund


def test_zweimal_dasselbe_spiel(cfg, db):
    spiel_anlegen(db)
    wette(db, "1001", status="platziert")
    with pytest.raises(SperreVerletzt) as ex:
        pruefe_wette(db, cfg, spiel_id="1001", tipp="2", einsatz=1.0, mindestquote=2.0, probelauf=False)
    assert "bereits eine Wette" in ex.value.grund


def test_zweimal_dasselbe_spiel_in_einer_bestaetigung(cfg, db):
    spiel_anlegen(db)
    with pytest.raises(SperreVerletzt) as ex:
        pruefe_bestaetigung(db, cfg, [
            {"spiel_id": "1001", "tipp": "1", "einsatz": 1.0, "mindestquote": 2.0},
            {"spiel_id": "1001", "tipp": "X", "einsatz": 1.0, "mindestquote": 3.0},
        ], probelauf=False)
    assert "eine Wette pro Spiel" in ex.value.grund


def test_unklare_wette_blockiert_das_spiel(cfg, db):
    spiel_anlegen(db)
    wette(db, "1001", status="unklar")
    with pytest.raises(SperreVerletzt):
        pruefe_wette(db, cfg, spiel_id="1001", tipp="1", einsatz=1.0, mindestquote=2.0, probelauf=False)


def test_tagesverlustlimit(cfg, db):
    for i in range(3):
        spiel_anlegen(db, sid=str(4000 + i), heim=f"H{i}", gast=f"G{i}")
        wette(db, str(4000 + i), einsatz=2.0, gewinn=-2.0)  # -6 €
    spiel_anlegen(db, sid="5000", heim="A", gast="B")
    st = limit_status(db, cfg)
    assert st.tagesverlust_erreicht and st.gesperrt
    with pytest.raises(SperreVerletzt) as ex:
        pruefe_wette(db, cfg, spiel_id="5000", tipp="1", einsatz=0.5, mindestquote=2.0, probelauf=False)
    assert "Tagesverlustlimit" in ex.value.grund


def test_anpfiff_zu_nah(cfg, db):
    spiel_anlegen(db, minuten=4)
    with pytest.raises(SperreVerletzt) as ex:
        pruefe_wette(db, cfg, spiel_id="1001", tipp="1", einsatz=1.0, mindestquote=2.0, probelauf=False)
    assert "Anpfiff" in ex.value.grund


def test_unsinnige_eingaben(cfg, db):
    spiel_anlegen(db)
    for e in (0, -1, 1.005, "abc"):
        with pytest.raises(SperreVerletzt):
            pruefe_wette(db, cfg, spiel_id="1001", tipp="1", einsatz=e, mindestquote=2.0, probelauf=False)
    with pytest.raises(SperreVerletzt):
        pruefe_wette(db, cfg, spiel_id="1001", tipp="Heim", einsatz=1, mindestquote=2.0, probelauf=False)
    with pytest.raises(SperreVerletzt):
        pruefe_wette(db, cfg, spiel_id="1001", tipp="1", einsatz=1, mindestquote=1.0, probelauf=False)


def test_probelauf_wetten_zaehlen_nicht_zum_limit(cfg, db):
    spiel_anlegen(db)
    wette(db, "1001", einsatz=2.0, status="probelauf_ok", probelauf=1)
    assert limit_status(db, cfg).tageseinsatz == 0
    pruefe_wette(db, cfg, spiel_id="1001", tipp="1", einsatz=2.0, mindestquote=2.0, probelauf=False)
