"""Anbindung über die Web-Oberflächen im eingeloggten Chrome (Abschnitt 4.1–4.3).

Senden und Auslesen:
 1. Prompt ins Eingabefeld einfügen und absenden.
 2. Warten, bis die Antwort fertig ist: Stopp-Knopf verschwunden UND der
    Antworttext hat sich ``antwort_stabil_sek`` Sekunden nicht verändert.
 3. Zeitlimit pro Runde (Standard 6 Minuten).
"""
from __future__ import annotations

import asyncio
import logging
import time

from playwright.async_api import Page

from ..browser import finder
from ..browser.chrome import Chrome, screenshot
from ..browser.sicherheit import SeitenProblem, pruefe_seite
from ..config import Konfig
from ..db import DB
from ..notaus import NotAus
from .base import AdapterFehler, Analyst

log = logging.getLogger(__name__)


class WebChatAdapter(Analyst):
    art = "browser"

    def __init__(self, modell: str, cfg: Konfig, chrome: Chrome, db: DB, notaus: NotAus):
        super().__init__(modell)
        self.cfg = cfg
        self.chrome = chrome
        self.db = db
        self.notaus = notaus
        self.sel = cfg.sel(f"chat.{modell}") or {}
        self.page: Page | None = None

    # -- Hilfen --------------------------------------------------------------
    def _log(self, text: str, stufe: str = "info", screenshot_pfad: str | None = None) -> None:
        self.db.protokoll(f"chat:{self.modell}", text, stufe=stufe, spiel_id=self.spiel_id, screenshot=screenshot_pfad)

    async def _fehler(self, art: str, grund: str) -> AdapterFehler:
        bild = await screenshot(self.page, f"{self.modell}_{art}") if self.page else None
        self._log(grund, "fehler", bild)
        return AdapterFehler(art, grund)

    def _login_url(self) -> bool:
        url = (self.page.url if self.page else "") or ""
        return any(t in url for t in self.sel.get("login_url_teile", []))

    async def _pruefe_login(self) -> None:
        if self._login_url():
            raise await self._fehler("login", f"Bitte bei {self.sel.get('seite', self.modell)} neu einloggen")
        try:
            await pruefe_seite(self.page, self.cfg, passwort_ist_login=True, anweisungen_pruefen=False)
        except SeitenProblem as sp:
            art = "login" if sp.art == "login" else "captcha"
            grund = (f"Bitte bei {self.sel.get('seite', self.modell)} neu einloggen" if art == "login"
                     else f"{self.sel.get('seite')}: {sp.grund} – bitte selbst erledigen")
            raise await self._fehler(art, grund)

    async def _anmelden_sichtbar(self) -> bool:
        strategien = []
        for muster in self.sel.get("login_texte", []):
            strategien += [{"rolle": "button", "name": muster}, {"rolle": "link", "name": muster}]
        return await finder.finde(self.page, strategien, timeout=1.5) is not None

    async def _limit_gemeldet(self) -> str | None:
        text = await finder.seitentext(self.page)
        # nur das Ende der Seite betrachten (Banner/Fehlermeldung nach der letzten Antwort)
        return finder.treffer(text[-3000:], self.sel.get("limit_texte", []))

    async def _antwort_elemente(self):
        """Locator der ersten Antwort-Strategie, die Elemente findet."""
        for s in self.sel.get("antwort", []):
            loc = finder.locator(self.page, s)
            try:
                if await loc.count() > 0:
                    return loc
            except Exception:  # noqa: BLE001
                continue
        strategien = self.sel.get("antwort", [])
        return finder.locator(self.page, strategien[0]) if strategien else None

    async def _anzahl_antworten(self) -> int:
        loc = await self._antwort_elemente()
        if loc is None:
            return 0
        try:
            return await loc.count()
        except Exception:  # noqa: BLE001
            return 0

    async def _letzte_antwort(self) -> str:
        loc = await self._antwort_elemente()
        if loc is None:
            return ""
        try:
            n = await loc.count()
            if n == 0:
                return ""
            return (await loc.nth(n - 1).inner_text(timeout=3000)).strip()
        except Exception:  # noqa: BLE001
            return ""

    # -- Schnittstelle ---------------------------------------------------------
    async def oeffnen(self, spiel_id: str, chat_url: str | None = None) -> None:
        self.spiel_id = spiel_id
        self.notaus.pruefen()
        self.page = await self.chrome.neue_seite()
        ziel = chat_url or self.sel["neuer_chat_url"]
        self._log(f"Öffne {'bestehenden Chat ' + chat_url if chat_url else 'neuen Chat'}")
        try:
            await self.page.goto(ziel, wait_until="domcontentloaded", timeout=45000)
        except Exception as ex:  # noqa: BLE001
            raise await self._fehler("fehler", f"Seite {ziel} lädt nicht: {ex.__class__.__name__}")
        await asyncio.sleep(2.0)
        await self._pruefe_login()
        eingabe = await finder.finde(self.page, self.sel.get("eingabe"), timeout=25)
        if eingabe is None:
            await self._pruefe_login()
            text = await finder.seitentext(self.page)
            if finder.treffer(text, self.sel.get("login_texte", [])):
                raise await self._fehler("login", f"Bitte bei {self.sel.get('seite')} neu einloggen")
            raise await self._fehler("fehler", "Eingabefeld nicht gefunden – Selektor in config/selektoren.yaml prüfen")
        # Manche Seiten erlauben anonymes Chatten: Ein sichtbarer
        # „Anmelden“-Knopf heißt trotz Eingabefeld „nicht eingeloggt“.
        if await self._anmelden_sichtbar():
            raise await self._fehler("login", f"Bitte bei {self.sel.get('seite')} neu einloggen")
        self.chat_url = chat_url
        # Modellname aus der Oberfläche notieren (Abschnitt 4.1)
        name_el = await finder.finde(self.page, self.sel.get("modellname"), timeout=3)
        self.modellname_ui = (await finder.text_von(name_el))[:80] or None
        # Websuche einschalten, falls konfiguriert (best effort)
        for schritt in self.sel.get("websuche") or []:
            try:
                el = await finder.finde(self.page, [schritt], timeout=3)
                if el is not None:
                    await el.click(timeout=3000)
                    await asyncio.sleep(0.5)
            except Exception as ex:  # noqa: BLE001
                self._log(f"Websuche konnte nicht eingeschaltet werden: {ex.__class__.__name__}", "warnung")

    async def status_im_tab(self, page: Page) -> str | None:
        """Login-Status in einem VORHANDENEN Tab prüfen – ohne neuen Tab, ohne
        Navigation und ohne Fokuswechsel (stört den Nutzer nicht beim Einloggen).
        Liefert den Modellnamen der Oberfläche oder wirft AdapterFehler."""
        self.page = page
        try:
            if self._login_url() or await self._anmelden_sichtbar():
                raise AdapterFehler("login", f"Bitte bei {self.sel.get('seite')} neu einloggen")
            if await finder.finde(page, self.sel.get("eingabe"), timeout=2) is None:
                raise AdapterFehler("login", f"Bitte bei {self.sel.get('seite')} neu einloggen")
            name_el = await finder.finde(page, self.sel.get("modellname"), timeout=1)
            return (await finder.text_von(name_el))[:80] or None
        finally:
            self.page = None   # der Tab gehört dem Nutzer und wird nicht geschlossen

    async def _einfuegen_und_senden(self, text: str) -> None:
        async with self.chrome.eingabe_lock:
            self.notaus.pruefen()
            await self.page.bring_to_front()
            eingabe = await finder.finde(self.page, self.sel.get("eingabe"), timeout=15)
            if eingabe is None:
                raise await self._fehler("fehler", "Eingabefeld nicht gefunden")
            await eingabe.click(timeout=5000)
            tag = await eingabe.evaluate("e => e.tagName.toLowerCase()")
            if tag == "textarea" or tag == "input":
                await eingabe.fill(text, timeout=10000)
            else:
                await self.page.keyboard.insert_text(text)
            await asyncio.sleep(0.8)
            inhalt = (await finder.text_von(eingabe)) if tag not in ("textarea", "input") else await eingabe.input_value()
            if len(inhalt.strip()) < min(20, len(text.strip())):
                raise await self._fehler("fehler", "Prompt ließ sich nicht ins Eingabefeld einfügen")
            self.notaus.pruefen()
            knopf = await finder.finde(self.page, self.sel.get("senden"), timeout=8)
            if knopf is not None:
                await knopf.click(timeout=5000)
            else:
                await self.page.keyboard.press("Enter")
            await asyncio.sleep(1.0)

    async def senden(self, text: str, timeout_s: float, *, datenblock_erwartet: bool = True) -> str:
        if self.page is None or self.page.is_closed():
            raise AdapterFehler("fehler", "Chat-Tab ist nicht offen")
        stabil = float(self.cfg.e("ablauf.antwort_stabil_sek", 10))
        start = time.monotonic()
        vorher = await self._anzahl_antworten()
        await self._einfuegen_und_senden(text)
        self._log(f"Prompt gesendet ({len(text)} Zeichen)")

        letzter_text = ""
        seit = time.monotonic()
        while True:
            self.notaus.pruefen()
            if time.monotonic() - start > timeout_s:
                limit = await self._limit_gemeldet()
                if limit:
                    raise await self._fehler("limit", f"{self.modell}: Nutzungslimit gemeldet")
                raise await self._fehler("timeout", f"Zeitlimit von {int(timeout_s)} s überschritten")
            if self._login_url():
                raise await self._fehler("login", f"Bitte bei {self.sel.get('seite')} neu einloggen")
            anzahl = await self._anzahl_antworten()
            aktuell = await self._letzte_antwort() if anzahl > vorher else ""
            stopp = await finder.finde(self.page, self.sel.get("stopp"), timeout=0)
            if aktuell != letzter_text:
                letzter_text = aktuell
                seit = time.monotonic()
            elif aktuell and stopp is None and time.monotonic() - seit >= stabil:
                break
            if anzahl <= vorher and time.monotonic() - start > 45:
                limit = await self._limit_gemeldet()
                if limit:
                    raise await self._fehler("limit", f"{self.modell}: Nutzungslimit gemeldet")
            await asyncio.sleep(1.0)

        if self.page.url and self.page.url != self.sel.get("neuer_chat_url"):
            self.chat_url = self.page.url
        self._log(f"Antwort fertig ({len(letzter_text)} Zeichen, {int(time.monotonic() - start)} s)")
        return letzter_text

    async def schliessen(self) -> None:
        if self.page is not None:
            if self.page.url and not self.page.is_closed() and self.page.url != self.sel.get("neuer_chat_url"):
                self.chat_url = self.page.url
            await self.chrome.schliessen(self.page)
        self.page = None
