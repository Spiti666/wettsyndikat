# Wettsyndikat | Fortschritt und Übergabe

**Stand 12. Dezember 2026 (Europe/Berlin).** Wettsyndikat ist eine lokale Windows-App für 1X2-Analysen in der 1. und 2. Bundesliga. Der Projektstand umfasst den Wechsel zu Claude und Gemini, Kicker-Vorschauen, die Prüfung offizieller Startelfen über FotMob und Kicker sowie den Hintergrundbetrieb. GitHub enthält die Quell- und Übergabedateien. Wer vorhandene Spieltage und Analysen übernehmen soll, braucht zusätzlich die lokale SQLite-Datenbank. [Projektprompt](prompt.md) · [Bedienung und Installation](README.md) · [Testbericht](TESTBERICHT.md)

## 1. Ausgangspunkt und erster Aufbau

Der ursprüngliche Bauauftrag „Wettsyndikat – Master-Prompt v1.0“ legte den 1X2-Markt in der regulären Spielzeit, vier Analyserunden, eine regelbasierte Ampel, die manuelle Wettbestätigung und harte Einsatz- und Verlustgrenzen fest. Der Bauauftrag liegt lokal unter `master.md`. Die App wurde mit Python, FastAPI, SQLite und Playwright über ein eigenes Chrome-Profil umgesetzt. Die Analysten liefern Wahrscheinlichkeiten und Belege. Konsens, Edge, Mindestquote und die Ampel berechnet Python. Die Ausführung verwendet feste, überprüfbare Browser-Schritte.

Vor dem ersten Git-Stand wurden Browser-Chats mit Claude, ChatGPT und Gemini erprobt. Die Versuche zeigten, dass sichtbare Login-Schaltflächen auch bei bedienbarem anonymem Chat als fehlende Anmeldung gewertet werden müssen. Änderungen am Antwortcontainer und an der Stopp-Schaltfläche waren weitere Gründe für anpassbare Selektoren. Die Login-Prüfung liest seitdem vorhandene Tabs, bevor sie einen eigenen öffnet. Danach entstand nach dem Taktwerk-Muster die Node-Brücke für lokale Logins über Claude Agent SDK, Codex und Antigravity. Der damalige Live-Test für Elversberg gegen Stuttgart lieferte drei gültige Erstanalysen. [Historischer Testbericht](TESTBERICHT.md)

Die ersten Live-Prüfungen legten mehrere Eigenheiten der Quellseiten offen. Oddsportal verlinkt Spiele unter `/h2h/…/#ID`. Die deutsche Ansicht zeigte im geprüften Fall kein Pinnacle, daher protokolliert die App den verwendeten Ersatzanbieter. Bei Tipico heißt der Markt „Tipp“, der Wettbereich hat `data-testid="betslip"`, das Einsatzfeld `stake-per-way` war mit 5 € vorbelegt und zum Leeren gab es eine Rückfrage. Die App prüft ein eindeutiges 1/X/2-Tripel und den Spielkopf mit Teams, Liga und Anpfiff. Im ersten Testzyklus wurden ein unsichtbarer Dialog, falsch formatierte Zahlenspalten, die Rundung der Prozentanzeige und die xG-Dezimaldarstellung korrigiert. [Live-Prüfungen und Fehlerliste](TESTBERICHT.md)

## 2. Git-Chronik vom 6. Dezember 2026

