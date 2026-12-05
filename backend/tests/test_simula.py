"""Endpoint di simulazione (deliverable 4, spec 10.16): controllo a valle sulle
partite manuali, risimulazione col tentativo, annullamento, anteprima con
impronta, stagione un turno alla volta.

SQLite in memoria con il campione congelato (stagioni 1-12, tutte manuali) e
una stima vera salvata come corrente; ogni test parte da una copia del DB.
Con SIM_TEST_PG=1 anche la migration 007 su Postgres, in uno schema
temporaneo dentro una transazione annullata."""
import json
import os
import random
from pathlib import Path

import pandas as pd
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, InternalError
from sqlalchemy.pool import StaticPool

import src.db as db
import src.main as main
from src.simulazione import servizio

MIGRAZIONI = Path(__file__).resolve().parents[2] / "db" / "migrations"
GL = "galactic league"


def _stato(eng):
    with eng.connect() as c:
        return db._istantanea(c)


def _registro(eng):
    with eng.connect() as c:
        return [dict(r) for r in c.execute(text("SELECT * FROM simulazioni ORDER BY id")).mappings()]


def _409(fn, *a, **k):
    with pytest.raises(HTTPException) as e:
        fn(*a, **k)
    assert e.value.status_code == 409, e.value.detail
    return e.value.detail


def _stagione(s, **k):
    return main.simula_stagione(main.SimulaStagioneRequest(stagione=s, **k))


def _giornata(s, comp, g, **k):
    return main.simula_giornata(main.SimulaGiornataRequest(stagione=s, competizione=comp, giornata=g, **k))


def _annulla(s, comp=None, g=None, **k):
    return main.annulla_simulazione(main.AnnullaRequest(stagione=s, competizione=comp, giornata=g, **k))


def _righe(s, comp=None, giornate=None):
    return db.righe_partite(s, comp, giornate)


# ── Il controllo è strutturale ───────────────────────────────────────────────

def test_ogni_endpoint_di_scrittura_attraversa_il_controllo(mondo, monkeypatch):
    """Come il test sugli id scritti a mano: si enumerano le rotte del
    simulatore e ciascuna deve passare da _verifica_manuali. Una rotta nuova
    senza un caso qui fa fallire il test."""
    rotte = {r.path: r.endpoint for r in main.app.routes
             if r.path.startswith("/api/simula") and "POST" in getattr(r, "methods", ())}
    _stagione(13, max_turni=1)                                   # gironi League generati e simulati
    pid = _righe(13, GL, ["Giornata 1"])[0]["id"]
    casi = {
        "/api/simula/stagione": main.SimulaStagioneRequest(stagione=13, max_turni=1),
        "/api/simula/giornata": main.SimulaGiornataRequest(stagione=13, competizione=GL, giornata="Giornata 2"),
        "/api/simula/partita": main.SimulaPartitaRequest(id=pid),
        "/api/simula/annulla": main.AnnullaRequest(stagione=13, competizione=GL, giornata="Giornata 3"),
    }
    assert set(rotte) == set(casi), "rotta del simulatore senza caso nel test del controllo"
    chiamate = []
    originale = db._verifica_manuali
    monkeypatch.setattr(db, "_verifica_manuali", lambda p, d: chiamate.append(1) or originale(p, d))
    for path, req in casi.items():
        n = len(chiamate)
        rotte[path](req)
        assert len(chiamate) > n, f"{path} non passa dal controllo"


def test_le_scritture_del_motore_rifiutano_fuori_da_un_operazione(mondo):
    for f, a in ((db.scrivi_risultati_motore, ({1: ("1-0", 0)},)), (db.azzera_risultati, ([1],)),
                 (db.elimina_giornate, (13,)), (db.prossimo_tentativo, ("x",)), (db.leggi_tentativo, ("x",))):
        with pytest.raises(db.FuoriOperazione):
            f(*a)


# ── Partite manuali ──────────────────────────────────────────────────────────

def test_partita_manuale_rifiutata_con_messaggio(mondo):
    prima = _stato(mondo)
    r = _righe(12, GL, ["Finale League"])[0]
    d = _409(main.simula_partita, main.SimulaPartitaRequest(id=r["id"]))
    assert "scritta a mano" in d["messaggio"] and "cancella prima il risultato" in d["messaggio"]
    d = _409(_giornata, 12, GL, "Giornata 1")
    assert "tutte scritte a mano" in d["messaggio"]
    d = _409(_annulla, 12)
    assert "niente da annullare" in d["messaggio"]
    assert _stato(mondo) == prima


