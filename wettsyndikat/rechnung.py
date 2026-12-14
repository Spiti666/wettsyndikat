"""Alle Rechnungen der App – im Code, nicht durch eine KI (Abschnitt 6).

Wahrscheinlichkeiten werden intern als Anteil (0..1) geführt, in Datenblöcken
und in der Oberfläche als Prozent. Ausgänge heißen immer "1", "X", "2".
"""
from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Mapping

AUSGAENGE = ("1", "X", "2")
AUSGANG_NAME = {"1": "Heimsieg", "X": "Unentschieden", "2": "Auswärtssieg"}


# -- 6.1 Faire Marktwahrscheinlichkeit ---------------------------------------
def rohwahrscheinlichkeiten(quoten: Mapping[str, float]) -> dict[str, float]:
    """Rohwahrscheinlichkeit = 1 / Quote."""
    for a in AUSGAENGE:
        q = float(quoten[a])
        if q <= 1.0:
            raise ValueError(f"Ungültige Quote für {a}: {q}")
    return {a: 1.0 / float(quoten[a]) for a in AUSGAENGE}


def marge(quoten: Mapping[str, float]) -> float:
    """Buchmacher-Marge: Summe der Rohwerte minus 1 (z. B. 0.048 = 4,8 %)."""
    return sum(rohwahrscheinlichkeiten(quoten).values()) - 1.0


def faire_wahrscheinlichkeiten(quoten: Mapping[str, float]) -> dict[str, float]:
    """Faire Wahrscheinlichkeit = Rohwert / Summe der Rohwerte."""
    roh = rohwahrscheinlichkeiten(quoten)
    summe = sum(roh.values())
    return {a: roh[a] / summe for a in AUSGAENGE}


def faire_quote(quoten: Mapping[str, float], ausgang: str) -> float:
    """Quote ohne Marge für einen Ausgang (1 / faire Wahrscheinlichkeit)."""
    return 1.0 / faire_wahrscheinlichkeiten(quoten)[ausgang]


# -- 6.2 Konsens, Brier, Streuung --------------------------------------------
def konsens(modell_p: Mapping[str, Mapping[str, float]], gewichte: Mapping[str, float]) -> dict[str, float]:
    """p_Konsens(i) = Σ w_m · p_m(i). ``modell_p`` in Anteilen (0..1)."""
    summe_w = sum(float(gewichte[m]) for m in modell_p)
    if summe_w <= 0:
        raise ValueError("Gewichte ergeben 0")
    return {
        a: sum(float(gewichte[m]) * float(modell_p[m][a]) for m in modell_p) / summe_w
        for a in AUSGAENGE
    }


def streuung(modell_p: Mapping[str, Mapping[str, float]]) -> dict[str, float]:
    """Höchste minus niedrigste Wahrscheinlichkeit je Ausgang (Anteil)."""
    return {
        a: max(float(p[a]) for p in modell_p.values()) - min(float(p[a]) for p in modell_p.values())
        for a in AUSGAENGE
    }


def brier(p: Mapping[str, float], ergebnis: str) -> float:
    """Summe über die drei Ausgänge von (p − o)², o = 1 für den eingetretenen."""
    if ergebnis not in AUSGAENGE:
        raise ValueError(f"Ungültiges Ergebnis: {ergebnis}")
    return sum((float(p[a]) - (1.0 if a == ergebnis else 0.0)) ** 2 for a in AUSGAENGE)


def brier_gewichte(brier_mittel: Mapping[str, float]) -> dict[str, float]:
    """Gewicht proportional zu 1 / Brier-Score, skaliert auf Summe 1."""
    inv = {m: 1.0 / max(float(b), 1e-9) for m, b in brier_mittel.items()}
    s = sum(inv.values())
    return {m: v / s for m, v in inv.items()}


