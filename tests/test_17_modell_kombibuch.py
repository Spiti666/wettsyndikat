"""Statistikmodell, erweiterter Prognose-Tipp, Systemwetten, Papier-Kombis und Tipp-Auswertung."""
import json
from datetime import timedelta

import pytest
from conftest import spiel_anlegen

from wettsyndikat import auswertung, kombibuch, modell, tipps, zeit
from wettsyndikat.app import App
from wettsyndikat.daten.paket import baue_paket


def _tabelle():
    home = {"a": {"played": 7, "scoresStr": "18-6"}, "b": {"played": 7, "scoresStr": "8-12"},
            "c": {"played": 7, "scoresStr": "10-10"}}
    away = {"a": {"played": 7, "scoresStr": "12-8"}, "b": {"played": 7, "scoresStr": "5-15"},
            "c": {"played": 7, "scoresStr": "9-9"}}
    return {"home": home, "away": away, "all": {}, "xg": {}, "teamForm": {}}


# -- Statistikmodell --------------------------------------------------------------------------
def test_tormodell_summen_und_favorit():
    m = modell.berechne(_tabelle(), "a", "b")
    assert sum(m["p"].values()) == pytest.approx(1.0)
    assert m["ueber_2_5"] + m["unter_2_5"] == pytest.approx(1.0)
    assert m["p"]["1"] > 0.6 and m["tore"]["heim"] > m["tore"]["gast"]       # starkes Heimteam gegen schwachen Gast
    umgekehrt = modell.berechne(_tabelle(), "b", "a")
    assert umgekehrt["p"]["2"] > umgekehrt["p"]["1"]
    assert modell.berechne(_tabelle(), "a", "unbekannt") is None and modell.berechne(None, "a", "b") is None


def test_gleich_starke_teams_ergeben_ausgeglichene_verteilung_mit_heimvorteil():
    v = modell.verteilung(1.5, 1.5)
    assert v["p"]["1"] == pytest.approx(v["p"]["2"], abs=1e-9)
    assert 0.2 < v["p"]["X"] < 0.35
    assert modell.verteilung(1.6, 1.1)["p"]["1"] > modell.verteilung(1.6, 1.1)["p"]["2"]


def test_xg_fliesst_zur_haelfte_ein():
    tab = _tabelle()
    tab["xg"] = {"a": {"played": 14, "xg": 14.0, "xgConceded": 21.0}, "b": {"played": 14, "xg": 28.0, "xgConceded": 10.0},
                 "c": {"played": 14, "xg": 21.0, "xgConceded": 21.0}}
    ohne, mit = modell.berechne(_tabelle(), "a", "b"), modell.berechne(tab, "a", "b")
    assert "xG/xGA" in mit["tore"]["quellen"]
    assert mit["p"]["1"] < ohne["p"]["1"]                    # xG sieht das Heimteam schwächer


def test_datenpaket_enthaelt_modellabschnitt():
    spiel = {"id": "1", "heim": "A", "auswaerts": "B", "liga": "1. Bundesliga", "anpfiff": "2026-12-13T14:30:00+00:00",
             "heim_id": "a", "auswaerts_id": "b"}
    text, daten = baue_paket(spiel=spiel, referenz=None, tipico=None, tabelle=_tabelle(), tabelle_zeit=None,
                             spielseite=None, spielseite_zeit=None, aufstellung=None)
    assert "[Statistikmodell der App]" in text and "kennt keine Quoten" in text
    assert daten["modell"]["p"]["1"] > 0.6


