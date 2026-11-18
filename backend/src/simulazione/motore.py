"""
Motore di simulazione delle partite (deliverable 3, spec 10.15). Modulo puro:
riceve le partite da simulare con le loro medie e restituisce gli esiti e le
stringhe dei risultati; la scrittura nel DB è a parte.

Per ogni partita:
1. 90': tabella p(x, y) della distribuzione corrente (`ModelloCongiunto` alla
   posizione dei cursori) con il contesto del turno (`regola_supplementari`,
   la stessa funzione della lettura dello storico). Supporto scelto per
   partita finché la massa sul bordo è sotto SOGLIA_BORDO, quindi le medie
   E[x] = λ_c, E[y] = λ_t restano esatte senza condizioni sulle forze.
2. Supplementari, se x − y = d: incrementi Pois(r λ/3) per lato con le celle in
   parità × κ_tie, rinormalizzati (il modello con cui r e κ_tie sono stimati).
3. Rigori, se i supplementari finiscono in parità: vince la squadra di casa con
   probabilità `p_rigori_casa` (0,5, esposto, non stimato); punteggio della
   serie estratto dalle serie valide dello storico, dato chi vince.

Determinismo (invariante documentato, spec 10.15):
- ogni partita ha il suo generatore, PCG64 con SeedSequence([seme, parole]),
  dove le parole vengono da SHA-256 di identificativi stabili: stagione,
  competizione, giornata (turno e andata/ritorno), id delle due squadre. Mai
  hash() di Python, mai l'id della riga o la posizione in una lista: simulare
  una partita, una giornata o una stagione intera dà gli stessi risultati;
- il tentativo (spec 10.16) entra nel testo dell'hash dal numero 1 in poi: il
  tentativo 0 è la derivazione originale, una risimulazione usa il tentativo
  successivo e dà un'estrazione nuova, riproducibile a sua volta;
- ogni partita consuma sempre 6 uniformi nello stesso ordine: x, y | x,
  gol supplementari casa, trasferta | casa, vincitore dei rigori, serie;
- si estrae x dalla marginale (0, 1, 2, …) e poi y dato x, per inversione della
  funzione di ripartizione: allargare il supporto aggiunge celle solo in coda,
  quindi a parità di seme i punteggi non cambiano salvo nelle code.
Nessuna promessa fra versioni diverse di numpy.

Notazione delle partite generate (forma completa): `a-b` nei regolamentari;
`a-b [c-d]` ai supplementari (a-b a fine supplementari, c-d al 90'); ai rigori
sempre `a-b [c-d] (x-y)`. Nei ritorni a-b è il punteggio di quella partita e i
gol dei supplementari contano nel totale, come nello storico. Niente asterisco.
"""
from __future__ import annotations

import hashlib
import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Mapping

import numpy as np

from src.simulazione.congiunta import (GARA_SECCA, NESSUNO, RITORNO, Contesto, InversioneNonConverge,
                                       ModelloCongiunto, _LG)
from src.simulazione.dati import Punteggio, giornata_andata, profondita_turno, regola_supplementari, rotazione_formazioni
from src.simulazione.dinamico import forma_rotazione

SOGLIA_BORDO = 1e-14
SUPPORTI = (16, 24, 32, 48, 64, 96, 128, 192, 255)
P_RIGORI_CASA = 0.5
UNIFORMI_PER_PARTITA = 6


# ── Partite ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class PartitaDaSimulare:
    stagione: int
    competizione: str
    giornata: str
    casa: int            # id squadra (mai il nome: i nomi cambiano con la rinomina)
    trasferta: int
    lc: float            # medie al 90' (ForzeStagione.medie)
    lt: float
    tentativo: int = 0   # entra nel seme dal numero 1 in poi; non fa parte della chiave

    @property
    def chiave(self) -> tuple:
        return (self.stagione, self.competizione, self.giornata, self.casa, self.trasferta)

    @property
    def chiave_andata(self) -> tuple:
        """Chiave dell'andata di un ritorno: squadre a campi invertiti."""
        return (self.stagione, self.competizione, giornata_andata(self.giornata), self.trasferta, self.casa)

    @property
    def ritorno(self) -> bool:
        return regola_supplementari_tipo(self.giornata) == RITORNO


