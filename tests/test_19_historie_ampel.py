"""Ideen aus ProphitBet: RPS, Skill und MAPD, Historischer Check (football-data.co.uk)
sowie die abgestufte Ampel-Anzeige (Rot nur bei echten Hindernissen)."""
import os
import time
from datetime import date

import pytest

from wettsyndikat import ampel, auswertung, historie
from wettsyndikat import rechnung as R
from wettsyndikat.daten.paket import baue_paket

KOPF = "Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,HxG,AxG,B365H,B365D,B365A,PSCH,PSCD,PSCA,AvgH,AvgD,AvgA\n"


def _csv(zeilen: list[tuple]) -> str:
    return KOPF + "".join(
        f"D1,{d},15:30,{h},{g},{th},{tg},{'H' if th > tg else 'A' if tg > th else 'D'},1.2,0.9,{q1},{qx},{q2},{p1},{px},{p2},{q1},{qx},{q2}\n"
        for d, h, g, th, tg, (q1, qx, q2), (p1, px, p2) in zeilen)


def _saison(anzahl_runden: int = 6) -> str:
    """Vier Teams, jeder gegen jeden; „A“ gewinnt zu Hause immer deutlich."""
    teams = ["A", "B", "C", "D"]
    zeilen, tag = [], 1
    for r in range(anzahl_runden):
        paare = [(teams[i], teams[j]) for i in range(4) for j in range(4) if i != j][r * 2:(r * 2) + 2] or [("A", "B"), ("C", "D")]
        for h, g in paare:
            th, tg = (3, 0) if h == "A" else (1, 1)
            zeilen.append((f"{tag:02d}/09/2025", h, g, th, tg, (1.9, 3.6, 4.2), (2.0, 3.5, 4.0)))
        tag += 1
    return _csv(zeilen)


# -- Kennzahlen --------------------------------------------------------------------------------
def test_rps_wie_prophitbet():
    assert R.rps({"1": 1, "X": 0, "2": 0}, "1") == 0
    # 1 sicher getippt, 2 gekommen: maximaler Fehler 1; X gekommen: nur halb so schlimm
    assert R.rps({"1": 1, "X": 0, "2": 0}, "2") == pytest.approx(1.0)
    assert R.rps({"1": 1, "X": 0, "2": 0}, "X") == pytest.approx(0.5)
    assert R.rps({"1": 0.5, "X": 0.3, "2": 0.2}, "1") == pytest.approx(((0.5 - 1) ** 2 + (0.8 - 1) ** 2) / 2)


def _eintrag(erg, markt, modell, kons=None):
    return {"ergebnis": erg, "modelle_letzte": {}, "fair": markt, "modell": modell, "konsens": kons, "prognose": None}


def test_rangliste_mit_rps_skill_und_mapd():
    markt = {"1": 0.45, "X": 0.28, "2": 0.27}
    gut = {"1": 0.65, "X": 0.20, "2": 0.15}
    e = [_eintrag("1", markt, gut) for _ in range(8)] + [_eintrag("X", markt, gut) for _ in range(2)]
    r = {z["name"]: z for z in auswertung.rangliste(e)}
    assert r["Markt (fair)"]["skill"] is None and r["Markt (fair)"]["mapd"] is None
    sm = r["Statistikmodell"]
    assert sm["skill"] > 0 and sm["rps"] < r["Markt (fair)"]["rps"]
    assert sm["mapd"] == pytest.approx((0.2 + 0.08 + 0.12) / 3)


# -- Ampel-Anzeige -----------------------------------------------------------------------------
@pytest.mark.parametrize("ampel_,code,edge,stufe", [
    ("gruen", None, 0.06, "gruen"),
    ("gelb", None, None, "gelb"),
    ("rot", "A", 0.05, "rot"),
    ("rot", "L", 0.05, "rot"),
    ("rot", "E", 0.021, "knapp"),        # positiv, aber unter 4 %
    ("rot", "S", 0.07, "knapp"),         # Edge reicht, weiche Regel fehlt
    ("rot", "G", 0.05, "knapp"),
    ("rot", "E", -0.04, "neutral"),      # Tipico unter fair: der Normalfall
    ("rot", "Q", 0.09, "neutral"),       # Quote außerhalb des Bereichs
])
def test_anzeige_stufen(ampel_, code, edge, stufe):
    a = ampel.anzeige(ampel_, code, {"bester_edge": edge, "min_edge": 0.04, "bester_tipp": "1", "grund": "x"})
    assert a["stufe"] == stufe and a["text"] and "titel" in a


