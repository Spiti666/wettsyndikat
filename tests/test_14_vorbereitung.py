"""Automatischer Tagesablauf im Speicher, ohne Tipico-Auftrag und ohne echtes Modell."""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, Mock

import pytest
from conftest import spiel_anlegen
from fakes import Drehbuch, FakeAdapter, FakeFotMob, FakeOdds, FakeTipico

from wettsyndikat import analyse, betrieb, zeit
from wettsyndikat import db as datenbank
from wettsyndikat.app import App, AppFehler
from wettsyndikat.daten.fotmob import FotMob
from wettsyndikat.tipico.seite import Abbruch, TipicoSeite


@pytest.fixture
def vorbereitet(cfg, db, monkeypatch):
    zeit.setze_uhr(lambda: datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc))
    # Spielseiten und manuelle Quoten verwenden den Datenbank-Zeitstempel.
    # Er muss zum simulierten Anpfiff und zu den Fake-Quoten passen.
    monkeypatch.setattr(analyse, "jetzt_utc", lambda: zeit.iso(zeit.jetzt()))
    monkeypatch.setattr(datenbank, "jetzt_utc", lambda: zeit.iso(zeit.jetzt()))
    a = App(cfg.kopie_mit({"vorbereitung.aktiv": True}), db)
    a.erststart_bestaetigen()
    a.analyse.fotmob = FakeFotMob()
    a.analyse.oddsportal = FakeOdds()
    a.analyse.tipico = FakeTipico()
    a.analyse.kicker.aufstellung = AsyncMock(return_value=None)
    a.chrome.browser = Mock(is_connected=lambda: True)
    a.wette_starten = Mock(side_effect=AssertionError("kein Auftrag"))
    a.bestaetigen = Mock(side_effect=AssertionError("keine Freigabe"))
    buch = Drehbuch()
    monkeypatch.setattr(analyse, "erzeuge_adapter", lambda m, *args: FakeAdapter(m, buch))
    return a


def anlegen(a, sid="1001", minuten=150, status="neu"):
    spiel_anlegen(a.db, sid=sid, status=status)
    a.db.setze_spiel(sid, anpfiff=zeit.iso(zeit.jetzt() + timedelta(minutes=minuten)),
                     datum=zeit.heute_lokal().isoformat())
    return a.db.spiel(sid)


async def test_auto_bis_zum_lokalen_entwurf_ohne_freigabe(vorbereitet, db):
    a = vorbereitet
    # Auch ein global ausgeschalteter Probelauf darf keine Bestätigung auslösen.
    a.cfg.speichern({"probelauf": False})
    a.analyse.fotmob.spiele = [dict(anlegen(a), url="https://example.test", gestartet=False)]
    await a.vorbereitung.spieltag_laden()
    await a.zeitplan.takt()
    await a.analyse.aufgaben["1001"]
    assert len(db.runden_von("1001")) == 6 and db.spiel("1001")["analyse_status"] == "warte_aufstellung"
    await a.zeitplan.takt()
    assert not a.zeitplan.letzte_pruefung
    zeit.setze_uhr(lambda: datetime(2026, 12, 12, 11, 45, tzinfo=timezone.utc))
    await a.zeitplan.takt()
    assert a.zeitplan.letzte_pruefung["1001"] and not db.runde("1001", "Claude", "4")
    assert not a.wettzettel()["eintraege"]
    a.analyse.fotmob.offiziell = True
    a.zeitplan._aufstellung_geprueft.clear()
    await a.zeitplan.takt()
    await a.analyse.aufgaben["1001"]
    assert db.spiel("1001")["analyse_status"] == "fertig"
    assert len(db.runden_von("1001")) == 8
    a.vorbereitung._login_ab = 123456
    await a.zeitplan.takt()
    assert a.vorbereitung._login_ab == 0
    await a.zeitplan.takt()
    w, = a.wettzettel()["eintraege"]
    assert w["vorbereitet"] and w["status"] == "entwurf" and w["probelauf"] and not w["automatisch"]
    assert not w["uebersteuert"] and w["ampel"] == "gruen"
    a.wettzettel_entfernen(w["id"])
    await a.zeitplan.takt()
    assert not a.wettzettel()["eintraege"]
    a.bestaetigen.assert_not_called()
    a.wette_starten.assert_not_called()


