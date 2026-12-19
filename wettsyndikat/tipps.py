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


def optionen(db: Any, cfg: Any, liga: str | None = None) -> dict:
    """Einstellungen für ``prognose``: Modellgewicht (gelernt je Liga, sonst gesamt, sonst Standard), Einsätze, MIN_EDGE."""
    gelernt = db.zustand("tipps_modell_gewicht") if db is not None else None
    w = gelernt.get("gewicht") if isinstance(gelernt, dict) and gelernt.get("gewicht") is not None else None
    je_liga = (gelernt or {}).get("ligen") if isinstance(gelernt, dict) else None
    if liga and isinstance(je_liga, dict) and isinstance(je_liga.get(liga), dict) and je_liga[liga].get("gewicht") is not None:
        w = je_liga[liga]["gewicht"]
    if w is None:
        w = float(cfg.e("tipps.modell_gewicht", 0.25) or 0.0)
    anteil = cfg.e("modell.tore_modell_anteil")
    return {"modell_gewicht": float(w),
            "einsatz": (cfg.f("grenzen.standardeinsatz"), cfg.f("grenzen.max_einsatz")),
            "min_edge": cfg.f("regeln.min_edge"),
            "tore_anteil": float(0.1 if anteil is None else anteil)}


def _anteile(d: Mapping[str, Any] | None) -> dict[str, float] | None:
    if not d:
        return None
    try:
        p = {a: float(d[a]) for a in R.AUSGAENGE}
    except (KeyError, TypeError, ValueError):
        return None
    s = sum(p.values())
    return {a: v / s for a, v in p.items()} if s > 0 else None


def _gruende(bew: Mapping[str, Any], tipp: str, n: int = 3) -> list[dict]:
    """Die stärksten belegten Gründe der Analysten für den Tipp (ohne Doppelungen)."""
    from .ampel import aehnlich  # spät importiert: ampel braucht tipps nicht

    alle = []
    for m, arg in (bew.get("argumente") or {}).items():
        for anp in (arg or {}).get("anpassungen") or []:
            try:
                pp = float(anp.get("prozentpunkte", 0))
            except (TypeError, ValueError):
                continue
            if anp.get("ausgang") == tipp and pp > 0 and str(anp.get("faktor") or "").strip():
                alle.append({"faktor": str(anp["faktor"]).strip(), "prozentpunkte": pp, "modell": m,
                             "quelle": anp.get("quelle"), "eingepreist": anp.get("eingepreist")})
    alle.sort(key=lambda g: g["prozentpunkte"], reverse=True)
    aus: list[dict] = []
    for g in alle:
        doppelt = next((x for x in aus if aehnlich(x["faktor"], g["faktor"], 0.34)), None)
        if doppelt:
            if g["modell"] not in doppelt["modelle"]:
                doppelt["modelle"].append(g["modell"])
            continue
        aus.append({**g, "modelle": [g["modell"]]})
    return aus[:n]


def _gegenargument(bew: Mapping[str, Any]) -> str | None:
    for arg in (bew.get("argumente") or {}).values():
        t = str((arg or {}).get("gegenargument") or "").strip()
        if t and t not in ("…", "-", "–"):
            return t[:220]
    return None


