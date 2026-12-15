"""Fortschritt Dezember: CLV je Stimme, Elo, Gewichte je Liga, Belastung, weitere Märkte (Über/Unter,
beide treffen, Doppelte Chance, Handicap), mehrere Tage laden, Teamseite, Verlauf, Tagesbericht,
Tipico-Selbsttest, Datenbank-Sicherung und KI-Laufzeit."""
import asyncio
import json
import math
from datetime import date, datetime, timedelta, timezone

import pytest
from conftest import spiel_anlegen

from wettsyndikat import auswertung, elo, historie, modell, sicherung, tipps, zeit
from wettsyndikat.app import App, AppFehler
from wettsyndikat.daten import referenzmaerkte as RM
from wettsyndikat.daten.fotmob import FotMob
from wettsyndikat.daten.paket import baue_paket
from wettsyndikat.db import DB


# -- Elo ---------------------------------------------------------------------------------------
def _saison(jahr: int, staerken: dict[str, int], runden: int = 2) -> list[dict]:
    """Jeder gegen jeden; das stärkere Team gewinnt (zu Hause auch mal knapp)."""
    teams = list(staerken)
    aus, tag = [], date(jahr, 8, 10)
    for _ in range(runden):
        for h in teams:
            for g in teams:
                if h == g:
                    continue
                d = staerken[h] - staerken[g]
                th, tg = (2, 0) if d > 0 else ((1, 1) if d == 0 else (0, 1))
                aus.append({"datum": tag.isoformat(), "heim": h, "gast": g, "tore_heim": th, "tore_gast": tg,
                            "ergebnis": "1" if th > tg else "X" if th == tg else "2", "xg_heim": None, "xg_gast": None,
                            "referenz": None, "wettquote": None})
                tag += timedelta(days=1)
    return aus


def test_elo_wahrscheinlichkeiten_und_anpassung():
    p = elo.wahrscheinlichkeiten(0)
    assert sum(p.values()) == pytest.approx(1.0) and all(v > 0 for v in p.values())
    assert elo.wahrscheinlichkeiten(300)["1"] > elo.wahrscheinlichkeiten(0)["1"] > elo.wahrscheinlichkeiten(-300)["1"]
    daten = [(d, "1" if d > 50 else "X" if d > -50 else "2") for d in range(-400, 400, 3)]
    angepasst = elo.anpassen(daten)
    assert elo._log_likelihood(daten, angepasst) > elo._log_likelihood(daten, elo.STANDARD_PARAMETER)  # noqa: SLF001
    assert elo.anpassen(daten[:20]) == elo.STANDARD_PARAMETER       # zu wenige Spiele: Standard


def test_elo_ueber_saisons_ohne_blick_in_die_zukunft():
    st = {"A": 3, "B": 2, "C": 1, "D": 0}
    saisons = {"2425": _saison(2024, st), "2526": _saison(2025, st), "2627": _saison(2026, {**st, "E": 1}, 1)}
    stand = elo.stand(saisons)
    w = stand["wertung"]
    assert w["A"] > w["B"] > w["C"] > w["D"] and "E" in w           # Aufsteiger E bekommt eine Wertung
    spiele = elo.mit_wahrscheinlichkeiten(saisons)
    erstes = next(s for s in spiele if s["saison"] == "2425")
    assert erstes["elo_diff"] == pytest.approx(elo.HEIMVORTEIL)      # vor dem ersten Spiel sind alle gleich
    a_gegen_d = [s for s in spiele if s["saison"] == "2627" and s["heim"] == "A" and s["gast"] == "D"][0]
    assert a_gegen_d["p_elo"]["1"] > 0.6
    assert elo.elo_anteil(0, 0.5) == 0.75 and elo.elo_anteil(30, 0.5) == 0.5