async def test_fehler_bei_startelf_blockiert_keine_andere_partie(vorbereitet):
    a = vorbereitet
    for sid in ("1001", "1002"):
        anlegen(a, sid, 44, "warte_aufstellung")

    async def aufstellung(s):
        if s["id"] == "1001":
            raise TimeoutError
        return {"offiziell": True, "quelle": "kicker.de"}, zeit.iso(zeit.jetzt())

    a.analyse.offizielle_aufstellung_lesen = aufstellung
    a.analyse.starte_runde_4 = Mock()
    await a.zeitplan.takt()
    a.analyse.starte_runde_4.assert_called_once_with("1002")
    assert not a.db.spiel("1001")["aufstellungen_offiziell"]


@pytest.mark.parametrize("grund", ["abgewaehlt", "notaus", "abgebrochen", "erststart", "limit", "autopilot", "spaet"])
def test_keine_ungewollte_analyse(vorbereitet, grund):
    a = vorbereitet
    s = anlegen(a)
    if grund == "abgewaehlt":
        s["ausgewaehlt"] = 0
    elif grund == "notaus":
        a.notaus._aktiv = True
    elif grund == "abgebrochen":
        s.update(analyse_status="abgebrochen", hinweis="durch NOT-AUS gestoppt")
    elif grund == "erststart":
        a.db.setze_zustand("erststart_bestaetigt", None)
    elif grund == "limit":
        a.analyse.limit_modelle["Claude"] = "Limit"
    elif grund == "autopilot":
        a.cfg.speichern({"autopilot.aktiv": True})
    elif grund == "spaet":
        s["anpfiff"] = zeit.iso(zeit.jetzt())
    a.analyse.starte = Mock()
    a.vorbereitung.takt(s)
    a.analyse.starte.assert_not_called()


async def test_neustart_setzt_unterbrochene_analyse_fort(vorbereitet):
    a = vorbereitet
    anlegen(a, status="abgebrochen")
    await a.zeitplan.takt()
    await a.analyse.aufgaben["1001"]
    assert a.db.spiel("1001")["analyse_status"] == "warte_aufstellung"


def test_fotmob_doppelter_spieler_ist_keine_startelf(cfg):
    team = {"starters": [{"name": "Spieler", "id": i} for i in [*range(1, 11), 10]]}
    daten = {"content": {"lineup": {"lineupType": "standard", "homeTeam": team, "awayTeam": team}}}
    assert not FotMob(cfg).aufstellung(daten)["offiziell"]


async def test_kaltstart_ohne_bestaetigte_startelfen_hat_kein_update(vorbereitet):
    a = vorbereitet
    anlegen(a, minuten=50)
    await a.analyse.analysiere("1001")
    spiel = a.db.spiel("1001")
    assert spiel["analyse_status"] == "warte_aufstellung" and not spiel["r1_mit_aufstellung"]
    assert "Runde 1 und Runde 4 sind zusammengelegt" not in a.db.runde("1001", "Claude", "1+4")["prompt"]
    assert not a.db.runde("1001", "Gemini", "4")


@pytest.mark.parametrize("aenderung", ["abgelaufen", "bearbeitet", "quote", "auswahl"])
async def test_entwurf_bleibt_unbestaetigt(vorbereitet, aenderung):
    a = vorbereitet
    anlegen(a, minuten=40)
    a.analyse.fotmob.offiziell = True
    await a.analyse.analysiere("1001")
    await a.zeitplan.takt()
    w, = a.wettzettel()["eintraege"]
    if aenderung == "quote":
        a.quoten_manuell("1001", "tipico", {"1": 1.90, "X": 3.40, "2": 3.60})
        with pytest.raises(AppFehler, match="Empfehlung hat sich geändert"):
            App.bestaetigen(a, [w["id"]], probelauf=True, haken=True)
    elif aenderung == "auswahl":
        a.wettzettel_entfernen(w["id"])
        await a.zeitplan.takt()
        assert not a.wettzettel()["eintraege"]
    else:
        if aenderung == "bearbeitet":
            a.wettzettel_aendern(w["id"], {"einsatz": 1.5})
        zeit.setze_uhr(lambda: datetime(2026, 12, 12, 10, 39, tzinfo=timezone.utc))
        a.vorbereitung.takt(a.db.spiel("1001"))
        assert a.db.wette(w["id"])["status"] == ("entwurf" if aenderung == "bearbeitet" else "verworfen")
    a.wette_starten.assert_not_called()


