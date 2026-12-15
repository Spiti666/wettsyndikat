"""Elo-Stärke der Teams über mehrere Spielzeiten (Daten: football-data.co.uk).

Die Tabelle der laufenden Saison sagt am Saisonanfang wenig. Elo trägt die Stärke
über die Spielzeiten weiter: Jedes Ergebnis verschiebt die Wertung beider Teams,
deutliche Siege etwas mehr. Zwischen zwei Spielzeiten rückt jede Wertung um ein
Drittel zum Ligaschnitt zurück, Aufsteiger beginnen etwas unter dem Schnitt.

Aus der Elo-Differenz (inklusive Heimvorteil) wird mit einem geordneten Logit-Modell
P(1), P(X), P(2). Seine drei Parameter werden an den früheren Spielen derselben Liga
angepasst – im Historischen Check immer nur an Spielen vor der jeweiligen Saison.
"""
from __future__ import annotations

import math
from typing import Iterable, Mapping

START = 1500.0
AUFSTEIGER = -60.0      # Neulinge starten so weit unter dem Ligaschnitt
K = 22.0
HEIMVORTEIL = 60.0
RUECKSETZEN = 1 / 3      # Anteil, um den eine Wertung zwischen Spielzeiten zum Schnitt zurückrückt
STANDARD_PARAMETER = {"schwelle_2": -0.35, "schwelle_x": 0.55, "skala": 0.0075}


def _sigmoid(x: float) -> float:
    if x < -40:
        return 0.0
    if x > 40:
        return 1.0
    return 1.0 / (1.0 + math.exp(-x))


def wahrscheinlichkeiten(differenz: float, par: Mapping[str, float] | None = None) -> dict[str, float]:
    """Geordnetes Logit: z = Skala · Differenz; P(2) = σ(θ₂ − z), P(2 oder X) = σ(θₓ − z)."""
    par = par or STANDARD_PARAMETER
    z = float(par["skala"]) * differenz
    p2 = _sigmoid(par["schwelle_2"] - z)
    p2x = _sigmoid(par["schwelle_x"] - z)
    p2x = max(p2x, p2 + 1e-6)
    return {"1": max(1e-6, 1 - p2x), "X": max(1e-6, p2x - p2), "2": max(1e-6, p2)}


def _log_likelihood(daten: list[tuple[float, str]], par: Mapping[str, float]) -> float:
    return sum(math.log(wahrscheinlichkeiten(d, par)[e]) for d, e in daten)


def anpassen(daten: Iterable[tuple[float, str]], start: Mapping[str, float] | None = None) -> dict[str, float]:
    """Parameter (θ₂, θₓ, Skala) per Koordinatensuche an (Differenz, Ergebnis)-Paare anpassen."""
    daten = list(daten)
    par = dict(start or STANDARD_PARAMETER)
    if len(daten) < 150:
        return par
    beste = _log_likelihood(daten, par)
    schritte = {"schwelle_2": 0.2, "schwelle_x": 0.2, "skala": 0.002}
    for _ in range(60):
        verbessert = False
        for k in par:
            for richtung in (1, -1):
                neu = dict(par)
                neu[k] = par[k] + richtung * schritte[k]
                if neu["schwelle_x"] <= neu["schwelle_2"] or neu["skala"] <= 0:
                    continue
                ll = _log_likelihood(daten, neu)
                if ll > beste + 1e-9:
                    par, beste, verbessert = neu, ll, True
        if not verbessert:
            schritte = {k: v / 2 for k, v in schritte.items()}
            if schritte["skala"] < 1e-5:
                break
    return {k: round(v, 5) for k, v in par.items()}


def _saison_wechsel(wertung: dict[str, float]) -> None:
    if not wertung:
        return
    mittel = sum(wertung.values()) / len(wertung)
    for t in wertung:
        wertung[t] = wertung[t] - RUECKSETZEN * (wertung[t] - mittel)


def _neues_team(wertung: dict[str, float], erste_saison: bool) -> float:
    if erste_saison or not wertung:
        return START
    return sum(wertung.values()) / len(wertung) + AUFSTEIGER


def durchlaufen(saisons: Mapping[str, list[dict]]) -> tuple[dict[str, float], list[dict]]:
    """Elo über alle Spielzeiten (älteste zuerst).

    Gibt (Wertung nach dem letzten Spiel, Spiele mit ``elo_diff`` vor dem Anpfiff) zurück.
    ``elo_diff`` = Heim − Gast + Heimvorteil."""
    wertung: dict[str, float] = {}
    aus = []
    for i, saison in enumerate(sorted(saisons)):
        if i:
            _saison_wechsel(wertung)
        for sp in sorted(saisons[saison], key=lambda z: z["datum"]):
            h, g = sp["heim"], sp["gast"]
            for t in (h, g):
                if t not in wertung:
                    wertung[t] = _neues_team(wertung, i == 0)
            diff = wertung[h] - wertung[g] + HEIMVORTEIL
            aus.append({**sp, "saison": saison, "elo_heim": wertung[h], "elo_gast": wertung[g], "elo_diff": diff})
            erwartet = 1 / (1 + 10 ** (-diff / 400))
            tatsaechlich = {"1": 1.0, "X": 0.5, "2": 0.0}[sp["ergebnis"]]
            tordiff = abs(sp["tore_heim"] - sp["tore_gast"])
            faktor = 1.0 if tordiff <= 1 else (1.5 if tordiff == 2 else (11 + tordiff) / 8)
            delta = K * faktor * (tatsaechlich - erwartet)
            wertung[h] += delta
            wertung[g] -= delta
    return wertung, aus


def mit_wahrscheinlichkeiten(saisons: Mapping[str, list[dict]]) -> list[dict]:
    """Jedes Spiel mit ``p_elo`` – die Parameter stammen nur aus Spielzeiten davor (ohne Blick in die Zukunft)."""
    _, spiele = durchlaufen(saisons)
    aus = []
    for saison in sorted({s["saison"] for s in spiele}):
        frueher = [(s["elo_diff"], s["ergebnis"]) for s in spiele if s["saison"] < saison]
        par = anpassen(frueher)
        for s in spiele:
            if s["saison"] == saison:
                aus.append({**s, "p_elo": wahrscheinlichkeiten(s["elo_diff"], par)})
    return aus


def stand(saisons: Mapping[str, list[dict]]) -> dict | None:
    """Aktuelle Wertung aller Teams und an allen Spielen angepasste Parameter."""
    if not saisons:
        return None
    wertung, spiele = durchlaufen(saisons)
    if not spiele:
        return None
    par = anpassen([(s["elo_diff"], s["ergebnis"]) for s in spiele])
    letzte = max(saisons)
    aktuelle = {s["heim"] for s in saisons[letzte]} | {s["gast"] for s in saisons[letzte]}
    return {"wertung": {t: round(w, 1) for t, w in wertung.items() if t in aktuelle},
            "parameter": par, "spiele": len(spiele), "heimvorteil": HEIMVORTEIL}


def mischen(p_tore: Mapping[str, float], p_elo: Mapping[str, float], w_elo: float) -> dict[str, float]:
    w = max(0.0, min(1.0, float(w_elo)))
    return {a: (1 - w) * float(p_tore[a]) + w * float(p_elo[a]) for a in ("1", "X", "2")}


def elo_anteil(spiele_saison: int, basis: float) -> float:
    """Elo-Anteil im Statistikmodell: am Saisonanfang höher, weil die Tabelle dann wenig sagt."""
    frueh = 8.0 / (max(0, spiele_saison) + 8.0)
    return round(min(0.75, max(float(basis), frueh)), 3)
