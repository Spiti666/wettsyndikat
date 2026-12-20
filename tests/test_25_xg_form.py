"""xG-Form der letzten Ligaspiele aus open-matchday (Wunsch des Nutzers, 20.12.2026)."""
from datetime import date, datetime, timedelta, timezone

import pytest
from conftest import spiel_anlegen
from fakes import Drehbuch, FakeAdapter, FakeFotMob, FakeOdds, FakeTipico

from wettsyndikat import analyse as analyse_modul
from wettsyndikat import zeit
from wettsyndikat.analyse import Analyse
from wettsyndikat.daten import openmatchday as OM
from wettsyndikat.daten.paket import baue_paket
from wettsyndikat.notaus import NotAus
from wettsyndikat.teams import TeamZuordnung

KOPF = ("gw,date,time,home,away,ft_home,ft_away,ft_result,home_target,away_target,home_xg,away_xg,"
        "home_big_chances,away_big_chances,goal_minutes,source\n")


def _csv(zeilen):
    return KOPF + "".join(z + "\n" for z in zeilen)


def _quelle(dateien, urls=None):
    """Nachgebautes GitHub: Saison-Kürzel → Zeilen; fehlende Dateien wie dort mit 404."""
    def holen(url):
        if urls is not None:
            urls.append(url)
        for saison, zeilen in dateien.items():
            if url.endswith(f"_{saison}.csv"):
                return _csv(zeilen)
        raise OSError("404 Not Found")
    return holen


ZEILEN = [
    # Schalke: fünf Spiele vor dem 20.12., eines ohne xG; am 20.12. selbst und danach zählt nichts
    '1,2026-11-01,15:30,FC Schalke 04,VfB Stuttgart,1,0,H,4,3,0.8,1.2,1,2,"50",openligadb',
    '2,2026-11-08,15:30,SC Freiburg,FC Schalke 04,0,3,A,2,6,0.9,1.1,1,1,"1,2,3",openligadb',
    '3,2026-11-22,15:30,FC Schalke 04,Hamburger SV,2,0,H,5,2,1.0,0.7,2,0,"4,5",openligadb',
    '4,2026-11-29,15:30,RB Leipzig,FC Schalke 04,1,2,H,3,4,,,,,"6,7,8",fd.co.uk',
    '5,2026-12-06,15:30,FC Schalke 04,1. FC Köln,3,1,H,7,2,1.2,0.6,2,1,"9,10,11,12",openligadb',
    '6,2026-12-13,15:30,FC Augsburg,FC Schalke 04,0,0,D,1,1,0.3,0.4,0,0,,openligadb',
    '7,2026-12-20,18:30,FC Schalke 04,Borussia Dortmund,5,0,H,9,0,4.0,0.1,5,0,"1,2,3,4,5",openligadb',
    # Dortmund: nur zwei Spiele, beide ohne xG
    '1,2026-11-01,18:30,Borussia Dortmund,SC Freiburg,2,2,D,5,5,,,,,"1,2,3,4",fd.co.uk',
    '2,2026-11-08,18:30,Hamburger SV,Borussia Dortmund,0,1,A,1,4,,,,,"9",fd.co.uk',
    # kaputte Zeile ohne Ergebnis wird übersprungen
    '3,2026-11-15,18:30,Borussia Dortmund,RB Leipzig,,,,,,,,,,,',
]
SPIEL = {"liga": "1. Bundesliga", "heim": "Schalke 04", "auswaerts": "Borussia Dortmund",
         "anpfiff": "2026-12-20T17:30:00+00:00"}


@pytest.fixture
def om(cfg):
    urls = []
    o = OM.OpenMatchday(cfg, TeamZuordnung(cfg), holen=_quelle({"2627": ZEILEN}, urls))
    o.urls = urls
    return o


def test_zeile_liest_werte_und_luecken():
    z = OM.zeile({"\ufeffdate": "2026-11-29", "home": "A", "away": "B", "ft_home": "1", "ft_away": "2",
                  "home_target": "3", "away_target": "4", "home_xg": "", "away_xg": "", "home_big_chances": ""})
    assert z["datum"] == date(2026, 11, 29) and z["tore"] == (1, 2) and z["aufs_tor"] == (3, 4)
    assert z["xg"] == (None, None) and z["grosschancen"] == (None, None)
    assert OM.zeile({"date": "2026-11-29", "home": "A", "away": "B", "ft_home": "", "ft_away": ""}) is None


