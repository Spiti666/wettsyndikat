# Wettsyndikat

**Lokale App, in der drei KI-Analysten (Claude, ChatGPT, Gemini) jedes 1X2-Spiel der 1. und 2. Bundesliga analysieren und debattieren. Die App rechnet Konsens, Edge und Ampel, Sie entscheiden in der Weboberfläche, und erst nach Ihrer Bestätigung setzt die App genau diese Wetten bei Tipico.**

> **Grundprinzip:** Die KIs rechnen und empfehlen, der Mensch entscheidet. Die App setzt nur, was Sie ausdrücklich ausgewählt und bestätigt haben: nie mehr, nie etwas anderes, nie unter der vereinbarten Mindestquote.

Umgesetzt nach dem Bauauftrag „Wettsyndikat – Master-Prompt v1.0“. Den Stand der Abnahmetests zeigt [`TESTBERICHT.md`](TESTBERICHT.md).

### Funktionen auf einen Blick

- **Drei Analysten über lokale Logins:** Claude (Claude Agent SDK), ChatGPT (Codex) und Gemini (Antigravity-CLI), ohne API-Schlüssel und ohne Browser-Chats. Es sind reine Analysten ohne Werkzeuge, ihre Antworten sind schema-geprüftes JSON.
- **Vier Runden je Spiel:** Analyse, Kritik (mit Advocatus Diaboli), Revision und ein Update nach den offiziellen Aufstellungen. Bei weniger als 90 Minuten bis Anpfiff greift der Kaltstart.
- **Daten mit Quelle und Uhrzeit:** FotMob (Tabelle, Form, xG, Verletzte, Aufstellungen), Oddsportal (Referenzquote) und Tipico (Wettquote).
- **Konsens, Edge, Mindestquote und Ampel** mit den Regeln E/R/S/G/Q/A/L, vollständig im Code berechnet.
- **Tipico-Ausführung in 10 Schritten** mit harten Sperren im Code: Limits, eine Wette pro Spiel, Mindestquote, Abbruch bei Captcha, Login oder unbekanntem Dialog. **Probelauf** beim ersten Start an.
- **Autopilot (optional):** läuft ohne Klick, auch wenn niemand am PC sitzt. Er lädt den Spieltag selbst, analysiert 45 Minuten vor Anpfiff (dann sind die Aufstellungen da) und setzt danach 1 € bei Tipico, mit allen harten Sperren.
- **Weboberfläche** mit sieben Bildschirmen, Live-Denken der Analysten und einem **NOT-AUS** auf jedem Bildschirm.
- **Logbuch** mit Schattenwetten, Schlussquote und CLV, CSV-Export und Auswertung (Brier-Score, Debatten-, Filter- und Übersteuert-Check).

### Schnellstart

