"""
Distribuzione congiunta dei gol al 90' e supplementari (passo 3, spec 10.14).

    p(x, y) ∝ Pois(x; a*) Pois(y; b*) · exp(w_c(x) + w_t(y) + ψ(x − y)),

con (a*, b*) tali che E[x] = λ_c, E[y] = λ_t: le medie del modello della
media restano esatte per costruzione, in ogni posizione dei cursori.

Parametri (struttura scelta fuori campione su S10–S12, spec 10.14):
- pesi sui conteggi w_c, w_t: Poisson pesata con K = 5 (γ_2..γ_5, coda lineare,
  `Forma.pesata`), separati per casa e trasferta. γ_0 = γ_1 = 0 su ciascun lato:
  livello e inclinazione di ogni lato sono assorbiti da normalizzazione e
  medie interne, quindi due coppie di direzioni affini sono fissate.
- pesi sullo scarto con segno d = x − y, M = 4: ψ_0 = 0 e ψ_{+1} = ψ_{−1}
  (il termine lineare c·d è assorbito da (a*, b*)); parametri ψ_|1|,
  ψ_{+2}, ψ_{+3}, ψ_{≥+4}, ψ_{−2}, ψ_{−3}, ψ_{≤−4}.

- contesto del turno (`Contesto`: tipo, profondità e d per partita): η sulle
  celle che mandano ai supplementari (x − y = d) nelle partite a eliminazione,
  un solo η per gare secche e ritorni (`CONTESTO_SCELTO`). La distribuzione
  di una partita dipende dalle due medie e dal contesto: il motore passa d del
  ritorno dopo aver simulato l'andata.

Inversione: Newton 2-D su (log a*, log b*), con jacobiano la covarianza di
(x, y) (famiglia esponenziale); parte dalle inverse 1-D dei pesi sui
conteggi, esatte quando ψ = 0.

Osservazioni censurate: nelle partite ai rigori senza 90' scritto il
contributo è log Σ_j p(a − j, b − j) · p_sup(j, j); lo scarto dei candidati è
unico. Nelle partite con supplementari il fattore p_sup degli incrementi entra
come offset per candidato, quindi forma e supplementari si stimano alternando.

Supplementari: incrementi Pois(r λ/3) per lato, celle in parità × κ_tie,
rinormalizzato (spec 10.3). Le loro r e κ_tie sono stimate a fedeltà piena
e restano fisse quando si muovono i cursori.

Fedeltà piena (t = 1 dei cursori): stima congiunta con pesi
0,5^((T − 1 − s)/h) sulle stagioni s < T, h = 2, T = stagione successiva
all'ultima. È l'oggetto salvato con la stima (`FedeltaPiena.to_dict`).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from functools import cached_property

import numpy as np

from src.simulazione.distribuzione import MEDIA_MAX, MEDIA_MIN, Famiglia, Forma

VERSIONE_FORMA = "congiunta-2"   # congiunta-1: senza termini di contesto (stima 3)
K_SCELTO, M_SCELTO, H_SCELTA = 5, 4, 2.0
# Supporto per lato nella stima: massa massima sul bordo 3·10⁻⁴ a λ = 5,7,
# Δloglik 5·10⁻⁴ e Δparametri < 10⁻⁵ contro 20. Il motore può usarne uno più largo.
Y_STIMA = 16
_LG = np.array([math.lgamma(k + 1) for k in range(256)])   # supporto del motore fino a 255 gol


def pesi_stagioni(stagioni: np.ndarray, bersaglio: int, h: float) -> np.ndarray:
    """0,5^((T − 1 − s)/h) per s < T, 0 altrimenti; media 1 sulle osservazioni pesate."""
    s = np.asarray(stagioni, float)
    w = np.where(s < bersaglio, 0.5 ** ((bersaglio - 1 - s) / h) if math.isfinite(h) else 1.0, 0.0)
    return w / w[w > 0].mean()


def stagioni_effettive(stagioni: np.ndarray, w: np.ndarray) -> float:
    """(Σw)²/Σw² espresso in stagioni equivalenti."""
    n_per_stagione = len(w) / len(np.unique(stagioni))
    return float(w.sum() ** 2 / (w ** 2).sum() / n_per_stagione)


# ── Contesto del turno ───────────────────────────────────────────────────────

NESSUNO, GARA_SECCA, RITORNO = 0, 1, 2


@dataclass(frozen=True)
class Contesto:
    """Contesto del turno, per partita: è l'informazione che la distribuzione
    riceve oltre alle due medie.
    - tipo: 0 niente supplementari (fase a punti, andata), 1 gara secca, 2 ritorno;
    - livello: profondità del turno, −1 fuori dalle eliminazioni, 0 primi turni,
      play off e playout, 1 ottavi, 2 dai quarti (`dati.profondita_turno`);
    - d: si va ai supplementari se x − y = d (gara secca 0; ritorno u − v, con
      u i gol in andata di chi al ritorno gioca in trasferta)."""
    tipo: np.ndarray
    livello: np.ndarray
    d: np.ndarray

    def __post_init__(self):
        for k in ("tipo", "livello", "d"):
            object.__setattr__(self, k, np.asarray(getattr(self, k), int))

    @property
    def n(self) -> int:
        return len(self.tipo)

    @staticmethod
    def nessuno(n: int) -> "Contesto":
        return Contesto(np.zeros(n, int), -np.ones(n, int), np.zeros(n, int))

    @staticmethod
    def eliminazione(n: int, tipo: int = GARA_SECCA, livello: int = 0, d=0) -> "Contesto":
        return Contesto(np.full(n, tipo), np.full(n, livello), np.broadcast_to(np.asarray(d, int), (n,)).copy())

    def sotto(self, m: np.ndarray) -> "Contesto":
        return Contesto(self.tipo[m], self.livello[m], self.d[m])

    @staticmethod
    def dallo_storico(storico) -> "Contesto":
        from src.simulazione.dati import contesti_supplementari, profondita_turno
        ctx = contesti_supplementari(storico)
        tipo, liv, d = [], [], []
        for p in storico.partite:
            v = ctx[p.indice]
            tipo.append(NESSUNO if v is None else (RITORNO if "Ritorno" in p.giornata else GARA_SECCA))
            liv.append(profondita_turno(p.competizione, p.giornata) if v is not None or "Andata" in p.giornata else -1)
            d.append(0 if v is None else v)
        return Contesto(np.array(tipo), np.array(liv), np.array(d))


@dataclass(frozen=True)
class TermineContesto:
    """Peso η sulle celle con x − y − d ∈ `offset`, nelle partite il cui tipo e
    livello sono elencati. Con offset (0,) è la cella che manda ai supplementari."""
    nome: str
    tipi: tuple = (GARA_SECCA, RITORNO)
    livelli: tuple = (0, 1, 2)
    offset: tuple = (0,)

    def membri(self, ctx: Contesto) -> np.ndarray:
        return np.isin(ctx.tipo, self.tipi) & np.isin(ctx.livello, self.livelli)

    def to_dict(self) -> dict:
        return {"nome": self.nome, "tipi": list(self.tipi), "livelli": list(self.livelli), "offset": list(self.offset)}

    @staticmethod
    def da_dict(d: dict) -> "TermineContesto":
        return TermineContesto(d["nome"], tuple(d["tipi"]), tuple(d["livelli"]), tuple(d["offset"]))


# Scelta fuori campione (spec 10.14): un solo η per tutte le eliminazioni.
# Separare gara secca e ritorno o la profondità del turno non guadagna nulla.
CONTESTO_SCELTO = (TermineContesto("eliminazioni"),)


# ── Struttura ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Struttura:
    K: int = K_SCELTO
    M: int = M_SCELTO
    segno: bool = True
    lati: bool = True
    Y: int = Y_STIMA
    contesto: tuple = ()

    def con_supporto(self, Y: int) -> "Struttura":
        return replace(self, Y=Y)

    @property
    def n_conteggi(self) -> int:
        return (self.K - 1) * (2 if self.lati else 1)

    @property
    def n_forma(self) -> int:
        """Parametri della forma comune a tutte le partite (γ e ψ)."""
        return self.n_conteggi + (2 * self.M - 1 if self.segno else self.M)

    @property
    def p(self) -> int:
        return self.n_forma + len(self.contesto)

    def celle_contesto(self, ctx: Contesto) -> np.ndarray:
        """(q, n, Y·Y): per ciascun termine di contesto, l'indicatore delle celle
        su cui agisce η in ciascuna partita (zero fuori dai membri)."""
        D = (self.X - self.Z).astype(int)
        out = np.zeros((len(self.contesto), ctx.n, self.Y * self.Y))
        for k, t in enumerate(self.contesto):
            m = t.membri(ctx)
            out[k, m] = np.isin(D[None, :] - ctx.d[m][:, None], t.offset)
        return out

    def nomi(self) -> list[str]:
        return self._nomi_forma() + [f"eta_{t.nome}" for t in self.contesto]

    def _nomi_forma(self) -> list[str]:
        g = [f"gamma_{j}" for j in range(2, self.K + 1)]
        conteggi = ([f"{n}_casa" for n in g] + [f"{n}_trasf" for n in g]) if self.lati else g
        if self.segno:
            M = self.M
            sc = (["psi_|1|"] + [f"psi_+{j}" for j in range(2, M)] + [f"psi_>=+{M}"]
                  + [f"psi_-{j}" for j in range(2, M)] + [f"psi_<=-{M}"])
        else:
            sc = [f"psi_{j}" for j in range(1, self.M)] + [f"psi_>={self.M}"]
        return conteggi + sc

    @cached_property
    def X(self) -> np.ndarray:
        return np.repeat(np.arange(self.Y), self.Y).astype(float)

    @cached_property
    def Z(self) -> np.ndarray:
        return np.tile(np.arange(self.Y), self.Y).astype(float)

    @cached_property
    def base0(self) -> np.ndarray:
        lg = _LG[:self.Y]
        return -(lg[:, None] + lg[None, :]).ravel()

    @cached_property
    def F(self) -> np.ndarray:
        """Log-pesi per conteggio (Y, K − 1), coda lineare oltre K."""
        F = np.zeros((self.Y, self.K - 1))
        Fp = Forma.pesata(self.K).F
        n = min(self.Y, len(Fp))
        F[:n] = Fp[:n]
        if self.Y > len(Fp):
            # oltre Y_MAX della forma 1-D la coda resta lineare (supporto del motore, spec 10.15)
            F[n:] = Fp[-1] + np.arange(1, self.Y - n + 1)[:, None] * (Fp[-1] - Fp[-2])
        return F

    @cached_property
    def BF(self) -> np.ndarray:
        F, Y = self.F, self.Y
        if self.lati:
            return np.hstack([np.repeat(F, Y, axis=0), np.tile(F, (Y, 1))])
        return (F[:, None, :] + F[None, :, :]).reshape(Y * Y, -1)

    @cached_property
    def BG(self) -> np.ndarray:
        x = np.arange(self.Y)
        d = (x[:, None] - x[None, :]).ravel()
        M = self.M
        if self.segno:
            cols = [np.abs(d) == 1]
            for sgn in (1, -1):
                cols += [d == sgn * j for j in range(2, M)]
                cols.append(sgn * d >= M)
        else:
            a = np.abs(d)
            cols = [a == j for j in range(1, M)] + [a >= M]
        return np.column_stack(cols).astype(float)

    @cached_property
    def B(self) -> np.ndarray:
        return np.hstack([self.BF, self.BG])


STRUTTURA_SCELTA = Struttura(contesto=CONTESTO_SCELTO)


# ── Modello ──────────────────────────────────────────────────────────────────

class InversioneNonConverge(RuntimeError):
    pass


@dataclass(frozen=True)
class ModelloCongiunto:
    struttura: Struttura
    parametri: np.ndarray

    def __post_init__(self):
        p = np.asarray(self.parametri, float)
        if p.shape != (self.struttura.p,):
            raise ValueError(f"attesi {self.struttura.p} parametri, ricevuti {p.shape}")
        object.__setattr__(self, "parametri", p)

    @classmethod
    def poisson(cls, struttura: Struttura | None = None) -> "ModelloCongiunto":
        s = struttura or Struttura()
        return cls(s, np.zeros(s.p))

    @property
    def conteggi(self) -> np.ndarray:
        return self.parametri[:self.struttura.n_conteggi]

    @property
    def scarto(self) -> np.ndarray:
        return self.parametri[self.struttura.n_conteggi:self.struttura.n_forma]

    @property
    def eta(self) -> np.ndarray:
        return self.parametri[self.struttura.n_forma:]

    def con_cursori(self, t_conteggi: float, t_scarto: float, t_eliminazioni: float = 1.0) -> "ModelloCongiunto":
        """Cursori della distribuzione (spec 10.14): 0 = Poisson / nessun eccesso
        di parità nelle eliminazioni, 1 = stima."""
        for t in (t_conteggi, t_scarto, t_eliminazioni):
            if not 0.0 <= t <= 1.0:
                raise ValueError("i cursori stanno in [0, 1]")
        return ModelloCongiunto(self.struttura, np.concatenate(
            [t_conteggi * self.conteggi, t_scarto * self.scarto, t_eliminazioni * self.eta]))

    def con_supporto(self, Y: int) -> "ModelloCongiunto":
        return ModelloCongiunto(self.struttura.con_supporto(Y), self.parametri)

    def _famiglie_marginali(self) -> tuple[Famiglia, Famiglia]:
        k = self.struttura.K - 1
        Fp = Forma.pesata(self.struttura.K)
        g = self.conteggi
        fc = Fp.famiglia(g[:k])
        return (fc, Fp.famiglia(g[k:])) if self.struttura.lati else (fc, fc)

    def _avvio(self, lc: np.ndarray, lt: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Punto di partenza (log a*, log b*): inverse 1-D dei pesi sui conteggi
        dentro la loro griglia [MEDIA_MIN, MEDIA_MAX]; fuori (forze modificate a
        mano, λ fino a decine) λ* dalla condizione di moda λ* e^{Δw(k)} = k + 1."""
        fc, ft = self._famiglie_marginali()
        k = self.struttura.n_conteggi
        g = self.conteggi
        F = self.struttura.F
        wc = F @ (g[:k // 2] if self.struttura.lati else g)
        wt = F @ (g[k // 2:] if self.struttura.lati else g)
        out = []
        for fam, lam, w in ((fc, lc, wc), (ft, lt, wt)):
            ll = np.log(np.maximum(lam, 1e-300))
            dentro = (lam >= MEDIA_MIN) & (lam <= MEDIA_MAX)
            if dentro.any():
                ll[dentro] = fam.loglstar(lam[dentro])
            alto = lam > MEDIA_MAX
            if alto.any():
                m = np.minimum(np.floor(lam[alto]).astype(int), len(w) - 2)
                ll[alto] = np.log(m + 1.0) - (w[m + 1] - w[m])
            out.append(ll)
        return out[0], out[1]

    def inverti(self, lc: np.ndarray, lt: np.ndarray, contesto: Contesto | None = None,
                tol: float = 1e-11, max_it: int = 60):
        """Probabilità per cella (n, Y·Y) con E[x] = λ_c, E[y] = λ_t, e iterazioni.
        Senza `contesto` le partite sono fuori dalle eliminazioni (η non agisce)."""
        s = self.struttura
        lc, lt = np.asarray(lc, float), np.asarray(lt, float)
        base = (s.base0 + s.B @ self.parametri[:s.n_forma])[None, :]
        if s.contesto and contesto is not None and np.any(self.eta != 0):
            base = base + np.tensordot(self.eta, s.celle_contesto(contesto), axes=1)
        la, lb = self._avvio(lc, lt)
        X, Z = s.X, s.Z
        err = math.inf
        for it in range(max_it):
            A = la[:, None] * X[None, :] + lb[:, None] * Z[None, :] + base
            A -= A.max(axis=1, keepdims=True)
            P = np.exp(A)
            P /= P.sum(axis=1, keepdims=True)
            ma, mb = P @ X, P @ Z
            ra, rb = ma - lc, mb - lt
            err = max(np.abs(ra).max(), np.abs(rb).max()) if len(lc) else 0.0
            if err < tol:
                return P, it
            saa = P @ X ** 2 - ma ** 2
            sbb = P @ Z ** 2 - mb ** 2
            sab = P @ (X * Z) - ma * mb
            det = saa * sbb - sab ** 2
            # passo di Newton limitato a 1 in log: interviene solo lontano dalla
            # soluzione (λ fuori dalla griglia 1-D), mai nel campo delle stime
            la = la - np.clip((sbb * ra - sab * rb) / det, -1.0, 1.0)
            lb = lb - np.clip((-sab * ra + saa * rb) / det, -1.0, 1.0)
        raise InversioneNonConverge(f"inversione 2-D non converge (errore {err:.2e})")

    def tabella(self, lc: np.ndarray, lt: np.ndarray, contesto: Contesto | None = None) -> np.ndarray:
        """p(x, y) per partita, forma (n, Y, Y)."""
        Y = self.struttura.Y
        return self.inverti(lc, lt, contesto)[0].reshape(-1, Y, Y)


# ── Supplementari ────────────────────────────────────────────────────────────

def log_p_supplementari(e: np.ndarray, f: np.ndarray, lc: np.ndarray, lt: np.ndarray,
                        r: float, kappa: float) -> np.ndarray:
    """log p degli incrementi (e, f) nei supplementari: Pois(rλ/3) per lato,
    parità × κ, rinormalizzato con P(parità) sotto le Poisson."""
    nc, nt = r * np.asarray(lc) / 3.0, r * np.asarray(lt) / 3.0
    j = np.arange(30)
    ptie = np.exp(-nc[:, None] - nt[:, None] + j * np.log(nc * nt)[:, None] - 2 * _LG[j]).sum(axis=1)
    e, f = np.asarray(e, int), np.asarray(f, int)
    return (e * np.log(nc) - nc - _LG[e] + f * np.log(nt) - nt - _LG[f]
            + (e == f) * math.log(kappa) - np.log1p((kappa - 1) * ptie))


# ── Osservazioni ─────────────────────────────────────────────────────────────

@dataclass
class Osservazioni:
    """Una riga per partita, una voce per candidato al 90' (più di uno solo
    nelle partite ai rigori senza 90' scritto)."""
    lc: np.ndarray
    lt: np.ndarray
    stagione: np.ndarray
    cella: np.ndarray            # per candidato: x·Y + y
    proprietario: np.ndarray     # per candidato: indice della partita
    supplementari: np.ndarray    # per candidato: supplementari giocati
    inc_c: np.ndarray            # per candidato: gol dei supplementari
    inc_t: np.ndarray
    Y: int
    offset: np.ndarray = field(default=None)   # per candidato: log p_sup (0 senza supplementari)
    contesto: Contesto = field(default=None)   # per partita: contesto del turno

    def __post_init__(self):
        if self.offset is None:
            self.offset = np.zeros(len(self.cella))
        if self.contesto is None:
            self.contesto = Contesto.nessuno(len(self.lc))

    @property
    def n(self) -> int:
        return len(self.lc)

    @property
    def con_supplementari(self) -> np.ndarray:
        out = np.zeros(self.n, bool)
        out[self.proprietario[self.supplementari]] = True
        return out

    @property
    def esatte(self) -> np.ndarray:
        return np.bincount(self.proprietario, minlength=self.n) == 1

    def sotto(self, m: np.ndarray) -> "Osservazioni":
        m = np.asarray(m, bool)
        nuovo = -np.ones(self.n, int)
        nuovo[m] = np.arange(m.sum())
        k = m[self.proprietario]
        return Osservazioni(self.lc[m], self.lt[m], self.stagione[m], self.cella[k], nuovo[self.proprietario[k]],
                            self.supplementari[k], self.inc_c[k], self.inc_t[k], self.Y, self.offset[k],
                            self.contesto.sotto(m))

    def con_offset_supplementari(self, r: float, kappa: float) -> "Osservazioni":
        off = np.zeros(len(self.cella))
        s = self.supplementari
        own = self.proprietario[s]
        off[s] = log_p_supplementari(self.inc_c[s], self.inc_t[s], self.lc[own], self.lt[own], r, kappa)
        return Osservazioni(self.lc, self.lt, self.stagione, self.cella, self.proprietario, self.supplementari,
                            self.inc_c, self.inc_t, self.Y, off, self.contesto)


def osservazioni(partite, medie, Y: int = Y_STIMA, contesto: Contesto | None = None) -> Osservazioni:
    """`partite`: oggetti Partita; `medie`: (λ_c, λ_t) per partita, dal modello della media;
    `contesto`: contesto del turno (Contesto.dallo_storico), None = nessuna eliminazione."""
    lc, lt, s, cel, own, sup, ic, it = [], [], [], [], [], [], [], []
    for i, (p, (a, b)) in enumerate(zip(partite, medie)):
        r = p.risultato
        giocati = r.supplementari_giocati
        lc.append(a); lt.append(b); s.append(p.stagione)
        for (x, y) in r.candidati_90():
            if x >= Y or y >= Y:
                raise ValueError(f"punteggio {x}-{y} fuori dal supporto {Y}")
            cel.append(x * Y + y); own.append(i); sup.append(giocati)
            e, f = r.gol_supplementari((x, y)) if giocati else (0, 0)
            ic.append(e); it.append(f)
    return Osservazioni(np.array(lc, float), np.array(lt, float), np.array(s), np.array(cel, int), np.array(own, int),
                        np.array(sup, bool), np.array(ic, int), np.array(it, int), Y, None, contesto)


# ── Verosimiglianza e stima della forma ──────────────────────────────────────

def verosimiglianza(modello: ModelloCongiunto, oss: Osservazioni, pesi: np.ndarray | None = None,
                    gradiente: bool = True, per_partita: bool = False):
    """Log-verosimiglianza (pesata) e gradiente rispetto ai parametri, a medie fissate.

    Per il parametro j con statistica B_j(x, y), con ℓ* = (log a*, log b*) che si
    muove per tenere le medie (dℓ*/dθ_j = −Σ⁻¹ Cov(s, B_j), s = (x, y)):
        g_j = Σ_i w_i [B̄_ij − E_i B_j − (s̄_i − λ_i)ᵀ Σ_i⁻¹ Cov_i(s, B_j)],
    con B̄, s̄ medie sui candidati pesate dalla posteriore (una sola cella se il
    90' è osservato). `per_partita`: restituisce (log p_i, contributi (n, p))."""
    s = modello.struttura
    if s.Y != oss.Y:
        raise ValueError("supporto del modello e delle osservazioni diverso")
    n = oss.n
    P, _ = modello.inverti(oss.lc, oss.lt, oss.contesto)
    pc = P[oss.proprietario, oss.cella] * np.exp(oss.offset)
    tot = np.bincount(oss.proprietario, weights=pc, minlength=n)
    ll_i = np.log(tot)
    w = np.ones(n) if pesi is None else np.asarray(pesi, float)
    ll = float(w @ ll_i)
    if not gradiente:
        return ll, None
    q = pc / tot[oss.proprietario]
    Bq = np.zeros((n, s.n_forma))
    np.add.at(Bq, oss.proprietario, q[:, None] * s.B[oss.cella])
    sa = np.bincount(oss.proprietario, weights=q * s.X[oss.cella], minlength=n)
    sb = np.bincount(oss.proprietario, weights=q * s.Z[oss.cella], minlength=n)
    EB = P @ s.B
    ma, mb = oss.lc, oss.lt
    saa = P @ s.X ** 2 - ma ** 2
    sbb = P @ s.Z ** 2 - mb ** 2
    sab = P @ (s.X * s.Z) - ma * mb
    det = saa * sbb - sab ** 2
    ca = P @ (s.X[:, None] * s.B) - ma[:, None] * EB
    cb = P @ (s.Z[:, None] * s.B) - mb[:, None] * EB
    ra, rb = sa - ma, sb - mb
    ua = (sbb * ra - sab * rb) / det
    ub = (-sab * ra + saa * rb) / det
    contributi = Bq - EB - ua[:, None] * ca - ub[:, None] * cb
    if s.contesto:
        # η: statistica per partita C_ik(x, y) = 1[x − y − d_i ∈ offset_k] sui membri
        extra = []
        for Ck in s.celle_contesto(oss.contesto):
            Cq = np.bincount(oss.proprietario, weights=q * Ck[oss.proprietario, oss.cella], minlength=n)
            PC = P * Ck
            EC = PC.sum(axis=1)
            extra.append(Cq - EC - ua * (PC @ s.X - ma * EC) - ub * (PC @ s.Z - mb * EC))
        contributi = np.hstack([contributi, np.column_stack(extra)])
    if per_partita:
        return ll_i, contributi
    return ll, w @ contributi


@dataclass(frozen=True)
class StimaForma:
    modello: ModelloCongiunto
    loglik: float
    hessiana: np.ndarray
    cov: np.ndarray            # sandwich H⁻¹ (Σ w² s sᵀ) H⁻¹: tiene conto dei pesi
    cov_hessiana: np.ndarray   # −H⁻¹: troppo stretta con pesi non uniformi
    iterazioni: int


def stima_forma(struttura: Struttura, oss: Osservazioni, pesi: np.ndarray | None = None,
                parametri0: np.ndarray | None = None, max_iter: int = 60, tol: float = 1e-9) -> StimaForma:
    """Massima verosimiglianza (pesata) dei parametri di forma, medie fissate.
    Newton smorzato, hessiana per differenze del gradiente analitico."""
    p = struttura.p
    par = np.zeros(p) if parametri0 is None else np.array(parametri0, float)
    mod = lambda d: ModelloCongiunto(struttura, d)
    f0, g = verosimiglianza(mod(par), oss, pesi)
    H = np.zeros((p, p))
    for it in range(1, max_iter + 1):
        h = 1e-5
        for a in range(p):
            e = np.zeros(p); e[a] = h
            H[:, a] = (verosimiglianza(mod(par + e), oss, pesi)[1] - verosimiglianza(mod(par - e), oss, pesi)[1]) / (2 * h)
        H = (H + H.T) / 2
        smorz = 0.0
        while True:
            try:
                Lc = np.linalg.cholesky(-H + smorz * np.eye(p))
                break
            except np.linalg.LinAlgError:
                smorz = max(1e-6, smorz * 10)
        d = np.linalg.solve(Lc.T, np.linalg.solve(Lc, g))
        dec = float(g @ d)
        if dec < tol:
            break
        t = 1.0
        while t > 1e-10:
            try:
                fn, gn = verosimiglianza(mod(par + t * d), oss, pesi)
            except InversioneNonConverge:
                fn = -math.inf
            if fn >= f0 + 1e-4 * t * dec:
                break
            t /= 2
        else:
            raise RuntimeError("ricerca lineare fallita nella stima della forma")
        par, f0, g = par + t * d, fn, gn
    else:
        raise RuntimeError(f"stima della forma non converge in {max_iter} iterazioni")
    _, S = verosimiglianza(mod(par), oss, per_partita=True)
    w = np.ones(oss.n) if pesi is None else np.asarray(pesi, float)
    Ai = np.linalg.inv(-H)
    cov = Ai @ ((S * (w ** 2)[:, None]).T @ S) @ Ai
    return StimaForma(mod(par), f0, H, cov, Ai, it)


# ── Supplementari a forma fissata ────────────────────────────────────────────

def _ll_supplementari(th, P, oss: Osservazioni, w, per_partita=False):
    r, k = math.exp(th[0]), math.exp(th[1])
    o = oss.con_offset_supplementari(r, k)
    pc = P[oss.proprietario, oss.cella] * np.exp(o.offset)
    tot = np.bincount(oss.proprietario, weights=pc, minlength=oss.n)
    m = oss.con_supplementari
    li = np.where(m, np.log(np.where(m, tot, 1.0)), 0.0)
    return li if per_partita else float(w @ li)


def stima_supplementari(modello: ModelloCongiunto, oss: Osservazioni, pesi: np.ndarray | None = None,
                        r0: float = 0.7, kappa0: float = 0.45):
    """(r, κ_tie) per massima verosimiglianza delle partite con supplementari,
    con la distribuzione al 90' fissata (pesa i candidati delle censurate).
    Restituisce r, κ e la covarianza sandwich di (log r, log κ)."""
    P, _ = modello.inverti(oss.lc, oss.lt, oss.contesto)
    w = np.ones(oss.n) if pesi is None else np.asarray(pesi, float)
    th = np.array([math.log(r0), math.log(kappa0)])
    h = 1e-4
    E = np.eye(2) * h
    for _ in range(50):
        f = lambda t: _ll_supplementari(t, P, oss, w)
        g = np.array([(f(th + E[a]) - f(th - E[a])) / (2 * h) for a in range(2)])
        H = np.array([[(f(th + E[a] + E[b]) - f(th + E[a] - E[b]) - f(th - E[a] + E[b]) + f(th - E[a] - E[b]))
                       / (4 * h * h) for b in range(2)] for a in range(2)])
        passo = -np.linalg.solve(H, g)
        th = th + passo
        if np.abs(passo).max() < 1e-9:
            break
    else:
        raise RuntimeError("stima dei supplementari non converge")
    Sg = np.column_stack([(_ll_supplementari(th + E[a], P, oss, w, True) - _ll_supplementari(th - E[a], P, oss, w, True))
                          / (2 * h) for a in range(2)])
    Ai = np.linalg.inv(-H)
    cov = Ai @ ((Sg * (w ** 2)[:, None]).T @ Sg) @ Ai
    return math.exp(th[0]), math.exp(th[1]), cov


# ── Quantità osservabili (pannello) ──────────────────────────────────────────
#
# I singoli γ sono mal determinati (correlazioni fino a 0,93 fra pesi
# adiacenti) mentre la curva che formano è ben determinata: l'incertezza si
# riporta sulle frequenze previste per classe, mai sui coefficienti.

def classi_pannello(Y: int) -> dict[str, np.ndarray]:
    """Classi della tabella del pannello (spec 10.14), maschere sulle celle x·Y + y."""
    x = np.repeat(np.arange(Y), Y)
    y = np.tile(np.arange(Y), Y)
    d = x - y
    c = {"vittoria casa": d > 0, "pareggio": d == 0, "vittoria trasferta": d < 0}
    for a, b in ((0, 0), (1, 0), (2, 0), (3, 1), (3, 2)):
        c[f"{a}-{b}"] = (x == a) & (y == b)
    c.update({"scarto 1": np.abs(d) == 1, "scarto 2": np.abs(d) == 2, "scarto >= 5": np.abs(d) >= 5,
              "squadra con >= 7 gol": (x >= 7) | (y >= 7)})
    return c


def frequenze_previste(modello: ModelloCongiunto, lc: np.ndarray, lt: np.ndarray,
                       classi: dict[str, np.ndarray], cov: np.ndarray | None = None,
                       contesto: Contesto | None = None) -> dict[str, tuple]:
    """Probabilità media per classe sulle partite (λ_c, λ_t) e, con `cov`, il suo
    errore standard per metodo delta. Derivata a medie fissate:
        ∂p(c)/∂θ_j = p(c) [B_j(c) − E B_j − (s(c) − λ)ᵀ Σ⁻¹ Cov(s, B_j)],
    con B_j per partita per i termini di contesto η.
    Restituisce {classe: (frequenza, se)} (se = None senza cov)."""
    s = modello.struttura
    lc, lt = np.asarray(lc, float), np.asarray(lt, float)
    contesto = Contesto.nessuno(len(lc)) if contesto is None else contesto
    P, _ = modello.inverti(lc, lt, contesto)
    if cov is not None:
        # statistiche per partita e cella: (n, Y·Y, p), forma comune più η
        Bt = np.broadcast_to(s.B[None, :, :], (len(P),) + s.B.shape)
        if s.contesto:
            Bt = np.concatenate([Bt, np.moveaxis(s.celle_contesto(contesto), 0, 2)], axis=2)
        EB = np.einsum("nc,ncp->np", P, Bt)
        saa = P @ s.X ** 2 - lc ** 2
        sbb = P @ s.Z ** 2 - lt ** 2
        sab = P @ (s.X * s.Z) - lc * lt
        det = saa * sbb - sab ** 2
        ca = np.einsum("nc,ncp->np", P * s.X, Bt) - lc[:, None] * EB
        cb = np.einsum("nc,ncp->np", P * s.Z, Bt) - lt[:, None] * EB
        da = -(sbb[:, None] * ca - sab[:, None] * cb) / det[:, None]   # ∂ log a* / ∂θ
        db = -(-sab[:, None] * ca + saa[:, None] * cb) / det[:, None]
    out = {}
    for nome, m in classi.items():
        m = np.asarray(m, float)
        pm = P @ m
        f = float(pm.mean())
        se = None
        if cov is not None:
            J = (np.einsum("nc,ncp->np", P * m, Bt) - pm[:, None] * EB
                 + da * (P @ (m * s.X) - pm * lc)[:, None]
                 + db * (P @ (m * s.Z) - pm * lt)[:, None]).mean(axis=0)
            se = float(np.sqrt(J @ cov @ J))
        out[nome] = (f, se)
    return out


def p_rigori_dati_supplementari(lc: np.ndarray, lt: np.ndarray, r: float, kappa: float) -> np.ndarray:
    """P(parità a fine supplementari | supplementari giocati), con le medie della partita."""
    nc, nt = r * np.asarray(lc, float) / 3.0, r * np.asarray(lt, float) / 3.0
    j = np.arange(30)
    ptie = np.exp(-nc[:, None] - nt[:, None] + j * np.log(nc * nt)[:, None] - 2 * _LG[j]).sum(axis=1)
    return kappa * ptie / (1 + (kappa - 1) * ptie)


def indicatori_eliminazione(modello: ModelloCongiunto, r: float, kappa: float,
                            lc: np.ndarray, lt: np.ndarray, contesto: Contesto,
                            andata: tuple[np.ndarray, np.ndarray] | None = None) -> dict:
    """P(supplementari) e P(rigori) per le partite che possono andare ai
    supplementari, nella posizione dei cursori di `modello` (r e κ restano fissi
    alla fedeltà piena: cambia solo la probabilità di arrivarci).

    `contesto`: tipo e livello di ciascuna partita, e d (gara secca 0; ritorno
    con andata giocata u − v). Ritorno con andata da simulare: `andata` =
    (λ_c, λ_t) dell'andata (d di `contesto` ignorato); il totale è pari quando
    x_rit − y_rit = x_and − y_and = k, con probabilità Σ_k P_and(k) P_rit(k | d = k):
    con η la distribuzione del ritorno dipende dall'andata."""
    Y = modello.struttura.Y
    lc, lt = np.asarray(lc, float), np.asarray(lt, float)
    n = len(lc)
    x, y = np.meshgrid(np.arange(Y), np.arange(Y), indexing="ij")
    idx = (x - y + Y - 1).ravel()

    def differenze(P):
        """Distribuzione di x − y per partita, (n, 2Y − 1)."""
        Dd = np.zeros((len(P), 2 * Y - 1))
        np.add.at(Dd.T, idx, P.reshape(len(P), -1).T)
        return Dd

    if andata is not None:
        Da = differenze(modello.tabella(*andata, Contesto.nessuno(n)))   # l'andata non va ai supplementari
        p_sup = np.zeros(n)
        for k in range(-(Y - 1), Y):
            w = Da[:, k + Y - 1]
            if w.max() < 1e-15:
                continue
            Pr = modello.tabella(lc, lt, Contesto(contesto.tipo, contesto.livello, np.full(n, k)))
            p_sup += w * differenze(Pr)[:, k + Y - 1]
    else:
        d = contesto.d
        Dr = differenze(modello.tabella(lc, lt, contesto))
        fuori = np.abs(d) > Y - 1
        p_sup = np.where(fuori, 0.0, Dr[np.arange(n), np.clip(d + Y - 1, 0, 2 * Y - 2)])
    p_rig = p_sup * p_rigori_dati_supplementari(lc, lt, r, kappa)
    return {"p_supplementari": p_sup, "p_rigori": p_rig,
            "supplementari": float(p_sup.sum()), "rigori": float(p_rig.sum()),
            "rigori_su_supplementari": float(p_rig.sum() / p_sup.sum()) if p_sup.sum() > 0 else float("nan")}


# ── Fedeltà piena ────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class FedeltaPiena:
    """Estremo t = 1 dei cursori: ciò che si salva con la stima."""
    forma: StimaForma
    r_et: float
    kappa_tie: float
    cov_supplementari: np.ndarray
    h: float
    bersaglio: int
    stagioni_effettive: float
    n_partite: int
    giri: int

    @property
    def modello(self) -> ModelloCongiunto:
        return self.forma.modello

    def to_dict(self) -> dict:
        s = self.modello.struttura
        return {
            "versione": VERSIONE_FORMA,
            "struttura": {"K": s.K, "M": s.M, "segno": s.segno, "lati": s.lati, "Y_stima": s.Y,
                          "contesto": [t.to_dict() for t in s.contesto]},
            "nomi": s.nomi(),
            "parametri": self.modello.parametri.tolist(),
            "cov_sandwich": self.forma.cov.tolist(),
            "loglik_pesata": self.forma.loglik,
            "iterazioni": self.forma.iterazioni,
            "supplementari": {"r": self.r_et, "kappa_tie": self.kappa_tie,
                              "cov_log": self.cov_supplementari.tolist()},
            "pesi_stagioni": {"h": self.h, "bersaglio": self.bersaglio,
                              "stagioni_effettive": self.stagioni_effettive},
            "n_partite": self.n_partite, "giri": self.giri,
        }

    @staticmethod
    def modello_da_dict(d: dict) -> ModelloCongiunto:
        st = d["struttura"]
        # congiunta-1 (stima 3) non ha termini di contesto
        s = Struttura(st["K"], st["M"], st["segno"], st["lati"], st["Y_stima"],
                      tuple(TermineContesto.da_dict(t) for t in st.get("contesto", [])))
        if s.nomi() != d["nomi"]:
            raise ValueError("nomi dei parametri incompatibili con la struttura")
        return ModelloCongiunto(s, np.array(d["parametri"]))


def stima_fedelta_piena(oss: Osservazioni, struttura: Struttura | None = None, h: float = H_SCELTA,
                        bersaglio: int | None = None, max_giri: int = 10) -> FedeltaPiena:
    """Forma e supplementari alternati fino a convergenza, con i pesi sulle stagioni."""
    struttura = struttura or STRUTTURA_SCELTA.con_supporto(oss.Y)
    T = int(oss.stagione.max()) + 1 if bersaglio is None else bersaglio
    m = oss.stagione < T
    oss = oss.sotto(m)
    w = pesi_stagioni(oss.stagione, T, h)
    forma = stima_forma(struttura, oss, w)
    r, k = 0.7, 0.45
    for giro in range(1, max_giri + 1):
        r, k, cov_s = stima_supplementari(forma.modello, oss, w, r, k)
        nuova = stima_forma(struttura, oss.con_offset_supplementari(r, k), w, forma.modello.parametri)
        delta = np.abs(nuova.modello.parametri - forma.modello.parametri).max()
        forma = nuova
        if delta < 1e-6:
            break
    else:
        raise RuntimeError("forma e supplementari non convergono")
    return FedeltaPiena(forma, r, k, cov_s, h, T, stagioni_effettive(oss.stagione, w), oss.n, giro)