def maerkte(modell: Mapping[str, Any] | None, min_edge: float = 0.04,
            weitere: Mapping[str, Any] | None = None, fair: Mapping[str, Any] | None = None,
            tore_anteil: float = 0.1) -> list[dict]:
    """Weitere Märkte: Über/Unter 2,5, beide treffen, Asiatisches Handicap, wahrscheinlichster Endstand.

    Grundlage ist die Torerwartung aus den Marktquoten (1X2 fair + Über/Unter von football-data), das
    Statistikmodell zählt nur mit ``tore_anteil`` (Standard 10 %) – im Historischen Check schlug der Markt
    das Modell bei Über/Unter in allen fünf Ligen. Ohne Über/Unter-Quote bleibt es beim Modell.
    Nur auf dem Papier, gesetzt wird weiterhin nur 1X2."""
    from .modell import torerwartung, verteilung
    from .daten.referenzmaerkte import fair_ueber
    ou = (weitere or {}).get("ueber_unter")
    te = torerwartung((modell or {}).get("tore"), fair, fair_ueber(ou), tore_anteil)
    if te and te.get("markt"):
        v = verteilung(te["heim"], te["gast"])
        modell = {**(modell or {}), **{k: v[k] for k in ("ueber_2_5", "unter_2_5", "beide_treffen", "nicht_beide",
                                                          "endstaende")},
                  "tore": {**((modell or {}).get("tore") or {}), "heim": te["heim"], "gast": te["gast"]}}
    if not modell or modell.get("ueber_2_5") is None:
        return []
    basis = (te or {}).get("basis") or "Statistikmodell"

    def eintrag(markt: str, p: float, gruppe: str, quote: float | None = None, fair: float | None = None,
                schluessel: str | None = None) -> dict:
        p = float(p)
        e = {"markt": markt, "gruppe": gruppe, "schluessel": schluessel, "wahrscheinlichkeit": p, "basis": basis,
             "faire_quote": round(1 / p, 2) if p > 0 else None,
             "lohnt_ab": R.mindestquote(p, min_edge) if p > 0 else None}
        if quote:
            e.update(quote=quote, quelle=(ou or {}).get("anbieter"), markt_fair=fair, edge=R.edge(p, quote),
                     value=R.edge(p, quote) >= min_edge)
        return e

    f_ue = None
    if ou:
        a, b = 1 / ou["ueber"], 1 / ou["unter"]
        f_ue = a / (a + b)
    aus = [
        eintrag("Über 2,5 Tore", modell["ueber_2_5"], "tore", ou and ou["ueber"], f_ue, "ueber"),
        eintrag("Unter 2,5 Tore", modell["unter_2_5"], "tore", ou and ou["unter"], f_ue is not None and 1 - f_ue or None, "unter"),
        eintrag("Beide treffen: ja", modell["beide_treffen"], "btts", schluessel="btts_ja"),
        eintrag("Beide treffen: nein", modell["nicht_beide"], "btts", schluessel="btts_nein"),
    ]
    ah = (weitere or {}).get("handicap")
    tore = modell.get("tore") or {}
    if ah and tore.get("heim") and tore.get("gast"):
        from .modell import handicap
        h = handicap(tore["heim"], tore["gast"], float(ah["linie"]), ah["heim"], ah["gast"])
        for seite, vorzeichen in (("heim", 1), ("gast", -1)):
            d = h[seite]
            linie = vorzeichen * float(ah["linie"])
            aus.append({"markt": f"Handicap {'Heim' if seite == 'heim' else 'Gast'} {linie:+.2f}".replace(".", ","),
                        "gruppe": "handicap", "schluessel": f"ah_{seite}", "linie": float(ah["linie"]),
                        "wahrscheinlichkeit": d["gewinn"], "rueckgabe": d["rueckgabe"], "verlust": d["verlust"],
                        "faire_quote": d["faire_quote"], "lohnt_ab": None, "quote": d["quote"],
                        "quelle": ah.get("anbieter"), "edge": d["erwartungswert"], "basis": basis,
                        "value": d["erwartungswert"] is not None and d["erwartungswert"] >= min_edge})
    for gruppe in ("tore", "btts", "handicap"):
        if not any(m["gruppe"] == gruppe for m in aus):
            continue
        paar = [m for m in aus if m["gruppe"] == gruppe]
        sortierung = (lambda m: m["edge"] if m.get("edge") is not None else -9) if gruppe == "handicap" else (lambda m: m["wahrscheinlichkeit"])
        max(paar, key=sortierung)["favorit"] = True
    es = (modell.get("endstaende") or [None])[0]
    if es:
        aus.append({**eintrag(f"Endstand {es['ergebnis']}", es["p"], "endstand"), "favorit": True})
    return aus


