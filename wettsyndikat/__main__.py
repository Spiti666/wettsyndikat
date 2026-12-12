"""Startbefehl:  python -m wettsyndikat

Startet den lokalen Server und öffnet die Oberfläche im Browser.
"""
from __future__ import annotations

import asyncio
import logging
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

    from .server import erstelle_app

    api = erstelle_app()
    url = f"http://{host}:{port}/"
    print("=" * 64)
    print("  Wettsyndikat läuft.  Oberfläche:", url)
    print("  Zum Beenden dieses Fenster schließen oder Strg+C drücken.")
    print("=" * 64)
    # --ohne-browser: für den Autostart (die Oberfläche öffnet sich dann nicht von selbst)
    if cfg.e("server.browser_oeffnen", True) and "--ohne-browser" not in sys.argv:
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
        asyncio.run(server.serve())
    finally:
        if wachhalten is not None:
            wachhalten(ctypes.c_uint(0x80000000))  # ES_CONTINUOUS


if __name__ == "__main__":
    main()
