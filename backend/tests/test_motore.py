"""Motore di simulazione (deliverable 3, spec 10.15): estrazioni, medie a λ
estremi, rilettura delle stringhe, riproducibilità, convenzione dei ritorni."""
import hashlib
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from src.simulazione.congiunta import GARA_SECCA, NESSUNO, RITORNO, STRUTTURA_SCELTA, Contesto, ModelloCongiunto
from src.simulazione.dati import carica_partite, contesti_supplementari, parse_risultato
from src.simulazione.dinamico import C_ROTAZIONE, FORMA_ROTAZIONE, PENALITA_SCELTA, ROTTURE_FORMATO, stima_dinamica
from src.simulazione.motore import (SUPPORTI, EsitoSimulato, ForzeStagione, Motore, PartitaDaSimulare, SerieRigori,
                                    estrai_celle, seme_partita, serie_possibile)
from src.squadre import RegistroSquadre

# Fedeltà 1 con η comune sul campione congelato (spec 10.14).
PARAMETRI = [-0.182, -0.571, -0.926, -2.203, -0.503, -0.656, -1.541, -2.637,
             -0.029, 0.170, 0.188, -0.382, 0.573, 0.224, -0.691, 0.528]
R_ET, KAPPA = 0.601, 0.299
MODELLO = ModelloCongiunto(STRUTTURA_SCELTA, np.array(PARAMETRI))
N = 100_000


def _chi2_z(osservati: np.ndarray, attesi: np.ndarray) -> float:
    """χ² con le celle di attesa < 5 accorpate in una, come z di Wilson–Hilferty."""
    o, a = osservati.ravel().astype(float), attesi.ravel()
    piccole = a < 5
    o = np.append(o[~piccole], o[piccole].sum())
    a = np.append(a[~piccole], a[piccole].sum())
    if a[-1] == 0:
        o, a = o[:-1], a[:-1]
    chi2 = float(((o - a) ** 2 / a).sum())
    k = len(a) - 1
    return ((chi2 / k) ** (1 / 3) - (1 - 2 / (9 * k))) / math.sqrt(2 / (9 * k))


@pytest.fixture(scope="module")
def serie(storico):
    return SerieRigori.dallo_storico(storico)


@pytest.fixture(scope="module")
def motore(serie):
    return Motore(MODELLO, R_ET, KAPPA, serie)


@pytest.fixture(scope="module")
def stima(storico):
    return stima_dinamica(storico, PENALITA_SCELTA, rotture=ROTTURE_FORMATO, c_rotazione=C_ROTAZIONE,
                          forma_rotazione=FORMA_ROTAZIONE)


# ── Rigori ───────────────────────────────────────────────────────────────────

def test_serie_di_rigori_valide(storico, serie):
    # 4-1: 3-0 dopo tre tiri a testa, poi B segna e A segna il quarto
    for v in [(3, 0), (3, 1), (3, 2), (4, 1), (4, 2), (4, 3), (5, 3), (5, 4), (6, 5), (9, 8), (1, 0), (2, 1)]:
        assert serie_possibile(*v) and serie_possibile(v[1], v[0])
    # 5-0 e 4-0 si sarebbero chiuse sul 3-0; 5-2 sul 4-2; a oltranza lo scarto è 1
    for v in [(5, 0), (4, 0), (6, 4), (5, 2), (7, 5), (2, 2)]:
        assert not serie_possibile(*v)
    assert serie.scartate == 0 and sum(n for _, n in serie.serie) == 100   # tutte le 100 serie sono possibili
    assert dict(serie.serie)[(4, 2)] == 22 and dict(serie.serie)[(9, 8)] == 3


# ── Estrazioni e medie ───────────────────────────────────────────────────────

