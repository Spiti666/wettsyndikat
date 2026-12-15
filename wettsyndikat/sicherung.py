"""Tägliche Sicherung der Datenbank (SQLite-Backup-API, auch bei laufender App konsistent).

Die Datenbank liegt nicht auf GitHub – sie ist die einzige Kopie aller Analysen,
Wetten und Auswertungen. Deshalb legt die App einmal am Tag eine Kopie in
``daten/sicherungen`` ab und behält die letzten 14 Tage. Vor jeder Wiederherstellung
sichert sie den aktuellen Stand zusätzlich, damit auch das rückgängig zu machen ist.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import zeit
from .config import DATEN_DIR
from .db import DB

ORDNER = DATEN_DIR / "sicherungen"
NAME = re.compile(r"^wettsyndikat_(\d{4}-\d{2}-\d{2})(_[0-9a-z_-]+)?\.sqlite$")


def _kopieren(quelle: sqlite3.Connection, ziel_pfad: Path) -> None:
    tmp = ziel_pfad.with_suffix(".tmp")
    if tmp.exists():
        tmp.unlink()
    ziel = sqlite3.connect(str(tmp))
    try:
        quelle.backup(ziel)
    finally:
        ziel.close()
    tmp.replace(ziel_pfad)


def sichern(db: DB, *, ordner: Path | None = None, zusatz: str = "", behalten_tage: int = 14) -> dict:
    """Kopie anlegen und alte Tages-Sicherungen über ``behalten_tage`` hinaus löschen."""
    ordner = Path(ordner or ORDNER)
    ordner.mkdir(parents=True, exist_ok=True)
    heute = zeit.heute_lokal()
    name = f"wettsyndikat_{heute.isoformat()}{('_' + zusatz) if zusatz else ''}.sqlite"
    with db._lock:   # noqa: SLF001 – keine Schreibvorgänge während der Kopie
        _kopieren(db.con, ordner / name)
    aufraeumen(ordner, heute, behalten_tage)
    return {"name": name, "groesse": (ordner / name).stat().st_size}


def aufraeumen(ordner: Path, heute: date, behalten_tage: int = 14) -> list[str]:
    grenze = heute - timedelta(days=behalten_tage)
    weg = []
    for d in ordner.glob("wettsyndikat_*.sqlite"):
        m = NAME.match(d.name)
        if m and date.fromisoformat(m.group(1)) < grenze:
            d.unlink()
            weg.append(d.name)
    return weg


def liste(ordner: Path | None = None) -> list[dict]:
    ordner = Path(ordner or ORDNER)
    if not ordner.exists():
        return []
    aus = []
    for d in ordner.glob("wettsyndikat_*.sqlite"):
        m = NAME.match(d.name)
        if not m:
            continue
        st = d.stat()
        aus.append({"name": d.name, "datum": m.group(1), "art": (m.group(2) or "").lstrip("_") or "täglich",
                    "groesse": st.st_size, "zeit": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds"),
                    "geaendert": st.st_mtime})
    aus.sort(key=lambda x: x["geaendert"], reverse=True)
    return aus


def wiederherstellen(db: DB, name: str, *, ordner: Path | None = None) -> dict:
    """Eine Sicherung zurückspielen. Vorher wird der aktuelle Stand als „vor_wiederherstellung“ gesichert."""
    ordner = Path(ordner or ORDNER)
    if not NAME.match(name or "") or not (ordner / name).is_file():
        raise FileNotFoundError(name)
    vorher = sichern(db, ordner=ordner, zusatz="vor_wiederherstellung", behalten_tage=10_000)
    quelle = sqlite3.connect(f"file:{(ordner / name).as_posix()}?mode=ro", uri=True)
    try:
        ok = quelle.execute("PRAGMA integrity_check").fetchone()[0]
        if ok != "ok":
            raise ValueError(f"Sicherung beschädigt: {ok}")
        with db._lock:   # noqa: SLF001
            quelle.backup(db.con)
    finally:
        quelle.close()
    db._migrieren()   # noqa: SLF001 – ältere Sicherungen auf das aktuelle Schema bringen
    db.protokoll("sicherung", f"Datenbank aus {name} wiederhergestellt (vorheriger Stand: {vorher['name']})", stufe="warnung")
    return {"wiederhergestellt": name, "vorher": vorher["name"]}


def taeglich(db: DB, *, ordner: Path | None = None) -> dict | None:
    """Einmal pro Tag sichern (vom Zeitplan aufgerufen)."""
    heute = zeit.heute_lokal().isoformat()
    if db.zustand("sicherung_datum") == heute:
        return None
    erg = sichern(db, ordner=ordner)
    db.setze_zustand("sicherung_datum", heute)
    db.protokoll("sicherung", f"Tägliche Sicherung angelegt: {erg['name']}")
    return erg
