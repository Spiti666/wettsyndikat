"""Logbuch, CSV-Export und Auswertung (Abschnitt 8).

Jedes analysierte Spiel bekommt einen Eintrag, auch ohne Wette – nur so lässt
sich später sagen, ob das System etwas kann.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import date, timedelta

from . import rechnung as R
from . import zeit
from .config import MODELLE, Konfig
from .db import DB

# Das Exportformat behält die Spalten älterer Spieltage.
CSV_MODELLE = ("Claude", "GPT", "Gemini")


def _p(d: dict | None, a: str) -> float | None:
    if not d:
        return None
    v = d.get(a)
    return float(v) if v is not None else None


def _quoten(row: dict | None) -> dict | None:
    if not row or row.get("q1") is None:
        return None
    return {"1": row["q1"], "X": row["qx"], "2": row["q2"], "zeit": row["zeit"], "anbieter": row.get("anbieter")}


def logbuch(db: DB, *, von: str | None = None, bis: str | None = None) -> list[dict]:
    """Ein Eintrag pro analysiertem Spiel mit allen Feldern aus Abschnitt 8.1."""
    sql = "SELECT * FROM spiele WHERE analyse_status != 'neu'"
    params: list = []
    if von:
        sql += " AND datum >= ?"
        params.append(von)
    if bis:
        sql += " AND datum <= ?"
        params.append(bis)
    sql += " ORDER BY anpfiff DESC"
    eintraege = []
    for s in db.alle(sql, params):
        sid = s["id"]
        bew = db.letzte_bewertung(sid)
        bd = bew["daten"] if bew else {}
        chats = {c["modell"]: c for c in db.alle("SELECT * FROM chats WHERE spiel_id=?", (sid,))}
        modelle = (*MODELLE, "GPT") if "GPT" in (bd.get("modelle_r1") or {}) else MODELLE
        wetten = db.alle("SELECT * FROM wetten WHERE spiel_id=? AND probelauf=0 AND status IN "
                         "('platziert','unklar','nicht_platziert','laeuft','vorbereitung','uebermittlung','wartet_fenster','rueckfrage','bestaetigt') "
                         "ORDER BY id", (sid,))
        platziert = [w for w in wetten if w["status"] == "platziert"]
        wette = platziert[-1] if platziert else None
        if wette:
            entscheidung = "übersteuert" if wette["uebersteuert"] else "gesetzt"
        else:
            entscheidung = "nicht gesetzt"
        schluss = None
        if s["schluss_q1"] is not None:
            sq = {"1": s["schluss_q1"], "X": s["schluss_qx"], "2": s["schluss_q2"]}
            fair = R.faire_wahrscheinlichkeiten(sq)
            schluss = {"quoten": sq, "fair": fair, "anbieter": s["schluss_anbieter"], "zeit": s["schluss_zeit"]}
        schatten = None
        if not wette and bd.get("schatten"):
            sch = bd["schatten"]
            schatten = {**sch}
            if schluss:
                schatten["clv"] = R.clv(sch["quote"], 1 / schluss["fair"][sch["tipp"]])
            if s["ergebnis"]:
                schatten["gewonnen"] = sch["tipp"] == s["ergebnis"]
                schatten["ergebnis_1e"] = R.gewinn(1.0, sch["quote"], schatten["gewonnen"])
        eintraege.append({
            "spiel_id": sid,
            "datum": s["datum"],
            "liga": s["liga"],
            "paarung": f"{s['heim']} – {s['auswaerts']}",
            "heim": s["heim"],
            "auswaerts": s["auswaerts"],
            "anpfiff": s["anpfiff"],
            "kaltstart": bool(s["kaltstart"]),
            "analyse_status": s["analyse_status"],
            "referenz": _quoten(db.erste_quoten(sid, "referenz")),
            "tipico": _quoten(db.erste_quoten(sid, "tipico")),
            "modelle_r1": bd.get("modelle_r1") or {},
            "modelle_letzte": bd.get("modelle_letzte") or {},
            "modellnamen": {m: (chats.get(m) or {}).get("modellname_ui") for m in modelle},
            "chat_urls": {m: (chats.get(m) or {}).get("url") for m in modelle},
            "konsens": bd.get("konsens"),
            "konsens_r1": bd.get("konsens_r1"),
            "streuung": bd.get("streuung"),
            "edge": bd.get("edge"),
            "ampel": bew["ampel"] if bew else None,
            "code": bew["code"] if bew else None,
            "grund": bew["grund"] if bew else None,
            "empfehlung": bd.get("empfehlung"),
            "entscheidung": entscheidung,
            "wette": wette,
            "wetten": wetten,
            "schatten": schatten,
            "schluss": schluss,
            "clv": wette["clv"] if wette else None,
            "ergebnis": s["ergebnis"],
            "endstand": f"{s['tore_heim']}:{s['tore_auswaerts']}" if s["tore_heim"] is not None else None,
            "gewinn": wette["gewinn"] if wette else None,
        })
    return eintraege


def _z(x, stellen=2) -> str:
    if x is None or x == "":
        return ""
    if isinstance(x, float):
        return f"{x:.{stellen}f}".replace(".", ",")
    return str(x)


def csv_export(eintraege: list[dict]) -> str:
    """CSV mit Semikolon und Dezimalkomma (öffnet direkt in deutschem Excel)."""
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    kopf = ["Datum", "Liga", "Paarung", "Anpfiff", "Kaltstart",
            "Ref 1", "Ref X", "Ref 2", "Ref Anbieter", "Ref Uhrzeit", "Tipico 1", "Tipico X", "Tipico 2", "Tipico Uhrzeit"]
    for m in CSV_MODELLE:
        kopf += [f"{m} R1 1", f"{m} R1 X", f"{m} R1 2", f"{m} letzte 1", f"{m} letzte X", f"{m} letzte 2",
                 f"{m} Modell (Oberfläche)", f"{m} Chat"]
    kopf += ["Konsens 1", "Konsens X", "Konsens 2", "Streuung 1", "Streuung X", "Streuung 2",
             "Edge 1", "Edge X", "Edge 2", "Ampel", "Code", "Grund", "Empfehlung", "Entscheidung",
             "Tipp", "Einsatz", "Quote erhalten", "Wett-ID", "Screenshot vor", "Screenshot nach",
             "Schattenwette Tipp", "Schattenwette Quote", "Schlussquote fair 1", "Schlussquote fair X", "Schlussquote fair 2",
             "CLV", "Endstand", "Ergebnis", "Gewinn/Verlust"]
    w.writerow(kopf)
    for e in eintraege:
        ref, tip, wt = e["referenz"] or {}, e["tipico"] or {}, e["wette"] or {}
        z = [e["datum"], e["liga"], e["paarung"], zeit.uhrzeit_text(e["anpfiff"]), "ja" if e["kaltstart"] else "nein",
             _z(ref.get("1")), _z(ref.get("X")), _z(ref.get("2")), ref.get("anbieter") or "", zeit.uhrzeit_text(ref.get("zeit")) if ref else "",
             _z(tip.get("1")), _z(tip.get("X")), _z(tip.get("2")), zeit.uhrzeit_text(tip.get("zeit")) if tip else ""]
        for m in CSV_MODELLE:
            r1, rl = e["modelle_r1"].get(m) or {}, e["modelle_letzte"].get(m) or {}
            z += [_z(r1.get("1"), 1), _z(r1.get("X"), 1), _z(r1.get("2"), 1),
                  _z(rl.get("1"), 1), _z(rl.get("X"), 1), _z(rl.get("2"), 1),
                  e["modellnamen"].get(m) or "", e["chat_urls"].get(m) or ""]
        k, st, ed = e["konsens"] or {}, e["streuung"] or {}, e["edge"] or {}
        z += [_z(_mal100(k.get(a)), 1) for a in R.AUSGAENGE]
        z += [_z(_mal100(st.get(a)), 1) for a in R.AUSGAENGE]
        z += [_z(_mal100(ed.get(a)), 1) for a in R.AUSGAENGE]
        z += [e["ampel"] or "", e["code"] or "", e["grund"] or "", e["empfehlung"] or "", e["entscheidung"],
              wt.get("tipp", ""), _z(wt.get("einsatz")), _z(wt.get("quote_erhalten")), wt.get("wett_id") or "",
              wt.get("screenshot_vor") or "", wt.get("screenshot_nach") or ""]
        sch = e["schatten"] or {}
        z += [sch.get("tipp", ""), _z(sch.get("quote"))]
        sf = (e["schluss"] or {}).get("fair") or {}
        z += [_z(_mal100(sf.get(a)), 1) for a in R.AUSGAENGE]
        z += [_z(_mal100(e["clv"]), 1), e["endstand"] or "", e["ergebnis"] or "", _z(e["gewinn"])]
        w.writerow(z)
    return "﻿" + puffer.getvalue()


def _mal100(x):
    return None if x is None else float(x) * 100


def _brier_aus(p: dict | None, ergebnis: str, prozent: bool) -> float | None:
    if not p or ergebnis not in R.AUSGAENGE:
        return None
    try:
        anteile = {a: float(p[a]) / (100.0 if prozent else 1.0) for a in R.AUSGAENGE}
    except (KeyError, TypeError):
        return None
    s = sum(anteile.values()) or 1
    return R.brier({a: v / s for a, v in anteile.items()}, ergebnis)


def auswertung(db: DB, cfg: Konfig, *, von: str | None = None, bis: str | None = None) -> dict:
    eintraege = logbuch(db, von=von, bis=bis)
    mit_erg = [e for e in eintraege if e["ergebnis"]]

    # 1. CLV aller (echten) Wetten
    wetten = [e["wette"] for e in eintraege if e["wette"]]
    clvs = [w["clv"] for w in wetten if w.get("clv") is not None]

    # 2. Brier je Modell und Konsens (letzte Runde); 4. Debatten-Check (Runde 1)
    brier_letzte = {m: [] for m in MODELLE}
    brier_r1 = {m: [] for m in MODELLE}
    brier_kons, brier_kons_r1 = [], []
    for e in mit_erg:
        for m in MODELLE:
            b = _brier_aus(e["modelle_letzte"].get(m), e["ergebnis"], True)
            if b is not None:
                brier_letzte[m].append(b)
            b1 = _brier_aus(e["modelle_r1"].get(m), e["ergebnis"], True)
            if b1 is not None:
                brier_r1[m].append(b1)
        bk = _brier_aus(e["konsens"], e["ergebnis"], False)
        if bk is not None:
            brier_kons.append(bk)
        bk1 = _brier_aus(e["konsens_r1"], e["ergebnis"], False)
        if bk1 is not None:
            brier_kons_r1.append(bk1)

    # 3. Unentschieden-Check
    x_vorhersage = [e["konsens"]["X"] for e in mit_erg if e["konsens"]]
    x_anteil = (sum(1 for e in mit_erg if e["ergebnis"] == "X") / len(mit_erg)) if mit_erg else None

    # 5. Filter-Check: Schattenwetten vs. gesetzte Wetten
    schatten = [e["schatten"] for e in eintraege if e["schatten"]]
    sch_erg = [s for s in schatten if "gewonnen" in s]

    def gruppe(ws: list[dict]) -> dict:
        abg = [w for w in ws if w.get("gewinn") is not None]
        einsatz = sum(float(w["einsatz"]) for w in abg)
        gv = sum(float(w["gewinn"]) for w in abg)
        return {
            "anzahl": len(ws), "abgerechnet": len(abg),
            "trefferquote": (sum(1 for w in abg if w["gewinn"] > 0) / len(abg)) if abg else None,
            "clv": R.mittel(w.get("clv") for w in ws if w.get("clv") is not None),
            "gewinn": round(gv, 2), "einsatz": round(einsatz, 2), "rendite": (gv / einsatz) if einsatz else None,
        }

    gesetzt = gruppe(wetten)
    filter_check = {
        "gesetzt": gesetzt,
        "schatten": {
            "anzahl": len(schatten), "abgerechnet": len(sch_erg),
            "trefferquote": (sum(1 for s in sch_erg if s["gewonnen"]) / len(sch_erg)) if sch_erg else None,
            "clv": R.mittel(s.get("clv") for s in schatten if s.get("clv") is not None),
            "gewinn_je_1e": round(sum(s["ergebnis_1e"] for s in sch_erg), 2) if sch_erg else 0.0,
            "rendite": (sum(s["ergebnis_1e"] for s in sch_erg) / len(sch_erg)) if sch_erg else None,
        },
    }
    # 6. Übersteuert-Check
    uebersteuert = gruppe([w for w in wetten if w["uebersteuert"]])
    empfohlen = gruppe([w for w in wetten if not w["uebersteuert"]])

    # Hinweis nach 100 Wetten
    alle_echten = db.wert("SELECT COUNT(*) FROM wetten WHERE probelauf=0 AND status='platziert'") or 0
    alle_clv = [w["clv"] for w in db.alle("SELECT clv FROM wetten WHERE probelauf=0 AND status='platziert' AND clv IS NOT NULL")]
    hinweis = None
    if alle_echten >= 100 and (R.mittel(alle_clv) or 0) <= 0:
        hinweis = ("Nach 100 Wetten ist der durchschnittliche CLV null oder negativ. Das System sollte "
                   "überarbeitet oder gestoppt werden.")

    return {
        "zeitraum": {"von": von, "bis": bis},
        "spiele": len(eintraege),
        "spiele_mit_ergebnis": len(mit_erg),
        "clv": {"mittel": R.mittel(clvs), "anzahl": len(clvs), "ziel": "über 0"},
        "brier": {
            "modelle": {m: R.mittel(v) for m, v in brier_letzte.items()},
            "konsens": R.mittel(brier_kons),
            "anzahl": len(mit_erg),
        },
        "unentschieden": {"vorhergesagt": R.mittel(x_vorhersage), "tatsaechlich": x_anteil, "anzahl": len(mit_erg)},
        "debatte": {
            "runde1": {m: R.mittel(v) for m, v in brier_r1.items()},
            "letzte": {m: R.mittel(v) for m, v in brier_letzte.items()},
            "konsens_runde1": R.mittel(brier_kons_r1),
            "konsens_letzte": R.mittel(brier_kons),
        },
        "filter": filter_check,
        "uebersteuert": {"uebersteuert": uebersteuert, "empfohlen": empfohlen},
        "gewinn_verlust": {"summe": gesetzt["gewinn"], "einsatz": gesetzt["einsatz"], "zweitrangig": True},
        "wetten_gesamt": alle_echten,
        "hinweis": hinweis,
        "gewichte_vorschlag": aktueller_gewichte_vorschlag(db),
    }


def aktueller_gewichte_vorschlag(db: DB) -> dict | None:
    vorschlag = db.zustand("gewichte_vorschlag")
    if vorschlag and set(vorschlag.get("gewichte", {})) == set(MODELLE):
        return vorschlag
    return None


def gewichte_vorschlagen(db: DB, cfg: Konfig) -> dict | None:
    """Ab 50 ausgewerteten Spielen: Gewicht ∝ 1/Brier, höchstens einmal im Monat.
    Der Nutzer bestätigt den Vorschlag in den Einstellungen."""
    alt = aktueller_gewichte_vorschlag(db)
    heute = zeit.heute_lokal()
    tage = int(cfg.e("konsens.vorschlag_hoechstens_alle_tage", 30))
    if alt and alt.get("datum") and date.fromisoformat(alt["datum"]) > heute - timedelta(days=tage):
        return alt
    werte = []
    for e in logbuch(db):
        modelle = e["modelle_letzte"]
        if not e["ergebnis"] or e["analyse_status"] != "fertig" or set(modelle) != set(MODELLE):
            continue
        spielwerte = {m: _brier_aus(modelle[m], e["ergebnis"], True) for m in MODELLE}
        if all(v is not None for v in spielwerte.values()):
            werte.append(spielwerte)
    n = len(werte)
    if n < int(cfg.e("konsens.min_spiele_fuer_brier_gewichte", 50)):
        return alt
    brier = {m: R.mittel(w[m] for w in werte) for m in MODELLE}
    if any(v is None for v in brier.values()):
        return alt
    vorschlag = {"datum": heute.isoformat(), "spiele": n, "brier": brier,
                 "gewichte": R.brier_gewichte(brier), "status": "offen"}
    db.setze_zustand("gewichte_vorschlag", vorschlag)
    db.protokoll("auswertung", "Neue Modell-Gewichte vorgeschlagen – bitte in den Einstellungen bestätigen")
    return vorschlag


def bewertung_json(db: DB, spiel_id: str) -> dict:
    b = db.letzte_bewertung(spiel_id)
    return json.loads(b["json"]) if b else {}
