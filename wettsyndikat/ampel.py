"""Konsens, Edge, Streuung und Ampel (Abschnitt 6) – vollständig im Code.

Regeln (Reihenfolge = Reihenfolge der Codes bei „erste verletzte Regel"):
  E  Edge bei der aktuellen Tipico-Quote mindestens MIN_EDGE
  U  Plausibel: Edge höchstens MAX_EDGE (15 %); ein Unentschieden nur, wenn auch Statistikmodell und
     Elo es über der fairen Marktwahrscheinlichkeit sehen
  R  Beide Modelle sehen den Ausgang über der fairen Marktwahrscheinlichkeit
  S  Streuung für diesen Ausgang höchstens MAX_STREUUNG
  G  Mindestens ein belegter Grund, als „nein" oder „teilweise" eingepreist
     markiert, von mindestens zwei Modellen genannt oder in Runde 2 nicht
     widerlegt
  Q  Tipico-Quote im QUOTENBEREICH
  A  Analyse vollständig: alle Runden, beide Modelle, offizielle
     Aufstellungen berücksichtigt
  L  Kein Limit erreicht, höchstens eine Wette pro Spiel

Dämpfung: Für Edge und Mindestquote zählt der Konsens nicht roh, sondern zum fairen Markt hin gezogen –
beim Unentschieden und bei Außenseitern (Tipico-Quote ab AUSSENSEITER_AB) nur zur Hälfte der Abweichung.
Grund: An den ersten 38 abgerechneten Spielen (Dezember 2026) verschlechterte jede KI-Abweichung vom Markt
die Vorhersage (Log-Loss), und kleine Abweichungen bei hohen Quoten ergaben übergroße Edges (X bei
Man City – Hull: 31 %). Der rohe Konsens bleibt für Brier, Prognose und Auswertung erhalten.

Umsetzung von Regel G im Code: Ein Grund zählt, wenn er im Datenblock der
letzten Runde steht (für den Ausgang, mit positiven Prozentpunkten, Quelle
angegeben, eingepreist „nein"/„teilweise") und entweder ein zweites Modell
einen ähnlichen Grund für denselben Ausgang nennt, oder derselbe Grund schon
in Runde 1 stand und die Kritik-Runde überstanden hat (nach den Regeln von
Runde 3 fliegen widerlegte Fakten samt Anpassung raus).
"""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Mapping

from . import rechnung as R
from . import tipps, zeit
from .config import MODELLE, Konfig
from .db import AKTIVE_STATUS, DB
from .sperren import limit_status

REGEL_CODES = ("E", "U", "R", "S", "G", "Q", "A", "L")
REGEL_TEXT = {
    "E": "Edge bei der aktuellen Tipico-Quote mindestens MIN_EDGE",
    "U": "Plausibel: Edge höchstens MAX_EDGE; Unentschieden nur mit Statistikmodell und Elo",
    "R": "Alle Analysten über der fairen Marktwahrscheinlichkeit",
    "S": "Streuung höchstens MAX_STREUUNG",
    "G": "Mindestens ein belegter, nicht eingepreister Grund (2 Modelle oder nicht widerlegt)",
    "Q": "Tipico-Quote im Quotenbereich",
    "A": "Analyse vollständig inkl. offizieller Aufstellungen",
    "L": "Kein Limit erreicht, höchstens eine Wette pro Spiel",
}

_STOPP = {
    "der", "die", "das", "und", "oder", "ist", "sind", "ein", "eine", "einen", "nicht", "mit", "von", "vom",
    "für", "fur", "auf", "bei", "den", "dem", "des", "im", "in", "zu", "zum", "zur", "als", "auch", "noch",
    "the", "and", "of", "for", "to", "is", "a", "an", "on", "at", "heim", "gast", "team", "spiel", "faktor",
}


def _tokens(text: str) -> set[str]:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    woerter = re.findall(r"[a-z0-9]{3,}", t)
    return {w for w in woerter if w not in _STOPP}


