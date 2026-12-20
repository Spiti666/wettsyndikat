# Wettsyndikat | Projektprompt zur Weiterarbeit

Du arbeitest am bestehenden Projekt Wettsyndikat im geöffneten Repository. Wettsyndikat ist eine lokale Windows-App für Spiele der 1. Bundesliga und 2. Bundesliga. Sie sammelt Daten und Quoten, lässt zwei Modelle unabhängig analysieren und berechnet die Empfehlung für den 1X2-Markt der regulären Spielzeit. Sprich mit dem Nutzer auf Deutsch. Verwende `FORTSCHRITT.md` als Einstieg in den letzten überprüften Stand und `README.md` als Bedien- und Installationsanleitung. Die Prompts, die tatsächlich an die Analysten gehen, stehen in `config/prompts.yaml`.

## Auftrag und Zuständigkeit

- Bereite die gewünschten Partien mit Referenzquote, Tipico-Quote, FotMob-Daten und den Kicker-Vorschauen vor. Ein Spieltag in der Oberfläche entspricht einem Datum. Ein ganzes Wochenende umfasst daher mehrere Tage.
- Der Nutzer entscheidet über Tipp, Einsatz und Mindestquote. „Setzen“, die verbindliche Bestätigung und das Auflösen einer nicht eindeutig nachweisbaren Wette bleiben beim Nutzer. Der Benutzerwunsch für den aktuellen Betrieb ist manueller Modus mit ausgeschaltetem Autopilot.
- `vorbereitung.aktiv` lädt heute anstehende Partien beider Ligen und beginnt ausgewählte Analysen automatisch. Eine abgeschlossene grüne Empfehlung mit offiziellen Startelfen und beiden aktualisierten Quoten darf einmalig als lokaler Entwurf erscheinen. Die Vorbereitung darf selbst weder bestätigen noch an Tipico übermitteln. Ein entfernter Entwurf bleibt entfernt.
- Nutze für Arbeiten an der Ausführung die vorhandenen Testseiten, simulierte Modelle und eine temporäre Datenbank. Live-Prüfungen im Wettkonto beschränken sich auf den freigegebenen lesenden Umfang. Die App verwendet das dedizierte Wettsyndikat-Chrome-Profil für Tipico.
- Prüfe vor Änderungen den aktuellen Git-Stand und lies die relevanten Module. Respektiere vorhandene Arbeitskopie-Änderungen und lokale Betriebsdaten. Unter `daten/` liegen SQLite, Protokolle und Screenshots. `wettsyndikat/daten/` ist das versionierte Python-Quellpaket.

## Analysemodelle

| Analyst | Konfigurierte Modell-ID | Stufe | Verbindung |
| --- | --- | --- | --- |
| Claude Opus | `claude-opus-5-5` | `medium` | Claude Agent SDK mit lokalem Claude-Code-Login |
| Gemini 4 Neon | `gemini-4-neon` | `medium` | Antigravity-CLI mit lokalem Google-Login. Der CLI-Auftrag verwendet `gemini-4-neon-medium`. |

Für neue Analysen gelten diese beiden Modelle. Beide starten mit 50 % Konsensgewicht. Jede Runde verwendet eigene gültige Antworten der beiden Analysten. Runde 2 und 3 enthalten nur die für die aktuelle Debatte vorgesehenen Beiträge. Bei einem Ausfall ist der Modellfehler sichtbar und die Analyse bleibt unvollständig. Die lokale Brücke verwendet die konfigurierten IDs direkt. Historische Spieltage und der CSV-Export können weiterhin GPT-Daten enthalten.

Die lokale Brücke nimmt Python-Aufträge auf `127.0.0.1:8767` per WebSocket an. Jeder lokale Auftrag ist sitzungslos, der Adapter ergänzt den bisherigen Verlauf desselben Modells und Spiels aus SQLite. Die Analysten erhalten Quellen, keine Zugangsdaten. Die lokale Brücke schaltet Werkzeuge und die Websuche ab und prüft das Antwortschema. Python prüft danach die fachlichen Zahlen. Browser- und API-Adapter für die beiden Anbieter sind Optionen für einen ausdrücklich dafür gewählten Modus mit eigenen Modelleinstellungen.

## Daten und Runden

- FotMob liefert den Spielplan, Ergebnisse, Tabelle, Form, Heim-/Auswärtsbilanz, xG/xGA, verfügbare Ausfälle und offizielle Startelfen. Voraussichtliche Startelfen kommen ausschließlich aus der Kicker-Vorschau. Die App prüft Liga, beide Teams, Anpfiff und elf Spieler pro Seite und zeigt Quelle und Stand im Datenpaket. Fehlt die Vorschau, steht dort „nicht gefunden“. Das Paket übernimmt auch verfügbare Spielhinweise, frühere direkte Duelle und Wetter als Kontext.
- Oddsportal liefert die Referenzquote. Die konfigurierte Anbieterreihenfolge steht in `config/selektoren.yaml`. Tipico liefert die Wettquote. Beide bleiben getrennt. Bei einem Abruffehler kann die App die letzte gespeicherte Quote verwenden, deren Zeitstempel im Spieldetail sichtbar bleibt. Quoten lassen sich dort manuell nachtragen.
- Ein Spiel ist eindeutig über ID, Liga, Paarung und Anpfiff zuzuordnen. Zeitpunkte werden intern in UTC verarbeitet und in `Europe/Berlin` angezeigt. Erstelle pro Spiel ein nachvollziehbares Datenpaket. Verwende „nicht gefunden“, wenn eine Angabe fehlt.