def test_conseguenze_indirette_sulle_manuali_annullano_tutto(mondo):
    """Una partita degli ottavi scritta a mano dipende dai gironi: risimulare
    una giornata dei gironi la cancellerebbe. Il controllo a valle la trova,
    l'operazione si annulla e il 409 la elenca."""
    _stagione(13, max_turni=2)                       # gironi e play off generati e simulati
    main.genera_league_knockout(main.GeneraLeagueRequest(stagione=13, seed=1))   # ottavi generati a mano
    ottavi = _righe(13, GL, ["Ottavi League - Andata"])
    assert ottavi and all(r["origine"] == "manuale" and r["risultato"] == "" for r in ottavi)
    db.aggiorna_risultato(ottavi[0]["id"], "3-1")    # e un risultato scritto a mano
    assert db.scritta_a_mano(_righe(13, GL, ["Ottavi League - Andata"])[0])
    prima, reg = _stato(mondo), _registro(mondo)
    d = _409(_giornata, 13, GL, "Giornata 2")
    assert "scritte a mano" in d["messaggio"] and [p["id"] for p in d["partite"]] == [ottavi[0]["id"]]
    d = _409(_annulla, 13, GL, "Giornata 2")
    assert [p["id"] for p in d["partite"]] == [ottavi[0]["id"]]
    assert _stato(mondo) == prima and _registro(mondo) == reg          # niente scritto, nemmeno il registro


def test_stagione_successiva_va_annullata_prima(mondo):
    _stagione(13)
    _stagione(14, max_turni=1)
    d = _409(_annulla, 13, GL, "Giornata 1")
    assert "annulla prima la stagione 14" in d["messaggio"]
    _annulla(14)                                                       # restano gli slot vuoti della 14
    assert _righe(14) and all(r["risultato"] == "" for r in _righe(14))
    out = _annulla(13, GL, "Giornata 1", anteprima=True)
    assert out["conteggi"]["cancellate_calendario"] >= len(_righe(14))  # il calendario della 14 si rifà


# ── Risimulazione e tentativo ────────────────────────────────────────────────

def test_risimulare_cambia_l_estrazione_e_resta_riproducibile(mondo):
    _stagione(13, max_turni=1)
    g1 = {r["id"]: r for r in _righe(13, GL, ["Giornata 1"])}
    assert {r["tentativo"] for r in g1.values()} == {0}
    out = _giornata(13, GL, "Giornata 1")
    assert out["risimulazione"] and len(out["conseguenze"]["riscritte"]) == len(g1)
    g1b = {r["id"]: r for r in _righe(13, GL, ["Giornata 1"])}
    assert {r["tentativo"] for r in g1b.values()} == {1}
    assert sum(g1[i]["risultato"] != g1b[i]["risultato"] for i in g1) >= len(g1) // 3
    # stesso tentativo, stesso risultato: il motore, chiamato a parte, rifà il tentativo 1
    ctx = servizio.contesto_motore()
    for r in list(g1b.values())[:5]:
        p = ctx.forze(13).partita(13, GL, "Giornata 1", ctx.registro.id_di(r["squadra_casa"]),
                                  ctx.registro.id_di(r["squadra_trasferta"]), False, 1)
        assert ctx.motore.simula([p], ctx.seme)[p.chiave].testo == r["risultato"]


def test_annullare_e_rifare_non_ripete_l_estrazione(mondo):
    _stagione(13, max_turni=1)
    prima = {r["id"]: r["risultato"] for r in _righe(13, GL, ["Giornata 4"])}
    reg = len(_registro(mondo))
    out = _annulla(13, GL, "Giornata 4")
    assert out["conteggi"]["azzerate"] == len(prima)
    assert all(r["risultato"] == "" and r["origine"] == "manuale" and r["tentativo"] is None
               for r in _righe(13, GL, ["Giornata 4"]))
    _giornata(13, GL, "Giornata 4")
    dopo = _righe(13, GL, ["Giornata 4"])
    assert {r["tentativo"] for r in dopo} == {1}                       # il contatore sopravvive
    assert sum(prima[r["id"]] != r["risultato"] for r in dopo) >= len(dopo) // 3
    registro = _registro(mondo)
    assert len(registro) == reg + 2 and [r["operazione"] for r in registro[-2:]] == ["annulla_giornata",
                                                                                     "simula_giornata"]


