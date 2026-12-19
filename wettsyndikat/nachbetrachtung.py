"""Nachbetrachtung je Spiel – ohne KI-Aufruf, aus den gespeicherten Runden und dem Endstand.

Nach dem Abpfiff hält die App fest:
- welcher Tipp (Empfehlung bzw. bester Tipp) gespielt worden wäre und ob er traf,
- welche Begründungen der Analysten aufgingen (Anpassung zugunsten des eingetretenen Ausgangs) und welche
  nicht (Anpassung zugunsten eines anderen Ausgangs),
- ob Claude, Gemini und das Statistikmodell besser lagen als der faire Markt (Brier-Score).

Vor der nächsten Analyse eines dieser Teams bekommen die Analysten die letzten Nachbetrachtungen als
Rückblick ins Datenpaket – als Hinweis auf wiederkehrende Fehleinschätzungen, nicht als Regel.
"""
from __future__ import annotations

from typing import Any

from . import rechnung as R
from .config import MODELLE


def _p(x: float) -> str:
    return R.prozent_text(x)


def _anteile(p: dict | None, prozent: bool) -> dict[str, float] | None:
    if not p:
        return None
    try:
        v = {a: float(p[a]) / (100.0 if prozent else 1.0) for a in R.AUSGAENGE}
    except (KeyError, TypeError, ValueError):
        return None
    s = sum(v.values())
    return {a: x / s for a, x in v.items()} if s > 0 else None


def fuer_spiel(db, spiel_id: str) -> dict | None:
    """Nachbetrachtung eines beendeten, analysierten Spiels (``None`` ohne Endstand oder Analyse)."""
    s = db.spiel(spiel_id)
    if not s or not s["ergebnis"] or s["analyse_status"] in ("neu", "abgewaehlt"):
        return None
    bew = db.letzte_bewertung(spiel_id)
    bd: dict[str, Any] = bew["daten"] if bew else {}
    if not bd.get("modelle_letzte") and not bd.get("argumente"):
        return None
    erg = s["ergebnis"]
    tipp = bd.get("empfehlung") or bd.get("bester_tipp")
    prognose = (bd.get("prognose") or {}).get("tipp")
    fair = _anteile(bd.get("fair"), False)

    stimmen = []
    b_markt = R.brier(fair, erg) if fair else None
    for m in MODELLE:
        p = _anteile((bd.get("modelle_letzte") or {}).get(m), True)
        if p:
            b = R.brier(p, erg)
            stimmen.append({"name": m, "p": p, "brier": b,
                            "besser_als_markt": (b < b_markt) if b_markt is not None else None,
                            "tendenz": ((bd.get("argumente") or {}).get(m) or {}).get("tendenz")})
    mp = _anteile((bd.get("modell") or {}).get("p"), False)
    if mp:
        b = R.brier(mp, erg)
        stimmen.append({"name": "Statistikmodell", "p": mp, "brier": b,
                        "besser_als_markt": (b < b_markt) if b_markt is not None else None, "tendenz": None})

    aufgegangen, nicht = [], []
    for m, arg in (bd.get("argumente") or {}).items():
        for anp in (arg or {}).get("anpassungen") or []:
            try:
                pp = float(anp.get("prozentpunkte", 0))
            except (TypeError, ValueError):
                continue
            faktor = str(anp.get("faktor") or "").strip()
            ausgang = anp.get("ausgang")
            if not faktor or ausgang not in R.AUSGAENGE or abs(pp) < 0.5:
                continue
            eintrag = {"modell": m, "faktor": faktor[:160], "ausgang": ausgang, "pp": pp}
            # Anpassung zugunsten des eingetretenen Ausgangs (oder gegen einen nicht eingetretenen) ging auf
            richtig = (ausgang == erg) == (pp > 0)
            (aufgegangen if richtig else nicht).append(eintrag)
    aufgegangen.sort(key=lambda g: abs(g["pp"]), reverse=True)
    nicht.sort(key=lambda g: abs(g["pp"]), reverse=True)
    return {
        "spiel_id": spiel_id, "datum": s["datum"], "heim": s["heim"], "auswaerts": s["auswaerts"],
        "endstand": f"{s['tore_heim']}:{s['tore_auswaerts']}" if s["tore_heim"] is not None else None,
        "ergebnis": erg, "tipp": tipp, "tipp_richtig": (tipp == erg) if tipp else None,
        "prognose": prognose, "prognose_richtig": (prognose == erg) if prognose else None,
        "ampel": bd.get("ampel") or (bew or {}).get("ampel"), "edge": (bd.get("edge") or {}).get(tipp) if tipp else None,
        "markt": fair, "brier_markt": b_markt, "stimmen": stimmen,
        "aufgegangen": aufgegangen[:4], "nicht_aufgegangen": nicht[:4],
    }


