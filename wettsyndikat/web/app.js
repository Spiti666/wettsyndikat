"use strict";
/* Wettsyndikat – Oberfläche (sieben Bildschirme + Bestätigungsdialog). */

const MODELLE = ["Claude", "Gemini"];
const AUSG = ["1", "X", "2"];
// Ligen: Kürzel und Länderfarbe für kompakte Anzeige (Reihenfolge = Sortierung im Filter)
const LIGEN = { "1. Bundesliga": ["BL1", "de"], "2. Bundesliga": ["BL2", "de"], "Premier League": ["PL", "en"],
  "Serie A": ["SA", "it"], "LaLiga": ["LL", "es"] };
const ligaReihe = l => { const i = Object.keys(LIGEN).indexOf(l); return i < 0 ? 99 : i; };
const ligaKurz = l => (LIGEN[l] || [l])[0];
const FLAGGEN = new Set(["de", "en", "it", "es"]);   // web/flaggen, aus ProphitBet (MIT-Lizenz)
function ligaChip(l) {
  const [k, c] = LIGEN[l] || [l, "x"];
  const flagge = FLAGGEN.has(c) ? `<img src="/static/flaggen/${c}.png" alt="" width="15" height="10">` : "";
  return `<span class="liga liga-${c}" title="${esc(l)}">${flagge}${esc(k)}</span>`;
}
// Filterleiste nur mit den Ligen, die an diesem Tag spielen
function ligaFilterHtml(liste) {
  const ligen = [...new Set(liste.map(x => x.liga))].sort((a, b) => ligaReihe(a) - ligaReihe(b));
  if (ligen.length < 2 && !ligaFilter) return "";
  return `<div class="datumswahl ligafilter" role="group" aria-label="Liga filtern">${["", ...ligen].map(l =>
    `<button class="tag ${ligaFilter === l ? "aktiv" : ""}" data-liga="${esc(l)}" aria-pressed="${ligaFilter === l}" title="${esc(l || "Alle Ligen")}">${l ? esc(ligaKurz(l)) : "Alle"} <b>${liste.filter(x => !l || x.liga === l).length}</b></button>`).join("")}</div>`;
}
function ligaFilterVerbinden() {
  $$("[data-liga]").forEach(b => b.onclick = () => { ligaFilter = b.dataset.liga; render(true); });
}
const TIPP = { "1": "Heimsieg", "X": "Unentschieden", "2": "Auswärtssieg" };
const STATUS_TEXT = {
  entwurf: "auf dem Wettzettel", bestaetigt: "wartet", wartet_fenster: "wartet auf Wettfenster", laeuft: "läuft", vorbereitung: "Wettschein wird vorbereitet",
  uebermittlung: "Übermittlung läuft", platziert: "platziert", nicht_platziert: "nicht platziert", probelauf_ok: "Probelauf ok", unklar: "unklar – prüfen!",
  rueckfrage: "Rückfrage", verworfen: "verworfen", papier: "nur Papier",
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
  return d.toLocaleString("de-DE", { ...o, timeZone: "Europe/Berlin" });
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
// Listen zeigen die Anzeige-Stufe: Value · knapp · kein Value · Rot (nur A/L) · offen
function ampelAnzeige(s) {
  const z = s.anzeige;
  if (!z) return ampelHtml(s.ampel, s.code, null);
  return `<span class="ampel ${esc(z.stufe)}" title="${esc(z.titel || s.grund || "")}">${esc(z.text)}</span>`;
}
// Starke Quotenbewegung seit der ersten Quote (Frühquoten)
function bewegungHtml(b) {
  if (!b) return "";
  const t = `Quote bewegt: ${TIPP[b.ausgang]} fair ${pct(b.von, 0)} → ${pct(b.nach, 0)} seit ${uhr(b.seit)} – meist gibt es Neuigkeiten (Ausfälle, Rotation)`;
  return `<span class="pille bewegung ${b.pp > 0 ? "hoch" : "runter"}" title="${esc(t)}">${esc(b.ausgang)} ${b.pp > 0 ? "▲" : "▼"} ${komma(Math.abs(b.pp), 1)}</span>`;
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
  if (methode === "GET") opt.signal = AbortSignal.timeout(10000);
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
  const offline = $("#offline");
  if (!r.ok || !r.daten?.zeitplan) {
    offline.hidden = false;
    $("#inhalt").inert = true;
    if (modalOffen() && !$("#erst-ok")) modalZu();
    return false;
  }
  const zurueck = !offline.hidden;
  offline.hidden = true;
  $("#inhalt").inert = false;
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
  if (!STATUS.chrome.verbunden) hinweise.push(`<strong>Chrome nicht verbunden.</strong> <a href="#/start">Verbindung prüfen</a>`);
  if (STATUS.login.Tipico?.ok === false && STATUS.chrome.verbunden && !STATUS.login_hinweise?.Tipico)
    hinweise.push(`<strong>Tipico</strong> · ${esc(STATUS.login.Tipico.grund)} Die Analyse läuft weiter.`);
  if (!zeitplanAktiv(STATUS) && !STATUS.notaus.aktiv)
    hinweise.push("Der Zeitplan hat sich noch nicht oder länger als zwei Minuten nicht gemeldet.");
  const hb = $("#hinweis-band");
  hb.hidden = !hinweise.length;
  hb.innerHTML = hinweise.join(" &nbsp;·&nbsp; ");
  if (zurueck) { toast("Server wieder verbunden"); await render(); }
  return true;
}

// ---------------------------------------------------------------------------------------------
// Scrollpositionen in der Ansicht (Chatverläufe, Tabellen, Protokoll) überstehen das Auffrischen alle 3 s:
// Beim Scrollen merken, nach jedem Neuzeichnen von #inhalt wieder setzen, beim Ansichtswechsel vergessen.
const scrollMerker = new Map();
function scrollSchluessel(el) {
  const k = el.closest("[data-k]");
  const basis = k || $("#inhalt");
  const art = el.tagName + "." + Array.from(el.classList).join(".");
  const gleiche = $$(el.tagName.toLowerCase(), basis).filter((x) => x.tagName + "." + Array.from(x.classList).join(".") === art);
  return (k ? k.dataset.k : "") + "|" + art + "|" + gleiche.indexOf(el);
}
function scrollMerken() {
  $$("#inhalt *").forEach((el) => {
    if (el.scrollHeight > el.clientHeight || el.scrollWidth > el.clientWidth)
      scrollMerker.set(scrollSchluessel(el), [el.scrollTop, el.scrollLeft]);
  });
}
document.addEventListener("scroll", (e) => {
  const el = e.target;
  if (!(el instanceof Element) || !$("#inhalt").contains(el)) return;
  scrollMerker.set(scrollSchluessel(el), [el.scrollTop, el.scrollLeft]);
}, true);
new MutationObserver(() => {
  if (!scrollMerker.size) return;
  $$("#inhalt *").forEach((el) => {
    if (el.scrollHeight <= el.clientHeight && el.scrollWidth <= el.clientWidth) return;
    const s = scrollMerker.get(scrollSchluessel(el));
    if (s) { el.scrollTop = s[0]; el.scrollLeft = s[1]; }
  });
}).observe($("#inhalt"), { childList: true });
window.addEventListener("hashchange", () => scrollMerker.clear());
function textMarkiert() {
  const sel = window.getSelection();
  return !!(sel && !sel.isCollapsed && sel.toString().trim() && $("#inhalt").contains(sel.anchorNode));
}

const ROUTEN = {
  start: { render: renderStart, auto: true },
  spieltag: { render: renderSpieltag, auto: true },
  spiel: { render: renderSpiel, auto: true },
  tipps: { render: renderTipps, auto: true },
  wettzettel: { render: renderWettzettel, auto: false },
  ausfuehrung: { render: renderAusfuehrung, auto: true },
  logbuch: { render: renderLogbuch, auto: false },
  auswertung: { render: renderAuswertung, auto: false },
  einstellungen: { render: renderEinstellungen, auto: false },
  team: { render: renderTeam, auto: false },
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
    else scrollMerken();
    await ROUTEN[r.name].render(r.param, still);
    if (nummer !== renderNummer) {
      // Veraltete Darstellung hat die neuere evtl. überschrieben: War die neuere schon fertig, sofort neu
      // zeichnen – sonst, sobald sie fertig (oder an der überschriebenen Seite gescheitert) ist
      if (fertigNummer === renderNummer) setTimeout(() => render(), 0);
      else veraltetGeschrieben = true;
      return;
    }
    fertigNummer = nummer;
  } finally {
    if (nummer === renderNummer) {
      renderLaeuft = false;
      if (veraltetGeschrieben) { veraltetGeschrieben = false; setTimeout(() => render(), 0); }
    }
  }
}
let veraltetGeschrieben = false;
function eingabeAktiv() {
  const a = document.activeElement;
  return a && ["INPUT", "SELECT", "TEXTAREA"].includes(a.tagName);
}
async function takt() {
  if (taktAktiv) return;
  taktAktiv = true;
  try {
    if (!await statusLaden()) return;
    const r = aktuelleRoute();
    const zettelNeu = r.name === "wettzettel" && ZETTEL && STATUS.wettzettel !== ZETTEL.eintraege.length;
    if ((ROUTEN[r.name].auto || zettelNeu) && !modalOffen() && !eingabeAktiv() && !textMarkiert() && !document.hidden && !aktionAktiv) await render(true);
  } finally { taktAktiv = false; }
}

// ---------------------------------------------------------------------------------------------
// 3.1 Start

let taktAktiv = false, aktionAktiv = false, wahlDatum = null;
const zeitplanAktiv = s => s.zeitplan.aktiv && s.zeitplan.letzter_takt &&
  (Date.parse(s.zeit) - Date.parse(s.zeitplan.letzter_takt)) < 120000;
