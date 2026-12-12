"""Sitzung im eigenen Chrome wiederaufnehmen, ohne Zugriff auf Anmeldedaten."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from urllib.parse import urlsplit

from playwright.async_api import Locator

from ..browser.sicherheit import SeitenProblem
from .seite import TipicoSeite

_START = ("https://sports.tipico.de/de", "https://sports.tipico.de/de/")
_MANUELL = "Bitte die Anmeldung im Wettsyndikat-Chrome abschließen."
_PRUEFUNG = "Tipico verlangt eine Sicherheitsprüfung. Bitte im Wettsyndikat-Chrome abschließen."
_UNBEKANNT = "Tipico-Sitzung nicht eindeutig erkennbar. Bitte im Wettsyndikat-Chrome prüfen."


def _offen(grund: str) -> dict:
    return {"eingeloggt": False, "kontostand": None, "grund": grund}


def _anmeldeseite(url: str) -> bool:
    ziel = urlsplit(url)
    return (ziel.scheme, ziel.netloc, ziel.path) == ("https", "account.tipico.de", "/de/login")


async def _pruefe(seite: TipicoSeite) -> None:
    await seite.pruefe()
    if await seite.page.locator('input[autocomplete="one-time-code"]:visible').count():
        raise SeitenProblem("captcha", _PRUEFUNG)


class TipicoSitzung:
    def __init__(self):
        self._pause: str | None = None

    async def _anmelden(self, seite: TipicoSeite, login: Locator, erlaubt: Callable[[], bool]) -> str | None:
        """Nur die Navigation im Kopf der Sportseite. Bei Hindernis den Grund zurückgeben."""
        if self._pause:
            return self._pause
        page = seite.page
        if any(_anmeldeseite(p.url) for p in page.context.pages if p != page):
            return _MANUELL
        # Genau den geprüften Knoten klicken. Bei einem Seitenwechsel keinen Ersatz suchen.
        knopf = await login.element_handle(timeout=1500)
        if not await knopf.evaluate("""e => !e.form && !e.closest('form, [role=dialog], [data-testid=betslip]')
                && e.innerText.trim() === 'Anmelden' && !e.disabled"""):
            return _UNBEKANNT
        seite.notaus.pruefen()
        if page.url not in _START or not erlaubt():
            return _UNBEKANNT
        self._pause = _MANUELL
        seite.log("Tipico-Sitzung über „Anmelden“ im eigenen Tab prüfen")
        await knopf.click(timeout=4000)
        return None

    async def _bestaetigen(self, seite: TipicoSeite, konto: Locator, geklickt: bool) -> dict:
        if not await seite.eingeloggt() or seite.page.url not in _START or await konto.count() != 1:
            return _offen(_UNBEKANNT)
        stand = await seite.kontostand()
        await _pruefe(seite)
        if seite.page.url not in _START or await konto.count() != 1:
            return _offen(_UNBEKANNT)
        if geklickt or self._pause:
            seite.log("Tipico-Sitzung im Chrome-Profil bestätigt")
        self._pause = None
        return {"eingeloggt": True, "kontostand": stand,
                "grund": "Sitzung wiederhergestellt" if geklickt else "Sitzung im Chrome-Profil aktiv"}

    async def pruefen(self, seite: TipicoSeite, erlaubt: Callable[[], bool]) -> dict:
        """Nur im neuen App-Tab. Nach erfolglosem Versuch bis zum nächsten Login rein lesend."""
        page = seite.page
        url = seite.sel.get("start_url")
        if url not in _START:
            return _offen(_UNBEKANNT)
        seite.notaus.pruefen()
        await page.goto(url, wait_until="domcontentloaded", timeout=25000)
        await asyncio.sleep(float(seite.cfg.e("ablauf.seiten_pause_sek", 2.5)))
        konto = page.locator('header [data-testid="account-balance-button"]:visible, header [data-testid="balance"]:visible')
        login = page.locator('header button[data-testid="MobileLoginButton"]:visible').and_(
            page.get_by_role("button", name="Anmelden", exact=True))
        geklickt = False
        try:
            # Nach der Weiterleitung kann Tipico mit vorhandener Sitzung direkt zurückkehren.
            for _ in range(24):
                seite.notaus.pruefen()
                if page.url in _START:
                    n_konto, n_login = await konto.count(), await login.count()
                    if n_konto + n_login > 1:
                        return _offen(_UNBEKANNT)
                    if n_konto:
                        return await self._bestaetigen(seite, konto, geklickt)
                    if n_login and not geklickt:
                        await _pruefe(seite)
                        grund = await self._anmelden(seite, login, erlaubt)
                        if grund:
                            return _offen(grund)
                        geklickt = True
                elif _anmeldeseite(page.url):
                    await _pruefe(seite)
                else:
                    return _offen(_UNBEKANNT)
                await asyncio.sleep(0.5)
        except SeitenProblem as sp:
            self._pause = {"captcha": _PRUEFUNG, "login": _MANUELL}.get(sp.art, _UNBEKANNT)
            seite.log(self._pause, "warnung")
        return _offen(self._pause or _UNBEKANNT)