def test_letzte_fuenf_spiele_vor_dem_anpfiff(om):
    f = om.fuer_spiel(SPIEL)
    basis = "https://raw.githubusercontent.com/oladeeayo/open-matchday/master/data/GER_1_bundesliga/results_"
    assert om.urls == [basis + "2627.csv", basis + "2526.csv"]       # Dortmund hat nur 2 Spiele: Vorsaison versucht
    h = f["heim"]
    assert h["name"] == "FC Schalke 04" and h["anzahl"] == 5
    assert [s["datum"] for s in h["spiele"]] == ["2026-11-08", "2026-11-22", "2026-11-29", "2026-12-06", "2026-12-13"]
    assert h["spiele"][0] == {"datum": "2026-11-08", "heim": False, "gegner": "SC Freiburg", "tore": 3, "gegentore": 0,
                              "xg": 1.1, "xga": 0.9, "aufs_tor": 6, "aufs_tor_gegen": 2,
                              "grosschancen": 1, "grosschancen_gegen": 1}
    assert h["mit_xg"] == 4
    assert h["xg"] == pytest.approx((1.1 + 1.0 + 1.2 + 0.4) / 4)
    assert h["xga"] == pytest.approx((0.9 + 0.7 + 0.6 + 0.3) / 4)
    assert h["tore_minus_xg"] == pytest.approx((3 + 2 + 3 + 0) - (1.1 + 1.0 + 1.2 + 0.4))   # +4,3
    assert h["gegentore_minus_xga"] == pytest.approx(1 - 2.5)
    assert h["aufs_tor"] == pytest.approx((6 + 5 + 4 + 7 + 1) / 5)
    g = f["auswaerts"]
    assert g["anzahl"] == 2 and g["mit_xg"] == 0 and g["xg"] is None and g["tore_minus_xg"] is None
    assert om.fuer_spiel(SPIEL)["heim"]["anzahl"] == 5 and len(om.urls) == 2               # zwischengespeichert


def test_text_fuers_datenpaket(om):
    zeilen = OM.text(om.fuer_spiel(SPIEL), "Schalke 04", "Borussia Dortmund")
    t = "\n".join(zeilen)
    assert zeilen[0].startswith("[xG-Form, letzte 5 Ligaspiele, älteste → neueste] (Quelle: open-matchday")
    assert "- Schalke 04: Ø xG 0,9 : 0,6 xGA" in t and "(4 von 5 Spielen mit xG)" in t
    assert "Ø Schüsse aufs Tor 4,6 : 2,0" in t and "Ø Großchancen 1,2 : 0,5" in t
    assert "+4,3 Tore mehr als xG (Chancen sehr effizient genutzt" in t
    assert "Gegentore gegenüber xGA" in t or "Gegentore passen zu xGA" in t
    assert "Spiele: A 3:0 SC Freiburg, xG 1,1:0,9; H 2:0 Hamburger SV, xG 1,0:0,7; A 2:1 RB Leipzig;" in t
    assert "- Borussia Dortmund: kein xG in den letzten 2 Spielen; Ø Schüsse aufs Tor 4,5 : 3,0" in t
    assert OM.text(None, "A", "B") == []


def test_unscharfer_name_und_unbekannte_liga(cfg):
    csv = _csv(['1,2026-11-01,14:00,R. Racing Club,Sevilla FC,1,1,D,3,3,1.0,1.0,1,1,"1,2",fixturedl'])
    o = OM.OpenMatchday(cfg, TeamZuordnung(cfg), holen=lambda url: csv)
    f = o.fuer_spiel({"liga": "LaLiga", "heim": "Racing Santander", "auswaerts": "Sevilla",
                      "anpfiff": "2026-12-20T13:00:00+00:00"})
    assert f["heim"]["name"] == "R. Racing Club" and f["auswaerts"]["name"] == "Sevilla FC"
    assert o.fuer_spiel({**SPIEL, "liga": "Ligue 1"}) is None


def test_offline_haelt_nichts_auf(cfg):
    o = OM.OpenMatchday(cfg, TeamZuordnung(cfg), holen=lambda url: (_ for _ in ()).throw(OSError("offline")))
    assert o.fuer_spiel(SPIEL) is None


def test_abschnitt_im_datenpaket(om):
    f = om.fuer_spiel(SPIEL)
    text, daten = baue_paket(spiel=SPIEL, referenz=None, tipico=None, tabelle=None, tabelle_zeit=None,
                             spielseite=None, spielseite_zeit=None, aufstellung=None, xg_form=f)
    assert "[xG-Form, letzte 5 Ligaspiele" in text and daten["xg_form"] is f
    text, daten = baue_paket(spiel=SPIEL, referenz=None, tipico=None, tabelle=None, tabelle_zeit=None,
                             spielseite=None, spielseite_zeit=None, aufstellung=None)
    assert "[xG-Form" not in text and daten["xg_form"] is None