@pytest.mark.parametrize("lc, lt, contesto", [
    (1.4, 1.2, Contesto.eliminazione(1, GARA_SECCA, 2)),
    (2.8, 0.7, Contesto.nessuno(1)),
    (1.6, 1.3, Contesto.eliminazione(1, RITORNO, 1, d=-1)),
])
def test_estrazioni_entro_l_errore_monte_carlo(motore, lc, lt, contesto):
    P = motore.tabella_90(lc, lt, contesto)
    rng = np.random.default_rng(20261117)
    x, y = estrai_celle(P, rng.random(N), rng.random(N))
    conteggi = np.zeros_like(P)
    np.add.at(conteggi, (x, y), 1)
    assert _chi2_z(conteggi, N * P) < 3.5
    # medie: E[x] = λ_c entro 4 errori standard Monte Carlo
    sd = math.sqrt(P.sum(1) @ (np.arange(len(P)) ** 2) - lc ** 2)
    assert abs(x.mean() - lc) < 4 * sd / math.sqrt(N)


def test_supplementari_entro_l_errore_monte_carlo(motore):
    T = motore.tabella_supplementari(1.5, 1.1)
    rng = np.random.default_rng(3)
    e, f = estrai_celle(T, rng.random(N), rng.random(N))
    conteggi = np.zeros_like(T)
    np.add.at(conteggi, (e, f), 1)
    assert _chi2_z(conteggi, N * T) < 3.5
    # celle in parità × κ_tie rispetto alle Poisson indipendenti
    nc, nt = R_ET * 1.5 / 3, R_ET * 1.1 / 3
    p00 = math.exp(-nc - nt) * KAPPA
    p10 = nc * math.exp(-nc - nt)
    assert T[0, 0] / T[1, 0] == pytest.approx(p00 / p10, rel=1e-12)


@pytest.mark.parametrize("lc, lt", [(13.0, 0.9), (25.0, 2.0), (0.02, 3.0), (40.0, 30.0)])
def test_medie_esatte_a_lambda_estremi(motore, lc, lt):
    """L'editor delle forze non ha limiti: le medie restano λ a qualunque valore."""
    P = motore.tabella_90(lc, lt, Contesto.eliminazione(1, GARA_SECCA, 0))
    Y = len(P)
    assert Y in SUPPORTI and P[-1].sum() + P[:, -1].sum() < 1e-14
    assert P.sum(1) @ np.arange(Y) == pytest.approx(lc, rel=1e-10)
    assert P.sum(0) @ np.arange(Y) == pytest.approx(lt, rel=1e-10)
    rng = np.random.default_rng(11)
    x, y = estrai_celle(P, rng.random(N), rng.random(N))
    for v, lam, marg in ((x, lc, P.sum(1)), (y, lt, P.sum(0))):
        sd = math.sqrt(marg @ (np.arange(Y) ** 2) - lam ** 2)
        assert abs(v.mean() - lam) < 4 * sd / math.sqrt(N)


def test_allargare_il_supporto_non_cambia_le_estrazioni():
    """x dalla marginale e poi y | x: le celle nuove stanno in coda."""
    lc, lt = np.array([1.7]), np.array([1.2])
    P16 = MODELLO.con_supporto(16).tabella(lc, lt)[0]
    P48 = MODELLO.con_supporto(48).tabella(lc, lt)[0]
    rng = np.random.default_rng(5)
    u1, u2 = rng.random(N), rng.random(N)
    a, b = estrai_celle(P16, u1, u2), estrai_celle(P48, u1, u2)
    assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])


# ── Notazione ────────────────────────────────────────────────────────────────

