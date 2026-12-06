"""Elemente über Rolle und sichtbaren Text finden (Abschnitt 4.3).

Die Strategien kommen aus ``config/selektoren.yaml``. Es gewinnt das erste
sichtbare Element der ersten passenden Strategie.
"""
from __future__ import annotations

import asyncio
import re
import time
from typing import Any, Iterable

from playwright.async_api import Locator


def text_oder_regex(wert: str):
    wert = str(wert)
    if wert.startswith("re:"):
        return re.compile(wert[3:], re.I)
    return wert


def muster(wert: str) -> re.Pattern:
    wert = str(wert)
    if wert.startswith("re:"):
        return re.compile(wert[3:], re.I)
    return re.compile(re.escape(wert), re.I)


def treffer(text: str, liste: Iterable[str]) -> str | None:
    """Erstes Muster aus ``liste``, das im Text vorkommt (oder None)."""
    for m in liste or []:
        if muster(m).search(text or ""):
            return str(m)
    return None


def locator(scope: Any, s: dict) -> Locator:
    if "rolle" in s:
        kw = {}
        if s.get("name"):
            kw["name"] = text_oder_regex(s["name"])
        return scope.get_by_role(s["rolle"], **kw)
    if "text" in s:
        return scope.get_by_text(text_oder_regex(s["text"]))
    if "label" in s:
        return scope.get_by_label(text_oder_regex(s["label"]))
    if "placeholder" in s:
        return scope.get_by_placeholder(text_oder_regex(s["placeholder"]))
    if "testid" in s:
        return scope.get_by_test_id(str(s["testid"]))
    if "css" in s:
        return scope.locator(str(s["css"]))
    raise ValueError(f"Unbekannte Selektor-Strategie: {s}")


async def _sichtbare(loc: Locator, letzte: bool) -> Locator | None:
    try:
        n = await loc.count()
    except Exception:  # noqa: BLE001
        return None
    reihenfolge = range(n - 1, -1, -1) if letzte else range(n)
    for i in reihenfolge:
        el = loc.nth(i)
        try:
            if await el.is_visible():
                return el
        except Exception:  # noqa: BLE001
            continue
    return None


async def finde(scope: Any, strategien: list[dict] | None, *, timeout: float = 5.0,
                letzte: bool = False) -> Locator | None:
    """Sucht bis ``timeout`` Sekunden nach einem sichtbaren Element."""
    if not strategien:
        return None
    ende = time.monotonic() + max(0.0, timeout)
    while True:
        for s in strategien:
            try:
                el = await _sichtbare(locator(scope, s), letzte)
            except ValueError:
                raise
            except Exception:  # noqa: BLE001
                el = None
            if el is not None:
                return el
        if time.monotonic() >= ende:
            return None
        await asyncio.sleep(0.25)


async def alle_sichtbaren(scope: Any, strategien: list[dict] | None) -> list[Locator]:
    """Alle sichtbaren Elemente der ersten Strategie, die überhaupt etwas findet."""
    for s in strategien or []:
        loc = locator(scope, s)
        try:
            n = await loc.count()
        except Exception:  # noqa: BLE001
            continue
        sichtbar = []
        for i in range(n):
            try:
                if await loc.nth(i).is_visible():
                    sichtbar.append(loc.nth(i))
            except Exception:  # noqa: BLE001
                pass
        if sichtbar:
            return sichtbar
    return []


async def text_von(el: Locator | None) -> str:
    if el is None:
        return ""
    try:
        return (await el.inner_text(timeout=3000)).strip()
    except Exception:  # noqa: BLE001
        try:
            return ((await el.text_content(timeout=3000)) or "").strip()
        except Exception:  # noqa: BLE001
            return ""


async def seitentext(page) -> str:
    try:
        return await page.evaluate("() => document.body ? document.body.innerText : ''")
    except Exception:  # noqa: BLE001
        return ""
