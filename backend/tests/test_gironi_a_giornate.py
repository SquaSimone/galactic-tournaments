"""Gironi a 4 (Fase 2 della Champions, gironi della Silver Cup): le partite si
generano a giornate, e lo scontro fra 1ª e 2ª fascia cade alla prima, alla
seconda o all'ultima giornata in parti uguali fra i gironi. Le stagioni passate
si mostrano a giornate senza cambiare il DB (ordina_gironi_a_giornate)."""
import random
from collections import Counter

import pandas as pd
import pytest

import src.main as main

SQ = [f"S{i:02d}" for i in range(36)]


def _giornate(partite):
    """Le 6 partite di un girone a 4 divise nelle 3 giornate (a coppie)."""
    return [partite[i:i + 2] for i in (0, 2, 4)]


def _a_giornate(partite, squadre):
    """Ogni squadra gioca una volta per giornata e ogni coppia una volta sola."""
    for g in _giornate(partite):
        assert sorted(q for p in g for q in p) == sorted(squadre)
    assert len({frozenset(p) for p in partite}) == 6


UNO_DUE = frozenset((0, 1))


def _giornata_1_2(partite):
    return next(i for i, g in enumerate(_giornate(partite)) if UNO_DUE in {frozenset(p) for p in g})


def _a_sinistra(partite):
    """Quante volte ogni posizione (fascia) sta a sinistra, cioè in "casa"."""
    return [sum(1 for casa, _ in partite if casa == t) for t in range(4)]


def test_i_tre_scenari_sono_calendari_a_giornate():
    for s, sequenza in enumerate(main.GIRONE4_SCENARI):
        partite = [p for g in sequenza for p in g]
        _a_giornate(partite, range(4))
        assert _giornata_1_2(partite) == s           # 1ª–2ª fascia: prima, seconda, ultima
        assert _a_sinistra(partite) == [2, 1, 2, 1]  # 1ª e 3ª due volte a sinistra, 2ª e 4ª una
        assert partite[0][0] == 0 or partite[1][0] == 0   # la 1ª fascia comincia a sinistra
        lati = {t: "".join("S" if c == t else "D" for c, d in partite if t in (c, d)) for t in range(4)}
        assert sum(l.count("SS") + l.count("DD") for l in lati.values()) == 2   # il minimo possibile


@pytest.mark.parametrize("n, attese", [(6, 2), (3, 1)])
def test_scenari_in_parti_uguali(n, attese):
    for seme in range(20):
        seq = main._scenari_gironi4(n, random.Random(seme))
        assert Counter(_giornata_1_2(s) for s in seq) == {0: attese, 1: attese, 2: attese}
        for s in seq:
            assert sorted(_a_sinistra(s)) == [1, 1, 2, 2]          # ognuna 2+1 o 1+2
        if attese == 2:                                             # stesso scenario: uno ribaltato
            for g in range(3):
                prime = sorted(_a_sinistra(s)[0] for s in seq if _giornata_1_2(s) == g)
                assert prime == [1, 2]


def test_il_ribaltamento_e_casuale_con_un_girone_per_scenario():
    visti = {tuple(_a_sinistra(s)[0] for s in sorted(main._scenari_gironi4(3, random.Random(seme)),
                                                      key=_giornata_1_2)) for seme in range(40)}
    assert len(visti) > 1


def _scontro_1_2(righe, prime, seconde):
    """Giornata (0-2) dello scontro fra 1ª e 2ª fascia, per girone."""
    out = {}
    for g in sorted({r["giornata"] for r in righe}):
        partite = [(r["squadra_casa"], r["squadra_trasferta"]) for r in sorted(
            (r for r in righe if r["giornata"] == g), key=lambda r: r["ordine"])]
        _a_giornate(partite, {q for p in partite for q in p})
        assert sorted(Counter(c for c, _ in partite).values()) == [1, 1, 2, 2]   # 2+1 o 1+2 a sinistra
        out[g] = next(i for i, gi in enumerate(_giornate(partite))
                      for a, b in gi if {a, b} & prime and {a, b} & seconde)
    return out


