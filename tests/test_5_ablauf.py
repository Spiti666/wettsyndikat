"""Ablauf der vier Runden mit simulierten Modellen: Debatte, Advocatus Diaboli,
Nachfrage beim Datenblock (Abnahmetest 2), Ausfälle, Kaltstart."""
import json
from datetime import date, timedelta

import pytest
from conftest import spiel_anlegen
from fakes import Drehbuch, FakeAdapter, FakeFotMob, FakeOdds, FakeTipico

from wettsyndikat import ampel, zeit
from wettsyndikat import analyse as analyse_modul
from wettsyndikat.adapter.lokal import LokalAdapter
from wettsyndikat.analyse import Analyse
from wettsyndikat.config import MODELLE
from wettsyndikat.daten.fotmob import FotMob
from wettsyndikat.daten.kicker import Kicker
from wettsyndikat.daten.paket import baue_paket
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
    spiel_anlegen(db, minuten=180, advocatus="Gemini")
    await an.analysiere("1001")
    assert db.spiel("1001")["analyse_status"] == "warte_aufstellung"
    assert ampel.bewerte(db, u["cfg"], "1001")["ampel"] == "gelb"
    runden = db.runden_von("1001")
    assert sorted({r["runde"] for r in runden}) == ["1", "2", "3"]
    assert len(runden) == 6 and {r["modell"] for r in runden} == set(MODELLE)
    assert all(r["status"] == "fertig" for r in runden)

    # Runde 2 enthält die Erstanalyse des anderen Modells.
    r2_claude = db.runde("1001", "Claude", "2")["prompt"]
    assert "Analyse (Runde 1) von Gemini" in r2_claude
    assert "Analyse (Runde 1) von Claude" not in r2_claude
    assert "Advocatus Diaboli" in db.runde("1001", "Gemini", "2")["prompt"]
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


def test_fotmob_unterscheidet_letzte_startelf_und_offizielle_aufstellung(cfg):
    fotmob = FotMob(cfg)
    startelf = {"starters": [{"name": f"Spieler {i}"} for i in range(11)]}
    lineup = {"lineupType": "lastStarting11", "homeTeam": startelf, "awayTeam": startelf}
    pp = {"content": {"lineup": lineup}}
    assert fotmob.aufstellung(pp)["vorhanden"]
    assert not fotmob.aufstellung(pp)["offiziell"]
    lineup["lineupType"] = "standard"
    assert fotmob.aufstellung(pp)["offiziell"]
    lineup["awayTeam"] = {"starters": startelf["starters"][:10]}
    assert not fotmob.aufstellung(pp)["offiziell"]


def test_kicker_spiel_fordert_paarung_und_anpfiff(cfg):
    ticker = Kicker(cfg, None, None)
    spiel = {"heim": "Bochum", "auswaerts": "FC Heidenheim", "anpfiff": "2026-12-13T12:30:00+00:00"}
    event = {"homeTeam": {"name": "VfL Bochum"}, "awayTeam": {"name": "1. FC Heidenheim"},
             "startDate": "2026-12-13T13:30:00&#x2B;01:00", "url": "/bochum-gegen-heidenheim-5227241/ticker"}
    url = "https://www.kicker.de/bochum-gegen-heidenheim-5227241/aufstellung"
    assert ticker._spiel_url([event], spiel) == url
    assert ticker._spiel_url([{**event, "url": "/bochum-gegen-heidenheim-5227241/spielbericht"}], spiel) == url
    assert ticker._spiel_url([{**event, "startDate": "2026-12-12T13:30:00+01:00"}], spiel) is None
    assert ticker._spiel_url([{**event, "awayTeam": {"name": "Eintracht Braunschweig"}}], spiel) is None
    assert ticker._spiel_url([event, {**event, "url": "/bochum-gegen-heidenheim-5227242/ticker"}], spiel) is None
    koeln = {**event, "homeTeam": {"name": "1. FC K&#xF6;ln"}}
    assert ticker._spiel_url([koeln], {**spiel, "heim": "1. FC Köln"}) == url


