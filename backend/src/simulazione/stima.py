"""
Passo 1a: modello statico della media dei gol, stimato per quasi-verosimiglianza
Poisson.

Forze costanti sulle 12 stagioni, intercetta per stagione. È il modello di
riferimento: deve fallire il test di Pullsar per era, che il modello dinamico
(passo 1b) dovrà passare.

Deviazione dalla spec (vedi docs/simulatore-spec.md, sezione 10): i gol sono
sottodispersi rispetto alla Poisson (φ ≈ 0,69), quindi la Poisson è usata come
quasi-verosimiglianza per la sola media log-lineare, che resta stimata in modo
consistente. La correzione Dixon-Coles è disattivata (ρ = 0): stimata, finisce
contro il limite di ammissibilità perché assorbe la cattiva specificazione
delle marginali. Gli errori standard sono robusti (sandwich sulle partite). La
pmf completa si sceglie prima del passo 3 (motore).

Modello al 90' per la partita p fra i (casa) e j (trasferta), stagione s,
con casa_p = 0 in campo neutro:

    log λc = μ_s + att_i − dif_j + h_att · casa_p
    log λt = μ_s + att_j − dif_i − h_dif · casa_p
    p90(x, y) = Pois(x; λc) · Pois(y; λt) · τ_ρ(x, y)            (Dixon-Coles)

Vincoli: Σ att = Σ dif = 0. h_att e h_dif sono identificati separatamente
grazie alle partite in campo neutro.

Supplementari, necessari per la verosimiglianza delle partite ai rigori (il
90' non è scritto): incrementi (e, f) con densità proporzionale a
Pois(e; r λc/3) · Pois(f; r λt/3) · κ^[e = f]. r = 1 è il puro scalamento
30/90; κ < 1 riduce le parità rispetto alle Poisson indipendenti.

Ogni partita contribuisce  log Σ_candidati p90(c, d) · pET(e, f)^[supplementari]
(vedi dati.Risultato.candidati_90).

Derivate. η_c ed η_t sono lineari nei parametri, quindi gradiente ed hessiana
si ottengono per regola della catena dalle derivate di ogni partita rispetto
ai suoi 5 scalari locali z = (η_c, η_t, ρ, log r, log κ). Queste si calcolano
per differenze finite centrali, vettorizzate su tutte le partite: il costo
non dipende dal numero di parametri (servirà al passo 1b).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from src.simulazione.dati import Caso, Storico, rotazione_formazioni

K_ET = 16          # troncamento della somma sulle parità nei supplementari
_LG = np.array([math.lgamma(k + 1) for k in range(64)])
_H1 = 1e-5         # passo per il gradiente locale
_H2 = 1e-3         # passo per l'hessiana locale
N_LOCALI = 5       # eta_c, eta_t, rho, log_r, log_kappa


# ── Dati in forma vettoriale ─────────────────────────────────────────────────

@dataclass(frozen=True)
class DatiStima:
    stagioni: tuple[int, ...]
    squadre: tuple[int, ...]
    stag: np.ndarray          # (n,) indice di stagione
    casa: np.ndarray          # (n,) indice di squadra
    tras: np.ndarray
    home: np.ndarray          # (n,) 1.0 se si gioca in casa, 0.0 se neutro
    cx: np.ndarray            # (n, C) candidati al 90'
    cy: np.ndarray
    ce: np.ndarray            # (n, C) gol dei supplementari per candidato
    cf: np.ndarray
    cet: np.ndarray           # (n, C) bool: supplementari giocati
    cmask: np.ndarray         # (n, C) bool: candidato valido
    rotazione: np.ndarray     # (n,) 1.0 nella prima fase a gironi della Champions (spec 10.10)

    @property
    def n(self) -> int:
        return len(self.casa)


def prepara(storico: Storico) -> DatiStima:
    P = storico.partite
    stagioni = tuple(sorted({p.stagione for p in P}))
    squadre = tuple(sorted({p.casa for p in P} | {p.trasferta for p in P}))
    si = {s: k for k, s in enumerate(stagioni)}
    ti = {t: k for k, t in enumerate(squadre)}
    C = max(len(p.risultato.candidati_90()) for p in P)
    n = len(P)
    cx, cy, ce, cf = (np.zeros((n, C), dtype=np.int64) for _ in range(4))
    cet = np.zeros((n, C), dtype=bool)
    cmask = np.zeros((n, C), dtype=bool)
    for k, p in enumerate(P):
        r = p.risultato
        et = r.caso is not Caso.REGOLAMENTARE
        for c, (x, y) in enumerate(r.candidati_90()):
            e, f = r.gol_supplementari((x, y))
            cx[k, c], cy[k, c], ce[k, c], cf[k, c] = x, y, e, f
            cet[k, c] = et
            cmask[k, c] = True
    return DatiStima(
        stagioni=stagioni, squadre=squadre,
        stag=np.array([si[p.stagione] for p in P]),
        casa=np.array([ti[p.casa] for p in P]),
        tras=np.array([ti[p.trasferta] for p in P]),
        home=np.array([0.0 if p.neutro else 1.0 for p in P]),
        cx=cx, cy=cy, ce=ce, cf=cf, cet=cet, cmask=cmask,
        rotazione=np.array([1.0 if rotazione_formazioni(p.competizione, p.giornata) else 0.0 for p in P]),
    )


# ── Verosimiglianza per partita in funzione degli scalari locali ─────────────

def _log_ptie_et(nc: np.ndarray, nt: np.ndarray) -> np.ndarray:
    """log Σ_k Pois(k; nc) Pois(k; nt), troncata a K_ET."""
    k = np.arange(K_ET + 1)
    lt = (k[None, :] * (np.log(nc)[:, None] + np.log(nt)[:, None])
          - nc[:, None] - nt[:, None] - 2 * _LG[k][None, :])
    m = lt.max(axis=1, keepdims=True)
    return (m + np.log(np.exp(lt - m).sum(axis=1, keepdims=True)))[:, 0]


def _tau(x, y, lc, lt, rho):
    """Correzione Dixon-Coles cella per cella (broadcast su (n, C))."""
    lc, lt, rho = lc[:, None], lt[:, None], rho[:, None]
    t = np.ones(np.broadcast_shapes(x.shape, lc.shape))
    t = np.where((x == 0) & (y == 0), 1 - lc * lt * rho, t)
    t = np.where((x == 0) & (y == 1), 1 + lc * rho, t)
    t = np.where((x == 1) & (y == 0), 1 + lt * rho, t)
    t = np.where((x == 1) & (y == 1), 1 - rho, t)
    return t


def loglik_partite(z: np.ndarray, D: DatiStima) -> np.ndarray:
    """Log-verosimiglianza di ogni partita. z: (n, 5). -inf se τ non valida."""
    ec, et_, rho, lr, lk = z.T
    lc, lt = np.exp(ec), np.exp(et_)
    valida = ((1 - lc * lt * rho) > 0) & ((1 + lc * rho) > 0) & ((1 + lt * rho) > 0) & ((1 - rho) > 0)

    x, y = D.cx, D.cy
    lp = (x * ec[:, None] - lc[:, None] - _LG[x]
          + y * et_[:, None] - lt[:, None] - _LG[y])
    with np.errstate(divide="ignore", invalid="ignore"):
        lp = lp + np.log(np.where(valida[:, None], _tau(x, y, lc, lt, rho), 1.0))

    # Supplementari
    r = np.exp(lr)
    nc, nt = r * lc / 3.0, r * lt / 3.0
    kappa = np.exp(lk)
    ptie = np.exp(_log_ptie_et(nc, nt))
    logZ = np.log1p((kappa - 1) * ptie)
    e, f = D.ce, D.cf
    let = (e * np.log(nc)[:, None] - nc[:, None] - _LG[e]
           + f * np.log(nt)[:, None] - nt[:, None] - _LG[f]
           + (e == f) * lk[:, None] - logZ[:, None])
    lp = lp + np.where(D.cet, let, 0.0)
    lp = np.where(D.cmask, lp, -np.inf)

    m = lp.max(axis=1)
    out = m + np.log(np.exp(lp - m[:, None]).sum(axis=1))
    return np.where(valida, out, -np.inf)


def derivate_locali(z: np.ndarray, D: DatiStima):
    """Gradiente (n, 5) ed hessiana (n, 5, 5) per partita, differenze centrali."""
    n = z.shape[0]
    f0 = loglik_partite(z, D)
    g = np.zeros((n, N_LOCALI))
    H = np.zeros((n, N_LOCALI, N_LOCALI))

    def f(da: dict[int, float]) -> np.ndarray:
        zz = z.copy()
        for a, v in da.items():
            zz[:, a] += v
        return loglik_partite(zz, D)

    for a in range(N_LOCALI):
        g[:, a] = (f({a: _H1}) - f({a: -_H1})) / (2 * _H1)
        H[:, a, a] = (f({a: _H2}) - 2 * f0 + f({a: -_H2})) / _H2 ** 2
        for b in range(a):
            v = (f({a: _H2, b: _H2}) - f({a: _H2, b: -_H2})
                 - f({a: -_H2, b: _H2}) + f({a: -_H2, b: -_H2})) / (4 * _H2 ** 2)
            H[:, a, b] = H[:, b, a] = v
    return f0, g, H


# ── Parametrizzazione ────────────────────────────────────────────────────────

def _base_somma_zero(K: int) -> np.ndarray:
    """Base ortonormale (K × K-1) del sottospazio Σ = 0."""
    M = np.eye(K) - 1.0 / K
    q, _ = np.linalg.qr(M)
    return q[:, : K - 1]


@dataclass
class Parametrizzazione:
    S: int
    K: int
    Q: np.ndarray = field(init=False)

    def __post_init__(self):
        self.Q = _base_somma_zero(self.K)

    # Vettore libero u: [μ (S), α (K-1), β (K-1), h_att, h_dif, ρ, log r, log κ]
    @property
    def P(self) -> int:
        return self.S + 2 * (self.K - 1) + 5

    def indici(self) -> dict[str, int | slice]:
        S, K = self.S, self.K
        a0, b0 = S, S + K - 1
        h0 = S + 2 * (K - 1)
        return {"mu": slice(0, S), "alpha": slice(a0, b0), "beta": slice(b0, h0),
                "h_att": h0, "h_dif": h0 + 1, "rho": h0 + 2, "log_r": h0 + 3, "log_kappa": h0 + 4}

    def disegno(self, D: DatiStima) -> tuple[np.ndarray, np.ndarray]:
        """Matrici (n × P) tali che η_c = Ac u, η_t = At u."""
        ix = self.indici()
        n = D.n
        Ac = np.zeros((n, self.P))
        At = np.zeros((n, self.P))
        Ac[np.arange(n), D.stag] = 1.0
        At[np.arange(n), D.stag] = 1.0
        Ac[:, ix["alpha"]] = self.Q[D.casa]
        Ac[:, ix["beta"]] = -self.Q[D.tras]
        At[:, ix["alpha"]] = self.Q[D.tras]
        At[:, ix["beta"]] = -self.Q[D.casa]
        Ac[:, ix["h_att"]] = D.home
        At[:, ix["h_dif"]] = -D.home
        return Ac, At

    def naturale(self) -> tuple[np.ndarray, list[str]]:
        """Matrice M (P_nat × P) con θ_nat = M u, ed etichette di θ_nat."""
        ix = self.indici()
        S, K = self.S, self.K
        Pn = S + 2 * K + 5
        M = np.zeros((Pn, self.P))
        M[:S, ix["mu"]] = np.eye(S)
        M[S:S + K, ix["alpha"]] = self.Q
        M[S + K:S + 2 * K, ix["beta"]] = self.Q
        for k, nome in enumerate(["h_att", "h_dif", "rho", "log_r", "log_kappa"]):
            M[S + 2 * K + k, ix[nome]] = 1.0
        etichette = ([f"mu[{s}]" for s in range(S)] + [f"att[{k}]" for k in range(K)]
                     + [f"dif[{k}]" for k in range(K)] + ["h_att", "h_dif", "rho", "log_r", "log_kappa"])
        return M, etichette


# ── Stima ────────────────────────────────────────────────────────────────────

@dataclass
class Stima:
    stagioni: list[int]
    squadre: list[int]
    mu: np.ndarray
    att: np.ndarray
    dif: np.ndarray
    h_att: float
    h_dif: float
    rho: float
    r_et: float
    kappa_tie: float
    cov: np.ndarray
    """Covarianza robusta (sandwich H⁻¹ B H⁻¹, B = Σ_partite s sᵀ) su
    [μ (S), att (K), dif (K), h_att, h_dif, ρ, log r, log κ]; zero sui fissati.
    Valida anche se la varianza Poisson è mal specificata."""
    cov_modello: np.ndarray
    """Inversa dell'informazione osservata Poisson (corretta solo se φ = 1)."""
    phi: float
    """Dispersione di Pearson dei gol al 90' per lato (Poisson: 1)."""
    loglik: float
    n_partite: int
    n_parametri_liberi: int
    iterazioni: int
    gradiente_max: float
    fissati: list[str]

    @property
    def forza(self) -> np.ndarray:
        """att + dif: determina il divario fra le squadre (vedi spec, sezione 3)."""
        return self.att + self.dif

    def se_forza(self) -> np.ndarray:
        S, K = len(self.stagioni), len(self.squadre)
        A = np.zeros((K, self.cov.shape[0]))
        A[:, S:S + K] = np.eye(K)
        A[:, S + K:S + 2 * K] = np.eye(K)
        return np.sqrt(np.einsum("ij,jk,ik->i", A, self.cov, A))

    def lambdas(self, casa_id: int, trasferta_id: int, stagione: int, neutro: bool) -> tuple[float, float]:
        i, j = self.squadre.index(casa_id), self.squadre.index(trasferta_id)
        m = self.mu[self.stagioni.index(stagione)]
        h = 0.0 if neutro else 1.0
        return (math.exp(m + self.att[i] - self.dif[j] + self.h_att * h),
                math.exp(m + self.att[j] - self.dif[i] - self.h_dif * h))

    def riga_eta(self, stagione: int, attacca: int, difende: int, casa: float, segno_h: float) -> np.ndarray:
        """Gradiente di η = μ_s + att_attacca − dif_difende ± h·casa nei parametri
        naturali [μ (S), att (K), dif (K), h_att, h_dif, ρ, log r, log κ]."""
        S, K = len(self.stagioni), len(self.squadre)
        r = np.zeros(S + 2 * K + 5)
        r[self.stagioni.index(stagione)] = 1.0
        r[S + self.squadre.index(attacca)] = 1.0
        r[S + K + self.squadre.index(difende)] = -1.0
        if segno_h > 0:
            r[S + 2 * K] = casa
        else:
            r[S + 2 * K + 1] = -casa
        return r

    def to_dict(self) -> dict:
        se = np.sqrt(np.diag(self.cov))
        S, K = len(self.stagioni), len(self.squadre)
        return {
            "modello": "dixon-coles statico",
            "stagioni": self.stagioni,
            "mu": {str(s): float(v) for s, v in zip(self.stagioni, self.mu)},
            "squadre": [
                {"id": t, "att": float(self.att[k]), "dif": float(self.dif[k]),
                 "se_att": float(se[S + k]), "se_dif": float(se[S + K + k])}
                for k, t in enumerate(self.squadre)
            ],
            "h_att": self.h_att, "h_dif": self.h_dif, "rho": self.rho,
            "r_et": self.r_et, "kappa_tie": self.kappa_tie, "phi": self.phi,
            "loglik": self.loglik, "n_partite": self.n_partite,
            "n_parametri_liberi": self.n_parametri_liberi,
            "iterazioni": self.iterazioni, "gradiente_max": self.gradiente_max,
            "fissati": self.fissati,
        }

    def salva_json(self, path: Path | str) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")


