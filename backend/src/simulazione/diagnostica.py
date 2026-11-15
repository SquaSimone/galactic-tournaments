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


def medie_e_gradienti(stima, p, stagione: int | None = None):
    """(λc, λt, ∂log λc/∂θ, ∂log λt/∂θ) per la partita `p`.

    Per StimaDinamica usa `medie_partita`, che sa in quale competizione e fase
    si gioca (termine di rotazione, spec 10.10). Per la stima statica, che non
    ha termini legati alla competizione, ricade su lambdas e riga_eta."""
    if hasattr(stima, "medie_partita"):
        return stima.medie_partita(p, stagione)
    st = p.stagione if stagione is None else stagione
    casa = 0.0 if p.neutro else 1.0
    lc, lt = stima.lambdas(p.casa, p.trasferta, st, p.neutro)
    return (lc, lt, stima.riga_eta(st, p.casa, p.trasferta, casa, +1),
            stima.riga_eta(st, p.trasferta, p.casa, casa, -1))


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


def verifica_era(stima, storico: Storico, squadra_id: int,
                 ere: list[tuple[int, int]]) -> list[EsitoEra]:
    """`stima`: Stima (statica) o StimaDinamica (vedi `medie_e_gradienti`); servono anche cov e phi."""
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
            lc, lt, gc, gt = medie_e_gradienti(stima, p)
            segno = 1.0 if p.casa == squadra_id else -1.0
            O += segno * (x - y)
            E += segno * (lc - lt)
            var_gol += stima.phi * (lc + lt)
            grad += segno * (lc * gc - lt * gt)
        var_par = float(grad @ stima.cov @ grad)
        risultati.append(EsitoEra((s0, s1), n, O, E, float(np.sqrt(var_gol + var_par))))
    return risultati


def residui_per_campo(stima, storico: Storico) -> dict[str, tuple[int, float, float]]:
    """Media dei residui al 90' (y − λ) per la squadra di casa e di trasferta,
    separatamente per campo neutro e non neutro: {campo: (n, casa, trasferta)}."""
    acc = {"neutro": [0, 0.0, 0.0], "casa": [0, 0.0, 0.0]}
    for p in storico.partite:
        x, y = p.risultato.candidati_90()[0] if p.risultato.novanta_osservato else (None, None)
        if x is None:
            continue
        lc, lt, _, _ = medie_e_gradienti(stima, p)
        a = acc["neutro" if p.neutro else "casa"]
        a[0] += 1
        a[1] += x - lc
        a[2] += y - lt
    return {k: (v[0], v[1] / v[0], v[2] / v[0]) for k, v in acc.items()}


@dataclass(frozen=True)
class Calibrazione:
    """z per era di tutte le squadre con la stessa divisione in ere.

    Lo z del test di Pullsar è un residuo in campione (il modello è stimato su
    quei dati), quindi la sua distribuzione nulla non è N(0, 1). Il riferimento
    corretto è la distribuzione degli stessi z sulle altre squadre."""
    z: dict[int, tuple[float, ...]]
    """squadra → z per ciascuna era."""

    def rango(self, squadra: int, era: int) -> int:
        """Posizione (1 = più estremo) di |z| della squadra nell'era data."""
        ordinati = sorted(self.z, key=lambda t: -abs(self.z[t][era]))
        return ordinati.index(squadra) + 1

    def quota_oltre(self, soglia: float, era: int) -> float:
        return sum(abs(v[era]) > soglia for v in self.z.values()) / len(self.z)


def calibrazione_era(stima, storico: Storico, ere: list[tuple[int, int]]) -> Calibrazione:
    return Calibrazione({t: tuple(e.z for e in verifica_era(stima, storico, t, ere))
                         for t in stima.squadre})


def z_divisioni(stima, storico: Storico) -> tuple[list[int], list[int], np.ndarray]:
    """z per era di ogni squadra per ogni divisione S1..Sk | S(k+1)..S12.

    Riferimento per la calibrazione del test di Pullsar: la divisione S1-4 è
    scelta guardando Pullsar, quindi il suo |z| va confrontato con il massimo
    su tutte le divisioni delle altre squadre (calcolato anche per Pullsar).

    Ritorna (squadre, k delle divisioni, z) con z di forma (squadre, divisioni, 2).
    Stesse grandezze di `verifica_era`, accumulate per squadra e stagione.
    """
    stagioni = sorted({p.stagione for p in storico.partite})
    S, K = len(stagioni), len(stima.squadre)
    si = {s: k for k, s in enumerate(stagioni)}
    ti = {t: k for k, t in enumerate(stima.squadre)}
    P = stima.cov.shape[0]
    O = np.zeros((K, S)); E = np.zeros((K, S)); V = np.zeros((K, S))
    G = np.zeros((K, S, P))
    for p in storico.partite:
        x, y = p.risultato.candidati_90()[0]
        lc, lt, gc, gt = medie_e_gradienti(stima, p)
        g = lc * gc - lt * gt
        s = si[p.stagione]
        for squadra, segno in ((p.casa, 1.0), (p.trasferta, -1.0)):
            k = ti[squadra]
            O[k, s] += segno * (x - y)
            E[k, s] += segno * (lc - lt)
            V[k, s] += stima.phi * (lc + lt)
            G[k, s] += segno * g
    divisioni = list(range(1, S))
    z = np.zeros((K, len(divisioni), 2))
    for d, kdiv in enumerate(divisioni):
        for era, sl in enumerate((slice(0, kdiv), slice(kdiv, S))):
            o, e, v = O[:, sl].sum(1), E[:, sl].sum(1), V[:, sl].sum(1)
            g = G[:, sl].sum(1)
            vp = np.einsum("kp,pq,kq->k", g, stima.cov, g)
            z[:, d, era] = (o - e) / np.sqrt(v + vp)
    return list(stima.squadre), [stagioni[k - 1] for k in divisioni], z
