"""xG-Form der letzten Ligaspiele (open-matchday auf GitHub).

open-matchday (https://github.com/oladeeayo/open-matchday) veröffentlicht je Liga eine
``results_<saison>.csv`` mit allen gespielten Partien: Tore, Schüsse aufs Tor und – für
einen Teil der Spiele – xG und Großchancen je Spiel (zusammengeführt aus FotMob,
Flashscore, ESPN und weiteren freien Quellen, täglich um 00:00 UTC neu gebaut).

FotMob liefert der App nur das xG der ganzen Saison. Hieraus kommt zusätzlich, wie ein
Team in den letzten Ligaspielen gespielt hat und ob es dabei mehr oder weniger Tore
erzielt bzw. kassiert hat, als seine Chancen hergaben. Nur Information für die
Analysten; ins Tormodell fließt es nicht ein. Reine HTTP-Abfrage, kein Chrome.

Alles läuft von selbst, ohne Zutun des Nutzers:
- Abgerufen wird je Liga nur einmal pro Spieltag: drei Stunden vor dem ersten Anpfiff dieser
  Liga an diesem Tag (``zusatzdaten.xg_form_vorlauf_std``). Der Zeitplan holt die Datei dann
  von selbst; alle Analysen des Tages nehmen diese Kopie. Die Kopie liegt in
  ``daten/openmatchday`` und übersteht einen Neustart. Liegt noch gar keine vor, holt die
  App sie einmal sofort.
- Die Saison ergibt sich aus dem Datum (ab Juli die neue). Gibt es die neue Datei noch nicht
  oder hat ein Team darin noch keine fünf Spiele, füllt die App mit der Vorsaison auf,
  solange open-matchday sie noch anbietet.
- Fehlt etwas, bleibt der Abschnitt einfach weg (neuer Versuch frühestens nach 30 Minuten).

Nutzung privat und nicht kommerziell mit Quellenangabe (Bedingung von open-matchday).
"""
from __future__ import annotations

import csv
import io
import logging
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .. import zeit
from ..config import DATEN_DIR, Konfig
from ..historie import saison_codes
from ..teams import TeamZuordnung

log = logging.getLogger(__name__)

URL = "https://raw.githubusercontent.com/oladeeayo/open-matchday/master/data/{ordner}/results_{saison}.csv"
ORDNER = {
    "1. Bundesliga": "GER_1_bundesliga",
    "2. Bundesliga": "GER_2_2-bundesliga",
    "Premier League": "ENG_1_premier-league",
    "Serie A": "ITA_1_serie-a",
    "LaLiga": "ESP_1_la-liga",
}
ABLAGE = DATEN_DIR / "openmatchday"
VORLAUF_STD = 3           # so viele Stunden vor dem ersten Anpfiff einer Liga am Tag wird neu geholt
NEUER_VERSUCH = timedelta(minutes=30)
QUELLE = "open-matchday (GitHub; Daten aus FotMob, Flashscore, ESPN u. a., täglich aktualisiert)"
AUFFAELLIG = 1.5        # ab so vielen Toren Abweichung von xG (Summe über die Spiele) wird es erwähnt


def _int(r: dict, k: str) -> int | None:
    try:
        return int(float((r.get(k) or "").strip()))
    except ValueError:
        return None


def _zahl(r: dict, k: str) -> float | None:
    try:
        return float((r.get(k) or "").strip())
    except ValueError:
        return None


