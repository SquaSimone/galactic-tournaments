"""
Selezione della penalità del passo 1b fuori campione, a una stagione avanti.

Per ogni stagione obiettivo T: si stima il modello sulle stagioni < T e si
prevede la stagione T con le forze della stagione T−1 (media del random walk).
La varianza predittiva di η somma l'incertezza di stima (Laplace) e
l'innovazione di una stagione per att, dif e μ.

Punteggio: Dawid-Sebastiani bivariato sui gol al 90' (casa, trasferta),
    DSS = dᵀ Σ⁻¹ d + log det Σ,   d = y − E[y],
che richiede solo media e covarianza predittive (non una pmf). Con
λ = exp(η), η ~ N(η̂, V):
    E[y_c] = exp(η̂_c + V_cc/2),  Var[y_c] = φ E[y_c] + E[y_c]² (e^{V_cc} − 1),
    Cov[y_c, y_t] = E[y_c] E[y_t] (e^{V_ct} − 1).
Si usano le partite di T con 90' osservato (le censurate sono l'1,2%).

Approssimazione per le innovazioni t. Con innovazioni t, E[exp(η)] non esiste
(la t non ha funzione generatrice dei momenti), quindi i momenti predittivi
qui sopra non sono definiti. Si tratta l'innovazione come gaussiana con la
stessa varianza della t (finita solo se ν' > 2). È un'approssimazione: il DSS
così calcolato non vede le code, e infatti non discrimina fra gaussiana e t.

Rotture di formato. Se la stagione obiettivo T è una rottura con
moltiplicatore m, la varianza dell'innovazione delle squadre è moltiplicata
per m². Mettere la stagione della rottura fra gli obiettivi è ciò che rende m
stimabile fuori campione.

Prior implicito. L'obiettivo non riscalato ℓ − Σψ corrisponde al prior
∝ exp(−ψ/φ) nell'obiettivo di quasi-verosimiglianza corretto ℓ/φ − (−log prior):
- gaussiana di scala s: innovazione N(0, φ s²);
- t con parametri (ν, s): t con ν' = (ν + 1)/φ − 1 gradi di libertà e
  scala² ν s² / ν', varianza ν s² / (ν' − 2) se ν' > 2.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from src.simulazione.dati import Storico
from src.simulazione.dinamico import Penalita, StimaDinamica, stima_dinamica


def varianza_innovazione(pen: Penalita, phi: float) -> float:
    """Varianza dell'innovazione di una stagione implicita nella penalità."""
    if pen.tipo == "gauss":
        return phi * pen.s ** 2
    if pen.tipo == "t":
        nu_vero = (pen.nu + 1) / phi - 1
        if nu_vero <= 2:
            return math.inf
        return pen.nu * pen.s ** 2 / (nu_vero - 2)
    b = phi * pen.s  # L1: Laplace di scala φ s
    return 2 * b ** 2


def nu_vero(pen: Penalita, phi: float) -> float:
    return (pen.nu + 1) / phi - 1


def dss_stagione(stima: StimaDinamica, storico: Storico, stagione: int,
                 rotture: dict[int, float] | None = None) -> tuple[float, int]:
    """DSS totale della stagione `stagione` prevista da `stima` (stimata sulle
    stagioni precedenti). Ritorna (somma, numero di partite)."""
    ultima = stima.stagioni[-1]
    assert stagione == ultima + 1, "previsione a una stagione avanti"
    m = rotture.get(stagione, 1.0) if rotture else 1.0
    v_team = varianza_innovazione(stima.penalita, stima.phi) * m ** 2
    v_mu = float(np.var(np.diff(stima.mu), ddof=1))
    tot, n = 0.0, 0
    for p in storico.partite:
        if p.stagione != stagione or not p.risultato.novanta_osservato:
            continue
        y = np.array(p.risultato.novanta, dtype=float)
        casa = 0.0 if p.neutro else 1.0
        lc, lt = stima.lambdas(p.casa, p.trasferta, ultima, p.neutro)
        rc = stima.riga_eta(ultima, p.casa, p.trasferta, casa, +1)
        rt = stima.riga_eta(ultima, p.trasferta, p.casa, casa, -1)
        Vcc = rc @ stima.cov @ rc + 2 * v_team + v_mu
        Vtt = rt @ stima.cov @ rt + 2 * v_team + v_mu
        Vct = rc @ stima.cov @ rt + v_mu
        mc, mt = lc * math.exp(Vcc / 2), lt * math.exp(Vtt / 2)
        S = np.array([[stima.phi * mc + mc ** 2 * math.expm1(Vcc), mc * mt * math.expm1(Vct)],
                      [mc * mt * math.expm1(Vct), stima.phi * mt + mt ** 2 * math.expm1(Vtt)]])
        d = y - np.array([mc, mt])
        sign, logdet = np.linalg.slogdet(S)
        tot += float(d @ np.linalg.solve(S, d)) + logdet
        n += 1
    return tot, n


@dataclass(frozen=True)
class RigaSelezione:
    penalita: Penalita
    dss: float
    partite: int
    per_stagione: dict[int, float]


def seleziona(storico: Storico, candidate: list[Penalita], stagioni_obiettivo: list[int],
              avanzamento=None, rotture: dict[int, float] | None = None) -> list[RigaSelezione]:
    """DSS una stagione avanti per ogni penalità candidata. Le candidate sono
    stimate nell'ordine dato con avvio a caldo dalla precedente sulla stessa
    finestra, quindi conviene ordinarle per tipo e scala crescente."""
    righe = {i: {} for i in range(len(candidate))}
    conteggi = {i: 0 for i in range(len(candidate))}
    for T in stagioni_obiettivo:
        passato = Storico(partite=[p for p in storico.partite if p.stagione < T])
        u0 = None
        for i, pen in enumerate(candidate):
            e = stima_dinamica(passato, pen, rotture=rotture, u0=u0)
            u0 = e.u
            d, n = dss_stagione(e, storico, T, rotture)
            righe[i][T] = d
            conteggi[i] += n
            if avanzamento:
                avanzamento(T, pen, d)
    return [RigaSelezione(pen, sum(righe[i].values()), conteggi[i], righe[i])
            for i, pen in enumerate(candidate)]