| Uhrzeit und Commit | Änderung und Bedeutung |
| --- | --- |
| 15:54 · `d79b90b` | **Wettsyndikat v1.0.** Erster Git-Stand mit drei lokalen Analysten, FotMob, Oddsportal und Tipico, vier Runden, Ampel, Wettzettel, Probelauf, Protokoll und Logbuch. Auswertung mit CLV, Brier-Score und Schattenwetten. |
| 17:51 · `c05bb01` | **Autopilot und Windows-Autostart.** Optionaler Spieltagabruf und Analyse ab 45 Minuten vor Anpfiff. Die Modi „alle“ und „nur grün“ wurden ergänzt. Der Probelauf Elversberg gegen Stuttgart lief mit eingeloggtem Tipico-Konto. Die Oberfläche zeigte beim damaligen Check einen Platzierungsknopf mit Betrag, die Gebühr und die Wettscheindaten. |
| 17:52 · `764c6ec` | **Probeläufe und Spielblockade.** Ein früherer manueller Probelauf markiert das Spiel für den Autopiloten nicht als erledigt. Automatische Aufträge und echte Wetten werden in der Prüfung berücksichtigt. |
| 18:44 · `32f4621` | **Bauauftrag und Übergabe.** Die README verweist auf den lokalen Bauauftrag. Für einen Klon dienen die versionierten Projektdateien und die Bedienungsanleitung. |
| 19:14 · `2405ac6` | **NOT-AUS erweitert.** Stoppt laufende Aufgaben und deaktiviert den Autopiloten. In der Standardkonfiguration beendet er Brücke, App und das eigene Wettsyndikat-Chrome. Der normale Dienstneustart ist davon getrennt. |
| 19:16 · `b6bcc87` | **Konfiguration angepasst.** Claude `medium`, GPT `xhigh`, Gemini `high`. Die harte Mindestzeit bis zum Anpfiff wurde von 5 auf 2 Minuten gesetzt. Das gesonderte geplante Wettfenster endet weiterhin 5 Minuten vor Anpfiff. |
| 19:19 · `9f60e59` | **Startfehler im frischen Klon.** Das ungebundene Muster `daten/` ignorierte auch `wettsyndikat/daten/`. Es wurde auf `/daten/` begrenzt. Die vier Quelldateien `__init__.py`, `fotmob.py`, `oddsportal.py` und `paket.py` kamen in Git. |
| 19:49 · `61675a3` | **Probelauf zur Laufzeit und Schutz vor Doppelwetten.** Die Ausführung prüft den aktuellen Probelauf direkt vor dem Platzierungsklick und vor der Annahme einer geänderten Quote. Vor der Übermittlung wird der Status dauerhaft gespeichert. Ein Abbruch danach oder eine Bestätigung ohne Wett-ID kann `unklar` ergeben. Die feste Beschriftung „Alle Quotenänderungen akzeptieren“ gilt nicht als Änderungsmeldung. |
| 20:28 · `bada9a4` | **Neustart und technische Meldungen.** Vor dem Klick gilt `vorbereitung`. `uebermittlung` und der alte, mehrdeutige Zustand `laeuft` werden nach einem Neustart vorsorglich `unklar`. Technische Meldungen nach dem Klick lassen den Ausgang offen. Eindeutige Ablehnung und Bestätigung mit Wett-ID werden gesondert erkannt. Die Bestätigungsfrist wurde einstellbar. |
| 21:29 · `90c8db4` | **Härtung bei Wettzeile, Einstellungen und Abrechnung.** Spiel, Markt, Tipp, Quote und Einsatz werden zweimal aus derselben Wettzeile geprüft. Automatische Quotenannahme muss erkennbar aus sein. Mehrdeutige Meldungen führen zur weiteren Bestätigungsprüfung. Einstellungen greifen erst nach erfolgreichem Schreiben. Später geklärte Wetten werden beim vorhandenen Ergebnis abgerechnet. Wettfenster, Autopilot-Schalter, Host/Origin und boolesche Bestätigungswerte werden geprüft. Die Paarung im Datenblock, vollständige Startelfen, Spielverlegungen und konkurrierende UI-Wechsel wurden ebenfalls abgesichert. |
| 21:30 · `f606d70` | **Live-Abnahme eingegrenzt.** Der Selektor-Kommentar hält fest, dass das Format der konkreten Wettzeile in der gehärteten Ausführung live zu bestätigen ist. Die Härtung ist mit nachgebauten Tipico-Seiten getestet. |

## 3. Lokale Weiterarbeit am 10. und 11. Dezember

### Vorbereitung des Wochenendes

1. **Spielplan und Quoten geladen.** Für den 11. bis 13. Dezember wurden 18 Partien der beiden Ligen mit je einer Referenz- und Tipico-Quote gespeichert. Vier Tipico-Quoten wurden nach manueller Spielsuche eingetragen. Das betrifft Bochum–Heidenheim, Osnabrück–St. Pauli, Hoffenheim–Bayern und Bremen–Leverkusen. Ein Tipico-Datum wie `15:30 12.12` mit fehlendem abschließendem Punkt wird seither bei eindeutig passender Paarung und Uhrzeit erkannt.
2. **FotMob-Paket erweitert.** Zu Tabelle, Form, Heim-/Auswärtswerten, xG/xGA und verfügbaren Ausfällen kamen Spielhinweise, zurückliegende direkte Duelle und Wetter. Das Paket führt Quelle und Zeitstand. Öffentlich bekannte Daten und ältere Duelle dienen der Einordnung, damit Modelle Gründe nicht doppelt zählen.
3. **Aufstellungen getrennt.** FotMob liefert unter anderem letzte bekannte Startelfen (`lastStarting11`) und offizielle Aufstellungen. Seit der Korrektur startet Runde 4 erst mit einem freigegebenen Typ (`standard`) und je elf namentlich erfassten Spielern. Die App prüft ab 45 Minuten vor Anpfiff alle drei Minuten und verifiziert den Status nochmals zu Beginn von Runde 4. Fehlen die Aufstellungen an der Frist, endet die Analyse als unvollständig. Der automatische Aufstellungsabruf nutzt FotMob.
4. **Runde 3 kontrolliert und Bochum–Heidenheim repariert.** Die Suche nach `DATENBLOCK START` und `DATENBLOCK ENDE` ermittelte früher Positionen in einem großgeschriebenen Text und schnitt anschließend den Originaltext. Ein `ß` vor dem JSON konnte dadurch den Ausschnitt verschieben. Der Parser verwendet jetzt Positionen im Originaltext. Nach dem Wiederanlauf waren die Runden 1 bis 3 für alle 18 Spiele in der damaligen Besetzung fertig.

### Umstellung auf zwei Analysten am 11. Dezember

