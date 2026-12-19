"""Tipico-Ausführung ausgeschaltet (19.12.2026): erst einige Wochen nur Tipps auswerten.

Die App liest bei Tipico nur Quoten, meldet sich nie an, füllt keinen Wettschein aus und zeigt keine
Anmelde-Hinweise. Der Autopilot analysiert weiter und schreibt seinen Tipp als Papier-Tipp mit."""
import pytest
from conftest import spiel_anlegen
from fakes import TIPICO
from test_12_autopilot import fertig_bewertet

from wettsyndikat import auswertung as A
from wettsyndikat import zeit
from wettsyndikat.app import App


@pytest.fixture
def papier(cfg, db, monkeypatch):
    cfg.speichern({"autopilot.aktiv": True, "autopilot.modus": "alle", "tipico_ausfuehrung": False,
                   "tipico_login.aktiv": True})
    a = App(cfg, db)
    a.gestartet = []
    monkeypatch.setattr(a, "wette_starten", lambda wid: a.gestartet.append(wid) or True)
    db.setze_zustand("autopilot_spieltag", zeit.heute_lokal().isoformat())
    return a


async def test_autopilot_schreibt_nur_papier_tipp(papier, db):
    spiel_anlegen(db, sid="1", minuten=30)
    fertig_bewertet(db, "1")
    await papier.autopilot.takt()
    w = db.eine("SELECT * FROM wetten WHERE spiel_id='1'")
    assert w["status"] == "papier" and w["probelauf"] == 1 and w["automatisch"] == 1
    assert w["quote_gelesen"] == TIPICO[w["tipp"]]
    assert papier.gestartet == []                                   # nichts an Tipico gegeben
    await papier.autopilot.takt()
    assert db.wert("SELECT COUNT(*) FROM wetten WHERE spiel_id='1'") == 1


async def test_papier_tipp_ist_der_prognose_tipp(papier, db):
    """Nicht der Außenseiter mit dem größten Edge, sondern der wahrscheinlichste Ausgang (Wunsch des Nutzers)."""
    spiel_anlegen(db, sid="1", minuten=30)
    # Analysten sehen Heimsieg klar vorn, Tipico zahlt den Außenseiter so hoch, dass dort der Edge am größten ist
    fertig_bewertet(db, "1", tipico={"1": 1.6, "X": 4.0, "2": 9.0})
    from wettsyndikat import ampel
    bew = ampel.bewerte(db, papier.cfg, "1")
    assert bew["prognose"]["tipp"] == "1" and bew["bester_tipp"] != "1"
    await papier.autopilot.takt()
    w = db.eine("SELECT * FROM wetten WHERE spiel_id='1'")
    assert w["tipp"] == "1" and w["quote_gelesen"] == 1.6


async def test_papier_tipp_zaehlt_in_der_auswertung(papier, db):
    spiel_anlegen(db, sid="1", minuten=30)
    fertig_bewertet(db, "1")
    await papier.autopilot.takt()
    db.setze_spiel("1", ergebnis="1", tore_heim=2, tore_auswaerts=0)
    w = A.probelauf_wertung(db)
    assert w["gesamt"]["abgerechnet"] == 1
    assert [g["name"] for g in w["wettschein"]] == ["nur Papier (Ausführung aus)"]


async def test_ausfuehrung_oeffnet_tipico_nicht(papier, db):
    spiel_anlegen(db, sid="1", minuten=120)
    wid = db.ausfuehren("INSERT INTO wetten(spiel_id, tipp, einsatz, mindestquote, zeitpunkt, status, probelauf,"
                        " automatisch, erstellt) VALUES('1','1',1.0,1.5,'sofort','bestaetigt',1,0,'2026-12-19T10:00:00+00:00')")

    async def nie(*a, **k):
        raise AssertionError("Tipico darf nicht geöffnet werden")
    papier.chrome.neue_seite = nie
    erg = await papier.tipico.setze(wid)
    assert erg["status"] == "nicht_platziert" and "ausgeschaltet" in erg["grund"]
    assert not papier.tipico.wiederaufnahme_erlaubt()


def test_keine_anmelde_hinweise_und_keine_pruefung(papier, db):
    papier.login_status["Tipico"] = {"ok": False, "grund": "Bitte die Anmeldung im Wettsyndikat-Chrome abschließen."}
    papier.tipico.wartet_auf_nutzer = "Bitte bei tipico.de neu einloggen"
    st = papier.status()
    assert st["login"]["Tipico"]["ok"] is None and "Tipico" not in st["login_hinweise"]
    assert not any("Tipico" in w for w in papier.tagesbericht()["warnungen"])
    papier.chrome.__dict__["verbunden"] = True
    assert papier.zeitplan.anmeldung_faellig() is None


def test_ausfuehrung_zeigt_keine_alten_anmeldehinweise(papier, db):
    spiel_anlegen(db, sid="1", minuten=120)
    db.ausfuehren("INSERT INTO wetten(spiel_id, tipp, einsatz, mindestquote, zeitpunkt, status, grund, probelauf,"
                  " automatisch, erstellt) VALUES('1','1',1.0,1.5,'sofort','nicht_platziert',"
                  "'Bitte bei tipico.de neu einloggen',1,1,'2026-12-18T10:00:00+00:00')")
    db.protokoll("tipico", "Tipico-Sitzung: Bitte die Anmeldung im Wettsyndikat-Chrome abschließen.", stufe="warnung",
                 spiel_id="1")
    db.protokoll("tipico", "3-Weg-Quoten (Tipp): 1 = 2.00", spiel_id="1")
    a = papier.ausfuehrung()
    assert a["ausfuehrung_aus"]
    w, = a["wetten"]
    assert w["grund"] == "nicht an Tipico gegeben" and w["neutral"]
    texte = [p["nachricht"] for p in a["protokoll"]]
    assert texte == ["3-Weg-Quoten (Tipp): 1 = 2.00"]
    d = papier.spiel_detail("1")
    assert all("einloggen" not in (x["grund"] or "") for x in d["wetten"])
    assert all("Anmeldung" not in p["nachricht"] for p in d["protokoll"])
    assert "einloggen" in db.eine("SELECT grund FROM wetten")["grund"]     # Datenbank bleibt unverändert