# -- Prognose-Tipp -----------------------------------------------------------------------------
def _bew(**extra):
    b = {"konsens": {"1": 0.46, "X": 0.28, "2": 0.26}, "fair": {"1": 0.42, "X": 0.29, "2": 0.29},
         "tipico": {"quoten": {"1": 2.30, "X": 3.40, "2": 3.30}}, "ampel": "rot",
         "argumente": {"Claude": {"tendenz": "1", "gegenargument": "Gast hat drei Siege in Folge.",
                                  "anpassungen": [{"faktor": "Gast ohne Stammtorwart", "ausgang": "1", "prozentpunkte": 3,
                                                   "quelle": "fotmob", "eingepreist": "teilweise"},
                                                  {"faktor": "Heimstärke", "ausgang": "1", "prozentpunkte": 1.5,
                                                   "quelle": "fotmob", "eingepreist": "ja"}]},
                       "Gemini": {"tendenz": "1", "anpassungen": [
                           {"faktor": "Gast spielt ohne Stammtorwart", "ausgang": "1", "prozentpunkte": 2,
                            "quelle": "kicker", "eingepreist": "nein"},
                           {"faktor": "Remis-Serie", "ausgang": "X", "prozentpunkte": 2, "quelle": "x", "eingepreist": "nein"}]}}}
    b.update(extra)
    return b


def test_prognose_mischt_statistikmodell_und_nennt_stimmen_und_signal():
    b = _bew(modell={"p": {"1": 0.58, "X": 0.24, "2": 0.18}, "ueber_2_5": 0.55, "unter_2_5": 0.45,
                     "beide_treffen": 0.5, "nicht_beide": 0.5, "endstaende": [{"ergebnis": "1:0", "p": 0.12}]})
    pg = tipps.prognose(b, modell_gewicht=0.25)
    assert pg["tipp"] == "1"
    assert pg["wahrscheinlichkeit"] == pytest.approx(0.75 * 0.46 + 0.25 * 0.58)
    assert pg["p_analysten"] == pytest.approx(0.46) and pg["p_modell"] == pytest.approx(0.58)
    assert pg["modell_einig"] is True and pg["stimmen"] == {"Claude": "1", "Gemini": "1", "Statistikmodell": "1", "Markt": "1"}
    assert pg["signal"] and "deutlich über dem Markt" in pg["signal"]
    assert sum(pg["verteilung"].values()) == pytest.approx(1.0)
    # Gründe: ähnliche Gründe beider Modelle zusammengefasst, nur für den Tipp
    assert pg["gruende"][0]["faktor"] == "Gast ohne Stammtorwart" and pg["gruende"][0]["modelle"] == ["Claude", "Gemini"]
    assert all("Remis" not in g["faktor"] for g in pg["gruende"])
    assert pg["gegenargument"].startswith("Gast hat")
    # Weitere Märkte mit fairer Quote und „lohnt ab“
    ueber = next(m for m in pg["maerkte"] if m["markt"] == "Über 2,5 Tore")
    assert ueber["faire_quote"] == pytest.approx(1 / 0.55, abs=0.01) and ueber["favorit"]
    assert ueber["lohnt_ab"] == pytest.approx(1.90)          # (1 + 4 %) / 0,55 aufgerundet


def test_ohne_modell_bleibt_der_konsens_und_offen_bekommt_ausweichtipp():
    b = _bew(konsens={"1": 0.40, "X": 0.33, "2": 0.27})
    pg = tipps.prognose(b)
    assert pg["p_modell"] is None and pg["wahrscheinlichkeit"] == pytest.approx(0.40)
    assert pg["stufe"] == "offen"
    aw = pg["ausweich"]
    assert aw["tipp"] == "1X" and aw["wahrscheinlichkeit"] == pytest.approx(0.73)
    assert aw["quote_geschaetzt"] == pytest.approx(round(1 / (1 / 2.3 + 1 / 3.4), 2))
    assert pg["einsatz_vorschlag"] == 1.0