const pruefstart = s => new Date(Date.parse(s.anpfiff) - STATUS.zeitplan.vorlauf * 60000);
const tagesdatum = d => new Date(d + "T12:00:00").toLocaleDateString("de-DE", {weekday:"long", day:"numeric", month:"long"});
function datumswahl(datum) {
  const tage = [...STATUS.spieltage].reverse().filter(t => Math.abs(Date.parse(t.datum) - Date.parse(datum)) <= 2 * 86400000);
  return `<div class="datumswahl">${tage.map(t =>
    `<button class="tag ${t.datum === datum ? "aktiv" : ""}" data-datum="${esc(t.datum)}" aria-pressed="${t.datum === datum}">
     ${t.datum === STATUS.heute ? "Heute" : new Date(t.datum + "T12:00:00").toLocaleDateString("de-DE", { weekday:"short", day:"numeric", month:"numeric" })}
     <b>${t.anzahl}</b></button>`).join("")}</div>`;
}
function tageVerbinden() {
  $$("[data-datum]").forEach(b => b.onclick = () => {
    wahlDatum = b.dataset.datum === STATUS.heute ? null : b.dataset.datum;
    ligaFilter = "";
    if (aktuelleRoute().name === "start") location.hash = "#/spieltag";
    else render(true);
  });
}
// Laufender Kalender: heute in der Mitte, 15 Tage zurück und 15 voraus, Flaggen der spielenden Länder.
// Die Daten kommen im Hintergrund (FotMob-Spielplan), damit die Übersicht nie darauf wartet.
let KALENDER = null, kalenderHolt = false;
function kalenderAktuell() {
  return KALENDER && KALENDER.heute === STATUS.heute && Date.now() - KALENDER.geholt < 30 * 60000;
}
async function kalenderHolen() {
  if (kalenderHolt || kalenderAktuell()) return;
  kalenderHolt = true;
  try {
    const r = await api("GET", "/api/kalender");
    if (r.ok) KALENDER = { ...r.daten, geholt: Date.now() };
    else if (!KALENDER) KALENDER = { heute: STATUS.heute, tage: [], fehler: { FotMob: r.daten?.fehler || "nicht erreichbar" }, geholt: Date.now() - 25 * 60000 };
  } finally { kalenderHolt = false; }
  const ziel = $("#kalender");
  if (ziel) { ziel.outerHTML = kalenderHtml(); kalenderVerbinden(); }
}
function kalenderHtml() {
  const k = KALENDER && KALENDER.heute === STATUS.heute ? KALENDER : null;
  const kurz = ds => new Date(ds + "T12:00:00").toLocaleDateString("de-DE", { day: "numeric", month: "short" });
  const kopf = `<div class="zeile zwischen"><h2>Kalender</h2><span class="klein leise">${k ? `${esc(kurz(k.von))} – ${esc(kurz(k.bis))}` : "±15 Tage"}</span></div>`;
  if (!k) return `<section class="karte kalender" id="kalender">${kopf}<p class="leise klein">Lade Spielplan …</p></section>`;
  if (!k.tage.length) return `<section class="karte kalender" id="kalender">${kopf}<p class="leise klein">Spielplan nicht erreichbar – neuer Versuch in wenigen Minuten.</p></section>`;
  const tage = new Map(k.tage.map(t => [t.datum, t]));
  const tag0 = new Date(k.von + "T12:00:00"), tagN = new Date(k.bis + "T12:00:00");
  const start = new Date(tag0); start.setDate(start.getDate() - ((start.getDay() + 6) % 7));   // Montag davor
  const ende = new Date(tagN); ende.setDate(ende.getDate() + (6 - (tagN.getDay() + 6) % 7));    // Sonntag danach
  const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const zellen = [];
  for (const d = new Date(start); d <= ende; d.setDate(d.getDate() + 1)) {
    const ds = iso(d), t = tage.get(ds);
    if (!t) { zellen.push(`<span class="ktag leer" aria-hidden="true"></span>`); continue; }
    const laender = [...new Set(t.ligen.map(l => (LIGEN[l.liga] || [l.liga, "x"])[1]))];
    const flaggen = laender.map(c => FLAGGEN.has(c) ? `<img src="/static/flaggen/${c}.png" alt="" width="15" height="10">` : `<i class="kpunkt"></i>`).join("");
    const datumText = d.toLocaleDateString("de-DE", { weekday: "short", day: "numeric", month: "numeric" });
    const titel = t.anzahl
      ? `${datumText}: ` + t.ligen.map(l => `${l.liga} ${l.anzahl}${l.beendet ? ` (${l.beendet} beendet)` : ""}`).join(" · ") +
        (t.geladen ? ` – geladen, öffnet den Spieltag` : ds < k.heute ? "" : ` – klicken zum Laden`)
      : `${datumText}: keine Spiele`;
    const klassen = ["ktag", ds === k.heute ? "heute" : ds < k.heute ? "vergangen" : "", t.anzahl ? "spiele" : "frei", t.geladen ? "geladen" : "",
      d.getDay() === 0 || d.getDay() === 6 ? "wochenende" : "", d.getDate() === 1 ? "monatsanfang" : ""].filter(Boolean).join(" ");
    zellen.push(t.anzahl
      ? `<button class="${klassen}" data-kdatum="${ds}" title="${esc(titel)}" aria-label="${esc(titel)}"${ds === k.heute ? ` aria-current="date"` : ""}>
          <span class="kkopf"><span class="knr">${d.getDate()}</span><b class="kzahl">${t.anzahl}</b></span><span class="kflaggen">${flaggen}</span></button>`
      : `<span class="${klassen}" title="${esc(titel)}"${ds === k.heute ? ` aria-current="date"` : ""}><span class="knr">${d.getDate()}</span></span>`);
  }
  const fehlt = Object.keys(k.fehler || {});
  return `<section class="karte kalender" id="kalender">${kopf}
    <div class="kgitter" role="group" aria-label="Spielkalender">
      ${["Mo","Di","Mi","Do","Fr","Sa","So"].map(w => `<span class="kwtag">${w}</span>`).join("")}
      ${zellen.join("")}
    </div>
    <div class="klegende klein leise"><span><i class="kmuster geladen"></i>geladen</span><span><i class="kmuster spiele"></i>Spiele</span>
      ${fehlt.length ? `<span class="nok" title="${esc(Object.entries(k.fehler).map(([a, b]) => a + ": " + b).join("\n"))}">ohne ${esc(fehlt.map(ligaKurz).join(", "))}</span>` : ""}</div>
  </section>`;
}
function kalenderVerbinden() {
  $$("[data-kdatum]").forEach(b => b.onclick = () => {
    const ds = b.dataset.kdatum, t = KALENDER.tage.find(x => x.datum === ds);
    ligaFilter = "";
    if (t && t.geladen) {
      wahlDatum = ds === STATUS.heute ? null : ds;
      location.hash = "#/spieltag";
      return;
    }
    // Noch nicht geladen: Datum ins Ladefeld übernehmen, der Nutzer startet das Laden selbst
    wahlDatum = ds;
    const feld = $("#datum");
    if (feld) {
      feld.value = ds;
      feld.closest(".karte").scrollIntoView({ behavior: "smooth", block: "center" });
      $("#laden")?.focus({ preventScroll: true });
    }
  });
}
// „Wochenende“: Freitag bis Montag – ab heute, falls schon Fr–Mo, sonst das kommende
function wochenende(heute) {
  const d = new Date(heute + "T12:00:00"), tag = d.getDay();   // 0 = So … 5 = Fr, 6 = Sa
  const start = new Date(d);
  if (![5, 6, 0, 1].includes(tag)) start.setDate(d.getDate() + (5 - tag));
  const ende = new Date(start);
  while (ende.getDay() !== 1) ende.setDate(ende.getDate() + 1);
  const iso = x => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`;
  return [iso(start), iso(ende)];
}
const wochenendeText = heute => { const [a, b] = wochenende(heute); return `Lädt ${tagesdatum(a)} bis ${tagesdatum(b)} – nur Tage mit Spielen`; };

// Tagesbericht (oben in der Übersicht), höchstens jede Minute neu geholt
let TAGESBERICHT = null, berichtHolt = false;
async function tagesberichtHolen() {
  if (berichtHolt || (TAGESBERICHT && Date.now() - TAGESBERICHT.geholt < 60000 && TAGESBERICHT.datum === STATUS.heute)) return;
  berichtHolt = true;
  try {
    const r = await api("GET", "/api/tagesbericht");
    if (r.ok) TAGESBERICHT = { ...r.daten, geholt: Date.now() };
  } finally { berichtHolt = false; }
  const ziel = $("#tagesbericht");
  if (ziel) ziel.outerHTML = tagesberichtHtml();
}
function tagesberichtHtml() {
  const t = TAGESBERICHT;
  if (!t) return `<section class="karte tagesbericht" id="tagesbericht"><h2>Tagesbericht</h2><p class="leise klein">Lade …</p></section>`;
  const h = t.heute, g = t.gestern;
  const ligen = Object.entries(h.je_liga).sort((a, b) => ligaReihe(a[0]) - ligaReihe(b[0])).map(([l, n]) => `${ligaChip(l)} ${n}`).join(" ");
  const fehl = t.ki.modelle.reduce((a, m) => a + m.fehlgeschlagen, 0);
  return `<section class="karte tagesbericht" id="tagesbericht"><div class="zeile zwischen"><h2>Tagesbericht</h2>
      <span class="klein leise">${t.sicherung ? `Sicherung ${t.sicherung === t.datum ? "heute" : esc(t.sicherung)}` : "noch keine Sicherung"}</span></div>
    <div class="bericht">
      <div><h3>Heute</h3><div class="kennzahl">${h.spiele}${h.geplant != null && h.geplant > h.spiele ? `<small class="leise"> / ${h.geplant} geplant</small>` : ""}</div>
        <div class="klein">${ligen || '<span class="leise">kein Spiel geladen</span>'}</div>
        <div class="klein leise">${h.noch_offen ? `${h.noch_offen} noch nicht analysiert · ` : ""}${h.naechster_anpfiff ? `nächster Anpfiff ${uhr(h.naechster_anpfiff, false)}: ${esc(h.naechstes_spiel)}` : "keine Anpfiffe mehr"}</div></div>
      <div><h3>Gestern</h3><div class="kennzahl">${g.tipps ? `${g.tipps_getroffen}/${g.tipps}` : "–"}<small class="leise"> Tipps</small></div>
        <div class="klein">${g.wetten ? `Wetten: <b class="${g.gewinn > 0 ? "ok" : g.gewinn < 0 ? "nok" : ""}">${euro(g.gewinn)}</b> aus ${g.wetten}` : "keine echte Wette"}
          ${g.kombis ? ` · Papier-Kombis ${g.kombis_gewonnen}/${g.kombis} (${euro(g.kombis_gewinn)} je 1 €)` : ""}</div></div>
      <div><h3>KI seit gestern</h3><div class="kennzahl">${t.ki.laeufe}<small class="leise"> Läufe</small></div>
        <div class="klein">${t.ki.modelle.map(m => `${esc(m.name)} Ø ${m.dauer_mittel != null ? dauer(m.dauer_mittel / 60) : "–"}${m.fehlgeschlagen ? ` · <span class="nok">${m.fehlgeschlagen} Fehler</span>` : ""}`).join(" · ") || '<span class="leise">keine</span>'}</div></div>
    </div>
    ${t.warnungen.length ? `<ul class="warnliste klein">${t.warnungen.map(w => `<li>${esc(w)}</li>`).join("")}</ul>` : `<p class="klein ok">Keine Warnungen.${fehl ? "" : ""}</p>`}
  </section>`;
}
function prueftext(s) {
  if (s.ergebnis) return `Endstand ${s.tore_heim} : ${s.tore_auswaerts}`;
  if (s.analyse_status === "fehler" || s.analyse_status === "unvollstaendig") return s.hinweis || "Analyse prüfen";
  if (s.aufstellungen_offiziell) return `Offiziell · ${uhr(s.aufstellungen_zeit, false)}`;
  if (!s.ausgewaehlt) return "Abgewählt";
  if (Date.parse(s.anpfiff) <= Date.parse(STATUS.zeit)) return "Angepfiffen";
  if (s.analyse_status !== "warte_aufstellung") return ANALYSE_TEXT[s.analyse_status] || s.analyse_status;
  if (!zeitplanAktiv(STATUS)) return "Zeitplan prüfen";
  if (s.letzte_pruefung) return `Geprüft um ${uhr(s.letzte_pruefung, false)}`;
  return pruefstart(s) > new Date(STATUS.zeit) ? `Prüfung ab ${uhr(pruefstart(s), false)}` : "Prüfung fällig";
}
function vorschau(spiele) {
  const s = STATUS, zeit = Date.parse(s.zeit);
  const offen = spiele.filter(x => x.ausgewaehlt && x.minuten_bis_anpfiff > 0 && !x.ergebnis);
  const wartet = offen.filter(x => x.analyse_status === "warte_aufstellung" && !x.aufstellungen_offiziell);
  const laeuft = offen.filter(x => x.laeuft);
  const fertig = spiele.filter(x => x.analyse_status === "fertig").length;
  const naechste = wartet[0];
  const gruppe = wartet.filter(x => x.anpfiff === naechste?.anpfiff);
  const vor = naechste && (pruefstart(naechste) - zeit) / 60000;
  let titel = "Tagesstand", wert = `${fertig} von ${spiele.length} fertig`;
  let info = offen.length ? "Details und Bewertungen im Spieltag" : "Heute stehen keine weiteren Spiele an.";
  if (!zeitplanAktiv(s)) {
    titel = "Zeitplan"; wert = s.notaus.aktiv ? "Gestoppt" : "Verbindung prüfen";
    info = "Im Systemstatus sehen Sie, wann der Zeitplan zuletzt aktiv war.";
  } else if (laeuft.length) {
    titel = "Analyse läuft"; wert = `${laeuft.length} ${laeuft.length === 1 ? "Spiel" : "Spiele"}`;
    info = laeuft.map(x => `${x.heim} · ${ANALYSE_TEXT[x.analyse_status] || "in Arbeit"}`).join(" / ");
  } else if (naechste) {
    titel = vor > 0 ? "Nächste Aufstellungsprüfung" : "Offizielle Startelfen ausstehend";
    wert = vor > 0 ? `${uhr(pruefstart(naechste), false)} <small>Uhr</small>` : `Alle ${s.zeitplan.intervall} <small>Minuten</small>`;
    info = `${gruppe.length} ${gruppe.length === 1 ? "Spiel" : "Spiele"} um ${uhr(naechste.anpfiff, false)} Uhr · FotMob und Kicker`;
  } else if (!spiele.length) {
    wert = "Keine Spiele"; info = s.vorbereitung.meldung || "Spieltag über die Datumsauswahl laden.";
  }
  return `<section class="vorschau">
    <div class="feld-text"><div class="rubrik">${esc(titel)}</div>
      <div class="zeitwert">${wert}${vor > 0 && !laeuft.length && zeitplanAktiv(s) ? `<span class="restzeit">in ${dauer(Math.ceil(vor))}</span>` : ""}</div>
      <div class="feld-sub">${esc(info)}</div>
    </div>
    <div class="bilanz">
      ${[[spiele.length, "Spiele"], [wartet.length, "Warten auf Startelf"], [fertig, "Fertig analysiert"], [s.wettzettel, "Im Wettzettel"]].map(([n, label]) =>
        `<div><b>${n}</b><span>${label}</span></div>`).join("")}
    </div>
  </section>`;
}
function zustand(name, ok, text, grund = "") {
  return `<div class="dienst" title="${esc(grund)}"><span>${esc(name)}</span>
    <span class="signal ${ok === true ? "an" : ok === false ? "aus" : ""}">${esc(text)}</span></div>`;
}
function systemkarte(s) {
  const L = s.limits, verbunden = s.chrome.verbunden;
  const limits = Object.entries(s.modell_limits || {}).map(([m, g]) =>
    `<div class="rotbox">${esc(m)} · ${esc(g)} <button class="btn klein" data-reset="${esc(m)}">Zurücksetzen</button></div>`).join("");
  const z = !!zeitplanAktiv(s);
  return `<aside class="seitenleiste">
    ${kalenderHtml()}
    <section class="karte"><div class="zeile zwischen"><h2>Systemstatus</h2>
      <button class="btn klein" id="login-pruefen">Status prüfen</button></div>
      ${zustand("Zeitplan", z, z ? "Aktiv" : "Prüfen")}
      ${zustand("Chrome", verbunden, verbunden ? "Verbunden" : "Getrennt", s.chrome.fehler)}
      ${["Tipico","FotMob"].map(k => {
        const a = s.login[k];
        return zustand(k, a.ok, a.ok === null ? "Ungeprüft" : a.ok ? (k === "Tipico" ? "Angemeldet" : "Erreichbar") : "Prüfen", a.grund);
      }).join("")}
      ${zustand("KI-Brücke", !!s.ki.laeuft, s.ki.laeuft ? "Verbunden" : "Prüfen", s.ki.fehler)}
      <p class="klein leise">Letzter Takt um ${s.zeitplan.letzter_takt ? new Date(s.zeitplan.letzter_takt).toLocaleTimeString("de-DE", {timeZone:"Europe/Berlin"}) : "–"} Uhr · Logins ${uhr(s.status_zeit, false)}</p>
      ${!verbunden ? `<div class="warnbox klein">Öffnen Sie bei Bedarf chrome_starten.bat. ${esc(s.chrome.fehler)}</div>` : ""}
      ${Object.entries(s.login).filter(([,v]) => v.ok === false).map(([k,v]) => `<p class="klein nok">${esc(k)} · ${esc(v.grund)}</p>`).join("")}
      <button class="btn klein" id="verbinden">${verbunden ? "Chrome neu verbinden" : "Chrome verbinden"}</button>
    </section>
    <section class="karte"><div class="zeile zwischen"><h2>Analysten</h2><button class="btn klein" id="ki-pruefen">KI-Status prüfen</button></div>
      ${MODELLE.map(m => {
        const k = s.ki.modelle[m], lokal = k.adapter === "lokal", ok = lokal ? k.ok : s.login[m].ok;
        return `<div class="modell">${zustand(m,ok,ok ? "Bereit" : ok === false ? "Prüfen" : "Ungeprüft",k.detail)}
          <div class="klein leise">${lokal ? `${esc(k.modell)} · ${esc(k.effort)}` : esc(k.adapter)}</div></div>`;
      }).join("")}${limits}
      ${s.ki.fehler ? `<p class="klein nok">${esc(s.ki.fehler)}</p>` : ""}
    </section>
    <section class="karte"><div class="zeile zwischen"><h2>Tipico & Limits</h2><span class="klein leise">Heute</span></div>
      <div class="kennzahl">${euro(s.kontostand)}</div><span class="klein leise">Kontostand · ${uhr(s.status_zeit)}</span>
      ${[["Tageseinsatz", L.tageseinsatz_rest, L.max_tageseinsatz],["Tagesverlustlimit",L.tagesverlust_rest,L.tagesverlustlimit],["Wochenverlustlimit",L.wochenverlust_rest,L.wochenverlustlimit]].map(([label,rest,max]) =>
        `<div class="limit"><span>${label}</span><b>${euro(rest)} frei</b><progress aria-label="${label}" value="${Math.max(0, max-rest)}" max="${max || 1}"></progress><span>von ${euro(max)}</span></div>`).join("")}
      ${L.gesperrt ? `<div class="rotbox">${esc(L.grund)}</div>` : ""}
    </section>
  </aside>`;
}
function betrieb(s) {
  return `<div class="betrieb"><span class="signal ${s.vorbereitung.aktiv || s.autopilot.aktiv ? "an" : ""}">
      ${s.autopilot.aktiv ? "Wett-Autopilot aktiv" : s.vorbereitung.aktiv ? "Automatische Vorbereitung" : "Manuelle Vorbereitung"}</span>
    <span>${s.autopilot.aktiv ? `Automatischer Auftrag · ${euro(s.autopilot.einsatz)}` : "Manuelle Bestätigung"}</span>
    <a href="#/einstellungen">${s.probelauf ? "Probelauf" : "Echtbetrieb"}</a></div>`;
}
async function renderStart() {
  const s = STATUS;
  if (!s) return;
  const r = await api("GET", `/api/spieltag?datum=${s.heute}`);
  if (!r.ok) return;
  const spiele = r.daten;
  $("#inhalt").innerHTML = `
    <div class="seitentitel"><h1>${esc(tagesdatum(s.heute))}</h1>${datumswahl(s.heute)}</div>
    <div class="uebersicht">
      <div class="hauptspalte">
        ${tagesberichtHtml()}
        ${vorschau(spiele)}
        ${betrieb(s)}
        <section class="karte liste">
          <div class="listen-kopf"><h2>Heutige Spiele</h2><a href="#/spieltag" id="heute-zeigen">Zum Spieltag →</a></div>
          ${spiele.length ? spiele.map(x => `<a class="spiel-kurz" href="#/spiel/${encodeURIComponent(x.id)}">
            <div class="anpfiff"><b>${uhr(x.anpfiff, false)}</b>${ligaChip(x.liga)}</div>
            <div class="paar"><b>${esc(x.heim)} <span>–</span> ${esc(x.auswaerts)}</b><small>${esc(prueftext(x))}</small></div>
            ${rundenHtml(x.fortschritt)}
            ${ampelAnzeige(x)}${bewegungHtml(x.bewegung)}
            <span class="weiter" aria-hidden="true">›</span></a>`).join("") : `<p class="leise">Kein Spiel für heute geladen.</p>`}
        </section>
        <div class="karte zeile zwischen"><div><h2>Spieltag laden</h2><span class="klein leise" title="${esc(Object.keys(LIGEN).join(", "))}">${Object.values(LIGEN).map(v => v[0]).join(" · ")} · FotMob</span></div>
          <div class="zeile"><input type="date" id="datum" aria-label="Datum des Spieltags" value="${esc(wahlDatum || s.heute)}">
          <button class="btn primaer" id="laden">Spieltag laden</button>
          <button class="btn" id="wochenende" title="${esc(wochenendeText(s.heute))}">Wochenende laden</button></div></div>
      </div>
      ${systemkarte(s)}
    </div>`;
  tageVerbinden();
  kalenderVerbinden();
  kalenderHolen();
  tagesberichtHolen();
  $("#wochenende").onclick = async e => {
    const [von, bis] = wochenende(s.heute);
    aktionAktiv = true;
    e.currentTarget.disabled = true;
    e.currentTarget.textContent = "Lade Fr–Mo …";
    try {
      const r2 = await aktion("POST", "/api/spieltage/laden", { von, bis });
      if (r2.ok) {
        const t = r2.daten.tage.filter(x => x.anzahl);
        toast(`${r2.daten.gesamt} Spiele an ${t.length} Tagen geladen${r2.daten.tage.some(x => x.fehler) ? " – ein Tag mit Fehler, siehe Protokoll" : ""}`);
        KALENDER = null;
        if (t.length) { wahlDatum = t[0].datum === STATUS.heute ? null : t[0].datum; location.hash = "#/spieltag"; }
        else render(true);
      }
    } finally { aktionAktiv = false; }
  };
  $("#heute-zeigen").onclick = () => { wahlDatum = null; ligaFilter = ""; };
  $("#datum").onchange = e => { wahlDatum = e.target.value || null; };
  const ausfuehren = (id, url, text) => {
    $(id).onclick = async e => {
      aktionAktiv = true;
      e.currentTarget.disabled = true;
      e.currentTarget.textContent = id === "#laden" ? "Lade …" : "Prüfe …";
      try {
        const datum = $("#datum").value;
        const r2 = await aktion("POST", url, id === "#laden" ? {datum} : undefined, text);
        if (r2.ok && id === "#laden") {
          wahlDatum = datum;
          location.hash = "#/spieltag";
        } else if (await statusLaden()) render(true);
      } finally { aktionAktiv = false; }
    };
  };
  ausfuehren("#verbinden", "/api/chrome/verbinden", "Chrome-Verbindung geprüft");
  ausfuehren("#ki-pruefen", "/api/ki/status", "KI-Status aktualisiert");
  ausfuehren("#login-pruefen", "/api/login/pruefen", "Anmeldungen geprüft");
  ausfuehren("#laden", "/api/spieltag/laden", "Spieltag geladen");
  $$("[data-reset]").forEach(b => b.onclick = async () => {
    await aktion("POST", `/api/modell/${b.dataset.reset}/limit_zuruecksetzen`);
    await statusLaden(); render();
  });
  if (s.erststart_hinweise && !modalOffen()) erststartDialog();
}

function erststartDialog() {
  modal(`<h2>Zwei wichtige Hinweise vor dem Start</h2>
    <div class="warnbox"><strong>1. AGB prüfen.</strong> Viele Buchmacher verbieten automatisierte Software in ihren AGB.
      Bitte prüfen Sie die AGB von Tipico und die Nutzungsbedingungen Ihrer KI-Abos (Claude und Gemini), über deren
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
  return `<span class="runden">` + Object.entries(fortschritt).map(([r, st]) => {
    const text = `Runde ${r} · ${MODELLE.map(m => m + " " + (st[m] || "ausstehend")).join(", ")}`;
    const status = MODELLE.every(m => st[m] === "fertig") ? "erledigt" :
      MODELLE.some(m => ["fehlgeschlagen","abgebrochen"].includes(st[m])) ? "problem" :
      MODELLE.some(m => st[m]) ? "jetzt" : "";
    return `<span class="runde ${status}" aria-label="${esc(text)}" title="${esc(text)}">${esc(r)}</span>`;
  }).join("") + `</span>`;
}
function fensterText(s) {
  const ende = STATUS.zeitplan.fenster_ende;
  if (s.minuten_bis_anpfiff <= ende) return `<span class="leise">geschlossen</span>`;
  if (s.minuten_bis_fenster <= 0) return `<span class="pille gruen">noch ${dauer(s.minuten_bis_anpfiff - ende)}</span>`;
  return `in ${dauer(s.minuten_bis_fenster)}`;
}
function konsensHtml(k) {
  if (!k) return "–";
  return `<div class="verteilung">${AUSG.map(a => `<span>${komma(k[a]*100, 0)} %</span>`).join("")}</div>
    <div class="balken" aria-hidden="true">${AUSG.map(a => `<i style="flex:${Number(k[a])}"></i>`).join("")}</div>`;
}
let ligaFilter = "";
async function renderSpieltag() {
  if (!STATUS) return;
  const datum = wahlDatum || (STATUS.spieltage.some(t => t.datum === STATUS.heute) ? STATUS.heute : STATUS.spieltag || STATUS.heute);
  const r = await api("GET", `/api/spieltag?datum=${encodeURIComponent(datum)}`);
  if (!r.ok) { $("#inhalt").innerHTML = `<div class="rotbox">${esc(r.daten?.fehler)}</div>`; return; }
  const spiele = r.daten.filter(x => !ligaFilter || x.liga === ligaFilter);
  spiele.sort((a, b) => {
    let x, y;
    if (SORT.feld === "edge") { x = a.bester_edge ?? -9; y = b.bester_edge ?? -9; } else { x = a.anpfiff; y = b.anpfiff; }
    return (x < y ? -1 : x > y ? 1 : 0) * (SORT.ab ? -1 : 1);
  });
  const zeilen = spiele.map(s => {
    const q = s.tipico?.quoten;
    return `<tr class="klick" data-id="${esc(s.id)}">
      <td class="auswahl-feld"><input type="checkbox" class="auswahl" aria-label="${esc(s.heim)} gegen ${esc(s.auswaerts)} auswählen" data-id="${esc(s.id)}" ${s.ausgewaehlt ? "checked" : ""}></td>
      <td class="anpfiff"><b>${uhr(s.anpfiff,false)}</b>${ligaChip(s.liga)}</td>
      <td class="paar"><a href="#/spiel/${encodeURIComponent(s.id)}">${esc(s.heim)} <span>–</span> ${esc(s.auswaerts)}</a>
        ${s.kaltstart ? `<span class="pille gelb">Kaltstart</span>` : ""}
        <small>${esc(prueftext(s))}${s.laeuft ? " · läuft" : ""}</small>
        ${s.entwurf ? '<a href="#/wettzettel" class="pille">Entwurf ansehen →</a>' : ""}</td>
      <td class="phasen">${rundenHtml(s.fortschritt)}</td>
      <td class="prognose" data-label="Konsens 1 / X / 2" data-kurz="">${konsensHtml(s.konsens)}${s.prognose ? `<small class="tippzeile">Tipp ${tippMarke(s.prognose)}</small>` : ""}</td>
      <td class="quoten" data-label="Tipico 1 / X / 2" data-kurz="Tipico">${q ? AUSG.map(a => quote(q[a])).join(" · ") : "–"}<small>${s.tipico?.zeit ? uhr(s.tipico.zeit) : ""}</small></td>
      <td class="edge zahl" data-label="Bester Edge" data-kurz="Edge">${s.bester_edge != null ? `${pct(s.bester_edge)} <span class="leise">(${esc(s.bester_tipp)})</span>` : "–"}</td>
      <td class="bewertung">${ampelAnzeige(s)}${bewegungHtml(s.bewegung)}${s.ampel === "gruen" ? `<small>ab ${quote(s.mindestquote)}</small>` : ""}</td>
      <td class="fenster klein" data-label="Wettfenster" data-kurz="">${fensterText(s)}</td>
    </tr>`;
  }).join("");
  const pfeil = f => SORT.feld === f ? (SORT.ab ? " ↓" : " ↑") : "";
  $("#inhalt").innerHTML = `
    <div class="seitentitel"><h1>Spieltag <span>${esc(tagesdatum(datum))}</span></h1>${datumswahl(datum)}</div>
    <div class="zeile zwischen werkzeuge">
      <div class="zeile">${ligaFilterHtml(r.daten)}
        ${spiele.length ? `<span class="klein leise auswahl-alle">Auswahl${ligaFilter ? ` ${esc(ligaKurz(ligaFilter))}` : ""}:
          <button class="linkknopf" data-alle="1">alle</button> · <button class="linkknopf" data-alle="0">keine</button></span>` : ""}</div>
      <div class="zeile"><a class="btn" href="#/start">Anderes Datum</a>
      <button class="btn primaer" id="starten">Auswahl analysieren</button></div></div>
    ${spiele.length ? `<div class="karte spieltabelle tab-scroll"><table>
      <thead><tr><th title="Spiele für die Analyse wählen">✓</th><th><button class="sort" data-sort="anpfiff">Anpfiff${pfeil("anpfiff")}</button></th><th>Partie</th>
      <th>Runden</th><th>Konsens 1 / X / 2</th><th>Tipico 1 / X / 2</th><th class="zahl"><button class="sort" data-sort="edge">Bester Edge${pfeil("edge")}</button></th>
      <th>Ampel</th><th>Wettfenster</th></tr></thead><tbody>${zeilen}</tbody></table></div>
      <p class="klein leise legende"><span class="ampel gruen">Value</span> alle Regeln erfüllt ·
        <span class="ampel knapp">knapp</span> Edge positiv, eine Regel knapp verfehlt ·
        <span class="ampel neutral">kein Value</span> Tipico zahlt weniger als fair (der Normalfall) ·
        <span class="ampel rot">Rot</span> Analyse oder Limit blockiert ·
        <span class="ampel gelb">offen</span> Bewertung läuft. Mauszeiger auf die Stufe zeigt den Grund.</p>`
      : `<div class="karte">Keine Spiele für diese Auswahl. <a href="#/start">Zur Übersicht</a></div>`}
    ${betrieb(STATUS)}`;
  tageVerbinden();
  ligaFilterVerbinden();
  $$("[data-alle]").forEach(b => b.onclick = async () => {
    const an = b.dataset.alle === "1";
    const ziel = spiele.filter(x => !!x.ausgewaehlt !== an);
    for (const x of ziel) {
      const r2 = await api("POST", `/api/spiel/${encodeURIComponent(x.id)}/auswahl`, { ausgewaehlt: an });
      if (!r2.ok) { toast(r2.daten?.fehler || "Auswahl nicht geändert", true); break; }
    }
    if (ziel.length) toast(`${ziel.length} Spiel${ziel.length === 1 ? "" : "e"} ${an ? "ausgewählt" : "abgewählt"}`);
    render(true);
  });
  $$(".auswahl").forEach(c => {
    c.onchange = async () => {
      const r2 = await aktion("POST", `/api/spiel/${c.dataset.id}/auswahl`, { ausgewaehlt: c.checked });
      if (!r2.ok) c.checked = !c.checked;
      else render(true);
    };
  });
  $$("tr.klick").forEach(tr => tr.onclick = e => {
    if (!e.target.closest("a, input, .auswahl-feld")) location.hash = `#/spiel/${tr.dataset.id}`;
  });
  $$("[data-sort]").forEach(th => th.onclick = () => {
    SORT = { feld: th.dataset.sort, ab: SORT.feld === th.dataset.sort ? !SORT.ab : th.dataset.sort === "edge" };
    render(true);
  });
  $("#starten").onclick = async () => {
    const ids = $$(".auswahl:checked").map(c => c.dataset.id);
    if (!ids.length) return toast("Bitte mindestens ein Spiel auswählen.");
    const r2 = await aktion("POST", "/api/analyse/starten", { spiel_ids: ids });
    if (r2.ok) toast(r2.daten.gestartet.length ? `Analyse gestartet für ${r2.daten.gestartet.length} Spiel(e)` : "Keine neuen Spiele zu starten");
    render(true);
  };
}

