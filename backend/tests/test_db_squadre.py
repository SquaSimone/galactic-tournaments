"""Tabella `squadre`: creazione e popolamento idempotenti.

Di default gira su SQLite in memoria. Con SIM_TEST_PG=1 gira anche sul
Postgres di DATABASE_URL, dentro una transazione annullata a fine test.
"""
import os

import pytest
from sqlalchemy import create_engine, text

from src.db import _ensure_squadre_table, _seed_squadre

MOTORI = ["sqlite"] + (["postgres"] if os.getenv("SIM_TEST_PG") == "1" else [])


@pytest.fixture(params=MOTORI)
def conn(request):
    if request.param == "sqlite":
        engine = create_engine("sqlite://")
    else:
        engine = create_engine(os.environ["DATABASE_URL"])
    with engine.connect() as c:
        tx = c.begin()
        if request.param == "postgres":
            # Isola il test dalla tabella reale, se esiste già.
            c.execute(text("CREATE TEMPORARY TABLE squadre (id INTEGER PRIMARY KEY, nome TEXT NOT NULL UNIQUE)"))
        yield c
        tx.rollback()
    engine.dispose()


def _tabella(conn):
    return [tuple(r) for r in conn.execute(text("SELECT id, nome FROM squadre ORDER BY id"))]


def test_crea_e_popola(conn, registro):
    _ensure_squadre_table(conn)
    _seed_squadre(conn, registro)
    assert _tabella(conn) == [(s.id, s.nome) for s in registro]


def test_idempotente(conn, registro):
    _ensure_squadre_table(conn)
    _seed_squadre(conn, registro)
    _ensure_squadre_table(conn)
    _seed_squadre(conn, registro)
    assert len(_tabella(conn)) == 36


def test_non_sovrascrive_una_rinomina(conn, registro):
    _ensure_squadre_table(conn)
    _seed_squadre(conn, registro)
    conn.execute(text("UPDATE squadre SET nome = 'Rinominata' WHERE id = 16"))
    _seed_squadre(conn, registro)
    tab = dict(_tabella(conn))
    assert tab[16] == "Rinominata"
    assert len(tab) == 36
