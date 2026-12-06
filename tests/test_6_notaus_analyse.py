"""Abnahmetest 5, Teil 1: NOT-AUS während einer laufenden Analyse."""
import asyncio

import pytest
from conftest import spiel_anlegen
from fakes import Drehbuch, FakeAdapter, FakeFotMob, FakeOdds, FakeTipico

from wettsyndikat import analyse as analyse_modul
from wettsyndikat.analyse import Analyse
from wettsyndikat.notaus import NotAus, NotAusAktiv
from wettsyndikat.teams import TeamZuordnung


async def test_notaus_stoppt_laufende_analyse(cfg, db, monkeypatch):
    buch = Drehbuch()
    buch.langsam = 30  # jede Modellantwort dauert 30 s
    monkeypatch.setattr(analyse_modul, "erzeuge_adapter", lambda m, *a, **k: FakeAdapter(m, buch))
    notaus = NotAus()
    an = Analyse(cfg, db, None, notaus, FakeFotMob(), FakeOdds(), FakeTipico(), TeamZuordnung(cfg))
    spiel_anlegen(db, sid="1001")
    spiel_anlegen(db, sid="1002", heim="Hertha BSC", gast="Hannover 96")
    gestartet = an.starte(["1001", "1002"])
    assert gestartet == ["1001", "1002"]
    for _ in range(50):
        await asyncio.sleep(0.05)
        if all(len(p) for p in buch.prompts.values()):
            break
    assert db.spiel("1001")["analyse_status"] == "r1"

    n = await notaus.ausloesen()
    assert n == 2
    assert all(t.done() for t in an.aufgaben.values())
    for sid in ("1001", "1002"):
        assert db.spiel(sid)["analyse_status"] == "abgebrochen"
        assert all(r["status"] == "abgebrochen" for r in db.runden_von(sid))
    # Solange NOT-AUS aktiv ist, startet nichts Neues
    with pytest.raises(NotAusAktiv):
        an.starte(["1001"])
    notaus.freigeben()
    assert an.starte(["1001"]) == ["1001"]
    await notaus.ausloesen()
