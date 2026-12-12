"""Voraussichtliche und bestätigte Startelfen von Kicker."""
from __future__ import annotations

import asyncio
import json
import re
from html import unescape
from time import monotonic
from urllib.parse import urljoin, urlsplit

from .. import zeit
from ..browser.chrome import Chrome
from ..config import Konfig
from ..teams import TeamZuordnung

BASIS = "https://www.kicker.de/"


class KickerFehler(Exception):
    pass


class Kicker:
    def __init__(self, cfg: Konfig, chrome: Chrome | None, teams: TeamZuordnung | None):
        self.cfg = cfg
        self.chrome = chrome
        self.teams = teams or TeamZuordnung(cfg)
        self._cache: dict[str, tuple[float, list[dict]]] = {}
        self._lock = asyncio.Lock()

    async def _oeffnen(self, page, url: str) -> None:
        antwort = await page.goto(url, wait_until="domcontentloaded", timeout=12000)
        if not antwort or not antwort.ok or urlsplit(page.url).netloc != "www.kicker.de":
            status = f" (HTTP {antwort.status})" if antwort else ""
            raise KickerFehler(f"Seite momentan nicht verfügbar{status}")

    async def _spieltag(self, page, url: str) -> list[dict]:
        async with self._lock:
            cache = self._cache.get(url)
            if cache and monotonic() - cache[0] < 300:
                return cache[1]
            await self._oeffnen(page, url)
            zeilen = await page.locator(self.cfg.sel("kicker.spiele")).all_text_contents()
            spiele = []
            for zeile in zeilen:
                try:
                    daten = json.loads(zeile)
                except json.JSONDecodeError:
                    continue
                if isinstance(daten, dict) and daten.get("@type") == "SportsEvent":
                    spiele.append(daten)
            if spiele:
                self._cache[url] = monotonic(), spiele
            return spiele

    def _spiel_url(self, spiele: list[dict], spiel: dict) -> str | None:
        treffer = set()
        for event in spiele:
            heim, gast = event.get("homeTeam") or {}, event.get("awayTeam") or {}
            if not (self.teams.gleich(unescape(heim.get("name") or ""), spiel["heim"])
                    and self.teams.gleich(unescape(gast.get("name") or ""), spiel["auswaerts"])):
                continue
            try:
                anpfiff = zeit.parse(unescape(event.get("startDate") or ""))
            except ValueError:
                continue
            if anpfiff != zeit.parse(spiel["anpfiff"]):
                continue
            url = urlsplit(urljoin(BASIS, event.get("url") or ""))
            pfad = re.fullmatch(r"(/[^/]+-\d+)/(?:aufstellung|vorschau|ticker|spielinfo|spielbericht)", url.path)
            if url.scheme == "https" and url.netloc == "www.kicker.de" and pfad:
                treffer.add(urljoin(BASIS, f"{pfad[1]}/aufstellung"))
        return next(iter(treffer)) if len(treffer) == 1 else None

    async def _startelfen(self, page, spiel: dict, *, offiziell: bool = False) -> dict | None:
        if offiziell:
            titel = page.locator("main h1, main h2, main h3").filter(has_text=re.compile(r"^\s*Aufstellung\s*$", re.I))
            if await titel.count() != 1:
                return None
            karten = await page.locator(self.cfg.sel("kicker.offizielle_mannschaft")).evaluate_all(
                """karten => karten.map(karte => ({
                    team: karte.querySelector('.kick__lineup-field__team-logo img')?.alt,
                    elf: [...karte.querySelectorAll('.kick__lineup-player-card__name')]
                        .map(spieler => spieler.textContent.trim()).filter(Boolean),
                }))"""
            )
        else:
            karten = await page.locator(self.cfg.sel("kicker.mannschaft")).evaluate_all("""karten => karten.map(karte => {
                const team = karte.querySelector('.kick__lineup-text__headline img')?.alt;
                const titel = [...karte.querySelectorAll('p > strong')].find(titel =>
                    titel.textContent.trim().toLowerCase() === 'voraussichtliche aufstellung');
                const elf = [...(titel?.parentElement.querySelectorAll('a[href*="/spieler/"]') || [])]
                    .map(spieler => spieler.textContent.trim()).filter(Boolean);
                return {team, elf};
            })""")
        startelfen = {}
        for seite in ("heim", "auswaerts"):
            treffer = [karte["elf"] for karte in karten if self.teams.gleich(karte.get("team"), spiel[seite])]
            if len(treffer) != 1 or len(treffer[0]) != 11 or len({name.casefold() for name in treffer[0]}) != 11:
                return None
            startelfen[seite] = {"startelf": treffer[0]}
        return startelfen

    async def aufstellung(self, spiel: dict, spieltag: str | int | None, *, offiziell: bool = False) -> dict | None:
        if self.chrome is None:
            return None
        liga = self.cfg.sel("kicker.ligen", {}).get(spiel["liga"])
        if liga is None:
            return None
        anpfiff = zeit.lokal(zeit.parse(spiel["anpfiff"]))
        jahr = anpfiff.year if anpfiff.month >= 7 else anpfiff.year - 1
        saison = f"{jahr}-{(jahr + 1) % 100:02d}"
        runde = str(spieltag or "")
        url = urljoin(BASIS, f"{liga}/spieltag/{saison}")
        if runde.isascii() and runde.isdecimal():
            url += f"/{runde}"
        page = await self.chrome.neue_seite()
        try:
            spiele = await self._spieltag(page, url)
            spiel_url = self._spiel_url(spiele, spiel)
            if spiel_url is None:
                return None
            await self._oeffnen(page, spiel_url)
            if urlsplit(page.url).path.rstrip("/") != urlsplit(spiel_url).path:
                return None
            elf = await self._startelfen(page, spiel, offiziell=offiziell)
            if elf:
                return {**elf, "vorhanden": True, "offiziell": offiziell, "typ": "offiziell" if offiziell else "predicted",
                        "quelle": "kicker.de", "url": spiel_url, "stand": zeit.iso(zeit.jetzt())}
            return None
        finally:
            await self.chrome.schliessen(page)
