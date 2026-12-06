// Antwort-Schemata je Aufgabe (Zod v4). Beim Start in JSON Schema Draft-7 umgewandelt, nach jedem Lauf hart geprüft.
// Regel für ChatGPT/Codex: keine .optional()-Felder – alle Properties stehen in required; Leerwerte statt „fehlt“.
// Die fachliche Prüfung (Summe 100, max. 4 Pp je Grund, max. 8 Pp vom fairen Markt) macht danach Python.
import { z } from "zod";

const ausgang = z.enum(["1", "X", "2"]);

const anpassung = z.object({
  faktor: z.string().describe("Konkreter Grund der Abweichung, z. B. Ausfall eines Stammspielers"),
  ausgang: ausgang.describe("Ausgang, den die Anpassung betrifft: 1 = Heimsieg, X = Unentschieden, 2 = Auswärtssieg"),
  prozentpunkte: z.number().min(-4).max(4)
    .describe("Anpassung in Prozentpunkten gegenüber dem fairen Markt, höchstens ±4; positiv erhöht den Ausgang"),
  quelle: z.string().describe("Beleg mit Quelle; „nicht gefunden“, wenn es keinen Beleg gibt"),
  eingepreist: z.enum(["ja", "teilweise", "nein", "unklar"]),
});

const datenblock = z.object({
  modell: z.enum(["Claude", "GPT", "Gemini"]),
  runde: z.number().int().min(1).max(4),
  spiel: z.string().describe("Heim – Auswärts"),
  p_heim: z.number().min(0).max(100),
  p_unentschieden: z.number().min(0).max(100),
  p_auswaerts: z.number().min(0).max(100),
  anpassungen: z.array(anpassung).describe("Leere Liste, wenn es keine Anpassung gibt"),
  sicherheit: z.enum(["niedrig", "mittel", "hoch"]),
  gegenargument: z.string().describe("Ein Satz gegen die eigene Einschätzung"),
  tendenz: z.enum(["1", "X", "2", "keine"]),
});

export const schemas = {
  // Runden 1, 3 und 4 (im Kaltstart 1+4 und 2+3): kurze Begründung plus Datenblock
  analyse: z.object({
    begruendung: z.string().describe("Kurze Begründung, höchstens 200 Wörter (Runde 4: höchstens 10 Zeilen)"),
    datenblock,
  }),
  // Runde 2: nur Kritik, keine neue Wahrscheinlichkeit
  kritik: z.object({
    kritik: z.string().describe("Kritik nach den vier Punkten des Auftrags, höchstens 250 Wörter"),
  }),
  ping: z.object({ ok: z.boolean() }),
};
