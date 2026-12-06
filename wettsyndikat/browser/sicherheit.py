"""Sicherheitsprüfungen auf Webseiten (Abschnitte 7.3 und 9.1).

Die App umgeht nichts: Bei Login-Seite, Captcha, Verifizierung,
Sicherheitsabfrage oder Text, der der Automatisierung Anweisungen gibt,
bricht sie sofort ab, macht einen Screenshot und wartet auf den Nutzer.
"""
from __future__ import annotations

from ..config import Konfig
from .finder import seitentext, treffer


class SeitenProblem(Exception):
    def __init__(self, art: str, grund: str):
        super().__init__(grund)
        self.art = art      # captcha | login | anweisung | verboten | dialog | fehler
        self.grund = grund


async def _sichtbar_css(page, selektoren: list[str]) -> bool:
    for css in selektoren or []:
        try:
            loc = page.locator(css)
            n = await loc.count()
            for i in range(min(n, 5)):
                if await loc.nth(i).is_visible():
                    return True
        except Exception:  # noqa: BLE001
            continue
    return False


async def pruefe_seite(page, cfg: Konfig, *, passwort_ist_login: bool = True,
                       anweisungen_pruefen: bool = True, text: str | None = None) -> None:
    """Wirft ``SeitenProblem``, wenn die Seite etwas zeigt, bei dem abgebrochen
    werden muss. ``text``: bereits gelesener Seitentext (optional)."""
    sich = cfg.sel("sicherheit", {})
    if text is None:
        text = await seitentext(page)
    t = treffer(text, sich.get("captcha_texte", []))
    if t or await _sichtbar_css(page, sich.get("captcha_css", [])):
        raise SeitenProblem("captcha", "Captcha, Verifizierung oder Sicherheitsabfrage erkannt")
    if passwort_ist_login and await _sichtbar_css(page, sich.get("passwort_css", [])):
        raise SeitenProblem("login", "Login-Seite erkannt (Passwortfeld sichtbar)")
    if anweisungen_pruefen:
        t = treffer(text, sich.get("anweisungs_texte", []))
        if t:
            raise SeitenProblem("anweisung", f"Text auf der Seite gibt der Automatisierung Anweisungen ({t})")


def aktionsaufforderungen(text: str, cfg: Konfig) -> list[str]:
    """Findet in KI-Antworten Aufforderungen zu Aktionen. Sie werden NIE
    ausgeführt, nur protokolliert und angezeigt (Abschnitt 9.1)."""
    funde = []
    for m in cfg.sel("sicherheit.antwort_aktions_texte", []) or []:
        if treffer(text, [m]):
            funde.append(m)
    return funde