// 3.3 Spieldetail
const offeneDetails = new Set();
function startelfen({spiel, aufstellung: elf, letzte_pruefung, fortschritt}) {
  const komplett = elf?.vorhanden && ["heim","auswaerts"].every(k => elf[k]?.startelf?.length === 11);
  const offiziell = komplett && elf.offiziell;
  const quelle = elf?.quelle === "kicker.de" ? "Kicker" : "FotMob";
  const pruefung = letzte_pruefung ? `Zuletzt geprüft am ${uhr(letzte_pruefung)}` : `Prüfung ab ${uhr(pruefstart(spiel))}`;
  const stand = offiziell ? spiel.aufstellungen_zeit : elf?.stand;
  const letzte = String(elf?.typ || "").toLowerCase() === "laststarting11";
  const text = offiziell ? "Offizielle Startelfen" : komplett ? (letzte ? "Letzte Startelfen (noch keine Prognose)" : "Voraussichtliche Startelfen") : "Startelfen ausstehend";
  return `<section class="karte abstand aufstellungen"><div class="zeile zwischen">
      <h2>${text} ${komplett ? `<span class="pille ${offiziell ? "gruen" : ""}">${quelle} · ${uhr(stand)}</span>` : ""}</h2>
      ${rundenHtml(fortschritt)}</div>
      ${komplett ? `<div class="elfen">${["heim","auswaerts"].map(k =>
        `<div><b>${esc(spiel[k])}</b> ${elf[k].formation ? esc(elf[k].formation) : ""}
        <p>${elf[k].startelf.map(esc).join(" · ")}</p></div>`).join("")}</div>` : ""}
      ${!offiziell && spiel.analyse_status === "warte_aufstellung" ? `<div class="klein leise">${spiel.ausgewaehlt ? pruefung + " Uhr · Runde 4 startet mit beiden bestätigten Startelfen." : "Dieses Spiel wurde abgewählt."}</div>` : ""}
    </section>`;
}
async function renderSpiel(id, still) {
  const r = await api("GET", `/api/spiel/${encodeURIComponent(id)}`);
  if (!r.ok) { $("#inhalt").innerHTML = `<div class="rotbox">${esc(r.daten?.fehler)}</div>`; return; }
  const dk = (await api("GET", `/api/spiel/${encodeURIComponent(id)}/denken`)).daten || {};
  $$("details[data-k]").forEach((d) => (d.open ? offeneDetails.add(d.dataset.k) : offeneDetails.delete(d.dataset.k)));
  const { spiel: s, bewertung: b, runden, chats, pakete, wetten, protokoll } = r.daten;
  const entwurf = wetten.some(w => w.status === "entwurf");
  const B = b || {};
  const ref = B.referenz || {}, tip = B.tipico || {};
  const quotenZeile = (titel, q, info) => `<tr><td>${titel}</td>${AUSG.map((a) => `<td class="zahl mono">${q ? quote(q[a]) : "–"}</td>`).join("")}<td class="klein leise">${info}</td></tr>`;
  const fairZeile = B.fair ? `<tr><td>Faire Marktwahrscheinlichkeit</td>${AUSG.map((a) => `<td class="zahl mono">${pct(B.fair[a])}</td>`).join("")}<td class="klein leise">Marge ${pct(B.marge)} entfernt</td></tr>` : "";
  const p1 = B.modelle_r1 || {}, pl = B.modelle_letzte || {};
  const ergebnisModelle = B.archiviert ? ["Claude", "GPT", "Gemini"] : MODELLE;
  const zahlenZeilen = ergebnisModelle.map((m) => `<tr><td>${esc(m)}${chats[m]?.modellname_ui ? ` <span class="klein leise">(${esc(chats[m].modellname_ui)})</span>` : ""}</td>
      ${AUSG.map((a) => `<td class="zahl mono">${p1[m] ? pp(p1[m][a]) : "–"}</td>`).join("")}
      ${AUSG.map((a) => `<td class="zahl mono">${pl[m] ? pp(pl[m][a]) : "–"}</td>`).join("")}</tr>`).join("") +
    `<tr><td><strong>Konsens</strong></td>${AUSG.map((a) => `<td class="zahl mono"><strong>${B.konsens_r1 ? pct(B.konsens_r1[a]) : "–"}</strong></td>`).join("")}
      ${AUSG.map((a) => `<td class="zahl mono"><strong>${B.konsens ? pct(B.konsens[a]) : "–"}</strong></td>`).join("")}</tr>`;
  const regelCodes = ["E", "U", "R", "S", "G", "Q", "A", "L"].filter(c => B.regeln && AUSG.some(a => B.regeln[a]?.[c]));
  const regeln = B.regeln && Object.keys(B.regeln).length ? regelCodes.map((c) => `<tr><td><strong>${c}</strong> <span class="klein leise">${esc(r.daten.regel_texte[c] || "")}</span></td>
      ${AUSG.map((a) => { const x = B.regeln[a][c]; if (!x) return "<td class='leise'>–</td>"; return `<td title="${esc(x.text)}"><span class="${x.ok ? "ok" : "nok"}">${x.ok ? "✓" : "✗"}</span> <span class="klein leise">${esc(x.text)}</span></td>`; }).join("")}</tr>`).join("")
    : `<tr><td colspan="4" class="leise">Regel-Check folgt, sobald Runde 3 und die Quoten vorliegen.</td></tr>`;
  const argumente = ergebnisModelle.map((m) => {
    const a = (B.argumente || {})[m];
    if (!a) return `<div class="karte"><h2>${m}</h2><p class="leise">noch keine Zahlen</p></div>`;
    const anp = (a.anpassungen || []).map((x) => `<li><strong>${esc(x.ausgang)} ${x.prozentpunkte > 0 ? "+" : ""}${komma(x.prozentpunkte, 1)} Pp</strong> – ${esc(x.faktor)}
        <div class="klein leise">Quelle: ${esc(x.quelle || "–")} · eingepreist: ${esc(x.eingepreist)}</div></li>`).join("") || "<li class='leise'>keine Anpassungen</li>";
    return `<div class="karte"><h2>${m} <span class="pille">Runde ${esc(a.runde)}</span> <span class="pille">Sicherheit ${esc(a.sicherheit)}</span> <span class="pille">Tendenz ${esc(a.tendenz)}</span></h2>
      <ul class="klein">${anp}</ul><div class="klein"><strong>Stärkstes Gegenargument:</strong> ${esc(a.gegenargument)}</div></div>`;
  }).join("");
  const chatHtml = ergebnisModelle.map((m) => {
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
      <h1>${teamLink(s.heim)} – ${teamLink(s.auswaerts)}</h1>
      <div class="leise">${ligaChip(s.liga)} ${esc(s.liga)} · Anpfiff ${esc(s.anpfiff_text)} · ${esc(ANALYSE_TEXT[s.analyse_status] || s.analyse_status)}${r.daten.laeuft ? " (läuft)" : ""}
      ${s.kaltstart ? ` · <span class="pille gelb">Kaltstart, Mindest-Edge ${pct(B.min_edge, 0)}</span>` : ""} · Advocatus Diaboli: ${esc(s.advocatus || "–")}
      ${s.aufstellungen_offiziell ? " · <span class='pille gruen'>Aufstellungen offiziell</span>" : ""}</div></div>
      <div class="zeile">${analyseKnopf}<button class="btn" id="quoten-lesen">Quoten neu lesen</button>
      <button class="btn primaer" id="zettel">${entwurf ? "Entwurf ansehen" : "Auf den Wettzettel"}</button></div></div>
    <div class="karte abstand"><div class="zeile zwischen"><div>${ampelHtml(B.ampel, B.code, B.grund)}</div>
      ${B.empfehlung ? `<div class="kennzahl klein">Empfehlung: ${esc(TIPP[B.empfehlung])} (${esc(B.empfehlung)}) · Mindestquote ${quote(B.mindestquote)}</div>` : ""}</div>
      ${B.archiviert ? '<div class="klein leise">Historische Bewertung aus dem ursprünglichen Analyselauf.</div>' : ""}
      ${r.daten.bewegung ? `<div class="warnbox klein">Starke Quotenbewegung: ${esc(TIPP[r.daten.bewegung.ausgang])} fair ${pct(r.daten.bewegung.von, 0)} → ${pct(r.daten.bewegung.nach, 0)} (seit ${uhr(r.daten.bewegung.seit)}). Meist stecken Nachrichten dahinter – Ausfälle und Aufstellung prüfen${s.analyse_status === "fertig" ? ", ggf. „Quoten neu lesen“" : ""}.</div>` : ""}
      ${s.hinweis && s.analyse_status !== "warte_aufstellung" ? `<div class="klein leise">${esc(s.hinweis)}</div>` : ""}</div>
    ${startelfen(r.daten)}
    ${Object.keys(dk).length ? `<div class="karte abstand"><h2>Live-Denken der Analysten</h2><div class="raster">${MODELLE.filter((m) => dk[m]).map((m) =>
      `<div><div class="zeile zwischen"><strong>${m}</strong><span class="klein ${dk[m].fertig ? "leise" : "ok"}">${denkStatus(dk[m])}</span></div>
       ${dk[m].art === "antwort" || (m === "Gemini" && !dk[m].text) ? `<div class="klein leise">Gemini gibt seinen Denktext nicht heraus – hier steht die Begründung, während sie entsteht.</div>` : ""}
       <pre class="chat denken">${esc(denkText(dk[m]))}</pre></div>`).join("")}</div></div>` : ""}
    <div class="raster abstand">
      <div class="karte"><h2>Quoten</h2><table class="quotentabelle">
        <thead><tr><th></th><th class="zahl">1</th><th class="zahl">X</th><th class="zahl">2</th><th>Stand</th></tr></thead>
        ${quotenZeile("Referenz" + (ref.anbieter ? ` (${esc(ref.anbieter)})` : ""), ref.quoten, uhr(ref.zeit))}
        ${fairZeile}
        ${quotenZeile("Tipico", tip.quoten, uhr(tip.zeit))}
        ${B.edge ? `<tr><td>Edge</td>${AUSG.map((a) => `<td class="zahl mono ${B.edge[a] >= B.min_edge ? "ok" : ""}">${pct(B.edge[a])}</td>`).join("")}<td class="klein leise">${B.konsens_wette ? "Konsens (bei X und Außenseitern gedämpft)" : "Konsens"} × Tipico − 1</td></tr>` : ""}
        ${B.konsens_wette ? `<tr><td>Konsens für den Edge</td>${AUSG.map((a) => `<td class="zahl mono">${pct(B.konsens_wette[a])}</td>`).join("")}<td class="klein leise">X und Quoten ab ${quote(4)}: halbe KI-Abweichung vom Markt</td></tr>` : ""}
        ${B.streuung ? `<tr><td>Streuung</td>${AUSG.map((a) => `<td class="zahl mono">${komma(B.streuung[a] * 100, 1)} Pp</td>`).join("")}<td class="klein leise">max − min</td></tr>` : ""}
        ${B.mindestquoten ? `<tr><td>Mindestquote</td>${AUSG.map((a) => `<td class="zahl mono">${quote(B.mindestquoten[a])}</td>`).join("")}<td class="klein leise">(1 + MIN_EDGE) / Konsens</td></tr>` : ""}
      </table>
      <details data-k="manuell" ${offeneDetails.has("manuell") ? "open" : ""}><summary class="klein">Quote manuell eintragen</summary>
        <div class="zeile abstand"><select id="m-art"><option value="referenz">Referenz</option><option value="tipico">Tipico</option></select>
        <input id="m-1" placeholder="1" size="5"><input id="m-x" placeholder="X" size="5"><input id="m-2" placeholder="2" size="5">
        <button class="btn klein" id="m-speichern">Speichern</button></div></details></div>
      <div class="karte"><h2>Zahlen der Modelle</h2><table class="modelltabelle">
        <thead><tr><th></th><th class="zahl" colspan="3">Runde 1 (H / X / A)</th><th class="zahl" colspan="3">Letzte Runde ${esc(B.basis_runde || "")} (H / X / A)</th></tr></thead>
        ${zahlenZeilen}</table></div>
    </div>
    <div class="raster abstand">
      <div class="karte"><h2>Verlauf</h2>${verlaufHtml(r.daten.verlauf, B)}</div>
      <div class="karte"><h2>Stärke und Belastung</h2>${staerkeHtml(B, s)}</div>
    </div>
    ${nachbetrachtungHtml(r.daten.nachbetrachtung, r.daten.rueckblick, s.id)}
    ${(B.prognose?.maerkte || []).length ? `<div class="karte abstand tab-scroll"><h2>Weitere Märkte <span class="klein leise">nur Papier · Grundlage: ${esc((B.prognose.maerkte.find(m => m.basis) || {}).basis || "Statistikmodell")}</span></h2>
      <table class="klein mtabelle"><thead><tr><th>Markt</th><th class="zahl">Chance</th><th class="zahl">fair</th><th class="zahl">Quote</th><th class="zahl">Edge</th></tr></thead>${maerkteTabelle(B.prognose.maerkte)}</table></div>` : ""}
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
  $("#quoten-lesen").onclick = async e => {
    aktionAktiv = true;
    e.target.disabled = true;
    e.target.textContent = "Lese …";
    try {
      const seit = Date.parse(STATUS.zeit) - 1000;
      const aktuell = await aktion("POST", `/api/spiel/${s.id}/quoten_lesen`);
      if (aktuell.ok) {
        const frisch = ["tipico","referenz"].every(k => Date.parse(aktuell.daten.bewertung?.[k]?.zeit) >= seit);
        toast(frisch ? "Beide Quoten aktualisiert" : "Ein Abruf ist ausgefallen. Bitte den Quotenstand prüfen.", !frisch);
      }
    } finally { aktionAktiv = false; render(true); }
  };
  $("#zettel").onclick = () => entwurf ? (location.hash = "#/wettzettel") : aufWettzettel(s.id);
  $("#m-speichern").onclick = async () => {
    const r2 = await aktion("POST", `/api/spiel/${s.id}/quoten`, { art: $("#m-art").value, "1": $("#m-1").value, "X": $("#m-x").value, "2": $("#m-2").value }, "Quote gespeichert");
    if (r2.ok) render(true);
  };
  $("#e-speichern").onclick = async () => {
    const r2 = await aktion("POST", `/api/spiel/${s.id}/ergebnis`, { tore_heim: parseInt($("#e-h").value, 10), tore_auswaerts: parseInt($("#e-a").value, 10) }, "Ergebnis gespeichert");
    if (r2.ok) render(true);
  };
}

// Live-Denken: Claude schickt eine Denk-Kurzfassung, Gemini (Antigravity-CLI) nur die entstehende Antwort
function denkStatus(d) {
  const tok = d.denk_tokens ? ` · ${d.denk_tokens.toLocaleString("de-DE")} Denk-Tokens` : "";
  if (d.fertig) return `fertig${d.dauer_s ? " nach " + d.dauer_s + " s" : ""}${tok} · vor ${dauer(d.alter_s / 60)}`;
  const seit = d.seit_s != null ? ` (seit ${d.seit_s} s)` : "";
  return (d.art === "antwort" ? "schreibt die Antwort …" : "denkt …") + seit;
}
function denkText(d) {
  const t = d.text || "";
  if (d.art !== "antwort") return t || (d.fertig ? "(kein Denktext übermittelt)" : "(noch kein Denktext)");
  // Die Antwort ist JSON: die Begründung herausziehen, auch wenn sie noch nicht fertig ist
  const m = t.match(/"(begruendung|kritik)"\s*:\s*"((?:[^"\\]|\\.)*)/);
  if (!m) return t;
  return m[2].replace(/\\n/g, "\n").replace(/\\"/g, '"').replace(/\\\\/g, "\\") + (t.includes('"datenblock"') ? (d.fertig ? "\n\n(dazu der Datenblock mit den Zahlen)" : "\n\n(Datenblock folgt …)") : "");
}

