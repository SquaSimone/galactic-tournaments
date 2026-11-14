"""Passo 1a: modello statico della media (quasi-Poisson)."""
import json

import numpy as np
import pytest

from src.simulazione.diagnostica import residui_per_campo, verifica_era
from src.simulazione.stima import Modello, prepara, stima_statica


@pytest.fixture(scope="module")
def stima(storico):
    return stima_statica(storico)


@pytest.fixture(scope="module")
def modello(storico):
    return Modello(prepara(storico))


def _indice(stima, nome):
    S, K = len(stima.stagioni), len(stima.squadre)
    return S + 2 * K + ["h_att", "h_dif", "rho", "log_r", "log_kappa"].index(nome)


# ── Correttezza numerica ─────────────────────────────────────────────────────

def test_gradiente_e_hessiana_contro_differenze_finite(modello):
    """Gradiente ed hessiana per regola della catena contro differenze finite
    sulla log-verosimiglianza totale, in un punto lontano dall'ottimo."""
    rng = np.random.default_rng(0)
    u = modello.iniziale() + rng.normal(0, 0.05, modello.par.P)
    ix = modello.par.indici()
    u[ix["rho"]] = 0.0
    _, g, H = modello.gradiente_hessiana(u)
    coord = [ix["mu"].start + 3, ix["alpha"].start + 7, ix["beta"].start + 20,
             ix["h_att"], ix["h_dif"], ix["log_r"], ix["log_kappa"]]
    h = 1e-5
    for k in coord:
        e = np.zeros_like(u); e[k] = h
        fd = (modello.loglik(u + e) - modello.loglik(u - e)) / (2 * h)
        assert fd == pytest.approx(g[k], rel=1e-6, abs=1e-6)
    h = 1e-4
    for k in coord[:4]:
        e = np.zeros_like(u); e[k] = h
        gp = modello.gradiente_hessiana(u + e)[1]
        gm = modello.gradiente_hessiana(u - e)[1]
        fd_col = (gp - gm) / (2 * h)
        assert np.allclose(fd_col, H[:, k], rtol=1e-4, atol=1e-3)


def test_convergenza(stima):
    assert stima.iterazioni < 20
    assert stima.gradiente_max < 1e-4


def test_vincoli_e_fissati(stima):
    assert abs(stima.att.sum()) < 1e-10 and abs(stima.dif.sum()) < 1e-10
    assert stima.rho == 0.0 and "rho" in stima.fissati
    assert stima.n_partite == 7079


def test_lambdas_coerenti_col_disegno(stima, storico, modello):
    """Stima.lambdas riproduce η = μ_s + att − dif ± h della parametrizzazione."""
    for p in storico.partite[:: 997]:
        lc, lt = stima.lambdas(p.casa, p.trasferta, p.stagione, p.neutro)
        i, j = stima.squadre.index(p.casa), stima.squadre.index(p.trasferta)
        m = stima.mu[stima.stagioni.index(p.stagione)]
        h = 0.0 if p.neutro else 1.0
        assert lc == pytest.approx(np.exp(m + stima.att[i] - stima.dif[j] + stima.h_att * h))
        assert lt == pytest.approx(np.exp(m + stima.att[j] - stima.dif[i] - stima.h_dif * h))


def test_serializzazione(stima, tmp_path):
    f = tmp_path / "stima.json"
    stima.salva_json(f)
    d = json.loads(f.read_text(encoding="utf-8"))
    assert len(d["squadre"]) == 36 and len(d["mu"]) == 12
    assert d["phi"] == pytest.approx(stima.phi)


# ── Risultati sullo storico (deviazioni dalla spec, sezione 10) ─────────────

def test_sottodispersione(stima):
    """Gol sottodispersi rispetto alla Poisson: φ di Pearson ≈ 0,73. Gli SE
    robusti si riducono di circa √φ rispetto a quelli del modello Poisson."""
    assert 0.65 < stima.phi < 0.80
    S, K = len(stima.stagioni), len(stima.squadre)
    r = np.sqrt(np.diag(stima.cov))[S:S + 2 * K] / np.sqrt(np.diag(stima.cov_modello))[S:S + 2 * K]
    assert np.median(r) == pytest.approx(np.sqrt(stima.phi), abs=0.05)


def test_fattore_campo_scomposto(stima, storico):
    """La forma della spec (fattore campo solo su λ_casa) è respinta."""
    se = np.sqrt(stima.cov[_indice(stima, "h_dif"), _indice(stima, "h_dif")])
    assert stima.h_dif / se > 4
    ridotta = stima_statica(storico, h_dif_libero=False)
    lr = 2 * (stima.loglik - ridotta.loglik) / stima.phi
    assert lr > 20
    # La somma resta vicina al vantaggio in log ricavato dalle medie grezze (≈ 0,33).
    assert stima.h_att + stima.h_dif == pytest.approx(0.33, abs=0.03)


def test_residui_campo_neutro(stima, storico):
    """Sul neutro la squadra indicata come casa non ha residuo: il +0,27 di
    differenza reti grezza è selezione, assorbita dalle forze."""
    n, rc, rt = residui_per_campo(stima, storico)["neutro"]
    sd = np.sqrt(stima.phi * 1.8 / n)  # λ ≈ 1,8 per lato sul neutro
    assert abs(rc) < 2 * sd and abs(rt) < 2 * sd


def test_supplementari_meno_parita(stima):
    """κ_tie < 1: nei supplementari le parità sono meno di quanto diano due
    Poisson indipendenti (valore condizionato alle marginali Poisson)."""
    k = _indice(stima, "log_kappa")
    assert np.log(stima.kappa_tie) / np.sqrt(stima.cov[k, k]) < -3


def test_pullsar_modello_statico_fallisce_per_era(stima, storico, pullsar):
    """Il riferimento statico deve sbagliare entrambe le ere, in direzioni
    opposte: sopravvaluta Pullsar in S1-4 e la sottovaluta in S5-12."""
    e1, e2 = verifica_era(stima, storico, pullsar["squadra_id"], [(1, 4), (5, 12)])
    assert (e1.partite, e2.partite) == (115, 271)
    assert e1.z < -3
    assert e2.z > 2
