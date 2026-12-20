# Testbericht – Wettsyndikat

## Lokale Erweiterung am 12. Dezember 2026

- **xG-Form aus open-matchday (20. Dezember):** `tests/test_25_xg_form.py` (7 Tests) prüft das Einlesen der CSV mit Lücken, die letzten fünf Ligaspiele vor dem Anpfifftag (spätere und gleichtägige Spiele zählen nicht), Schnitte, Tore minus xG und die Einordnung, den Text im Datenpaket, die unscharfe Zuordnung (Racing Santander → „R. Racing Club“), eine unbekannte Liga, dass eine nicht erreichbare Quelle die Analyse nicht aufhält, und dass die Analyse den Abschnitt nur bei eingeschaltetem Schalter holt. Live und nur lesend mit den echten Dateien: alle 32 kommenden Spiele der fünf Ligen zugeordnet; Beispiel Fiorentina (5 Tore bei 9,7 xG, also −4,7). Vollständiger Lauf: **330 Tests bestanden** (13 Minuten 8 Sekunden). Nachtrag „läuft von selbst, ruft selten ab“: weitere Tests prüfen, dass je Liga nur einmal pro Spieltag abgerufen wird (drei Stunden vor dem ersten Anpfiff; vorher und danach den ganzen Tag kein Abruf, auch nicht nach einem Neustart dank gespeicherter Kopie; nächster Spieltag wieder einmal), dass ein fehlgeschlagener Abruf erst nach 30 Minuten wiederholt wird, dass der Zeitplan nur die fällige Liga lädt, das Auffüllen mit der Vorsaison zu Saisonbeginn und die Vorsaison, solange die neue Saisondatei fehlt (Juli). Live mit echten Daten in einem Testordner: fünf Abrufe für die fünf Ligen des 20. Dezember, danach für alle Spiele des Tages keiner mehr. Vollständiger Lauf: **335 Tests bestanden** (13 Minuten 9 Sekunden).
- **Keine Tipico-Dauerschleife bei fehlender Referenzquote (20. Dezember):** `tests/test_12_autopilot.py` prüft, dass der Autopilot ein Spiel im Status „warte_quote“ zehn Minuten lang bei keinem Takt neu startet, nach 15 Minuten genau einmal und danach erst wieder nach weiteren 15 Minuten. Live geprüft: Die Oddsportal-Seiten aller fünf Ligen enthalten keinen Teamnamen mehr, den die Zuordnung nicht kennt („Dep. A Coruna“ und „Malaga“ ergänzt). Vollständiger Lauf: **336 Tests bestanden** (13 Minuten 9 Sekunden).
- **FotMob als Hauptquelle (19. Dezember, abends):** `tests/test_5_ablauf.py` prüft jetzt: Kicker bleibt erste Quelle der voraussichtlichen Startelf (auch wenn FotMob eine Prognose hat), ohne Kicker springt FotMob ein (Prognose bzw. „letzte Startelf“), und die FotMob-Spielerbewertungen (Ø Saisonnote, beste/schwächste Spieler, Marktwert, Saisonnote der Verletzten) stehen im Datenpaket – auch wenn die Elf von Kicker kommt. Live mit echten FotMob-Daten (Fiorentina – Bologna) geprüft. Vollständiger Lauf: **321 Tests bestanden** (13 Minuten 8 Sekunden).
- **Nur Papier (19. Dezember, abends):** `tests/test_24_nur_papier.py` (4 Tests) prüft bei ausgeschalteter Tipico-Ausführung: Der Autopilot legt einen Papier-Tipp mit der Tipico-Quote an und gibt nichts an Tipico, der Tipp zählt in der Probelauf-Wertung, eine Wette öffnet Tipico gar nicht, und Status, Tagesbericht und Zeitplan zeigen bzw. planen keine Anmeldung. Vollständiger Lauf: **318 Tests bestanden** (13 Minuten 9 Sekunden).
- **Zehn Verbesserungen (19. Dezember):** `tests/test_23_zehn_ideen.py` (20 Tests) prüft Quoten ab 10 ohne Nachkommastellen, die Vereinskürzel (Sunderland AFC, CF Getafe, UD Levante …), unscharfe Namen samt Paarung und gelernter Schreibweise, die Fremd-Auswahl ohne Fehlalarm bei „Espanyol Barcelona“, dass der Suchbegriff „Liverpool“ keine Adresssperre auslöst, den Hinweis „Deine 30-Tage Übersicht“, Dämpfung und Regel U (Unentschieden ohne Modell rot, mit Modell und Elo bestätigt, roher Konsens bleibt), die Markt-Torerwartung (trifft 1X2 und Über/Unter auf 0,5 Prozentpunkte), die Probelauf-Wertung ohne Wettschein, die Ampel-Prüfung je Regel und Veto, den Quotenverlauf, Nachbetrachtung und Rückblick sowie die Anmeldeprüfung je Anstoßzeit. Live und nur lesend im Wettsyndikat-Chrome: Sunderland – Crystal Palace, Brighton – Ipswich, Arsenal – Man United, Getafe – Levante und Deportivo – Real Madrid (1 = 12,00) wurden gefunden, die gestern alle scheiterten. Der Oberflächentest schlug zeitweise auch ohne diese Änderungen fehl (veraltete Darstellung überschrieb nach schnellem Ansichtswechsel die neue Seite); behoben, danach sechsmal in Folge bestanden. Vollständiger Lauf: **314 Tests bestanden** (13 Minuten 12 Sekunden).
- **Frühquoten im Hintergrund (15. Dezember, spät):** Frühquoten öffnen ihre Tabs jetzt im Hintergrund. Live im Wettsyndikat-Chrome geprüft: Der Hintergrund-Tab wird angelegt und über seine Chrome-Kennung zugeordnet, die Oddsportal-Quote (Cottbus – Kiel, 3,10 / 3,80 / 1,95) kam darin in 5 Sekunden. `document.visibilityState` meldet in diesem Chrome für alle Tabs „visible“ und taugt deshalb nicht als Nachweis; ob das Fenster ruhig bleibt, bestätigt der Nutzer. Vollständiger Lauf: **294 Tests bestanden** (12 Minuten 45 Sekunden).
- **Frühquoten (15. Dezember, abends):** `tests/test_22_fruehquoten.py` (8 Tests) prüft fällige Abfragen (Referenz ab sieben Tagen, Tipico erst ab 36 Stunden, keine analysierten oder zu knappen Spiele, Pause nach drei Fehlversuchen), das Speichern als Frühquote mit Markierung starker Bewegungen (nur einmal je Stufe, kleine Bewegungen ohne Markierung), Spieltag und Tagesbericht mit der Markierung, das Vorausladen nur an Spieltagen ohne Wechsel der Anzeige, den Takt (wartet auf Chrome und Pause), dass alte Frühquoten nie als aktuelle Quote in eine Analyse rutschen (manuelle Quoten schon) und die Auswertung „Bester Zeitpunkt“. Ein erster voller Lauf brach mit 41 Fehlern ab, weil ein neuer Test die Chrome-Eigenschaft `verbunden` für alle folgenden Tests entfernt hatte; der Test setzt sie jetzt sauber zurück. Danach vollständiger Lauf: **294 Tests bestanden** (12 Minuten 42 Sekunden). Oberfläche (Einstellungskarte, Auswertungskarte 14, Markierung) mit Beispieldaten ohne Konsolenfehler geprüft.
- **13 Ideen (15. Dezember):** `tests/test_21_fortschritt.py` (20 Tests) prüft Elo (Wahrscheinlichkeiten, Anpassung, mehrere Spielzeiten ohne Blick in die Zukunft, Aufsteiger, Zwischenspeicher), Historischen Check mit Elo und Über/Unter, Tormodell mit Elo und Datenpaket (Elo, Belastung, weitere Märkte), Asiatisches Handicap (Summen, Viertel- und halbe Linien), Märkte mit Referenzquote, Doppelte Chance als Splitwette, football-data `fixtures.csv` (Zuordnung, anderer Tag, offline), Belastung aus der Teamseite, CLV je Stimme, Papier-Auswertung der Märkte inklusive halb gewonnenem Handicap, Gewichte je Liga, KI-Laufzeit, Sicherung (täglich, Aufräumen, Wiederherstellen, Schutz vor fremden Pfaden), Verlauf, Teamseite, Tagesbericht, mehrere Tage laden und Tipico-Selbsttest. Vollständiger Lauf: **285 bestanden, 1 fehlgeschlagen** (12 Minuten 42 Sekunden). Der Fehlschlag war ein Testseiteneffekt: Andere Tests hatten im gemeinsamen Testordner schon eine Sicherung angelegt. Der Test nutzt jetzt einen eigenen Ordner; danach bestanden test_18 bis test_21 (**73 Tests**). Die Oberfläche (Tagesbericht, Verlauf, Stärke und Belastung, Märkte, Teamseite mit echter FotMob-Tabelle, Auswertungskarten, Einstellungen mit Selbsttest und Sicherung) wurde mit Beispieldaten in 1440 px ohne Konsolenfehler geprüft; Sichern, Zurückspielen mit Bestätigung und das Speichern der neuen Einstellungen liefen über die API der Vorschau. Danach lief der Tipico-Selbsttest in der echten App gegen tipico.de: Alle fünf Ligen bestanden (Seite, Spielsuche und 3-Weg-Markt, z. B. Bayern – Bremen 1,30 / 6,50 / 7,50; Sevilla – Racing Santander 1,47 / 4,90 / 5,70).
- **Laufender Kalender (15. Dezember):** `tests/test_20_kalender.py` (5 Tests) prüft das Zählen je Tag und Liga aus dem FotMob-Spielplan (abgesagte Spiele nicht, Ortszeit entscheidet), heute in der Mitte von 31 Tagen, das tägliche Weiterrücken samt Zwischenspeicher, geladene Spiele und den Ersatz aus der Datenbank, wenn FotMob nicht erreichbar ist. Vollständiger Lauf: **266 Tests bestanden** (12 Minuten 40 Sekunden). Die Oberfläche wurde mit echtem FotMob-Spielplan und Beispieldaten in 1440 und 1024 px (hell und dunkel) sowie 375 px geprüft; Klick auf einen geladenen Tag öffnet den Spieltag, auf einen anderen setzt er das Ladedatum.
- **Ideen aus ProphitBet, Ampel-Anzeige:** `tests/test_19_historie_ampel.py` (18 Tests) prüft:
  - RPS an Grenzfällen und Rangliste mit Skill und MAPD;
  - alle Anzeige-Stufen der Ampel samt Knapp-Schwelle;
  - Saison-Kürzel und CSV-Lesen (BOM, Pinnacle-Schlussquote vor Bet365);
  - Zwischenspeicher (abgeschlossene Saisons einmal, laufende nach 12 Stunden, offline aus dem Speicher);
  - Nachspielen ohne Blick in die Zukunft, Rendite je Mindest-Edge, Kalibrierung;
  - Ligaprofil im Datenpaket erst ab 100 Spielen, API `/api/historie`.

  Mit echten Daten von football-data.co.uk wurde der Check für alle fünf Ligen gerechnet (je etwa 1 Sekunde). Die Oberfläche wurde mit Beispieldaten im Browser geprüft.
