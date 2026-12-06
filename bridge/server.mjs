// Wettsyndikat-Brücke: Python <-> KI über WebSocket (nur 127.0.0.1). Drei gleichwertige Analysten (Taktwerk-Muster):
// - Claude über das Claude Agent SDK mit dem lokalen Claude-Code-Login,
// - ChatGPT über `codex exec` mit dem lokalen ChatGPT-Login (chatgpt.mjs),
// - Gemini über die Antigravity-CLI (`agy`) mit dem lokalen Google-Login (gemini.mjs).
// Kein API-Key. Die KI ist reiner Analyst: keine Werkzeuge, keine Dateien, keine Shell, kein MCP, keine Websuche,
// keine Sitzungen. Jede Antwort ist JSON nach dem Schema der Aufgabe und wird hier hart geprüft.
// Trennt Python die Verbindung (z. B. NOT-AUS), bricht die Brücke den laufenden Auftrag samt Kindprozess sofort ab.
import { query } from "@anthropic-ai/claude-agent-sdk";
import { WebSocketServer } from "ws";
import { z } from "zod";
import { runChatGPT, loginStatus as chatgptLogin } from "./chatgpt.mjs";
import { runGemini, loginStatus as geminiLogin } from "./gemini.mjs";
import { schemas } from "./schemas.mjs";

const PORT = Number(process.env.WETTSYNDIKAT_BRIDGE_PORT || 8767);
const HOST = "127.0.0.1";
const MAX_TIMEOUT_MS = 600_000;

const childEnv = { ...process.env, CLAUDE_AGENT_SDK_CLIENT_APP: "wettsyndikat/1.0" };
for (const k of ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN",
  "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"]) delete childEnv[k];

const jsonSchemas = Object.fromEntries(
  Object.entries(schemas).map(([k, s]) => [k, z.toJSONSchema(s, { target: "draft-7" })]),
);

const request = z.object({
  id: z.string(),
  provider: z.enum(["claude", "chatgpt", "gemini"]),
  task: z.enum(Object.keys(schemas)),
  system: z.string(),
  prompt: z.string(),
  model: z.string().optional(),
  effort: z.enum(["low", "medium", "high", "xhigh", "max"]).optional(),
  fallback_model: z.string().optional(),      // nur Claude: letzter Versuch nach Sicherheitsfilter-Stopps
  timeout_ms: z.number().int().positive().optional(),
});

// Denk-Kurzfassung laufend melden (auf ~350 ms gedrosselt), damit die Oberfläche live mitlesen kann
function thinkingSender(onThink) {
  let text = "", last = 0, timer = null;
  const flush = () => { timer = null; last = Date.now(); onThink(text); };
  return {
    add(delta) {
      text += delta;
      if (timer) return;
      timer = setTimeout(flush, Math.max(0, 350 - (Date.now() - last)));
    },
    done() { if (timer) { clearTimeout(timer); flush(); } },
  };
}

function checked(task, data) {
  const parsed = schemas[task].safeParse(data);
  if (!parsed.success) throw new Error(`Antwort passt nicht zum Schema: ${parsed.error.message}`);
  return parsed.data;
}

// Claude: passiver Login-Status – bereit, solange der letzte echte Lauf nicht am Login scheiterte
let claudeLast = { ok: true, detail: "Claude-Code-Login, geprüft beim Auftrag" };
const AUTH_ERR = /auth|login|log in|credential|unauthori[sz]ed|401|oauth|not logged/i;

function withTimeout(req, outer) {
  const abort = new AbortController();
  const ms = Math.min(req.timeout_ms || MAX_TIMEOUT_MS, MAX_TIMEOUT_MS);
  const timer = setTimeout(() => abort.abort(), ms);
  const onOuter = () => abort.abort();
  outer.addEventListener("abort", onOuter);
  return { abort, clear: () => { clearTimeout(timer); outer.removeEventListener("abort", onOuter); } };
}

async function runTask(req, onThink, outer) {
  if (req.provider === "chatgpt") return runCliTask(runChatGPT, req, onThink, outer);
  if (req.provider === "gemini") return runCliTask(runGemini, req, onThink, outer);
  return runClaudeTask(req, onThink, outer);
}

async function runCliTask(run, req, onThink, outer) {
  const { abort, clear } = withTimeout(req, outer);
  const t0 = Date.now();
  const think = thinkingSender(onThink);
  try {
    const out = await run(req, jsonSchemas[req.task], (delta) => think.add(delta), abort.signal);
    think.done();
    return { data: checked(req.task, out.data), ms: Date.now() - t0, cost: null, usage: out.usage ?? null };
  } finally {
    clear();
  }
}

// Stoppt Claudes Sicherheitsfilter einen Lauf: bis zu 3 Versuche, der letzte mit dem Ersatzmodell.
class Refused extends Error {}
const CLAUDE_ATTEMPTS = 3;

