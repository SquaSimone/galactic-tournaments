"""Passo 1b: forze variabili nel tempo. Test indipendenti dalla penalità scelta."""
import math

import numpy as np
import pytest

from src.simulazione.dinamico import Layout, ModelloDinamico, Penalita, stima_dinamica
from src.simulazione.selezione import dss_stagione, nu_vero, varianza_innovazione
from src.simulazione.stima import prepara, stima_statica
from src.simulazione.dati import Storico


@pytest.mark.parametrize("pen", [Penalita("gauss", 0.07), Penalita("t", 0.05, nu=3.0), Penalita("l1", 0.1, eps=1e-2)])
def test_derivate_penalita(pen):
    d = np.linspace(-0.6, 0.6, 41)
    psi, d1, d2 = pen.valori(d)
    h = 1e-6
    p_p, d1_p, _ = pen.valori(d + h)
    p_m, d1_m, _ = pen.valori(d - h)
    assert np.allclose((p_p - p_m) / (2 * h), d1, rtol=1e-6, atol=1e-6)
    assert np.allclose((d1_p - d1_m) / (2 * h), d2, rtol=1e-5, atol=1e-4)
    assert np.all(psi >= 0) and psi[20] == pytest.approx(0.0)


def test_penalita_t_non_convessa_oltre_la_soglia():
    """ψ'' della t è negativa per δ² > ν s²: è il motivo per cui l'obiettivo
    non è concavo e la t si avvia dalla soluzione gaussiana."""
    pen = Penalita("t", 0.05, nu=4.0)
    soglia = math.sqrt(pen.nu) * pen.s
    _, _, d2 = pen.valori(np.array([0.5 * soglia, 2 * soglia]))
    assert d2[0] > 0 > d2[1]


def test_layout_vincoli_e_differenze():
    L = Layout(S=3, K=4)
    T = L.T()
    u = np.random.default_rng(0).normal(size=L.Pu)
    theta = T @ u
    for s in range(3):
        assert abs(sum(theta[L.att(s, i)] for i in range(4))) < 1e-12
        assert abs(sum(theta[L.dif(s, i)] for i in range(4))) < 1e-12
    G = L.differenze()
    assert G.shape == (2 * 4 * 2, L.Pn)
    assert (G @ theta)[0] == pytest.approx(theta[L.att(1, 0)] - theta[L.att(0, 0)])


@pytest.fixture(scope="module")
def modello(storico):
    return ModelloDinamico(prepara(storico), Penalita("t", 0.05, nu=4.0))


def test_gradiente_e_hessiana_contro_differenze_finite(modello):
    rng = np.random.default_rng(1)
    L = modello.L
    u = modello.iniziale() + rng.normal(0, 0.05, L.Pu)
    u[L.scalare_u("rho")] = 0.0
    _, _, g, H, _ = modello.derivate(u)
    coord = [3, L.S + 5 * (L.K - 1) + 7, L.S + L.S * (L.K - 1) + 9 * (L.K - 1) + 2,
             L.scalare_u("h_att"), L.scalare_u("h_dif"), L.scalare_u("log_r"), L.scalare_u("log_kappa")]
    h = 1e-5
    for k in coord:
        e = np.zeros_like(u); e[k] = h
        fd = (modello.obiettivo(u + e) - modello.obiettivo(u - e)) / (2 * h)
        assert fd == pytest.approx(g[k], rel=1e-6, abs=1e-5)
    h = 1e-4
    for k in coord[:3]:
        e = np.zeros_like(u); e[k] = h
        fd_col = (modello.derivate(u + e)[2] - modello.derivate(u - e)[2]) / (2 * h)
        assert np.allclose(fd_col, H[:, k], rtol=1e-4, atol=2e-3)


@pytest.fixture(scope="module")
def gauss(storico):
    return stima_dinamica(storico, Penalita("gauss", 0.05))


def test_convergenza_e_concavita(gauss):
    assert gauss.gradiente_max < 1e-4
    assert gauss.autovalore_min > 0
    assert np.allclose(gauss.att.sum(axis=1), 0, atol=1e-10)
    assert np.allclose(gauss.dif.sum(axis=1), 0, atol=1e-10)


def test_limite_statico(storico):
    """Con s → 0 le forze diventano costanti e coincidono con il modello statico."""
    quasi = stima_dinamica(storico, Penalita("gauss", 1e-4))
    stat = stima_statica(storico)
    assert np.abs(np.diff(quasi.forza, axis=0)).max() < 1e-3
    assert np.allclose(quasi.forza.mean(axis=0), stat.forza, atol=5e-3)
    assert quasi.h_att == pytest.approx(stat.h_att, abs=2e-3)


def test_phi_e_gradi_di_liberta(gauss):
    assert 0.65 < gauss.phi < 0.8
    assert 90 < gauss.gdl_efficaci < 900


def test_varianze_innovazione():
    phi = 0.73
    assert varianza_innovazione(Penalita("gauss", 0.1), phi) == pytest.approx(phi * 0.01)
    pen = Penalita("t", 0.1, nu=4.0)
    nv = nu_vero(pen, phi)
    assert nv == pytest.approx(5 / phi - 1)
    assert varianza_innovazione(pen, phi) == pytest.approx(4 * 0.01 / (nv - 2))
    assert varianza_innovazione(Penalita("t", 0.1, nu=1.0), phi) == math.inf