- **Premier League, Serie A, LaLiga:** `tests/test_18_ligen.py` (30 Tests) prüft, dass alle fünf Ligen bei FotMob, Oddsportal, Kicker und Tipico eingetragen sind, dass keine Vereinsnamen doppelt vergeben sind, die Zuordnung deutscher, englischer und Landesschreibweisen, Derbys mit gemeinsamem Städtenamen (Heim und Gast eindeutig) und die Liga-Prüfung auf der Tipico-Spielseite für die neuen Ligen. Vollständiger Lauf: **243 Tests bestanden** (12½ Minuten); mit test_19 später **261 Tests bestanden**. Die Oberfläche (Liga-Kürzel, Filter, Sammelauswahl, kompakte Zeilen und Tippkarten) wurde mit 16 Beispielspielen aus allen fünf Ligen in 1440, 1024 und 375 px Breite geprüft, ohne Konsolenfehler.
- **Statistikmodell, Papier-Kombis, Tipp-Auswertung:** `tests/test_17_modell_kombibuch.py` (14 Tests) prüft das Poissonmodell (Summen, Favorit, xG-Anteil, Abschnitt im Datenpaket), den gemischten Prognose-Tipp mit Stimmen, Signal, Gründen, Märkten, Ausweichtipp und Einsatzvorschlag, den Quotentrend, die Systemwette 2 aus 3, das Einfrieren und Abrechnen von Papier-Kombis, die Trefferquote je Stufe, die Rangliste, das gelernte Modellgewicht sowie den Weg durch die App bis zum Wettzettel. Vollständiger Lauf: **213 Tests bestanden** (12 Minuten). Nach zwei kleinen Nachbesserungen (Schwelle des Uneinigkeits-Signals, Texte und Abstände in der Oberfläche) bestanden `test_16` und `test_17` erneut. Die Oberfläche wurde mit Beispieldaten auf einer separaten Vorschau (Port 8799) im Browser geprüft, ohne Konsolenfehler.
- **Tipps & Kombis:** `tests/test_16_tipps.py` prüft Prognose-Tipp ohne Value, Rückfall auf Runde 1, Value-Markierung, Kombi-Rechnung (Produkt von Quote und Trefferchance, kein Spiel doppelt, Mini-Quoten unter 1,15 ausgeschlossen) sowie API und Prognose-Tipp auf dem Wettzettel (Mindestquote Tipico minus 2 %). Der Lauf ohne die Chrome-Simulationen (`test_7`, `test_8`, `test_9`) bestand mit **154 Tests**. Die Tipico-Ausführung wurde dafür nicht verändert.