1. **Aktive Auftragskette umgebaut.** Seither laufen Claude Opus `claude-opus-5-5` mit `medium` über Claude Code und Gemini 4 Neon `gemini-4-neon` mit `high` über Antigravity. Die CLI erhält `gemini-4-neon-high`. Der Wechsel entfernte GPT aus der laufenden Auswahl, der Brücke, den Installationsabhängigkeiten und den Einstellungen. Claude verwendet die Opus-ID direkt. Ein Scheitern wird als Modellfehler gemeldet. Eine laufende alte Brücke wird am Protokoll erkannt.
2. **Bewertung und Debatte angepasst.** Beide Analysten starteten mit je 50 % Konsensgewicht, der Advocatus Diaboli wechselt pro Spiel. Runde 2 kritisiert die Erstanalyse des anderen Modells. Runde 3 bewertet die Kritik. Für Grün zählen abgeschlossene Runden und offizielle Aufstellungen beider Analysten. Historische GPT-Ergebnisse und ihre CSV-Spalten bleiben für frühere Spieltage lesbar. Neue Brier-Vorschläge beziehen sich auf abgeschlossene Analysen der aktuellen Besetzung und bedürfen der Bestätigung.
3. **Vorhandene Spiele übernommen.** Bei den 16 noch bevorstehenden Partien waren die ursprünglichen Runden 2 und 3 von GPT-Beiträgen beeinflusst. Die App archivierte diese Debatte und die GPT-Runden in SQLite und behielt die unabhängigen Erstantworten von Claude und Gemini. Archivierte Zeilen tragen in der Tabelle `runden` den Rundenschlüssel `archiv:<id>:<runde>` und werden aus dem aktiven Modellverlauf ausgefiltert. Die beiden schon begonnenen Freitagsspiele blieben mit ihrer jeweiligen ursprünglichen Bewertung im Verlauf.
4. **Runde 2 nochmals korrigiert.** Beim ersten Start nach dem Wechsel erkannte der lokale Adapter einen eingebetteten Datenblock fälschlich als Formatvorgabe für die neue Antwort. Der Aufrufer übergibt jetzt den Auftragstyp aus der Runde. Die betroffenen Versuche wurden archiviert. Der anschließende Lauf nutzte `kritik` und schloss Kritik und Revision für alle 16 Partien ab.

## 4. Spieltagsstand bei der Übergabe

**12. Dezember 2026, ab 11:47 Uhr · lokaler Stand nach `6594566`.** Die Ports der Weboberfläche, der KI-Brücke und des Wettsyndikat-Profils waren nicht mehr erreichbar. Die genaue Ursache ist im damaligen Protokoll nicht erkennbar. SQLite meldete bei der Integritätsprüfung `ok`. Die 90 gültigen Modellantworten der 15 Wochenendpartien bis einschließlich Runde 3 blieben erhalten.

1. Das dedizierte Chrome-Profil wurde gestartet. Die Tipico-Sitzung war zunächst angemeldet. Alle 15 Partien erhielten aktuelle Referenz- und Tipico-Quoten. Bei Bremen–Leverkusen fehlte der Spielverweis in der Ligaseite. Der ergänzte Weg über den eindeutigen Heimvereinslink bestätigte am 12. Dezember um 12:14 Uhr das Spiel mit beiden Teams, Wettbewerb, Datum und Uhrzeit. Der Abruf speicherte das Tripel mit der Herkunft Tipico.
2. Der neue Start über `wettsyndikat.betrieb` überwacht den Serverprozess. Ein gezielter Stopp während des Leerlaufs um 12:06:25 Uhr führte zum Neustart um 12:06:30 Uhr. Nach dem Einspielen der ergänzten Spielsuche wurde derselbe Vorgang um 12:14:05 Uhr wiederholt. Beide Fehlercodes im Betriebsprotokoll gehören zu diesen kontrollierten Tests. Ein Doppelstart öffnete die Oberfläche mit demselben Server. Die offene Seite sperrte während des Ausfalls Eingaben und zeigte danach wieder alle neun heutigen Spiele.
3. Die neue Übersicht zeigt die geplante Startelfprüfung, den letzten Takt, die Verbindungen und alle heutigen Partien. Im Spieltag sind die Tage und Ligen umschaltbar. Das Spieldetail zeigt beide Startelfen mit Quelle und Stand. Die Ansichten wurden in einem getrennten Browser mit 1440 und 390 Pixeln Breite geprüft.
4. Um 12:15:10 Uhr begann die automatische Abfrage für die drei 13-Uhr-Spiele. Kicker lieferte für Hertha–Darmstadt und Kiel–Hannover je zwei offizielle Startelfen. Bei Braunschweig–Karlsruhe war zunächst nur die Heimelf veröffentlicht. Beim zweiten Abruf um 12:18:12 Uhr lagen beide Startelfen vor. Nach erneuter Prüfung und Quotenaktualisierung schlossen Claude und Gemini um 12:19 Uhr auch diese vierte Runde ab. Alle drei Partien erhielten Rot. Der Wettzettel blieb leer.
5. Die übrigen zwölf Spiele warteten nach Runde 3 auf die offiziellen Startelfen. Der nächste Abruf für die vier Spiele um 15:30 Uhr ist ab 14:45 Uhr vorgesehen. Tipico verlangte seit 12:15 Uhr wieder eine Anmeldung, auch im separat geöffneten Tab des App-Profils. Der Quotenabruf funktionierte weiter. Die Anmeldung und das Setzen bleiben beim Nutzer.

