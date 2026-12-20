"""KI-Anbindung über die lokale Brücke (Taktwerk-Muster) – gegen eine nachgebaute Brücke mit demselben
WebSocket-Protokoll: Status, Live-Denkstrom, schema-geprüftes Ergebnis, Fehler, Abbruch."""
import asyncio
import json
import socket

import pytest
from conftest import spiel_anlegen
from websockets.asyncio.server import serve

from wettsyndikat import datenblock
from wettsyndikat.adapter.base import AdapterFehler
from wettsyndikat.adapter.lokal import DENKEN, LokalAdapter
from wettsyndikat.ki import _BRUECKEN, KIFehler, bruecke
from wettsyndikat.notaus import NotAus

FAIR = {"1": 45.4, "X": 28.1, "2": 26.5}


def freier_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeBruecke:
    def __init__(self):
        self.anfragen = []
        self.version = 2
        self.statusanfragen = 0
        self.fehler = None
        self.langsam = 0.0
        self.abgebrochen = asyncio.Event()

    async def _beobachten(self, ws):
        await ws.wait_closed()              # wie die echte Brücke: Verbindung weg -> Auftrag abbrechen
        self.abgebrochen.set()

    async def handler(self, ws):
        try:
            async for raw in ws:
                body = json.loads(raw)
                if body.get("op") == "version":
                    await ws.send(json.dumps({"ok": True, "version": self.version}))
                    continue
                if body.get("op") == "status":
                    self.statusanfragen += 1
                    await ws.send(json.dumps({"id": body["id"], "ok": True, "status": {
                        "claude": {"ok": True, "detail": "Claude-Code-Login"},
                        "gemini": {"ok": False, "detail": "agy nicht gefunden"}}}))
                    continue
                self.anfragen.append(body)
                asyncio.create_task(self._beobachten(ws))
                await ws.send(json.dumps({"id": body["id"], "thinking": "Ich prüfe die faire Quote"}))
                if self.langsam:
                    await asyncio.sleep(self.langsam)
                await ws.send(json.dumps({"id": body["id"], "thinking": "Ich prüfe die faire Quote … keine Abweichung"}))
                if self.fehler:
                    await ws.send(json.dumps({"id": body["id"], "ok": False, "error": self.fehler}))
                    continue
                if body["task"] == "kritik":
                    data = {"kritik": "Größte Meinungsverschiedenheit: keine."}
                else:
                    m = {"claude": "Claude", "gemini": "Gemini"}[body["provider"]]
                    data = {"begruendung": "Markt ist fair.", "datenblock": {
                        "modell": m, "runde": 1, "spiel": "Schalke 04 – Borussia Dortmund",
                        "p_heim": 45.4, "p_unentschieden": 28.1, "p_auswaerts": 26.5, "anpassungen": [],
                        "sicherheit": "mittel", "gegenargument": "Form kann täuschen.", "tendenz": "keine"}}
                if body["provider"] == "gemini":       # Gemini: kein Denktext, nur die entstehende Antwort
                    await ws.send(json.dumps({"id": body["id"], "antwort": '{"begruendung": "Markt ist'}))
                await ws.send(json.dumps({"id": body["id"], "ok": True, "data": data, "ms": 7200, "cost": None,
                                          "usage": {"thinking_tokens": 1840}}))
        except Exception:  # noqa: BLE001 – Verbindung vom Client geschlossen
            self.abgebrochen.set()


@pytest.fixture
async def fake(cfg):
    port = freier_port()
    cfg.speichern({"ki.bruecke_port": port})
    _BRUECKEN.clear()
    fb = FakeBruecke()
    async with serve(fb.handler, "127.0.0.1", port):
        yield fb
    _BRUECKEN.clear()


async def test_status_ueber_bruecke(cfg, fake):
    st = await bruecke(cfg).status()
    assert st["laeuft"] and set(st["anbieter"]) == {"claude", "gemini"}
    assert st["anbieter"]["claude"]["ok"] is True
    assert st["anbieter"]["gemini"]["ok"] is False


