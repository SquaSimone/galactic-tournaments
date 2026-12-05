"""
Frequenze attese dei punteggi in una stagione, ai cursori della distribuzione
(pannello, fase 2). Tutto analitico, nessuna simulazione.

- Punteggi, pareggi, oltre 5 e oltre 7 gol: somma sulle partite del calendario
  delle probabilità di classe, dalle tabelle p(x, y) con il contesto del turno.
  Nei ritorni la tabella è la media sulle andate possibili,
  Σ_k P_andata(x−y = k) · p_ritorno(· | d = k): con η la distribuzione del
  ritorno dipende dall'andata.
- Supplementari: P(x − y = d) (gara secca d = 0; ritorno mediato sulle andate).
  Rigori: P(supplementari) × P(parità a fine supplementari), con r e κ.
- Banda: ±2 deviazioni standard del caso attorno al modello con i cursori,
  Σ p(1 − p) con le sue probabilità sulle partite incluse (per i gol a partita, la varianza della media). È il
  rumore di una stagione, non l'incertezza della stima.
- Tutte le partite del calendario entrano in tutte le righe. Nelle partite ai
  rigori senza il 90' scritto l'osservato di una classe è la sua probabilità
  dati i punteggi al 90' compatibili (modello base): escluderle selezionerebbe
  sull'esito, perché sono parità per costruzione.
"""
from __future__ import annotations

import math

import numpy as np

import src.db as db
from src.simulazione.congiunta import NESSUNO, RITORNO, Contesto
from src.simulazione.dati import carica_partite, giornata_andata, profondita_turno
from src.simulazione.motore import regola_supplementari_tipo
from src.simulazione.persistenza import distribuzione_corrente

Y = 40
D_RITORNO = np.arange(-10, 11)
CLASSI = ["0-0", "1-0", "2-0", "2-1", "3-1"]
RIGHE = ["gol a partita"] + CLASSI + ["pareggi", "oltre 5 gol", "oltre 7 gol", "supplementari", "rigori"]
NEUTRI = {"conteggi": 1.0, "scarto": 1.0, "eliminazioni": 1.0}
SOGLIA_EVIDENZA = 1.0          # partite a stagione
TOLLERANZA_GOL = 1e-3          # gol a partita: il controllo sul livello


def _maschere() -> dict[str, np.ndarray]:
    g = np.arange(Y)
    X, Z = np.meshgrid(g, g, indexing="ij")
    m = {}
    for c in CLASSI:
        a, b = map(int, c.split("-"))
        m[c] = ((X == a) & (Z == b)) | ((X == b) & (Z == a))
    m["pareggi"] = X == Z
    m["oltre 5 gol"] = X + Z >= 6
    m["oltre 7 gol"] = X + Z >= 8
    return m


# Ultima partita di una stagione: la finale della Cup of 8 (S1-S2) o della
# Cup of 10 (dalla S3).
FINALI_DI_STAGIONE = ("Finale Cup of 8", "Finale Cup of 10")


def stagione_completa(stagione: int) -> bool:
    righe = db.righe_partite(stagione)
    return (bool(righe) and all(str(r["risultato"] or "").strip() for r in righe)
            and any(r["giornata"] in FINALI_DI_STAGIONE for r in righe))


def stagione_calendario(stagione: int) -> int:
    """La stagione stessa se è completa, altrimenti l'ultima completa prima di lei."""
    for st in range(stagione, 0, -1):
        if stagione_completa(st):
            return st
    raise ValueError("nessuna stagione completa da cui prendere il calendario")


def _contesto(P) -> tuple[np.ndarray, np.ndarray]:
    tipo = np.array([regola_supplementari_tipo(p.giornata) for p in P])
    liv = np.array([profondita_turno(p.competizione, p.giornata) if t != NESSUNO else -1 for p, t in zip(P, tipo)])
    return tipo, liv


