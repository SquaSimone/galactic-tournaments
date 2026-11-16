"""Passo 3: distribuzione congiunta al 90' (conteggi per lato + scarto con segno) e supplementari."""
import json
import math
from types import SimpleNamespace

import numpy as np
import pytest

from src.simulazione.congiunta import (GARA_SECCA, NESSUNO, RITORNO, Contesto, FedeltaPiena, ModelloCongiunto,
                                       STRUTTURA_SCELTA, TermineContesto, Osservazioni, Struttura, classi_pannello,
                                       frequenze_previste, indicatori_eliminazione, log_p_supplementari,
                                       osservazioni, p_rigori_dati_supplementari, pesi_stagioni,
                                       stagioni_effettive, stima_fedelta_piena, stima_forma, verosimiglianza)
from src.simulazione.dinamico import C_ROTAZIONE, FORMA_ROTAZIONE, PENALITA_SCELTA, ROTTURE_FORMATO, stima_dinamica
from src.simulazione.dati import profondita_turno
from src.simulazione.distribuzione import Forma

VERO = np.array([-0.2, -0.55, -0.9, -2.2, -0.5, -0.65, -1.5, -2.6, -0.1, 0.1, 0.1, -0.45, 0.5, 0.15, -0.75])
Y = 14


def _poisson_tabella(lc, lt, Y):
    y = np.arange(Y)
    lg = np.array([math.lgamma(k + 1) for k in y])
    pc = np.exp(y[None, :] * np.log(lc)[:, None] - lc[:, None] - lg)
    pt = np.exp(y[None, :] * np.log(lt)[:, None] - lt[:, None] - lg)
    t = pc[:, :, None] * pt[:, None, :]
    return t / t.sum(axis=(1, 2), keepdims=True)


def _simula(mod, lc, lt, rng):
    P = mod.inverti(lc, lt)[0]
    return (rng.random((len(lc), 1)) > np.cumsum(P, axis=1)).sum(axis=1)


def _osservazioni_simulate(cel, lc, lt, stagione, Y):
    n = len(cel)
    z = np.zeros(n, int)
    return Osservazioni(lc, lt, stagione, cel, np.arange(n), np.zeros(n, bool), z, z, Y)