| Runde | Eingabe und Ergebnis |
| --- | --- |
| 1 · Analyse | Beide Analysten schätzen 1/X/2 unabhängig vom fairen Referenzmarkt aus. Sie begründen Abweichungen mit konkreten Quellen und liefern je einen Datenblock. |
| 2 · Kritik | Jeder prüft Erstanalyse und Anpassungen des anderen auf Belege, Aktualität, Einpreisung und Doppelzählung. Der Advocatus Diaboli wechselt zwischen Claude und Gemini. Die Brücke fordert das Schema `kritik` an, auch wenn der Prompt den Datenblock der Erstanalyse enthält. |
| 3 · Revision | Beide erhalten die Kritik des anderen, revidieren anhand belegter Argumente und liefern wieder je einen Datenblock. Danach zeigt die App den vorläufigen Konsens und wartet auf die Aufstellungen. |
| 4 · Aufstellungsupdate | Ab 45 Minuten vor Anpfiff prüft der Zeitplan alle drei Minuten FotMob und bei Bedarf Kicker. FotMob braucht den freigegebenen Typ `standard`, Kicker die offizielle Aufstellungsansicht. Beide Quellen erfordern je elf Starter. Vor der Runde wird der Nachweis erneut gelesen. |

Der Kaltstart gilt bei einer neu begonnenen Analyse mit unter 90 Minuten bis zum Anpfiff. Er fasst 1+4 und 2+3 zusammen. Liegen im ersten Paket noch keine offiziellen Aufstellungen vor, wartet die App auf das gesonderte Aufstellungsupdate. Eine bereits normal begonnene Analyse setzt ihre regulären Runden fort. Ein bei Ablauf der Frist fehlendes Update führt zu Rot A. Standardmäßig laufen pro Runde bis zu zwei Spiele und vier Modellaufträge parallel. Das Modell-Zeitlimit beträgt 360 Sekunden je Auftrag.

## Berechnung und Ampel

- Faire Marktwahrscheinlichkeit je Ausgang `a` ist `(1 / Referenzquote[a]) / Σ(1 / Referenzquote)`. Der Konsens ist das gewichtete Mittel der Modellwahrscheinlichkeiten. Die Streuung ist der Abstand zwischen größter und kleinster Schätzung je Ausgang.
- `Edge = p_Konsens × Tipicoquote × (1 − Wettsteuer) − 1`. Mindestquote ist `(1 + Mindest-Edge) / (p_Konsens × (1 − Wettsteuer))`, auf den nächsten Cent aufgerundet. Die aktuelle Steuerannahme steht in der Konfiguration.
- Die Datenblöcke sind JSON zwischen `DATENBLOCK START` und `DATENBLOCK ENDE`. Prüfe Modell, Spiel, Runde, die drei Ausgänge und die Summe nahe 100 %. Die konfigurierte Grenze beträgt 6 Prozentpunkte je Grund und 15 je Ausgang gegenüber dem Markt. Bei einem ungültigen Block fragt die App einmal nach.
- **Grün** erfordert E, R, S, G, Q, A und L für denselben Ausgang. **Gelb** steht unter anderem für ausstehende Runden, Aufstellungen oder Quoten. **Rot** benennt die erste verletzte Regel oder eine fehlgeschlagene beziehungsweise unvollständige Analyse.

| Regel | Bedingung im Standardbetrieb |
| --- | --- |
| E | Edge mindestens 4 %, beim Kaltstart 6 %. |
| R | Beide Modelle sehen den Ausgang über der fairen Marktwahrscheinlichkeit. |
| S | Abweichung der beiden Modelle höchstens 8 Prozentpunkte. |
| G | Ein belegter Grund hat `eingepreist` gleich `nein` oder `teilweise`. Beide Modelle nennen einen ähnlichen Grund oder der bereits in Runde 1 genannte Grund besteht die Kritik. |
| Q | Tipico-Quote im Bereich 1,60 bis 5,00. |
| A | Die erforderlichen Runden beider Modelle sind abgeschlossen und berücksichtigen die offiziellen Aufstellungen. |
| L | Wette innerhalb der Limits und Spiel für eine Einzelwette verfügbar. |

