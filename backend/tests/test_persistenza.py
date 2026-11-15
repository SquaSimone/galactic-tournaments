"""Passo 2: salvataggio delle stime e tabella forze_squadra.

Di default su SQLite in memoria. Con SIM_TEST_PG=1 anche sul Postgres di
DATABASE_URL, in uno schema temporaneo dentro una transazione annullata.
"""
import json
import os
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import create_engine, text

from src.db import (_attiva_stima, _ensure_forze_tables, _imposta_centrocampo, _imposta_manuale, _leggi_forze,
                    _leggi_stima, _salva_stima, _stima_corrente_id, forze_squadra, stima_corrente,
                    stime_modello)
from src.simulazione.dati import VERSIONE_PARSER
from src.simulazione.dinamico import C_ROTAZIONE, FORMA_ROTAZIONE, PENALITA_SCELTA, ROTTURE_FORMATO, stima_dinamica
from src.simulazione.persistenza import (bytes_in_matrice, configurazione, matrice_in_bytes,
                                         record_stima, righe_forze, stima_da_record)

MIGRAZIONI = Path(__file__).resolve().parents[2] / "db" / "migrations"
MOTORI = ["sqlite"] + (["postgres"] if os.getenv("SIM_TEST_PG") == "1" else [])


@pytest.fixture(scope="module")
def stima(storico):
    return stima_dinamica(storico, PENALITA_SCELTA, rotture=ROTTURE_FORMATO, c_rotazione=C_ROTAZIONE,
                          forma_rotazione=FORMA_ROTAZIONE)


# ── Conversioni (senza DB) ───────────────────────────────────────────────────

def test_matrice_andata_e_ritorno():
    a = np.random.default_rng(0).normal(size=(5, 7))
    assert np.array_equal(bytes_in_matrice(matrice_in_bytes(a)), a)


def test_provenienza(stima):
    c = configurazione(stima)
    assert c["penalita"] == {"tipo": "gauss", "s": PENALITA_SCELTA.s}
    assert c["rotture"] == {"5": ROTTURE_FORMATO[5]}
    assert c["scale_effettive"]["5"] == pytest.approx(0.09)
    assert c["versione_parser"] == VERSIONE_PARSER
    assert c["phi"] == pytest.approx(stima.phi)
    assert c["n_partite"] == 7079 and len(c["stagioni"]) == 12 and len(c["squadre"]) == 36
    json.dumps(c)  # serializzabile


def test_ricostruzione_dal_record(stima):
    r = stima_da_record(record_stima(stima))
    assert np.array_equal(r.forza, stima.forza)
    assert np.allclose(r.cov, stima.cov, rtol=1e-10, atol=1e-14)
    assert r.salto(16, 4, 5) == pytest.approx(stima.salto(16, 4, 5))
    assert r.lambdas(16, 1, 7, False) == pytest.approx(stima.lambdas(16, 1, 7, False))
    assert r.lambdas(16, 1, 7, False, rotazione=True) == pytest.approx(stima.lambdas(16, 1, 7, False, rotazione=True))
    assert r.tetto_rotazione == stima.tetto_rotazione and r.c_rotazione == C_ROTAZIONE and r.forma_rotazione == FORMA_ROTAZIONE
    assert r.scala_innovazione(13) == pytest.approx(PENALITA_SCELTA.s)


def test_record_dinamico_1_ancora_leggibile(storico):
    """Le stime salvate prima del termine di rotazione (la stima 1 nel DB) non
    hanno τ: si leggono con τ = 0 fisso."""
    vecchia = stima_dinamica(storico, PENALITA_SCELTA, rotture=ROTTURE_FORMATO)
    rec = record_stima(vecchia)
    c = json.loads(rec["configurazione"])
    c["versione_modello"] = "dinamico-1"
    del c["rotazione"]
    rec["configurazione"] = json.dumps(c)
    rec["versione_modello"] = "dinamico-1"
    rec["theta"] = matrice_in_bytes(bytes_in_matrice(rec["theta"])[:-1])
    rec["u"] = matrice_in_bytes(bytes_in_matrice(rec["u"])[:-1])
    r = stima_da_record(rec)
    assert r.tetto_rotazione == 0.0 and r.c_rotazione is None
    assert np.array_equal(r.forza, vecchia.forza)
    assert np.allclose(r.cov, vecchia.cov, rtol=1e-10, atol=1e-14)


