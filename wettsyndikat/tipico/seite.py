"""Bausteine für tipico.de – Spielsuche, Wettmarkt, Wettschein, „Meine Wetten",
Kontostand. Andere Bereiche berührt die Automatisierung nicht (Abschnitt 7.1).

Jede Aktion auf tipico.de wird mit Uhrzeit protokolliert (Abschnitt 9.1).
Vor jedem Schritt: NOT-AUS prüfen, Adresse prüfen (nur erlaubte Bereiche),
Seite prüfen (Captcha, Login, Anweisungstexte, unbekannte Dialoge).
"""
from __future__ import annotations

import asyncio
import re
from datetime import timedelta
from urllib.parse import urlparse

from playwright.async_api import Page

from .. import zeit
from ..browser import finder
from ..browser.chrome import screenshot
from ..browser.sicherheit import SeitenProblem, pruefe_seite
from ..config import Konfig
from ..db import DB
from ..notaus import NotAus
from ..teams import TeamZuordnung

TIPP_TEXT = {"1": "Heimsieg", "X": "Unentschieden", "2": "Auswärtssieg"}
_QUOTE = re.compile(r"(?<![\d,.])(\d{1,3},\d{2})(?![\d])")
_BETRAG = re.compile(r"(\d{1,3}(?:\.\d{3})*,\d{2})")

# Markiert die drei Quoten-Knöpfe des 1X2-Markts mit data-ws-tipp="1|X|2".
# Gesucht werden Knopf-Tripel mit den Beschriftungen 1, X, 2 (plus Quote). Ein
# Tripel zählt nur, wenn in seinem eigenen Bereich (ohne weitere Tripel) eine
# passende Markt-Überschrift steht (z. B. „Tipp“, „3-Weg“). Genau EIN Treffer
# ist erlaubt – sonst Abbruch (z. B. Handicap- oder Halbzeit-Märkte).
_JS_MARKT = r"""
(titel) => {
  document.querySelectorAll('[data-ws-tipp]').forEach(e => e.removeAttribute('data-ws-tipp'));
  const muster = titel.map(t => new RegExp(t, 'i'));
  // Tipico zeigt Quoten ab 10 ohne Nachkommastellen („11“, „25“)
  const quote = /^\d{1,3}(,\d{1,2})?$/;
  const zeilen = b => (b.innerText || '').split('\n').map(x => x.trim()).filter(Boolean);
  const knoepfe = Array.from(document.querySelectorAll('button, [role=button]')).filter(b => {
    const z = zeilen(b);
    return z.length >= 2 && ['1', 'X', '2'].includes(z[0].toUpperCase()) && quote.test(z[z.length - 1]);
  });
  const tripel = [];
  for (let i = 0; i + 2 < knoepfe.length; i++) {
    const l = [0, 1, 2].map(k => zeilen(knoepfe[i + k])[0].toUpperCase());
    if (l[0] === '1' && l[1] === 'X' && l[2] === '2') tripel.push(knoepfe.slice(i, i + 3));
  }
  const kandidaten = [];
  for (const t of tripel) {
    let c = t[0].parentElement;
    while (c && !(c.contains(t[1]) && c.contains(t[2]))) c = c.parentElement;
    for (let i = 0; i < 6 && c; i++, c = c.parentElement) {
      if (tripel.some(x => x !== t && c.contains(x[0]))) break;
      const kopf = Array.from(c.querySelectorAll('*')).find(e => {
        if (e.children.length > 2 || t.some(b => b.contains(e) || e.contains(b))) return false;
        const s = (e.innerText || e.textContent || '').trim();
        return s.length > 0 && s.length < 40 && muster.some(m => m.test(s));
      });
      if (kopf) { kandidaten.push({t, titel: (kopf.innerText || kopf.textContent).trim()}); break; }
    }
  }
  if (kandidaten.length !== 1) {
    return kandidaten.length ? {fehler: 'mehrdeutig', titel: kandidaten.map(k => k.titel)} : null;
  }
  const k = kandidaten[0];
  k.t.forEach((b, i) => b.setAttribute('data-ws-tipp', ['1', 'X', '2'][i]));
  return {titel: k.titel, knoepfe: k.t.map(b => (b.innerText || '').trim()), tripel: tripel.length};
}
"""

_JS_LINKS = r"""
() => Array.from(document.querySelectorAll('a[href]')).slice(0, 3000).map(a => {
  let box = a; let text = (a.innerText || '').trim();
  for (let i = 0; i < 4 && box.parentElement && text.length < 12; i++) { box = box.parentElement; text = (box.innerText || '').trim(); }
  return {href: a.href, text: text.slice(0, 400)};
})
"""


class VorKlickGestoppt(Exception):
    """Unmittelbar vor einem Klick, der eine echte Wette auslösen kann, gestoppt – nichts übermittelt."""


class ProbelaufAktiv(VorKlickGestoppt):
    """Der globale Probelauf ist (inzwischen) eingeschaltet – keine echte Übermittlung."""


class Abbruch(Exception):
    """Die Wette wird nicht gesetzt – mit Grund für den Nutzer."""

    def __init__(self, grund: str, art: str = "abbruch"):
        super().__init__(grund)
        self.grund = grund
        self.art = art


def _meldungszeile(text: str, muster_liste) -> str | None:
    """Die Zeile des Textes, in der eines der Muster vorkommt (für einen lesbaren Grund)."""
    for zeile in (text or "").splitlines():
        if finder.treffer(zeile, muster_liste):
            return zeile.strip()[:200]
    return None


def quote_aus_text(text: str) -> float | None:
    funde = _QUOTE.findall(text or "")
    return float(funde[-1].replace(",", ".")) if funde else None


_KNOPF_QUOTE = re.compile(r"^\d{1,3}(?:,\d{1,2})?$")


