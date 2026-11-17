"""Notazione dei risultati: parsing, validazione, punteggi al 90' candidati."""
import pytest

from src.simulazione.dati import (
    Caso,
    RisultatoNonValido,
    esito_punteggio_scritto,
    parse_risultato,
)


@pytest.mark.parametrize("testo, finale, novanta_scritto, rigori, asterisco, caso", [
    ("2-1", (2, 1), None, None, False, Caso.REGOLAMENTARE),
    (" 0-0 ", (0, 0), None, None, False, Caso.REGOLAMENTARE),
    ("2-1 [1-1]", (2, 1), (1, 1), None, False, Caso.SUPPLEMENTARI),
    ("1-1 [1-0]", (1, 1), (1, 0), None, False, Caso.SUPPLEMENTARI),   # ritorno
    ("1-3*  [1-1]", (1, 3), (1, 1), None, True, Caso.SUPPLEMENTARI),  # doppio spazio
    ("0-1 * [0-0]", (0, 1), (0, 0), None, True, Caso.SUPPLEMENTARI),  # spazio prima di *
    ("1-1 (4-2)", (1, 1), None, (4, 2), False, Caso.RIGORI),
    ("2-1 (3-4)", (2, 1), None, (3, 4), False, Caso.RIGORI),          # ritorno
    ("2-2* (3-2)", (2, 2), None, (3, 2), True, Caso.RIGORI),
    ("2-2 [1-1] (5-4)", (2, 2), (1, 1), (5, 4), False, Caso.RIGORI),  # combinato
    ("3-2 [2-1](4-3)", (3, 2), (2, 1), (4, 3), False, Caso.RIGORI),   # combinato, ritorno
    # combinato senza gol nei supplementari: il motore scrive sempre il 90' (spec 10.15)
    ("1-1 [1-1] (4-3)", (1, 1), (1, 1), (4, 3), False, Caso.RIGORI),
    ("0-2 [0-2] (2-4)", (0, 2), (0, 2), (2, 4), False, Caso.RIGORI),  # ritorno
])
def test_parse(testo, finale, novanta_scritto, rigori, asterisco, caso):
    r = parse_risultato(testo)
    assert r.finale == finale
    assert r.novanta_scritto == novanta_scritto
    assert r.rigori == rigori
    assert r.asterisco is asterisco
    assert r.caso is caso
    assert r.supplementari_giocati is (caso is not Caso.REGOLAMENTARE)


@pytest.mark.parametrize("testo", [
    "", "2", "2-", "a-b", "2-1 [1-1", "2-1 (3-4", "2-1 [1-1] *",
    "1-1 (3-3)",          # rigori in parità
    "1-1 [2-0]",          # 90' maggiore del finale
    "2-2 [1-1]",          # deciso ai supplementari ma gol supplementari pari
    "2-1 [1-1] (4-3)",    # combinato con supplementari non in parità
])
def test_non_validi(testo):
    with pytest.raises(RisultatoNonValido):
        parse_risultato(testo)


@pytest.mark.parametrize("testo, candidati", [
    ("3-1", [(3, 1)]),
    ("2-1 [1-1]", [(1, 1)]),
    ("0-0 (4-2)", [(0, 0)]),                        # 90' osservato
    ("2-0 (3-4)", [(2, 0)]),                        # ritorno: min(a,b)=0, osservato
    ("1-1 (4-2)", [(1, 1), (0, 0)]),                # censurato
    ("2-2 (6-5)", [(2, 2), (1, 1), (0, 0)]),
    ("2-1 (3-4)", [(2, 1), (1, 0)]),                # ritorno censurato
    ("2-2 [1-1] (5-4)", [(1, 1)]),                  # combinato: osservato
])
def test_candidati_90(testo, candidati):
    r = parse_risultato(testo)
    assert r.candidati_90() == candidati
    assert r.novanta_osservato is (len(candidati) == 1)
    assert r.novanta == (candidati[0] if len(candidati) == 1 else None)
    for c in candidati:
        e, f = r.gol_supplementari(c)
        assert e >= 0 and f >= 0
        if r.caso is Caso.RIGORI:
            assert e == f  # ai rigori i supplementari sono sempre in parità


@pytest.mark.parametrize("testo, esito", [
    ("2-1", 1), ("1-1", 0), ("0-2", -1),
    ("2-1 [1-1]", 1),
    ("1-1 (4-2)", 0),   # rigori = pareggio
    ("2-1 (3-4)", 1),   # ritorno: conta il punteggio scritto della partita
])
def test_esito_punteggio_scritto(testo, esito):
    assert esito_punteggio_scritto(parse_risultato(testo)) == esito