def test_einsatzvorschlag_zwei_euro_nur_bei_stark_mit_positivem_edge():
    stark = _bew(konsens={"1": 0.62, "X": 0.22, "2": 0.16}, tipico={"quoten": {"1": 1.80, "X": 4.0, "2": 5.0}})
    pg = tipps.prognose(stark, einsatz=(1.0, 2.0))
    assert pg["stufe"] == "stark" and pg["edge"] > 0 and pg["einsatz_vorschlag"] == 2.0
    ohne_value = _bew(konsens={"1": 0.62, "X": 0.22, "2": 0.16}, tipico={"quoten": {"1": 1.50, "X": 4.0, "2": 5.0}})
    assert tipps.prognose(ohne_value, einsatz=(1.0, 2.0))["einsatz_vorschlag"] == 1.0


def test_quotentrend_erkennt_richtung():
    def zeile(q1, t):
        return {"zeit": t, "q1": q1, "qx": 3.5, "q2": 4.0}
    zum = tipps.quoten_trend([zeile(2.10, "1"), zeile(1.95, "2")], [zeile(2.0, "1"), zeile(1.85, "2")], "1")
    assert zum["richtung"] == "zum_tipp" and zum["aenderung_quote"] < 0
    gegen = tipps.quoten_trend([zeile(1.90, "1"), zeile(2.05, "2")], [], "1")
    assert gegen["richtung"] == "gegen_tipp"
    assert tipps.quoten_trend([zeile(2.0, "1"), zeile(2.01, "2")], [], "1")["richtung"] == "stabil"
    assert tipps.quoten_trend([zeile(2.0, "1")], [], "1")["richtung"] == "unbekannt"


# -- Systemwette -------------------------------------------------------------------------------
def test_system_zwei_aus_drei():
    beine = [{"quote": 2.0, "wahrscheinlichkeit": 0.5}, {"quote": 1.5, "wahrscheinlichkeit": 0.7},
             {"quote": 3.0, "wahrscheinlichkeit": 0.4}]
    sy = tipps.system(beine)
    assert sy["name"] == "System 2 aus 3" and sy["reihen"] == 3
    alle = next(z for z in sy["tabelle"] if z["richtig"] == 3)
    assert alle["auszahlung_min"] == pytest.approx((2 * 1.5 + 2 * 3 + 1.5 * 3) / 3, abs=0.01)
    zwei = next(z for z in sy["tabelle"] if z["richtig"] == 2)
    assert zwei["auszahlung_min"] == pytest.approx(1.0) and zwei["auszahlung_max"] == pytest.approx(2.0)
    assert tipps.system_auszahlung([2.0, 1.5, 3.0], 2, [True, False, False]) == 0
    assert sy["p_mindestens_k"] == pytest.approx(0.5 * 0.7 + 0.5 * 0.4 + 0.7 * 0.4 - 2 * 0.5 * 0.7 * 0.4)
    assert tipps.system(beine[:2]) is None


# -- Papier-Kombis -----------------------------------------------------------------------------
def _kombi(name, beine):
    return tipps._kombi(name, "", [{"spiel_id": b[0], "heim": "H" + b[0], "auswaerts": "G" + b[0], "anpfiff": b[1],
                                    "tipp": b[2], "quote": b[3], "wahrscheinlichkeit": 0.6, "stufe": "stark"} for b in beine])


