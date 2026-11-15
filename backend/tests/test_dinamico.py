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


@pytest.mark.parametrize("c", [None, 0.15])
def test_dss_finito(storico, c):
    passato = Storico(partite=[p for p in storico.partite if p.stagione < 12])
    e = stima_dinamica(passato, Penalita("gauss", 0.05), c_rotazione=c)
    d, n = dss_stagione(e, storico, 12)
    assert np.isfinite(d) and n > 500


# ── Termine di rotazione (spec 10.10) ────────────────────────────────────────

def test_maschera_rotazione(storico):
    """Solo la prima fase a gironi della Champions: 6 gironi da 6, andata e
    ritorno, 180 partite per stagione."""
    D = prepara(storico)
    assert D.rotazione.sum() == 12 * 180
    for p, m in zip(storico.partite, D.rotazione):
        assert bool(m) == (p.competizione == "galactic champions cup" and p.giornata.startswith("Fase 1 - Girone"))


@pytest.fixture(scope="module", params=[("tanh", 0.15), ("campana", 0.6)], ids=["tanh", "campana"])
def modello_rot(storico, request):
    forma, c = request.param
    return ModelloDinamico(prepara(storico), Penalita("gauss", 0.05), c_rotazione=c, forma_rotazione=forma)


def test_derivate_con_rotazione(modello_rot):
    """Gradiente e hessiana esatti anche nel termine non lineare (compreso il
    secondo ordine), contro differenze finite, con τ ≠ 0."""
    rng = np.random.default_rng(2)
    m = modello_rot
    L = m.L
    u = m.iniziale() + rng.normal(0, 0.15, L.Pu)
    u[L.scalare_u("rho")] = 0.0
    u[L.scalare_u("tetto_rotazione")] = 0.25
    _, _, g, H, _ = m.derivate(u)
    coord = [L.S + 5 * (L.K - 1) + 7, L.S + L.S * (L.K - 1) + 9 * (L.K - 1) + 2,
             L.scalare_u("h_att"), L.scalare_u("tetto_rotazione")]
    h = 1e-5
    for k in coord:
        e = np.zeros_like(u); e[k] = h
        fd = (m.obiettivo(u + e) - m.obiettivo(u - e)) / (2 * h)
        assert fd == pytest.approx(g[k], rel=1e-6, abs=1e-5)
    h = 1e-4
    for k in coord:
        e = np.zeros_like(u); e[k] = h
        fd_col = (m.derivate(u + e)[2] - m.derivate(u - e)[2]) / (2 * h)
        assert np.allclose(fd_col, H[:, k], rtol=1e-4, atol=2e-3)


def test_senza_rotazione_tetto_fisso(gauss):
    assert gauss.tetto_rotazione == 0.0 and gauss.c_rotazione is None
    assert not gauss.liberi[gauss.layout.scalare_u("tetto_rotazione")]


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

from dataclasses import replace  # noqa: E402

from src.simulazione.diagnostica import verifica_era, z_divisioni  # noqa: E402
from src.simulazione.dinamico import C_ROTAZIONE, FORMA_ROTAZIONE, PENALITA_SCELTA, ROTTURE_FORMATO  # noqa: E402


@pytest.fixture(scope="module")
def scelto(storico):
    return stima_dinamica(storico, PENALITA_SCELTA, rotture=ROTTURE_FORMATO, c_rotazione=C_ROTAZIONE,
                          forma_rotazione=FORMA_ROTAZIONE)


@pytest.fixture(scope="module")
def senza_rotazione(storico, scelto):
    return stima_dinamica(storico, PENALITA_SCELTA, rotture=ROTTURE_FORMATO)


def _partita_rotazione(storico, stima):
    """Una partita della fase 1 con divario di forza intermedio."""
    for p in storico.partite:
        if p.competizione == "galactic champions cup" and p.giornata.startswith("Fase 1") and p.stagione == 7:
            s = stima.stagioni.index(7)
            i, j = stima.squadre.index(p.casa), stima.squadre.index(p.trasferta)
            if 0.2 < abs(stima.forza[s, i] - stima.forza[s, j]) < 0.6:
                return p
    raise AssertionError("nessuna partita adatta")