def test_il_registro_tiene_la_simulazione_annullata(mondo):
    _stagione(13, max_turni=1)
    sid = _righe(13, GL, ["Giornata 1"])[0]["simulazione_id"]
    _annulla(13)
    r = next(x for x in _registro(mondo) if x["id"] == sid)
    assert r["operazione"] == "simula_stagione" and r["stima_id"] is not None and r["seme"] == 0
    assert json.loads(r["cursori"]) == {**servizio.CURSORI_PREDEFINITI, "deriva": {}}
    assert json.loads(r["esito"])["generate"] == 144              # generate e simulate nello stesso turno
    assert _registro(mondo)[-1]["operazione"] == "annulla_stagione"


# ── Anteprima ────────────────────────────────────────────────────────────────

def test_anteprima_non_scrive_e_la_conferma_scrive_lo_stesso(mondo):
    _stagione(13, max_turni=1)
    _annulla(13, GL, "Giornata 5")
    prima, reg = _stato(mondo), _registro(mondo)
    ant = _giornata(13, GL, "Giornata 5", anteprima=True)
    assert ant["anteprima"] and ant["simulazione_id"] is None
    assert _stato(mondo) == prima and _registro(mondo) == reg
    visto = {p["id"]: p["risultato_dopo"] for p in ant["conseguenze"]["scritte"]}
    assert len(visto) == 18
    ok = _giornata(13, GL, "Giornata 5", impronta=ant["impronta"])
    assert {p["id"]: p["risultato_dopo"] for p in ok["conseguenze"]["scritte"]} == visto
    assert {r["id"]: r["risultato"] for r in _righe(13, GL, ["Giornata 5"])} == visto
    d = _409(_giornata, 13, GL, "Giornata 5", impronta=ant["impronta"])   # lo stato è cambiato
    assert "rifai l'anteprima" in d["messaggio"]


def test_simulata_corretta_a_mano_e_protetta_come_una_manuale(mondo):
    """Un risultato simulato e poi corretto a mano è scritto a mano: risimulare
    la giornata lo lascia com'è, annullare la stagione è rifiutato con il
    messaggio che dice come procedere."""
    _stagione(13, max_turni=3)
    corretta = _righe(13, GL, ["Giornata 2"])[0]
    db.aggiorna_risultato(corretta["id"], "4-4")                      # simulata poi corretta a mano
    corretta = _righe(13, GL, ["Giornata 2"])[0]
    assert corretta["origine"] == "simulata_corretta" and db.scritta_a_mano(corretta)
    ko = _righe(13, GL, ["Play Off - Andata", "Play Off - Ritorno", "Ottavi League - Andata",
                         "Ottavi League - Ritorno"])
    ant = _giornata(13, GL, "Giornata 2", anteprima=True)
    c = ant["conseguenze"]
    assert {p["id"] for p in c["cancellate_simulate"] + c["cancellate_calendario"]} == {r["id"] for r in ko}
    assert corretta["id"] not in {p["id"] for v in c.values() for p in v}       # lasciata com'era
    assert "corrette_perse" not in c and "avviso_corrette" not in ant
    stato = _stato(mondo)
    d = _409(_annulla, 13)
    assert [p["id"] for p in d["partite"]] == [corretta["id"]] and d["partite"][0]["risultato"] == "4-4"
    assert "cancella a mano quei risultati e ripeti l'operazione" in d["messaggio"]
    assert _stato(mondo) == stato


# ── Stagione intera ──────────────────────────────────────────────────────────

def _chiave(p):
    return (p["competizione"], p["giornata"], p["casa"], p["trasferta"], p.get("risultato_dopo") or p["risultato"])


def test_stagione_si_ferma_e_dice_perche(mondo):
    """Nel campione la Kings League della 12 dà leghe 14/13/9 (la funzione
    dell'app, non il simulatore): la stagione 13 va avanti dove può e dice
    dove e perché si ferma."""
    out = _stagione(13)
    assert not out["completata"] and out["interrotta"] is None
    assert set(out["ferme"]) == {"Kings League", "intergalactic supercup", "cup of 10"}
    assert "Composizione leghe non valida" in out["ferme"]["Kings League"]["motivo"]
    for stato in (main.get_league_stato, main.get_cup_stato, main.get_champions_stato):
        assert stato(13)["prossimo"] is None, stato.__name__


