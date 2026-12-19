"""Statistisches Tormodell der App – die dritte Stimme neben Claude und Gemini.

Ein Dixon-Coles-Poissonmodell schätzt aus der FotMob-Tabelle die erwarteten Tore
beider Teams und daraus die Wahrscheinlichkeiten aller Endstände. Es kennt keine
Quoten und ist damit ein vom Markt unabhängiger Blick auf das Spiel.

Erwartete Tore (Heimteam H gegen Gast G):
    λ_H = Ø Heimtore der Liga · Angriff_H(zu Hause) · Abwehr_G(auswärts)
    λ_G = Ø Auswärtstore der Liga · Angriff_G(auswärts) · Abwehr_H(zu Hause)
Angriff/Abwehr = Tore bzw. Gegentore je Spiel relativ zum Ligaschnitt, bei wenigen
Spielen zum Schnitt (1,0) hin geschrumpft. Liegen xG-Werte vor, fließen sie zur
Hälfte ein (xG streut weniger als echte Tore).

Daraus: 1X2, Über/Unter 2,5 Tore, beide Teams treffen, wahrscheinlichster Endstand.
"""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Any, Mapping

MAX_TORE = 10
RHO = -0.08          # Dixon-Coles-Korrektur für 0:0, 1:0, 0:1, 1:1
SCHRUMPF_SPIELE = 6  # so viele „Durchschnittsspiele“ werden jedem Team hinzugerechnet
XG_ANTEIL = 0.5


def _tore(row: Mapping[str, Any] | None) -> tuple[float, float, float] | None:
    """(Spiele, Tore, Gegentore) aus einer FotMob-Tabellenzeile."""
    if not row:
        return None
    try:
        gespielt = float(row.get("played") or 0)
        s = str(row.get("scoresStr") or "")
        teile = s.replace(":", "-").split("-")
        tf, tg = float(teile[0]), float(teile[1])
    except (TypeError, ValueError, IndexError):
        return None
    if gespielt <= 0:
        return None
    return gespielt, tf, tg


def _liga_schnitt(zeilen: Mapping[str, Mapping[str, Any]]) -> tuple[float, float] | None:
    """Ø erzielte und Ø kassierte Tore je Spiel über alle Teams einer Teiltabelle."""
    sp = tf = tg = 0.0
    for row in zeilen.values():
        t = _tore(row)
        if t:
            sp, tf, tg = sp + t[0], tf + t[1], tg + t[2]
    if sp <= 0:
        return None
    return tf / sp, tg / sp


def _staerke(wert_je_spiel: float, schnitt: float, spiele: float) -> float:
    if schnitt <= 0:
        return 1.0
    roh = wert_je_spiel / schnitt
    return (roh * spiele + 1.0 * SCHRUMPF_SPIELE) / (spiele + SCHRUMPF_SPIELE)


def _xg_staerken(tabelle: Mapping[str, Any], tid: str) -> tuple[float, float] | None:
    """(Angriff, Abwehr) aus xG/xGA der Saison relativ zum Ligaschnitt."""
    xg = tabelle.get("xg") or {}
    row = xg.get(tid)
    if not row or row.get("xg") is None or not row.get("played"):
        return None
    sp = sx = sxa = 0.0
    for r in xg.values():
        try:
            if r.get("xg") is None or not r.get("played"):
                continue
            sp += float(r["played"])
            sx += float(r["xg"])
            sxa += float(r.get("xgConceded") or 0)
        except (TypeError, ValueError):
            continue
    if sp <= 0 or sx <= 0 or sxa <= 0:
        return None
    n = float(row["played"])
    try:
        angriff = _staerke(float(row["xg"]) / n, sx / sp, n)
        abwehr = _staerke(float(row.get("xgConceded") or 0) / n, sxa / sp, n)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return angriff, abwehr


