"""Windows-Start im Hintergrund, mit begrenzten Neustarts nach einem Absturz."""
from __future__ import annotations

import logging
import subprocess
import sys
import time

from .config import DATEN_DIR, PROJEKT


def main() -> None:
    DATEN_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=DATEN_DIR / "betrieb.log", encoding="utf-8", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    befehl = [sys.executable, "-B", "-m", "wettsyndikat"]
    hintergrund = "--ohne-browser" in sys.argv
    fehler = 0
    while True:
        start = time.monotonic()
        with (DATEN_DIR / "konsole.log").open("a", encoding="utf-8") as ausgabe:
            p = subprocess.Popen(befehl + (["--ohne-browser"] if hintergrund else []), cwd=PROJEKT,
                                 stdin=subprocess.DEVNULL, stdout=ausgabe, stderr=subprocess.STDOUT)
            logging.info("Server gestartet (PID %s)", p.pid)
            code = p.wait()
        if code == 0:
            # NOT-AUS, reguläres Beenden oder bereits laufender Server.
            logging.info("Server regulär beendet (PID %s)", p.pid)
            return
        fehler = 1 if time.monotonic() - start > 300 else fehler + 1
        logging.error("Server unerwartet beendet (PID %s, Code %s)", p.pid, code)
        if fehler > 3:
            logging.error("Mehrfacher Startfehler. Bitte konsole.log prüfen.")
            return
        hintergrund = True
        time.sleep(5 * fehler)


if __name__ == "__main__":
    main()
