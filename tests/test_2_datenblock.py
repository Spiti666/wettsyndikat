"""Abnahmetest 2 – Datenblock: gültige und absichtlich fehlerhafte Antworten
einlesen; Fehler werden erkannt (die Nachfrage testet test_5_ablauf.py)."""
import json

from conftest import block

from wettsyndikat import datenblock as D

FAIR = {"1": 45.4, "X": 28.1, "2": 26.5}


def pruefe(text, modell="Claude", runden=(1,), fair=FAIR):
    return D.pruefe(text, modell=modell, erlaubte_runden=runden, fair_prozent=fair)


def test_gueltiger_block():
    anp = [{"faktor": "Stammtorhüter fällt aus", "ausgang": "2", "prozentpunkte": 3, "quelle": "kicker.de, 06.12.",
            "eingepreist": "teilweise"}]
    pr = pruefe(block("Claude", 1, (44.0, 27.0, 29.0), anpassungen=anp))
    assert pr.gueltig, pr.fehler
    assert pr.daten["p"] == {"1": 44.0, "X": 27.0, "2": 29.0}
    assert pr.daten["anpassungen"][0]["ausgang"] == "2"


def test_block_im_codeblock_und_mit_text_davor():
    daten = json.loads(block("Gemini", 3, (45, 28, 27)).split("DATENBLOCK START")[1].split("DATENBLOCK ENDE")[0])
    text = "Analyse …\nDATENBLOCK START\n```json\n" + json.dumps(daten) + "\n```\nDATENBLOCK ENDE\n"
    assert pruefe(text, "Gemini", (3,)).gueltig


def test_letzter_block_zaehlt():
    text = block("Gemini", 1, (10, 10, 80)) + "\n\nKorrektur:\n" + block("Gemini", 1, (46, 28, 26))
    pr = pruefe(text, "Gemini")
    assert pr.gueltig
    assert pr.daten["p"]["1"] == 46


def test_zeichen_vor_marker_verschieben_die_json_grenzen_nicht():
    anpassungen = [{"faktor": "Ausfall", "ausgang": "2", "prozentpunkte": 2,
                   "quelle": "FotMob", "eingepreist": "unklar"}]
    text = "Die größte Unsicherheit: Wie groß ist der Einfluss des Ausfalls?\n\n" + block(
        "Gemini", 1, (46, 28, 26), anpassungen=anpassungen
    ).replace("DATENBLOCK START", "Datenblock Start")
    pr = pruefe(text, "Gemini")
    assert pr.gueltig, pr.fehler
    assert pr.daten["anpassungen"][0]["faktor"] == "Ausfall"


def test_summe_nicht_100():
    pr = pruefe(block("Claude", 1, (45.0, 28.0, 28.0)))  # 101
    assert not pr.gueltig
    assert any("Summe" in f for f in pr.fehler)


def test_summe_mit_toleranz_0_5():
    assert pruefe(block("Claude", 1, (45.2, 28.1, 26.5))).gueltig  # 99,8


def test_anpassung_ueber_4_prozentpunkte():
    anp = [{"faktor": "x", "ausgang": "1", "prozentpunkte": 5, "quelle": "q", "eingepreist": "nein"}]
    pr = pruefe(block("Claude", 1, (45.4, 28.1, 26.5), anpassungen=anp))
    assert not pr.gueltig
    assert any("überschreiten 4" in f for f in pr.fehler)


def test_mehr_als_8_prozentpunkte_vom_markt():
    pr = pruefe(block("Claude", 1, (55.0, 22.0, 23.0)))  # 1: +9,6
    assert not pr.gueltig
    assert any("fairen Markt" in f for f in pr.fehler)


def test_marker_fehlen():
    pr = pruefe("Nur Text ohne Block. {\"modell\": \"Claude\"}")
    assert not pr.gueltig and "START" in pr.fehler[0]
    pr = pruefe("DATENBLOCK START\n{}")
    assert not pr.gueltig and "ENDE" in pr.fehler[0]


def test_json_kaputt():
    pr = pruefe("DATENBLOCK START\n{\"modell\": \"Claude\", \"runde\": 1,,}\nDATENBLOCK ENDE")
    assert not pr.gueltig
    assert "JSON" in pr.fehler[0] or "fehlt" in pr.fehlertext


def test_falsches_modell_und_falsche_runde():
    pr = pruefe(block("Gemini", 3, (45.4, 28.1, 26.5)), modell="Claude", runden=(1,))
    assert not pr.gueltig
    assert any("passt nicht zu Claude" in f for f in pr.fehler)
    assert not pruefe(block("GPT", 1, (45.4, 28.1, 26.5)), modell="GPT", runden=(1,)).gueltig
    assert any("runde 3" in f for f in pr.fehler)


def test_ungueltige_aufzaehlungen():
    pr = pruefe(block("Claude", 1, (45.4, 28.1, 26.5), sicherheit="sehr hoch", tendenz="Heim",
                      anpassungen=[{"faktor": "x", "ausgang": "H2", "prozentpunkte": 1, "quelle": "q", "eingepreist": "vielleicht"}]))
    assert not pr.gueltig
    t = pr.fehlertext
    assert "sicherheit" in t and "tendenz" in t and "ausgang" in t and "eingepreist" in t


def test_zahlen_als_text_mit_komma_werden_gelesen():
    text = block("Claude", 1, (0, 0, 0)).replace('"p_heim": 0', '"p_heim": "45,4"').replace(
        '"p_unentschieden": 0', '"p_unentschieden": "28,1 %"').replace('"p_auswaerts": 0', '"p_auswaerts": 26.5')
    assert pruefe(text).gueltig
