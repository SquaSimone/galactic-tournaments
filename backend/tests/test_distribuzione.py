"""Passo 3: famiglia della distribuzione condizionata dei gol."""
import math

import numpy as np
import pytest

from src.simulazione.distribuzione import (MEDIA_MAX, MEDIA_MIN, Y_MAX, Famiglia, Forma, FuoriGriglia,
                                           dispersione_implicata, gradiente_forma, stima_famiglia)
from src.simulazione.dinamico import C_ROTAZIONE, FORMA_ROTAZIONE, PENALITA_SCELTA, ROTTURE_FORMATO, stima_dinamica

FAMIGLIE = [Famiglia.poisson(), Famiglia.com_poisson(1.6), Famiglia.com_poisson(0.8),
            Forma.pesata(6).famiglia([0.3, 0.5, 0.4, 0.1, -0.3])]


@pytest.fixture(scope="module")
def lambdas_osservati(storico):
    e = stima_dinamica(storico, PENALITA_SCELTA, rotture=ROTTURE_FORMATO, c_rotazione=C_ROTAZIONE,
                     forma_rotazione=FORMA_ROTAZIONE)
    lam = []
    for p in storico.partite:
        lam += list(e.medie_partita(p)[:2])
    return np.array(lam)


def test_griglia_copre_i_lambda_osservati_con_margine(lambdas_osservati):
    """Nessuna estrapolazione silenziosa: la griglia copre min e max osservati
    (compresi i λ_casa ≈ 5,5) con un margine di almeno un fattore 1,5."""
    lo, hi = lambdas_osservati.min(), lambdas_osservati.max()
    assert MEDIA_MIN * 1.5 <= lo and hi * 1.5 <= MEDIA_MAX
    for f in FAMIGLIE:
        cmin, cmax = f.copertura()
        assert cmin <= MEDIA_MIN and cmax >= MEDIA_MAX, f.nome


def test_fuori_griglia_solleva():
    with pytest.raises(FuoriGriglia):
        Famiglia.poisson().logpmf_tabella(np.array([MEDIA_MAX * 1.01]))
    with pytest.raises(FuoriGriglia):
        Famiglia.poisson().logpmf_tabella(np.array([MEDIA_MIN * 0.99]))


@pytest.mark.parametrize("fam", FAMIGLIE, ids=lambda f: f.nome)
def test_media_esatta_e_normalizzazione(fam):
    lam = np.geomspace(MEDIA_MIN, MEDIA_MAX, 200)
    p = np.exp(fam.logpmf_tabella(lam))
    assert np.allclose(p.sum(axis=1), 1, atol=1e-12)
    m, _ = fam.media_varianza(lam)
    assert np.allclose(m, lam, rtol=1e-10)


def test_casi_particolari_coincidono_con_la_poisson():
    lam = np.geomspace(0.2, 8, 50)
    y = np.arange(Y_MAX + 1)
    pois = y[None, :] * np.log(lam)[:, None] - lam[:, None] - np.array([math.lgamma(k + 1) for k in y])[None, :]
    for f in (Famiglia.poisson(), Forma.pesata(5).famiglia(np.zeros(4)), Forma.com_poisson().famiglia([0.0])):
        assert np.allclose(f.logpmf_tabella(lam), pois, atol=1e-6), f.nome


def test_forma_pesata_coda_lineare():
    """Log-pesi: γ_0 = γ_1 = 0, liberi fino a K, poi prosecuzione lineare."""
    K = 5
    gam = np.array([0.3, 0.5, 0.4, -0.2])  # γ_2..γ_5
    w = Forma.pesata(K).F @ gam
    assert w[0] == 0 and w[1] == 0
    assert np.allclose(w[2:K + 1], gam)
    pend = gam[-1] - gam[-2]
    assert np.allclose(w[K + 1:K + 4], gam[-1] + pend * np.arange(1, 4))


def test_sottodispersione_implicata():
    lam = np.array([0.5, 1.5, 3.0])
    assert np.all(dispersione_implicata(Famiglia.com_poisson(1.6), lam) < 1)
    assert np.allclose(dispersione_implicata(Famiglia.poisson(), lam), 1, atol=1e-5)


def _simula(fam, lam, rng):
    p = np.exp(fam.logpmf_tabella(lam))
    return (p.cumsum(axis=1) < rng.random((len(lam), 1))).sum(axis=1)


@pytest.mark.parametrize("forma, delta", [(Forma.pesata(4), [0.2, 0.35, -0.1]), (Forma.com_poisson(), [0.4])],
                         ids=["pesata", "com"])
def test_gradiente_analitico(forma, delta):
    rng = np.random.default_rng(1)
    lam = rng.uniform(0.5, 4.0, 3000)
    y = _simula(forma.famiglia(delta), lam, rng)
    d0 = np.asarray(delta) * 0.5
    obj = lambda d: float(forma.famiglia(d).logpmf(y, lam).sum())
    h = 1e-5
    fd = [(obj(d0 + h * e) - obj(d0 - h * e)) / (2 * h) for e in np.eye(len(d0))]
    assert np.allclose(gradiente_forma(forma, d0, y, lam), fd, rtol=1e-5, atol=1e-4)


def test_stima_recupera_parametri_e_distribuzione():
    """Dati simulati da una Poisson pesata nota, stima con le medie vere:
    parametri entro 3 errori standard e pmf vicina in variazione totale."""
    rng = np.random.default_rng(0)
    forma = Forma.pesata(5)
    vero = np.array([0.3, 0.45, 0.2, -0.3])
    lam = rng.uniform(0.6, 3.5, 20000)
    y = _simula(forma.famiglia(vero), lam, rng)
    s = stima_famiglia(y, lam, forma)
    assert s.iterazioni < 15
    se = np.sqrt(np.diag(np.linalg.inv(-s.hessiana)))
    assert np.all(np.abs(s.parametri - vero) < 3 * se)
    griglia = np.linspace(0.6, 3.5, 30)
    pv = np.exp(forma.famiglia(vero).logpmf_tabella(griglia))
    ps = np.exp(s.famiglia.logpmf_tabella(griglia))
    assert 0.5 * np.abs(pv - ps).sum(axis=1).max() < 0.02