def test_rotazione_stimata(scelto, senza_rotazione):
    """τ ben determinato; i gradi di libertà effettivi non cambiano (il termine
    non compra flessibilità allentando la penalità, spec 10.11); le forze si
    allargano e la gerarchia resta quella."""
    L = scelto.layout
    k = L.scalare("tetto_rotazione")
    se = float(np.sqrt(scelto.cov[k, k]))
    assert 0.15 < scelto.tetto_rotazione < 0.5
    assert scelto.tetto_rotazione / se > 5
    assert abs(scelto.gdl_efficaci - senza_rotazione.gdl_efficaci) < 3
    rapporto = scelto.forza.std(axis=1) / senza_rotazione.forza.std(axis=1)
    assert np.all((rapporto > 1.03) & (rapporto < 1.25))
    for s in range(len(scelto.stagioni)):
        ra = np.argsort(np.argsort(scelto.forza[s])); rb = np.argsort(np.argsort(senza_rotazione.forza[s]))
        assert np.corrcoef(ra, rb)[0, 1] > 0.99


def test_rotazione_conserva_il_totale_e_attenua_il_favorito(scelto, storico):
    p = _partita_rotazione(storico, scelto)
    lc, lt, _, _ = scelto.medie_partita(p)
    lc0, lt0 = scelto.lambdas(p.casa, p.trasferta, p.stagione, p.neutro, rotazione=False)
    assert lc * lt == pytest.approx(lc0 * lt0, rel=1e-12)
    # Il termine sposta la differenza dei log λ contro il più forte per forza
    # (il campo non entra in Δ), al più di τ.
    s = scelto.stagioni.index(p.stagione)
    delta = (scelto.forza[s, scelto.squadre.index(p.casa)] - scelto.forza[s, scelto.squadre.index(p.trasferta)])
    spostamento = np.log(lc / lt) - np.log(lc0 / lt0)
    assert spostamento * delta < 0 and abs(spostamento) < scelto.tetto_rotazione
    # Fuori dalla fase 1 il termine non agisce.
    altra = next(q for q in storico.partite if q.competizione == "galactic league")
    assert scelto.medie_partita(altra)[:2] == pytest.approx(
        scelto.lambdas(altra.casa, altra.trasferta, altra.stagione, altra.neutro))


def test_gradienti_medie_partita(scelto, storico):
    """∂log λ/∂θ di medie_partita contro differenze finite su att e τ."""
    p = _partita_rotazione(storico, scelto)
    L = scelto.layout
    s = scelto.stagioni.index(p.stagione)
    i = scelto.squadre.index(p.casa)
    _, _, gc, gt = scelto.medie_partita(p)
    def sposta_att(e, d):
        att = e.att.copy()
        att[s, i] += d
        return replace(e, att=att)

    def sposta_tetto(e, d):
        return replace(e, tetto_rotazione=e.tetto_rotazione + d)

    h = 1e-6
    for k, cambia in ((L.att(s, i), sposta_att), (L.scalare("tetto_rotazione"), sposta_tetto)):
        piu, meno = cambia(scelto, h).medie_partita(p), cambia(scelto, -h).medie_partita(p)
        assert (np.log(piu[0]) - np.log(meno[0])) / (2 * h) == pytest.approx(gc[k], rel=1e-6, abs=1e-8)
        assert (np.log(piu[1]) - np.log(meno[1])) / (2 * h) == pytest.approx(gt[k], rel=1e-6, abs=1e-8)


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
    Senza rottura Pullsar è un valore anomalo netto; con la rottura il suo |z|
    resta sotto 2, come quello di tutte le altre squadre.

    Il criterio sul rapporto con la seconda squadra (< 1,3, passo 1b) è stato
    tolto: era una soglia descrittiva (fissata guardando 1,14) su una quantità
    rumorosa, il rapporto fra massimo e secondo massimo di 36 statistiche
    correlate. Con il termine di rotazione vale 1,34 (spec 10.10). La sua
    distribuzione nulla si ottiene al passo 6 con un bootstrap parametrico."""
    def max_per_squadra(stima):
        sq, _, z = z_divisioni(stima, storico)
        m = np.abs(z).max(axis=(1, 2))
        k = sq.index(pullsar["squadra_id"])
        return m[k], np.sort(np.delete(m, k))[-1]

    senza = stima_dinamica(storico, PENALITA_SCELTA, c_rotazione=C_ROTAZIONE,
                          forma_rotazione=FORMA_ROTAZIONE, u0=scelto.u)
    p0, altri0 = max_per_squadra(senza)
    p1, altri1 = max_per_squadra(scelto)
    assert p0 > 1.8 * altri0
    assert p1 < 2 and altri1 < 2
    assert p1 < 0.75 * p0


def test_robustezza_t(scelto, storico, pullsar):
    t = stima_dinamica(storico, Penalita("t", PENALITA_SCELTA.s, nu=4.0), rotture=ROTTURE_FORMATO,
                       c_rotazione=C_ROTAZIONE, forma_rotazione=FORMA_ROTAZIONE, u0=scelto.u)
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
