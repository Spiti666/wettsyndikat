// ChatGPT-Anbindung der Wettsyndikat-Brücke: `codex exec` mit dem lokalen ChatGPT-Login (kein API-Key).
// Übernommen aus dem Taktwerk-Muster. Das Modell ist reiner Analyst: Benutzer-Konfiguration, Regeln, MCP, Plugins,
// Apps, Hooks, Browser/Computer-Use und Websuche sind aus; es läuft nur lesend in einem leeren Arbeitsordner,
// ohne Sitzungsdateien. Das Ergebnis kommt als JSON nach dem Schema der Aufgabe, Denk-Zusammenfassungen laufen mit.
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const require = createRequire(import.meta.url);

const TARGETS = {
  "win32-x64": ["x86_64-pc-windows-msvc", "@openai/codex-win32-x64"],
  "win32-arm64": ["aarch64-pc-windows-msvc", "@openai/codex-win32-arm64"],
  "linux-x64": ["x86_64-unknown-linux-musl", "@openai/codex-linux-x64"],
  "linux-arm64": ["aarch64-unknown-linux-musl", "@openai/codex-linux-arm64"],
  "darwin-x64": ["x86_64-apple-darwin", "@openai/codex-darwin-x64"],
  "darwin-arm64": ["aarch64-apple-darwin", "@openai/codex-darwin-arm64"],
};

const DISABLE = ["apps", "plugins", "browser_use", "browser_use_external", "computer_use", "multi_agent",
  "image_generation", "goals", "hooks", "skill_search"];

const RULES = `ARBEITSWEISE: Antworte direkt aus deinem Wissen und dem Text dieser Nachricht. Benutze keine Werkzeuge,
keine Shell-Befehle und keine Dateien. Deine letzte Nachricht ist ausschließlich das JSON nach dem vorgegebenen Schema.`;

let binary = null;

/** Mitgelieferter, versionsfester Codex-Binary (nicht der im PATH), dazu sein Hilfsordner. */
export function codexBinary() {
  if (binary) return binary;
  const t = TARGETS[`${process.platform}-${process.arch}`];
  if (!t) throw new Error(`ChatGPT: Plattform ${process.platform}-${process.arch} wird nicht unterstützt`);
  const [triple, pkg] = t;
  const codexReq = createRequire(require.resolve("@openai/codex/package.json"));
  const root = path.join(path.dirname(codexReq.resolve(`${pkg}/package.json`)), "vendor", triple);
  const exe = path.join(root, "bin", process.platform === "win32" ? "codex.exe" : "codex");
  if (!fs.existsSync(exe)) throw new Error("ChatGPT: Codex nicht gefunden – im Ordner bridge `npm install` ausführen");
  binary = { exe, pathDir: path.join(root, "codex-path") };
  return binary;
}

function childEnv() {
  const env = { ...process.env };
  delete env.OPENAI_API_KEY;            // nur der ChatGPT-Login
  delete env.CODEX_API_KEY;
  const { pathDir } = codexBinary();
  const key = Object.keys(env).find((k) => k.toLowerCase() === "path") || "PATH";
  if (fs.existsSync(pathDir)) env[key] = [pathDir, env[key] || ""].join(path.delimiter);
  return env;
}

/** Ist der ChatGPT-Login vorhanden? (`codex login status`, bei Erfolg 10 min, sonst 60 s zwischengespeichert) */
let loginCache = { at: 0, value: null };
export function loginStatus() {
  if (loginCache.value && Date.now() - loginCache.at < (loginCache.value.ok ? 600_000 : 60_000)) {
    return Promise.resolve(loginCache.value);
  }
  return new Promise((resolve) => {
    let out = "";
    let child;
    try {
      child = spawn(codexBinary().exe, ["login", "status"], { env: childEnv(), windowsHide: true });
    } catch (e) {
      resolve({ ok: false, detail: String(e.message || e) });
      return;
    }
    const done = (value) => { loginCache = { at: Date.now(), value }; resolve(value); };
    const timer = setTimeout(() => { child.kill(); done({ ok: false, detail: "codex login status antwortet nicht" }); }, 15_000);
    child.stdout.on("data", (d) => (out += d));
    child.stderr.on("data", (d) => (out += d));
    child.on("error", (e) => { clearTimeout(timer); done({ ok: false, detail: String(e.message || e) }); });
    child.on("close", (code) => {
      clearTimeout(timer);
      const text = out.trim().split(/\r?\n/).pop() || "";
      done({ ok: code === 0 && /ChatGPT/i.test(text), detail: text || `Exit ${code}` });
    });
  });
}

