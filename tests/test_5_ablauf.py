"""Ablauf der vier Runden mit simulierten Modellen: Debatte, Advocatus Diaboli,
Nachfrage beim Datenblock (Abnahmetest 2), Ausfälle, Kaltstart."""
import json
from datetime import date

import pytest
from conftest import spiel_anlegen
from fakes import Drehbuch, FakeAdapter, FakeFotMob, FakeOdds, FakeTipico

from wettsyndikat import ampel
from wettsyndikat import analyse as analyse_modul
from wettsyndikat.analyse import Analyse
from wettsyndikat.notaus import NotAus
from wettsyndikat.teams import TeamZuordnung


@pytest.fixture
def umgebung(cfg, db, monkeypatch):
    buch = Drehbuch()
    monkeypatch.setattr(analyse_modul, "erzeuge_adapter", lambda m, *a, **k: FakeAdapter(m, buch))
    fm, odds, tip = FakeFotMob(), FakeOdds(), FakeTipico()
    notaus = NotAus()
    an = Analyse(cfg, db, None, notaus, fm, odds, tip, TeamZuordnung(cfg))
    return {"buch": buch, "fm": fm, "odds": odds, "tip": tip, "an": an, "notaus": notaus, "cfg": cfg, "db": db}


async def test_normaler_ablauf_vier_runden(umgebung):
    u = umgebung
    db, an, buch = u["db"], u["an"], u["buch"]
    spiel_anlegen(db, minuten=180, advocatus="GPT")
    await an.analysiere("1001")
    assert db.spiel("1001")["analyse_status"] == "warte_aufstellung"
    assert ampel.bewerte(db, u["cfg"], "1001")["ampel"] == "gelb"
    runden = db.runden_von("1001")
    assert sorted({r["runde"] for r in runden}) == ["1", "2", "3"]
    assert all(r["status"] == "fertig" for r in runden)

    # Runde 2: jedes Modell bekommt die Antworten der ANDEREN beiden, nicht die eigene
    r2_claude = db.runde("1001", "Claude", "2")["prompt"]
    assert "Analyse (Runde 1) von GPT" in r2_claude and "Analyse (Runde 1) von Gemini" in r2_claude
    assert "Analyse (Runde 1) von Claude" not in r2_claude
    # Advocatus Diaboli nur für GPT in diesem Spiel
    assert "Advocatus Diaboli" in db.runde("1001", "GPT", "2")["prompt"]
    assert "Advocatus Diaboli" not in r2_claude
    # Runde 3 enthält die Kritiken der anderen
    assert "Kritik (Runde 2) von Gemini" in db.runde("1001", "Claude", "3")["prompt"]
    # Ein Chat pro Spiel und Modell: Runde 1 neu, danach immer derselbe Chat
    assert buch.geoeffnet["Claude"][0] is None
    assert all(u == "https://chat.test/Claude/1001" for u in buch.geoeffnet["Claude"][1:])
    assert db.chat("1001", "Claude")["modellname_ui"] == "Claude-Testmodell"

    # Offizielle Aufstellungen -> Runde 4
    u["fm"].offiziell = True
    db.setze_spiel("1001", aufstellungen_offiziell=1)
    await an.runde_4("1001")
    assert db.spiel("1001")["analyse_status"] == "fertig"
    r4 = db.runde("1001", "Gemini", "4")
    assert r4["status"] == "fertig" and "offiziellen Aufstellungen" in r4["prompt"]
    bew = ampel.bewerte(db, u["cfg"], "1001")
    assert bew["ampel"] == "gruen", bew["grund"]
    assert bew["empfehlung"] == "1"
    assert bew["basis_runde"] == "4"
    # Datenpaket: Quelle und Uhrzeit je Angabe
    paket = db.eine("SELECT text FROM datenpakete WHERE spiel_id='1001' AND art='paket'")["text"]
    assert "Quelle: oddsportal.com, Stand" in paket and "Quelle: tipico.de, Stand" in paket
    assert "Faire Marktwahrscheinlichkeit" in paket and "45,4 %" in paket