def test_dss_finito(storico):
    passato = Storico(partite=[p for p in storico.partite if p.stagione < 12])
    e = stima_dinamica(passato, Penalita("gauss", 0.05))
    d, n = dss_stagione(e, storico, 12)
    assert np.isfinite(d) and n > 500


def test_rotture_moltiplicatori(storico):
    D = prepara(storico)
    m = ModelloDinamico(D, Penalita("gauss", 0.05), rotture={5: 3.0, 99: 2.0})
    K = m.L.K
    # Righe di G: att poi dif; per ciascuno i passaggi 1→2, 2→3, ... con K righe ciascuno.
    atteso = np.ones(2 * K * (m.L.S - 1))
    for blocco in range(2):
        r0 = blocco * K * (m.L.S - 1) + 3 * K  # passaggio 4→5
        atteso[r0:r0 + K] = 3.0
    assert np.array_equal(m.mult, atteso)
    G = m.L.differenze()
    riga = 3 * K  # primo incremento att del passaggio 4→5
    assert G[riga, m.L.att(4, 0)] == 1 and G[riga, m.L.att(3, 0)] == -1


def test_rottura_unitaria_equivale_a_nessuna(storico, gauss):
    e = stima_dinamica(storico, Penalita("gauss", 0.05), rotture={5: 1.0}, u0=gauss.u)
    assert np.allclose(e.forza, gauss.forza, atol=1e-8)


# ── Accettazione del passo 1b (spec, sezioni 4 e 10.6) ──────────────────────

from src.simulazione.diagnostica import verifica_era, z_divisioni  # noqa: E402
from src.simulazione.dinamico import PENALITA_SCELTA, ROTTURE_FORMATO  # noqa: E402


@pytest.fixture(scope="module")
def scelto(storico):
    return stima_dinamica(storico, PENALITA_SCELTA, rotture=ROTTURE_FORMATO)


def test_rottura_domina_gli_incrementi(scelto):
    rms = np.sqrt((np.diff(scelto.forza, axis=0) ** 2).mean(axis=1))
    k = scelto.stagioni.index(5) - 1  # passaggio S4 → S5
    assert rms[k] > 4 * np.delete(rms, k).max()


def test_pullsar_salto_s4_s5(scelto, pullsar):
    """Il salto di forza (att + dif) fra S4 e S5 supera 2 deviazioni standard
    (covarianza completa fra le due stagioni) e copre almeno metà della
    variazione S1 → S12."""
    sid = pullsar["squadra_id"]
    d, sd = scelto.salto(sid, 4, 5)
    F = scelto.forza[:, scelto.squadre.index(sid)]
    assert d / sd > 2
    assert d / abs(F[-1] - F[0]) >= 0.5


def test_pullsar_ere(scelto, storico, pullsar):
    for e in verifica_era(scelto, storico, pullsar["squadra_id"], [(1, 4), (5, 12)]):
        assert abs(e.z) < 2


def test_pullsar_calibrato_sulle_36_squadre(scelto, storico, pullsar, gauss):
    """Confronto con il massimo |z| su tutte le divisioni di ogni squadra.
    Senza rottura Pullsar è un valore anomalo netto; con la rottura rientra
    nel gruppo (resta la prima, di poco)."""
    def max_per_squadra(stima):
        sq, _, z = z_divisioni(stima, storico)
        m = np.abs(z).max(axis=(1, 2))
        k = sq.index(pullsar["squadra_id"])
        return m[k], np.sort(np.delete(m, k))[-1]

    senza = stima_dinamica(storico, PENALITA_SCELTA, u0=gauss.u)
    p0, altri0 = max_per_squadra(senza)
    p1, altri1 = max_per_squadra(scelto)
    assert p0 > 1.8 * altri0
    assert p1 < 2 and p1 < 1.3 * altri1


def test_robustezza_t(scelto, storico, pullsar):
    t = stima_dinamica(storico, Penalita("t", PENALITA_SCELTA.s, nu=4.0), rotture=ROTTURE_FORMATO, u0=scelto.u)
    d, sd = t.salto(pullsar["squadra_id"], 4, 5)
    assert d / sd > 2
    assert all(abs(e.z) < 2 for e in verifica_era(t, storico, pullsar["squadra_id"], [(1, 4), (5, 12)]))


def test_previsione_in_avanti_usa_s_non_s_per_m(scelto):
    """Il moltiplicatore descrive la riorganizzazione di S5: la S13 (e ogni
    stagione non in `rotture`) usa s."""
    s = PENALITA_SCELTA.s
    assert scelto.scala_innovazione(5) == pytest.approx(s * ROTTURE_FORMATO[5])
    assert scelto.scala_innovazione(13) == pytest.approx(s)
    assert scelto.scala_innovazione(6) == pytest.approx(s)
    assert scelto.scale_effettive() == {5: pytest.approx(0.09)}
    # Lo stesso vale per la varianza predittiva del punteggio fuori campione.
    assert varianza_innovazione(scelto.penalita, scelto.phi) == pytest.approx(scelto.phi * s ** 2)
