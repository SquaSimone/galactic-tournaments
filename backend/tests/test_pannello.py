"""Pannello delle forze (deliverable 5, spec 10.17): deriva salvata come
spostamento normalizzato, cursore 0-3, precedenze, blocco con rimedio, e il
confine: il pannello non scrive mai su partite.

Stesso DB di prova di test_simula (campione congelato e stima vera); con
SIM_TEST_PG=1 anche la migration 008 su Postgres in uno schema temporaneo."""
import json
import math
import os
from pathlib import Path

import numpy as np
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, InternalError

import src.db as db
import src.main as main
from src.simulazione import pannello as P
from src.simulazione import servizio

MIGRAZIONI = Path(__file__).resolve().parents[2] / "db" / "migrations"
PULLSAR = 16


def _partite(eng):
    with eng.connect() as c:
        return db._istantanea(c)


def _409(fn, *a, **k):
    with pytest.raises(HTTPException) as e:
        fn(*a, **k)
    assert e.value.status_code == 409, e.value.detail
    return e.value.detail


def _forze(s):
    return {x["id"]: x for x in P.leggi_forze_stagione(s)["squadre"]}


def _crea(s, k=1.0):
    return P.crea_stagione(P.CreaStagioneRequest(stagione=s, cursore=k))


# ── Il confine: mai su partite ───────────────────────────────────────────────

def test_ogni_endpoint_del_pannello_lascia_partite_identiche(mondo):
    """Si enumerano le rotte del pannello; ciascuna, chiamata davvero, lascia
    la tabella partite identica. Una rotta nuova senza caso fa fallire il test."""
    rotte = {(r.path, m): r.endpoint for r in main.app.routes
             if r.path.startswith(("/api/forze", "/api/impostazioni", "/api/pannello")) for m in r.methods}
    casi = [
        (("/api/forze/stagione", "POST"), P.CreaStagioneRequest(stagione=13)),
        (("/api/forze", "GET"), 13),
        (("/api/forze/estrai", "POST"), P.EstraiRequest(stagione=13)),
        (("/api/forze/deriva", "PUT"), P.CursoreDerivaRequest(stagione=13, cursore=2.0)),
        (("/api/forze/manuale", "PUT"), P.ManualeRequest(squadra_id=PULLSAR, stagione=13, att=0.5)),
        (("/api/impostazioni/simulatore", "PUT"), P.ImpostazioniRequest(cursori={"scarto": 0.5})),
        (("/api/impostazioni/simulatore", "GET"), None),
        (("/api/pannello/stato", "GET"), None),
        (("/api/pannello/storia", "GET"), None),
        (("/api/pannello/storico", "GET"), None),
        (("/api/pannello/anteprima-deriva", "GET"), 14),
        (("/api/pannello/frequenze", "GET"), 12),
    ]
    assert set(rotte) == {k for k, _ in casi}, "rotta del pannello senza caso nel test del confine"
    prima = _partite(mondo)
    for chiave, arg in casi:
        rotte[chiave](*([] if arg is None else [arg]))
        assert _partite(mondo) == prima, f"{chiave} ha toccato partite"


# ── Deriva ───────────────────────────────────────────────────────────────────

def _passo(ris, att, dif, za, zd, k=1.0, k_r=1.0):
    """Il passo della deriva sugli assi con le σ del risolutore (spec 10.17)."""
    ax = ris.assi
    return servizio.passo_assi(att, dif, za, zd, k, k_r, ax["sigma_forza"], ax["sigma_stile"])


def test_stagione_futura_senza_estrazione_dichiara_deriva_nulla(mondo):
    f12, f13 = _forze(12), _forze(13)
    rho = servizio.RHO_RICHIAMO                        # valore atteso: solo il richiamo verso il centro
    assert all(f13[q]["att"] == pytest.approx(rho * f12[q]["att"], abs=1e-12)
               and f13[q]["dif"] == pytest.approx(rho * f12[q]["dif"], abs=1e-12)
               and f13[q]["provenienza"] == "precedente" for q in f12)
    info = P.leggi_forze_stagione(13)
    assert info["tipo"] == "non creata" and info["creabile"]
    assert "nessuna estrazione" in info["forze_motore"]["nota"] and "richiamate" in info["forze_motore"]["nota"]
    # il motore dichiara lo stesso nella risposta
    out = main.simula_stagione(main.SimulaStagioneRequest(stagione=13, max_turni=1, anteprima=True))
    assert out["forze"]["estrazione"] is None and "nessuna estrazione" in out["forze"]["nota"]


