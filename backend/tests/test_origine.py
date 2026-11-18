"""Origine dei risultati (spec 10.15, migration 006): ogni percorso di scrittura
la dichiara, la stima legge solo le partite scritte a mano.

Di default su SQLite in memoria; con SIM_TEST_PG=1 anche la migration su
Postgres, in uno schema temporaneo dentro una transazione annullata."""
import os
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

import src.db as db

MIGRAZIONI = Path(__file__).resolve().parents[2] / "db" / "migrations"
TABELLA_SQLITE = """CREATE TABLE partite (
    id INTEGER PRIMARY KEY AUTOINCREMENT, stagione INTEGER NOT NULL, giornata TEXT NOT NULL,
    squadra_casa TEXT NOT NULL, risultato TEXT NOT NULL, squadra_trasferta TEXT NOT NULL,
    tipo TEXT, ordine INTEGER DEFAULT 0, "Competizione" TEXT, campo TEXT)"""


def _riga(risultato="2-1", **k):
    return {"giornata": "Giornata 1", "squadra_casa": "Pullsar", "risultato": risultato,
            "squadra_trasferta": "Xenox", "tipo": None, "ordine": 0, "Competizione": "galactic league",
            "campo": "Pullsar", **k}


@pytest.fixture
def engine(monkeypatch):
    e = create_engine("sqlite://")
    with e.begin() as c:
        c.execute(text(TABELLA_SQLITE))
        # righe preesistenti, come le 7082 del DB prima della migration
        c.execute(text("INSERT INTO partite (stagione, giornata, squadra_casa, risultato, squadra_trasferta, "
                       "\"Competizione\", campo) VALUES (12, 'Giornata 1', 'Pullsar', '1-0', 'Xenox', "
                       "'galactic league', 'Pullsar')"))
    monkeypatch.setattr(db, "_engine", e)
    yield e
    e.dispose()


def _origini(e):
    with e.connect() as c:
        return dict(c.execute(text("SELECT id, origine FROM partite ORDER BY id")).fetchall())


def test_righe_esistenti_marcate_manuale(engine):
    assert db.leggi_partite_per_stima()["origine"].tolist() == ["manuale"]
    assert _origini(engine) == {1: "manuale"}


def test_salva_partite_richiede_l_origine(engine):
    df = pd.DataFrame([_riga()])
    with pytest.raises(db.OrigineNonDichiarata):
        db.salva_partite(df, 13)                                      # nessun predefinito
    with pytest.raises(db.OrigineNonDichiarata):
        db.salva_partite(df, 13, origine="mano")                      # valore non ammesso
    with pytest.raises(db.OrigineNonDichiarata):
        db.salva_partite(pd.DataFrame([_riga(origine="motore")]), 13, origine="manuale")
    with pytest.raises(db.OrigineNonDichiarata):
        db.salva_partite(pd.DataFrame([_riga(origine=None)]), 13)
    assert db.salva_partite(df, 13, origine="manuale") == 1
    # export con la colonna: l'origine viene dal file (simulo, esporto, reimporto: resta 'motore')
    assert db.salva_partite(pd.DataFrame([_riga(origine="motore"), _riga("0-0", origine="simulata_corretta")]), 14) == 2
    assert sorted(_origini(engine).values()) == ["manuale", "manuale", "motore", "simulata_corretta"]


def test_correzioni_e_motore(engine):
    db.salva_partite(pd.DataFrame([_riga(""), _riga(""), _riga("")]), 13, origine="manuale")
    ids = sorted(_origini(engine))[1:]
    with pytest.raises(db.FuoriOperazione):                           # solo dentro un'operazione
        db.scrivi_risultati_motore({ids[0]: ("2-1", 0)})
    with db.operazione_motore("simula_giornata", {"test": 1}):
        assert db.scrivi_risultati_motore({ids[0]: ("2-1", 0), ids[1]: ("1-1 [1-1] (4-3)", 0)}) == 2
    assert db.aggiorna_risultato(ids[2], "3-0")                        # calendario scritto a mano
    assert db.aggiorna_risultato(ids[0], "2-1")                        # stesso testo: resta del motore
    assert db.aggiorna_risultato(ids[1], "1-0")                        # corretto a mano
    o = _origini(engine)
    assert (o[ids[0]], o[ids[1]], o[ids[2]]) == ("motore", "simulata_corretta", "manuale")
    assert db.aggiorna_risultato(ids[1], "2-0")                        # una seconda correzione resta tale
    assert _origini(engine)[ids[1]] == "simulata_corretta"
    stima = db.leggi_partite_per_stima()
    assert sorted(stima["id"]) == [1, ids[2]]                          # solo manuali


def test_calendario_generato_e_squadra_sostituita(engine):
    assert db.sostituisci_partite_competizione([_riga("")], 13, "galactic league", ["Giornata 1"]) == 1
    with pytest.raises(db.OrigineNonDichiarata):
        db.sostituisci_partite_competizione([_riga("2-0")], 13, "galactic league", ["Giornata 1"])
    i = max(_origini(engine))
    with db.operazione_motore("simula_partita", {"id": i}):
        db.scrivi_risultati_motore({i: ("2-0", 0)})
    assert db.sostituisci_squadra_partita(i, "Xenox", "Kobalts")       # risultato azzerato
    assert _origini(engine)[i] == "manuale"


@pytest.mark.skipif(os.getenv("SIM_TEST_PG") != "1", reason="richiede Postgres (SIM_TEST_PG=1)")
def test_migrazione_006_su_postgres(monkeypatch):
    e = create_engine(os.environ["DATABASE_URL"])
    with e.connect() as c:
        tx = c.begin()
        c.execute(text("CREATE SCHEMA sim_orig"))
        c.execute(text("SET LOCAL search_path TO sim_orig"))
        c.exec_driver_sql((MIGRAZIONI / "001_init.sql").read_text(encoding="utf-8"))
        c.execute(text("INSERT INTO partite (stagione, giornata, squadra_casa, risultato, squadra_trasferta) "
                       "VALUES (12, 'Giornata 1', 'A', '1-0', 'B')"))
        for _ in range(2):                                             # idempotente
            c.exec_driver_sql((MIGRAZIONI / "006_partite_origine.sql").read_text(encoding="utf-8"))
        col = c.execute(text("SELECT is_nullable, column_default FROM information_schema.columns "
                             "WHERE table_schema = 'sim_orig' AND table_name = 'partite' "
                             "AND column_name = 'origine'")).one()
        assert col == ("NO", None)                                     # NOT NULL, nessun predefinito
        assert c.execute(text("SELECT origine FROM partite")).scalar() == "manuale"
        for valori in ("'mano'", None):
            sp = c.begin_nested()
            with pytest.raises(IntegrityError):
                cols = "stagione, giornata, squadra_casa, risultato, squadra_trasferta" + (", origine" if valori else "")
                vals = "13, 'G', 'A', '1-0', 'B'" + (f", {valori}" if valori else "")
                c.execute(text(f"INSERT INTO partite ({cols}) VALUES ({vals})"))
            sp.rollback()
        db._origine_verificata.discard(e)
        db._ensure_origine(c)                                          # a runtime: nessun effetto
        assert c.execute(text("SELECT COUNT(*) FROM pg_constraint WHERE conname = 'ck_partite_origine'")).scalar() >= 1
        tx.rollback()
    e.dispose()