def _zeile(n: dict, team: str) -> str:
    d = str(n["datum"] or "")
    datum = f"{d[8:10]}.{d[5:7]}." if len(d) >= 10 else d
    kopf = (f"- {datum}: {n['heim']} – {n['auswaerts']} {n['endstand'] or ''} "
            f"({R.AUSGANG_NAME[n['ergebnis']]}).")
    teile = [kopf]
    if n["tipp"]:
        teile.append(f"Tipp der App {n['tipp']} {'traf' if n['tipp_richtig'] else 'traf nicht'}"
                     + (f" (Edge {_p(n['edge'])})" if n.get("edge") is not None else "") + ".")
    if n.get("markt"):
        besser = [st["name"] for st in n["stimmen"] if st.get("besser_als_markt")]
        schlechter = [st["name"] for st in n["stimmen"] if st.get("besser_als_markt") is False]
        if besser or schlechter:
            teile.append("Näher am Ergebnis als der Markt: " + (", ".join(besser) or "niemand")
                         + (f"; weiter weg: {', '.join(schlechter)}" if schlechter else "") + ".")
    if n["aufgegangen"]:
        g = n["aufgegangen"][0]
        teile.append(f"Aufgegangen: „{g['faktor']}“ ({g['modell']}, {g['pp']:+.0f} Pp auf {g['ausgang']}).")
    if n["nicht_aufgegangen"]:
        g = n["nicht_aufgegangen"][0]
        teile.append(f"Nicht aufgegangen: „{g['faktor']}“ ({g['modell']}, {g['pp']:+.0f} Pp auf {g['ausgang']}).")
    return " ".join(teile)


def fuer_team(db, team: str, vor: str, anzahl: int = 2) -> list[dict]:
    """Die letzten ``anzahl`` Nachbetrachtungen eines Teams vor dem Zeitpunkt ``vor`` (ISO)."""
    aus = []
    for s in db.alle("SELECT id FROM spiele WHERE (heim=? OR auswaerts=?) AND ergebnis IS NOT NULL AND anpfiff < ? "
                     "AND analyse_status NOT IN ('neu', 'abgewaehlt') ORDER BY anpfiff DESC LIMIT ?",
                     (team, team, vor, anzahl * 3)):
        n = fuer_spiel(db, s["id"])
        if n:
            aus.append(n)
        if len(aus) >= anzahl:
            break
    return aus


def rueckblick_text(db, spiel: dict, anzahl: int = 2) -> list[str] | None:
    """Abschnitt „Rückblick“ fürs Datenpaket: frühere Analysen beider Teams und was daraus wurde."""
    zeilen = []
    gesehen = set()
    for team in (spiel["heim"], spiel["auswaerts"]):
        for n in fuer_team(db, team, spiel["anpfiff"], anzahl):
            if n["spiel_id"] in gesehen:
                continue
            gesehen.add(n["spiel_id"])
            zeilen.append(_zeile(n, team))
    if not zeilen:
        return None
    return ["[Rückblick: frühere Analysen dieser Teams und was daraus wurde] (Quelle: Logbuch der App)", *zeilen,
            "- Nutze das als Hinweis auf wiederkehrende Fehleinschätzungen (z. B. Heimstärke unterschätzt), "
            "nicht als Regel – ein Spiel ist eine kleine Stichprobe."]
