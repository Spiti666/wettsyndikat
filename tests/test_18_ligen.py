"""Premier League, Serie A und LaLiga: Konfiguration, Teamnamen und Liga-Prüfung bei Tipico."""
import pytest

from wettsyndikat.notaus import NotAus
from wettsyndikat.teams import TeamZuordnung, normalform
from wettsyndikat.tipico import seite as seite_modul

LIGEN = ["1. Bundesliga", "2. Bundesliga", "Premier League", "Serie A", "LaLiga"]


def test_alle_ligen_in_jeder_quelle_konfiguriert(cfg):
    assert list(cfg.sel("fotmob.ligen")) == LIGEN
    for pfad in ("oddsportal.liga_urls", "kicker.ligen", "tipico.liga_urls", "tipico.liga_namen"):
        assert set(cfg.sel(pfad)) == set(LIGEN), pfad
    assert {v["id"] for v in cfg.sel("fotmob.ligen").values()} == {54, 146, 47, 55, 87}


def test_teamnamen_ohne_ueberschneidung(cfg):
    gesehen: dict[str, str] = {}
    for schluessel, namen in cfg.teams["vereine"].items():
        for n in [schluessel, *namen]:
            k = normalform(str(n))
            assert gesehen.setdefault(k, schluessel) == schluessel, f"{n} gehört zu {gesehen[k]} und {schluessel}"


@pytest.mark.parametrize("a,b,gleich", [
    ("Inter", "Inter Mailand", True), ("AC Milan", "AC Mailand", True), ("Inter", "AC Milan", False),
    ("Man Utd", "Manchester United", True), ("Manchester City", "Manchester United", False),
    ("Napoli", "SSC Neapel", True), ("AS Roma", "AS Rom", True), ("Lazio", "Lazio Rom", True), ("AS Roma", "Lazio", False),
    ("Atletico Madrid", "Atlético Madrid", True), ("Athletic Club", "Athletic Bilbao", True), ("Athletic Club", "Atlético Madrid", False),
    ("Real Betis", "Real Betis Sevilla", True), ("Real Betis", "Sevilla", False),
    ("Wolverhampton Wanderers", "Wolves", True), ("Wolves", "Wolfsburg", False),
])
def test_teamnamen_der_neuen_ligen(cfg, a, b, gleich):
    assert TeamZuordnung(cfg).gleich(a, b) is gleich


@pytest.mark.parametrize("heim,gast,text", [
    ("Torino", "Juventus", "FC Turin – Juventus Turin"),
    ("Juventus", "Torino", "Juventus Turin – FC Turin"),
    ("Real Betis", "Sevilla", "Real Betis Sevilla – FC Sevilla"),
    ("Sevilla", "Real Betis", "FC Sevilla – Real Betis Sevilla"),
    ("Inter", "AC Milan", "Inter Mailand – AC Mailand"),
    ("Espanyol", "Barcelona", "Espanyol Barcelona – FC Barcelona"),
    ("Lazio", "AS Roma", "Lazio Rom – AS Rom"),
])
def test_derbys_heim_und_gast_eindeutig(cfg, heim, gast, text):
    t = TeamZuordnung(cfg)
    assert t.paarung_im_text(heim, gast, text)
    assert not t.paarung_im_text(gast, heim, text)


@pytest.mark.parametrize("liga,heim,gast,kopf_liga", [
    ("Premier League", "Arsenal", "Chelsea", "Premier League"),
    ("Serie A", "Inter", "Napoli", "Serie A"),
    ("LaLiga", "Real Madrid", "Barcelona", "LaLiga"),
    ("LaLiga", "Real Madrid", "Barcelona", "La Liga"),
])
def test_tipico_spielseite_prueft_neue_ligen(cfg, db, liga, heim, gast, kopf_liga):
    seite = seite_modul.TipicoSeite(None, cfg, db, NotAus(), TeamZuordnung(cfg))
    spiel = {"liga": liga, "heim": heim, "auswaerts": gast, "anpfiff": "2026-12-12T14:30:00+00:00"}
    tipico_namen = {"Inter": "Inter Mailand", "Napoli": "SSC Neapel", "Barcelona": "FC Barcelona"}
    kopf = f"{kopf_liga}\n{tipico_namen.get(heim, heim)}\n15:30 12.12\n{tipico_namen.get(gast, gast)}"
    seite.pruefe_spielseite(spiel, kopf)
    with pytest.raises(seite_modul.Abbruch, match="Liga"):
        seite.pruefe_spielseite(spiel, kopf.replace(kopf_liga, "Bundesliga"))


def test_bundesliga_pruefung_unveraendert(cfg, db):
    seite = seite_modul.TipicoSeite(None, cfg, db, NotAus(), TeamZuordnung(cfg))
    assert seite._liga_namen("1. Bundesliga") == (["Bundesliga"], "Deutschland")
    assert seite._liga_namen("2. Bundesliga") == (["2. Bundesliga"], "Deutschland")
    assert seite._liga_namen("Premier League") == (["Premier League"], "England")