def test_historie_mit_elo_und_ueber_unter(cfg):
    st = {"A": 3, "B": 2, "C": 1, "D": 0}
    saisons = {"2526": _saison(2025, st, 3), "2627": _saison(2026, st, 3)}
    for s in saisons["2627"]:
        s["referenz"] = {"1": 2.5, "X": 3.3, "2": 2.9}
        s["ou_referenz"], s["ou_wettquote"] = {"ueber": 1.9, "unter": 1.95}, {"ueber": 2.0, "unter": 1.85}
    sp = historie.nachspielen(saisons, min_spiele=2, elo_basis=0.5)
    assert sp and all("p_elo" in s and "p_modell_elo" in s for s in sp)
    erg = historie.auswerten(sp, gewicht=0.25)
    namen = {v["name"] for v in erg["vergleich"]}
    assert {"Elo", "Statistikmodell mit Elo"} <= namen
    uu = erg["ueber_unter"]
    assert uu["spiele"] == len(sp) and uu["brier_markt"] is not None and len(uu["filter"]) == len(historie.EDGE_STUFEN)


def test_elo_stand_aus_dem_zwischenspeicher(cfg, tmp_path):
    kopf = "Div,Date,HomeTeam,AwayTeam,FTHG,FTAG\n"
    zeilen = "".join(f"D1,{10 + i:02d}/08/2026,{h},{g},{th},{tg}\n" for i, (h, g, th, tg) in
                     enumerate([("Bayern Munich", "Dortmund", 3, 0), ("Dortmund", "Bayern Munich", 0, 2)] * 3))
    (tmp_path / "D1_2627.csv").write_text(kopf + zeilen, encoding="utf-8")
    st = historie.elo_stand(cfg, "1. Bundesliga", ordner=tmp_path)
    assert st["wertung"]["Bayern Munich"] > st["wertung"]["Dortmund"]


def test_statistikmodell_mischt_elo_und_paket_text():
    tab = {"home": {"a": {"played": 7, "scoresStr": "14-7"}, "b": {"played": 7, "scoresStr": "8-10"}},
           "away": {"a": {"played": 7, "scoresStr": "9-8"}, "b": {"played": 7, "scoresStr": "6-12"}},
           "all": {}, "xg": {}, "teamForm": {}}
    e = {"heim": 1450.0, "gast": 1600.0, "diff": -90.0, "p": elo.wahrscheinlichkeiten(-90), "anteil": 0.5}
    m = modell.mit_elo(modell.berechne(tab, "a", "b"), e)
    assert m["p"]["1"] == pytest.approx(0.5 * m["p_tore"]["1"] + 0.5 * e["p"]["1"])
    nur = modell.mit_elo(None, e)
    assert nur["nur_elo"] and nur["p"] == e["p"]
    spiel = {"id": "1", "heim": "A", "auswaerts": "B", "liga": "1. Bundesliga", "anpfiff": "2026-12-19T14:30:00+00:00",
             "heim_id": "a", "auswaerts_id": "b"}
    bel = {"heim": {"ruhetage": 3.0, "letztes": {"wettbewerb": "Champions League", "gegner": "X"}, "spiele_14_tage": 4,
                    "naechstes": {"tage": 3.5, "wettbewerb": "DFB-Pokal", "gegner": "Y"}}, "auswaerts": None}
    weitere = {"ueber_unter": {"ueber": 1.8, "unter": 2.05, "anbieter": "Betfair-Börse"},
               "handicap": {"linie": -0.25, "heim": 1.95, "gast": 1.95, "anbieter": "Durchschnitt"}}
    text, daten = baue_paket(spiel=spiel, referenz=None, tipico=None, tabelle=tab, tabelle_zeit=None, spielseite=None,
                             spielseite_zeit=None, aufstellung=None, elo=e, belastung=bel, weitere_maerkte=weitere)
    assert "Elo (über mehrere Spielzeiten" in text and "Tormodell und Elo gemischt" in text
    assert "[Belastung" in text and "Champions League" in text and "4 Pflichtspiele" in text and "DFB-Pokal" in text
    assert "Asiatisches Handicap" in text and "Über/Unter 2,5 (Betfair-Börse)" in text
    assert daten["modell"]["elo"]["diff"] == -90.0 and daten["weitere_maerkte"] == weitere


