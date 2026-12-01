"""Stagione sotto test: pannello e simulazione rispondono 403 per quella
stagione e le successive; si attiva con un comando esplicito e si disattiva
solo con il report di valutazione. Più l'anteprima della deriva con impronta.
DB di prova SQLite (campione S1-S12, stima salvata); la migration 010 su
Postgres in uno schema temporaneo."""
import json
import os
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, InternalError

import src.db as db
import src.main as main
from src.simulazione import pannello as P
from src.simulazione import sotto_test

MIGRAZIONI = Path(__file__).resolve().parents[2] / "db" / "migrations"


def _codice(fn, *a, **k):
    with pytest.raises(HTTPException) as e:
        fn(*a, **k)
    return e.value.status_code, e.value.detail


def test_stagione_sotto_test_nasconde_e_blocca(mondo, tmp_path):
    P.crea_stagione(P.CreaStagioneRequest(stagione=13))
    sotto_test.main(["attiva", "--stagione", "13", "--nota", "prova"])
    with pytest.raises(ValueError, match="già sotto test"):
        db.attiva_sotto_test(14)
    for chiamata in (lambda: P.leggi_forze_stagione(13), lambda: P.leggi_forze_stagione(14),
                     lambda: P.anteprima_deriva(14),
                     lambda: P.estrai_di_nuovo(P.EstraiRequest(stagione=13)),
                     lambda: P.cambia_cursore_deriva(P.CursoreDerivaRequest(stagione=13, cursore=2.0)),
                     lambda: P.imposta_forza_manuale(P.ManualeRequest(squadra_id=16, stagione=13, att=0.1)),
                     lambda: P.crea_stagione(P.CreaStagioneRequest(stagione=14)),
                     lambda: main.simula_stagione(main.SimulaStagioneRequest(stagione=13, anteprima=True)),
                     lambda: main.simula_giornata(main.SimulaGiornataRequest(
                         stagione=13, competizione="galactic league", giornata="Giornata 1")),
                     lambda: main.annulla_simulazione(main.AnnullaRequest(stagione=13))):
        codice, dettaglio = _codice(chiamata)
        assert codice == 403 and "sotto test" in dettaglio["messaggio"]
    assert P.leggi_forze_stagione(12)["stagione"] == 12                 # le precedenti restano visibili
    storia = P.storia_forze()
    assert storia["nascoste_da"] == 13 and max(storia["stagioni"]) == 12
    stato = P.stato_pannello()
    assert stato["sotto_test"]["stagione"] == 13
    assert [s["visibile"] for s in stato["stagioni"] if s["stagione"] >= 13] == [False] * 2
    # si disattiva solo con il report di valutazione di quella stagione
    with pytest.raises(SystemExit, match="serve --valutazione"):
        sotto_test.main(["disattiva", "--stagione", "13"])
    falso = tmp_path / "report.json"
    falso.write_text(json.dumps({"stagione": 12, "metriche": {}}), encoding="utf-8")
    with pytest.raises(SystemExit, match="non è il report"):
        sotto_test.main(["disattiva", "--stagione", "13", "--valutazione", str(falso)])
    falso.write_text(json.dumps({"stagione": 13, "metriche": {}}), encoding="utf-8")
    sotto_test.main(["disattiva", "--stagione", "13", "--valutazione", str(falso)])
    assert db.stagione_sotto_test() is None
    assert P.leggi_forze_stagione(13)["stagione"] == 13
    with mondo.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM stagioni_sotto_test")).scalar() == 1   # resta nel registro