def _datum(r: dict) -> date | None:
    try:
        return datetime.strptime((r.get("date") or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def zeile(r: dict) -> dict | None:
    """Eine Zeile der results-CSV → Spiel (fehlende Werte ``None``) oder ``None`` ohne Ergebnis."""
    r = {(k or "").lstrip("\ufeff").strip(): v for k, v in r.items()}
    d, th, ta = _datum(r), _int(r, "ft_home"), _int(r, "ft_away")
    if d is None or th is None or ta is None:
        return None
    return {"datum": d, "heim": (r.get("home") or "").strip(), "gast": (r.get("away") or "").strip(),
            "tore": (th, ta), "xg": (_zahl(r, "home_xg"), _zahl(r, "away_xg")),
            "aufs_tor": (_int(r, "home_target"), _int(r, "away_target")),
            "grosschancen": (_int(r, "home_big_chances"), _int(r, "away_big_chances"))}


def _schnitt(werte: list[float]) -> float | None:
    return sum(werte) / len(werte) if werte else None


def stichzeit(erster_anpfiff: datetime | str, vorlauf_std: float = VORLAUF_STD) -> datetime:
    """Ab wann die Daten für einen Spieltag frisch geholt werden: erster Anpfiff der Liga minus Vorlauf."""
    if isinstance(erster_anpfiff, str):
        erster_anpfiff = zeit.parse(erster_anpfiff)
    return erster_anpfiff - timedelta(hours=vorlauf_std)


class OpenMatchday:
    def __init__(self, cfg: Konfig, teams: TeamZuordnung, holen: Callable[[str], str] | None = None,
                 ablage: Path | None = None):
        self.cfg = cfg
        self.teams = teams
        self.holen = holen or self._holen
        self.ablage = Path(ablage or ABLAGE)
        self._stand: dict[tuple[str, str], tuple[datetime, list[dict]]] = {}   # (Ordner, Saison) → (abgerufen, Spiele)
        self._fehler: dict[tuple[str, str], datetime] = {}
        self.abrufe = 0

    @staticmethod
    def _holen(url: str) -> str:
        import httpx
        r = httpx.get(url, timeout=30, follow_redirects=True, headers={"User-Agent": "Wettsyndikat (privat)"})
        r.raise_for_status()
        return r.content.decode("utf-8-sig", errors="replace")

    def _ordner(self, liga: str) -> str | None:
        return (self.cfg.sel("openmatchday.ligen") or ORDNER).get(liga)

    def _pfad(self, ordner: str, saison: str) -> Path:
        return self.ablage / f"{ordner}_{saison}.csv"

    @staticmethod
    def _lesen(text: str) -> list[dict]:
        return [z for z in (zeile(r) for r in csv.DictReader(io.StringIO(text))) if z]

    def _kopie(self, ordner: str, saison: str) -> tuple[datetime, list[dict]] | None:
        """Gespeicherte Kopie (Arbeitsspeicher, sonst Festplatte) mit ihrer Abrufzeit."""
        if (ordner, saison) in self._stand:
            return self._stand[(ordner, saison)]
        pfad = self._pfad(ordner, saison)
        try:
            abgerufen = datetime.fromtimestamp(pfad.stat().st_mtime, timezone.utc)
            kopie = (abgerufen, self._lesen(pfad.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return None
        self._stand[(ordner, saison)] = kopie
        return kopie

    def _datei(self, ordner: str, saison: str, ab: datetime | None) -> list[dict]:
        """Eine Saisondatei. Neu geholt wird nur, wenn noch keine Kopie da ist oder die Kopie
        älter als die Stichzeit ``ab`` ist und diese schon erreicht ist (sonst die Kopie)."""
        kopie = self._kopie(ordner, saison)
        jetzt = zeit.jetzt()
        if kopie and (ab is None or kopie[0] >= ab or jetzt < ab):
            return kopie[1]
        fehler = self._fehler.get((ordner, saison))
        if fehler and jetzt - fehler < NEUER_VERSUCH:
            return kopie[1] if kopie else []
        url = (self.cfg.sel("openmatchday.url") or URL).format(ordner=ordner, saison=saison)
        self.abrufe += 1
        try:
            text = self.holen(url)
        except Exception as ex:  # noqa: BLE001 – Zusatzinformation, darf die Analyse nie aufhalten
            if "404" not in str(ex):
                log.info("open-matchday %s %s nicht erreichbar: %s", ordner, saison, ex)
                self._fehler[(ordner, saison)] = jetzt
                return kopie[1] if kopie else []
            text = ""            # Datei gibt es (noch) nicht, z. B. neue Saison im Juli: bis zur nächsten Stichzeit merken
        self._fehler.pop((ordner, saison), None)
        try:
            self.ablage.mkdir(parents=True, exist_ok=True)
            pfad = self._pfad(ordner, saison)
            pfad.write_text(text, encoding="utf-8")
            os.utime(pfad, (jetzt.timestamp(), jetzt.timestamp()))       # Dateizeit = Abrufzeit
        except OSError as ex:
            log.info("open-matchday-Kopie nicht gespeichert: %s", ex)
        liste = self._lesen(text) if text else []
        self._stand[(ordner, saison)] = (jetzt, liste)
        return liste

    def spiele(self, liga: str, heute: date | None = None, *, vorsaison: bool = False,
               ab: datetime | None = None) -> list[dict]:
        """Gespielte Partien der laufenden Saison einer Liga (leer, wenn nicht erreichbar).

        Mit ``vorsaison`` (oder wenn die laufende Saison noch fehlt) kommen die Spiele der Vorsaison dazu.
        ``ab``: Stichzeit des Spieltags (siehe :func:`stichzeit`).
        """
        ordner = self._ordner(liga)
        if not ordner:
            return []
        jetzt, vorher = saison_codes(heute or zeit.jetzt().date(), 2)
        aktuell = self._datei(ordner, jetzt, ab)
        if aktuell and not vorsaison:
            return aktuell
        return self._datei(ordner, vorher, ab) + aktuell

    def abgerufen(self, liga: str, heute: date | None = None) -> datetime | None:
        ordner = self._ordner(liga)
        if not ordner:
            return None
        kopie = self._kopie(ordner, saison_codes(heute or zeit.jetzt().date(), 1)[0])
        return kopie[0] if kopie else None

    def vorladen(self, liga: str, erster_anpfiff: datetime | str) -> bool:
        """Für den Zeitplan: Daten des Spieltags holen, sobald die Stichzeit erreicht ist (sonst nichts)."""
        ab = stichzeit(erster_anpfiff, float(self.cfg.e("zusatzdaten.xg_form_vorlauf_std", VORLAUF_STD)))
        if zeit.jetzt() < ab:
            return False
        tag = zeit.parse(erster_anpfiff).date() if isinstance(erster_anpfiff, str) else erster_anpfiff.date()
        return bool(self.spiele(liga, tag, ab=ab))

    def name_in(self, team: str, namen: set[str]) -> str | None:
        """Unser Teamname → Schreibweise bei open-matchday (genau, sonst eindeutig ähnlich)."""
        gleich = [n for n in namen if self.teams.gleich(team, n)]
        if len(gleich) == 1:
            return gleich[0]
        aehnlich = [n for n in namen if self.teams.aehnlich(team, n)]
        return aehnlich[0] if len(aehnlich) == 1 else None

    def team_form(self, spiele: list[dict], name: str, vor: date, anzahl: int) -> dict | None:
        """Die letzten ``anzahl`` Ligaspiele vor dem Datum ``vor`` aus Sicht des Teams ``name``."""
        eigene = sorted((s for s in spiele if s["datum"] < vor and name in (s["heim"], s["gast"])),
                        key=lambda s: s["datum"])[-anzahl:]
        if not eigene:
            return None
        liste = []
        for s in eigene:
            h = s["heim"] == name
            i, j = (0, 1) if h else (1, 0)
            liste.append({"datum": s["datum"].isoformat(), "heim": h, "gegner": s["gast"] if h else s["heim"],
                          "tore": s["tore"][i], "gegentore": s["tore"][j], "xg": s["xg"][i], "xga": s["xg"][j],
                          "aufs_tor": s["aufs_tor"][i], "aufs_tor_gegen": s["aufs_tor"][j],
                          "grosschancen": s["grosschancen"][i], "grosschancen_gegen": s["grosschancen"][j]})
        mit_xg = [x for x in liste if x["xg"] is not None and x["xga"] is not None]
        aufs_tor = [x for x in liste if x["aufs_tor"] is not None and x["aufs_tor_gegen"] is not None]
        gc = [x for x in mit_xg if x["grosschancen"] is not None and x["grosschancen_gegen"] is not None]
        return {
            "name": name, "spiele": liste, "anzahl": len(liste), "mit_xg": len(mit_xg),
            "xg": _schnitt([x["xg"] for x in mit_xg]), "xga": _schnitt([x["xga"] for x in mit_xg]),
            "tore_xg_spiele": _schnitt([x["tore"] for x in mit_xg]),
            "gegentore_xg_spiele": _schnitt([x["gegentore"] for x in mit_xg]),
            # positiv: mehr Tore als Chancen bzw. mehr Gegentore als die Chancen des Gegners hergaben
            "tore_minus_xg": sum(x["tore"] - x["xg"] for x in mit_xg) if mit_xg else None,
            "gegentore_minus_xga": sum(x["gegentore"] - x["xga"] for x in mit_xg) if mit_xg else None,
            "tore": _schnitt([x["tore"] for x in liste]), "gegentore": _schnitt([x["gegentore"] for x in liste]),
            "aufs_tor": _schnitt([x["aufs_tor"] for x in aufs_tor]),
            "aufs_tor_gegen": _schnitt([x["aufs_tor_gegen"] for x in aufs_tor]),
            "grosschancen": _schnitt([x["grosschancen"] for x in gc]),
            "grosschancen_gegen": _schnitt([x["grosschancen_gegen"] for x in gc]),
        }

    def _zu_wenig(self, spiele: list[dict], spiel: dict, vor: date, anzahl: int) -> bool:
        namen = {s["heim"] for s in spiele} | {s["gast"] for s in spiele}
        for team in (spiel["heim"], spiel["auswaerts"]):
            name = self.name_in(team, namen)
            if not name or sum(1 for s in spiele if s["datum"] < vor and name in (s["heim"], s["gast"])) < anzahl:
                return True
        return False

    def fuer_spiel(self, spiel: dict, anzahl: int | None = None, erster_anpfiff: datetime | str | None = None
                   ) -> dict | None:
        """xG-Form beider Teams vor dem Spiel – oder ``None``, wenn die Liga oder Teams fehlen.

        ``erster_anpfiff``: erster Anpfiff der Liga an diesem Tag (ohne Angabe: dieses Spiel).
        """
        anzahl = int(anzahl or self.cfg.e("zusatzdaten.xg_form_spiele", 5) or 5)
        vor = zeit.parse(spiel["anpfiff"]).date()
        ab = stichzeit(erster_anpfiff or spiel["anpfiff"],
                       float(self.cfg.e("zusatzdaten.xg_form_vorlauf_std", VORLAUF_STD)))
        spiele = self.spiele(spiel["liga"], vor, ab=ab)
        if not spiele:
            return None
        if self._zu_wenig(spiele, spiel, vor, anzahl):   # Saisonbeginn: mit der Vorsaison auffüllen
            spiele = self.spiele(spiel["liga"], vor, vorsaison=True, ab=ab) or spiele
        namen = {s["heim"] for s in spiele} | {s["gast"] for s in spiele}
        aus: dict[str, Any] = {}
        for key, team in (("heim", spiel["heim"]), ("auswaerts", spiel["auswaerts"])):
            name = self.name_in(team, namen)
            aus[key] = self.team_form(spiele, name, vor, anzahl) if name else None
        if not aus["heim"] and not aus["auswaerts"]:
            return None
        abgerufen = self.abgerufen(spiel["liga"], vor) or zeit.jetzt()
        return {**aus, "quelle": QUELLE, "zeit": zeit.iso(abgerufen), "anzahl": anzahl}


# -- Text fürs Datenpaket --------------------------------------------------------------------
def _k(x: float | None, stellen: int = 1) -> str:
    return "–" if x is None else f"{x:.{stellen}f}".replace(".", ",")


def _vz(x: float) -> str:
    return ("+" if x > 0 else "−" if x < 0 else "±") + _k(abs(x))


def _einordnung(tore_minus_xg: float | None, gegentore_minus_xga: float | None) -> str:
    teile = []
    if tore_minus_xg is not None:
        if tore_minus_xg >= AUFFAELLIG:
            teile.append(f"{_vz(tore_minus_xg)} Tore mehr als xG (Chancen sehr effizient genutzt – hält oft nicht an)")
        elif tore_minus_xg <= -AUFFAELLIG:
            teile.append(f"{_vz(tore_minus_xg)} Tore gegenüber xG (Chancen ausgelassen – Pech im Abschluss möglich)")
        else:
            teile.append(f"Tore passen zu xG ({_vz(tore_minus_xg)})")
    if gegentore_minus_xga is not None:
        if gegentore_minus_xga >= AUFFAELLIG:
            teile.append(f"{_vz(gegentore_minus_xga)} Gegentore mehr als xGA (Pech oder schwacher Torwart)")
        elif gegentore_minus_xga <= -AUFFAELLIG:
            teile.append(f"{_vz(gegentore_minus_xga)} Gegentore gegenüber xGA (Glück oder starker Torwart – hält oft nicht an)")
        else:
            teile.append(f"Gegentore passen zu xGA ({_vz(gegentore_minus_xga)})")
    return "; ".join(teile)


def text(form: dict | None, heim: str, gast: str) -> list[str]:
    """Abschnitt „xG-Form“ fürs Datenpaket (leer, wenn nichts vorliegt)."""
    if not form:
        return []
    n = form.get("anzahl") or 5
    z = [f"[xG-Form, letzte {n} Ligaspiele, älteste → neueste] (Quelle: {form['quelle']}, "
         f"abgerufen {zeit.lokal(zeit.parse(form['zeit'])).strftime('%d.%m.%Y %H:%M')})"]
    for key, name in (("heim", heim), ("auswaerts", gast)):
        f = form.get(key)
        if not f:
            z.append(f"- {name}: nicht gefunden")
            continue
        teile = []
        if f["mit_xg"]:
            teile.append(f"Ø xG {_k(f['xg'])} : {_k(f['xga'])} xGA, Ø Tore in diesen Spielen "
                         f"{_k(f['tore_xg_spiele'])} : {_k(f['gegentore_xg_spiele'])} "
                         f"({f['mit_xg']} von {f['anzahl']} Spielen mit xG)")
        else:
            teile.append(f"kein xG in den letzten {f['anzahl']} Spielen")
        if f["aufs_tor"] is not None:
            teile.append(f"Ø Schüsse aufs Tor {_k(f['aufs_tor'])} : {_k(f['aufs_tor_gegen'])}")
        if f["grosschancen"] is not None:
            teile.append(f"Ø Großchancen {_k(f['grosschancen'])} : {_k(f['grosschancen_gegen'])}")
        z.append(f"- {name}: " + "; ".join(teile))
        einordnung = _einordnung(f["tore_minus_xg"], f["gegentore_minus_xga"])
        if einordnung:
            z.append(f"  Einordnung: {einordnung}")
        spiele = []
        for s in f["spiele"]:
            ort = "H" if s["heim"] else "A"
            xg = f", xG {_k(s['xg'])}:{_k(s['xga'])}" if s["xg"] is not None and s["xga"] is not None else ""
            spiele.append(f"{ort} {s['tore']}:{s['gegentore']} {s['gegner']}{xg}")
        z.append("  Spiele: " + "; ".join(spiele))
    z.append("- Lesart: Werte aus Sicht des Teams (eigene : gegnerische). xG zeigt die Qualität der Chancen; "
             "große Abweichungen von den Toren gleichen sich über die Saison oft wieder aus.")
    return z


__all__ = ["OpenMatchday", "zeile", "text", "stichzeit", "ORDNER", "QUELLE"]
