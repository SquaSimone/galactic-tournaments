"""Sensibilità ai 90' ricostruiti (src/simulazione/sensibilita_novanta.py):
candidati delle partite mascherate, partite non mascherate invariate, rifiuto
se il dataset non è quello della stima di riferimento."""
import pytest

import src.db as db
from src.simulazione import sensibilita_novanta as SN
from src.simulazione.congiunta import Contesto
from src.simulazione.dati import Caso, parse_risultato


def _ignoto(testo, d):
    r = parse_risultato(testo)
    return SN.RisultatoNovantaIgnoto(finale=r.finale, novanta_scritto=None, rigori=None, d=d)


@pytest.mark.parametrize("testo, d, candidati", [
    ("2-1 [1-1]", 0, [(0, 0), (1, 1)]),               # gara secca: pareggio al 90'
    ("1-2 [1-1]", 0, [(0, 0), (1, 1)]),
    ("2-0 [0-0]", 0, [(0, 0)]),
    ("3-2 [3-1]", 2, [(2, 0), (3, 1)]),               # ritorno: il 90' pareggia l'aggregato
    ("2-3 [0-2]", -2, [(0, 2), (1, 3)]),
])
def test_candidati_delle_partite_mascherate(testo, d, candidati):
    r = _ignoto(testo, d)
    assert r.caso is Caso.SUPPLEMENTARI and r.supplementari_giocati and r.rigori is None
    assert r.candidati_90() == candidati
    assert parse_risultato(testo).novanta_scritto in candidati
    for x, y in candidati:                             # i supplementari non finiscono in parità
        e, f = r.gol_supplementari((x, y))
        assert e >= 0 and f >= 0 and e != f


def test_maschera_sullo_storico(storico):
    ctx = Contesto.dallo_storico(storico)
    sm, elenco = SN.maschera(storico, ctx, lambda p: p.stagione in (1, 2) and SN.decise_ai_supplementari(p))
    attese = [p for p in storico.partite if p.stagione in (1, 2) and p.risultato.caso is Caso.SUPPLEMENTARI]
    assert len(elenco) == len(attese) > 0
    assert all(e["novanta_scritto"] in e["candidati"] for e in elenco)
    for p, q in zip(storico.partite, sm.partite):
        if p in attese:
            assert q.risultato.novanta_scritto is None and q.risultato.caso is Caso.SUPPLEMENTARI
            assert q.risultato.finale == p.risultato.finale
        else:
            assert q is p                              # tutte le altre partite identiche
    assert sm.impronta == storico.impronta
    # contesto invariato: dipende solo dai finali delle andate
    c2 = Contesto.dallo_storico(sm)
    assert (c2.d == ctx.d).all() and (c2.tipo == ctx.tipo).all()


def test_rifiuta_un_dataset_diverso_dalla_stima_di_riferimento(righe_campione, monkeypatch, tmp_path):
    import pandas as pd
    monkeypatch.setattr(db, "leggi_partite_per_stima", lambda: pd.DataFrame(righe_campione))
    monkeypatch.setattr(db, "leggi_stima", lambda i=None: {"impronta_dataset": "0" * 64})
    with pytest.raises(SystemExit) as e:
        SN.main(["--uscita", str(tmp_path / "x.json")])
    assert "impronta del dataset diversa" in str(e.value)
    assert not (tmp_path / "x.json").exists()