def test_papier_kombi_wird_aktualisiert_eingefroren_und_abgerechnet(db):
    s1 = spiel_anlegen(db, sid="1", minuten=120, status="fertig")
    s2 = spiel_anlegen(db, sid="2", minuten=200, status="fertig")
    s3 = spiel_anlegen(db, sid="3", minuten=240, status="fertig")
    datum = s1["datum"]
    beine = [("1", s1["anpfiff"], "1", 1.5), ("2", s2["anpfiff"], "X", 3.2), ("3", s3["anpfiff"], "2", 2.0)]
    assert kombibuch.merken(db, datum, [_kombi("Mutige Kombi", beine)], 5) == 1
    # Neuer Vorschlag vor dem ersten Anpfiff -> aktualisiert
    beine[0] = ("1", s1["anpfiff"], "1", 1.6)
    assert kombibuch.merken(db, datum, [_kombi("Mutige Kombi", beine)], 5) == 1
    row = db.eine("SELECT * FROM papier_kombis")
    assert row["gesamtquote"] == pytest.approx(round(1.6 * 3.2 * 2.0, 2)) and row["system_k"] == 2
    # Nach dem ersten Anpfiff eingefroren: weder geändert noch gelöscht
    zeit.setze_uhr(lambda: zeit.parse(s1["anpfiff"]) + timedelta(minutes=1))
    assert kombibuch.merken(db, datum, [], 5) == 0
    assert db.eine("SELECT gesamtquote FROM papier_kombis")["gesamtquote"] == row["gesamtquote"]
    assert kombibuch.abrechnen(db, 5) == 0                                    # Ergebnisse fehlen noch
    for sid, erg in (("1", "1"), ("2", "X"), ("3", "1")):
        db.setze_spiel(sid, ergebnis=erg)
    assert kombibuch.abrechnen(db, 5) == 1
    row = db.eine("SELECT * FROM papier_kombis")
    assert row["status"] == "verloren" and row["treffer"] == 2 and row["gewinn_voll"] == -1.0
    assert row["gewinn_system"] == pytest.approx(round(1.6 * 3.2 / 3 - 1, 2))   # System 2 aus 3 rettet etwas
    b = kombibuch.bilanz(db)
    assert b["abgerechnet"] == 1 and b["arten"][0]["gewinn_system"] == pytest.approx(row["gewinn_system"])


def test_entfallener_vorschlag_wird_vor_dem_anpfiff_geloescht(db):
    s1 = spiel_anlegen(db, sid="1", minuten=120, status="fertig")
    s2 = spiel_anlegen(db, sid="2", minuten=200, status="fertig")
    k = _kombi("Value-Kombi", [("1", s1["anpfiff"], "1", 1.5), ("2", s2["anpfiff"], "2", 2.5)])
    kombibuch.merken(db, s1["datum"], [k], 5)
    kombibuch.merken(db, s1["datum"], [], 5)
    assert db.wert("SELECT COUNT(*) FROM papier_kombis") == 0


# -- Auswertung --------------------------------------------------------------------------------
def _eintrag(stufe, p, tipp, erg, quote=2.0, modell_p=None, kons=None):
    pg = {"tipp": tipp, "wahrscheinlichkeit": p, "stufe": stufe, "quote": quote,
          "verteilung": {"1": p, "X": (1 - p) / 2, "2": (1 - p) / 2}}
    return {"ergebnis": erg, "prognose": pg, "modelle_letzte": {}, "modell": modell_p, "fair": None,
            "konsens": kons}


def test_tipp_auswertung_je_stufe():
    e = [_eintrag("stark", 0.65, "1", "1", 1.5), _eintrag("stark", 0.62, "1", "2", 1.6),
         _eintrag("solide", 0.5, "1", "1", 2.0), _eintrag("offen", 0.4, "1", "X", 2.5)]
    t = auswertung.tipp_auswertung(e)
    st = {z["stufe"]: z for z in t["stufen"]}
    assert st["stark"]["anzahl"] == 2 and st["stark"]["trefferquote"] == 0.5
    assert st["stark"]["erwartet"] == pytest.approx(0.635)
    assert st["stark"]["gewinn_1e"] == pytest.approx(0.5 - 1.0)
    assert t["anzahl"] == 4 and t["trefferquote"] == 0.5 and t["brier"] is not None