@pytest.mark.parametrize("fotmob_typ", ["predicted", "lastStarting11"])
async def test_prognose_zuerst_von_kicker(umgebung, monkeypatch, fotmob_typ):
    """Kicker ist erste Quelle für die voraussichtliche Startelf (Wunsch des Nutzers, 19.12.2026)."""
    u = umgebung
    spiel = spiel_anlegen(u["db"])
    alt = u["an"].fotmob.aufstellung
    monkeypatch.setattr(u["an"].fotmob, "aufstellung", lambda pp: {**alt(pp), "typ": fotmob_typ})

    async def aufstellung(spiel, spieltag, *, offiziell):
        assert not offiziell
        return {"quelle": "kicker.de", "vorhanden": True, "offiziell": False,
                "heim": {"startelf": ["Kicker Heim"]}, "auswaerts": {"startelf": ["Kicker Gast"]}}

    monkeypatch.setattr(u["an"].kicker, "aufstellung", aufstellung)
    text, paket = await u["an"].datenpaket(spiel)
    assert "Quelle: kicker.de" in text and "Kicker Heim" in text and "Karius" not in text
    assert paket["aufstellung"]["quelle"] == "kicker.de"
    assert not u["db"].spiel("1001")["aufstellungen_offiziell"]


@pytest.mark.parametrize("fotmob_typ", ["predicted", "lastStarting11"])
async def test_ohne_kicker_springt_fotmob_ein(umgebung, monkeypatch, fotmob_typ):
    u = umgebung
    spiel = spiel_anlegen(u["db"])
    alt = u["an"].fotmob.aufstellung
    monkeypatch.setattr(u["an"].fotmob, "aufstellung", lambda pp: {**alt(pp), "typ": fotmob_typ})

    async def aufstellung(spiel, spieltag, *, offiziell):
        return None

    monkeypatch.setattr(u["an"].kicker, "aufstellung", aufstellung)
    text, paket = await u["an"].datenpaket(spiel)
    art = "voraussichtlich" if fotmob_typ == "predicted" else "letzte Startelf (noch keine Prognose)"
    assert f"[Aufstellungen – {art}] (Quelle: fotmob.com" in text and "Karius" in text
    assert paket["aufstellung"]["quelle"] == "fotmob.com"


async def test_spielerbewertungen_kommen_von_fotmob(umgebung, monkeypatch):
    u = umgebung
    spiel = spiel_anlegen(u["db"])
    alt = u["an"].fotmob.aufstellung

    def mit_noten(pp):
        a = alt(pp)
        a["heim"] = {**a["heim"], "fehlend": [{"name": "Musiala", "art": "Verletzung", "note": 7.6}],
                     "bewertung": {"schnitt": 7.05, "mit_note": 11, "beste": [{"name": "Kane", "note": 8.1}],
                                   "schwaechste": [{"name": "Boey", "note": 6.4}], "marktwert": 712000000, "alter": 27.3}}
        return a
    monkeypatch.setattr(u["an"].fotmob, "aufstellung", mit_noten)

    async def aufstellung(spiel, spieltag, *, offiziell):
        return {"quelle": "kicker.de", "vorhanden": True, "offiziell": False,
                "heim": {"startelf": ["Kicker Heim"]}, "auswaerts": {"startelf": ["Kicker Gast"]}}
    monkeypatch.setattr(u["an"].kicker, "aufstellung", aufstellung)
    text, _ = await u["an"].datenpaket(spiel)
    assert "[Spielerbewertungen – FotMob-Saisonnoten" in text
    assert "Kane 8,1" in text and "Marktwert der Elf 712 Mio. €" in text
    assert "Musiala (Verletzung, Saisonnote 7,6)" in text
    assert "Kicker Heim" in text                                   # Elf weiter von Kicker


async def test_runde_4_nutzt_offizielle_kicker_elf_bei_fotmob_prognose(umgebung, monkeypatch):
    u = umgebung
    spiel_anlegen(u["db"])
    await u["an"].analysiere("1001")

    async def aufstellung(spiel, spieltag, *, offiziell):
        assert offiziell
        return {"quelle": "kicker.de", "vorhanden": True, "offiziell": True, "stand": zeit.iso(zeit.jetzt()),
                "heim": {"startelf": [f"Heim {i}" for i in range(11)]},
                "auswaerts": {"startelf": [f"Gast {i}" for i in range(11)]}}

    monkeypatch.setattr(u["an"].kicker, "aufstellung", aufstellung)
    await u["an"].runde_4("1001")
    assert u["db"].spiel("1001")["analyse_status"] == "fertig"
    assert u["db"].spiel("1001")["aufstellungen_offiziell"]
    assert "Aufstellungen (offiziell, Quelle: kicker.de)" in u["db"].runde("1001", "Claude", "4")["prompt"]


async def test_runde_4_verlangt_aktuell_bestaetigte_aufstellungen(umgebung):
    u = umgebung
    db, an = u["db"], u["an"]
    spiel_anlegen(db, status="warte_aufstellung")
    db.setze_spiel("1001", aufstellungen_offiziell=1)

    await an.runde_4("1001")

    spiel = db.spiel("1001")
    assert spiel["analyse_status"] == "warte_aufstellung"
    assert not spiel["aufstellungen_offiziell"]
    assert db.runden_von("1001") == []