def regola_supplementari_tipo(giornata: str) -> int:
    """Tipo del contesto: NESSUNO, GARA_SECCA o RITORNO (dalla regola condivisa)."""
    if regola_supplementari(giornata, (0, 0)) is None:
        return NESSUNO
    return RITORNO if "Ritorno" in giornata else GARA_SECCA


def contesto_partita(p: PartitaDaSimulare, andata: Punteggio | None = None) -> Contesto:
    """Contesto del turno per una partita da simulare."""
    tipo = regola_supplementari_tipo(p.giornata)
    if tipo == NESSUNO:
        return Contesto.nessuno(1)
    d = regola_supplementari(p.giornata, andata)
    return Contesto.eliminazione(1, tipo, profondita_turno(p.competizione, p.giornata), d)


@dataclass(frozen=True)
class EsitoSimulato:
    novanta: Punteggio
    supplementari: Punteggio | None = None   # gol segnati nei supplementari
    rigori: Punteggio | None = None
    passa: int | None = None                 # id della squadra che passa il turno (eliminazioni)

    @property
    def finale(self) -> Punteggio:
        e, f = self.supplementari or (0, 0)
        return (self.novanta[0] + e, self.novanta[1] + f)

    @property
    def testo(self) -> str:
        a, b = self.finale
        if self.supplementari is None:
            return f"{a}-{b}"
        s = f"{a}-{b} [{self.novanta[0]}-{self.novanta[1]}]"
        return s if self.rigori is None else s + f" ({self.rigori[0]}-{self.rigori[1]})"


# ── Medie ────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ForzeStagione:
    """Forze effettive di una stagione (stimate o manuali) e parametri globali
    del modello della media: tutto ciò che serve per le λ (spec 3, 10.10).
    Il centrocampo (10.4) entrerà qui nel suo passo."""
    mu: float
    h_att: float
    h_dif: float
    att: Mapping[int, float]
    dif: Mapping[int, float]
    tetto_rotazione: float = 0.0
    c_rotazione: float | None = None
    forma_rotazione: str = "tanh"

    @classmethod
    def da_stima(cls, stima, stagione_forze: int,
                 manuali: Mapping[int, tuple[float | None, float | None]] | None = None) -> "ForzeStagione":
        """Forze della stagione `stagione_forze` della stima (per una stagione
        futura si passa l'ultima stimata: è la media della passeggiata casuale),
        con i valori manuali (att, dif) dove non sono None."""
        s = stima.stagioni.index(stagione_forze)
        att = {q: float(stima.att[s, i]) for i, q in enumerate(stima.squadre)}
        dif = {q: float(stima.dif[s, i]) for i, q in enumerate(stima.squadre)}
        for q, (a, d) in (manuali or {}).items():
            if a is not None:
                att[q] = float(a)
            if d is not None:
                dif[q] = float(d)
        return cls(float(stima.mu[s]), stima.h_att, stima.h_dif, att, dif, stima.tetto_rotazione,
                   stima.c_rotazione, stima.forma_rotazione)

    def medie(self, casa: int, trasferta: int, neutro: bool, competizione: str, giornata: str) -> tuple[float, float]:
        h = 0.0 if neutro else 1.0
        o = 0.0
        if self.c_rotazione is not None and rotazione_formazioni(competizione, giornata):
            delta = (self.att[casa] + self.dif[casa]) - (self.att[trasferta] + self.dif[trasferta])
            o = 0.5 * self.tetto_rotazione * float(forma_rotazione(delta, self.c_rotazione, self.forma_rotazione)[0])
        return (math.exp(self.mu + self.att[casa] - self.dif[trasferta] + self.h_att * h - o),
                math.exp(self.mu + self.att[trasferta] - self.dif[casa] - self.h_dif * h + o))

    def partita(self, stagione: int, competizione: str, giornata: str, casa: int, trasferta: int,
                neutro: bool, tentativo: int = 0) -> PartitaDaSimulare:
        lc, lt = self.medie(casa, trasferta, neutro, competizione, giornata)
        return PartitaDaSimulare(stagione, competizione, giornata, casa, trasferta, lc, lt, tentativo)


# ── Rigori ───────────────────────────────────────────────────────────────────

def serie_possibile(a: int, b: int) -> bool:
    """Punteggio finale possibile di una serie di rigori: 5 tiri alternati a
    testa (chiunque cominci) con stop appena il risultato è deciso, poi a
    oltranza a coppie fino allo scarto di 1."""
    if a == b or min(a, b) < 0:
        return False
    v, p = max(a, b), min(a, b)
    # a oltranza (dopo n-n ai cinque tiri) la serie finisce con scarto 1
    return v - p == 1 or (v, p) in _finali_nei_cinque()


