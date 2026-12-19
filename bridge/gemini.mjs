// Gemini-Anbindung der Wettsyndikat-Brücke: Antigravity-CLI (`agy`) mit dem lokalen Google-Login (kein API-Key).
// Übernommen aus dem Taktwerk-Muster, gehärtet wie im Intraday-Bot: leerer Arbeitsordner, Sandbox, alle
// Werkzeug-Rechte verweigert, kein Selbst-Updater. Auftrag als NDJSON über stdin, Ergebnis als JSON nach Schema.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const RULES = `ARBEITSWEISE: Antworte direkt aus deinem Wissen und dem Text dieser Nachricht. Benutze keine Werkzeuge,
keine Shell-Befehle, keinen Browser und keine Dateien. Deine letzte Nachricht ist ausschließlich das JSON nach dem
vorgegebenen Schema.`;

const SETTINGS = JSON.stringify({
  modelProvider: "",
  toolPermission: "request-review",
  permissions: { deny: ["read_file", "write_file", "read_url", "execute_url", "command", "mcp"].map((a) => `${a}(*)`) },
});

/** Antigravity-CLI: WETTSYNDIKAT_AGY oder die Standard-Installation unter ~/.gemini/bin. */
export function agyBinary() {
  const exe = process.env.WETTSYNDIKAT_AGY
    || path.join(os.homedir(), ".gemini", "bin", process.platform === "win32" ? "agy.exe" : "agy");
  if (!fs.existsSync(exe)) throw new Error("Gemini: Antigravity-CLI (agy) nicht gefunden – Antigravity installieren");
  return exe;
}

function childEnv() {
  const env = { ...process.env };
  delete env.GEMINI_API_KEY;            // nur der Google-Login
  delete env.GOOGLE_API_KEY;
  delete env.GOOGLE_APPLICATION_CREDENTIALS;
  delete env.GOOGLE_GENAI_USE_VERTEXAI;
  env.DISABLE_AUTOUPDATER = "1";        // kein Selbst-Updater (würde unter Windows ein Fenster aufblitzen lassen)
  return env;
}

/** Modell-ID mit Stufe: die CLI führt je Stufe eine eigene ID (gemini-4-neon-medium). */
export function modelId(model, effort) {
  if (!model) return null;
  if (!effort || model.endsWith(`-${effort}`)) return model;
  return `${model}-${effort}`;
}

/**
 * Bereitschaft von Gemini – passiv, ohne die CLI zu starten (jeder Start stößt sonst den Updater an):
 * bereit, wenn die CLI da ist und der letzte echte Auftrag nicht am Login scheiterte.
 */
let lastRun = { ok: true, detail: "" };
export function loginStatus() {
  try {
    agyBinary();
  } catch (e) {
    return Promise.resolve({ ok: false, detail: String(e.message || e) });
  }
  return Promise.resolve(lastRun.ok
    ? { ok: true, detail: "Google-Login (Antigravity-CLI), geprüft beim Auftrag" }
    : { ok: false, detail: lastRun.detail });
}
const AUTH_ERR = /auth|login|sign.?in|credential|unauthenticated|permission|not (enabled|available)|quota/i;
function noteRun(ok, detail = "") {
  if (ok) lastRun = { ok: true, detail: "" };
  else if (AUTH_ERR.test(detail)) lastRun = { ok: false, detail };
}

function thinkingOf(su) {
  for (const k of ["thinking_delta", "delta_thinking", "thinking", "thought"]) {
    if (typeof su?.[k] === "string" && su[k]) return su[k];
  }
  return "";
}

/** Eine Aufgabe an Gemini. Liefert { data, usage, tools } mit der geparsten JSON-Antwort.
 *  Die Antigravity-CLI gibt den Denktext NICHT heraus (nur die Zahl der Denk-Tokens am Ende) –
 *  `onAnswer` bekommt deshalb die entstehende Antwort Stück für Stück, damit die Oberfläche etwas zeigen kann. */
export async function runGemini({ system, prompt, model, effort }, schema, onThink, signal, onAnswer = () => {}) {
  const work = fs.mkdtempSync(path.join(os.tmpdir(), "wettsyndikat-gemini-"));
  const schemaFile = path.join(os.tmpdir(), `wettsyndikat-gemini-schema-${path.basename(work)}.json`);
  const clean = { ...schema };
  delete clean.$schema;
  fs.writeFileSync(schemaFile, JSON.stringify(clean));
  const args = ["--input-format", "stream-json", "--output-format", "stream-json", "--json-schema", schemaFile,
    "--sandbox", "--disable-slash-commands", "--settings", SETTINGS];
  const id = modelId(model, effort);
  if (id) args.push("--model", id);

  const child = spawn(agyBinary(), args, { env: childEnv(), cwd: work, signal, windowsHide: true });
  child.stdin.on("error", () => {});
  const msg = { event: "user", message: { role: "user", content: `${system}\n\n${RULES}\n\n${prompt}` } };
  child.stdin.end(JSON.stringify(msg) + "\n");
  let stderr = "";
  child.stderr.on("data", (d) => { stderr = (stderr + d).slice(-4000); });
  const exited = new Promise((resolve) => {
    child.on("close", (code) => resolve(code));
    child.on("error", (e) => { stderr += String(e.message || e); resolve(-1); });
  });

  let result = null, tools = 0, lastStep = -1;
  let buf = "";
  try {
    for await (const chunk of child.stdout) {
      buf += chunk;
      let nl;
      while ((nl = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, nl).trim();
        buf = buf.slice(nl + 1);
        if (!line) continue;
        let ev;
        try { ev = JSON.parse(line); } catch { continue; }
        if (ev.event === "step_update") {
          const su = ev.step_update || {};
          const t = thinkingOf(su);
          if (t) {
            onThink((su.step_index !== lastStep && lastStep >= 0 ? "\n\n" : "") + t);
            lastStep = su.step_index;
          }
          if (su.step_type === "agent_response" && typeof su.text_delta === "string" && su.text_delta) {
            onAnswer(su.text_delta);
          }
          if (/tool/i.test(su.step_type || "")) {
            tools += 1;
            console.warn(`gemini: Werkzeug angefragt (${su.step_type})`);
          }
        } else if (ev.event === "result") {
          result = ev.result;
        }
      }
    }
  } finally {
    const code = await exited;
    fs.rmSync(work, { recursive: true, force: true });
    fs.rmSync(schemaFile, { force: true });
    if (signal?.aborted) throw new Error("Gemini antwortet nicht rechtzeitig oder wurde abgebrochen");
    if (!result) {
      const why = `Gemini: keine Antwort (Exit ${code}) ${stderr.trim().split(/\r?\n/).slice(-3).join(" ")}`;
      noteRun(false, why);
      throw new Error(why);
    }
  }
  if (result.status !== "SUCCESS") {
    const why = String(result.error || result.finished_reason || result.status);
    noteRun(false, why);
    throw new Error(`Gemini: ${why}`);
  }
  noteRun(true);
  let data = result.structured_output;
  if (data === undefined || data === null) {
    const txt = String(result.response || "").trim().replace(/^```(?:json)?\s*|\s*```$/g, "");
    data = JSON.parse(txt);
  }
  return { data, usage: result.usage, tools };
}