@pytest.fixture(scope="module")
def simulati():
    rng = np.random.default_rng(7)
    n = 4500
    lc, lt = rng.uniform(0.6, 3.5, n), rng.uniform(0.4, 2.8, n)
    stagione = np.repeat(np.arange(1, 10), n // 9)
    mod = ModelloCongiunto(Struttura(Y=Y), VERO)
    cel = _simula(mod, lc, lt, rng)
    return _osservazioni_simulate(cel, lc, lt, stagione, Y)


@pytest.fixture(scope="module")
def stime_simulate(simulati):
    s = Struttura(Y=Y)
    piatta = stima_forma(s, simulati)
    w = pesi_stagioni(simulati.stagione, 10, 2.0)
    pesata = stima_forma(s, simulati, w, piatta.modello.parametri)
    return piatta, pesata


def test_struttura_scelta():
    s = STRUTTURA_SCELTA
    assert (s.K, s.M, s.segno, s.lati) == (5, 4, True, True)
    assert s.n_forma == 15 and s.p == 16 and len(s.nomi()) == 16
    assert s.contesto == (TermineContesto("eliminazioni", (GARA_SECCA, RITORNO), (0, 1, 2), (0,)),)
    assert Struttura().p == 15                                   # forma comune senza contesto
    # γ_0 = γ_1 = 0 su ciascun lato: nessuna colonna dei conteggi tocca 0 e 1 gol
    F = s.BF.reshape(s.Y, s.Y, -1)
    assert np.all(F[:2, :, :4] == 0) and np.all(F[:, :2, 4:] == 0)


@pytest.mark.parametrize("extra, assorbito", [
    (lambda s: 0.37 + 0 * s.X, True),                         # livello
    (lambda s: 0.3 + 0.25 * s.X, True),                       # affine sul lato casa
    (lambda s: -0.2 + 0.4 * s.Z, True),                       # affine sul lato trasferta
    (lambda s: 0.2 * (s.X - s.Z), True),                      # lineare nello scarto con segno
    (lambda s: 0.2 * np.abs(s.X - s.Z), False),               # scarto assoluto: identificato
    (lambda s: 0.02 * s.X ** 2, False),                       # non affine: identificato
], ids=["livello", "affine casa", "affine trasferta", "c·d", "|d|", "x²"])
def test_ancoraggio(extra, assorbito):
    lc, lt = np.linspace(0.5, 4.0, 40), np.linspace(2.5, 0.6, 40)
    mod = ModelloCongiunto(Struttura(), VERO)
    P0 = mod.inverti(lc, lt)[0]
    s = Struttura()
    s.__dict__["base0"] = s.base0 + extra(s)                  # sposta solo la parte fissa della log-pmf
    P1 = ModelloCongiunto(s, VERO).inverti(lc, lt)[0]
    d = np.abs(P1 - P0).max()
    assert (d < 1e-10) if assorbito else (d > 1e-3)


def test_medie_esatte_e_normalizzazione():
    rng = np.random.default_rng(3)
    lc = np.concatenate([np.geomspace(0.2, 5.8, 60), rng.uniform(0.3, 5.5, 60)])
    lt = np.concatenate([np.geomspace(5.8, 0.2, 60), rng.uniform(0.3, 5.5, 60)])
    for par in (VERO, 1.5 * VERO, np.zeros(15)):
        T = ModelloCongiunto(Struttura(Y=20), par).tabella(lc, lt)
        y = np.arange(20)
        assert np.allclose(T.sum(axis=(1, 2)), 1, atol=1e-12)
        assert np.allclose(T.sum(2) @ y, lc, atol=1e-10) and np.allclose(T.sum(1) @ y, lt, atol=1e-10)


def test_cursori():
    lc, lt = np.linspace(0.5, 3.5, 25), np.linspace(2.0, 0.7, 25)
    # supporto 30: il troncamento è trascurabile (a 16 l'inversione tiene le medie
    # esatte sul supporto troncato e si scosta dalla Poisson di ~1e-9)
    mod = ModelloCongiunto(Struttura(Y=30), VERO)
    assert np.allclose(mod.con_cursori(0, 0).tabella(lc, lt), _poisson_tabella(lc, lt, 30), atol=1e-12)
    assert np.allclose(mod.con_cursori(1, 1).parametri, VERO)
    # senza scarto le due squadre sono indipendenti con le marginali 1-D della Poisson pesata
    T = mod.con_cursori(1, 0).tabella(lc, lt)
    fc, ft = Forma.pesata(5).famiglia(VERO[:4]), Forma.pesata(5).famiglia(VERO[4:8])
    atteso = np.exp(fc.logpmf_tabella(lc))[:, :30, None] * np.exp(ft.logpmf_tabella(lt))[:, None, :30]
    assert np.allclose(T, atteso, atol=1e-12)
    # a metà strada le medie restano esatte
    Tm = mod.con_cursori(0.5, 0.5).tabella(lc, lt)
    assert np.allclose(Tm.sum(2) @ np.arange(30), lc, atol=1e-10)
    with pytest.raises(ValueError):
        mod.con_cursori(1.2, 0)


def test_gradiente_analitico_con_censurate_offset_e_pesi(simulati):
    """Censura come nelle partite ai rigori: candidati (a − j, b − j)."""
    o = simulati.sotto(np.arange(simulati.n) < 1500)
    cel, own, sup = [], [], []
    for i, c in enumerate(o.cella):
        x, y = divmod(int(c), Y)
        cand = [(x - j, y - j) for j in range(min(x, y) + 1)] if i % 7 == 0 else [(x, y)]
        for a, b in cand:
            cel.append(a * Y + b); own.append(i); sup.append(i % 7 == 0)
    cel, own, sup = np.array(cel), np.array(own), np.array(sup)
    oc = Osservazioni(o.lc, o.lt, o.stagione, cel, own, sup, np.zeros_like(cel), np.zeros_like(cel), Y,
                      np.where(sup, -0.3 * (np.arange(len(cel)) % 3), 0.0))   # offset come log p_sup
    w = pesi_stagioni(oc.stagione, 10, 2.0)
    d0 = 0.7 * VERO
    s = Struttura(Y=Y)
    _, g = verosimiglianza(ModelloCongiunto(s, d0), oc, w)
    h = 1e-6
    fd = [(verosimiglianza(ModelloCongiunto(s, d0 + h * e), oc, w, gradiente=False)[0]
           - verosimiglianza(ModelloCongiunto(s, d0 - h * e), oc, w, gradiente=False)[0]) / (2 * h) for e in np.eye(15)]
    assert np.allclose(g, fd, rtol=1e-5, atol=1e-4)


def test_stima_recupera_i_parametri(stime_simulate):
    piatta, _ = stime_simulate
    se = np.sqrt(np.diag(piatta.cov))
    assert np.abs((piatta.modello.parametri - VERO) / se).max() < 4
    assert piatta.iterazioni < 15


def test_sandwich(stime_simulate, simulati):
    """Pesi uniformi e modello giusto: sandwich ≈ hessiana. Pesi sulle stagioni:
    il sandwich si allarga circa come √(stagioni / stagioni effettive)."""
    piatta, pesata = stime_simulate
    r0 = np.sqrt(np.diag(piatta.cov) / np.diag(piatta.cov_hessiana))
    assert 0.85 < np.median(r0) < 1.15
    w = pesi_stagioni(simulati.stagione, 10, 2.0)
    atteso = math.sqrt(9 / stagioni_effettive(simulati.stagione, w))
    r1 = np.sqrt(np.diag(pesata.cov) / np.diag(pesata.cov_hessiana))
    assert abs(np.median(r1) / atteso - 1) < 0.15


def test_pesi_stagioni():
    s = np.repeat(np.arange(1, 13), 10)
    w = pesi_stagioni(s, 13, 2.0)
    assert np.isclose(w.mean(), 1)
    assert np.isclose(w[s == 10][0] / w[s == 12][0], 0.5)
    assert abs(stagioni_effettive(s, w) - 5.65) < 0.01         # stagioni di uguale numerosità
    assert np.all(pesi_stagioni(s, 11, 2.0)[s >= 11] == 0)


def test_supplementari_normalizzati_e_parita():
    lc, lt = np.array([0.8, 1.6, 2.9]), np.array([1.1, 0.7, 2.2])
    e, f = np.meshgrid(np.arange(20), np.arange(20), indexing="ij")
    for kappa in (0.3, 1.0, 2.0):
        lp = np.stack([log_p_supplementari(e.ravel(), f.ravel(), np.full(400, a), np.full(400, b), 0.6, kappa)
                       for a, b in zip(lc, lt)])
        p = np.exp(lp)
        assert np.allclose(p.sum(1), 1, atol=1e-12)
        if kappa == 1.0:
            pt = np.exp(log_p_supplementari(e.ravel(), f.ravel(), np.full(400, 1.6), np.full(400, 0.7), 0.6, 1.0))
            assert np.isclose(pt[(e == f).ravel()].sum(), p[1][(e == f).ravel()].sum())


def test_osservazioni_dello_storico(storico):
    medie = [(1.5, 1.2)] * len(storico.partite)
    o = osservazioni(storico.partite, medie)
    assert o.n == len(storico.partite)
    n_cand = np.bincount(o.proprietario)
    assert list(n_cand) == [len(p.risultato.candidati_90()) for p in storico.partite]
    assert (o.inc_c >= 0).all() and (o.inc_t >= 0).all()
    rigori = np.array([p.risultato.rigori is not None for p in storico.partite])
    k = rigori[o.proprietario]
    assert np.all(o.inc_c[k] == o.inc_t[k])                    # ai rigori i supplementari sono in parità
    assert (~o.esatte).sum() == 88 and o.con_supplementari.sum() == 304


@pytest.fixture(scope="module")
def fedelta(storico):
    e = stima_dinamica(storico, PENALITA_SCELTA, rotture=ROTTURE_FORMATO, c_rotazione=C_ROTAZIONE,
                       forma_rotazione=FORMA_ROTAZIONE)
    return stima_fedelta_piena(osservazioni(storico.partite, [e.medie_partita(p)[:2] for p in storico.partite],
                                            contesto=Contesto.dallo_storico(storico)))


def test_fedelta_piena_sullo_storico(fedelta):
    """Valori della scelta documentata in spec 10.14 (stima del 16/11/2026, con η comune)."""
    assert fedelta.bersaglio == 13 and fedelta.h == 2.0
    assert abs(fedelta.stagioni_effettive - 5.66) < 0.01
    nomi = fedelta.modello.struttura.nomi()
    par, C = fedelta.modello.parametri, fedelta.forma.cov
    i, j = nomi.index("psi_-2"), nomi.index("psi_+2")
    v = np.zeros(16); v[i], v[j] = 1, -1
    assert (par[i] - par[j]) / math.sqrt(v @ C @ v) > 2.5      # 2 di scarto in trasferta: z 2,8 (sandwich)
    assert abs(par[i] - 0.573) < 0.01 and abs(par[j] - 0.170) < 0.01
    assert abs(fedelta.modello.eta[0] - 0.528) < 0.01 and fedelta.modello.eta[0] / math.sqrt(C[-1, -1]) > 4
    assert abs(fedelta.r_et - 0.601) < 0.01 and abs(fedelta.kappa_tie - 0.299) < 0.01
    se_s, se_h = np.sqrt(np.diag(C)), np.sqrt(np.diag(fedelta.forma.cov_hessiana))
    assert 1.3 < np.median(se_s / se_h) < 1.6                   # √(12 / 5,66) ≈ 1,46


def test_fedelta_piena_dal_dizionario(fedelta):
    d = fedelta.to_dict()
    m = FedeltaPiena.modello_da_dict(d)
    lc, lt = np.array([1.9, 0.8]), np.array([1.1, 2.4])
    assert np.allclose(m.tabella(lc, lt), fedelta.modello.tabella(lc, lt))
    assert d["supplementari"]["r"] == fedelta.r_et and len(d["cov_sandwich"]) == 16
    d["nomi"] = d["nomi"][::-1]
    with pytest.raises(ValueError):
        FedeltaPiena.modello_da_dict(d)


# ── Quantità osservabili del pannello ────────────────────────────────────────

def test_frequenze_previste_con_errore_delta():
    """La derivata analitica a medie fissate coincide con le differenze finite,
    e l'errore delta è √(J C Jᵀ)."""
    m = ModelloCongiunto(Struttura(Y=Y), VERO)
    rng = np.random.default_rng(3)
    lc, lt = rng.uniform(0.7, 3.0, 40), rng.uniform(0.5, 2.5, 40)
    cl = classi_pannello(Y)
    assert set(cl) >= {"pareggio", "1-0", "3-1", "scarto 2", "squadra con >= 7 gol"}
    assert np.array_equal(cl["vittoria casa"] | cl["pareggio"] | cl["vittoria trasferta"], np.ones(Y * Y, bool))
    A = rng.normal(size=(15, 15))
    cov = 1e-3 * A @ A.T
    f = frequenze_previste(m, lc, lt, cl, cov)
    assert abs(f["vittoria casa"][0] + f["pareggio"][0] + f["vittoria trasferta"][0] - 1) < 1e-12
    h = 1e-5
    for k in ("pareggio", "3-1", "scarto 2"):
        J = np.array([(frequenze_previste(ModelloCongiunto(m.struttura, VERO + h * e), lc, lt, {k: cl[k]})[k][0]
                       - frequenze_previste(ModelloCongiunto(m.struttura, VERO - h * e), lc, lt, {k: cl[k]})[k][0])
                      / (2 * h) for e in np.eye(15)])
        assert f[k][1] == pytest.approx(math.sqrt(J @ cov @ J), rel=1e-5)
    assert frequenze_previste(m, lc, lt, cl)["1-0"][1] is None


def test_indicatori_eliminazione():
    m = ModelloCongiunto(Struttura(Y=Y), VERO)
    lc, lt = np.array([1.8, 1.2, 2.6]), np.array([1.1, 1.4, 0.6])
    P = m.tabella(lc, lt)
    x, y = np.meshgrid(np.arange(Y), np.arange(Y), indexing="ij")
    # gara secca: parità al 90'; ritorno con andata nota: x − y = d
    d = np.array([0, 1, -2])
    ind = indicatori_eliminazione(m, 0.6, 0.3, lc, lt, Contesto.eliminazione(3, d=d))
    atteso = np.array([P[i][(x - y) == d[i]].sum() for i in range(3)])
    assert np.allclose(ind["p_supplementari"], atteso, atol=1e-14)
    # P(rigori | supplementari) coerente con la distribuzione degli incrementi
    e, f = np.meshgrid(np.arange(25), np.arange(25), indexing="ij")
    for a, b in zip(lc, lt):
        lp = log_p_supplementari(e.ravel(), f.ravel(), np.full(625, a), np.full(625, b), 0.6, 0.3)
        assert np.exp(lp)[(e == f).ravel()].sum() == pytest.approx(p_rigori_dati_supplementari([a], [b], 0.6, 0.3)[0])
    assert np.allclose(ind["p_rigori"], atteso * p_rigori_dati_supplementari(lc, lt, 0.6, 0.3))
    # ritorno con andata da simulare: Σ_k P_and(k) P_rit(k)
    la, lb = np.array([1.0, 2.0, 1.5]), np.array([1.3, 0.9, 1.5])
    Pa = m.tabella(la, lb)
    conv = np.array([sum(Pa[i][(x - y) == k].sum() * P[i][(x - y) == k].sum() for k in range(-Y + 1, Y))
                     for i in range(3)])
    assert np.allclose(indicatori_eliminazione(m, 0.6, 0.3, lc, lt, Contesto.eliminazione(3, RITORNO), andata=(la, lb))["p_supplementari"], conv)
    # cursori: r e κ fissi, cambia solo la probabilità di arrivarci
    i0 = indicatori_eliminazione(m.con_cursori(0, 0), 0.6, 0.3, lc, lt, Contesto.eliminazione(3, d=d))
    assert np.allclose(i0["p_rigori"] / i0["p_supplementari"], ind["p_rigori"] / ind["p_supplementari"])


# ── Contesto del turno: η sulle celle che mandano ai supplementari ───────────

TERMINI = (TermineContesto("gara_secca", tipi=(GARA_SECCA,)), TermineContesto("ritorno", tipi=(RITORNO,)),
           TermineContesto("scarto_1", offset=(-1, 1)))
ETA = np.array([0.35, 0.6, -0.2])


def _contesto_casuale(n, rng):
    tipo = rng.choice([NESSUNO, GARA_SECCA, RITORNO], n, p=[0.5, 0.3, 0.2])
    return Contesto(tipo, np.where(tipo > 0, rng.integers(0, 3, n), -1),
                    np.where(tipo == RITORNO, rng.integers(-2, 3, n), 0))


def _simula_ctx(mod, lc, lt, ctx, rng):
    P = mod.inverti(lc, lt, ctx)[0]
    return (rng.random((len(lc), 1)) > np.cumsum(P, axis=1)).sum(axis=1)


def test_profondita_e_contesto_dello_storico(storico):
    assert profondita_turno("galactic cup", "Turno 3") == 0
    assert profondita_turno("galactic league", "Play Off - Ritorno 1") == 0
    assert profondita_turno("Kings League", "Playout Lega A - Finali") == 0
    assert profondita_turno("galactic champions cup", "Fase 2 - Ottavi di Finale") == 1
    assert profondita_turno("galactic league", "Quarti League - Andata") == 2
    assert profondita_turno("Kings League", "Final Four - Semifinali") == 2
    c = Contesto.dallo_storico(storico)
    assert c.n == len(storico.partite)
    for tipo, attesi in ((GARA_SECCA, [303, 212, 276]), (RITORNO, [96, 96, 144])):
        assert [int(((c.tipo == tipo) & (c.livello == l)).sum()) for l in range(3)] == attesi
    andate = np.array(["Andata" in p.giornata for p in storico.partite])
    assert np.all(c.tipo[andate] == NESSUNO) and np.all(c.livello[andate] >= 0)
    assert np.all(c.livello[(c.tipo == NESSUNO) & ~andate] == -1) and np.all(c.d[c.tipo != RITORNO] == 0)
    # nelle partite con supplementari lo scarto al 90' (anche censurato) è d
    for p, d, t in zip(storico.partite, c.d, c.tipo):
        if p.risultato.supplementari_giocati:
            assert t > 0 and {a - b for a, b in p.risultato.candidati_90()} == {d}


def test_eta_agisce_solo_sui_membri_a_medie_esatte():
    rng = np.random.default_rng(5)
    n = 60
    lc, lt = rng.uniform(0.6, 3.0, n), rng.uniform(0.5, 2.5, n)
    ctx = _contesto_casuale(n, rng)
    s = Struttura(Y=20, contesto=TERMINI)
    m = ModelloCongiunto(s, np.concatenate([VERO, ETA]))
    senza = ModelloCongiunto(Struttura(Y=20), VERO)
    T, T0 = m.tabella(lc, lt, ctx), senza.tabella(lc, lt)
    fuori = ctx.tipo == NESSUNO
    assert np.allclose(T[fuori], T0[fuori], atol=1e-14)
    assert np.allclose(T.sum(2) @ np.arange(20), lc, atol=1e-10)
    assert np.allclose(T.sum(1) @ np.arange(20), lt, atol=1e-10)
    x, y = np.meshgrid(np.arange(20), np.arange(20), indexing="ij")
    p_d = np.array([T[i][(x - y) == ctx.d[i]].sum() for i in range(n)])
    p0_d = np.array([T0[i][(x - y) == ctx.d[i]].sum() for i in range(n)])
    assert np.all(p_d[~fuori] > p0_d[~fuori])          # η > 0 su d: più partite ai supplementari
    # cursore delle eliminazioni a 0: come senza termini; senza contesto η non agisce
    assert np.allclose(m.con_cursori(1, 1, 0).tabella(lc, lt, ctx), T0, atol=1e-14)
    assert np.allclose(m.tabella(lc, lt), T0, atol=1e-14)


def test_gradiente_analitico_con_contesto(simulati):
    rng = np.random.default_rng(11)
    o = simulati.sotto(np.arange(simulati.n) < 1200)
    ctx = _contesto_casuale(o.n, rng)
    oc = Osservazioni(o.lc, o.lt, o.stagione, o.cella, o.proprietario, o.supplementari, o.inc_c, o.inc_t, Y,
                      None, ctx)
    s = Struttura(Y=Y, contesto=TERMINI)
    d0 = np.concatenate([0.7 * VERO, ETA])
    w = pesi_stagioni(oc.stagione, 10, 2.0)
    _, g = verosimiglianza(ModelloCongiunto(s, d0), oc, w)
    h = 1e-6
    fd = [(verosimiglianza(ModelloCongiunto(s, d0 + h * e), oc, w, gradiente=False)[0]
           - verosimiglianza(ModelloCongiunto(s, d0 - h * e), oc, w, gradiente=False)[0]) / (2 * h) for e in np.eye(s.p)]
    assert np.allclose(g, fd, rtol=1e-5, atol=1e-4)
    assert oc.sotto(np.arange(oc.n) < 10).contesto.n == 10


def test_stima_recupera_eta():
    rng = np.random.default_rng(2)
    n = 3000
    lc, lt = rng.uniform(0.6, 3.2, n), rng.uniform(0.5, 2.6, n)
    pari = np.arange(n) % 2 == 0
    ctx = Contesto(np.where(pari, GARA_SECCA, RITORNO), rng.integers(0, 3, n), np.where(pari, 0, rng.integers(-2, 3, n)))
    s = Struttura(Y=Y, contesto=TERMINI[:2])
    vero = np.concatenate([VERO, ETA[:2]])
    cel = _simula_ctx(ModelloCongiunto(s, vero), lc, lt, ctx, rng)
    o = Osservazioni(lc, lt, np.ones(n, int), cel, np.arange(n), np.zeros(n, bool), np.zeros(n, int),
                     np.zeros(n, int), Y, None, ctx)
    f = stima_forma(s, o, parametri0=vero)
    z = (f.modello.eta - ETA[:2]) / np.sqrt(np.diag(f.cov))[s.n_forma:]
    assert np.all(np.abs(z) < 4)


def test_dizionario_con_contesto_e_versione_precedente():
    s = Struttura(contesto=TERMINI[:2])
    m = ModelloCongiunto(s, np.concatenate([VERO, ETA[:2]]))
    forma = SimpleNamespace(modello=m, cov=np.eye(s.p), loglik=0.0, iterazioni=1)
    d = FedeltaPiena(forma, 0.6, 0.3, np.eye(2), 2.0, 13, 5.66, 100, 1).to_dict()
    assert d["versione"] == "congiunta-2" and d["nomi"][-2:] == ["eta_gara_secca", "eta_ritorno"]
    m2 = FedeltaPiena.modello_da_dict(json.loads(json.dumps(d)))
    assert m2.struttura == s and np.array_equal(m2.parametri, m.parametri)
    # congiunta-1 (stima 3): struttura senza la chiave "contesto"
    vecchio = dict(d, struttura={k: v for k, v in d["struttura"].items() if k != "contesto"},
                   nomi=d["nomi"][:-2], parametri=d["parametri"][:-2])
    assert FedeltaPiena.modello_da_dict(vecchio).struttura.contesto == ()


def test_frequenze_e_indicatori_con_contesto():
    rng = np.random.default_rng(4)
    n = 30
    lc, lt = rng.uniform(0.7, 3.0, n), rng.uniform(0.5, 2.5, n)
    ctx = _contesto_casuale(n, rng)
    s = Struttura(Y=Y, contesto=TERMINI)
    par = np.concatenate([VERO, ETA])
    m = ModelloCongiunto(s, par)
    A = rng.normal(size=(s.p, s.p))
    cov = 1e-3 * A @ A.T
    cl = {"pareggio": classi_pannello(Y)["pareggio"]}
    f = frequenze_previste(m, lc, lt, cl, cov, ctx)["pareggio"]
    h = 1e-5
    J = np.array([(frequenze_previste(ModelloCongiunto(s, par + h * e), lc, lt, cl, contesto=ctx)["pareggio"][0]
                   - frequenze_previste(ModelloCongiunto(s, par - h * e), lc, lt, cl, contesto=ctx)["pareggio"][0])
                  / (2 * h) for e in np.eye(s.p)])
    assert f[1] == pytest.approx(math.sqrt(J @ cov @ J), rel=1e-5)
    # ritorno con andata da simulare: la distribuzione del ritorno dipende da k = x_and − y_and
    rit = Contesto.eliminazione(n, RITORNO, livello=1)
    la, lb = rng.uniform(0.7, 2.5, n), rng.uniform(0.7, 2.5, n)
    x, y = np.meshgrid(np.arange(Y), np.arange(Y), indexing="ij")
    Pa = m.tabella(la, lb)
    atteso = np.zeros(n)
    for k in range(-Y + 1, Y):
        Pr = m.tabella(lc, lt, Contesto.eliminazione(n, RITORNO, livello=1, d=k))
        atteso += np.array([Pa[i][(x - y) == k].sum() * Pr[i][(x - y) == k].sum() for i in range(n)])
    ind = indicatori_eliminazione(m, 0.6, 0.3, lc, lt, rit, andata=(la, lb))
    assert np.allclose(ind["p_supplementari"], atteso, atol=1e-13)
    spento = indicatori_eliminazione(m.con_cursori(1, 1, 0), 0.6, 0.3, lc, lt, rit, andata=(la, lb))
    assert np.all(ind["p_supplementari"] > spento["p_supplementari"])