_FINALI_CINQUE: set | None = None


def _finali_nei_cinque() -> set:
    """(vincente, perdente) delle serie decise entro i cinque tiri a testa."""
    global _FINALI_CINQUE
    if _FINALI_CINQUE is not None:
        return _FINALI_CINQUE
    finali = set()

    def passo(a, b, ka, kb, primo_a):
        tira_a = (ka == kb) if primo_a else (ka < kb)
        if ka == 5 and kb == 5:
            if a != b:
                finali.add((max(a, b), min(a, b)))
            return
        for gol in (0, 1):
            na, nb, nka, nkb = (a + gol, b, ka + 1, kb) if tira_a else (a, b + gol, ka, kb + 1)
            if na + (5 - nka) < nb or nb + (5 - nkb) < na:
                finali.add((max(na, nb), min(na, nb)))
                continue
            passo(na, nb, nka, nkb, primo_a)

    passo(0, 0, 0, 0, True)
    passo(0, 0, 0, 0, False)
    _FINALI_CINQUE = finali
    return finali


@dataclass(frozen=True)
class SerieRigori:
    """Distribuzione empirica delle serie (vincente, perdente), solo valide."""
    serie: tuple            # ((vincente, perdente), conteggio) in ordine fisso
    scartate: int = 0

    @classmethod
    def dallo_storico(cls, storico) -> "SerieRigori":
        c = Counter()
        scartate = 0
        for p in storico.partite:
            r = p.risultato.rigori
            if r is None:
                continue
            if serie_possibile(*r):
                c[(max(r), min(r))] += 1
            else:
                scartate += 1
        if not c:
            raise ValueError("nessuna serie di rigori valida nello storico")
        return cls(tuple(sorted(c.items())), scartate)

    def estrai(self, u: float) -> tuple[int, int]:
        conteggi = np.array([n for _, n in self.serie], float)
        cum = np.cumsum(conteggi)
        i = min(int(np.searchsorted(cum, u * cum[-1], side="right")), len(cum) - 1)
        return self.serie[i][0]


# ── Estrazione ───────────────────────────────────────────────────────────────

def estrai_celle(P: np.ndarray, u_x: np.ndarray, u_y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """x dalla marginale, poi y | x, per inversione della ripartizione (righe
    di P = primo indice). Vettoriale sugli uniformi, P fissa."""
    u_x, u_y = np.atleast_1d(u_x), np.atleast_1d(u_y)
    px = P.sum(axis=1)
    cx = np.cumsum(px)
    x = np.minimum(np.searchsorted(cx, u_x * cx[-1], side="right"), len(px) - 1)
    cy = np.cumsum(P[x], axis=1)
    y = np.minimum((cy <= (u_y * cy[:, -1])[:, None]).sum(axis=1), P.shape[1] - 1)
    return x, y


def seme_partita(seme: int, p: PartitaDaSimulare) -> np.random.Generator:
    """Generatore della partita da identificativi stabili (vedi docstring)."""
    if seme < 0:
        raise ValueError("il seme è un intero non negativo")
    if p.tentativo < 0:
        raise ValueError("il tentativo è un intero non negativo")
    campi = [str(p.stagione), p.competizione, p.giornata, str(p.casa), str(p.trasferta)]
    if p.tentativo > 0:
        campi.append(f"tentativo={p.tentativo}")
    testo = "\x1f".join(campi)
    parole = np.frombuffer(hashlib.sha256(testo.encode("utf-8")).digest(), dtype="<u4")
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence([int(seme), *map(int, parole)])))


# ── Motore ───────────────────────────────────────────────────────────────────

