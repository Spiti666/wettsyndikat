"""Historischer Check mit Daten von football-data.co.uk.

Idee aus ProphitBet (https://github.com/kochlisGit/ProphitBet-Soccer-Bets-Predictor,
MIT-Lizenz): vergangene Spielzeiten mit Ergebnissen und Quoten laden und daran
prüfen, was ein Modell und eine Wettregel geleistet hätten.

Hier wird genau das Statistikmodell der App (``modell.py``) nachgespielt:
Für jedes Spiel zählen nur die Tore und xG, die vor dem Anpfiff bekannt waren
(keine Information aus der Zukunft). Verglichen wird mit dem fairen Markt
(Pinnacle-Schlussquote, sonst Betfair-Börse, sonst Durchschnitt) und gewettet
wird – nur auf dem Papier – zur Bet365-Quote als Stellvertreter für Tipico.

Ergebnis je Liga: Ligaprofil (Heim/Remis/Auswärts, Tore), Treffsicherheit von
Modell, Markt und Mischung, ROI je Mindest-Edge und je Quotenbereich sowie eine
Kalibrierung (sagt „60 %“ auch in 60 % der Fälle richtig voraus?).
"""
from __future__ import annotations

import csv
import io
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from . import modell
from . import rechnung as R
from .config import DATEN_DIR, Konfig

CACHE = DATEN_DIR / "historie"
URL = "https://football-data.co.uk/mmz4281/{saison}/{code}.csv"
LAUFEND_MAX_ALTER_SEK = 12 * 3600
EDGE_STUFEN = (0.0, 0.02, 0.04, 0.06, 0.08, 0.10)
QUOTEN_BEREICHE = ((1.0, 1.6), (1.6, 2.2), (2.2, 3.0), (3.0, 5.0), (5.0, 99.0))
# Referenz für den fairen Markt: scharfe Schlussquoten zuerst
REFERENZ_SPALTEN = (("PSCH", "PSCD", "PSCA"), ("PSH", "PSD", "PSA"), ("BFECH", "BFECD", "BFECA"),
                    ("BFEH", "BFED", "BFEA"), ("AvgCH", "AvgCD", "AvgCA"), ("AvgH", "AvgD", "AvgA"))
WETT_SPALTEN = (("B365H", "B365D", "B365A"), ("AvgH", "AvgD", "AvgA"))


def saison_codes(heute: date, anzahl: int) -> list[str]:
    """Saison-Kürzel von football-data, neueste zuerst: 14.12.2026 → ['2627', '2526', …]."""
    start = heute.year if heute.month >= 7 else heute.year - 1
    return [f"{(start - i) % 100:02d}{(start - i + 1) % 100:02d}" for i in range(anzahl)]


def _zahl(r: Mapping[str, str], k: str) -> float | None:
    try:
        v = float((r.get(k) or "").strip())
    except ValueError:
        return None
    return v if v > 0 else None


def _quoten(r: Mapping[str, str], spalten: Iterable[tuple[str, str, str]]) -> tuple[dict | None, str | None]:
    for s in spalten:
        q = [_zahl(r, k) for k in s]
        if all(x and x > 1.0 for x in q):
            return dict(zip(R.AUSGAENGE, q)), s[0]
    return None, None


def zeile(r: Mapping[str, str]) -> dict | None:
    """Eine CSV-Zeile → Spiel (oder ``None`` bei unvollständigen Daten)."""
    r = {(k or "").lstrip("﻿").strip(): v for k, v in r.items()}
    heim, gast = (r.get("HomeTeam") or "").strip(), (r.get("AwayTeam") or "").strip()
    th, tg = _zahl(r, "FTHG"), _zahl(r, "FTAG")
    if not heim or not gast or r.get("FTHG") in (None, "") or r.get("FTAG") in (None, ""):
        return None
    datum = None
    for fmt in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            datum = datetime.strptime((r.get("Date") or "").strip(), fmt).date()
            break
        except ValueError:
            continue
    if datum is None:
        return None
    th, tg = int(th or 0), int(tg or 0)
    ref, ref_quelle = _quoten(r, REFERENZ_SPALTEN)
    wett, _ = _quoten(r, WETT_SPALTEN)
    return {"datum": datum.isoformat(), "heim": heim, "gast": gast, "tore_heim": th, "tore_gast": tg,
            "ergebnis": "1" if th > tg else "2" if tg > th else "X",
            "xg_heim": _zahl(r, "HxG"), "xg_gast": _zahl(r, "AxG"),
            "referenz": ref, "referenz_quelle": ref_quelle, "wettquote": wett}