```bat
:: einmalig
installieren.bat          :: Python-Umgebung + KI-Brücke (Node.js nötig)
:: einmalig: Claude Code, ChatGPT (codex login) und Antigravity anmelden – siehe Abschnitt 3a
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
| `bridge/` | KI-Brücke (Node.js): `server.mjs`, `chatgpt.mjs`, `gemini.mjs`, `schemas.mjs` |
| `config/` | Einstellungen, Prompts, Selektoren, Teamnamen (YAML, vom Nutzer änderbar) |
| `tests/` | Abnahmetests (pytest, teils mit nachgebauten Seiten im echten Chrome) |
| `*.bat` | Installation, Start, Chrome-Start, Tests |
| `TESTBERICHT.md` | Testbericht zu allen Abnahmetests |

Nicht im Repository (bleibt lokal): `daten/` mit Datenbank, Screenshots und Protokollen, `.venv/` und `bridge/node_modules/`.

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

- **AGB prüfen.** Viele Buchmacher verbieten automatisierte Software in ihren AGB. Bitte prüfen Sie die AGB von Tipico und die Nutzungsbedingungen Ihrer KI-Abos (Claude, ChatGPT, Gemini), über deren lokale Logins die Analysten laufen.
- **Nur Spielgeld.** Laden Sie nur so viel Guthaben auf Ihr Tipico-Konto, wie das System verlieren darf, und setzen Sie **in Tipico selbst** ein niedriges Einzahlungslimit.
- **„Keine Wette“ ist das normale Ergebnis.** Die meisten Spiele bekommen eine gelbe oder rote Ampel. Das ist gewollt.
- **Der Probelauf ist am Anfang eingeschaltet.** Die App füllt den Wettschein aus, klickt aber nicht auf „Wette platzieren“, bis Sie den Probelauf bewusst ausschalten.
- Glücksspiel kann süchtig machen. Hilfe bekommen Sie anonym und kostenlos bei der BZgA: **0800 1 37 27 00** oder auf www.check-dein-spiel.de.

Beim ersten Start zeigt die App diese Hinweise noch einmal an.

---

## 2. Installation (einmalig)

**Sie brauchen:** Windows 10 oder 11, Google Chrome, **Node.js (LTS)** von https://nodejs.org und eine Internetverbindung, außerdem die Abos bzw. Konten für Claude, ChatGPT und Gemini (Google).

### Schritt 1: Python installieren

1. Öffnen Sie https://www.python.org/downloads/ und laden Sie **Python 3.12** herunter.
2. Starten Sie den Installer. **Ganz wichtig:** Setzen Sie unten den Haken **„Add python.exe to PATH“**.
3. Klicken Sie auf „Install Now“ und warten Sie, bis die Installation fertig ist.

### Schritt 2: App installieren

1. Öffnen Sie den Ordner der App (zum Beispiel `D:\Python\tipico`).
2. Doppelklicken Sie auf **`installieren.bat`**.
3. Ein schwarzes Fenster öffnet sich und installiert alles Nötige – die Python-Pakete und die **KI-Brücke** im Ordner `bridge` (Claude Agent SDK, Codex für ChatGPT). Das dauert ein bis drei Minuten.
4. Wenn „Fertig!“ erscheint, drücken Sie eine Taste.

Einen zusätzlichen Browser muss die App nicht herunterladen. Sie benutzt Ihr installiertes Google Chrome.

---

## 3. KI-Logins und Chrome einrichten (einmalig)

### 3a. Die drei KI-Analysten (lokale Logins, kein API-Schlüssel)

Die Analysten laufen über eine kleine lokale „KI-Brücke“ (Ordner `bridge`). Sie benutzt **Ihre eigenen Logins** – wie die Programme Claude Code, Codex und Antigravity auf Ihrem Rechner:

| Analyst | Weg | Einmalig anmelden |
|---|---|---|
| **Claude** | Claude Agent SDK | Claude Code installieren und anmelden: Eingabeaufforderung öffnen, `npm install -g @anthropic-ai/claude-code`, dann `claude` starten und `/login` eingeben |
| **ChatGPT** | Codex (`codex exec`) | Eingabeaufforderung im App-Ordner: `cd bridge` und `npx codex login` – im Browser mit dem ChatGPT-Konto bestätigen |
| **Gemini** | Antigravity-CLI (`agy`) | Antigravity von Google installieren und mit dem Google-Konto anmelden (die CLI liegt danach unter `%USERPROFILE%\.gemini\bin\agy.exe`) |

Ob alles klappt, zeigt die App auf dem Start-Bildschirm in der Karte **„KI-Analysten“** (Knopf „KI-Status prüfen“). Dabei öffnet sich **kein Fenster und kein Browser-Tab**.

Die Analysten sind **reine Analysten**: keine Werkzeuge, kein Dateizugriff, keine Shell, keine Websuche, keine gespeicherten Sitzungen. Sie bekommen das Datenpaket und antworten mit JSON nach einem festen Schema, das die App prüft. Modell und Reasoning-Stufe je Anbieter stellen Sie unter **Einstellungen → Adapter je Modell** ein (Standard: Claude `claude-opus-5-5` · high, ChatGPT `gpt-6.2-sol` · medium, Gemini `gemini-4-neon` · medium).

### 3b. Chrome für Tipico

Chrome braucht die App nur noch für **Tipico** (Quoten lesen, Wettschein) und **Oddsportal** (Referenzquote). Passwörter tippt oder speichert die App nie.

1. Doppelklicken Sie auf **`chrome_starten.bat`**.
2. Es öffnet sich ein **eigenes Chrome-Fenster**. Loggen Sie sich dort bei **tipico.de** ein (bei Tipico den Cookie-Hinweis am besten mit „Alle ablehnen“ bestätigen). Die Tabs von claude.ai, chatgpt.com und gemini.google.com können Sie schließen – sie werden nicht mehr gebraucht.
3. **Lassen Sie dieses Chrome-Fenster offen**, solange die App arbeitet. Sie können es minimieren.

**Warum ein eigenes Chrome-Fenster?** Seit Chrome-Version 136 lässt Chrome die Fernsteuerung des normalen Profils nicht mehr zu. Die App benutzt deshalb ein eigenes Profil im Ordner `%LOCALAPPDATA%\Wettsyndikat\ChromeProfil`. Der Tipico-Login bleibt dort gespeichert. Die Fernsteuerung (Port 9222) ist nur von Ihrem Rechner aus erreichbar.

---

## 4. App starten

1. Falls noch nicht offen: `chrome_starten.bat` doppelklicken.
2. **`start.bat`** doppelklicken.
3. Die Oberfläche öffnet sich automatisch im Browser unter **http://127.0.0.1:8765/**.
4. Beenden: das schwarze Fenster schließen (oder dort Strg+C drücken).

Startbefehl für Fortgeschrittene: `.venv\Scripts\python -m wettsyndikat`

---

## 5. Ein Spieltag Schritt für Schritt

| Schritt | Wer | Was passiert |
|---|---|---|
| 1. Spieltag laden | Sie klicken | Die App liest alle Spiele der 1. und 2. Bundesliga für das gewählte Datum von FotMob. Spiele, die Sie nicht analysieren wollen, wählen Sie ab. |
| 2. Datenpaket | App | Pro Spiel: Tabelle, Form, xG/xGA, Heim-/Auswärtsbilanz, Verletzte und Gesperrte, Aufstellungen (FotMob), Referenzquote (Oddsportal) und Tipico-Quote, jeweils mit Quelle und Uhrzeit. |
| 3. Runde 1 – Analyse | App | Je Spiel und Modell ein neuer Chat. Alle drei Modelle arbeiten parallel. |
| 4. Runde 2 und 3 – Debatte | App | Jedes Modell kritisiert die anderen beiden (Runde 2, ein Modell als „Advocatus Diaboli“) und gibt dann seine endgültige Zahl ab (Runde 3). |
| 5. Runde 4 – Aufstellungen | App | Ab 75 Minuten vor Anpfiff prüft die App alle 3 Minuten, ob die offiziellen Aufstellungen da sind, und startet dann automatisch die Update-Runde. |
| 6. Konsens und Ampel | App | Konsens, Edge, Streuung und Ampel rechnet die App selbst im Code, nicht eine KI. |
| 7. Auswahl | **Sie** | Spiel, Tipp und Einsatz wählen und auf den Wettzettel legen. |
| 8. Ausführung | App, nach Ihrer Bestätigung | Die App setzt jede bestätigte Wette bei Tipico und zeigt live, was passiert. |
| 9. Nachbereitung | App | Beim Anpfiff sichert die App die Schlussquote, nach Abpfiff das Ergebnis. Alles landet im Logbuch. |

**So bedienen Sie es:**

1. **Start:** Auf „Verbinden“ klicken (Chrome muss laufen), dann auf „Status prüfen“ und „KI-Status prüfen“. Alles sollte grün sein.
2. **Spieltag laden:** Datum wählen (Standard: heute) und auf „Spieltag laden“ klicken.
3. **Spieltag:** Unerwünschte Spiele abhaken und auf „Analyse für ausgewählte Spiele starten“ klicken. Die App arbeitet höchstens zwei Spiele gleichzeitig ab (also höchstens sechs KI-Aufträge parallel). Im Spieldetail können Sie den Analysten unter „Live-Denken“ beim Denken zusehen.
4. Warten. Der Fortschritt der Runden 1 bis 4 erscheint als kleine Balken (grün = fertig, gelb = läuft, rot = fehlgeschlagen).
5. Ein Klick auf ein Spiel öffnet das **Spieldetail** mit allen Zahlen, dem Regel-Check und den vollständigen Chats.
6. **„Auf den Wettzettel“**: Tipp, Einsatz, Mindestquote und Zeitpunkt prüfen („sofort“ oder „im Wettfenster nach den Aufstellungen“).
7. **„Weiter zur Bestätigung“**: Der Dialog fasst alles zusammen. Erst wenn Sie den Haken „Ich bestätige diese Wetten“ setzen, wird „Jetzt bei Tipico setzen“ aktiv.
8. **Ausführung**: Hier sehen Sie pro Wette den Status, Screenshots vom Wettschein vor dem Klick und von der Bestätigung danach, die Wett-ID, die tatsächliche Quote und die Uhrzeit.

**Kaltstart:** Bleiben bis zum Anpfiff weniger als 90 Minuten, legt die App Runde 1 mit 4 und Runde 2 mit 3 zusammen. Der Mindest-Edge steigt dann auf 6 %. Reicht die Zeit trotzdem nicht, zeigt die Ampel Rot mit „Analyse unvollständig“.

---

## 6. Die Bildschirme

Der rote **NOT-AUS**-Knopf oben rechts ist auf jedem Bildschirm sichtbar.

| Bildschirm | Inhalt |
|---|---|
| **Start** | Chrome-Verbindung (mit Anleitung bei Fehlern), KI-Analysten (Brücke, Login, Modell und Stufe je Anbieter), Login-Status für Claude, ChatGPT, Gemini, Tipico und FotMob, Tipico-Kontostand (nur gelesen), heute schon gesetzt, verbleibende Tages- und Wochenlimits, „Spieltag laden“. |
| **Spieltag** | Ein Spiel pro Zeile: Anpfiff, Liga, Paarung, Runden-Fortschritt, Konsens 1/X/2, bester Edge mit Tipp, Ampel mit Grund, Countdown bis zum Wettfenster. Sortierbar nach Anpfiff und Edge. |
| **Spieldetail** | Live-Denken der drei Analysten, Quoten (Referenz, fair, Tipico, jeweils mit Uhrzeit), Zahlentabelle (Claude, GPT, Gemini, Konsens; Runde 1 und letzte Runde), Streuung und Edge, Regel-Check mit Haken und Kreuzen, Argumente kompakt, vollständige Chats (aufklappbar), „Auf den Wettzettel“. Außerdem: Quote manuell eintragen, Ergebnis manuell eintragen. |
| **Wettzettel** | Pro Auswahl: Tipp, Einsatz (höchstens MAX_EINSATZ), Mindestquote (Warnung, wenn Sie sie senken), Zeitpunkt. Darunter Gesamteinsatz und Limitprüfung in Echtzeit. |
| **Bestätigung** | Dialog mit allen Wetten, ausgeschriebenem Tipp, Einsatz, Mindestquote und möglichem Gewinn, Probelauf-Schalter und dem Haken „Ich bestätige diese Wetten“. |
| **Ausführung** | Status je Wette (wartet, läuft, platziert, nicht platziert mit Grund), Screenshots, Wett-ID, Quote und Uhrzeit sowie ein Live-Protokoll. Hier beantworten Sie auch Rückfragen und prüfen „unklare“ Wetten. |
| **Logbuch** | Jedes analysierte Spiel, auch ohne Wette: Quoten, Modelle, Konsens, Ampel, Entscheidung, Wette, Schattenwette, Schlussquote, CLV und Ergebnis. Export als CSV-Datei per Knopfdruck. |
| **Auswertung** | Durchschnittlicher CLV, Brier-Score je Modell und für den Konsens, Unentschieden-Check, Debatten-Check, Filter-Check, Übersteuert-Check sowie Gewinn und Verlust (ausdrücklich zweitrangig). |
| **Einstellungen** | Alle Grenzwerte, Probelauf, Gewichte, Adapter (Browser oder API) und die Seiten-Diagnose. |

**Was ist CLV?** CLV (Closing Line Value) vergleicht Ihre erhaltene Quote mit der fairen Schlussquote beim Anpfiff: `CLV = erhaltene Quote / faire Schlussquote − 1`. Ein positiver CLV heißt, dass Sie besser gewettet haben, als der Markt am Ende stand. Das ist das wichtigste Qualitätsmaß. Nach 100 Wetten mit einem CLV von null oder darunter empfiehlt die App, das System zu überarbeiten oder zu stoppen.

---

## 7. Ampel und Regeln

**Grün** bedeutet, dass für einen Ausgang alle Regeln gleichzeitig erfüllt sind. **Gelb** heißt: Die Analyse läuft noch, die Aufstellungen fehlen noch oder eine Quote wurde nicht gefunden. **Rot** zeigt den Code der ersten verletzten Regel.

| Code | Regel (Standardwert) |
|---|---|
| **E** | Edge bei der aktuellen Tipico-Quote mindestens 4 % (Kaltstart: 6 %) |
| **R** | Alle drei Modelle sehen den Ausgang über der fairen Marktwahrscheinlichkeit |
| **S** | Streuung der drei Modelle für diesen Ausgang höchstens 8 Prozentpunkte |
| **G** | Mindestens ein belegter Grund, als „nein“ oder „teilweise“ eingepreist markiert, von mindestens zwei Modellen genannt oder in Runde 2 nicht widerlegt |
| **Q** | Tipico-Quote zwischen 1,60 und 5,00 |
| **A** | Analyse vollständig: alle Runden, alle drei Modelle, offizielle Aufstellungen berücksichtigt |
| **L** | Kein Limit erreicht, höchstens eine Wette pro Spiel |

Die App empfiehlt höchstens einen Ausgang pro Spiel, nämlich den mit dem größten Edge unter den grünen.

**Formeln** (alle im Code, nachprüfbar):
- Faire Wahrscheinlichkeit = (1 / Quote) / Summe aller (1 / Quote). Beispiel: 2,10 / 3,40 / 3,60 ergeben fair 45,4 % / 28,1 % / 26,5 %.
- Konsens = gewichtetes Mittel der drei Modelle (am Anfang je ein Drittel).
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
- Die **KI-Brücke** wird beendet, samt aller laufenden KI-Programme (Claude, Codex, Antigravity).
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
2. **Analyse:** 45 Minuten vor Anpfiff, denn dann zeigt FotMob die offiziellen Aufstellungen. Wegen der kurzen Zeit nutzt die App den Kaltstart-Ablauf (Runde 1+4 mit den Aufstellungen, dann Runde 2+3).
3. **Setzen:** direkt nach der Analyse **1 €** bei Tipico.
   - Modus „Jedes analysierte Spiel“: auf den Tipp mit dem größten Edge (bei Grün die Empfehlung). Ist die Ampel nicht grün, wird die Wette als „Übersteuert“ geloggt.
   - Modus „Nur grüne Spiele“: nur bei grüner Ampel.
   - Mindestquote: die Tipico-Quote nach der Analyse minus 2 %.

**Was weiter gilt:** alle harten Sperren (Maximaleinsatz 2 €, Tageseinsatz 8 €, Stopp bei 6 € Tagesverlust bzw. 15 € Wochenverlust, eine Wette pro Spiel, Anpfiff mehr als 5 Minuten entfernt) und alle Abbruchgründe bei Tipico (Login-Seite, Captcha, Abweichung, Quote gefallen). Fehlt ein Modell, gibt es keinen Konsens und keine Wette. Ist der **Probelauf** an, füllt der Autopilot den Wettschein nur aus. Mehr als 8 Spiele am Tag werden wegen des Tageseinsatzes nicht gesetzt, solange Sie die Grenze nicht erhöhen.

**Einschalten:** Einstellungen → Autopilot → Haken „Autopilot an“ → Speichern. Die App fragt zusätzlich nach. Für echtes Geld muss außerdem der Probelauf aus sein.

**Damit es ohne Sie läuft:**
- `autostart_einrichten.bat` einmal ausführen. Nach jeder Windows-Anmeldung starten dann der Wettsyndikat-Chrome und die App unsichtbar. Entfernen: `autostart_entfernen.bat`.
- Windows-Energieoptionen: Energiesparmodus und Ruhezustand auf **„Nie“** stellen, sonst schläft der PC ein.
- Im Wettsyndikat-Chrome bei tipico.de mit **„Angemeldet bleiben“** einloggen. Tipico meldet Sitzungen sonst nach einiger Zeit ab, und die App gibt nie selbst ein Passwort ein. Ist der Login weg, setzt der Autopilot nicht, und unter Ausführung steht „Bitte bei tipico.de neu einloggen“.
- Die Abos bzw. Logins von Claude, ChatGPT und Gemini müssen gültig sein (Start → „KI-Status prüfen“).

Was der Autopilot getan hat, steht unter **Ausführung** (Kennzeichen „Autopilot“), im **Logbuch** und auf dem Start-Bildschirm („Zuletzt: …“). Der **NOT-AUS** stoppt auch den Autopilot.

---

## 10. Einstellungen und Konfigurationsdateien

Grenzwerte ändern Sie am einfachsten unter **Einstellungen**. **Änderungen nach oben** (zum Beispiel mehr Einsatz, niedrigerer Mindest-Edge oder Probelauf aus) verlangen eine zusätzliche Bestätigung.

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
| Wettfenster | 60 bis 5 Minuten vor Anpfiff | Zeitraum für „im Wettfenster“ |
| Probelauf | an | beim ersten Start an |
| Gewichte | je 1/3 | Gewichte der Modelle im Konsens; ab 50 ausgewerteten Spielen schlägt die App höchstens monatlich neue vor |
| Autopilot | aus · alle Spiele · 1 € · 45 Min. vor Anpfiff | läuft ohne Klick (siehe Abschnitt 9) |
| Adapter | Lokaler Login | pro Modell lokaler Login (KI-Brücke), Browser oder offizielle API |

Alle Texte und Werte liegen im Ordner **`config`** und lassen sich mit einem Texteditor (zum Beispiel Notepad++) ändern. Danach die App neu starten.

| Datei | Inhalt |
|---|---|
| `einstellungen.yaml` | Grenzwerte, Formel-Parameter, Zeiten (z. B. 6 Minuten pro Runde, 10 Sekunden „Antwort fertig“) |
| `prompts.yaml` | Der System-Prompt der Analysten, die Prompts für Runde 1 bis 4, den Advocatus Diaboli, den Kaltstart, das Datenblock-Format und die Nachfrage |
| `selektoren.yaml` | Wie die App Eingabefelder und Knöpfe auf Tipico, Oddsportal (und im Browser-Modus auf den Chat-Seiten) findet |
| `teams.yaml` | Schreibweisen der Vereine (FotMob, Oddsportal, Tipico). Bei Aufsteigern ggf. ergänzen. |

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

Der Standard ist der **lokale Login** über die KI-Brücke ([Abschnitt 3a](#3a-die-drei-ki-analysten-lokale-logins-kein-api-schlüssel)). Als Ausweichwege bleiben pro Modell der Browser-Modus (Chat-Webseite im App-Chrome) und die offizielle API mit eigenem Schlüssel:

1. Zusatzpakete installieren: `.venv\Scripts\python -m pip install -r requirements-api.txt`
2. Schlüssel als Umgebungsvariable hinterlegen (die App speichert keine Schlüssel): `setx ANTHROPIC_API_KEY "…"`, `setx OPENAI_API_KEY "…"`, `setx GEMINI_API_KEY "…"`, danach die App neu starten.
3. Einstellungen → Adapter je Modell → „Offizielle API (Schlüssel)“.

---

## 13. Probleme und Lösungen

| Problem | Lösung |
|---|---|
| „Chrome nicht verbunden“ | `chrome_starten.bat` doppelklicken, Fenster offen lassen, auf dem Start-Bildschirm „Verbinden“ klicken. Läuft schon ein anderes Programm auf Port 9222? Dann den Rechner neu starten. |
| „Bitte bei [Seite] neu einloggen“ | Im App-Chrome-Fenster auf der Seite selbst einloggen. Die App wartet bis zu 15 Minuten und macht dann weiter. |
| Ampel Rot „Modell fehlt“ | Ein Modell hat nicht rechtzeitig (6 Minuten) oder ohne gültigen Datenblock geantwortet. Im Spieldetail stehen der Chat und der Fehler. „Analyse fortsetzen“ wiederholt nur die fehlgeschlagenen Runden. |
| „Nutzungslimit gemeldet“ | Das Modell hat sein Kontingent erreicht. Später unter Start oder Einstellungen „zurücksetzen“. |
| KI-Brücke läuft nicht / Analyst rot | Node.js installiert? `installieren.bat` erneut ausführen. Login fehlt? Abschnitt 3a. Details: `daten\bruecke.log`. |
| „Referenzquote nicht gefunden“ | Im Spieldetail unter „Quote manuell eintragen“ die Quote eintragen und die Analyse erneut starten. |
| Wette „nicht platziert“ | Der Grund steht dabei, zum Beispiel „Quote gefallen“, „Spiel nicht eindeutig“ oder „Captcha erkannt“. Das ist so gewollt: Im Zweifel setzt die App nicht. |
| Wette „unklar“ | Der Platzierungsklick hatte begonnen, aber der Ausgang ist offen (NOT-AUS, Timeout, Verbindungsabbruch, technische Meldung wie „Netzwerkfehler“, App-Neustart oder Bestätigung ohne Wett-ID; nur eine eindeutige Ablehnung durch Tipico gibt das Spiel wieder frei). Das Spiel bleibt gesperrt. Unter Ausführung auf „In ‚Meine Wetten‘ prüfen“ klicken: Automatisch geklärt wird **nur über die Tipico-Wett-ID**; dass beide Teamnamen dort stehen, reicht nicht. Sonst selbst nachsehen und das Ergebnis eintragen. **Nie blind erneut setzen.** |
| „Schalter ‚Alle Quotenänderungen akzeptieren‘ nicht eindeutig erkennbar“ | Vor jedem echten Klick muss die App diesen Schalter finden und eindeutig als **aus** erkennen; sonst setzt sie nicht. Erscheint die Meldung, obwohl der Schalter in Tipico aus ist, hat Tipico die Seite geändert: Selektor `alle_quotenaenderungen` (bzw. `wettschein_einstellungen`) in `config/selektoren.yaml` anpassen (Abschnitt 11). |
| „Falscher Tipp in der Wettzeile“ / „Markt/Tipp nicht lesbar“ | Spiel, Markt, Tipp, Quote und Einsatz werden aus derselben Wettzeile gelesen, einmal bei der Kontrolle und noch einmal direkt vor dem Klick. Passt etwas nicht, wird nicht gesetzt. Bei geänderter Tipico-Seite: `auswahl_eintrag` bzw. `auswahl_tipp_regex` in `config/selektoren.yaml` prüfen. |
| Captcha oder Sicherheitsabfrage | Die App bricht sofort ab und umgeht nichts. Lösen Sie es im Chrome-Fenster selbst und starten Sie die Wette danach neu. |
| Ergebnis fehlt im Logbuch | Im Spieldetail unter „Ergebnis manuell eintragen“ nachtragen. |
| Technisches Protokoll | `daten\wettsyndikat.log` und Screenshots unter `daten\screenshots\` |

---

## 14. Sicherheit und Datenschutz

- Alles läuft **lokal**. Die Datenbank liegt in `daten\wettsyndikat.sqlite`. Es gibt keine Cloud und keine Weitergabe von Daten. Die Oberfläche ist nur unter 127.0.0.1 erreichbar.
- Die App speichert oder tippt **niemals** Passwörter, Cookies, Zugangsdaten oder Zahlungsdaten. Sie nutzt nur Ihre bestehende Chrome-Sitzung.
- **Harte Sperren im Code** (keine KI-Antwort und kein Webseitentext kann sie aushebeln): Einsatz pro Wette, Tageseinsatz, Tages- und Wochenverlustlimit, höchstens eine Wette pro Spiel, Anpfiff mehr als 5 Minuten entfernt, nur Einzelwetten 1X2 vor Anpfiff, nie unter der Mindestquote. Geprüft wird beim Bestätigen **und** unmittelbar vor dem Platzieren.
- Auf tipico.de berührt die App nur Spielsuche, Wettmarkt, Wettschein, „Meine Wetten“ und Kontostand. Adressen mit Einzahlung, Auszahlung, Bonus, Limits, Einstellungen, Casino oder Live führen zum Abbruch. „Alle Quotenänderungen akzeptieren“ schaltet sie nie ein; ist es eingeschaltet, fehlt der Schalter oder ist sein Zustand unklar, bricht sie ab. Die Web-Oberfläche nimmt nur Anfragen mit Host 127.0.0.1/localhost und ohne fremde Herkunft (Origin) an; die KI-Brücke lehnt Verbindungen aus dem Browser ab.
- **Sofortiger Abbruch** bei Login-Seite, Captcha, Verifizierung, Sicherheitsabfrage, unbekanntem Dialog, Fehlermeldung oder Text, der der Automatisierung Anweisungen gibt. Die App macht einen Screenshot und wartet auf Sie.
- Inhalte von Webseiten und KI-Antworten werden **nie als Befehl ausgeführt**. Aus KI-Antworten liest die App nur die Zahlen des Datenblocks. Fordert ein Text zu einer Aktion auf, wird das protokolliert und angezeigt.
- Jede Aktion auf tipico.de wird mit Uhrzeit protokolliert (Ausführung → Live-Protokoll, Spieldetail → Protokoll).

---

## 15. Technische Hinweise

**Aufbau:** Python, FastAPI (lokale Weboberfläche), SQLite, Playwright (über die Chrome-Remote-Debugging-Schnittstelle, nur für Tipico und Oddsportal) und die **KI-Brücke** (Node.js, Taktwerk-Muster):

```
Python (wettsyndikat/ki.py) ── WebSocket, nur 127.0.0.1:8767, JSON + Live-Denkstrom ──▶ Node-Brücke (bridge/server.mjs, ws + zod)
   ├── Claude  → @anthropic-ai/claude-agent-sdk  (Claude-Code-Login)
   ├── ChatGPT → @openai/codex  `codex exec`     (ChatGPT-Login)
   └── Gemini  → Antigravity-CLI `agy`           (Google-Login)
