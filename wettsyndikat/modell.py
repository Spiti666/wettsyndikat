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
    t = m["tore"]
    es = ", ".join(f"{e['ergebnis']} ({p(e['p'])})" for e in m["endstaende"])
    return [
        f"[Statistikmodell der App] (Dixon-Coles-Poisson aus {', '.join(t['quellen'])}, kennt keine Quoten)",
        f"- Erwartete Tore: {heim} {t['heim']:.2f}".replace(".", ",") + f" – {gast} {t['gast']:.2f}".replace(".", ","),
        f"- 1X2: 1 = {p(m['p']['1'])} | X = {p(m['p']['X'])} | 2 = {p(m['p']['2'])}",
        f"- Über 2,5 Tore {p(m['ueber_2_5'])}, beide treffen {p(m['beide_treffen'])}",
        f"- Wahrscheinlichste Endstände: {es}",
        "- Das Modell ist eine unabhängige Zweitmeinung. Weicht es deutlich vom Markt ab, prüfe, ob Form, "
        "Aufstellung oder Ausfälle das erklären – übernimm es nicht blind.",
    ]