def test_righe_forze(stima):
    righe = righe_forze(stima)
    assert len(righe) == 12 * 36
    prima = [r for r in righe if r["stagione"] == 1]
    assert all(r["se_salto_forza"] is None for r in prima)
    pullsar_s5 = next(r for r in righe if r["squadra_id"] == 16 and r["stagione"] == 5)
    assert pullsar_s5["se_salto_forza"] == pytest.approx(stima.salto(16, 4, 5)[1])
    assert all(r["se_att"] > 0 and r["se_dif"] > 0 and r["se_forza"] > 0 for r in righe)


# ── Database ─────────────────────────────────────────────────────────────────

@pytest.fixture(params=MOTORI)
def conn(request):
    if request.param == "sqlite":
        engine = create_engine("sqlite://")
    else:
        engine = create_engine(os.environ["DATABASE_URL"])
    with engine.connect() as c:
        tx = c.begin()
        if request.param == "postgres":
            # Schema usa e getta: nessuna interferenza con le tabelle reali.
            c.execute(text("CREATE SCHEMA sim_test"))
            c.execute(text("SET LOCAL search_path TO sim_test"))
        yield c
        tx.rollback()
    engine.dispose()


def test_salva_e_leggi(conn, stima):
    sid = _salva_stima(conn, record_stima(stima), righe_forze(stima), note="test")
    righe = _leggi_forze(conn)
    assert len(righe) == 432
    p = next(r for r in righe if r["squadra_id"] == 16 and r["stagione"] == 5)
    assert p["nome"] == "Pullsar" and p["stima_id"] == sid
    assert p["att"] == pytest.approx(p["att_stimato"]) and p["modificato"] is False
    assert p["centrocampo"] == 0
    rec = _leggi_stima(conn, sid)
    assert rec["note"] == "test" and rec["versione_parser"] == VERSIONE_PARSER
    assert np.allclose(stima_da_record(rec).cov, stima.cov, rtol=1e-10, atol=1e-14)
    assert _leggi_stima(conn)["id"] == sid == _stima_corrente_id(conn)
    assert all(r["da_stima_corrente"] for r in righe)


def test_stima_corrente_esplicita(conn, stima):
    """La corrente non è "l'ultima inserita": si può archiviare senza attivare,
    e riattivare una stima precedente."""
    assert _leggi_stima(conn) is None and _stima_corrente_id(conn) is None
    prima = _salva_stima(conn, record_stima(stima), righe_forze(stima))
    altre = [{**r, "att_stimato": r["att_stimato"] + 1.0} for r in righe_forze(stima)]
    archiviata = _salva_stima(conn, record_stima(stima), altre, corrente=False)
    assert _stima_corrente_id(conn) == prima and _leggi_stima(conn)["id"] == prima
    p = {(r["squadra_id"], r["stagione"]): r for r in _leggi_forze(conn)}
    assert p[(16, 5)]["stima_id"] == prima
    _attiva_stima(conn, archiviata, altre)
    q = {(r["squadra_id"], r["stagione"]): r for r in _leggi_forze(conn)}
    assert _stima_corrente_id(conn) == archiviata
    assert q[(16, 5)]["stima_id"] == archiviata
    assert q[(16, 5)]["att_stimato"] == pytest.approx(p[(16, 5)]["att_stimato"] + 1.0)
    with pytest.raises(ValueError):
        _attiva_stima(conn, 999, altre)


def test_puntatore_ricavato_da_forze_squadra(conn, stima):
    """Database salvato prima del puntatore: la corrente è quella i cui valori
    stanno in forze_squadra."""
    sid = _salva_stima(conn, record_stima(stima), righe_forze(stima))
    conn.execute(text("DELETE FROM stima_corrente"))
    _salva_stima(conn, record_stima(stima), righe_forze(stima), corrente=False)
    assert _stima_corrente_id(conn) == sid


def test_valori_manuali_e_centrocampo_sopravvivono_a_una_nuova_stima(conn, stima):
    _salva_stima(conn, record_stima(stima), righe_forze(stima))
    assert _imposta_manuale(conn, 16, 5, att=0.5)
    assert _imposta_centrocampo(conn, 16, -0.4) == 12
    seconda = _salva_stima(conn, record_stima(stima), righe_forze(stima))
    p = {(r["squadra_id"], r["stagione"]): r for r in _leggi_forze(conn)}
    assert p[(16, 5)]["att"] == pytest.approx(0.5) and p[(16, 5)]["modificato"]
    assert p[(16, 5)]["dif"] == pytest.approx(p[(16, 5)]["dif_stimato"])
    assert p[(16, 5)]["stima_id"] == seconda
    assert all(p[(16, s)]["centrocampo"] == pytest.approx(-0.4) for s in range(1, 13))
    # Cancellare il manuale riporta allo stimato.
    _imposta_manuale(conn, 16, 5, att=None)
    p = {(r["squadra_id"], r["stagione"]): r for r in _leggi_forze(conn, stagione=5)}
    assert p[(16, 5)]["att"] == pytest.approx(p[(16, 5)]["att_stimato"]) and not p[(16, 5)]["modificato"]


