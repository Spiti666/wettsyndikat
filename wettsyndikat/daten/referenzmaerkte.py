"""Referenzquoten für Über/Unter 2,5 und Asiatisches Handicap (football-data.co.uk).

football-data veröffentlicht vor jedem Spieltag ``fixtures.csv`` mit den kommenden
Spielen und Quoten mehrerer Anbieter (meist ein bis drei Tage vorher, unter der Woche
für Englische Wochen). Die App liest daraus:

- Über/Unter 2,5 Tore: Betfair-Börse, sonst Durchschnitt, sonst Bet365;
- Asiatisches Handicap: Linie ``AHh`` (aus Sicht des Heimteams) mit Quoten in derselben
  Reihenfolge der Anbieter.

Für „beide treffen“ gibt es dort keine Quoten – dieser Markt bleibt Modell-only.
Reine HTTP-Abfrage, kein Chrome, zwei Stunden zwischengespeichert.
"""
from __future__ import annotations

import csv
import io
import logging
import time
from datetime import date, datetime
from typing import Callable

from .. import zeit
from ..config import Konfig
from ..teams import TeamZuordnung

log = logging.getLogger(__name__)

URL = "https://football-data.co.uk/fixtures.csv"
MAX_ALTER = 2 * 3600
OU_SPALTEN = (("BFE>2.5", "BFE<2.5", "Betfair-Börse"), ("Avg>2.5", "Avg<2.5", "Durchschnitt"),
              ("B365>2.5", "B365<2.5", "Bet365"))
AH_SPALTEN = (("BFEAHH", "BFEAHA", "Betfair-Börse"), ("AvgAHH", "AvgAHA", "Durchschnitt"),
              ("B365AHH", "B365AHA", "Bet365"))


def _zahl(r: dict, k: str) -> float | None:
    try:
        v = float((r.get(k) or "").strip())
    except ValueError:
        return None
    return v


def _datum(r: dict) -> date | None:
    for fmt in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime((r.get("Date") or "").strip(), fmt).date()
        except ValueError:
            continue
    return None


def zeile(r: dict) -> dict:
    """Eine Zeile der fixtures.csv → Märkte (fehlende Werte ``None``)."""
    r = {(k or "").lstrip("﻿").strip(): v for k, v in r.items()}
    ou = None
    for ue, un, name in OU_SPALTEN:
        a, b = _zahl(r, ue), _zahl(r, un)
        if a and b and a > 1 and b > 1:
            ou = {"ueber": a, "unter": b, "anbieter": name}
            break
    ah = None
    linie = _zahl(r, "AHh")
    if linie is not None:
        for h, g, name in AH_SPALTEN:
            a, b = _zahl(r, h), _zahl(r, g)
            if a and b and a > 1 and b > 1:
                ah = {"linie": linie, "heim": a, "gast": b, "anbieter": name}
                break
    return {"div": (r.get("Div") or "").strip(), "datum": _datum(r), "heim": (r.get("HomeTeam") or "").strip(),
            "gast": (r.get("AwayTeam") or "").strip(), "ueber_unter": ou, "handicap": ah}


class Referenzmaerkte:
    def __init__(self, cfg: Konfig, teams: TeamZuordnung, holen: Callable[[str], str] | None = None):
        self.cfg = cfg
        self.teams = teams
        self.holen = holen or self._holen
        self._stand: tuple[float, list[dict]] | None = None

    @staticmethod
    def _holen(url: str) -> str:
        import httpx
        r = httpx.get(url, timeout=30, follow_redirects=True, headers={"User-Agent": "Wettsyndikat (privat)"})
        r.raise_for_status()
        return r.content.decode("utf-8-sig", errors="replace")

    def zeilen(self) -> list[dict]:
        if self._stand and time.monotonic() - self._stand[0] < MAX_ALTER:
            return self._stand[1]
        try:
            text = self.holen(self.cfg.sel("historie.fixtures_url") or URL)
            liste = [zeile(r) for r in csv.DictReader(io.StringIO(text))]
            self._stand = (time.monotonic(), liste)
        except Exception as ex:  # noqa: BLE001 – Zusatzinformation, darf die Analyse nie aufhalten
            log.info("football-data fixtures.csv nicht erreichbar: %s", ex)
            if self._stand:
                return self._stand[1]
            self._stand = (time.monotonic() - MAX_ALTER + 600, [])   # in zehn Minuten erneut versuchen
            return []
        return self._stand[1]

    def fuer_spiel(self, spiel: dict) -> dict | None:
        """Über/Unter und Handicap für ein Spiel – oder ``None``, wenn football-data es (noch) nicht führt."""
        code = (self.cfg.sel("historie.ligen") or {}).get(spiel["liga"])
        if not code:
            return None
        tag = zeit.datum_lokal(spiel["anpfiff"])
        for z in self.zeilen():
            if z["div"] != code or not z["datum"] or abs((z["datum"] - tag).days) > 1:
                continue
            if self.teams.gleich(z["heim"], spiel["heim"]) and self.teams.gleich(z["gast"], spiel["auswaerts"]):
                if not z["ueber_unter"] and not z["handicap"]:
                    return None
                return {"ueber_unter": z["ueber_unter"], "handicap": z["handicap"],
                        "quelle": "football-data.co.uk", "zeit": zeit.iso(zeit.jetzt())}
        return None


def fair_ueber(ou: dict | None) -> float | None:
    """Faire Wahrscheinlichkeit für „Über 2,5“ (Marge anteilig entfernt)."""
    if not ou:
        return None
    a, b = 1 / ou["ueber"], 1 / ou["unter"]
    return a / (a + b)


__all__ = ["Referenzmaerkte", "zeile", "fair_ueber"]
