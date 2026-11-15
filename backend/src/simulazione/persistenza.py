"""
Conversione fra StimaDinamica e i record del database (passo 2). Modulo puro.

Ogni stima salvata porta con sé:
- provenienza: famiglia di penalità, s, rotture e scala effettiva s·m, φ,
  versione del parser e del modello, stagioni e squadre;
- parametri: θ naturale e u libero (per ricostruire la stima o ripartire da lì);
- incertezza: la covarianza di Laplace COMPLETA, salvata come fattore di
  Cholesky sui parametri liberi u (triangolare inferiore compatto, metà dello
  spazio). La somma zero è imposta per riparametrizzazione, quindi quella
  covarianza è definita positiva; la covarianza sui parametri naturali è
  singolare e si ricostruisce come T_l L Lᵀ T_lᵀ. Le estrazioni del passo 6
  devono essere congiunte (StimaDinamica.estrai): la somma zero per stagione
  correla le squadre fra loro e μ_s, h sono correlati con tutto, quindi
  deviazioni standard e covarianze fra stagioni consecutive non bastano.

Versioni del modello: dinamico-1 senza termine di rotazione; dinamico-2 con
lo scalare τ (tetto_rotazione) in coda a θ e u. Un record dinamico-1 si legge
aggiungendo τ = 0 in fondo, fisso (non libero): il fattore di Cholesky sui
parametri liberi resta lo stesso.

Le righe per squadra e stagione (tabella forze_squadra) contengono i valori
stimati e deviazioni standard pronte per l'interfaccia, compresa quella del
salto di forza (att + dif) rispetto alla stagione precedente.
"""
from __future__ import annotations

import io
import json

import numpy as np

from src.simulazione.dati import COMPETIZIONE_ROTAZIONE, FASE_ROTAZIONE, VERSIONE_PARSER
from src.simulazione.dinamico import Layout, Penalita, StimaDinamica

VERSIONE_MODELLO = "dinamico-2"


def matrice_in_bytes(a: np.ndarray) -> bytes:
    buf = io.BytesIO()
    np.save(buf, np.asarray(a, dtype=np.float64), allow_pickle=False)
    return buf.getvalue()


def bytes_in_matrice(b: bytes) -> np.ndarray:
    return np.load(io.BytesIO(bytes(b)), allow_pickle=False)


def triangolo_in_bytes(Lc: np.ndarray) -> bytes:
    """Triangolare inferiore compatta: solo gli n(n+1)/2 elementi non nulli."""
    return matrice_in_bytes(Lc[np.tril_indices(Lc.shape[0])])


def bytes_in_triangolo(b: bytes) -> np.ndarray:
    v = bytes_in_matrice(b)
    n = int(round((np.sqrt(8 * len(v) + 1) - 1) / 2))
    Lc = np.zeros((n, n))
    Lc[np.tril_indices(n)] = v
    return Lc


def configurazione(stima: StimaDinamica) -> dict:
    return {
        "modello": "forze dinamiche (random walk)",
        "versione_modello": VERSIONE_MODELLO,
        "versione_parser": VERSIONE_PARSER,
        "penalita": stima.penalita.descrizione(),
        "rotture": {str(k): m for k, m in stima.rotture.items()},
        "scale_effettive": {str(k): v for k, v in stima.scale_effettive().items()},
        "rho": stima.rho,
        "stagioni": stima.stagioni,
        "squadre": stima.squadre,
        "mu": {str(s): float(v) for s, v in zip(stima.stagioni, stima.mu)},
        "h_att": stima.h_att, "h_dif": stima.h_dif,
        "r_et": stima.r_et, "kappa_tie": stima.kappa_tie,
        "rotazione": (None if stima.c_rotazione is None
                      else {"c": stima.c_rotazione, "forma": stima.forma_rotazione, "tetto": stima.tetto_rotazione,
                            "competizione": COMPETIZIONE_ROTAZIONE, "fase": FASE_ROTAZIONE}),
        "phi": stima.phi, "gdl_efficaci": stima.gdl_efficaci,
        "loglik": stima.loglik, "obiettivo": stima.obiettivo,
        "iterazioni": stima.iterazioni, "gradiente_max": stima.gradiente_max,
        "autovalore_min": stima.autovalore_min, "n_partite": stima.n_partite,
        "dataset": stima.dataset,
        "u_liberi": [int(i) for i in np.flatnonzero(stima.liberi)],
        "incertezza": "Cholesky della covarianza di Laplace sui parametri liberi u (riparametrizzazione)",
    }