def test_rangliste_und_gelerntes_modellgewicht(cfg, db):
    gut = {"1": 0.7, "X": 0.2, "2": 0.1}
    schlecht = {"1": 0.34, "X": 0.33, "2": 0.33}
    e = [_eintrag("stark", 0.6, "1", "1", modell_p=gut, kons=schlecht) for _ in range(25)]
    r = auswertung.rangliste(e)
    assert r[0]["name"] == "Statistikmodell" and r[0]["platz"] == 1
    w = auswertung.modell_gewicht_lernen(db, cfg, e)
    assert w["gelernt"] and 0.5 >= w["gewicht"] > 0.25
    assert tipps.optionen(db, cfg)["modell_gewicht"] == w["gewicht"]
    wenig = auswertung.modell_gewicht_lernen(db, cfg, e[:5])
    assert not wenig["gelernt"] and tipps.optionen(db, cfg)["modell_gewicht"] == pytest.approx(0.25)


# -- App ---------------------------------------------------------------------------------------
def _analysiert(db, sid, heim, gast, p, tq, minuten=240):
    spiel_anlegen(db, sid=sid, heim=heim, gast=gast, minuten=minuten, status="fertig")
    db.speichere_quoten(sid, "referenz", {"1": 1.9, "X": 3.6, "2": 4.2}, anbieter="Pinnacle", quelle="t", anlass="t")
    db.speichere_quoten(sid, "tipico", dict(zip("1X2", tq)), anbieter="Tipico", quelle="t", anlass="t")
    paket = {"modell": modell.berechne(_tabelle(), "a", "b"),
             "aufstellung": {"heim": {"fehlend": []}, "auswaerts": {"fehlend": [{"name": "Keeper", "art": "verletzt"}]}}}
    db.ausfuehren("INSERT INTO datenpakete(spiel_id, art, text, json, zeit) VALUES(?,?,?,?,?)",
                  (sid, "paket", "x", json.dumps(paket), "2026-01-01T00:00:00+00:00"))
    for m in ("Claude", "Gemini"):
        for r in ("1", "3"):
            blk = {"p": dict(zip("1X2", p)), "anpassungen": [], "tendenz": "1", "sicherheit": "mittel",
                   "gegenargument": "", "runde": int(r)}
            db.schreibe_runde(sid, m, r, status="fertig", gueltig=1, datenblock=json.dumps(blk))


def test_app_tipps_mit_modell_ausfaellen_trend_und_papier_kombis(cfg, db):
    _analysiert(db, "81", "Bayern", "Bochum", (62, 22, 16), (1.80, 4.0, 5.0))
    _analysiert(db, "82", "Leipzig", "Mainz", (55, 25, 20), (1.70, 3.8, 4.4))
    _analysiert(db, "83", "Freiburg", "Köln", (50, 27, 23), (2.00, 3.5, 3.9))
    db.speichere_quoten("81", "tipico", {"1": 1.72, "X": 4.1, "2": 5.2}, anbieter="Tipico", quelle="t", anlass="verlauf")
    a = App(cfg, db)
    d = a.tipps(db.spiel("81")["datum"])
    pg = {s["id"]: s["prognose"] for s in d["spiele"]}
    assert pg["81"]["p_modell"] is not None and pg["81"]["stimmen"]["Statistikmodell"] == "1"
    assert pg["81"]["ausfaelle"]["auswaerts"][0]["name"] == "Keeper"
    assert pg["81"]["trend"]["richtung"] == "zum_tipp"                        # Quote 1,80 -> 1,72
    assert d["kombis"] and db.wert("SELECT COUNT(*) FROM papier_kombis") == len(d["kombis"])
    assert any(k["system"] for k in d["kombis"] if len(k["beine"]) >= 3)
    # Einsatzvorschlag landet auf dem Wettzettel (innerhalb der Grenzen)
    w = a.wettzettel_hinzufuegen("81", None, prognose=True)
    assert w["einsatz"] == pg["81"]["einsatz_vorschlag"] <= cfg.f("grenzen.max_einsatz")
    # Auswertung enthält die neuen Teile
    A = a.auswertung(None, None)
    assert {"tipps", "rangliste", "modell_gewicht", "papier_kombis"} <= set(A)