- **163 Tests bestanden** im vollständigen Lauf vor den letzten Ergänzungen. Die Warnungen betrafen Starlettes TestClient und das Schließen von Windows-Prozesstransporten.
- **126 Tests bestanden** bei der anschließenden Prüfung ohne die Module für Tipico- und Chat-Simulationen. Die UI-Tests prüften zusätzlich die mobile Übersicht und die Rückkehr nach einer unterbrochenen Statusverbindung. Die Zeitstempel im simulierten Spiel und in der Testdatenbank verwenden dieselbe Testuhr.
- **28 Tests bestanden** nach dem Ergänzen der Tipico-Teamseite als Ersatzweg. Darin enthalten sind fünf neue Tests zur Spielsuche, unter anderem falsche Liga, zweite Mannschaft, fremde Seite und mehrere Treffer. Der Testbestand umfasst aktuell 175 Tests. Die Teilläufe überschneiden sich.
- Im laufenden System wurden zwei Serverneustarts, ein Doppelstart, die Wiederverbindung einer geöffneten Seite und die aktuellen Quoten beider Anbieter für 15 Spiele geprüft. Der Zeitplan startete die Aufstellungsprüfung am 12. Dezember um 12:15 Uhr selbstständig. Bei Braunschweig–Karlsruhe wartete die App nach einer einzelnen Heimelf bis zur zweiten Abfrage um 12:18 Uhr. Um 12:19 Uhr lagen für alle drei 13-Uhr-Spiele je 22 offizielle Kicker-Starter und zwei gültige Antworten für Runde 4 vor. Alle drei Ampeln waren rot. Es wurde kein Wettauftrag an Tipico gesendet.

