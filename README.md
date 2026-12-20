# Wettsyndikat

**Lokale App für die Analyse von 1X2-Spielen der 1. und 2. Bundesliga, Premier League, Serie A und LaLiga mit Claude und Gemini. Die App berechnet Konsens, Edge und Ampel. Im manuellen Betrieb wählen und bestätigen Sie die Wetten in der Weboberfläche.**

> Die Analysten liefern Wahrscheinlichkeiten und Begründungen. Die App berechnet daraus ihre Empfehlung. Im manuellen Betrieb setzt sie erst nach Ihrer Bestätigung und nur ab der vereinbarten Mindestquote.

**Stand 15. Dezember 2026.** Die App bereitet die heutigen Partien automatisch vor. In der Konfiguration des Repositorys ist der Wett-Autopilot eingeschaltet und der Probelauf an: Der Autopilot füllt Wettscheine aus, platziert aber nichts, solange der Probelauf an ist. [Projektprompt](prompt.md) · [Fortschritt und Übergabe](FORTSCHRITT.md) · [Testbericht](TESTBERICHT.md)

### Funktionen auf einen Blick

- **Zwei Analysten über lokale Logins.** Claude Opus arbeitet mit `medium`, Gemini 4 Neon mit `medium`. Die lokale Brücke verwendet das Claude Agent SDK und die Antigravity-CLI. Sie prüft beide Antworten gegen ein JSON-Schema.
- **Vier Runden je Spiel.** Auf Analyse, Kritik und Revision folgt das Update mit beiden offiziellen Startelfen. Der Autopilot startet 2,5 Stunden vor Anpfiff, so entfällt der Kaltstart; er greift nur noch, wenn eine Analyse mit weniger als 90 Minuten Vorlauf beginnt.
- **Daten mit Quelle und Uhrzeit.** FotMob ist die Hauptquelle für Form und Statistik: Spielplan, Tabelle, Heim-/Auswärtsbilanz, Form der letzten fünf Spiele, xG/xGA, Ausfälle, direkte Duelle, Spielhinweise, Belastung, voraussichtliche und offizielle Startelfen. Für die voraussichtliche Startelf ist Kicker die erste Quelle; hat Kicker noch keine, springt FotMob ein (Prognose, sonst letzte Startelf). Alles andere kommt von FotMob, auch die Spielerbewertungen: Ø Saisonnote der erwarteten Elf, beste und schwächste Spieler, Marktwert, Alter und die Saisonnote jedes Verletzten oder Gesperrten. Oddsportal und Tipico liefern Referenz- und Wettquoten.
- **Konsens, Edge, Mindestquote und Ampel** mit den Regeln E/U/R/S/G/Q/A/L, vollständig im Code berechnet. Beim Unentschieden und bei Außenseitern zählt nur die halbe KI-Abweichung vom Markt; Regel U stoppt unplausible Edges über 15 % und Unentschieden ohne Bestätigung durch Statistikmodell und Elo.
- **Tipp für jedes Spiel und Kombi-Vorschläge.** Neben der strengen Value-Ampel zeigt „Tipps & Kombis“ für jede analysierte Partie den wahrscheinlichsten Ausgang nach Statistik, Form und Aufstellung, dazu Sicherheits-, Value- und mutige Kombis mit Gesamtquote, Trefferchance und Systemvariante. Ein quotenfreies Statistikmodell (Poisson aus Tabelle und xG) ist die dritte Stimme neben Claude und Gemini. Jede Kombi wird als Papier-Kombi mitgeschrieben und abgerechnet, die Auswertung misst die Trefferquote je Stufe.
- **Tipico-Ausführung in 10 Schritten** mit harten Sperren im Code: Limits, eine Wette pro Spiel, Mindestquote, Abbruch bei Captcha, Login oder unbekanntem Dialog. **Probelauf** beim ersten Start an.
- **Aufstellungsprüfung im Hintergrund.** Der Zeitplan arbeitet auch bei geschlossener Weboberfläche und ausgeschaltetem Wett-Autopilot.
- **Automatische Vorbereitung.** Die App lädt den heutigen Spielplan und analysiert ausgewählte Partien. Eine grüne Empfehlung mit beiden bestätigten Startelfen und aktualisierten Quoten erscheint als lokaler Entwurf. Die App wartet auf Ihre Entscheidung im Wettzettel.
- **Autopilot.** Diese gesonderte Einstellung lädt den Spieltag, analysiert und startet nach Abschluss einen Wettauftrag. Sie ist in der aktuellen Konfiguration eingeschaltet; für eine rein manuelle Wettentscheidung unter Einstellungen → Autopilot ausschalten.
- **Derzeit nur Papier (seit 19. Dezember).** Der Hauptschalter `tipico_ausfuehrung` ist aus: Die App liest bei Tipico nur Quoten, meldet sich nie an, füllt keinen Wettschein aus und zeigt keine Anmelde-Hinweise. Der Autopilot analysiert weiter und schreibt den Prognose-Tipp (den wahrscheinlichsten Ausgang, nicht den Außenseiter mit dem größten Edge) als Papier-Tipp mit der aktuellen Tipico-Quote mit (Auswertung Karte 15, Status „nur Papier“). Für eine spätere Aktivierung: Einstellungen → Wett-Autopilot → „Bei Tipico ausführen“ und unter Automatische Vorbereitung die Sitzungs-Wiederaufnahme und Anmeldeprüfung wieder einschalten (`tipico_login.aktiv`, `vorbereitung.tipico_anmeldung`). Der Probelauf bleibt davon unabhängig.
- **Fünf Ligen:** 1. und 2. Bundesliga, Premier League, Serie A und LaLiga, als Kürzel mit Länderflagge.
- **Laufender Kalender** in der Übersicht: heute in der Mitte, 15 Tage zurück und voraus, mit den Flaggen der Länder, die an einem Tag spielen.
- **Historischer Check** (Idee aus ProphitBet): das Statistikmodell über drei Spielzeiten von football-data.co.uk nachgespielt, mit Kalibrierung und Rendite je Mindest-Edge.
- **Elo und Belastung im Statistikmodell:** Elo-Stärke über mehrere Spielzeiten (im Rückblick in allen fünf Ligen besser als das Tormodell allein), dazu Ruhetage und Spiele aller Wettbewerbe der letzten 14 Tage.
- **Weitere Märkte auf dem Papier:** Über/Unter 2,5, beide treffen, Doppelte Chance (als Splitwette bei Tipico) und Asiatisches Handicap – mit Marktquote, Edge und eigener Auswertung, ohne echte Wetten.
- **Tagesbericht, Teamseite und Verlauf:** Morgenkarte mit Plan, gestriger Bilanz und Warnungen; je Team Tabelle, Elo, Form und Trefferquote unserer Tipps; im Spiel der Verlauf der Einschätzung von Runde zu Runde und der Quoten bis zum Anpfiff.
- **Frühquoten:** Die App lädt die Spiele der nächsten sieben Tage und liest die Quoten schon unter der Woche – Referenz alle 12 Stunden, Tipico ab 36 Stunden vor Anpfiff. Starke Bewegungen werden markiert, die Analysten bekommen den Verlauf ins Datenpaket, die Auswertung zeigt den besten Zeitpunkt zum Setzen.
- **Nachbetrachtung:** Nach dem Abpfiff hält die App ohne KI fest, welche Begründungen aufgingen und wer näher am Ergebnis lag als der Markt. Vor dem nächsten Spiel eines Teams steht das als Rückblick im Datenpaket.
- **Tipico robust:** Anmeldung 10 Minuten vor dem Setzen prüfen (abgelaufene Sitzung wird über „Anmelden“ wiederaufgenommen, nie mit Passwort), Hinweis „Deine 30-Tage Übersicht“ selbst bestätigen, Spielsuche über Ligaseite, unscharfe Namen mit Anstoßzeit, Teamseite und Tipico-Suche, Quoten ab 10 ohne Nachkommastellen.
- **Betrieb:** „Wochenende laden“ (Fr–Mo auf einmal), Tipico-Selbsttest je Liga, tägliche Datenbank-Sicherung mit 14 Tagen Aufbewahrung, CLV je Stimme und KI-Laufzeit in der Auswertung.
- **Weboberfläche** mit Live-Denken der Analysten und **NOT-AUS**.
- **Logbuch** mit Schattenwetten, Schlussquote und CLV, CSV-Export und Auswertung (Brier-Score, Debatten-, Filter- und Übersteuert-Check, Probelauf-Tipps auch ohne Wettschein, Ampel-Prüfung je Regel und Veto).

### Schnellstart

```bat
:: einmalig
installieren.bat          :: Python-Umgebung + KI-Brücke (Node.js nötig)
:: einmalig: Claude Code und Antigravity anmelden – siehe Abschnitt 3a
chrome_starten.bat        :: eigenes Chrome-Profil, darin bei tipico.de einloggen

:: jedes Mal
start.bat                 :: öffnet die Weboberfläche unter http://127.0.0.1:8765

:: optional: ohne Sie am PC
autostart_einrichten.bat  :: startet Chrome + App nach jeder Windows-Anmeldung unsichtbar
```

