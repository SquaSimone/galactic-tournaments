"""
Passo 1b: forze variabili nel tempo (spec, sezione 4).

Media al 90' come nel passo 1a, con forze per squadra e stagione:

    log λc = μ_s + att_{i,s} − dif_{j,s} + h_att · casa
    log λt = μ_s + att_{j,s} − dif_{i,s} − h_dif · casa

Vincoli: Σ_i att_{i,s} = Σ_i dif_{i,s} = 0 per ogni stagione (il livello della
lega in ogni stagione sta tutto in μ_s, libero). Gli incrementi fra stagioni
consecutive sono penalizzati (random walk):

    obiettivo(θ) = ℓ(θ) − Σ_{i,s} [ψ(att_{i,s} − att_{i,s−1}) + ψ(dif_{i,s} − dif_{i,s−1})]

con ψ gaussiana (δ²/2s²), t di Student (innovazioni a code pesanti, ammette
salti netti) o L1 lisciata (solo diagnostica: mostra dove il modello vuole i
salti). ℓ è la quasi-verosimiglianza Poisson non riscalata.

Ruolo di φ (sottodispersione, spec 10.1). L'obiettivo non riscalato ℓ − Σψ è
(1/φ volte) l'obiettivo corretto di quasi-verosimiglianza ℓ/φ + log prior con
prior ∝ exp(−ψ/φ). Per la gaussiana è N(0, φ s²); per la t con (ν, s) è una t
con ν' = (ν + 1)/φ − 1 gradi di libertà (vedi selezione.py). I parametri della
penalità si scelgono fuori campione (Dawid-Sebastiani), quindi assorbono φ e
le stime puntuali non dipendono da φ. φ entra nella covarianza di Laplace:
cov = φ · (−∇²obiettivo)⁻¹. Se la scala venisse scelta per verosimiglianza
marginale, φ tornerebbe a contare anche per le stime puntuali.

Rotazione delle formazioni (spec 10.10). Nella prima fase a gironi della
Champions Cup il vantaggio del favorito è attenuato da un termine dispari,
liscio e saturante nel divario di forza Δ = forza_casa − forza_trasferta
(forza = att + dif, senza campo):

    log λc −= o,   log λt += o,   o = ½ τ g(Δ / c),

con τ (tetto) stimato, c fissato (C_ROTAZIONE) e g dispari, liscia, con
massimo 1 (`forma_rotazione`): "tanh" (saturante) o "campana"
(x sech² x normalizzata, torna a 0 sui divari grandi). Il totale
log λc + log λt non cambia; la differenza dei log λ è ridotta al più di τ. Il termine non è
lineare nei parametri: gradiente e hessiana usano il suo Jacobiano esatto e il
termine di secondo ordine (g_t − g_c)·∇²o.

Implementazione. Ogni partita dipende da al più 11 parametri naturali; gradiente
ed hessiana si accumulano per indice nei parametri naturali e poi si
proiettano sul sottospazio a somma zero (θ = T u). Le derivate per partita
rispetto ai 5 scalari locali sono quelle del passo 1a.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from src.simulazione.dati import Storico, rotazione_formazioni
from src.simulazione.stima import (
    N_LOCALI,
    DatiStima,
    _base_somma_zero,
    derivate_locali,
    dispersione_pearson,
    loglik_partite,
    prepara,
)

SCALARI = ("h_att", "h_dif", "rho", "log_r", "log_kappa", "tetto_rotazione")
"""tetto_rotazione è in coda: le stime salvate prima del termine (dinamico-1)
si leggono aggiungendo uno zero in fondo a θ e u (persistenza.py)."""
SEGNO_DIVARIO = np.array([1.0, -1.0, 1.0, -1.0])
_MAX_CAMPANA = 0.4486295  # max di x sech² x (in x ≈ 0,7717)


def forma_rotazione(d, c: float, forma: str):
    """g(Δ/c) e derivate prime e seconde rispetto a Δ. g è dispari, liscia e
    limitata da 1: con forze manuali fuori dall'intervallo osservato il
    termine resta limitato (niente polinomi)."""
    x = np.asarray(d, dtype=float) / c
    t = np.tanh(x)
    s2 = 1.0 - t ** 2
    if forma == "tanh":
        return t, s2 / c, -2.0 * s2 * t / c ** 2
    if forma == "campana":
        A = _MAX_CAMPANA
        return (x * s2 / A, s2 * (1.0 - 2.0 * x * t) / (A * c),
                s2 * (-4.0 * t + 4.0 * x * t ** 2 - 2.0 * x * s2) / (A * c ** 2))
    raise ValueError(f"forma di rotazione sconosciuta: {forma!r}")
"""Δ = att_i − att_j + dif_i − dif_j sulle colonne 1-4 di ModelloDinamico.idx."""


# ── Penalità sugli incrementi ────────────────────────────────────────────────

@dataclass(frozen=True)
class Penalita:
    tipo: str
    """"gauss", "t" oppure "l1"."""
    s: float
    """Scala degli incrementi nell'obiettivo non riscalato (s² = σ²/φ)."""
    nu: float = 4.0
    """Gradi di libertà delle innovazioni t."""
    eps: float = 1e-3
    """Lisciatura della L1: |δ| ≈ √(δ² + ε²)."""

    def __post_init__(self):
        if self.tipo not in ("gauss", "t", "l1"):
            raise ValueError(f"tipo di penalità sconosciuto: {self.tipo!r}")
        if self.s <= 0 or self.nu <= 0 or self.eps <= 0:
            raise ValueError("s, nu ed eps devono essere positivi")

    def valori(self, d: np.ndarray, moltiplicatori: np.ndarray | float = 1.0):
        """ψ(δ), ψ'(δ), ψ''(δ) elemento per elemento. `moltiplicatori` scala s
        incremento per incremento (rotture di formato)."""
        s = self.s * np.asarray(moltiplicatori, dtype=float)
        if self.tipo == "gauss":
            return d ** 2 / (2 * s ** 2), d / s ** 2, np.broadcast_to(1 / s ** 2, d.shape).copy()
        if self.tipo == "t":
            c = self.nu * s ** 2
            k = (self.nu + 1) / 2
            q = c + d ** 2
            return k * np.log1p(d ** 2 / c), 2 * k * d / q, 2 * k * (c - d ** 2) / q ** 2
        r = np.sqrt(d ** 2 + self.eps ** 2)
        return (r - self.eps) / s, d / (r * s), self.eps ** 2 / (r ** 3 * s)

    def descrizione(self) -> dict:
        d = {"tipo": self.tipo, "s": self.s}
        if self.tipo == "t":
            d["nu"] = self.nu
        if self.tipo == "l1":
            d["eps"] = self.eps
        return d