## Stand zur GitHub-Übergabe am 12. Dezember 2026

- **151 Tests bestanden** im vollständigen Lauf vom 11. Dezember. Die abschließende gezielte Prüfung der betroffenen Module bestand mit **44 Tests**. Der vollständige Lauf meldete Warnungen zur Starlette-Schnittstelle und zur Windows-Transportbereinigung.
- **79 Tests bestanden** beim erneuten gezielten Lauf vor der Veröffentlichung am 12. Dezember. Zusätzlich wurden JavaScript-Syntax, Node-Paketmanifest und Lockdatei sowie die lokalen Dokumentationslinks geprüft.
- **Live verifiziert.** Alle 15 Wochenendpartien erhielten vollständige Kicker-Vorschauen. Die Neuberechnung mit Claude und Gemini lieferte 90 gültige Modellantworten bis Runde 3. Die Bestätigung offizieller Aufstellungen über Kicker wurde an echten Spielseiten beider Ligen geprüft. Im Zeitplantest blieben voraussichtliche Startelfen im Wartestatus.
- **Hintergrundbetrieb.** Eine getrennte Chrome-Verbindung wurde im Test beim nächsten Abruf wieder aufgebaut. Nach dem Neustart waren Zeitplan und KI-Brücke aktiv. Windows bestätigte den Schutz vor automatischem Standby während der App-Laufzeit.
- Die Prüfung eines echten Tipico-Platzierungsklicks mit nachfolgender sichtbarer Wett-ID steht weiterhin aus. Die Platzierungsszenarien der Tests verwenden nachgebaute Tipico-Seiten.

[Fortschritt und Übergabe](FORTSCHRITT.md)

## Historische Abnahme der Version 1.0 vom 6. Dezember

**Datum:** 06.12.2026 · **Umgebung:** Windows 11, Python 3.12, Google Chrome (headless für die Tests) · **Ergebnis:** **138 von 138 automatischen Tests bestanden** (Laufzeit ca. 12 Minuten, `tests_starten.bat`).

Die Abnahmetests 1–5 laufen automatisch. Abnahmetest 4 lief zusätzlich live gegen die echten Seiten FotMob, Oddsportal und Tipico, allerdings ohne Login. Zwei Punkte kann nur der Nutzer selbst abschließen, weil sie seine eingeloggten Konten brauchen: den Probelauf mit eingeloggtem Tipico-Konto (Teil von Test 4) und die erste echte Wette (Test 6). Sie sind unten als **offen** markiert.

| Nr. | Abnahmetest (Abschnitt 9.3) | Status |
|---|---|---|
| 1 | Rechnung | ✅ bestanden |
| 2 | Datenblock | ✅ bestanden |
| 3 | Sperren | ✅ bestanden |
| 4 | Probelauf | ✅ automatisch und live ohne Login bestanden · ⏳ mit eingeloggtem Konto durch den Nutzer offen |
| 5 | NOT-AUS | ✅ bestanden |
| 6 | Erste echte Wette (1 €, vom Nutzer begleitet) | ⏳ offen – nur durch den Nutzer möglich |

---

## 1 · Rechnung – ✅ bestanden

Alle Beispiele aus dem Bauauftrag werden exakt nachgerechnet (`tests/test_1_rechnung.py`, 8 Tests):

| Beispiel | Erwartet | Ergebnis der App |
|---|---|---|
| Marge, Quoten 2,10 / 3,40 / 3,60 | roh 47,6 / 29,4 / 27,8 %, Summe 104,8 % | 47,6 / 29,4 / 27,8 %, 104,8 % ✓ |
| Faire Wahrscheinlichkeit | 45,4 / 28,1 / 26,5 % | 45,4 / 28,1 / 26,5 % ✓ |
| Konsens (je 1/3, gewichtet) | gewichtetes Mittel | ✓ |
| Edge 49 % × 2,15 − 1 | 5,4 % | 5,4 % ✓ |
| Mindestquote 1,04 / 0,49 | 2,13 (immer aufrunden) | 2,13 ✓ |
| CLV 2,20 / 2,05 − 1 | 7,3 % | 7,3 % ✓ |
| Brier-Score, Gewichte ∝ 1/Brier | Summe 1 | ✓ |

Beim Testen gefunden und behoben: Durch Gleitkomma-Rundung wurde 5,35 % zuerst als „5,3 %“ angezeigt. Die Anzeige rundet jetzt kaufmännisch korrekt.

## 2 · Datenblock – ✅ bestanden

`tests/test_2_datenblock.py` (12 Tests) und `tests/test_5_ablauf.py`:

