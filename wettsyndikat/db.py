"""Lokale SQLite-Datenbank – Logbuch, Runden, Quoten, Wetten, Protokoll.

Alles bleibt auf dem Rechner des Nutzers (Abschnitt 1.1 „Betrieb").
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS spiele (
    id TEXT PRIMARY KEY,
    datum TEXT NOT NULL,
    liga TEXT NOT NULL,
    heim TEXT NOT NULL,
    auswaerts TEXT NOT NULL,
    anpfiff TEXT NOT NULL,
    fotmob_url TEXT,
    ausgewaehlt INTEGER NOT NULL DEFAULT 1,
    reihenfolge INTEGER NOT NULL DEFAULT 0,
    kaltstart INTEGER NOT NULL DEFAULT 0,
    advocatus TEXT,
    analyse_status TEXT NOT NULL DEFAULT 'neu',
    aufstellungen_offiziell INTEGER NOT NULL DEFAULT 0,
    aufstellungen_zeit TEXT,
    r1_mit_aufstellung INTEGER NOT NULL DEFAULT 0,
    ergebnis TEXT,
    tore_heim INTEGER,
    tore_auswaerts INTEGER,
    schluss_q1 REAL, schluss_qx REAL, schluss_q2 REAL,
    schluss_anbieter TEXT,
    schluss_zeit TEXT,
    hinweis TEXT,
    erstellt TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quoten (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    spiel_id TEXT NOT NULL,
    art TEXT NOT NULL,            -- referenz | tipico
    anbieter TEXT,
    quelle TEXT,
    q1 REAL, qx REAL, q2 REAL,
    zeit TEXT NOT NULL,
    anlass TEXT                   -- analyse | update | schluss | manuell | ausfuehrung
);
CREATE INDEX IF NOT EXISTS ix_quoten_spiel ON quoten(spiel_id, art, zeit);
CREATE TABLE IF NOT EXISTS datenpakete (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    spiel_id TEXT NOT NULL,
    art TEXT NOT NULL,            -- paket | update
    text TEXT NOT NULL,
    json TEXT,
    zeit TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    spiel_id TEXT NOT NULL,
    modell TEXT NOT NULL,
    url TEXT,
    modellname_ui TEXT,
    adapter TEXT,
    erstellt TEXT NOT NULL,
    UNIQUE(spiel_id, modell)
);
CREATE TABLE IF NOT EXISTS runden (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    spiel_id TEXT NOT NULL,
    modell TEXT NOT NULL,
    runde TEXT NOT NULL,          -- 1 | 2 | 3 | 4 | 1+4 | 2+3 | archiv:<id>:<runde>
    prompt TEXT,
    antwort TEXT,
    datenblock TEXT,
    gueltig INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,         -- laeuft | fertig | fehlgeschlagen
    fehler TEXT,
    nachgefragt INTEGER NOT NULL DEFAULT 0,
    nachfrage_antwort TEXT,
    start TEXT,
    ende TEXT,
    UNIQUE(spiel_id, modell, runde)
);
CREATE TABLE IF NOT EXISTS bewertungen (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    spiel_id TEXT NOT NULL,
    zeit TEXT NOT NULL,
    json TEXT NOT NULL,
    ampel TEXT NOT NULL,
    code TEXT,
    grund TEXT,
    empfehlung TEXT,
    mindestquote REAL,
    bester_edge REAL,
    bester_tipp TEXT
);
CREATE INDEX IF NOT EXISTS ix_bew_spiel ON bewertungen(spiel_id, id);
CREATE TABLE IF NOT EXISTS wetten (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    spiel_id TEXT NOT NULL,
    tipp TEXT NOT NULL,
    einsatz REAL NOT NULL,
    mindestquote REAL NOT NULL,
    mindestquote_empfohlen REAL,
    zeitpunkt TEXT NOT NULL DEFAULT 'sofort',
    uebersteuert INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    grund TEXT,
    probelauf INTEGER NOT NULL DEFAULT 1,
    wett_id TEXT,
    quote_erhalten REAL,
    quote_gelesen REAL,
    zeit_platziert TEXT,
    screenshot_vor TEXT,
    screenshot_nach TEXT,
    erstellt TEXT NOT NULL,
    bestaetigt_um TEXT,
    ergebnis TEXT,
    gewinn REAL,
    clv REAL,
    automatisch INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_wetten_spiel ON wetten(spiel_id, status);
CREATE TABLE IF NOT EXISTS protokoll (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zeit TEXT NOT NULL,
    bereich TEXT NOT NULL,
    spiel_id TEXT,
    wette_id INTEGER,
    stufe TEXT NOT NULL DEFAULT 'info',
    nachricht TEXT NOT NULL,
    screenshot TEXT
);
CREATE INDEX IF NOT EXISTS ix_prot_zeit ON protokoll(id);
CREATE TABLE IF NOT EXISTS papier_kombis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    datum TEXT NOT NULL,
    name TEXT NOT NULL,
    beine TEXT NOT NULL,          -- JSON: Spiele, Tipps, Quoten und Wahrscheinlichkeiten
    gesamtquote REAL,
    wahrscheinlichkeit REAL,
    system_k INTEGER,             -- Systemvariante „k aus n“ (ab drei Spielen)
    status TEXT NOT NULL DEFAULT 'offen',   -- offen | gewonnen | verloren
    treffer INTEGER,
    ergebnisse TEXT,
    gewinn_voll REAL,             -- je 1 € Einsatz
    gewinn_system REAL,
    erstellt TEXT NOT NULL,
    aktualisiert TEXT,
    abgerechnet TEXT,
    UNIQUE(datum, name)
);
CREATE TABLE IF NOT EXISTS zustand (
    schluessel TEXT PRIMARY KEY,
    wert TEXT
);
"""

