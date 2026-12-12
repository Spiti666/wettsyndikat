"""Startbefehl:  python -m wettsyndikat

Startet den lokalen Server und öffnet die Oberfläche im Browser.
"""
from __future__ import annotations

import asyncio
import logging
import socket
import sys
import threading
import webbrowser

import uvicorn

from .config import DATEN_DIR, Konfig


def main() -> None:
    DATEN_DIR.mkdir(parents=True, exist_ok=True)
    # Unsichtbarer Start (pythonw, Autostart): keine Konsole -> Ausgaben in die Protokolldatei umleiten
    if sys.stdout is None or sys.stderr is None:
        ausgabe = open(DATEN_DIR / "konsole.log", "a", encoding="utf-8")
        sys.stdout = sys.stdout or ausgabe
        sys.stderr = sys.stderr or ausgabe
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(DATEN_DIR / "wettsyndikat.log", encoding="utf-8")],
    )
    if sys.platform == "win32":
        # Playwright braucht unter Windows die Proactor-Ereignisschleife
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    cfg = Konfig()
    host = str(cfg.e("server.host", "127.0.0.1"))
    if host not in ("127.0.0.1", "localhost"):
        print("Aus Sicherheitsgründen läuft die App nur lokal (127.0.0.1).")
        host = "127.0.0.1"
    port = int(cfg.e("server.port", 8765))

    url = f"http://{host}:{port}/"
    oeffnen = cfg.e("server.browser_oeffnen", True) and "--ohne-browser" not in sys.argv
    # Vor Datenbank-Wiederherstellung, KI und Zeitplan exklusiv binden.
    # Ein zweiter Start darf laufende Analysen oder Aufträge nicht verändern.
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform == "win32":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((host, port))
    except OSError:
        sock.close()
        import httpx
        try:
            status = httpx.get(url + "api/status", timeout=3, trust_env=False).json()
            if not all(k in status for k in ("zeitplan", "notaus", "probelauf", "wettzettel")):
                raise RuntimeError("Port ist durch einen anderen Dienst belegt")
        except Exception:
            logging.exception("Server kann %s nicht verwenden", url)
            raise
        logging.info("Wettsyndikat läuft bereits auf %s", url)
        if oeffnen:
            webbrowser.open(url)
        return
    from .server import erstelle_app

    api = erstelle_app()
    print("=" * 64)
    print("  Wettsyndikat läuft.  Oberfläche:", url)
    print("  Zum Beenden NOT-AUS in der App verwenden.")
    print("=" * 64)
    # --ohne-browser: für den Autostart (die Oberfläche öffnet sich dann nicht von selbst)
    if oeffnen:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()

    server = uvicorn.Server(uvicorn.Config(api, host=host, port=port, log_level="warning"))
    wachhalten = None
    if sys.platform == "win32":
        import ctypes

        wachhalten = ctypes.windll.kernel32.SetThreadExecutionState
        if wachhalten(ctypes.c_uint(0x80000001)):  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
            logging.info("Windows-Standby durch Inaktivität während des App-Betriebs ausgesetzt")
        else:
            logging.warning("Windows-Standby konnte für die App nicht ausgesetzt werden")
    try:
        # serve() direkt aufrufen, damit unsere Ereignisschleife (Proactor) genutzt wird
        asyncio.run(server.serve(sockets=[sock]))
        if not server.started:
            raise RuntimeError("Serverstart fehlgeschlagen")
    finally:
        sock.close()
        if wachhalten is not None:
            wachhalten(ctypes.c_uint(0x80000000))  # ES_CONTINUOUS


if __name__ == "__main__":
    main()
