"""Logbuch, CSV-Export und Auswertung (Abschnitt 8).

Jedes analysierte Spiel bekommt einen Eintrag, auch ohne Wette – nur so lässt
sich später sagen, ob das System etwas kann.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import date, timedelta

from . import kombibuch, tipps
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
            "tore": (s["tore_heim"], s["tore_auswaerts"]) if s["tore_heim"] is not None else None,
            "gewinn": wette["gewinn"] if wette else None,
            "modell": (bd.get("modell") or {}).get("p"),
            "fair": bd.get("fair"),
            "prognose": bd.get("prognose") or tipps.prognose(bd),
            "bester_tipp": bd.get("empfehlung") or bd.get("bester_tipp"),
            "bester_quote": ((bd.get("tipico") or {}).get("quoten") or {}).get(bd.get("empfehlung") or bd.get("bester_tipp") or ""),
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
        "tipps": tipp_auswertung(eintraege),
        "rangliste": rangliste(eintraege),
        "modell_gewicht": modell_gewicht_lernen(db, cfg, logbuch(db)),
        "papier_kombis": kombibuch.bilanz(db, von=von, bis=bis),
        "clv_stimmen": clv_stimmen(eintraege),
        "weitere_maerkte": maerkte_auswertung(eintraege, float(cfg.f("regeln.min_edge"))),
        "ki_laufzeit": ki_laufzeit(db, von=von, bis=bis),
        "zeitpunkt": bester_zeitpunkt(db, eintraege),
        "probelauf": probelauf_wertung(db, von=von, bis=bis),
        "ampel_pruefung": ampel_pruefung(eintraege),
    }


# -- Papier-Wertung -------------------------------------------------------------------------------
def _papiergruppe(name: str, zeilen: list[dict]) -> dict:
    """Kennzahlen je 1 € Einsatz: Treffer, Gewinn, Rendite und CLV gegen die faire Schlussquote."""
    abg = [z for z in zeilen if z.get("gewonnen") is not None and z.get("quote")]
    gewinn = sum((z["quote"] - 1) if z["gewonnen"] else -1.0 for z in abg)
    clvs = [z["clv"] for z in zeilen if z.get("clv") is not None]
    return {"name": name, "anzahl": len(zeilen), "abgerechnet": len(abg),
            "treffer": sum(1 for z in abg if z["gewonnen"]),
            "trefferquote": (sum(1 for z in abg if z["gewonnen"]) / len(abg)) if abg else None,
            "gewinn_1e": round(gewinn, 2), "rendite": (gewinn / len(abg)) if abg else None,
            "clv": R.mittel(clvs), "clv_n": len(clvs)}


def _clv(quote: float | None, tipp: str, s: dict) -> float | None:
    if not quote or s.get("schluss_q1") is None:
        return None
    try:
        fair = R.faire_wahrscheinlichkeiten({"1": s["schluss_q1"], "X": s["schluss_qx"], "2": s["schluss_q2"]})
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return R.clv(quote, 1 / fair[tipp])


def probelauf_wertung(db: DB, *, von: str | None = None, bis: str | None = None) -> dict:
    """Alle Probelauf-Tipps werten – auch die, die nie auf den Wettschein kamen (Tipico abgemeldet,
    unbekannter Dialog …). Quote = beim Setzen gelesene Tipico-Quote, sonst die letzte Tipico-Quote vor dem
    Tipp. Je Spiel zählt der erste Tipp. Nur Papier: kein echtes Geld, keine Wirkung auf die Limits."""
    sql = ("SELECT w.*, s.ergebnis AS spiel_ergebnis, s.liga, s.heim, s.auswaerts, s.datum, s.anpfiff, s.schluss_q1, s.schluss_qx, "
           "s.schluss_q2 FROM wetten w JOIN spiele s ON s.id = w.spiel_id WHERE w.probelauf = 1 "
           "AND w.status NOT IN ('entwurf', 'verworfen')")
    params: list = []
    if von:
        sql += " AND s.datum >= ?"
        params.append(von)
    if bis:
        sql += " AND s.datum <= ?"
        params.append(bis)
    zeilen, gesehen = [], set()
    for w in db.alle(sql + " ORDER BY w.id", params):
        if w["spiel_id"] in gesehen or w["tipp"] not in R.AUSGAENGE:
            continue
        gesehen.add(w["spiel_id"])
        spalte = {"1": "q1", "X": "qx", "2": "q2"}[w["tipp"]]
        quote = w["quote_gelesen"]
        if not quote:
            q = (db.eine("SELECT * FROM quoten WHERE spiel_id=? AND art='tipico' AND zeit <= ? ORDER BY zeit DESC LIMIT 1",
                         (w["spiel_id"], w["erstellt"]))
                 or db.eine("SELECT * FROM quoten WHERE spiel_id=? AND art='tipico' ORDER BY zeit DESC LIMIT 1",
                            (w["spiel_id"],)))
            quote = q[spalte] if q else None
        b = db.eine("SELECT ampel, code FROM bewertungen WHERE spiel_id=? AND zeit <= ? ORDER BY id DESC LIMIT 1",
                    (w["spiel_id"], w["erstellt"]))
        ampel = (b or {}).get("ampel") or "?"
        zeilen.append({
            "spiel_id": w["spiel_id"], "datum": w["datum"], "liga": w["liga"],
            "paarung": f"{w['heim']} – {w['auswaerts']}", "tipp": w["tipp"], "quote": float(quote) if quote else None,
            "ampel": ampel, "code": (b or {}).get("code"),
            "auf_wettschein": w["status"] == "probelauf_ok", "papier": w["status"] == "papier", "grund": w["grund"],
            "ergebnis": w["spiel_ergebnis"],
            "gewonnen": (w["tipp"] == w["spiel_ergebnis"]) if w["spiel_ergebnis"] else None,
            "clv": _clv(float(quote) if quote else None, w["tipp"], w),
        })

    def nach(schluessel, namen=None):
        gruppen: dict[str, list[dict]] = {}
        for z in zeilen:
            gruppen.setdefault(schluessel(z), []).append(z)
        reihe = namen or sorted(gruppen)
        return [_papiergruppe(n, gruppen[n]) for n in reihe if n in gruppen]

    ampel_name = {"gruen": "Grün", "gelb": "Gelb", "rot": "Rot"}
    return {
        "gesamt": _papiergruppe("Alle Probelauf-Tipps", zeilen),
        "tipp": nach(lambda z: {"1": "Heimsieg (1)", "X": "Unentschieden (X)", "2": "Auswärtssieg (2)"}[z["tipp"]],
                     ["Heimsieg (1)", "Unentschieden (X)", "Auswärtssieg (2)"]),
        "ampel": nach(lambda z: ampel_name.get(z["ampel"], z["ampel"]) + (f" ({z['code']})" if z["code"] else "")),
        "liga": nach(lambda z: z["liga"]),
        "wettschein": nach(lambda z: "nur Papier (Ausführung aus)" if z["papier"] else (
                               "auf dem Wettschein geprüft" if z["auf_wettschein"] else "nicht auf den Wettschein gekommen"),
                           ["nur Papier (Ausführung aus)", "auf dem Wettschein geprüft", "nicht auf den Wettschein gekommen"]),
        "letzte": list(reversed(zeilen))[:12],
    }


def ampel_pruefung(eintraege: list[dict]) -> dict:
    """Wären die gebremsten Tipps gut gewesen? Je Spiel der beste Tipp (bei Grün die Empfehlung) zur
    Tipico-Quote der letzten Bewertung – getrennt nach Ampel, nach der Regel, die Rot auslöste, und nach dem
    Veto eines Analysten (Regel R). Gute Bremsen: Rot schneidet schlechter ab als Grün."""
    zeilen = []
    for e in eintraege:
        if not e.get("ergebnis") or not e.get("bester_tipp") or not e.get("bester_quote") or not e.get("ampel"):
            continue
        veto = None
        if e.get("code") == "R" and "nicht über fair:" in (e.get("grund") or ""):
            namen = [n.strip() for n in e["grund"].split("nicht über fair:", 1)[1].split(",") if n.strip()]
            veto = "beide" if len(namen) > 1 else (namen[0] if namen else None)
        sq = (e.get("schluss") or {}).get("fair")
        zeilen.append({"ampel": e["ampel"], "code": e.get("code"), "veto": veto,
                       "quote": float(e["bester_quote"]), "gewonnen": e["bester_tipp"] == e["ergebnis"],
                       "clv": R.clv(float(e["bester_quote"]), 1 / sq[e["bester_tipp"]]) if sq else None})
    ampel_name = {"gruen": "Grün (Empfehlung)", "gelb": "Gelb (offen)", "rot": "Rot (gebremst)"}
    je_ampel = [_papiergruppe(ampel_name[a], [z for z in zeilen if z["ampel"] == a])
                for a in ("gruen", "gelb", "rot") if any(z["ampel"] == a for z in zeilen)]
    from .ampel import REGEL_TEXT
    je_regel = [{**_papiergruppe(f"Regel {c}", [z for z in zeilen if z["ampel"] == "rot" and z["code"] == c]),
                 "code": c, "text": REGEL_TEXT.get(c, "")}
                for c in REGEL_TEXT if any(z["ampel"] == "rot" and z["code"] == c for z in zeilen)]
    je_veto = [_papiergruppe(f"Veto {v}" if v != "beide" else "Veto beider Analysten", [z for z in zeilen if z["veto"] == v])
               for v in ("Claude", "Gemini", "beide") if any(z["veto"] == v for z in zeilen)]
    return {"spiele": len(zeilen), "ampel": je_ampel, "regeln": je_regel, "vetos": je_veto}


ZEITFENSTER = ((72, None, "über 72 h"), (48, 72, "48–72 h"), (24, 48, "24–48 h"), (6, 24, "6–24 h"), (1, 6, "1–6 h"), (0, 1, "unter 1 h"))


def bester_zeitpunkt(db: DB, eintraege: list[dict]) -> dict:
    """Wann war die Quote am besten? Je Zeitfenster vor Anpfiff der letzte Quotenstand und sein CLV gegen die
    faire Schlussquote – für den Prognose-Tipp (sonst den Favoriten des Schlussmarkts). Dazu, wie weit sich der
    faire Markt von diesem Zeitpunkt bis zum Anpfiff noch bewegte."""
    fenster = {name: {"name": name, "tipico": [], "referenz": [], "bewegung": []} for _, _, name in ZEITFENSTER}
    spiele = 0
    for e in eintraege:
        schluss = (e.get("schluss") or {}).get("fair")
        if not schluss:
            continue
        tipp = (e.get("prognose") or {}).get("tipp") or max(R.AUSGAENGE, key=lambda a: float(schluss[a]))
        anpfiff = zeit.parse(e["anpfiff"])
        spiele += 1
        zeilen = db.alle("SELECT * FROM quoten WHERE spiel_id=? AND anlass != 'schluss' ORDER BY zeit, id", (e["spiel_id"],))
        for art in ("tipico", "referenz"):
            je_fenster: dict[str, dict] = {}
            for q in zeilen:
                if q["art"] != art or q["q1"] is None:
                    continue
                std = (anpfiff - zeit.parse(q["zeit"])).total_seconds() / 3600
                name = next((n for lo, hi, n in ZEITFENSTER if std >= lo and (hi is None or std < hi)), None)
                if name:
                    je_fenster[name] = q          # der letzte Stand im Fenster
            for name, q in je_fenster.items():
                werte = {"1": q["q1"], "X": q["qx"], "2": q["q2"]}
                fenster[name][art].append(R.clv(float(werte[tipp]), 1 / float(schluss[tipp])))
                if art == "referenz":
                    try:
                        f = R.faire_wahrscheinlichkeiten(werte)
                        fenster[name]["bewegung"].append(abs(float(schluss[tipp]) - f[tipp]))
                    except (TypeError, ValueError, ZeroDivisionError):
                        pass
    zeilen_aus = []
    for _, _, name in ZEITFENSTER:
        f = fenster[name]
        zeilen_aus.append({"name": name, "tipico_n": len(f["tipico"]), "tipico_clv": R.mittel(f["tipico"]),
                           "referenz_n": len(f["referenz"]), "referenz_clv": R.mittel(f["referenz"]),
                           "bewegung": R.mittel(f["bewegung"])})
    mit = [z for z in zeilen_aus if z["tipico_n"] >= 5]
    bestes = max(mit, key=lambda z: z["tipico_clv"])["name"] if mit else None
    return {"spiele": spiele, "fenster": zeilen_aus, "bestes_tipico": bestes}


def _stimmen(e: dict) -> dict[str, dict | None]:
    stimmen = {m: _anteile_aus(e["modelle_letzte"].get(m), True) for m in MODELLE}
    stimmen.update({"Statistikmodell": _anteile_aus(e.get("modell"), False),
                    "Konsens": _anteile_aus(e.get("konsens"), False),
                    "Prognose-Tipp": _anteile_aus((e.get("prognose") or {}).get("verteilung"), False)})
    return stimmen


def clv_stimmen(eintraege: list[dict]) -> dict:
    """Schlägt eine Stimme den Schlussmarkt? Der zuverlässigste frühe Hinweis auf echtes Value.

    Je Spiel und Stimme die „Wette, die sie gesetzt hätte“: der Ausgang mit dem höchsten Edge zur
    Tipico-Quote bei der Analyse (nur wenn dieser Edge ≥ 0). CLV = Tipico-Quote / faire Schlussquote − 1.
    Zusätzlich „Richtung“: Bewegte sich der faire Markt bis zum Anpfiff dorthin, wo die Stimme
    vom Markt abwich? Über 50 % heißt: Die Stimme sieht Bewegungen voraus."""
    werte: dict[str, dict[str, list]] = {}
    spiele = 0
    for e in eintraege:
        schluss = ((e.get("schluss") or {}).get("fair"))
        q = e.get("tipico")
        start = _anteile_aus(e.get("fair"), False)
        if not schluss or not q:
            continue
        spiele += 1
        for name, p in _stimmen(e).items():
            if not p:
                continue
            w = werte.setdefault(name, {"clv": [], "richtung": []})
            tipp = max(R.AUSGAENGE, key=lambda a: R.edge(p[a], float(q[a])))
            if R.edge(p[tipp], float(q[tipp])) >= 0:
                w["clv"].append(R.clv(float(q[tipp]), 1 / float(schluss[tipp])))
            if start:
                a = max(R.AUSGAENGE, key=lambda x: p[x] - start[x])
                bewegung = float(schluss[a]) - start[a]
                if abs(p[a] - start[a]) >= 0.01 and abs(bewegung) >= 0.002:
                    w["richtung"].append((p[a] - start[a]) * bewegung > 0)
    zeilen = []
    for name, w in werte.items():
        zeilen.append({"name": name, "wetten": len(w["clv"]), "clv": R.mittel(w["clv"]),
                       "positiv": (sum(1 for x in w["clv"] if x > 0) / len(w["clv"])) if w["clv"] else None,
                       "richtung": (sum(w["richtung"]) / len(w["richtung"])) if w["richtung"] else None,
                       "richtung_n": len(w["richtung"])})
    zeilen.sort(key=lambda z: (z["clv"] is None, -(z["clv"] or 0)))
    return {"spiele": spiele, "stimmen": zeilen}


def _markt_treffer(m: dict, tore: tuple[int, int]) -> float | None:
    """1 = gewonnen, 0 = verloren, 0,5 = halb (Viertel-Handicap), None = Rückgabe/unbekannt. Für Brier: Gewinnanteil."""
    th, ta = tore
    k = m.get("schluessel") or ""
    if k == "ueber":
        return float(th + ta > 2)
    if k == "unter":
        return float(th + ta < 3)
    if k == "btts_ja":
        return float(th > 0 and ta > 0)
    if k == "btts_nein":
        return float(not (th > 0 and ta > 0))
    if k.startswith("dc_"):
        erg = "1" if th > ta else "2" if ta > th else "X"
        return float(erg in k[3:])
    return None


def _handicap_gewinn(m: dict, tore: tuple[int, int]) -> float | None:
    """Gewinn je 1 € einer Handicap-Wette (Viertel-Linien halb/halb)."""
    if m.get("quote") is None or m.get("linie") is None:
        return None
    linie = float(m["linie"]) * (1 if m["schluessel"] == "ah_heim" else -1)
    diff = (tore[0] - tore[1]) * (1 if m["schluessel"] == "ah_heim" else -1)
    linien = [linie - 0.25, linie + 0.25] if abs(linie * 4) % 2 == 1 else [linie]
    g = 0.0
    for teil in linien:
        d = diff + teil
        g += (float(m["quote"]) - 1) if d > 1e-9 else (0.0 if abs(d) < 1e-9 else -1.0)
    return g / len(linien)


def maerkte_auswertung(eintraege: list[dict], min_edge: float = 0.04) -> list[dict]:
    """Über/Unter, beide treffen, Doppelte Chance und Handicap auf dem Papier.

    Je Markt: wie oft der Favorit des Modells traf (gegen die vorhergesagte Häufigkeit), Brier und –
    wo es eine Quote gab – 1 € auf jeden Tipp mit Edge ≥ Mindest-Edge."""
    gruppen = {"tore": "Über/Unter 2,5", "btts": "Beide treffen", "dc": "Doppelte Chance (Splitwette)",
               "handicap": "Asiatisches Handicap"}
    st = {g: {"gruppe": g, "name": n, "anzahl": 0, "getroffen": 0.0, "p_summe": 0.0, "brier": [],
              "wetten": 0, "gewinn": 0.0, "gewonnen": 0} for g, n in gruppen.items()}
    for e in eintraege:
        tore = e.get("tore")
        maerkte = (e.get("prognose") or {}).get("maerkte") or []
        if not tore or not maerkte:
            continue
        for m in maerkte:
            g = st.get(m.get("gruppe"))
            if g is None:
                continue
            if m["gruppe"] == "handicap":
                gew = _handicap_gewinn(m, tore)
                if m.get("favorit"):
                    g["anzahl"] += 1
                    g["getroffen"] += 1.0 if (gew or 0) > 0 else 0.0
                    g["p_summe"] += float(m["wahrscheinlichkeit"])
                if gew is not None and m.get("edge") is not None and m["edge"] >= min_edge:
                    g["wetten"] += 1
                    g["gewinn"] += gew
                    g["gewonnen"] += gew > 0
                continue
            t = _markt_treffer(m, tore)
            if t is None:
                continue
            g["brier"].append((float(m["wahrscheinlichkeit"]) - t) ** 2)
            if m.get("favorit"):
                g["anzahl"] += 1
                g["getroffen"] += t
                g["p_summe"] += float(m["wahrscheinlichkeit"])
            if m.get("quote") and m.get("edge") is not None and m["edge"] >= min_edge:
                g["wetten"] += 1
                g["gewinn"] += (float(m["quote"]) - 1) if t else -1.0
                g["gewonnen"] += bool(t)
    aus = []
    for g in st.values():
        n, w = g["anzahl"], g["wetten"]
        aus.append({"gruppe": g["gruppe"], "name": g["name"], "anzahl": n,
                    "trefferquote": g["getroffen"] / n if n else None, "erwartet": g["p_summe"] / n if n else None,
                    "brier": R.mittel(g["brier"]), "wetten": w, "gewonnen": g["gewonnen"],
                    "gewinn": round(g["gewinn"], 2), "rendite": g["gewinn"] / w if w else None,
                    "ohne_quote": g["gruppe"] == "btts"})
    return aus


def ki_laufzeit(db: DB, *, von: str | None = None, bis: str | None = None) -> dict:
    """Dauer, Abbrüche und Limit-Treffer je Modell, je Liga und je Tag (aus den Analyse-Runden)."""
    sql = ("SELECT r.spiel_id, r.modell, r.runde, r.status, r.fehler, r.start, r.ende, s.liga, s.datum FROM runden r "
           "JOIN spiele s ON s.id = r.spiel_id WHERE r.runde NOT LIKE 'archiv:%' AND r.start IS NOT NULL")
    params: list = []
    if von:
        sql += " AND s.datum >= ?"
        params.append(von)
    if bis:
        sql += " AND s.datum <= ?"
        params.append(bis)
    zeilen = db.alle(sql, params)

    def dauer(r: dict) -> float | None:
        a, b = zeit.parse(r["start"]), zeit.parse(r["ende"]) if r.get("ende") else None
        if a is None or b is None:
            return None
        return max(0.0, (b - a).total_seconds())

    def gruppe(rs: list[dict]) -> dict:
        d = [x for x in (dauer(r) for r in rs) if x is not None]
        fehl = [r for r in rs if r["status"] in ("fehlgeschlagen", "abgebrochen")]
        limit = [r for r in fehl if "limit" in str(r.get("fehler") or "").lower()]
        d.sort()
        return {"laeufe": len(rs), "fertig": sum(1 for r in rs if r["status"] == "fertig"),
                "fehlgeschlagen": len(fehl), "limit": len(limit),
                "dauer_mittel": R.mittel(d), "dauer_median": d[len(d) // 2] if d else None,
                "dauer_summe": sum(d), "fehlerquote": len(fehl) / len(rs) if rs else None}

    modelle = [{"name": m, **gruppe([r for r in zeilen if r["modell"] == m])}
               for m in sorted({r["modell"] for r in zeilen})]
    ligen = [{"name": lg, "spiele": len({r["spiel_id"] for r in zeilen if r["liga"] == lg}),
              **gruppe([r for r in zeilen if r["liga"] == lg])} for lg in sorted({r["liga"] for r in zeilen})]
    tage = [{"datum": t, **gruppe([r for r in zeilen if r["datum"] == t])}
            for t in sorted({r["datum"] for r in zeilen}, reverse=True)[:14]]
    return {"modelle": modelle, "ligen": ligen, "tage": tage, "laeufe": len(zeilen)}


def tipp_auswertung(eintraege: list[dict]) -> dict:
    """Trefferquote der Prognose-Tipps je Stufe – trifft „stark“ wirklich etwa 60 %?"""
    stufen = {s: {"stufe": s, "anzahl": 0, "getroffen": 0, "p_summe": 0.0, "mit_quote": 0, "gewinn_1e": 0.0}
              for _, s in tipps.STUFEN}
    brier_werte, dc = [], {"anzahl": 0, "getroffen": 0}
    for e in eintraege:
        pg, erg = e.get("prognose"), e.get("ergebnis")
        if not pg or erg not in R.AUSGAENGE:
            continue
        g = stufen[pg["stufe"]]
        g["anzahl"] += 1
        treffer = pg["tipp"] == erg
        g["getroffen"] += 1 if treffer else 0
        g["p_summe"] += float(pg["wahrscheinlichkeit"])
        if pg.get("quote"):
            g["mit_quote"] += 1
            g["gewinn_1e"] += (float(pg["quote"]) - 1.0) if treffer else -1.0
        b = _brier_aus(pg.get("verteilung"), erg, False)
        if b is not None:
            brier_werte.append(b)
        if pg.get("ausweich"):
            dc["anzahl"] += 1
            dc["getroffen"] += 1 if erg in pg["ausweich"]["tipp"] else 0
    zeilen = []
    for g in stufen.values():
        n = g["anzahl"]
        zeilen.append({"stufe": g["stufe"], "anzahl": n, "getroffen": g["getroffen"],
                       "trefferquote": g["getroffen"] / n if n else None,
                       "erwartet": g["p_summe"] / n if n else None,
                       "gewinn_1e": round(g["gewinn_1e"], 2), "mit_quote": g["mit_quote"],
                       "rendite": g["gewinn_1e"] / g["mit_quote"] if g["mit_quote"] else None})
    alle = sum(z["anzahl"] for z in zeilen)
    return {"stufen": zeilen, "anzahl": alle,
            "trefferquote": (sum(z["getroffen"] for z in zeilen) / alle) if alle else None,
            "gewinn_1e": round(sum(z["gewinn_1e"] for z in zeilen), 2),
            "brier": R.mittel(brier_werte),
            "doppelte_chance": {**dc, "trefferquote": dc["getroffen"] / dc["anzahl"] if dc["anzahl"] else None}}


def _anteile_aus(p: dict | None, prozent: bool) -> dict | None:
    if not p:
        return None
    try:
        w = {a: float(p[a]) / (100.0 if prozent else 1.0) for a in R.AUSGAENGE}
    except (KeyError, TypeError, ValueError):
        return None
    s = sum(w.values())
    return {a: v / s for a, v in w.items()} if s > 0 else None


def rangliste(eintraege: list[dict]) -> list[dict]:
    """Claude, Gemini, Statistikmodell, Markt, Konsens und Prognose im Vergleich.

    Brier und RPS: kleiner = besser. Skill = 1 − Brier / Brier des Marktes auf denselben
    Spielen (über 0 = besser als der faire Markt). MAPD = mittlere Abweichung vom Markt
    in Prozentpunkten. Kennzahlen nach ProphitBet (MIT-Lizenz)."""
    quellen: dict[str, list[tuple[dict, str, dict | None]]] = {}
    for e in eintraege:
        erg = e.get("ergebnis")
        if erg not in R.AUSGAENGE:
            continue
        markt = _anteile_aus(e.get("fair"), False)
        kandidaten = {m: (e["modelle_letzte"].get(m), True) for m in MODELLE}
        kandidaten.update({"Statistikmodell": (e.get("modell"), False), "Markt (fair)": (e.get("fair"), False),
                           "Konsens": (e.get("konsens"), False),
                           "Prognose-Tipp": ((e.get("prognose") or {}).get("verteilung"), False)})
        for name, (p, prozent) in kandidaten.items():
            q = _anteile_aus(p, prozent)
            if q:
                quellen.setdefault(name, []).append((q, erg, markt))
    aus = []
    for name, werte in quellen.items():
        briers = [R.brier(q, erg) for q, erg, _ in werte]
        rpss = [R.rps(q, erg) for q, erg, _ in werte]
        treffer = sum(1 for q, erg, _ in werte if max(R.AUSGAENGE, key=lambda a: q[a]) == erg)
        mit_markt = [(q, erg, m) for q, erg, m in werte if m]
        skill = mapd = None
        if mit_markt and name != "Markt (fair)":
            b_q = R.mittel([R.brier(q, erg) for q, erg, _ in mit_markt])
            b_m = R.mittel([R.brier(m, erg) for _, erg, m in mit_markt])
            skill = 1 - b_q / b_m if b_m else None
            mapd = R.mittel([abs(q[a] - m[a]) for q, _, m in mit_markt for a in R.AUSGAENGE])
        aus.append({"name": name, "spiele": len(briers), "brier": R.mittel(briers), "rps": R.mittel(rpss),
                    "trefferquote": treffer / len(briers), "skill": skill, "mapd": mapd})
    aus.sort(key=lambda z: z["brier"])
    for i, z in enumerate(aus, 1):
        z["platz"] = i
    return aus


def modell_gewicht_lernen(db: DB, cfg: Konfig, eintraege: list[dict] | None = None) -> dict:
    """Gewicht des Statistikmodells im Prognose-Tipp nach Leistung (1/Brier gegen den Konsens).

    Erst ab ``tipps.min_spiele_modell_gewicht`` Spielen; begrenzt auf 10–50 %. Davor gilt der Standard."""
    eintraege = eintraege if eintraege is not None else logbuch(db)
    paare: list[tuple[float, float, str]] = []
    for e in eintraege:
        if e.get("ergebnis") in R.AUSGAENGE and e.get("modell") and e.get("konsens"):
            bm = _brier_aus(e["modell"], e["ergebnis"], False)
            bk = _brier_aus(e["konsens"], e["ergebnis"], False)
            if bm is not None and bk is not None:
                paare.append((bm, bk, e.get("liga") or ""))
    standard = float(cfg.e("tipps.modell_gewicht", 0.25) or 0.0)
    mindest = int(cfg.e("tipps.min_spiele_modell_gewicht", 20) or 20)
    mindest_liga = int(cfg.e("tipps.min_spiele_liga_gewicht", 20) or 20)

    def lernen(werte: list[tuple[float, float, str]]) -> float:
        gm = R.brier_gewichte({"modell": R.mittel(p[0] for p in werte), "konsens": R.mittel(p[1] for p in werte)})["modell"]
        return round(min(0.5, max(0.1, gm)), 3)

    ligen = {}
    for liga in sorted({p[2] for p in paare if p[2]}):
        werte = [p for p in paare if p[2] == liga]
        ligen[liga] = ({"gewicht": lernen(werte), "spiele": len(werte), "gelernt": True} if len(werte) >= mindest_liga
                       else {"gewicht": None, "spiele": len(werte), "gelernt": False})
    if len(paare) < mindest:
        db.setze_zustand("tipps_modell_gewicht", {"gewicht": None, "ligen": ligen} if any(v["gelernt"] for v in ligen.values()) else None)
        return {"gewicht": standard, "spiele": len(paare), "gelernt": False, "mindest": mindest,
                "ligen": ligen, "mindest_liga": mindest_liga}
    wert = {"gewicht": lernen(paare), "spiele": len(paare), "gelernt": True, "mindest": mindest,
            "datum": zeit.heute_lokal().isoformat(), "ligen": ligen, "mindest_liga": mindest_liga}
    db.setze_zustand("tipps_modell_gewicht", wert)
    return wert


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