def test_estrazione_salvata_e_stabile(mondo):
    _crea(13)
    a, b = _forze(13), _forze(13)                     # due caricamenti: stesso mondo
    assert a == b
    ris = servizio.RisolutoreForze.da_db()
    f12 = _forze(12)
    sig = ris.sigma
    assert sig == pytest.approx(0.03 * math.sqrt(ris.stima.phi))
    for q, x in a.items():
        assert x["provenienza"] == "estratta"
        att, dif = _passo(ris, f12[q]["att"], f12[q]["dif"], x["z_att"], x["z_dif"])
        assert x["att"] == pytest.approx(att, abs=1e-12) and x["dif"] == pytest.approx(dif, abs=1e-12)
    za = np.array([x["z_att"] for x in a.values()])
    assert abs(za.sum()) < 1e-9                       # centrato: la somma resta zero
    # riproducibile dal registro: seme e tentativo rifanno la stessa estrazione
    d = db.leggi_deriva()[13]
    z = servizio.estrai_z(d["seme"], 13, d["tentativo"], a.keys())
    assert all(z[q] == (a[q]["z_att"], a[q]["z_dif"]) for q in a)
    d409 = _409(_crea, 13)
    assert "Estrai di nuovo" in d409["messaggio"]


def test_cursore_riscala_la_stessa_estrazione(mondo):
    _crea(13)
    f12, f1 = _forze(12), _forze(13)
    rho = servizio.RHO_RICHIAMO
    for k in (0.0, 2.0, 3.0):
        P.cambia_cursore_deriva(P.CursoreDerivaRequest(stagione=13, cursore=k))
        fk = _forze(13)
        for q in f12:   # il richiamo non dipende da k: k riscala solo il dado
            assert fk[q]["att"] - rho * f12[q]["att"] == pytest.approx(k * (f1[q]["att"] - rho * f12[q]["att"]),
                                                                        abs=1e-12)
    for k in (-0.1, 3.01, float("nan")):
        _409(P.cambia_cursore_deriva, P.CursoreDerivaRequest(stagione=13, cursore=k))
    # cursore del richiamo: 0 = nessun richiamo (la passeggiata casuale di prima), fuori da [0, 1] rifiutato
    P.cambia_cursore_deriva(P.CursoreDerivaRequest(stagione=13, cursore=1.0, cursore_richiamo=0.0))
    f0 = _forze(13)
    ris = servizio.RisolutoreForze.da_db()
    for q in f12:
        att, dif = _passo(ris, f12[q]["att"], f12[q]["dif"], f0[q]["z_att"], f0[q]["z_dif"], 1.0, 0.0)
        assert f0[q]["att"] == pytest.approx(att, abs=1e-12) and f0[q]["dif"] == pytest.approx(dif, abs=1e-12)
    assert P.leggi_forze_stagione(13)["deriva"]["richiamo"]["rho"] == 1.0
    for kr in (-0.1, 1.01, float("nan")):
        _409(P.cambia_cursore_deriva, P.CursoreDerivaRequest(stagione=13, cursore_richiamo=kr))


def test_nuova_estrazione_su_richiesta_e_registro(mondo):
    _crea(13)
    prima = _forze(13)
    out = P.estrai_di_nuovo(P.EstraiRequest(stagione=13))
    dopo = _forze(13)
    assert out["deriva"]["estrazione"]["tentativo"] == 1
    assert all(prima[q]["z_att"] != dopo[q]["z_att"] for q in prima)
    with mondo.connect() as c:
        reg = c.execute(text("SELECT stagione, tentativo FROM estrazioni_deriva ORDER BY id")).fetchall()
    assert [tuple(r) for r in reg] == [(13, 0), (13, 1)]            # la prima resta nel registro


