"""Referenzquote eines scharfen Anbieters (z. B. Pinnacle) von Oddsportal.

1. Spiel finden: Die Liga-Seite enthält strukturierte Daten (JSON-LD) mit
   Paarung, Anstoßzeit und Event-ID – das ist stabil und wird per HTTP gelesen.
2. Quoten lesen: Die Spielseite rendert die Quoten per JavaScript, deshalb
   über einen Tab im verbundenen Chrome. Gesucht wird die Zeile des ersten
   Anbieters aus ``oddsportal.buchmacher`` (Konfiguration).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import timedelta

import httpx

from .. import zeit
from ..browser import finder
from ..config import Konfig
from ..teams import TeamZuordnung
from .fotmob import UA

log = logging.getLogger(__name__)

_LDJSON = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)

_JS_ZEILEN = r"""
(namen) => {
  const quote = /^\d{1,3}\.\d{2}$/;
  const out = {};
  const elemente = Array.from(document.querySelectorAll('img[alt], a[title], a, p, span, div'));
  for (const name of namen) {
    const ziel = name.toLowerCase();
    const kandidaten = elemente.filter(el => {
      const t = (el.getAttribute('alt') || el.getAttribute('title') ||
                 (el.childElementCount === 0 ? el.textContent : '') || '').trim().toLowerCase();
      return t === ziel;
    });
    for (const k of kandidaten) {
      let zeile = k.parentElement;
      for (let i = 0; i < 8 && zeile; i++, zeile = zeile.parentElement) {
        const zahlen = (zeile.innerText || '').split(/\s+/).filter(x => quote.test(x));
        if (zahlen.length >= 3) {
          if (zahlen.length <= 6) out[name] = zahlen.slice(0, 3).map(Number);
          break;
        }
      }
      if (out[name]) break;
    }
  }
  return out;
}
"""


class Oddsportal:
    def __init__(self, cfg: Konfig, chrome, teams: TeamZuordnung):
        self.cfg = cfg
        self.chrome = chrome
        self.teams = teams

    def _sel(self, k, standard=None):
        return self.cfg.sel(f"oddsportal.{k}", standard)

    async def finde_event(self, liga: str, heim: str, auswaerts: str, anpfiff: str) -> dict | None:
        """Sucht das Spiel in den JSON-LD-Daten der Liga-Seite."""
        url = self._sel("liga_urls")[liga]
        html = None
        try:
            async with httpx.AsyncClient(headers={"User-Agent": UA}, follow_redirects=True, timeout=25) as c:
                r = await c.get(url)
                r.raise_for_status()
                html = r.text
        except Exception as ex:  # noqa: BLE001
            log.info("Oddsportal per HTTP fehlgeschlagen: %s", ex)
        if html is None and self.chrome is not None:
            page = await self.chrome.neue_seite()
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=45000)
                html = await page.content()
            finally:
                await self.chrome.schliessen(page)
        if not html:
            return None
        ziel = zeit.parse(anpfiff)
        for block in _LDJSON.findall(html):
            try:
                d = json.loads(block)
            except ValueError:
                continue
            for ev in d if isinstance(d, list) else [d]:
                if not isinstance(ev, dict) or "SportsEvent" not in str(ev.get("@type")):
                    continue
                name = str(ev.get("name", ""))
                if " - " not in name:
                    continue
                h, a = name.split(" - ", 1)
                if not (self.teams.gleich(h, heim) and self.teams.gleich(a, auswaerts)):
                    continue
                start = zeit.parse(ev.get("startDate"))
                if start is None or abs(start - ziel) > timedelta(minutes=5):
                    continue
                ev_url = str(ev.get("url", ""))
                event_id = ev_url.rstrip("/").split("#")[-1].strip("/") if "#" in ev_url else None
                return {"name": name, "event_id": event_id, "h2h_url": ev_url, "liga_url": url,
                        "spiel_url": self._spiel_url(url, ev_url, h, event_id)}
        return None

    def _spiel_url(self, liga_url: str, h2h_url: str, heim_name: str, event_id: str | None) -> str | None:
        """/football/h2h/<a-ID>/<b-ID>/#EVENT -> /football/germany/<liga>/<heim>-<gast>-EVENT/"""
        if not event_id:
            return None
        teile = [t for t in h2h_url.split("#")[0].split("/") if re.search(r"-[A-Za-z0-9]{8}$", t)]
        if len(teile) != 2:
            return None
        slugs = [re.sub(r"-[A-Za-z0-9]{8}$", "", t) for t in teile]
        if self.teams.gleich(slugs[1].replace("-", " "), heim_name) and not self.teams.gleich(slugs[0].replace("-", " "), heim_name):
            slugs.reverse()
        return f"{liga_url.rstrip('/')}/{slugs[0]}-{slugs[1]}-{event_id}/"

    async def referenzquote(self, liga: str, heim: str, auswaerts: str, anpfiff: str, *,
                            hintergrund: bool = False) -> dict | None:
        """Liefert {"quoten": {"1","X","2"}, "anbieter", "quelle", "zeit", "url"} oder None."""
        ev = await self.finde_event(liga, heim, auswaerts, anpfiff)
        if not ev:
            log.info("Oddsportal: Spiel %s – %s nicht gefunden", heim, auswaerts)
            return None
        if ev.get("event_id") is None:
            return None
        page = await self.chrome.neue_seite(hintergrund=hintergrund)
        try:
            # 1. Liga-Seite im Chrome öffnen und den echten Spiel-Link (mit Event-ID) nehmen
            await page.goto(ev["liga_url"], wait_until="domcontentloaded", timeout=45000)
            ablehnen = await finder.finde(page, self._sel("cookie_ablehnen"), timeout=3)
            if ablehnen is not None:
                await ablehnen.click(timeout=3000)
            ziel = None
            for _ in range(15):
                hrefs = await page.eval_on_selector_all(
                    f"a[href*='{ev['event_id']}']", "els => els.map(e => e.href)")
                # Oddsportal verlinkt Spiele als /h2h/…/#EVENTID – das ist die Quotenseite des Spiels
                mit_id = [h for h in hrefs if h.rstrip("/").endswith(ev["event_id"])]
                if mit_id or hrefs:
                    ziel = (mit_id or hrefs)[0]
                    break
                await asyncio.sleep(1.0)
            # 2. Rückfall: konstruierte Adresse; bei „nicht gefunden“ die H2H-Adresse
            h2h = ev.get("h2h_url", "").rstrip("/") or None
            for kandidat in [ziel, h2h, ev.get("spiel_url")]:
                if not kandidat:
                    continue
                antwort = await page.goto(kandidat, wait_until="domcontentloaded", timeout=45000)
                if antwort is None or antwort.status < 400:
                    break
            namen = list(self._sel("buchmacher", ["Pinnacle"]))
            gefunden: dict = {}
            for _ in range(20):  # bis zu ~20 s auf das Rendern warten
                gefunden = await page.evaluate(_JS_ZEILEN, namen)
                if gefunden:
                    break
                await asyncio.sleep(1.0)
            for name in namen:
                q = gefunden.get(name)
                if q and all(1.01 <= float(x) <= 100 for x in q):
                    quoten = {"1": float(q[0]), "X": float(q[1]), "2": float(q[2])}
                    summe = sum(1 / v for v in quoten.values())
                    if not 0.98 <= summe <= 1.25:
                        continue  # unplausibel – vermutlich falsche Zeile
                    return {"quoten": quoten, "anbieter": name, "quelle": "oddsportal.com",
                            "zeit": zeit.iso(zeit.jetzt()), "url": page.url}
            return None
        finally:
            await self.chrome.schliessen(page)
