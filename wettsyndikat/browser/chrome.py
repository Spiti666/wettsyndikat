"""Verbindung zum eigenen, eingeloggten Chrome des Nutzers (Abschnitt 1.2).

Die App verbindet sich über CDP mit dem eigenen Profil von
``chrome_starten.bat``. Bei Verbindungsverlust darf sie unter Windows
genau dieses vorhandene Profil erneut öffnen. Passwörter,
Cookies oder Zahlungsdaten liest oder speichert die App nicht.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path

from playwright.async_api import Browser, BrowserContext, Page, async_playwright

from ..config import SCREENSHOT_DIR, Konfig
from ..notaus import NotAus

log = logging.getLogger(__name__)

ANLEITUNG = (
    "Chrome ist nicht mit der App verbunden. So geht's: 1. Doppelklick auf "
    "„chrome_starten.bat“ im App-Ordner. 2. Im neuen Chrome-Fenster bei claude.ai, "
    "gemini.google.com und tipico.de einloggen (nur beim ersten Mal). "
    "3. Fenster offen lassen und hier auf „Verbinden“ klicken."
)


class ChromeNichtVerbunden(Exception):
    pass


class Chrome:
    def __init__(self, cfg: Konfig, notaus: NotAus):
        self.cfg = cfg
        self.notaus = notaus
        self._pw = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self._eigene: set[Page] = set()
        self._verbinde_lock = asyncio.Lock()
        self._start_ab = 0.0
        # Nur ein Tab tippt gleichzeitig: Fokus und Tastatureingaben sind pro
        # Fenster, deshalb wird das Einfügen von Prompts serialisiert.
        self.eingabe_lock = asyncio.Lock()
        self.letzter_fehler: str | None = None
        notaus.bei_ausloesung(self.alle_eigenen_schliessen)

    @property
    def verbunden(self) -> bool:
        return self.browser is not None and self.browser.is_connected()

    async def wiederverbinden(self) -> bool:
        """Nur das bekannte lokale App-Profil starten, nie ein fremdes Profil übernehmen."""
        self.notaus.pruefen()
        if await self.verbinden():
            return True
        if (os.name != "nt" or self.cfg.e("chrome.cdp_url") != "http://127.0.0.1:9222"
                or time.monotonic() < self._start_ab or not os.getenv("LOCALAPPDATA")):
            return False
        profil = Path(os.environ["LOCALAPPDATA"]) / "Wettsyndikat" / "ChromeProfil"
        exe = next((p for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
                    if os.getenv(key) and (p := Path(os.environ[key]) / "Google/Chrome/Application/chrome.exe").is_file()), None)
        if not exe or not profil.is_dir():
            return False
        self._start_ab = time.monotonic() + 120
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", 9222), timeout=2)
        except ConnectionRefusedError:
            pass
        except OSError:
            return False
        else:
            writer.close()
            return False  # Port belegt, Chrome startet noch oder ein anderer Dienst antwortet.
        self.notaus.pruefen()
        log.info("Öffne das vorhandene Wettsyndikat-Chrome-Profil erneut")
        subprocess.Popen([str(exe), "--remote-debugging-port=9222", f"--user-data-dir={profil}",
                          "--no-first-run", "--no-default-browser-check", "--start-minimized", "about:blank"])
        await asyncio.sleep(3)
        self.notaus.pruefen()
        return await self.verbinden()

    async def verbinden(self) -> bool:
        async with self._verbinde_lock:
            if self.verbunden:
                return True
            url = str(self.cfg.e("chrome.cdp_url", "http://127.0.0.1:9222"))
            try:
                if self._pw is None:
                    self._pw = await async_playwright().start()
                self.browser = await self._pw.chromium.connect_over_cdp(url, timeout=8000)
                if not self.browser.contexts:
                    raise ChromeNichtVerbunden("Kein Chrome-Profil gefunden")
                self.context = self.browser.contexts[0]
                self.letzter_fehler = None
                log.info("Mit Chrome verbunden (%s)", url)
                return True
            except Exception as ex:  # noqa: BLE001
                self.browser = None
                self.context = None
                self.letzter_fehler = f"{type(ex).__name__}: {str(ex).splitlines()[0][:200]}"
                log.warning("Chrome-Verbindung fehlgeschlagen: %s", self.letzter_fehler)
                if self._pw is not None:
                    try:
                        await self._pw.stop()
                    except Exception:  # noqa: BLE001
                        pass
                    self._pw = None
                return False

    async def sicher_verbunden(self) -> BrowserContext:
        if not self.verbunden and not await self.verbinden():
            raise ChromeNichtVerbunden(ANLEITUNG)
        assert self.context is not None
        return self.context

    async def neue_seite(self, desktop: bool = True, hintergrund: bool = False) -> Page:
        """Öffnet einen neuen Tab im Nutzer-Chrome (nie alte Tabs übernehmen). ``desktop``: feste
        Desktop-Breite, damit Seiten wie Tipico nicht in die mobile Ansicht (eingeklappter Wettschein) fallen.
        ``hintergrund``: Tab öffnet, ohne nach vorn zu kommen (für Abfragen nebenbei, z. B. Frühquoten)."""
        self.notaus.pruefen()
        ctx = await self.sicher_verbunden()
        page = await self._hintergrund_tab(ctx) if hintergrund else None
        if page is None:
            page = await ctx.new_page()
        if desktop:
            try:
                await page.set_viewport_size({"width": 1400, "height": 1000})
            except Exception:  # noqa: BLE001
                pass
        self._eigene.add(page)
        page.on("close", lambda p: self._eigene.discard(p))
        return page

    async def _hintergrund_tab(self, ctx: BrowserContext) -> Page | None:
        """Neuer Tab per CDP mit ``background: true`` – Chrome holt ihn nicht in den Vordergrund.
        Klappt das nicht, gibt es ``None`` und der Aufrufer öffnet einen normalen Tab."""
        sitzung = None
        try:
            sitzung = await self.browser.new_browser_cdp_session()
            vorher = set(ctx.pages)
            ziel = (await sitzung.send("Target.createTarget", {"url": "about:blank", "background": True}))["targetId"]
            for _ in range(50):                      # bis zu 10 s, bis Playwright den Tab kennt
                for page in ctx.pages:
                    if page in vorher or page in self._eigene or page.is_closed():
                        continue
                    s2 = await ctx.new_cdp_session(page)
                    try:
                        info = (await s2.send("Target.getTargetInfo"))["targetInfo"]
                    finally:
                        await s2.detach()
                    if info.get("targetId") == ziel:
                        return page
                await asyncio.sleep(0.2)
            await sitzung.send("Target.closeTarget", {"targetId": ziel})   # nicht zuordenbar: wieder schließen
            return None
        except Exception as ex:  # noqa: BLE001
            log.info("Hintergrund-Tab nicht möglich (%s) – normaler Tab", ex)
            return None
        finally:
            if sitzung is not None:
                try:
                    await sitzung.detach()
                except Exception:  # noqa: BLE001
                    pass

    def vorhandener_tab(self, host: str) -> Page | None:
        """Ein bereits offener Tab des Nutzers für diese Seite (oder None)."""
        if not self.context:
            return None
        for page in self.context.pages:
            if page in self._eigene or page.is_closed():
                continue
            if host and host in (page.url or ""):
                return page
        return None

    async def schliessen(self, page: Page | None) -> None:
        if page is None:
            return
        self._eigene.discard(page)
        try:
            if not page.is_closed():
                await page.close()
        except Exception:  # noqa: BLE001
            pass

    async def alle_eigenen_schliessen(self) -> None:
        """NOT-AUS: schließt alle Tabs, die die App geöffnet hat."""
        for page in list(self._eigene):
            await self.schliessen(page)

    @property
    def offene_tabs(self) -> int:
        return len([p for p in self._eigene if not p.is_closed()])

    async def browser_schliessen(self) -> bool:
        """NOT-AUS: das Wettsyndikat-Chrome (eigenes Profil am Debug-Port) schließen.
        Das normale Chrome des Nutzers ist ein anderer Prozess und bleibt offen."""
        if not self.verbunden and not await self.verbinden():
            return False
        try:
            cdp = await self.browser.new_browser_cdp_session()
            await cdp.send("Browser.close")
            return True
        except Exception as ex:  # noqa: BLE001
            log.warning("Chrome ließ sich nicht schließen: %r", ex)
            return False
        finally:
            self.browser = None
            self.context = None

    async def trennen(self) -> None:
        await self.alle_eigenen_schliessen()
        try:
            if self._pw is not None:
                await self._pw.stop()
        except Exception:  # noqa: BLE001
            pass
        self._pw = None
        self.browser = None
        self.context = None


async def screenshot(page: Page, name: str) -> str | None:
    """Speichert einen Screenshot unter daten/screenshots/ und liefert den
    relativen Pfad (für die Oberfläche)."""
    try:
        tag = datetime.now().strftime("%Y%m%d")
        ordner = SCREENSHOT_DIR / tag
        ordner.mkdir(parents=True, exist_ok=True)
        sauber = re.sub(r"[^A-Za-z0-9_-]+", "_", name)[:60]
        datei = ordner / f"{datetime.now().strftime('%H%M%S_%f')[:-3]}_{sauber}.png"
        await page.screenshot(path=str(datei), full_page=False, timeout=15000)
        return str(Path(tag) / datei.name).replace("\\", "/")
    except Exception as ex:  # noqa: BLE001
        log.warning("Screenshot fehlgeschlagen: %r", ex)
        return None