# -- Handicap, Märkte, Doppelte Chance ------------------------------------------------------------
def test_handicap_summen_und_viertel_linien():
    h = modell.handicap(1.8, 1.0, -0.75, 1.95, 1.95)
    for seite in ("heim", "gast"):
        d = h[seite]
        assert d["gewinn"] + d["rueckgabe"] + d["verlust"] == pytest.approx(1.0)
    assert h["heim"]["gewinn"] + h["gast"]["gewinn"] + h["heim"]["rueckgabe"] == pytest.approx(1.0)
    null = modell.handicap(1.4, 1.4, 0.0)
    assert null["heim"]["gewinn"] == pytest.approx(null["gast"]["gewinn"]) and null["heim"]["rueckgabe"] > 0.2
    halb = modell.handicap(1.4, 1.0, -0.5)
    assert halb["heim"]["rueckgabe"] == 0 and halb["heim"]["gewinn"] == pytest.approx(modell.verteilung(1.4, 1.0)["p"]["1"])


def test_maerkte_mit_referenz_und_doppelte_chance():
    m = modell.berechne({"home": {"a": {"played": 7, "scoresStr": "16-6"}, "b": {"played": 7, "scoresStr": "8-10"}},
                         "away": {"a": {"played": 7, "scoresStr": "12-8"}, "b": {"played": 7, "scoresStr": "5-14"}},
                         "all": {}, "xg": {}, "teamForm": {}}, "a", "b")
    weitere = {"ueber_unter": {"ueber": 2.2, "unter": 1.7, "anbieter": "Betfair-Börse"},
               "handicap": {"linie": -1.0, "heim": 1.9, "gast": 2.0, "anbieter": "Durchschnitt"}}
    ms = tipps.maerkte(m, 0.04, weitere)
    ue = next(x for x in ms if x["schluessel"] == "ueber")
    assert ue["quote"] == 2.2 and ue["edge"] == pytest.approx(ue["wahrscheinlichkeit"] * 2.2 - 1)
    assert 0 < ue["markt_fair"] < 1
    ah = [x for x in ms if x["gruppe"] == "handicap"]
    assert len(ah) == 2 and sum(1 for x in ah if x.get("favorit")) == 1
    assert next(x for x in ms if x["schluessel"] == "btts_ja").get("quote") is None     # beide treffen: ohne Quote
    dc = tipps.doppelte_chancen({"1": 0.5, "X": 0.27, "2": 0.23}, {"1": 1.9, "X": 3.6, "2": 4.4},
                                {"1": 0.5, "X": 0.27, "2": 0.23})
    eins_x = next(x for x in dc if x["tipp"] == "1X")
    assert eins_x["quote"] == pytest.approx(1 / (1 / 1.9 + 1 / 3.6), abs=1e-3)
    assert eins_x["split"]["1"] + eins_x["split"]["X"] == pytest.approx(1.0)
    # Splitwette zahlt bei beiden Ausgängen dasselbe
    assert eins_x["split"]["1"] * 1.9 == pytest.approx(eins_x["split"]["X"] * 3.6, abs=0.01)
    assert sum(1 for x in dc if x.get("favorit")) == 1


def test_referenzmaerkte_aus_fixtures_csv(cfg):
    from wettsyndikat.teams import TeamZuordnung
    csv = ("Div,Date,Time,HomeTeam,AwayTeam,B365>2.5,B365<2.5,Avg>2.5,Avg<2.5,BFE>2.5,BFE<2.5,AHh,AvgAHH,AvgAHA,BFEAHH,BFEAHA\n"
           "D1,19/12/2026,15:30,Bayern Munich,Dortmund,1.5,2.6,1.52,2.55,1.55,2.7,-1.25,1.95,1.93,,\n"
           "E0,19/12/2026,16:00,Arsenal,Chelsea,1.9,1.9,,,,,,,,,\n")
    rm = RM.Referenzmaerkte(cfg, TeamZuordnung(cfg), holen=lambda url: csv)
    spiel = {"liga": "1. Bundesliga", "heim": "FC Bayern München", "auswaerts": "Borussia Dortmund",
             "anpfiff": "2026-12-19T14:30:00+00:00"}
    r = rm.fuer_spiel(spiel)
    assert r["ueber_unter"] == {"ueber": 1.55, "unter": 2.7, "anbieter": "Betfair-Börse"}
    assert r["handicap"] == {"linie": -1.25, "heim": 1.95, "gast": 1.93, "anbieter": "Durchschnitt"}
    assert rm.fuer_spiel({**spiel, "anpfiff": "2026-12-25T14:30:00+00:00"}) is None       # anderer Tag
    assert rm.fuer_spiel({**spiel, "liga": "Premier League"}) is None
    assert 0.6 < RM.fair_ueber(r["ueber_unter"]) < 0.7
    kaputt = RM.Referenzmaerkte(cfg, TeamZuordnung(cfg), holen=lambda url: (_ for _ in ()).throw(OSError("offline")))
    assert kaputt.fuer_spiel(spiel) is None


