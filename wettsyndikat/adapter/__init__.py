"""Austauschbare Adapter pro Modell (Abschnitt 4.4): lokal über die KI-Brücke (Standard), Browser oder offizielle API."""
from __future__ import annotations

from ..browser.chrome import Chrome
from ..config import MODELLE, Konfig
from ..db import DB
from ..notaus import NotAus
from .base import AdapterFehler, Analyst


def erzeuge_adapter(modell: str, cfg: Konfig, chrome: Chrome, db: DB, notaus: NotAus) -> Analyst:
    if modell not in MODELLE:
        raise AdapterFehler("fehler", f"Unbekannter Analyst: {modell}")
    art = str(cfg.e(f"adapter.{modell}", "lokal"))
    if art == "lokal":
        from .lokal import LokalAdapter

        return LokalAdapter(modell, cfg, db, notaus)
    if art == "api":
        from .api import api_adapter

        return api_adapter(modell, cfg, db, notaus)
    from .web import WebChatAdapter

    return WebChatAdapter(modell, cfg, chrome, db, notaus)


__all__ = ["AdapterFehler", "Analyst", "erzeuge_adapter"]
