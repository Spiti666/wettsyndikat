"""Nachgebaute Tipico- und Chat-Seiten für Tests im echten Chrome (headless).

Die Seiten werden über Playwright-Routing unter den echten Adressen
(sports.tipico.de, claude.ai) ausgeliefert – so laufen auch die Adress-Sperren
der App unverändert mit. Es wird nichts ins Internet gesendet.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import pytest
from playwright.async_api import async_playwright

from wettsyndikat import zeit
from wettsyndikat.browser.chrome import Chrome


@dataclass
class TipicoSzenario:
    heim: str = "Schalke 04"
    gast: str = "Borussia Dortmund"
    anpfiff: str = ""
    quoten: tuple = ("2,10", "3,40", "3,60")
    eingeloggt: bool = True
    extra_html: str = ""                 # z. B. Captcha-Text, Dialog, Anweisung
    nur_zweitmannschaft: bool = False
    steuer: float = 0.0
    gebuehr: str = "0,00"                # tatsächliche Gebühr auf dem Wettschein
    ablehnung: str | None = None         # Tipico lehnt beim Platzieren ab (Text auf dem Wettschein)
    ohne_wett_id: bool = False           # Bestätigung ohne Wett-ID
    meine_wetten_ohne_id: bool = False   # „Meine Wetten“ zeigt die Wette ohne Wett-ID
    bestaetigung_verzoegert: bool = False  # Bestätigung erst nach 3,5 s (Wettschein bleibt so lange stehen)
    meldung_nach_klick: str | None = None  # technische Meldung nach dem Klick (Wette evtl. trotzdem angenommen)
    schein_tipp: str | None = None       # Wettzeile zeigt einen ANDEREN Tipp als angeklickt (z. B. "X")
    ohne_quoten_schalter: bool = False   # Schalter „Alle Quotenänderungen akzeptieren“ fehlt
    quoten_meldung: str | None = None    # mehrdeutige Quotenmeldung ohne neue Quote
    quotenaenderung: str | None = None   # neue Quote beim Platzieren
    platziert: list = field(default_factory=list)
    aufrufe: list = field(default_factory=list)


_SEITE = """<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Tipico</title></head><body>
<header>{kopf}</header><main>{inhalt}</main></body></html>"""


def _kopf(s: TipicoSzenario) -> str:
    if s.eingeloggt:
        return '<span data-testid="balance">25,00 €</span> <a href="/de/meine-wetten">Meine Wetten</a>'
    return '<button>Anmelden</button>'


def _liga(s: TipicoSzenario) -> str:
    t = zeit.lokal(zeit.parse(s.anpfiff))
    links = ['<a href="https://sports.tipico.de/de/event/777"><span>FC Bayern München</span> <span>VfB Stuttgart</span> <span>18:30</span></a>',
             f'<a href="https://sports.tipico.de/de/event/999"><span>{s.heim} II</span> <span>{s.gast} II</span> <span>{t:%H:%M}</span></a>']
    if not s.nur_zweitmannschaft:
        links.insert(1, f'<a href="https://sports.tipico.de/de/event/123"><span>{s.heim}</span> <span>{s.gast}</span> <span>{t:%H:%M}</span></a>')
    return "<h1>Bundesliga</h1><ul>" + "".join(f"<li>{l}</li>" for l in links) + "</ul>"


def _event(s: TipicoSzenario) -> str:
    t = zeit.lokal(zeit.parse(s.anpfiff))
    q1, qx, q2 = s.quoten
    szen = json.dumps({"steuer": s.steuer, "quotenaenderung": s.quotenaenderung, "heim": s.heim, "gast": s.gast,
                       "gebuehr": s.gebuehr, "ablehnung": s.ablehnung, "ohne_id": s.ohne_wett_id,
                       "verzoegert": s.bestaetigung_verzoegert,
                       "meldung": s.meldung_nach_klick,
                       "schein_tipp": s.schein_tipp, "ohne_schalter": s.ohne_quoten_schalter,
                       "quoten_meldung": s.quoten_meldung})
    return f"""