# -- Belastung ---------------------------------------------------------------------------------
def test_belastung_aus_teamseite():
    def fx(i, utc, name="Bundesliga", gegner="X"):
        return {"id": i, "opponent": {"name": gegner}, "tournament": {"name": name},
                "status": {"utcTime": utc, "cancelled": False}}
    pp = {"fixtures": {"allFixtures": {"fixtures": [
        fx(1, "2026-12-01T19:00:00Z", "Club Friendlies"), fx(2, "2026-12-06T14:30:00Z"),
        fx(3, "2026-12-10T20:00:00Z", "Champions League", "Real Madrid"), fx(4, "2026-12-13T14:30:00Z"),
        fx(5, "2026-12-16T19:45:00Z", "DFB-Pokal", "Kiel"), fx(6, "2026-12-20T16:30:00Z")]}}}
    b = FotMob.belastung(pp, "2026-12-13T14:30:00Z", "4")
    assert b["spiele_14_tage"] == 2                                  # Testspiel zählt nicht, das Spiel selbst auch nicht
    assert b["ruhetage"] == pytest.approx(2.8, abs=0.05)
    assert b["letztes"]["wettbewerb"] == "Champions League" and b["letztes"]["gegner"] == "Real Madrid"
    assert b["naechstes"]["wettbewerb"] == "DFB-Pokal" and b["naechstes"]["tage"] == pytest.approx(3.2, abs=0.05)


# -- Auswertung: CLV je Stimme, weitere Märkte, KI-Laufzeit, Gewichte je Liga ------------------------
def _e(erg, kons, fair_start, fair_schluss, tq, tore=(1, 0), maerkte=None, liga="1. Bundesliga", modell_p=None):
    return {"ergebnis": erg, "konsens": kons, "fair": fair_start, "schluss": {"fair": fair_schluss},
            "tipico": tq, "modelle_letzte": {"Claude": {a: v * 100 for a, v in kons.items()}},
            "modell": modell_p, "prognose": {"verteilung": kons, "maerkte": maerkte or []}, "tore": tore, "liga": liga}


def test_clv_je_stimme():
    kons = {"1": 0.55, "X": 0.25, "2": 0.20}
    start = {"1": 0.48, "X": 0.27, "2": 0.25}
    schluss = {"1": 0.53, "X": 0.25, "2": 0.22}                     # Markt läuft Richtung Heimsieg
    e = [_e("1", kons, start, schluss, {"1": 2.0, "X": 3.5, "2": 4.0}) for _ in range(3)]
    r = auswertung.clv_stimmen(e)
    z = {x["name"]: x for x in r["stimmen"]}
    assert r["spiele"] == 3
    assert z["Konsens"]["wetten"] == 3 and z["Konsens"]["clv"] == pytest.approx(2.0 * 0.53 - 1)
    assert z["Konsens"]["richtung"] == 1.0 and z["Claude"]["positiv"] == 1.0
    assert auswertung.clv_stimmen([{**e[0], "schluss": None}])["spiele"] == 0