- Gültige Blöcke werden gelesen, auch im Codeblock, mit Text davor und mit Komma-Dezimalzahlen. Bei mehreren Blöcken zählt der letzte.
- Diese absichtlich fehlerhaften Antworten werden erkannt: Summe ≠ 100 (Toleranz 0,5), Anpassung über 4 Prozentpunkte, Ausgang mehr als 8 Prozentpunkte vom fairen Markt, fehlende START/ENDE-Zeilen, kaputtes JSON, falsches Modell, falsche Runde und ungültige Werte für ausgang, eingepreist, sicherheit und tendenz.
- **Nachfrage:** Bei einem ungültigen Block fragt die App genau einmal „Gib nur den Datenblock erneut aus, im vorgegebenen Format.“ Kommt dann ein gültiger Block, ist die Runde in Ordnung. Bleibt er ungültig, gilt die Runde als fehlgeschlagen, die Ampel zeigt Rot (A) „Modell fehlt“, und Runde 2 wird gar nicht erst gestartet.

## 3 · Sperren – ✅ bestanden

`tests/test_3_sperren.py` (9 Tests), zusätzlich über die Oberfläche und API (`test_10`) sowie bei der Ausführung (`test_7`):

| Versuch | Ergebnis |
|---|---|
| Einsatz 2,01 € (Maximum 2,00 €) | verweigert ✓ (2,00 € erlaubt) |
| Tageseinsatz würde 8,10 € bzw. 8,50 € erreichen (Maximum 8 €) | verweigert ✓ |
| Zweimal dasselbe Spiel (nacheinander, in einer Bestätigung, im Wettzettel) | verweigert ✓ |
| Spiel mit „unklarer“ Wette | gesperrt ✓ |
| Tagesverlustlimit erreicht | verweigert ✓ |
| Anpfiff in weniger als 5 Minuten | verweigert ✓ |
| Unsinn (0 €, negativ, Bruchteile von Cent, Tipp „Heim“, Mindestquote 1,00) | verweigert ✓ |
| Einsatz von 5 € direkt in die Datenbank geschrieben, dann ausgeführt | bei der Ausführung verweigert, Tipico wird gar nicht geöffnet ✓ |
| Echte Wette, obwohl der Probelauf eingeschaltet ist | verweigert ✓ |

## 4 · Probelauf – ✅ automatisch und live (ohne Login) bestanden · ⏳ eingeloggt offen

**Automatisch** (`tests/test_9_spieltag_probelauf.py`): Ein kompletter Spieltag läuft durch die ganze App. Spieltag laden (2 Spiele) → Datenpaket → Runden 1–3 → Aufstellungen → Runde 4 → Ampel Grün → Wettzettel → Bestätigung mit Probelauf → Ausführung gegen eine nachgebaute Tipico-Seite im echten Chrome. Ergebnis: Beide Wettscheine wurden ausgefüllt und geprüft, **nichts wurde platziert**, die Screenshots liegen vor. Logbuch und CSV enthalten beide Spiele, der Tageseinsatz bleibt bei 0 €.

Weitere Fälle gegen die nachgebaute Tipico-Seite (`tests/test_7_tipico.py`, 17 Tests):

| Fall | Ergebnis |
|---|---|
| Probelauf | Wettschein ausgefüllt, kein Klick auf „Wette platzieren“, Wettschein geleert ✓ |
| Echte Wette (nachgebaut) | platziert, Wett-ID gelesen, in „Meine Wetten“ gegengeprüft ✓ |
| Tipp X | richtiger Knopf gewählt ✓ |
| Quote unter der Mindestquote | nicht gesetzt, „Quote gefallen“ ✓ |
| Quotenänderung beim Platzieren ≥ bzw. < Mindestquote | angenommen bzw. abgelehnt ✓ |
| Captcha, Anweisungstext auf der Seite, unbekannter Dialog, Passwortfeld | sofort abgebrochen, Screenshot ✓ |
| Nicht eingeloggt | „Bitte bei tipico.de neu einloggen“ ✓ |
| Nur zweite Mannschaft (II) in der Liste, falsche Anstoßzeit | nicht gesetzt ✓ |
| Wettsteuer auf dem Wettschein | Abbruch ✓ |

**Live auf den echten Seiten (06.12.2026, nur lesend, ohne Login):**

| Prüfung | Ergebnis |
|---|---|
| FotMob: Spieltag laden | 5 Spiele der 1. und 2. Bundesliga mit Anpfiff ✓ |
| FotMob: Datenpaket | Tabelle, Form, xG/xGA, Heim/Auswärts, Verletzte, offizielle Aufstellung (`standard`) und Ergebnis eines beendeten Spiels ✓ |
| Oddsportal: Spiel finden und Referenzquote lesen | Schalke – Dortmund: 5,00 / 4,20 / 1,62 ✓ (Pinnacle wird in der deutschen Ansicht nicht angezeigt; der nächste Anbieter der Liste wird genutzt und im Datenpaket genannt) |
| Tipico: Liga-Seite → Spiel → Spielkopf (Teams, „17:30 heute“, Bundesliga) | ✓ |
| Tipico: 1X2-Markt („Tipp“) | 3,30 / 4,10 / 1,97 ✓ |
| Tipico: Wettschein anonym | genau 1 Auswahl, Einsatz von vorbelegten 5 € auf 1,50 € korrigiert, Kontrolle (Quote 1,97, möglicher Gewinn 2,96 €) ✓, danach geleert ✓ |
| Tipico: Cookie-Hinweis | optionale Cookies abgelehnt (nur notwendige) ✓ |