def aehnlich(a: str, b: str, schwelle: float) -> bool:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    schnitt = len(ta & tb)
    jaccard = schnitt / len(ta | tb)
    overlap = schnitt / min(len(ta), len(tb))
    return jaccard >= schwelle or (schnitt >= 2 and overlap >= 0.6)


def _belegt(anp: Mapping[str, Any]) -> bool:
    q = str(anp.get("quelle", "")).strip().lower()
    return bool(q) and "nicht gefunden" not in q and q not in ("-", "–", "keine", "none", "n/a", "unbekannt")


def regel_g(ausgang: str, letzte: Mapping[str, dict], erste: Mapping[str, dict], schwelle: float) -> tuple[bool, str]:
    """Prüft Regel G für einen Ausgang. ``letzte``/``erste``: geprüfte Datenblöcke je Modell."""
    kandidaten = []
    for m, blk in letzte.items():
        for anp in blk.get("anpassungen", []):
            if (
                anp.get("ausgang") == ausgang
                and float(anp.get("prozentpunkte", 0)) > 0
                and anp.get("eingepreist") in ("nein", "teilweise")
                and _belegt(anp)
            ):
                kandidaten.append((m, anp))
    if not kandidaten:
        return False, "kein belegter, nicht eingepreister Grund für diesen Ausgang"
    for m, anp in kandidaten:
        for m2, anp2 in kandidaten:
            if m2 != m and aehnlich(anp["faktor"], anp2["faktor"], schwelle):
                return True, f"„{anp['faktor']}“ von {m} und {m2} genannt"
    for m, anp in kandidaten:
        for alt in erste.get(m, {}).get("anpassungen", []):
            if alt.get("ausgang") == ausgang and aehnlich(anp["faktor"], alt.get("faktor", ""), schwelle):
                return True, f"„{anp['faktor']}“ ({m}) seit Runde 1, in der Kritik nicht widerlegt"
    return False, "Gründe nur von einem Modell und erst nach der Kritik-Runde genannt"


def daempfen(kons: Mapping[str, float], fair: Mapping[str, float] | None, tipico: Mapping[str, float] | None,
             cfg: Konfig) -> dict[str, float]:
    """Konsens für Edge und Mindestquote: beim Unentschieden und bei Außenseitern nur ein Teil der
    Abweichung vom fairen Markt (Faktor 1 = keine Dämpfung). Wieder auf 100 % normiert."""
    if not fair:
        return dict(kons)
    remis = float(cfg.e("regeln.remis_daempfung", 0.5) if cfg.e("regeln.remis_daempfung") is not None else 0.5)
    aussen = float(cfg.e("regeln.aussenseiter_daempfung", 0.5) if cfg.e("regeln.aussenseiter_daempfung") is not None else 0.5)
    ab = float(cfg.e("regeln.aussenseiter_ab", 4.0) or 4.0)
    p = {}
    for a in R.AUSGAENGE:
        k = 1.0
        if a == "X":
            k = min(k, remis)
        if tipico and tipico.get(a) and float(tipico[a]) >= ab:
            k = min(k, aussen)
        k = max(0.0, min(1.0, k))
        p[a] = max(1e-6, float(fair[a]) + k * (float(kons[a]) - float(fair[a])))
    s = sum(p.values())
    return {a: v / s for a, v in p.items()}


