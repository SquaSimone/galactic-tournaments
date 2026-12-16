"""Memoria dei ranking fra richieste (_MEMORIA_RANKING): stessi risultati del
calcolo da capo, riuso fra richieste, ricalcolo dopo qualunque scrittura sulle
partite (anche da un'altra connessione), copie a chi legge. Solo Postgres, in
uno schema temporaneo cancellato alla fine: mai sul DB vero."""
import json
import os
import uuid

import pandas as pd
import pytest
from sqlalchemy import create_engine, text

import src.db as db
import src.main as main
from src import migrazioni as M

pytestmark = pytest.mark.skipif(os.getenv("SIM_TEST_PG") != "1", reason="richiede Postgres (SIM_TEST_PG=1)")

STAGIONE_MAX = 3            # poche stagioni: il ranking da capo costa


@pytest.fixture(scope="module")
def schema(righe_campione):
    nome = f"memrank_{uuid.uuid4().hex[:8]}"
    radice = create_engine(os.environ["DATABASE_URL"])
    with radice.begin() as c:
        c.execute(text(f"CREATE SCHEMA {nome}"))
    eng = create_engine(os.environ["DATABASE_URL"], connect_args={"options": f"-csearch_path={nome}"})
    try:
        M.applica(eng)
        mp = pytest.MonkeyPatch()
        mp.setattr(db, "_engine", eng)
        df = pd.DataFrame(righe_campione)
        for s, g in df[df["stagione"] <= STAGIONE_MAX].groupby("stagione"):
            db.salva_partite(g.drop(columns=["stagione"]), int(s), origine="manuale")
        mp.undo()
        yield eng, nome
    finally:
        eng.dispose()
        with radice.begin() as c:
            c.execute(text(f"DROP SCHEMA {nome} CASCADE"))
        radice.dispose()


@pytest.fixture
def pg(schema, monkeypatch):
    """Il DB di prova con la memoria accesa e vuota; conta i ranking calcolati."""
    eng, nome = schema
    monkeypatch.setattr(db, "_engine", eng)
    monkeypatch.setattr(main, "MEMORIA_RANKING_ATTIVA", True)
    main._MEMORIA_RANKING.svuota()
    calcoli = []
    originale = main._calcola_ranking_stagione

    def conta(*a, **kw):
        calcoli.append(a[0])
        return originale(*a, **kw)

    monkeypatch.setattr(main, "_calcola_ranking_stagione", conta)
    yield eng, nome, calcoli
    main._MEMORIA_RANKING.svuota()


def _letture():
    """Le risposte degli endpoint che usano la memoria, come JSON."""
    out = {"cumulato": main.get_cumulato_squadre(None), "albo": main.get_albo_oro(),
           "cup": main.get_storico_cup()}
    for c in main.STORICO_CONFIG:
        out[c] = main.get_storico_generico(c)
    for q in sorted(main.estrattore.SQUADRE_CANONICHE)[:3]:
        out[q] = main.get_cumulato_squadra(q)
    return json.dumps(out, sort_keys=True, default=str)


def _da_capo(monkeypatch):
    monkeypatch.setattr(main, "MEMORIA_RANKING_ATTIVA", False)
    r = _letture()
    monkeypatch.setattr(main, "MEMORIA_RANKING_ATTIVA", True)
    return r


def test_stessi_risultati_e_riuso_fra_richieste(pg, monkeypatch):
    _, _, calcoli = pg
    attese = _da_capo(monkeypatch)
    assert _letture() == attese              # primo giro: calcola e mette in memoria
    assert calcoli
    calcoli.clear()
    assert _letture() == attese              # secondo giro: tutto dalla memoria
    assert calcoli == []


def test_dopo_una_scrittura_da_fuori_si_ricalcola(pg, monkeypatch):
    """Una scrittura da un'altra connessione (come psql o un'altra app) cambia
    l'impronta: la richiesta dopo ricalcola e vede il dato nuovo."""
    _, nome, calcoli = pg
    prima = _letture()
    altra = create_engine(os.environ["DATABASE_URL"], connect_args={"options": f"-csearch_path={nome}"})
    try:
        with altra.begin() as c:
            finale = c.execute(text("SELECT id, risultato FROM partite WHERE stagione = 1 "
                                    "AND giornata = 'Finale League'")).one()
            a, b = finale.risultato.split()[0].split("-")
            assert a != b, "serve una finale non pareggiata al 90'"
            c.execute(text("UPDATE partite SET risultato = :r WHERE id = :i"),
                      {"r": f"{b}-{a}", "i": finale.id})
        calcoli.clear()
        dopo = _letture()
        assert calcoli                         # ricalcolato
        assert dopo != prima                   # la finale ribaltata cambia l'albo
        assert dopo == _da_capo(monkeypatch)   # e coincide col calcolo da capo
    finally:
        with altra.begin() as c:
            c.execute(text("UPDATE partite SET risultato = :r WHERE id = :i"),
                      {"r": finale.risultato, "i": finale.id})
        altra.dispose()


def test_dopo_una_cancellazione_si_ricalcola(pg, monkeypatch):
    _, _, calcoli = pg
    prima = json.loads(_letture())
    assert STAGIONE_MAX in [r["stagione"] for r in prima["albo"]["albo"]]
    with db._engine.begin() as c:
        c.execute(text("CREATE TABLE salvate AS SELECT * FROM partite WHERE stagione = :s"), {"s": STAGIONE_MAX})
        c.execute(text("DELETE FROM partite WHERE stagione = :s"), {"s": STAGIONE_MAX})
    try:
        calcoli.clear()
        dopo = json.loads(_letture())
        assert calcoli
        assert STAGIONE_MAX not in [r["stagione"] for r in dopo["albo"]["albo"]]
        assert json.dumps(dopo, sort_keys=True, default=str) == _da_capo(monkeypatch)
    finally:
        with db._engine.begin() as c:
            c.execute(text("INSERT INTO partite SELECT * FROM salvate"))
            c.execute(text("DROP TABLE salvate"))


def test_chi_legge_riceve_una_copia(pg):
    s = 1
    rl = main._RankingLettura()
    df = rl.ordinato(s)
    df.loc[:, "SQUADRA"] = "Cambiata"
    assert "Cambiata" not in set(main._RankingLettura().ordinato(s)["SQUADRA"])


def test_senza_postgres_nessuna_memoria(mondo):
    assert db.impronta_partite() is None
