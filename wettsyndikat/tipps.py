"""Tipps für jedes Spiel und Kombi-Vorschläge – vollständig im Code berechnet.

Neben der strengen Value-Ampel (``ampel.py``) bekommt jedes analysierte Spiel einen
**Prognose-Tipp**: den Ausgang, den die Analysten nach Statistik, Form und Aufstellung
für am wahrscheinlichsten halten. Die Quote ist dabei nur eine Zusatzinformation.

Kombis verknüpfen mehrere Prognose-Tipps verschiedener Spiele. Gesamtquote =
Produkt der Einzelquoten, Trefferwahrscheinlichkeit = Produkt der
Einzelwahrscheinlichkeiten (Annahme: Spiele sind voneinander unabhängig).
"""
from __future__ import annotations

from itertools import combinations
from math import prod
from typing import Any, Iterable, Mapping

from . import rechnung as R

STUFEN = (  # (Mindestwahrscheinlichkeit, Stufe)
    (0.60, "stark"),
    (0.48, "solide"),
    (0.0, "offen"),
)


def stufe(p: float) -> str:
    return next(s for grenze, s in STUFEN if p >= grenze)


def prognose(bew: Mapping[str, Any] | None) -> dict | None:
    """Prognose-Tipp aus einer Bewertung (``ampel.bewerte``). ``None`` ohne Modellzahlen."""
    if not bew:
        return None
    kons = bew.get("konsens")
    basis = "letzte Runde"
    if not kons:
        kons = bew.get("konsens_r1")
        basis = "Runde 1"
    if not kons:
        return None
    tipp = max(R.AUSGAENGE, key=lambda a: float(kons[a]))
    p = float(kons[tipp])
    # Doppelte Chance als Absicherung, wenn der Favorit nicht klar vorn liegt
    sortiert = sorted(R.AUSGAENGE, key=lambda a: float(kons[a]), reverse=True)
    zweit = sortiert[1]
    tq = ((bew.get("tipico") or {}).get("quoten") or {})
    quote = float(tq[tipp]) if tq.get(tipp) else None
    fair = bew.get("fair") or {}
    edge = R.edge(p, quote, float(bew.get("_steuer", 0.0))) if quote else None
    value = bew.get("ampel") == "gruen" and bew.get("empfehlung") == tipp
    tendenzen = [a.get("tendenz") for a in (bew.get("argumente") or {}).values() if a.get("tendenz")]
    einig = bool(tendenzen) and all(t == tipp for t in tendenzen)
    return {
        "tipp": tipp,
        "wahrscheinlichkeit": p,
        "stufe": stufe(p),
        "quote": quote,
        "edge": edge,
        "fair": float(fair[tipp]) if fair.get(tipp) is not None else None,
        "markt_abweichung": (p - float(fair[tipp])) if fair.get(tipp) is not None else None,
        "value": value,
        "einig": einig,
        "basis": basis,
        "doppelte_chance": "".join(sorted({tipp, zweit}, key=R.AUSGAENGE.index)),
        "p_doppelte_chance": p + float(kons[zweit]),
    }


def _kombi(name: str, beschreibung: str, beine: list[dict]) -> dict:
    gesamtquote = prod(b["quote"] for b in beine)
    p = prod(b["wahrscheinlichkeit"] for b in beine)
    return {
        "name": name,
        "beschreibung": beschreibung,
        "beine": beine,
        "gesamtquote": round(gesamtquote, 2),
        "wahrscheinlichkeit": p,
        "edge": p * gesamtquote - 1,
    }


def kombis(spiele: Iterable[Mapping[str, Any]], *, max_beine: int = 4, min_quote: float = 1.15) -> list[dict]:
    """Kombi-Vorschläge aus Spielen mit ``prognose`` (und Tipico-Quote).

    ``spiele``: Einträge mit ``id``, ``heim``, ``auswaerts``, ``anpfiff``, ``prognose``.
    Liefert bis zu drei unterschiedliche Kombis: Sicherheit, Value und Mutig.
    """
    kandidaten = []
    for s in spiele:
        pg = s.get("prognose")
        if not pg or not pg.get("quote") or pg["quote"] < min_quote:
            continue
        kandidaten.append({
            "spiel_id": s["id"], "heim": s["heim"], "auswaerts": s["auswaerts"], "anpfiff": s.get("anpfiff"),
            "liga": s.get("liga"), "tipp": pg["tipp"], "quote": pg["quote"],
            "wahrscheinlichkeit": pg["wahrscheinlichkeit"], "edge": pg.get("edge"), "stufe": pg["stufe"],
        })
    if len(kandidaten) < 2:
        return []

    aus: list[dict] = []
    gesehen: set[tuple] = set()

    def neu(k: dict | None) -> None:
        if not k:
            return
        schluessel = tuple(sorted(b["spiel_id"] for b in k["beine"]))
        if schluessel in gesehen:
            return
        gesehen.add(schluessel)
        aus.append(k)

    # 1. Sicherheits-Kombi: die 2–3 wahrscheinlichsten Tipps, solange die Trefferchance ≥ 30 % bleibt
    nach_p = sorted(kandidaten, key=lambda b: b["wahrscheinlichkeit"], reverse=True)
    beine = nach_p[:2]
    if len(nach_p) >= 3 and prod(b["wahrscheinlichkeit"] for b in nach_p[:3]) >= 0.30:
        beine = nach_p[:3]
    neu(_kombi("Sicherheits-Kombi", "Die wahrscheinlichsten Tipps des Tages.", beine))

    # 2. Value-Kombi: beste Kombination (2–3 Beine) mit dem höchsten erwarteten Wert
    beste = None
    for n in (2, 3):
        for c in combinations(kandidaten, n):
            k = _kombi("Value-Kombi", "Beste Mischung aus Quote und Trefferchance (höchster Erwartungswert).", list(c))
            if beste is None or k["edge"] > beste["edge"]:
                beste = k
    neu(beste)

    # 3. Mutige Kombi: bis zu max_beine Tipps mit Stufe „stark“/„solide“, höhere Gesamtquote
    mutig = [b for b in nach_p if b["stufe"] in ("stark", "solide")][:max_beine]
    if len(mutig) >= 3:
        neu(_kombi("Mutige Kombi", f"{len(mutig)} Tipps mit klarer Tendenz – höhere Quote, mehr Risiko.", mutig))
    elif len(nach_p) >= 4:
        neu(_kombi("Mutige Kombi", "Vier Tipps – höhere Quote, mehr Risiko.", nach_p[:4]))
    return aus