Tests: `tests_starten.bat` oder `.venv\Scripts\python -m pytest`.

### Inhalt des Repositorys

| Pfad | Inhalt |
|---|---|
| `wettsyndikat/` | Python-App: Analyse, Ampel, Sperren, Tipico-Ausführung, Weboberfläche (`web/`) |
| `bridge/` | KI-Brücke (Node.js): `server.mjs`, `gemini.mjs`, `schemas.mjs` |
| `config/` | Einstellungen, Prompts, Selektoren, Teamnamen (YAML, vom Nutzer änderbar) |
| `tests/` | Abnahmetests (pytest, teils mit nachgebauten Seiten im echten Chrome) |
| `*.bat` | Installation, Start, Chrome-Start, Tests |
| `README.md`, `prompt.md`, `FORTSCHRITT.md`, `TESTBERICHT.md` | Bedienung, Projektprompt, Übergabe und Teststand |

Der Klon enthält das Quellpaket `wettsyndikat/daten/`. Die lokale Datenbank mit Spieltagen, Quoten und Analysen, Screenshots und Protokollen liegt im getrennten Ordner `daten/`. Die Installation legt `.venv/` und `bridge/node_modules/` auf dem jeweiligen Rechner an.

---

## Inhalt

1. [Bitte zuerst lesen](#1-bitte-zuerst-lesen)
2. [Installation (einmalig)](#2-installation-einmalig)
3. [KI-Logins und Chrome einrichten (einmalig)](#3-ki-logins-und-chrome-einrichten-einmalig)
4. [App starten](#4-app-starten)
5. [Ein Spieltag Schritt für Schritt](#5-ein-spieltag-schritt-für-schritt)
6. [Die Bildschirme](#6-die-bildschirme)
7. [Ampel und Regeln](#7-ampel-und-regeln)
8. [NOT-AUS](#8-not-aus)
9. [Probelauf ausschalten und erste echte Wette](#9-probelauf-ausschalten-und-erste-echte-wette)
    - [Autopilot: alles selbstständig](#autopilot-alles-selbstständig)
10. [Einstellungen und Konfigurationsdateien](#10-einstellungen-und-konfigurationsdateien)
11. [Wenn sich eine Webseite ändert](#11-wenn-sich-eine-webseite-ändert)
12. [Offizielle API statt Browser](#12-offizielle-api-statt-browser)
13. [Probleme und Lösungen](#13-probleme-und-lösungen)
14. [Sicherheit und Datenschutz](#14-sicherheit-und-datenschutz)
15. [Technische Hinweise](#15-technische-hinweise)

---

## 1. Bitte zuerst lesen

- **AGB prüfen.** Viele Buchmacher verbieten automatisierte Software in ihren AGB. Bitte prüfen Sie die AGB von Tipico und die Nutzungsbedingungen Ihrer Claude- und Gemini-Konten.
- **Nur Spielgeld.** Laden Sie nur so viel Guthaben auf Ihr Tipico-Konto, wie das System verlieren darf, und setzen Sie **in Tipico selbst** ein niedriges Einzahlungslimit.
- **Tipp ja, Value selten.** Jedes analysierte Spiel bekommt einen Prognose-Tipp. Die strenge Value-Ampel zeigt trotzdem meist „kein Value“ oder „knapp“: Grün heißt, dass auch die Quote einen messbaren Vorteil bietet. Rot erscheint nur, wenn die Analyse fehlt oder ein Limit greift.
- **Der Probelauf ist am Anfang eingeschaltet.** Die App füllt den Wettschein aus, klickt aber nicht auf „Wette platzieren“, bis Sie den Probelauf bewusst ausschalten.
- Glücksspiel kann süchtig machen. Hilfe bekommen Sie anonym und kostenlos bei der BZgA: **0800 1 37 27 00** oder auf www.check-dein-spiel.de.

Beim ersten Start zeigt die App diese Hinweise noch einmal an.

---

## 2. Installation (einmalig)

**Voraussetzungen** sind Windows 10 oder 11, Google Chrome, **Node.js (LTS)**, eine Internetverbindung und die Konten für Claude und Gemini (Google).

### Schritt 1: Python installieren

1. Öffnen Sie https://www.python.org/downloads/ und laden Sie **Python 3.12** herunter.
2. Starten Sie den Installer. **Ganz wichtig:** Setzen Sie unten den Haken **„Add python.exe to PATH“**.
3. Klicken Sie auf „Install Now“ und warten Sie, bis die Installation fertig ist.

### Schritt 2: App installieren

1. Klonen Sie das Repository mit `git clone https://github.com/Spiti666/wettsyndikat.git` oder öffnen Sie Ihren vorhandenen Projektordner.
2. Doppelklicken Sie auf **`installieren.bat`**.
3. Das Fenster installiert die Python-Pakete und die **KI-Brücke** im Ordner `bridge` mit dem Claude Agent SDK.
4. Wenn „Fertig!“ erscheint, drücken Sie eine Taste.

Einen zusätzlichen Browser muss die App nicht herunterladen. Sie benutzt Ihr installiertes Google Chrome.

---

## 3. KI-Logins und Chrome einrichten (einmalig)

### 3a. Die KI-Analysten und ihre lokalen Logins

Die lokale KI-Brücke im Ordner `bridge` verwendet Ihre Anmeldungen in Claude Code und Antigravity.

| Analyst | Weg | Einmalig anmelden |
|---|---|---|
| **Claude** | Claude Agent SDK | Claude Code installieren und anmelden: Eingabeaufforderung öffnen, `npm install -g @anthropic-ai/claude-code`, dann `claude` starten und `/login` eingeben |
| **Gemini** | Antigravity-CLI (`agy`) | Antigravity von Google installieren und mit dem Google-Konto anmelden (die CLI liegt danach unter `%USERPROFILE%\.gemini\bin\agy.exe`) |

Die Karte **„Analysten“** auf der Übersicht zeigt Modell und Stufe. „KI-Status prüfen“ fragt die lokale Brücke ab. Der jeweilige Anbieter prüft den Login beim tatsächlichen Auftrag.

Die lokalen Analysten erhalten das Datenpaket und liefern JSON nach festem Schema. **Einstellungen → Adapter je Modell** zeigt die Einstellungen `claude-opus-5-5` mit `medium` und `gemini-4-neon` mit `medium`. Die Antigravity-CLI erhält `gemini-4-neon-medium`. Für Claude läuft jeder Auftrag mit der konfigurierten Opus-ID.

### 3b. Chrome für die Datenquellen und Tipico

Die App verwendet das eigene Chrome-Profil für **Kicker**, **Oddsportal** und **Tipico**. FotMob wird zunächst per HTTP gelesen und kann ebenfalls über Chrome abgerufen werden.

1. Doppelklicken Sie auf **`chrome_starten.bat`**.
2. Es öffnet sich ein **eigenes Chrome-Fenster**. Loggen Sie sich dort bei **tipico.de** ein. Die Tabs von claude.ai und gemini.google.com gehören zu den optionalen Browser-Adaptern.
3. **Lassen Sie dieses Chrome-Fenster offen**, solange die App arbeitet. Sie können es minimieren.

**Warum ein eigenes Chrome-Fenster?** Seit Chrome-Version 136 lässt Chrome die Fernsteuerung des normalen Profils nicht mehr zu. Die App benutzt deshalb ein eigenes Profil im Ordner `%LOCALAPPDATA%\Wettsyndikat\ChromeProfil`. Der Tipico-Login bleibt dort gespeichert. Die Fernsteuerung (Port 9222) ist nur von Ihrem Rechner aus erreichbar.

---

## 4. App starten

1. Richten Sie beim ersten Start mit `chrome_starten.bat` das separate Profil ein und melden Sie sich bei Tipico an.
2. Doppelklicken Sie auf **`start.bat`**. Es öffnet sich die [lokale Übersicht](http://127.0.0.1:8765/). Ein erneuter Start verwendet den bestehenden Server.
3. Das Schließen der Webseite lässt die App im Hintergrund weiterlaufen. **NOT-AUS** stoppt die Aufgaben und beendet bei der ausgelieferten Konfiguration die App einschließlich der Überwachung, der KI-Brücke und des separaten Chrome-Profils.

Die Startdatei verwendet `wettsyndikat.betrieb`. Endet der Server unerwartet mit einem Fehlercode, startet die Überwachung ihn nach fünf Sekunden erneut. Bei wiederholten Startfehlern folgen zwei weitere Versuche nach zehn und fünfzehn Sekunden. Prüfen Sie in diesem Fall `daten\betrieb.log` und `daten\konsole.log`. Nach NOT-AUS bleibt die App beendet. Für den direkten Start ohne Überwachung gibt es `.venv\Scripts\python -m wettsyndikat`.

**Betrieb ohne geöffnete Weboberfläche.** Mit `--ohne-browser` startet der Dienst ohne zusätzlichen App-Tab. `autostart_einrichten.bat` kann Chrome und den lokalen Dienst bei der Windows-Anmeldung starten. Der Dienst fragt offizielle Startelfen auch im manuellen Betrieb ab. Windows hält den Rechner während der App-Laufzeit bei Inaktivität wach. Die Windows-Sitzung, die Internetverbindung und das eigene Chrome-Profil werden für den Hintergrundbetrieb benötigt.

---

## 5. Ein Spieltag Schritt für Schritt

| Schritt | Wer | Was passiert |
|---|---|---|
| 1. Spieltag laden | App | Nach Bestätigung der Ersthinweise lädt die automatische Vorbereitung die heutigen Spiele aller fünf Ligen von FotMob. Andere Tage können Sie selbst laden. |
| 2. Datenpaket | App | Pro Spiel Tabelle, Form, xG/xGA, Heim-/Auswärtsbilanz, Ausfälle, Aufstellungen und Quoten mit Quelle und Uhrzeit. Für die Prognose braucht die App zwei vollständige Startelfen in der Kicker-Vorschau. |
| 3. Runde 1 – Analyse | App | Beide Modelle erstellen unabhängig ihre Erstanalyse. |
| 4. Runde 2 und 3 – Debatte | App | Beide Modelle prüfen gegenseitig ihre Analyse. Ein Modell übernimmt in Runde 2 die Rolle des Advocatus Diaboli. In Runde 3 revidieren beide ihre Einschätzung anhand der Kritik. |
| 5. Runde 4 – Aufstellungen | App | Ab 75 Minuten vor Anpfiff prüft die App alle 3 Minuten die offiziellen Startelfen. Meldet FotMob noch keine, prüft sie Kicker. Erst zwei bestätigte Startelfen geben das Aufstellungsupdate und die Quotenaktualisierung frei. |
| 6. Konsens und Ampel | App | Konsens, Edge, Streuung und Ampel rechnet die App selbst im Code, nicht eine KI. |
| 7. Auswahl | **Sie** | Prüfen Sie lokale Entwürfe auf dem Wettzettel oder legen Sie selbst ein Spiel darauf. |
| 8. Ausführung | App, nach Ihrer Bestätigung | Die App setzt jede bestätigte Wette bei Tipico und zeigt live, was passiert. |
| 9. Nachbereitung | App | Beim Anpfiff sichert die App die Schlussquote, nach Abpfiff das Ergebnis. Alles landet im Logbuch. |

**So bedienen Sie es:**

1. **Übersicht** zeigt die nächste Aufstellungsprüfung, den Systemstatus und einen laufenden Kalender (heute in der Mitte, ±15 Tage) mit den Flaggen der Länder, die an einem Tag spielen. Ein Klick auf einen geladenen Tag öffnet den Spieltag; bei anderen Tagen setzt er das Datum in „Spieltag laden“. Die automatische Vorbereitung kontrolliert Chrome und die lokale KI-Brücke regelmäßig. Bei einer abgelaufenen Tipico-Sitzung melden Sie sich im App-Profil an.
2. **Spieltag** wechselt zwischen gespeicherten Tagen und filtert nach Liga. Weitere Tage lassen sich unten in der Übersicht laden.
3. Die App beginnt die heutigen ausgewählten Spiele selbstständig. Für andere Tage oder den manuellen Start verwenden Sie „Auswahl analysieren“. Es laufen höchstens zwei Spiele und vier KI-Aufträge gleichzeitig.
4. Die nummerierten Felder zeigen den Fortschritt. Grün bedeutet fertig, Gelb laufend und Rot fehlgeschlagen. Für die spätere Runde 4 steht die erste oder letzte Prüfzeit direkt bei der Partie.
5. Ein Klick auf ein Spiel öffnet das **Spieldetail** mit allen Zahlen, dem Regel-Check und den vollständigen Chats.
6. Im **Wettzettel** prüfen Sie Tipp, Einsatz, Mindestquote und Zeitpunkt. Ein unveränderter automatischer Entwurf läuft an der harten Vorfrist ab. Manuell entfernte Entwürfe legt die Vorbereitung nicht erneut an.
7. **„Weiter zur Bestätigung“**: Der Dialog fasst alles zusammen. Erst wenn Sie den Haken „Ich bestätige diese Wetten“ setzen, wird „Jetzt bei Tipico setzen“ aktiv.
8. **Ausführung**: Hier sehen Sie pro Wette den Status, Screenshots vom Wettschein vor dem Klick und von der Bestätigung danach, die Wett-ID, die tatsächliche Quote und die Uhrzeit.

**Kaltstart.** Der Autopilot startet 150 Minuten vor Anpfiff und vermeidet ihn damit. Beginnt eine neue Analyse trotzdem mit weniger als 90 Minuten Vorlauf (z. B. nach einem Neustart), legt die App Runde 1+4 und 2+3 zusammen. Der Mindest-Edge steigt auf 6 %. Fehlen die offiziellen Startelfen im ersten Datenpaket, folgt das Aufstellungsupdate gesondert. An der Frist zeigt eine offene Analyse Rot A mit „Analyse unvollständig“.

---

## 6. Die Bildschirme

Der rote **NOT-AUS**-Knopf oben rechts ist auf jedem Bildschirm sichtbar.

| Bildschirm | Inhalt |
|---|---|
| **Übersicht** | Kalender ±15 Tage mit Länderflaggen, heutige Partien, nächster Abruf, letzter Takt, Chrome, KI-Brücke, Analysten, Login-Status, Kontostand, Limits und Datumsauswahl. |
| **Spieltag** | Ein Spiel pro Zeile: Anpfiff, Liga, Paarung, Runden-Fortschritt, Konsens 1/X/2, bester Edge mit Tipp, Ampel mit Grund, Countdown bis zum Wettfenster. Sortierbar nach Anpfiff und Edge. |
| **Tipps & Kombis** | Für jedes analysierte Spiel der Prognose-Tipp (wahrscheinlichster Ausgang) mit Stufe stark/solide/offen, Konsens, Tipico-Quote, fairer Marktwahrscheinlichkeit, Edge und doppelter Chance. „Value“ markiert Tipps, bei denen zusätzlich alle Ampel-Regeln erfüllt sind. Darüber bis zu drei Kombi-Vorschläge. „Tipp auf den Wettzettel“ legt den Prognose-Tipp mit einer Mindestquote von 2 % unter der aktuellen Tipico-Quote ab; nicht grüne Tipps werden als „Übersteuert“ geloggt. |
| **Spieldetail** | Startelfen mit Quelle und Stand, laufende Antworten, Quoten mit Uhrzeit, Zahlen von Claude und Gemini, Konsens, Edge, Streuung, Regel-Check und Chatverläufe. Hier lassen sich Quoten und Ergebnisse eintragen und Spiele auf den Wettzettel legen. |
| **Wettzettel** | Pro Auswahl: Tipp, Einsatz (höchstens MAX_EINSATZ), Mindestquote (Warnung, wenn Sie sie senken), Zeitpunkt. Darunter Gesamteinsatz und Limitprüfung in Echtzeit. |
| **Bestätigung** | Dialog mit allen Wetten, ausgeschriebenem Tipp, Einsatz, Mindestquote und möglichem Gewinn, Probelauf-Schalter und dem Haken „Ich bestätige diese Wetten“. |
| **Ausführung** | Status je Wette (wartet, läuft, platziert, nicht platziert mit Grund), Screenshots, Wett-ID, Quote und Uhrzeit sowie ein Live-Protokoll. Hier beantworten Sie auch Rückfragen und prüfen „unklare“ Wetten. |
| **Logbuch** | Jedes analysierte Spiel, auch ohne Wette: Quoten, Modelle, Konsens, Ampel, Entscheidung, Wette, Schattenwette, Schlussquote, CLV und Ergebnis. Export als CSV-Datei per Knopfdruck. |
| **Auswertung** | Durchschnittlicher CLV, Brier-Score je Modell und für den Konsens, Unentschieden-Check, Debatten-Check, Filter-Check, Übersteuert-Check sowie Gewinn und Verlust (ausdrücklich zweitrangig). |
| **Einstellungen** | Grenzwerte, Probelauf, Gewichte, lokale und optionale Adapter sowie die Seiten-Diagnose. |

**Was ist CLV?** CLV (Closing Line Value) vergleicht Ihre erhaltene Quote mit der fairen Schlussquote beim Anpfiff: `CLV = erhaltene Quote / faire Schlussquote − 1`. Ein positiver CLV heißt, dass Sie besser gewettet haben, als der Markt am Ende stand. Das ist das wichtigste Qualitätsmaß. Nach 100 Wetten mit einem CLV von null oder darunter empfiehlt die App, das System zu überarbeiten oder zu stoppen.

---

## 7. Ampel und Regeln

**Grün** bedeutet, dass für einen Ausgang alle Regeln gleichzeitig erfüllt sind. **Gelb** heißt: Die Analyse läuft noch, die Aufstellungen fehlen noch oder eine Quote wurde nicht gefunden. Intern trägt jedes andere Ergebnis den Code der ersten verletzten Regel. Angezeigt wird es abgestuft als „knapp“, „kein Value“ oder, nur bei A und L, als Rot (siehe „Ampel-Anzeige“ unten).

| Code | Regel (Standardwert) |
|---|---|
| **E** | Edge bei der aktuellen Tipico-Quote mindestens 4 % (Kaltstart: 6 %) |
| **U** | Plausibel: Edge höchstens 15 %; ein Unentschieden nur, wenn auch Statistikmodell und Elo es über der fairen Marktwahrscheinlichkeit sehen |
| **R** | Beide Modelle sehen den Ausgang über der fairen Marktwahrscheinlichkeit |
| **S** | Die Einschätzungen der beiden Modelle liegen höchstens 8 Prozentpunkte auseinander |
| **G** | Mindestens ein belegter Grund, als „nein“ oder „teilweise“ eingepreist markiert, von mindestens zwei Modellen genannt oder in Runde 2 nicht widerlegt |
| **Q** | Tipico-Quote zwischen 1,60 und 5,00 |
| **A** | Beide Modelle haben alle erforderlichen Runden mit offiziellen Aufstellungen abgeschlossen |
| **L** | Kein Limit erreicht, höchstens eine Wette pro Spiel |

Die App empfiehlt höchstens einen Ausgang pro Spiel, nämlich den mit dem größten Edge unter den grünen.

**Dämpfung beim Unentschieden und bei Außenseitern (seit 19. Dezember).** Für Edge und Mindestquote zählt beim Unentschieden und bei Tipico-Quoten ab 4,00 nur die halbe Abweichung der Analysten vom fairen Markt (`regeln.remis_daempfung`, `regeln.aussenseiter_daempfung`, `regeln.aussenseiter_ab`). Grund: An den ersten 38 abgerechneten Spielen verschlechterte jede KI-Abweichung vom Markt die Vorhersage; bei hohen Quoten wurden aus wenigen Prozentpunkten übergroße Edges (X bei Man City – Hull: 31 %), und 8 Unentschieden-Tipps trafen nur einmal. Der rohe Konsens bleibt für Brier, Prognose-Tipp und Auswertung erhalten. Regel U (`regeln.max_edge`, `regeln.remis_modell_pflicht`) verhindert Grün bei unplausiblen Edges und bei Unentschieden ohne Bestätigung.

**Prognose-Tipps und Kombis.** Die Ampel bleibt der strenge Value-Filter. Unabhängig davon bekommt jedes analysierte Spiel einen Prognose-Tipp: den Ausgang mit der höchsten Konsens-Wahrscheinlichkeit (Stufe „stark“ ab 60 %, „solide“ ab 48 %, sonst „offen“). Die Analysten dürfen dafür bis zu 15 Prozentpunkte vom fairen Markt abweichen (höchstens 6 je Grund) und sollen Statistik, Form, Aufstellung, direkte Duelle und Belastung eigenständig bewerten. Kombis: Gesamtquote = Produkt der Tipico-Quoten, Trefferchance = Produkt der Einzelwahrscheinlichkeiten (Spiele als unabhängig angenommen), Erwartungswert = Trefferchance × Gesamtquote − 1. Die App setzt Kombis **nicht** selbst, weil die Ausführung bewusst auf geprüfte Einzelwetten beschränkt ist. Bitte stellen Sie Kombis bei Tipico selbst zusammen.

**Statistikmodell, Einsatz und Verlauf.** Das Datenpaket enthält ein Dixon-Coles-Poissonmodell der App: Aus Heim- und Auswärtstabelle (und zur Hälfte xG/xGA) schätzt es die erwarteten Tore und daraus 1X2, Über/Unter 2,5, „beide treffen“ und die wahrscheinlichsten Endstände. Es kennt keine Quoten. Der Prognose-Tipp mischt den Konsens der Analysten mit dem Modell (Standard 25 %, `tipps.modell_gewicht`). Ab 20 ausgewerteten Spielen lernt die App das Gewicht selbst aus dem Brier-Score (10–50 %). Die Value-Ampel nutzt das Modell **nicht**, sie bleibt beim Konsens von Claude und Gemini.

Jede Tippkarte zeigt die Stimmen von Claude, Gemini, Modell und Markt, die drei stärksten Gründe, die gemeldeten Ausfälle und das wichtigste Gegenargument. Dazu kommen der Quotenverlauf mit Hinweis („Markt läuft zum Tipp“ heißt: eher früher setzen) und weitere Märkte laut Modell mit fairer Quote und „lohnt ab“-Quote. Bei Stufe „offen“ gibt es einen Ausweichtipp mit doppelter Chance. Der Einsatzvorschlag ist 2 € nur bei „stark“ mit positivem Edge, sonst 1 €. Alle Grenzen und Sperren gelten unverändert. Analysierte Spiele der nächsten 24 Stunden werden stündlich neu ausgelesen (`ablauf.quoten_verlauf_intervall_min`, nur lesen).

**Fünf Ligen.** Seit 14. Dezember lädt die App neben der 1. und 2. Bundesliga auch Premier League, Serie A und LaLiga (FotMob, Oddsportal, Kicker, Tipico in `config/selektoren.yaml`, Vereinsnamen in `config/teams.yaml`). Die Oberfläche zeigt Ligen als farbiges Kürzel (BL1, BL2, PL, SA, LL). Der Ligafilter nennt nur die Ligen des Tages. Im Spieltag wählt „Auswahl: alle · keine“ eine ganze Liga für die Analyse ab oder an. Mehr Spiele heißen mehr KI-Läufe: Ligen, die Sie nicht interessieren, vor dem Analysieren abwählen. Die Tipico-Adressen aller fünf Ligen hat der Tipico-Selbsttest am 15. Dezember bestätigt (Seite, Spielsuche und 3-Weg-Markt je eines anstehenden Spiels).

**Ampel-Anzeige: Rot nur bei echten Hindernissen.** Die sieben Regeln für Grün sind unverändert streng. Nur Grün ist eine Empfehlung, auch für den Autopiloten. Die Listen zeigen statt „Rot“ jetzt eine Stufe:
- **Value:** alle Regeln erfüllt.
- **knapp:** Der Edge ist positiv, aber unter dem Mindest-Edge, oder eine weiche Regel (R, S, G) fehlt.
- **kein Value:** Tipico zahlt weniger als fair. Das ist der Normalfall, weil die Buchmacher-Marge den Edge fast immer negativ macht.
- **Rot:** nur, wenn Analyse oder Limit blockieren (A, L).

Der Mauszeiger auf der Stufe zeigt den Grund. Ab welchem Edge „knapp“ gilt, steht in den Einstellungen.

**Historischer Check (Idee aus ProphitBet).** Unter „Auswertung“ lädt die App für jede Liga die letzten drei Spielzeiten von football-data.co.uk: Ergebnisse, xG, Bet365- sowie Pinnacle- bzw. Betfair-Schlussquoten. Sie spielt das Statistikmodell Spiel für Spiel nach, jeweils nur mit dem Wissen vor dem Anpfiff. Die Ansicht zeigt:
- das Ligaprofil (Heim/Remis/Auswärts, Tore, Über 2,5);
- Modell, fairen Markt und Mischung im Vergleich (Brier, RPS, Skill);
- eine Kalibrierungsgrafik;
- die Rendite auf dem Papier je Mindest-Edge und Quotenbereich.

Das Ligaprofil steht auch im Datenpaket der Analysten. Die Rangliste der Stimmen nennt zusätzlich RPS, Skill gegenüber dem Markt und MAPD. Die Liga-Kürzel tragen Länderflaggen. Flaggen und Kennzahlen stammen aus [ProphitBet](https://github.com/kochlisGit/ProphitBet-Soccer-Bets-Predictor) (MIT-Lizenz, Hinweis in `wettsyndikat/web/flaggen/LIZENZ.txt`).

**Elo, Belastung, Gewichte je Liga.** Das Statistikmodell mischt das Tormodell (Tabelle, xG) mit Elo (Standard 50 %, am Saisonanfang mehr, Einstellung `modell.elo_anteil`). Elo läuft über alle geladenen Spielzeiten von football-data.co.uk; die Spielzeiten frischt die App einmal am Tag auf. Im Historischen Check senkte Elo den Brier-Score in allen fünf Ligen (Skill gegenüber dem Markt z. B. Bundesliga −6,6 % → −4,7 %, LaLiga −6,9 % → −5,0 %). Das Datenpaket nennt zusätzlich die Belastung beider Teams (Ruhetage, Pflichtspiele der letzten 14 Tage, nächstes Spiel inklusive Europapokal und Pokal, von den FotMob-Teamseiten). Das Gewicht des Modells im Prognose-Tipp lernt die App ab 20 Spielen je Liga getrennt (`tipps.min_spiele_liga_gewicht`).

**xG-Form der letzten Ligaspiele (open-matchday).** FotMob liefert nur das xG der ganzen Saison. Zusätzlich liest die App aus [open-matchday](https://github.com/oladeeayo/open-matchday) (freie CSV-Dateien je Liga, täglich um 00:00 UTC aus FotMob, Flashscore, ESPN u. a. neu gebaut; privat und nicht kommerziell mit Quellenangabe nutzbar) die letzten fünf Ligaspiele beider Teams: Ø xG und xGA, Ø Tore in diesen Spielen, Ø Schüsse aufs Tor, Ø Großchancen, jedes Spiel mit Ergebnis und xG und eine Einordnung, ob ein Team mindestens 1,5 Tore mehr oder weniger erzielt bzw. kassiert hat, als seine Chancen hergaben („hält oft nicht an“). Der Abschnitt steht im Datenpaket der Analysten; ins Tormodell fließt er nicht ein. xG gibt es bei open-matchday nur für etwa 50–75 % der Spiele und für einige Teams gar nicht (z. B. Man Utd, Man City, Atlético) – dann nennt der Abschnitt „kein xG“ und die Schüsse aufs Tor. Alles läuft von selbst: Je Liga holt die App die Datei nur einmal pro Spieltag, drei Stunden vor dem ersten Anpfiff dieser Liga an diesem Tag (der Zeitplan erledigt das; `zusatzdaten.xg_form_vorlauf_std`). Alle Analysen des Tages nehmen diese Kopie; sie liegt in `daten/openmatchday` und übersteht einen Neustart. Das Datenpaket nennt die echte Abrufzeit. Die Saison ergibt sich aus dem Datum; fehlt die neue Saisondatei noch oder hat ein Team darin noch keine fünf Spiele, füllt die App mit der Vorsaison auf. Ist die Quelle weg, fehlt nur der Abschnitt. Standardmäßig eingeschaltet. Schalter `zusatzdaten.xg_form`, Anzahl `zusatzdaten.xg_form_spiele`, Ligen in `config/selektoren.yaml` unter `openmatchday`.

**Weitere Märkte (nur Papier).** Jede Tippkarte und jedes Spieldetail zeigen:
- **Doppelte Chance** 1X, 12, X2 als Splitwette: Der Einsatz wird so auf zwei 1X2-Tipps bei Tipico verteilt, dass beide gleich zahlen. Diese Quote ist bei Tipico wirklich erreichbar.
- **Über/Unter 2,5** und **Asiatisches Handicap** mit Marktquote aus `fixtures.csv` von football-data.co.uk (erscheint meist ein bis drei Tage vor dem Spiel) und der Modellschätzung samt Edge.
- **Beide treffen** ohne eigene Marktquote, aber aus der Torerwartung berechnet.

**Torerwartung aus Marktquoten.** Über/Unter, beide treffen, Handicap und Endstand rechnet die App aus erwarteten Toren, die zu den Marktquoten passen: Gesamttore aus Über/Unter 2,5, Verteilung auf die Teams aus der fairen 1X2-Wahrscheinlichkeit (Dixon-Coles). Das Statistikmodell zählt nur zu 10 % (`modell.tore_modell_anteil`). Im Historischen Check (drei Spielzeiten, fünf Ligen) sagte der Markt Über/Unter in jeder Liga besser voraus als das Modell; 10 % Modell waren praktisch gleich gut. Die Analysten bekommen die Torerwartung laut Markt im Datenpaket. Ohne Über/Unter-Quote bleibt es beim Modell.

Die App setzt keinen dieser Märkte. Die Auswertung rechnet sie auf dem Papier ab (Trefferquote, Brier, 1 € je Tipp mit Edge). Der Historische Check zeigt für Über/Unter in allen Ligen negativen Skill und negative Rendite – Value dort ist selten.

**Frühquoten und bester Zeitpunkt.** Einmal am Tag lädt die App den Spielplan der nächsten sieben Tage (nur laden, keine Analyse). Für noch nicht analysierte Spiele liest sie die Referenzquote alle 12 Stunden und die Tipico-Quote ab 36 Stunden vor Anpfiff alle 12 Stunden – immer nur eine Abfrage mit einer Minute Pause, nie während einer Analyse oder Wette. Die Tabs dafür öffnen im Hintergrund und kommen nicht nach vorn (`fruehquoten.hintergrund`). Bewegt sich die faire Wahrscheinlichkeit eines Ausgangs seit der ersten Quote um mindestens 4 Prozentpunkte, erscheint im Spieltag ein Pfeil (z. B. „1 ▲ 5,2“), im Spieldetail ein Hinweis und im Tagesbericht eine Warnung – meist stecken Ausfälle oder Rotation dahinter. Die Auswertung „Bester Zeitpunkt“ zeigt je Zeitfenster vor Anpfiff (über 72 h bis unter 1 h), welchen CLV die damalige Quote gegen die faire Schlussquote gehabt hätte. Im Datenpaket steht der Quotenverlauf seit der ersten Quote (fair je Ausgang, Tipico erste und letzte Quote) mit dem Hinweis, Bewegungen über 2 Prozentpunkte zu erklären. Die Tippkarte nennt einen Rat: „jetzt setzen“ (Markt läuft zum Tipp), „warten, Nachrichten prüfen“ (gegen den Tipp) oder „kein Zeitdruck“. Frühquoten fließen nie als aktuelle Quote in eine Analyse ein: Gelingt dort das Lesen nicht, gilt nur eine manuell eingetragene oder höchstens drei Stunden alte Quote. Einstellungen → Frühquoten.

**Probelauf-Tipps und Ampel-Prüfung.** Karte 15 wertet jeden Probelauf-Tipp mit der gelesenen Tipico-Quote – auch die, die nie auf den Wettschein kamen (z. B. weil Tipico abgemeldet war). Getrennt nach Tipp, Ampel beim Tipp, Wettschein und Liga, je 1 €, ohne Wirkung auf die Limits. Karte 16 prüft die Bremsen: Je Spiel der beste Tipp zur Tipico-Quote, getrennt nach Ampel, nach der Regel, die Rot auslöste, und nach dem Veto eines Analysten. Gute Bremsen heißt: Rot schneidet schlechter ab als Grün.

**Nachbetrachtung.** Nach dem Abpfiff zeigt das Spieldetail ohne KI-Aufruf: Tipp der App und Prognose richtig oder falsch, wer näher am Ergebnis lag als der Markt (Brier), welche Begründungen aufgingen und welche nicht. Vor der nächsten Analyse eines dieser Teams stehen die letzten beiden Nachbetrachtungen je Team als Rückblick im Datenpaket – als Hinweis, nicht als Regel.

**CLV je Stimme.** Die Auswertung prüft für Claude, Gemini, Statistikmodell, Konsens und Prognose-Tipp, ob ihre Wette die faire Schlussquote geschlagen hätte, und ob sich der Markt bis zum Anpfiff in ihre Richtung bewegte. Das ist der früheste ehrliche Hinweis auf echtes Können.

**Papier-Kombis und Systemwetten.** Ab drei Spielen rechnet jede Kombi auch „n − 1 aus n“ vor: Auszahlung je Trefferzahl, Gewinnchance und Erwartungswert. Die App schreibt jeden Kombi-Vorschlag ohne Geld mit und friert ihn beim ersten Anpfiff ein. Liegen alle Endstände vor, wird je 1 € als Kombi und als System abgerechnet. Die Auswertung zeigt dazu die Trefferquote je Stufe („stark“ sollte etwa 60 % treffen), eine Rangliste aller Stimmen nach Brier-Score und die Bilanz der Papier-Kombis.

**Formeln** (alle im Code, nachprüfbar):
- Faire Wahrscheinlichkeit = (1 / Quote) / Summe aller (1 / Quote). Beispiel: 2,10 / 3,40 / 3,60 ergeben fair 45,4 % / 28,1 % / 26,5 %.
- Konsens = gewichtetes Mittel beider Modelle. Das Anfangsgewicht beträgt je 50 %.
- Edge = Konsens × Tipico-Quote − 1. Beispiel: 49 % × 2,15 − 1 = 5,4 %.
- Mindestquote = (1 + MIN_EDGE) / Konsens, immer aufgerundet. Beispiel: 1,04 / 0,49 = 2,13.

Spiele mit nicht grüner Ampel können Sie nur nach der Warnung „Gegen die Empfehlung“ auf den Wettzettel legen. Sie werden im Logbuch als **„Übersteuert“** markiert.

---

## 8. NOT-AUS

Der rote Knopf stoppt **sofort**:
- jede laufende Analyse,
- jede Browser-Aktion (alle Tabs, die die App geöffnet hat, werden geschlossen),
- alle Zeitpläne (Aufstellungs-Prüfung, Wettfenster),
- alle bestätigten, aber noch nicht ausgeführten Wetten (sie werden auf „nicht platziert“ gesetzt).

Danach **schließt der NOT-AUS alles**:
- Der **Autopilot** wird ausgeschaltet, damit nach einem Neustart nichts von selbst weitersetzt.
- Die **KI-Brücke** wird zusammen mit ihren laufenden Claude- und Antigravity-Aufträgen beendet.
- Das **Wettsyndikat-Chrome** wird geschlossen. Ihr normales Chrome bleibt offen.
- Die **App beendet sich**. Neu starten: `chrome_starten.bat` und `start.bat`.

Wer stattdessen nur anhalten und mit **„Freigeben“** weitermachen möchte, stellt in `config/einstellungen.yaml` `notaus.alles_schliessen: false` ein (bzw. `notaus.chrome_schliessen: false`, um nur das Chrome offen zu lassen). Abgebrochene Analysen und Wetten starten nie von selbst neu.

Bevor die App auf „Wette abgeben“ klickt, speichert sie den Übermittlungsversuch dauerhaft. Wird danach der NOT-AUS gedrückt (oder bricht die Verbindung ab, stürzt die App ab), setzt sie die Wette auf **„unklar“**. Schaltet jemand den Probelauf ein, während eine Wette wartet oder ausgefüllt wird, stoppt die App vor dem Klick, auch vor der Annahme einer geänderten Quote. Sie prüfen dann in „Meine Wetten“, ob sie angenommen wurde. Die App setzt nie blind erneut.

---

## 9. Probelauf ausschalten und erste echte Wette

Gehen Sie in dieser Reihenfolge vor:

1. **Probelauf an einem echten Spieltag:** Analysieren Sie einen Spieltag vollständig und bestätigen Sie mindestens eine Wette mit eingeschaltetem Probelauf. Unter **Ausführung** muss „Probelauf ok“ stehen. Prüfen Sie den Screenshot „Wettschein vor dem Klick“: richtiges Spiel, richtiger Tipp, richtiger Einsatz?
2. **Probelauf ausschalten:** Einstellungen → Haken bei „Probelauf an“ entfernen → „Einstellungen speichern“. Die App fragt zusätzlich nach, weil das eine Lockerung ist.
3. **Erste echte Wette:** Setzen Sie eine einzige Wette mit 1 €. Schauen Sie dabei im Chrome-Fenster zu und prüfen Sie danach unter „Ausführung“ die Bestätigung, die Wett-ID und den Screenshot sowie in Tipico unter „Meine Wetten“.

---

### Autopilot: alles selbstständig

Mit dem Autopilot arbeitet die App ohne Klick, auch wenn Sie nicht am PC sitzen:

1. **Spieltag laden:** einmal am Tag automatisch (bei Fehlern erneut nach 15 Minuten).
2. **Analyse.** Der Standardstart liegt 150 Minuten vor Anpfiff: Runden 1 bis 3 laufen in Ruhe, ab 75 Minuten vor Anpfiff prüft die App die offiziellen Startelfen und startet dann Runde 4 (normaler Ablauf, kein Kaltstart mit 6 % Mindest-Edge).
3. **Setzen:** direkt nach der Analyse **1 €** bei Tipico.
   - Modus „Jedes analysierte Spiel“: auf den Tipp mit dem größten Edge (bei Grün die Empfehlung). Ist die Ampel nicht grün, wird die Wette als „Übersteuert“ geloggt.
   - Modus „Nur grüne Spiele“: nur bei grüner Ampel.
   - Mindestquote ist standardmäßig die Tipico-Quote nach der Analyse minus 2 %. Im Modus „Nur grüne Spiele“ gilt mindestens die aus der Ampel errechnete Mindestquote.

**Grenzen.** Es gelten die Einsatz- und Verlustgrenzen, höchstens eine echte Wette pro Spiel und die harte Vorfrist von mehr als 2 Minuten bis Anpfiff. Die geplante Option „im Wettfenster“ endet 5 Minuten vorher. Der Autopilot braucht einen vollständigen Konsens und die Tipico-Quote. Im Probelauf endet der Auftrag vor der Übermittlung.

**Einschalten:** Einstellungen → Autopilot → Haken „Autopilot an“ → Speichern. Die App fragt zusätzlich nach. Für echtes Geld muss außerdem der Probelauf aus sein.

**Damit es ohne Sie läuft:**
- `autostart_einrichten.bat` einmal ausführen. Nach jeder Windows-Anmeldung starten dann der Wettsyndikat-Chrome und die App unsichtbar. Entfernen: `autostart_entfernen.bat`.
- Die angemeldete Windows-Sitzung, das eigene Chrome-Profil und die Internetverbindung laufen weiter. Der laufende Dienst fordert den Schutz vor automatischem Standby an.
- Im Wettsyndikat-Chrome bei tipico.de mit **„Angemeldet bleiben“** einloggen. Tipico meldet Sitzungen nach einiger Zeit ab, und die App gibt nie selbst ein Passwort ein. Je Anstoßzeit prüft die App die Anmeldung 10 Minuten bevor sie frühestens setzt (`tipico_login`). Ist die Sitzung abgelaufen, klickt sie im eigenen Tab auf „Anmelden“; kommt Tipico mit der gespeicherten Sitzung zurück, geht es weiter. Verlangt Tipico ein Passwort, warnen Übersicht, Tagesbericht und Ausführung („Bitte bei tipico.de neu einloggen“) – anmelden müssen Sie sich selbst. Direkt vor jeder Wette versucht die App dieselbe Wiederaufnahme noch einmal.
- Tipicos Hinweis „Deine 30-Tage Übersicht“ (Einsätze und Gewinn/Verlust, Spielerschutz) bestätigt die App mit seinem einzigen Knopf „Bestätigen“ und protokolliert das. Jedes andere unbekannte Fenster führt weiter zum Abbruch (`tipico.hinweis_dialoge`).
- Die lokalen Logins von Claude und Gemini müssen gültig sein (Start → „KI-Status prüfen“).

Was der Autopilot getan hat, steht unter **Ausführung** (Kennzeichen „Autopilot“) und im **Logbuch**. Der **NOT-AUS** stoppt auch den Autopilot.

---

## 10. Einstellungen und Konfigurationsdateien

Grenzwerte ändern Sie unter **Einstellungen**. Das Lockern von Sperren, das Ausschalten des Probelaufs und das Aktivieren des Autopiloten erfordern eine zusätzliche Bestätigung.

| Einstellung | Startwert | Bedeutung |
|---|---|---|
| Standardeinsatz | 1,00 € | Vorbelegung im Wettzettel |
| Max. Einsatz | 2,00 € | höchster Einsatz pro Wette |
| Max. Tageseinsatz | 8,00 € | Summe aller Einsätze pro Tag |
| Tagesverlustlimit | 6 € | danach keine Wette mehr an diesem Tag |
| Wochenverlustlimit | 15 € | danach Pause bis zum nächsten Montag |
| Mindest-Edge | 4 % (Kaltstart 6 %) | Mindestvorsprung bei der Tipico-Quote |
| Max. Streuung | 8 Prozentpunkte | größte erlaubte Uneinigkeit der Modelle |
| Quotenbereich | 1,60 bis 5,00 | nur Quoten in diesem Bereich |
| Höchster plausibler Edge | 15 % | Regel U: darüber gilt der Edge als Fehleinschätzung |
| Dämpfung Unentschieden / Außenseiter | 50 % / 50 % ab Quote 4,00 | so viel der KI-Abweichung vom Markt zählt für Edge und Mindestquote |
| Analyse im Autopilot | 150 Minuten vor Anpfiff | Runden 1–3, danach Runde 4 mit den Startelfen |
| Startelfen prüfen ab | 75 Minuten vor Anpfiff | danach Runde 4 und im Autopilot die Wette |
| Tipico-Anmeldung prüfen | 10 Minuten vor dem frühesten Setzen | je Anstoßzeit einmal, Sitzung ggf. wiederaufnehmen |
| Torerwartung: Anteil Statistikmodell | 10 % | Rest aus den Marktquoten |
| Wettfenster | 60 bis 5 Minuten vor Anpfiff | Zeitraum für „im Wettfenster“ |
| Harte Vorfrist | mehr als 2 Minuten vor Anpfiff | späteste Analyse- und Wettannahmegrenze im Betrieb |
| Probelauf | an | beim ersten Start an |
| Gewichte | je 50 % | Ab 50 abgeschlossenen Auswertungen der aktuellen Modelle sind frühestens alle 30 Tage neue Vorschläge möglich. |
| Autopilot | an · alle Spiele · 1 € · 45 Min. vor Anpfiff | läuft ohne Klick (siehe Abschnitt 9) |
| Adapter | Lokaler Login | pro Modell lokaler Login (KI-Brücke), Browser oder offizielle API |

Alle Texte und Werte liegen im Ordner **`config`** und lassen sich mit einem Texteditor (zum Beispiel Notepad++) ändern. Danach die App neu starten.

| Datei | Inhalt |
|---|---|
| `einstellungen.yaml` | Grenzwerte, Formel-Parameter, Zeiten (z. B. 6 Minuten pro Runde, 10 Sekunden „Antwort fertig“) |
| `prompts.yaml` | Der System-Prompt der Analysten, die Prompts für Runde 1 bis 4, den Advocatus Diaboli, den Kaltstart, das Datenblock-Format und die Nachfrage |
| `selektoren.yaml` | Quellen, freigegebene FotMob-Aufstellungstypen, Kicker-Spiel- und Aufstellungsselektoren sowie die Web-Erkennung für Tipico, Oddsportal und die optionalen Browser-Adapter |
| `teams.yaml` | Schreibweisen der Vereine für den Abgleich über die Quellseiten hinweg |

---

## 11. Wenn sich eine Webseite ändert

Webseiten ändern sich ohne Vorwarnung. Die App findet Elemente bevorzugt über **Rolle und sichtbaren Text** und bricht im Zweifel ab, statt etwas Falsches zu tun.

1. **Einstellungen → Seiten-Diagnose → „Selektoren testen“**: Die App öffnet jede Seite kurz und zeigt, was sie findet. Dabei wird nichts gesendet und nichts gesetzt.
2. Was rot ist, passen Sie in `config/selektoren.yaml` an. Jede Angabe ist eine Liste von Möglichkeiten, die der Reihe nach probiert werden:
   ```yaml
   senden:
     - rolle: button
       name: "re:^(send message|nachricht senden)$"   # re: = regulärer Ausdruck
     - testid: "send-button"
     - css: "button[aria-label*='Send' i]"           # nur als Rückfallebene
   ```
3. App neu starten und die Diagnose wiederholen.

**Stand der Prüfung (06.12.2026):** Tipico wurde live geprüft, ohne und mit Login. Spielsuche, Markt „Tipp“, Wettschein, Einsatzfeld (Tipico belegt es mit 5 € vor, die App überschreibt und prüft den Wert), Gebühr (derzeit 0,00 €), möglicher Gewinn und Leeren funktionieren; der eingeloggte Probelauf lief erfolgreich. Den Knopf zum Platzieren nennt Tipico „1,00 € Wette abgeben“ (mit Betrag davor). Er ist in `selektoren.yaml` hinterlegt, wurde aber noch nicht geklickt. Das passiert erst bei der ersten echten Wette. Tipico meldet Sitzungen nach einiger Zeit ab; dann bricht die App mit „Bitte bei tipico.de neu einloggen“ ab.

---

## 12. Offizielle API statt Browser

Der Standard ist der **lokale Login** über die KI-Brücke. Browser und API sind manuell wählbare Adapter mit eigenen Modelleinstellungen. [Lokale Logins](#3a-die-ki-analysten-und-ihre-lokalen-logins)

1. Zusatzpakete installieren: `.venv\Scripts\python -m pip install -r requirements-api.txt`
2. Den API-Schlüssel des jeweiligen Anbieters in `ANTHROPIC_API_KEY` oder `GEMINI_API_KEY` setzen und die App neu starten.
3. Einstellungen → Adapter je Modell → „Offizielle API (Schlüssel)“.

---

## 13. Probleme und Lösungen

| Problem | Lösung |
|---|---|
| Datenbank beschädigt oder versehentlich verändert | Einstellungen → Datenbank-Sicherung → „Zurückspielen“. Die App sichert täglich nach `daten\sicherungen` (14 Tage) und legt vor jeder Wiederherstellung eine weitere Sicherung an. |
| Tipico-Adresse einer Liga stimmt nicht | Einstellungen → Tipico-Selbsttest. Er zeigt je Liga, ob die Seite, die Spielsuche und der 3-Weg-Markt funktionieren; die Adressen stehen in `config\selektoren.yaml` unter `tipico.liga_urls`. |
| Server nicht erreichbar | Eine offene Seite sperrt die Bedienung und prüft die Verbindung alle drei Sekunden. Bleibt der Hinweis stehen, `start.bat` aufrufen und `daten\betrieb.log` prüfen. |
| „Chrome nicht verbunden“ | Die automatische Vorbereitung versucht, das vorhandene App-Profil am Standardport 9222 zu öffnen. Falls nötig `chrome_starten.bat` starten und in der Übersicht auf „Chrome verbinden“ klicken. |
| „Bitte bei [Seite] neu einloggen“ | Im App-Chrome-Fenster auf der Seite selbst einloggen. Die App wartet bis zu 15 Minuten und macht dann weiter. |
| Ampel Rot „Modell fehlt“ | Ein Modell hat nicht rechtzeitig (6 Minuten) oder ohne gültigen Datenblock geantwortet. Im Spieldetail stehen der Chat und der Fehler. „Analyse fortsetzen“ wiederholt nur die fehlgeschlagenen Runden. |
| „Nutzungslimit gemeldet“ | Das Modell hat sein Kontingent erreicht. Später unter Start oder Einstellungen „zurücksetzen“. |
| KI-Brücke läuft nicht / Analyst rot | Node.js installiert? `installieren.bat` erneut ausführen. Login fehlt? Abschnitt 3a. Details: `daten\bruecke.log`. |
| „Referenzquote nicht gefunden“ | Der Autopilot versucht es alle 15 Minuten von selbst erneut (jeder Versuch öffnet Tipico). Sofort geht es, wenn Sie im Spieldetail unter „Quote manuell eintragen“ die Quote eintragen und die Analyse erneut starten. Liegt es an einer unbekannten Schreibweise auf Oddsportal, gehört der Name in `config/teams.yaml`. |
| „Wartet auf offizielle Aufstellungen“ | Der Zeitplan prüft ab 75 Minuten vor Anpfiff FotMob und bei Bedarf Kicker. Zwei bestätigte Startelfen sind für Runde 4 erforderlich. Bei Abruffehlern stehen die Quellen im Spieldetail und im Protokoll. |
| „Spiel bei Tipico nicht gefunden“ | Die App sucht in vier Stufen: Ligaseite, Ligaseite mit unscharfen Namen und Anstoßzeit (Sunderland AFC, Brighton & Hove), Teamseite, Tipico-Suche. Tipico-Schreibweisen, die so gefunden und geprüft wurden, merkt sie sich. Fehlt ein Spiel trotzdem, den Namen in `config/teams.yaml` ergänzen. |
| „Unbekannter Dialog“ bei Tipico | Bekannte Hinweis-Fenster bestätigt die App selbst (`tipico.hinweis_dialoge`). Jedes andere Fenster stoppt sie – bitte selbst ansehen; ist es ein harmloser Hinweis, kann er dort mit Mustern und Knopf ergänzt werden. |
| Wette „nicht platziert“ | Der Grund steht dabei, zum Beispiel „Quote gefallen“, „Spiel nicht eindeutig“ oder „Captcha erkannt“. Das ist so gewollt: Im Zweifel setzt die App nicht. |
| Wette „unklar“ | Der Platzierungsklick hatte begonnen, aber der Ausgang ist offen (NOT-AUS, Timeout, Verbindungsabbruch, technische Meldung wie „Netzwerkfehler“, App-Neustart oder Bestätigung ohne Wett-ID; nur eine eindeutige Ablehnung durch Tipico gibt das Spiel wieder frei). Das Spiel bleibt gesperrt. Unter Ausführung auf „In ‚Meine Wetten‘ prüfen“ klicken: Automatisch geklärt wird **nur über die Tipico-Wett-ID**; dass beide Teamnamen dort stehen, reicht nicht. Sonst selbst nachsehen und das Ergebnis eintragen. **Nie blind erneut setzen.** |
| „Schalter ‚Alle Quotenänderungen akzeptieren‘ nicht eindeutig erkennbar“ | Vor jedem echten Klick muss die App diesen Schalter finden und eindeutig als **aus** erkennen; sonst setzt sie nicht. Erscheint die Meldung, obwohl der Schalter in Tipico aus ist, hat Tipico die Seite geändert: Selektor `alle_quotenaenderungen` (bzw. `wettschein_einstellungen`) in `config/selektoren.yaml` anpassen (Abschnitt 11). |
| „Falscher Tipp in der Wettzeile“ / „Markt/Tipp nicht lesbar“ | Spiel, Markt, Tipp, Quote und Einsatz werden aus derselben Wettzeile gelesen, einmal bei der Kontrolle und noch einmal direkt vor dem Klick. Passt etwas nicht, wird nicht gesetzt. Bei geänderter Tipico-Seite: `auswahl_eintrag` bzw. `auswahl_tipp_regex` in `config/selektoren.yaml` prüfen. |
| Captcha oder Sicherheitsabfrage | Die App bricht sofort ab und umgeht nichts. Lösen Sie es im Chrome-Fenster selbst und starten Sie die Wette danach neu. |
| Ergebnis fehlt im Logbuch | Im Spieldetail unter „Ergebnis manuell eintragen“ nachtragen. |
| Technisches Protokoll | `daten\wettsyndikat.log` und Screenshots unter `daten\screenshots\` |

---

## 14. Sicherheit und Datenschutz

- Die Datenbank, die Screenshots und die Weboberfläche bleiben lokal. Die Analyseaufträge mit Fußball- und Quotendaten gehen über die jeweiligen lokalen Clients an Claude und Gemini. Die App-Oberfläche ist nur unter 127.0.0.1 erreichbar.
- Die App speichert oder tippt **niemals** Passwörter, Cookies, Zugangsdaten oder Zahlungsdaten. Sie nutzt nur Ihre bestehende Chrome-Sitzung.
- **Harte Sperren im Code.** Die App prüft Einsatz, Tages- und Wochenlimits, Spiel, 1X2-Markt, Mindestquote und die konfigurierte Vorfrist beim Bestätigen und unmittelbar vor der Übermittlung. Bei einem geplanten Wettauftrag gilt zusätzlich das gewählte Wettfenster.
- Auf tipico.de berührt die App nur Spielsuche, Wettmarkt, Wettschein, „Meine Wetten“ und Kontostand. Adressen mit Einzahlung, Auszahlung, Bonus, Limits, Einstellungen, Casino oder Live führen zum Abbruch. „Alle Quotenänderungen akzeptieren“ schaltet sie nie ein; ist es eingeschaltet, fehlt der Schalter oder ist sein Zustand unklar, bricht sie ab. Die Web-Oberfläche nimmt nur Anfragen mit Host 127.0.0.1/localhost und ohne fremde Herkunft (Origin) an; die KI-Brücke lehnt Verbindungen aus dem Browser ab.
- **Sofortiger Abbruch** bei Login-Seite, Captcha, Verifizierung, Sicherheitsabfrage, unbekanntem Dialog, Fehlermeldung oder Text, der der Automatisierung Anweisungen gibt. Die App macht einen Screenshot und wartet auf Sie.
- Inhalte von Webseiten und KI-Antworten werden **nie als Befehl ausgeführt**. Aus KI-Antworten liest die App nur die Zahlen des Datenblocks. Fordert ein Text zu einer Aktion auf, wird das protokolliert und angezeigt.
- Jede Aktion auf tipico.de wird mit Uhrzeit protokolliert (Ausführung → Live-Protokoll, Spieldetail → Protokoll).

---

## 15. Technische Hinweise

Die App verwendet Python, FastAPI, SQLite, Playwright über die lokale Chrome-Remote-Debugging-Schnittstelle und eine **Node.js-Brücke** für die lokalen Modellverbindungen.

```
Python (wettsyndikat/ki.py) ── WebSocket, nur 127.0.0.1:8767, JSON + Live-Denkstrom ──▶ Node-Brücke (bridge/server.mjs, ws + zod)
   ├── Claude  → @anthropic-ai/claude-agent-sdk  (Claude-Code-Login)
   └── Gemini  → Antigravity-CLI `agy`           (Google-Login)
```

Jede Aufgabe (`analyse`, `kritik`) hat ein Zod-Schema in `bridge/schemas.mjs`. Die Brücke sendet es als JSON-Schema und prüft die Antwort. Python prüft danach die fachlichen Grenzen. Die lokale Brücke entfernt API-Schlüssel aus der Prozessumgebung. Das Claude Agent SDK läuft mit deaktivierten Werkzeugen und ohne MCP, die Antigravity-CLI mit Sandbox und deaktivierten Werkzeugrechten im temporären Arbeitsordner. Die Brücke beendet laufende Aufträge, wenn Python die Verbindung trennt. Der Adapter ergänzt bei jedem sitzungslosen Auftrag den gespeicherten Verlauf der eigenen aktiven Runden.

```
tipico\
├─ start.bat · installieren.bat · chrome_starten.bat · tests_starten.bat
├─ autostart_einrichten.bat · autostart_entfernen.bat · autostart.vbs
├─ bridge\           KI-Brücke (server.mjs, gemini.mjs, schemas.mjs)
├─ config\           einstellungen.yaml · prompts.yaml · selektoren.yaml · teams.yaml
├─ wettsyndikat\     Programmcode
│  ├─ rechnung.py    Formeln (fair, Konsens, Edge, Mindestquote, Brier, CLV)
│  ├─ datenblock.py  Datenblock lesen und prüfen
│  ├─ ampel.py       Regeln E U R S G Q A L, Dämpfung bei X und Außenseitern, Anzeige-Stufen
│  ├─ modell.py      Statistikmodell (Dixon-Coles-Poisson), Torerwartung aus Marktquoten
│  ├─ tipps.py       Prognose-Tipps und Kombi-Vorschläge
│  ├─ kombibuch.py   Papier-Kombis mitschreiben und abrechnen
│  ├─ auswertung.py  Brier, RPS, Skill, MAPD, Rangliste, Gewichte, Probelauf-Wertung, Ampel-Prüfung
│  ├─ nachbetrachtung.py  Nachbetrachtung je Spiel und Rückblick fürs Datenpaket
│  ├─ historie.py    Historischer Check (football-data.co.uk), Über/Unter-Rückblick
│  ├─ elo.py         Elo über mehrere Spielzeiten, geordnetes Logit für 1X2
│  ├─ sicherung.py   tägliche Datenbank-Sicherung und Wiederherstellung
│  ├─ teams.py       Vereinsnamen aller fünf Ligen zuordnen
│  ├─ sperren.py     harte Sperren
│  ├─ analyse.py     Runden 1–4, Kaltstart, Advocatus Diaboli
│  ├─ zeitplan.py    Aufstellungen, Tipico-Anmeldung, Wettfenster, Schlussquote, Ergebnis
│  ├─ vorbereitung.py  Tagesplan, Verbindungen und lokale Entwürfe
│  ├─ betrieb.py     Überwachung des lokalen Servers
│  ├─ autopilot.py   Spieltag laden, Analyse 150 Min. vor Anpfiff, automatisch setzen
│  ├─ ki.py          Client der KI-Brücke (Start, Status, Aufträge)
│  ├─ adapter\       Claude und Gemini: lokal (Brücke), Browser oder API
│  ├─ daten\         FotMob (Spielplan, Kalender, Belastung), Kicker, Oddsportal, weitere Märkte, xG-Form (open-matchday), Datenpaket
│  ├─ tipico\        Ausführung nach Abschnitt 7.2
│  └─ web\           Oberfläche (mit Länderflaggen aus ProphitBet, MIT-Lizenz)
├─ tests\            Abnahmetests (siehe TESTBERICHT.md)
└─ daten\            Datenbank, Screenshots, Protokoll (wird angelegt)
```

**Bewusste Entscheidungen und Abweichungen vom Bauauftrag:**

- **Kein KI-Agent bei Tipico.** Der Bauauftrag nennt Browser-Use als Steuerung. Die App steuert Chrome mit Playwright über dieselbe CDP-Schnittstelle, auf der auch Browser-Use aufbaut, aber **deterministisch per Code**. Nur so lassen sich die harten Sperren (Abschnitt 7.1) und die Kontrolle des Wettscheins (7.2, Schritt 7) wirklich im Code durchsetzen: Ein Sprachmodell-Agent könnte sich vertippen oder sich von Webseitentext beeinflussen lassen. Der Auftragstext für einen Browser-Agenten (7.4) liegt trotzdem in `prompts.yaml` für einen späteren Agenten-Modus bereit.
- **Referenzquote:** Oddsportal zeigt in der deutschen Ansicht Pinnacle oft nicht an. Die App nimmt dann den nächsten Anbieter aus `selektoren.yaml → oddsportal.buchmacher` (Standard: Pinnacle, Betfair Exchange, Betfair, bet365) und schreibt im Datenpaket dazu, welcher es war. Die Liste können Sie anpassen.
- **Regel G im Code:** Ein Grund zählt, wenn er im Datenblock der letzten Runde steht (für den Ausgang, mit positiven Prozentpunkten, mit Quelle, eingepreist „nein“ oder „teilweise“) **und** entweder ein zweites Modell einen ähnlichen Grund nennt **oder** derselbe Grund schon in Runde 1 stand und die Kritikrunde überstanden hat. Nach den Regeln von Runde 3 fliegen widerlegte Fakten samt Anpassung raus. Die Ähnlichkeitsschwelle steht in `einstellungen.yaml`.
- **Advocatus Diaboli.** Claude und Gemini wechseln sich pro Spiel ab. Beim Kaltstart sind Kritik und Revision zusammengelegt, die zusätzliche Rolle entfällt dort.
- **Modellwechsel aus älteren Spieltagen.** Beim Start archiviert die App die alte Debatte anstehender Spiele. Die unabhängigen Erstantworten von Claude und Gemini können weiterverwendet werden. Ausgewählte laufende Analysen setzen mit der neuen Debatte fort. Abgeschlossene Analysen vergangener Spiele bleiben mit ihrer ursprünglichen Bewertung sichtbar. Die CSV-Spalten früherer Modelle bleiben für vorhandene Auswertungen verfügbar.
- **Verlustlimits** zählen abgerechnete Wetten (Ergebnis bekannt). Offene Wetten zählen zum Tageseinsatz.
- **Wettsteuer:** Laut Vergleichsseiten trägt Tipico sie derzeit selbst (Einstellung `wettsteuer: 0`). Erkennt die App am Wettschein trotzdem einen Abzug, bricht sie ab. Mit einem eingetragenen Wert rechnet sie die Steuer aus dem Edge und der Mindestquote heraus.
- **Analysegrundlage.** Die lokale Brücke übergibt das Datenpaket mit Angaben aus FotMob, Kicker, Oddsportal und Tipico. Fehlende Angaben stehen als „nicht gefunden“ im Paket. Eigene Websuche ist eine Option des ausdrücklich gewählten API-Adapters.

Die Tests starten über `tests_starten.bat` oder `.venv\Scripts\python -m pytest`. [Testbericht](TESTBERICHT.md)