async function runClaudeTask(req, onThink, outer) {
  for (let i = 1; ; i++) {
    const last = i === CLAUDE_ATTEMPTS;
    const model = last && req.fallback_model ? req.fallback_model : req.model;
    try {
      const out = await runClaudeOnce({ ...req, model }, onThink, outer);
      claudeLast = { ok: true, detail: "Claude-Code-Login, geprüft beim Auftrag" };
      return out;
    } catch (e) {
      const msg = String(e?.message || e);
      if (AUTH_ERR.test(msg)) claudeLast = { ok: false, detail: msg.slice(0, 300) };
      if (outer.aborted) throw new Error("Claude-Auftrag abgebrochen");
      if (!(e instanceof Refused) && !/safeguards flagged|Sicherheitsfilter/i.test(msg)) throw e;
      console.warn(`claude: Lauf ${i}/${CLAUDE_ATTEMPTS} (${model}) vom Sicherheitsfilter gestoppt (${req.task})`);
      if (last) throw new Error(`Der Sicherheitsfilter von Claude hat die Anfrage ${CLAUDE_ATTEMPTS}-mal gestoppt.`);
    }
  }
}

async function runClaudeOnce(req, onThink, outer) {
  const { abort, clear } = withTimeout(req, outer);
  const t0 = Date.now();
  const think = thinkingSender(onThink);
  try {
    let result = null, refused = false;
    for await (const m of query({
      prompt: req.prompt,
      options: {
        systemPrompt: req.system,
        model: req.model,
        effort: req.effort,
        thinking: { type: "adaptive", display: "summarized" },
        includePartialMessages: true,
        tools: [],
        allowedTools: [],
        settingSources: [],
        strictMcpConfig: true,
        mcpServers: {},
        persistSession: false,
        maxTurns: 4,
        env: childEnv,
        abortController: abort,
        outputFormat: { type: "json_schema", schema: jsonSchemas[req.task] },
      },
    })) {
      if (m.type === "stream_event" && m.event?.type === "content_block_delta" && m.event.delta?.type === "thinking_delta") {
        think.add(m.event.delta.thinking);
      } else if (m.type === "stream_event" && m.event?.type === "content_block_start"
                 && m.event.content_block?.type === "thinking") {
        think.add("\n\n");
      }
      if ((m.type === "assistant" && m.message?.stop_reason === "refusal")
          || (m.type === "stream_event" && m.event?.type === "message_delta" && m.event.delta?.stop_reason === "refusal")) {
        refused = true;
      }
      if (m.type === "result") result = m;
    }
    think.done();
    if (refused) throw new Refused();
    if (!result) throw new Error("Keine Antwort von Claude");
    if (result.subtype !== "success") throw new Error(`Claude-Lauf abgebrochen: ${result.subtype}`);
    let data = result.structured_output;
    if (data === undefined && typeof result.result === "string") {
      data = JSON.parse(result.result.replace(/^```(?:json)?\s*|\s*```$/g, ""));
    }
    return { data: checked(req.task, data), ms: Date.now() - t0, cost: result.total_cost_usd ?? null,
             usage: result.usage ?? null };
  } finally {
    clear();
  }
}

const wss = new WebSocketServer({ host: HOST, port: PORT });
wss.on("connection", (ws, req) => {
  const addr = req.socket.remoteAddress;
  // Nur die App (Python) darf verbinden: Webseiten im Browser senden immer einen Origin-Header
  if ((addr !== "127.0.0.1" && addr !== "::ffff:127.0.0.1") || req.headers.origin) {
    ws.close();
    return;
  }
  const outer = new AbortController();            // Verbindung weg -> laufenden Auftrag abbrechen
  ws.on("close", () => outer.abort());
  ws.on("message", async (raw) => {
    let id = null;
    try {
      const body = JSON.parse(raw.toString());
      id = body.id ?? null;
      if (body.op === "beenden") {                     // NOT-AUS: Brücke samt laufender KI-Programme beenden
        ws.send(JSON.stringify({ id, ok: true }));
        for (const c of wss.clients) c.terminate();      // offene Aufträge abbrechen (beendet codex/agy/Claude)
        setTimeout(() => process.exit(0), 300);
        return;
      }
      if (body.op === "status") {
        const [chatgpt, gemini] = await Promise.all([chatgptLogin(), geminiLogin()]);
        ws.send(JSON.stringify({ id, ok: true, status: { claude: claudeLast, chatgpt, gemini } }));
        return;
      }
      const msg = request.parse(body);
      const out = await runTask(msg, (thinking) => {
        if (ws.readyState === ws.OPEN) ws.send(JSON.stringify({ id, thinking }));
      }, outer.signal);
      if (ws.readyState === ws.OPEN) ws.send(JSON.stringify({ id, ok: true, ...out }));
    } catch (e) {
      if (ws.readyState === ws.OPEN) ws.send(JSON.stringify({ id, ok: false, error: String(e?.message || e) }));
    }
  });
});
wss.on("listening", () => console.log(`wettsyndikat-bridge bereit ws://${HOST}:${PORT}`));
wss.on("error", (e) => {
  console.error(`wettsyndikat-bridge Fehler: ${e.message}`);
  process.exit(1);
});