def test_anteprima_della_deriva_e_conferma_con_impronta(mondo):
    prima = db.righe_partite()
    ant = P.anteprima_deriva(13, 2.0, 1.0)
    assert ant["operazione"] == "crea" and ant["tentativo"] == 0 and ant["calendario_usato"] == 12
    lo, hi = ant["gol_attesi"]["intervallo_95"]
    assert lo < ant["gol_attesi"]["media"] < hi and len(ant["squadre_che_si_muovono_di_piu"]) == 5
    assert ant["dispersione_forze"]["media"] > ant["dispersione_forze"]["stagione_prima"] * 0.95
    assert db.righe_partite() == prima and db.leggi_deriva() == {}        # nessuna scrittura
    out = P.crea_stagione(P.CreaStagioneRequest(stagione=13, cursore=2.0, cursore_livello=1.0,
                                                impronta=ant["impronta"]))
    f = {x["id"]: x for x in out["squadre"]}
    mosse = ant["squadre_che_si_muovono_di_piu"]
    assert all(abs(f[m["id"]]["variazione"] - m["variazione_forza"]) < 1e-9 for m in mosse)  # quello che si è visto
    # «estrai di nuovo»: nuova anteprima; un'impronta vecchia viene rifiutata
    ant2 = P.anteprima_deriva(13, 2.0, 1.0)
    assert ant2["operazione"] == "estrai di nuovo" and ant2["tentativo"] == 1
    codice, d = _codice(P.estrai_di_nuovo, P.EstraiRequest(stagione=13, impronta=ant["impronta"]))
    assert codice == 409 and "rifai l'anteprima" in d["messaggio"]
    P.estrai_di_nuovo(P.EstraiRequest(stagione=13, impronta=ant2["impronta"]))
    assert db.leggi_deriva()[13]["tentativo"] == 1


@pytest.mark.skipif(os.getenv("SIM_TEST_PG") != "1", reason="richiede Postgres (SIM_TEST_PG=1)")
def test_migrazione_010_su_postgres():
    e = create_engine(os.environ["DATABASE_URL"])
    with e.connect() as c:
        tx = c.begin()
        c.execute(text("CREATE SCHEMA sim_test010"))
        c.execute(text("SET LOCAL search_path TO sim_test010"))
        for _ in range(2):                                           # idempotente
            c.exec_driver_sql((MIGRAZIONI / "010_stagioni_sotto_test.sql").read_text(encoding="utf-8"))

        def rifiutata(sql, eccezione=InternalError):
            sp = c.begin_nested()
            with pytest.raises(eccezione):
                c.execute(text(sql))
            sp.rollback()

        sid = c.execute(text("INSERT INTO stagioni_sotto_test (stagione, nota) VALUES (14, 'x') RETURNING id")).scalar()
        rifiutata("INSERT INTO stagioni_sotto_test (stagione) VALUES (15)", IntegrityError)    # una sola attiva
        rifiutata(f"UPDATE stagioni_sotto_test SET stagione = 15 WHERE id = {sid}")
        rifiutata(f"DELETE FROM stagioni_sotto_test WHERE id = {sid}")
        c.execute(text(f"UPDATE stagioni_sotto_test SET disattivata = CURRENT_TIMESTAMP, valutazione = 'r.json' "
                       f"WHERE id = {sid}"))                                                   # chiusura ammessa
        rifiutata(f"UPDATE stagioni_sotto_test SET valutazione = 'altro' WHERE id = {sid}")   # poi immutabile
        c.execute(text("INSERT INTO stagioni_sotto_test (stagione) VALUES (15)"))             # nuova attiva
        tx.rollback()
    e.dispose()


# ── Autore in cieco (migration 012) ──────────────────────────────────────────

def _cieco(fn, *a):
    codice, dettaglio = _codice(fn, *a)
    assert codice == 403 and dettaglio.get("autore_cieco") and "Autore in cieco" in dettaglio["messaggio"]


def test_autore_cieco_chiude_frequenze_e_storico_per_ogni_stagione(mondo, tmp_path):
    prima = db.righe_partite()
    sotto_test.main(["attiva", "--stagione", "13", "--nota", "prova"])
    assert db.stagione_sotto_test()["autore_cieco"] is False
    assert P.tabella_frequenze(12)["stagione"] == 12 and P.storico()["esclusa_da"] == 13   # come ora
    sotto_test.main(["cieco", "--stagione", "13"])
    assert db.stagione_sotto_test()["autore_cieco"] is True
    assert P.stato_pannello()["sotto_test"]["autore_cieco"] is True
    for s in (1, 5, 12, 13, 14):
        _cieco(P.tabella_frequenze, s)
    _cieco(P.storico)
    sotto_test.main(["cieco", "--stagione", "13"])                    # già acceso: niente di nuovo
    with pytest.raises(ValueError, match="non è sotto test"):
        db.accendi_autore_cieco(12)
    assert P.leggi_forze_stagione(12)["stagione"] == 12                 # il resto del pannello come prima
    # finisce con la disattivazione (dopo la valutazione)
    rep = tmp_path / "report.json"
    rep.write_text(json.dumps({"stagione": 13, "metriche": {}}), encoding="utf-8")
    sotto_test.main(["disattiva", "--stagione", "13", "--valutazione", str(rep)])
    assert P.tabella_frequenze(12)["stagione"] == 12 and P.storico()["esclusa_da"] is None
    assert db.righe_partite() == prima


