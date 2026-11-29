"""Richiamo delle forze verso il centro: deriva AR(1) sugli assi forza e stile
(spec 10.17). Sintetici per le proprietà; con SIM_TEST_LIVE=1 anche la tabella
approvata sulla stima 6, per id, in sola lettura."""
import math
import os

import numpy as np
import pytest

import src.db as db
from src.simulazione import servizio as S

RHO = S.RHO_RICHIAMO
SF, SS = 0.0360, 0.00398          # σ_forza, σ_stile approvati (stima 6)


def _simula(att0, dif0, k, k_r, t_max, R, seme, sf=SF, ss=SS, registra=(20, 100)):
    rng = np.random.default_rng(seme)
    K = att0.size
    A, D = np.tile(att0, (R, 1)), np.tile(dif0, (R, 1))
    out = {}
    for t in range(1, t_max + 1):
        z = rng.standard_normal((2, R, K))
        z = (z - z.mean(2, keepdims=True)) * math.sqrt(K / (K - 1))
        Fp, Sp = A + D, A - D
        A, D = S.passo_assi(A, D, z[0], z[1], k, k_r, sf, ss)
        if t in registra:
            F, St = A + D, A - D
            out[t] = {
                "forza": F.std(1, ddof=1).mean(), "stile": St.std(1, ddof=1).mean(),
                "corr_ad": np.mean([np.corrcoef(A[r], D[r])[0, 1] for r in range(R)]),
                "pers_stile": np.mean([np.corrcoef(Sp[r], St[r])[0, 1] for r in range(R)]),
                "pers_forza": np.mean([np.corrcoef(Fp[r], F[r])[0, 1] for r in range(R)])}
    return out


@pytest.mark.parametrize("k", [1.0, 3.0])
def test_dispersione_stazionaria_come_la_formula(k):
    """Partendo da zero, dopo molte stagioni la dispersione su ciascun asse è
    k·σ/√(1−ρ²); la formula a t finito coincide con la simulazione."""
    K, R = 36, 300
    zero = np.zeros(K)
    t = 3000
    out = _simula(zero, zero, k, 1.0, t, R, seme=int(k), registra=(200, t))
    for asse, sg in (("forza", SF), ("stile", SS)):
        staz = k * sg / math.sqrt(1 - RHO ** 2)
        assert out[t][asse] == pytest.approx(staz, rel=0.03), (asse, out[t][asse], staz)
        a200 = S.dispersione_attesa(0.0, sg, k, 1.0, 200)
        assert out[200][asse] == pytest.approx(a200, rel=0.03), (asse, out[200][asse], a200)


def test_cursore_zero_e_passeggiata_casuale():
    assert S.rho_effettivo(0.0) == 1.0 and S.rho_effettivo(1.0) == RHO
    assert S.rho_effettivo(0.5) == pytest.approx(1 - 0.5 * (1 - RHO))
    # ρ = 1: senza dado le forze restano quelle
    a, d = S.passo_assi(0.31, 0.27, 0.0, 0.0, 1.0, 0.0, SF, SS)
    assert (a, d) == pytest.approx((0.31, 0.27))
    # formula con ρ = 1: varianza che cresce linearmente
    assert S.dispersione_attesa(0.5, SF, 1.0, 0.0, 20) == pytest.approx(math.sqrt(0.25 + 20 * SF ** 2))


def test_dado_sugli_assi_conserva_la_distribuzione_e_ritrova_la_deriva_di_prima():
    """z_forza = (z_att + z_dif)/√2, z_stile = (z_att − z_dif)/√2 è una
    rotazione: stesse varianze, incorrelati. A richiamo spento e con la stessa
    σ sui due assi (σ·√2) il passo è esattamente quello di prima, att + kσz_att."""
    z = np.random.default_rng(7).standard_normal((2, 400000))
    zf, zs = (z[0] + z[1]) / math.sqrt(2), (z[0] - z[1]) / math.sqrt(2)
    assert zf.var() == pytest.approx(1, abs=0.01) and zs.var() == pytest.approx(1, abs=0.01)
    assert abs(np.corrcoef(zf, zs)[0, 1]) < 0.01
    sig = 0.0255
    zz = S.estrai_z(S.SEME_PREDEFINITO, 15, 0, range(1, 37))
    att0 = np.linspace(-0.4, 0.4, 36); dif0 = np.linspace(0.3, -0.3, 36)
    a_z = np.array([zz[q][0] for q in range(1, 37)]); d_z = np.array([zz[q][1] for q in range(1, 37)])
    for k in (0.5, 1.0, 3.0):
        a, d = S.passo_assi(att0, dif0, a_z, d_z, k, 0.0, sig * math.sqrt(2), sig * math.sqrt(2))
        assert np.allclose(a, att0 + k * sig * a_z) and np.allclose(d, dif0 + k * sig * d_z)