def test_weitere_maerkte_auf_dem_papier():
    maerkte = [{"gruppe": "tore", "schluessel": "ueber", "wahrscheinlichkeit": 0.6, "favorit": True, "quote": 2.0, "edge": 0.2},
               {"gruppe": "tore", "schluessel": "unter", "wahrscheinlichkeit": 0.4, "quote": 1.8, "edge": -0.28},
               {"gruppe": "btts", "schluessel": "btts_ja", "wahrscheinlichkeit": 0.55, "favorit": True},
               {"gruppe": "dc", "schluessel": "dc_1X", "wahrscheinlichkeit": 0.75, "favorit": True, "quote": 1.4, "edge": 0.05},
               {"gruppe": "handicap", "schluessel": "ah_heim", "linie": -0.75, "wahrscheinlichkeit": 0.45, "favorit": True,
                "quote": 2.0, "edge": 0.06}]
    e = [_e("1", {"1": 0.5, "X": 0.3, "2": 0.2}, None, None, None, tore=(3, 1), maerkte=maerkte),
         _e("X", {"1": 0.5, "X": 0.3, "2": 0.2}, None, None, None, tore=(1, 1), maerkte=maerkte)]
    r = {x["gruppe"]: x for x in auswertung.maerkte_auswertung(e, 0.04)}
    assert r["tore"]["anzahl"] == 2 and r["tore"]["trefferquote"] == 0.5 and r["tore"]["wetten"] == 2
    assert r["tore"]["gewinn"] == pytest.approx(1.0 - 1.0)
    assert r["btts"]["trefferquote"] == 1.0 and r["btts"]["ohne_quote"]
    assert r["dc"]["gewinn"] == pytest.approx(0.4 + 0.4)
    # Handicap −0,75 bei 3:1: voll gewonnen; bei 1:1: verloren
    assert r["handicap"]["wetten"] == 2 and r["handicap"]["gewinn"] == pytest.approx(1.0 - 1.0)
    assert auswertung._handicap_gewinn(maerkte[4], (2, 1)) == pytest.approx(0.5)      # noqa: SLF001 – halb gewonnen


def test_gewichte_je_liga(cfg, db):
    gut = {"1": 0.7, "X": 0.2, "2": 0.1}
    schlecht = {"1": 0.34, "X": 0.33, "2": 0.33}
    e = ([_e("1", schlecht, None, None, None, modell_p=gut, liga="Serie A") for _ in range(22)]
         + [_e("1", gut, None, None, None, modell_p=schlecht, liga="LaLiga") for _ in range(5)])
    w = auswertung.modell_gewicht_lernen(db, cfg, e)
    assert w["ligen"]["Serie A"]["gelernt"] and not w["ligen"]["LaLiga"]["gelernt"]
    assert tipps.optionen(db, cfg, "Serie A")["modell_gewicht"] == w["ligen"]["Serie A"]["gewicht"]
    assert tipps.optionen(db, cfg, "LaLiga")["modell_gewicht"] == w["gewicht"]           # zu wenige: gesamt
    assert tipps.optionen(db, cfg)["modell_gewicht"] == w["gewicht"]


def test_ki_laufzeit(db):
    spiel_anlegen(db, sid="k1", status="fertig")
    spiel_anlegen(db, sid="k2", heim="Freiburg", gast="Köln", liga="Serie A", status="fertig")
    t0 = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)
    for sid, m, r, st, dauer, fehler in (("k1", "Claude", "1", "fertig", 120, None), ("k1", "Gemini", "1", "fertig", 60, None),
                                         ("k2", "Claude", "1", "fehlgeschlagen", 30, "Nutzungslimit erreicht"),
                                         ("k2", "Gemini", "1", "fertig", 90, None)):
        db.schreibe_runde(sid, m, r, status=st, start=zeit.iso(t0), ende=zeit.iso(t0 + timedelta(seconds=dauer)), fehler=fehler)
    k = auswertung.ki_laufzeit(db)
    m = {x["name"]: x for x in k["modelle"]}
    assert m["Claude"]["laeufe"] == 2 and m["Claude"]["fehlgeschlagen"] == 1 and m["Claude"]["limit"] == 1
    assert m["Gemini"]["dauer_mittel"] == pytest.approx(75)
    assert {x["name"]: x["spiele"] for x in k["ligen"]} == {"1. Bundesliga": 1, "Serie A": 1}


