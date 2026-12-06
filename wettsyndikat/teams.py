"""Teamnamen über Seiten hinweg zuordnen (FotMob ↔ Oddsportal ↔ Tipico).

Strikt: Zweite Mannschaften gelten nie als dasselbe Team, und unbekannte
Namen werden nur bei exakt gleicher Normalform zugeordnet. Im Zweifel
„nicht gleich" – dann bricht die Tipico-Ausführung ab (Abschnitt 7.2).
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from .config import Konfig

_ZWEIT_WORTE = {"ii", "u23", "u21", "u20", "u19", "u18", "u17", "amateure", "amateur", "reserve", "b"}
_KUERZEL = {"fc", "sv", "vfl", "vfb", "tsg", "sc", "ssv", "spvgg", "fsv", "dsc", "sg", "bv", "ev", "tsv", "ksv",
            "btsv", "rb", "1", "e", "v", "club", "fk"}


def _falten(s: str) -> str:
    s = s.lower().replace("ß", "ss")
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def normalform(name: str) -> str:
    s = _falten(name)
    s = s.replace("'", "").replace("’", "")
    woerter = re.findall(r"[a-z0-9]+", s)
    kern = [w for w in woerter if w not in _KUERZEL and not w.isdigit()]
    return " ".join(kern) if kern else " ".join(woerter)


def _muster(text: str) -> re.Pattern:
    if text.startswith("re:"):
        return re.compile(text[3:], re.I)
    return re.compile(re.escape(text), re.I)


class TeamZuordnung:
    def __init__(self, cfg: Konfig):
        self._zweit = [_muster(m) for m in cfg.teams.get("zweitmannschaft_muster", [])]
        self._index: dict[str, str] = {}
        for schluessel, namen in (cfg.teams.get("vereine") or {}).items():
            for n in [schluessel, *namen]:
                self._index.setdefault(normalform(str(n)), str(schluessel))

    def ist_zweitmannschaft(self, name: str) -> bool:
        return any(m.search(name) for m in self._zweit)

    def verein(self, name: str) -> str | None:
        if not name:
            return None
        return self._index.get(normalform(name))

    def gleich(self, a: str, b: str) -> bool:
        if not a or not b:
            return False
        if self.ist_zweitmannschaft(a) != self.ist_zweitmannschaft(b):
            return False
        va, vb = self.verein(a), self.verein(b)
        if va and vb:
            return va == vb
        if va or vb:
            # einer bekannt, der andere nicht: nur bei identischer Normalform
            return normalform(a) == normalform(b)
        return normalform(a) == normalform(b)

    def position(self, team: str, text: str) -> int:
        """Position des Vereins im (normalisierten) Text, -1 wenn nicht gefunden.
        Treffer, auf die ein Zweitmannschafts-Kürzel folgt (II, U23, Amateure …),
        zählen nicht – es sei denn, das gesuchte Team ist selbst eine."""
        if not text:
            return -1
        team_zweit = self.ist_zweitmannschaft(team)
        ziel = self.verein(team)
        kandidaten = {normalform(team)}
        if ziel:
            kandidaten |= {n for n, v in self._index.items() if v == ziel}
        t = " " + normalform(text) + " "
        beste = -1
        for k in kandidaten:
            if not k:
                continue
            start = 0
            while True:
                p = t.find(f" {k} ", start)
                if p < 0:
                    break
                danach = t[p + len(k) + 2:].split()[:2]
                ist_zweit = any(w in _ZWEIT_WORTE for w in danach)
                if ist_zweit == team_zweit or team_zweit:
                    if beste < 0 or p < beste:
                        beste = p
                    break
                start = p + 1
        return beste

    def kommt_vor(self, team: str, text: str) -> bool:
        return self.position(team, text) >= 0

    def paarung_im_text(self, heim: str, auswaerts: str, text: str) -> bool:
        """Beide Teams im Text, Heimteam vor dem Auswärtsteam."""
        ph, pa = self.position(heim, text), self.position(auswaerts, text)
        return ph >= 0 and pa >= 0 and ph < pa


@lru_cache(maxsize=4)
def _cache(cfg_id: int, cfg: Konfig) -> TeamZuordnung:  # pragma: no cover - einfache Hilfe
    return TeamZuordnung(cfg)


def zuordnung(cfg: Konfig) -> TeamZuordnung:
    return _cache(id(cfg), cfg)