def quoten_trend(tipico: list[Mapping[str, Any]], referenz: list[Mapping[str, Any]], tipp: str) -> dict | None:
    """Quotenverlauf für den Tipp. ``tipico``/``referenz``: Zeilen der Tabelle ``quoten`` (alt → neu)."""
    tq = [{"zeit": r["zeit"], "quote": float(r[_SPALTE[tipp]])} for r in tipico if r.get(_SPALTE[tipp])]
    rf = []
    for r in referenz:
        try:
            fair = R.faire_wahrscheinlichkeiten({"1": r["q1"], "X": r["qx"], "2": r["q2"]})
        except (TypeError, ValueError, KeyError):
            continue
        rf.append({"zeit": r["zeit"], "fair": fair[tipp]})
    if len(tq) < 2 and len(rf) < 2:
        return {"tipico": tq, "referenz_fair": rf, "richtung": "unbekannt",
                "hinweis": "Noch zu wenige Quotenstände für einen Verlauf."}
    d_quote = (tq[-1]["quote"] / tq[0]["quote"] - 1) if len(tq) >= 2 else 0.0
    d_fair = (rf[-1]["fair"] - rf[0]["fair"]) * 100 if len(rf) >= 2 else 0.0
    if d_fair >= 1.0 or d_quote <= -0.03:
        richtung = "zum_tipp"
        hinweis = ("Der Markt bewegt sich in Richtung deines Tipps – die Quote fällt eher weiter. "
                   "Früher setzen ist hier meist besser.")
    elif d_fair <= -1.0 or d_quote >= 0.03:
        richtung = "gegen_tipp"
        hinweis = ("Der Markt läuft gegen den Tipp – kurz prüfen, ob es neue Nachrichten gibt (Ausfälle, "
                   "Aufstellung). Steht der Tipp, gibt es jetzt eine bessere Quote.")
    else:
        richtung = "stabil"
        hinweis = "Quote stabil – kein Zeitdruck."
    return {"tipico": tq, "referenz_fair": rf, "richtung": richtung, "hinweis": hinweis,
            "aenderung_quote": d_quote, "aenderung_fair_pp": d_fair}


_SPALTE = {"1": "q1", "X": "qx", "2": "q2"}


