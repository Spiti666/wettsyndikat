"""Laden und Speichern der Konfigurationsdateien in ``config/``.

Prompts, Grenzwerte, Formel-Parameter und Selektoren liegen bewusst in
YAML-Dateien und nicht im Code, damit der Nutzer sie ändern kann
(Abschnitt 1.4 des Master-Prompts).
"""
from __future__ import annotations

import copy
import math
import os
import threading
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

PROJEKT = Path(__file__).resolve().parent.parent
CONFIG_DIR = Path(os.environ.get("WETTSYNDIKAT_CONFIG", PROJEKT / "config"))
DATEN_DIR = Path(os.environ.get("WETTSYNDIKAT_DATEN", PROJEKT / "daten"))
SCREENSHOT_DIR = DATEN_DIR / "screenshots"
DB_PFAD = DATEN_DIR / "wettsyndikat.sqlite"

MODELLE = ("Claude", "Gemini")

# Felder, bei denen ein HÖHERER Wert lockerer (riskanter) ist.
LOCKERER_WENN_HOEHER = {
    "grenzen.standardeinsatz",
    "grenzen.max_einsatz",
    "grenzen.max_tageseinsatz",
    "grenzen.tagesverlustlimit",
    "grenzen.wochenverlustlimit",
    "regeln.max_streuung",
    "regeln.quote_max",
    "regeln.max_pp_pro_grund",
    "regeln.max_pp_vom_markt",
    "regeln.toleranz_markt_pp",
    "autopilot.einsatz",
    "autopilot.mindestquote_toleranz",
    "regeln.summen_toleranz",
    "wettfenster.start_minuten_vor_anpfiff",
    "regeln.max_edge",
    "regeln.remis_daempfung",
    "regeln.aussenseiter_ab",
    "regeln.aussenseiter_daempfung",
}
# Felder, bei denen ein NIEDRIGERER Wert lockerer ist.
LOCKERER_WENN_NIEDRIGER = {
    "regeln.min_edge",
    "regeln.min_edge_kaltstart",
    "regeln.quote_min",
    "regeln.grund_aehnlichkeit",
    "wettfenster.ende_minuten_vor_anpfiff",
    "wettfenster.min_minuten_vor_anpfiff",
    "wettsteuer",
}

# Felder, die über die Oberfläche geändert werden dürfen (mit Typ).
EDITIERBAR: dict[str, type] = {
    **{f: float for f in LOCKERER_WENN_HOEHER | LOCKERER_WENN_NIEDRIGER},
    "probelauf": bool,
    "tipico_ausfuehrung": bool,
    "vorbereitung.aktiv": bool,
    "vorbereitung.tipico_anmeldung": bool,
    **{f"konsens.gewichte.{m}": float for m in MODELLE},
    **{f"adapter.{m}": str for m in MODELLE},
    **{f"api_modelle.{m}": str for m in MODELLE},
    "api_modelle.websuche": bool,
    "chrome.cdp_url": str,
    "autopilot.aktiv": bool,
    "autopilot.modus": str,
    "autopilot.einsatz": float,
    "autopilot.analyse_minuten_vor_anpfiff": float,
    "autopilot.mindestquote_toleranz": float,
    **{f"ki.{m}.{f}": str for m in MODELLE for f in ("modell", "effort")},
    "tipps.modell_gewicht": float,
    "regeln.knapp_ab_edge": float, "modell.elo_anteil": float, "tipps.min_spiele_liga_gewicht": int,
    "fruehquoten.aktiv": bool, "fruehquoten.hintergrund": bool, "fruehquoten.tage_voraus": int, "fruehquoten.referenz_intervall_std": float,
    "fruehquoten.tipico_ab_std": float, "fruehquoten.tipico_intervall_std": float, "fruehquoten.alarm_pp": float,
    "zusatzdaten.belastung": bool, "zusatzdaten.weitere_maerkte": bool, "zusatzdaten.historie_auffrischen": bool, "zusatzdaten.xg_form": bool,
    "ablauf.quoten_verlauf_intervall_min": float, "ablauf.aufstellung_pruefen_ab_min": float,
    "modell.tore_modell_anteil": float,
    "tipico_login.aktiv": bool, "tipico_login.minuten_vor_wette": float, "regeln.remis_modell_pflicht": bool,
}