def regel_u(ausgang: str, edge: float, fair: Mapping[str, float], modell: Mapping[str, Any] | None,
            cfg: Konfig) -> dict:
    """Regel U (Plausibilität): kein übergroßer Edge; ein Unentschieden braucht Statistikmodell und Elo."""
    max_edge = float(cfg.e("regeln.max_edge", 0.15) or 0.15)
    if edge > max_edge + 1e-12:
        return {"ok": False, "text": f"Edge {R.prozent_text(edge)} über {R.prozent_text(max_edge, 0)} – "
                                     "vermutlich Fehleinschätzung, kein Value"}
    if ausgang != "X" or cfg.e("regeln.remis_modell_pflicht") is False:
        return {"ok": True, "text": f"Edge plausibel (bis {R.prozent_text(max_edge, 0)})"}
    stimmen = []
    if modell and isinstance(modell.get("p"), Mapping) and not modell.get("nur_elo"):
        stimmen.append(("Statistikmodell", float(modell["p"]["X"])))
    elo = (modell or {}).get("elo")
    if isinstance(elo, Mapping) and isinstance(elo.get("p"), Mapping):
        stimmen.append(("Elo", float(elo["p"]["X"])))
    if not stimmen:
        return {"ok": False, "text": "Unentschieden ohne Statistikmodell und Elo – nicht bestätigt"}
    gegen = [n for n, p in stimmen if p <= float(fair["X"])]
    if gegen:
        return {"ok": False, "text": "Unentschieden nicht bestätigt von " + ", ".join(gegen)
                                     + f" (fair {R.prozent_text(float(fair['X']))})"}
    return {"ok": True, "text": "Unentschieden von " + " und ".join(n for n, _ in stimmen) + " bestätigt"}


def runden_schluessel(kaltstart: bool) -> dict[str, tuple[str, ...]]:
    if kaltstart:
        return {"erste": ("1+4",), "kritik": ("2+3",), "final": ("2+3",), "update": ("4",)}
    return {"erste": ("1",), "kritik": ("2",), "final": ("3",), "update": ("4",)}