# -- Sicherung -------------------------------------------------------------------------------------
def test_sicherung_taeglich_aufraeumen_und_wiederherstellen(tmp_path):
    db = DB(tmp_path / "live.sqlite")
    db.setze_zustand("marke", "vorher")
    ordner = tmp_path / "sicherungen"
    erg = sicherung.taeglich(db, ordner=ordner)
    assert erg and (ordner / erg["name"]).exists()
    assert sicherung.taeglich(db, ordner=ordner) is None                 # heute schon gesichert
    alt = ordner / "wettsyndikat_2020-01-01.sqlite"
    alt.write_bytes((ordner / erg["name"]).read_bytes())
    sicherung.sichern(db, ordner=ordner, zusatz="manuell")
    assert not alt.exists()                                              # älter als 14 Tage: gelöscht
    db.setze_zustand("marke", "nachher")
    r = sicherung.wiederherstellen(db, erg["name"], ordner=ordner)
    assert db.zustand("marke") == "vorher" and "vor_wiederherstellung" in r["vorher"]
    assert any(x["art"] == "vor_wiederherstellung" for x in sicherung.liste(ordner))
    with pytest.raises(FileNotFoundError):
        sicherung.wiederherstellen(db, "../live.sqlite", ordner=ordner)


# -- App: Verlauf, Teamseite, Tagesbericht, mehrere Tage, Selbsttest ---------------------------------
def _analysiert(db, sid, heim, gast, minuten=240, ergebnis=None):
    spiel_anlegen(db, sid=sid, heim=heim, gast=gast, minuten=minuten, status="fertig")
    db.speichere_quoten(sid, "referenz", {"1": 1.9, "X": 3.6, "2": 4.2}, anbieter="Pinnacle", quelle="t", anlass="analyse",
                        zeit="2026-01-01T10:00:00+00:00")
    db.speichere_quoten(sid, "referenz", {"1": 1.8, "X": 3.7, "2": 4.6}, anbieter="Pinnacle", quelle="t", anlass="update",
                        zeit="2026-01-01T12:00:00+00:00")
    db.speichere_quoten(sid, "tipico", {"1": 1.85, "X": 3.5, "2": 4.0}, anbieter="Tipico", quelle="t", anlass="analyse")
    for m in ("Claude", "Gemini"):
        for r, p in (("1", (55, 25, 20)), ("3", (60, 22, 18))):
            blk = {"p": dict(zip("1X2", p)), "anpassungen": [], "tendenz": "1", "sicherheit": "mittel",
                   "gegenargument": "", "runde": int(r)}
            db.schreibe_runde(sid, m, r, status="fertig", gueltig=1, datenblock=json.dumps(blk))
    if ergebnis:
        th, ta = ergebnis
        db.setze_spiel(sid, tore_heim=th, tore_auswaerts=ta, ergebnis="1" if th > ta else "2" if ta > th else "X")


def test_verlauf_im_spieldetail(cfg, db):
    _analysiert(db, "v1", "Bayern", "Bochum")
    v = App(cfg, db).spiel_detail("v1")["verlauf"]
    assert [r["runde"] for r in v["runden"]] == ["1", "3"]
    assert v["runden"][1]["konsens"]["1"] == pytest.approx(0.6) and set(v["runden"][0]["modelle"]) == {"Claude", "Gemini"}
    assert len(v["quoten"]["fair"]) == 2 and v["quoten"]["fair"][1]["1"] > v["quoten"]["fair"][0]["1"]
    assert v["quoten"]["tipico"][0]["1"] == 1.85


def test_teamseite(cfg, db):
    _analysiert(db, "t1", "FC Bayern München", "VfL Bochum", minuten=-3000, ergebnis=(3, 0))
    _analysiert(db, "t2", "Borussia Dortmund", "FC Bayern München", minuten=-1500, ergebnis=(2, 1))
    _analysiert(db, "t3", "FC Bayern München", "SC Freiburg", minuten=2000)
    a = App(cfg, db)

    class Fm:
        async def liga(self, liga):
            return {}

        @staticmethod
        def tabelle(pp):
            return {"all": {"9823": {"id": 9823, "name": "Bayern München", "idx": 1, "pts": 33, "played": 13, "scoresStr": "40-10"}},
                    "teamForm": {"9823": [{"resultString": "W"}, {"resultString": "L"}]}, "xg": {}}
    a.fotmob = Fm()
    t = asyncio.run(a.team("FC Bayern München"))
    assert [s["id"] for s in t["spiele"]] == ["t3", "t2", "t1"]
    assert t["tipps"]["mit_ergebnis"] == 2 and t["tipps"]["getroffen"] == 2         # Tipp „1“ (Heimteam) traf beide Male
    assert {s["id"]: s["team_ergebnis"] for s in t["spiele"]} == {"t3": None, "t2": "N", "t1": "S"}
    assert t["tabelle"]["platz"] == 1 and t["tabelle"]["form"] == ["S", "N"]
    assert t["naechstes"]["gegner"] == "SC Freiburg" and t["abweichung"]["spiele"] == 3
    with pytest.raises(AppFehler):
        asyncio.run(a.team("Unbekannt"))


