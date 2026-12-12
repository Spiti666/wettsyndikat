"""Tipps für jedes Spiel und Kombi-Vorschläge."""
import json

import pytest
from conftest import spiel_anlegen
from fastapi.testclient import TestClient

from wettsyndikat import tipps
from wettsyndikat.app import App


def bew(kons, tipico=None, ampel="rot", empfehlung=None, fair=None, tendenzen=("1", "1")):
    return {"konsens": dict(zip("1X2", kons)), "tipico": {"quoten": dict(zip("1X2", tipico))} if tipico else None,
            "fair": dict(zip("1X2", fair)) if fair else None, "ampel": ampel, "empfehlung": empfehlung,
            "argumente": {m: {"tendenz": t} for m, t in zip(("Claude", "Gemini"), tendenzen)}}


def test_prognose_waehlt_wahrscheinlichsten_ausgang_auch_ohne_value():
    pg = tipps.prognose(bew((0.62, 0.22, 0.16), tipico=(1.45, 4.6, 6.5), fair=(0.66, 0.2, 0.14)))
    assert pg["tipp"] == "1" and pg["stufe"] == "stark"
    assert pg["edge"] == pytest.approx(0.62 * 1.45 - 1)        # negativer Edge, trotzdem ein Tipp
    assert pg["value"] is False and pg["einig"] is True
    assert pg["doppelte_chance"] == "1X" and pg["p_doppelte_chance"] == pytest.approx(0.84)


def test_prognose_faellt_auf_runde_1_zurueck_und_ohne_zahlen_none():
    b = {"konsens": None, "konsens_r1": {"1": 0.3, "X": 0.3, "2": 0.4}}
    pg = tipps.prognose(b)
    assert pg["tipp"] == "2" and pg["basis"] == "Runde 1" and pg["stufe"] == "offen" and pg["quote"] is None
    assert tipps.prognose({"konsens": None}) is None and tipps.prognose(None) is None


def test_value_markierung_nur_bei_gruener_empfehlung_fuer_denselben_tipp():
    assert tipps.prognose(bew((0.5, 0.3, 0.2), (2.2, 3.4, 4.0), ampel="gruen", empfehlung="1"))["value"]
    assert not tipps.prognose(bew((0.5, 0.3, 0.2), (2.2, 3.4, 4.0), ampel="gruen", empfehlung="X"))["value"]


def _spiel(i, p, q):
    return {"id": str(i), "heim": f"H{i}", "auswaerts": f"G{i}", "anpfiff": "2026-12-13T14:30:00+00:00",
            "prognose": {"tipp": "1", "quote": q, "wahrscheinlichkeit": p, "stufe": tipps.stufe(p), "edge": p * q - 1}}


def test_kombis_rechnen_quote_und_trefferchance_als_produkt():
    spiele = [_spiel(1, 0.70, 1.40), _spiel(2, 0.65, 1.60), _spiel(3, 0.55, 2.00), _spiel(4, 0.50, 2.30)]
    ks = tipps.kombis(spiele)
    namen = [k["name"] for k in ks]
    assert namen[0] == "Sicherheits-Kombi" and "Value-Kombi" in namen and "Mutige Kombi" in namen
    sicher = ks[0]
    assert [b["spiel_id"] for b in sicher["beine"]] == ["1", "2"]            # 0,7·0,65·0,55 < 30 %
    assert sicher["gesamtquote"] == pytest.approx(2.24)
    assert sicher["wahrscheinlichkeit"] == pytest.approx(0.455)
    value = next(k for k in ks if k["name"] == "Value-Kombi")
    assert all(value["edge"] >= k["edge"] for k in ks if len(k["beine"]) <= 3)
    for k in ks:                                                            # nie zweimal dasselbe Spiel
        ids = [b["spiel_id"] for b in k["beine"]]
        assert len(ids) == len(set(ids))


def test_kombis_brauchen_zwei_spiele_mit_quote():
    assert tipps.kombis([_spiel(1, 0.7, 1.4)]) == []
    assert tipps.kombis([_spiel(1, 0.7, 1.4), _spiel(2, 0.7, 1.05)]) == []  # Mini-Quote zählt nicht
    ohne = _spiel(3, 0.6, 1.5)
    ohne["prognose"]["quote"] = None
    assert tipps.kombis([_spiel(1, 0.7, 1.4), ohne]) == []


def _analysiert(db, sid, heim, gast, p, tq, minuten=240):
    spiel_anlegen(db, sid=sid, heim=heim, gast=gast, minuten=minuten, status="fertig")
    db.speichere_quoten(sid, "referenz", {"1": 1.9, "X": 3.6, "2": 4.2}, anbieter="Pinnacle", quelle="t", anlass="t")
    db.speichere_quoten(sid, "tipico", dict(zip("1X2", tq)), anbieter="Tipico", quelle="t", anlass="t")
    for m in ("Claude", "Gemini"):
        for r in ("1", "2", "3"):
            blk = {"p": dict(zip("1X2", p)), "anpassungen": [], "tendenz": "1", "sicherheit": "mittel",
                   "gegenargument": "", "runde": int(r)}
            db.schreibe_runde(sid, m, r, status="fertig", gueltig=1, datenblock=json.dumps(blk) if r != "2" else None)


def test_api_liefert_tipps_und_kombis_und_prognose_tipp_auf_den_wettzettel(cfg, db):
    _analysiert(db, "71", "Bayern", "Bochum", (60, 22, 18), (1.50, 4.5, 6.0))
    _analysiert(db, "72", "Leipzig", "Mainz", (52, 26, 22), (1.80, 3.8, 4.4))
    a = App(cfg, db)
    with TestClient(__import__("wettsyndikat.server", fromlist=["x"]).erstelle_app(a), base_url="http://127.0.0.1") as c:
        datum = db.spiel("71")["datum"]
        r = c.get(f"/api/tipps?datum={datum}")
        assert r.status_code == 200
        d = r.json()
        assert {s["id"]: s["prognose"]["tipp"] for s in d["spiele"]} == {"71": "1", "72": "1"}
        assert d["kombis"] and d["kombis"][0]["gesamtquote"] == pytest.approx(2.7)
        # Ohne Prognose-Flag: Warnung „gegen die Empfehlung“ (Ampel nicht grün)
        assert c.post("/api/wettzettel", json={"spiel_id": "71"}).status_code == 409
        w = c.post("/api/wettzettel", json={"spiel_id": "71", "prognose": True}).json()
        assert w["tipp"] == "1" and w["status"] == "entwurf" and w["probelauf"] == 1
        assert w["mindestquote"] == pytest.approx(1.47)                 # Tipico 1,50 minus 2 %
        assert w["uebersteuert"] == 1                                   # im Logbuch als nicht-Value erkennbar