Diese Live-Prüfung hat sechs echte Unterschiede zur Annahme aufgedeckt. Alle sind behoben und in `config/selektoren.yaml` eingetragen: Der Markt heißt „Tipp“; der Wettschein hat `data-testid="betslip"`; das Einsatzfeld heißt `stake-per-way` und ist mit 5 € vorbelegt; der Leeren-Knopf ist ein Symbol mit Rückfrage „Alle entfernen“; Oddsportal-Spiele liegen unter `/h2h/…/#ID`; der Spielkopf steht in `<main>`.

**Stand 06.12.2026:** Tipico-Login und Kontostand wurden im eingeloggten Chrome erfolgreich gelesen. **Davor, 15:00:** Der Wettsyndikat-Chrome läuft und ist mit der App verbunden (CDP ok, FotMob ok). Die Login-Erkennung meldet für Claude, ChatGPT, Gemini und Tipico korrekt „nicht eingeloggt“ (in den Tabs nachgesehen). **⏳ Offen, nach dem Einloggen im ersten Probelauf mit eingeloggtem Chrome zu prüfen** (ohne Login zeigt Tipico diese Elemente nicht an):
1. Kontostand-Anzeige auf dem Start-Bildschirm (`tipico.kontostand`)
2. Knopf „Wette platzieren“ (`tipico.platzieren_knopf`): sichtbar auf dem Screenshot „Wettschein vor dem Klick“?
3. Link „Meine Wetten“ (`tipico.meine_wetten_link`)
4. Chat-Seiten Claude, ChatGPT und Gemini: Einstellungen → Seiten-Diagnose → Eingabefeld und Modellname grün? Danach eine Analyse eines Spiels vollständig durchlaufen lassen.

Ist ein Element nicht zu finden, bricht die App ab, statt etwas Falsches zu tun. Die Anpassung erklärt die Anleitung in Abschnitt 11.

## 5 · NOT-AUS – ✅ bestanden

| Fall | Ergebnis |
|---|---|
| Während einer laufenden Analyse (2 Spiele, 6 Modell-Anfragen) | beide Analysen sofort gestoppt, Status „abgebrochen“, Runden „abgebrochen“; solange NOT-AUS aktiv ist, startet nichts Neues; nach „Freigeben“ wieder möglich ✓ (`test_6`) |
| Während des Ausfüllens des Wettscheins | Ausführung stoppt, **nichts gesetzt**, alle App-Tabs geschlossen ✓ (`test_7`) |
| Laufende Wett-Aufgabe abbrechen | Aufgabe abgebrochen, Status „nicht platziert – NOT-AUS“, Tab geschlossen ✓ (`test_7`) |
| Über die Oberfläche | Knopf auf jedem Bildschirm, rotes Band „NOT-AUS aktiv“, API antwortet mit „gesperrt“ ✓ (`test_10`) |

## 6 · Erste echte Wette – ⏳ offen (nur durch den Nutzer)