def erwartete_tore(tabelle: Mapping[str, Any] | None, heim_id: str, gast_id: str) -> dict | None:
    """λ für beide Teams aus Heim-/Auswärtstabelle (und xG). ``None``, wenn Daten fehlen."""
    if not tabelle or not heim_id or not gast_id:
        return None
    home, away = tabelle.get("home") or {}, tabelle.get("away") or {}
    h, g = _tore(home.get(heim_id)), _tore(away.get(gast_id))
    sh, sa = _liga_schnitt(home), _liga_schnitt(away)
    if not (h and g and sh and sa):
        return None
    heim_tore_schnitt, heim_gegen_schnitt = sh      # Heimteams: Ø Tore / Ø Gegentore zu Hause
    gast_tore_schnitt, gast_gegen_schnitt = sa      # Auswärtsteams: Ø Tore / Ø Gegentore auswärts
    ang_h = _staerke(h[1] / h[0], heim_tore_schnitt, h[0])
    abw_h = _staerke(h[2] / h[0], heim_gegen_schnitt, h[0])
    ang_g = _staerke(g[1] / g[0], gast_tore_schnitt, g[0])
    abw_g = _staerke(g[2] / g[0], gast_gegen_schnitt, g[0])
    quellen = ["Heim-/Auswärtstabelle"]
    xh, xa = _xg_staerken(tabelle, heim_id), _xg_staerken(tabelle, gast_id)
    if xh and xa:
        ang_h = (1 - XG_ANTEIL) * ang_h + XG_ANTEIL * xh[0]
        abw_h = (1 - XG_ANTEIL) * abw_h + XG_ANTEIL * xh[1]
        ang_g = (1 - XG_ANTEIL) * ang_g + XG_ANTEIL * xa[0]
        abw_g = (1 - XG_ANTEIL) * abw_g + XG_ANTEIL * xa[1]
        quellen.append("xG/xGA")
    lam_h = heim_tore_schnitt * ang_h * abw_g
    lam_g = gast_tore_schnitt * ang_g * abw_h
    return {"heim": round(lam_h, 3), "gast": round(lam_g, 3), "quellen": quellen,
            "spiele": {"heim": int(h[0]), "gast": int(g[0])}}


def _poisson(k: int, lam: float) -> float:
    return math.exp(-lam) * lam ** k / math.factorial(k)


def _tau(i: int, j: int, lh: float, lg: float, rho: float) -> float:
    if i == 0 and j == 0:
        return 1 - lh * lg * rho
    if i == 0 and j == 1:
        return 1 + lh * rho
    if i == 1 and j == 0:
        return 1 + lg * rho
    if i == 1 and j == 1:
        return 1 - rho
    return 1.0


def verteilung(lam_heim: float, lam_gast: float, *, rho: float = RHO) -> dict:
    """Wahrscheinlichkeiten für 1X2, Über/Unter 2,5, beide treffen und den wahrscheinlichsten Endstand."""
    lam_heim = max(0.05, float(lam_heim))
    lam_gast = max(0.05, float(lam_gast))
    matrix = {}
    for i in range(MAX_TORE + 1):
        for j in range(MAX_TORE + 1):
            matrix[(i, j)] = _poisson(i, lam_heim) * _poisson(j, lam_gast) * _tau(i, j, lam_heim, lam_gast, rho)
    summe = sum(matrix.values())
    matrix = {k: v / summe for k, v in matrix.items()}
    p1 = sum(v for (i, j), v in matrix.items() if i > j)
    px = sum(v for (i, j), v in matrix.items() if i == j)
    p2 = sum(v for (i, j), v in matrix.items() if i < j)
    ueber = sum(v for (i, j), v in matrix.items() if i + j >= 3)
    beide = sum(v for (i, j), v in matrix.items() if i >= 1 and j >= 1)
    top = sorted(matrix.items(), key=lambda kv: kv[1], reverse=True)[:3]
    return {
        "p": {"1": p1, "X": px, "2": p2},
        "ueber_2_5": ueber,
        "unter_2_5": 1 - ueber,
        "beide_treffen": beide,
        "nicht_beide": 1 - beide,
        "endstaende": [{"ergebnis": f"{i}:{j}", "p": v} for (i, j), v in top],
    }


def _matrix(lam_heim: float, lam_gast: float, rho: float = RHO) -> dict[tuple[int, int], float]:
    lam_heim, lam_gast = max(0.05, float(lam_heim)), max(0.05, float(lam_gast))
    m = {(i, j): _poisson(i, lam_heim) * _poisson(j, lam_gast) * _tau(i, j, lam_heim, lam_gast, rho)
         for i in range(MAX_TORE + 1) for j in range(MAX_TORE + 1)}
    summe = sum(m.values())
    return {k: v / summe for k, v in m.items()}


def _handicap_einfach(matrix: Mapping[tuple[int, int], float], linie: float) -> tuple[float, float, float]:
    """(Gewinn, Rückgabe, Verlust) für eine ganze oder halbe Linie aus Sicht des Heimteams."""
    gew = zur = 0.0
    for (i, j), p in matrix.items():
        d = i - j + linie
        if abs(d) < 1e-9:
            zur += p
        elif d > 0:
            gew += p
    return gew, zur, 1 - gew - zur