def test_notazione_forma_completa():
    assert EsitoSimulato((2, 1)).testo == "2-1"
    assert EsitoSimulato((1, 1), (1, 0)).testo == "2-1 [1-1]"
    assert EsitoSimulato((1, 1), (0, 0), (4, 3)).testo == "1-1 [1-1] (4-3)"      # anche senza gol nei supplementari
    assert EsitoSimulato((0, 1), (1, 1), (2, 4)).testo == "1-2 [0-1] (2-4)"      # ritorno: totale pari, non partita
    for e in (EsitoSimulato((1, 1), (0, 0), (4, 3)), EsitoSimulato((0, 1), (1, 1), (2, 4)), EsitoSimulato((1, 1), (1, 0))):
        r = parse_risultato(e.testo)
        assert r.finale == e.finale and r.novanta_scritto == e.novanta and r.rigori == e.rigori
        assert r.candidati_90() == [e.novanta]


# ── Medie dal modello della media ────────────────────────────────────────────

def test_forze_stagione_coincidono_con_la_stima(stima, storico):
    f12 = ForzeStagione.da_stima(stima, 12)
    for p in [p for p in storico.partite if p.stagione == 12]:
        q = f12.partita(12, p.competizione, p.giornata, p.casa, p.trasferta, p.neutro)
        assert (q.lc, q.lt) == pytest.approx(stima.medie_partita(p)[:2], rel=1e-13)
    # valori manuali: l'attacco di casa sposta solo λ_c
    p = next(p for p in storico.partite if p.stagione == 12 and not p.neutro)
    att = f12.att[p.casa]
    man = ForzeStagione.da_stima(stima, 12, {p.casa: (att + 0.5, None)})
    a = f12.medie(p.casa, p.trasferta, False, "galactic league", "Giornata 1")
    b = man.medie(p.casa, p.trasferta, False, "galactic league", "Giornata 1")
    assert b[0] == pytest.approx(a[0] * math.exp(0.5)) and b[1] == pytest.approx(a[1])


# ── Calendario dello storico ─────────────────────────────────────────────────

def _calendario(storico, stima, stagioni):
    forze = {s: ForzeStagione.da_stima(stima, s) for s in stagioni}
    return [(p, forze[p.stagione].partita(p.stagione, p.competizione, p.giornata, p.casa, p.trasferta, p.neutro))
            for p in storico.partite if p.stagione in stagioni]


def test_riproducibilita_partita_giornata_stagione(motore, storico, stima):
    cal = _calendario(storico, stima, [12])
    partite = [q for _, q in cal]
    tutta = motore.simula(partite, seme=42)
    assert tutta == motore.simula(list(reversed(partite)), seme=42)           # l'ordine non conta
    g = partite[100].giornata
    giornata = motore.simula([q for q in partite if q.giornata == g and q.competizione == partite[100].competizione], 42)
    assert all(tutta[k] == v for k, v in giornata.items())
    rit = next(q for q in partite if q.ritorno)
    sola = motore.simula([rit], 42, andate_giocate={rit.chiave_andata: tutta[rit.chiave_andata].finale})
    assert sola[rit.chiave] == tutta[rit.chiave]
    assert motore.simula(partite, seme=43) != tutta
    with pytest.raises(ValueError):
        motore.simula([rit], 42)                                              # ritorno senza andata
    with pytest.raises(ValueError):
        motore.simula([partite[0], partite[0]], 42)                           # duplicata


def test_semi_indipendenti_dal_processo():
    """Niente hash() di Python: lo stesso seme dà gli stessi uniformi in un
    processo con un altro PYTHONHASHSEED."""
    p = PartitaDaSimulare(13, "galactic cup", "Ottavi di Finale", 16, 4, 1.5, 1.2)
    qui = seme_partita(7, p).random(3).tolist()
    codice = ("import sys; sys.path.insert(0, '.');"
              "from src.simulazione.motore import PartitaDaSimulare, seme_partita;"
              "p = PartitaDaSimulare(13, 'galactic cup', 'Ottavi di Finale', 16, 4, 1.5, 1.2);"
              "print(seme_partita(7, p).random(3).tolist())")
    out = subprocess.run([sys.executable, "-c", codice], capture_output=True, text=True, check=True,
                         cwd=Path(__file__).resolve().parents[1], env={**os.environ, "PYTHONHASHSEED": "12345"})
    assert eval(out.stdout) == qui