def _yaml() -> YAML:
    y = YAML()  # round-trip: Kommentare bleiben beim Speichern erhalten
    y.preserve_quotes = True
    y.width = 4096
    y.allow_unicode = True
    return y


def _hole(d: Any, pfad: str) -> Any:
    cur = d
    for teil in pfad.split("."):
        if not isinstance(cur, dict) or teil not in cur:
            raise KeyError(pfad)
        cur = cur[teil]
    return cur


def _setze(d: Any, pfad: str, wert: Any) -> None:
    teile = pfad.split(".")
    cur = d
    for teil in teile[:-1]:
        cur = cur.setdefault(teil, {})
    cur[teile[-1]] = wert


class Konfig:
    """Hält alle Konfigurationsdateien im Speicher."""

    def __init__(self, verzeichnis: Path | None = None):
        self.verzeichnis = Path(verzeichnis or CONFIG_DIR)
        self._lock = threading.RLock()
        self.laden()

    # -- Laden -------------------------------------------------------------
    def _lade_datei(self, name: str) -> Any:
        with open(self.verzeichnis / name, encoding="utf-8") as f:
            return _yaml().load(f) or {}

    def laden(self) -> None:
        with self._lock:
            self._einstellungen = self._lade_datei("einstellungen.yaml")
            gewichte = self._einstellungen.get("konsens", {}).get("gewichte", {})
            if "GPT" in gewichte:
                aktiv = self.gewichte()
                gewichte.pop("GPT")
                gewichte.update(aktiv)
            for bereich in ("adapter", "api_modelle", "ki"):
                self._einstellungen.get(bereich, {}).pop("GPT", None)
            self._einstellungen.get("ki", {}).get("Claude", {}).pop("ersatzmodell", None)
            self.prompts = dict(self._lade_datei("prompts.yaml"))
            self.selektoren = self._lade_datei("selektoren.yaml")
            self.teams = self._lade_datei("teams.yaml")

    # -- Zugriff -----------------------------------------------------------
    def e(self, pfad: str, standard: Any = None) -> Any:
        """Wert aus einstellungen.yaml, z. B. ``e("grenzen.max_einsatz")``."""
        with self._lock:
            try:
                wert = _hole(self._einstellungen, pfad)
            except KeyError:
                return standard
            return wert

    def f(self, pfad: str) -> float:
        return float(self.e(pfad))

    def alle_einstellungen(self) -> dict:
        with self._lock:
            return _plain(self._einstellungen)

    def prompt(self, name: str) -> str:
        return str(self.prompts[name])

    def sel(self, pfad: str, standard: Any = None) -> Any:
        try:
            return _plain(_hole(self.selektoren, pfad))
        except KeyError:
            return standard

    def gewichte(self) -> dict[str, float]:
        gleich = 1 / len(MODELLE)
        g = {m: float(self.e(f"konsens.gewichte.{m}", gleich)) for m in MODELLE}
        summe = sum(g.values())
        if not summe:
            return dict.fromkeys(MODELLE, gleich)
        return {m: w / summe for m, w in g.items()}

    # -- Ändern ------------------------------------------------------------
    def lockerungen(self, aenderungen: dict[str, Any]) -> list[dict]:
        """Liefert alle Änderungen, die eine Grenze lockern (nach oben)."""
        aus = []
        for pfad, neu in aenderungen.items():
            alt = self.e(pfad)
            if pfad == "probelauf":
                if bool(alt) and not bool(neu):
                    aus.append({"feld": pfad, "alt": alt, "neu": neu})
                continue
            if pfad == "autopilot.aktiv":
                if not bool(alt) and bool(neu):
                    aus.append({"feld": pfad, "alt": alt, "neu": neu})
                continue
            if pfad == "autopilot.modus":
                if alt == "gruen" and neu == "alle":
                    aus.append({"feld": pfad, "alt": alt, "neu": neu})
                continue
            try:
                a, n = float(alt), float(neu)
            except (TypeError, ValueError):
                continue
            if pfad in LOCKERER_WENN_HOEHER and n > a + 1e-12:
                aus.append({"feld": pfad, "alt": a, "neu": n})
            elif pfad in LOCKERER_WENN_NIEDRIGER and n < a - 1e-12:
                aus.append({"feld": pfad, "alt": a, "neu": n})
        return aus

    def pruefe_aenderungen(self, aenderungen: dict[str, Any]) -> dict[str, Any]:
        """Typen umwandeln und Plausibilität prüfen. Wirft ValueError."""
        sauber: dict[str, Any] = {}
        for pfad, wert in aenderungen.items():
            if pfad not in EDITIERBAR:
                raise ValueError(f"Feld nicht änderbar: {pfad}")
            typ = EDITIERBAR[pfad]
            if typ is bool:
                if isinstance(wert, str):
                    wert = wert.strip().lower() in ("1", "true", "ja", "an", "on")
                sauber[pfad] = bool(wert)
            elif typ is float:
                if isinstance(wert, str):
                    wert = wert.replace(",", ".")
                v = float(wert)
                if not math.isfinite(v):
                    raise ValueError(f"{pfad}: keine gültige Zahl")
                if v < 0:
                    raise ValueError(f"{pfad}: negativer Wert nicht erlaubt")
                sauber[pfad] = round(v, 6)
            else:
                v = str(wert).strip()
                if pfad.startswith("adapter.") and v not in ("lokal", "browser", "api"):
                    raise ValueError(f"{pfad}: nur 'lokal', 'browser' oder 'api'")
                if pfad.endswith(".effort") and v not in ("low", "medium", "high", "xhigh", "max"):
                    raise ValueError(f"{pfad}: nur low, medium, high, xhigh oder max")
                if pfad == "autopilot.modus" and v not in ("alle", "gruen"):
                    raise ValueError("autopilot.modus: nur 'alle' oder 'gruen'")
                if pfad.endswith(".modell") and not v:
                    raise ValueError(f"{pfad}: Modellname fehlt")
                sauber[pfad] = v
        # Querprüfungen mit den Werten nach der Änderung
        def nach(p):
            return sauber.get(p, self.e(p))
        if float(nach("grenzen.standardeinsatz")) > float(nach("grenzen.max_einsatz")):
            raise ValueError("Standardeinsatz darf nicht über dem Maximaleinsatz liegen")
        if float(nach("autopilot.einsatz")) > float(nach("grenzen.max_einsatz")):
            raise ValueError("Autopilot-Einsatz darf nicht über dem Maximaleinsatz liegen")
        if float(nach("grenzen.max_einsatz")) > float(nach("grenzen.max_tageseinsatz")):
            raise ValueError("Maximaleinsatz darf nicht über dem Tageseinsatz liegen")
        if float(nach("regeln.quote_min")) >= float(nach("regeln.quote_max")):
            raise ValueError("Quotenbereich: untere Grenze muss kleiner als obere sein")
        if float(nach("wettfenster.ende_minuten_vor_anpfiff")) >= float(nach("wettfenster.start_minuten_vor_anpfiff")):
            raise ValueError("Wettfenster: Start muss vor dem Ende liegen")
        if "tipps.modell_gewicht" in sauber and float(sauber["tipps.modell_gewicht"]) > 0.6:
            raise ValueError("tipps.modell_gewicht: höchstens 0,6 (das Statistikmodell ist eine Zweitmeinung)")
        if any(p.startswith("konsens.gewichte.") for p in sauber):
            summe = sum(float(nach(f"konsens.gewichte.{m}")) for m in MODELLE)
            if abs(summe - 1.0) > 0.01:
                raise ValueError("Die Gewichte müssen zusammen 1 ergeben")
        return sauber

    def speichern(self, aenderungen: dict[str, Any]) -> None:
        """Änderungen erst an einer Kopie vornehmen, auf die Festplatte schreiben und NUR nach erfolgreichem
        Schreiben im laufenden Prozess wirksam machen (ein Schreibfehler ändert also nichts)."""
        with self._lock:
            neu = copy.deepcopy(self._einstellungen)
            for pfad, wert in aenderungen.items():
                _setze(neu, pfad, wert)
            tmp = self.verzeichnis / "einstellungen.yaml.tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    _yaml().dump(neu, f)
                os.replace(tmp, self.verzeichnis / "einstellungen.yaml")
            except Exception:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise
            self._einstellungen = neu

    def kopie_mit(self, aenderungen: dict[str, Any]) -> "Konfig":
        """Kopie im Speicher (für Tests)."""
        k = copy.copy(self)
        k._einstellungen = copy.deepcopy(self._einstellungen)
        for pfad, wert in aenderungen.items():
            _setze(k._einstellungen, pfad, wert)
        return k


def _plain(o: Any) -> Any:
    if isinstance(o, dict):
        return {str(k): _plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_plain(v) for v in o]
    return o
