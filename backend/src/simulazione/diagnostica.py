"""
Diagnostiche sulla media dei gol, utilizzabili senza una pmf completa.

Finché la famiglia della distribuzione condizionata non è scelta (prima del
passo 3), le verifiche usano solo media e varianza: E[y] = λ, Var[y] = φ λ.

Test di Pullsar per era (spec, sezione 4): differenza reti al 90', osservata
in tutte le partite (nelle partite ai rigori tutti i candidati al 90' hanno la
stessa differenza a − b). Per un modello che descrive bene la squadra, in
ogni era z = (O − E) / sd è compatibile con N(0, 1). Il modello statico deve
fallire, quello dinamico passare.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from src.simulazione.dati import Storico
from src.simulazione.stima import Stima


@dataclass(frozen=True)
class EsitoEra:
    stagioni: tuple[int, int]
    partite: int
    osservato: float
    """Somma delle differenze reti al 90' dal punto di vista della squadra."""
    atteso: float
    sd: float
    """Rumore dei gol (φ λ) più incertezza dei parametri (metodo delta)."""

    @property
    def z(self) -> float:
        return (self.osservato - self.atteso) / self.sd


def _riga_eta(stima: Stima, stagione: int, attacca: int, difende: int, casa: float, segno_h: float) -> np.ndarray:
    """Gradiente di η = μ_s + att_attacca − dif_difende ± h · casa nei
    parametri naturali [μ (S), att (K), dif (K), h_att, h_dif, ρ, log r, log κ]."""
    S, K = len(stima.stagioni), len(stima.squadre)
    r = np.zeros(S + 2 * K + 5)
    r[stima.stagioni.index(stagione)] = 1.0
    r[S + stima.squadre.index(attacca)] = 1.0
    r[S + K + stima.squadre.index(difende)] = -1.0
    if segno_h > 0:
        r[S + 2 * K] = casa
    else:
        r[S + 2 * K + 1] = -casa
    return r


def verifica_era(stima: Stima, storico: Storico, squadra_id: int,
                 ere: list[tuple[int, int]]) -> list[EsitoEra]:
    risultati = []
    for (s0, s1) in ere:
        O = E = var_gol = 0.0
        grad = np.zeros_like(stima.cov[0])
        n = 0
        for p in storico.partite:
            if not (s0 <= p.stagione <= s1) or squadra_id not in (p.casa, p.trasferta):
                continue
            n += 1
            x, y = p.risultato.candidati_90()[0]
            lc, lt = stima.lambdas(p.casa, p.trasferta, p.stagione, p.neutro)
            casa = 0.0 if p.neutro else 1.0
            gc = _riga_eta(stima, p.stagione, p.casa, p.trasferta, casa, +1)
            gt = _riga_eta(stima, p.stagione, p.trasferta, p.casa, casa, -1)
            segno = 1.0 if p.casa == squadra_id else -1.0
            O += segno * (x - y)
            E += segno * (lc - lt)
            var_gol += stima.phi * (lc + lt)
            grad += segno * (lc * gc - lt * gt)
        var_par = float(grad @ stima.cov @ grad)
        risultati.append(EsitoEra((s0, s1), n, O, E, float(np.sqrt(var_gol + var_par))))
    return risultati


def residui_per_campo(stima: Stima, storico: Storico) -> dict[str, tuple[int, float, float]]:
    """Media dei residui al 90' (y − λ) per la squadra di casa e di trasferta,
    separatamente per campo neutro e non neutro: {campo: (n, casa, trasferta)}."""
    acc = {"neutro": [0, 0.0, 0.0], "casa": [0, 0.0, 0.0]}
    for p in storico.partite:
        x, y = p.risultato.candidati_90()[0] if p.risultato.novanta_osservato else (None, None)
        if x is None:
            continue
        lc, lt = stima.lambdas(p.casa, p.trasferta, p.stagione, p.neutro)
        a = acc["neutro" if p.neutro else "casa"]
        a[0] += 1
        a[1] += x - lc
        a[2] += y - lt
    return {k: (v[0], v[1] / v[0], v[2] / v[0]) for k, v in acc.items()}