def test_autore_cieco_all_attivazione(mondo):
    sotto_test.main(["attiva", "--stagione", "13", "--autore-cieco"])
    _cieco(P.storico)
    _cieco(P.tabella_frequenze, 3)


@pytest.mark.skipif(os.getenv("SIM_TEST_PG") != "1", reason="richiede Postgres (SIM_TEST_PG=1)")
def test_migrazione_012_su_postgres():
    """autore_cieco: si accende solo su una riga attiva, non si spegne, resta
    invariato alla chiusura; il resto del registro come in 010."""
    e = create_engine(os.environ["DATABASE_URL"])
    with e.connect() as c:
        tx = c.begin()
        c.execute(text("CREATE SCHEMA sim_test012"))
        c.execute(text("SET LOCAL search_path TO sim_test012"))
        c.exec_driver_sql((MIGRAZIONI / "010_stagioni_sotto_test.sql").read_text(encoding="utf-8"))
        vecchia = c.execute(text("INSERT INTO stagioni_sotto_test (stagione, nota) VALUES (13, 'x') "
                                 "RETURNING id")).scalar()
        c.execute(text(f"UPDATE stagioni_sotto_test SET disattivata = CURRENT_TIMESTAMP, valutazione = 'r.json' "
                       f"WHERE id = {vecchia}"))
        sid = c.execute(text("INSERT INTO stagioni_sotto_test (stagione, nota) VALUES (14, 'y') RETURNING id")).scalar()
        for _ in range(2):                                           # idempotente
            c.exec_driver_sql((MIGRAZIONI / "012_autore_cieco.sql").read_text(encoding="utf-8"))
        assert c.execute(text(f"SELECT autore_cieco FROM stagioni_sotto_test WHERE id = {sid}")).scalar() is False

        def rifiutata(sql, eccezione=InternalError):
            sp = c.begin_nested()
            with pytest.raises(eccezione):
                c.execute(text(sql))
            sp.rollback()

        rifiutata(f"UPDATE stagioni_sotto_test SET autore_cieco = TRUE WHERE id = {vecchia}")   # riga chiusa
        rifiutata(f"UPDATE stagioni_sotto_test SET autore_cieco = TRUE, nota = 'z' WHERE id = {sid}")
        c.execute(text(f"UPDATE stagioni_sotto_test SET autore_cieco = TRUE WHERE id = {sid}"))   # acceso
        rifiutata(f"UPDATE stagioni_sotto_test SET autore_cieco = FALSE WHERE id = {sid}")      # non si spegne
        rifiutata(f"UPDATE stagioni_sotto_test SET disattivata = CURRENT_TIMESTAMP, valutazione = 'r.json', "
                  f"autore_cieco = FALSE WHERE id = {sid}")
        rifiutata(f"UPDATE stagioni_sotto_test SET stagione = 15 WHERE id = {sid}")
        rifiutata(f"DELETE FROM stagioni_sotto_test WHERE id = {sid}")
        c.execute(text(f"UPDATE stagioni_sotto_test SET disattivata = CURRENT_TIMESTAMP, valutazione = 'r.json' "
                       f"WHERE id = {sid}"))                                                   # chiusura ammessa
        assert c.execute(text(f"SELECT autore_cieco FROM stagioni_sotto_test WHERE id = {sid}")).scalar() is True
        rifiutata(f"UPDATE stagioni_sotto_test SET valutazione = 'altro' WHERE id = {sid}")   # poi immutabile
        tx.rollback()
    e.dispose()