# -- 6.3 Edge und Mindestquote -------------------------------------------------
def effektive_quote(quote: float, wettsteuer: float = 0.0) -> float:
    """Quote nach Abzug einer Wettsteuer auf den Einsatz (0 = keine Steuer)."""
    return float(quote) * (1.0 - float(wettsteuer))


def edge(p: float, quote: float, wettsteuer: float = 0.0) -> float:
    """Edge = Konsens-Wahrscheinlichkeit × Tipico-Quote − 1."""
    return float(p) * effektive_quote(quote, wettsteuer) - 1.0


def aufrunden_2(x: float) -> float:
    """Immer auf zwei Nachkommastellen AUFrunden (robust gegen Float-Rauschen)."""
    d = Decimal(repr(x)).quantize(Decimal("0.0000001"), rounding=ROUND_HALF_UP)
    return float(math.ceil(d * 100) / Decimal(100))


def mindestquote(p: float, min_edge: float, wettsteuer: float = 0.0) -> float:
    """Mindestquote = (1 + MIN_EDGE) / p_Konsens, aufgerundet auf 2 Stellen.

    Bei einer Wettsteuer wird die nötige Brutto-Quote entsprechend höher.
    """
    if p <= 0:
        raise ValueError("Wahrscheinlichkeit muss > 0 sein")
    roh = (1.0 + float(min_edge)) / float(p)
    if wettsteuer:
        roh = roh / (1.0 - float(wettsteuer))
    return aufrunden_2(roh)


# -- 8.1 CLV ------------------------------------------------------------------
def clv(erhaltene_quote: float, faire_schlussquote: float) -> float:
    """CLV = erhaltene Quote / faire Schlussquote − 1."""
    return float(erhaltene_quote) / float(faire_schlussquote) - 1.0


# -- Hilfen -------------------------------------------------------------------
def prozent_zu_anteil(p: Mapping[str, float]) -> dict[str, float]:
    return {a: float(p[a]) / 100.0 for a in AUSGAENGE}


def runden(x: float, stellen: int = 1) -> float:
    """Kaufmännisch runden (5 wird aufgerundet) – für die Anzeige."""
    q = Decimal(1).scaleb(-stellen)
    # erst Float-Rauschen entfernen (0,0535 wird intern zu 5,34999… %)
    geglaettet = round(float(x), 9)
    return float(Decimal(repr(geglaettet)).quantize(q, rounding=ROUND_HALF_UP))


def prozent_text(anteil: float | None, stellen: int = 1) -> str:
    """0.0535 -> '5,4 %' (deutsche Schreibweise)."""
    if anteil is None:
        return "–"
    wert = runden(float(anteil) * 100.0, stellen)
    return f"{wert:.{stellen}f}".replace(".", ",") + " %"


def gewinn(einsatz: float, quote: float, gewonnen: bool) -> float:
    """Netto-Ergebnis einer Wette (Gewinn positiv, Verlust negativ)."""
    return round(float(einsatz) * (float(quote) - 1.0), 2) if gewonnen else -round(float(einsatz), 2)


def mittel(werte: Iterable[float]) -> float | None:
    w = [float(x) for x in werte if x is not None]
    return sum(w) / len(w) if w else None


def rps(p: Mapping[str, float], ergebnis: str) -> float:
    """Ranked Probability Score für 1/X/2 (geordnet: X liegt zwischen 1 und 2). 0 = perfekt.

    Bestraft eine Fehleinschätzung weniger, wenn sie „nah dran“ war (1 getippt, X gekommen),
    als bei einem Fehler über zwei Stufen (1 getippt, 2 gekommen). Nach ProphitBet
    (src/core/metrics/probabilities.py, MIT-Lizenz)."""
    kum_p = kum_o = 0.0
    summe = 0.0
    for a in AUSGAENGE[:-1]:
        kum_p += float(p[a])
        kum_o += 1.0 if a == ergebnis else 0.0
        summe += (kum_p - kum_o) ** 2
    return summe / (len(AUSGAENGE) - 1)
