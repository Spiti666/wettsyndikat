"""Gemeinsame Schnittstelle aller Analysten-Adapter."""
from __future__ import annotations

from abc import ABC, abstractmethod


class AdapterFehler(Exception):
    """Fehler beim Senden oder Auslesen.

    art: timeout | login | limit | captcha | fehler
    """

    def __init__(self, art: str, grund: str):
        super().__init__(grund)
        self.art = art
        self.grund = grund


class Analyst(ABC):
    """Ein Chat mit einem Modell für genau ein Spiel (Abschnitt 4.1)."""

    art = "basis"

    def __init__(self, modell: str):
        self.modell = modell
        self.spiel_id: str | None = None
        self.chat_url: str | None = None
        self.modellname_ui: str | None = None

    @abstractmethod
    async def oeffnen(self, spiel_id: str, chat_url: str | None = None) -> None:
        """Neuen Chat öffnen (chat_url=None) oder den bestehenden Chat dieses
        Spiels wieder aufnehmen. Arbeitet nie in fremden alten Chats."""

    @abstractmethod
    async def senden(self, text: str, timeout_s: float, *, datenblock_erwartet: bool = True) -> str:
        """Prompt senden und die vollständige Antwort zurückgeben."""

    async def schliessen(self) -> None:
        """Tab schließen (der Chat selbst bleibt erhalten, nichts wird gelöscht)."""