def test_anzeige_knapp_schwelle_und_regeln_bleiben_streng(cfg, db):
    d = {"bester_edge": 0.01, "min_edge": 0.04, "bester_tipp": "X"}
    assert ampel.anzeige("rot", "E", d)["stufe"] == "knapp"
    assert ampel.anzeige("rot", "E", d, knapp_ab=0.02)["stufe"] == "neutral"
    assert ampel.anzeige(None, None, d) is None
    cfg.speichern({"regeln.knapp_ab_edge": 0.02})
    assert cfg.e("regeln.knapp_ab_edge") == pytest.approx(0.02)


# -- Historischer Check ------------------------------------------------------------------------
def test_saison_codes_und_zeile():
    assert historie.saison_codes(date(2026, 12, 14), 3) == ["2627", "2526", "2425"]
    assert historie.saison_codes(date(2027, 3, 1), 1) == ["2627"]
    z = historie.lese_csv("﻿" + _csv([("28/08/2026", "Bayern Munich", "Stuttgart", 5, 1, (1.22, 7, 10), (1.25, 7.5, 11))]))[0]
    assert z["datum"] == "2026-08-28" and z["ergebnis"] == "1" and z["referenz_quelle"] == "PSCH"
    assert z["wettquote"] == {"1": 1.22, "X": 7.0, "2": 10.0} and z["xg_heim"] == 1.2
    assert historie.zeile({"HomeTeam": "A", "AwayTeam": "B", "FTHG": "", "FTAG": "", "Date": "01/01/26"}) is None


def test_lade_zwischenspeicher(cfg, tmp_path):
    abrufe = []

    def holen(url):
        abrufe.append(url)
        return _saison()

    h = historie.lade(cfg, "1. Bundesliga", saisons=2, heute=date(2026, 12, 14), holen=holen, ordner=tmp_path)
    assert sorted(h["saisons"]) == ["2526", "2627"] and len(abrufe) == 2
    assert abrufe[0] == "https://football-data.co.uk/mmz4281/2627/D1.csv"
    historie.lade(cfg, "1. Bundesliga", saisons=2, heute=date(2026, 12, 14), holen=holen, ordner=tmp_path)
    assert len(abrufe) == 2                                   # alles frisch im Zwischenspeicher
    alt = time.time() - 13 * 3600
    os.utime(tmp_path / "D1_2627.csv", (alt, alt))
    historie.lade(cfg, "1. Bundesliga", saisons=2, heute=date(2026, 12, 14), holen=holen, ordner=tmp_path)
    assert len(abrufe) == 3 and abrufe[-1].endswith("/2627/D1.csv")   # nur die laufende Saison neu

    def kaputt(url):
        raise OSError("offline")
    h = historie.lade(cfg, "1. Bundesliga", saisons=2, heute=date(2026, 12, 14), holen=kaputt, ordner=tmp_path, neu=True)
    assert len(h["saisons"]) == 2 and len(h["fehler"]) == 2      # Zwischenspeicher hilft offline
    with pytest.raises(KeyError):
        historie.lade(cfg, "Ligue 1", holen=holen, ordner=tmp_path)


def test_nachspielen_ohne_blick_in_die_zukunft():
    spiele = historie.lese_csv(_saison(10))        # ab Runde 7 spielt A noch viermal zu Hause
    aus = historie.nachspielen({"2526": spiele}, min_spiele=2)
    assert aus, "nach zwei Spieltagen muss das Modell rechnen"
    erstes = aus[0]["datum"]
    # Kein Spiel der ersten beiden Spieltage wird bewertet (zu wenig Vorwissen)
    assert erstes > "2025-09-02"
    a_heim = [s for s in aus if s["heim"] == "A"]
    assert a_heim and all(s["p_modell"]["1"] > 0.5 for s in a_heim)   # A gewinnt zu Hause immer deutlich


