"""Gemeinsame Test-Hilfen."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))
# Tests schreiben nie in den echten Datenordner der App (Datenbank, Screenshots)
os.environ["WETTSYNDIKAT_DATEN"] = tempfile.mkdtemp(prefix="wettsyndikat_test_")

from wettsyndikat import zeit  # noqa: E402
from wettsyndikat.config import Konfig  # noqa: E402
from wettsyndikat.db import DB, jetzt_utc  # noqa: E402


@pytest.fixture
def cfg(tmp_path) -> Konfig:
    ziel = tmp_path / "config"
    shutil.copytree(PROJEKT / "config", ziel)
    k = Konfig(ziel)
    k.speichern({"ablauf.antwort_stabil_sek": 1, "ablauf.seiten_pause_sek": 0.3,
                 # Tests starten nie die echte KI-Brücke (eigene Tests in test_11 mit nachgebauter Brücke)
                 "adapter.Claude": "browser", "adapter.Gemini": "browser",
                 # NOT-AUS beendet in Tests nicht den Testprozess (eigener Test in test_12)
                 "notaus.alles_schliessen": False,
                 "vorbereitung.aktiv": False,
                 # keine Netzabrufe für Zusatzdaten in Tests (eigene Tests mit nachgebauten Quellen)
                 "zusatzdaten.belastung": False, "zusatzdaten.weitere_maerkte": False,
                 "zusatzdaten.historie_auffrischen": False, "zusatzdaten.xg_form": False, "fruehquoten.aktiv": False,  # nur explizite Tests mit simulierten Quellen starten sie
                 "tipico_login.aktiv": False,   # geplante Anmeldeprüfung nur in eigenen Tests (test_23)
                 "tipico_ausfuehrung": True,    # Ausführungstests prüfen den Weg bis Tipico (Papier-Modus: test_24)
                 "vorbereitung.tipico_anmeldung": True,
                 # Dämpfung und Regel U (seit 19.12.2026) nur in eigenen Tests (test_23) – die älteren Tests
                 # prüfen die Regeln des Bauauftrags
                 "regeln.remis_daempfung": 1.0, "regeln.aussenseiter_daempfung": 1.0, "regeln.max_edge": 1.0,
                 "regeln.remis_modell_pflicht": False,
                 # Tests laufen immer mit den Standardwerten des Bauauftrags – unabhängig von den eigenen Einstellungen
                 "grenzen.standardeinsatz": 1.0, "grenzen.max_einsatz": 2.0, "grenzen.max_tageseinsatz": 8.0,
                 "grenzen.tagesverlustlimit": 6.0, "grenzen.wochenverlustlimit": 15.0,
                 "regeln.min_edge": 0.04, "regeln.min_edge_kaltstart": 0.06, "regeln.max_streuung": 8.0,
                 "regeln.quote_min": 1.6, "regeln.quote_max": 5.0,
                 "konsens.gewichte.Claude": 0.5, "konsens.gewichte.Gemini": 0.5,
                 "wettfenster.start_minuten_vor_anpfiff": 60, "wettfenster.ende_minuten_vor_anpfiff": 5,
                 "wettfenster.min_minuten_vor_anpfiff": 5, "probelauf": True, "wettsteuer": 0.0,
                 "autopilot.aktiv": False, "autopilot.modus": "alle", "autopilot.einsatz": 1.0,
                 "autopilot.analyse_minuten_vor_anpfiff": 45, "autopilot.mindestquote_toleranz": 0.02})
    return k


@pytest.fixture
def db() -> DB:
    return DB(":memory:")


@pytest.fixture(autouse=True)
def echte_uhr():
    zeit.setze_uhr(None)
    yield
    zeit.setze_uhr(None)


def spiel_anlegen(db: DB, *, sid="1001", heim="Schalke 04", gast="Borussia Dortmund", minuten=180,
                  liga="1. Bundesliga", status="neu", kaltstart=0, advocatus="Claude") -> dict:
    anpfiff = (datetime.now(timezone.utc) + timedelta(minutes=minuten)).replace(second=0, microsecond=0)
    datum = zeit.datum_lokal(anpfiff).isoformat()
    db.ausfuehren(
        "INSERT INTO spiele(id, datum, liga, heim, auswaerts, anpfiff, reihenfolge, advocatus, analyse_status, kaltstart, erstellt)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (sid, datum, liga, heim, gast, zeit.iso(anpfiff), 0, advocatus, status, kaltstart, jetzt_utc()),
    )
    return db.spiel(sid)


def block(modell: str, runde: int, p: tuple[float, float, float], spiel="Schalke 04 – Borussia Dortmund",
          anpassungen=None, **extra) -> str:
    daten = {
        "modell": modell, "runde": runde, "spiel": spiel,
        "p_heim": p[0], "p_unentschieden": p[1], "p_auswaerts": p[2],
        "anpassungen": anpassungen if anpassungen is not None else [],
        "sicherheit": "mittel", "gegenargument": "Die Form kann täuschen.", "tendenz": "keine",
    }
    daten.update(extra)
    return f"Kurze Begründung.\n\nDATENBLOCK START\n{json.dumps(daten, ensure_ascii=False)}\nDATENBLOCK ENDE"
