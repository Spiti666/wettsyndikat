"""Datenpaket schnüren (Abschnitt 2, Schritt 2).

Pro Spiel: Tabelle, Form, xG und xGA, Heim- und Auswärtsbilanz, Ausfälle,
Aufstellungen, direkte Duelle, Spielhinweise und Wetterprognose (FotMob),
1X2-Referenzquote (Oddsportal) und Tipico-Quote. Jede Angabe bekommt Quelle
und Uhrzeit. Beide Modelle erhalten dasselbe Paket.
"""
from __future__ import annotations

from typing import Any

from .. import modell as M
from .. import rechnung as R
from .. import zeit
from . import openmatchday as OM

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


def belastung_text(b: dict | None) -> str:
    if not b:
        return NF
    teile = []
    if b.get("ruhetage") is not None:
        vor = b.get("letztes") or {}
        teile.append(f"{_k1(b['ruhetage'])} Tage Pause seit {vor.get('wettbewerb', '?')} gegen {vor.get('gegner', '?')}")
    teile.append(f"{b.get('spiele_14_tage', 0)} Pflichtspiele in den letzten 14 Tagen")
    n = b.get("naechstes")
    if n:
        teile.append(f"nächstes Spiel in {_k1(n['tage'])} Tagen ({n.get('wettbewerb', '?')} gegen {n.get('gegner', '?')})")
    return "; ".join(teile)


def maerkte_text(w: dict, modell: dict | None, heim: str, fair: dict | None = None) -> list[str]:
    """Über/Unter und Handicap: Marktquote und Modellschätzung (nur Zusatzinformation, 1X2 bleibt der Markt)."""
    z = ["[Weitere Märkte, Referenz] (Quelle: football-data.co.uk – nur Information, gewettet wird 1X2)"]
    ou = w.get("ueber_unter")
    if ou:
        a, b = 1 / ou["ueber"], 1 / ou["unter"]
        z.append(f"- Über/Unter 2,5 ({ou['anbieter']}): Über {_q(ou['ueber'])}, Unter {_q(ou['unter'])}, "
                 f"fair Über {_p(a / (a + b))}" + (f"; Statistikmodell Über {_p(modell['ueber_2_5'])}"
                                                   if modell and modell.get("ueber_2_5") is not None else ""))
        mt = M.markt_tore(fair, a / (a + b))
        if mt:
            z.append(f"- Torerwartung laut Markt (aus 1X2 und Über/Unter, berechnet von der App): {heim} "
                     f"{_q(mt['heim'])} – Gast {_q(mt['gast'])}, zusammen {_q(mt['gesamt'])} Tore. "
                     "Im Historischen Check sagt der Markt Tore besser voraus als das Statistikmodell.")
    ah = w.get("handicap")
    if ah:
        linie = f"{ah['linie']:+.2f}".replace(".", ",")
        z.append(f"- Asiatisches Handicap ({ah['anbieter']}): {heim} {linie} zu {_q(ah['heim'])}, Gegenseite {_q(ah['gast'])}. "
                 "Die Linie zeigt, wie viele Tore Vorsprung der Markt dem Heimteam zutraut.")
    return z


def _fotmob_kontext(spielseite: dict, spiel: dict, teamnamen: dict[str, str]) -> dict[str, list[str]]:
    content = spielseite.get("content") or {}
    kontext: dict[str, list[str]] = {}
    anpfiff = zeit.parse(spiel["anpfiff"])
    duelle = []
    for duel in (content.get("h2h") or {}).get("matches") or []:
        status = duel.get("status") or {}
        if not status.get("finished") or status.get("cancelled") or status.get("awarded"):
            continue
        try:
            datum = zeit.parse((duel.get("time") or {}).get("utcTime") or status.get("utcTime"))
        except ValueError:
            continue
        heim, gast = duel.get("home") or {}, duel.get("away") or {}
        if datum and anpfiff and datum < anpfiff and status.get("scoreStr") and heim.get("name") and gast.get("name"):
            text = f"{zeit.lokal(datum):%d.%m.%Y}: {heim['name']} {status['scoreStr']} {gast['name']}"
            duelle.append((datum, text))
    if duelle:
        kontext["Direkte Duelle, letzte fünf beendete Begegnungen"] = [text for _, text in sorted(duelle, reverse=True)[:5]]

    hinweise = []
    for hinweis in (content.get("matchFacts") or {}).get("insights") or []:
        team = teamnamen.get(str(hinweis.get("teamId")))
        text = hinweis.get("text")
        if isinstance(text, str) and text.strip():
            hinweise.append((f"{team}: " if team else "") + " ".join(text.split())[:300])
    if hinweise:
        kontext["Spielbezogene Form- und Spielerhinweise"] = hinweise[:10]

    wetter = content.get("weather") or {}
    if isinstance(wetter.get("temperature"), (int, float)) and wetter.get("description"):
        kontext["Wetterprognose am Spielort"] = [f"{wetter['temperature']:g} °C, {wetter['description']}"]
    return kontext