**Betriebscheck am 12. Dezember, 11:32 Uhr.** Zeitplan, Chrome und KI-Brücke waren aktiv. Die neun Samstagspartien und sechs Sonntagspartien warteten mit abgeschlossener Runde 3 auf die offiziellen Startelfen. Der Autopilot war aus, der Probelauf an und der Wettzettel leer.

**GitHub-Übergabe am 12. Dezember.** README, Testbericht und Projektprompt wurden auf den aktuellen Quellstand gebracht. Vor der Veröffentlichung bestanden 79 gezielt ausgeführte Tests. JavaScript-Syntax, Node-Abhängigkeiten und lokale Dokumentationslinks wurden geprüft. [Testbericht](TESTBERICHT.md)

**Nachtrag am 11. Dezember, 20:03 Uhr.** Voraussichtliche Startelfen kommen für neue Datenpakete ausschließlich von Kicker. Der Abruf nutzt einen eigenen Tab im vorhandenen Chrome-Profil und verlangt dieselbe Paarung und Anstoßzeit sowie je elf Spieler unter „Voraussichtliche Aufstellung“. Die Live-Prüfung fand vollständige Vorschauen für alle 15 Samstag- und Sonntagsspiele. 32 betroffene Tests bestanden. Für Runde 4 prüft die App die offiziellen Startelfen bei FotMob. HSV–Schalke schloss diese Runde gegen 20 Uhr ab. Beim Neustart waren der vom Nutzer eingeschaltete Autopilot und der Probelauf aktiv. Die Tabelle darunter beschreibt den Stand der ursprünglichen Übergabe um 19:26 Uhr.

**Nachtrag am 11. Dezember, 22:11 Uhr.** Alle 15 Partien für Samstag und Sonntag wurden mit frisch abgerufenen Kicker-Vorschauen neu bis Runde 3 gerechnet. Die bisherigen Runden wurden archiviert. In SQLite sind 15 neue Datenpakete und 90 gültige neue Modellantworten geprüft. Die Neuberechnung nutzte die gespeicherten Quoten mit ihren ursprünglichen Zeitständen. Alle 15 Partien warten auf Runde 4. Die erste reguläre Aufstellungsprüfung beginnt am Samstag ab 12:15 Uhr für die Spiele um 13:00 Uhr.

Beim HSV-Spiel lief die Abfrage ab 19:45 Uhr. FotMob kennzeichnete die Startelfen erst um 19:57 Uhr als offiziell. Der Zeitplan prüft jetzt bei einer fehlenden offiziellen FotMob-Aufstellung zusätzlich Kicker. Eine Kicker-Vorschau bleibt auch als zweite Quelle gelb. Der Zeitplantest mit echten Kicker-Seiten und vorgezogener Testuhr hat bestätigte Startelfen erkannt, Prognosen abgewiesen und Chrome nach einer unterbrochenen App-Verbindung wieder erreicht. Der vollständige Testlauf bestand mit 151 Tests. Die anschließende Prüfung der betroffenen Module bestand mit 44 Tests. Der vollständige Lauf meldete Warnungen zur Starlette- und Windows-Transportbereinigung.

Die App wurde im Hintergrund neu gestartet. Chrome, KI-Brücke und Zeitplan wurden danach als aktiv bestätigt. Windows hat den Schutz vor automatischem Standby während der App-Laufzeit angenommen. Der Autopilot ist ausgeschaltet, der Probelauf an und der Wettzettel leer. Die lokale Windows-Sitzung, die Internetverbindung und das Chrome-Profil bleiben für den Betrieb verfügbar.

| Datum | Gespeichert | Stand |
| --- | ---: | --- |
| Freitag, 11. Dezember | 3 | Zwei fertig, eine Partie wartet auf Runde 4 |
| Samstag, 12. Dezember | 9 | Runde 3 fertig, offizielle Startelfen ausstehend |
| Sonntag, 13. Dezember | 6 | Runde 3 fertig, offizielle Startelfen ausstehend |

- Bielefeld–Kaiserslautern und Magdeburg–Nürnberg waren vor der Modellumstellung fertig. Beide zeigten **Rot E**. Der jeweils höchste Edge betrug −3,3 % beziehungsweise +3,5 % und lag unter den erforderlichen +4 %. Die Ergebnisse der Bewertung stehen im historischen Verlauf.
- **Bochum–Heidenheim (`5881754`)** hat sechs gültige Antworten aus Runde 1 bis 3, je drei von Claude und Gemini. **HSV–Schalke** ist als nächste Partie für 20:30 Uhr angesetzt. Deren reguläre Aufstellungsprüfung beginnt um 19:45 Uhr. Die Oberfläche zeigt die Spiele nach gewähltem Datum.
- Beim Check lief die lokale App auf Port `8765`, die KI-Brücke auf `8767` und das Wettsyndikat-Chrome war auf `9222` verbunden. **Probelauf an, Autopilot aus, Wettzettel leer.** Es liefen keine Wettaufträge. Die verbindliche Bestätigung und „Setzen“ sind dem Nutzer vorbehalten.
- Der Tipico-Tab des App-Profils zeigte die Login-Schaltfläche. Für das spätere Setzen braucht der Nutzer eine neue Anmeldung in diesem Profil. Die Analysen haben die gespeicherten Quoten verwendet. Stand und Herkunft älterer Quoten sind im Spieldetail sichtbar.

