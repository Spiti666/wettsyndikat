"""Frühquoten: Quoten schon unter der Woche lesen und Bewegungen erkennen.

Ab ``fruehquoten.tage_voraus`` Tagen vor Anpfiff lädt die App die kommenden Spiele
(nur der Spielplan, keine Analyse) und liest für noch nicht analysierte Spiele:

- die Referenzquote (Oddsportal) alle ``referenz_intervall_std`` Stunden,
- die Tipico-Quote erst ab ``tipico_ab_std`` Stunden vor Anpfiff, alle ``tipico_intervall_std`` Stunden
  (Tipico soll nicht unnötig oft automatisch aufgerufen werden).

Immer nur eine Abfrage zur Zeit, mit Pause dazwischen. Bewegt sich die faire
Marktwahrscheinlichkeit eines Ausgangs seit der ersten Referenzquote um mindestens
``alarm_pp`` Prozentpunkte, wird das Spiel markiert (meist Nachrichten: Verletzung,
Rotation). Gesetzt wird nichts.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta

from . import rechnung as R
from . import zeit
from .notaus import NotAusAktiv

log = logging.getLogger(__name__)
ANLASS = "frueh"


def _std_seit(iso: str | None) -> float:
    if not iso:
        return 1e9
    return (zeit.jetzt() - zeit.parse(iso)).total_seconds() / 3600


def bewegung_pruefen(db, cfg, spiel_id: str) -> dict | None:
    """Vergleicht erste und letzte Referenzquote. Markiert große Bewegungen (einmal je Stufe)."""
    erste, letzte = db.erste_quoten(spiel_id, "referenz"), db.letzte_quoten(spiel_id, "referenz")
    if not erste or not letzte or erste["id"] == letzte["id"]:
        return None
    try:
        f0 = R.faire_wahrscheinlichkeiten({"1": erste["q1"], "X": erste["qx"], "2": erste["q2"]})
        f1 = R.faire_wahrscheinlichkeiten({"1": letzte["q1"], "X": letzte["qx"], "2": letzte["q2"]})
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    ausgang = max(R.AUSGAENGE, key=lambda a: abs(f1[a] - f0[a]))
    pp = (f1[ausgang] - f0[ausgang]) * 100
    grenze = float(cfg.e("fruehquoten.alarm_pp", 4.0) or 4.0)
    if abs(pp) < grenze:
        return None
    alt = db.zustand(f"bewegung:{spiel_id}") or {}
    stufe = int(abs(pp) // grenze)
    eintrag = {"zeit": letzte["zeit"], "seit": erste["zeit"], "ausgang": ausgang, "von": f0[ausgang], "nach": f1[ausgang],
               "pp": round(pp, 1), "stufe": stufe}
    if alt.get("stufe", 0) < stufe or alt.get("ausgang") != ausgang:
        s = db.spiel(spiel_id) or {}
        db.protokoll("quoten", f"Starke Quotenbewegung {s.get('heim', '?')} – {s.get('auswaerts', '?')}: "
                     f"{R.AUSGANG_NAME[ausgang]} {f0[ausgang] * 100:.0f} % → {f1[ausgang] * 100:.0f} % (fair). "
                     "Meist gibt es Neuigkeiten (Ausfälle, Rotation) – Analyse prüfen.", stufe="warnung", spiel_id=spiel_id)
    db.setze_zustand(f"bewegung:{spiel_id}", eintrag)
    return eintrag


def verlauf_text(db, spiel_id: str) -> list[str] | None:
    """Abschnitt „Quotenverlauf“ fürs Datenpaket: faire Wahrscheinlichkeit der ersten und letzten
    Referenzquote je Ausgang, dazu der Tipico-Verlauf. ``None``, solange es nur einen Stand gibt."""
    def fair(row):
        try:
            return R.faire_wahrscheinlichkeiten({"1": row["q1"], "X": row["qx"], "2": row["q2"]})
        except (TypeError, ValueError, ZeroDivisionError, KeyError):
            return None

    ref = [r for r in db.alle("SELECT * FROM quoten WHERE spiel_id=? AND art='referenz' ORDER BY zeit", (spiel_id,))
           if fair(r)]
    tip = db.alle("SELECT * FROM quoten WHERE spiel_id=? AND art='tipico' ORDER BY zeit", (spiel_id,))
    if len(ref) < 2 and len(tip) < 2:
        return None

    def uhr(iso):
        return zeit.lokal(zeit.parse(iso)).strftime("%d.%m. %H:%M")

    def pz(x):
        return f"{x * 100:.1f} %".replace(".", ",")

    z = ["[Quotenverlauf seit der ersten Quote] (Quelle: Quotenspeicher der App – Frühquoten und Analysen)"]
    if len(ref) >= 2:
        f0, f1 = fair(ref[0]), fair(ref[-1])
        teile = []
        for a in R.AUSGAENGE:
            d = (f1[a] - f0[a]) * 100
            teile.append(f"{a} {pz(f0[a])} → {pz(f1[a])} ({d:+.1f} Pp)".replace(".", ","))
        z.append(f"- Fair laut Referenz ({len(ref)} Stände, {uhr(ref[0]['zeit'])} bis {uhr(ref[-1]['zeit'])}): "
                 + " | ".join(teile))
        groesste = max(R.AUSGAENGE, key=lambda a: abs(f1[a] - f0[a]))
        d = (f1[groesste] - f0[groesste]) * 100
        if abs(d) >= 2.0:
            z.append(f"- Deutliche Bewegung: {R.AUSGANG_NAME[groesste]} {f'{d:+.1f}'.replace('.', ',')} Prozentpunkte. "
                     "Der Markt reagiert meist auf Nachrichten (Ausfälle, Rotation, Trainerwechsel) – prüfe, ob "
                     "die Daten das erklären, bevor du gegen die Bewegung tippst.")
        else:
            z.append("- Der Markt ist bisher stabil (keine Bewegung über 2 Prozentpunkte).")
    if len(tip) >= 2:
        a0, a1 = tip[0], tip[-1]

        def q(r):
            return " | ".join(f"{k} = {float(r[s]):.2f}".replace(".", ",") for k, s in (("1", "q1"), ("X", "qx"), ("2", "q2")))
        z.append(f"- Tipico {uhr(a0['zeit'])}: {q(a0)}; zuletzt {uhr(a1['zeit'])}: {q(a1)}")
    return z


class Fruehquoten:
    def __init__(self, app):
        self.app = app
        self.db = app.db
        self.cfg = app.cfg
        self._aufgabe: asyncio.Task | None = None
        self._letzte_abfrage = 0.0
        self._fehler: dict[tuple[str, str], int] = {}

    def _e(self, k: str, standard):
        v = self.cfg.e(f"fruehquoten.{k}", standard)
        return standard if v is None else v

    @property
    def aktiv(self) -> bool:
        return bool(self._e("aktiv", True))

    def faellige(self) -> list[tuple[dict, str]]:
        """(Spiel, "referenz"|"tipico") nach Dringlichkeit – nur noch nicht analysierte, ausgewählte Spiele."""
        tage = float(self._e("tage_voraus", 7))
        ref_iv = float(self._e("referenz_intervall_std", 12))
        tip_ab = float(self._e("tipico_ab_std", 36))
        tip_iv = float(self._e("tipico_intervall_std", 12))
        bis_tag = (zeit.heute_lokal() + timedelta(days=int(tage) + 1)).isoformat()
        aus = []
        for s in self.db.alle("SELECT * FROM spiele WHERE analyse_status='neu' AND ausgewaehlt=1 AND ergebnis IS NULL "
                              "AND datum >= ? AND datum <= ?", (zeit.heute_lokal().isoformat(), bis_tag)):
            bis_min = zeit.minuten_bis(s["anpfiff"])
            if not 60 < bis_min <= tage * 24 * 60:
                continue
            for art, intervall in (("referenz", ref_iv), ("tipico", tip_iv)):
                if art == "tipico" and bis_min > tip_ab * 60:
                    continue
                if self._fehler.get((s["id"], art), 0) >= 3:
                    continue
                letzte = self.db.letzte_quoten(s["id"], art)
                alter = _std_seit(letzte["zeit"]) if letzte else 1e9
                if alter >= intervall:
                    aus.append((alter, bis_min, s, art))
        aus.sort(key=lambda x: (-min(x[0], 1e6), x[1]))
        return [(s, art) for _, _, s, art in aus]

    async def vorausladen(self) -> dict | None:
        """Einmal am Tag den Spielplan der nächsten Tage laden (ohne Analyse, ohne Anzeige-Wechsel)."""
        heute = zeit.heute_lokal()
        if self.db.zustand("fruehquoten_geladen") == heute.isoformat():
            return None
        tage = int(self._e("tage_voraus", 7))
        plan = None
        try:
            k = await self.app.kalender()
            plan = {t["datum"]: t["anzahl"] for t in k["tage"]} if not k.get("fehler") else None
        except Exception:  # noqa: BLE001
            plan = None
        geladen = 0
        for i in range(1, tage + 1):
            tag = heute + timedelta(days=i)
            if plan is not None and not plan.get(tag.isoformat()):
                continue
            try:
                geladen += len(await self.app.analyse.spieltag_laden(tag, anzeigen=False))
            except (NotAusAktiv, asyncio.CancelledError):
                raise
            except Exception as ex:  # noqa: BLE001
                log.info("Frühquoten: Spieltag %s nicht geladen: %s", tag, ex)
                return None          # später erneut versuchen
        self.db.setze_zustand("fruehquoten_geladen", heute.isoformat())
        return {"spiele": geladen, "tage": tage}

    async def schritt(self) -> dict | None:
        """Eine fällige Abfrage ausführen (oder vorher den Spielplan laden)."""
        await self.vorausladen()
        faellig = self.faellige()
        if not faellig:
            return None
        s, art = faellig[0]
        self._letzte_abfrage = time.monotonic()
        ergebnis = None
        try:
            if art == "referenz":
                ergebnis = await self.app.oddsportal.referenzquote(s["liga"], s["heim"], s["auswaerts"], s["anpfiff"],
                                                                   hintergrund=bool(self._e("hintergrund", True)))
                if ergebnis:
                    self.db.speichere_quoten(s["id"], "referenz", ergebnis["quoten"], anbieter=ergebnis["anbieter"],
                                             quelle=ergebnis["quelle"], anlass=ANLASS, zeit=ergebnis["zeit"])
                    bewegung_pruefen(self.db, self.cfg, s["id"])
            else:
                ergebnis = await self.app.tipico.lese_quoten(s, hintergrund=bool(self._e("hintergrund", True)))
                if ergebnis:
                    self.db.speichere_quoten(s["id"], "tipico", ergebnis["quoten"], anbieter="Tipico",
                                             quelle=ergebnis["quelle"], anlass=ANLASS, zeit=ergebnis["zeit"])
        except (NotAusAktiv, asyncio.CancelledError):
            raise
        except Exception as ex:  # noqa: BLE001
            log.info("Frühquote %s für %s nicht gelesen: %s", art, s["id"], ex)
        if not ergebnis:
            schluessel = (s["id"], art)
            self._fehler[schluessel] = self._fehler.get(schluessel, 0) + 1
        return {"spiel_id": s["id"], "art": art, "ok": bool(ergebnis)}

    def takt(self) -> None:
        """Vom Zeitplan: höchstens eine Abfrage zur Zeit, mit Pause; nie während einer Analyse oder Wette."""
        if not self.aktiv or not self.app.chrome.verbunden or self.app.notaus.aktiv:
            return
        if self._aufgabe is not None and not self._aufgabe.done():
            return
        if time.monotonic() - self._letzte_abfrage < float(self._e("pause_sek", 60)):
            return
        if any(not t.done() for t in self.app.analyse.aufgaben.values()) or self.app.tipico._lock.locked():  # noqa: SLF001
            return
        try:
            self._aufgabe = asyncio.get_running_loop().create_task(self.schritt())
        except RuntimeError:
            self._aufgabe = None