async def test_alte_ersatzquote_wird_vor_entwurf_erneuert(vorbereitet):
    a = vorbereitet
    anlegen(a, minuten=40)
    a.analyse.fotmob.offiziell = True
    await a.analyse.analysiere("1001")
    a.db.ausfuehren("UPDATE quoten SET zeit='2026-12-10T12:00:00+00:00' WHERE art='tipico'")
    await a.zeitplan.takt()
    assert not a.wettzettel()["eintraege"]
    await a.vorbereitung._quoten_aufgaben["1001"]
    await a.zeitplan.takt()
    w, = a.wettzettel()["eintraege"]
    assert w["vorbereitet"] and w["status"] == "entwurf"
    a.wette_starten.assert_not_called()


async def test_datumsauswahl_bleibt_beim_hintergrundabruf(vorbereitet):
    a = vorbereitet
    a.db.setze_zustand("spieltag", "2026-12-13")
    a.analyse.fotmob.spieltag = AsyncMock(return_value=[])
    await a.vorbereitung.spieltag_laden()
    await a.vorbereitung.spieltag_laden()
    a.analyse.fotmob.spieltag.assert_awaited_once()
    assert a.db.zustand("spieltag") == "2026-12-13"


def test_absturz_neustart_und_notaus_bleibt_beendet(monkeypatch, tmp_path):
    monkeypatch.setattr(betrieb, "DATEN_DIR", tmp_path)
    popen = Mock(side_effect=[Mock(wait=lambda: 1), Mock(wait=lambda: 0)])
    monkeypatch.setattr(betrieb.subprocess, "Popen", popen)
    monkeypatch.setattr(betrieb.time, "sleep", Mock())
    betrieb.main()
    assert popen.call_count == 2 and "--ohne-browser" in popen.call_args.args[0]


@pytest.mark.parametrize("fall", ["ok", "falsche_liga", "zweite_mannschaft", "fremde_seite", "mehrdeutig"])
async def test_fehlender_ligalink_wird_nur_eindeutig_ueber_heimteam_ersetzt(vorbereitet, monkeypatch, fall):
    a = vorbereitet
    spiel = dict(heim="Werder Bremen", auswaerts="Bayer Leverkusen", liga="1. Bundesliga",
                 anpfiff="2026-12-13T18:30:00+00:00")
    team = "https://sports.tipico.de/de/teams/werder-bremen"
    link = {"href": team, "text": "Werder Bremen Wetten"}
    if fall == "fremde_seite":
        link["href"] = "https://example.test/de/teams/werder-bremen"
    if fall == "zweite_mannschaft":
        link["text"] = "Werder Bremen II Wetten"
    event = {"href": team + "/event/123?t=match", "text": "19:30\nWerder Bremen\nBayer Leverkusen"}
    events = [event]
    if fall == "mehrdeutig":
        events.append({**event, "href": team + "/event/456?t=match"})
    titel = ("2. " if fall == "falsche_liga" else "") + "Bundesliga, Deutschland"
    kopf = titel + "\nWerder Bremen\n19:30\nmorgen\nBayer Leverkusen"
    page = Mock(evaluate=AsyncMock(side_effect=[[link]] * 10 + [events, kopf]))
    seite = TipicoSeite(page, a.cfg, a.db, a.notaus, a.teams)
    seite.sel = {**seite.sel, "such_url": None}   # hier geht es nur um die Teamseite (Suche: test_23)
    seite.gehe_zu = AsyncMock()
    monkeypatch.setattr("wettsyndikat.tipico.seite.asyncio.sleep", AsyncMock())
    if fall == "ok":
        await seite.finde_spiel(spiel)
        assert seite.gehe_zu.await_args.args[0] == event["href"]
    else:
        with pytest.raises(Abbruch):
            await seite.finde_spiel(spiel)
        if fall in ("zweite_mannschaft", "fremde_seite"):
            assert seite.gehe_zu.await_count == 1