def lese_csv(text: str) -> list[dict]:
    return [z for z in (zeile(r) for r in csv.DictReader(io.StringIO(text))) if z]


def _holen_httpx(url: str) -> str:
    import httpx
    r = httpx.get(url, timeout=30, follow_redirects=True, headers={"User-Agent": "Wettsyndikat (privat)"})
    r.raise_for_status()
    return r.content.decode("utf-8-sig", errors="replace")


def lade(cfg: Konfig, liga: str, *, saisons: int | None = None, heute: date | None = None,
         neu: bool = False, holen: Callable[[str], str] | None = None, ordner: Path | None = None) -> dict:
    """Lädt (oder liest aus dem Zwischenspeicher) die Spielzeiten einer Liga.

    Abgeschlossene Spielzeiten werden einmal geladen; die laufende höchstens alle 12 Stunden
    (mit ``neu=True`` sofort). Fehlt das Netz, gilt der Zwischenspeicher."""
    code = (cfg.sel("historie.ligen") or {}).get(liga)
    if not code:
        raise KeyError(f"Für {liga} ist keine football-data-Liga eingetragen")
    anzahl = int(saisons or cfg.e("historie.saisons", 3) or 3)
    url_vorlage = cfg.sel("historie.url") or URL
    holen = holen or _holen_httpx
    ordner = ordner or CACHE
    ordner.mkdir(parents=True, exist_ok=True)
    codes = saison_codes(heute or date.today(), anzahl)
    aus: dict[str, list[dict]] = {}
    fehler = []
    for i, s in enumerate(codes):
        datei = ordner / f"{code}_{s}.csv"
        alt = time.time() - datei.stat().st_mtime if datei.exists() else None
        if alt is None or neu or (i == 0 and alt > LAUFEND_MAX_ALTER_SEK):
            try:
                datei.write_text(holen(url_vorlage.format(saison=s, code=code)), encoding="utf-8")
            except Exception as ex:  # noqa: BLE001 – Netz oder Server: Zwischenspeicher nutzen
                fehler.append(f"{s}: {type(ex).__name__}")
        if datei.exists():
            spiele = lese_csv(datei.read_text(encoding="utf-8"))
            if spiele:
                aus[s] = spiele
    return {"liga": liga, "code": code, "saisons": aus, "fehler": fehler}


# -- Nachspielen ----------------------------------------------------------------------
def _tabelle(heim: dict, auswaerts: dict, xg: dict) -> dict:
    return {
        "home": {t: {"played": v[0], "scoresStr": f"{v[1]}-{v[2]}"} for t, v in heim.items()},
        "away": {t: {"played": v[0], "scoresStr": f"{v[1]}-{v[2]}"} for t, v in auswaerts.items()},
        "xg": {t: {"played": v[0], "xg": v[1], "xgConceded": v[2]} for t, v in xg.items() if v[0]},
    }


def nachspielen(saisons: Mapping[str, list[dict]], *, min_spiele: int = 4) -> list[dict]:
    """Modell-Wahrscheinlichkeiten für jedes Spiel – nur aus vorher bekannten Spielen derselben Saison."""
    aus = []
    for saison in sorted(saisons):
        heim: dict[str, list[float]] = {}
        ausw: dict[str, list[float]] = {}
        xg: dict[str, list[float]] = {}
        for sp in sorted(saisons[saison], key=lambda z: z["datum"]):
            h, g = sp["heim"], sp["gast"]
            n_h = heim.get(h, [0])[0] + ausw.get(h, [0])[0]
            n_g = heim.get(g, [0])[0] + ausw.get(g, [0])[0]
            if n_h >= min_spiele and n_g >= min_spiele and h in heim and g in ausw:
                m = modell.berechne(_tabelle(heim, ausw, xg), h, g)
                if m:
                    aus.append({**sp, "saison": saison, "p_modell": m["p"], "ueber_2_5": m["ueber_2_5"]})
            heim.setdefault(h, [0, 0, 0])
            ausw.setdefault(g, [0, 0, 0])
            heim[h] = [heim[h][0] + 1, heim[h][1] + sp["tore_heim"], heim[h][2] + sp["tore_gast"]]
            ausw[g] = [ausw[g][0] + 1, ausw[g][1] + sp["tore_gast"], ausw[g][2] + sp["tore_heim"]]
            if sp.get("xg_heim") is not None and sp.get("xg_gast") is not None:
                for t, f, a in ((h, sp["xg_heim"], sp["xg_gast"]), (g, sp["xg_gast"], sp["xg_heim"])):
                    v = xg.setdefault(t, [0, 0.0, 0.0])
                    xg[t] = [v[0] + 1, v[1] + f, v[2] + a]
    return aus


