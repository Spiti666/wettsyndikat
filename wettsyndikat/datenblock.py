"""Datenblock aus einer Modellantwort herausziehen und prüfen (Abschnitt 5.5).

Jede Antwort aus Runde 1, 3 und 4 endet mit einem JSON-Objekt zwischen den
Zeilen ``DATENBLOCK START`` und ``DATENBLOCK ENDE``. Die Prüfung hier ist die
einzige Stelle, an der Zahlen aus einer KI-Antwort in die App gelangen –
Texte werden nie als Befehl ausgeführt.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from .config import MODELLE
from .rechnung import AUSGAENGE

START = "DATENBLOCK START"
ENDE = "DATENBLOCK ENDE"
_START_MARKER = re.compile(re.escape(START), re.IGNORECASE | re.ASCII)
_ENDE_MARKER = re.compile(re.escape(ENDE), re.IGNORECASE | re.ASCII)
EINGEPREIST = ("ja", "teilweise", "nein", "unklar")
SICHERHEIT = ("niedrig", "mittel", "hoch")
TENDENZ = ("1", "X", "2", "keine")


@dataclass
class Pruefung:
    gueltig: bool
    daten: dict | None = None
    fehler: list[str] = field(default_factory=list)

    @property
    def fehlertext(self) -> str:
        return "; ".join(self.fehler)


def _zahl(wert: Any) -> float:
    if isinstance(wert, bool):
        raise ValueError("Wahrheitswert statt Zahl")
    if isinstance(wert, (int, float)):
        return float(wert)
    if isinstance(wert, str):
        s = wert.strip().replace("%", "").replace(",", ".").replace("+", "")
        s = s.replace("−", "-").replace("–", "-")
        return float(s)
    raise ValueError(f"keine Zahl: {wert!r}")


def _json_reparieren(text: str) -> str:
    # Typografische Anführungszeichen und Kommentare aus Chat-Oberflächen
    text = text.replace("“", '"').replace("”", '"').replace("„", '"')
    text = text.replace(" ", " ")
    text = re.sub(r",\s*([}\]])", r"\1", text)  # Komma vor schließender Klammer
    return text


def extrahiere(antwort: str) -> tuple[dict | None, str | None]:
    """Sucht den LETZTEN Datenblock in der Antwort und parst das JSON.

    Rückgabe: (daten, fehler)
    """
    if not antwort:
        return None, "Antwort ist leer"
    txt = antwort.replace("\r\n", "\n")
    starts = list(_START_MARKER.finditer(txt))
    if not starts:
        return None, "Zeile 'DATENBLOCK START' fehlt"
    s = starts[-1].end()
    ende = _ENDE_MARKER.search(txt, s)
    if ende is None:
        return None, "Zeile 'DATENBLOCK ENDE' fehlt"
    roh = txt[s:ende.start()]
    # Codeblöcke ```json … ``` entfernen
    roh = re.sub(r"```[a-zA-Z]*", "", roh)
    a, b = roh.find("{"), roh.rfind("}")
    if a < 0 or b <= a:
        return None, "kein JSON-Objekt zwischen START und ENDE"
    kandidat = roh[a:b + 1]
    for versuch in (kandidat, _json_reparieren(kandidat)):
        try:
            daten = json.loads(versuch)
            if not isinstance(daten, dict):
                return None, "Datenblock ist kein JSON-Objekt"
            return daten, None
        except json.JSONDecodeError as ex:
            letzter = ex
    return None, f"JSON ungültig: {letzter.msg} (Zeile {letzter.lineno}, Spalte {letzter.colno})"


def pruefe(
    antwort: str,
    *,
    modell: str,
    erlaubte_runden: tuple[int, ...],
    fair_prozent: Mapping[str, float] | None,
    max_pp_pro_grund: float = 4.0,
    max_pp_vom_markt: float = 8.0,
    toleranz_markt_pp: float = 0.1,
    summen_toleranz: float = 0.5,
    paarung_ok=None,
) -> Pruefung:
    """Extrahiert und prüft einen Datenblock vollständig.

    ``fair_prozent``: faire Marktwahrscheinlichkeit in Prozent je Ausgang.
    """
    daten, fehler = extrahiere(antwort)
    if daten is None:
        return Pruefung(False, None, [fehler or "unbekannter Fehler"])
    f: list[str] = []
    sauber: dict[str, Any] = {}

    # modell
    m = str(daten.get("modell", "")).strip()
    passend = next((n for n in MODELLE if n.lower() == m.lower()), None)
    if passend is None:
        f.append(f"modell '{m}' ist nicht einer der Analysten: {', '.join(MODELLE)}")
    elif passend != modell:
        f.append(f"modell '{m}' passt nicht zu {modell}")
    sauber["modell"] = modell

    # runde
    try:
        r = int(_zahl(daten.get("runde")))
        if r not in erlaubte_runden:
            f.append(f"runde {r} erwartet {'/'.join(map(str, erlaubte_runden))}")
        sauber["runde"] = r
    except (ValueError, TypeError):
        f.append("runde fehlt oder ist keine Zahl")

    sauber["spiel"] = str(daten.get("spiel", "")).strip()
    if not sauber["spiel"]:
        f.append("spiel fehlt")
    elif paarung_ok is not None and not paarung_ok(sauber["spiel"]):
        f.append(f"spiel „{sauber['spiel']}“ passt nicht zur analysierten Paarung")

    # Wahrscheinlichkeiten
    p: dict[str, float] = {}
    for a, schl in zip(AUSGAENGE, ("p_heim", "p_unentschieden", "p_auswaerts")):
        try:
            v = _zahl(daten.get(schl))
            if not 0.0 <= v <= 100.0:
                f.append(f"{schl} = {v} liegt nicht zwischen 0 und 100")
            p[a] = v
        except (ValueError, TypeError):
            f.append(f"{schl} fehlt oder ist keine Zahl")
    if len(p) == 3:
        summe = sum(p.values())
        if abs(summe - 100.0) > summen_toleranz + 1e-9:
            f.append(f"Summe der Wahrscheinlichkeiten ist {summe:.2f} statt 100")
        if fair_prozent:
            for a in AUSGAENGE:
                abw = abs(p[a] - float(fair_prozent[a]))
                if abw > max_pp_vom_markt + toleranz_markt_pp + 1e-9:
                    f.append(
                        f"Ausgang {a} weicht {abw:.1f} Prozentpunkte vom fairen Markt ab (max. {max_pp_vom_markt:g})"
                    )
    sauber["p"] = p

    # anpassungen
    anp_roh = daten.get("anpassungen", [])
    if anp_roh is None:
        anp_roh = []
    if not isinstance(anp_roh, list):
        f.append("anpassungen ist keine Liste")
        anp_roh = []
    anp = []
    for i, x in enumerate(anp_roh, 1):
        if not isinstance(x, dict):
            f.append(f"anpassung {i} ist kein Objekt")
            continue
        aus = str(x.get("ausgang", "")).strip().upper()
        if aus == "H":
            aus = "1"
        if aus == "A":
            aus = "2"
        if aus not in AUSGAENGE:
            f.append(f"anpassung {i}: ausgang '{x.get('ausgang')}' ist nicht 1, X oder 2")
        try:
            pp = _zahl(x.get("prozentpunkte"))
        except (ValueError, TypeError):
            f.append(f"anpassung {i}: prozentpunkte fehlen")
            pp = 0.0
        if abs(pp) > max_pp_pro_grund + 1e-9:
            f.append(f"anpassung {i}: {pp:g} Prozentpunkte überschreiten {max_pp_pro_grund:g}")
        ein = str(x.get("eingepreist", "")).strip().lower()
        if ein not in EINGEPREIST:
            f.append(f"anpassung {i}: eingepreist '{x.get('eingepreist')}' ungültig")
        anp.append(
            {
                "faktor": str(x.get("faktor", "")).strip(),
                "ausgang": aus,
                "prozentpunkte": pp,
                "quelle": str(x.get("quelle", "")).strip(),
                "eingepreist": ein,
            }
        )
    sauber["anpassungen"] = anp

    sich = str(daten.get("sicherheit", "")).strip().lower()
    if sich not in SICHERHEIT:
        f.append(f"sicherheit '{daten.get('sicherheit')}' ist nicht niedrig, mittel oder hoch")
    sauber["sicherheit"] = sich

    gegen = str(daten.get("gegenargument", "")).strip()
    if not gegen:
        f.append("gegenargument fehlt")
    sauber["gegenargument"] = gegen

    tend = str(daten.get("tendenz", "")).strip()
    tend = "keine" if tend.lower() == "keine" else tend.upper()
    if tend not in TENDENZ:
        f.append(f"tendenz '{daten.get('tendenz')}' ist nicht 1, X, 2 oder keine")
    sauber["tendenz"] = tend

    return Pruefung(not f, sauber, f)


def p_anteile(daten: Mapping[str, Any]) -> dict[str, float]:
    """Wahrscheinlichkeiten eines geprüften Blocks als Anteile, auf Summe 1 normiert."""
    p = {a: float(daten["p"][a]) for a in AUSGAENGE}
    s = sum(p.values())
    return {a: p[a] / s for a in AUSGAENGE}
