"""Ampel-Regeln E, R, S, G, Q, A, L (Abschnitt 6.4)."""
import pytest

from wettsyndikat.ampel import aehnlich, bewerte_daten, regel_g

REF = {"1": 2.10, "X": 3.40, "2": 3.60}       # fair 45,4 / 28,1 / 26,5
GRUND = {"faktor": "Stammtorhüter Kobel fällt kurzfristig aus", "ausgang": "1", "prozentpunkte": 3,
         "quelle": "kicker.de 06.12.", "eingepreist": "nein"}


def blk(p, anp=None, runde=3):
    return {"p": {"1": p[0], "X": p[1], "2": p[2]}, "anpassungen": anp if anp is not None else [],
            "gegenargument": "x", "sicherheit": "mittel", "tendenz": "1", "runde": runde}


def standard(cfg, **ueber):
    """Alle drei Modelle sehen Heimsieg bei ~50 %, Tipico zahlt 2,15."""
    letzte = {"Claude": blk((50, 27, 23), [GRUND]), "GPT": blk((49, 27.5, 23.5), [GRUND]),
              "Gemini": blk((49.5, 27, 23.5), [])}
    erste = {m: blk(tuple(b["p"].values()), b["anpassungen"], 1) for m, b in letzte.items()}
    bloecke = {m: {"1": erste[m], "3": letzte[m], "4": {**letzte[m], "runde": 4}} for m in letzte}
    status = {m: {"1": "fertig", "2": "fertig", "3": "fertig", "4": "fertig"} for m in letzte}
    args = dict(cfg=cfg, kaltstart=False, analyse_status="fertig", referenz=REF,
                tipico={"1": 2.15, "X": 3.30, "2": 3.50}, bloecke=bloecke, runden_status=status,
                aufstellungen_offiziell=True, limit_gesperrt=False, limit_grund=None, wette_vorhanden=False)
    args.update(ueber)
    return bewerte_daten(**args)


def test_gruen_mit_empfehlung(cfg):
    b = standard(cfg)
    assert b["ampel"] == "gruen", b["grund"]
    assert b["empfehlung"] == "1"
    assert b["konsens"]["1"] == pytest.approx(0.495)
    assert b["mindestquote"] == 2.11  # 1,04 / 0,495 = 2,1010… -> 2,11
    assert all(v["ok"] for v in b["regeln"]["1"].values())


def test_regel_e_edge_zu_klein(cfg):
    b = standard(cfg, tipico={"1": 2.05, "X": 3.30, "2": 3.50})
    assert b["ampel"] == "rot" and b["code"] == "E"


def test_regel_r_ein_modell_nicht_ueber_fair(cfg):
    bloecke = {m: {"1": blk((50, 27, 23), [GRUND], 1), "4": blk((50, 27, 23), [GRUND], 4)} for m in ("Claude", "GPT")}
    bloecke["Gemini"] = {"1": blk((45, 28, 27), [], 1), "4": blk((45, 28, 27), [], 4)}  # 45 < 45,4 fair
    b = standard(cfg, bloecke=bloecke, tipico={"1": 2.30, "X": 3.30, "2": 3.50})
    assert b["ampel"] == "rot" and b["code"] == "R", b["grund"]


def test_regel_s_streuung(cfg):
    bloecke = {"Claude": {"1": blk((53, 25, 22), [GRUND], 1), "4": blk((53, 25, 22), [GRUND], 4)},
               "GPT": {"1": blk((53, 25, 22), [GRUND], 1), "4": blk((53, 25, 22), [GRUND], 4)},
               "Gemini": {"1": blk((45.5, 28, 26.5), [], 1), "4": blk((45.5, 28, 26.5), [], 4)}}  # Streuung 7,5 ok
    b = standard(cfg, bloecke=bloecke)
    assert b["regeln"]["1"]["S"]["ok"]
    cfg.speichern({"regeln.max_streuung": 7.0})
    b = standard(cfg, bloecke=bloecke)
    assert not b["regeln"]["1"]["S"]["ok"]


def test_regel_q_quotenbereich(cfg):
    b = standard(cfg, tipico={"1": 5.60, "X": 3.30, "2": 1.40}, referenz={"1": 5.0, "X": 3.6, "2": 1.6})
    assert not b["regeln"]["1"]["Q"]["ok"]