**Nachtrag am 12. Dezember, abends: Tipps für jedes Spiel und Kombis.** Auf Wunsch des Nutzers soll die App nicht nur Value-Wetten zeigen, sondern für jede Partie einen Tipp anbieten und auch Kombis vorschlagen.

- `wettsyndikat/tipps.py`: Prognose-Tipp je Spiel (wahrscheinlichster Konsens-Ausgang, Stufe, Edge, doppelte Chance, Value-Markierung) und bis zu drei Kombis (Sicherheit, Value, mutig) mit Gesamtquote, Trefferchance und Erwartungswert.
- `GET /api/tipps`, neue Ansicht „Tipps & Kombis“, Tipp-Spalte im Spieltag. `POST /api/wettzettel` mit `prognose: true` legt den Prognose-Tipp ohne Gegen-die-Empfehlung-Dialog ab; Mindestquote = Tipico-Quote minus 2 %, nicht grüne Tipps bleiben als „Übersteuert“ markiert.
- Prompts und Grenzen geöffnet: Markt ist Anker statt Ausgangspunkt, Abweichung bis 15 Pp je Ausgang und 6 Pp je Grund (`einstellungen.yaml`, `prompts.yaml`, `bridge/schemas.mjs`). Die Value-Ampel und alle harten Sperren bleiben unverändert.
- Kombis werden nur angezeigt. Die Tipico-Ausführung setzt weiterhin ausschließlich Einzelwetten; eine automatische Kombi-Platzierung bräuchte eigene Sperren und eine Live-Abnahme.
- Neue Tests `tests/test_16_tipps.py`. Die bestehende Analyse der laufenden Spiele nutzt die neuen Prompts erst bei neuen Runden.

**Zweiter Nachtrag am 12. Dezember: Tipps besser und messbar.** Neun Verbesserungen auf Wunsch des Nutzers (eine Telegram-Meldung war ausdrücklich nicht gewünscht):

- `wettsyndikat/modell.py`: Dixon-Coles-Poissonmodell aus Heim-/Auswärtstabelle und xG. Es steht als eigener Abschnitt im Datenpaket (`daten/paket.py`) und unter `modell` im Paket-JSON; `ampel.bewerte` hängt es an die Bewertung an. Runde 1 nennt es als Zweitmeinung.
- `tipps.prognose`: Mischung aus Konsens und Modell, Stimmen, Signal gegenüber dem Markt, die drei stärksten Gründe (ähnliche zusammengefasst), Gegenargument, Ausfälle, Ausweichtipp mit doppelter Chance bei „offen“, weitere Märkte (Über/Unter 2,5, beide treffen, Endstand) und Einsatzvorschlag. Ein Stand der Prognose wird mit jeder Bewertung gespeichert.
- `tipps.quoten_trend` und stündliches Nachlesen der Quoten im Zeitplan (nur lesen, nur mit verbundenem Chrome, 24 Stunden bis 45 Minuten vor Anpfiff).
- `tipps.system`: Systemwette „n − 1 aus n“, exakt über alle Ausgänge gerechnet.
- `wettsyndikat/kombibuch.py` und Tabelle `papier_kombis`: Vorschläge mitschreiben, beim ersten Anpfiff einfrieren, nach dem letzten Endstand abrechnen (Zeitplan, Ergebnis, Neustart).
- `auswertung.py`: Trefferquote je Stufe, Rangliste (Claude, Gemini, Statistikmodell, Markt, Konsens, Prognose), gelerntes Modellgewicht und Bilanz der Papier-Kombis. Die Oberfläche zeigt das in „Tipps & Kombis“, „Auswertung“ (Karten 8–10) und „Einstellungen“.
- Unverändert: Value-Ampel, Sperren, Probelauf, Einzelwetten-Ausführung bei Tipico.
- Neue Tests `tests/test_17_modell_kombibuch.py`. Die Ansicht wurde mit Beispieldaten auf einer separaten Vorschau im Browser geprüft. Die laufende App braucht einen Neustart, damit sie den neuen Code verwendet. Bereits analysierte Spiele bekommen das Modell erst mit dem nächsten Datenpaket.

**Nachtrag am 14. Dezember: Premier League, Serie A, LaLiga.**

- `config/selektoren.yaml`: die drei Ligen bei FotMob (IDs 47, 55, 87), Oddsportal, Kicker und Tipico. Neu `tipico.liga_namen`: Name und Land der Liga auf der Tipico-Spielseite. `tipico/seite.py` prüft den Wettbewerb jetzt darüber statt fest gegen „Bundesliga“. Für die Bundesliga ist die Prüfung unverändert.
- `config/teams.yaml`: rund 80 Vereine mit englischer, deutscher und Landesschreibweise (zum Beispiel „Inter Mailand“, „SSC Neapel“, „Atlético Madrid“). Derbys mit gemeinsamem Städtenamen (Turin, Sevilla, Mailand, Rom, Barcelona) sind getestet.
- `config/prompts.yaml`: Die Analysten kennen die fünf Ligen und deren Eigenheiten.
- Oberfläche: Liga-Kürzel mit Länderfarbe statt ausgeschriebener Namen, Ligafilter nur mit den Ligen des Tages (auch auf „Tipps & Kombis“), „Auswahl: alle · keine“ für die gefilterte Liga. Spieltag in mittlerer Fensterbreite zweizeilig statt rund 175 Pixel je Spiel, Tippkarten mit eingeklappten Details, Spiele der Stufe „offen“ als kurze Liste. Cache-Version der Oberfläche auf `v=1214`.
- Offen: Die Tipico-Adressen und Kopfzeilen der neuen Ligen sind noch nicht live bestätigt; der erste Probelauf zeigt es. Bei fehlender Übereinstimmung bricht die Ausführung ab.
- Neue Tests `tests/test_18_ligen.py`.