def bewerte_daten(
    *,
    cfg: Konfig,
    kaltstart: bool,
    analyse_status: str,
    referenz: Mapping[str, float] | None,
    tipico: Mapping[str, float] | None,
    bloecke: Mapping[str, Mapping[str, dict]],
    runden_status: Mapping[str, Mapping[str, str]],
    aufstellungen_offiziell: bool,
    limit_gesperrt: bool,
    limit_grund: str | None,
    wette_vorhanden: bool,
    r1_mit_aufstellung: bool = False,
    modell: Mapping[str, Any] | None = None,
) -> dict:
    """Reiner Rechenkern der Ampel (ohne Datenbank – gut testbar).

    ``bloecke[modell][runde]``: geprüfte Datenblöcke; ``runden_status[modell][runde]``.
    """
    rs = runden_schluessel(kaltstart)
    min_edge = cfg.f("regeln.min_edge_kaltstart") if kaltstart else cfg.f("regeln.min_edge")
    steuer = float(cfg.e("wettsteuer", 0.0) or 0.0)
    out: dict[str, Any] = {
        "kaltstart": kaltstart,
        "min_edge": min_edge,
        "ampel": "gelb",
        "code": None,
        "grund": None,
        "empfehlung": None,
        "mindestquote": None,
        "bester_tipp": None,
        "bester_edge": None,
        "regeln": {},
        "fair": None,
        "konsens": None,
        "konsens_r1": None,
        "streuung": None,
        "edge": None,
        "mindestquoten": None,
        "modelle_r1": {},
        "modelle_letzte": {},
        "basis_runde": None,
        "argumente": {},
        "schatten": None,
    }

    def ergebnis(ampel: str, code: str | None, grund: str) -> dict:
        out.update(ampel=ampel, code=code, grund=grund)
        return out

    # 1. Fehlgeschlagene Runden -> Rot A „Modell fehlt"
    fehlend = []
    for m in MODELLE:
        for r, st in runden_status.get(m, {}).items():
            if st == "fehlgeschlagen":
                fehlend.append(f"{m} (Runde {r})")
    if analyse_status == "unvollstaendig":
        return ergebnis("rot", "A", "Analyse unvollständig")

    if referenz:
        out["fair"] = R.faire_wahrscheinlichkeiten(referenz)

    # Zahlen je Modell einsammeln
    erste_bl: dict[str, dict] = {}
    letzte_bl: dict[str, dict] = {}
    for m in MODELLE:
        mb = bloecke.get(m, {})
        for r in rs["erste"]:
            if r in mb:
                erste_bl[m] = mb[r]
        for r in rs["update"] + rs["final"]:
            if r in mb and m not in letzte_bl:
                letzte_bl[m] = mb[r]
                out.setdefault("_basis", set()).add(r)
    basis = sorted(out.pop("_basis", set()))
    out["basis_runde"] = "/".join(basis) if basis else None
    for m, blk in erste_bl.items():
        out["modelle_r1"][m] = blk["p"]
    for m, blk in letzte_bl.items():
        out["modelle_letzte"][m] = blk["p"]
        out["argumente"][m] = {
            "anpassungen": blk.get("anpassungen", []),
            "gegenargument": blk.get("gegenargument", ""),
            "sicherheit": blk.get("sicherheit", ""),
            "tendenz": blk.get("tendenz", ""),
            "runde": blk.get("runde"),
        }

    gewichte = cfg.gewichte()
    if len(erste_bl) == len(MODELLE):
        out["konsens_r1"] = R.konsens({m: _anteile(b) for m, b in erste_bl.items()}, gewichte)

    if fehlend:
        return ergebnis("rot", "A", "Modell fehlt: " + ", ".join(fehlend))
    if analyse_status in ("neu", "abgewaehlt"):
        return ergebnis("gelb", None, "Analyse noch nicht gestartet")
    if not referenz:
        return ergebnis("gelb", None, "Referenzquote nicht gefunden – bitte prüfen oder manuell eintragen")
    if len(letzte_bl) < len(MODELLE):
        return ergebnis("gelb", None, "Analyse läuft")

    anteile = {m: _anteile(b) for m, b in letzte_bl.items()}
    kons = R.konsens(anteile, gewichte)
    streu = R.streuung(anteile)
    out["konsens"] = kons
    out["streuung"] = streu
    fair = out["fair"]
    wett_p = daempfen(kons, fair, tipico, cfg)
    out["konsens_wette"] = wett_p
    out["mindestquoten"] = {a: R.mindestquote(wett_p[a], min_edge, steuer) for a in R.AUSGAENGE}

    if not tipico:
        return ergebnis("gelb", None, "Tipico-Quote nicht gefunden – bitte prüfen oder manuell eintragen")

    edges = {a: R.edge(wett_p[a], tipico[a], steuer) for a in R.AUSGAENGE}
    out["edge"] = edges
    bester = max(R.AUSGAENGE, key=lambda a: edges[a])
    out["bester_tipp"] = bester
    out["bester_edge"] = edges[bester]
    out["schatten"] = {"tipp": bester, "quote": float(tipico[bester]), "edge": edges[bester]}

    # Regel A: alle Runden + offizielle Aufstellungen
    update_fertig = all(
        any(runden_status.get(m, {}).get(r) == "fertig" for r in rs["update"]) for m in MODELLE
    )
    erste_mit_aufstellung = kaltstart and bool(r1_mit_aufstellung) and all(
        runden_status.get(m, {}).get("1+4") == "fertig" for m in MODELLE
    )
    vorbereitung_fertig = all(
        any(runden_status.get(m, {}).get(r) == "fertig" for r in rs[phase])
        for m in MODELLE for phase in ("erste", "kritik", "final")
    )
    a_ok = vorbereitung_fertig and aufstellungen_offiziell and (update_fertig or erste_mit_aufstellung)
    a_text = "Runden laufen"
    if vorbereitung_fertig:
        a_text = "vollständig" if a_ok else ("Runde 4 steht aus" if aufstellungen_offiziell else "Aufstellungen fehlen noch")

    l_ok = not limit_gesperrt and not wette_vorhanden
    l_text = "frei" if l_ok else (limit_grund or "Auf dieses Spiel wurde bereits gewettet")

    qmin, qmax = cfg.f("regeln.quote_min"), cfg.f("regeln.quote_max")
    max_streu = cfg.f("regeln.max_streuung")
    schwelle = cfg.f("regeln.grund_aehnlichkeit")
    gruen = []
    for a in R.AUSGAENGE:
        reg: dict[str, dict] = {}
        reg["E"] = {
            "ok": edges[a] >= min_edge - 1e-12,
            "text": f"Edge {R.prozent_text(edges[a])} (min. {R.prozent_text(min_edge, 0)})",
        }
        reg["U"] = regel_u(a, edges[a], fair, modell, cfg)
        ueber = {m: anteile[m][a] > fair[a] for m in MODELLE}
        reg["R"] = {
            "ok": all(ueber.values()),
            "text": "beide über fair" if all(ueber.values())
            else "nicht über fair: " + ", ".join(m for m, ok in ueber.items() if not ok),
        }
        reg["S"] = {
            "ok": streu[a] * 100 <= max_streu + 1e-9,
            "text": f"Streuung {R.runden(streu[a] * 100, 1):g} Pp (max. {max_streu:g})",
        }
        g_ok, g_text = regel_g(a, letzte_bl, erste_bl, schwelle)
        reg["G"] = {"ok": g_ok, "text": g_text}
        q = float(tipico[a])
        reg["Q"] = {"ok": qmin - 1e-9 <= q <= qmax + 1e-9, "text": f"Quote {q:.2f} (Bereich {qmin:.2f}–{qmax:.2f})"}
        reg["A"] = {"ok": a_ok, "text": a_text}
        reg["L"] = {"ok": l_ok, "text": l_text}
        out["regeln"][a] = reg
        if all(v["ok"] for v in reg.values()):
            gruen.append(a)

    if gruen:
        tipp = max(gruen, key=lambda a: edges[a])
        out["empfehlung"] = tipp
        out["mindestquote"] = out["mindestquoten"][tipp]
        return ergebnis("gruen", None, f"Empfehlung: {R.AUSGANG_NAME[tipp]} ({tipp})")

    out["mindestquote"] = out["mindestquoten"][bester]
    reg_b = out["regeln"][bester]
    erste_verletzung = next(c for c in REGEL_CODES if not reg_b[c]["ok"])
    if not a_ok:
        # Gelb, solange Runden laufen oder Aufstellungen fehlen
        vorl = next((c for c in REGEL_CODES if c != "A" and not reg_b[c]["ok"]), None)
        zusatz = f" (vorläufig: Regel {vorl} verletzt – {reg_b[vorl]['text']})" if vorl else " (vorläufig alle anderen Regeln erfüllt)"
        return ergebnis("gelb", None, a_text + zusatz)
    return ergebnis("rot", erste_verletzung, f"Regel {erste_verletzung}: {reg_b[erste_verletzung]['text']}")