async def test_analyse_holt_xg_form_nur_wenn_eingeschaltet(cfg, db, monkeypatch):
    monkeypatch.setattr(analyse_modul, "erzeuge_adapter", lambda m, *a, **k: FakeAdapter(m, Drehbuch()))
    an = Analyse(cfg, db, None, NotAus(), FakeFotMob(), FakeOdds(), FakeTipico(), TeamZuordnung(cfg))
    anpfiff = (datetime.now(timezone.utc) + timedelta(minutes=180)).date()
    vorher = (anpfiff - timedelta(days=7)).isoformat()
    saison = OM.saison_codes(anpfiff, 1)[0]
    an.openmatchday.holen = _quelle(
        {saison: [f'1,{vorher},15:30,FC Schalke 04,VfB Stuttgart,2,1,H,6,3,1.9,0.8,3,1,"1,2,3",openligadb']})

    async def ohne_kicker(*a, **k):
        return None
    monkeypatch.setattr(an.kicker, "aufstellung", ohne_kicker)
    spiel = spiel_anlegen(db)
    text, paket = await an.datenpaket(spiel)                        # in Tests standardmäßig aus
    assert "[xG-Form" not in text and paket["xg_form"] is None
    cfg.speichern({"zusatzdaten.xg_form": True})
    text, paket = await an.datenpaket(spiel)
    assert "[xG-Form, letzte 5 Ligaspiele" in text and "H 2:1 VfB Stuttgart, xG 1,9:0,8" in text
    assert paket["xg_form"]["heim"]["mit_xg"] == 1
    an.openmatchday._stand.clear()
    an.openmatchday.holen = lambda url: (_ for _ in ()).throw(OSError("offline"))
    text, paket = await an.datenpaket(spiel)                        # Quelle weg: Analyse läuft weiter
    assert "[xG-Form" not in text and paket["xg_form"] is None


# -- läuft von selbst: tägliche Aktualisierung und Saisonwechsel (Wunsch des Nutzers, 20.12.2026) --
def test_neue_daten_werden_von_selbst_nachgeladen(cfg, monkeypatch):
    uhr = [1000.0]
    monkeypatch.setattr(OM.time, "monotonic", lambda: uhr[0])
    dateien = {"2627": ZEILEN[:3]}
    urls = []
    o = OM.OpenMatchday(cfg, TeamZuordnung(cfg), holen=_quelle(dateien, urls))
    assert o.fuer_spiel(SPIEL)["heim"]["anzahl"] == 3
    dateien["2627"] = ZEILEN                                      # open-matchday hat neu gebaut
    uhr[0] += OM.MAX_ALTER - 60
    assert o.fuer_spiel(SPIEL)["heim"]["anzahl"] == 3             # noch zwischengespeichert
    uhr[0] += 120
    assert o.fuer_spiel(SPIEL)["heim"]["anzahl"] == 5             # nach drei Stunden von selbst neu geholt
    assert OM.MAX_ALTER == 3 * 3600


def test_saisonbeginn_fuellt_mit_vorsaison_auf(cfg):
    neu = ['1,2027-08-28,20:30,FC Schalke 04,VfB Stuttgart,1,0,H,4,3,1.4,0.5,2,1,"50",openligadb',
           '2,2027-09-04,15:30,SC Freiburg,FC Schalke 04,2,2,D,5,5,1.6,1.7,2,2,"1,2,3,4",openligadb']
    alt = ['30,2027-05-01,15:30,FC Schalke 04,Hamburger SV,0,1,A,2,4,0.6,1.3,0,2,"70",openligadb',
           '31,2027-05-08,15:30,RB Leipzig,FC Schalke 04,3,0,H,8,1,2.5,0.3,4,0,"1,2,3",openligadb',
           '32,2027-05-15,15:30,FC Schalke 04,1. FC Köln,1,1,D,3,3,,,,,"5,6",fd.co.uk',
           '33,2027-05-22,15:30,FC Augsburg,FC Schalke 04,0,2,A,2,5,0.7,1.8,1,3,"7,8",openligadb',
           '34,2027-05-29,15:30,FC Schalke 04,Borussia Dortmund,1,3,A,3,6,0.9,2.2,1,4,"1,2,3,4",openligadb']
    o = OM.OpenMatchday(cfg, TeamZuordnung(cfg), holen=_quelle({"2728": neu, "2627": alt}))
    f = o.fuer_spiel({**SPIEL, "auswaerts": "Hamburger SV", "anpfiff": "2027-09-12T15:30:00+00:00"})
    assert [s["datum"] for s in f["heim"]["spiele"]] == ["2027-05-15", "2027-05-22", "2027-05-29",
                                                         "2027-08-28", "2027-09-04"]
    assert f["auswaerts"]["anzahl"] == 1                          # HSV nur aus der Vorsaison bekannt


def test_neue_saison_noch_nicht_da_nimmt_vorsaison(cfg):
    urls = []
    o = OM.OpenMatchday(cfg, TeamZuordnung(cfg), holen=_quelle({"2627": ZEILEN}, urls))
    f = o.fuer_spiel({**SPIEL, "anpfiff": "2027-07-20T17:30:00+00:00"})   # Juli: Saison 27/28, Datei fehlt
    assert urls[0].endswith("_2728.csv") and urls[1].endswith("_2627.csv")
    assert f["heim"]["anzahl"] == 5 and f["heim"]["spiele"][-1]["datum"] == "2026-12-20"