@dataclass
class Motore:
    modello: ModelloCongiunto       # alla posizione corrente dei cursori
    r_et: float
    kappa_tie: float
    serie: SerieRigori
    p_rigori_casa: float = P_RIGORI_CASA
    _cache: dict = field(default_factory=dict, repr=False)

    def tabella_90(self, lc: float, lt: float, contesto: Contesto) -> np.ndarray:
        """p(x, y) (Y, Y) sul primo supporto con massa sul bordo < SOGLIA_BORDO."""
        k = ("90", lc, lt, int(contesto.tipo[0]), int(contesto.livello[0]), int(contesto.d[0]))
        if k not in self._cache:
            self._cache[k] = self._con_supporto(
                lambda Y: self.modello.con_supporto(Y).tabella(np.array([lc]), np.array([lt]), contesto)[0])
        return self._cache[k]

    def tabella_supplementari(self, lc: float, lt: float) -> np.ndarray:
        """p(e, f) dei gol nei supplementari: Pois(r λ/3) per lato, parità × κ_tie."""
        k = ("et", lc, lt)
        if k not in self._cache:
            nc, nt = self.r_et * lc / 3.0, self.r_et * lt / 3.0

            def tab(Y):
                y = np.arange(Y)
                pc = np.exp(y * math.log(nc) - nc - _LG[:Y])
                pt = np.exp(y * math.log(nt) - nt - _LG[:Y])
                T = pc[:, None] * pt[None, :]
                T[y, y] *= self.kappa_tie
                return T / T.sum()

            self._cache[k] = self._con_supporto(tab)
        return self._cache[k]

    @staticmethod
    def _con_supporto(tabella) -> np.ndarray:
        """Primo gradino di SUPPORTI con massa sul bordo < SOGLIA_BORDO (su un
        supporto troppo stretto la media può essere irraggiungibile: si sale)."""
        for Y in SUPPORTI:
            try:
                with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                    T = tabella(Y)
            except InversioneNonConverge:
                continue
            if not np.all(np.isfinite(T)):
                continue
            if T[-1].sum() + T[:, -1].sum() < SOGLIA_BORDO:
                return T
        raise ValueError(f"supporto insufficiente anche a {SUPPORTI[-1]} gol per lato")

    def simula_partita(self, p: PartitaDaSimulare, seme: int, andata: Punteggio | None = None) -> EsitoSimulato:
        ctx = contesto_partita(p, andata)
        u = seme_partita(seme, p).random(UNIFORMI_PER_PARTITA)
        x, y = (int(v[0]) for v in estrai_celle(self.tabella_90(p.lc, p.lt, ctx), u[0:1], u[1:2]))
        if ctx.tipo[0] == NESSUNO:
            return EsitoSimulato((x, y))
        d = int(ctx.d[0])
        if x - y != d:
            return EsitoSimulato((x, y), passa=self._passa(p, x - y - d))
        e, f = (int(v[0]) for v in estrai_celle(self.tabella_supplementari(p.lc, p.lt), u[2:3], u[3:4]))
        if e != f:
            return EsitoSimulato((x, y), (e, f), passa=self._passa(p, e - f))
        v, l = self.serie.estrai(u[5])
        casa_vince = u[4] < self.p_rigori_casa
        rig = (v, l) if casa_vince else (l, v)
        return EsitoSimulato((x, y), (e, f), rig, passa=p.casa if casa_vince else p.trasferta)

    @staticmethod
    def _passa(p: PartitaDaSimulare, scarto: int) -> int:
        """Chi passa dato lo scarto sul totale (> 0 casa di questa partita)."""
        return p.casa if scarto > 0 else p.trasferta

    def simula(self, partite: list[PartitaDaSimulare], seme: int,
               andate_giocate: Mapping[tuple, Punteggio] | None = None) -> dict[tuple, EsitoSimulato]:
        """Esiti per chiave. I ritorni si simulano dopo le andate: l'andata si
        cerca fra le partite simulate qui, poi fra `andate_giocate` (chiave
        dell'andata → punteggio finale). L'ordine della lista non conta."""
        esiti: dict[tuple, EsitoSimulato] = {}
        chiavi = [p.chiave for p in partite]
        if len(set(chiavi)) != len(chiavi):
            raise ValueError("partite duplicate (stessa stagione, competizione, giornata e squadre)")
        for p in partite:
            if not p.ritorno:
                esiti[p.chiave] = self.simula_partita(p, seme)
        for p in partite:
            if p.ritorno:
                if p.chiave_andata in esiti:
                    andata = esiti[p.chiave_andata].finale
                elif andate_giocate and p.chiave_andata in andate_giocate:
                    andata = tuple(andate_giocate[p.chiave_andata])
                else:
                    raise ValueError(f"ritorno senza andata: {p.chiave}")
                esiti[p.chiave] = self.simula_partita(p, seme, andata)
        return esiti