async def test_analyse_wird_zum_gueltigen_datenblock(cfg, db, fake):
    spiel_anlegen(db)
    ad = LokalAdapter("Gemini", cfg, db, NotAus())
    await ad.oeffnen("1001")
    assert ad.modellname_ui == "gemini-4-neon · medium" and ad.chat_url == "lokal://Gemini/1001"
    text = await ad.senden("Analysiere. Format: DATENBLOCK START {…} DATENBLOCK ENDE", 60)
    pr = datenblock.pruefe(text, modell="Gemini", erlaubte_runden=(1,), fair_prozent=FAIR)
    assert pr.gueltig, pr.fehler
    req = fake.anfragen[-1]
    assert req["provider"] == "gemini" and req["task"] == "analyse"
    assert req["model"] == "gemini-4-neon" and req["effort"] == "medium" and req["timeout_ms"] == 60000
    assert "unabhängiger Analyst" in req["system"] and "begruendung" in req["prompt"]
    assert "fallback_model" not in req
    d = DENKEN[("1001", "Gemini")]
    assert d["fertig"] and d["art"] == "antwort" and d["text"].startswith('{"begruendung"')
    assert d["denk_tokens"] == 1840 and d["dauer_s"] == 7


async def test_kritik_runde_und_verlauf(cfg, db, fake):
    spiel_anlegen(db)
    db.schreibe_runde("1001", "Claude", "1", status="fertig", prompt="Runde-1-Auftrag", antwort="Meine Runde-1-Antwort")
    ad = LokalAdapter("Claude", cfg, db, NotAus())
    await ad.oeffnen("1001")
    text = await ad.senden("Erstanalyse des anderen Modells: DATENBLOCK START {…} DATENBLOCK ENDE. "
                           "Gib Kritik zurück.", 60, datenblock_erwartet=False)
    assert text.startswith("Größte Meinungsverschiedenheit")
    req = fake.anfragen[-1]
    assert req["task"] == "kritik" and req["provider"] == "claude"
    assert req["model"] == "claude-opus-5-5" and req["effort"] == "medium"
    assert "fallback_model" not in req
    assert "BISHERIGER VERLAUF" in req["prompt"] and "Meine Runde-1-Antwort" in req["prompt"]


async def test_nachfrage_nutzt_schema_analyse(cfg, db, fake):
    spiel_anlegen(db)
    ad = LokalAdapter("Gemini", cfg, db, NotAus())
    await ad.oeffnen("1001")
    await ad.senden(cfg.prompt("datenblock_nachfrage"), 60)
    assert fake.anfragen[-1]["task"] == "analyse" and fake.anfragen[-1]["provider"] == "gemini"


@pytest.mark.parametrize("meldung, art", [("Claude antwortet nicht rechtzeitig", "timeout"),
                                         ("Gemini: quota exceeded", "limit"),
                                         ("Claude: not logged in, please run login", "login"),
                                         ("Antwort passt nicht zum Schema", "fehler")])
async def test_fehler_werden_zu_adapterfehlern(cfg, db, fake, meldung, art):
    spiel_anlegen(db)
    fake.fehler = meldung
    ad = LokalAdapter("Claude", cfg, db, NotAus())
    await ad.oeffnen("1001")
    with pytest.raises(AdapterFehler) as ex:
        await ad.senden("x DATENBLOCK START", 60)
    assert ex.value.art == art


async def test_notaus_bricht_auftrag_ab_und_trennt_die_verbindung(cfg, db, fake):
    spiel_anlegen(db)
    fake.langsam = 30
    notaus = NotAus()
    ad = LokalAdapter("Gemini", cfg, db, notaus)
    await ad.oeffnen("1001")
    task = notaus.starte(ad.senden("x DATENBLOCK START", 120), name="ki")
    await asyncio.sleep(0.5)
    assert await notaus.ausloesen() == 1
    assert task.cancelled()
    await asyncio.wait_for(fake.abgebrochen.wait(), timeout=5)   # Brücke merkt den Abbruch sofort
    with pytest.raises(Exception):
        await ad.oeffnen("1001")                                # NOT-AUS aktiv


async def test_alte_bruecke_erhaelt_weder_logincheck_noch_auftrag(cfg, fake):
    fake.version = 1
    b = bruecke(cfg)
    st = await b.status()
    assert not st["laeuft"] and "alte oder fremde Brücke" in st["fehler"]
    with pytest.raises(KIFehler, match="alte oder fremde Brücke"):
        await b.auftrag("Claude", "kritik", "s", "p", timeout_s=5)
    assert not fake.anfragen and fake.statusanfragen == 0


async def test_bruecke_nicht_erreichbar(cfg, monkeypatch):
    cfg.speichern({"ki.bruecke_port": freier_port()})
    _BRUECKEN.clear()
    b = bruecke(cfg)

    async def kein_start():
        raise KIFehler("Node.js nicht gefunden")
    monkeypatch.setattr(b, "starten", kein_start)
    st = await b.status()
    assert st["laeuft"] is False and "Node.js" in st["fehler"]
    with pytest.raises(KIFehler):
        await b.auftrag("Claude", "ping", "s", "p", timeout_s=5)
    _BRUECKEN.clear()