async def test_modellwechsel_archiviert_debatte_und_setzt_runde_zwei_fort(umgebung):
    u = umgebung
    db, an, cfg = u["db"], u["an"], u["cfg"]
    sid = "1001"
    spiel_anlegen(db, sid=sid)
    await an.analysiere(sid)
    erste = {m: db.runde(sid, m, "1") for m in MODELLE}
    cfg.speichern({f"adapter.{m}": "lokal" for m in MODELLE})
    db.setze_spiel(sid, advocatus="GPT", anpfiff=zeit.iso(zeit.jetzt() + timedelta(minutes=60)))
    db.schreibe_runde(sid, "GPT", "1", status="fertig", antwort="ERSTANALYSE VON GPT")
    db.schreibe_runde(sid, "Claude", "2", prompt="ALTE DEBATTE MIT GPT")
    db.schreibe_runde(sid, "Claude", "3", status="fehlgeschlagen")
    archivspiel = spiel_anlegen(db, sid="1002", minuten=-30, status="fertig")
    db.schreibe_runde(archivspiel["id"], "GPT", "3", status="fertig", antwort="ARCHIV")
    db.speichere_bewertung(archivspiel["id"], {"ampel": "rot", "code": "E", "grund": "Damals"})

    assert an.vorbereiten_modellwechsel() == [sid]
    assert an.vorbereiten_modellwechsel() == []
    assert db.runden_von(sid) == list(erste.values())
    assert db.wert("SELECT COUNT(*) FROM runden WHERE spiel_id=? AND runde LIKE 'archiv:%'", (sid,)) == 5
    assert db.letzte_bewertung(sid)["ampel"] == "gelb"
    assert ampel.bewerte(db, cfg, "1002") == {"ampel": "rot", "code": "E", "grund": "Damals", "archiviert": True}

    assert an.starte([sid]) == [sid]
    await an.aufgaben[sid]
    assert db.spiel(sid)["kaltstart"] == 0
    assert db.spiel(sid)["analyse_status"] == "warte_aufstellung"
    assert {m: db.runde(sid, m, "1") for m in MODELLE} == erste
    assert "Kritik (Runde 2) von Gemini" in db.runde(sid, "Claude", "3")["prompt"]
    adapter = LokalAdapter("Claude", cfg, db, u["notaus"])
    await adapter.oeffnen(sid)
    assert "ALTE DEBATTE MIT GPT" not in adapter._verlauf()
    assert "ERSTANALYSE VON GPT" not in adapter._verlauf()


def test_datenpaket_enthaelt_fotmob_kontext_ohne_zukuenftige_duelle():
    spiel = {"heim": "Heim", "auswaerts": "Gast", "heim_id": "10", "auswaerts_id": "20",
             "liga": "1. Bundesliga", "anpfiff": "2026-12-11T19:30:00+00:00"}
    duel = {"home": {"name": "Heim"}, "away": {"name": "Gast"},
            "status": {"finished": True, "scoreStr": "2 - 1"}}
    spielseite = {"content": {
        "h2h": {"matches": [{**duel, "time": {"utcTime": "2026-10-12T19:30:00Z"}},
                            {**duel, "time": {"utcTime": "2027-01-12T19:30:00Z"}}]},
        "matchFacts": {"insights": [{"teamId": 10, "text": "Scored in the last five matches"}]},
        "weather": {"temperature": 4, "description": "Showers"},
    }}
    text, daten = baue_paket(spiel=spiel, referenz=None, tipico=None, tabelle=None, tabelle_zeit=None,
                            spielseite=spielseite, spielseite_zeit="2026-12-10T18:00:00Z", aufstellung=None)
    assert "12.10.2026: Heim 2 - 1 Gast" in text and "12.01.2027" not in text
    assert "Heim: Scored in the last five matches" in text
    assert "4 °C, Showers" in daten["fotmob_kontext"]["Wetterprognose am Spielort"]


async def test_ungueltiger_datenblock_wird_einmal_nachgefragt(umgebung):
    u = umgebung
    u["buch"].ungueltig_einmal.add("Gemini")
    spiel_anlegen(u["db"])
    await u["an"].analysiere("1001")
    r = u["db"].runde("1001", "Gemini", "1")
    assert r["nachgefragt"] == 1 and r["status"] == "fertig"
    assert any("Gib nur den Datenblock erneut aus" in p for p in u["buch"].prompts["Gemini"])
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
    assert [u["db"].spiel(str(i))["advocatus"] for i in range(4)] == ["Claude", "Gemini", "Claude", "Gemini"]