// Nachbetrachtung (nach Abpfiff) und Rückblick auf frühere Analysen der Teams
function nachbetrachtungZeile(n) {
  const st = (n.stimmen || []).map(x => `<span class="${x.besser_als_markt ? "ok" : x.besser_als_markt === false ? "nok" : ""}" title="Brier ${komma(x.brier, 3)} (Markt ${komma(n.brier_markt, 3)})">${esc(x.name)}</span>`).join(" · ");
  const g = (liste, titel, kl) => (liste || []).length ? `<div class="klein"><b class="${kl}">${titel}:</b> ${liste.slice(0, 2).map(x => `„${esc(x.faktor)}“ <span class="leise">(${esc(x.modell)}, ${x.pp > 0 ? "+" : ""}${komma(x.pp, 0)} Pp auf ${esc(x.ausgang)})</span>`).join("; ")}</div>` : "";
  return `<div class="nachbetr"><div><b>${esc(n.heim)} – ${esc(n.auswaerts)} ${esc(n.endstand || "")}</b> <span class="klein leise">${esc(n.datum)}</span>
      ${n.tipp ? ` · Tipp der App <b>${esc(n.tipp)}</b> <span class="${n.tipp_richtig ? "ok" : "nok"}">${n.tipp_richtig ? "traf" : "traf nicht"}</span>` : ""}
      ${n.prognose ? ` · Prognose <b>${esc(n.prognose)}</b> <span class="${n.prognose_richtig ? "ok" : "nok"}">${n.prognose_richtig ? "✓" : "✗"}</span>` : ""}</div>
    ${st ? `<div class="klein">Näher am Ergebnis als der Markt (grün) oder weiter weg (rot): ${st}</div>` : ""}
    ${g(n.aufgegangen, "Aufgegangen", "ok")}${g(n.nicht_aufgegangen, "Nicht aufgegangen", "nok")}</div>`;
}
function nachbetrachtungHtml(n, rueck, sid) {
  const frueher = (rueck || []).filter(x => x.spiel_id !== sid);
  if (!n && !frueher.length) return "";
  return `<div class="karte abstand"><h2>Nachbetrachtung <span class="klein leise">ohne KI aus Runden und Endstand</span></h2>
    ${n ? nachbetrachtungZeile(n) : `<p class="klein leise">Folgt nach dem Abpfiff.</p>`}
    ${frueher.length ? `<h3 class="abstand">Rückblick auf frühere Analysen dieser Teams <span class="klein leise">geht so auch ins Datenpaket</span></h3>${frueher.map(nachbetrachtungZeile).join("")}` : ""}</div>`;
}