Eine einzige Wette mit 1 €, vom Nutzer begleitet. Ablauf: [README, Abschnitt 9](README.md#9-probelauf-ausschalten-und-erste-echte-wette). Vorher muss der Probelauf aus Test 4 an einem echten Spieltag mit eingeloggtem Konto fehlerfrei gelaufen sein.

---

## KI-Anbindung über lokale Logins (Umbau nach Taktwerk-Muster) – ✅

Die Analysten laufen nicht mehr über die Chat-Webseiten, sondern über die lokale KI-Brücke (`bridge/`, Node.js): Claude über das Claude Agent SDK (Claude-Code-Login), ChatGPT über Codex (ChatGPT-Login), Gemini über die Antigravity-CLI (Google-Login). Es gibt keinen API-Schlüssel, keine Werkzeuge und keine Websuche, die Antworten sind schema-geprüftes JSON. Die Referenzordner (`D:\Python\overkill\apps\taktwerk`, `…\intraday`) wurden nur gelesen, nicht verändert.

**Automatisch** (`tests/test_11_ki_bruecke.py`, 10 Tests, gegen eine nachgebaute Brücke mit demselben Protokoll): Status je Anbieter; Analyse wird zum gültigen Datenblock; Modell, Stufe, Zeitlimit und System-Prompt werden übergeben; Kritikrunde mit Verlauf der eigenen früheren Runden; Claude-Ersatzmodell; Nachfrage nutzt das Analyse-Schema; Fehler werden richtig eingeordnet (Zeitlimit, Kontingent, Login, Schema); NOT-AUS bricht den Auftrag ab und trennt die Verbindung, die Brücke merkt das sofort; nicht erreichbare Brücke.

**Live am 06.12.2026, mit den Logins des Nutzers:**

| Prüfung | Ergebnis |
|---|---|
| Brücke starten (verdeckte Konsole) | läuft auf 127.0.0.1:8767 ✓ |
| Login-Status über die Brücke (ohne Fenster, ohne Tabs) | Claude ✓, ChatGPT ✓ („Logged in using ChatGPT“), Gemini ✓ |
| `ping` an alle drei | Claude 3 s, ChatGPT 5 s, Gemini 10 s ✓ |
| Echte Runde-1-Analyse Elversberg – Stuttgart (Datenpaket von FotMob/Oddsportal/Tipico) | alle drei **gültiger Datenblock** nach harter Prüfung ✓: Claude (claude-opus-5-5 · high, 17 s, Denktext live), ChatGPT (gpt-6.2-sol · medium, 14 s), Gemini (gemini-4-neon · medium, 40 s); alle drei beim fairen Markt, ohne Anpassung → „keine Wette“ |

Wichtig: Gemini hatte im Browser-Modus die Analyse abgelehnt („Ich kann dabei nicht helfen“). Über die Antigravity-CLI liefert es gültige Analysen.

## Autopilot (ohne Klick) – ✅

`tests/test_12_autopilot.py`, 9 Tests: Der Spieltag wird einmal am Tag selbst geladen. Die Analyse startet erst 45 Minuten vor Anpfiff (60 Minuten: noch nicht; 8 Minuten: zu spät). Auf jedes analysierte Spiel geht 1 € auf den besten Tipp, mit einer Mindestquote 2 % unter der Tipico-Quote; es gibt keine zweite Wette aufs selbe Spiel. Ein rotes Spiel wird gesetzt und als „Übersteuert“ markiert. Im Modus „nur grün“ wird es nicht gesetzt. Die harte Sperre beim Tageseinsatz gilt auch für den Autopilot. Ohne Konsens gibt es keine Wette. Ist der Autopilot aus, passiert nichts. Das Einschalten verlangt eine Zusatzbestätigung, und ein Einsatz über dem Maximaleinsatz wird abgelehnt. Außerdem geprüft: Der unsichtbare Start (`pythonw`, `--ohne-browser`) für den Autostart antwortet.

**Live mit eingeloggtem Tipico-Konto:** Probelauf Elversberg – Stuttgart erfolgreich (Wettschein ausgefüllt und geprüft, nichts platziert). Danach behoben: Der Platzieren-Knopf heißt eingeloggt „1,00 € Wette abgeben“; die Tipico-Gebühr (derzeit 0,00 €) wird geprüft; die App-Tabs laufen in Desktop-Breite, mit Rückfall für die mobile Ansicht.

## Live-Lauf im Browser-Modus mit eingeloggtem Chrome (vor dem Umbau)

- Login-Erkennung, Tipico-Kontostand (eingeloggt gelesen) und Tipico-Quoten im Datenpaket funktionierten.
- ChatGPT hatte seinen Seitenaufbau geändert (Antworten jetzt in `data-chatgpt-assistant-response`). Der Selektor ist angepasst, ein Fehlalarm „Nutzungslimit“ ist behoben.
- Der Stopp-Knopf-Selektor war zu ungenau und ist jetzt auf exakte Namen verankert.
- Gemini lehnte im Browser ab. Das war der Anlass für den Umbau auf lokale Logins.
- Der Lauf wurde auf Wunsch des Nutzers per NOT-AUS gestoppt. Es wurde keine Wette gesetzt.

## Weitere geprüfte Funktionen

- **Analyse-Ablauf** (`test_5`, 8 Tests): vier Runden; jedes Modell bekommt nur die Antworten der anderen; Advocatus Diaboli nur für ein Modell, rotierend Claude → GPT → Gemini; ein Chat pro Spiel und Modell (Runde 1 neu, danach immer derselbe Chat); Kaltstart (Runden 1+4 und 2+3, Mindest-Edge 6 %); zu spät → Rot „Analyse unvollständig“; Nutzungslimit → Modell wird für Folgespiele nicht mehr angefragt; fehlende Referenzquote → Ampel höchstens Gelb.
- **Ampel** (`test_4`, 13 Tests): jede Regel E, R, S, G, Q, A und L einzeln, Gelb bei fehlenden Aufstellungen, Rot (A) bei fehlendem Modell, Kaltstart, Regel G mit allen Varianten.
- **Chat-Anbindung** (`test_8`, 6 Tests, nachgebaute Chat-Seite im echten Chrome): langer Prompt vollständig eingefügt, Fertig-Erkennung (Stopp-Knopf weg und Text 10 Sekunden stabil), komplette Antwort ausgelesen, Chat-Adresse gespeichert, Zeitlimit, Nutzungslimit, bestehenden Chat wieder aufnehmen, anonyme Seite mit „Anmelden“-Knopf gilt als nicht eingeloggt.
- **Oberfläche und API** (`test_10`, 6 Tests): alle Bildschirme ohne JavaScript-Fehler; Bestätigungsknopf erst nach dem Haken aktiv; Lockerung von Grenzwerten nur mit Zusatzbestätigung; „Gegen die Empfehlung“-Warnung und Markierung „Übersteuert“; CSV-Export; Screenshots nicht über Pfadtricks abrufbar.
- **Installation und Start:** `installieren.bat` und `python -m wettsyndikat` wurden echt ausgeführt. Der Server startet, und der Spieltag wird live von FotMob geladen.

## Härtung vor Echtgeld – ✅

Alle Fälle mit simulierten Platzierungen (`tests/test_7_tipico.py`, `tests/test_13_haertung.py`):

- **Wettzeile:** Spiel, Markt, Tipp, Quote und Einsatz werden aus derselben Wettzeile gelesen, bei der Kontrolle und noch einmal direkt vor dem Klick. Ein Wettschein mit „Unentschieden“ statt „Heimsieg“ bei gleicher Quote führt zu „nicht platziert“, es gibt keinen Klick.
- **Quotenannahme:** Der Schalter „Alle Quotenänderungen akzeptieren“ muss eindeutig als *aus* erkennbar sein. Fehlt er, wird nicht platziert.
- **Mehrdeutige Quotenmeldung** wie „Neue Quote wird geladen“: Die Bestätigungsprüfung läuft weiter, bei offenem Ausgang wird die Wette „unklar“ und das Spiel bleibt gesperrt. Nur eine eindeutig zu niedrige neue Quote ohne Bestätigung gilt als „nicht platziert“.
- **Einstellungen:** Sie werden erst nach erfolgreichem Schreiben wirksam. Bei einem simulierten Schreibfehler bleibt der Probelauf an. NaN und ±∞ werden abgelehnt, ein ungültiger Grenzwert in der Datei sperrt alles.
- **Nachträgliche Klärung:** Liegt der Endstand schon vor, wird die Wette sofort abgerechnet, bei manueller wie bei automatischer Klärung, und zählt ins Verlustlimit. Beim Start werden offene Fälle nachberechnet.
- **Wettfenster:** Das gewählte Wettfenster gilt bei der Rückfrage, vor der Ausführung und direkt vor jedem echten Klick. 4 Minuten vor Anpfiff wird bei einem Fenster, das 5 Minuten vorher endet, nicht gesetzt.
- **Autopilot:** Im Modus „nur grün“ liegt die Mindestquote nie unter der Ampel-Mindestquote. Ist der Autopilot inzwischen ausgeschaltet, stoppt seine Wette vor dem Klick.
- **Lokale Schnittstelle:** Ein fremder Host, eine fremde Herkunft (Origin) und `sec-fetch-site: cross-site` ergeben 403. Bestätigungen verlangen echte booleans („true“ als Text zählt nicht). Die KI-Brücke lehnt Verbindungen mit Origin-Header ab.
- **Datenqualität:** Ein Datenblock mit einer anderen Paarung ist ungültig. Als offizielle Aufstellung gelten nur beide Teams mit je 11 Startspielern. Ein verlegtes Spiel bekommt das neue Datum.
- **Ausgelieferte Konfiguration:** Die gelieferte Mindestabstand-Grenze wird zusätzlich zu den festen Testwerten geprüft.
- **Oberfläche:** Ein Wechsel der Ansicht hat Vorrang vor einer noch laufenden langsamen Darstellung.

## Beim Testen gefundene und behobene Fehler

1. Unsichtbarer Dialog blockierte alle Klicks: Die CSS-Regel `display:flex` überschrieb das `hidden`-Attribut.
2. Zahlenspalten erschienen als blaue Blasen, weil die CSS-Klasse doppelt belegt war.
3. Anzeige von 5,35 % als „5,3 %“ (Gleitkomma-Rundung).
4. Oddsportal-Spieladresse war falsch konstruiert (404). Jetzt wird der echte Link genommen.
5. Tipico-Markt wurde über die falsche Überschrift gefunden. Jetzt muss es genau ein 1/X/2-Tripel unter „Tipp“ bzw. „3-Weg“ geben, sonst bricht die App ab.
6. Tipico-Wettschein, Einsatzfeld, Leeren-Rückfrage und „Meine Wetten“ an die echte Seite angepasst.
7. xG-Werte im Datenpaket standen mit Dezimalpunkt statt Komma.
8. Live im Nutzer-Chrome gefunden: ChatGPT und Gemini erlauben anonymes Chatten, deshalb galten sie trotz fehlendem Login als „eingeloggt“. Jetzt gilt ein sichtbarer „Anmelden“-Knopf als „nicht eingeloggt“. Die App analysiert also nie mit einem anonymen Modell.
9. Rückmeldung des Nutzers: Die Login-Prüfung öffnete jedes Mal neue Tabs und störte so beim Einloggen. Jetzt sieht sie nur die vorhandenen Tabs an, ohne neuen Tab, ohne Navigation und ohne Fokuswechsel. Einen neuen Tab öffnet sie nur, wenn für eine Seite noch keiner offen ist.