def test_nessuna_collisione_dei_semi_nello_storico(storico):
    """Due partite con la stessa tupla di identificativi avrebbero sempre lo
    stesso risultato, a ogni seme, senza che altri test se ne accorgano: su
    tutto lo storico le tuple, il testo che va nell'hash e gli uniformi sono
    tutti distinti."""
    partite = [PartitaDaSimulare(p.stagione, p.competizione, p.giornata, p.casa, p.trasferta, 1.0, 1.0)
               for p in storico.partite]
    assert len(partite) == len(storico.partite) > 7000
    chiavi = [q.chiave for q in partite]
    doppie = {k for k in chiavi if chiavi.count(k) > 1} if len(set(chiavi)) < len(chiavi) else set()
    assert not doppie, f"tuple di identificativi ripetute: {sorted(doppie)[:5]}"
    # il separatore dell'hash non compare nei campi testuali: l'unione è iniettiva
    assert not any("\x1f" in q.competizione or "\x1f" in q.giornata for q in partite)
    for seme in (0, 7):
        u = {tuple(seme_partita(seme, q).random(6).tolist()) for q in partite}
        assert len(u) == len(partite)
    # (partita, tentativo), spec 10.16: tentativi 0-3 di tutte le partite, tutti distinti
    con_tentativi = [PartitaDaSimulare(**{**q.__dict__, "tentativo": t}) for q in partite for t in range(4)]
    u = {tuple(seme_partita(0, q).random(6).tolist()) for q in con_tentativi}
    assert len(u) == len(con_tentativi)
    # il tentativo 0 è la derivazione originale (risultati già scritti restano riproducibili)
    p0 = partite[0]
    testo = "\x1f".join([str(p0.stagione), p0.competizione, p0.giornata, str(p0.casa), str(p0.trasferta)])
    parole = np.frombuffer(hashlib.sha256(testo.encode("utf-8")).digest(), dtype="<u4")
    originale = np.random.Generator(np.random.PCG64(np.random.SeedSequence([0, *map(int, parole)])))
    assert seme_partita(0, p0).random(6).tolist() == originale.random(6).tolist()
    with pytest.raises(ValueError):
        seme_partita(0, PartitaDaSimulare(**{**p0.__dict__, "tentativo": -1}))


def test_convenzione_dei_ritorni_sulle_stringhe_vere(motore, storico, stima):
    """Ritorni e gare secche dello storico rigenerati con lo stesso contesto
    (andata reale): le stringhe si rileggono con la convenzione dello storico."""
    reg = RegistroSquadre.da_file()
    cal = _calendario(storico, stima, [10, 11, 12])
    ctx = contesti_supplementari(storico)
    reali = {(p.stagione, p.competizione, p.giornata, p.casa, p.trasferta): p for p, _ in cal}
    ko = [(p, q) for p, q in cal if ctx[p.indice] is not None]
    visti = {"supplementari": 0, "rigori": 0}
    for seme in range(15):
        for p, q in ko:
            andata = None
            if q.ritorno:
                andata = reali[q.chiave_andata].risultato.finale
            es = motore.simula_partita(q, seme, andata)
            r = parse_risultato(es.testo)
            assert r.finale == es.finale and r.rigori == es.rigori
            d = ctx[p.indice]                                                   # stessa regola dello storico
            if es.supplementari is not None:
                visti["supplementari"] += 1
                visti["rigori"] += es.rigori is not None
                assert r.candidati_90() == [es.novanta] and es.novanta[0] - es.novanta[1] == d
                assert (es.rigori is None) == (es.supplementari[0] != es.supplementari[1])
            else:
                assert es.novanta[0] - es.novanta[1] != d and r.caso.value == "regolamentare"
            # chi passa: dal totale scritto (gol dei supplementari inclusi), poi i rigori
            a, b = r.finale
            u, v = andata if andata else (0, 0)
            tot_casa, tot_trasf = a + v, b + u
            atteso = (p.casa if tot_casa > tot_trasf else p.trasferta if tot_casa < tot_trasf
                      else (p.casa if r.rigori[0] > r.rigori[1] else p.trasferta))
            assert es.passa == atteso
            # la riga generata si rilegge come lo storico (campo, squadre, contesto)
            riga = {"stagione": p.stagione, "Competizione": p.competizione, "giornata": p.giornata,
                    "squadra_casa": reg.nome_di(p.casa), "squadra_trasferta": reg.nome_di(p.trasferta),
                    "campo": "Neutro" if p.neutro else reg.nome_di(p.casa), "risultato": es.testo,
                    "origine": "motore"}
            assert carica_partite([dict(riga, origine="manuale")], reg).partite[0].risultato == r
    assert visti["supplementari"] > 100 and visti["rigori"] > 30