def tabelle(modello, P, lc, lt) -> tuple[np.ndarray, np.ndarray]:
    """Tabelle p(x, y) per partita e probabilità dei supplementari."""
    mod = modello.con_supporto(Y)
    tipo, liv = _contesto(P)
    n = len(P)
    T = mod.tabella(lc, lt, Contesto(tipo, liv, np.zeros(n, int)))
    bordo = T[:, -1, :].sum(1) + T[:, :, -1].sum(1)
    if bordo.max() > 1e-10:
        raise RuntimeError(f"supporto {Y} insufficiente")
    g = np.arange(Y)
    diff = g[:, None] - g[None, :]
    p_et = np.where(tipo != NESSUNO, (T * (diff == 0)[None]).sum((1, 2)), 0.0)   # gare secche: d = 0
    chiave = {(p.competizione, p.giornata, p.casa, p.trasferta): i for i, p in enumerate(P)}
    for i in np.flatnonzero(tipo == RITORNO):
        p = P[i]
        j = chiave[(p.competizione, giornata_andata(p.giornata), p.trasferta, p.casa)]
        # all'andata x − y = k (gol di chi era in casa, cioè la trasferta del ritorno): d = k
        w = np.array([T[j][diff == k].sum() for k in D_RITORNO])
        w = w / w.sum()
        tab = mod.tabella(np.full(len(D_RITORNO), lc[i]), np.full(len(D_RITORNO), lt[i]),
                          Contesto.eliminazione(len(D_RITORNO), RITORNO, int(liv[i]), D_RITORNO))
        T[i] = np.tensordot(w, tab, axes=1)
        p_et[i] = float(sum(w[a] * tab[a][diff == k].sum() for a, k in enumerate(D_RITORNO)))
    return T, p_et


def _q_parita_supplementari(r_et, kappa, lc, lt) -> np.ndarray:
    k = np.arange(Y)
    lg = np.array([math.lgamma(v + 1) for v in k])
    pc = np.exp(k * np.log(r_et * lc[:, None] / 3) - r_et * lc[:, None] / 3 - lg)
    pt = np.exp(k * np.log(r_et * lt[:, None] / 3) - r_et * lt[:, None] / 3 - lg)
    D = (pc * pt).sum(1)
    return kappa * D / (kappa * D + 1 - D)


def attese(modello, r_et, kappa, P, lc, lt, valuta: np.ndarray, tab=None) -> dict[str, tuple[float, float]]:
    """Riga → (valore atteso, varianza del caso in una stagione)."""
    T, p_et = tab if tab is not None else tabelle(modello, P, lc, lt)
    tipo, _ = _contesto(P)
    ko = tipo != NESSUNO
    g = np.arange(Y)
    tot = g[:, None] + g[None, :]
    Tv = T[valuta]
    m1 = (Tv * tot[None]).sum((1, 2))
    m2 = (Tv * (tot ** 2)[None]).sum((1, 2))
    n = int(valuta.sum())
    out = {"gol a partita": (float(m1.mean()), float((m2 - m1 ** 2).sum() / n ** 2))}
    for nome, m in _maschere().items():
        p = (Tv * m[None]).sum((1, 2))
        out[nome] = (float(p.sum()), float((p * (1 - p)).sum()))
    pe = p_et[ko]
    pr = pe * _q_parita_supplementari(r_et, kappa, lc[ko], lt[ko])
    out["supplementari"] = (float(pe.sum()), float((pe * (1 - pe)).sum()))
    out["rigori"] = (float(pr.sum()), float((pr * (1 - pr)).sum()))
    return out