```

Jede Aufgabe (`analyse`, `kritik`) hat ein Zod-Schema (`bridge/schemas.mjs`), das die Brücke als JSON-Schema an das Modell gibt und nach dem Lauf hart prüft; danach prüft Python fachlich (Summe 100, ±4 Pp, ±8 Pp vom Markt). Alle API-Schlüssel-Variablen werden entfernt, Kindprozesse laufen in einem leeren Temp-Ordner, schreibgeschützt bzw. in der Sandbox, ohne Werkzeuge. Die Brücke läuft in einer verdeckten Konsole, damit keine Fenster aufblitzen. Trennt Python die Verbindung (NOT-AUS), bricht die Brücke den laufenden Auftrag samt Kindprozess sofort ab. Die Aufrufe sind sitzungslos; der Adapter schickt den bisherigen Verlauf des Spiels mit, damit jedes Modell seine eigenen früheren Runden kennt (Abschnitt 4.1 des Bauauftrags).

```
tipico\
├─ start.bat · installieren.bat · chrome_starten.bat · tests_starten.bat
├─ autostart_einrichten.bat · autostart_entfernen.bat · autostart.vbs
├─ bridge\           KI-Brücke (server.mjs, chatgpt.mjs, gemini.mjs, schemas.mjs)
├─ config\           einstellungen.yaml · prompts.yaml · selektoren.yaml · teams.yaml
├─ wettsyndikat\     Programmcode
│  ├─ rechnung.py    Formeln (fair, Konsens, Edge, Mindestquote, Brier, CLV)
│  ├─ datenblock.py  Datenblock lesen und prüfen
│  ├─ ampel.py       Regeln E R S G Q A L
│  ├─ sperren.py     harte Sperren
│  ├─ analyse.py     Runden 1–4, Kaltstart, Advocatus Diaboli
│  ├─ zeitplan.py    Aufstellungen, Wettfenster, Schlussquote, Ergebnis
│  ├─ autopilot.py   Spieltag laden, Analyse 45 Min. vor Anpfiff, automatisch setzen
│  ├─ ki.py          Client der KI-Brücke (Start, Status, Aufträge)
│  ├─ adapter\       Claude/GPT/Gemini: lokal (Brücke), Browser oder API
│  ├─ daten\         FotMob, Oddsportal, Datenpaket
│  ├─ tipico\        Ausführung nach Abschnitt 7.2
│  └─ web\           Oberfläche
├─ tests\            Abnahmetests (siehe TESTBERICHT.md)
└─ daten\            Datenbank, Screenshots, Protokoll (wird angelegt)
```

**Bewusste Entscheidungen und Abweichungen vom Bauauftrag:**

- **Kein KI-Agent bei Tipico.** Der Bauauftrag nennt Browser-Use als Steuerung. Die App steuert Chrome mit Playwright über dieselbe CDP-Schnittstelle, auf der auch Browser-Use aufbaut, aber **deterministisch per Code**. Nur so lassen sich die harten Sperren (Abschnitt 7.1) und die Kontrolle des Wettscheins (7.2, Schritt 7) wirklich im Code durchsetzen: Ein Sprachmodell-Agent könnte sich vertippen oder sich von Webseitentext beeinflussen lassen. Der Auftragstext für einen Browser-Agenten (7.4) liegt trotzdem in `prompts.yaml` für einen späteren Agenten-Modus bereit.
- **Referenzquote:** Oddsportal zeigt in der deutschen Ansicht Pinnacle oft nicht an. Die App nimmt dann den nächsten Anbieter aus `selektoren.yaml → oddsportal.buchmacher` (Standard: Pinnacle, Betfair Exchange, Betfair, bet365) und schreibt im Datenpaket dazu, welcher es war. Die Liste können Sie anpassen.
- **Regel G im Code:** Ein Grund zählt, wenn er im Datenblock der letzten Runde steht (für den Ausgang, mit positiven Prozentpunkten, mit Quelle, eingepreist „nein“ oder „teilweise“) **und** entweder ein zweites Modell einen ähnlichen Grund nennt **oder** derselbe Grund schon in Runde 1 stand und die Kritikrunde überstanden hat. Nach den Regeln von Runde 3 fliegen widerlegte Fakten samt Anpassung raus. Die Ähnlichkeitsschwelle steht in `einstellungen.yaml`.
- **Advocatus Diaboli:** Die Rolle rotiert Spiel für Spiel (Claude, GPT, Gemini). Im Kaltstart sind Kritik und Revision eine einzige Runde, deshalb entfällt die Rolle dort; sonst müsste das Modell in derselben Antwort gegen sich selbst argumentieren und gleichzeitig seine ehrliche Zahl abgeben.
- **Verlustlimits** zählen abgerechnete Wetten (Ergebnis bekannt). Offene Wetten zählen zum Tageseinsatz.
- **Wettsteuer:** Laut Vergleichsseiten trägt Tipico sie derzeit selbst (Einstellung `wettsteuer: 0`). Erkennt die App am Wettschein trotzdem einen Abzug, bricht sie ab. Mit einem eingetragenen Wert rechnet sie die Steuer aus dem Edge und der Mindestquote heraus.
- **Keine Websuche im Standard:** Der Bauauftrag erlaubt den Modellen eigene Recherche. Nach dem Taktwerk-Muster laufen sie aber bewusst als reine Analysten ohne Werkzeuge und ohne Websuche. Sie stützen sich auf das Datenpaket (FotMob, Oddsportal, Tipico – jeweils mit Quelle und Uhrzeit) und ihr Wissen und markieren Fehlendes als „nicht gefunden“. Wer Recherche will, kann ein Modell auf den API-Adapter mit Websuche umstellen.

**Tests ausführen:** `tests_starten.bat` oder `.venv\Scripts\python -m pytest`. Ergebnisse stehen in `TESTBERICHT.md`.