// Verlauf (Runden und Quoten), Elo und Belastung im Spieldetail
const teamLink = n => `<a class="teamlink" href="#/team/${encodeURIComponent(n)}">${esc(n)}</a>`;
function stapelBalken(p, titel) {
  return `<div class="stapel" role="img" aria-label="${esc(titel)}: ${AUSG.map(a => `${a} ${pct(p[a], 0)}`).join(", ")}">${AUSG.map(a =>
    `<i class="p${a}" style="flex:${Math.max(0.001, p[a])}" title="${a}: ${pct(p[a], 1)}">${p[a] >= 0.12 ? pct(p[a], 0) : ""}</i>`).join("")}</div>`;
}
function linienChart(serien, { hoehe = 150, yFmt = v => pct(v, 0), titel = "" } = {}) {
  // serien: [{name, klasse, punkte: [{t: ms, v}]}] – gemeinsame Zeitachse
  const alle = serien.flatMap(s => s.punkte);
  if (alle.length < 2) return `<p class="klein leise">Noch zu wenige Stände für einen Verlauf.</p>`;
  const B = 320, H = hoehe, L = 34, R = 8, O = 8, U = 20;
  const t0 = Math.min(...alle.map(p => p.t)), t1 = Math.max(...alle.map(p => p.t)) || t0 + 1;
  let v0 = Math.min(...alle.map(p => p.v)), v1 = Math.max(...alle.map(p => p.v));
  const rand = (v1 - v0) * 0.1 || 0.02; v0 -= rand; v1 += rand;
  const x = t => L + (t1 === t0 ? (B - L - R) / 2 : (t - t0) / (t1 - t0) * (B - L - R));
  const y = v => O + (1 - (v - v0) / (v1 - v0)) * (H - O - U);
  const raster = [0, 0.5, 1].map(f => v0 + f * (v1 - v0));
  const zeitText = t => new Date(t).toLocaleString("de-DE", { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit" });
  return `<svg class="linien" viewBox="0 0 ${B} ${H}" role="img" aria-label="${esc(titel)}"><title>${esc(titel)}</title>
    ${raster.map(v => `<line x1="${L}" x2="${B - R}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" class="gitter"/><text x="${L - 4}" y="${(y(v) + 3).toFixed(1)}" text-anchor="end">${esc(yFmt(v))}</text>`).join("")}
    <text x="${L}" y="${H - 5}">${esc(zeitText(t0))}</text><text x="${B - R}" y="${H - 5}" text-anchor="end">${esc(zeitText(t1))}</text>
    ${serien.filter(s => s.punkte.length).map(s => `<polyline class="${s.klasse}" points="${s.punkte.map(p => `${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`).join(" ")}"><title>${esc(s.name)}</title></polyline>
      ${s.punkte.map(p => `<circle class="${s.klasse}" cx="${x(p.t).toFixed(1)}" cy="${y(p.v).toFixed(1)}" r="2.2"><title>${esc(s.name)}: ${esc(yFmt(p.v))} · ${esc(zeitText(p.t))}</title></circle>`).join("")}`).join("")}
  </svg>`;
}
function verlaufHtml(v, B) {
  if (!v) return "";
  const runden = v.runden || [];
  const rundenHtml_ = runden.length ? `<div class="verlauf-runden">${runden.map(rd => `<div class="vzeile"><span class="klein">Runde ${esc(rd.runde)}</span>${stapelBalken(rd.konsens, "Konsens Runde " + rd.runde)}
      <span class="klein leise">${Object.entries(rd.modelle).map(([m, p]) => `${esc(m)} ${AUSG.map(a => pct(p[a], 0)).join("/")}`).join(" · ")}</span></div>`).join("")}
    ${B.fair ? `<div class="vzeile"><span class="klein">Markt fair</span>${stapelBalken(B.fair, "Fairer Markt")}<span class="klein leise">ohne Marge</span></div>` : ""}</div>`
    : `<p class="klein leise">Noch keine fertige Runde.</p>`;
  const q = v.quoten || {};
  const serien = AUSG.map(a => ({ name: `Markt fair ${a}`, klasse: `l${a}`, punkte: (q.fair || []).map(p => ({ t: Date.parse(p.zeit), v: p[a] })) }))
    .concat(AUSG.map(a => ({ name: `Tipico ${a} (1/Quote)`, klasse: `l${a} gestrichelt`, punkte: (q.tipico || []).map(p => ({ t: Date.parse(p.zeit), v: 1 / p[a] })) })));
  return `<h3>Einschätzung je Runde <span class="legende-1x2"><i class="p1"></i>1 <i class="pX"></i>X <i class="p2"></i>2</span></h3>${rundenHtml_}
    <h3>Quoten bis zum Anpfiff</h3>${linienChart(serien, { titel: "Faire Marktwahrscheinlichkeit (Linie) und Tipico (gestrichelt) über die Zeit" })}
    <p class="klein leise">Durchgezogen: fairer Markt (Referenz ohne Marge). Gestrichelt: Tipico als 1/Quote (mit Marge, daher etwas höher).</p>`;
}
function belastungZeile(name, b) {
  if (!b) return `<li><b>${esc(name)}</b>: <span class="leise">keine Daten</span></li>`;
  const muede = b.spiele_14_tage >= 4 || (b.ruhetage != null && b.ruhetage < 3.5);
  return `<li><b>${esc(name)}</b>${muede ? ` <span class="pille warn">hohe Belastung</span>` : ""}: ${b.ruhetage != null ? `${komma(b.ruhetage, 1)} Tage Pause` : "–"}
    (zuletzt ${esc(b.letztes?.wettbewerb || "?")}${b.letztes?.gegner ? " gegen " + esc(b.letztes.gegner) : ""}) · ${b.spiele_14_tage} Spiele in 14 Tagen
    ${b.naechstes ? `· nächstes in ${komma(b.naechstes.tage, 1)} Tagen: ${esc(b.naechstes.wettbewerb)}` : ""}</li>`;
}
function staerkeHtml(B, s) {
  const e = B.modell?.elo;
  const elo = e ? `<dl class="tippzahlen"><div><dt>Elo ${esc(s.heim)}</dt><dd>${Math.round(e.heim)}</dd></div><div><dt>Elo ${esc(s.auswaerts)}</dt><dd>${Math.round(e.gast)}</dd></div>
      <div><dt>Differenz mit Heimvorteil</dt><dd>${e.diff > 0 ? "+" : ""}${Math.round(e.diff)}</dd></div><div><dt>Anteil im Modell</dt><dd>${pct(e.anteil, 0)}</dd></div></dl>
      <div class="klein">Elo allein: ${stapelBalken(e.p, "Elo-Wahrscheinlichkeiten")}</div>`
    : `<p class="klein leise">Noch keine Elo-Wertung – sie entsteht aus dem Historischen Check (Auswertung) und wird täglich aufgefrischt.</p>`;
  const b = B.belastung;
  return `${elo}<h3>Belastung <span class="klein leise">alle Wettbewerbe, FotMob</span></h3>
    ${b ? `<ul class="klein belastung">${belastungZeile(s.heim, b.heim)}${belastungZeile(s.auswaerts, b.auswaerts)}</ul>` : `<p class="klein leise">Wird mit dem nächsten Datenpaket gelesen.</p>`}`;
}

// Teamseite
async function renderTeam(name) {
  const r = await api("GET", `/api/team?name=${encodeURIComponent(name)}`);
  if (!r.ok) { $("#inhalt").innerHTML = `<a href="#/spieltag" class="klein">← Spieltag</a><div class="rotbox abstand">${esc(r.daten?.fehler || "Team nicht gefunden")}</div>`; return; }
  const T = r.daten, tb = T.tabelle, ab = T.abweichung;
  const form = tb?.form?.length ? `<span class="form">${tb.form.map(f => `<b class="f${f}">${f}</b>`).join("")}</span>` : "–";
  $("#inhalt").innerHTML = `<a href="javascript:history.back()" class="klein">← zurück</a>
    <div class="seitentitel"><h1>${esc(T.name)} <span>${ligaChip(T.liga)}</span></h1></div>
    <div class="raster">
      <div class="karte"><h2>Tabelle</h2>${tb ? `<dl class="tippzahlen"><div><dt>Platz</dt><dd>${tb.platz} <small class="leise">von ${tb.teams}</small></dd></div>
        <div><dt>Punkte</dt><dd>${tb.punkte} <small class="leise">aus ${tb.spiele}</small></dd></div><div><dt>Tore</dt><dd>${esc(tb.tore || "–")}</dd></div>
        <div><dt>xG / xGA</dt><dd>${tb.xg != null ? komma(tb.xg, 1) + " / " + komma(tb.xga, 1) : "–"}</dd></div></dl>
        <div class="klein">Form (älteste → neueste): ${form}</div>` : `<p class="klein leise">Tabelle gerade nicht erreichbar.</p>`}</div>
      <div class="karte"><h2>Stärke</h2>${T.elo ? `<dl class="tippzahlen"><div><dt>Elo</dt><dd>${Math.round(T.elo.wert)}</dd></div><div><dt>Elo-Rang</dt><dd>${T.elo.rang} <small class="leise">von ${T.elo.teams}</small></dd></div></dl>` : `<p class="klein leise">Keine Elo-Wertung.</p>`}
        ${T.naechstes ? `<p class="klein">Nächstes Spiel: <a href="#/spiel/${encodeURIComponent(T.naechstes.id)}">${T.naechstes.heim ? "gegen" : "bei"} ${esc(T.naechstes.gegner)}</a> · ${uhr(T.naechstes.anpfiff)}</p>` : ""}
        ${T.belastung ? `<ul class="klein belastung">${belastungZeile(T.name, T.belastung)}</ul>` : ""}</div>
      <div class="karte"><h2>Unsere Tipps zu ${esc(T.name)}</h2><div class="kennzahl">${pct(T.tipps.trefferquote, 0)}</div>
        <div class="klein leise">getroffen bei ${T.tipps.getroffen} von ${T.tipps.mit_ergebnis} Spielen mit Endstand</div>
        <p class="klein">Analysten gegenüber dem Markt (Sieg ${esc(T.name)}): <b class="${ab.analysten > 0 ? "ok" : ab.analysten < 0 ? "nok" : ""}">${ab.analysten == null ? "–" : (ab.analysten > 0 ? "+" : "") + komma(ab.analysten * 100, 1) + " Pp"}</b>
          · Statistikmodell: <b>${ab.modell == null ? "–" : (ab.modell > 0 ? "+" : "") + komma(ab.modell * 100, 1) + " Pp"}</b>
          <span class="leise">(Ø über ${ab.spiele} Spiele – dauerhaft große Werte heißen: Wir über- oder unterschätzen das Team)</span></p></div>
    </div>
    <div class="karte abstand tab-scroll"><h2>Spiele</h2><table class="klein"><thead><tr><th>Datum</th><th></th><th>Gegner</th><th>Endstand</th><th>Tipp</th><th>Ampel</th><th class="zahl">Sieg-Chance (Konsens / Markt)</th></tr></thead>
      ${T.spiele.map(x => `<tr><td>${esc(new Date(x.anpfiff).toLocaleDateString("de-DE", { day: "numeric", month: "numeric", year: "2-digit" }))}</td>
        <td>${x.heim ? "H" : "A"}</td><td><a href="#/spiel/${encodeURIComponent(x.id)}">${esc(x.gegner)}</a></td>
        <td>${x.endstand ? `${esc(x.endstand)} <b class="f${x.team_ergebnis}">${x.team_ergebnis}</b>` : "–"}</td>
        <td>${x.tipp ? `<span class="tipp-marke ${esc(x.stufe || "")}">${esc(x.tipp)}</span>${x.getroffen === true ? ' <span class="ok">✓</span>' : x.getroffen === false ? ' <span class="nok">✗</span>' : ""}` : "–"}</td>
        <td>${x.anzeige ? ampelAnzeige({ anzeige: x.anzeige }) : "–"}</td>
        <td class="zahl mono">${x.p_team != null ? pct(x.p_team, 0) : "–"} / ${x.fair_team != null ? pct(x.fair_team, 0) : "–"}</td></tr>`).join("")}</table></div>`;
}

// Tipps & Kombis: Prognose-Tipp für jedes Spiel, Statistikmodell, Kombi-Vorschläge, Papier-Kombis
const STUFE_TEXT = { stark: "stark", solide: "solide", offen: "offen" };
function tippMarke(pg) {
  return `<span class="tipp-marke ${esc(pg.stufe)}">${esc(pg.tipp)}</span> ${pct(pg.wahrscheinlichkeit, 0)}`;
}
function sparkline(werte, titel) {
  // kleine Verlaufskurve (SVG), werte: Zahlen alt -> neu
  if (!werte || werte.length < 2) return "";
  const b = 120, h = 28, min = Math.min(...werte), max = Math.max(...werte), sp = (max - min) || 1;
  const pkt = werte.map((v, i) => `${(i / (werte.length - 1) * b).toFixed(1)},${(h - 3 - (v - min) / sp * (h - 6)).toFixed(1)}`).join(" ");
  return `<svg class="spark" viewBox="0 0 ${b} ${h}" width="${b}" height="${h}" role="img" aria-label="${esc(titel)}"><title>${esc(titel)}</title>
    <polyline points="${pkt}" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>`;
}
const TREND_TEXT = { zum_tipp: "Markt läuft zum Tipp", gegen_tipp: "Markt läuft gegen den Tipp", stabil: "Quote stabil", unbekannt: "Verlauf folgt" };
const TREND_RAT = { zum_tipp: "jetzt setzen", gegen_tipp: "warten, Nachrichten prüfen", stabil: "kein Zeitdruck" };
function trendHtml(t) {
  if (!t) return "";
  const q = (t.tipico || []).map(p => p.quote);
  const f = (t.referenz_fair || []).map(p => p.fair * 100);
  return `<details class="trend ${esc(t.richtung)}"><summary><b>${esc(TREND_TEXT[t.richtung] || t.richtung)}</b>
      ${TREND_RAT[t.richtung] ? `<span class="pille">Rat: ${esc(TREND_RAT[t.richtung])}</span>` : ""}
      ${t.aenderung_quote != null && q.length > 1 ? `<span class="klein leise">Tipico ${quote(q[0])} → ${quote(q[q.length - 1])}</span>` : ""}</summary>
    <div class="trendinhalt">${q.length > 1 ? `<div><span class="klein leise">Tipico-Quote</span>${sparkline(q, "Tipico-Quote im Verlauf")}</div>` : ""}
      ${f.length > 1 ? `<div><span class="klein leise">Markt fair</span>${sparkline(f, "Faire Marktwahrscheinlichkeit im Verlauf")}</div>` : ""}</div>
    <p class="klein">${esc(t.hinweis)}</p></details>`;
}
function stimmenHtml(pg) {
  const st = pg.stimmen || {};
  const namen = Object.keys(st);
  if (!namen.length) return "";
  return `<div class="stimmen klein">${namen.map(n => `<span class="${st[n] === pg.tipp ? "gleich" : "anders"}" title="${esc(n)}: ${esc(TIPP[st[n]] || st[n])}">${esc(n === "Statistikmodell" ? "Modell" : n)} <b>${esc(st[n])}</b></span>`).join("")}</div>`;
}
function gruendeHtml(pg) {
  const g = pg.gruende || [];
  if (!g.length && !pg.gegenargument) return "";
  return `<div class="gruende"><ul>${g.map(x => `<li><b>+${komma(x.prozentpunkte, 1)} Pp</b> ${esc(x.faktor)} <small class="leise">${esc((x.modelle || [x.modell]).join(" + "))}</small></li>`).join("")}</ul>
    ${pg.gegenargument ? `<p class="klein leise"><b>Dagegen:</b> ${esc(pg.gegenargument)}</p>` : ""}</div>`;
}
function ausfallHtml(a, s) {
  if (!a) return "";
  const teile = [["heim", s.heim], ["auswaerts", s.auswaerts]].filter(([k]) => (a[k] || []).length)
    .map(([k, name]) => `<span class="pille warn" title="${esc(a[k].map(x => x.name + (x.art ? " (" + x.art + ")" : "")).join(", "))}">${esc(name)}: ${a[k].length} fehlen</span>`);
  return teile.length ? `<div class="ausfaelle">${teile.join("")}</div>` : "";
}
const MARKT_GRUPPEN = [["dc", "Doppelte Chance (Splitwette bei Tipico)"], ["tore", "Über/Unter 2,5 Tore"], ["btts", "Beide treffen (ohne Marktquote)"],
  ["handicap", "Asiatisches Handicap"], ["endstand", "Endstand"]];
function maerkteTabelle(m) {
  return MARKT_GRUPPEN.filter(([g]) => m.some(x => x.gruppe === g)).map(([g, titel]) => {
    const zeilen = m.filter(x => x.gruppe === g);
    return `<tr class="mgruppe"><th colspan="5">${esc(titel)}</th></tr>` + zeilen.map(x => {
      const split = x.split ? ` title="Splitwette: ${Object.entries(x.split).map(([a, v]) => `${pct(v, 0)} auf ${a}`).join(", ")} – zahlt bei beiden Ausgängen gleich"` : "";
      const chance = g === "handicap" && x.rueckgabe ? `${pct(x.wahrscheinlichkeit, 0)} <small class="leise">+${pct(x.rueckgabe, 0)} zurück</small>` : pct(x.wahrscheinlichkeit, 0);
      return `<tr class="${x.favorit ? "fav" : ""}"${split}><td>${esc(x.markt)}${x.value ? ` <span class="pille gruen">Value</span>` : ""}</td>
        <td class="zahl">${chance}</td><td class="zahl mono">${quote(x.faire_quote)}</td>
        <td class="zahl mono">${x.quote ? quote(x.quote) + (x.quelle ? ` <small class="leise">${esc(x.quelle.replace(" (Splitwette)", ""))}</small>` : "") : `<span class="leise">ab ${quote(x.lohnt_ab)}</span>`}</td>
        <td class="zahl mono ${x.edge >= 0 ? "ok" : x.edge < 0 ? "nok" : ""}">${x.edge == null ? "–" : (x.edge > 0 ? "+" : "") + pct(x.edge, 1)}</td></tr>`;
    }).join("");
  }).join("");
}
function maerkteHtml(pg) {
  const m = pg.maerkte || [];
  if (!m.length) return "";
  const value = m.filter(x => x.value).length;
  return `<details class="maerkte"><summary class="klein">Weitere Märkte${value ? ` · <b class="ok">${value} mit Value</b>` : ""}</summary>
    <table class="klein mtabelle"><thead><tr><th>Markt</th><th class="zahl">Chance</th><th class="zahl">fair</th><th class="zahl">Quote</th><th class="zahl">Edge</th></tr></thead>
    ${maerkteTabelle(m)}</table>
    <p class="klein leise">Doppelte Chance = zwei 1X2-Tipps bei Tipico so geteilt, dass beide gleich zahlen. Über/Unter und Handicap: Marktquote von football-data.co.uk.
      Nur auf dem Papier – die App setzt diese Märkte nicht, die Auswertung zählt mit.</p></details>`;
}
function systemHtml(sy, einsatz) {
  if (!sy) return "";
  return `<details class="system"><summary class="klein"><b>${esc(sy.name)}</b> · ${sy.reihen} Reihen · ein falscher Tipp ist erlaubt</summary>
    <table class="klein"><thead><tr><th>Richtig</th><th class="zahl">Auszahlung bei ${euro(einsatz)}</th></tr></thead>
    ${sy.tabelle.map(z => `<tr><td>${z.richtig} von ${sy.n}</td><td class="zahl mono">${z.auszahlung_min === z.auszahlung_max ? euro(z.auszahlung_min * einsatz) : euro(z.auszahlung_min * einsatz) + " – " + euro(z.auszahlung_max * einsatz)}</td></tr>`).join("")}
    <tr><td>weniger</td><td class="zahl mono">${euro(0)}</td></tr></table>
    <p class="klein">Chance auf Gewinn ${pct(sy.p_gewinn, 0)} · Erwartungswert <span class="${sy.edge > 0 ? "ok" : "nok"}">${sy.edge > 0 ? "+" : ""}${pct(sy.edge)}</span></p></details>`;
}
const PK_STATUS = { offen: "offen", gewonnen: "gewonnen", verloren: "verloren" };
function papierHtml(liste, bilanz) {
  if (!liste || !liste.length) return `<div class="karte leise">Noch keine Papier-Kombis. Die App schreibt jede vorgeschlagene Kombi automatisch mit, friert sie beim ersten Anpfiff ein und rechnet sie nach dem Spieltag ab.</div>`;
  const arten = (bilanz?.arten || []).map(a => `<tr><td>${esc(a.name)}</td><td class="zahl">${a.gewonnen}/${a.anzahl}</td><td class="zahl">${pct(a.trefferquote, 0)} <small class="leise">(erw. ${pct(a.erwartete_trefferquote, 0)})</small></td>
      <td class="zahl mono ${a.gewinn_voll > 0 ? "ok" : a.gewinn_voll < 0 ? "nok" : ""}">${euro(a.gewinn_voll)}</td><td class="zahl mono ${a.gewinn_system > 0 ? "ok" : a.gewinn_system < 0 ? "nok" : ""}">${a.system_anzahl ? euro(a.gewinn_system) : "–"}</td></tr>`).join("");
  return `${arten ? `<table class="klein abstand"><thead><tr><th>Kombi-Art</th><th class="zahl">Treffer</th><th class="zahl">Quote</th><th class="zahl">G/V je 1 €</th><th class="zahl">als System</th></tr></thead>${arten}</table>` : ""}
    <table class="klein abstand"><thead><tr><th>Tag</th><th>Kombi</th><th>Tipps</th><th class="zahl">Quote</th><th>Stand</th><th class="zahl">G/V</th></tr></thead>
    ${liste.map(k => `<tr><td>${esc(tagesdatum(k.datum))}</td><td>${esc(k.name)}</td>
      <td>${k.beine.map((b, i) => `<span class="${k.ergebnisse ? (k.ergebnisse[i] === b.tipp ? "ok" : "nok") : ""}" title="${esc(b.heim + " – " + b.auswaerts)}">${esc(b.heim.split(" ")[0])} ${esc(b.tipp)}</span>`).join(" · ")}</td>
      <td class="zahl mono">${quote(k.gesamtquote)}</td><td><span class="pille ${k.status === "gewonnen" ? "gruen" : k.status === "verloren" ? "rot" : ""}">${esc(PK_STATUS[k.status] || k.status)}</span></td>
      <td class="zahl mono">${k.gewinn_voll != null ? euro(k.gewinn_voll) : "–"}${k.gewinn_system != null ? `<br><small class="leise">System ${euro(k.gewinn_system)}</small>` : ""}</td></tr>`).join("")}</table>`;
}
async function renderTipps() {
  if (!STATUS) return;
  const datum = wahlDatum || (STATUS.spieltage.some(t => t.datum === STATUS.heute) ? STATUS.heute : STATUS.spieltag || STATUS.heute);
  const r = await api("GET", `/api/tipps?datum=${encodeURIComponent(datum)}`);
  if (!r.ok) { $("#inhalt").innerHTML = `<div class="rotbox">${esc(r.daten?.fehler)}</div>`; return; }
  const { spiele, kombis, standardeinsatz, papier_kombis, papier_bilanz, modell_gewicht } = r.daten;
  const sichtbar = spiele.filter(s => !ligaFilter || s.liga === ligaFilter);
  const mitTipp = sichtbar.filter(s => s.prognose).sort((a, b) => b.prognose.wahrscheinlichkeit - a.prognose.wahrscheinlichkeit);
  const ohne = sichtbar.filter(s => !s.prognose);
  // Stufe „offen“ als kompakte Liste statt großer Karten
  const offen = mitTipp.filter(s => s.prognose.stufe === "offen");
  const gross = mitTipp.filter(s => s.prognose.stufe !== "offen");
  const ende = STATUS.zeitplan?.fenster_ende ?? 2;
  const karten = gross.map(s => {
    const pg = s.prognose;
    const v = pg.verteilung || s.konsens || {};
    const vorbei = s.minuten_bis_anpfiff <= ende;
    const aw = pg.ausweich;
    return `<article class="tippkarte ${esc(pg.stufe)}">
      <header><span class="leise klein">${ligaChip(s.liga)} ${uhr(s.anpfiff)}</span>
        ${pg.value ? `<span class="pille gruen" title="Alle Value-Regeln erfüllt">Value</span>` : ""}
        ${pg.einig ? `<span class="pille" title="Beide Analysten haben dieselbe Tendenz">einig</span>` : ""}
        ${pg.modell_einig ? `<span class="pille" title="Das Statistikmodell sieht denselben Ausgang vorn">Modell ✓</span>` : ""}</header>
      <a class="paarung" href="#/spiel/${encodeURIComponent(s.id)}">${esc(s.heim)} – ${esc(s.auswaerts)}</a>
      <div class="tipp-gross"><span class="tipp-marke ${esc(pg.stufe)}">${esc(pg.tipp)}</span>
        <div><b>${esc(tippLang(pg.tipp, s))}</b><div class="klein leise">Prognose ${esc(STUFE_TEXT[pg.stufe])} · ${pct(pg.wahrscheinlichkeit, 0)} · Basis ${esc(pg.basis)}</div></div></div>
      <div class="balken drei" aria-hidden="true">${AUSG.map(a => `<i class="${a === pg.tipp ? "an" : ""}" style="flex:${Number(v[a] || 0)}"></i>`).join("")}</div>
      <div class="verteilung klein">${AUSG.map(a => `<span>${a} ${v[a] != null ? komma(v[a] * 100, 0) + " %" : "–"}</span>`).join("")}</div>
      ${pg.signal ? `<p class="signal klein">${esc(pg.signal)}</p>` : ""}
      <dl class="tippzahlen">
        <div><dt>Tipico-Quote</dt><dd>${pg.quote ? quote(pg.quote) : "–"}</dd></div>
        <div><dt>Markt fair</dt><dd>${pct(pg.fair, 0)}</dd></div>
        <div><dt>Analysten / Modell</dt><dd>${pct(pg.p_analysten, 0)} / ${pct(pg.p_modell, 0)}</dd></div>
        <div><dt>Edge</dt><dd class="${pg.edge > 0 ? "ok" : ""}">${pct(pg.edge)}</dd></div>
      </dl>
      ${aw ? `<div class="ausweich klein"><b>Ausweichtipp ${esc(aw.tipp)}</b> · ${pct(aw.wahrscheinlichkeit, 0)}${aw.quote_geschaetzt ? ` · etwa Quote ${quote(aw.quote_geschaetzt)}` : ""}<br><span class="leise">${esc(aw.text)}</span></div>` : ""}
      <details class="mehr"><summary>Stimmen, Gründe, Verlauf, Märkte</summary>
        ${stimmenHtml(pg)}
        ${ausfallHtml(pg.ausfaelle, s)}
        ${gruendeHtml(pg)}
        ${trendHtml(pg.trend)}
        ${maerkteHtml(pg)}
      </details>
      <footer>${ampelAnzeige(s)}
        <span class="klein" title="${esc(pg.einsatz_grund)}">Einsatz ${euro(pg.einsatz_vorschlag)}</span>
        ${s.entwurf ? `<a class="btn klein" href="#/wettzettel">Entwurf ansehen</a>`
          : `<button class="btn klein primaer" data-tipp-zettel="${esc(s.id)}" ${vorbei || !pg.quote ? "disabled" : ""}>Auf den Wettzettel</button>`}</footer>
    </article>`;
  }).join("");
  const offenZeilen = offen.map(s => {
    const pg = s.prognose, aw = pg.ausweich;
    return `<tr class="klick" data-id="${esc(s.id)}"><td class="nowrap">${uhr(s.anpfiff, false)} ${ligaChip(s.liga)}</td>
      <td><a href="#/spiel/${encodeURIComponent(s.id)}">${esc(s.heim)} – ${esc(s.auswaerts)}</a>${pg.signal ? `<small class="leise"> · ${esc(pg.signal)}</small>` : ""}</td>
      <td class="nowrap"><span class="tipp-marke offen klein">${esc(pg.tipp)}</span> ${pct(pg.wahrscheinlichkeit, 0)}</td>
      <td class="mono">${pg.quote ? quote(pg.quote) : "–"}</td>
      <td class="nowrap">${aw ? `<b>${esc(aw.tipp)}</b> ${pct(aw.wahrscheinlichkeit, 0)}${aw.quote_geschaetzt ? ` <span class="leise">≈ ${quote(aw.quote_geschaetzt)}</span>` : ""}` : "–"}</td>
      <td>${ampelAnzeige(s)}</td></tr>`;
  }).join("");
  const kombiKarten = kombis.map(k => `<article class="karte kombikarte">
      <div class="zeile zwischen"><h2>${esc(k.name)}</h2><span class="kennzahl">${quote(k.gesamtquote)}</span></div>
      <p class="klein leise">${esc(k.beschreibung)}</p>
      <ol>${k.beine.map(b => `<li><span class="tipp-marke ${esc(b.stufe)}">${esc(b.tipp)}</span>
        <span><a href="#/spiel/${encodeURIComponent(b.spiel_id)}">${esc(b.heim)} – ${esc(b.auswaerts)}</a>
        <small class="leise">${b.liga ? ligaChip(b.liga) + " " : ""}${uhr(b.anpfiff)} · ${pct(b.wahrscheinlichkeit, 0)}</small></span><b class="mono">${quote(b.quote)}</b></li>`).join("")}</ol>
      <dl class="tippzahlen">
        <div><dt>Trefferchance</dt><dd>${pct(k.wahrscheinlichkeit)}</dd></div>
        <div><dt>Erwartungswert</dt><dd class="${k.edge > 0 ? "ok" : "nok"}">${k.edge > 0 ? "+" : ""}${pct(k.edge)}</dd></div>
        <div><dt>${euro(standardeinsatz)} Einsatz bringt</dt><dd>${euro(standardeinsatz * k.gesamtquote)}</dd></div>
      </dl>
      ${systemHtml(k.system, standardeinsatz)}
    </article>`).join("");
  $("#inhalt").innerHTML = `
    <div class="seitentitel"><h1>Tipps &amp; Kombis <span>${esc(tagesdatum(datum))}</span></h1>${datumswahl(datum)}</div>
    ${ligaFilterHtml(spiele) ? `<div class="zeile werkzeuge">${ligaFilterHtml(spiele)}${ligaFilter ? `<span class="klein leise">Kombis gelten für alle Ligen</span>` : ""}</div>` : ""}
    <p class="leise klein">Für jedes analysierte Spiel der wahrscheinlichste Ausgang. Die Prognose mischt den Konsens von Claude und Gemini mit dem quotenfreien Statistikmodell der App (Anteil ${pct(modell_gewicht, 0)}). <b>Value</b> markiert Tipps, bei denen zusätzlich alle Ampel-Regeln erfüllt sind.</p>
    <h2 class="abstand">Kombi-Vorschläge</h2>
    ${kombiKarten ? `<div class="raster">${kombiKarten}</div>
      <p class="klein leise">Trefferchance = Produkt der Einzelwahrscheinlichkeiten (Spiele als unabhängig angenommen). Kombis setzt die App nicht selbst: Bitte bei Tipico manuell zusammenstellen.</p>`
      : `<div class="karte leise">Für Kombis braucht es mindestens zwei analysierte, noch offene Spiele mit Tipico-Quote.</div>`}
    <h2 class="abstand">Einzeltipps <span class="klein leise">${gross.length} stark/solide${offen.length ? ` · ${offen.length} offen` : ""}</span></h2>
    ${karten ? `<div class="tippraster">${karten}</div>` : mitTipp.length ? "" : `<div class="karte leise">Noch keine analysierten Spiele an diesem Tag. <a href="#/spieltag">Zum Spieltag</a></div>`}
    ${offenZeilen ? `<details class="karte offenliste abstand" ${karten ? "" : "open"}><summary><b>Offene Spiele (${offen.length})</b> <span class="klein leise">– kein Ausgang klar vorn, Ausweichtipp Doppelte Chance</span></summary>
      <div class="tab-scroll"><table><thead><tr><th>Anpfiff</th><th>Partie</th><th>Tipp</th><th>Quote</th><th>Ausweich</th><th>Ampel</th></tr></thead><tbody>${offenZeilen}</tbody></table></div></details>` : ""}
    ${ohne.length ? `<p class="klein leise abstand">Ohne Tipp (Analyse fehlt): ${ohne.map(s => esc(s.heim + " – " + s.auswaerts)).join(" · ")}</p>` : ""}
    <h2 class="abstand">Papier-Kombis <span class="pille">ohne Geld</span></h2>
    <p class="klein leise">Jeder Kombi-Vorschlag wird mit Quote mitgeschrieben und nach dem Spieltag je 1 € abgerechnet – so zeigt sich, welche Kombi-Art auf Dauer taugt.</p>
    ${papierHtml(papier_kombis, papier_bilanz)}`;
  tageVerbinden();
  ligaFilterVerbinden();
  $$(".offenliste tr.klick").forEach(tr => tr.onclick = e => {
    if (!e.target.closest("a")) location.hash = `#/spiel/${tr.dataset.id}`;
  });
  $$("[data-tipp-zettel]").forEach(b => b.onclick = async () => {
    b.disabled = true;
    const r2 = await api("POST", "/api/wettzettel", { spiel_id: b.dataset.tippZettel, prognose: true });
    if (!r2.ok) { toast(r2.daten?.fehler || "Fehler", true); b.disabled = false; return; }
    toast("Tipp liegt auf dem Wettzettel");
    location.hash = "#/wettzettel";
  });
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
      <td><strong>${esc(s.heim)} – ${esc(s.auswaerts)}</strong><div class="klein leise">${ligaChip(s.liga)} ${esc(s.anpfiff_text)}</div>
        ${ampelHtml(e.ampel, null, null)} ${e.vorbereitet ? '<span class="pille">Lokal vorbereitet</span>' : ""} ${e.uebersteuert ? `<span class="pille rot">Übersteuert</span>` : ""}</td>
      <td><select data-f="tipp">${AUSG.map((a) => `<option value="${a}" ${e.tipp === a ? "selected" : ""}>${a} – ${TIPP[a]}</option>`).join("")}</select>
        <div class="klein leise">Tipico ${tq ? quote(tq[e.tipp]) : "–"} · ${uhr(e.tipico?.zeit)}</div></td>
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
  const { wetten, protokoll, wartet_auf_nutzer, ausfuehrung_aus } = r.daten;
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
      ${w.grund ? `<div class="klein ${!w.neutral && ["nicht_platziert", "unklar"].includes(w.status) ? "nok" : "leise"}">${esc(w.grund)}</div>` : ""}
      ${aktionen}
      ${(w.screenshot_vor || w.screenshot_nach) ? `<div class="klein leise">Screenshots (öffnen sich in neuem Tab):
        ${w.screenshot_vor ? `<a href="/screenshots/${esc(w.screenshot_vor)}" target="_blank" rel="noopener">Wettschein vor dem Klick</a>` : ""}
        ${w.screenshot_vor && w.screenshot_nach ? " · " : ""}
        ${w.screenshot_nach ? `<a href="/screenshots/${esc(w.screenshot_nach)}" target="_blank" rel="noopener">Danach / Abbruch</a>` : ""}</div>` : ""}
    </div>`;
  }).join("");
  $("#inhalt").innerHTML = `<h1>Ausführung</h1>
    ${ausfuehrung_aus ? `<div class="karte klein leise">Die Tipico-Ausführung ist ausgeschaltet: Die App meldet sich nicht an und setzt nichts. Der Autopilot notiert seine Tipps auf Papier – Auswertung, Karte 15.</div>` : ""}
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
      return `<tr class="klick" data-id="${esc(e.spiel_id)}"><td>${uhr(e.anpfiff)} ${ligaChip(e.liga)}</td>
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
    if (!$("#lb-tab")) return;      // Ansicht inzwischen gewechselt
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
const papierKopf = `<thead><tr><th></th><th class="zahl">Tipps</th><th class="zahl">Treffer</th><th class="zahl">G/V je 1 €</th><th class="zahl">Rendite</th><th class="zahl" title="Quote gegen die faire Schlussquote">CLV</th></tr></thead>`;
function papierZeile(g) {
  return `<b>${g.anzahl}</b> Tipps, ${g.abgerechnet} abgerechnet · Treffer ${pct(g.trefferquote, 0)} · G/V ${euro(g.gewinn_1e)} · Rendite ${g.rendite == null ? "–" : (g.rendite > 0 ? "+" : "") + pct(g.rendite, 1)} · CLV ${g.clv == null ? "–" : (g.clv > 0 ? "+" : "") + pct(g.clv, 1)}`;
}
function papierGruppen(titel, gruppen) {
  if (!(gruppen || []).length) return "";
  return `<tr class="mgruppe"><th colspan="6">${esc(titel)}</th></tr>` + gruppen.map(g => `<tr><td>${g.roh ? g.name : esc(g.name)}</td><td class="zahl">${g.anzahl}</td>
    <td class="zahl">${g.abgerechnet ? `${g.treffer}/${g.abgerechnet}` : "–"}</td><td class="zahl mono">${g.abgerechnet ? euro(g.gewinn_1e) : "–"}</td>
    <td class="zahl mono ${g.rendite > 0 ? "ok" : g.rendite < 0 ? "nok" : ""}">${g.rendite == null ? "–" : (g.rendite > 0 ? "+" : "") + pct(g.rendite, 0)}</td>
    <td class="zahl mono ${g.clv > 0 ? "ok" : g.clv < 0 ? "nok" : ""}">${g.clv == null ? "–" : (g.clv > 0 ? "+" : "") + pct(g.clv, 1)}</td></tr>`).join("");
}
async function renderAuswertung() {
  $("#inhalt").innerHTML = `<div class="zeile zwischen"><h1>Auswertung</h1>${filterHtml("aw")}</div><div id="aw-inhalt"></div>
    <section id="historie" class="abstand"></section>`;
  historieLaden(false);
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
    const awZiel = $("#aw-inhalt");
    if (!awZiel) return;            // Ansicht inzwischen gewechselt
    awZiel.innerHTML = `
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
        <div class="karte"><h2>8 · Trefferquote der Prognose-Tipps</h2>
          ${A.tipps.anzahl ? `<table class="klein"><thead><tr><th>Stufe</th><th class="zahl">Tipps</th><th class="zahl">getroffen</th><th class="zahl">erwartet</th><th class="zahl">G/V je 1 €</th></tr></thead>
          ${A.tipps.stufen.map(z => `<tr><td><span class="tipp-marke ${esc(z.stufe)}">${esc(z.stufe)}</span></td><td class="zahl">${z.anzahl}</td>
            <td class="zahl ${z.trefferquote != null && z.erwartet != null ? (z.trefferquote >= z.erwartet - 0.05 ? "ok" : "nok") : ""}">${pct(z.trefferquote, 0)}</td>
            <td class="zahl">${pct(z.erwartet, 0)}</td><td class="zahl mono">${z.mit_quote ? euro(z.gewinn_1e) : "–"}</td></tr>`).join("")}</table>
          <div class="klein leise">Gesamt ${pct(A.tipps.trefferquote, 0)} bei ${A.tipps.anzahl} Tipps · Brier ${komma(A.tipps.brier, 3)} · Doppelte Chance (Ausweichtipp) ${pct(A.tipps.doppelte_chance.trefferquote, 0)} bei ${A.tipps.doppelte_chance.anzahl}.
            Liegt „getroffen“ deutlich unter „erwartet“, ist die Prognose zu optimistisch.</div>`
          : `<div class="klein leise">Noch keine Prognose-Tipps mit Endstand.</div>`}</div>
        <div class="karte"><h2>9 · Rangliste der Stimmen</h2>
          ${A.rangliste.length ? `<div class="tab-scroll"><table class="klein"><thead><tr><th></th><th>Stimme</th><th class="zahl">Spiele</th><th class="zahl">Brier</th><th class="zahl" title="Ranked Probability Score: wie Brier, bestraft aber „knapp daneben“ (1 statt X) weniger">RPS</th><th class="zahl" title="1 − Brier / Brier des Marktes: über 0 = besser als der faire Markt">Skill</th><th class="zahl" title="mittlere Abweichung vom fairen Markt">MAPD</th><th class="zahl">Favorit trifft</th></tr></thead>
          ${A.rangliste.map(z => `<tr><td><span class="rangplatz">${z.platz}</span></td><td>${esc(z.name)}</td><td class="zahl">${z.spiele}</td><td class="zahl mono">${komma(z.brier, 3)}</td><td class="zahl mono">${komma(z.rps, 3)}</td><td class="zahl mono ${z.skill > 0 ? "ok" : z.skill < 0 ? "nok" : ""}">${z.skill == null ? "–" : (z.skill > 0 ? "+" : "") + pct(z.skill, 1)}</td><td class="zahl">${z.mapd == null ? "–" : komma(z.mapd * 100, 1) + " Pp"}</td><td class="zahl">${pct(z.trefferquote, 0)}</td></tr>`).join("")}</table></div>` : `<div class="klein leise">Noch keine Spiele mit Endstand.</div>`}
          <div class="klein leise abstand">Gewicht des Statistikmodells im Prognose-Tipp: <b>${pct(A.modell_gewicht.gewicht, 0)}</b>
            ${A.modell_gewicht.gelernt ? `(gelernt aus ${A.modell_gewicht.spiele} Spielen)` : `(Standard – gelernt wird ab ${A.modell_gewicht.mindest} Spielen, bisher ${A.modell_gewicht.spiele})`}.
            Die Gewichte von Claude und Gemini im Konsens schlägt die App ab 50 Spielen in den Einstellungen vor.</div>
          ${Object.keys(A.modell_gewicht.ligen || {}).length ? `<div class="klein abstand">Je Liga: ${Object.entries(A.modell_gewicht.ligen).sort((a, b) => ligaReihe(a[0]) - ligaReihe(b[0])).map(([l, w]) =>
            `${ligaChip(l)} ${w.gelernt ? `<b>${pct(w.gewicht, 0)}</b>` : `<span class="leise">${w.spiele}/${A.modell_gewicht.mindest_liga}</span>`}`).join(" · ")}</div>` : ""}</div>
        <div class="karte"><h2>10 · Papier-Kombis</h2>
          ${A.papier_kombis.abgerechnet ? `<table class="klein"><thead><tr><th>Art</th><th class="zahl">Treffer</th><th class="zahl">G/V Kombi</th><th class="zahl">G/V System</th></tr></thead>
          ${A.papier_kombis.arten.map(a => `<tr><td>${esc(a.name)}</td><td class="zahl">${a.gewonnen}/${a.anzahl}</td><td class="zahl mono">${euro(a.gewinn_voll)}</td><td class="zahl mono">${a.system_anzahl ? euro(a.gewinn_system) : "–"}</td></tr>`).join("")}</table>`
          : `<div class="klein leise">Noch keine abgerechneten Papier-Kombis.</div>`}
          <div class="klein leise">je 1 € Einsatz, ohne echtes Geld · ${A.papier_kombis.offen} offen</div></div>
        <div class="karte"><h2>11 · CLV je Stimme <span class="klein leise">schlägt sie den Schlussmarkt?</span></h2>
          ${A.clv_stimmen.stimmen.length ? `<table class="klein"><thead><tr><th>Stimme</th><th class="zahl">Wetten</th><th class="zahl">Ø CLV</th><th class="zahl">CLV &gt; 0</th><th class="zahl" title="Bewegte sich der faire Markt bis zum Anpfiff dorthin, wo die Stimme vom Markt abwich?">Richtung</th></tr></thead>
          ${A.clv_stimmen.stimmen.map(z => `<tr><td>${esc(z.name)}</td><td class="zahl">${z.wetten}</td><td class="zahl mono ${z.clv > 0 ? "ok" : z.clv < 0 ? "nok" : ""}">${z.clv == null ? "–" : (z.clv > 0 ? "+" : "") + pct(z.clv, 1)}</td>
            <td class="zahl">${pct(z.positiv, 0)}</td><td class="zahl ${z.richtung > 0.5 ? "ok" : z.richtung < 0.5 ? "nok" : ""}">${z.richtung == null ? "–" : pct(z.richtung, 0)} <small class="leise">${z.richtung_n}</small></td></tr>`).join("")}</table>`
          : `<div class="klein leise">Braucht Spiele mit Tipico-Quote und gesicherter Schlussquote.</div>`}
          <div class="klein leise">Je Stimme die Wette, die sie gesetzt hätte (höchster Edge zur Tipico-Quote). CLV über 0 schon nach wenigen Wochen ist der beste frühe Hinweis auf echtes Value – lange vor Gewinn und Verlust. Richtung über 50 %: Die Stimme sieht Marktbewegungen voraus.</div></div>
        <div class="karte"><h2>12 · Weitere Märkte <span class="pille">Papier</span></h2>
          ${A.weitere_maerkte.some(z => z.anzahl || z.wetten) ? `<div class="tab-scroll"><table class="klein"><thead><tr><th>Markt</th><th class="zahl">Favorit trifft</th><th class="zahl">erwartet</th><th class="zahl">Brier</th><th class="zahl">Wetten</th><th class="zahl">G/V je 1 €</th><th class="zahl">Rendite</th></tr></thead>
          ${A.weitere_maerkte.map(z => `<tr><td>${esc(z.name)}</td><td class="zahl">${z.anzahl ? pct(z.trefferquote, 0) + ` <small class="leise">${z.anzahl}</small>` : "–"}</td><td class="zahl">${pct(z.erwartet, 0)}</td>
            <td class="zahl mono">${komma(z.brier, 3)}</td><td class="zahl">${z.ohne_quote ? '<span class="leise">ohne Quote</span>' : z.wetten}</td>
            <td class="zahl mono">${z.wetten ? euro(z.gewinn) : "–"}</td><td class="zahl mono ${z.rendite > 0 ? "ok" : z.rendite < 0 ? "nok" : ""}">${z.rendite == null ? "–" : (z.rendite > 0 ? "+" : "") + pct(z.rendite, 1)}</td></tr>`).join("")}</table></div>`
          : `<div class="klein leise">Noch keine Spiele mit Endstand und Marktdaten.</div>`}
          <div class="klein leise">Wetten = 1 € auf jeden Tipp mit Edge ≥ Mindest-Edge. Der Historische Check zeigt: Über/Unter schlägt den Markt in keiner Liga – deshalb nur Papier.</div></div>
        <div class="karte"><h2>13 · KI-Laufzeit</h2>
          ${A.ki_laufzeit.laeufe ? `<table class="klein"><thead><tr><th></th><th class="zahl">Läufe</th><th class="zahl">Ø Dauer</th><th class="zahl">Fehler</th><th class="zahl">Limit</th></tr></thead>
          ${A.ki_laufzeit.modelle.map(z => `<tr><td>${esc(z.name)}</td><td class="zahl">${z.laeufe}</td><td class="zahl">${z.dauer_mittel != null ? dauer(z.dauer_mittel / 60) : "–"}</td><td class="zahl ${z.fehlgeschlagen ? "nok" : ""}">${z.fehlgeschlagen}</td><td class="zahl">${z.limit}</td></tr>`).join("")}
          <tr class="mgruppe"><th colspan="5">je Liga</th></tr>
          ${A.ki_laufzeit.ligen.map(z => `<tr><td>${ligaChip(z.name)} <small class="leise">${z.spiele} Spiele</small></td><td class="zahl">${z.laeufe}</td><td class="zahl">${z.dauer_summe ? dauer(z.dauer_summe / 60) + " ges." : "–"}</td><td class="zahl ${z.fehlgeschlagen ? "nok" : ""}">${z.fehlgeschlagen}</td><td class="zahl">${z.limit}</td></tr>`).join("")}</table>`
          : `<div class="klein leise">Noch keine Analyse-Runden im Zeitraum.</div>`}
          <div class="klein leise">Zeigt, welche Ligen viel KI-Zeit kosten und wo Limits greifen.</div></div>
        <div class="karte"><h2>14 · Bester Zeitpunkt <span class="klein leise">Quote gegen die faire Schlussquote</span></h2>
          ${A.zeitpunkt.spiele ? `<table class="klein"><thead><tr><th>vor Anpfiff</th><th class="zahl">Tipico CLV</th><th class="zahl">Referenz CLV</th><th class="zahl" title="Wie weit sich der faire Markt ab diesem Zeitpunkt bis zum Anpfiff noch bewegte">Bewegung bis Anpfiff</th></tr></thead>
          ${A.zeitpunkt.fenster.map(z => `<tr class="${z.name === A.zeitpunkt.bestes_tipico ? "fav" : ""}"><td>${esc(z.name)}</td>
            <td class="zahl mono ${z.tipico_clv > 0 ? "ok" : z.tipico_clv < 0 ? "nok" : ""}">${z.tipico_n ? (z.tipico_clv > 0 ? "+" : "") + pct(z.tipico_clv, 1) + ` <small class="leise">${z.tipico_n}</small>` : "–"}</td>
            <td class="zahl mono">${z.referenz_n ? (z.referenz_clv > 0 ? "+" : "") + pct(z.referenz_clv, 1) + ` <small class="leise">${z.referenz_n}</small>` : "–"}</td>
            <td class="zahl">${z.bewegung != null ? komma(z.bewegung * 100, 1) + " Pp" : "–"}</td></tr>`).join("")}</table>`
          : `<div class="klein leise">Braucht Spiele mit Quoten zu mehreren Zeitpunkten und gesicherter Schlussquote. Die Frühquoten sammeln das ab jetzt automatisch.</div>`}
          <div class="klein leise">Je Spiel der Prognose-Tipp. Höherer CLV = bessere Quote als am Ende fair war. ${A.zeitpunkt.bestes_tipico ? `Bisher am besten bei Tipico: <b>${esc(A.zeitpunkt.bestes_tipico)}</b> vorher.` : "Tipico wird erst ab 36 Stunden vorher gelesen."}</div></div>
        <div class="karte"><h2>15 · Probelauf-Tipps <span class="pille">Papier</span></h2>
          ${A.probelauf.gesamt.anzahl ? `<div class="klein">${papierZeile(A.probelauf.gesamt)}</div>
          <table class="klein abstand">${papierKopf}
            ${papierGruppen("Tipp", A.probelauf.tipp)}${papierGruppen("Ampel beim Tipp", A.probelauf.ampel)}
            ${papierGruppen("Wettschein", A.probelauf.wettschein)}${papierGruppen("Liga", A.probelauf.liga)}</table>`
          : `<div class="klein leise">Noch keine Probelauf-Tipps.</div>`}
          <div class="klein leise">Jeder Probelauf-Tipp zählt mit der gelesenen Tipico-Quote – auch wenn er nie auf den Wettschein kam (z. B. weil Tipico abgemeldet war). Je 1 €, ohne echtes Geld, ohne Wirkung auf die Limits.</div></div>
        <div class="karte"><h2>16 · Ampel-Prüfung <span class="klein leise">wären die gebremsten Tipps gut gewesen?</span></h2>
          ${A.ampel_pruefung.spiele ? `<table class="klein">${papierKopf}
            ${papierGruppen("Ampel", A.ampel_pruefung.ampel)}
            ${papierGruppen("Rot wegen Regel", A.ampel_pruefung.regeln.map(g => ({ ...g, name: `${g.name} <span class="leise">${esc(g.text)}</span>`, roh: true })))}
            ${papierGruppen("Veto eines Analysten (Regel R)", A.ampel_pruefung.vetos)}</table>`
          : `<div class="klein leise">Noch keine Spiele mit Endstand und Tipico-Quote.</div>`}
          <div class="klein leise">Je Spiel der beste Tipp (bei Grün die Empfehlung) zur Tipico-Quote der letzten Bewertung. Gute Bremsen: Rot schneidet schlechter ab als Grün. Kleine Stichproben schwanken stark – erst ab etwa 50 Spielen je Zeile belastbar.</div></div>
        ${gv ? `<div class="karte"><h2>Gewichte-Vorschlag</h2><div class="klein">vom ${esc(gv.datum)} · ${gv.spiele} Spiele · Status: ${esc(gv.status)}</div>
          <table class="klein">${MODELLE.map((m) => `<tr><td>${m}</td><td class="zahl">${komma(gv.gewichte[m], 3)}</td></tr>`).join("")}</table>
          <div class="klein leise">Übernehmen in den Einstellungen.</div></div>` : ""}
      </div>`;
  };
  $("#aw-filter").onclick = laden;
  await laden();
}

// ---------------------------------------------------------------------------------------------
// Historischer Check (football-data.co.uk; Idee und Kennzahlen aus ProphitBet, MIT-Lizenz)
let historieLiga = "1. Bundesliga";
async function historieLaden(neu) {
  const ziel = $("#historie");
  if (!ziel) return;
  const kopf = `<div class="zeile zwischen"><div><h2>Historischer Check <span class="klein leise">letzte Spielzeiten · football-data.co.uk</span></h2></div>
    <div class="zeile"><div class="datumswahl ligafilter" role="group" aria-label="Liga">${Object.keys(LIGEN).map(l =>
      `<button class="tag ${historieLiga === l ? "aktiv" : ""}" data-hliga="${esc(l)}" aria-pressed="${historieLiga === l}" title="${esc(l)}">${ligaChip(l)}</button>`).join("")}</div>
      <button class="btn klein" id="h-neu">Neu laden</button></div></div>`;
  ziel.innerHTML = kopf + `<div class="karte leise">Lade ${esc(historieLiga)} …</div>`;
  const verbinden = () => {
    $$("[data-hliga]").forEach(b => b.onclick = () => { historieLiga = b.dataset.hliga; historieLaden(false); });
    $("#h-neu").onclick = () => historieLaden(true);
  };
  verbinden();
  const r = await api("GET", `/api/historie?liga=${encodeURIComponent(historieLiga)}${neu ? "&neu=true" : ""}`);
  if (!$("#historie")) return;
  if (!r.ok) { ziel.innerHTML = kopf + `<div class="rotbox">${esc(r.daten?.fehler || "Historische Daten nicht verfügbar")}</div>`; verbinden(); return; }
  const H = r.daten;
  if (!H.spiele) {
    ziel.innerHTML = kopf + `<div class="karte leise">Keine historischen Spiele geladen${H.fehler?.length ? ` (${esc(H.fehler.join(", "))})` : ""}. Internetverbindung prüfen und „Neu laden“.</div>`;
    verbinden(); return;
  }
  ziel.innerHTML = kopf + `<div class="historie-raster">
    <div class="karte"><h3>Ligaprofil</h3>${profilHtml(H.profil)}
      <div class="klein leise">${H.profil.spiele} Spiele aus ${H.saisons.length} Spielzeiten (${H.saisons.map(saisonText).join(", ")}).
        Diese Grundraten stehen auch im Datenpaket der Analysten.</div></div>
    <div class="karte"><h3>Modell gegen Markt</h3>
      <table class="klein"><thead><tr><th>Stimme</th><th class="zahl">Brier</th><th class="zahl">RPS</th><th class="zahl">Skill</th><th class="zahl">Favorit trifft</th></tr></thead>
      ${H.vergleich.map(v => `<tr><td>${esc(v.name)}</td><td class="zahl mono">${komma(v.brier, 3)}</td><td class="zahl mono">${komma(v.rps, 3)}</td>
        <td class="zahl mono ${v.skill > 0 ? "ok" : v.skill < 0 ? "nok" : ""}">${v.skill == null ? "–" : (v.skill > 0 ? "+" : "") + pct(v.skill, 1)}</td><td class="zahl">${pct(v.trefferquote, 0)}</td></tr>`).join("")}</table>
      <div class="klein leise">${H.spiele} nachgespielte Spiele: Das Statistikmodell kennt jeweils nur die Spiele davor. Markt = Pinnacle/Betfair-Schlussquote ohne Marge. Skill über 0 hieße: besser als der Markt.</div></div>
    <div class="karte"><h3>Kalibrierung des Modells</h3>${kalibrierungSvg(H.kalibrierung)}
      <div class="klein leise">Punkte auf der Diagonale = ehrliche Prozente. Darunter: zu optimistisch.</div></div>
    <div class="karte breit"><h3>Wetten auf dem Papier je Mindest-Edge <span class="klein leise">1 € zur Bet365-Quote (Stellvertreter für Tipico)</span></h3>
      ${filterChart(H.filter, H.min_edge)}
      <div class="klein leise">Je Spiel der Ausgang mit dem höchsten Edge, falls er die Schwelle erreicht. Die Mischung entspricht dem Prognose-Tipp der App
        (Markt statt Claude/Gemini, ${pct(H.gewicht, 0)} Modell). Negative Rendite ist der Normalfall: Darum zeigt die Ampel selten „Value“.</div></div>
    <div class="karte"><h3>Quotenbereiche <span class="klein leise">Mischung, Edge ≥ ${pct(H.min_edge, 0)}</span></h3>
      <table class="klein"><thead><tr><th>Quote</th><th class="zahl">Wetten</th><th class="zahl">Treffer</th><th class="zahl">Rendite</th></tr></thead>
      ${H.quotenbereiche.map(b => `<tr><td>${quote(b.von)} – ${b.bis > 50 ? "…" : quote(b.bis)}</td><td class="zahl">${b.wetten}</td><td class="zahl">${b.wetten ? pct(b.trefferquote, 0) : "–"}</td>
        <td class="zahl mono ${b.roi > 0 ? "ok" : b.roi < 0 ? "nok" : ""}">${b.roi == null ? "–" : (b.roi > 0 ? "+" : "") + pct(b.roi, 1)}</td></tr>`).join("")}</table></div>
    ${H.ueber_unter ? `<div class="karte"><h3>Über/Unter 2,5 Tore <span class="klein leise">Modell gegen Markt</span></h3>
      <dl class="tippzahlen"><div><dt>Anteil Über</dt><dd>${pct(H.ueber_unter.anteil_ueber, 0)}</dd></div><div><dt>Modell sagt Ø</dt><dd>${pct(H.ueber_unter.p_modell, 0)}</dd></div>
        <div><dt>Skill</dt><dd class="${H.ueber_unter.skill > 0 ? "ok" : "nok"}">${H.ueber_unter.skill == null ? "–" : (H.ueber_unter.skill > 0 ? "+" : "") + pct(H.ueber_unter.skill, 1)}</dd></div></dl>
      <table class="klein"><thead><tr><th>Edge ab</th><th class="zahl">Wetten</th><th class="zahl">Rendite</th></tr></thead>
      ${H.ueber_unter.filter.map(f => `<tr><td>${pct(f.min_edge, 0)}</td><td class="zahl">${f.wetten}</td><td class="zahl mono ${f.roi > 0 ? "ok" : f.roi < 0 ? "nok" : ""}">${f.roi == null ? "–" : (f.roi > 0 ? "+" : "") + pct(f.roi, 1)}</td></tr>`).join("")}</table>
      <div class="klein leise">${H.ueber_unter.mit_markt} Spiele mit Marktquote. Bet365-Quote als Stellvertreter.</div></div>` : ""}
    </div>
    <p class="klein leise">Stand ${esc(H.stand.replace("T", " "))}${H.fehler?.length ? ` · nicht geladen: ${esc(H.fehler.join(", "))}` : ""}. Nur Rückschau, keine Garantie. Die Ampel-Regeln ändert dieser Check nicht.</p>`;
  verbinden();
}
const saisonText = c => `20${c.slice(0, 2)}/${c.slice(2)}`;
function profilHtml(p) {
  const teile = [["1", "Heimsieg"], ["X", "Remis"], ["2", "Auswärtssieg"]];
  return `<div class="profilbalken" role="img" aria-label="${teile.map(([a, t]) => `${t} ${pct(p[a], 0)}`).join(", ")}">${teile.map(([a, t]) =>
      `<i class="p${a}" style="flex:${p[a]}" title="${t} ${pct(p[a], 1)}"><b>${a}</b> ${pct(p[a], 0)}</i>`).join("")}</div>
    <dl class="tippzahlen abstand"><div><dt>Ø Tore je Spiel</dt><dd>${komma(p.tore, 2)}</dd></div>
      <div><dt>Über 2,5 Tore</dt><dd>${pct(p.ueber_2_5, 0)}</dd></div></dl>`;
}
function kalibrierungSvg(k) {
  if (!k?.length) return `<div class="leise klein">Zu wenige Spiele.</div>`;
  const W = 260, Hh = 200, P = 28, x = v => P + v * (W - P - 8), y = v => Hh - P - v * (Hh - P - 8);
  const maxN = Math.max(...k.map(b => b.n));
  const gitter = [0, .25, .5, .75, 1].map(v => `<line x1="${x(0)}" y1="${y(v)}" x2="${x(1)}" y2="${y(v)}" class="gitter"/>
    <text x="${P - 4}" y="${y(v) + 3}" text-anchor="end">${v * 100}</text><text x="${x(v)}" y="${Hh - P + 13}" text-anchor="middle">${v * 100}</text>`).join("");
  const pfad = k.map((b, i) => `${i ? "L" : "M"}${x(b.p_mittel).toFixed(1)},${y(b.haeufigkeit).toFixed(1)}`).join(" ");
  const punkte = k.map(b => `<circle cx="${x(b.p_mittel).toFixed(1)}" cy="${y(b.haeufigkeit).toFixed(1)}" r="${(2.5 + 4 * Math.sqrt(b.n / maxN)).toFixed(1)}">
    <title>Modell ${pct(b.p_mittel, 0)} → eingetreten ${pct(b.haeufigkeit, 0)} (${b.n} Fälle)</title></circle>`).join("");
  return `<svg class="kalibrierung" viewBox="0 0 ${W} ${Hh}" role="img" aria-label="Kalibrierung: vorhergesagte gegen eingetretene Häufigkeit">
    ${gitter}<line x1="${x(0)}" y1="${y(0)}" x2="${x(1)}" y2="${y(1)}" class="diagonale"/>
    <path d="${pfad}" class="linie"/>${punkte}
    <text x="${x(.5)}" y="${Hh - 2}" text-anchor="middle" class="achse">Modell sagt (%)</text>
    <text x="9" y="${y(.5)}" text-anchor="middle" class="achse" transform="rotate(-90 9 ${y(.5)})">tritt ein (%)</text></svg>`;
}
function filterChart(stufen, aktuell) {
  const alle = stufen.flatMap(s => [s.modell.roi, s.mischung.roi]).filter(v => v != null);
  const max = Math.max(0.05, ...alle.map(Math.abs));
  const balken = (w, art) => {
    if (!w.wetten) return `<div class="fbalken leer"><span class="leise">keine Wette</span></div>`;
    const breite = Math.abs(w.roi) / max * 50;
    return `<div class="fbalken" title="${art}: ${w.wetten} Wetten, ${w.treffer} Treffer, Gewinn ${euro(w.gewinn)}">
      <span class="wert ${w.roi >= 0 ? "ok" : "nok"}">${w.roi > 0 ? "+" : ""}${pct(w.roi, 1)} <small>· ${w.wetten}</small></span>
      <span class="spur"><i class="${w.roi >= 0 ? "plus" : "minus"} ${art === "Modell" ? "m" : "x"}" style="${w.roi >= 0 ? "left:50%" : "right:50%"};width:${breite.toFixed(1)}%"></i></span></div>`;
  };
  return `<div class="filterchart">
    <div class="fkopf"><span>Mindest-Edge</span><span><i class="m"></i> nur Modell</span><span><i class="x"></i> Mischung (wie Prognose-Tipp)</span></div>
    ${stufen.map(s => `<div class="fzeile ${Math.abs(s.min_edge - aktuell) < 1e-9 ? "aktuell" : ""}"><b>${pct(s.min_edge, 0)}${Math.abs(s.min_edge - aktuell) < 1e-9 ? " ◂ eingestellt" : ""}</b>
      ${balken(s.modell, "Modell")}${balken(s.mischung, "Mischung")}</div>`).join("")}
    <div class="fachse"><span></span><span>Verlust ◂ 0 ▸ Gewinn (Rendite · Anzahl Wetten)</span></div></div>`;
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
    ["regeln.max_edge", "Regel U: höchster plausibler Edge (%)", "darüber gilt der Edge als Fehleinschätzung", "pct"],
    ["regeln.remis_daempfung", "Unentschieden: zählender Anteil der KI-Abweichung (%)", "50 % = halbe Abweichung vom fairen Markt · 100 % = keine Dämpfung", "pct"],
    ["regeln.aussenseiter_ab", "Außenseiter ab Tipico-Quote", ""],
    ["regeln.aussenseiter_daempfung", "Außenseiter: zählender Anteil der KI-Abweichung (%)", "", "pct"],
  ]],
  ["Wettfenster", [
    ["wettfenster.start_minuten_vor_anpfiff", "Wettfenster ab (Minuten vor Anpfiff)", ""],
    ["wettfenster.ende_minuten_vor_anpfiff", "Wettfenster bis (Minuten vor Anpfiff)", ""],
    ["wettfenster.min_minuten_vor_anpfiff", "Keine Wette, wenn Anpfiff näher als (Minuten)", ""],
    ["ablauf.aufstellung_pruefen_ab_min", "Startelfen prüfen ab (Minuten vor Anpfiff)", "danach Runde 4 und – im Autopilot – gleich die Wette"],
    ["wettsteuer", "Wettsteuer (%)", "0, solange Tipico die Steuer selbst trägt", "pct"],
  ]],
  ["Tipps & Kombis", [
    ["regeln.knapp_ab_edge", "Ampel-Anzeige: „knapp“ ab Edge (%)", "nur Anzeige: Spiele ohne Value mit höherem Edge heißen „knapp“ statt „kein Value“ · 0 = jeder positive Edge", "pct"],
    ["tipps.modell_gewicht", "Anteil Statistikmodell im Prognose-Tipp (%)", "Standard, bis die App das Gewicht ab 20 Spielen selbst lernt (höchstens 60 %)", "pct"],
    ["ablauf.quoten_verlauf_intervall_min", "Quotenverlauf: Quoten neu lesen alle (Minuten)", "analysierte Spiele der nächsten 24 Stunden, nur lesen · 0 = aus"],
    ["tipps.min_spiele_liga_gewicht", "Eigenes Modellgewicht je Liga ab (Spielen)", "vorher gilt das gemeinsame Gewicht aller Ligen"],
    ["modell.elo_anteil", "Elo-Anteil im Statistikmodell (%)", "am Saisonanfang automatisch höher; der Historische Check zeigte 50 % als besten Wert", "pct"],
    ["modell.tore_modell_anteil", "Torerwartung: Anteil Statistikmodell (%)", "Rest aus den Marktquoten (1X2 und Über/Unter) · im Historischen Check war der Markt am besten", "pct"],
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
      <div class="karte"><h2>Automatische Vorbereitung</h2>
        <label class="check"><input type="checkbox" data-pfad="vorbereitung.aktiv" data-alt="${!!W.vorbereitung?.aktiv}" ${W.vorbereitung?.aktiv ? "checked" : ""}> Heutige Spiele automatisch analysieren</label>
        <p class="klein leise">Für ausgewählte Spiele lädt die App Daten und Quoten. Sie prüft beide offiziellen Startelfen und legt grüne Empfehlungen lokal zur Bestätigung vor. Das Setzen bleibt manuell. Der Wett-Autopilot hat Vorrang, falls Sie ihn einschalten.</p>
        <label class="check"><input type="checkbox" data-pfad="vorbereitung.tipico_anmeldung" data-alt="${!!W.vorbereitung?.tipico_anmeldung}" ${W.vorbereitung?.tipico_anmeldung ? "checked" : ""}> Tipico-Sitzung automatisch wiederaufnehmen</label>
        <p class="klein leise">Die App nutzt die gespeicherte Sitzung im Wettsyndikat-Chrome – auch im Autopilot direkt vor einer Wette. Verlangt Tipico ein Passwort oder eine Sicherheitsprüfung, erscheint ein Hinweis.</p>
        <label class="check"><input type="checkbox" data-pfad="tipico_login.aktiv" data-alt="${W.tipico_login?.aktiv !== false}" ${W.tipico_login?.aktiv !== false ? "checked" : ""}> Tipico-Anmeldung vor dem Setzen prüfen</label>
        <div class="einst-gruppe"><label for="f-tl">Minuten vor dem Setzen</label><input type="number" step="1" id="f-tl" data-pfad="tipico_login.minuten_vor_wette" data-alt="${W.tipico_login?.minuten_vor_wette ?? 10}" value="${W.tipico_login?.minuten_vor_wette ?? 10}"></div>
        <p class="klein leise">Je Anstoßzeit einmal, kurz bevor die App frühestens setzt (Startelfen-Prüfung). Ist die Sitzung abgelaufen und nicht wiederherstellbar, warnt die App in der Übersicht – anmelden musst du dich selbst.</p></div>
      <div class="karte"><h2>Wett-Autopilot</h2>
        <label class="check"><input type="checkbox" data-pfad="autopilot.aktiv" data-alt="${W.autopilot.aktiv}" ${W.autopilot.aktiv ? "checked" : ""}> Autopilot an – arbeitet ohne Klick</label>
        <label class="check"><input type="checkbox" data-pfad="tipico_ausfuehrung" data-alt="${W.tipico_ausfuehrung !== false}" ${W.tipico_ausfuehrung !== false ? "checked" : ""}> Bei Tipico ausführen (Anmeldung prüfen, Wettschein ausfüllen, setzen)</label>
        <p class="klein leise">Aus: Die App liest bei Tipico nur Quoten, meldet sich nie an und füllt keinen Wettschein aus. Der Autopilot analysiert weiter und schreibt seinen Tipp als Papier-Tipp mit der aktuellen Tipico-Quote mit – Auswertung Karte 15.</p>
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
        <p class="klein leise">Die lokale Brücke verwendet Claude Code und Antigravity. Bei Gemini bildet die Brücke Modell und Stufe zu einer CLI-ID wie <code>gemini-4-neon-high</code>.</p>
        <details><summary class="klein">Optionen für Browser/API</summary><div class="einst-gruppe abstand">
        ${MODELLE.map((m) => `<label class="klein leise">API-Modell ${m}</label><input data-pfad="api_modelle.${m}" data-alt="${esc(W.api_modelle[m])}" value="${esc(W.api_modelle[m])}">`).join("")}
        <label class="klein">Websuche bei API</label><input type="checkbox" data-pfad="api_modelle.websuche" data-alt="${W.api_modelle.websuche}" ${W.api_modelle.websuche ? "checked" : ""}></div>
        <p class="klein leise">Der API-Adapter liest den Schlüssel aus <code>ANTHROPIC_API_KEY</code> oder <code>GEMINI_API_KEY</code>.</p></details></div>
      <div class="karte"><h2>Chrome</h2><div class="einst-gruppe"><label>Remote-Debugging-Adresse</label><input data-pfad="chrome.cdp_url" data-alt="${esc(W.chrome.cdp_url)}" value="${esc(W.chrome.cdp_url)}"></div></div>
      <div class="karte"><h2>Frühquoten</h2>
        <label class="check"><input type="checkbox" data-pfad="fruehquoten.aktiv" data-alt="${!!W.fruehquoten?.aktiv}" ${W.fruehquoten?.aktiv ? "checked" : ""}> Quoten schon unter der Woche lesen</label>
        <p class="klein leise">Lädt die Spiele der nächsten Tage (ohne Analyse) und liest die Quoten in Ruhe, eine Abfrage nach der anderen. Starke Bewegungen werden markiert. Gesetzt wird nichts.</p>
        <div class="einst-gruppe">${[["fruehquoten.tage_voraus", "Tage im Voraus"], ["fruehquoten.referenz_intervall_std", "Referenzquote alle (Stunden)"],
          ["fruehquoten.tipico_ab_std", "Tipico ab (Stunden vor Anpfiff)"], ["fruehquoten.tipico_intervall_std", "Tipico alle (Stunden)"],
          ["fruehquoten.alarm_pp", "Markieren ab Bewegung (Prozentpunkte)"]].map(([pfad, name]) => {
            const v = holeWert(W, pfad);
            return `<label for="f-${pfad}">${esc(name)}</label><input type="number" step="any" id="f-${pfad}" data-pfad="${pfad}" data-alt="${v}" value="${v}">`; }).join("")}</div></div>
      <div class="karte"><h2>Zusatzdaten</h2>
        ${[["zusatzdaten.belastung", "Belastung lesen (Ruhetage, Spiele in 14 Tagen)", "FotMob-Teamseiten, alle Wettbewerbe"],
           ["zusatzdaten.weitere_maerkte", "Über/Unter und Handicap lesen", "football-data.co.uk, nur Papier"],
           ["zusatzdaten.historie_auffrischen", "Spielzeiten täglich auffrischen", "für Elo und Ligaprofil"],
           ["zusatzdaten.xg_form", "xG-Form der letzten Ligaspiele lesen", "open-matchday (GitHub), nur Information"]].map(([pfad, name, erkl]) => {
          const v = !!holeWert(W, pfad);
          return `<label class="check"><input type="checkbox" data-pfad="${pfad}" data-alt="${v}" ${v ? "checked" : ""}> ${esc(name)}</label><p class="klein leise">${esc(erkl)}</p>`; }).join("")}</div>
    </div>
    <div class="zeile abstand"><button class="btn primaer" id="speichern">Einstellungen speichern</button></div>
    <div class="raster abstand">
      <div class="karte"><div class="zeile zwischen"><h2>Tipico-Selbsttest</h2><button class="btn" id="selbsttest">Jetzt testen</button></div>
        <p class="klein leise">Öffnet für jede Liga die Tipico-Seite, sucht ein anstehendes Spiel und liest den 3-Weg-Markt. Nur lesen – kein Klick auf Quoten, kein Wettschein. Dauert etwa eine Minute je Liga.</p>
        <div id="selbsttest-erg"></div></div>
      <div class="karte"><div class="zeile zwischen"><h2>Datenbank-Sicherung</h2><button class="btn" id="sichern">Jetzt sichern</button></div>
        <p class="klein leise">Die App sichert einmal täglich und behält 14 Tage. Vor jeder Wiederherstellung sichert sie den aktuellen Stand zusätzlich.</p>
        <div id="sicherungen"></div></div>
    </div>
    <div class="karte abstand"><div class="zeile zwischen"><h2>Seiten-Diagnose</h2><button class="btn" id="diagnose">Selektoren testen</button></div>
      <p class="klein leise">Öffnet jede Seite kurz und zeigt, welche Elemente gefunden werden (nur lesen, nichts wird gesendet oder gesetzt).
      Prompts, Selektoren und Teamnamen stehen in <span class="mono">${esc(EINST.config_ordner)}</span> (prompts.yaml, selektoren.yaml, teams.yaml) – mit einem Texteditor änderbar, danach App neu starten.</p>
      <div id="diag"></div></div>
    ${Object.keys(EINST.modell_limits || {}).length ? `<div class="karte abstand"><h2>Gemeldete Nutzungslimits</h2>${Object.entries(EINST.modell_limits).map(([m, g]) => `<div>${esc(m)}: ${esc(g)} <button class="btn klein" data-reset="${esc(m)}">zurücksetzen</button></div>`).join("")}</div>` : ""}`;

  $("#speichern").onclick = () => einstellungenSpeichern(false);
  selbsttestZeigen((await api("GET", "/api/tipico/selbsttest")).daten);
  $("#selbsttest").onclick = async e => {
    e.target.disabled = true; e.target.textContent = "teste … (öffnet Tabs)";
    const r2 = await aktion("POST", "/api/tipico/selbsttest", undefined, "Selbsttest abgeschlossen");
    e.target.disabled = false; e.target.textContent = "Jetzt testen";
    if (r2.ok) selbsttestZeigen(r2.daten);
  };
  sicherungenZeigen();
  $("#sichern").onclick = async () => { const r2 = await aktion("POST", "/api/sicherungen/anlegen", undefined, "Sicherung angelegt"); if (r2.ok) sicherungenZeigen(); };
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
function selbsttestZeigen(d) {
  const ziel = $("#selbsttest-erg");
  if (!ziel) return;
  if (!d || !d.ligen) { ziel.innerHTML = `<p class="klein leise">Noch nicht getestet.</p>`; return; }
  ziel.innerHTML = `<table class="klein"><thead><tr><th>Liga</th><th>Seite</th><th class="zahl">Spiele</th><th>Testspiel</th><th>Markt</th></tr></thead>
    ${d.ligen.map(x => `<tr title="${esc(x.fehler || "")}"><td>${ligaChip(x.liga)}</td><td>${x.seite_ok ? '<span class="ok">✓</span>' : '<span class="nok">✗</span>'}</td>
      <td class="zahl">${x.spiele_links ?? "–"}</td><td>${x.testspiel ? esc(x.testspiel) + (x.spiel_ok ? ' <span class="ok">✓</span>' : x.spiel_ok === false ? ' <span class="nok">✗</span>' : "") : '<span class="leise">kein Spiel geladen</span>'}</td>
      <td>${x.markt_ok ? `<span class="ok">✓</span> <span class="mono">${AUSG.map(a => quote(x.quoten[a])).join(" / ")}</span>` : x.markt_ok === false ? '<span class="nok">✗</span>' : "–"}</td></tr>
      ${x.fehler ? `<tr><td></td><td colspan="4" class="klein nok">${esc(x.fehler)}</td></tr>` : ""}`).join("")}</table>
    <p class="klein leise">Stand ${uhr(d.zeit)} · ${d.ok ? '<span class="ok">alles in Ordnung</span>' : '<span class="nok">mindestens eine Liga prüfen (Adresse in selektoren.yaml)</span>'}</p>`;
}
async function sicherungenZeigen() {
  const ziel = $("#sicherungen");
  if (!ziel) return;
  const r = await api("GET", "/api/sicherungen");
  if (!r.ok) return;
  const L = r.daten.liste;
  ziel.innerHTML = L.length ? `<table class="klein">${L.slice(0, 16).map(x => `<tr><td class="mono">${esc(x.datum)}</td><td>${esc(x.art)}</td><td class="zahl">${komma(x.groesse / 1048576, 1)} MB</td>
      <td><button class="btn klein" data-wiederherstellen="${esc(x.name)}">Zurückspielen</button></td></tr>`).join("")}</table>
      <p class="klein leise">Ordner: <span class="mono">${esc(r.daten.ordner)}</span></p>` : `<p class="klein leise">Noch keine Sicherung – die erste entsteht beim nächsten Zeitplan-Takt.</p>`;
  $$("[data-wiederherstellen]").forEach(b => b.onclick = async () => {
    const name = b.dataset.wiederherstellen;
    if (!(await bestaetigeDialog("Sicherung zurückspielen?", `Die Datenbank wird auf den Stand <b>${esc(name)}</b> gesetzt. Alles, was danach geschah (Analysen, Wetten, Ergebnisse), ist dann nicht mehr in der App.
        Der jetzige Stand wird vorher als eigene Sicherung abgelegt und kann wieder zurückgespielt werden.`, "Zurückspielen", true))) return;
    const r2 = await aktion("POST", "/api/sicherungen/wiederherstellen", { name, bestaetigt: true }, "Sicherung zurückgespielt");
    if (r2.ok) { await statusLaden(); sicherungenZeigen(); }
  });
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
      <p>Zum Neustart <strong>start.bat</strong> im App-Ordner doppelklicken.</p>`);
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
statusLaden().then(ok => { if (ok) render(); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) takt(); });
const taktTimer = setInterval(takt, 3000);