def prognose(bew: Mapping[str, Any] | None, *, modell_gewicht: float = 0.25,
             einsatz: tuple[float, float] = (1.0, 2.0), min_edge: float = 0.04,
             tore_anteil: float = 0.1) -> dict | None:
    """Prognose-Tipp aus einer Bewertung (``ampel.bewerte``). ``None`` ohne Analystenzahlen.

    Wahrscheinlichkeit = (1 − w) · Konsens der Analysten + w · Statistikmodell (falls vorhanden).
    """
    if not bew:
        return None
    kons = _anteile(bew.get("konsens"))
    basis = "letzte Runde"
    if not kons:
        kons = _anteile(bew.get("konsens_r1"))
        basis = "Runde 1"
    if not kons:
        return None
    mp = _anteile((bew.get("modell") or {}).get("p"))
    w = max(0.0, min(0.6, float(modell_gewicht))) if mp else 0.0
    mix = {a: (1 - w) * kons[a] + w * mp[a] for a in R.AUSGAENGE} if mp else dict(kons)
    tipp = max(R.AUSGAENGE, key=lambda a: mix[a])
    p = mix[tipp]
    sortiert = sorted(R.AUSGAENGE, key=lambda a: mix[a], reverse=True)
    zweit = sortiert[1]
    tq = ((bew.get("tipico") or {}).get("quoten") or {})
    quote = float(tq[tipp]) if tq.get(tipp) else None
    fair = bew.get("fair") or {}
    edge = R.edge(p, quote, float(bew.get("_steuer", 0.0))) if quote else None
    value = bew.get("ampel") == "gruen" and bew.get("empfehlung") == tipp
    tendenzen = {m: a.get("tendenz") for m, a in (bew.get("argumente") or {}).items() if a.get("tendenz")}
    einig = bool(tendenzen) and all(t == tipp for t in tendenzen.values())
    modell_tipp = max(R.AUSGAENGE, key=lambda a: mp[a]) if mp else None
    stimmen = dict(tendenzen)
    if modell_tipp:
        stimmen["Statistikmodell"] = modell_tipp
    if fair:
        stimmen["Markt"] = max(R.AUSGAENGE, key=lambda a: float(fair[a]))
    f_tipp = float(fair[tipp]) if fair.get(tipp) is not None else None
    signal = None
    if f_tipp is not None and mp and kons[tipp] - f_tipp >= 0.03 and mp[tipp] - f_tipp >= 0.03:
        signal = (f"Analysten und Statistikmodell sehen {R.AUSGANG_NAME[tipp]} deutlich über dem Markt "
                  f"(Markt {R.prozent_text(f_tipp)}) – starkes Signal.")
    elif (f_tipp is not None and mp and abs(kons[tipp] - f_tipp) >= 0.02 and abs(mp[tipp] - f_tipp) >= 0.02
          and (kons[tipp] - f_tipp) * (mp[tipp] - f_tipp) < 0):
        signal = "Analysten und Statistikmodell sind sich gegenüber dem Markt uneinig – eher vorsichtig."
    dc = "".join(sorted({tipp, zweit}, key=R.AUSGAENGE.index))
    p_dc = p + mix[zweit]
    st = stufe(p)
    ausweich = None
    if st == "offen":
        q_dc = None
        if tq.get(tipp) and tq.get(zweit):
            q_dc = round(1 / (1 / float(tq[tipp]) + 1 / float(tq[zweit])), 2)
        ausweich = {"tipp": dc, "wahrscheinlichkeit": p_dc, "quote_geschaetzt": q_dc,
                    "faire_quote": round(1 / p_dc, 2) if p_dc > 0 else None,
                    "text": f"Doppelte Chance {dc}: deckt zwei Ausgänge ab – kleinere Quote, deutlich sicherer."}
    standard, maximum = float(einsatz[0]), float(einsatz[1])
    if st == "stark" and edge is not None and edge > 0:
        vorschlag, v_grund = maximum, "Stufe „stark“ und positiver Edge"
    elif st == "offen":
        vorschlag, v_grund = standard, "Stufe „offen“ – nur Standardeinsatz (oder Doppelte Chance)"
    else:
        vorschlag, v_grund = standard, ("Standardeinsatz – Quote liegt unter dem fairen Wert"
                                        if edge is not None and edge <= 0 else "Standardeinsatz")
    return {
        "tipp": tipp,
        "verteilung": mix,
        "wahrscheinlichkeit": p,
        "p_analysten": kons[tipp],
        "p_modell": mp[tipp] if mp else None,
        "modell_gewicht": w,
        "modell_tipp": modell_tipp,
        "modell_einig": (modell_tipp == tipp) if modell_tipp else None,
        "stimmen": stimmen,
        "signal": signal,
        "stufe": st,
        "quote": quote,
        "edge": edge,
        "fair": f_tipp,
        "markt_abweichung": (p - f_tipp) if f_tipp is not None else None,
        "value": value,
        "einig": einig,
        "basis": basis,
        "doppelte_chance": dc,
        "p_doppelte_chance": p_dc,
        "ausweich": ausweich,
        "gruende": _gruende(bew, tipp),
        "gegenargument": _gegenargument(bew),
        "maerkte": maerkte(bew.get("modell"), min_edge, bew.get("weitere_maerkte"), fair, tore_anteil)
        + doppelte_chancen(mix, tq, fair, min_edge),
        "ausfaelle": bew.get("ausfaelle"),
        "einsatz_vorschlag": min(vorschlag, maximum),
        "einsatz_grund": v_grund,
    }