def baue_paket(*, spiel: dict, referenz: dict | None, tipico: dict | None, tabelle: dict | None,
               tabelle_zeit: str | None, spielseite: dict | None, spielseite_zeit: str | None,
               aufstellung: dict | None, ligaprofil: str | None = None, elo: dict | None = None,
               belastung: dict | None = None, weitere_maerkte: dict | None = None, xg_form: dict | None = None,
               quotenverlauf: list[str] | None = None, rueckblick: list[str] | None = None) -> tuple[str, dict]:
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
    if quotenverlauf:
        z += quotenverlauf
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
    if xg_form:
        z += OM.text(xg_form, heim, gast)
        z.append("")
    tormodell = M.mit_elo(M.berechne(tabelle, hid, gid) if tabelle else None, elo)
    if tormodell:
        z += M.text(tormodell, heim, gast)
        z.append("")
    if belastung:
        z.append("[Belastung, alle Wettbewerbe ohne Testspiele] (Quelle: fotmob.com)")
        for key, name in (("heim", heim), ("auswaerts", gast)):
            z.append(f"- {name}: {belastung_text(belastung.get(key))}")
        z.append("")
    if weitere_maerkte:
        z += maerkte_text(weitere_maerkte, tormodell, heim, fair)
        z.append("")
    if ligaprofil:
        z.append(ligaprofil)
        z.append("")
    if rueckblick:
        z += rueckblick
        z.append("")

    sq = f"Quelle: fotmob.com, Stand {_uhr(spielseite_zeit)}"
    kontext = _fotmob_kontext(spielseite or {}, spiel, {hid: heim, gid: gast} if hid and gid else {})
    for titel, zeilen in kontext.items():
        z.append(f"[{titel}] ({sq})")
        z.extend(f"- {zeile}" for zeile in zeilen)
        z.append("")
    if aufstellung:
        z.append(f"[Verletzte und Gesperrte] ({sq})")
        for key, name in (("heim", heim), ("auswaerts", gast)):
            fehlend = (aufstellung.get(key) or {}).get("fehlend")
            if fehlend:
                z.append(f"- {name}: " + "; ".join(
                    f"{x['name']} ({x['art']}{', Saisonnote ' + _k1(x['note']) if x.get('note') else ''}"
                    f"{', Rückkehr: ' + x['rueckkehr'] if x.get('rueckkehr') else ''})" for x in fehlend))
            elif fehlend is not None:
                z.append(f"- {name}: keine gemeldet")
            else:
                z.append(f"- {name}: {NF}")
        z.append("")
        bew = {k: (aufstellung.get(k) or {}).get("bewertung") for k in ("heim", "auswaerts")}
        if any(bew.values()):
            z.append(f"[Spielerbewertungen – FotMob-Saisonnoten der erwarteten Startelf] ({sq})")
            for key, name in (("heim", heim), ("auswaerts", gast)):
                b = bew.get(key)
                if not b:
                    z.append(f"- {name}: {NF}")
                    continue
                teile = []
                if b.get("schnitt") is not None:
                    teile.append(f"Ø Saisonnote {_k1(b['schnitt'])} ({b['mit_note']} Spieler mit Note)")
                if b.get("beste"):
                    teile.append("beste: " + ", ".join(f"{x['name']} {_k1(x['note'])}" for x in b["beste"]))
                if b.get("schwaechste"):
                    teile.append("schwächste: " + ", ".join(f"{x['name']} {_k1(x['note'])}" for x in b["schwaechste"]))
                if b.get("marktwert"):
                    teile.append(f"Marktwert der Elf {b['marktwert'] / 1e6:.0f} Mio. €")
                if b.get("alter"):
                    teile.append(f"Ø Alter {_k1(b['alter'])}")
                z.append(f"- {name}: " + "; ".join(teile))
            z.append("- Die Noten zeigen auch, wie schwer ein Ausfall wiegt (Saisonnote bei den Verletzten und Gesperrten).")
            z.append("")
        letzte = str(aufstellung.get("typ") or "").lower() == "laststarting11"
        art = "OFFIZIELL" if aufstellung.get("offiziell") else (
            "letzte Startelf (noch keine Prognose)" if letzte else "voraussichtlich")
        quelle = "kicker.de" if aufstellung.get("quelle") == "kicker.de" else "fotmob.com"
        stand = _uhr(aufstellung.get("stand") or spielseite_zeit)
        url = f", {aufstellung['url']}" if aufstellung.get("url") else ""
        z.append(f"[Aufstellungen – {art}] (Quelle: {quelle}, Stand {stand}{url})")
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
        "fotmob_kontext": kontext, "modell": tormodell, "belastung": belastung, "weitere_maerkte": weitere_maerkte,
        "xg_form": xg_form,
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
        quelle = "kicker.de" if aufstellung.get("quelle") == "kicker.de" else "fotmob.com"
        url = f", {aufstellung['url']}" if aufstellung.get("url") else ""
        z.append(f"Aufstellungen ({art}, Quelle: {quelle}{url}):")
        for key, name in (("heim", spiel["heim"]), ("auswaerts", spiel["auswaerts"])):
            t = aufstellung.get(key) or {}
            z.append(f"- {name} ({t.get('formation') or '?'}): {', '.join(t.get('startelf') or []) or NF}")
            fehlend = t.get("fehlend") or []
            if fehlend:
                z.append(f"  fehlend: " + "; ".join(f"{x['name']} ({x['art']})" for x in fehlend))
    else:
        z.append(f"Aufstellungen: {NF}")
    return "\n".join(z)