async def test_ungueltiger_datenblock_wird_einmal_nachgefragt(umgebung):
    u = umgebung
    u["buch"].ungueltig_einmal.add("GPT")
    spiel_anlegen(u["db"])
    await u["an"].analysiere("1001")
    r = u["db"].runde("1001", "GPT", "1")
    assert r["nachgefragt"] == 1 and r["status"] == "fertig"
    assert any("Gib nur den Datenblock erneut aus" in p for p in u["buch"].prompts["GPT"])
    assert json.loads(r["datenblock"])["p"]["1"] == 49.0


async def test_doppelt_ungueltig_ergibt_rot_modell_fehlt(umgebung):
    u = umgebung
    u["buch"].immer_ungueltig.add("Gemini")
    spiel_anlegen(u["db"])
    await u["an"].analysiere("1001")
    r = u["db"].runde("1001", "Gemini", "1")
    assert r["status"] == "fehlgeschlagen" and "Datenblock ungültig" in r["fehler"]
    bew = ampel.bewerte(u["db"], u["cfg"], "1001")
    assert bew["ampel"] == "rot" and bew["code"] == "A" and "Modell fehlt" in bew["grund"]
    # Runde 2 wurde gar nicht erst gestartet
    assert u["db"].runde("1001", "Claude", "2") is None


async def test_zeitlimit_und_nutzungslimit(umgebung):
    u = umgebung
    u["buch"].fehler["Claude"] = "limit"
    spiel_anlegen(u["db"])
    await u["an"].analysiere("1001")
    assert "Claude" in u["an"].limit_modelle
    assert ampel.bewerte(u["db"], u["cfg"], "1001")["code"] == "A"
    # Folgespiel: Claude wird gar nicht mehr angefragt
    u["buch"].fehler.clear()
    spiel_anlegen(u["db"], sid="1002", heim="Hertha BSC", gast="Hannover 96")
    n = len(u["buch"].prompts["Claude"])
    await u["an"].analysiere("1002")
    assert len(u["buch"].prompts["Claude"]) == n
    assert u["db"].runde("1002", "Claude", "1")["status"] == "fehlgeschlagen"


async def test_kaltstart_legt_runden_zusammen(umgebung):
    u = umgebung
    u["fm"].offiziell = True
    spiel_anlegen(u["db"], minuten=60)
    await u["an"].analysiere("1001")
    s = u["db"].spiel("1001")
    assert s["kaltstart"] == 1 and s["analyse_status"] == "fertig" and s["r1_mit_aufstellung"] == 1
    assert sorted({r["runde"] for r in u["db"].runden_von("1001")}) == ["1+4", "2+3"]
    assert "Kaltstart" in u["db"].runde("1001", "Claude", "1+4")["prompt"]
    bew = ampel.bewerte(u["db"], u["cfg"], "1001")
    assert bew["min_edge"] == 0.06
    assert bew["ampel"] == "gruen", bew["grund"]   # Edge 6,4 % >= 6 %


async def test_kaltstart_zu_spaet(umgebung):
    spiel_anlegen(umgebung["db"], minuten=4)
    await umgebung["an"].analysiere("1001")
    bew = ampel.bewerte(umgebung["db"], umgebung["cfg"], "1001")
    assert bew["ampel"] == "rot" and bew["grund"] == "Analyse unvollständig"


async def test_ohne_referenzquote_wartet_die_analyse(umgebung):
    u = umgebung

    async def keine(*a, **k):
        return None
    u["odds"].referenzquote = keine
    spiel_anlegen(u["db"])
    await u["an"].analysiere("1001")
    assert u["db"].spiel("1001")["analyse_status"] == "warte_quote"
    assert not u["db"].runden_von("1001")
    assert ampel.bewerte(u["db"], u["cfg"], "1001")["ampel"] == "gelb"


async def test_spieltag_laden_rotiert_advocatus(umgebung):
    u = umgebung
    from wettsyndikat import zeit
    from datetime import datetime, timedelta, timezone
    basis = datetime.now(timezone.utc).replace(second=0, microsecond=0) + timedelta(hours=5)
    u["fm"].spiele = [{"id": str(i), "liga": "1. Bundesliga", "heim": f"H{i}", "auswaerts": f"G{i}",
                       "anpfiff": zeit.iso(basis + timedelta(minutes=i)), "url": "u", "gestartet": False}
                      for i in range(4)]
    await u["an"].spieltag_laden(date.today())
    assert [u["db"].spiel(str(i))["advocatus"] for i in range(4)] == ["Claude", "GPT", "Gemini", "Claude"]