def doppelte_chancen(mix: Mapping[str, float], tq: Mapping[str, Any], fair: Mapping[str, Any],
                     min_edge: float = 0.04) -> list[dict]:
    """Doppelte Chance 1X, 12, X2 als Splitwette auf Tipico: Einsatz so auf zwei 1X2-Tipps verteilt, dass
    beide Ausgänge denselben Betrag zahlen. Quote = 1 / (1/q_a + 1/q_b) – das ist bei Tipico wirklich erreichbar."""
    aus = []
    for a, b in (("1", "X"), ("1", "2"), ("X", "2")):
        p = float(mix[a]) + float(mix[b])
        e = {"markt": f"Doppelte Chance {a}{b}", "gruppe": "dc", "schluessel": f"dc_{a}{b}", "tipp": a + b,
             "wahrscheinlichkeit": p, "faire_quote": round(1 / p, 2) if p > 0 else None,
             "lohnt_ab": R.mindestquote(p, min_edge) if p > 0 else None}
        if tq.get(a) and tq.get(b):
            q = 1 / (1 / float(tq[a]) + 1 / float(tq[b]))
            anteil_a = (1 / float(tq[a])) / (1 / float(tq[a]) + 1 / float(tq[b]))
            e.update(quote=round(q, 3), quelle="Tipico (Splitwette)", edge=R.edge(p, q), value=R.edge(p, q) >= min_edge,
                     split={a: round(anteil_a, 3), b: round(1 - anteil_a, 3)})
        if fair and fair.get(a) is not None and fair.get(b) is not None:
            e["markt_fair"] = float(fair[a]) + float(fair[b])
        aus.append(e)
    beste = max(aus, key=lambda m: m.get("edge") if m.get("edge") is not None else m["wahrscheinlichkeit"] - 9)
    beste["favorit"] = True
    return aus


def system_auszahlung(quoten: list[float], k: int, richtig: Iterable[bool], einsatz: float = 1.0) -> float:
    """Auszahlung einer Systemwette „k aus n“: ``einsatz`` verteilt sich gleich auf alle Reihen."""
    rf = list(richtig)
    reihen = list(combinations(range(len(quoten)), k))
    je_reihe = einsatz / len(reihen)
    return sum(je_reihe * prod(quoten[i] for i in r) for r in reihen if all(rf[i] for i in r))


def system(beine: list[Mapping[str, Any]], k: int | None = None, einsatz: float = 1.0) -> dict | None:
    """Systemwette „k aus n“ (Standard: n − 1 aus n) über alle 2ⁿ Ausgänge exakt durchgerechnet."""
    n = len(beine)
    if n < 3:
        return None
    k = k or n - 1
    quoten = [float(b["quote"]) for b in beine]
    ps = [float(b["wahrscheinlichkeit"]) for b in beine]
    reihen = len(list(combinations(range(n), k)))
    erwartet = p_plus = 0.0
    nach_treffern: dict[int, list[float]] = {}
    for maske in range(2 ** n):
        rf = [bool(maske >> i & 1) for i in range(n)]
        pw = prod(ps[i] if rf[i] else 1 - ps[i] for i in range(n))
        aus = system_auszahlung(quoten, k, rf, einsatz)
        erwartet += pw * aus
        if aus > einsatz:
            p_plus += pw
        nach_treffern.setdefault(sum(rf), []).append(aus)
    tabelle = [{"richtig": t, "auszahlung_min": round(min(v), 2), "auszahlung_max": round(max(v), 2)}
               for t, v in sorted(nach_treffern.items(), reverse=True) if t >= k]
    return {"name": f"System {k} aus {n}", "k": k, "n": n, "reihen": reihen, "einsatz": einsatz,
            "einsatz_je_reihe": round(einsatz / reihen, 4), "tabelle": tabelle,
            "p_mindestens_k": sum(prod(ps[i] if maske >> i & 1 else 1 - ps[i] for i in range(n))
                                  for maske in range(2 ** n) if bin(maske).count("1") >= k),
            "p_gewinn": p_plus, "edge": erwartet / einsatz - 1}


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
        "system": system(beine),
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