def _mischung(p_markt: Mapping[str, float], p_modell: Mapping[str, float], w: float) -> dict[str, float]:
    return {a: (1 - w) * p_markt[a] + w * p_modell[a] for a in R.AUSGAENGE}


def _wetten(spiele: list[dict], schluessel: str, min_edge: float, quoten: tuple[float, float] | None = None) -> dict:
    """Auf dem Papier: je Spiel 1 € auf den Ausgang mit dem höchsten Edge, falls ≥ min_edge."""
    n = treffer = 0
    gewinn = 0.0
    for sp in spiele:
        p, q = sp.get(schluessel), sp.get("wettquote")
        if not p or not q:
            continue
        a = max(R.AUSGAENGE, key=lambda x: R.edge(p[x], q[x]))
        if R.edge(p[a], q[a]) < min_edge - 1e-12:
            continue
        if quoten and not (quoten[0] <= q[a] < quoten[1]):
            continue
        n += 1
        if sp["ergebnis"] == a:
            treffer += 1
            gewinn += q[a] - 1
        else:
            gewinn -= 1
    return {"wetten": n, "treffer": treffer, "trefferquote": treffer / n if n else None,
            "gewinn": round(gewinn, 2), "roi": gewinn / n if n else None}


def ligaprofil(spiele: list[dict]) -> dict | None:
    """Anteile Heim/Remis/Auswärts, Ø Tore und Anteil Über 2,5 über alle Spiele."""
    n = len(spiele)
    if not n:
        return None
    profil: dict[str, Any] = {a: sum(1 for s in spiele if s["ergebnis"] == a) / n for a in R.AUSGAENGE}
    profil["tore"] = sum(s["tore_heim"] + s["tore_gast"] for s in spiele) / n
    profil["ueber_2_5"] = sum(1 for s in spiele if s["tore_heim"] + s["tore_gast"] > 2) / n
    profil["spiele"] = n
    return profil


def auswerten(spiele: list[dict], *, gewicht: float = 0.25, min_edge: float = 0.04,
              alle_spiele: list[dict] | None = None) -> dict:
    """Kennzahlen eines nachgespielten Datensatzes (reine Rechnung, gut testbar)."""
    alle = spiele
    n = len(alle)
    profil = ligaprofil(alle_spiele if alle_spiele is not None else alle)
    mit_markt = []
    for s in alle:
        if s.get("referenz") and s.get("p_modell"):
            fair = R.faire_wahrscheinlichkeiten(s["referenz"])
            mit_markt.append({**s, "p_markt": fair, "p_mischung": _mischung(fair, s["p_modell"], gewicht)})
    vergleich = []
    for name, k in (("Statistikmodell", "p_modell"), ("Markt (fair)", "p_markt"),
                    (f"Mischung ({round((1 - gewicht) * 100)} % Markt, {round(gewicht * 100)} % Modell)", "p_mischung")):
        werte = [s for s in mit_markt if s.get(k)]
        if not werte:
            continue
        vergleich.append({
            "name": name, "schluessel": k, "spiele": len(werte),
            "brier": R.mittel(R.brier(s[k], s["ergebnis"]) for s in werte),
            "rps": R.mittel(R.rps(s[k], s["ergebnis"]) for s in werte),
            "trefferquote": sum(1 for s in werte if max(R.AUSGAENGE, key=lambda a: s[k][a]) == s["ergebnis"]) / len(werte),
        })
    b_markt = next((v["brier"] for v in vergleich if v["schluessel"] == "p_markt"), None)
    for v in vergleich:
        v["skill"] = (1 - v["brier"] / b_markt) if b_markt and v["schluessel"] != "p_markt" else None
    filter_ = [{"min_edge": e, "modell": _wetten(mit_markt, "p_modell", e), "mischung": _wetten(mit_markt, "p_mischung", e)}
               for e in EDGE_STUFEN]
    bereiche = [{"von": a, "bis": b, **_wetten(mit_markt, "p_mischung", min_edge, (a, b))} for a, b in QUOTEN_BEREICHE]
    kalibrierung = []
    for i in range(10):
        lo, hi = i / 10, (i + 1) / 10
        punkte = [(s["p_modell"][a], s["ergebnis"] == a) for s in alle if s.get("p_modell")
                  for a in R.AUSGAENGE if lo <= s["p_modell"][a] < hi]
        if punkte:
            kalibrierung.append({"von": lo, "bis": hi, "n": len(punkte),
                                 "p_mittel": sum(p for p, _ in punkte) / len(punkte),
                                 "haeufigkeit": sum(1 for _, t in punkte if t) / len(punkte)})
    return {"spiele": n, "mit_markt": len(mit_markt), "profil": profil, "vergleich": vergleich,
            "filter": filter_, "quotenbereiche": bereiche, "kalibrierung": kalibrierung,
            "gewicht": gewicht, "min_edge": min_edge}