**Zweiter Nachtrag am 14. Dezember: Ideen aus ProphitBet, Ampel ohne Dauer-Rot.** Der Nutzer wollte nicht mehr fast jedes Spiel rot sehen und bat, Sinnvolles aus ProphitBet (MIT-Lizenz) zu übernehmen. Übernommen wurden die Kennzahlen, die Datenquelle für die Rückschau und Grafiken. Die Machine-Learning-Modelle, die RL-Agenten und die Desktop-Oberfläche wurden bewusst nicht übernommen: Sie bringen schwere Abhängigkeiten mit und passen nicht zur Analyse mit Claude und Gemini.

- `ampel.anzeige`: Anzeige-Stufen Value, knapp, kein Value, Rot (nur A/L), offen. Die Regeln und `ampel`/`code` bleiben unverändert. Neue Einstellung `regeln.knapp_ab_edge`, Standard 0.
- `rechnung.rps` und die Rangliste mit RPS, Skill (1 − Brier/Brier des Marktes) und MAPD.
- `wettsyndikat/historie.py`: CSV-Dateien von football-data.co.uk (`historie` in `selektoren.yaml`), Zwischenspeicher in `daten/historie`. Die laufende Saison wird höchstens alle 12 Stunden neu geladen. Danach Nachspielen ohne Blick in die Zukunft und Auswertung. API `GET /api/historie?liga=…&neu=…`.
- Das Ligaprofil steht im Datenpaket, aber nur aus dem Zwischenspeicher, die Analyse lädt nichts nach.
- Ergebnis am 14.12. (drei Spielzeiten, Schlussquoten als Markt): Das Modell allein liegt in allen fünf Ligen hinter dem Markt (Skill −3 % bis −8 %). Die Mischung mit 25 % Modell liegt fast gleichauf (−1 % bis +0,03 %). Auf dem Papier gab es nur in der Premier League (Mischung, Edge 0 bis 4 %) und in der 2. Bundesliga (Mischung, Edge ab 4 %) Gewinn. Das bestätigt die strenge Grün-Regel.
- Grafiken: Länderflaggen aus ProphitBet (`web/flaggen`, verkleinert, mit Lizenzhinweis), Ligaprofil-Balken, Kalibrierungsdiagramm (SVG) und Rendite-Balken je Mindest-Edge. Cache-Version `v=1215`.
- Neue Tests `tests/test_19_historie_ampel.py`.

**Dritter Nachtrag am 15. Dezember: laufender Kalender in der Übersicht.** Oben in der Seitenleiste der Übersicht steht ein Kalender mit heute in der Mitte, 15 Tagen davor und 15 danach (Wochenraster Mo–So). Er rückt jeden Tag von selbst weiter. Jeder Spieltag trägt die Flaggen der spielenden Länder und die Zahl der Spiele; der Tooltip nennt Ligen und Anzahl. Ein Klick auf einen geladenen Tag öffnet den Spieltag. Bei einem noch nicht geladenen Tag übernimmt der Klick nur das Datum ins Feld „Spieltag laden“, das Laden startet der Nutzer selbst.

- `FotMob.kalender(von, bis)` zählt die Spiele je Tag und Liga aus dem Saisonspielplan der Ligaseiten (abgesagte Spiele nicht, Ortszeit entscheidet).
- `App.kalender()` und `GET /api/kalender`: 30 Minuten Zwischenspeicher je Fenster, neuer Tag gleich neues Fenster. Ist FotMob nicht erreichbar, zeigt der Kalender die geladenen Spiele aus der Datenbank und nennt die fehlenden Ligen.
- Die Oberfläche holt den Kalender im Hintergrund, die Übersicht wartet nie darauf. Cache-Version `v=1218`.
- Neue Tests `tests/test_20_kalender.py`.

**Vierter Nachtrag am 15. Dezember: 13 Ideen umgesetzt (Punkte 1–4, 6–8, 13, 15–20 der Ideenliste).**

