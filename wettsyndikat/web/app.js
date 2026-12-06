"use strict";
/* Wettsyndikat – Oberfläche (sieben Bildschirme + Bestätigungsdialog). */

const MODELLE = ["Claude", "GPT", "Gemini"];
const AUSG = ["1", "X", "2"];
const TIPP = { "1": "Heimsieg", "X": "Unentschieden", "2": "Auswärtssieg" };
const STATUS_TEXT = {
  entwurf: "auf dem Wettzettel", bestaetigt: "wartet", wartet_fenster: "wartet auf Wettfenster", laeuft: "läuft", vorbereitung: "Wettschein wird vorbereitet",
  uebermittlung: "Übermittlung läuft", platziert: "platziert", nicht_platziert: "nicht platziert", probelauf_ok: "Probelauf ok", unklar: "unklar – prüfen!",
  rueckfrage: "Rückfrage", verworfen: "verworfen",
};
const ANALYSE_TEXT = {
  neu: "nicht gestartet", daten: "Datenpaket", r1: "Runde 1", r2: "Runde 2", r3: "Runde 3", "r1+4": "Runde 1+4",
  "r2+3": "Runde 2+3", r4: "Runde 4", warte_aufstellung: "wartet auf Aufstellungen", fertig: "fertig",
  fehler: "Fehler", abgebrochen: "abgebrochen", unvollstaendig: "unvollständig", warte_quote: "wartet auf Referenzquote",
};

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const komma = (x, d = 2) => (x === null || x === undefined || isNaN(x)) ? "–" : Number(x).toFixed(d).replace(".", ",");
const pct = (a, d = 1) => (a === null || a === undefined) ? "–" : komma(a * 100, d) + " %";
const pp = (p, d = 1) => (p === null || p === undefined) ? "–" : komma(p, d) + " %";
const euro = (x) => (x === null || x === undefined) ? "–" : komma(x, 2) + " €";
const quote = (q) => komma(q, 2);
const zahl = (s) => parseFloat(String(s).replace(",", "."));
function uhr(iso, mitDatum = true) {
  if (!iso) return "–";
  const d = new Date(iso);
  const o = mitDatum ? { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" } : { hour: "2-digit", minute: "2-digit" };
  return d.toLocaleString("de-DE", o);
}
function dauer(min) {
  if (min === null || min === undefined) return "–";
  const m = Math.round(Math.abs(min));
  const h = Math.floor(m / 60), r = m % 60;
  return h ? `${h} h ${String(r).padStart(2, "0")} min` : `${r} min`;
}
function ampelHtml(a, code, grund, klein = false) {
  if (!a) return `<span class="leise">–</span>`;
  const t = { gruen: "Grün", gelb: "Gelb", rot: "Rot" }[a] || a;
  return `<span class="ampel ${a}">${t}${code ? " (" + esc(code) + ")" : ""}</span>` +
    (grund ? `<div class="${klein ? "klein " : ""}leise">${esc(grund)}</div>` : "");
}
function statusPille(st) {
  const farbe = { platziert: "gruen", probelauf_ok: "gruen", nicht_platziert: "rot", unklar: "rot", rueckfrage: "gelb",
    laeuft: "gelb", vorbereitung: "gelb", uebermittlung: "gelb", wartet_fenster: "", bestaetigt: "" }[st] ?? "";
  return `<span class="pille ${farbe}">${esc(STATUS_TEXT[st] || st)}</span>`;
}
function tippLang(tipp, spiel) {
  if (tipp === "1") return `Heimsieg ${spiel.heim}`;
  if (tipp === "2") return `Auswärtssieg ${spiel.auswaerts}`;
  return "Unentschieden";
}

// ---------------------------------------------------------------------------------------------
async function api(methode, url, body) {
  const opt = { method: methode, headers: {} };
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  try {
    const r = await fetch(url, opt);
    let daten = null;
    try { daten = await r.json(); } catch (e) { daten = null; }
    return { ok: r.ok, status: r.status, daten };
  } catch (e) {
    return { ok: false, status: 0, daten: { fehler: "Keine Verbindung zur App – läuft das Programm noch?" } };
  }
}
async function aktion(methode, url, body, erfolg) {
  const r = await api(methode, url, body);
  if (!r.ok) toast((r.daten && r.daten.fehler) || `Fehler ${r.status}`, true);
  else if (erfolg) toast(erfolg);
  return r;
}
let toastTimer;
function toast(text, fehler = false) {
  const t = $("#toast");
  t.textContent = text;
  t.className = "toast" + (fehler ? " fehler" : "");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), fehler ? 7000 : 3500);
}
function modal(html) {
  $("#modal-inhalt").innerHTML = html;
  $("#modal").hidden = false;
}
function modalZu() { $("#modal").hidden = true; $("#modal-inhalt").innerHTML = ""; }
const modalOffen = () => !$("#modal").hidden;
function bestaetigeDialog(titel, text, knopf = "Ja, fortfahren", gefahr = false) {
  return new Promise((resolve) => {
    modal(`<h2>${esc(titel)}</h2><div>${text}</div>
      <div class="zeile abstand"><button class="btn ${gefahr ? "gefahr" : "primaer"}" id="dlg-ja">${esc(knopf)}</button>
      <button class="btn" id="dlg-nein">Abbrechen</button></div>`);
    $("#dlg-ja").onclick = () => { modalZu(); resolve(true); };
    $("#dlg-nein").onclick = () => { modalZu(); resolve(false); };
  });
}

// ---------------------------------------------------------------------------------------------
let STATUS = null;
let EINST = null;

async function statusLaden() {
  const r = await api("GET", "/api/status");
  if (!r.ok) return;
  STATUS = r.daten;
  $("#notaus-band").hidden = !STATUS.notaus.aktiv;
  $("#probelauf-flag").hidden = !STATUS.probelauf;
  $("#autopilot-flag").hidden = !(STATUS.autopilot && STATUS.autopilot.aktiv);
  const z = $("#zettel-zahl");
  z.hidden = !STATUS.wettzettel; z.textContent = STATUS.wettzettel;
  const a = $("#ausf-zahl");
  const offen = STATUS.unklare_wetten + STATUS.rueckfragen;
  a.hidden = !offen; a.textContent = offen;
  const hinweise = [];
  for (const [seite, grund] of Object.entries(STATUS.login_hinweise || {})) hinweise.push(`<strong>${esc(seite)}:</strong> ${esc(grund)}`);
  if (STATUS.unklare_wetten) hinweise.push(`<strong>${STATUS.unklare_wetten} unklare Wette(n)</strong> – bitte unter <a href="#/ausfuehrung">Ausführung</a> in „Meine Wetten“ prüfen. Nie blind erneut setzen.`);
  if (STATUS.rueckfragen) hinweise.push(`<strong>${STATUS.rueckfragen} Rückfrage(n)</strong> zu Wetten im Wettfenster – <a href="#/ausfuehrung">jetzt entscheiden</a>.`);
  if (!STATUS.chrome.verbunden) hinweise.push(`<strong>Chrome nicht verbunden.</strong> <a href="#/start">Anleitung auf dem Start-Bildschirm</a>`);
  const hb = $("#hinweis-band");
  hb.hidden = !hinweise.length;
  hb.innerHTML = hinweise.join(" &nbsp;·&nbsp; ");
}