def test_auswerten_filter_und_profil():
    def sp(erg, p, q, ref=(2.0, 3.5, 4.0)):
        th, tg = {"1": (2, 0), "X": (1, 1), "2": (0, 1)}[erg]
        return {"ergebnis": erg, "tore_heim": th, "tore_gast": tg, "p_modell": dict(zip("1X2", p)),
                "wettquote": dict(zip("1X2", q)), "referenz": dict(zip("1X2", ref))}
    spiele = [sp("1", (0.6, 0.25, 0.15), (2.0, 3.5, 4.0)),       # Edge 20 % auf 1, gewonnen: +1
              sp("2", (0.6, 0.25, 0.15), (2.0, 3.5, 4.0)),       # Edge 20 % auf 1, verloren: −1
              sp("X", (0.30, 0.34, 0.36), (1.5, 2.5, 2.6))]      # kein Edge ≥ 0
    erg = historie.auswerten(spiele, gewicht=0.25, min_edge=0.04)
    f0 = erg["filter"][0]
    assert f0["min_edge"] == 0 and f0["modell"]["wetten"] == 2 and f0["modell"]["gewinn"] == 0 and f0["modell"]["roi"] == 0
    assert erg["profil"]["1"] == pytest.approx(1 / 3) and erg["profil"]["tore"] == pytest.approx(5 / 3)
    namen = [v["name"] for v in erg["vergleich"]]
    assert namen[0] == "Statistikmodell" and namen[1] == "Markt (fair)" and "Mischung" in namen[2]
    assert erg["vergleich"][1]["skill"] is None and erg["vergleich"][0]["skill"] is not None
    assert sum(k["n"] for k in erg["kalibrierung"]) == 9


def test_check_und_ligaprofil_im_datenpaket(cfg, tmp_path):
    texte = {"2627": _saison(6), "2526": _saison(6)}
    erg = historie.check(cfg, "1. Bundesliga", heute=date(2026, 12, 14), ordner=tmp_path,
                         holen=lambda url: texte[url.split("/")[-2]])
    assert erg["spiele_gesamt"] == 24 and erg["profil"]["spiele"] == 24 and erg["filter"]
    assert erg["saisons"] == ["2627", "2526"]
    # Profil fürs Datenpaket erst ab 100 Spielen – hier zu wenige
    assert historie.profil_text(cfg, "1. Bundesliga", tmp_path) is None
    for s in ("2425", "2324", "2223", "2122", "2021"):
        (tmp_path / f"D1_{s}.csv").write_text(_saison(6), encoding="utf-8")
    (tmp_path / "D1_1920.csv").write_text(_saison(6), encoding="utf-8")
    assert historie.profil_text(cfg, "1. Bundesliga", tmp_path) is None   # 8 Dateien × 12 = 96 < 100
    (tmp_path / "D1_1819.csv").write_text(_saison(6), encoding="utf-8")
    t = historie.profil_text(cfg, "1. Bundesliga", tmp_path)
    assert t.startswith("[Ligaprofil 1. Bundesliga, 108 Spiele") and "Remis" in t and "Tore je Spiel" in t
    assert "Ø 1,67 Tore" in t or "Tore je Spiel" in t
    spiel = {"id": "1", "heim": "A", "auswaerts": "B", "liga": "1. Bundesliga", "anpfiff": "2026-12-13T14:30:00+00:00"}
    text, _ = baue_paket(spiel=spiel, referenz=None, tipico=None, tabelle=None, tabelle_zeit=None,
                         spielseite=None, spielseite_zeit=None, aufstellung=None, ligaprofil=t)
    assert t in text


def test_api_historie(cfg, db, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from wettsyndikat.app import App
    from wettsyndikat.server import erstelle_app
    monkeypatch.setattr(historie, "CACHE", tmp_path)
    monkeypatch.setattr(historie, "_holen_httpx", lambda url: _saison(6))

    class OhneStart(App):
        async def start(self):
            pass

        async def stopp(self):
            pass

    with TestClient(erstelle_app(OhneStart(cfg, db))) as c:
        r = c.get("/api/historie", params={"liga": "Serie A"})
        assert r.status_code == 200 and r.json()["code"] == "I1" and r.json()["spiele_gesamt"] == 36
        r = c.get("/api/historie", params={"liga": "Eredivisie"})
        assert r.status_code >= 400