def handicap(lam_heim: float, lam_gast: float, linie: float, quote_heim: float | None = None,
             quote_gast: float | None = None) -> dict:
    """Asiatisches Handicap aus dem Tormodell. ``linie`` aus Sicht des Heimteams (−0,75 = Heim gibt 0,75 Tore).

    Viertel-Linien werden wie beim Buchmacher halb auf die beiden Nachbarlinien gesetzt.
    Erwartungswert je 1 € = Σ Gewinn·(Quote − 1) − Σ Verlust (Rückgaben zählen 0)."""
    m = _matrix(lam_heim, lam_gast)
    rest = abs(linie * 4) % 2
    linien = [linie - 0.25, linie + 0.25] if rest == 1 else [linie]

    def seite(vorzeichen: int, quote: float | None) -> dict:
        teile = [_handicap_einfach(m if vorzeichen == 1 else {(j, i): p for (i, j), p in m.items()},
                                   l if vorzeichen == 1 else -l) for l in linien]
        gew = sum(t[0] for t in teile) / len(teile)
        zur = sum(t[1] for t in teile) / len(teile)
        verl = sum(t[2] for t in teile) / len(teile)
        ev = (gew * (quote - 1) - verl) if quote else None
        return {"gewinn": gew, "rueckgabe": zur, "verlust": verl, "quote": quote, "erwartungswert": ev,
                "faire_quote": round(1 + verl / gew, 2) if gew > 0 else None}

    return {"linie": linie, "heim": seite(1, quote_heim), "gast": seite(-1, quote_gast)}


def markt_tore(fair: Mapping[str, float] | None, fair_ueber: float | None) -> dict | None:
    """Erwartete Tore, die zu den Marktquoten passen: Gesamttore aus Über/Unter 2,5, Verteilung auf die
    Teams aus der fairen 1X2-Wahrscheinlichkeit (P(1) − P(2)). Beides wird im Dixon-Coles-Modell getroffen.

    Hintergrund: Im Historischen Check (3 Spielzeiten, 5 Ligen) sagt der Markt Über/Unter besser voraus als
    das eigene Tormodell – also ist der Markt die Grundlage, das Modell nur eine kleine Korrektur."""
    if not fair or fair_ueber is None:
        return None
    try:
        ziel_d = round(float(fair["1"]) - float(fair["2"]), 4)
        ziel_o = round(float(fair_ueber), 4)
    except (KeyError, TypeError, ValueError):
        return None
    if not (0.02 < ziel_o < 0.98):
        return None
    erg = _markt_tore(ziel_d, ziel_o)
    return dict(erg) if erg else None


@lru_cache(maxsize=2048)
def _markt_tore(ziel_d: float, ziel_o: float) -> dict:

    def kennzahlen(lh: float, lg: float) -> tuple[float, float]:
        m = _matrix(lh, lg)
        p1 = sum(v for (i, j), v in m.items() if i > j)
        p2 = sum(v for (i, j), v in m.items() if i < j)
        ue = sum(v for (i, j), v in m.items() if i + j >= 3)
        return p1 - p2, ue

    def anteil_fuer(gesamt: float) -> float:
        lo, hi = 0.03, 0.97
        for _ in range(30):
            mitte = (lo + hi) / 2
            d, _ = kennzahlen(gesamt * mitte, gesamt * (1 - mitte))
            lo, hi = (mitte, hi) if d < ziel_d else (lo, mitte)
        return (lo + hi) / 2

    lo, hi = 0.4, 7.0
    s = 0.5
    for _ in range(30):
        mitte = (lo + hi) / 2
        s = anteil_fuer(mitte)
        _, ue = kennzahlen(mitte * s, mitte * (1 - s))
        lo, hi = (mitte, hi) if ue < ziel_o else (lo, mitte)
    gesamt = (lo + hi) / 2
    s = anteil_fuer(gesamt)
    return {"heim": round(gesamt * s, 3), "gast": round(gesamt * (1 - s), 3), "gesamt": round(gesamt, 2)}


