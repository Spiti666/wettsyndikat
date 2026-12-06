"""Zeit-Hilfen. Intern wird mit UTC gerechnet, angezeigt in Europe/Berlin."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Callable
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Berlin")

# In Tests austauschbar
_uhr: Callable[[], datetime] = lambda: datetime.now(timezone.utc)


def setze_uhr(funktion: Callable[[], datetime] | None) -> None:
    global _uhr
    _uhr = funktion or (lambda: datetime.now(timezone.utc))


def jetzt() -> datetime:
    return _uhr()


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def lokal(dt: datetime) -> datetime:
    return dt.astimezone(TZ)


def heute_lokal() -> date:
    return lokal(jetzt()).date()


def datum_lokal(dt: datetime | str) -> date:
    if isinstance(dt, str):
        dt = parse(dt)
    return lokal(dt).date()


def wochenstart(d: date) -> date:
    """Montag der Woche (Wochenverlustlimit: Pause bis zum nächsten Montag)."""
    return d - timedelta(days=d.weekday())


def minuten_bis(dt: datetime | str) -> float:
    if isinstance(dt, str):
        dt = parse(dt)
    return (dt - jetzt()).total_seconds() / 60.0


def uhrzeit_text(dt: datetime | str | None) -> str:
    if not dt:
        return "–"
    if isinstance(dt, str):
        dt = parse(dt)
    return lokal(dt).strftime("%d.%m. %H:%M")