def test_varianza_realizzata_uguale_alla_nominale():
    """Centrare 36 normali riduce la varianza di 35/36: il fattore √(36/35)
    la riporta a 1, quindi σ realizzato = σ scritto nella spec."""
    zz = np.array([[v for q, v in sorted(servizio.estrai_z(0, 13, t, range(1, 37)).items())] for t in range(400)])
    var = float((zz ** 2).mean())                                   # E[z²] = 1 per ogni squadra
    assert var == pytest.approx(1.0, abs=4 * math.sqrt(2 / zz.size))


def test_precedenze_e_catena(mondo):
    """Manuale > stimato > precedente + deriva. Un manuale nella 12 sposta la
    13 (stesso dado, base nuova), uno nella 13 passa alla 14."""
    _crea(13)
    _crea(14)
    ris = servizio.RisolutoreForze.da_db()
    f12, f13, f14 = _forze(12), _forze(13), _forze(14)
    P.imposta_forza_manuale(P.ManualeRequest(squadra_id=PULLSAR, stagione=12, att=1.0))
    assert _forze(12)[PULLSAR]["provenienza"] == "manuale"
    g13 = _forze(13)
    assert g13[PULLSAR]["z_att"] == f13[PULLSAR]["z_att"]
    att, _ = _passo(ris, 1.0, f12[PULLSAR]["dif"], f13[PULLSAR]["z_att"], f13[PULLSAR]["z_dif"])
    assert g13[PULLSAR]["att"] == pytest.approx(att, abs=1e-12)
    P.imposta_forza_manuale(P.ManualeRequest(squadra_id=PULLSAR, stagione=13, att=2.0))
    assert _forze(13)[PULLSAR]["provenienza"] == "manuale"
    att, _ = _passo(ris, 2.0, _forze(13)[PULLSAR]["dif"], f14[PULLSAR]["z_att"], f14[PULLSAR]["z_dif"])
    assert _forze(14)[PULLSAR]["att"] == pytest.approx(att, abs=1e-12)
    # null cancella il manuale (torna estratta); dif non toccato
    P.imposta_forza_manuale(P.ManualeRequest(squadra_id=PULLSAR, stagione=13, att=None))
    assert _forze(13)[PULLSAR]["provenienza"] == "estratta"
    assert _forze(13)[PULLSAR]["dif"] == pytest.approx(f13[PULLSAR]["dif"], abs=1e-12)
    _409(_crea, 12)                                                    # stimata: niente deriva
    _409(_crea, 16)                                                    # in ordine
    _409(P.imposta_forza_manuale, P.ManualeRequest(squadra_id=PULLSAR, stagione=15, att=0.1))   # non creata
    _409(P.imposta_forza_manuale, P.ManualeRequest(squadra_id=PULLSAR, stagione=13))           # niente da fare


# ── Blocco con rimedio ───────────────────────────────────────────────────────

def test_blocco_con_rimedio_esatto_e_azione_diretta(mondo):
    _crea(13)
    main.simula_stagione(main.SimulaStagioneRequest(stagione=13, max_turni=2))
    d = _409(P.cambia_cursore_deriva, P.CursoreDerivaRequest(stagione=13, cursore=2.0))
    assert "annulla la stagione 13, poi cambiare il cursore di deriva della stagione 13" in d["messaggio"]
    assert [r["corpo"] for r in d["rimedio"]] == [{"stagione": 13}]
    _409(P.estrai_di_nuovo, P.EstraiRequest(stagione=13))
    # una correzione a mano resta libera, con l'avviso
    out = P.imposta_forza_manuale(P.ManualeRequest(squadra_id=PULLSAR, stagione=13, dif=0.2))
    assert "partite simulate" in out["avviso"]
    # il rimedio si esegue così com'è, poi il cursore cambia
    for passo in d["rimedio"]:
        main.annulla_simulazione(main.AnnullaRequest(**passo["corpo"]))
    assert P.cambia_cursore_deriva(P.CursoreDerivaRequest(stagione=13, cursore=2.0))["deriva"]["cursore"] == 2.0