- **CLV je Stimme** (`auswertung.clv_stimmen`): je Stimme die Wette mit dem höchsten Edge zur Tipico-Quote, CLV gegen die faire Schlussquote und Anteil richtig vorhergesagter Marktbewegungen.
- **Elo** (`elo.py`): Wertung über alle geladenen Spielzeiten (K 22, Heimvorteil 60, Rücksetzen um ein Drittel zwischen Spielzeiten, Aufsteiger −60), geordnetes Logit für 1X2, Parameter je Saison nur aus früheren Spielen. Im Statistikmodell 50 % (am Saisonanfang mehr). Rückblick drei Spielzeiten: Brier in allen fünf Ligen besser als das Tormodell allein; 50 % schlug 35 % in vier von fünf Ligen. Sieben Vereinsnamen von football-data in `teams.yaml` ergänzt.
- **Gewichte je Liga**: `modell_gewicht_lernen` lernt zusätzlich je Liga ab `tipps.min_spiele_liga_gewicht` Spielen; `tipps.optionen(db, cfg, liga)`.
- **Belastung** (`FotMob.team`, `FotMob.belastung`): Ruhetage, Pflichtspiele der letzten 14 Tage und nächstes Spiel aus den Teamseiten (alle Wettbewerbe, ohne Testspiele); im Datenpaket und im Spieldetail.
- **Weitere Märkte** (`daten/referenzmaerkte.py`, `tipps.maerkte`, `tipps.doppelte_chancen`, `modell.handicap`): Über/Unter und Asiatisches Handicap mit Quoten aus football-data `fixtures.csv`, Doppelte Chance als Splitwette aus den Tipico-1X2-Quoten, beide treffen ohne Quote. Auswertung `maerkte_auswertung` auf dem Papier. Historischer Check um Über/Unter ergänzt: Skill −4 % bis −7 %, Rendite negativ.
- **Mehrere Tage laden** (`App.spieltage_laden`, `POST /api/spieltage/laden`): „Wochenende laden“ Fr–Mo, spielfreie Tage laut Kalender werden übersprungen, höchstens zehn Tage.
- **Teamseite** (`#/team/<Name>`, `GET /api/team`): Tabelle und Form (FotMob), Elo-Rang, Belastung, alle Spiele mit Tipp und Ampel, Trefferquote und Abweichung unseres Konsenses vom Markt.
- **Verlauf im Spieldetail** (`App.verlauf`): Konsens je Runde als Balken, faire Marktwahrscheinlichkeit und Tipico (1/Quote) als Linien über die Zeit.
- **Tipico-Selbsttest** (`TipicoAusfuehrung.selbsttest`, `POST /api/tipico/selbsttest`): je Liga Seite, verlinkte Spiele, Spielsuche und 3-Weg-Markt eines anstehenden Spiels; nur lesen, unter derselben Sperre wie Wetten.
- **Tagesbericht** (`GET /api/tagesbericht`): heute geplante Spiele je Liga, gestrige Tipps, Wetten und Papier-Kombis, KI-Läufe und Warnungen (unklare Wetten, Limits, Sicherung, Selbsttest, Chrome).
- **Datenbank-Sicherung** (`sicherung.py`): täglich per SQLite-Backup-API nach `daten/sicherungen`, 14 Tage, manuell anlegen und mit Bestätigung zurückspielen (vorher automatische Sicherung des aktuellen Stands).
- **KI-Laufzeit** (`auswertung.ki_laufzeit`): Läufe, Dauer, Fehler und Limit-Treffer je Modell, Liga und Tag.
- **Frühquoten** (`fruehquoten.py`, Nachtrag am Abend): Spielplan der nächsten `tage_voraus` Tage ohne Analyse laden (`spieltag_laden(…, anzeigen=False)`, nur Tage mit Spielen), Referenz alle 12 h, Tipico ab 36 h vor Anpfiff alle 12 h, eine Abfrage zur Zeit mit Pause, nicht während Analysen oder Wetten. `bewegung_pruefen` markiert ab 4 Pp Bewegung der fairen Wahrscheinlichkeit (Protokoll, Spieltag, Spieldetail, Tagesbericht), auch nach dem stündlichen Quotenverlauf. Auswertung `bester_zeitpunkt` (CLV je Zeitfenster für Tipico und Referenz, Bewegung bis Anpfiff). Der Rückfall auf gespeicherte Quoten in `quoten_lesen` gilt nur noch für manuelle oder höchstens drei Stunden alte Quoten. Cache-Version `v=1220`, Tests `tests/test_22_fruehquoten.py` (8 Tests).
- Tägliche Pflege im Zeitplan (`App.taegliche_pflege`): Sicherung und Auffrischen der Spielzeiten im Hintergrund. Schalter unter `zusatzdaten` (in Tests aus). Cache-Version `v=1219`. Neue Tests `tests/test_21_fortschritt.py` (20 Tests).

## 5. Für die Übernahme im Betrieb