def quote_aus_knopf(text: str) -> float | None:
    """Quote aus einem Quoten-Knopf („1\\n2,35“ oder „2\\n11“): die letzte Zeile, auch ohne Nachkommastellen."""
    zeilen = [z.strip() for z in (text or "").splitlines() if z.strip()]
    if len(zeilen) < 2 or not _KNOPF_QUOTE.fullmatch(zeilen[-1]):
        return None
    q = float(zeilen[-1].replace(",", "."))
    return q if q > 1.0 else None


def fremde_auswahl(teams, spiel: dict, tagesteams, text: str) -> list[str]:
    """Andere Tagesteams auf dem Wettschein. Gesucht wird nur in Zeilen, in denen keins der eigenen Teams
    steht – sonst wäre „Espanyol Barcelona“ ein Treffer für das Tagesteam „Barcelona“."""
    eigene = (spiel["heim"], spiel["auswaerts"])
    fremde_zeilen = [z for z in (text or "").splitlines()
                     if z.strip() and not any(teams.kommt_vor(t, z) for t in eigene)]
    return [t for t in tagesteams if t not in eigene and any(teams.kommt_vor(t, z) for z in fremde_zeilen)]


def _event_id(href: str) -> str | None:
    m = re.search(r"/event/(\d+)", href or "")
    return m.group(1) if m else None


def euro(text: str) -> float:
    return float(text.replace(".", "").replace(",", "."))


def euro_text(betrag: float) -> str:
    return f"{betrag:.2f}".replace(".", ",")


