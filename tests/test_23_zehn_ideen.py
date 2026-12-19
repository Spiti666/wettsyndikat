"""Zehn Verbesserungen vom 19.12.2026: Tipico-Anmeldung und -Dialoge, Spielsuche, Probelauf-Wertung,
Unentschieden-Bremse (Regel U), Kaltstart, Quotenverlauf, Torerwartung aus Marktquoten, Nachbetrachtung."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from conftest import block, spiel_anlegen
from test_4_ampel import REF, blk, standard

from wettsyndikat import auswertung as A
from wettsyndikat import fruehquoten, modell as M, nachbetrachtung as N, rechnung as R, tipps, zeit
from wettsyndikat.ampel import daempfen, regel_u
from wettsyndikat.db import jetzt_utc
from wettsyndikat.teams import TeamZuordnung, normalform
from wettsyndikat.tipico.seite import fremde_auswahl, quote_aus_knopf


# -- 7. Tipico: Quoten ab 10, Namen, Suche ---------------------------------------------------------
def test_quote_aus_knopf_auch_ohne_nachkommastellen():
    assert quote_aus_knopf("1\n2,35") == 2.35
    assert quote_aus_knopf("2\n11") == 11.0          # Tipico zeigt „11“ statt „11,00“
    assert quote_aus_knopf("X\n4,5") == 4.5
    assert quote_aus_knopf("X") is None
    assert quote_aus_knopf("1\nGesperrt") is None


def test_tipico_kuerzel_werden_ignoriert():
    for tipico, unser in (("CF Getafe", "Getafe"), ("UD Levante", "Levante"), ("Sunderland AFC", "Sunderland"),
                          ("CA Osasuna", "Osasuna"), ("Everton FC", "Everton"), ("AS Roma", "Roma")):
        assert normalform(tipico) == normalform(unser), tipico


def test_unscharfe_namen_und_paarung(cfg):
    t = TeamZuordnung(cfg)
    assert t.aehnlich("Brighton & Hove Albion", "Brighton & Hove")
    assert not t.aehnlich("Manchester City", "Manchester United")
    assert not t.aehnlich("Manchester United", "United")             # nur ein schwaches Wort
    zeilen = ["15:00", "Brighton & Hove", "Ipswich Town", "1", "1,28"]
    assert t.paarung_unscharf("Brighton & Hove Albion", "Ipswich Town", zeilen) == ("Brighton & Hove", "Ipswich Town")
    # falsche Reihenfolge -> nichts
    assert t.paarung_unscharf("Ipswich Town", "Brighton & Hove Albion", zeilen) is None


def test_gelernte_schreibweise_gilt_dann_streng(cfg):
    t = TeamZuordnung(cfg)
    assert not t.gleich("Brighton & Hove Albion", "Brighton & Hove")
    assert t.lerne("Brighton & Hove Albion", "Brighton & Hove")
    assert t.gleich("Brighton & Hove Albion", "Brighton & Hove")
    assert t.kommt_vor("Brighton & Hove Albion", "Tipp: Brighton & Hove\nBrighton & Hove - Ipswich Town")


def test_fremde_auswahl_kein_fehlalarm_bei_espanyol_barcelona(cfg):
    """19.12.: „Espanyol Barcelona“ auf dem Wettschein galt als fremde Auswahl „Barcelona“."""
    t = TeamZuordnung(cfg)
    spiel = {"heim": "Valencia", "auswaerts": "Espanyol"}
    tagesteams = ["Valencia", "Espanyol", "Barcelona", "Real Sociedad"]
    schein = "Einzel\nTipp: Espanyol Barcelona 3,40\nCF Valencia - Espanyol Barcelona\nGebühr 0,00 €"
    assert fremde_auswahl(t, spiel, tagesteams, schein) == []
    echt = schein + "\nTipp: FC Barcelona 1,12\nFC Barcelona - Real Sociedad"
    assert "Barcelona" in fremde_auswahl(t, spiel, tagesteams, echt)


def test_suchbegriff_loest_keine_sperre_aus(cfg):
    """Die Tipico-Suche nach „Liverpool“ enthält „live“ – der Suchbegriff darf die Adressprüfung nicht auslösen."""
    from wettsyndikat.tipico.seite import TipicoSeite

    class Seite:
        url = "https://sports.tipico.de/de/mySearch?searchValue=liverpool"

    s = TipicoSeite.__new__(TipicoSeite)
    s.page, s.sel = Seite(), cfg.sel("tipico")
    s.pruefe_adresse()                                            # keine Ausnahme
    Seite.url = "https://sports.tipico.de/de/livewetten"
    with pytest.raises(Exception):
        s.pruefe_adresse()


def test_hinweis_dialog_ist_konfiguriert(cfg):
    h = cfg.sel("tipico.hinweis_dialoge")
    assert h and h[0]["knopf"] == "re:^bestätigen$"
    from wettsyndikat.browser import finder
    text = "Deine 30-Tage Übersicht*\nEinsätze:\n11,00 €\nGewinn/Verlust:\n-11,00 €\nBestätigen"
    assert all(finder.treffer(text, [m]) for m in h[0]["muster"])
    assert finder.treffer("Wette abgeben", h[0]["nie"])


# -- 4. Unentschieden bremsen / Regel U ------------------------------------------------------------------
def test_daempfung_halbiert_die_abweichung_beim_x(cfg):
    cfg.speichern({"regeln.remis_daempfung": 0.5, "regeln.aussenseiter_daempfung": 0.5, "regeln.aussenseiter_ab": 4.0})
    fair = {"1": 0.45, "X": 0.25, "2": 0.30}
    kons = {"1": 0.43, "X": 0.29, "2": 0.28}
    p = daempfen(kons, fair, {"1": 2.1, "X": 3.6, "2": 3.2}, cfg)
    roh_x = 0.25 + 0.5 * 0.04
    assert p["X"] == pytest.approx(roh_x / (0.43 + roh_x + 0.28), abs=1e-9)
    assert sum(p.values()) == pytest.approx(1.0)


def test_regel_u_edge_zu_gross_und_x_ohne_modell(cfg):
    cfg.speichern({"regeln.max_edge": 0.15, "regeln.remis_modell_pflicht": True})
    fair = {"1": 0.7, "X": 0.17, "2": 0.13}
    assert not regel_u("1", 0.31, fair, None, cfg)["ok"]
    assert not regel_u("X", 0.08, fair, None, cfg)["ok"]                       # kein Modell, kein Elo
    m = {"p": {"1": 0.66, "X": 0.20, "2": 0.14}, "elo": {"p": {"1": 0.65, "X": 0.19, "2": 0.16}}}
    assert regel_u("X", 0.08, fair, m, cfg)["ok"]
    m_gegen = {"p": {"1": 0.72, "X": 0.15, "2": 0.13}, "elo": {"p": {"1": 0.65, "X": 0.19, "2": 0.16}}}
    r = regel_u("X", 0.08, fair, m_gegen, cfg)
    assert not r["ok"] and "Statistikmodell" in r["text"]


def test_x_tipp_wird_ohne_modell_nicht_gruen(cfg):
    """Unentschieden mit Edge über MIN_EDGE: ohne Statistikmodell rot mit Regel U."""
    cfg.speichern({"regeln.remis_daempfung": 1.0, "regeln.max_edge": 0.15, "regeln.remis_modell_pflicht": True})
    grund_x = {"faktor": "Beide Teams spielen defensiv", "ausgang": "X", "prozentpunkte": 3, "quelle": "kicker.de",
               "eingepreist": "nein"}
    letzte = {"Claude": blk((42, 32, 26), [grund_x]), "Gemini": blk((42.5, 31.5, 26), [grund_x])}
    bloecke = {m: {"1": {**b, "runde": 1}, "3": b, "4": {**b, "runde": 4}} for m, b in letzte.items()}
    tip = {"1": 2.0, "X": 3.5, "2": 3.6}
    b = standard(cfg, bloecke=bloecke, tipico=tip)
    assert b["bester_tipp"] == "X"
    assert b["ampel"] == "rot" and b["code"] == "U", b["grund"]
    m = {"p": {"1": 0.40, "X": 0.31, "2": 0.29}, "elo": {"p": {"1": 0.41, "X": 0.30, "2": 0.29}}}
    b = standard(cfg, bloecke=bloecke, tipico=tip, modell=m)
    assert b["regeln"]["X"]["U"]["ok"], b["regeln"]["X"]["U"]["text"]


def test_daempfung_verkleinert_den_x_edge(cfg):
    letzte = {"Claude": blk((40, 34, 26), []), "Gemini": blk((40, 34, 26), [])}
    bloecke = {m: {"1": {**b, "runde": 1}, "3": b, "4": {**b, "runde": 4}} for m, b in letzte.items()}
    tip = {"1": 2.0, "X": 3.5, "2": 3.6}
    ohne = standard(cfg, bloecke=bloecke, tipico=tip)
    cfg.speichern({"regeln.remis_daempfung": 0.5})
    mit = standard(cfg, bloecke=bloecke, tipico=tip)
    assert mit["edge"]["X"] < ohne["edge"]["X"]
    assert mit["konsens"] == ohne["konsens"]                         # roher Konsens bleibt für die Auswertung


# -- 9. Torerwartung aus Marktquoten ---------------------------------------------------------------------
def test_markt_tore_trifft_1x2_und_ueber_unter():
    fair = R.faire_wahrscheinlichkeiten({"1": 1.95, "X": 3.7, "2": 3.6})
    m = M.markt_tore(fair, 0.55)
    v = M.verteilung(m["heim"], m["gast"])
    assert v["ueber_2_5"] == pytest.approx(0.55, abs=0.005)
    assert v["p"]["1"] - v["p"]["2"] == pytest.approx(fair["1"] - fair["2"], abs=0.005)
    assert m["heim"] > m["gast"]


def test_torerwartung_mischt_zehn_prozent_modell():
    fair = R.faire_wahrscheinlichkeiten({"1": 1.95, "X": 3.7, "2": 3.6})
    te = M.torerwartung({"heim": 2.5, "gast": 0.5}, fair, 0.55, 0.1)
    mk = te["markt"]
    assert te["heim"] == pytest.approx(0.9 * mk["heim"] + 0.1 * 2.5, abs=1e-3)
    assert "Marktquoten" in te["basis"]
    assert M.torerwartung({"heim": 1.5, "gast": 1.0}, fair, None)["basis"] == "Statistikmodell"


def test_maerkte_nutzen_die_markt_torerwartung():
    fair = R.faire_wahrscheinlichkeiten({"1": 1.95, "X": 3.7, "2": 3.6})
    modell = {"tore": {"heim": 3.0, "gast": 2.5}, **M.verteilung(3.0, 2.5)}      # Modell: viele Tore
    weitere = {"ueber_unter": {"ueber": 2.0, "unter": 1.85, "anbieter": "Betfair-Börse"}}
    ue = next(x for x in tipps.maerkte(modell, 0.04, weitere, fair, 0.1) if x["schluessel"] == "ueber")
    assert ue["wahrscheinlichkeit"] < modell["ueber_2_5"] - 0.1               # zum Markt gezogen
    assert "Marktquoten" in ue["basis"]


# -- 3./6. Probelauf-Wertung und Ampel-Prüfung -----------------------------------------------------------
def _ergebnis(db, sid, th, ta):
    erg = "1" if th > ta else ("2" if ta > th else "X")
    db.setze_spiel(sid, ergebnis=erg, tore_heim=th, tore_auswaerts=ta)


def test_probelauf_tipps_zaehlen_auch_ohne_wettschein(db):
    spiel_anlegen(db, sid="p1", minuten=-200)
    spiel_anlegen(db, sid="p2", heim="Hertha BSC", gast="Hannover 96", minuten=-200)
    for sid, q in (("p1", (2.5, 3.4, 2.8)), ("p2", (1.8, 3.6, 4.5))):
        db.speichere_quoten(sid, "tipico", dict(zip(("1", "X", "2"), q)), anbieter="Tipico", quelle="tipico.de",
                            anlass="analyse", zeit=zeit.iso(zeit.jetzt() - timedelta(hours=5)))
    for sid, tipp, status in (("p1", "1", "nicht_platziert"), ("p2", "X", "probelauf_ok")):
        db.ausfuehren("INSERT INTO wetten(spiel_id, tipp, einsatz, mindestquote, zeitpunkt, status, probelauf, automatisch,"
                      " erstellt, grund) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (sid, tipp, 1.0, 1.5, "sofort", status, 1, 1, jetzt_utc(), "Bitte bei tipico.de neu einloggen"))
    _ergebnis(db, "p1", 2, 0)
    _ergebnis(db, "p2", 1, 0)
    w = A.probelauf_wertung(db)
    assert w["gesamt"]["anzahl"] == 2 and w["gesamt"]["abgerechnet"] == 2
    assert w["gesamt"]["treffer"] == 1
    assert w["gesamt"]["gewinn_1e"] == pytest.approx(1.5 - 1.0)              # +1,50 (Quote 2,5) und −1
    namen = {g["name"]: g for g in w["wettschein"]}
    assert namen["nicht auf den Wettschein gekommen"]["treffer"] == 1


def test_ampel_pruefung_nach_regel_und_veto():
    eintraege = [
        {"ergebnis": "1", "bester_tipp": "1", "bester_quote": 2.0, "ampel": "rot", "code": "R",
         "grund": "Regel R: nicht über fair: Gemini", "schluss": None},
        {"ergebnis": "2", "bester_tipp": "X", "bester_quote": 3.5, "ampel": "rot", "code": "E", "grund": "Regel E", "schluss": None},
        {"ergebnis": "1", "bester_tipp": "1", "bester_quote": 1.9, "ampel": "gruen", "code": None, "grund": "", "schluss": None},
    ]
    a = A.ampel_pruefung(eintraege)
    assert a["spiele"] == 3
    rot = next(g for g in a["ampel"] if g["name"].startswith("Rot"))
    assert rot["anzahl"] == 2 and rot["treffer"] == 1
    assert [g["name"] for g in a["vetos"]] == ["Veto Gemini"]
    assert {g["code"] for g in a["regeln"]} == {"R", "E"}


# -- 8. Quotenverlauf im Datenpaket -----------------------------------------------------------------------
def test_verlauf_text_zeigt_bewegung(db):
    spiel_anlegen(db, sid="v1")
    t0 = zeit.jetzt() - timedelta(days=3)
    for i, q in enumerate(((2.0, 3.5, 3.8), (1.8, 3.7, 4.6))):
        db.speichere_quoten("v1", "referenz", dict(zip(("1", "X", "2"), q)), anbieter="bet365", quelle="oddsportal",
                            anlass="frueh", zeit=zeit.iso(t0 + timedelta(days=i)))
    z = fruehquoten.verlauf_text(db, "v1")
    assert z and z[0].startswith("[Quotenverlauf")
    assert any("Deutliche Bewegung: Heimsieg" in x for x in z)
    assert all(". " not in x.split("Stände")[0][-3:] for x in z)             # Datumsangaben bleiben lesbar


# -- 10. Nachbetrachtung -------------------------------------------------------------------------------
def test_nachbetrachtung_und_rueckblick(db, cfg):
    from wettsyndikat import ampel
    spiel_anlegen(db, sid="n1", minuten=-300)
    db.speichere_quoten("n1", "referenz", {"1": 2.0, "X": 3.5, "2": 3.8}, anbieter="bet365", quelle="o", anlass="analyse")
    db.speichere_quoten("n1", "tipico", {"1": 2.05, "X": 3.4, "2": 3.7}, anbieter="Tipico", quelle="t", anlass="analyse")
    grund = {"faktor": "Dortmund ohne Stammtorhüter", "ausgang": "1", "prozentpunkte": 3, "quelle": "kicker.de",
             "eingepreist": "nein"}
    for m in ("Claude", "Gemini"):
        for r in ("1", "2", "3", "4"):
            text = block(m, int(r), (52, 26, 22), anpassungen=[grund] if r != "2" else [], tendenz="1")
            db.schreibe_runde("n1", m, r, status="fertig", gueltig=1, antwort=text, prompt="p",
                              datenblock=json.dumps({"p": {"1": 52, "X": 26, "2": 22}, "anpassungen": [grund],
                                                     "runde": int(r), "tendenz": "1", "gegenargument": "",
                                                     "sicherheit": "mittel"}) if r != "2" else None)
    db.setze_spiel("n1", analyse_status="fertig", aufstellungen_offiziell=1)
    ampel.bewerte(db, cfg, "n1")
    _ergebnis(db, "n1", 2, 1)
    n = N.fuer_spiel(db, "n1")
    assert n["ergebnis"] == "1" and n["endstand"] == "2:1"
    assert n["aufgegangen"] and n["aufgegangen"][0]["faktor"].startswith("Dortmund")
    spaeter = {"heim": "Schalke 04", "auswaerts": "VfL Bochum", "anpfiff": zeit.iso(zeit.jetzt() + timedelta(days=7))}
    text = N.rueckblick_text(db, spaeter)
    assert text and text[0].startswith("[Rückblick") and "2:1" in text[1]


# -- 1. Tipico-Anmeldung vor dem Setzen -------------------------------------------------------------------
def test_anmeldung_faellig_je_anstosszeit_einmal(cfg, db):
    from unittest.mock import MagicMock

    from wettsyndikat.zeitplan import Zeitplan
    cfg.speichern({"tipico_login.aktiv": True, "tipico_login.minuten_vor_wette": 10, "autopilot.aktiv": True,
                   "ablauf.aufstellung_pruefen_ab_min": 75})
    app = MagicMock()
    app.cfg, app.db = cfg, db
    app.chrome.verbunden = True
    zp = Zeitplan(app)
    s = spiel_anlegen(db, sid="a1", minuten=120)
    db.setze_spiel("a1", ausgewaehlt=1)
    if s["datum"] != zeit.heute_lokal().isoformat():
        pytest.skip("Testspiel liegt nach Mitternacht")
    assert zp.anmeldung_faellig() is None                         # 120 Min. > 75 + 10
    db.ausfuehren("UPDATE spiele SET anpfiff=? WHERE id='a1'",
                  (zeit.iso(datetime.now(timezone.utc) + timedelta(minutes=80)),))
    anpfiff = zp.anmeldung_faellig()
    assert anpfiff == db.spiel("a1")["anpfiff"]
    db.setze_zustand("tipico_login_geprueft", [anpfiff])
    assert zp.anmeldung_faellig() is None                         # je Anstoßzeit nur einmal


def test_autopilot_startet_ohne_kaltstart():
    """Die mitgelieferten Einstellungen starten die Analyse früh genug für den normalen Ablauf."""
    from wettsyndikat.config import Konfig
    projekt = Konfig()
    assert float(projekt.e("autopilot.analyse_minuten_vor_anpfiff")) >= projekt.f("ablauf.kaltstart_minuten") + 30
    assert projekt.f("ablauf.aufstellung_pruefen_ab_min") >= 60