@pytest.fixture
def leghe_valide(monkeypatch):
    """Composizione 16/12/8 al posto di quella ricavata dalla 12 del campione,
    per arrivare a SuperCup e Cup of 10."""
    squadre = sorted({r["squadra_casa"] for r in _righe(12, "Kings League")})
    assert len(squadre) == 36
    leghe = {q: "Lega A" if i < 16 else "Lega B" if i < 28 else "Lega C" for i, q in enumerate(squadre)}
    monkeypatch.setattr(main, "_kings_membership", lambda s: dict(leghe))


def test_stagione_intera_anteprima_e_conferma_coincidono(mondo, leghe_valide):
    ant = _stagione(13, anteprima=True)
    assert ant["completata"] and _righe(13) == []
    out = _stagione(13, impronta=ant["impronta"])
    assert out["completata"] and out["interrotta"] is None and out["ferme"] == {}
    assert len(out["turni"]) == len(ant["turni"])
    assert sorted(map(_chiave, out["conseguenze"]["generate"])) == sorted(map(_chiave, ant["conseguenze"]["generate"]))
    for stato in (main.get_league_stato, main.get_cup_stato, main.get_kings_stato, main.get_champions_stato,
                  main.get_supercup_stato, main.get_cup10_stato):
        assert stato(13)["prossimo"] is None, stato.__name__
    righe = _righe(13)
    assert all(r["origine"] == "motore" and r["simulazione_id"] == out["simulazione_id"] for r in righe)
    for comp, turni in main.TURNI_COMPETIZIONE.items():
        for _, giornate in turni:
            assert main._verifica_turno(13, comp, giornate) == []
    esito = json.loads(_registro(mondo)[-1]["esito"])
    assert esito["generate"] == len(righe)


COLONNE_CONFRONTO = ("id", "stagione", "Competizione", "giornata", "squadra_casa", "squadra_trasferta", "risultato",
                     "ordine", "campo", "tipo", "origine", "tentativo")


def _simula_su_copia(base, leghe, controllo: bool):
    """Stagione 13 intera, seme 7, su una copia del DB di partenza; con
    `controllo` turni_da_rivedere gira dopo ogni turno, dentro la sua
    transazione."""
    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    base.raw_connection().driver_connection.backup(eng.raw_connection().driver_connection)
    esiti = []
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(db, "_engine", eng)
        mp.setattr(main, "_kings_membership", lambda s: dict(leghe))
        if controllo:
            originale = main._un_turno

            def con_controllo(ctx, s, ferme):
                t = originale(ctx, s, ferme)
                stato = random.getstate()
                esiti.append(main.turni_da_rivedere(s))
                assert random.getstate() == stato
                return t
            mp.setattr(main, "_un_turno", con_controllo)
        random.seed(2026)
        out = _stagione(13, seme=7)
        righe = [{c: r[c] for c in COLONNE_CONFRONTO} for r in _righe(13)]
        stato = random.getstate()
    eng.dispose()
    return out, righe, stato, esiti


def test_il_controllo_dei_turni_non_cambia_la_simulazione(base, mondo, leghe_valide):
    """Chi passa il turno è un calcolo puro: due simulazioni con lo stesso seme,
    una con il controllo dopo ogni turno e una senza, danno le stesse partite e
    lasciano lo stato casuale condiviso nello stesso punto."""
    leghe = main._kings_membership(13)
    a, righe_a, stato_a, _ = _simula_su_copia(base, leghe, controllo=False)
    b, righe_b, stato_b, esiti = _simula_su_copia(base, leghe, controllo=True)
    assert a["completata"] and b["completata"] and len(a["turni"]) == len(b["turni"]) == len(esiti) - 1
    assert righe_a == righe_b and len(righe_a) > 500
    assert stato_a == stato_b
    assert all(e == [] for e in esiti)          # il simulatore genera turni coerenti con i risultati
    # (l'ultima chiamata è quella che non trova più turni da generare)


def test_interruzione_lascia_solo_turni_completi(mondo, monkeypatch):
    originale, n = servizio.simula_righe, []

    def guasta(ctx, righe):
        n.append(1)
        if len(n) == 3:
            raise RuntimeError("interruzione simulata")
        return originale(ctx, righe)

    monkeypatch.setattr(servizio, "simula_righe", guasta)
    with pytest.raises(RuntimeError):
        _stagione(13)
    righe = _righe(13)
    giornate = {r["giornata"] for r in righe}
    assert giornate == set(main.LEAGUE_GIORNATE) | {"Play Off - Andata", "Play Off - Ritorno"}
    assert all(r["risultato"] for r in righe)                          # niente turni a metà
    assert main._verifica_turno(13, GL, sorted(giornate)) == []
    monkeypatch.setattr(servizio, "simula_righe", originale)
    out = _stagione(13, max_turni=1)                                   # si riparte dal turno dopo
    assert out["turni"][0]["turno"] == "ottavi" and out["turni"][0]["generato"]