def test_un_dado_salvato_da_sempre_la_stessa_estrazione():
    z1 = S.estrai_z(S.SEME_PREDEFINITO, 15, 2, range(1, 37))
    z2 = S.estrai_z(S.SEME_PREDEFINITO, 15, 2, range(1, 37))
    assert z1 == z2
    a = np.array([v[0] for v in z1.values()]); d = np.array([v[1] for v in z1.values()])
    att0, dif0 = np.full(36, 0.1), np.full(36, -0.05)
    r1 = S.passo_assi(att0, dif0, a, d, 1.0, 1.0, SF, SS)
    r2 = S.passo_assi(att0, dif0, a, d, 1.0, 1.0, SF, SS)
    assert np.array_equal(r1[0], r2[0]) and np.array_equal(r1[1], r2[1])


def test_forza_manuale_decade_di_rho_alla_t(mondo):
    """Senza estrazioni (dado nullo, valore atteso) una forza scritta a mano
    nella prima stagione generata si riduce di ρ a ogni stagione dopo."""
    ris = S.RisolutoreForze.da_db()
    s0 = ris.ultima_stimata + 1
    q = ris.stima.squadre[0]
    ris.righe[(s0, q)] = {"att_manuale": 0.5, "dif_manuale": 0.2}
    assert ris.risolvi(s0)["att"][q] == 0.5 and ris.risolvi(s0)["provenienza"][q] == "manuale"
    for t in (1, 5, 20):
        r = ris.risolvi(s0 + t)
        assert r["att"][q] == pytest.approx(0.5 * RHO ** t) and r["dif"][q] == pytest.approx(0.2 * RHO ** t)
        assert r["provenienza"][q] == "precedente"


def test_assi_dalla_stima(mondo):
    """σ_forza = σ·√2; σ_stile = sd vera dello stile dell'ultima stagione stimata · √(1−ρ²);
    la dispersione stazionaria dello stile è quella vera."""
    ris = S.RisolutoreForze.da_db()
    ax = ris.assi
    assert ax["sigma_forza"] == pytest.approx(ris.sigma * math.sqrt(2))
    assert ax["sigma_stile"] / math.sqrt(1 - RHO ** 2) == pytest.approx(ax["sd_vera_stile"])
    assert 0 < ax["sd_vera_stile"] < ax["sd_vera_forza"]


@pytest.mark.skipif(os.getenv("SIM_TEST_LIVE") != "1", reason="richiede il DB vero con la stima 6 (SIM_TEST_LIVE=1)")
def test_tabella_approvata_sulla_stima_6():
    """La tabella del piano: dalla S14 della stima 6, 20 e 100 stagioni, cursore 1 e 3."""
    from src.simulazione.persistenza import stima_da_record
    st = stima_da_record(db.leggi_stima(6))
    ris = S.RisolutoreForze(st, 6, {}, {})
    ax = ris.assi
    assert ax["sigma_forza"] == pytest.approx(SF, abs=5e-5) and ax["sigma_stile"] == pytest.approx(SS, abs=5e-5)
    att0, dif0 = np.asarray(st.att[-1]), np.asarray(st.dif[-1])
    attese = {(1, 20): (0.522, 0.091, 0.94, 0.999), (1, 100): (0.522, 0.082, 0.95, 0.999),
              (3, 20): (0.687, 0.103, 0.96, 0.993), (3, 100): (1.046, 0.130, 0.97, 0.996)}
    for k in (1, 3):
        out = _simula(att0, dif0, k, 1.0, 100, 400, seme=100 + k, sf=ax["sigma_forza"], ss=ax["sigma_stile"])
        for t in (20, 100):
            f, s_, c, p = attese[(k, t)]
            o = out[t]
            assert o["forza"] == pytest.approx(f, rel=0.02) and o["stile"] == pytest.approx(s_, rel=0.04)
            assert o["corr_ad"] == pytest.approx(c, abs=0.02) and o["pers_stile"] == pytest.approx(p, abs=0.005)


# ── Predittiva dei congelamenti: la stessa deriva del simulatore ────────────