def test_rimedio_ordinato_su_piu_stagioni(mondo, monkeypatch):
    _crea(13)
    monkeypatch.setattr(db, "partite_simulate_da", lambda s: {13: 591, 14: 144})
    d = _409(P.cambia_cursore_deriva, P.CursoreDerivaRequest(stagione=13, cursore=0.5))
    assert "annulla la stagione 14, poi annulla la stagione 13" in d["messaggio"]
    assert [r["stagione"] for r in d["rimedio"]] == [14, 13]


# ── Motore: usa la deriva e la dichiara ──────────────────────────────────────

def test_il_motore_usa_le_forze_del_pannello(mondo):
    _crea(13, k=2.0)
    P.imposta_forza_manuale(P.ManualeRequest(squadra_id=PULLSAR, stagione=13, att=1.5))
    ctx = servizio.contesto_motore()
    f = ctx.forze(13)
    v = _forze(13)
    assert f.att[PULLSAR] == 1.5 and all(f.att[q] == pytest.approx(v[q]["att"]) for q in v)
    out = main.simula_stagione(main.SimulaStagioneRequest(stagione=13, max_turni=1))
    assert out["forze"]["estrazione"]["cursore"] == 2.0
    with mondo.connect() as c:
        cur = json.loads(c.execute(text("SELECT cursori FROM simulazioni ORDER BY id DESC")).scalar())
    assert cur["deriva"]["13"]["cursore"] == 2.0 and cur["deriva"]["13"]["estrazione_id"] is not None


def test_impostazioni_usate_dagli_endpoint(mondo):
    assert P.leggi_impostazioni()["salvate"] is False
    P.scrivi_impostazioni(P.ImpostazioniRequest(cursori={"scarto": 0.25, "eliminazioni": 0.0}))
    ctx = servizio.contesto_motore()
    assert ctx.cursori == {"conteggi": 1.0, "scarto": 0.25, "eliminazioni": 0.0}
    _409(P.scrivi_impostazioni, P.ImpostazioniRequest(cursori={"scarto": 1.5}))
    _409(P.scrivi_impostazioni, P.ImpostazioniRequest(cursori={"deriva": 1.0}))
    # la richiesta che li indica vince sulle impostazioni
    assert servizio.contesto_motore({"scarto": 1.0}).cursori["scarto"] == 1.0


# ── Postgres: migration 008 ──────────────────────────────────────────────────

@pytest.mark.skipif(os.getenv("SIM_TEST_PG") != "1", reason="richiede Postgres (SIM_TEST_PG=1)")
def test_migrazione_008_su_postgres():
    e = create_engine(os.environ["DATABASE_URL"])
    with e.connect() as c:
        tx = c.begin()
        c.execute(text("CREATE SCHEMA sim_der"))
        c.execute(text("SET LOCAL search_path TO sim_der"))
        for f in ("001_init.sql", "003_squadre.sql", "004_forze_squadra.sql", "005_stima_corrente.sql"):
            c.exec_driver_sql((MIGRAZIONI / f).read_text(encoding="utf-8"))
        for _ in range(2):                                             # idempotente
            c.exec_driver_sql((MIGRAZIONI / "008_deriva.sql").read_text(encoding="utf-8"))
        cols = {r[0] for r in c.execute(text("SELECT column_name FROM information_schema.columns WHERE "
                                             "table_schema = 'sim_der' AND table_name = 'forze_squadra'"))}
        assert {"z_att", "z_dif", "estrazione_id"} <= cols

        def rifiutata(sql, eccezione=IntegrityError):
            sp = c.begin_nested()
            with pytest.raises(eccezione):
                c.execute(text(sql))
            sp.rollback()

        rifiutata("INSERT INTO estrazioni_deriva (stagione, stagione_base, tentativo, seme, sigma, cursore) "
                  "VALUES (13, 12, 0, 0, 0.025, 3.5)")
        eid = c.execute(text("INSERT INTO estrazioni_deriva (stagione, stagione_base, tentativo, seme, sigma, "
                             "cursore) VALUES (13, 12, 0, 0, 0.025, 1) RETURNING id")).scalar()
        for k, k_l in ((-1, 1), (1, 3.5)):
            rifiutata(f"INSERT INTO deriva_stagioni (stagione, estrazione_id, cursore, z_livello, cursore_livello) "
                      f"VALUES (13, {eid}, {k}, 0.1, {k_l})")
        c.execute(text(f"INSERT INTO deriva_stagioni (stagione, estrazione_id, cursore, z_livello, cursore_livello) "
                       f"VALUES (13, {eid}, 1, 0.1, 1)"))
        rifiutata("INSERT INTO impostazioni_simulatore (id, cursori) VALUES (2, '{}')")
        rifiutata(f"UPDATE estrazioni_deriva SET cursore = 2 WHERE id = {eid}", InternalError)
        rifiutata(f"DELETE FROM estrazioni_deriva WHERE id = {eid}", InternalError)
        db._deriva_verificata.discard(e)
        db._ensure_forze_tables(c)                                     # a runtime: nessun effetto
        assert c.execute(text("SELECT COUNT(*) FROM pg_trigger WHERE tgname LIKE 'tr_estrazioni_deriva%' "
                              "AND tgrelid = 'sim_der.estrazioni_deriva'::regclass")).scalar() == 2
        tx.rollback()
    e.dispose()