def test_partite_del_motore_escluse_dalla_lettura(storico):
    reg = RegistroSquadre.da_file()
    riga = {"stagione": 13, "Competizione": "galactic cup", "giornata": "Turno 1", "squadra_casa": reg.nome_di(16),
            "squadra_trasferta": reg.nome_di(4), "campo": reg.nome_di(16), "risultato": "2-1"}
    st = carica_partite([dict(riga, origine="motore"), dict(riga, origine="simulata_corretta"),
                         dict(riga, origine="manuale")], reg)
    assert len(st.partite) == 1 and st.escluse_non_manuali == 2
    assert st.impronta == carica_partite([dict(riga, origine="manuale")], reg).impronta


try:
    import fastapi  # noqa: F401
    _CON_FASTAPI = True
except ImportError:
    _CON_FASTAPI = False


@pytest.mark.skipif(not _CON_FASTAPI, reason="richiede fastapi (immagine del backend)")
def test_rilettura_con_le_funzioni_dell_app(motore, storico, stima):
    """Vincitore di partita e di sfida come li calcola l'app, dalle stringhe del motore."""
    import pandas as pd
    from src.main import _aggregato_vincitore, _winner_of_match, _winners_by_ordine
    reg = RegistroSquadre.da_file()
    cal = _calendario(storico, stima, [12])
    partite = [q for _, q in cal]
    per_chiave = {q.chiave: p for p, q in cal}
    for seme in range(10):
        es = motore.simula(partite, seme)
        righe = []
        for q in partite:
            p = per_chiave[q.chiave]
            righe.append({"giornata": q.giornata, "squadra_casa": reg.nome_di(q.casa),
                          "squadra_trasferta": reg.nome_di(q.trasferta), "risultato": es[q.chiave].testo,
                          "ordine": p.ordine, "Competizione": q.competizione})
        df = pd.DataFrame(righe)
        for q, riga in zip(partite, righe):
            e = es[q.chiave]
            if q.ritorno:
                a = df[(df.giornata == q.chiave_andata[2]) & (df.squadra_casa == reg.nome_di(q.trasferta))
                       & (df.squadra_trasferta == reg.nome_di(q.casa))].iloc[0]
                assert _aggregato_vincitore(a, riga) == reg.nome_di(e.passa)
            elif e.passa is not None:
                assert _winner_of_match(riga) == reg.nome_di(e.passa)
        ritorni = [q for q in partite if q.ritorno]
        g_rit = ritorni[0].giornata
        sub = df[df.Competizione == ritorni[0].competizione]
        vincitori = _winners_by_ordine(sub, g_rit.replace("Ritorno", "Andata"), g_rit)
        attesi = {per_chiave[q.chiave].ordine: reg.nome_di(es[q.chiave].passa)
                  for q in ritorni if q.giornata == g_rit and q.competizione == ritorni[0].competizione}
        assert vincitori == attesi