# ── Disposizione dei parametri ───────────────────────────────────────────────

@dataclass
class Layout:
    """θ naturale: [μ (S), att (S×K), dif (S×K), h_att, h_dif, ρ, log r, log κ, τ].
    u libero:     [μ (S), α (S×(K−1)), β (S×(K−1)), stessi 6 scalari]."""
    S: int
    K: int
    Q: np.ndarray = field(init=False)

    def __post_init__(self):
        self.Q = _base_somma_zero(self.K)

    @property
    def Pn(self) -> int:
        return self.S + 2 * self.S * self.K + len(SCALARI)

    @property
    def Pu(self) -> int:
        return self.S + 2 * self.S * (self.K - 1) + len(SCALARI)

    def att(self, s, i):
        return self.S + s * self.K + i

    def dif(self, s, i):
        return self.S + self.S * self.K + s * self.K + i

    def scalare(self, nome: str) -> int:
        return self.S + 2 * self.S * self.K + SCALARI.index(nome)

    def scalare_u(self, nome: str) -> int:
        return self.S + 2 * self.S * (self.K - 1) + SCALARI.index(nome)

    def T(self) -> np.ndarray:
        S, K = self.S, self.K
        T = np.zeros((self.Pn, self.Pu))
        T[:S, :S] = np.eye(S)
        for s in range(S):
            a0, b0 = S + s * (K - 1), S + S * (K - 1) + s * (K - 1)
            T[self.att(s, 0):self.att(s, 0) + K, a0:a0 + K - 1] = self.Q
            T[self.dif(s, 0):self.dif(s, 0) + K, b0:b0 + K - 1] = self.Q
        for nome in SCALARI:
            T[self.scalare(nome), self.scalare_u(nome)] = 1.0
        return T

    def differenze(self) -> np.ndarray:
        """G (2K(S−1) × Pn): incrementi δ = G θ di att e dif fra stagioni."""
        S, K = self.S, self.K
        G = np.zeros((2 * K * (S - 1), self.Pn))
        r = 0
        for f in (self.att, self.dif):
            for s in range(1, S):
                for i in range(K):
                    G[r, f(s, i)] = 1.0
                    G[r, f(s - 1, i)] = -1.0
                    r += 1
        return G


