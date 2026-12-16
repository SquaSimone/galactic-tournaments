import json
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

import src.db as db

# I DB di prova dei test (SQLite in memoria, schemi temporanei di Postgres) si
# costruiscono a runtime: lo chiede esplicitamente la suite. L'app invece non
# applica mai migration da sola (src.migrazioni, test_migrazioni).
db.CREA_SCHEMA_RUNTIME = True
from src.simulazione.congiunta import STRUTTURA_SCELTA, Contesto, FedeltaPiena, osservazioni, stima_forma, stima_supplementari
from src.simulazione.dinamico import C_ROTAZIONE, FORMA_ROTAZIONE, PENALITA_SCELTA, ROTTURE_FORMATO, stima_dinamica
from src.simulazione.persistenza import record_stima, righe_forze

from src.simulazione.dati import carica_json
from src.squadre import RegistroSquadre

REPO = Path(__file__).resolve().parents[2]
CAMPIONE = REPO / "sample-data" / "sample-all-seasons.json"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(autouse=True)
def _memoria_ranking_spenta(monkeypatch):
    """La memoria dei ranking fra richieste resta spenta nei test: molti
    sostituiscono funzioni del ranking o cambiano DB a metà test. I test della
    memoria (test_memoria_ranking) la riaccendono."""
    import src.main as main
    monkeypatch.setattr(main, "MEMORIA_RANKING_ATTIVA", False)
    main._MEMORIA_RANKING.svuota()


@pytest.fixture(scope="session")
def registro() -> RegistroSquadre:
    return RegistroSquadre.da_file()


@pytest.fixture(scope="session")
def righe_campione() -> list[dict]:
    return json.loads(CAMPIONE.read_text(encoding="utf-8"))["partite"]


@pytest.fixture(scope="session")
def storico(registro):
    return carica_json(CAMPIONE, registro)


@pytest.fixture(scope="session")
def pullsar() -> dict:
    return json.loads((FIXTURES / "pullsar.json").read_text(encoding="utf-8"))


# ── DB di prova per gli endpoint (test_simula, test_pannello) ──────────────────
TABELLA_SQLITE = """CREATE TABLE partite (
    id INTEGER PRIMARY KEY AUTOINCREMENT, stagione INTEGER NOT NULL, giornata TEXT NOT NULL,
    squadra_casa TEXT NOT NULL, risultato TEXT NOT NULL, squadra_trasferta TEXT NOT NULL,
    tipo TEXT, ordine INTEGER DEFAULT 0, "Competizione" TEXT, campo TEXT)"""


def _motore_sqlite():
    return create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})


@pytest.fixture(scope="session")
def base(storico, righe_campione):
    """DB di partenza: storico manuale e stima corrente con distribuzione."""
    stima = stima_dinamica(storico, PENALITA_SCELTA, rotture=ROTTURE_FORMATO, c_rotazione=C_ROTAZIONE,
                           forma_rotazione=FORMA_ROTAZIONE)
    o = osservazioni(storico.partite, [stima.medie_partita(p)[:2] for p in storico.partite],
                     contesto=Contesto.dallo_storico(storico))
    o = o.sotto(o.stagione == 12)
    forma = stima_forma(STRUTTURA_SCELTA, o)
    r, k, cov = stima_supplementari(forma.modello, o)
    dist = FedeltaPiena(forma, r, k, cov, h=2.0, bersaglio=13, stagioni_effettive=1.0, n_partite=o.n, giri=1)
    eng = _motore_sqlite()
    with eng.begin() as c:
        c.execute(text(TABELLA_SQLITE))
    mp = pytest.MonkeyPatch()
    mp.setattr(db, "_engine", eng)
    df = pd.DataFrame(righe_campione)
    for s, g in df.groupby("stagione"):
        db.salva_partite(g.drop(columns=["stagione"]), int(s), origine="manuale")
    db.salva_stima(record_stima(stima, dist), righe_forze(stima))
    mp.undo()
    yield eng
    eng.dispose()


@pytest.fixture
def mondo(base, monkeypatch):
    """Copia del DB di partenza per ogni test."""
    eng = _motore_sqlite()
    base.raw_connection().driver_connection.backup(eng.raw_connection().driver_connection)
    monkeypatch.setattr(db, "_engine", eng)
    yield eng
    eng.dispose()
