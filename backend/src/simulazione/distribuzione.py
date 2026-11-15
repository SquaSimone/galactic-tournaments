"""
Distribuzione condizionata dei gol al 90' per lato (passo 3, spec 10.1).

Famiglia parametrizzata sulla media:

    p(y | λ) ∝ Pois(y; λ*) · exp(w(y)),   con λ* tale che E[y] = λ,

con log-pesi lineari nei parametri di forma, w = F δ (`Forma`):
- Poisson: nessun parametro.
- COM-Poisson: w(y) = −(ν − 1) log y!, un parametro.
- Poisson pesata (K): log-pesi liberi γ_2..γ_K (K − 1 parametri), γ_0 = γ_1 = 0,
  e coda che prosegue linearmente: γ_y = γ_K + (y − K)(γ_K − γ_{K−1}) per y > K.
  Livello e inclinazione lineare dei log-pesi sono assorbiti esattamente dalla
  normalizzazione e da λ*, quindi vanno fissati. La variante con coda a peso 1
  (γ_y = 0 oltre K, K + 1 parametri) è formalmente identificata ma ha due
  direzioni quasi piatte quando sopra K resta poca massa, e la stima diverge.
  δ = 0 è la Poisson.

Parametrizzazione sulla media: E[y] è crescente in log λ* (famiglia
esponenziale). L'inversione λ → λ* parte da una griglia in log λ* e si
completa con passi di Newton esatti. La griglia copre medie da MEDIA_MIN a
MEDIA_MAX; λ fuori da quell'intervallo solleva un errore invece di estrapolare.

Un vettore unico di pesi NON implica dispersione costante: la curva φ(λ)
implicata va confrontata con quella osservata (`dispersione_implicata`).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

Y_MAX = 30                     # supporto troncato: P(y > 30) trascurabile per λ ≤ 10
MEDIA_MIN, MEDIA_MAX = 0.1, 10.0
_Y = np.arange(Y_MAX + 1)
_LG = np.array([math.lgamma(k + 1) for k in _Y])


class FuoriGriglia(ValueError):
    """Media fuori dall'intervallo coperto dall'inversione."""


@dataclass
class Famiglia:
    """Poisson(λ*) · exp(w(y)) parametrizzata sulla media."""
    logpesi: np.ndarray
    nome: str = ""
    _griglia_logm: np.ndarray = field(init=False, repr=False)
    _griglia_loglstar: np.ndarray = field(init=False, repr=False)

    def __post_init__(self):
        w = np.zeros(Y_MAX + 1)
        lp = np.asarray(self.logpesi, dtype=float)
        w[:len(lp)] = lp
        self.logpesi = w
        # Griglia su log λ*: estesa finché le medie coprono [MEDIA_MIN, MEDIA_MAX].
        ll = np.linspace(math.log(0.005), math.log(1e5), 900)
        lm = np.log(self._media_da_loglstar(ll))
        if not (np.all(np.diff(lm) > 0) and lm[0] < math.log(MEDIA_MIN) and lm[-1] > math.log(MEDIA_MAX)):
            raise ValueError(f"griglia di inversione non valida per {self.nome or 'la famiglia'}")
        self._griglia_logm, self._griglia_loglstar = lm, ll

    # ── costruttori ─────────────────────────────────────────────────────────
    @classmethod
    def poisson(cls) -> "Famiglia":
        return cls(np.zeros(1), "poisson")

    @classmethod
    def com_poisson(cls, nu: float) -> "Famiglia":
        return cls(-(nu - 1) * _LG, f"com-poisson nu={nu:.3f}")

    # ── inversione ──────────────────────────────────────────────────────────
    def _logpmf_da_loglstar(self, ll: np.ndarray) -> np.ndarray:
        a = _Y[None, :] * ll[:, None] - _LG[None, :] + self.logpesi[None, :]
        m = a.max(axis=1, keepdims=True)
        return a - (m + np.log(np.exp(a - m).sum(axis=1, keepdims=True)))

    def _media_da_loglstar(self, ll: np.ndarray) -> np.ndarray:
        return np.exp(self._logpmf_da_loglstar(ll)) @ _Y

    def copertura(self) -> tuple[float, float]:
        """Intervallo di medie coperto dalla griglia di inversione."""
        return float(math.exp(self._griglia_logm[0])), float(math.exp(self._griglia_logm[-1]))

    def loglstar(self, lam: np.ndarray) -> np.ndarray:
        """log λ* tale che E[y] = λ: interpolazione sulla griglia come punto di
        partenza, poi Newton esatto (dE/d log λ* = Var[y], famiglia
        esponenziale). L'interpolazione da sola renderebbe la verosimiglianza
        lineare a tratti nei parametri di forma, e le derivate numeriche della
        stima ne raccoglierebbero le pieghe."""
        lam = np.asarray(lam, float)
        if lam.min() < MEDIA_MIN or lam.max() > MEDIA_MAX:
            raise FuoriGriglia(f"medie in [{lam.min():.3f}, {lam.max():.3f}] fuori da [{MEDIA_MIN}, {MEDIA_MAX}]")
        ll = np.interp(np.log(lam), self._griglia_logm, self._griglia_loglstar)
        for _ in range(4):
            p = np.exp(self._logpmf_da_loglstar(ll))
            m = p @ _Y
            v = p @ (_Y ** 2) - m ** 2
            ll = ll - (m - lam) / v
        return ll

    # ── pmf ─────────────────────────────────────────────────────────────────
    def logpmf_tabella(self, lam: np.ndarray) -> np.ndarray:
        """log p(y | λ) per y = 0..Y_MAX, forma (n, Y_MAX + 1)."""
        return self._logpmf_da_loglstar(self.loglstar(lam))

    def logpmf(self, y: np.ndarray, lam: np.ndarray) -> np.ndarray:
        t = self.logpmf_tabella(lam)
        return t[np.arange(len(t)), np.asarray(y, int)]

    def media_varianza(self, lam: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        p = np.exp(self.logpmf_tabella(lam))
        m = p @ _Y
        return m, p @ (_Y ** 2) - m ** 2


# ── Forme: log-pesi lineari nei parametri ────────────────────────────────────

@dataclass(frozen=True)
class Forma:
    """Log-pesi w = F δ sui conteggi 0..Y_MAX."""
    nome: str
    F: np.ndarray  # (Y_MAX + 1, p)

    @property
    def p(self) -> int:
        return self.F.shape[1]

    def famiglia(self, delta) -> Famiglia:
        delta = np.asarray(delta, float)
        w = self.F @ delta if self.p else np.zeros(Y_MAX + 1)
        return Famiglia(w, f"{self.nome} {np.round(delta, 3).tolist()}")

    @classmethod
    def poisson(cls) -> "Forma":
        return cls("poisson", np.zeros((Y_MAX + 1, 0)))

    @classmethod
    def com_poisson(cls) -> "Forma":
        """δ = ν − 1."""
        return cls("com-poisson", -_LG[:, None].copy())

    @classmethod
    def pesata(cls, K: int) -> "Forma":
        """Parametri γ_2..γ_K; γ_0 = γ_1 = 0; coda lineare oltre K."""
        if K < 2:
            raise ValueError("K deve essere almeno 2")
        F = np.zeros((Y_MAX + 1, K - 1))
        for j in range(2, K + 1):
            F[j, j - 2] = 1.0
        oltre = _Y > K
        d = (_Y - K)[oltre]
        F[oltre, K - 2] += 1.0 + d          # γ_K (1 + (y − K))
        if K - 1 >= 2:
            F[oltre, K - 3] -= d            # − γ_{K−1} (y − K)
        return cls(f"poisson pesata K={K}", F)


def gradiente_forma(forma: Forma, delta: np.ndarray, y: np.ndarray, lam: np.ndarray,
                    pesi: np.ndarray | None = None) -> np.ndarray:
    """Gradiente della log-verosimiglianza rispetto a δ, a medie λ fissate.

    Con log p = y ℓ* − log y! + w(y) − log Z(ℓ*) e ℓ* che si muove per tenere
    E[y] = λ (dℓ*/dδ_j = −Cov(y, A_j) / Var(y), A_j = colonna j di F):
        g_j = Σ_i [A_j(y_i) − E_i[A_j] − (y_i − λ_i) Cov_i(y, A_j) / V_i].
    """
    y = np.asarray(y, int)
    P = np.exp(forma.famiglia(delta).logpmf_tabella(lam))
    V = P @ (_Y ** 2) - lam ** 2
    EA = P @ forma.F                                  # (n, p)
    EYA = P @ (_Y[:, None] * forma.F)                 # (n, p)
    cov = EYA - lam[:, None] * EA
    contributi = forma.F[y] - EA - ((y - lam) / V)[:, None] * cov
    return (contributi if pesi is None else pesi[:, None] * contributi).sum(axis=0)


# ── Stima condizionata alle medie (primo stadio) ────────────────────────────

@dataclass(frozen=True)
class StimaFamiglia:
    forma: Forma
    parametri: np.ndarray
    famiglia: Famiglia
    loglik: float
    iterazioni: int
    hessiana: np.ndarray


def stima_famiglia(y: np.ndarray, lam: np.ndarray, forma: Forma, pesi: np.ndarray | None = None,
                   max_iter: int = 60, tol: float = 1e-9) -> StimaFamiglia:
    """Massima verosimiglianza dei parametri di forma con le medie λ fissate.
    Newton smorzato: gradiente analitico, hessiana per differenze del gradiente."""
    y = np.asarray(y, int)
    lam = np.asarray(lam, float)
    n = forma.p
    par = np.zeros(n)

    def obj(d):
        try:
            lp = forma.famiglia(d).logpmf(y, lam)
            return float(lp.sum() if pesi is None else (pesi * lp).sum())
        except ValueError:
            return -math.inf

    f0 = obj(par)
    H = np.zeros((n, n))
    it = 0
    for it in range(1, max_iter + 1):
        if n == 0:
            break
        g = gradiente_forma(forma, par, y, lam, pesi)
        h = 1e-5
        for a in range(n):
            e = np.zeros(n); e[a] = h
            H[:, a] = (gradiente_forma(forma, par + e, y, lam, pesi)
                       - gradiente_forma(forma, par - e, y, lam, pesi)) / (2 * h)
        H = (H + H.T) / 2
        lam_d = 0.0
        while True:
            try:
                Lc = np.linalg.cholesky(-H + lam_d * np.eye(n))
                break
            except np.linalg.LinAlgError:
                lam_d = max(1e-6, lam_d * 10)
        d = np.linalg.solve(Lc.T, np.linalg.solve(Lc, g))
        dec = float(g @ d)
        if dec < tol:
            break
        t = 1.0
        while t > 1e-10:
            fn = obj(par + t * d)
            if fn >= f0 + 1e-4 * t * dec:
                break
            t /= 2
        else:
            raise RuntimeError("ricerca lineare fallita nella stima della forma")
        par, f0 = par + t * d, fn
    else:
        raise RuntimeError(f"stima della forma non converge in {max_iter} iterazioni")
    return StimaFamiglia(forma, par, forma.famiglia(par), f0, it, H)


def dispersione_implicata(fam: Famiglia, lam: np.ndarray) -> np.ndarray:
    """Var/media implicata dalla famiglia per ciascun λ."""
    m, v = fam.media_varianza(lam)
    return v / m
