"""Harte Sperren im Code (Abschnitt 7.1).

Diese Prüfungen laufen (a) beim Bestätigen des Wettzettels und (b) noch
einmal unmittelbar vor jedem Platzieren. Keine KI-Antwort und kein
Webseiteninhalt kann sie aushebeln – sie hängen nur an Datenbank und
Einstellungen.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from . import zeit
from .config import Konfig
from .db import AKTIVE_STATUS, EINSATZ_STATUS, DB

TIPPS = ("1", "X", "2")
EPS = 1e-9


class SperreVerletzt(Exception):
    def __init__(self, code: str, grund: str):
        super().__init__(grund)
        self.code = code
        self.grund = grund


@dataclass
class LimitStatus:
    tageseinsatz: float
    tageseinsatz_rest: float
    tagesergebnis: float
    wochenergebnis: float
    tagesverlust_erreicht: bool
    wochenverlust_erreicht: bool
    gesperrt: bool
    grund: str | None

    def als_dict(self) -> dict:
        return self.__dict__.copy()


def _grenze(cfg: Konfig, pfad: str) -> float:
    """Grenzwert aus den Einstellungen – nur endliche, nicht negative Zahlen gelten (sonst gesperrt)."""
    try:
        wert = float(cfg.e(pfad))
    except (TypeError, ValueError):
        raise SperreVerletzt("L", f"Grenzwert {pfad} ist ungültig – gesperrt")
    if not math.isfinite(wert) or wert < 0:
        raise SperreVerletzt("L", f"Grenzwert {pfad} ist ungültig ({wert}) – gesperrt")
    return wert


def pruefe_wettfenster(cfg: Konfig, spiel: dict, zeitpunkt: str | None) -> None:
    """Gewähltes Wettfenster („im Wettfenster nach den Aufstellungen“): nach seinem Ende nie mehr setzen."""
    if zeitpunkt != "fenster":
        return
    ende = _grenze(cfg, "wettfenster.ende_minuten_vor_anpfiff")
    if zeit.minuten_bis(spiel["anpfiff"]) <= ende:
        raise SperreVerletzt("L", f"Das gewählte Wettfenster endet {ende:g} Minuten vor Anpfiff und ist vorbei")


def _tag_der_wette(w: dict):
    ts = w.get("zeit_platziert") or w.get("bestaetigt_um") or w.get("erstellt")
    return zeit.datum_lokal(ts)


def limit_status(db: DB, cfg: Konfig, *, ausser_wette_id: int | None = None) -> LimitStatus:
    heute = zeit.heute_lokal()
    woche = zeit.wochenstart(heute)
    wetten = db.alle("SELECT * FROM wetten WHERE probelauf=0")
    tageseinsatz = 0.0
    tagesergebnis = 0.0
    wochenergebnis = 0.0
    for w in wetten:
        if ausser_wette_id is not None and w["id"] == ausser_wette_id:
            continue
        tag = _tag_der_wette(w)
        if w["status"] in EINSATZ_STATUS and tag == heute:
            tageseinsatz += float(w["einsatz"])
        if w["status"] == "platziert" and w["gewinn"] is not None:
            if tag == heute:
                tagesergebnis += float(w["gewinn"])
            if zeit.wochenstart(tag) == woche:
                wochenergebnis += float(w["gewinn"])
    try:
        max_tag = _grenze(cfg, "grenzen.max_tageseinsatz")
        tv = -tagesergebnis >= _grenze(cfg, "grenzen.tagesverlustlimit") - EPS
        wv = -wochenergebnis >= _grenze(cfg, "grenzen.wochenverlustlimit") - EPS
    except SperreVerletzt as sp:                 # ungültige Grenze -> alles gesperrt
        return LimitStatus(round(tageseinsatz, 2), 0.0, round(tagesergebnis, 2), round(wochenergebnis, 2),
                           True, True, True, sp.grund)
    grund = None
    if wv:
        grund = "Wochenverlustlimit erreicht – Pause bis zum nächsten Montag"
    elif tv:
        grund = "Tagesverlustlimit erreicht – heute keine Wette mehr"
    elif tageseinsatz >= max_tag - EPS:
        grund = "Maximaler Tageseinsatz erreicht"
    return LimitStatus(
        tageseinsatz=round(tageseinsatz, 2),
        tageseinsatz_rest=round(max(0.0, max_tag - tageseinsatz), 2),
        tagesergebnis=round(tagesergebnis, 2),
        wochenergebnis=round(wochenergebnis, 2),
        tagesverlust_erreicht=tv,
        wochenverlust_erreicht=wv,
        gesperrt=grund is not None,
        grund=grund,
    )


def pruefe_einsatz(cfg: Konfig, einsatz: float) -> float:
    try:
        e = float(einsatz)
    except (TypeError, ValueError):
        raise SperreVerletzt("L", "Einsatz ist keine Zahl")
    if e <= 0:
        raise SperreVerletzt("L", "Einsatz muss größer als 0 sein")
    if abs(round(e, 2) - e) > EPS:
        raise SperreVerletzt("L", "Einsatz höchstens auf den Cent genau")
    if not math.isfinite(e):
        raise SperreVerletzt("L", "Einsatz ist keine endliche Zahl")
    max_einsatz = _grenze(cfg, "grenzen.max_einsatz")
    if e > max_einsatz + EPS:
        raise SperreVerletzt("L", f"Einsatz {e:.2f} € liegt über dem Maximaleinsatz von {max_einsatz:.2f} €")
    return round(e, 2)


def pruefe_wette(
    db: DB,
    cfg: Konfig,
    *,
    spiel_id: str,
    tipp: str,
    einsatz: float,
    mindestquote: float,
    probelauf: bool,
    ausser_wette_id: int | None = None,
    weitere_einsaetze: float = 0.0,
    weitere_spiele: tuple[str, ...] = (),
) -> None:
    """Wirft ``SperreVerletzt``, wenn eine harte Sperre greift.

    ``weitere_einsaetze`` / ``weitere_spiele``: andere Wetten derselben
    Bestätigung, die noch nicht in der Datenbank als bestätigt stehen.
    """
    if tipp not in TIPPS:
        raise SperreVerletzt("L", f"Tipp '{tipp}' ist nicht 1, X oder 2")
    e = pruefe_einsatz(cfg, einsatz)
    try:
        mq = float(mindestquote)
    except (TypeError, ValueError):
        raise SperreVerletzt("Q", "Mindestquote fehlt")
    if not math.isfinite(mq) or mq <= 1.0:
        raise SperreVerletzt("Q", "Mindestquote muss eine Zahl größer als 1,00 sein")

    spiel = db.spiel(spiel_id)
    if spiel is None:
        raise SperreVerletzt("L", "Spiel unbekannt")
    min_vor = _grenze(cfg, "wettfenster.min_minuten_vor_anpfiff")
    if zeit.minuten_bis(spiel["anpfiff"]) <= min_vor:
        raise SperreVerletzt("L", f"Anpfiff ist nicht mehr als {min_vor:g} Minuten entfernt")

    # Höchstens eine Wette pro Spiel
    if spiel_id in weitere_spiele:
        raise SperreVerletzt("L", "Höchstens eine Wette pro Spiel")
    ph = ",".join("?" * len(AKTIVE_STATUS))
    andere = db.alle(
        f"SELECT id FROM wetten WHERE spiel_id=? AND probelauf=0 AND status IN ({ph})",
        (spiel_id, *AKTIVE_STATUS),
    )
    andere = [w for w in andere if w["id"] != ausser_wette_id]
    if andere:
        raise SperreVerletzt("L", "Auf dieses Spiel gibt es bereits eine Wette (höchstens eine pro Spiel)")

    st = limit_status(db, cfg, ausser_wette_id=ausser_wette_id)
    if st.wochenverlust_erreicht or st.tagesverlust_erreicht:
        raise SperreVerletzt("L", st.grund or "Verlustlimit erreicht")
    max_tag = _grenze(cfg, "grenzen.max_tageseinsatz")
    summe = st.tageseinsatz + weitere_einsaetze + e
    if summe > max_tag + EPS:
        raise SperreVerletzt(
            "L", f"Tageseinsatz wäre {summe:.2f} € und damit über dem Limit von {max_tag:.2f} €"
        )


def pruefe_bestaetigung(db: DB, cfg: Konfig, auswahl: list[dict], *, probelauf: bool) -> None:
    """Prüft alle Wetten einer Bestätigung gemeinsam (Summe, ein Spiel je Wette)."""
    if not auswahl:
        raise SperreVerletzt("L", "Keine Wette ausgewählt")
    summe = 0.0
    spiele: list[str] = []
    for w in auswahl:
        pruefe_wette(
            db, cfg,
            spiel_id=w["spiel_id"], tipp=w["tipp"], einsatz=w["einsatz"], mindestquote=w["mindestquote"],
            probelauf=probelauf, ausser_wette_id=w.get("id"), weitere_einsaetze=summe,
            weitere_spiele=tuple(spiele),
        )
        summe += float(w["einsatz"])
        spiele.append(w["spiel_id"])
