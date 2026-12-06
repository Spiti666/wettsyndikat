"""Datenpaket schnüren (Abschnitt 2, Schritt 2).

Pro Spiel: Tabelle, Form, xG und xGA, Heim- und Auswärtsbilanz, Verletzte und
Gesperrte, voraussichtliche/offizielle Aufstellungen (FotMob), 1X2-Referenz-
quote eines scharfen Anbieters (Oddsportal) und die Tipico-Quote. Jede Angabe
bekommt Quelle und Uhrzeit. Alle drei Modelle erhalten dasselbe Paket.
"""
from __future__ import annotations

from typing import Any

from .. import rechnung as R
from .. import zeit

NF = "nicht gefunden"


def _uhr(iso: str | None) -> str:
    return zeit.lokal(zeit.parse(iso)).strftime("%d.%m.%Y %H:%M") if iso else "–"


def _q(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def _k1(x: float) -> str:
    return f"{float(x):.1f}".replace(".", ",")


def _p(x: float) -> str:
    return R.prozent_text(x)


def _team_zeile(row: dict | None) -> str:
    if not row:
        return NF
    teile = [f"{row.get('played', '?')} Spiele", f"{row.get('wins', '?')} S / {row.get('draws', '?')} U / {row.get('losses', '?')} N",
             f"Tore {row.get('scoresStr', '?')}", f"{row.get('pts', '?')} Punkte"]
    return ", ".join(teile)


def quoten_text(titel: str, q: dict | None) -> list[str]:
    if not q or not q.get("quoten"):
        return [f"- {titel}: {NF}"]
    v = q["quoten"]
    anb = f"{q.get('anbieter')}, " if q.get("anbieter") else ""
    return [f"- {titel} ({anb}Quelle: {q.get('quelle', '?')}, Stand {_uhr(q.get('zeit'))}): "
            f"1 = {_q(v['1'])} | X = {_q(v['X'])} | 2 = {_q(v['2'])}"]


def baue_paket(*, spiel: dict, referenz: dict | None, tipico: dict | None, tabelle: dict | None,
               tabelle_zeit: str | None, spielseite: dict | None, spielseite_zeit: str | None,
               aufstellung: dict | None) -> tuple[str, dict]:
    """Liefert (Text für die Modelle, strukturierte Daten fürs Logbuch)."""
    heim, gast = spiel["heim"], spiel["auswaerts"]
    hid, gid = str(spiel.get("heim_id") or ""), str(spiel.get("auswaerts_id") or "")
    if spielseite and (not hid or not gid):
        gen = spielseite.get("general") or {}
        hid = str((gen.get("homeTeam") or {}).get("id") or hid)
        gid = str((gen.get("awayTeam") or {}).get("id") or gid)
    z: list[str] = []
    z.append(f"DATENPAKET – {heim} gegen {gast}")
    z.append(f"Wettbewerb: {spiel['liga']}, Anpfiff {_uhr(spiel['anpfiff'])} Uhr (deutsche Zeit). Markt: 1X2, reguläre Spielzeit.")
    z.append(f"Paket erstellt: {_uhr(zeit.iso(zeit.jetzt()))}")
    z.append("")

    z.append("[Quoten]")
    z += quoten_text("Referenzquote", referenz)
    fair = None
    if referenz and referenz.get("quoten"):
        fair = R.faire_wahrscheinlichkeiten(referenz["quoten"])
        z.append(f"- Marge der Referenz: {_p(R.marge(referenz['quoten']))}")
        z.append(f"- Faire Marktwahrscheinlichkeit (Marge entfernt, berechnet von der App): "
                 f"1 = {_p(fair['1'])} | X = {_p(fair['X'])} | 2 = {_p(fair['2'])}")
    else:
        z.append(f"- Faire Marktwahrscheinlichkeit: {NF}")
    z += quoten_text("Tipico-Quote", tipico)
    z.append("")

    tq = f"Quelle: fotmob.com, Stand {_uhr(tabelle_zeit)}"
    if tabelle:
        z.append(f"[Tabelle] ({tq})")
        for name, tid in ((heim, hid), (gast, gid)):
            row = tabelle.get("all", {}).get(tid)
            platz = f"Platz {row.get('idx')}, " if row else ""
            z.append(f"- {name}: {platz}{_team_zeile(row)}")
        z.append("")
        z.append(f"[Heim- und Auswärtsbilanz] ({tq})")
        z.append(f"- {heim} zu Hause: {_team_zeile(tabelle.get('home', {}).get(hid))}")
        z.append(f"- {gast} auswärts: {_team_zeile(tabelle.get('away', {}).get(gid))}")
        z.append("")
        z.append(f"[Form, letzte fünf Ligaspiele, älteste → neueste] ({tq})")
        for name, tid in ((heim, hid), (gast, gid)):
            form = tabelle.get("teamForm", {}).get(tid) or []
            if form:
                teile = []
                for f in form:
                    tt = f.get("tooltipText") or {}
                    erg = {"W": "S", "D": "U", "L": "N"}.get(f.get("resultString"), f.get("resultString", "?"))
                    teile.append(f"{erg} ({tt.get('homeTeam', '?')} {f.get('score', '?')} {tt.get('awayTeam', '?')})")
                z.append(f"- {name}: " + "; ".join(teile))
            else:
                z.append(f"- {name}: {NF}")
        z.append("")
        z.append(f"[xG und xGA, Saison] ({tq})")
        for name, tid in ((heim, hid), (gast, gid)):
            row = tabelle.get("xg", {}).get(tid)
            if row and row.get("xg") is not None:
                z.append(f"- {name}: xG {_k1(row['xg'])}, xGA {_k1(row.get('xgConceded', 0))}, "
                         f"erwartete Punkte {_k1(row.get('xPoints', 0))} (tatsächlich {row.get('pts', '?')}), "
                         f"Spiele {row.get('played', '?')}")
            else:
                z.append(f"- {name}: {NF}")
    else:
        z.append(f"[Tabelle, Bilanz, Form, xG] {NF}")
    z.append("")

    sq = f"Quelle: fotmob.com, Stand {_uhr(spielseite_zeit)}"
    if aufstellung:
        z.append(f"[Verletzte und Gesperrte] ({sq})")
        for key, name in (("heim", heim), ("auswaerts", gast)):
            fehlend = (aufstellung.get(key) or {}).get("fehlend") or []
            if fehlend:
                z.append(f"- {name}: " + "; ".join(
                    f"{x['name']} ({x['art']}{', Rückkehr: ' + x['rueckkehr'] if x.get('rueckkehr') else ''})" for x in fehlend))
            else:
                z.append(f"- {name}: keine gemeldet")
        z.append("")
        art = "OFFIZIELL" if aufstellung.get("offiziell") else "voraussichtlich"
        z.append(f"[Aufstellungen – {art}] ({sq})")
        if aufstellung.get("vorhanden"):
            for key, name in (("heim", heim), ("auswaerts", gast)):
                t = aufstellung.get(key) or {}
                elf = ", ".join(t.get("startelf") or []) or NF
                z.append(f"- {name} ({t.get('formation') or '?'}): {elf}")
        else:
            z.append(f"- {NF}")
    else:
        z.append(f"[Verletzte, Gesperrte, Aufstellungen] {NF}")

    daten: dict[str, Any] = {
        "referenz": referenz, "tipico": tipico, "fair": fair,
        "aufstellung": aufstellung, "tabelle_zeit": tabelle_zeit, "spielseite_zeit": spielseite_zeit,
    }
    return "\n".join(z), daten


def update_text(*, spiel: dict, aufstellung: dict | None, referenz: dict | None, tipico: dict | None,
                zeitpunkt: str) -> str:
    """Text für {UPDATE} in Runde 4: offizielle Aufstellungen + aktuelle Quoten."""
    z = [f"Stand {_uhr(zeitpunkt)} – {spiel['heim']} gegen {spiel['auswaerts']}"]
    z += quoten_text("Referenzquote aktuell", referenz)
    if referenz and referenz.get("quoten"):
        fair = R.faire_wahrscheinlichkeiten(referenz["quoten"])
        z.append(f"- Faire Marktwahrscheinlichkeit aktuell: 1 = {_p(fair['1'])} | X = {_p(fair['X'])} | 2 = {_p(fair['2'])}")
    z += quoten_text("Tipico-Quote aktuell", tipico)
    if aufstellung and aufstellung.get("vorhanden"):
        art = "offiziell" if aufstellung.get("offiziell") else "voraussichtlich"
        z.append(f"Aufstellungen ({art}, Quelle: fotmob.com):")
        for key, name in (("heim", spiel["heim"]), ("auswaerts", spiel["auswaerts"])):
            t = aufstellung.get(key) or {}
            z.append(f"- {name} ({t.get('formation') or '?'}): {', '.join(t.get('startelf') or []) or NF}")
            fehlend = t.get("fehlend") or []
            if fehlend:
                z.append(f"  fehlend: " + "; ".join(f"{x['name']} ({x['art']})" for x in fehlend))
    else:
        z.append(f"Aufstellungen: {NF}")
    return "\n".join(z)