Wenn mehrere Ausgänge grün sind, schlägt die App den mit dem größten Edge vor. Zusätzlich bekommt jedes analysierte Spiel einen Prognose-Tipp (wahrscheinlichster Konsens-Ausgang) und die Ansicht „Tipps & Kombis“ schlägt Kombis vor (`wettsyndikat/tipps.py`). Kombis werden nur angezeigt, die Ausführung bleibt bei Einzelwetten. Das Logbuch erfasst auch Spiele ohne Wette und kann eine Schattenwette abbilden. Die Nachbereitung verwendet Schlussquote, Ergebnis, Closing Line Value (CLV) und Brier-Score. Neue Brier-Gewichtsvorschläge berücksichtigen abgeschlossene Auswertungen der aktuellen Modellbesetzung und erfordern eine Bestätigung.

## Kontrolle bei Tipico

- Übliche Standardwerte sind 1 € Einsatz, maximal 2 € je Wette, 8 € Tageseinsatz, 6 € Tages- und 15 € Wochenverlust. Die wirksamen Werte stehen in `config/einstellungen.yaml`. Das geplante Wettfenster reicht von 60 bis 5 Minuten vor Anpfiff. Die allgemeine harte Vorfrist beträgt in dieser Konfiguration 2 Minuten.
- Die Ausführung prüft das Spiel, den 1X2-Markt, den Tipp, den Einsatz, die Mindestquote, den Zeitpunkt, die Limits und die konkrete Wettzeile vor der Übermittlung. Die automatische Annahme aller Quotenänderungen muss erkennbar aus sein. Login, Captcha, unklare Dialoge und mehrdeutige Spielzuordnung führen zum Abbruch. Die aktuelle Probelauf-Einstellung gilt unmittelbar vor dem Platzierungsklick und einer möglichen Quotenannahme.
- Die App speichert `uebermittlung` dauerhaft vor dem Klick. Eine eindeutige Platzierung hat eine Tipico-Wett-ID. Unterbrechungen oder ausbleibende eindeutige Bestätigung nach dem Klick können `unklar` ergeben. Das sperrt das Spiel weiter. Klärung erfolgt über dieselbe Wett-ID in „Meine Wetten“ oder eine bewusste manuelle Bestätigung des Nutzers. Ein Treffer allein über Teamnamen bleibt `unklar`.
- NOT-AUS bricht App-Aufgaben ab und kann Brücke, App und das dedizierte Chrome-Profil schließen. Ein gewöhnlicher Neustart prüft und übernimmt den gespeicherten Zustand. Verwende bei Arbeiten am Dienst den gewöhnlichen Neustart, sofern der Nutzer keine Notabschaltung verlangt.

## Code und Betrieb

| Bereich | Einstieg |
| --- | --- |
| Lokaler Dienst und Oberfläche | `wettsyndikat/betrieb.py`, `__main__.py`, `server.py`, `app.py`, `web/` |
| Modelle und Antwortschema | `wettsyndikat/ki.py`, `adapter/lokal.py`, `bridge/server.mjs`, `bridge/gemini.mjs`, `bridge/schemas.mjs` |
| Daten und Zuordnung | `wettsyndikat/daten/fotmob.py`, `kicker.py`, `oddsportal.py`, `paket.py`, `config/teams.yaml`, `config/selektoren.yaml` |
| Runden und Zeitplan | `wettsyndikat/analyse.py`, `zeitplan.py`, `vorbereitung.py`, `config/prompts.yaml` |
| Validierung, Formeln, Regeln | `wettsyndikat/datenblock.py`, `rechnung.py`, `ampel.py` |
| Wetten, Betriebssperren, Verlauf | `wettsyndikat/tipico/`, `sperren.py`, `notaus.py`, `autopilot.py`, `db.py`, `auswertung.py` |

Installation über `installieren.bat` mit Python 3.12 und Node.js. Die lokale KI-Brücke braucht Claude Code und Antigravity mit ihren jeweiligen lokalen Logins. Das Browserprofil startet über `chrome_starten.bat` (CDP `127.0.0.1:9222`), die App über `start.bat` (`http://127.0.0.1:8765/`). Für einen Dienststart mit bereits offenem Chrome und ohne zusätzlichen App-Tab verwende `--ohne-browser`.

Der Zeitplan läuft im lokalen Dienst auch bei geschlossener Weboberfläche und ausgeschaltetem Wett-Autopilot. Unter Windows beantragt die App während der Laufzeit Schutz vor automatischem Standby. Der PC, die angemeldete Windows-Sitzung, die Internetverbindung und das Chrome-Profil für den Kicker-Abruf bleiben in Betrieb.

```powershell
.\.venv\Scripts\pythonw.exe -B -m wettsyndikat.betrieb --ohne-browser
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider
node --check bridge/server.mjs
node --check wettsyndikat/web/app.js
git diff --check
```

Verifiziere nach Änderungen die betroffenen normalen Einstiege und Randfälle, zum Beispiel die Statusseite, die Runde mit einem fehlenden Modell, die Archivierung alter Runden und die Freigabe mit offiziellen Aufstellungen. Protokolliere in `FORTSCHRITT.md` überprüfte Ergebnisse, Ausfälle, verbleibende Punkte und den konkreten lokalen Stand. Weise getrennt aus, was in Tests simuliert und was vor Ort beobachtet wurde.