// ---------------------------------------------------------------------------------------------
const ROUTEN = {
  start: { render: renderStart, auto: true },
  spieltag: { render: renderSpieltag, auto: true },
  spiel: { render: renderSpiel, auto: true },
  wettzettel: { render: renderWettzettel, auto: false },
  ausfuehrung: { render: renderAusfuehrung, auto: true },
  logbuch: { render: renderLogbuch, auto: false },
  auswertung: { render: renderAuswertung, auto: false },
  einstellungen: { render: renderEinstellungen, auto: false },
};
function aktuelleRoute() {
  const h = location.hash.replace(/^#\/?/, "") || "start";
  const [name, ...rest] = h.split("/");
  return { name: ROUTEN[name] ? name : "start", param: decodeURIComponent(rest.join("/")) };
}
let renderLaeuft = false;
let renderNummer = 0;   // zuletzt angeforderte Darstellung
let fertigNummer = 0;   // zuletzt vollständig abgeschlossene Darstellung
async function render(still = false) {
  // Ein Wechsel der Ansicht hat immer Vorrang; nur stille Auffrischungen dürfen übersprungen werden
  if (renderLaeuft && still) return;
  const nummer = ++renderNummer;
  renderLaeuft = true;
  try {
    const r = aktuelleRoute();
    $$("#nav a").forEach((a) => a.classList.toggle("aktiv", a.dataset.r === r.name || (r.name === "spiel" && a.dataset.r === "spieltag")));
    if (!still) $("#inhalt").innerHTML = `<p class="leise">Lade …</p>`;
    await ROUTEN[r.name].render(r.param, still);
    if (nummer !== renderNummer) {
      // Veraltete Darstellung: War die neuere schon fertig, hat diese sie evtl. überschrieben -> neu zeichnen
      if (fertigNummer === renderNummer) setTimeout(() => render(), 0);
      return;
    }
    fertigNummer = nummer;
  } finally {
    if (nummer === renderNummer) renderLaeuft = false;
  }
}
function eingabeAktiv() {
  const a = document.activeElement;
  return a && ["INPUT", "SELECT", "TEXTAREA"].includes(a.tagName);
}
async function takt() {
  await statusLaden();
  const r = aktuelleRoute();
  if (ROUTEN[r.name].auto && !modalOffen() && !eingabeAktiv() && !document.hidden) await render(true);
}

// ---------------------------------------------------------------------------------------------
// 3.1 Start
async function renderStart() {
  await statusLaden();
  const s = STATUS;
  const heute = new Date().toLocaleDateString("sv-SE");
  const login = Object.entries(s.login).map(([seite, v]) =>
    `<tr><td><span class="status-punkt ${v.ok === true ? "ok" : v.ok === false ? "nein" : ""}"></span>${esc(seite)}</td>
     <td class="klein ${v.ok === false ? "" : "leise"}">${esc(v.grund || "")}</td></tr>`).join("");
  const limits = Object.entries(s.modell_limits || {}).map(([m, g]) =>
    `<div class="rotbox">${esc(m)}: ${esc(g)} <button class="btn klein" data-reset="${esc(m)}">zurücksetzen</button></div>`).join("");
  const L = s.limits;
  $("#inhalt").innerHTML = `
  <h1>Start</h1>
  <div class="raster">
    <div class="karte">
      <h2>Verbindung zu Chrome</h2>
      <p><span class="status-punkt ${s.chrome.verbunden ? "ok" : "nein"}"></span>${s.chrome.verbunden ? "verbunden" : "nicht verbunden"}
        ${s.chrome.verbunden ? `<span class="leise klein">(${s.chrome.tabs} App-Tabs offen)</span>` : ""}</p>
      ${s.chrome.verbunden ? "" : `
        <div class="warnbox"><strong>So verbinden Sie Chrome:</strong><ol class="klein">
          <li>Im App-Ordner doppelt auf <strong>chrome_starten.bat</strong> klicken. Es öffnet sich ein eigenes Chrome-Fenster.</li>
          <li>Nur beim ersten Mal: Darin bei claude.ai, chatgpt.com, gemini.google.com und tipico.de selbst einloggen.</li>
          <li>Das Fenster offen lassen und hier auf „Verbinden“ klicken.</li></ol>
          ${s.chrome.fehler ? `<div class="klein leise">Technische Meldung: ${esc(s.chrome.fehler)}</div>` : ""}</div>`}
      <button class="btn primaer" id="verbinden">${s.chrome.verbunden ? "Neu verbinden" : "Verbinden"}</button>
    </div>
    <div class="karte">
      <div class="zeile zwischen"><h2>Login-Status</h2><button class="btn klein" id="login-pruefen">Status prüfen</button></div>
      <table>${login}</table>
      <div class="klein leise abstand">Geprüft: ${uhr(s.status_zeit)}. Die App speichert und tippt niemals Passwörter.</div>
      ${limits}
    </div>
    <div class="karte">
      <div class="zeile zwischen"><h2>KI-Analysten</h2><button class="btn klein" id="ki-pruefen">KI-Status prüfen</button></div>
      <p class="klein"><span class="status-punkt ${s.ki.laeuft ? "ok" : "nein"}"></span>KI-Brücke ${s.ki.laeuft ? "läuft (nur lokal)" : "läuft nicht"}
        ${s.ki.fehler && !s.ki.laeuft ? `<span class="leise">– ${esc(s.ki.fehler)}</span>` : ""}</p>
      <table class="klein">${MODELLE.map((m) => { const k = s.ki.modelle[m]; return `<tr>
        <td><span class="status-punkt ${k.ok === true ? "ok" : k.ok === false ? "nein" : ""}"></span><strong>${m}</strong></td>
        <td>${k.adapter === "lokal" ? `${esc(k.login)}<div class="leise">${esc(k.modell)} · ${esc(k.effort)}</div>` : `<span class="leise">Adapter: ${esc(k.adapter)}</span>`}</td>
        <td class="leise">${esc(k.detail || "")}</td></tr>`; }).join("")}</table>
      <div class="klein leise abstand">Die Analysten laufen über die lokalen Account-Logins (Claude Code, ChatGPT über Codex, Gemini über die Antigravity-CLI) – ohne API-Key, ohne Browser, ohne Werkzeuge.</div>
    </div>
    <div class="karte">
      <h2>Tipico-Konto</h2>
      <div class="kennzahl">${s.kontostand !== null && s.kontostand !== undefined ? euro(s.kontostand) : "–"}</div>
      <div class="klein leise">Kontostand – nur gelesen (bei „Status prüfen“ aktualisiert)</div>
      <h3>Heute und diese Woche</h3>
      <table class="klein">
        <tr><td>Heute schon gesetzt</td><td class="zahl">${euro(L.tageseinsatz)}</td></tr>
        <tr><td>Verbleibender Tageseinsatz</td><td class="zahl">${euro(L.tageseinsatz_rest)} <span class="leise">von ${euro(L.max_tageseinsatz)}</span></td></tr>
        <tr><td>Verbleibend bis Tagesverlustlimit</td><td class="zahl">${euro(L.tagesverlust_rest)} <span class="leise">von ${euro(L.tagesverlustlimit)}</span></td></tr>
        <tr><td>Verbleibend bis Wochenverlustlimit</td><td class="zahl">${euro(L.wochenverlust_rest)} <span class="leise">von ${euro(L.wochenverlustlimit)}</span></td></tr>
      </table>
      ${L.gesperrt ? `<div class="rotbox">${esc(L.grund)}</div>` : ""}
    </div>
    <div class="karte">
      <h2>Autopilot</h2>
      <p><span class="status-punkt ${s.autopilot.aktiv ? "ok" : "nein"}"></span><strong>${s.autopilot.aktiv ? "AN" : "AUS"}</strong>
        ${s.autopilot.aktiv ? `– setzt automatisch ${euro(s.autopilot.einsatz)} ${s.autopilot.modus === "alle" ? "auf jedes analysierte Spiel (bester Tipp)" : "nur auf grüne Spiele"},
        Analyse ${esc(s.autopilot.analyse_minuten)} Min. vor Anpfiff${s.probelauf ? " – <strong>Probelauf ist an</strong>: Wettschein wird nur ausgefüllt" : ""}` : "– Analysen und Wetten nur von Hand"}</p>
      ${s.autopilot.letzte_meldung ? `<div class="klein leise">Zuletzt: ${esc(s.autopilot.letzte_meldung)}</div>` : ""}
      <p class="klein leise">Ein- und ausschalten unter <a href="#/einstellungen">Einstellungen → Autopilot</a>. Der PC, die App und der Wettsyndikat-Chrome (bei Tipico eingeloggt) müssen laufen.</p>
    </div>
    <div class="karte">
      <h2>Spieltag laden</h2>
      <p class="klein leise">Lädt alle Spiele der 1. und 2. Bundesliga von FotMob.</p>
      <div class="zeile"><input type="date" id="datum" value="${esc(s.spieltag || heute)}">
      <button class="btn primaer" id="laden">Spieltag laden</button></div>
      <p class="klein leise abstand">Modus: ${s.probelauf ? "<strong>Probelauf</strong> – es wird nichts platziert" : "<strong>Echt</strong> – bestätigte Wetten werden platziert"}.
      Adapter: ${MODELLE.map((m) => `${m} ${esc(s.adapter[m])}`).join(", ")}.</p>
    </div>
  </div>`;
  $("#verbinden").onclick = async () => {
    const r = await aktion("POST", "/api/chrome/verbinden");
    if (r.ok) toast(r.daten.verbunden ? "Mit Chrome verbunden" : "Keine Verbindung – Anleitung beachten", !r.daten.verbunden);
    render();
  };
  $("#ki-pruefen").onclick = async (e) => {
    e.target.disabled = true; e.target.textContent = "prüfe …";
    await aktion("POST", "/api/ki/status", undefined, "KI-Status aktualisiert");
    render();
  };
  $("#login-pruefen").onclick = async (e) => {
    e.target.disabled = true; e.target.textContent = "prüfe …";
    await aktion("POST", "/api/login/pruefen", undefined, "Login-Status aktualisiert");
    render();
  };
  $("#laden").onclick = async (e) => {
    e.target.disabled = true; e.target.textContent = "lade …";
    const r = await aktion("POST", "/api/spieltag/laden", { datum: $("#datum").value });
    e.target.disabled = false; e.target.textContent = "Spieltag laden";
    if (r.ok) { toast(`${r.daten.length} Spiele geladen`); location.hash = "#/spieltag"; }
  };
  $$("[data-reset]").forEach((b) => (b.onclick = async () => { await aktion("POST", `/api/modell/${b.dataset.reset}/limit_zuruecksetzen`); render(); }));
  if (s.erststart_hinweise) erststartDialog();
}

function erststartDialog() {
  modal(`<h2>Zwei wichtige Hinweise vor dem Start</h2>
    <div class="warnbox"><strong>1. AGB prüfen.</strong> Viele Buchmacher verbieten automatisierte Software in ihren AGB.
      Bitte prüfen Sie die AGB von Tipico und die Nutzungsbedingungen Ihrer KI-Abos (Claude, ChatGPT, Gemini), über deren
      lokale Logins die Analysten laufen.</div>
    <div class="warnbox"><strong>2. Nur Spielgeld einzahlen.</strong> Laden Sie nur so viel Guthaben auf das Tipico-Konto,
      wie das System verlieren darf, und setzen Sie in Tipico selbst ein niedriges Einzahlungslimit.</div>
    <p class="klein leise">Der Probelauf ist eingeschaltet: Die App füllt den Wettschein aus, klickt aber nicht auf „Wette platzieren“,
      bis Sie ihn in den Einstellungen bewusst ausschalten. Glücksspiel kann süchtig machen – Hilfe: www.bzga.de / 0800 1 37 27 00.</p>
    <label class="check abstand"><input type="checkbox" id="erst-ok"> Ich habe beide Hinweise gelesen.</label>
    <div class="zeile abstand"><button class="btn primaer" id="erst-weiter" disabled>Verstanden</button></div>`);
  $("#erst-ok").onchange = (e) => ($("#erst-weiter").disabled = !e.target.checked);
  $("#erst-weiter").onclick = async () => { await aktion("POST", "/api/erststart"); modalZu(); statusLaden(); };
}

// ---------------------------------------------------------------------------------------------
// 3.2 Spieltag
let SORT = { feld: "anpfiff", ab: false };
function rundenHtml(fortschritt) {
  return `<span class="runden">` + Object.entries(fortschritt).map(([r, st]) =>
    `<span class="runde" title="Runde ${esc(r)}: ${MODELLE.map((m) => m + " " + (st[m] || "–")).join(", ")}">` +
    MODELLE.map((m) => `<span class="${esc(st[m] || "")}"></span>`).join("") + `</span>`).join("") + `</span>`;
}
function fensterText(s) {
  if (s.minuten_bis_anpfiff <= 5) return `<span class="leise">geschlossen</span>`;
  if (s.minuten_bis_fenster <= 0) return `<span class="pille gruen">offen · noch ${dauer(s.minuten_bis_anpfiff - 5)}</span>`;
  return `in ${dauer(s.minuten_bis_fenster)}`;
}
async function renderSpieltag(_p, still) {
  const r = await api("GET", "/api/spieltag");
  if (!r.ok) { $("#inhalt").innerHTML = `<div class="rotbox">${esc(r.daten?.fehler)}</div>`; return; }
  let spiele = r.daten;
  spiele.sort((a, b) => {
    let x, y;
    if (SORT.feld === "edge") { x = a.bester_edge ?? -9; y = b.bester_edge ?? -9; } else { x = a.anpfiff; y = b.anpfiff; }
    return (x < y ? -1 : x > y ? 1 : 0) * (SORT.ab ? -1 : 1);
  });
  const datum = STATUS?.spieltag;
  const zeilen = spiele.map((s) => {
    const k = s.konsens;
    return `<tr class="klick" data-id="${esc(s.id)}">
      <td><input type="checkbox" class="auswahl" data-id="${esc(s.id)}" ${s.ausgewaehlt ? "checked" : ""}></td>
      <td>${uhr(s.anpfiff)}</td>
      <td class="klein">${esc(s.liga)}</td>
      <td><strong>${esc(s.heim)}</strong> – <strong>${esc(s.auswaerts)}</strong>
        ${s.kaltstart ? `<span class="pille gelb">Kaltstart</span>` : ""}
        <div class="klein leise">${esc(ANALYSE_TEXT[s.analyse_status] || s.analyse_status)}${s.laeuft ? " · läuft" : ""}${s.hinweis ? " · " + esc(s.hinweis) : ""}</div></td>
      <td>${rundenHtml(s.fortschritt)}</td>
      <td class="zahl mono">${k ? `${pct(k["1"], 0)} / ${pct(k["X"], 0)} / ${pct(k["2"], 0)}` : "–"}</td>
      <td class="zahl">${s.bester_edge !== null && s.bester_edge !== undefined ? `${pct(s.bester_edge)} <span class="leise">(${esc(s.bester_tipp)})</span>` : "–"}</td>
      <td>${ampelHtml(s.ampel, s.code, s.grund, true)}</td>
      <td class="klein">${fensterText(s)}</td>
    </tr>`;
  }).join("");
  const pfeil = (f) => SORT.feld === f ? (SORT.ab ? " ▼" : " ▲") : "";
  $("#inhalt").innerHTML = `
    <div class="zeile zwischen"><h1>Spieltag ${datum ? new Date(datum + "T12:00").toLocaleDateString("de-DE") : ""}</h1>
      <div class="zeile"><button class="btn primaer" id="starten">Analyse für ausgewählte Spiele starten</button>
      <a class="btn" href="#/start">Anderes Datum</a></div></div>
    ${spiele.length ? `<div class="karte tab-scroll"><table>
      <thead><tr><th title="abwählen = nicht analysieren">✓</th><th class="sort" data-sort="anpfiff">Anpfiff${pfeil("anpfiff")}</th><th>Liga</th><th>Spiel</th>
      <th>Runden 1–4</th><th class="zahl">Konsens 1 / X / 2</th><th class="sort zahl" data-sort="edge">Bester Edge${pfeil("edge")}</th>
      <th>Ampel</th><th>Wettfenster</th></tr></thead><tbody>${zeilen}</tbody></table></div>
      <p class="klein leise">Grün = alle Regeln erfüllt · Gelb = Analyse läuft oder Aufstellungen fehlen · Rot = mindestens eine Regel verletzt.
      Klick auf eine Zeile öffnet das Spieldetail.</p>`
      : `<div class="karte">Noch kein Spieltag geladen oder keine Spiele an diesem Tag. <a href="#/start">Zum Start</a></div>`}`;
  $$(".auswahl").forEach((c) => {
    c.onclick = (e) => e.stopPropagation();
    c.onchange = () => api("POST", `/api/spiel/${c.dataset.id}/auswahl`, { ausgewaehlt: c.checked });
  });
  $$("tr.klick").forEach((tr) => (tr.onclick = () => (location.hash = `#/spiel/${tr.dataset.id}`)));
  $$("th.sort").forEach((th) => (th.onclick = () => {
    SORT = { feld: th.dataset.sort, ab: SORT.feld === th.dataset.sort ? !SORT.ab : th.dataset.sort === "edge" };
    render(true);
  }));
  const st = $("#starten");
  if (st) st.onclick = async () => {
    const r2 = await aktion("POST", "/api/analyse/starten", {});
    if (r2.ok) toast(r2.daten.gestartet.length ? `Analyse gestartet für ${r2.daten.gestartet.length} Spiel(e)` : "Keine neuen Spiele zu starten");
    render(true);
  };
}

// ---------------------------------------------------------------------------------------------
// 3.3 Spieldetail
const offeneDetails = new Set();
async function renderSpiel(id, still) {
  const r = await api("GET", `/api/spiel/${encodeURIComponent(id)}`);
  if (!r.ok) { $("#inhalt").innerHTML = `<div class="rotbox">${esc(r.daten?.fehler)}</div>`; return; }
  const dk = (await api("GET", `/api/spiel/${encodeURIComponent(id)}/denken`)).daten || {};
  $$("details[data-k]").forEach((d) => (d.open ? offeneDetails.add(d.dataset.k) : offeneDetails.delete(d.dataset.k)));
  const { spiel: s, bewertung: b, runden, chats, pakete, wetten, protokoll } = r.daten;
  const B = b || {};
  const ref = B.referenz || {}, tip = B.tipico || {};
  const quotenZeile = (titel, q, info) => `<tr><td>${titel}</td>${AUSG.map((a) => `<td class="zahl mono">${q ? quote(q[a]) : "–"}</td>`).join("")}<td class="klein leise">${info}</td></tr>`;
  const fairZeile = B.fair ? `<tr><td>Faire Marktwahrscheinlichkeit</td>${AUSG.map((a) => `<td class="zahl mono">${pct(B.fair[a])}</td>`).join("")}<td class="klein leise">Marge ${pct(B.marge)} entfernt</td></tr>` : "";
  const p1 = B.modelle_r1 || {}, pl = B.modelle_letzte || {};
  const zahlenZeilen = MODELLE.map((m) => `<tr><td>${m}${chats[m]?.modellname_ui ? ` <span class="klein leise">(${esc(chats[m].modellname_ui)})</span>` : ""}</td>
      ${AUSG.map((a) => `<td class="zahl mono">${p1[m] ? pp(p1[m][a]) : "–"}</td>`).join("")}
      ${AUSG.map((a) => `<td class="zahl mono">${pl[m] ? pp(pl[m][a]) : "–"}</td>`).join("")}</tr>`).join("") +
    `<tr><td><strong>Konsens</strong></td>${AUSG.map((a) => `<td class="zahl mono"><strong>${B.konsens_r1 ? pct(B.konsens_r1[a]) : "–"}</strong></td>`).join("")}
      ${AUSG.map((a) => `<td class="zahl mono"><strong>${B.konsens ? pct(B.konsens[a]) : "–"}</strong></td>`).join("")}</tr>`;
  const regelCodes = ["E", "R", "S", "G", "Q", "A", "L"];
  const regeln = B.regeln && Object.keys(B.regeln).length ? regelCodes.map((c) => `<tr><td><strong>${c}</strong> <span class="klein leise">${esc(r.daten.regel_texte[c])}</span></td>
      ${AUSG.map((a) => { const x = B.regeln[a][c]; return `<td title="${esc(x.text)}"><span class="${x.ok ? "ok" : "nok"}">${x.ok ? "✓" : "✗"}</span> <span class="klein leise">${esc(x.text)}</span></td>`; }).join("")}</tr>`).join("")
    : `<tr><td colspan="4" class="leise">Regel-Check folgt, sobald Runde 3 und die Quoten vorliegen.</td></tr>`;
  const argumente = MODELLE.map((m) => {
    const a = (B.argumente || {})[m];
    if (!a) return `<div class="karte"><h2>${m}</h2><p class="leise">noch keine Zahlen</p></div>`;
    const anp = (a.anpassungen || []).map((x) => `<li><strong>${esc(x.ausgang)} ${x.prozentpunkte > 0 ? "+" : ""}${komma(x.prozentpunkte, 1)} Pp</strong> – ${esc(x.faktor)}
        <div class="klein leise">Quelle: ${esc(x.quelle || "–")} · eingepreist: ${esc(x.eingepreist)}</div></li>`).join("") || "<li class='leise'>keine Anpassungen</li>";
    return `<div class="karte"><h2>${m} <span class="pille">Runde ${esc(a.runde)}</span> <span class="pille">Sicherheit ${esc(a.sicherheit)}</span> <span class="pille">Tendenz ${esc(a.tendenz)}</span></h2>
      <ul class="klein">${anp}</ul><div class="klein"><strong>Stärkstes Gegenargument:</strong> ${esc(a.gegenargument)}</div></div>`;
  }).join("");
  const chatHtml = MODELLE.map((m) => {
    const rs = runden.filter((x) => x.modell === m);
    const c = chats[m];
    return `<details data-k="chat-${m}" ${offeneDetails.has("chat-" + m) ? "open" : ""}><summary>${m} – ${rs.length} Runde(n)
        ${c?.url && c.url.startsWith("http") ? ` · <a href="${esc(c.url)}" target="_blank" rel="noopener">Chat öffnen</a>` : ""}
        ${c?.modellname_ui ? ` <span class="klein leise">${esc(c.modellname_ui)}</span>` : ""}</summary>
      ${rs.map((x) => `<details data-k="r-${m}-${x.runde}" ${offeneDetails.has(`r-${m}-${x.runde}`) ? "open" : ""}><summary>Runde ${esc(x.runde)} · ${esc(x.status)}${x.fehler ? " · " + esc(x.fehler) : ""} <span class="klein leise">${uhr(x.start)} – ${uhr(x.ende, false)}</span></summary>
        <h3>Prompt</h3><pre class="chat">${esc(x.prompt)}</pre>
        <h3>Antwort</h3><pre class="chat">${esc(x.antwort || "–")}</pre>
        ${x.nachgefragt ? `<h3>Nachfrage (Datenblock)</h3><pre class="chat">${esc(x.nachfrage_antwort || "–")}</pre>` : ""}</details>`).join("")}</details>`;
  }).join("");
  const analyseKnopf = !r.daten.laeuft && !["fertig", "warte_aufstellung"].includes(s.analyse_status)
    ? `<button class="btn primaer" id="analyse">${s.analyse_status === "neu" ? "Analyse starten" : "Analyse fortsetzen"}</button>` : "";
  $("#inhalt").innerHTML = `
    <div class="zeile zwischen"><div><a href="#/spieltag" class="klein">← Spieltag</a>
      <h1>${esc(s.heim)} – ${esc(s.auswaerts)}</h1>
      <div class="leise">${esc(s.liga)} · Anpfiff ${esc(s.anpfiff_text)} · ${esc(ANALYSE_TEXT[s.analyse_status] || s.analyse_status)}${r.daten.laeuft ? " (läuft)" : ""}
      ${s.kaltstart ? ` · <span class="pille gelb">Kaltstart, Mindest-Edge ${pct(B.min_edge, 0)}</span>` : ""} · Advocatus Diaboli: ${esc(s.advocatus || "–")}
      ${s.aufstellungen_offiziell ? " · <span class='pille gruen'>Aufstellungen offiziell</span>" : ""}</div></div>
      <div class="zeile">${analyseKnopf}<button class="btn" id="quoten-lesen">Quoten neu lesen</button>
      <button class="btn primaer" id="zettel">Auf den Wettzettel</button></div></div>
    <div class="karte abstand"><div class="zeile zwischen"><div>${ampelHtml(B.ampel, B.code, B.grund)}</div>
      ${B.empfehlung ? `<div class="kennzahl klein">Empfehlung: ${esc(TIPP[B.empfehlung])} (${esc(B.empfehlung)}) · Mindestquote ${quote(B.mindestquote)}</div>` : ""}</div>
      ${s.hinweis ? `<div class="klein leise">${esc(s.hinweis)}</div>` : ""}</div>
    ${Object.keys(dk).length ? `<div class="karte abstand"><h2>Live-Denken der Analysten</h2><div class="raster">${MODELLE.filter((m) => dk[m]).map((m) =>
      `<div><div class="zeile zwischen"><strong>${m}</strong><span class="klein ${dk[m].fertig ? "leise" : "ok"}">${dk[m].fertig ? "fertig · vor " + dauer(dk[m].alter_s / 60) : "denkt …"}</span></div>
       <pre class="chat denken">${esc(dk[m].text || "(noch kein Denktext – nicht jedes Modell streamt ihn)")}</pre></div>`).join("")}</div></div>` : ""}
    <div class="raster abstand">
      <div class="karte"><h2>Quoten</h2><table>
        <thead><tr><th></th><th class="zahl">1</th><th class="zahl">X</th><th class="zahl">2</th><th>Stand</th></tr></thead>
        ${quotenZeile("Referenz" + (ref.anbieter ? ` (${esc(ref.anbieter)})` : ""), ref.quoten, uhr(ref.zeit))}
        ${fairZeile}
        ${quotenZeile("Tipico", tip.quoten, uhr(tip.zeit))}
        ${B.edge ? `<tr><td>Edge</td>${AUSG.map((a) => `<td class="zahl mono ${B.edge[a] >= B.min_edge ? "ok" : ""}">${pct(B.edge[a])}</td>`).join("")}<td class="klein leise">Konsens × Tipico − 1</td></tr>` : ""}
        ${B.streuung ? `<tr><td>Streuung</td>${AUSG.map((a) => `<td class="zahl mono">${komma(B.streuung[a] * 100, 1)} Pp</td>`).join("")}<td class="klein leise">max − min</td></tr>` : ""}
        ${B.mindestquoten ? `<tr><td>Mindestquote</td>${AUSG.map((a) => `<td class="zahl mono">${quote(B.mindestquoten[a])}</td>`).join("")}<td class="klein leise">(1 + MIN_EDGE) / Konsens</td></tr>` : ""}
      </table>
      <details data-k="manuell" ${offeneDetails.has("manuell") ? "open" : ""}><summary class="klein">Quote manuell eintragen</summary>
        <div class="zeile abstand"><select id="m-art"><option value="referenz">Referenz</option><option value="tipico">Tipico</option></select>
        <input id="m-1" placeholder="1" size="5"><input id="m-x" placeholder="X" size="5"><input id="m-2" placeholder="2" size="5">
        <button class="btn klein" id="m-speichern">Speichern</button></div></details></div>
      <div class="karte"><h2>Zahlen der Modelle</h2><table>
        <thead><tr><th></th><th class="zahl" colspan="3">Runde 1 (H / X / A)</th><th class="zahl" colspan="3">Letzte Runde ${esc(B.basis_runde || "")} (H / X / A)</th></tr></thead>
        ${zahlenZeilen}</table></div>
    </div>
    <div class="karte abstand tab-scroll"><h2>Regel-Check</h2><table><thead><tr><th>Regel</th><th>1 Heimsieg</th><th>X Unentschieden</th><th>2 Auswärtssieg</th></tr></thead>${regeln}</table></div>
    <h3>Argumente kompakt</h3><div class="raster">${argumente}</div>
    <h3>Volle Chatverläufe</h3>${chatHtml || "<p class='leise'>noch keine</p>"}
    <h3>Datenpakete</h3>${pakete.map((p, i) => `<details data-k="p${i}" ${offeneDetails.has("p" + i) ? "open" : ""}><summary>${p.art === "update" ? "Update Runde 4" : "Datenpaket"} · ${uhr(p.zeit)}</summary><pre class="chat">${esc(p.text)}</pre></details>`).join("") || "<p class='leise'>noch keines</p>"}
    <h3>Wetten zu diesem Spiel</h3>${wetten.length ? `<table class="klein">${wetten.map((w) => `<tr><td>#${w.id}</td><td>${statusPille(w.status)}</td><td>${esc(TIPP[w.tipp])}</td><td>${euro(w.einsatz)}</td><td>${w.probelauf ? "Probelauf" : "echt"}</td><td class="leise">${esc(w.grund || "")}</td></tr>`).join("")}</table>` : "<p class='leise'>keine</p>"}
    <details data-k="erg" ${offeneDetails.has("erg") ? "open" : ""}><summary class="klein">Ergebnis manuell eintragen (falls FotMob es nicht liefert)</summary>
      <div class="zeile abstand"><input id="e-h" size="3" placeholder="Heim"> : <input id="e-a" size="3" placeholder="Gast"><button class="btn klein" id="e-speichern">Speichern</button>
      ${s.ergebnis ? `<span class="leise">Eingetragen: ${s.tore_heim}:${s.tore_auswaerts}</span>` : ""}</div></details>
    <details data-k="prot" ${offeneDetails.has("prot") ? "open" : ""}><summary class="klein">Protokoll dieses Spiels</summary>
      <div class="protokoll">${protokoll.map((p) => `<div class="${esc(p.stufe)}">${uhr(p.zeit)} [${esc(p.bereich)}] ${esc(p.nachricht)}${p.screenshot ? ` <a href="/screenshots/${esc(p.screenshot)}" target="_blank">Screenshot</a>` : ""}</div>`).join("")}</div></details>`;
  const an = $("#analyse");
  if (an) an.onclick = async () => { await aktion("POST", "/api/analyse/starten", { spiel_ids: [s.id] }, "Analyse gestartet"); render(true); };
  $("#quoten-lesen").onclick = async (e) => { e.target.disabled = true; e.target.textContent = "lese …"; await aktion("POST", `/api/spiel/${s.id}/quoten_lesen`, undefined, "Quoten aktualisiert"); render(true); };
  $("#zettel").onclick = () => aufWettzettel(s.id);
  $("#m-speichern").onclick = async () => {
    const r2 = await aktion("POST", `/api/spiel/${s.id}/quoten`, { art: $("#m-art").value, "1": $("#m-1").value, "X": $("#m-x").value, "2": $("#m-2").value }, "Quote gespeichert");
    if (r2.ok) render(true);
  };
  $("#e-speichern").onclick = async () => {
    const r2 = await aktion("POST", `/api/spiel/${s.id}/ergebnis`, { tore_heim: parseInt($("#e-h").value, 10), tore_auswaerts: parseInt($("#e-a").value, 10) }, "Ergebnis gespeichert");
    if (r2.ok) render(true);
  };
}

async function aufWettzettel(spielId) {
  let r = await api("POST", "/api/wettzettel", { spiel_id: spielId });
  if (r.status === 409 && r.daten?.warnung === "gegen_empfehlung") {
    const ok = await bestaetigeDialog("Gegen die Empfehlung",
      `<div class="rotbox">Die Ampel steht auf <strong>${esc(r.daten.ampel || "–")}</strong>: ${esc(r.daten.grund || "")}</div>
       <p>Sie können das Spiel trotzdem auswählen. Es wird im Logbuch als <strong>„Übersteuert“</strong> markiert.</p>`,
      "Trotzdem auf den Wettzettel", true);
    if (!ok) return;
    r = await api("POST", "/api/wettzettel", { spiel_id: spielId, uebersteuern: true });
  }
  if (!r.ok) { toast(r.daten?.fehler || "Fehler", true); return; }
  toast("Auf dem Wettzettel");
  location.hash = "#/wettzettel";
}

// ---------------------------------------------------------------------------------------------
// 3.4 Wettzettel + 3.5 Bestätigung
let ZETTEL = null;
function moeglicherGewinn(e) { return zahl(e.einsatz) * zahl(e.mindestquote); }
function zettelSummen() {
  if (!ZETTEL) return;
  const summe = ZETTEL.eintraege.reduce((s, e) => s + (zahl(e.einsatz) || 0), 0);
  const rest = ZETTEL.limits.tageseinsatz_rest;
  const ueberEinzel = ZETTEL.eintraege.some((e) => zahl(e.einsatz) > ZETTEL.max_einsatz + 1e-9 || !(zahl(e.einsatz) > 0));
  const ok = summe <= rest + 1e-9 && !ueberEinzel && !ZETTEL.limits.gesperrt;
  $("#summen").innerHTML = `
    <div class="zeile zwischen"><div>
      <div>Gesamteinsatz: <strong>${euro(summe)}</strong> · heute schon gesetzt ${euro(ZETTEL.limits.tageseinsatz)} · verbleibend ${euro(rest)} von ${euro(ZETTEL.max_tageseinsatz)}</div>
      <div class="${ok ? "ok" : "nok"}">${ok ? "✓ innerhalb aller Limits" : "✗ " + (ZETTEL.limits.gesperrt ? esc(ZETTEL.limits.grund) : ueberEinzel ? `Einsatz pro Wette höchstens ${euro(ZETTEL.max_einsatz)}` : "Tageslimit würde überschritten")}</div></div>
      <button class="btn primaer" id="weiter" ${ok && ZETTEL.eintraege.length ? "" : "disabled"}>Weiter zur Bestätigung</button></div>`;
  const w = $("#weiter");
  if (w) w.onclick = bestaetigungsDialog;
}
async function renderWettzettel() {
  const r = await api("GET", "/api/wettzettel");
  if (!r.ok) return;
  ZETTEL = r.daten;
  const zeilen = ZETTEL.eintraege.map((e, i) => {
    const s = e.spiel;
    const tq = e.tipico?.quoten;
    const warn = e.mindestquote_empfohlen && zahl(e.mindestquote) < e.mindestquote_empfohlen - 1e-9;
    return `<tr data-i="${i}">
      <td><strong>${esc(s.heim)} – ${esc(s.auswaerts)}</strong><div class="klein leise">${esc(s.liga)} · ${esc(s.anpfiff_text)}</div>
        ${ampelHtml(e.ampel, null, null)} ${e.uebersteuert ? `<span class="pille rot">Übersteuert</span>` : ""}</td>
      <td><select data-f="tipp">${AUSG.map((a) => `<option value="${a}" ${e.tipp === a ? "selected" : ""}>${a} – ${TIPP[a]}</option>`).join("")}</select>
        <div class="klein leise">Tipico jetzt: ${tq ? quote(tq[e.tipp]) : "–"}</div></td>
      <td><input type="number" data-f="einsatz" min="0.1" step="0.10" max="${ZETTEL.max_einsatz}" value="${komma(e.einsatz, 2).replace(",", ".")}"> €
        <div class="klein leise">max. ${euro(ZETTEL.max_einsatz)}</div></td>
      <td><input type="number" data-f="mindestquote" min="1.01" step="0.01" value="${Number(e.mindestquote).toFixed(2)}" class="${warn ? "warn" : ""}">
        <div class="klein ${warn ? "nok" : "leise"}">${warn ? "Unter der berechneten Mindestquote " + quote(e.mindestquote_empfohlen) + "!" : "berechnet: " + (e.mindestquote_empfohlen ? quote(e.mindestquote_empfohlen) : "–")}</div></td>
      <td><select data-f="zeitpunkt"><option value="sofort" ${e.zeitpunkt === "sofort" ? "selected" : ""}>sofort</option>
        <option value="fenster" ${e.zeitpunkt === "fenster" ? "selected" : ""}>im Wettfenster nach den Aufstellungen</option></select></td>
      <td class="zahl" data-gewinn>${euro(moeglicherGewinn(e))}<div class="klein leise">mind.</div></td>
      <td><button class="btn klein" data-weg="${e.id}">entfernen</button></td></tr>`;
  }).join("");
  $("#inhalt").innerHTML = `<h1>Wettzettel</h1>
    ${ZETTEL.probelauf ? `<div class="warnbox">Probelauf ist eingeschaltet: Die App füllt den Wettschein bei Tipico aus, platziert aber nichts.</div>` : ""}
    ${ZETTEL.eintraege.length ? `<div class="karte tab-scroll"><table><thead><tr><th>Spiel</th><th>Tipp</th><th>Einsatz</th><th>Mindestquote</th><th>Zeitpunkt</th><th class="zahl">Möglicher Gewinn</th><th></th></tr></thead>
      <tbody>${zeilen}</tbody></table></div><div class="karte abstand" id="summen"></div>`
      : `<div class="karte">Der Wettzettel ist leer. Wählen Sie im <a href="#/spieltag">Spieltag</a> ein Spiel und klicken Sie im Spieldetail auf „Auf den Wettzettel“.</div>`}`;
  if (!ZETTEL.eintraege.length) return;
  zettelSummen();
  $$("tr[data-i]").forEach((tr) => {
    const e = ZETTEL.eintraege[parseInt(tr.dataset.i, 10)];
    $$("[data-f]", tr).forEach((inp) => {
      inp.addEventListener("input", () => {
        e[inp.dataset.f] = inp.value;
        $("[data-gewinn]", tr).innerHTML = `${euro(moeglicherGewinn(e))}<div class="klein leise">mind.</div>`;
        if (inp.dataset.f === "mindestquote") inp.classList.toggle("warn", e.mindestquote_empfohlen && zahl(inp.value) < e.mindestquote_empfohlen - 1e-9);
        zettelSummen();
      });
      inp.addEventListener("change", async () => {
        const felder = { [inp.dataset.f]: inp.value };
        if (inp.dataset.f === "mindestquote" && e.mindestquote_empfohlen && zahl(inp.value) < e.mindestquote_empfohlen - 1e-9) {
          toast("Achtung: Mindestquote liegt unter dem berechneten Wert – der Edge wäre kleiner als MIN_EDGE.", true);
        }
        const r2 = await aktion("PATCH", `/api/wettzettel/${e.id}`, felder);
        if (r2.ok && inp.dataset.f === "tipp") renderWettzettel();
        else if (!r2.ok) renderWettzettel();
      });
    });
  });
  $$("[data-weg]").forEach((b) => (b.onclick = async () => { await aktion("DELETE", `/api/wettzettel/${b.dataset.weg}`); statusLaden(); renderWettzettel(); }));
}

function bestaetigungsDialog() {
  const Z = ZETTEL;
  const summe = Z.eintraege.reduce((s, e) => s + zahl(e.einsatz), 0);
  const zeilen = Z.eintraege.map((e) => `<tr><td><strong>${esc(e.spiel.heim)} – ${esc(e.spiel.auswaerts)}</strong><div class="klein leise">${esc(e.spiel.anpfiff_text)}</div></td>
     <td>${esc(tippLang(e.tipp, e.spiel))} (${e.tipp})${e.uebersteuert ? ` <span class="pille rot">Übersteuert</span>` : ""}</td>
     <td class="zahl">${euro(zahl(e.einsatz))}</td><td class="zahl">${quote(zahl(e.mindestquote))}</td>
     <td class="zahl">mind. ${euro(moeglicherGewinn(e))}</td>
     <td class="klein">${e.zeitpunkt === "fenster" ? "im Wettfenster" : "sofort"}</td></tr>`).join("");
  modal(`<h2>Bestätigung</h2>
    <table class="klein"><thead><tr><th>Spiel</th><th>Tipp</th><th class="zahl">Einsatz</th><th class="zahl">Mindestquote</th><th class="zahl">Möglicher Gewinn</th><th>Zeitpunkt</th></tr></thead>${zeilen}</table>
    <p>Gesamteinsatz: <strong>${euro(summe)}</strong> · verbleibendes Tageslimit danach: <strong>${euro(Z.limits.tageseinsatz_rest - summe)}</strong></p>
    <label class="check"><input type="checkbox" id="probelauf" ${Z.probelauf ? "checked disabled" : "checked"}> <strong>Probelauf</strong> – alles bis zum ausgefüllten Wettschein, aber kein Klick auf „Wette platzieren“</label>
    ${Z.probelauf ? `<div class="klein leise">Der Probelauf ist in den Einstellungen eingeschaltet. Zum echten Setzen dort bewusst ausschalten.</div>` : ""}
    <div class="warnbox klein">Die App setzt genau diese Wetten – nie mehr, nie etwas anderes, nie unter der Mindestquote. Sie bricht bei Login-Seite, Captcha,
      unbekanntem Dialog oder Abweichungen sofort ab.</div>
    <label class="check abstand"><input type="checkbox" id="haken"> Ich bestätige diese Wetten</label>
    <div class="zeile abstand"><button class="btn gefahr" id="setzen" disabled>Jetzt bei Tipico setzen</button><button class="btn" id="abbr">Abbrechen</button></div>`);
  $("#haken").onchange = (e) => ($("#setzen").disabled = !e.target.checked);
  $("#abbr").onclick = modalZu;
  $("#setzen").onclick = async (e) => {
    e.target.disabled = true;
    const r = await aktion("POST", "/api/bestaetigen", { wette_ids: Z.eintraege.map((x) => x.id), probelauf: $("#probelauf").checked, haken: $("#haken").checked });
    if (r.ok) { modalZu(); toast("Bestätigt – Ausführung startet"); location.hash = "#/ausfuehrung"; }
    else e.target.disabled = false;
  };
}

// ---------------------------------------------------------------------------------------------
// 3.6 Ausführung
async function renderAusfuehrung() {
  const r = await api("GET", "/api/ausfuehrung");
  if (!r.ok) return;
  const { wetten, protokoll, wartet_auf_nutzer } = r.daten;
  const zeilen = wetten.map((w) => {
    let aktionen = "";
    if (w.status === "rueckfrage") aktionen = `<div class="zeile abstand"><button class="btn gefahr klein" data-rf="${w.id}" data-a="setzen">Trotzdem setzen</button><button class="btn klein" data-rf="${w.id}" data-a="verwerfen">Verwerfen</button></div>`;
    if (w.status === "unklar") aktionen = `<div class="abstand"><button class="btn klein" data-pr="${w.id}">In „Meine Wetten“ prüfen</button>
      <div class="zeile abstand klein">Ergebnis Ihrer Prüfung: Quote <input size="5" id="uq-${w.id}"> Wett-ID <input size="12" id="ui-${w.id}">
      <button class="btn klein" data-ua="${w.id}" data-p="1">war platziert</button><button class="btn klein" data-ua="${w.id}" data-p="0">nicht platziert</button></div></div>`;
    return `<div class="karte abstand">
      <div class="zeile zwischen"><div><strong>#${w.id} · ${esc(w.spiel.heim)} – ${esc(w.spiel.auswaerts)}</strong> <span class="leise klein">${esc(w.spiel.anpfiff_text)}</span>
        ${w.probelauf ? `<span class="pille gelb">Probelauf</span>` : `<span class="pille">echt</span>`} ${w.automatisch ? `<span class="pille gruen">Autopilot</span>` : ""} ${w.uebersteuert ? `<span class="pille rot">Übersteuert</span>` : ""}</div>
        <div>${statusPille(w.status)}${w.laeuft_jetzt ? " <span class='leise klein'>…</span>" : ""}</div></div>
      <div class="klein">${esc(TIPP[w.tipp])} (${w.tipp}) · Einsatz ${euro(w.einsatz)} · Mindestquote ${quote(w.mindestquote)}
        · gelesene Quote ${quote(w.quote_gelesen)} · <strong>erhaltene Quote ${quote(w.quote_erhalten)}</strong>
        · Wett-ID ${esc(w.wett_id || "–")} · ${w.zeit_platziert ? "platziert " + uhr(w.zeit_platziert) : "bestätigt " + uhr(w.bestaetigt_um)}</div>
      ${w.grund ? `<div class="klein ${["nicht_platziert", "unklar"].includes(w.status) ? "nok" : "leise"}">${esc(w.grund)}</div>` : ""}
      ${aktionen}
      ${(w.screenshot_vor || w.screenshot_nach) ? `<div class="screens">
        ${w.screenshot_vor ? `<a href="/screenshots/${esc(w.screenshot_vor)}" target="_blank"><div class="klein leise">Wettschein vor dem Klick</div><img class="screenshot" src="/screenshots/${esc(w.screenshot_vor)}" loading="lazy"></a>` : ""}
        ${w.screenshot_nach ? `<a href="/screenshots/${esc(w.screenshot_nach)}" target="_blank"><div class="klein leise">Danach / Bestätigung</div><img class="screenshot" src="/screenshots/${esc(w.screenshot_nach)}" loading="lazy"></a>` : ""}</div>` : ""}
    </div>`;
  }).join("");
  $("#inhalt").innerHTML = `<h1>Ausführung</h1>
    ${wartet_auf_nutzer ? `<div class="rotbox"><strong>Die App wartet auf Sie:</strong> ${esc(wartet_auf_nutzer)}</div>` : ""}
    ${zeilen || "<div class='karte'>Noch keine bestätigten Wetten.</div>"}
    <h3>Live-Protokoll (Tipico)</h3><div class="karte protokoll">${protokoll.map((p) => `<div class="${esc(p.stufe)}">${uhr(p.zeit)} ${p.wette_id ? "#" + p.wette_id + " " : ""}${esc(p.nachricht)}${p.screenshot ? ` <a href="/screenshots/${esc(p.screenshot)}" target="_blank">Screenshot</a>` : ""}</div>`).join("") || "<span class='leise'>leer</span>"}</div>`;
  $$("[data-rf]").forEach((b) => (b.onclick = async () => {
    if (b.dataset.a === "setzen" && !(await bestaetigeDialog("Trotzdem setzen?", "Die Ampel hat sich geändert. Die Wette wird als <strong>„Übersteuert“</strong> markiert.", "Ja, setzen", true))) return;
    await aktion("POST", `/api/wette/${b.dataset.rf}/rueckfrage`, { aktion: b.dataset.a }, "Gespeichert");
    render(true);
  }));
  $$("[data-pr]").forEach((b) => (b.onclick = async () => {
    b.disabled = true; b.textContent = "prüfe …";
    const r2 = await aktion("POST", `/api/wette/${b.dataset.pr}/unklar_pruefen`);
    if (r2.ok) toast(r2.daten.geklaert ? "Anhand der Wett-ID in „Meine Wetten“ bestätigt – als platziert verbucht" : (r2.daten.grund || "Prüfung nicht möglich"), !r2.daten.geklaert);
    render(true);
  }));
  $$("[data-ua]").forEach((b) => (b.onclick = async () => {
    const id = b.dataset.ua;
    await aktion("POST", `/api/wette/${id}/unklar_aufloesen`, { platziert: b.dataset.p === "1", quote: $(`#uq-${id}`).value, wett_id: $(`#ui-${id}`).value }, "Gespeichert");
    render(true);
  }));
}

// ---------------------------------------------------------------------------------------------
// 8.1 Logbuch
function filterHtml(id) {
  return `<div class="zeile">von <input type="date" id="${id}-von"> bis <input type="date" id="${id}-bis"><button class="btn" id="${id}-filter">Anwenden</button></div>`;
}
async function renderLogbuch() {
  $("#inhalt").innerHTML = `<div class="zeile zwischen"><h1>Logbuch</h1><div class="zeile">${filterHtml("lb")}<a class="btn primaer" id="csv" href="/api/logbuch.csv">CSV exportieren</a></div></div><div id="lb-tab"></div>`;
  const laden = async () => {
    const q = new URLSearchParams();
    if ($("#lb-von").value) q.set("von", $("#lb-von").value);
    if ($("#lb-bis").value) q.set("bis", $("#lb-bis").value);
    $("#csv").href = "/api/logbuch.csv?" + q;
    const r = await api("GET", "/api/logbuch?" + q);
    if (!r.ok) return;
    const zeilen = r.daten.map((e) => {
      const w = e.wette;
      return `<tr class="klick" data-id="${esc(e.spiel_id)}"><td>${uhr(e.anpfiff)}<div class="klein leise">${esc(e.liga)}</div></td>
        <td>${esc(e.paarung)}${e.kaltstart ? ` <span class="pille gelb">Kaltstart</span>` : ""}</td>
        <td class="mono klein">${e.konsens ? AUSG.map((a) => pct(e.konsens[a], 0)).join(" / ") : "–"}</td>
        <td>${ampelHtml(e.ampel, e.code, null)}</td>
        <td>${esc(e.entscheidung)}</td>
        <td class="klein">${w ? `${esc(TIPP[w.tipp])} · ${euro(w.einsatz)} @ ${quote(w.quote_erhalten)}<div class="leise">ID ${esc(w.wett_id || "–")}</div>` : "–"}</td>
        <td class="klein">${e.schatten ? `${esc(e.schatten.tipp)} @ ${quote(e.schatten.quote)} <span class="leise">(${pct(e.schatten.edge)})</span>` : "–"}</td>
        <td class="mono klein">${e.schluss ? AUSG.map((a) => pct(e.schluss.fair[a], 0)).join(" / ") : "–"}</td>
        <td class="zahl">${e.clv !== null && e.clv !== undefined ? pct(e.clv) : (e.schatten?.clv !== undefined ? `<span class="leise">${pct(e.schatten.clv)}</span>` : "–")}</td>
        <td>${esc(e.endstand || "–")}</td><td class="zahl">${e.gewinn !== null && e.gewinn !== undefined ? euro(e.gewinn) : "–"}</td></tr>`;
    }).join("");
    $("#lb-tab").innerHTML = r.daten.length ? `<div class="karte tab-scroll"><table><thead><tr><th>Anpfiff</th><th>Spiel</th><th>Konsens</th><th>Ampel</th><th>Entscheidung</th><th>Wette</th>
      <th>Schattenwette</th><th>Schlussquote fair</th><th class="zahl">CLV</th><th>Endstand</th><th class="zahl">G/V</th></tr></thead><tbody>${zeilen}</tbody></table></div>
      <p class="klein leise">Jedes analysierte Spiel steht hier, auch ohne Wette. CLV in Grau = Schattenwette. Klick öffnet das Spieldetail mit Chats und Screenshots.</p>`
      : `<div class="karte leise">Noch keine analysierten Spiele.</div>`;
    $$("#lb-tab tr.klick").forEach((tr) => (tr.onclick = () => (location.hash = `#/spiel/${tr.dataset.id}`)));
  };
  $("#lb-filter").onclick = laden;
  await laden();
}

// ---------------------------------------------------------------------------------------------
// 8.2 Auswertung
async function renderAuswertung() {
  $("#inhalt").innerHTML = `<div class="zeile zwischen"><h1>Auswertung</h1>${filterHtml("aw")}</div><div id="aw-inhalt"></div>`;
  const laden = async () => {
    const q = new URLSearchParams();
    if ($("#aw-von").value) q.set("von", $("#aw-von").value);
    if ($("#aw-bis").value) q.set("bis", $("#aw-bis").value);
    const r = await api("GET", "/api/auswertung?" + q);
    if (!r.ok) return;
    const A = r.daten;
    const brierTab = (obj, kons) => `<table class="klein">${MODELLE.map((m) => `<tr><td>${m}</td><td class="zahl mono">${komma(obj[m], 3)}</td></tr>`).join("")}
      ${kons !== undefined ? `<tr><td><strong>Konsens</strong></td><td class="zahl mono"><strong>${komma(kons, 3)}</strong></td></tr>` : ""}</table>`;
    const gruppe = (g) => `${g.anzahl} Wetten (${g.abgerechnet} abgerechnet) · Treffer ${pct(g.trefferquote, 0)} · CLV ${pct(g.clv)} · G/V ${euro(g.gewinn)} · Rendite ${pct(g.rendite)}`;
    const F = A.filter, U = A.uebersteuert;
    const gv = A.gewichte_vorschlag;
    $("#aw-inhalt").innerHTML = `
      ${A.hinweis ? `<div class="rotbox"><strong>Hinweis:</strong> ${esc(A.hinweis)}</div>` : ""}
      <p class="leise">${A.spiele} analysierte Spiele, davon ${A.spiele_mit_ergebnis} mit Ergebnis · ${A.wetten_gesamt} echte Wetten insgesamt.</p>
      <div class="raster">
        <div class="karte"><h2>1 · Durchschnittlicher CLV</h2><div class="kennzahl ${A.clv.mittel > 0 ? "ok" : A.clv.mittel < 0 ? "nok" : ""}">${pct(A.clv.mittel)}</div>
          <div class="klein leise">aus ${A.clv.anzahl} Wetten · Ziel: über 0. Positiver CLV heißt: besser gewettet, als der Markt am Ende stand.</div></div>
        <div class="karte"><h2>2 · Brier-Score (kleiner ist besser)</h2>${brierTab(A.brier.modelle, A.brier.konsens)}<div class="klein leise">${A.brier.anzahl} Spiele, letzte Runde</div></div>
        <div class="karte"><h2>3 · Unentschieden-Check</h2><table class="klein"><tr><td>Vorhergesagt (Ø X im Konsens)</td><td class="zahl">${pct(A.unentschieden.vorhergesagt)}</td></tr>
          <tr><td>Tatsächlicher Anteil</td><td class="zahl">${pct(A.unentschieden.tatsaechlich)}</td></tr></table><div class="klein leise">${A.unentschieden.anzahl} Spiele</div></div>
        <div class="karte"><h2>4 · Debatten-Check</h2><table class="klein"><thead><tr><th></th><th class="zahl">Runde 1</th><th class="zahl">Letzte</th></tr></thead>
          ${MODELLE.map((m) => `<tr><td>${m}</td><td class="zahl mono">${komma(A.debatte.runde1[m], 3)}</td><td class="zahl mono">${komma(A.debatte.letzte[m], 3)}</td></tr>`).join("")}
          <tr><td><strong>Konsens</strong></td><td class="zahl mono">${komma(A.debatte.konsens_runde1, 3)}</td><td class="zahl mono">${komma(A.debatte.konsens_letzte, 3)}</td></tr></table>
          <div class="klein leise">Hilft die Debatte? Dann ist „Letzte“ kleiner als „Runde 1“.</div></div>
        <div class="karte"><h2>5 · Filter-Check</h2><div class="klein"><strong>Gesetzt:</strong> ${gruppe(F.gesetzt)}</div>
          <div class="klein abstand"><strong>Schattenwetten:</strong> ${F.schatten.anzahl} (${F.schatten.abgerechnet} abgerechnet) · Treffer ${pct(F.schatten.trefferquote, 0)} · CLV ${pct(F.schatten.clv)} · G/V je 1 € ${euro(F.schatten.gewinn_je_1e)}</div></div>
        <div class="karte"><h2>6 · Übersteuert-Check</h2><div class="klein"><strong>Gegen die Empfehlung:</strong> ${gruppe(U.uebersteuert)}</div>
          <div class="klein abstand"><strong>Mit der Empfehlung:</strong> ${gruppe(U.empfohlen)}</div></div>
        <div class="karte"><h2>7 · Gewinn und Verlust <span class="pille">zweitrangig</span></h2><div class="kennzahl klein">${euro(A.gewinn_verlust.summe)}</div>
          <div class="klein leise">bei ${euro(A.gewinn_verlust.einsatz)} Einsatz. Ausdrücklich zweitrangig: Kurzfristig entscheidet Zufall, der CLV zeigt die Qualität.</div></div>
        ${gv ? `<div class="karte"><h2>Gewichte-Vorschlag</h2><div class="klein">vom ${esc(gv.datum)} · ${gv.spiele} Spiele · Status: ${esc(gv.status)}</div>
          <table class="klein">${MODELLE.map((m) => `<tr><td>${m}</td><td class="zahl">${komma(gv.gewichte[m], 3)}</td></tr>`).join("")}</table>
          <div class="klein leise">Übernehmen in den Einstellungen.</div></div>` : ""}
      </div>`;
  };
  $("#aw-filter").onclick = laden;
  await laden();
}

// ---------------------------------------------------------------------------------------------
// 8.3 Einstellungen
const FELDER = [
  ["Grenzen (Euro)", [
    ["grenzen.standardeinsatz", "Standardeinsatz", "Vorbelegung im Wettzettel"],
    ["grenzen.max_einsatz", "Maximaler Einsatz pro Wette", ""],
    ["grenzen.max_tageseinsatz", "Maximaler Tageseinsatz", "Summe aller Einsätze pro Tag"],
    ["grenzen.tagesverlustlimit", "Tagesverlustlimit", "danach keine Wette mehr an diesem Tag"],
    ["grenzen.wochenverlustlimit", "Wochenverlustlimit", "danach Pause bis zum nächsten Montag"],
  ]],
  ["Regeln", [
    ["regeln.min_edge", "Mindest-Edge (%)", "Regel E", "pct"],
    ["regeln.min_edge_kaltstart", "Mindest-Edge beim Kaltstart (%)", "", "pct"],
    ["regeln.max_streuung", "Maximale Streuung (Prozentpunkte)", "Regel S"],
    ["regeln.quote_min", "Quotenbereich von", "Regel Q"],
    ["regeln.quote_max", "Quotenbereich bis", ""],
    ["regeln.grund_aehnlichkeit", "Regel G: Ähnlichkeit zweier Gründe (0–1)", "ab diesem Wert gilt ein Grund als von zwei Modellen genannt"],
  ]],
  ["Wettfenster", [
    ["wettfenster.start_minuten_vor_anpfiff", "Wettfenster ab (Minuten vor Anpfiff)", ""],
    ["wettfenster.ende_minuten_vor_anpfiff", "Wettfenster bis (Minuten vor Anpfiff)", ""],
    ["wettfenster.min_minuten_vor_anpfiff", "Keine Wette, wenn Anpfiff näher als (Minuten)", ""],
    ["wettsteuer", "Wettsteuer (%)", "0, solange Tipico die Steuer selbst trägt", "pct"],
  ]],
];
function holeWert(obj, pfad) { return pfad.split(".").reduce((o, k) => (o ? o[k] : undefined), obj); }
async function renderEinstellungen() {
  const r = await api("GET", "/api/einstellungen");
  if (!r.ok) return;
  EINST = r.daten;
  const W = EINST.werte;
  const gruppen = FELDER.map(([titel, felder]) => `<div class="karte"><h2>${titel}</h2><div class="einst-gruppe">
    ${felder.map(([pfad, name, erkl, art]) => {
      const v = holeWert(W, pfad);
      const anzeige = art === "pct" ? +(v * 100).toFixed(4) : v;
      return `<label for="f-${pfad}">${esc(name)}</label><input type="number" step="any" id="f-${pfad}" data-pfad="${pfad}" data-art="${art || ""}" data-alt="${anzeige}" value="${anzeige}">
        ${erkl ? `<div class="erkl klein leise">${esc(erkl)}</div>` : ""}`;
    }).join("")}</div></div>`).join("");
  const gv = EINST.gewichte_vorschlag;
  $("#inhalt").innerHTML = `<h1>Einstellungen</h1>
    <div class="raster">
      <div class="karte"><h2>Probelauf</h2>
        <label class="check"><input type="checkbox" id="f-probelauf" ${W.probelauf ? "checked" : ""}> Probelauf an (kein Klick auf „Wette platzieren“)</label>
        <p class="klein leise">Beim ersten Start an. Ausschalten nur bewusst – die App fragt zusätzlich nach.</p></div>
      <div class="karte"><h2>Autopilot</h2>
        <label class="check"><input type="checkbox" data-pfad="autopilot.aktiv" data-alt="${W.autopilot.aktiv}" ${W.autopilot.aktiv ? "checked" : ""}> Autopilot an – arbeitet ohne Klick</label>
        <div class="einst-gruppe abstand">
          <label>Worauf setzen</label><select data-pfad="autopilot.modus" data-alt="${esc(W.autopilot.modus)}">
            <option value="alle" ${W.autopilot.modus === "alle" ? "selected" : ""}>Jedes analysierte Spiel (bester Tipp)</option>
            <option value="gruen" ${W.autopilot.modus === "gruen" ? "selected" : ""}>Nur grüne Spiele</option></select>
          <label>Einsatz je Wette (€)</label><input type="number" step="0.10" data-pfad="autopilot.einsatz" data-alt="${W.autopilot.einsatz}" value="${W.autopilot.einsatz}">
          <label>Analyse starten (Minuten vor Anpfiff)</label><input type="number" step="1" data-pfad="autopilot.analyse_minuten_vor_anpfiff" data-alt="${W.autopilot.analyse_minuten_vor_anpfiff}" value="${W.autopilot.analyse_minuten_vor_anpfiff}">
          <label>Toleranz Mindestquote (%)</label><input type="number" step="any" data-pfad="autopilot.mindestquote_toleranz" data-art="pct" data-alt="${+(W.autopilot.mindestquote_toleranz * 100).toFixed(4)}" value="${+(W.autopilot.mindestquote_toleranz * 100).toFixed(4)}">
        </div>
        <p class="klein leise">Der Autopilot lädt den Spieltag selbst, startet die Analyse vor Anpfiff (dann sind die Aufstellungen da) und setzt danach den Einsatz bei Tipico.
        Alle harten Sperren gelten: Maximaleinsatz, Tageseinsatz, Tages-/Wochenverlustlimit, eine Wette pro Spiel. Ist der Probelauf an, wird nur der Wettschein ausgefüllt.
        Tipico muss im Wettsyndikat-Chrome eingeloggt bleiben – die App gibt nie selbst ein Passwort ein.</p></div>
      ${gruppen}
      <div class="karte"><h2>Gewichte im Konsens</h2><div class="einst-gruppe">
        ${MODELLE.map((m) => `<label>${m}</label><input type="number" step="0.001" data-pfad="konsens.gewichte.${m}" data-alt="${W.konsens.gewichte[m]}" value="${W.konsens.gewichte[m]}">`).join("")}</div>
        ${gv && gv.status === "offen" ? `<div class="warnbox klein">Vorschlag vom ${esc(gv.datum)} (${gv.spiele} Spiele, Gewicht ∝ 1/Brier): ${MODELLE.map((m) => `${m} ${komma(gv.gewichte[m], 3)}`).join(", ")}
          <button class="btn klein" id="gewichte-ok">Übernehmen</button></div>` : `<p class="klein leise">Ab 50 ausgewerteten Spielen schlägt die App höchstens einmal im Monat neue Gewichte vor.</p>`}</div>
      <div class="karte"><h2>Adapter je Modell</h2><div class="einst-gruppe">
        ${MODELLE.map((m) => `<label><strong>${m}</strong></label><select data-pfad="adapter.${m}" data-alt="${W.adapter[m]}">
            <option value="lokal" ${W.adapter[m] === "lokal" ? "selected" : ""}>Lokaler Login (empfohlen)</option>
            <option value="browser" ${W.adapter[m] === "browser" ? "selected" : ""}>Browser (Chat-Webseite)</option>
            <option value="api" ${W.adapter[m] === "api" ? "selected" : ""}>Offizielle API (Schlüssel)</option></select>
          <label class="klein">Modell (lokal)</label><input data-pfad="ki.${m}.modell" data-alt="${esc(W.ki[m].modell)}" value="${esc(W.ki[m].modell)}">
          <label class="klein">Reasoning-Stufe (lokal)</label><select data-pfad="ki.${m}.effort" data-alt="${esc(W.ki[m].effort)}">${["low", "medium", "high", "xhigh", "max"].map((e) => `<option ${W.ki[m].effort === e ? "selected" : ""}>${e}</option>`).join("")}</select>`).join("")}</div>
        <p class="klein leise">„Lokaler Login“: Claude über das Claude Agent SDK (Claude-Code-Login), ChatGPT über Codex (ChatGPT-Login), Gemini über die Antigravity-CLI (Google-Login). Kein API-Schlüssel, keine Werkzeuge, keine Websuche – reine Analysten mit schema-geprüfter JSON-Antwort. Gemini hängt die Stufe an die Modell-ID an (z. B. gemini-4-neon-medium).</p>
        <details><summary class="klein">Optionen für Browser/API</summary><div class="einst-gruppe abstand">
        ${MODELLE.map((m) => `<label class="klein leise">API-Modell ${m}</label><input data-pfad="api_modelle.${m}" data-alt="${esc(W.api_modelle[m])}" value="${esc(W.api_modelle[m])}">`).join("")}
        <label class="klein">Websuche bei API</label><input type="checkbox" data-pfad="api_modelle.websuche" data-alt="${W.api_modelle.websuche}" ${W.api_modelle.websuche ? "checked" : ""}></div>
        <p class="klein leise">API-Schlüssel speichert die App nicht (Umgebungsvariablen ANTHROPIC_API_KEY, OPENAI_API_KEY, GEMINI_API_KEY).</p></details></div>
      <div class="karte"><h2>Chrome</h2><div class="einst-gruppe"><label>Remote-Debugging-Adresse</label><input data-pfad="chrome.cdp_url" data-alt="${esc(W.chrome.cdp_url)}" value="${esc(W.chrome.cdp_url)}"></div></div>
    </div>
    <div class="zeile abstand"><button class="btn primaer" id="speichern">Einstellungen speichern</button></div>
    <div class="karte abstand"><div class="zeile zwischen"><h2>Seiten-Diagnose</h2><button class="btn" id="diagnose">Selektoren testen</button></div>
      <p class="klein leise">Öffnet jede Seite kurz und zeigt, welche Elemente gefunden werden (nur lesen, nichts wird gesendet oder gesetzt).
      Prompts, Selektoren und Teamnamen stehen in <span class="mono">${esc(EINST.config_ordner)}</span> (prompts.yaml, selektoren.yaml, teams.yaml) – mit einem Texteditor änderbar, danach App neu starten.</p>
      <div id="diag"></div></div>
    ${Object.keys(EINST.modell_limits || {}).length ? `<div class="karte abstand"><h2>Gemeldete Nutzungslimits</h2>${Object.entries(EINST.modell_limits).map(([m, g]) => `<div>${esc(m)}: ${esc(g)} <button class="btn klein" data-reset="${esc(m)}">zurücksetzen</button></div>`).join("")}</div>` : ""}`;

  $("#speichern").onclick = () => einstellungenSpeichern(false);
  const g = $("#gewichte-ok");
  if (g) g.onclick = async () => { await aktion("POST", "/api/gewichte/uebernehmen", undefined, "Gewichte übernommen"); renderEinstellungen(); };
  $$("[data-reset]").forEach((b) => (b.onclick = async () => { await aktion("POST", `/api/modell/${b.dataset.reset}/limit_zuruecksetzen`); renderEinstellungen(); }));
  $("#diagnose").onclick = async (e) => {
    e.target.disabled = true; e.target.textContent = "teste … (öffnet Tabs)";
    const r2 = await aktion("POST", "/api/diagnose");
    e.target.disabled = false; e.target.textContent = "Selektoren testen";
    if (r2.ok) $("#diag").innerHTML = `<table class="klein">${r2.daten.map((d) => `<tr><td>${esc(d.seite)}</td><td>${esc(d.test)}</td><td>${d.ok === true ? "<span class='ok'>✓</span>" : d.ok === false ? "<span class='nok'>✗</span>" : "<span class='leise'>–</span>"}</td><td class="leise">${esc(d.info)}</td></tr>`).join("")}</table>`;
  };
}
async function einstellungenSpeichern(bestaetigt) {
  const aenderungen = {};
  $$("[data-pfad]").forEach((el) => {
    let v = el.type === "checkbox" ? el.checked : el.value;
    const alt = el.dataset.alt;
    if (el.type === "checkbox") { if (String(v) !== alt) aenderungen[el.dataset.pfad] = v; return; }
    if (String(v) === String(alt)) return;
    if (el.dataset.art === "pct") v = zahl(v) / 100;
    aenderungen[el.dataset.pfad] = v;
  });
  const pl = $("#f-probelauf");
  if (pl.checked !== !!EINST.werte.probelauf) aenderungen.probelauf = pl.checked;
  if (!Object.keys(aenderungen).length) { toast("Keine Änderungen"); return; }
  const r = await api("POST", "/api/einstellungen", { aenderungen, bestaetigt });
  if (r.status === 409 && r.daten?.lockerungen) {
    const liste = r.daten.lockerungen.map((l) => `<li><span class="mono">${esc(l.feld)}</span>: ${esc(l.alt)} → <strong>${esc(l.neu)}</strong></li>`).join("");
    const pro = r.daten.lockerungen.some((l) => l.feld === "probelauf");
    modal(`<h2>Zusätzliche Bestätigung</h2><p>Diese Änderungen lockern Grenzwerte:</p><ul>${liste}</ul>
      ${pro ? `<div class="rotbox"><strong>Probelauf aus:</strong> Danach platziert die App bestätigte Wetten wirklich bei Tipico – mit echtem Geld.</div>` : ""}
      ${r.daten.lockerungen.some((l) => l.feld.startsWith("autopilot")) ? `<div class="rotbox"><strong>Autopilot:</strong> Die App analysiert und setzt dann selbstständig, ohne dass Sie etwas bestätigen.</div>` : ""}
      <label class="check"><input type="checkbox" id="lock-ok"> Ich habe das verstanden und will diese Grenzen lockern.</label>
      <div class="zeile abstand"><button class="btn gefahr" id="lock-ja" disabled>Speichern</button><button class="btn" id="lock-nein">Abbrechen</button></div>`);
    $("#lock-ok").onchange = (e) => ($("#lock-ja").disabled = !e.target.checked);
    $("#lock-nein").onclick = modalZu;
    $("#lock-ja").onclick = async () => { modalZu(); await einstellungenSpeichern(true); };
    return;
  }
  if (!r.ok) { toast(r.daten?.fehler || "Fehler", true); return; }
  toast("Gespeichert");
  await statusLaden();
  renderEinstellungen();
}

// ---------------------------------------------------------------------------------------------
$("#notaus").onclick = async () => {
  const b = $("#notaus");
  b.disabled = true;
  const r = await api("POST", "/api/notaus");
  b.disabled = false;
  if (r.ok && r.daten.geschlossen) {
    clearInterval(taktTimer);
    modal(`<h2>NOT-AUS – alles geschlossen</h2>
      <div class="rotbox">Alle Analysen und Wetten sind gestoppt. Der Autopilot ist ausgeschaltet, die KI-Brücke beendet${r.daten.chrome_geschlossen ? ", das Wettsyndikat-Chrome geschlossen" : ""}, und die App beendet sich jetzt.</div>
      <p>Neu starten: <strong>chrome_starten.bat</strong> und <strong>start.bat</strong> im App-Ordner doppelklicken.</p>`);
    return;
  }
  toast(r.ok ? `NOT-AUS: ${r.daten.gestoppt} Aufgaben gestoppt, App-Tabs geschlossen` : "NOT-AUS konnte die App nicht erreichen!", !r.ok);
  await statusLaden();
  render(true);
};
$("#freigeben").onclick = async () => {
  if (!(await bestaetigeDialog("NOT-AUS freigeben?", "Danach arbeiten Zeitpläne wieder. Abgebrochene Analysen und Wetten starten NICHT von selbst neu.", "Freigeben"))) return;
  await aktion("POST", "/api/notaus/freigeben", undefined, "Freigegeben");
  await statusLaden();
  render(true);
};
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal" && !$("#erst-ok") && !$("#modal-inhalt").textContent.includes("alles geschlossen")) modalZu(); });
window.addEventListener("hashchange", () => render());
statusLaden().then(() => render());
const taktTimer = setInterval(takt, 3000);