# -- Anzeige-Stufe ------------------------------------------------------------------
# Die Regeln oben bleiben streng: Nur „gruen“ ist eine Wettempfehlung (Autopilot,
# Value-Hinweis, Wettzettel ohne Warnung). Für die Anzeige wird „rot“ aufgeteilt,
# damit nicht jedes Spiel ohne Value wie ein Fehler aussieht:
#   rot      – echtes Hindernis: Analyse/Modell fehlt (A) oder Limit/Wette vorhanden (L)
#   knapp    – Edge positiv, aber unter MIN_EDGE, oder Edge reicht und eine
#              weiche Regel (R, S, G) fehlt
#   neutral  – kein Value: Tipico zahlt weniger als fair (normal wegen der Marge)
#              oder die Quote liegt außerhalb des Quotenbereichs
SPERR_CODES = ("A", "L")


def anzeige(ampel: str | None, code: str | None, daten: Mapping[str, Any] | None,
            knapp_ab: float = 0.0) -> dict | None:
    """Stufe, Kurztext und Erklärung für die Oberfläche (ändert keine Regel)."""
    if not ampel:
        return None
    d = daten or {}
    if ampel == "gruen":
        return {"stufe": "gruen", "text": "Value", "titel": d.get("grund") or "Alle Regeln erfüllt"}
    if ampel == "gelb":
        return {"stufe": "gelb", "text": "offen", "titel": d.get("grund") or "Bewertung steht noch aus"}
    if code in SPERR_CODES:
        return {"stufe": "rot", "text": f"Rot ({code})", "titel": d.get("grund") or ""}
    edge, min_edge = d.get("bester_edge"), d.get("min_edge")
    tipp = d.get("bester_tipp")
    if edge is None:
        return {"stufe": "neutral", "text": "kein Value", "titel": d.get("grund") or ""}
    edge_txt = R.prozent_text(edge)
    if code == "U":
        return {"stufe": "neutral", "text": "Edge unplausibel" if "Edge" in (d.get("grund") or "") else "X unbestätigt",
                "titel": f"Bester Ausgang {tipp}: {d.get('grund') or ''}".strip()}
    if code == "Q":
        return {"stufe": "neutral", "text": "Quote außerhalb",
                "titel": f"Bester Ausgang {tipp}: {d.get('grund') or ''}".strip()}
    if edge > knapp_ab and code in ("E", "R", "S", "G"):
        if code == "E":
            titel = f"Edge {edge_txt} auf {tipp} – positiv, aber unter dem Mindest-Edge {R.prozent_text(min_edge, 0)}"
        else:
            titel = f"Edge {edge_txt} auf {tipp} reicht, aber {d.get('grund') or 'eine Regel fehlt'}"
        return {"stufe": "knapp", "text": f"knapp {tipp}", "titel": titel}
    return {"stufe": "neutral", "text": "kein Value",
            "titel": f"Bester Edge {edge_txt} auf {tipp}: Tipico zahlt weniger als den fairen Preis. "
                     "Die Prognose zeigt trotzdem den wahrscheinlichsten Ausgang."}


