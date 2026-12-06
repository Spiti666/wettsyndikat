"""Abnahmetest 1 – Rechnung: Marge, Konsens, Edge, Mindestquote und CLV mit
den Beispielen aus dem Master-Prompt nachrechnen."""
import pytest

from wettsyndikat import rechnung as R


def test_faire_wahrscheinlichkeit_beispiel_6_1():
    # Quoten 2,10 / 3,40 / 3,60 -> roh 47,6 / 29,4 / 27,8 %, Summe 104,8 %, fair 45,4 / 28,1 / 26,5 %
    q = {"1": 2.10, "X": 3.40, "2": 3.60}
    roh = R.rohwahrscheinlichkeiten(q)
    assert R.runden(roh["1"] * 100) == 47.6
    assert R.runden(roh["X"] * 100) == 29.4
    assert R.runden(roh["2"] * 100) == 27.8
    assert R.runden((1 + R.marge(q)) * 100) == 104.8
    fair = R.faire_wahrscheinlichkeiten(q)
    assert R.runden(fair["1"] * 100) == 45.4
    assert R.runden(fair["X"] * 100) == 28.1
    assert R.runden(fair["2"] * 100) == 26.5
    assert sum(fair.values()) == pytest.approx(1.0)


def test_konsens_gleichgewichtet_und_gewichtet():
    p = {
        "Claude": {"1": 0.50, "X": 0.27, "2": 0.23},
        "GPT": {"1": 0.48, "X": 0.28, "2": 0.24},
        "Gemini": {"1": 0.49, "X": 0.26, "2": 0.25},
    }
    k = R.konsens(p, {"Claude": 1 / 3, "GPT": 1 / 3, "Gemini": 1 / 3})
    assert k["1"] == pytest.approx(0.49)
    assert k["X"] == pytest.approx(0.27)
    assert k["2"] == pytest.approx(0.24)
    k2 = R.konsens(p, {"Claude": 0.5, "GPT": 0.25, "Gemini": 0.25})
    assert k2["1"] == pytest.approx(0.5 * 0.50 + 0.25 * 0.48 + 0.25 * 0.49)
    s = R.streuung(p)
    assert s["1"] == pytest.approx(0.02)
    assert s["2"] == pytest.approx(0.02)


def test_edge_beispiel_6_3():
    # 49 % × 2,15 − 1 = 5,4 %
    e = R.edge(0.49, 2.15)
    assert e == pytest.approx(0.0535)
    assert R.prozent_text(e) == "5,4 %"


def test_mindestquote_beispiel_6_3_immer_aufrunden():
    # 1,04 / 0,49 = 2,1224… -> 2,13
    assert R.mindestquote(0.49, 0.04) == 2.13
    # Genau auf zwei Stellen darf nicht künstlich aufgerundet werden
    assert R.mindestquote(0.52, 0.04) == 2.00
    assert R.aufrunden_2(2.1300000000000003) == 2.13
    assert R.aufrunden_2(2.1200001) == 2.13


def test_wettsteuer_wird_aus_dem_edge_gerechnet():
    ohne = R.edge(0.49, 2.15)
    mit = R.edge(0.49, 2.15, wettsteuer=0.053)
    assert mit == pytest.approx(0.49 * 2.15 * 0.947 - 1)
    assert mit < ohne
    assert R.mindestquote(0.49, 0.04, wettsteuer=0.053) == R.aufrunden_2(1.04 / 0.49 / 0.947)


def test_clv_beispiel_8_1():
    # Wette zu 2,20, faire Schlussquote 2,05 -> CLV = 7,3 %
    c = R.clv(2.20, 2.05)
    assert R.prozent_text(c) == "7,3 %"


def test_brier_und_gewichte():
    p = {"1": 0.5, "X": 0.3, "2": 0.2}
    # (0,5-1)² + 0,3² + 0,2² = 0,25 + 0,09 + 0,04 = 0,38
    assert R.brier(p, "1") == pytest.approx(0.38)
    g = R.brier_gewichte({"Claude": 0.5, "GPT": 0.6, "Gemini": 0.6})
    assert sum(g.values()) == pytest.approx(1.0)
    assert g["Claude"] > g["GPT"] == pytest.approx(g["Gemini"])


def test_gewinn():
    assert R.gewinn(1.0, 2.2, True) == 1.2
    assert R.gewinn(1.0, 2.2, False) == -1.0