def osservate(P, T_base: np.ndarray) -> dict[str, float]:
    """Conteggi osservati. Una partita con il 90' noto pesa 1 sulla sua cella;
    una ai rigori senza il 90' scritto si ripartisce sui punteggi compatibili
    con le probabilità del modello base (una gara secca è comunque un pareggio)."""
    tipo, _ = _contesto(P)
    ko = tipo != NESSUNO
    W = np.zeros((len(P), Y, Y))
    for i, p in enumerate(P):
        cand = p.risultato.candidati_90()
        if len(cand) == 1:
            W[i, cand[0][0], cand[0][1]] = 1.0
        else:
            for a, b in cand:
                W[i, a, b] = T_base[i, a, b]
            W[i] /= W[i].sum()
    g = np.arange(Y)
    out = {"gol a partita": float((W * (g[:, None] + g[None, :])[None]).sum((1, 2)).mean())}
    for nome, m in _maschere().items():
        out[nome] = float((W * m[None]).sum())
    out["supplementari"] = float(sum(p.risultato.supplementari_giocati for p, k in zip(P, ko) if k))
    out["rigori"] = float(sum(p.risultato.rigori is not None for p, k in zip(P, ko) if k))
    return out


def frequenze(stagione: int, cursori: dict, risolutore) -> dict:
    """Tabella delle frequenze: base (cursori neutri), con i cursori, differenza,
    banda del caso, osservata. Calendario e osservati: la stagione se completa,
    altrimenti l'ultima completa e visibile; forze: quelle della `stagione`."""
    rec = db.leggi_stima(risolutore.stima_id)        # la stessa stima delle forze
    modello, d = distribuzione_corrente(rec)
    r_et, kappa = d["supplementari"]["r"], d["supplementari"]["kappa_tie"]
    st_cal = stagione_calendario(stagione)
    righe = [r for r in db.leggi_partite_per_stima().to_dict("records") if int(r["stagione"]) == st_cal]
    P = carica_partite(righe).partite
    forze = risolutore.forze_stagione(stagione)
    lam = np.array([forze.medie(p.casa, p.trasferta, p.neutro, p.competizione, p.giornata) for p in P])
    lc, lt = lam[:, 0], lam[:, 1]
    valuta = np.ones(len(P), bool)
    c = {**NEUTRI, **cursori}
    m_base = modello.con_cursori(1.0, 1.0, 1.0)
    tab_base = tabelle(m_base, P, lc, lt)
    base = attese(m_base, r_et, kappa, P, lc, lt, valuta, tab_base)
    prova = attese(modello.con_cursori(c["conteggi"], c["scarto"], c["eliminazioni"]), r_et, kappa, P, lc, lt, valuta)
    oss = osservate(P, tab_base[0])
    tipo, _ = _contesto(P)
    tabella = []
    for nome in RIGHE:
        b = base[nome][0]
        v, var = prova[nome]                  # banda attorno al modello con i cursori
        sd = math.sqrt(var)
        lo, hi = v - 2 * sd, v + 2 * sd
        tabella.append({"riga": nome, "base": b, "cursori": v, "differenza": v - b, "banda": [lo, hi],
                        "osservata": oss[nome], "fuori_banda": not (lo <= oss[nome] <= hi),
                        "evidenzia": nome != "gol a partita" and abs(v - b) > SOGLIA_EVIDENZA})
    dg = prova["gol a partita"][0] - base["gol a partita"][0]
    return {
        "stagione": stagione, "stagione_calendario": st_cal,
        "calendario": ("della stagione stessa" if st_cal == stagione else
                       f"della S{st_cal}, l'ultima completa e visibile"),
        "forze": f"della S{stagione} (stima {risolutore.stima_id})",
        "osservata": f"S{st_cal}", "cursori": c, "neutri": NEUTRI,
        "partite": len(P), "partite_90_non_scritto": int(sum(not p.risultato.novanta_osservato for p in P)),
        "eliminazioni": int((tipo != NESSUNO).sum()),
        "righe": tabella,
        "controllo_gol": {"variazione": dg, "ok": abs(dg) <= TOLLERANZA_GOL,
                          "spiegazione": "i tre cursori lasciano esatte le medie dei gol di ciascuna squadra: "
                                         "la riga dei gol non deve muoversi"},
        "nota_banda": "±2 deviazioni standard del caso attorno al modello con i cursori: il rumore di una stagione, "
                      "non l'incertezza della stima.",
    }