/** Eine Aufgabe an ChatGPT. Liefert { data, usage, tools } mit der geparsten JSON-Antwort. */
export async function runChatGPT({ system, prompt, model, effort }, schema, onThink, signal) {
  const work = fs.mkdtempSync(path.join(os.tmpdir(), "wettsyndikat-gpt-"));
  const schemaFile = path.join(os.tmpdir(), `wettsyndikat-gpt-schema-${path.basename(work)}.json`);
  const clean = { ...schema };
  delete clean.$schema;
  fs.writeFileSync(schemaFile, JSON.stringify(clean));
  const args = ["exec", "--experimental-json", "--ignore-user-config", "--ignore-rules", "--ephemeral",
    "--skip-git-repo-check", "--sandbox", "read-only", "--cd", work, "--output-schema", schemaFile,
    "-c", 'approval_policy="never"', "-c", 'web_search="disabled"', "-c", 'model_reasoning_summary="auto"'];
  if (model) args.push("--model", model);
  if (effort) args.push("-c", `model_reasoning_effort="${effort}"`);
  for (const f of DISABLE) args.push("--disable", f);
  args.push("-");                         // Prompt über stdin (keine Längengrenze der Befehlszeile)

  const child = spawn(codexBinary().exe, args, { env: childEnv(), signal, windowsHide: true });
  child.stdin.on("error", () => {});
  child.stdin.end(`${system}\n\n${RULES}\n\n${prompt}`);
  let stderr = "";
  child.stderr.on("data", (d) => { stderr = (stderr + d).slice(-4000); });
  const exited = new Promise((resolve) => {
    child.on("close", (code) => resolve(code));
    child.on("error", (e) => { stderr += String(e.message || e); resolve(-1); });
  });

  let final = null, usage = null, failure = null, tools = 0;
  const reasoning = new Map();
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
        const item = ev.item;
        if (item?.type === "reasoning" && item.text) {
          const before = reasoning.get(item.id) || "";
          reasoning.set(item.id, item.text);
          const delta = item.text.startsWith(before) ? item.text.slice(before.length) : item.text;
          if (delta) onThink((before ? "" : "\n\n") + delta);
        } else if (ev.type === "item.completed" && item?.type === "agent_message") {
          final = item.text;
        } else if (ev.type === "item.started" && ["command_execution", "mcp_tool_call", "web_search", "file_change"].includes(item?.type)) {
          tools += 1;
          console.warn(`chatgpt: Werkzeug benutzt (${item.type})`);
        } else if (ev.type === "turn.completed") {
          usage = ev.usage;
        } else if (ev.type === "turn.failed") {
          failure = ev.error?.message || "Lauf fehlgeschlagen";
        } else if (ev.type === "error") {
          failure = ev.message || "Fehler im Ereignisstrom";
        }
      }
    }
  } finally {
    const code = await exited;
    fs.rmSync(work, { recursive: true, force: true });
    fs.rmSync(schemaFile, { force: true });
    if (signal?.aborted) throw new Error("ChatGPT antwortet nicht rechtzeitig oder wurde abgebrochen");
    if (failure) throw new Error(`ChatGPT: ${failure}`);
    if (final == null) throw new Error(`ChatGPT: keine Antwort (Exit ${code}) ${stderr.trim().split(/\r?\n/).slice(-3).join(" ")}`);
  }
  const txt = final.trim().replace(/^```(?:json)?\s*|\s*```$/g, "");
  return { data: JSON.parse(txt), usage, tools };
}