class TipicoSeite:
    def __init__(self, page: Page, cfg: Konfig, db: DB, notaus: NotAus, teams: TeamZuordnung,
                 *, spiel_id: str | None = None, wette_id: int | None = None):
        self.page = page
        self.cfg = cfg
        self.db = db
        self.notaus = notaus
        self.teams = teams
        self.spiel_id = spiel_id
        self.wette_id = wette_id
        self.sel = cfg.sel("tipico") or {}
        self.schritte: list[dict] = []
        # True, sobald ein Klick ausgelöst wurde, der eine echte Wette übermitteln kann
        self.klick_begonnen = False
        # weitere Prüfungen direkt vor einem echten Klick (vom Auftrag gesetzt: Wettfenster, Autopilot …);
        # jede wirft VorKlickGestoppt mit Grund
        self.zusatz_pruefungen: list = []
        self._gelernte_namen_laden()

    # -- gelernte Tipico-Schreibweisen (z. B. „Brighton & Hove“ für Brighton & Hove Albion) ---------------
    def _gelernte_namen_laden(self) -> None:
        try:
            gelernt = self.db.zustand("tipico_namen", {}) or {}
        except Exception:  # noqa: BLE001 – nur eine Hilfe
            return
        for team, namen in gelernt.items():
            for n in namen or []:
                self.teams.lerne(team, n)

    def _namen_merken(self, team: str, name: str) -> None:
        if self.teams.gleich(team, name) or not self.teams.lerne(team, name):
            return                     # schon bekannt – oder als anderes Team bekannt: nichts lernen
        gelernt = self.db.zustand("tipico_namen", {}) or {}
        liste = gelernt.setdefault(team, [])
        if name not in liste:
            liste.append(name)
            self.db.setze_zustand("tipico_namen", gelernt)
            self.log(f"Tipico-Schreibweise gelernt: „{name}“ = {team}")

    def vor_echter_aktion(self, was: str) -> None:
        """Unmittelbar vor jedem Klick, der eine echte Wette auslösen kann: NOT-AUS und den
        AKTUELLEN globalen Probelauf prüfen (nicht den Stand bei der Bestätigung)."""
        self.notaus.pruefen()
        if self.cfg.e("probelauf"):
            raise ProbelaufAktiv(f"Probelauf ist eingeschaltet – {was} nicht ausgeführt, nichts übermittelt")
        for pruefung in self.zusatz_pruefungen:
            pruefung(was)

    # -- Protokoll -------------------------------------------------------------
    def log(self, text: str, stufe: str = "info", bild: str | None = None) -> None:
        self.db.protokoll("tipico", text, stufe=stufe, spiel_id=self.spiel_id, wette_id=self.wette_id, screenshot=bild)
        self.schritte.append({"zeit": zeit.iso(zeit.jetzt()), "text": text, "stufe": stufe, "screenshot": bild})

    async def bild(self, name: str) -> str | None:
        return await screenshot(self.page, f"tipico_{name}")

    # -- Prüfungen -------------------------------------------------------------
    def pruefe_adresse(self) -> None:
        url = self.page.url or ""
        host = urlparse(url).hostname or ""
        erlaubt = self.sel.get("erlaubte_hosts", [])
        if not any(host == h or host.endswith("." + h) for h in erlaubt):
            raise SeitenProblem("verboten", f"Unerwartete Adresse außerhalb von tipico.de: {host}")
        # Der Suchbegriff selbst zählt nicht („Liverpool“ enthält „live“)
        abfrage = re.sub(r"(?i)(^|&)searchValue=[^&]*", "", urlparse(url).query or "")
        pfad = (urlparse(url).path + "?" + abfrage).lower()
        for teil in self.sel.get("verbotene_url_teile", []):
            if teil.lower() in pfad:
                raise SeitenProblem("verboten", f"Bereich „{teil}“ darf die App nicht berühren ({url})")

    async def pruefe(self, *, erlaubte_dialoge: list[str] = ()) -> str:
        """NOT-AUS, Adresse, Sicherheit, unbekannte Dialoge. Liefert den Seitentext."""
        self.notaus.pruefen()
        self.pruefe_adresse()
        text = await finder.seitentext(self.page)
        await pruefe_seite(self.page, self.cfg, passwort_ist_login=True, anweisungen_pruefen=True, text=text)
        for _ in range(3):
            dialoge = await finder.alle_sichtbaren(self.page, [{"rolle": "alertdialog"}, {"rolle": "dialog"}])
            bestaetigt = False
            for d in dialoge:
                dt = await finder.text_von(d)
                if finder.treffer(dt, ["re:wettschein", "re:cookie", "re:datenschutz", *erlaubte_dialoge]):
                    continue
                if await self._hinweis_bestaetigen(d, dt):
                    bestaetigt = True
                    break
                raise SeitenProblem("dialog", f"Unbekannter Dialog: „{dt[:120]}“")
            if not bestaetigt:
                return text
            text = await finder.seitentext(self.page)
        return text

    async def _hinweis_bestaetigen(self, dialog, text: str) -> bool:
        """Bekannte reine Hinweis-Fenster (z. B. Tipicos „Deine 30-Tage Übersicht“ zum Spielerschutz) mit
        ihrem einzigen Knopf bestätigen. Nur wenn ALLE Muster des Eintrags passen und der Knopf genau so
        heißt – sonst bleibt es ein unbekannter Dialog (Abbruch)."""
        for h in self.sel.get("hinweis_dialoge") or []:
            muster = h.get("muster") or []
            if not muster or not all(finder.treffer(text, [m]) for m in muster):
                continue
            if finder.treffer(text, h.get("nie") or []):
                continue
            knopf = await finder.finde(dialog, [{"rolle": "button", "name": h.get("knopf")}], timeout=2)
            if knopf is None:
                return False
            self.notaus.pruefen()
            name = h.get("name") or text.strip().splitlines()[0][:60]
            await knopf.click(timeout=5000)
            self.log(f"Hinweis „{name}“ bestätigt (kein Einfluss auf Wetten)")
            await asyncio.sleep(1.5)
            return True
        return False

    async def gehe_zu(self, url: str) -> str:
        self.notaus.pruefen()
        self.log(f"Öffne {url}")
        await self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
        # bewusst ruhiges Tempo: Seite fertig rendern lassen
        await asyncio.sleep(float(self.cfg.e("ablauf.seiten_pause_sek", 2.5)))
        await self.cookies_nur_notwendige()
        return await self.pruefe()

    async def cookies_nur_notwendige(self) -> None:
        """Cookie-Hinweis: nur das Nötigste – optionale Cookies ablehnen."""
        knopf = await finder.finde(self.page, self.sel.get("cookie_nur_notwendige"), timeout=1.5)
        if knopf is None:
            optionen = await finder.finde(self.page, self.sel.get("cookie_optionen"), timeout=0.5)
            if optionen is None:
                return
            await optionen.click(timeout=5000)
            await asyncio.sleep(1.0)
            knopf = await finder.finde(self.page, self.sel.get("cookie_nur_notwendige"), timeout=3)
        if knopf is not None:
            self.log("Cookie-Hinweis: optionale Cookies abgelehnt (nur notwendige)")
            await knopf.click(timeout=5000)
            await asyncio.sleep(1.0)

    # -- Login / Kontostand ------------------------------------------------------
    async def eingeloggt(self) -> bool:
        login = await finder.finde(self.page, self.sel.get("login_knopf"), timeout=2)
        if login is not None:
            return False
        konto = await finder.finde(self.page, self.sel.get("kontostand"), timeout=4)
        return konto is not None

    async def kontostand(self) -> float | None:
        konto = await finder.finde(self.page, self.sel.get("kontostand"), timeout=4)
        text = await finder.text_von(konto)
        m = _BETRAG.search(text or "")
        return euro(m.group(1)) if m else None

    # -- Spiel finden (Abschnitt 7.2 Schritt 3) ----------------------------------
    async def _team_event(self, links: list[dict], heim: str, gast: str) -> list[str]:
        """Tipico kürzt die Ligaübersicht. Über den eindeutigen Heimvereinslink nachsehen."""
        teamseiten = {l["href"] for l in links
                      if re.fullmatch(r"https://sports\.tipico\.de/de/teams/[a-z0-9-]+", l["href"])
                      and self.teams.gleich(heim, l["text"].removesuffix(" Wetten").strip())}
        if len(teamseiten) != 1:
            return []
        url = teamseiten.pop()
        await self.gehe_zu(url)
        muster = re.compile(re.escape(url) + r"/event/[0-9]+(?:\?t=match)?")
        for _ in range(5):
            self.notaus.pruefen()
            treffer = {l["href"] for l in await self.page.evaluate(_JS_LINKS)
                       if muster.fullmatch(l["href"]) and self.teams.paarung_im_text(heim, gast, l["text"])}
            if treffer:
                return sorted(treffer)
            await asyncio.sleep(1)
        return []

    def _liga_namen(self, liga: str) -> tuple[list[str], str]:
        """Erlaubte Wettbewerbsnamen und Land, wie Tipico sie auf der Spielseite zeigt."""
        info = (self.sel.get("liga_namen") or {}).get(liga)
        if info:
            return [str(n) for n in info.get("namen") or [liga]], str(info.get("land") or "")
        return (["2. Bundesliga"] if liga.startswith("2") else ["Bundesliga"]), "Deutschland"

    def _unscharfe_ziele(self, links: list[dict], spiel: dict) -> list[str]:
        """Event-Links, deren Spielzeile beide Teams unscharf (Sunderland AFC, Brighton & Hove …) UND die
        Anstoßzeit enthält. Mehrere Links desselben Events zählen als einer."""
        anpfiff = zeit.lokal(zeit.parse(spiel["anpfiff"])).strftime("%H:%M")
        ziele: dict[str, str] = {}
        for l in links:
            eid = _event_id(l["href"])
            if not eid or "tipico" not in (urlparse(l["href"]).hostname or ""):
                continue
            zeilen = [z.strip() for z in l["text"].split("\n") if z.strip()]
            if anpfiff not in zeilen:
                continue
            if self.teams.paarung_unscharf(spiel["heim"], spiel["auswaerts"], zeilen):
                ziele.setdefault(eid, l["href"].split("#")[0])
        return list(ziele.values())

    async def _suche(self, spiel: dict) -> list[str]:
        """Rückfall: Tipico-Suche (Adresse ``such_url``) nach dem Heimteam – findet auch Spiele, die die
        Ligaseite (noch) nicht zeigt."""
        vorlage = self.sel.get("such_url")
        if not vorlage:
            return []
        from urllib.parse import quote as url_quote

        from ..teams import _SCHWACH, normalform
        woerter = [w for w in normalform(spiel["heim"]).split() if w not in _SCHWACH] or normalform(spiel["heim"]).split()
        if not woerter:
            return []
        begriff = max(woerter, key=len)
        await self.gehe_zu(vorlage.replace("{q}", url_quote(begriff)))
        heim, gast = spiel["heim"], spiel["auswaerts"]
        for _ in range(6):
            links = await self.page.evaluate(_JS_LINKS)
            streng = {_event_id(l["href"]): l["href"].split("#")[0] for l in links
                      if _event_id(l["href"]) and self.teams.paarung_im_text(heim, gast, l["text"])}
            if streng:
                return list(streng.values())
            unscharf = self._unscharfe_ziele(links, spiel)
            if unscharf:
                return unscharf
            await asyncio.sleep(1.0)
        return []

    async def finde_spiel(self, spiel: dict, *, tagesteams: list[str] = ()) -> None:
        """Spiel bei Tipico finden: 1. Ligaseite (exakte Namen), 2. Ligaseite unscharf mit Anstoßzeit,
        3. Teamseite des Heimvereins, 4. Tipico-Suche. Ab Stufe 2 muss der Wettbewerb im Spielkopf stehen;
        Teams, Datum, Anstoßzeit und Liga prüft ``pruefe_spielseite`` immer."""
        liga_url = self.sel.get("liga_urls", {}).get(spiel["liga"])
        if not liga_url:
            raise Abbruch(f"Keine Tipico-Adresse für {spiel['liga']} konfiguriert")
        await self.gehe_zu(liga_url)
        heim, gast = spiel["heim"], spiel["auswaerts"]
        links = []
        for _ in range(10):
            links = await self.page.evaluate(_JS_LINKS)
            passend = [l for l in links if self.teams.paarung_im_text(heim, gast, l["text"])
                       and "tipico" in (urlparse(l["href"]).hostname or "")]
            if passend:
                break
            await asyncio.sleep(1.0)
        else:
            passend = []
        ziele = sorted({l["href"].split("#")[0] for l in passend})
        weg = "liga"
        if not ziele:
            ziele, weg = self._unscharfe_ziele(links, spiel), "unscharf"
        if not ziele:
            ziele, weg = await self._team_event(links, heim, gast), "team"
        if not ziele:
            ziele, weg = await self._suche(spiel), "suche"
        if not ziele:
            raise Abbruch(f"Spiel {heim} – {gast} bei Tipico nicht gefunden (Ligaseite, Teamseite und Suche)")
        if len(ziele) > 1:
            # z. B. Spiel-Link und Statistik-Link: nur eindeutige Event-Links zulassen
            ereignis = [z for z in ziele if re.search(r"/(event|spiel|match)", z)]
            ziele = ereignis or ziele
            if len({_event_id(z) for z in ziele}) == 1:
                ziele = ziele[:1]
        if len(ziele) != 1:
            raise Abbruch(f"Spiel bei Tipico nicht eindeutig ({len(ziele)} Treffer) – im Zweifel abgebrochen")
        await self.gehe_zu(ziele[0])
        kopf = await self.page.evaluate("() => (document.querySelector('main') || document.body).innerText")
        if weg != "liga":
            namen, land = self._liga_namen(spiel["liga"])
            if kopf.strip().split("\n", 1)[0].strip() not in {f"{n}, {land}" for n in namen}:
                raise Abbruch("Wettbewerb im Spielkopf nicht eindeutig – abgebrochen")
        gefunden = self.pruefe_spielseite(spiel, kopf, tagesteams=tagesteams, unscharf=weg != "liga")
        if gefunden:
            self._namen_merken(heim, gefunden[0])
            self._namen_merken(gast, gefunden[1])
        wege = {"liga": "", "unscharf": " (Namen unscharf, Anstoßzeit geprüft)", "team": " (über die Teamseite)",
                "suche": " (über die Tipico-Suche)"}
        self.log(f"Spiel gefunden und geprüft: {heim} – {gast}{wege[weg]}")

    def pruefe_spielseite(self, spiel: dict, text: str, *, tagesteams: list[str] = (),
                          unscharf: bool = False) -> tuple[str, str] | None:
        """Prüft Teams, Anstoßzeit, Datum und Liga. Mit ``unscharf`` dürfen die Teamnamen abweichen
        (Sunderland AFC); dann kommen die Tipico-Schreibweisen zurück."""
        heim, gast = spiel["heim"], spiel["auswaerts"]
        kopf = text[:1500]
        gefunden = None
        if not self.teams.paarung_im_text(heim, gast, kopf):
            gefunden = self.teams.paarung_unscharf(heim, gast, kopf.split("\n")[:12]) if unscharf else None
            if not gefunden:
                raise Abbruch("Teams auf der Spielseite nicht eindeutig (Heim/Auswärts) – abgebrochen")
        anpfiff = zeit.lokal(zeit.parse(spiel["anpfiff"]))
        if anpfiff.strftime("%H:%M") not in kopf:
            raise Abbruch(f"Anstoßzeit {anpfiff:%H:%M} auf der Tipico-Seite nicht gefunden – abgebrochen")
        heute = zeit.heute_lokal()
        kurzes_datum = re.escape(anpfiff.strftime("%d.%m"))
        datum_ok = (
            anpfiff.strftime("%d.%m.") in kopf
            or re.search(rf"(?<!\d){anpfiff:%H:%M}\s+{kurzes_datum}(?![\d.,])", kopf)
            or (anpfiff.date() == heute and re.search(r"\bheute\b", kopf, re.I))
            or (anpfiff.date() == heute + timedelta(days=1) and re.search(r"\bmorgen\b", kopf, re.I))
        )
        if not datum_ok:
            raise Abbruch(f"Datum {anpfiff:%d.%m.} auf der Tipico-Seite nicht gefunden – abgebrochen")
        namen, _ = self._liga_namen(spiel["liga"])
        if not any(n.lower() in text.lower() for n in namen):
            raise Abbruch(f"Liga „{spiel['liga']}“ auf der Tipico-Seite nicht gefunden – abgebrochen")
        return gefunden

    # -- Markt (Schritt 4) -------------------------------------------------------
    async def lese_markt(self) -> dict[str, float]:
        await self.pruefe()
        titel = [t[3:] if str(t).startswith("re:") else re.escape(str(t)) for t in self.sel.get("markt_titel", [])]
        info = None
        for _ in range(10):
            info = await self.page.evaluate(_JS_MARKT, titel)
            if info:
                break
            await asyncio.sleep(1.0)
        if not info:
            raise Abbruch("3-Weg-Markt (reguläre Spielzeit) nicht gefunden")
        if info.get("fehler"):
            raise Abbruch(f"3-Weg-Markt nicht eindeutig ({', '.join(info['titel'])}) – abgebrochen")
        quoten = {}
        for tipp, text in zip(("1", "X", "2"), info["knoepfe"]):
            q = quote_aus_knopf(text)
            if q is None:
                raise Abbruch("Quote im 3-Weg-Markt nicht lesbar")
            beschriftung = text.split("\n")[0].strip().upper()
            if beschriftung in ("1", "X", "2") and beschriftung != tipp:
                raise Abbruch("Reihenfolge der 3-Weg-Quoten unklar – abgebrochen")
            quoten[tipp] = q
        summe = sum(1 / q for q in quoten.values())
        if not 0.98 <= summe <= 1.25:
            raise Abbruch(f"3-Weg-Quoten unplausibel (Summe {summe:.2f}) – falscher Markt? Abgebrochen")
        self.log(f"3-Weg-Quoten ({info['titel']}): 1 = {quoten['1']:.2f}, X = {quoten['X']:.2f}, 2 = {quoten['2']:.2f}")
        return quoten

    # -- Wettschein (Schritte 6–9) ---------------------------------------------------
    async def wettschein(self):
        return await finder.finde(self.page, self.sel.get("wettschein"), timeout=5)

    async def wettschein_aufklappen(self) -> bool:
        """Mobile Ansicht: Wettschein über den Knopf „Wettschein“ öffnen. True, wenn geklickt."""
        knopf = await finder.finde(self.page, self.sel.get("wettschein_oeffnen"), timeout=2)
        if knopf is None:
            return False
        self.log("Wettschein aufklappen (mobile Ansicht)")
        await knopf.click(timeout=5000)
        await asyncio.sleep(1.5)
        return True

    async def wettschein_text(self) -> str:
        return await finder.text_von(await self.wettschein())

    async def wettschein_leeren(self) -> None:
        self.notaus.pruefen()
        for _ in range(5):
            knopf = await finder.finde(self.page, self.sel.get("wettschein_leeren"), timeout=1.5)
            if knopf is None:
                einzeln = await finder.finde(self.page, self.sel.get("auswahl_entfernen"), timeout=1)
                if einzeln is None:
                    break
                knopf = einzeln
            self.log("Wettschein: alte Auswahl entfernen")
            await knopf.click(timeout=5000)
            await asyncio.sleep(1.0)
            bestaet = await finder.finde(self.page, self.sel.get("wettschein_leeren_bestaetigen"), timeout=2)
            if bestaet is not None:
                await bestaet.click(timeout=3000)
                await asyncio.sleep(0.8)

    async def anzahl_auswahlen(self) -> int:
        eintraege = await finder.alle_sichtbaren(self.page, self.sel.get("auswahl_eintrag"))
        if eintraege:
            return len(eintraege)
        return len(await finder.alle_sichtbaren(self.page, self.sel.get("auswahl_entfernen")))

    async def klicke_tipp(self, tipp: str) -> None:
        await self.pruefe()
        knopf = self.page.locator(f"[data-ws-tipp='{tipp}']").first
        if await knopf.count() == 0:
            await self.lese_markt()
            knopf = self.page.locator(f"[data-ws-tipp='{tipp}']").first
        self.log(f"Auswahl: {TIPP_TEXT[tipp]} ({tipp})")
        await knopf.click(timeout=8000)
        await asyncio.sleep(1.5)

    async def einzelwette(self) -> None:
        tab = await finder.finde(self.page, self.sel.get("einzelwette"), timeout=2)
        if tab is not None:
            self.log("Wettschein: Einzelwette")
            await tab.click(timeout=5000)
            await asyncio.sleep(0.5)

    async def einsatz_eintragen(self, einsatz: float) -> None:
        self.notaus.pruefen()
        schein = await self.wettschein()
        feld = await finder.finde(schein or self.page, self.sel.get("einsatz_feld"), timeout=6)
        if feld is None:
            feld = await finder.finde(self.page, self.sel.get("einsatz_feld"), timeout=2)
        if feld is None and await self.wettschein_aufklappen():
            feld = await finder.finde(self.page, self.sel.get("einsatz_feld"), timeout=5)
        if feld is None:
            raise Abbruch("Einsatzfeld auf dem Wettschein nicht gefunden")
        self.log(f"Einsatz eintragen: {euro_text(einsatz)} €")
        await feld.click(timeout=5000)
        await feld.fill("", timeout=5000)
        await feld.type(euro_text(einsatz), delay=60)
        await asyncio.sleep(1.2)
        wert = (await feld.input_value()).replace(".", ",").strip()
        if wert not in (euro_text(einsatz), euro_text(einsatz).rstrip("0").rstrip(","), f"{einsatz:g}".replace(".", ",")):
            raise Abbruch(f"Einsatz im Feld ist „{wert}“ statt {euro_text(einsatz)} – abgebrochen")

    async def _schalter_zustand(self, el) -> bool | None:
        """True = an, False = aus, None = nicht eindeutig bestimmbar."""
        try:
            return bool(await el.is_checked())
        except Exception:  # noqa: BLE001
            for attr in ("aria-checked", "aria-pressed"):
                wert = (await el.get_attribute(attr) or "").lower()
                if wert in ("true", "false"):
                    return wert == "true"
        return None

    async def alle_quotenaenderungen_aus(self) -> None:
        """„Alle Quotenänderungen akzeptieren" muss EINDEUTIG als ausgeschaltet erkennbar sein.
        Ist der Schalter nicht sichtbar, öffnet die App einmal die Wettschein-Einstellungen; bleibt er
        unauffindbar oder sein Zustand unklar, wird nicht platziert."""
        schalter = await finder.alle_sichtbaren(self.page, self.sel.get("alle_quotenaenderungen"))
        geoeffnet = False
        if not schalter:
            knopf = await finder.finde(self.page, self.sel.get("wettschein_einstellungen"), timeout=2)
            if knopf is not None:
                await knopf.click(timeout=5000)
                geoeffnet = True
                await asyncio.sleep(1.0)
                schalter = await finder.alle_sichtbaren(self.page, self.sel.get("alle_quotenaenderungen"))
        try:
            if not schalter:
                raise Abbruch("Schalter „Alle Quotenänderungen akzeptieren“ nicht eindeutig erkennbar – nicht platziert "
                              "(Selektor alle_quotenaenderungen in selektoren.yaml prüfen)")
            for el in schalter:
                zustand = await self._schalter_zustand(el)
                if zustand is None:
                    raise Abbruch("Zustand von „Alle Quotenänderungen akzeptieren“ nicht eindeutig – nicht platziert")
                if zustand:
                    raise Abbruch("„Alle Quotenänderungen akzeptieren“ ist eingeschaltet – bitte in Tipico ausschalten")
            self.log("Schalter „Alle Quotenänderungen akzeptieren“: aus")
        finally:
            if geoeffnet:
                await self.page.keyboard.press("Escape")
                await asyncio.sleep(0.5)

    def _tipp_passt(self, beschriftung: str, tipp: str, spiel: dict) -> bool:
        b = beschriftung.strip()
        if tipp == "X":
            return b.upper() == "X" or bool(re.fullmatch(r"(unentschieden|remis)", b, re.I))
        team, anderes = (spiel["heim"], spiel["auswaerts"]) if tipp == "1" else (spiel["auswaerts"], spiel["heim"])
        if b == tipp:
            return True
        return self.teams.gleich(b, team) and not self.teams.gleich(b, anderes)

    async def pruefe_auswahl_zeile(self, *, spiel: dict, tipp: str, einsatz: float, quote: float | None = None) -> float:
        """Spiel, Markt, Tipp und Quote aus DERSELBEN Wettzeile ablesen, dazu den Einsatz im Feld.
        Jede Abweichung -> Abbruch. Liefert die Quote der Wettzeile. ``quote``: erwartete Quote (exakt)."""
        zeilen = await finder.alle_sichtbaren(self.page, self.sel.get("auswahl_eintrag"))
        if len(zeilen) != 1:
            raise Abbruch(f"Wettzeile nicht eindeutig ({len(zeilen)} gefunden) – nur eine Einzelwette erlaubt")
        text = await finder.text_von(zeilen[0])
        if not (self.teams.kommt_vor(spiel["heim"], text) and self.teams.kommt_vor(spiel["auswaerts"], text)):
            raise Abbruch("Spiel in der Wettzeile stimmt nicht mit der Auswahl überein")
        if finder.treffer(text, self.sel.get("fremde_maerkte", [])):
            raise Abbruch("Falscher Markt in der Wettzeile (nicht 3-Weg) – abgebrochen")
        m = re.search(self.sel.get("auswahl_tipp_regex", r"(?:tipp|3-?weg|endergebnis)\s*:\s*([^\n]+)"), text, re.I)
        if not m:
            raise Abbruch("Markt/Tipp in der Wettzeile nicht lesbar – abgebrochen")
        if not self._tipp_passt(m.group(1), tipp, spiel):
            raise Abbruch(f"Falscher Tipp in der Wettzeile („{m.group(1).strip()}“ statt {TIPP_TEXT[tipp]}) – abgebrochen")
        q_zeile = quote_aus_text(text)
        if q_zeile is None:
            raise Abbruch("Quote in der Wettzeile nicht lesbar – abgebrochen")
        if quote is not None and abs(q_zeile - quote) > 1e-9:
            raise Abbruch(f"Quote in der Wettzeile ist {q_zeile:.2f} statt {quote:.2f} – abgebrochen")
        schein = await self.wettschein()
        feld = await finder.finde(schein or self.page, self.sel.get("einsatz_feld"), timeout=3)
        if feld is None:
            raise Abbruch("Einsatzfeld nicht gefunden – abgebrochen")
        wert = (await feld.input_value()).replace(".", ",").strip()
        if wert not in (euro_text(einsatz), euro_text(einsatz).rstrip("0").rstrip(","), f"{einsatz:g}".replace(".", ",")):
            raise Abbruch(f"Einsatz im Feld ist „{wert}“ statt {euro_text(einsatz)} – abgebrochen")
        return q_zeile

    async def kontrolle(self, *, spiel: dict, tipp: str, einsatz: float, mindestquote: float, quote_markt: float,
                        wettsteuer: float, tagesteams: list[str] = ()) -> float:
        """Schritt 7: Wettschein mit der Auswahl vergleichen. Liefert die Quote
        auf dem Wettschein. Jede Abweichung -> Abbruch."""
        text = await self.wettschein_text()
        if not text:
            raise Abbruch("Wettschein nicht gefunden")
        if not (self.teams.kommt_vor(spiel["heim"], text) and self.teams.kommt_vor(spiel["auswaerts"], text)):
            raise Abbruch("Spiel auf dem Wettschein stimmt nicht mit der Auswahl überein")
        andere = fremde_auswahl(self.teams, spiel, tagesteams, text)
        if andere:
            raise Abbruch(f"Weitere Auswahl auf dem Wettschein ({andere[0]}) – nur eine Einzelwette erlaubt")
        n = await self.anzahl_auswahlen()
        if n > 1:
            raise Abbruch(f"{n} Auswahlen auf dem Wettschein – nur eine Einzelwette erlaubt")
        if finder.treffer(text, ["re:\\bkombi(wette)?\\b.*\\b\\d+ auswahlen", "re:systemwette"]):
            raise Abbruch("Kombi- oder Systemwette auf dem Wettschein – abgebrochen")
        q_schein = await self.pruefe_auswahl_zeile(spiel=spiel, tipp=tipp, einsatz=einsatz)
        if q_schein < mindestquote - 1e-9:
            raise Abbruch("Quote gefallen")
        # Tipico zeigt eine „Gebühr“ (live: durchgestrichen 0,19 € -> 0,00 €). Maßgeblich ist der letzte Betrag.
        gm = re.search(r"gebühr(.{0,80}?)(gesamteinsatz|möglicher gewinn|einsatz)", text, re.I | re.S)
        if gm:
            betraege = [euro(b) for b in _BETRAG.findall(gm.group(1))]
            if betraege and betraege[-1] > 0.0 and not wettsteuer:
                raise Abbruch(f"Tipico verlangt eine Gebühr von {betraege[-1]:.2f} € – Wettsteuer in den Einstellungen prüfen")
            if betraege:
                self.log(f"Gebühr laut Wettschein: {betraege[-1]:.2f} €")
        steuer_text = finder.treffer(text, self.sel.get("steuer_texte", []))
        if steuer_text and not wettsteuer:
            raise Abbruch("Wettsteuer auf dem Wettschein erkannt – bitte in den Einstellungen „wettsteuer“ prüfen")
        m = re.search(r"(möglicher gewinn|gewinn|auszahlung)[^\d]{0,40}(\d{1,3}(?:\.\d{3})*,\d{2})", text, re.I)
        if m:
            gewinn = euro(m.group(2))
            erwartet = einsatz * q_schein * (1 - wettsteuer)
            if abs(gewinn - erwartet) > 0.03 + 0.005 * erwartet:
                if not wettsteuer and gewinn < erwartet * 0.97:
                    raise Abbruch("Möglicher Gewinn niedriger als erwartet – vermutlich Wettsteuer. Abgebrochen")
                raise Abbruch(f"Möglicher Gewinn {gewinn:.2f} € passt nicht zu {erwartet:.2f} € – abgebrochen")
        else:
            raise Abbruch("Möglicher Gewinn auf dem Wettschein nicht lesbar – abgebrochen")
        self.log(f"Kontrolle ok: {spiel['heim']} – {spiel['auswaerts']}, {TIPP_TEXT[tipp]}, Quote {q_schein:.2f}, "
                 f"Einsatz {euro_text(einsatz)} €, möglicher Gewinn {m.group(2)} €")
        return q_schein

    async def platzieren(self, mindestquote: float) -> None:
        """Schritt 9: Klick auf „Wette platzieren". Quotenänderungen werden nur
        angenommen, wenn die neue Quote mindestens die Mindestquote ist."""
        await self.alle_quotenaenderungen_aus()
        await self.pruefe()
        knopf = await finder.finde(self.page, self.sel.get("platzieren_knopf"), timeout=5)
        if knopf is None:
            raise Abbruch("Knopf „Wette platzieren“ nicht gefunden")
        self.vor_echter_aktion("Klick auf „Wette platzieren“")   # allerletzte Prüfung vor dem Klick
        self.log("Klick auf „Wette platzieren“", "warnung")
        self.klick_begonnen = True
        await knopf.click(timeout=8000)

    async def quotenaenderung(self, mindestquote: float, tipp: str, alte_quote: float) -> str | None:
        """Prüft nach dem Klick auf eine Quotenänderung. Ergebnis:
        None = keine Änderung gemeldet, "angenommen" = neue Quote >= Mindestquote angenommen,
        "zu_niedrig" = neue Quote eindeutig unter der Mindestquote (nicht angenommen),
        "mehrdeutig" = Meldung ohne eindeutig lesbare neue Quote bzw. ohne Annahme-Knopf (Ausgang offen)."""
        text = await self.wettschein_text() or await finder.seitentext(self.page)
        # Die feste Beschriftung „Alle Quotenänderungen akzeptieren“ ist keine Änderungsmeldung
        pruef = re.sub(r"alle quotenänderungen (akzeptieren|annehmen)", " ", text, flags=re.I)
        if not finder.treffer(pruef, self.sel.get("quotenaenderung_texte", [])):
            return None
        # Neue Quote NUR aus der Wettzeile oder vom gewählten Quoten-Knopf lesen – nie irgendeine Zahl
        # im Wettschein (z. B. den möglichen Gewinn)
        neue_quote = None
        zeilen = await finder.alle_sichtbaren(self.page, self.sel.get("auswahl_eintrag"))
        if len(zeilen) == 1:
            q = quote_aus_text(await finder.text_von(zeilen[0]))
            if q is not None and abs(q - alte_quote) > 1e-9:
                neue_quote = q
        if neue_quote is None:
            try:
                knopf_tipp = self.page.locator(f"[data-ws-tipp='{tipp}']").first
                if await knopf_tipp.count():
                    t = await knopf_tipp.inner_text(timeout=3000)
                    q = quote_aus_knopf(t) or quote_aus_text(t)
                    if q is not None and abs(q - alte_quote) > 1e-9:
                        neue_quote = q
            except Exception:  # noqa: BLE001
                neue_quote = None
        if neue_quote is None:
            self.log("Quotenmeldung ohne eindeutig lesbare neue Quote – nicht angenommen, Ausgang wird weiter geprüft",
                     "warnung")
            return "mehrdeutig"
        knopf = await finder.finde(self.page, self.sel.get("quotenaenderung_annehmen"), timeout=2)
        if neue_quote >= mindestquote - 1e-9 and knopf is not None:
            self.vor_echter_aktion("Annahme der geänderten Quote")
            self.log(f"Quotenänderung auf {neue_quote:.2f} – mindestens Mindestquote {mindestquote:.2f}, angenommen", "warnung")
            self.klick_begonnen = True
            await knopf.click(timeout=5000)
            self.angenommene_quote = neue_quote
            return "angenommen"
        if neue_quote >= mindestquote - 1e-9:
            self.log(f"Neue Quote {neue_quote:.2f} reicht, aber kein Annahme-Knopf – Ausgang wird weiter geprüft", "warnung")
            return "mehrdeutig"
        self.log(f"Quotenänderung auf {neue_quote:.2f} unter Mindestquote {mindestquote:.2f} – nicht angenommen", "warnung")
        return "zu_niedrig"

    async def bestaetigung_abwarten(self, timeout: float | None = None) -> dict:
        """Schritt 10: nach dem Platzierungsklick auf ein EINDEUTIGES Ergebnis warten.
        {"bestaetigt": True, "wett_id"} | {"bestaetigt": False, "abgelehnt": Text} (eindeutige Ablehnung) |
        {"bestaetigt": False, "fehler": Text} (technische/mehrdeutige Meldung oder nichts -> Ausgang offen)."""
        timeout = float(timeout if timeout is not None else self.cfg.e("ablauf.bestaetigung_timeout_sek", 30))
        ende = asyncio.get_event_loop().time() + timeout
        id_muster = re.compile(self.sel.get("wett_id_regex", r"ID\s*[:#]?\s*([A-Z0-9-]{6,})"), re.I)
        letzte_meldung = None
        while asyncio.get_event_loop().time() < ende:
            text = await finder.seitentext(self.page)
            if finder.treffer(text, self.sel.get("bestaetigung_texte", [])):
                m = id_muster.search(text)
                return {"bestaetigt": True, "wett_id": m.group(1) if m else None, "text": text[:2000]}
            schein = (await self.wettschein_text()) or ""
            abgelehnt = _meldungszeile(schein, self.sel.get("ablehnung_texte", []))
            if abgelehnt:
                return {"bestaetigt": False, "abgelehnt": abgelehnt}
            meldung = _meldungszeile(schein, self.sel.get("fehler_texte", []))
            if meldung:
                letzte_meldung = meldung                    # weiter warten: eine Bestätigung kann noch folgen
            await asyncio.sleep(1.0)
        return {"bestaetigt": False, "fehler": letzte_meldung or "keine Bestätigung erkannt"}

    async def in_meine_wetten(self, spiel: dict, wett_id: str | None = None) -> dict:
        """„Meine Wetten“ öffnen und nachsehen. Nachweis einer Platzierung ist NUR die Wett-ID;
        beide Teamnamen auf der Seite sind lediglich ein Hinweis (z. B. ältere Wette aufs Spiel)."""
        self.notaus.pruefen()
        link = await finder.finde(self.page, self.sel.get("meine_wetten_link"), timeout=3)
        if link is None and self.sel.get("start_url"):
            await self.gehe_zu(self.sel["start_url"])
            link = await finder.finde(self.page, self.sel.get("meine_wetten_link"), timeout=3)
        if link is not None:
            self.log("Öffne „Meine Wetten“")
            await link.click(timeout=8000)
            await asyncio.sleep(float(self.cfg.e("ablauf.seiten_pause_sek", 2.5)) + 1.0)
            await self.pruefe()
        else:
            url = self.sel.get("meine_wetten_url")
            if not url:
                return {"wett_id": False, "teams": False}
            self.log(f"Öffne {url}")
            antwort = await self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
            if antwort is not None and antwort.status >= 400:
                self.log("„Meine Wetten“ nicht erreichbar – bitte selbst prüfen", "warnung")
                return {"wett_id": False, "teams": False}
            await asyncio.sleep(float(self.cfg.e("ablauf.seiten_pause_sek", 2.5)) + 1.0)
            await self.pruefe()
        text = await finder.seitentext(self.page)
        teams = self.teams.kommt_vor(spiel["heim"], text) and self.teams.kommt_vor(spiel["auswaerts"], text)
        return {"wett_id": bool(wett_id) and wett_id in text, "teams": teams}
