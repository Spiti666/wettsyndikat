"""Senden und Auslesen über die Web-Oberfläche (Abschnitt 4.2) gegen eine
nachgebaute Chat-Seite im echten Chrome."""
import pytest
from conftest import block
from mockseiten import ChatSzenario, MockChrome, chat_route

from wettsyndikat import datenblock
from wettsyndikat.adapter.base import AdapterFehler
from wettsyndikat.adapter.web import WebChatAdapter
from wettsyndikat.notaus import NotAus

LANG = "Begründung: " + "Die Marktquote wirkt fair, Ausfälle sind eingepreist. " * 30


async def mit_chat(cfg, db, sz: ChatSzenario, aktion):
    notaus = NotAus()
    async with MockChrome(cfg, notaus) as chrome:
        await chrome.context.route("https://claude.ai/**", lambda r: chat_route(r, sz))
        ad = WebChatAdapter("Claude", cfg, chrome, db, notaus)
        try:
            return await aktion(ad)
        finally:
            await ad.schliessen()


async def test_senden_auslesen_und_chat_adresse(cfg, db):
    antwort = LANG + "\n" + block("Claude", 1, (45.4, 28.1, 26.5))
    sz = ChatSzenario(antwort=antwort)

    async def lauf(ad):
        await ad.oeffnen("1001")
        assert ad.modellname_ui == "Claude Opus 5.5"
        text = await ad.senden("Du bist Claude … " + "x" * 3000, timeout_s=60)
        return text, ad.chat_url

    text, url = await mit_chat(cfg, db, sz, lauf)
    assert text.strip() == antwort.strip()            # komplette Antwort, nicht nur ein Teil
    assert url == "https://claude.ai/chat/abc-123"     # Chat-Adresse fürs Logbuch
    assert sz.prompts and len(sz.prompts[0]) > 3000     # langer Prompt vollständig eingefügt
    pr = datenblock.pruefe(text, modell="Claude", erlaubte_runden=(1,), fair_prozent={"1": 45.4, "X": 28.1, "2": 26.5})
    assert pr.gueltig, pr.fehler


async def test_zeitlimit(cfg, db):
    sz = ChatSzenario(antwort=LANG, endlos=True)       # Stopp-Knopf verschwindet nie

    async def lauf(ad):
        await ad.oeffnen("1001")
        with pytest.raises(AdapterFehler) as ex:
            await ad.senden("Hallo", timeout_s=4)
        return ex.value

    fehler = await mit_chat(cfg, db, sz, lauf)
    assert fehler.art == "timeout"


async def test_nutzungslimit_wird_erkannt(cfg, db):
    sz = ChatSzenario(limit_banner=True)

    async def lauf(ad):
        await ad.oeffnen("1001")
        with pytest.raises(AdapterFehler) as ex:
            await ad.senden("Hallo", timeout_s=4)
        return ex.value

    fehler = await mit_chat(cfg, db, sz, lauf)
    assert fehler.art == "limit"


async def test_bestehenden_chat_wieder_aufnehmen(cfg, db):
    sz = ChatSzenario(antwort="ok " * 10)

    async def lauf(ad):
        await ad.oeffnen("1001", chat_url="https://claude.ai/chat/abc-123")
        assert ad.page.url == "https://claude.ai/chat/abc-123"
        return await ad.senden("Runde 2", timeout_s=30)

    assert (await mit_chat(cfg, db, sz, lauf)).startswith("ok")


async def test_anonym_mit_anmelden_knopf_gilt_als_nicht_eingeloggt(cfg, db):
    """ChatGPT und Gemini erlauben anonymes Chatten – trotzdem muss die App
    „Bitte neu einloggen“ melden, statt mit einem anonymen Modell zu arbeiten."""
    sz = ChatSzenario(antwort="x", anonym=True)

    async def lauf(ad):
        with pytest.raises(AdapterFehler) as ex:
            await ad.oeffnen("1001")
        return ex.value

    fehler = await mit_chat(cfg, db, sz, lauf)
    assert fehler.art == "login" and "neu einloggen" in fehler.grund


async def test_login_status_im_vorhandenen_tab_ohne_neuen_tab(cfg, db):
    """Die Login-Prüfung sieht nur vorhandene Tabs an – kein neuer Tab, kein
    Fokuswechsel, der Tab des Nutzers bleibt offen."""
    from wettsyndikat.notaus import NotAus
    for anonym, erwartet in ((False, "Claude Opus 5.5"), (True, None)):
        sz = ChatSzenario(antwort="x", anonym=anonym)
        async with MockChrome(cfg, NotAus()) as chrome:
            await chrome.context.route("https://claude.ai/**", lambda r: chat_route(r, sz))
            nutzer_tab = await chrome.context.new_page()          # Tab „des Nutzers“
            await nutzer_tab.goto("https://claude.ai/new")
            tab = chrome.vorhandener_tab("claude.ai")
            assert tab is nutzer_tab
            vorher = len(chrome.context.pages)
            ad = WebChatAdapter("Claude", cfg, chrome, db, NotAus())
            if erwartet:
                assert await ad.status_im_tab(tab) == erwartet
            else:
                with pytest.raises(AdapterFehler):
                    await ad.status_im_tab(tab)
            assert len(chrome.context.pages) == vorher and not nutzer_tab.is_closed()