# ── Importazione ─────────────────────────────────────────────────────────────

def test_importazione_registrata(mondo):
    _stagione(13, max_turni=1)
    df = pd.DataFrame(_righe(13)).drop(columns=["id", "stagione"])
    df["simulazione_id"] = 999                                         # id di un altro database: ignorato
    db.salva_partite(df, 13)
    reg = _registro(mondo)[-1]
    assert reg["operazione"] == "importazione" and json.loads(reg["ambito"]) == {"stagione": 13, "righe": 144}
    assert {r["simulazione_id"] for r in _righe(13)} == {reg["id"]}
    assert {r["tentativo"] for r in _righe(13)} == {0}


# ── Postgres: migration 007 ──────────────────────────────────────────────────

@pytest.mark.skipif(os.getenv("SIM_TEST_PG") != "1", reason="richiede Postgres (SIM_TEST_PG=1)")
def test_migrazione_007_su_postgres():
    e = create_engine(os.environ["DATABASE_URL"])
    with e.connect() as c:
        tx = c.begin()
        c.execute(text("CREATE SCHEMA sim_reg"))
        c.execute(text("SET LOCAL search_path TO sim_reg"))
        for f in ("001_init.sql", "003_squadre.sql", "004_forze_squadra.sql", "005_stima_corrente.sql",
                  "006_partite_origine.sql"):
            c.exec_driver_sql((MIGRAZIONI / f).read_text(encoding="utf-8"))
        c.execute(text("INSERT INTO partite (stagione, giornata, squadra_casa, risultato, squadra_trasferta, origine) "
                       "VALUES (12, 'Giornata 1', 'A', '1-0', 'B', 'manuale')"))
        for _ in range(2):                                             # idempotente
            c.exec_driver_sql((MIGRAZIONI / "007_simulazioni.sql").read_text(encoding="utf-8"))
        cols = {r[0] for r in c.execute(text("SELECT column_name FROM information_schema.columns WHERE "
                                             "table_schema = 'sim_reg' AND table_name = 'partite'"))}
        assert {"simulazione_id", "tentativo"} <= cols

        def rifiutata(sql, eccezione=IntegrityError):
            sp = c.begin_nested()
            with pytest.raises(eccezione):
                c.execute(text(sql))
            sp.rollback()

        # provenienza: una riga del motore senza simulazione è rifiutata
        rifiutata("INSERT INTO partite (stagione, giornata, squadra_casa, risultato, squadra_trasferta, origine) "
                  "VALUES (13, 'G', 'A', '1-0', 'B', 'motore')")
        rifiutata("INSERT INTO simulazioni (operazione, ambito) VALUES ('altro', '{}')")
        sid = c.execute(text("INSERT INTO simulazioni (operazione, ambito) VALUES ('simula_giornata', '{}') "
                             "RETURNING id")).scalar()
        c.execute(text("INSERT INTO partite (stagione, giornata, squadra_casa, risultato, squadra_trasferta, "
                       "origine, simulazione_id, tentativo) VALUES (13, 'G', 'A', '1-0', 'B', 'motore', :s, 0)"),
                  {"s": sid})
        # registro: l'esito si aggiorna, il resto no, niente cancellazioni
        c.execute(text("UPDATE simulazioni SET esito = '{\"scritte\": 1}' WHERE id = :s"), {"s": sid})
        rifiutata(f"UPDATE simulazioni SET seme = 5 WHERE id = {sid}", InternalError)
        rifiutata(f"DELETE FROM simulazioni WHERE id = {sid}", InternalError)
        rifiutata("TRUNCATE simulazioni CASCADE", InternalError)
        # a runtime: nessun effetto sullo schema già migrato
        db._origine_verificata.discard(e)
        db._ensure_origine(c)
        assert c.execute(text("SELECT COUNT(*) FROM pg_trigger WHERE tgname LIKE 'tr_simulazioni_registro%' "
                              "AND tgrelid = 'sim_reg.simulazioni'::regclass")).scalar() == 2
        tx.rollback()
    e.dispose()
