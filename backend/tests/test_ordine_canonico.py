"""Ordine canonico delle righe della stima: carica_partite visita le partite
nell'ordine della chiave dell'impronta, quindi lo storico e la stima non
dipendono dall'ordine in cui arrivano le righe (ordine fisico di Postgres,
che cambia a ogni UPDATE, o ordine di un export)."""
import dataclasses
import random

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import text

import src.db as db
from src.simulazione.congiunta import Contesto
from src.simulazione.dati import carica_partite
from src.simulazione.dinamico import C_ROTAZIONE, FORMA_ROTAZIONE, PENALITA_SCELTA, ROTTURE_FORMATO, stima_dinamica

SEMI = (1, 2, 3)


def _sequenza(storico):
    """Le partite senza `indice` (posizione nella sorgente, che cambia con l'ordine)."""
    return [dataclasses.replace(p, indice=0) for p in storico.partite]


def _mescolate(righe, seme):
    r = list(righe)
    random.Random(seme).shuffle(r)
    return r


@pytest.mark.parametrize("seme", SEMI)
def test_lo_storico_non_dipende_dall_ordine_delle_righe(righe_campione, registro, seme):
    a = carica_partite(righe_campione, registro)
    b = carica_partite(_mescolate(righe_campione, seme), registro)
    assert a.impronta == b.impronta
    assert _sequenza(a) == _sequenza(b)
    assert sorted(s.motivo for s in a.scartate) == sorted(s.motivo for s in b.scartate)
    ca, cb = Contesto.dallo_storico(a), Contesto.dallo_storico(b)
    assert (ca.tipo == cb.tipo).all() and (ca.livello == cb.livello).all() and (ca.d == cb.d).all()


def test_la_stima_e_identica_bit_per_bit_permutando_le_righe(righe_campione, registro):
    righe = [r for r in righe_campione if r["stagione"] in (11, 12)]
    stime = []
    for ordine in (righe, _mescolate(righe, 7), list(reversed(righe))):
        s = stima_dinamica(carica_partite(ordine, registro), PENALITA_SCELTA, rotture=ROTTURE_FORMATO,
                           c_rotazione=C_ROTAZIONE, forma_rotazione=FORMA_ROTAZIONE)
        stime.append(s)
    for s in stime[1:]:
        assert np.array_equal(s.u, stime[0].u)                        # identica, non entro una tolleranza
        assert s.loglik == stime[0].loglik and s.phi == stime[0].phi


def test_lettura_per_la_stima_ordinata_per_id(mondo, registro):
    """Anche dopo l'UPDATE di una riga le righe arrivano ordinate per id, e lo
    storico è lo stesso di quello costruito dalle stesse righe in altro ordine."""
    with mondo.begin() as c:
        i = c.execute(text("SELECT MIN(id) FROM partite WHERE origine = 'manuale'")).scalar()
        c.execute(text("UPDATE partite SET campo = campo WHERE id = :i"), {"i": i})
    df = db.leggi_partite_per_stima()
    assert list(df["id"]) == sorted(df["id"])
    righe = df.to_dict("records")
    assert _sequenza(carica_partite(righe, registro)) == _sequenza(carica_partite(_mescolate(righe, 5), registro))
    assert isinstance(df, pd.DataFrame)


def test_il_calendario_della_potenza_non_dipende_dagli_id(mondo):
    """Le stesse righe del calendario reinserite con id nuovi e in ordine
    inverso (come quando si rigenera un turno) danno lo stesso calendario, nello
    stesso ordine: il Monte Carlo della potenza assegna le stesse estrazioni."""
    import src.main as main
    from src.simulazione import valuta_preregistrata as V

    main.genera_league_phase(main.GeneraLeagueRequest(stagione=13, seed=3))
    prima = V.calendario_potenza(13, integra=12)
    colonne = ("stagione", "giornata", "squadra_casa", "risultato", "squadra_trasferta", "tipo", "ordine",
               '"Competizione"', "campo", "origine")
    with mondo.begin() as c:
        righe = c.execute(text(f"SELECT {', '.join(colonne)} FROM partite WHERE stagione IN (12, 13) "
                               "ORDER BY id DESC")).all()
        c.execute(text("DELETE FROM partite WHERE stagione IN (12, 13)"))
        for r in righe:
            c.execute(text(f"INSERT INTO partite ({', '.join(colonne)}) VALUES "
                           f"({', '.join(':p' + str(i) for i in range(len(colonne)))})"),
                      {f"p{i}": v for i, v in enumerate(r)})
    dopo = V.calendario_potenza(13, integra=12)
    assert dopo.partite == prima.partite
    assert (dopo.contesto.tipo == prima.contesto.tipo).all() and (dopo.contesto.d == prima.contesto.d).all()