def test_fase2_champions_generata_a_giornate(monkeypatch):
    recs = [{"SQUADRA": SQ[g * 6 + p], "Posizione": p + 1, "Girone": f"Girone {chr(65 + g)}"}
            for g in range(6) for p in range(6)]
    monkeypatch.setattr(main.estrattore, "costruisci_classifica_galactic_champions_cup",
                        lambda df, fase=1: pd.DataFrame(recs))
    monkeypatch.setattr(main, "get_ranking_cumulato",
                        lambda s: {"ranking": [{"SQUADRA": q, "POSIZIONE": i + 1} for i, q in enumerate(SQ)]})
    prime = {r["SQUADRA"] for r in recs if r["Posizione"] == 1}
    seconde = {r["SQUADRA"] for r in recs if r["Posizione"] == 2}
    for seme in range(5):
        righe = main._genera_champions_fase2(16, None, random.Random(seme))
        assert len(righe) == 36
        scontro = _scontro_1_2(righe, prime, seconde)
        assert Counter(scontro.values()) == {0: 2, 1: 2, 2: 2}
        sinistra_prima = {g: sum(1 for r in righe if r["giornata"] == g and r["squadra_casa"] in prime)
                          for g in scontro}
        for giornata in range(3):                    # stesso scenario: uno base, uno ribaltato
            assert sorted(sinistra_prima[g] for g in scontro if scontro[g] == giornata) == [1, 2]


def test_gironi_silver_generati_a_giornate(monkeypatch):
    elim = SQ[24:36]
    recs = [{"SQUADRA": q, "Posizione": 5 + i % 2, "Girone": f"Girone {chr(65 + i // 2)}"}
            for i, q in enumerate(elim)]
    monkeypatch.setattr(main, "_eliminate_champions_fase1", lambda df: list(elim))
    monkeypatch.setattr(main.estrattore, "costruisci_classifica_galactic_champions_cup",
                        lambda df, fase=1: pd.DataFrame(recs))
    monkeypatch.setattr(main, "get_ranking_cumulato",
                        lambda s: {"ranking": [{"SQUADRA": q, "POSIZIONE": i + 1} for i, q in enumerate(SQ)]})
    prime, seconde = set(elim[0:3]), set(elim[3:6])          # fasce per ranking cumulato
    for seme in range(5):
        righe = main._genera_silver_gironi(16, None, random.Random(seme))
        assert len(righe) == 18
        assert Counter(_scontro_1_2(righe, prime, seconde).values()) == {0: 1, 1: 1, 2: 1}


# ── Visualizzazione delle stagioni passate ───────────────────────────────────

def _righe(partite, giornata="Fase 2 - Girone A", comp="galactic champions cup", stagione=9):
    return [{"id": i, "stagione": stagione, "Competizione": comp, "giornata": giornata,
             "squadra_casa": a, "squadra_trasferta": b} for i, (a, b) in enumerate(partite)]


def _coppie(righe):
    return [(r["squadra_casa"], r["squadra_trasferta"]) for r in righe]


def test_girone_vecchio_mostrato_a_giornate():
    vecchio = [("A", "B"), ("A", "C"), ("A", "D"), ("B", "C"), ("B", "D"), ("C", "D")]
    righe = _righe(vecchio)
    nuovo = main.ordina_gironi_a_giornate(righe)
    assert sorted(r["id"] for r in nuovo) == list(range(6))
    _a_giornate(_coppie(nuovo), "ABCD")
    assert _coppie(righe) == vecchio                         # l'originale non cambia


def test_girone_gia_a_giornate_resta_identico():
    kings = [(f"Q{h}", f"Q{a}") for h, a in main.KINGS_SCHEDULE]
    righe = _righe(kings, giornata="Fase 1 - Lega A - Girone A", comp="Kings League")
    assert main.ordina_gironi_a_giornate(righe) == righe
    for sequenza in main.GIRONE4_SCENARI:
        righe = _righe([(f"Q{a}", f"Q{b}") for g in sequenza for a, b in g])
        assert main.ordina_gironi_a_giornate(righe) == righe


def test_andata_e_ritorno_mostrati_a_giornate():
    """Doppio girone scritto squadra per squadra (come le Kings S1-S6)."""
    andata = [("A", "B"), ("A", "C"), ("A", "D"), ("B", "C"), ("B", "D"), ("C", "D")]
    righe = _righe(andata + [(b, a) for a, b in andata], giornata="Fase 1 - Lega B - Girone A",
                   comp="Kings League", stagione=3)
    nuovo = _coppie(main.ordina_gironi_a_giornate(righe))
    for i in range(0, 12, 2):
        assert sorted(q for p in nuovo[i:i + 2] for q in p) == list("ABCD")
    assert sorted(nuovo) == sorted(_coppie(righe))


def test_altri_gruppi_non_toccati():
    """Giornate di campionato, eliminazioni e gironi a 6 restano nell'ordine del DB."""
    sei = [(a, b) for a in "ABCDEF" for b in "ABCDEF" if a != b]
    righe = (_righe([("A", "B"), ("C", "D"), ("E", "F")], giornata="Giornata 1", comp="galactic league")
             + _righe(sei, giornata="Fase 1 - Girone A"))
    assert main.ordina_gironi_a_giornate(righe) == righe
