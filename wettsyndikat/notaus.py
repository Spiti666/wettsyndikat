"""NOT-AUS: stoppt sofort jede Browser-Aktion, jede Analyse und jeden Zeitplan.

Jede länger laufende Aufgabe wird hier registriert. ``pruefen()`` wird vor
jedem einzelnen Browser-Schritt aufgerufen – besonders unmittelbar vor dem
Klick auf „Wette platzieren".
"""
from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable

log = logging.getLogger(__name__)


class NotAusAktiv(Exception):
    """Wird geworfen, sobald der NOT-AUS gedrückt wurde."""


class NotAus:
    def __init__(self) -> None:
        self._aktiv = False
        self._aufgaben: set[asyncio.Task] = set()
        self._beim_ausloesen: list[Callable[[], Awaitable[None]]] = []
        self.grund: str | None = None

    @property
    def aktiv(self) -> bool:
        return self._aktiv

    def pruefen(self) -> None:
        if self._aktiv:
            raise NotAusAktiv("NOT-AUS aktiv")

    def starte(self, coro, name: str = "") -> asyncio.Task:
        """Startet eine Hintergrundaufgabe, die der NOT-AUS abbrechen kann."""
        if self._aktiv:
            coro.close()
            raise NotAusAktiv("NOT-AUS aktiv")
        task = asyncio.create_task(coro, name=name or None)
        self._aufgaben.add(task)
        task.add_done_callback(self._fertig)
        return task

    def _fertig(self, task: asyncio.Task) -> None:
        self._aufgaben.discard(task)
        if not task.cancelled() and task.exception() and not isinstance(task.exception(), NotAusAktiv):
            log.error("Aufgabe %s endete mit Fehler: %r", task.get_name(), task.exception())

    def bei_ausloesung(self, rueckruf: Callable[[], Awaitable[None]]) -> None:
        self._beim_ausloesen.append(rueckruf)

    @property
    def laufende_aufgaben(self) -> list[str]:
        return sorted(t.get_name() for t in self._aufgaben if not t.done())

    async def ausloesen(self, grund: str = "vom Nutzer gedrückt") -> int:
        """Setzt den NOT-AUS, bricht alle Aufgaben ab und ruft Rückrufe auf
        (z. B. Tabs schließen). Liefert die Zahl abgebrochener Aufgaben."""
        self._aktiv = True
        self.grund = grund
        aktuelle = asyncio.current_task()
        offen = [t for t in self._aufgaben if not t.done() and t is not aktuelle]
        for t in offen:
            t.cancel()
        for rueckruf in self._beim_ausloesen:
            try:
                await asyncio.wait_for(rueckruf(), timeout=10)
            except Exception as ex:  # noqa: BLE001 – NOT-AUS darf nie scheitern
                log.warning("NOT-AUS-Rückruf fehlgeschlagen: %r", ex)
        if offen:
            await asyncio.wait(offen, timeout=10)
        return len(offen)

    def freigeben(self) -> None:
        """Nach dem NOT-AUS: erst nach ausdrücklicher Freigabe weitermachen."""
        self._aktiv = False
        self.grund = None