def test_stagione_nuova_eredita_il_centrocampo(conn, stima):
    _salva_stima(conn, record_stima(stima), righe_forze(stima))
    _imposta_centrocampo(conn, 16, 0.7)
    nuove = [{**r, "stagione": 13} for r in righe_forze(stima) if r["stagione"] == 12]
    _salva_stima(conn, record_stima(stima), nuove)
    p13 = {r["squadra_id"]: r for r in _leggi_forze(conn, stagione=13)}
    assert p13[16]["centrocampo"] == pytest.approx(0.7) and p13[1]["centrocampo"] == 0
    # Le stagioni non coperte dalla nuova stima restano della precedente, e lo dicono.
    assert not any(r["da_stima_corrente"] for r in _leggi_forze(conn, stagione=12))
    assert all(r["da_stima_corrente"] for r in p13.values())


def test_centrocampo_fuori_intervallo(conn):
    with pytest.raises(ValueError):
        _imposta_centrocampo(conn, 16, 1.5)


@pytest.mark.skipif(os.getenv("SIM_TEST_PG") != "1", reason="richiede Postgres (SIM_TEST_PG=1)")
def test_migrazioni_004_005_coincidono_con_le_tabelle_runtime(stima):
    """Le tabelle create dalla migration hanno le stesse colonne di quelle
    definite in db.py, e ci si può salvare sopra."""
    engine = create_engine(os.environ["DATABASE_URL"])
    with engine.connect() as c:
        tx = c.begin()
        c.execute(text("CREATE SCHEMA sim_mig"))
        c.execute(text("SET LOCAL search_path TO sim_mig"))
        for f in ("003_squadre.sql", "004_forze_squadra.sql", "005_stima_corrente.sql"):
            c.exec_driver_sql((MIGRAZIONI / f).read_text(encoding="utf-8"))
        for tab in (stime_modello, forze_squadra, stima_corrente):
            cols = {r[0]: r[1] for r in c.execute(text(
                "SELECT column_name, is_nullable FROM information_schema.columns "
                "WHERE table_schema = 'sim_mig' AND table_name = :t"), {"t": tab.name})}
            assert set(cols) == {col.name for col in tab.columns}, tab.name
            for col in tab.columns:
                assert (cols[col.name] == "YES") == bool(col.nullable), (tab.name, col.name)
        _ensure_forze_tables(c)  # no-op sulle tabelle già create
        sid = _salva_stima(c, record_stima(stima), righe_forze(stima))
        assert len(_leggi_forze(c)) == 432 and _stima_corrente_id(c) == sid
        tx.rollback()
    engine.dispose()


# ── Incertezza: fattore di Cholesky ed estrazioni congiunte ──────────────────

def test_cholesky_compatto_e_ricostruzione(stima):
    from src.simulazione.persistenza import bytes_in_triangolo, triangolo_in_bytes
    Lc = stima.chol_liberi
    assert np.allclose(np.triu(Lc, 1), 0)
    assert np.array_equal(bytes_in_triangolo(triangolo_in_bytes(Lc)), Lc)
    pieno = len(matrice_in_bytes(stima.cov))
    compatto = len(record_stima(stima)["chol_u"])
    assert compatto < 0.55 * pieno


def test_estrazioni_congiunte(stima):
    rng = np.random.default_rng(0)
    X = stima.estrai(rng, 4000)
    L = stima.layout
    # Somma zero per stagione in ogni estrazione.
    for s in range(L.S):
        assert np.allclose(X[:, [L.att(s, i) for i in range(L.K)]].sum(axis=1), 0, atol=1e-10)
    # Media e covarianza empiriche coerenti con Laplace (forza di Pullsar S4, S5 e salto).
    v4 = np.zeros(L.Pn); v4[[L.att(3, 15), L.dif(3, 15)]] = 1
    v5 = np.zeros(L.Pn); v5[[L.att(4, 15), L.dif(4, 15)]] = 1
    for v in (v4, v5, v5 - v4):
        sd = np.sqrt(v @ stima.cov @ v)
        assert (X @ v).mean() == pytest.approx(v @ stima.Tm_theta(), abs=4 * sd / np.sqrt(4000))
        assert (X @ v).std() == pytest.approx(sd, rel=0.06)


def test_provenienza_dataset(stima, storico):
    c = configurazione(stima)
    assert c["dataset"] == storico.impronta
    assert record_stima(stima)["impronta_dataset"] == storico.impronta["sha256"]