def _anteile(blk: Mapping[str, Any]) -> dict[str, float]:
    p = {a: float(blk["p"][a]) for a in R.AUSGAENGE}
    s = sum(p.values())
    return {a: p[a] / s for a in R.AUSGAENGE}


def _quoten(row: dict | None) -> dict[str, float] | None:
    if not row or row.get("q1") is None:
        return None
    return {"1": float(row["q1"]), "X": float(row["qx"]), "2": float(row["q2"])}


def bewerte(db: DB, cfg: Konfig, spiel_id: str, *, speichern: bool = True) -> dict:
    """Sammelt alle Daten eines Spiels aus der Datenbank und bewertet es."""
    spiel = db.spiel(spiel_id)
    if spiel is None:
        raise KeyError(spiel_id)
    bloecke: dict[str, dict[str, dict]] = {m: {} for m in MODELLE}
    status: dict[str, dict[str, str]] = {m: {} for m in MODELLE}
    runden = db.runden_von(spiel_id)
    if (spiel["analyse_status"] == "fertig" and zeit.minuten_bis(spiel["anpfiff"]) <= 0
            and any(r["modell"] == "GPT" for r in runden)):
        bisher = db.letzte_bewertung(spiel_id)
        if bisher:
            return {**bisher["daten"], "archiviert": True}
    for r in runden:
        if r["modell"] not in MODELLE:
            continue
        status[r["modell"]][r["runde"]] = r["status"]
        if r["status"] == "fertig" and r["gueltig"] and r["datenblock"]:
            bloecke[r["modell"]][r["runde"]] = json.loads(r["datenblock"])
    ref_row = db.letzte_quoten(spiel_id, "referenz")
    tip_row = db.letzte_quoten(spiel_id, "tipico")
    st = limit_status(db, cfg)
    tormodell = _tormodell(db, spiel_id)
    ph = ",".join("?" * len(AKTIVE_STATUS))
    wette = db.wert(
        f"SELECT COUNT(*) FROM wetten WHERE spiel_id=? AND probelauf=0 AND status IN ({ph}) AND status != 'bestaetigt' "
        "AND status != 'wartet_fenster' AND status != 'rueckfrage'",
        (spiel_id, *AKTIVE_STATUS),
    )
    bew = bewerte_daten(
        cfg=cfg,
        kaltstart=bool(spiel["kaltstart"]),
        analyse_status=spiel["analyse_status"],
        referenz=_quoten(ref_row),
        tipico=_quoten(tip_row),
        bloecke=bloecke,
        runden_status=status,
        aufstellungen_offiziell=bool(spiel["aufstellungen_offiziell"]),
        limit_gesperrt=st.gesperrt,
        limit_grund=st.grund,
        wette_vorhanden=bool(wette),
        r1_mit_aufstellung=bool(spiel.get("r1_mit_aufstellung")),
        modell=tormodell,
    )
    bew["referenz"] = {"quoten": _quoten(ref_row), "anbieter": ref_row and ref_row["anbieter"],
                       "quelle": ref_row and ref_row["quelle"], "zeit": ref_row and ref_row["zeit"]}
    bew["tipico"] = {"quoten": _quoten(tip_row), "quelle": tip_row and tip_row["quelle"],
                     "zeit": tip_row and tip_row["zeit"]}
    if ref_row:
        bew["marge"] = R.marge(_quoten(ref_row))
    bew["modell"] = tormodell
    bew["ausfaelle"] = _ausfaelle(db, spiel_id)
    paket = _paket_json(db, spiel_id)
    bew["weitere_maerkte"] = paket.get("weitere_maerkte")
    bew["belastung"] = paket.get("belastung")
    bew["liga"] = spiel["liga"]
    bew["prognose"] = tipps.prognose(bew, **tipps.optionen(db, cfg, spiel["liga"]))   # Stand für die Tipp-Auswertung
    bew["anzeige"] = anzeige(bew.get("ampel"), bew.get("code"), bew, float(cfg.e("regeln.knapp_ab_edge", 0.0) or 0.0))
    if speichern:
        letzte = db.letzte_bewertung(spiel_id)
        if not letzte or _vergleich(letzte["daten"]) != _vergleich(bew):
            db.speichere_bewertung(spiel_id, bew)
    return bew


