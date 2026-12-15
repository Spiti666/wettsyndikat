"""Simulierte Modelle und Datenquellen für Ablauf-Tests (ohne Internet/Browser)."""
from __future__ import annotations

import asyncio
import re

from conftest import block

from wettsyndikat import zeit
from wettsyndikat.adapter.base import AdapterFehler, Analyst
from wettsyndikat.config import MODELLE

REF = {"1": 2.10, "X": 3.40, "2": 3.60}     # fair 45,4 / 28,1 / 26,5
TIPICO = {"1": 2.15, "X": 3.30, "2": 3.50}
GRUND = {"faktor": "Stammtorhüter Kobel fällt kurzfristig aus", "ausgang": "1", "prozentpunkte": 3,
         "quelle": "kicker.de 06.12.", "eingepreist": "nein"}
P = {"Claude": (50.0, 27.0, 23.0), "Gemini": (49.0, 27.5, 23.5)}


class Drehbuch:
    """Steuert, was die simulierten Modelle antworten."""

    def __init__(self):
        self.prompts: dict[str, list[str]] = {m: [] for m in MODELLE}
        self.geoeffnet: dict[str, list] = {m: [] for m in MODELLE}
        self.ungueltig_einmal: set[str] = set()      # Modelle, deren erster Block ungültig ist
        self.immer_ungueltig: set[str] = set()
        self.fehler: dict[str, str] = {}             # Modell -> art (timeout/limit/login)
        self.langsam: float = 0.0
        self._schon_ungueltig: set[str] = set()
        self.paarungen: dict = {}                    # Spiel-ID -> Paarung (aus dem Runde-1-Prompt)


class FakeAdapter(Analyst):
    art = "browser"

    def __init__(self, modell: str, buch: Drehbuch):
        super().__init__(modell)
        self.buch = buch

    async def oeffnen(self, spiel_id, chat_url=None):
        self.spiel_id = spiel_id
        self.buch.geoeffnet[self.modell].append(chat_url)
        self.chat_url = chat_url or f"https://chat.test/{self.modell}/{spiel_id}"
        self.modellname_ui = f"{self.modell}-Testmodell"

    async def senden(self, text, timeout_s, *, datenblock_erwartet=True):
        self.buch.prompts[self.modell].append(text)
        m_spiel = re.search(r"Spiel: ([^\n]+?)\. Markt", text)   # Paarung aus dem Runde-1-Prompt merken
        sid = getattr(self, "spiel_id", None)
        if m_spiel:
            self.buch.paarungen[sid] = m_spiel.group(1).strip()
        spiel = self.buch.paarungen.get(sid, "Schalke 04 – Borussia Dortmund")
        if self.buch.langsam:
            await asyncio.sleep(self.buch.langsam)
        if self.modell in self.buch.fehler:
            art = self.buch.fehler[self.modell]
            raise AdapterFehler(art, {"timeout": "Zeitlimit von 360 s überschritten",
                                      "limit": f"{self.modell}: Nutzungslimit gemeldet"}.get(art, art))
        # Die geforderte Runde steht in der Format-Anweisung am Ende des Prompts
        teil = text.split("Format des Datenblocks (Pflicht)")[-1] if "Format des Datenblocks (Pflicht)" in text else ""
        m = re.search(r'"runde": (\d)', teil)
        if "Gib nur den Datenblock erneut aus" in text:
            if self.modell in self.buch.immer_ungueltig:
                return "Entschuldigung, hier ist er: DATENBLOCK START {kaputt} DATENBLOCK ENDE"
            return block(self.modell, self._letzte_runde, P[self.modell], anpassungen=[GRUND], spiel=spiel)
        if not datenblock_erwartet:
            return f"Kritik von {self.modell}: Größte Meinungsverschiedenheit beim Heimsieg (1 Pp)."
        assert m is not None
        runde = int(m.group(1))
        self._letzte_runde = runde
        if self.modell in self.buch.immer_ungueltig or (
                self.modell in self.buch.ungueltig_einmal and self.modell not in self.buch._schon_ungueltig):
            self.buch._schon_ungueltig.add(self.modell)
            return block(self.modell, runde, (50, 30, 25), spiel=spiel)  # Summe 105 -> ungültig
        anp = [GRUND] if self.modell != "Gemini" else []
        return f"Analyse von {self.modell}, Runde {runde}.\n" + block(self.modell, runde, P[self.modell], anpassungen=anp, spiel=spiel)


class FakeFotMob:
    def __init__(self):
        self.offiziell = False
        self.spiele = []

    async def liga(self, liga):
        return {}

    def tabelle(self, pp):
        return {}

    async def spiel(self, sid, url=None, **kw):
        return {"general": {"homeTeam": {"id": 1}, "awayTeam": {"id": 2}}}

    def aufstellung(self, pp):
        return {"vorhanden": True, "offiziell": self.offiziell, "typ": "standard" if self.offiziell else "predicted",
                "heim": {"formation": "3-4-2-1", "startelf": ["Karius"], "fehlend": []},
                "auswaerts": {"formation": "3-5-2", "startelf": ["Kobel"], "fehlend": []}}

    async def spieltag(self, datum):
        return self.spiele


class FakeOdds:
    def __init__(self):
        self.quoten = dict(REF)

    async def referenzquote(self, *a, **kw):
        return {"quoten": dict(self.quoten), "anbieter": "Pinnacle", "quelle": "oddsportal.com", "zeit": zeit.iso(zeit.jetzt())}


class FakeTipico:
    def __init__(self):
        self.quoten = dict(TIPICO)

    async def lese_quoten(self, spiel, **kw):
        return {"quoten": dict(self.quoten), "quelle": "tipico.de", "zeit": zeit.iso(zeit.jetzt())}