def record_stima(stima: StimaDinamica) -> dict:
    """Riga della tabella stime_modello (senza id e data)."""
    return {
        "modello": "forze dinamiche (random walk)",
        "configurazione": json.dumps(configurazione(stima)),
        "versione_parser": VERSIONE_PARSER,
        "versione_modello": VERSIONE_MODELLO,
        "phi": stima.phi,
        "loglik": stima.loglik,
        "obiettivo": stima.obiettivo,
        "n_partite": stima.n_partite,
        "impronta_dataset": (stima.dataset or {}).get("sha256"),
        "theta": matrice_in_bytes(stima.Tm_theta()),
        "u": matrice_in_bytes(stima.u),
        "chol_u": triangolo_in_bytes(stima.chol_liberi),
    }


def stima_da_record(rec: dict) -> StimaDinamica:
    """Ricostruisce la stima salvata (valori puntuali, covarianza, provenienza)."""
    c = json.loads(rec["configurazione"])
    pen = c["penalita"]
    penalita = Penalita(pen["tipo"], pen["s"], **{k: pen[k] for k in ("nu", "eps") if k in pen})
    theta = bytes_in_matrice(rec["theta"])
    u = bytes_in_matrice(rec["u"])
    S, K = len(c["stagioni"]), len(c["squadre"])
    L = Layout(S, K)
    if c.get("versione_modello", "dinamico-1") == "dinamico-1":
        # Prima del termine di rotazione: τ = 0 in coda, fisso.
        theta, u = np.append(theta, 0.0), np.append(u, 0.0)
    if len(theta) != L.Pn or len(u) != L.Pu:
        raise ValueError(f"record incompatibile con il layout corrente ({c.get('versione_modello')})")
    liberi = np.zeros(len(u), dtype=bool)
    liberi[c["u_liberi"]] = True
    rot = c.get("rotazione")
    Lc = bytes_in_triangolo(rec["chol_u"])
    Tl = L.T()[:, liberi]
    cov = Tl @ (Lc @ Lc.T) @ Tl.T
    return StimaDinamica(
        stagioni=list(c["stagioni"]), squadre=list(c["squadre"]),
        mu=theta[:S].copy(),
        att=theta[S:S + S * K].reshape(S, K).copy(),
        dif=theta[S + S * K:S + 2 * S * K].reshape(S, K).copy(),
        h_att=c["h_att"], h_dif=c["h_dif"], rho=c["rho"], r_et=c["r_et"], kappa_tie=c["kappa_tie"],
        cov=cov, phi=c["phi"], gdl_efficaci=c["gdl_efficaci"],
        obiettivo=c["obiettivo"], loglik=c["loglik"], penalita=penalita,
        rotture={int(k): v for k, v in c["rotture"].items()},
        iterazioni=c["iterazioni"], gradiente_max=c["gradiente_max"], autovalore_min=c["autovalore_min"],
        u=u, n_partite=c["n_partite"], chol_liberi=Lc, liberi=liberi, dataset=c.get("dataset"),
        tetto_rotazione=float(theta[L.scalare("tetto_rotazione")]),
        c_rotazione=None if rot is None else rot["c"],
        forma_rotazione="tanh" if rot is None else rot.get("forma", "tanh"),
    )


def righe_forze(stima: StimaDinamica) -> list[dict]:
    """Righe (squadra, stagione) con valori stimati e deviazioni standard."""
    L = stima.layout
    C = stima.cov
    righe = []
    for si, stagione in enumerate(stima.stagioni):
        for i, squadra in enumerate(stima.squadre):
            a, d = L.att(si, i), L.dif(si, i)
            forza = np.zeros(L.Pn)
            forza[[a, d]] = 1.0
            se_salto = None
            if si > 0:
                v = forza.copy()
                v[[L.att(si - 1, i), L.dif(si - 1, i)]] = -1.0
                se_salto = float(np.sqrt(v @ C @ v))
            righe.append({
                "squadra_id": int(squadra), "stagione": int(stagione),
                "att_stimato": float(stima.att[si, i]), "dif_stimato": float(stima.dif[si, i]),
                "se_att": float(np.sqrt(C[a, a])), "se_dif": float(np.sqrt(C[d, d])),
                "se_forza": float(np.sqrt(forza @ C @ forza)),
                "se_salto_forza": se_salto,
            })
    return righe