def test_tagesbericht(cfg, db, tmp_path, monkeypatch):
    monkeypatch.setattr(sicherung, "ORDNER", tmp_path / "leer")      # andere Tests legen schon Sicherungen an
    zeit.setze_uhr(lambda: datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc))
    db.ausfuehren("INSERT INTO spiele(id, datum, liga, heim, auswaerts, anpfiff, analyse_status, erstellt)"
                  " VALUES('h1','2026-12-15','1. Bundesliga','A','B','2026-12-15T19:30:00+00:00','neu','x')")
    db.ausfuehren("INSERT INTO spiele(id, datum, liga, heim, auswaerts, anpfiff, analyse_status, erstellt, ergebnis, tore_heim, tore_auswaerts)"
                  " VALUES('g1','2026-12-14','Serie A','Inter','Milan','2026-12-14T19:45:00+00:00','fertig','x','1',2,0)")
    db.speichere_bewertung("g1", {"ampel": "gelb", "prognose": {"tipp": "1"}})
    b = App(cfg, db).tagesbericht()
    assert b["heute"]["spiele"] == 1 and b["heute"]["je_liga"] == {"1. Bundesliga": 1}
    assert b["gestern"]["tipps"] == 1 and b["gestern"]["tipps_getroffen"] == 1
    assert any("Sicherung" in w for w in b["warnungen"])


def test_mehrere_tage_laden_ueberspringt_spielfreie_tage(cfg, db):
    zeit.setze_uhr(lambda: datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc))
    a = App(cfg, db)
    geladen = []

    async def kalender(tage=15):
        return {"tage": [{"datum": "2026-12-18", "anzahl": 2}, {"datum": "2026-12-19", "anzahl": 0},
                         {"datum": "2026-12-20", "anzahl": 5}], "fehler": {}}

    async def laden(tag):
        geladen.append(tag.isoformat())
        return [{}] * (2 if tag.day == 18 else 5)
    a.kalender, a.spieltag_laden = kalender, laden
    r = asyncio.run(a.spieltage_laden(date(2026, 12, 18), date(2026, 12, 20)))
    assert geladen == ["2026-12-18", "2026-12-20"] and r["gesamt"] == 7
    assert r["tage"][1]["uebersprungen"]
    with pytest.raises(AppFehler):
        asyncio.run(a.spieltage_laden(date(2026, 12, 1), date(2026, 12, 20)))


def test_tipico_selbsttest_waehlt_anstehendes_spiel_je_liga(cfg, db):
    spiel_anlegen(db, sid="s1", minuten=600)
    spiel_anlegen(db, sid="s0", heim="Mainz", gast="Union", minuten=5)          # zu knapp vor Anpfiff
    a = App(cfg, db)
    async def verbinden():
        return True
    a.chrome.verbinden = verbinden
    gesehen = {}

    async def selbsttest(spiele):
        gesehen.update(spiele)
        return [{"liga": l, "ok": l != "LaLiga"} for l in spiele]
    a.tipico.selbsttest = selbsttest
    r = asyncio.run(a.tipico_selbsttest())
    assert gesehen["1. Bundesliga"]["id"] == "s1" and gesehen["Serie A"] is None
    assert not r["ok"] and db.zustand("tipico_selbsttest")["ligen"][0]["ok"]
    assert any("Selbsttest" in w for w in a.tagesbericht()["warnungen"])


def test_api_routen_vorhanden():
    from pathlib import Path
    srv = (Path(__file__).resolve().parent.parent / "wettsyndikat" / "server.py").read_text(encoding="utf-8")
    for route in ("/api/spieltage/laden", "/api/team", "/api/tagesbericht", "/api/sicherungen",
                  "/api/sicherungen/wiederherstellen", "/api/tipico/selbsttest"):
        assert f'"{route}"' in srv
    assert math.isfinite(1.0)