def test_regel_a_aufstellungen_fehlen_gelb(cfg):
    status = {m: {"1": "fertig", "2": "fertig", "3": "fertig"} for m in ("Claude", "GPT", "Gemini")}
    b = standard(cfg, runden_status=status, analyse_status="warte_aufstellung", aufstellungen_offiziell=False)
    assert b["ampel"] == "gelb"
    assert "Aufstellungen fehlen" in b["grund"]


def test_modell_fehlt_rot_a(cfg):
    status = {m: {"1": "fertig", "2": "fertig", "3": "fertig", "4": "fertig"} for m in ("Claude", "GPT")}
    status["Gemini"] = {"1": "fertig", "2": "fehlgeschlagen"}
    b = standard(cfg, runden_status=status)
    assert b["ampel"] == "rot" and b["code"] == "A"
    assert "Modell fehlt" in b["grund"]


def test_unvollstaendig_rot(cfg):
    b = standard(cfg, analyse_status="unvollstaendig")
    assert b["ampel"] == "rot" and b["grund"] == "Analyse unvollständig"


def test_regel_l_limit_und_bereits_gewettet(cfg):
    assert standard(cfg, limit_gesperrt=True, limit_grund="Tagesverlustlimit erreicht")["code"] == "L"
    assert standard(cfg, wette_vorhanden=True)["code"] == "L"


def test_kaltstart_mindest_edge_6_prozent(cfg):
    letzte = {"Claude": blk((50, 27, 23), [GRUND]), "GPT": blk((49, 27.5, 23.5), [GRUND]), "Gemini": blk((49.5, 27, 23.5))}
    bloecke = {m: {"1+4": {**b, "runde": 1}, "2+3": b} for m, b in letzte.items()}
    status = {m: {"1+4": "fertig", "2+3": "fertig"} for m in letzte}
    b = standard(cfg, kaltstart=True, bloecke=bloecke, runden_status=status, r1_mit_aufstellung=True)
    # Edge 6,4 % bei 2,15 -> grün auch mit 6 %
    assert b["min_edge"] == 0.06
    assert b["ampel"] == "gruen", b["grund"]
    b = standard(cfg, kaltstart=True, bloecke=bloecke, runden_status=status, r1_mit_aufstellung=True,
                 tipico={"1": 2.13, "X": 3.3, "2": 3.5})  # Edge 5,4 % -> E verletzt
    assert b["ampel"] == "rot" and b["code"] == "E"


def test_ohne_referenz_hoechstens_gelb(cfg):
    b = standard(cfg, referenz=None)
    assert b["ampel"] == "gelb"


def test_regel_g_varianten(cfg):
    g = {"faktor": "Kobel fällt aus (Muskelverletzung)", "ausgang": "1", "prozentpunkte": 2, "quelle": "kicker", "eingepreist": "nein"}
    g2 = {**g, "faktor": "Torhüter Kobel fällt aus"}
    # zwei Modelle nennen ähnlichen Grund
    ok, _ = regel_g("1", {"Claude": blk((50, 27, 23), [g]), "GPT": blk((50, 27, 23), [g2])}, {}, 0.34)
    assert ok
    # nur ein Modell, aber seit Runde 1 -> nicht widerlegt
    ok, _ = regel_g("1", {"Claude": blk((50, 27, 23), [g])}, {"Claude": blk((50, 27, 23), [g], 1)}, 0.34)
    assert ok
    # nur ein Modell und erst nach der Kritik -> nein
    ok, _ = regel_g("1", {"Claude": blk((50, 27, 23), [g])}, {"Claude": blk((50, 27, 23), [], 1)}, 0.34)
    assert not ok
    # eingepreist „ja" zählt nicht, Quelle „nicht gefunden" zählt nicht
    ok, _ = regel_g("1", {"Claude": blk((50, 27, 23), [{**g, "eingepreist": "ja"}]),
                          "GPT": blk((50, 27, 23), [{**g2, "quelle": "nicht gefunden"}])}, {}, 0.34)
    assert not ok


def test_aehnlichkeit():
    assert aehnlich("Kobel fällt aus", "Torhüter Kobel fällt verletzt aus", 0.34)
    assert not aehnlich("Heimstärke", "Rotation nach Europapokal", 0.34)
