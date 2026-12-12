"""Papier-Kombis: jede vorgeschlagene Kombi wird mitgeschrieben und abgerechnet – ohne echtes Geld.

So zeigt sich nach einigen Spieltagen, ob Sicherheits-, Value- oder Mutige Kombi
(und die Systemvariante „n − 1 aus n“) im Plus gelandet wären. Es wird nie etwas
bei Tipico gesetzt; die Tipico-Ausführung kennt nur Einzelwetten.

Ablauf: Solange kein Spiel einer Kombi kurz vor dem Anpfiff steht, wird der
Vorschlag eines Tages laufend aktualisiert. Sobald das erste Spiel die Wettgrenze
erreicht, ist die Kombi eingefroren (Quote und Tipps wie zu diesem Zeitpunkt).
Liegen alle Endstände vor, wird sie je 1 € Einsatz abgerechnet.
"""
from __future__ import annotations

import json
from typing import Any, Iterable, Mapping

from . import tipps, zeit
from .db import DB, jetzt_utc


def _beine(row: Mapping[str, Any]) -> list[dict]:
    try:
        return json.loads(row["beine"]) or []
    except (TypeError, ValueError):
        return []


def eingefroren(row: Mapping[str, Any], grenze_min: float) -> bool:
    return any(zeit.minuten_bis(b["anpfiff"]) <= grenze_min for b in _beine(row) if b.get("anpfiff"))


def merken(db: DB, datum: str, kombis: Iterable[Mapping[str, Any]], grenze_min: float) -> int:
    """Aktuelle Kombi-Vorschläge eines Tages speichern bzw. aktualisieren. Liefert die Anzahl Änderungen."""
    aktuell = {k["name"]: k for k in kombis}
    n = 0
    for row in db.alle("SELECT * FROM papier_kombis WHERE datum=?", (datum,)):
        if row["status"] != "offen" or eingefroren(row, grenze_min):
            aktuell.pop(row["name"], None)          # festgeschrieben – nicht mehr anfassen
            continue
        if row["name"] not in aktuell:
            db.ausfuehren("DELETE FROM papier_kombis WHERE id=?", (row["id"],))   # Vorschlag ist entfallen
            n += 1
    for name, k in aktuell.items():
        beine = [{"spiel_id": b["spiel_id"], "heim": b["heim"], "auswaerts": b["auswaerts"], "anpfiff": b.get("anpfiff"),
                  "tipp": b["tipp"], "quote": b["quote"], "wahrscheinlichkeit": b["wahrscheinlichkeit"]}
                 for b in k["beine"]]
        sysk = (k.get("system") or {}).get("k")
        werte = (json.dumps(beine, ensure_ascii=False), k["gesamtquote"], k["wahrscheinlichkeit"], sysk, jetzt_utc())
        alt = db.eine("SELECT id, beine, gesamtquote FROM papier_kombis WHERE datum=? AND name=?", (datum, name))
        if alt:
            if alt["beine"] != werte[0] or alt["gesamtquote"] != werte[1]:
                db.ausfuehren("UPDATE papier_kombis SET beine=?, gesamtquote=?, wahrscheinlichkeit=?, system_k=?, "
                              "aktualisiert=? WHERE id=?", (*werte, alt["id"]))
                n += 1
        else:
            db.ausfuehren("INSERT INTO papier_kombis(datum, name, beine, gesamtquote, wahrscheinlichkeit, system_k, "
                          "aktualisiert, erstellt, status) VALUES(?,?,?,?,?,?,?,?, 'offen')",
                          (datum, name, *werte, jetzt_utc()))
            n += 1
    return n


def abrechnen(db: DB, grenze_min: float = 2.0) -> int:
    """Eingefrorene Papier-Kombis abrechnen, deren Spiele alle beendet sind (je 1 € Einsatz)."""
    n = 0
    for row in db.alle("SELECT * FROM papier_kombis WHERE status='offen'"):
        beine = _beine(row)
        if not beine or not eingefroren(row, grenze_min):
            continue
        ergebnisse = []
        for b in beine:
            s = db.spiel(b["spiel_id"])
            ergebnisse.append(s["ergebnis"] if s else None)
        if any(e is None for e in ergebnisse):
            continue
        richtig = [b["tipp"] == e for b, e in zip(beine, ergebnisse)]
        voll = (float(row["gesamtquote"]) - 1.0) if all(richtig) else -1.0
        gew_sys = None
        if row["system_k"] and len(beine) >= 3:
            aus = tipps.system_auszahlung([float(b["quote"]) for b in beine], int(row["system_k"]), richtig)
            gew_sys = round(aus - 1.0, 2)
        db.ausfuehren("UPDATE papier_kombis SET status=?, treffer=?, gewinn_voll=?, gewinn_system=?, abgerechnet=?, "
                      "ergebnisse=? WHERE id=?",
                      ("gewonnen" if all(richtig) else "verloren", sum(richtig), round(voll, 2), gew_sys, jetzt_utc(),
                       json.dumps(ergebnisse), row["id"]))
        n += 1
    return n


def liste(db: DB, limit: int = 40) -> list[dict]:
    aus = []
    for row in db.alle("SELECT * FROM papier_kombis ORDER BY datum DESC, id DESC LIMIT ?", (limit,)):
        aus.append({**{k: row[k] for k in row if k != "beine"}, "beine": _beine(row),
                    "ergebnisse": json.loads(row["ergebnisse"]) if row.get("ergebnisse") else None})
    return aus


def bilanz(db: DB, *, von: str | None = None, bis: str | None = None) -> dict:
    """Bilanz der abgerechneten Papier-Kombis je Kombi-Art (je 1 € Einsatz)."""
    sql, params = "SELECT * FROM papier_kombis WHERE status IN ('gewonnen','verloren')", []
    if von:
        sql += " AND datum >= ?"
        params.append(von)
    if bis:
        sql += " AND datum <= ?"
        params.append(bis)
    rows = db.alle(sql, params)
    arten: dict[str, dict] = {}
    for r in rows:
        a = arten.setdefault(r["name"], {"name": r["name"], "anzahl": 0, "gewonnen": 0, "gewinn_voll": 0.0,
                                         "system_anzahl": 0, "gewinn_system": 0.0, "erwartet": 0.0})
        a["anzahl"] += 1
        a["gewonnen"] += 1 if r["status"] == "gewonnen" else 0
        a["gewinn_voll"] = round(a["gewinn_voll"] + float(r["gewinn_voll"] or 0), 2)
        a["erwartet"] += float(r["wahrscheinlichkeit"] or 0)
        if r["gewinn_system"] is not None:
            a["system_anzahl"] += 1
            a["gewinn_system"] = round(a["gewinn_system"] + float(r["gewinn_system"]), 2)
    for a in arten.values():
        a["trefferquote"] = a["gewonnen"] / a["anzahl"] if a["anzahl"] else None
        a["erwartete_trefferquote"] = a["erwartet"] / a["anzahl"] if a["anzahl"] else None
        a["rendite_voll"] = a["gewinn_voll"] / a["anzahl"] if a["anzahl"] else None
        a["rendite_system"] = a["gewinn_system"] / a["system_anzahl"] if a["system_anzahl"] else None
        del a["erwartet"]
    offen = db.wert("SELECT COUNT(*) FROM papier_kombis WHERE status='offen'") or 0
    return {"arten": sorted(arten.values(), key=lambda a: a["name"]), "abgerechnet": len(rows), "offen": offen,
            "gewinn_voll": round(sum(a["gewinn_voll"] for a in arten.values()), 2),
            "gewinn_system": round(sum(a["gewinn_system"] for a in arten.values()), 2)}