def torerwartung(modell_tore: Mapping[str, Any] | None, fair: Mapping[str, float] | None,
                 fair_ueber: float | None, modell_anteil: float = 0.1) -> dict | None:
    """Erwartete Tore für Über/Unter, beide treffen, Handicap und Endstand: Markt als Grundlage,
    ``modell_anteil`` vom Statistikmodell. Ohne Marktquote für Über/Unter: nur das Modell."""
    markt = markt_tore(fair, fair_ueber)
    hat_modell = bool(modell_tore and modell_tore.get("heim") and modell_tore.get("gast"))
    if not markt:
        if not hat_modell:
            return None
        return {"heim": float(modell_tore["heim"]), "gast": float(modell_tore["gast"]), "basis": "Statistikmodell",
                "markt": None}
    w = max(0.0, min(1.0, float(modell_anteil))) if hat_modell else 0.0
    lh = (1 - w) * markt["heim"] + w * (float(modell_tore["heim"]) if hat_modell else 0.0)
    lg = (1 - w) * markt["gast"] + w * (float(modell_tore["gast"]) if hat_modell else 0.0)
    basis = "Marktquoten" + (f" mit {round(w * 100)} % Statistikmodell" if w else "")
    return {"heim": round(lh, 3), "gast": round(lg, 3), "basis": basis, "markt": markt}


def mit_elo(m: Mapping[str, Any] | None, e: Mapping[str, Any] | None) -> dict | None:
    """Tormodell und Elo mischen (``e``: Wertungen, Differenz, ``p`` und ``anteil``). Ohne Tabelle: nur Elo."""
    if not e or not e.get("p"):
        return dict(m) if m else None
    if not m:
        return {"p": dict(e["p"]), "elo": dict(e), "tore": None, "nur_elo": True}
    w = max(0.0, min(1.0, float(e.get("anteil", 0.5))))
    p = {a: (1 - w) * float(m["p"][a]) + w * float(e["p"][a]) for a in ("1", "X", "2")}
    return {**m, "p_tore": dict(m["p"]), "p": p, "elo": dict(e)}


def berechne(tabelle: Mapping[str, Any] | None, heim_id: str | None, gast_id: str | None) -> dict | None:
    """Komplette Modellschätzung für ein Spiel – oder ``None`` ohne ausreichende Tabelle."""
    lam = erwartete_tore(tabelle, str(heim_id or ""), str(gast_id or ""))
    if not lam:
        return None
    return {"tore": lam, **verteilung(lam["heim"], lam["gast"])}


def text(m: Mapping[str, Any] | None, heim: str, gast: str) -> list[str]:
    """Abschnitt für das Datenpaket der Analysten."""
    def p(x: float) -> str:
        return f"{x * 100:.1f} %".replace(".", ",")

    if not m:
        return ["[Statistikmodell der App] nicht berechenbar (Tabelle fehlt)"]
    e = m.get("elo")
    elo_zeile = []
    if e:
        elo_zeile = [f"- Elo (über mehrere Spielzeiten, football-data.co.uk): {heim} {e['heim']:.0f}, {gast} {e['gast']:.0f}, "
                     f"Differenz mit Heimvorteil {e['diff']:+.0f} → 1 = {p(e['p']['1'])} | X = {p(e['p']['X'])} | 2 = {p(e['p']['2'])}; "
                     f"Anteil im Modell {e['anteil'] * 100:.0f} %"]
    if m.get("nur_elo") or not m.get("tore"):
        return ["[Statistikmodell der App] (nur Elo, Tabelle fehlt, kennt keine Quoten)", *elo_zeile,
                f"- 1X2: 1 = {p(m['p']['1'])} | X = {p(m['p']['X'])} | 2 = {p(m['p']['2'])}"]
    t = m["tore"]
    es = ", ".join(f"{e['ergebnis']} ({p(e['p'])})" for e in m["endstaende"])
    return [
        f"[Statistikmodell der App] (Dixon-Coles-Poisson aus {', '.join(t['quellen'])}, kennt keine Quoten)",
        f"- Erwartete Tore: {heim} {t['heim']:.2f}".replace(".", ",") + f" – {gast} {t['gast']:.2f}".replace(".", ","),
        *elo_zeile,
        f"- 1X2{' (Tormodell und Elo gemischt)' if e else ''}: 1 = {p(m['p']['1'])} | X = {p(m['p']['X'])} | 2 = {p(m['p']['2'])}",
        f"- Über 2,5 Tore {p(m['ueber_2_5'])}, beide treffen {p(m['beide_treffen'])}",
        f"- Wahrscheinlichste Endstände: {es}",
        "- Das Modell ist eine unabhängige Zweitmeinung. Weicht es deutlich vom Markt ab, prüfe, ob Form, "
        "Aufstellung oder Ausfälle das erklären – übernimm es nicht blind.",
    ]