def test_predittiva_usa_la_deriva_del_simulatore(mondo):
    """Dai congelamenti della S15 la predittiva usa servizio.passo_assi con i
    parametri del risolutore: stessa media (ρ·base su ciascun asse) e stessa
    varianza (σ² dell'asse) della deriva del simulatore a una stagione.
    I congelamenti s13-1 (S13, S14) restano con la deriva di allora."""
    from src.simulazione import valuta_preregistrata as V
    ris = S.RisolutoreForze.da_db()
    ax = ris.assi
    cong = {"protocollo": V.VERSIONE_PROTOCOLLO, "deriva": V._assi(ris.stima, ris.stima_id)}
    assert cong["deriva"]["sigma_forza"] == ax["sigma_forza"] and cong["deriva"]["sigma_stile"] == ax["sigma_stile"]
    assert cong["deriva"]["rho"] == RHO and cong["deriva"]["cursore_richiamo"] == 1.0
    K, R = 36, 4000
    rng = np.random.default_rng(5)
    att_b = np.linspace(-0.4, 0.4, K); dif_b = np.linspace(-0.3, 0.35, K)
    F, St = [], []
    for _ in range(R):
        z = rng.standard_normal((2, K)); z = (z - z.mean(1, keepdims=True)) * math.sqrt(K / (K - 1))
        a, d = V.passo_deriva(cong, att_b, dif_b, z)
        a2, d2 = S.passo_assi(att_b, dif_b, z[0], z[1], 1.0, 1.0, ax["sigma_forza"], ax["sigma_stile"])
        assert np.array_equal(a, a2) and np.array_equal(d, d2)
        F.append(a + d); St.append(a - d)
    F, St = np.array(F), np.array(St)
    assert np.allclose(F.mean(0), RHO * (att_b + dif_b), atol=4 * ax["sigma_forza"] / math.sqrt(R))
    assert np.allclose(St.mean(0), RHO * (att_b - dif_b), atol=4 * ax["sigma_stile"] / math.sqrt(R))
    assert F.var(0).mean() == pytest.approx(ax["sigma_forza"] ** 2, rel=0.05)
    assert St.var(0).mean() == pytest.approx(ax["sigma_stile"] ** 2, rel=0.05)
    vecchio = {"protocollo": V.PROTOCOLLO_S13, "deriva": {"sigma_componente": 0.0255}}
    z = rng.standard_normal((2, K))
    a, d = V.passo_deriva(vecchio, att_b, dif_b, z)
    assert np.array_equal(a, att_b + 0.0255 * z[0]) and np.array_equal(d, dif_b + 0.0255 * z[1])


# ── Protezione su σ_stile ────────────────────────────────────────────────────

class _StimaFinta:
    """Stima costruita: una stagione, 4 squadre, covarianza diagonale."""
    def __init__(self, att, dif, se2):
        self.stagioni, self.squadre = [12], [1, 2, 3, 4]
        self.att, self.dif = np.array([att]), np.array([dif])
        self.cov = np.eye(8) * se2

        class L:
            @staticmethod
            def att(s, j): return j
            @staticmethod
            def dif(s, j): return 4 + j
        self.layout = L


@pytest.mark.parametrize("dif, se2", [
    ([0.2, -0.1, 0.0, -0.1], 0.0),      # stile identicamente nullo: varianza vera 0
    ([0.2, -0.1, 0.0, -0.1], 0.5),      # errore standard più grande della dispersione: varianza vera negativa
    ([0.205, -0.095, 0.0, -0.11], 0.0), # stile minuscolo: sotto la soglia
])
def test_sigma_stile_si_ferma_sotto_la_soglia(dif, se2, monkeypatch):
    st = _StimaFinta([0.2, -0.1, 0.0, -0.1], dif, se2)
    monkeypatch.setattr(S, "sigma_deriva", lambda stima: 0.0255)
    ris = S.RisolutoreForze(st, 99, {}, {})
    with pytest.raises(S.SimulazioneNonPossibile, match="sotto la soglia"):
        ris.assi


def test_sigma_stile_sopra_la_soglia_passa(monkeypatch):
    st = _StimaFinta([0.2, -0.1, 0.0, -0.1], [0.1, 0.0, -0.05, -0.05], 0.0)
    monkeypatch.setattr(S, "sigma_deriva", lambda stima: 0.0255)
    ax = S.RisolutoreForze(st, 99, {}, {}).assi
    assert ax["sd_vera_stile"] >= S.SD_STILE_MINIMA and ax["sigma_stile"] > 0