def check(cfg: Konfig, liga: str, *, neu: bool = False, heute: date | None = None,
          holen: Callable[[str], str] | None = None, ordner: Path | None = None,
          gewicht: float | None = None) -> dict:
    """Laden, nachspielen, auswerten – Ergebnis für die Oberfläche."""
    daten = lade(cfg, liga, neu=neu, heute=heute, holen=holen, ordner=ordner)
    spiele = nachspielen(daten["saisons"], min_spiele=int(cfg.e("historie.min_spiele", 4) or 4))
    w = float(gewicht if gewicht is not None else cfg.e("tipps.modell_gewicht", 0.25) or 0.25)
    alle = [s for v in daten["saisons"].values() for s in v]
    erg = auswerten(spiele, gewicht=w, min_edge=float(cfg.f("regeln.min_edge")), alle_spiele=alle)
    gesamt = sum(len(v) for v in daten["saisons"].values())
    return {"liga": liga, "code": daten["code"], "saisons": sorted(daten["saisons"], reverse=True),
            "spiele_gesamt": gesamt, "fehler": daten["fehler"], "quelle": "football-data.co.uk",
            "stand": datetime.now().isoformat(timespec="minutes"), **erg}


def profil_text(cfg: Konfig, liga: str, ordner: Path | None = None) -> str | None:
    """Kurzes Ligaprofil aus dem Zwischenspeicher für das Datenpaket (lädt nichts nach)."""
    code = (cfg.sel("historie.ligen") or {}).get(liga)
    ordner = ordner or CACHE
    if not code or not ordner.exists():
        return None
    spiele = []
    for datei in sorted(ordner.glob(f"{code}_*.csv")):
        try:
            spiele += lese_csv(datei.read_text(encoding="utf-8"))
        except OSError:
            continue
    if len(spiele) < 100:
        return None
    n = len(spiele)
    anteil = {a: sum(1 for s in spiele if s["ergebnis"] == a) / n for a in R.AUSGAENGE}
    tore = sum(s["tore_heim"] + s["tore_gast"] for s in spiele) / n
    def pz(x: float) -> str:
        return f"{x * 100:.0f} %"
    return (f"[Ligaprofil {liga}, {n} Spiele der letzten Spielzeiten, football-data.co.uk] "
            f"Heimsiege {pz(anteil['1'])}, Remis {pz(anteil['X'])}, Auswärtssiege {pz(anteil['2'])}, "
            f"Ø {tore:.2f} Tore je Spiel.".replace(f"{tore:.2f}", f"{tore:.2f}".replace(".", ",")))


__all__ = ["saison_codes", "zeile", "lese_csv", "lade", "nachspielen", "auswerten", "check", "profil_text"]


def _beispiel() -> Any:  # pragma: no cover - Handtest: python -m wettsyndikat.historie
    import json
    import sys
    from .config import Konfig as K
    cfg = K()
    print(json.dumps(check(cfg, sys.argv[1] if len(sys.argv) > 1 else "1. Bundesliga"), indent=1, ensure_ascii=False)[:3000])


if __name__ == "__main__":  # pragma: no cover
    _beispiel()