# ── Modello ──────────────────────────────────────────────────────────────────

class ModelloDinamico:
    def __init__(self, D: DatiStima, penalita: Penalita, rotture: dict[int, float] | None = None,
                 c_rotazione: float | None = None, forma_rotazione: str = "tanh"):
        """`c_rotazione`: scala c del termine di rotazione; None lo esclude
        (τ resta fisso a 0)."""
        self.D = D
        self.c_rot = c_rotazione
        self.forma_rot = forma_rotazione
        self.pen = penalita
        self.L = Layout(len(D.stagioni), len(D.squadre))
        self.Tm = self.L.T()
        self.G = self.L.differenze()
        self.rotture = dict(rotture or {})
        # Moltiplicatore della scala per ogni riga di G (stesso ordine di Layout.differenze).
        per_passaggio = np.array([self.rotture.get(st, 1.0) for st in D.stagioni[1:]])
        self.mult = np.tile(np.repeat(per_passaggio, self.L.K), 2)
        L, s, i, j = self.L, D.stag, D.casa, D.tras
        # Indici naturali toccati da ogni partita e coefficienti ∂z_a/∂θ_m.
        self.idx = np.stack([
            s, L.att(s, i), L.att(s, j), L.dif(s, i), L.dif(s, j),
            np.full_like(s, L.scalare("h_att")), np.full_like(s, L.scalare("h_dif")),
            np.full_like(s, L.scalare("rho")), np.full_like(s, L.scalare("log_r")),
            np.full_like(s, L.scalare("log_kappa")), np.full_like(s, L.scalare("tetto_rotazione")),
        ], axis=1)
        n = D.n
        C = np.zeros((n, N_LOCALI, self.idx.shape[1]))
        C[:, 0, 0] = 1; C[:, 0, 1] = 1; C[:, 0, 4] = -1; C[:, 0, 5] = D.home
        C[:, 1, 0] = 1; C[:, 1, 2] = 1; C[:, 1, 3] = -1; C[:, 1, 6] = -D.home
        C[:, 2, 7] = 1; C[:, 3, 8] = 1; C[:, 4, 9] = 1
        self.C = C
        """Parte lineare di ∂z/∂θ (senza il termine di rotazione)."""

    def _rotazione(self, theta: np.ndarray):
        """o e le sue derivate rispetto a Δ e τ per ogni partita (None se escluso)."""
        if self.c_rot is None:
            return None
        c = self.c_rot
        m = self.D.rotazione
        d = theta[self.idx[:, 1:5]] @ SEGNO_DIVARIO
        tau = theta[self.L.scalare("tetto_rotazione")]
        g, g1, g2 = forma_rotazione(d, c, self.forma_rot)
        return (0.5 * tau * m * g,             # o
                0.5 * tau * m * g1,            # ∂o/∂Δ
                0.5 * m * g,                   # ∂o/∂τ
                0.5 * tau * m * g2,            # ∂²o/∂Δ²
                0.5 * m * g1)                  # ∂²o/∂Δ∂τ

    def locali(self, theta: np.ndarray) -> np.ndarray:
        z = np.einsum("nam,nm->na", self.C, theta[self.idx])
        r = self._rotazione(theta)
        if r is not None:
            z[:, 0] -= r[0]
            z[:, 1] += r[0]
        return z

    def obiettivo(self, u: np.ndarray) -> float:
        theta = self.Tm @ u
        ll = float(loglik_partite(self.locali(theta), self.D).sum())
        return ll - float(self.pen.valori(self.G @ theta, self.mult)[0].sum())

    def derivate(self, u: np.ndarray):
        """(obiettivo, ℓ, gradiente_u, hessiana_u, hessiana_u della sola ℓ)."""
        theta = self.Tm @ u
        f0, g, H = derivate_locali(self.locali(theta), self.D)
        Pn = self.L.Pn
        J = self.C
        r = self._rotazione(theta)
        if r is not None:
            _, o_d, o_t, o_dd, o_dt = r
            J = self.C.copy()
            J[:, 0, 1:5] -= o_d[:, None] * SEGNO_DIVARIO
            J[:, 1, 1:5] += o_d[:, None] * SEGNO_DIVARIO
            J[:, 0, 10] -= o_t
            J[:, 1, 10] += o_t
        gn = np.zeros(Pn)
        np.add.at(gn, self.idx, np.einsum("na,nam->nm", g, J))
        Hl = np.einsum("nam,nab,nbk->nmk", J, H, J)
        if r is not None:
            # Secondo ordine: z_c = lineare − o, z_t = lineare + o.
            w = g[:, 1] - g[:, 0]
            Hl[:, 1:5, 1:5] += (w * o_dd)[:, None, None] * np.outer(SEGNO_DIVARIO, SEGNO_DIVARIO)
            Hl[:, 1:5, 10] += (w * o_dt)[:, None] * SEGNO_DIVARIO
            Hl[:, 10, 1:5] += (w * o_dt)[:, None] * SEGNO_DIVARIO
        Hn = np.zeros((Pn, Pn))
        np.add.at(Hn, (self.idx[:, :, None], self.idx[:, None, :]), Hl)
        psi, d1, d2 = self.pen.valori(self.G @ theta, self.mult)
        ll = float(f0.sum())
        gn_tot = gn - self.G.T @ d1
        Hn_pen = self.G.T @ (d2[:, None] * self.G)
        T = self.Tm
        H_ll = T.T @ Hn @ T
        return ll - float(psi.sum()), ll, T.T @ gn_tot, H_ll - T.T @ Hn_pen @ T, H_ll

    def iniziale(self) -> np.ndarray:
        u = np.zeros(self.L.Pu)
        tot = (self.D.cx[:, 0] + self.D.cy[:, 0]).astype(float)
        for s in range(self.L.S):
            u[s] = math.log(tot[self.D.stag == s].mean() / 2)
        return u


