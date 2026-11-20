"""Migration 009: le stime referenziate da un congelamento non si cancellano né
si modificano; il registro dei congelamenti non si tocca. Solo Postgres, in uno
schema temporaneo dentro una transazione annullata: mai sul DB reale."""
import json
import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import InternalError

from src.simulazione import congelamenti

MIGRAZIONI = Path(__file__).resolve().parents[2] / "db" / "migrations"
CONGELAMENTO = Path(__file__).resolve().parents[2] / "docs" / "preregistrazione" / "s13-congelamento.json"

pytestmark = pytest.mark.skipif(os.getenv("SIM_TEST_PG") != "1", reason="richiede Postgres (SIM_TEST_PG=1)")


@pytest.fixture
def conn():
    e = create_engine(os.environ["DATABASE_URL"])
    with e.connect() as c:
        tx = c.begin()
        c.execute(text("CREATE SCHEMA sim_cong"))
        c.execute(text("SET LOCAL search_path TO sim_cong"))
        for f in ("003_squadre.sql", "004_forze_squadra.sql", "005_stima_corrente.sql"):
            c.exec_driver_sql((MIGRAZIONI / f).read_text(encoding="utf-8"))
        for _ in range(2):                                           # idempotente
            c.exec_driver_sql((MIGRAZIONI / "009_congelamenti.sql").read_text(encoding="utf-8"))
        cong = json.loads(CONGELAMENTO.read_text(encoding="utf-8"))
        # copia (in lettura) della stima congelata e di un'altra, nello schema temporaneo
        n = c.execute(text("INSERT INTO sim_cong.stime_modello SELECT * FROM public.stime_modello "
                           "WHERE id IN (:a, :b)"), {"a": cong["stima_id"], "b": cong["stima_id"] + 1}).rowcount
        if n < 2:
            tx.rollback()
            pytest.skip("le stime del congelamento non sono nel DB")
        yield c, cong
        tx.rollback()
    e.dispose()


def _rifiutata(c, sql, **p):
    sp = c.begin_nested()
    with pytest.raises(InternalError):
        c.execute(text(sql), p)
    sp.rollback()


def test_stima_congelata_protetta(conn):
    c, cong = conn
    sid = cong["stima_id"]
    altra = sid + 1
    cid = congelamenti.registra(c, CONGELAMENTO)
    assert congelamenti.registra(c, CONGELAMENTO) == cid                  # idempotente
    riga = c.execute(text("SELECT stima_id, file, stima_impronta FROM congelamenti WHERE id = :i"), {"i": cid}).one()
    assert riga == (sid, "docs/preregistrazione/s13-congelamento.json", cong["stima_impronta"])
    _rifiutata(c, "DELETE FROM stime_modello WHERE id = :i", i=sid)
    _rifiutata(c, "UPDATE stime_modello SET note = 'x' WHERE id = :i", i=sid)
    _rifiutata(c, "TRUNCATE stime_modello CASCADE")
    _rifiutata(c, "DELETE FROM congelamenti WHERE id = :i", i=cid)
    _rifiutata(c, "UPDATE congelamenti SET file = 'x' WHERE id = :i", i=cid)
    _rifiutata(c, "TRUNCATE congelamenti")
    # una stima non congelata resta libera
    c.execute(text("UPDATE stime_modello SET note = 'archiviata' WHERE id = :i"), {"i": altra})
    c.execute(text("DELETE FROM stime_modello WHERE id = :i"), {"i": altra})


def test_registra_rifiuta_un_impronta_diversa(conn, tmp_path):
    c, cong = conn
    falso = tmp_path / "congelamento.json"
    falso.write_text(json.dumps({**cong, "stima_impronta": "0" * 64}), encoding="utf-8")
    with pytest.raises(ValueError, match="impronta"):
        congelamenti.registra(c, falso)
    assert c.execute(text("SELECT COUNT(*) FROM congelamenti")).scalar() == 0