# Status, die als „Wette auf dieses Spiel existiert" zählen (eine pro Spiel)
# „vorbereitung“: Wettschein wird vorbereitet (noch kein Klick). „laeuft“: Altstatus früherer Versionen (mehrdeutig).
AKTIVE_STATUS = ("bestaetigt", "wartet_fenster", "vorbereitung", "laeuft", "uebermittlung", "platziert", "unklar", "rueckfrage")
# Status, deren Einsatz zum Tageseinsatz zählt
EINSATZ_STATUS = ("bestaetigt", "wartet_fenster", "vorbereitung", "laeuft", "uebermittlung", "platziert", "unklar", "rueckfrage")


def jetzt_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, pfad: Path | str):
        self.pfad = str(pfad)
        if self.pfad != ":memory:":
            Path(self.pfad).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.con = sqlite3.connect(self.pfad, check_same_thread=False, isolation_level=None)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA foreign_keys=ON")
        self.con.executescript(SCHEMA)
        self._migrieren()

    def _migrieren(self) -> None:
        """Spalten nachrüsten, die ältere Datenbanken noch nicht haben."""
        spalten = {r["name"] for r in self.con.execute("PRAGMA table_info(wetten)")}
        if "automatisch" not in spalten:
            self.con.execute("ALTER TABLE wetten ADD COLUMN automatisch INTEGER NOT NULL DEFAULT 0")

    # -- Grundfunktionen ---------------------------------------------------
    def ausfuehren(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self._lock:
            cur = self.con.execute(sql, tuple(params))
            return cur.lastrowid

    def alle(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.con.execute(sql, tuple(params)).fetchall()]

    def eine(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        with self._lock:
            r = self.con.execute(sql, tuple(params)).fetchone()
            return dict(r) if r else None

    def wert(self, sql: str, params: Iterable[Any] = ()) -> Any:
        with self._lock:
            r = self.con.execute(sql, tuple(params)).fetchone()
            return r[0] if r else None

    def transaktion(self):
        """Kontextmanager für atomare Prüf-und-Schreib-Vorgänge."""
        db = self

        class _T:
            def __enter__(self_inner):
                db._lock.acquire()
                db.con.execute("BEGIN IMMEDIATE")
                return db

            def __exit__(self_inner, typ, wert, tb):
                try:
                    db.con.execute("ROLLBACK" if typ else "COMMIT")
                finally:
                    db._lock.release()
                return False

        return _T()

    # -- Zustand (Schlüssel/Wert) -----------------------------------------
    def zustand(self, schluessel: str, standard: Any = None) -> Any:
        w = self.wert("SELECT wert FROM zustand WHERE schluessel=?", (schluessel,))
        if w is None:
            return standard
        try:
            return json.loads(w)
        except (TypeError, ValueError):
            return w

    def setze_zustand(self, schluessel: str, wert: Any) -> None:
        self.ausfuehren(
            "INSERT INTO zustand(schluessel, wert) VALUES(?, ?) "
            "ON CONFLICT(schluessel) DO UPDATE SET wert=excluded.wert",
            (schluessel, json.dumps(wert, ensure_ascii=False)),
        )

    # -- Protokoll ---------------------------------------------------------
    def protokoll(self, bereich: str, nachricht: str, *, stufe: str = "info", spiel_id: str | None = None,
                  wette_id: int | None = None, screenshot: str | None = None) -> int:
        return self.ausfuehren(
            "INSERT INTO protokoll(zeit, bereich, spiel_id, wette_id, stufe, nachricht, screenshot) "
            "VALUES(?,?,?,?,?,?,?)",
            (jetzt_utc(), bereich, spiel_id, wette_id, stufe, nachricht, screenshot),
        )

    # -- Spiele ------------------------------------------------------------
    def spiel(self, spiel_id: str) -> dict | None:
        return self.eine("SELECT * FROM spiele WHERE id=?", (spiel_id,))

    def spiele_am(self, datum: str) -> list[dict]:
        return self.alle("SELECT * FROM spiele WHERE datum=? ORDER BY anpfiff, reihenfolge, id", (datum,))

    def setze_spiel(self, spiel_id: str, **felder: Any) -> None:
        if not felder:
            return
        teile = ", ".join(f"{k}=?" for k in felder)
        self.ausfuehren(f"UPDATE spiele SET {teile} WHERE id=?", (*felder.values(), spiel_id))

    # -- Quoten --------------------------------------------------------------
    def speichere_quoten(self, spiel_id: str, art: str, quoten: dict, *, anbieter: str | None,
                         quelle: str | None, anlass: str, zeit: str | None = None) -> None:
        self.ausfuehren(
            "INSERT INTO quoten(spiel_id, art, anbieter, quelle, q1, qx, q2, zeit, anlass) VALUES(?,?,?,?,?,?,?,?,?)",
            (spiel_id, art, anbieter, quelle, quoten["1"], quoten["X"], quoten["2"], zeit or jetzt_utc(), anlass),
        )

    def letzte_quoten(self, spiel_id: str, art: str) -> dict | None:
        return self.eine(
            "SELECT * FROM quoten WHERE spiel_id=? AND art=? ORDER BY zeit DESC, id DESC LIMIT 1", (spiel_id, art)
        )

    def erste_quoten(self, spiel_id: str, art: str) -> dict | None:
        return self.eine(
            "SELECT * FROM quoten WHERE spiel_id=? AND art=? ORDER BY zeit ASC, id ASC LIMIT 1", (spiel_id, art)
        )

    # -- Runden --------------------------------------------------------------
    def runde(self, spiel_id: str, modell: str, runde: str) -> dict | None:
        return self.eine("SELECT * FROM runden WHERE spiel_id=? AND modell=? AND runde=?", (spiel_id, modell, runde))

    def runden_von(self, spiel_id: str) -> list[dict]:
        return self.alle("SELECT * FROM runden WHERE spiel_id=? AND runde NOT LIKE 'archiv:%' ORDER BY id", (spiel_id,))

    def schreibe_runde(self, spiel_id: str, modell: str, runde: str, **felder: Any) -> None:
        vorhanden = self.runde(spiel_id, modell, runde)
        if vorhanden is None:
            felder.setdefault("status", "laeuft")
            spalten = ["spiel_id", "modell", "runde", *felder.keys()]
            self.ausfuehren(
                f"INSERT INTO runden({', '.join(spalten)}) VALUES({', '.join('?' * len(spalten))})",
                (spiel_id, modell, runde, *felder.values()),
            )
        elif felder:
            teile = ", ".join(f"{k}=?" for k in felder)
            self.ausfuehren(f"UPDATE runden SET {teile} WHERE id=?", (*felder.values(), vorhanden["id"]))

    # -- Chats ----------------------------------------------------------------
    def chat(self, spiel_id: str, modell: str) -> dict | None:
        return self.eine("SELECT * FROM chats WHERE spiel_id=? AND modell=?", (spiel_id, modell))

    def setze_chat(self, spiel_id: str, modell: str, **felder: Any) -> None:
        if self.chat(spiel_id, modell) is None:
            self.ausfuehren(
                "INSERT INTO chats(spiel_id, modell, erstellt) VALUES(?,?,?)", (spiel_id, modell, jetzt_utc())
            )
        if felder:
            teile = ", ".join(f"{k}=?" for k in felder)
            self.ausfuehren(f"UPDATE chats SET {teile} WHERE spiel_id=? AND modell=?", (*felder.values(), spiel_id, modell))

    # -- Bewertungen ---------------------------------------------------------
    def speichere_bewertung(self, spiel_id: str, bew: dict) -> None:
        self.ausfuehren(
            "INSERT INTO bewertungen(spiel_id, zeit, json, ampel, code, grund, empfehlung, mindestquote, bester_edge, bester_tipp)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                spiel_id, jetzt_utc(), json.dumps(bew, ensure_ascii=False), bew["ampel"], bew.get("code"),
                bew.get("grund"), bew.get("empfehlung"), bew.get("mindestquote"), bew.get("bester_edge"),
                bew.get("bester_tipp"),
            ),
        )

    def letzte_bewertung(self, spiel_id: str) -> dict | None:
        r = self.eine("SELECT * FROM bewertungen WHERE spiel_id=? ORDER BY id DESC LIMIT 1", (spiel_id,))
        if r:
            r["daten"] = json.loads(r["json"])
        return r

    # -- Wetten ---------------------------------------------------------------
    def wette(self, wette_id: int) -> dict | None:
        return self.eine("SELECT * FROM wetten WHERE id=?", (wette_id,))

    def setze_wette(self, wette_id: int, **felder: Any) -> None:
        if not felder:
            return
        teile = ", ".join(f"{k}=?" for k in felder)
        self.ausfuehren(f"UPDATE wetten SET {teile} WHERE id=?", (*felder.values(), wette_id))

    def wetten_mit_status(self, *status: str) -> list[dict]:
        ph = ",".join("?" * len(status))
        return self.alle(f"SELECT * FROM wetten WHERE status IN ({ph}) ORDER BY id", status)