# ── Livello dei gol e propagazione ───────────────────────────────────────────

def test_livello_ritorno_verso_la_media(mondo):
    ris = servizio.RisolutoreForze.da_db()
    lv = ris.livello
    assert lv["rho"] == servizio.RHO_LIVELLO
    # coerente per costruzione: deviazione stazionaria = τ osservato
    assert lv["sigma"] / math.sqrt(1 - lv["rho"] ** 2) == pytest.approx(lv["tau"])
    mu12 = P.leggi_forze_stagione(12)["livello"]["mu"]
    # senza estrazione: valore atteso del ritorno verso la media, dichiarato
    atteso = lv["mu_medio"] + lv["rho"] * (mu12 - lv["mu_medio"])
    assert P.leggi_forze_stagione(13)["livello"]["mu"] == pytest.approx(atteso)
    assert "ritorno verso la media" in P.leggi_forze_stagione(13)["forze_motore"]["nota"]
    _crea(13)
    info = P.leggi_forze_stagione(13)["livello"]
    assert info["mu"] == pytest.approx(atteso + lv["sigma"] * info["z"])
    d = db.leggi_deriva()[13]
    assert info["z"] == servizio.estrai_livello(d["seme"], 13, d["tentativo"])
    # il cursore del livello riscala lo stesso dado, indipendente da quello delle forze
    f13 = _forze(13)
    P.cambia_cursore_deriva(P.CursoreDerivaRequest(stagione=13, cursore_livello=3.0))
    assert P.leggi_forze_stagione(13)["livello"]["mu"] == pytest.approx(atteso + 3 * lv["sigma"] * info["z"])
    assert _forze(13) == f13
    # il motore usa lo stesso μ
    assert servizio.contesto_motore().forze(13).mu == pytest.approx(atteso + 3 * lv["sigma"] * info["z"])
    _409(P.cambia_cursore_deriva, P.CursoreDerivaRequest(stagione=13))
    # una nuova estrazione rifà anche il dado del livello
    z_prima = info["z"]
    P.estrai_di_nuovo(P.EstraiRequest(stagione=13))
    assert P.leggi_forze_stagione(13)["livello"]["z"] != z_prima


def test_avviso_di_propagazione(mondo):
    _crea(13)
    _crea(14)
    p12 = P.leggi_forze_stagione(12)["propagazione"]
    assert p12["stagioni"] == [13, 14] and "è stimata" in p12["messaggio"] and "13, 14" in p12["messaggio"]
    out = P.imposta_forza_manuale(P.ManualeRequest(squadra_id=PULLSAR, stagione=12, att=0.9))
    assert out["propagazione"]["stagioni"] == [13, 14]
    p10 = P.leggi_forze_stagione(10)["propagazione"]
    assert p10["stagioni"] == [] and "non ha effetto su nessuna simulazione" in p10["messaggio"]
    assert P.leggi_forze_stagione(14)["propagazione"]["stagioni"] == []