def _paket_json(db: DB, spiel_id: str) -> dict:
    roh = db.wert("SELECT json FROM datenpakete WHERE spiel_id=? AND art='paket' AND json IS NOT NULL "
                  "ORDER BY id DESC LIMIT 1", (spiel_id,))
    try:
        d = json.loads(roh or "{}")
    except (TypeError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _tormodell(db: DB, spiel_id: str) -> dict | None:
    """Statistikmodell aus dem letzten Datenpaket (``modell.py``)."""
    m = _paket_json(db, spiel_id).get("modell")
    return m if isinstance(m, dict) and m.get("p") else None


def _ausfaelle(db: DB, spiel_id: str) -> dict | None:
    """Verletzte und Gesperrte je Team aus dem letzten Datenpaket."""
    auf = _paket_json(db, spiel_id).get("aufstellung")
    if not isinstance(auf, dict):
        return None
    aus = {}
    for seite in ("heim", "auswaerts"):
        fehlend = (auf.get(seite) or {}).get("fehlend")
        if isinstance(fehlend, list):
            aus[seite] = [{"name": str(x.get("name", "?")), "art": str(x.get("art", ""))}
                          for x in fehlend if isinstance(x, dict)]
    return aus or None


def _vergleich(b: dict) -> str:
    return json.dumps({k: b.get(k) for k in ("ampel", "code", "grund", "konsens", "edge", "empfehlung", "tipico", "referenz")},
                      sort_keys=True, default=str)
