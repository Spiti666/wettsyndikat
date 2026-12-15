"""Lokale Weboberfläche (nur auf 127.0.0.1 erreichbar)."""
from __future__ import annotations

import asyncio

from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .app import App, AppFehler
from .browser.chrome import ChromeNichtVerbunden
from .config import SCREENSHOT_DIR
from .notaus import NotAusAktiv

WEB = Path(__file__).parent / "web"


def erstelle_app(app_kern: App | None = None) -> FastAPI:
    kern = app_kern or App()

    @asynccontextmanager
    async def lebenszyklus(_api: FastAPI):
        await kern.start()
        yield
        await kern.stopp()

    api = FastAPI(title="Wettsyndikat", lifespan=lebenszyklus, docs_url=None, redoc_url=None)
    api.state.kern = kern

    @api.exception_handler(AppFehler)
    async def _app_fehler(_req: Request, ex: AppFehler):
        return JSONResponse({"fehler": ex.text, **ex.daten}, status_code=ex.code)

    @api.exception_handler(NotAusAktiv)
    async def _notaus(_req: Request, _ex: NotAusAktiv):
        return JSONResponse({"fehler": "NOT-AUS ist aktiv. Erst „Freigeben“ drücken."}, status_code=423)

    @api.exception_handler(ChromeNichtVerbunden)
    async def _chrome(_req: Request, ex: ChromeNichtVerbunden):
        return JSONResponse({"fehler": str(ex)}, status_code=503)

    lokale_namen = {"127.0.0.1", "localhost", "[::1]"}

    def _hostname(wert: str) -> str:
        wert = (wert or "").strip().lower()
        if wert.startswith("["):
            return wert.split("]")[0] + "]"
        return wert.split(":")[0]

    @api.middleware("http")
    async def nur_lokal(request: Request, call_next):
        client = request.client.host if request.client else ""
        test = client == "testclient"
        if client not in ("127.0.0.1", "::1", "localhost") and not test:
            return JSONResponse({"fehler": "nur lokal erreichbar"}, status_code=403)
        # Schutz gegen DNS-Rebinding: Host muss 127.0.0.1/localhost sein
        if _hostname(request.headers.get("host", "")) not in lokale_namen and not (test and request.headers.get("host") == "testserver"):
            return JSONResponse({"fehler": "ungültiger Host"}, status_code=403)
        # Schutz gegen Anfragen fremder Webseiten bei ändernden Aufrufen
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and _hostname(origin.split("://", 1)[-1]) not in lokale_namen:
                return JSONResponse({"fehler": "fremde Herkunft abgelehnt"}, status_code=403)
            if request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse({"fehler": "fremde Herkunft abgelehnt"}, status_code=403)
        return await call_next(request)

    # -- Seiten ----------------------------------------------------------------------------
    @api.get("/")
    async def index():
        return FileResponse(WEB / "index.html")

    api.mount("/static", StaticFiles(directory=WEB), name="static")

    @api.get("/screenshots/{pfad:path}")
    async def screenshot(pfad: str):
        ziel = (SCREENSHOT_DIR / pfad).resolve()
        if SCREENSHOT_DIR.resolve() not in ziel.parents or not ziel.exists():
            raise HTTPException(404)
        return FileResponse(ziel)

    # -- Start ---------------------------------------------------------------------------------
    @api.get("/api/status")
    async def status():
        return kern.status()

    @api.post("/api/chrome/verbinden")
    async def chrome_verbinden():
        ok = await kern.chrome.verbinden()
        return {"verbunden": ok, "fehler": kern.chrome.letzter_fehler}

    @api.post("/api/login/pruefen")
    async def login_pruefen():
        return await kern.login_pruefen()

    @api.post("/api/erststart")
    async def erststart():
        kern.erststart_bestaetigen()
        return {"ok": True}

    # -- Spieltag ------------------------------------------------------------------------------
    @api.post("/api/spieltag/laden")
    async def spieltag_laden(daten: dict = Body(...)):
        try:
            d = date.fromisoformat(daten.get("datum") or "")
        except ValueError:
            raise AppFehler("Ungültiges Datum")
        return await kern.spieltag_laden(d)

    @api.post("/api/spieltage/laden")
    async def spieltage_laden(daten: dict = Body(...)):
        try:
            von, bis = date.fromisoformat(daten.get("von") or ""), date.fromisoformat(daten.get("bis") or "")
        except ValueError:
            raise AppFehler("Ungültiges Datum")
        return await kern.spieltage_laden(von, bis)

    @api.get("/api/team")
    async def team(name: str):
        return await kern.team(name)

    @api.get("/api/tagesbericht")
    async def tagesbericht():
        return kern.tagesbericht()

    @api.get("/api/sicherungen")
    async def sicherungen():
        return kern.sicherungen()

    @api.post("/api/sicherungen/anlegen")
    async def sicherung_anlegen():
        return await asyncio.to_thread(kern.sicherung_anlegen)

    @api.post("/api/sicherungen/wiederherstellen")
    async def sicherung_wiederherstellen(daten: dict = Body(...)):
        if daten.get("bestaetigt") is not True:
            raise AppFehler("Wiederherstellen muss ausdrücklich bestätigt werden")
        return await asyncio.to_thread(kern.sicherung_wiederherstellen, str(daten.get("name") or ""))

    @api.post("/api/tipico/selbsttest")
    async def tipico_selbsttest():
        return await kern.tipico_selbsttest()

    @api.get("/api/tipico/selbsttest")
    async def tipico_selbsttest_stand():
        return kern.db.zustand("tipico_selbsttest") or {}

    @api.get("/api/spieltag")
    async def spieltag(datum: str | None = None):
        return kern.spieltag(datum)

    @api.get("/api/tipps")
    async def tipps(datum: str | None = None):
        return kern.tipps(datum)

    @api.post("/api/spiel/{spiel_id}/auswahl")
    async def auswahl(spiel_id: str, daten: dict = Body(...)):
        kern.auswahl_setzen(spiel_id, bool(daten.get("ausgewaehlt")))
        return {"ok": True}

    @api.post("/api/analyse/starten")
    async def analyse_starten(daten: dict = Body(default={})):
        return {"gestartet": kern.analyse_starten(daten.get("spiel_ids"))}

    @api.get("/api/spiel/{spiel_id}")
    async def spiel(spiel_id: str):
        return kern.spiel_detail(spiel_id)

    @api.get("/api/spiel/{spiel_id}/denken")
    async def denken(spiel_id: str):
        return kern.denken(spiel_id)

    @api.post("/api/ki/status")
    async def ki_status():
        kern.ki_status = await kern.bruecke.status()
        return kern.status()["ki"]

    @api.post("/api/spiel/{spiel_id}/quoten")
    async def quoten(spiel_id: str, daten: dict = Body(...)):
        kern.quoten_manuell(spiel_id, daten.get("art"), daten)
        return kern.spiel_detail(spiel_id)

    @api.post("/api/spiel/{spiel_id}/quoten_lesen")
    async def quoten_lesen(spiel_id: str):
        await kern.quoten_neu_lesen(spiel_id)
        return kern.spiel_detail(spiel_id)

    @api.post("/api/spiel/{spiel_id}/ergebnis")
    async def ergebnis(spiel_id: str, daten: dict = Body(...)):
        kern.ergebnis_manuell(spiel_id, daten["tore_heim"], daten["tore_auswaerts"])
        return {"ok": True}

    # -- Wettzettel / Bestätigung / Ausführung ---------------------------------------------------
    @api.get("/api/wettzettel")
    async def wettzettel():
        return kern.wettzettel()

    @api.post("/api/wettzettel")
    async def wettzettel_neu(daten: dict = Body(...)):
        return kern.wettzettel_hinzufuegen(daten["spiel_id"], daten.get("tipp"), daten.get("uebersteuern") is True,
                                           daten.get("prognose") is True)

    @api.patch("/api/wettzettel/{wette_id}")
    async def wettzettel_aendern(wette_id: int, daten: dict = Body(...)):
        return kern.wettzettel_aendern(wette_id, daten)

    @api.delete("/api/wettzettel/{wette_id}")
    async def wettzettel_weg(wette_id: int):
        kern.wettzettel_entfernen(wette_id)
        return {"ok": True}

    @api.post("/api/bestaetigen")
    async def bestaetigen(daten: dict = Body(...)):
        probelauf = daten.get("probelauf", True)
        if not isinstance(probelauf, bool):
            raise AppFehler("probelauf muss true oder false sein")
        return kern.bestaetigen(daten.get("wette_ids") or [], probelauf=probelauf, haken=daten.get("haken") is True)

    @api.get("/api/ausfuehrung")
    async def ausfuehrung():
        return kern.ausfuehrung()

    @api.post("/api/wette/{wette_id}/rueckfrage")
    async def rueckfrage(wette_id: int, daten: dict = Body(...)):
        return kern.rueckfrage(wette_id, daten.get("aktion", ""))

    @api.post("/api/wette/{wette_id}/unklar_pruefen")
    async def unklar_pruefen(wette_id: int):
        return await kern.unklar_pruefen(wette_id)

    @api.post("/api/wette/{wette_id}/unklar_aufloesen")
    async def unklar_aufloesen(wette_id: int, daten: dict = Body(...)):
        q = daten.get("quote")
        if not isinstance(daten.get("platziert"), bool):
            raise AppFehler("platziert muss true oder false sein")
        return kern.unklar_aufloesen(wette_id, daten["platziert"], daten.get("wett_id"),
                                     float(str(q).replace(",", ".")) if q else None)

    # -- NOT-AUS ----------------------------------------------------------------------------------
    @api.post("/api/notaus")
    async def notaus():
        return await kern.not_aus()

    @api.post("/api/notaus/freigeben")
    async def freigeben():
        kern.freigeben()
        return {"ok": True}

    # -- Logbuch / Auswertung / Einstellungen ------------------------------------------------------
    @api.get("/api/logbuch")
    async def logbuch(von: str | None = None, bis: str | None = None):
        return kern.logbuch(von, bis)

    @api.get("/api/logbuch.csv")
    async def logbuch_csv(von: str | None = None, bis: str | None = None):
        return Response(kern.csv(von, bis), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="wettsyndikat_logbuch.csv"'})

    @api.get("/api/auswertung")
    async def auswertung(von: str | None = None, bis: str | None = None):
        return kern.auswertung(von, bis)

    @api.get("/api/kalender")
    async def kalender():
        return await kern.kalender()

    @api.get("/api/historie")
    async def historie(liga: str, neu: bool = False):
        try:
            return await asyncio.to_thread(kern.historie, liga, neu)
        except KeyError as ex:
            raise AppFehler(str(ex.args[0] if ex.args else ex))

    @api.get("/api/einstellungen")
    async def einstellungen():
        return kern.einstellungen()

    @api.post("/api/einstellungen")
    async def einstellungen_speichern(daten: dict = Body(...)):
        return kern.einstellungen_speichern(daten.get("aenderungen") or {}, daten.get("bestaetigt") is True)

    @api.post("/api/gewichte/uebernehmen")
    async def gewichte():
        return kern.gewichte_uebernehmen()

    @api.post("/api/modell/{modell}/limit_zuruecksetzen")
    async def limit_reset(modell: str):
        kern.modell_limit_zuruecksetzen(modell)
        return {"ok": True}

    @api.get("/api/protokoll")
    async def protokoll(nach: int = 0, limit: int = 200):
        return kern.protokoll(nach, min(limit, 1000))

    @api.post("/api/diagnose")
    async def diagnose():
        return await kern.diagnose()

    return api