<div><h1>{s.heim} – {s.gast}</h1><div>Fußball · Deutschland · Bundesliga</div><div>{t:%d.%m.%Y} {t:%H:%M}</div></div>
{s.extra_html}
<section><h3>Doppelte Chance</h3><div><button>1X<br>1,25</button><button>12<br>1,30</button><button>X2<br>1,70</button></div></section>
<section><h3>3-Weg</h3><div><button class="q" data-t="1">1<br>{q1}</button><button class="q" data-t="X">X<br>{qx}</button><button class="q" data-t="2">2<br>{q2}</button></div></section>
<aside role="region" aria-label="Wettschein"><h2>Wettschein</h2><div id="schein"></div></aside>
<script>
const S = {szen};
let auswahl = null;
document.querySelectorAll('button.q').forEach(b => b.addEventListener('click', () => {{
  auswahl = {{t: b.dataset.t, q: b.innerText.split('\\n').pop().trim()}}; zeige();
}}));
function gewinn() {{
  const inp = document.getElementById('einsatz'); if (!inp) return;
  const e = parseFloat(inp.value.replace(',', '.')) || 0, q = parseFloat(auswahl.q.replace(',', '.'));
  document.getElementById('gewinn').textContent = (e * q * (1 - S.steuer)).toFixed(2).replace('.', ',');
  document.getElementById('platz').textContent = e.toFixed(2).replace('.', ',') + ' € Wette abgeben';
}}
function zeige() {{
  const el = document.getElementById('schein');
  if (!auswahl) {{ el.innerHTML = '<p>Dein Wettschein ist leer</p>'; return; }}
  const t = S.schein_tipp || auswahl.t;
  const name = t === '1' ? S.heim : (t === '2' ? S.gast : 'Unentschieden');
  el.innerHTML = `<section data-testid="betslip-selection"><div>Tipp: ${{name}}</div><div>${{S.heim}} - ${{S.gast}}</div>
    <div class="quote">${{auswahl.q}}</div><button aria-label="Entfernen">✕</button></section>
    <button id="leeren">Alle löschen</button>
    <div role="tablist"><button role="tab">Einzel</button><button role="tab">Kombi</button></div>
    <div>Gebühr <s>0,19 €</s> ${{S.gebuehr}} €</div>
    <label>Einsatz <input id="einsatz" type="text"></label>
    <div>Möglicher Gewinn: <span id="gewinn">0,00</span> €</div>
    ${{S.ohne_schalter ? '' : '<label><input type="checkbox" id="alle"> Alle Quotenänderungen akzeptieren</label>'}}
    <button id="platz">0,00 € Wette abgeben</button><div id="meldung"></div>`;
  el.querySelector('[aria-label=Entfernen]').onclick = () => {{ auswahl = null; zeige(); }};
  el.querySelector('#leeren').onclick = () => {{ auswahl = null; zeige(); }};
  el.querySelector('#einsatz').addEventListener('input', gewinn);
  el.querySelector('#platz').onclick = platzieren;
}}
async function platzieren() {{
  if (S.quotenaenderung && !auswahl.geaendert) {{
    auswahl.geaendert = true; auswahl.q = S.quotenaenderung;
    document.querySelector('.quote').textContent = S.quotenaenderung;
    document.querySelector(`button.q[data-t="${{auswahl.t}}"]`).innerHTML = auswahl.t + '<br>' + S.quotenaenderung;
    gewinn();
    const m = document.getElementById('meldung');
    m.innerHTML = 'Die Quote hat sich geändert. <button id="akz">Quotenänderung akzeptieren</button>';
    m.querySelector('#akz').onclick = platzieren;
    return;
  }}
  if (S.ablehnung) {{ document.getElementById('meldung').textContent = S.ablehnung; return; }}
  if (S.quoten_meldung) {{ document.getElementById('meldung').textContent = S.quoten_meldung; return; }}
  if (S.meldung) {{   // Tipico hat den Auftrag erhalten, die Bestätigung kommt aber nicht an
    await fetch('/__platziert', {{method: 'POST', body: JSON.stringify({{t: auswahl.t, q: auswahl.q, einsatz: document.getElementById('einsatz').value}})}});
    document.getElementById('meldung').textContent = S.meldung; return;
  }}
  await fetch('/__platziert', {{method: 'POST', body: JSON.stringify({{t: auswahl.t, q: auswahl.q, einsatz: document.getElementById('einsatz').value}})}});
  const fertig = () => {{ document.getElementById('schein').innerHTML = S.ohne_id ? '<p>Deine Wette wurde erfolgreich platziert.</p>'
    : '<p>Deine Wette wurde erfolgreich platziert. Wett-ID: TIP-ABC12345</p>'; }};
  if (S.verzoegert) setTimeout(fertig, 3500); else fertig();
}}
zeige();
</script>"""


def _meine_wetten(s: TipicoSzenario) -> str:
    kennung = "" if s.meine_wetten_ohne_id else " · Wett-ID TIP-ABC12345"
    zeilen = "".join(f"<li>{s.heim} – {s.gast} · Tipp {p['t']} · Quote {p['q']}{kennung}</li>" for p in s.platziert)
    return f"<h1>Meine Wetten</h1><ul>{zeilen or '<li>Keine offenen Wetten</li>'}</ul>"


async def tipico_route(route, s: TipicoSzenario):
    req = route.request
    url = req.url
    s.aufrufe.append(url)
    if url.endswith("/__platziert"):
        s.platziert.append(json.loads(req.post_data or "{}"))
        return await route.fulfill(status=200, body="{}", content_type="application/json")
    pfad = url.split("sports.tipico.de", 1)[1].split("?")[0]
    if pfad.startswith("/de/event/"):
        inhalt = _event(s)
    elif pfad.startswith("/de/alle/fussball"):
        inhalt = _liga(s)
    elif pfad.startswith("/de/meine-wetten"):
        inhalt = _meine_wetten(s)
    else:
        inhalt = "<h1>Sportwetten</h1>"
    await route.fulfill(status=200, content_type="text/html; charset=utf-8",
                        body=_SEITE.format(kopf=_kopf(s), inhalt=inhalt))


# ---------------------------------------------------------------------------------------------
@dataclass
class ChatSzenario:
    antwort: str = ""
    antwort_nachfrage: str = ""
    endlos: bool = False
    limit_banner: bool = False
    anonym: bool = False                  # Seite erlaubt Chatten ohne Login, zeigt „Anmelden“
    prompts: list = field(default_factory=list)


def chat_html(s: ChatSzenario) -> str:
    daten = json.dumps({"antwort": s.antwort, "nachfrage": s.antwort_nachfrage, "endlos": s.endlos, "limit": s.limit_banner})
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Claude</title></head><body>
<button data-testid="model-selector-dropdown">Claude Opus 5.5</button>
{'<button>Anmelden</button>' if s.anonym else ''}
<div id="verlauf"></div>
<div class="ProseMirror" contenteditable="true" role="textbox" aria-label="Write your prompt to Claude"></div>
<button aria-label="Send message" id="senden">↑</button>
<script>
const S = {daten};
const box = document.querySelector('[role=textbox]');
document.getElementById('senden').onclick = async () => {{
  const text = box.innerText; box.innerText = '';
  await fetch('/__prompt', {{method: 'POST', body: text}});
  const u = document.createElement('div'); u.className = 'user'; u.textContent = text;
  document.getElementById('verlauf').append(u);
  if (S.limit) {{ const b = document.createElement('div'); b.textContent = "You've reached your usage limit. Please try again later."; document.body.append(b); return; }}
  const a = document.createElement('div'); a.setAttribute('data-testid', 'assistant-message'); a.style.whiteSpace = 'pre-wrap';
  document.getElementById('verlauf').append(a);
  const stop = document.createElement('button'); stop.setAttribute('aria-label', 'Stop response'); stop.textContent = '■';
  document.body.append(stop);
  const antwort = text.includes('erneut aus') ? S.nachfrage : S.antwort;
  let i = 0;
  const iv = setInterval(() => {{
    i += 60; a.textContent = antwort.slice(0, i);
    if (i >= antwort.length && !S.endlos) {{ clearInterval(iv); stop.remove(); history.pushState({{}}, '', '/chat/abc-123'); }}
  }}, 80);
}};
</script></body></html>"""


async def chat_route(route, s: ChatSzenario):
    if route.request.url.endswith("/__prompt"):
        s.prompts.append(route.request.post_data or "")
        return await route.fulfill(status=200, body="{}")
    await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=chat_html(s))


class MockChrome:
    """Startet einen headless Chrome und verdrahtet ihn mit der echten Chrome-Klasse der App."""

    def __init__(self, cfg, notaus):
        self.cfg = cfg
        self.notaus = notaus
        self.pw = None
        self.browser = None
        self.chrome: Chrome | None = None

    async def __aenter__(self) -> Chrome:
        self.pw = await async_playwright().start()
        try:
            self.browser = await self.pw.chromium.launch(channel="chrome", headless=True)
        except Exception as ex:  # noqa: BLE001
            await self.pw.stop()
            pytest.skip(f"Google Chrome nicht startbar: {ex}")
        ctx = await self.browser.new_context(locale="de-DE", timezone_id="Europe/Berlin")
        self.chrome = Chrome(self.cfg, self.notaus)
        self.chrome._pw = self.pw
        self.chrome.browser = self.browser
        self.chrome.context = ctx
        return self.chrome

    async def __aexit__(self, *a):
        try:
            await self.browser.close()
        finally:
            await self.pw.stop()