- **Start und Logins.** `installieren.bat` richtet Python-Umgebung und Node-Brücke ein. Claude Code und Antigravity brauchen ihre lokalen Logins. `chrome_starten.bat` richtet das separate Chrome-Profil ein. Dann `start.bat` aufrufen oder `.\.venv\Scripts\pythonw.exe -B -m wettsyndikat.betrieb --ohne-browser` verwenden. Die Überwachung startet den Server nach einem Fehlercode bis zu dreimal neu. NOT-AUS beendet die Überwachung. Die Diagnose liegt unter `daten/betrieb.log`.
- **Automatische Vorbereitung.** `vorbereitung.aktiv` ist eingeschaltet, `autopilot.aktiv` ausgeschaltet, `probelauf` eingeschaltet. Die App lädt den Tag, prüft die Verbindungen, startet ausgewählte Analysen und wiederholt fehlgeschlagene Analysen begrenzt. Ein abgeschlossener grüner Tipp mit beiden nach der Aufstellung abgerufenen Quoten erscheint einmal als lokaler Entwurf. Die Vorbereitung führt keine Bestätigung aus. Unveränderte automatische Entwürfe verfallen an der harten Vorfrist. Der Windows-Autostart ist eine separate Option.
- **Konfiguration und Zeitgrenzen.** `config/einstellungen.yaml` ist die Quelle für Werte und Schalter, `config/prompts.yaml` enthält die Laufzeitprompts, `config/selektoren.yaml` die Web-Erkennung und `config/teams.yaml` die Namenszuordnung. Die Arbeitskopie verwendet 1 € Standardeinsatz, höchstens 2 € je Wette, 8 € maximalen Tageseinsatz, 6 € Tages- und 15 € Wochenverlustlimit. Der geforderte Mindest-Edge beträgt regulär 4 % und beim Kaltstart 6 %. Das geplante Wettfenster endet 5 Minuten vor Anpfiff. Die allgemeine harte Vorfrist beträgt 2 Minuten.
- **Quoten, Ampel und Datenblock.** Die App ermittelt faire Wahrscheinlichkeiten aus der Referenzquote und den Edge aus Konsens und Tipico-Quote. Die Ampel zeigt ausschlaggebende Regeln E/R/S/G/Q/A/L, darunter R für beide Modelle über dem fairen Markt, A für vollständige Analyse mit offiziellen Aufstellungen und L für die Sperren. Runde 3 liefert einen vorläufigen Konsens. Der Datenblock muss Modell, Runde und Paarung treffen und je drei plausible Wahrscheinlichkeiten liefern. Ein ungültiger Block wird einmal nachgefragt. Beim Kaltstart werden 1+4 und 2+3 zusammengefasst. Ein später notwendiges Update wartet auf die offiziellen Startelfen.
- **Unterbrechung einer Wette.** `vorbereitung` bezeichnet den Zustand vor dem Klick. `uebermittlung` wird vor dem Klick in SQLite gespeichert. Ein danach offener Ausgang bleibt `unklar` und sperrt das Spiel. Der Nachweis erfolgt über dieselbe Wett-ID in „Meine Wetten“ oder eine bewusste manuelle Klärung. Ein Treffer allein über Teamnamen bleibt `unklar`. Für einen regulären Neustart den Dienst beenden und neu starten. NOT-AUS ist die unmittelbare Unterbrechung mit der konfigurierten Abschaltwirkung.
- **Daten und Diagnose.** `daten/wettsyndikat.sqlite` speichert Spiele, Quoten, Runden, Bewertungen, Wettstatus und Protokoll. `daten/wettsyndikat.log`, `daten/bruecke.log` und `daten/screenshots/` helfen bei der Prüfung. Das Quellpaket `wettsyndikat/daten/` kommt aus Git. Bei einer Seitenänderung zuerst die markierte Quelle, Quote, Paarung und Zeit prüfen, danach die betreffenden Selektoren. Die konkreten Module und Prüfkommandos stehen im [Projektprompt](prompt.md).

## 6. Was geprüft ist und was offen bleibt

| Prüfung | Ergebnis und Grenze |
| --- | --- |
| Historische Abnahme | Für `61675a3` wurden in der damaligen Projektmeldung 115 bestandene Tests mit simulierten Platzierungen gemeldet. Der spätere Testbericht vom 6. Dezember nennt 138 bestandene automatische Tests und dokumentiert lesende Live-Abrufe aus FotMob, Oddsportal und Tipico sowie einen erfolgreichen eingeloggten Tipico-Probelauf. |
| Letzter vollständiger Testlauf | Am 12. Dezember **163 Tests bestanden**, danach wurden zusätzliche Randfälle und die Spielsuche separat geprüft. Den genauen Umfang dokumentiert der [Testbericht](TESTBERICHT.md). Platzierungen erfolgen nur auf nachgebauten Testseiten. |
| Lokale Modelle und Migration | Beide aktuellen Modelle haben reale Aufträge beantwortet. Die Live-Protokolle zeigen für Runde 2 das Schema `kritik`. Alle 16 neuen Revisionen sind fertig. |
| Echtbetrieb bei Tipico | Offen ist die Live-Bestätigung des aktuellen Wettzeilenformats und des Nachweises mit sichtbarer Wett-ID nach einer echten Platzierung. Läuft eine Bestätigung ohne ID herein, bleibt der Status offen und das Spiel gesperrt. Platzieren und Bestätigen liegen beim Nutzer. |
| Nächster Betriebsschritt | Tipico im App-Chrome anmelden und beim jeweiligen Spiel die offiziellen Startelfen abwarten. Für die Übergabe aus einem frischen Klon den übergebenen lokalen Quellstand und bei Bedarf die zugehörige Datenbank verwenden. |

Letzter vollständiger Testbefehl aus dem Projektordner.

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider
```

Bei der nächsten Fortschreibung Datum, betroffenen Commit oder lokalen Stand, beobachteten Fehler, Änderung und Prüfergebnis festhalten. Den Betriebsstand mit Uhrzeit aktualisieren, sobald Aufstellungen, Modellkonfiguration oder Tipico-Sitzung sich ändern.