# ── Stima ────────────────────────────────────────────────────────────────────

@dataclass
class StimaDinamica:
    stagioni: list[int]
    squadre: list[int]
    mu: np.ndarray            # (S,)
    att: np.ndarray           # (S, K)
    dif: np.ndarray           # (S, K)
    h_att: float
    h_dif: float
    rho: float
    r_et: float
    kappa_tie: float
    cov: np.ndarray
    """Covarianza di Laplace φ·(−∇²obiettivo)⁻¹ sui parametri naturali."""
    phi: float
    gdl_efficaci: float
    obiettivo: float
    loglik: float
    penalita: Penalita
    rotture: dict[int, float]
    """Stagione di arrivo del passaggio → moltiplicatore della scala delle
    innovazioni di tutte le squadre (cambi di formato documentati)."""
    iterazioni: int
    gradiente_max: float
    autovalore_min: float
    """Minimo autovalore di −∇²obiettivo all'ottimo (deve essere > 0)."""
    u: np.ndarray = field(repr=False)
    n_partite: int = 0
    chol_liberi: np.ndarray | None = field(default=None, repr=False)
    """Fattore di Cholesky (triangolare inferiore) della covarianza di Laplace
    sui parametri LIBERI u[liberi]. La somma zero per stagione è imposta per
    riparametrizzazione (θ = T u), quindi questa covarianza è definita positiva;
    quella sui parametri naturali (cov) è singolare nelle direzioni vincolate."""
    liberi: np.ndarray | None = field(default=None, repr=False)
    """Maschera dei parametri liberi in u (ρ è fisso)."""
    dataset: dict | None = None
    """Impronta del dataset da cui viene la stima (dati.impronta_righe)."""
    tetto_rotazione: float = 0.0
    """τ del termine di rotazione (spec 10.10); 0 se il termine è escluso."""
    c_rotazione: float | None = None
    """Scala c del termine di rotazione (fissata); None se escluso."""
    forma_rotazione: str = "tanh"

    def estrai(self, rng: np.random.Generator, n: int) -> np.ndarray:
        """n estrazioni congiunte dei parametri naturali dall'approssimazione
        di Laplace: θ = T (u + L z), z ~ N(0, I). Rispettano la somma zero."""
        if self.chol_liberi is None:
            raise ValueError("stima senza fattore di Cholesky")
        z = rng.standard_normal((n, self.chol_liberi.shape[0]))
        U = np.repeat(self.u[None, :], n, axis=0)
        U[:, self.liberi] += z @ self.chol_liberi.T
        return U @ self.layout.T().T

    @property
    def layout(self) -> Layout:
        return Layout(len(self.stagioni), len(self.squadre))

    @property
    def forza(self) -> np.ndarray:
        """att + dif per stagione e squadra, (S, K)."""
        return self.att + self.dif

    def _vettore_forza(self, stagione: int, squadra: int) -> np.ndarray:
        L = self.layout
        s, i = self.stagioni.index(stagione), self.squadre.index(squadra)
        v = np.zeros(L.Pn)
        v[L.att(s, i)] = 1.0
        v[L.dif(s, i)] = 1.0
        return v

    def salto(self, squadra: int, da: int, a: int) -> tuple[float, float]:
        """Variazione della forza (att + dif) fra due stagioni e sua deviazione
        standard, con la covarianza fra le due stagioni (blocco completo)."""
        v = self._vettore_forza(a, squadra) - self._vettore_forza(da, squadra)
        return float(v @ (self.Tm_theta())), float(np.sqrt(v @ self.cov @ v))

    def Tm_theta(self) -> np.ndarray:
        return self.layout.T() @ self.u

    def scala_innovazione(self, stagione: int) -> float:
        """Scala s della penalità per il passaggio (stagione − 1) → stagione.

        Il moltiplicatore di rottura vale solo per i passaggi in `rotture`, che
        sono riorganizzazioni avvenute. Per prevedere o simulare una stagione
        futura (es. S13) si usa s, mai s·m: altrimenti la deriva eredita la
        varianza della rottura."""
        return self.penalita.s * self.rotture.get(stagione, 1.0)

    def scale_effettive(self) -> dict[int, float]:
        """Scala effettiva s·m nei passaggi di rottura. È la grandezza
        determinata dai dati; la ripartizione fra s e m non lo è."""
        return {k: self.penalita.s * m for k, m in self.rotture.items()}

    def _offset_rotazione(self, s: int, i: int, j: int, rotazione: bool) -> tuple[float, float, float]:
        """(o, ∂o/∂Δ, ∂o/∂τ) per la partita; zeri se il termine non si applica."""
        if not rotazione or self.c_rotazione is None:
            return 0.0, 0.0, 0.0
        d = (self.att[s, i] + self.dif[s, i]) - (self.att[s, j] + self.dif[s, j])
        g, g1, _ = (float(v) for v in forma_rotazione(d, self.c_rotazione, self.forma_rotazione))
        return 0.5 * self.tetto_rotazione * g, 0.5 * self.tetto_rotazione * g1, 0.5 * g

    def lambdas(self, casa_id: int, trasferta_id: int, stagione: int, neutro: bool,
                rotazione: bool = False) -> tuple[float, float]:
        """Medie al 90'. `rotazione`: la partita è nella prima fase a gironi
        della Champions (dati.rotazione_formazioni); per una partita dello
        storico conviene `medie_partita`, che lo ricava da sola."""
        s = self.stagioni.index(stagione)
        i, j = self.squadre.index(casa_id), self.squadre.index(trasferta_id)
        h = 0.0 if neutro else 1.0
        o = self._offset_rotazione(s, i, j, rotazione)[0]
        return (math.exp(self.mu[s] + self.att[s, i] - self.dif[s, j] + self.h_att * h - o),
                math.exp(self.mu[s] + self.att[s, j] - self.dif[s, i] - self.h_dif * h + o))

    def medie_partita(self, p, stagione: int | None = None):
        """(λc, λt, ∂log λc/∂θ, ∂log λt/∂θ) per una Partita, con le forze di
        `stagione` (default: la sua; per prevedere una stagione futura si passa
        l'ultima stimata). I gradienti sono sui parametri naturali e includono τ."""
        st = p.stagione if stagione is None else stagione
        rot = rotazione_formazioni(p.competizione, p.giornata)
        lc, lt = self.lambdas(p.casa, p.trasferta, st, p.neutro, rot)
        casa = 0.0 if p.neutro else 1.0
        gc = self.riga_eta(st, p.casa, p.trasferta, casa, +1)
        gt = self.riga_eta(st, p.trasferta, p.casa, casa, -1)
        L = self.layout
        s = self.stagioni.index(st)
        i, j = self.squadre.index(p.casa), self.squadre.index(p.trasferta)
        _, o_d, o_t = self._offset_rotazione(s, i, j, rot)
        if o_d or o_t:
            v = np.zeros(L.Pn)
            v[[L.att(s, i), L.dif(s, i)]] = 1.0
            v[[L.att(s, j), L.dif(s, j)]] = -1.0
            v *= o_d
            v[L.scalare("tetto_rotazione")] = o_t
            gc, gt = gc - v, gt + v
        return lc, lt, gc, gt

    def riga_eta(self, stagione: int, attacca: int, difende: int, casa: float, segno_h: float) -> np.ndarray:
        """Gradiente di η = μ_s + att_attacca − dif_difende ± h·casa nei parametri naturali."""
        L = self.layout
        s = self.stagioni.index(stagione)
        r = np.zeros(L.Pn)
        r[s] = 1.0
        r[L.att(s, self.squadre.index(attacca))] = 1.0
        r[L.dif(s, self.squadre.index(difende))] = -1.0
        r[L.scalare("h_att" if segno_h > 0 else "h_dif")] = casa if segno_h > 0 else -casa
        return r

    def to_dict(self) -> dict:
        return {
            "modello": "forze dinamiche (random walk)",
            "penalita": self.penalita.descrizione(),
            "rotture": {str(k): v for k, v in self.rotture.items()},
            "stagioni": self.stagioni,
            "mu": {str(s): float(v) for s, v in zip(self.stagioni, self.mu)},
            "forze": [
                {"squadra": t, "stagione": s, "att": float(self.att[k, i]), "dif": float(self.dif[k, i])}
                for k, s in enumerate(self.stagioni) for i, t in enumerate(self.squadre)
            ],
            "h_att": self.h_att, "h_dif": self.h_dif, "r_et": self.r_et, "kappa_tie": self.kappa_tie,
            "rotazione": None if self.c_rotazione is None else {
                "c": self.c_rotazione, "forma": self.forma_rotazione, "tetto": self.tetto_rotazione},
            "phi": self.phi, "gdl_efficaci": self.gdl_efficaci,
            "obiettivo": self.obiettivo, "loglik": self.loglik,
            "iterazioni": self.iterazioni, "gradiente_max": self.gradiente_max,
            "autovalore_min": self.autovalore_min,
        }

    def salva_json(self, path: Path | str) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")