class Modello:
    """Verosimiglianza, gradiente ed hessiana nei parametri liberi u."""

    def __init__(self, D: DatiStima):
        self.D = D
        self.par = Parametrizzazione(len(D.stagioni), len(D.squadre))
        self.Ac, self.At = self.par.disegno(D)
        ix = self.par.indici()
        self._scalari = [ix["rho"], ix["log_r"], ix["log_kappa"]]

    def locali(self, u: np.ndarray) -> np.ndarray:
        z = np.empty((self.D.n, N_LOCALI))
        z[:, 0] = self.Ac @ u
        z[:, 1] = self.At @ u
        for a, k in enumerate(self._scalari, start=2):
            z[:, a] = u[k]
        return z

    def loglik(self, u: np.ndarray) -> float:
        return float(loglik_partite(self.locali(u), self.D).sum())

    def contributi_gradiente(self, u: np.ndarray) -> np.ndarray:
        """Gradiente di ogni partita rispetto a u: matrice (n × P)."""
        _, g, _ = derivate_locali(self.locali(u), self.D)
        s = self.Ac * g[:, [0]] + self.At * g[:, [1]]
        for a, k in enumerate(self._scalari, start=2):
            s[:, k] += g[:, a]
        return s

    def lambdas(self, u: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        z = self.locali(u)
        return np.exp(z[:, 0]), np.exp(z[:, 1])

    def gradiente_hessiana(self, u: np.ndarray):
        f0, g, H = derivate_locali(self.locali(u), self.D)
        dense = [self.Ac, self.At]
        grad = self.Ac.T @ g[:, 0] + self.At.T @ g[:, 1]
        hess = np.zeros((self.par.P, self.par.P))
        for a in range(2):
            for b in range(2):
                hess += dense[a].T @ (H[:, a, b][:, None] * dense[b])
        for a, ka in enumerate(self._scalari, start=2):
            grad[ka] += g[:, a].sum()
            for b in range(2):
                v = dense[b].T @ H[:, a, b]
                hess[ka, :] += v
                hess[:, ka] += v
            for b, kb in enumerate(self._scalari, start=2):
                hess[ka, kb] += H[:, a, b].sum()
        return float(f0.sum()), grad, hess

    def iniziale(self) -> np.ndarray:
        u = np.zeros(self.par.P)
        ix = self.par.indici()
        tot = (self.D.cx[:, 0] + self.D.cy[:, 0]).astype(float)
        for s in range(self.par.S):
            u[ix["mu"].start + s] = math.log(tot[self.D.stag == s].mean() / 2)
        return u


def stima_statica(storico: Storico, *, h_dif_libero: bool = True, rho_libero: bool = False,
                  kappa_libero: bool = True, r_libero: bool = True,
                  max_iter: int = 100, tol: float = 1e-10) -> Stima:
    """Quasi-verosimiglianza Poisson per Newton smorzato con ricerca lineare.

    I parametri non liberi restano al valore neutro: h_dif = 0 (fattore campo
    solo su λ_casa, la forma della spec), ρ = 0, κ = 1, r = 1. ρ è fisso di
    default: vedi l'intestazione del modulo.
    """
    D = prepara(storico)
    mod = Modello(D)
    ix = mod.par.indici()
    fissati = [nome for nome, libero in [("h_dif", h_dif_libero), ("rho", rho_libero),
                                         ("log_kappa", kappa_libero), ("log_r", r_libero)] if not libero]
    liberi = np.ones(mod.par.P, dtype=bool)
    for nome in fissati:
        liberi[ix[nome]] = False

    u = mod.iniziale()
    ll = mod.loglik(u)
    if not np.isfinite(ll):
        raise RuntimeError("punto iniziale non ammissibile")
    it = 0
    for it in range(1, max_iter + 1):
        ll, g, H = mod.gradiente_hessiana(u)
        gf, Hf = g[liberi], H[np.ix_(liberi, liberi)]
        # Direzione di Newton su −H; se non è definita positiva, smorza.
        lam = 0.0
        while True:
            try:
                L = np.linalg.cholesky(-Hf + lam * np.eye(len(gf)))
                break
            except np.linalg.LinAlgError:
                lam = max(1e-6, lam * 10)
        delta = np.linalg.solve(L.T, np.linalg.solve(L, gf))
        decremento = float(gf @ delta)
        if decremento < tol:
            break
        t = 1.0
        while t > 1e-10:
            un = u.copy()
            un[liberi] += t * delta
            lln = mod.loglik(un)
            if np.isfinite(lln) and lln >= ll + 1e-4 * t * decremento:
                break
            t /= 2
        else:
            raise RuntimeError("ricerca lineare fallita")
        u = un
    else:
        raise RuntimeError(f"Newton non converge in {max_iter} iterazioni")

    ll, g, H = mod.gradiente_hessiana(u)
    Hf = H[np.ix_(liberi, liberi)]
    Vf = np.linalg.inv(-Hf)
    sc = mod.contributi_gradiente(u)[:, liberi]
    Rf = Vf @ (sc.T @ sc) @ Vf
    V = np.zeros((mod.par.P, mod.par.P))
    R = np.zeros_like(V)
    V[np.ix_(liberi, liberi)] = Vf
    R[np.ix_(liberi, liberi)] = Rf
    M, _ = mod.par.naturale()
    nat = M @ u
    cov_modello = M @ V @ M.T
    cov = M @ R @ M.T
    phi = dispersione_pearson(D, *mod.lambdas(u), n_parametri_media=mod.par.S + 2 * (mod.par.K - 1) + 2)
    S, K = mod.par.S, mod.par.K
    return Stima(
        stagioni=list(D.stagioni), squadre=list(D.squadre),
        mu=nat[:S], att=nat[S:S + K], dif=nat[S + K:S + 2 * K],
        h_att=float(nat[S + 2 * K]), h_dif=float(nat[S + 2 * K + 1]),
        rho=float(nat[S + 2 * K + 2]), r_et=float(math.exp(nat[S + 2 * K + 3])),
        kappa_tie=float(math.exp(nat[S + 2 * K + 4])),
        cov=cov, cov_modello=cov_modello, phi=phi,
        loglik=ll, n_partite=D.n, n_parametri_liberi=int(liberi.sum()),
        iterazioni=it, gradiente_max=float(np.abs(g[liberi]).max()), fissati=fissati,
    )


def dispersione_pearson(D: DatiStima, lc: np.ndarray, lt: np.ndarray, n_parametri_media: int) -> float:
    """φ = Σ (y − λ)² / λ / (N − p) sui gol al 90' per lato, partite con 90'
    osservato (le censurate sono l'1,2% e hanno candidati multipli)."""
    oss = D.cmask.sum(axis=1) == 1
    y = np.concatenate([D.cx[oss, 0], D.cy[oss, 0]]).astype(float)
    lam = np.concatenate([lc[oss], lt[oss]])
    return float(np.sum((y - lam) ** 2 / lam) / (len(y) - n_parametri_media))