def _newton(mod: ModelloDinamico, u: np.ndarray, liberi: np.ndarray, max_iter: int, tol: float):
    f = mod.obiettivo(u)
    if not np.isfinite(f):
        raise RuntimeError("punto iniziale non ammissibile")
    for it in range(1, max_iter + 1):
        f, _, g, H, _ = mod.derivate(u)
        gf, Hf = g[liberi], H[np.ix_(liberi, liberi)]
        lam = 0.0
        while True:
            try:
                Lc = np.linalg.cholesky(-Hf + lam * np.eye(len(gf)))
                break
            except np.linalg.LinAlgError:
                lam = max(1e-6, lam * 10)
        delta = np.linalg.solve(Lc.T, np.linalg.solve(Lc, gf))
        dec = float(gf @ delta)
        if dec < tol:
            return u, it
        t = 1.0
        while t > 1e-12:
            un = u.copy()
            un[liberi] += t * delta
            fn = mod.obiettivo(un)
            if np.isfinite(fn) and fn >= f + 1e-4 * t * dec:
                break
            t /= 2
        else:
            raise RuntimeError("ricerca lineare fallita")
        u = un
    raise RuntimeError(f"Newton non converge in {max_iter} iterazioni")


def stima_dinamica(storico: Storico, penalita: Penalita, *, rotture: dict[int, float] | None = None,
                   c_rotazione: float | None = None, forma_rotazione: str = "tanh",
                   u0: np.ndarray | None = None, max_iter: int = 200, tol: float = 1e-9) -> StimaDinamica:
    """Massimo dell'obiettivo penalizzato. ρ fisso a 0 (spec 10.1).

    `rotture`: {stagione: m} moltiplica per m la scala delle innovazioni di
    tutte le squadre nel passaggio (stagione − 1) → stagione. Le stagioni non
    presenti nei dati sono ignorate.

    `c_rotazione`: include il termine di rotazione (spec 10.10) con scala c
    fissata e tetto τ stimato; None lo esclude (τ = 0, non libero).

    Per le innovazioni t l'obiettivo non è concavo: passare come u0 la
    soluzione gaussiana (`StimaDinamica.u`) e confrontare gli obiettivi.
    """
    D = prepara(storico)
    mod = ModelloDinamico(D, penalita, rotture, c_rotazione, forma_rotazione)
    L = mod.L
    liberi = np.ones(L.Pu, dtype=bool)
    liberi[L.scalare_u("rho")] = False
    u = mod.iniziale() if u0 is None else u0.copy()
    u[L.scalare_u("rho")] = 0.0
    if c_rotazione is None or not D.rotazione.any():
        liberi[L.scalare_u("tetto_rotazione")] = False
        u[L.scalare_u("tetto_rotazione")] = 0.0
    u, it = _newton(mod, u, liberi, max_iter, tol)

    f, ll, g, H, H_ll = mod.derivate(u)
    A = -H[np.ix_(liberi, liberi)]
    w = np.linalg.eigvalsh(A)
    A_inv = np.linalg.inv(A)
    gdl = float(np.trace(A_inv @ -H_ll[np.ix_(liberi, liberi)]))
    theta = mod.Tm @ u
    z = mod.locali(theta)
    phi = dispersione_pearson(D, np.exp(z[:, 0]), np.exp(z[:, 1]), n_parametri_media=int(round(gdl)) - 2)
    Vf = phi * A_inv
    Vf = (Vf + Vf.T) / 2
    chol = np.linalg.cholesky(Vf)
    Tl = mod.Tm[:, liberi]
    cov = Tl @ Vf @ Tl.T

    S, K = L.S, L.K
    att = theta[S:S + S * K].reshape(S, K)
    dif = theta[S + S * K:S + 2 * S * K].reshape(S, K)
    sc = {nome: float(theta[L.scalare(nome)]) for nome in SCALARI}
    return StimaDinamica(
        stagioni=list(D.stagioni), squadre=list(D.squadre), mu=theta[:S].copy(), att=att.copy(), dif=dif.copy(),
        h_att=sc["h_att"], h_dif=sc["h_dif"], rho=sc["rho"],
        r_et=math.exp(sc["log_r"]), kappa_tie=math.exp(sc["log_kappa"]),
        cov=cov, phi=phi, gdl_efficaci=gdl, obiettivo=f, loglik=ll, penalita=penalita,
        rotture={k: v for k, v in mod.rotture.items() if k in D.stagioni[1:]},
        iterazioni=it, gradiente_max=float(np.abs(g[liberi]).max()), autovalore_min=float(w.min()), u=u,
        n_partite=D.n, chol_liberi=chol, liberi=liberi, dataset=storico.impronta,
        tetto_rotazione=sc["tetto_rotazione"],
        c_rotazione=c_rotazione if liberi[L.scalare_u("tetto_rotazione")] else None,
        forma_rotazione=forma_rotazione,
    )


# ── Configurazione scelta (spec 10.6) ────────────────────────────────────────
# Rottura di formato documentata: dalla stagione 5 la Kings League passa da due
# leghe (A 16, B 20 squadre) a tre (A 16, B 12, C 8), con nuovi playoff/playout
# A-B e B-C. Il moltiplicatore vale per le innovazioni di tutte le squadre nel
# passaggio S4 → S5, non per una singola squadra.
# s e m scelti per Dawid-Sebastiani a una stagione avanti su S5-S12 (S5 fra gli
# obiettivi è ciò che rende m stimabile): s = 0,03, m = 3, scala effettiva nel
# passaggio s·m = 0,09 (la cresta s·m ≈ 0,08-0,12 è equivalente: conta il
# prodotto, m da solo non ha significato). Il punteggio NON conferma la rottura
# da solo: contro il miglior modello senza rottura (s = 0,05) la differenza è
# 8,8 punti, t appaiato −1,31, 4 stagioni su 8. La rottura è giustificata dal
# cambio di formato documentato e dalla diagnostica L1, che senza rotture
# imposte colloca i salti in S4 → S5.
# La t (ν = 4) è solo controllo di robustezza: il punteggio non discrimina le code.
PENALITA_SCELTA = Penalita("gauss", 0.03)
ROTTURE_FORMATO = {5: 3.0}

# Rotazione delle formazioni nella prima fase a gironi della Champions (spec
# 10.10). Forma a campana: l'effetto è nullo fra squadre quasi pari e torna a
# zero sui divari grandi (la tanh sovracorreggeva lì). c fissato per
# ispezione: la verosimiglianza è quasi piatta per c fra 0,5 e 0,8 (+71 … +78)
# e c = 0,6 dà i residui più equilibrati per quintile e per rango, quindi c
# non è stimabile e non è tarato a mano; l'errore standard di τ è condizionato
# a c.
C_ROTAZIONE = 0.6
FORMA_ROTAZIONE = "campana"
