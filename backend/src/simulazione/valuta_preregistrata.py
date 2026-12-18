"""
Valutazione pre-registrata di una stagione scritta a mano
(docs/preregistrazione-s13.md).

Tre comandi:

    python -m src.simulazione.valuta_preregistrata congela  --stagione 13 --file <congelamento.json>
    python -m src.simulazione.valuta_preregistrata potenza  --stagione 13 --file <congelamento.json> --calendario 12
    python -m src.simulazione.valuta_preregistrata valuta   --stagione 13 --file <congelamento.json>

- `congela` scrive il congelamento: commit, stima (id e impronta), parametri,
  cursori, versione del motore e del protocollo, seme e numero di estrazioni.
- `potenza` simula stagioni dalla predittiva congelata su un calendario già
  giocato (gli abbinamenti, non i risultati) e riporta l'errore standard atteso
  di ogni statistica con una stagione.
- `valuta` legge SOLO le partite della stagione con origine manuale, verifica
  che la stima sia ancora quella congelata, calcola le metriche e le confronta
  con le distribuzioni predittive, con le soglie fissate nel protocollo.

Predittiva della stagione T (base B = T − 1, l'ultima stimata per la S13):
per ogni estrazione r dei parametri dall'approssimazione di Laplace (incertezza
della stima), forze_T = forze_B + σ·z con z normale standard centrata e
riscalata (deriva, varianza σ² sommata: non il dado salvato nel pannello),
μ_T = μ̄ + ρ(μ_B − μ̄) + σ_μ·ξ (ritorno verso la media). La predittiva di una
partita è la media sulle estrazioni delle tabelle p(x, y) della distribuzione
congiunta congelata, con il contesto del turno ricavato dalle partite reali
(per i ritorni, l'andata reale). Le stagioni simulate usano la stessa
estrazione r per tutte le partite: la correlazione dentro la stagione resta.

Riferimenti: A = senza deriva (forze e μ della stagione B, stessa incertezza
della stima); M = sola media di lega (tutte le forze a zero, stesso μ_T).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

import src.db as db
from src.simulazione import servizio
from src.simulazione.congiunta import NESSUNO, VERSIONE_FORMA, Contesto
from src.simulazione.congiunta import GARA_SECCA, RITORNO
from src.simulazione.dati import (VERSIONE_PARSER, _riga_canonica, carica_partite, fase_a_punti,
                                  giornata_andata, profondita_turno, regola_supplementari,
                                  rotazione_formazioni)
from src.squadre import RegistroSquadre
from src.simulazione.dinamico import forma_rotazione
from src.simulazione.motore import P_RIGORI_CASA, SOGLIA_BORDO
from src.simulazione.persistenza import distribuzione_corrente, stima_da_record

# Versioni del protocollo. s13-1 (congelamenti di S13 e S14): la deriva della
# predittiva è la passeggiata casuale su att e dif, e resta così per sempre.
# s15-1 (congelamenti dalla S15): la stessa deriva del simulatore,
# servizio.passo_assi (richiamo e σ per asse, spec 10.17bis), con i parametri
# scritti nel congelamento.
# s16-1 (docs/preregistrazione-s16.md): stessa predittiva della s15-1; test
# principale sui pareggi al 90' (unilaterale), una sola popolazione con la
# Silver Cup compresa.
PROTOCOLLO_S13 = "preregistrazione-s13-1"
PROTOCOLLO_S15 = "preregistrazione-s15-1"
VERSIONE_PROTOCOLLO = "preregistrazione-s16-1"
PROTOCOLLI = (PROTOCOLLO_S13, PROTOCOLLO_S15, VERSIONE_PROTOCOLLO)


def passo_deriva(cong: dict, att_b: np.ndarray, dif_b: np.ndarray, z: np.ndarray):
    """Forze della stagione T dalla base, con il dado z (2, K) centrato."""
    dv = cong["deriva"]
    if cong["protocollo"] == PROTOCOLLO_S13:
        sig = dv["sigma_componente"]
        return att_b + sig * z[0], dif_b + sig * z[1]
    return servizio.passo_assi(att_b, dif_b, z[0], z[1], 1.0, dv["cursore_richiamo"],
                               dv["sigma_forza"], dv["sigma_stile"])
R_PREDEFINITO = 1000                # estrazioni dei parametri
STAGIONI_PER_ESTRAZIONE = 2         # stagioni simulate per estrazione (2000 in tutto)
ATTENUAZIONE = 0.7                  # alternativa di potenza: 2-0 e 3-1 al 70% della stima
SEME_PREDEFINITO = 20261120
Y = 40                              # supporto delle tabelle (massa sul bordo verificata)
CURSORI = {"conteggi": 1.0, "scarto": 1.0, "eliminazioni": 1.0}

# Classi della tabella dei punteggi al 90' (senza ordine casa/trasferta).
CLASSI = ["0-0", "1-0", "2-0", "2-1", "3-1", "1-1", "2-2", "oltre 5 gol"]


def _classe(x: int, y: int) -> str | None:
    if x + y > 5:
        return "oltre 5 gol"
    k = f"{max(x, y)}-{min(x, y)}"
    return k if k in CLASSI else None


def _maschere_classi() -> dict[str, np.ndarray]:
    g = np.arange(Y)
    X, Z = np.meshgrid(g, g, indexing="ij")
    out = {}
    for c in CLASSI:
        if c == "oltre 5 gol":
            out[c] = (X + Z) > 5
        else:
            a, b = map(int, c.split("-"))
            out[c] = ((X == a) & (Z == b)) | ((X == b) & (Z == a))
    return out


# ── Congelamento ─────────────────────────────────────────────────────────────

def impronta_stima(rec: dict) -> str:
    """SHA-256 del record della stima: configurazione e parametri binari."""
    h = hashlib.sha256()
    h.update(str(rec["configurazione"]).encode("utf-8"))
    for k in ("theta", "u", "chol_u"):
        h.update(bytes(rec[k]))
    return h.hexdigest()


def _sorgente() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _commit() -> dict:
    radice = Path(__file__).resolve().parents[3]
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=radice, capture_output=True, text=True,
                              check=True).stdout.strip()
        sporco = subprocess.run(["git", "status", "--porcelain", "--", "backend", "db"], cwd=radice,
                                capture_output=True, text=True, check=True).stdout.strip() != ""
        return {"commit": head, "modifiche_non_committate": sporco}
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None, "modifiche_non_committate": None}


def congela(stagione: int, r: int = R_PREDEFINITO, seme: int = SEME_PREDEFINITO) -> dict:
    rec = db.leggi_stima()                          # la stima corrente, dal puntatore
    if rec is None:
        raise SystemExit("nessuna stima corrente")
    _, d = distribuzione_corrente(rec)
    stima = stima_da_record(rec)
    if stagione - 1 not in stima.stagioni:
        raise SystemExit(f"la stagione {stagione - 1} non è stimata: la base della predittiva manca")
    lv = servizio.parametri_livello(stima)
    return {
        "protocollo": VERSIONE_PROTOCOLLO,
        "stagione": stagione,
        "stagione_base": stagione - 1,
        **_commit(),
        "sorgente_valutazione_sha256": _sorgente(),
        "stima_id": int(rec["id"]),
        "stima_impronta": impronta_stima(rec),
        "stima_versione_modello": rec["versione_modello"],
        "dataset": json.loads(rec["configurazione"]).get("dataset"),
        "distribuzione": {"versione": d["versione"], "nomi": d["nomi"], "parametri": d["parametri"],
                          "r_supplementari": d["supplementari"]["r"],
                          "kappa_tie": d["supplementari"]["kappa_tie"]},
        "cursori": CURSORI,
        "deriva": {"s": stima.penalita.s, "phi": stima.phi, "sigma_componente": servizio.sigma_deriva(stima),
                   **_assi(stima, int(rec["id"]))},
        "livello": lv,
        "motore": {"versione_forma": VERSIONE_FORMA, "versione_parser": VERSIONE_PARSER,
                   "soglia_bordo": SOGLIA_BORDO, "p_rigori_casa": P_RIGORI_CASA, "supporto": Y},
        "estrazioni": r, "stagioni_per_estrazione": STAGIONI_PER_ESTRAZIONE, "seme": seme,
        "numpy": np.__version__,
    }


def _assi(stima, stima_id: int) -> dict:
    ax = servizio.RisolutoreForze(stima, stima_id, {}, {}).assi
    return {"rho": ax["rho"], "sigma_forza": ax["sigma_forza"], "sigma_stile": ax["sigma_stile"],
            "cursore_richiamo": servizio.CURSORE_RICHIAMO_NEUTRO, "funzione": "servizio.passo_assi"}


def carica_congelamento(path: Path) -> tuple[dict, dict]:
    """Congelamento e record della stima congelata, verificato byte per byte."""
    cong = json.loads(Path(path).read_text(encoding="utf-8"))
    if cong.get("protocollo") not in PROTOCOLLI:
        raise SystemExit(f"protocollo {cong.get('protocollo')!r}, attesi {PROTOCOLLI!r}")
    rec = db.leggi_stima(cong["stima_id"])
    if rec is None or impronta_stima(rec) != cong["stima_impronta"]:
        raise SystemExit("la stima congelata non c'è più o è cambiata: valutazione non valida")
    return cong, rec


# ── Partite ──────────────────────────────────────────────────────────────────

def partite_manuali(stagione: int):
    """Solo partite scritte a mano: leggi_partite_per_stima filtra origine
    'manuale' nel DB, carica_partite lo rifiltra. Le simulate non passano."""
    df = db.leggi_partite_per_stima()
    righe = [r for r in df.to_dict("records") if int(r["stagione"]) == stagione]
    st = carica_partite(righe)
    assert st.escluse_non_manuali == 0
    return st


@dataclass
class Calendario:
    """Partite di una stagione con contesto; `osservate` dice se i risultati
    vanno valutati (no in modalità potenza)."""
    partite: list
    contesto: Contesto
    osservate: bool
    escluse: int = 0          # ritorni senza l'andata con risultato (stagione parziale)


@dataclass
class PartitaCalendario:
    """Partita del calendario senza risultato (modalità potenza)."""
    stagione: int
    competizione: str
    giornata: str
    casa: int
    trasferta: int
    neutro: bool
    risultato: object = None


def contesto_calendario(partite: list, osservate: bool) -> tuple[list, Contesto, int]:
    """Contesto del turno con la regola condivisa. Un ritorno ha bisogno del
    risultato dell'andata: con i risultati osservati, un ritorno la cui andata
    non c'è ancora (stagione parziale) si esclude e si conta; in modalità
    potenza l'andata non è nota e si usa d = 0."""
    per = {(p.competizione, p.giornata, p.casa, p.trasferta): p for p in partite}
    tenute, tipo, liv, d = [], [], [], []
    escluse = 0
    for p in partite:
        andata = None
        if "Ritorno" in p.giornata and not fase_a_punti(p.giornata):
            a = per.get((p.competizione, giornata_andata(p.giornata), p.trasferta, p.casa))
            if a is not None and a.risultato is not None:
                andata = a.risultato.finale
            elif osservate:
                escluse += 1
                continue
            else:
                andata = (0, 0)
        v = regola_supplementari(p.giornata, andata)
        tenute.append(p)
        tipo.append(NESSUNO if v is None else (RITORNO if "Ritorno" in p.giornata else GARA_SECCA))
        liv.append(profondita_turno(p.competizione, p.giornata) if v is not None else -1)
        d.append(0 if v is None else v)
    return tenute, Contesto(np.array(tipo, int), np.array(liv, int), np.array(d, int)), escluse


# ── Predittiva ───────────────────────────────────────────────────────────────

def _z_centrata(rng, k: int) -> np.ndarray:
    z = rng.standard_normal((2, k))
    return (z - z.mean(axis=1, keepdims=True)) * math.sqrt(k / (k - 1))


def _forze_da_theta(stima, theta, stagione_base):
    L = stima.layout
    sb = stima.stagioni.index(stagione_base)
    att = np.array([theta[L.att(sb, i)] for i in range(len(stima.squadre))])
    dif = np.array([theta[L.dif(sb, i)] for i in range(len(stima.squadre))])
    sc = {n: float(theta[L.scalare(n)]) for n in ("h_att", "h_dif", "tetto_rotazione")}
    return float(theta[sb]), att, dif, sc


def _tabelle(modello, lc, lt, ctx) -> np.ndarray:
    T = modello.con_supporto(Y).tabella(lc, lt, ctx)
    bordo = T[:, -1, :].sum(axis=1) + T[:, :, -1].sum(axis=1)
    if not np.all(np.isfinite(T)) or bordo.max() > 1e-10:
        raise RuntimeError(f"supporto {Y} insufficiente (massa sul bordo {bordo.max():.2e})")
    return T


def _q_parita_supplementari(r_et, kappa, lc, lt) -> np.ndarray:
    """P(parità a fine supplementari | supplementari): Pois(rλ/3) per lato, κ sulla diagonale."""
    k = np.arange(Y)
    lg = np.array([math.lgamma(v + 1) for v in k])
    nc, nt = r_et * lc[:, None] / 3, r_et * lt[:, None] / 3
    pc = np.exp(k * np.log(nc) - nc - lg)
    pt = np.exp(k * np.log(nt) - nt - lg)
    D = (pc * pt).sum(axis=1)
    return kappa * D / (kappa * D + 1 - D)


def predittiva(cal: Calendario, cong: dict, rec: dict, r: int | None = None, seme: int | None = None,
               alternative: bool = False, pareggi: tuple = ()) -> dict:
    """`pareggi`: fattori f delle alternative di potenza del protocollo s16-1
    (diagonale della tabella al 90' moltiplicata per f, poi rinormalizzata)."""
    stima = stima_da_record(rec)
    modello, d = distribuzione_corrente(rec)
    modello = modello.con_cursori(**{"t_conteggi": 1.0, "t_scarto": 1.0, "t_eliminazioni": 1.0})
    modello0 = modello.con_cursori(1.0, 1.0, 0.0)                    # η = 0, per il controllo
    modelloP = modello.con_cursori(0.0, 0.0, 1.0)                    # alternativa: pesi della Poisson pura
    attenua = np.ones((Y, Y))
    for a, b in ((2, 0), (0, 2), (3, 1), (1, 3)):
        attenua[a, b] = ATTENUAZIONE
    diagonale = np.eye(Y, dtype=bool)
    r_et, kappa = d["supplementari"]["r"], d["supplementari"]["kappa_tie"]
    lv = cong["livello"]
    r = r or cong["estrazioni"]
    rng = np.random.Generator(np.random.PCG64(seme if seme is not None else cong["seme"]))
    base = cong["stagione_base"]

    P = cal.partite
    n = len(P)
    idx = {q: i for i, q in enumerate(stima.squadre)}
    ci = np.array([idx[p.casa] for p in P])
    ti = np.array([idx[p.trasferta] for p in P])
    h = np.array([0.0 if p.neutro else 1.0 for p in P])
    rot = np.array([rotazione_formazioni(p.competizione, p.giornata) for p in P])
    ctx = cal.contesto
    ko = ctx.tipo != NESSUNO
    pari = (np.arange(Y)[:, None] - np.arange(Y)[None, :])           # x − y
    cella_ko = pari[None, :, :] == ctx.d[:, None, None]

    mix = {k: np.zeros((n, Y, Y)) for k in ("M", "A", "B")}
    q_et = np.zeros(n); q_et0 = np.zeros(n); q_pen = np.zeros(n)
    segnale_rot = []                                                  # E[x−y] con − senza rotazione (favorito)
    stag = STAGIONI_PER_ESTRAZIONE
    sim_x, sim_y, sim_et, sim_pen = [], [], [], []
    medie_sim = []                                                    # E[gol] per estrazione
    sim_alt = {"poisson": ([], []), "attenuata": ([], [])}
    for f in pareggi:
        sim_alt[_nome_pareggi(f)] = ([], [])
    thetas = stima.estrai(rng, r)
    K = len(stima.squadre)

    def medie(mu, att, dif, sc, con_rot=True):
        o = np.zeros(n)
        if con_rot and stima.c_rotazione is not None and rot.any():
            delta = (att[ci] + dif[ci]) - (att[ti] + dif[ti])
            o = np.where(rot, 0.5 * sc["tetto_rotazione"] *
                         forma_rotazione(delta, stima.c_rotazione, stima.forma_rotazione)[0], 0.0)
        lc = np.exp(mu + att[ci] - dif[ti] + sc["h_att"] * h - o)
        lt = np.exp(mu + att[ti] - dif[ci] - sc["h_dif"] * h + o)
        return lc, lt

    for j in range(r):
        mu_b, att_b, dif_b, sc = _forze_da_theta(stima, thetas[j], base)
        z = _z_centrata(rng, K)
        att_t, dif_t = passo_deriva(cong, att_b, dif_b, z)
        mu_t = lv["mu_medio"] + lv["rho"] * (mu_b - lv["mu_medio"]) + lv["sigma"] * rng.standard_normal()
        lc, lt = medie(mu_t, att_t, dif_t, sc)
        TM = _tabelle(modello, lc, lt, ctx)
        mix["M"] += TM
        mix["A"] += _tabelle(modello, *medie(mu_b, att_b, dif_b, sc), ctx)
        zero = np.zeros(K)
        mix["B"] += _tabelle(modello, *medie(mu_t, zero, zero, sc), ctx)
        qe = np.where(ko, (TM * cella_ko).sum(axis=(1, 2)), 0.0)
        qt = _q_parita_supplementari(r_et, kappa, lc, lt)
        q_et += qe; q_pen += qe * qt
        if ko.any():
            T0 = _tabelle(modello0, lc[ko], lt[ko], ctx.sotto(ko))
            q_et0[ko] += (T0 * cella_ko[ko]).sum(axis=(1, 2))
        if rot.any():
            lc0, lt0 = medie(mu_t, att_t, dif_t, sc, con_rot=False)
            s = np.sign(lc - lt)
            segnale_rot.append(float(np.mean((s * ((lc0 - lt0) - (lc - lt)))[rot])))
        medie_sim.append(float(np.mean(lc + lt)))
        # stagioni simulate con questa estrazione
        for _ in range(stag):
            x, y = _estrai(rng, TM)
            et = ko & ((x - y) == ctx.d)
            pen = et & (rng.random(n) < qt)
            sim_x.append(x); sim_y.append(y); sim_et.append(et); sim_pen.append(pen)
        if alternative:
            TA = TM * attenua
            TA /= TA.sum(axis=(1, 2), keepdims=True)
            for nome, T in (("poisson", _tabelle(modelloP, lc, lt, ctx)), ("attenuata", TA)):
                for _ in range(stag):
                    x, y = _estrai(rng, T)
                    sim_alt[nome][0].append(x); sim_alt[nome][1].append(y)
        for f in pareggi:
            TD = TM * np.where(diagonale, f, 1.0)
            TD /= TD.sum(axis=(1, 2), keepdims=True)
            for _ in range(stag):
                x, y = _estrai(rng, TD)
                sim_alt[_nome_pareggi(f)][0].append(x); sim_alt[_nome_pareggi(f)][1].append(y)

    for k in mix:
        mix[k] /= r
    return {"mix": mix, "q_et": q_et / r, "q_et0": q_et0 / r, "q_pen": q_pen / r, "ko": ko, "rot": rot,
            "segnale_rot": float(np.mean(segnale_rot)) if segnale_rot else None,
            "sim": (np.array(sim_x), np.array(sim_y), np.array(sim_et), np.array(sim_pen)),
            "medie_gol_estrazioni": np.array(medie_sim), "r": r,
            "sim_alt": {k: (np.array(a), np.array(b)) for k, (a, b) in sim_alt.items() if a},
            "condizionate": _condizionate(mix["M"])}


def _nome_pareggi(f: float) -> str:
    return f"pareggi x{f:g}"


def _estrai(rng, T):
    n = T.shape[0]
    cum = np.cumsum(T.reshape(n, -1), axis=1)
    u = rng.random(n)
    cella = np.minimum((cum < (u * cum[:, -1])[:, None]).sum(axis=1), Y * Y - 1)
    return cella // Y, cella % Y


def _condizionate(T: np.ndarray) -> np.ndarray:
    """P(classe | totale dei gol della partita) per partita: (n, 2Y−1, classi).
    Il totale si osserva; la forma (come si ripartiscono i gol) no."""
    g = np.arange(Y)
    tot = g[:, None] + g[None, :]
    maschere = _maschere_classi()
    out = np.zeros((T.shape[0], 2 * Y - 1, len(CLASSI)))
    for t in range(2 * Y - 1):
        sul_t = tot == t
        massa = (T * sul_t).sum(axis=(1, 2))
        for c, nome in enumerate(CLASSI):
            out[:, t, c] = np.where(massa > 0, (T * (sul_t & maschere[nome])).sum(axis=(1, 2)) /
                                    np.where(massa > 0, massa, 1), 0.0)
    return out


# ── Statistiche ──────────────────────────────────────────────────────────────

def _momenti(T):
    g = np.arange(Y)
    px, py = T.sum(axis=2), T.sum(axis=1)
    mx, my = px @ g, py @ g
    return mx, my, px @ g ** 2 - mx ** 2, py @ g ** 2 - my ** 2


def forma_condizionata(pred: dict, x, y, valuta) -> np.ndarray:
    """Osservati − attesi per classe, con gli attesi condizionati al totale
    dei gol di ciascuna partita (E_c = Σ_i P(c | x_i + y_i))."""
    C = pred["condizionate"]
    i = np.flatnonzero(valuta)
    t = np.minimum(x[i] + y[i], C.shape[1] - 1)
    attesi = C[i, t, :].sum(axis=0)
    oss = np.array([sum(_classe(int(a), int(b)) == c for a, b in zip(x[i], y[i])) for c in CLASSI], float)
    return oss - attesi


def statistiche(pred: dict, x, y, et, pen, valuta: np.ndarray, celle_cand=None) -> dict:
    """Statistiche di una stagione (osservata o simulata). `valuta`: partite
    con il 90' noto (le censurate ai rigori escluse dalle metriche sul 90');
    per le osservate, `celle_cand` dà i candidati del 90' per il log-score."""
    mix = pred["mix"]
    n = len(x)
    i = np.arange(n)
    out = {"gol_90": float(np.mean((x + y)[valuta]))}
    for c, m in _maschere_classi().items():
        cl = np.array([_classe(int(a), int(b)) == c for a, b in zip(x, y)])
        out[f"classe {c}"] = int(cl[valuta].sum())
    ls = {}
    for k, T in mix.items():
        p = T[i, np.minimum(x, Y - 1), np.minimum(y, Y - 1)]
        if celle_cand is not None:
            p = np.array([sum(T[j, a, b] for a, b in celle_cand[j]) for j in range(n)])
        ls[k] = np.log(np.maximum(p, 1e-300))[valuta]
    out["logscore_M"] = float(np.mean(ls["M"]))
    out["logscore_M_meno_A"] = float(np.mean(ls["M"] - ls["A"]))
    out["logscore_M_meno_B"] = float(np.mean(ls["M"] - ls["B"]))
    dss = {}
    for k, T in mix.items():
        mx, my, vx, vy = _momenti(T)
        dss[k] = ((x - mx) ** 2 / vx + np.log(vx) + (y - my) ** 2 / vy + np.log(vy))[valuta]
    out["dss_A_meno_M"] = float(np.mean(dss["A"] - dss["M"]))
    out["dss_B_meno_M"] = float(np.mean(dss["B"] - dss["M"]))
    rot = pred["rot"] & valuta
    if rot.any():
        mx, my, _, _ = _momenti(mix["M"])
        s = np.sign(mx - my)
        out["rotazione_residuo_favorito"] = float(np.mean((s * ((x - y) - (mx - my)))[rot]))
    out["supplementari"] = int(et[pred["ko"]].sum())
    out["rigori"] = int(pen[pred["ko"]].sum())
    return out


SOGLIE = {
    # statistica: (tipo di intervallo, descrizione)
    "gol_90": ("bilaterale", "fuori dall'intervallo predittivo al 95%"),
    "logscore_M_meno_A": ("inferiore", "sotto il 2,5° percentile della predittiva"),
    "logscore_M_meno_B": ("inferiore", "sotto il 2,5° percentile della predittiva"),
    "dss_A_meno_M": ("inferiore", "sotto il 2,5° percentile della predittiva"),
    "dss_B_meno_M": ("inferiore", "sotto il 2,5° percentile della predittiva"),
    "rotazione_residuo_favorito": ("controllo", "controllo di massima: riportato, non decide"),
    "supplementari": ("controllo", "controllo di massima: riportato, non decide"),
    "rigori": ("controllo", "controllo di massima: riportato, non decide"),
}


def _simulate(pred, valuta) -> list[dict]:
    X, Yy, E, Pn = pred["sim"]
    return [statistiche(pred, X[s], Yy[s], E[s], Pn[s], valuta) for s in range(len(X))]


SD_NULLA = 1e-9                       # sotto questa soglia la deviazione standard è nulla
NON_CALCOLABILE = "non calcolabile: deviazione standard nulla"


def _z_o_nulla(riga: dict, campo: str, scarto: float, se: float) -> None:
    """Scrive la z in riga[campo]; con deviazione standard nulla scrive None e
    la nota in riga["nota_" + campo], senza dividere."""
    if se > SD_NULLA:
        riga[campo] = scarto / se
    else:
        riga[campo] = None
        riga["nota_" + campo] = NON_CALCOLABILE


def _tabella_classi(oss: dict | None, sim: list[dict]) -> dict:
    nomi = [f"classe {c}" for c in CLASSI]
    S = np.array([[s[k] for k in nomi] for s in sim], float)
    m, sd = S.mean(0), S.std(0, ddof=1)
    attive = sd > SD_NULLA                   # classi mai variate nelle simulate: senza z
    z2_sim = _sigma2(S, sd, m)
    out = {"test": "secondario, descrittivo", "attese": dict(zip(CLASSI, m.round(1).tolist())),
           "sd": dict(zip(CLASSI, sd.round(2).tolist())),
           "chi2_sim_95": float(np.percentile(z2_sim, 95))}
    if not attive.all():
        out["nota_z"] = {c: NON_CALCOLABILE for c, a in zip(CLASSI, attive) if not a}
    if oss is not None:
        o = np.array([oss[k] for k in nomi], float)
        z = np.full(len(CLASSI), np.nan)
        z[attive] = (o[attive] - m[attive]) / sd[attive]
        z2 = float(_sigma2(o[None, :], sd, m)[0])
        out.update({"osservate": dict(zip(CLASSI, o.astype(int).tolist())),
                    "z": {c: (v if a else None) for c, v, a in zip(CLASSI, z.round(2).tolist(), attive)},
                    "somma_z2": z2, "p": float(np.mean(z2_sim >= z2)),
                    "fallimento": None})          # secondario: descrittivo, non decide
    return out


def _sigma2(D: np.ndarray, sd: np.ndarray, m: np.ndarray) -> np.ndarray:
    attive = sd > SD_NULLA                   # classi determinate dal totale (0-0, 1-0, oltre 5): escluse
    return (((D[:, attive] - m[attive]) / sd[attive]) ** 2).sum(axis=1)


def _blocco_forma(pred, valuta, oss_xy) -> dict:
    """Σz² sulla forma condizionata al totale: nulla dalle stagioni simulate
    dal modello, potenza contro le alternative (stessa soglia)."""
    X, Yy = pred["sim"][0], pred["sim"][1]
    D = np.array([forma_condizionata(pred, X[s], Yy[s], valuta) for s in range(len(X))])
    m, sd = D.mean(0), D.std(0, ddof=1)
    nulla = _sigma2(D, sd, m)
    soglia = float(np.percentile(nulla, 95))
    # partite che entrano davvero: totale 2, 3 o 4 (compatibile con più di un
    # esito nelle classi attive); gli altri totali fissano la classe
    entrano = np.array([np.isin(X[s][valuta] + Yy[s][valuta], (2, 3, 4)).sum() for s in range(len(X))])
    out = {"test": "principale (soglia al 5%)",
           "classi_attive": [c for c, v in zip(CLASSI, sd) if v > 1e-9],
           "sd_osservati_meno_attesi": dict(zip(CLASSI, sd.round(2).tolist())),
           "soglia_somma_z2_95": soglia, "gradi_effettivi": int((sd > 1e-9).sum()),
           "partite_nel_test_attese": float(entrano.mean()),
           "partite_nel_test_intervallo_95": [float(np.percentile(entrano, 2.5)),
                                              float(np.percentile(entrano, 97.5))]}
    if oss_xy is not None:
        out["partite_nel_test"] = int(np.isin(oss_xy[0][valuta] + oss_xy[1][valuta], (2, 3, 4)).sum())
    potenza = {}
    for nome, (Xa, Ya) in pred.get("sim_alt", {}).items():
        Da = np.array([forma_condizionata(pred, Xa[s], Ya[s], valuta) for s in range(len(Xa))])
        potenza[nome] = {"potenza": float(np.mean(_sigma2(Da, sd, m) > soglia)),
                         "scarto_medio_per_classe": dict(zip(CLASSI, Da.mean(0).round(1).tolist()))}
    if potenza:
        out["potenza"] = potenza
    if oss_xy is not None:
        do = forma_condizionata(pred, *oss_xy, valuta)
        z2 = float(_sigma2(do[None, :], sd, m)[0])
        out.update({"osservati_meno_attesi": dict(zip(CLASSI, do.round(1).tolist())), "somma_z2": z2,
                    "p": float(np.mean(nulla >= z2)), "fallimento": bool(np.mean(nulla >= z2) < 0.05)})
    return out


def _potenza_tabella(pred, valuta, sim) -> dict:
    """Potenza della tabella non condizionata contro le stesse alternative."""
    nomi = [f"classe {c}" for c in CLASSI]
    S = np.array([[s[k] for k in nomi] for s in sim], float)
    m, sd = S.mean(0), S.std(0, ddof=1)
    soglia = float(np.percentile(_sigma2(S, sd, m), 95))
    out = {}
    for nome, (Xa, Ya) in pred.get("sim_alt", {}).items():
        A = np.array([[sum(_classe(int(a), int(b)) == c for a, b in zip(Xa[s][valuta], Ya[s][valuta]))
                       for c in CLASSI] for s in range(len(Xa))], float)
        out[nome] = float(np.mean(_sigma2(A, sd, m) > soglia))
    return out


def report(cal: Calendario, cong: dict, rec: dict, r: int | None = None, alternative: bool = False,
           pred: dict | None = None) -> dict:
    if pred is None:
        pred = predittiva(cal, cong, rec, r, alternative=alternative)
    P = cal.partite
    if cal.osservate:
        valuta = np.array([p.risultato.novanta_osservato for p in P])
        x = np.array([(p.risultato.novanta or (0, 0))[0] for p in P])
        y = np.array([(p.risultato.novanta or (0, 0))[1] for p in P])
        cand = [p.risultato.candidati_90() for p in P]
        et = np.array([p.risultato.supplementari_giocati for p in P])
        pen = np.array([p.risultato.rigori is not None for p in P])
        oss = statistiche(pred, x, y, et, pen, valuta, cand)
    else:
        valuta = np.ones(len(P), bool)
        oss = None
    sim = _simulate(pred, valuta)
    righe = {}
    for k, (tipo, regola) in SOGLIE.items():
        if k not in sim[0]:
            continue
        v = np.array([s[k] for s in sim])
        # soglie dai quantili empirici delle stagioni simulate (le predittive
        # non sono simmetriche): mai media ± 1,96 errori standard
        riga = {"media_attesa": float(v.mean()), "mediana_attesa": float(np.median(v)),
                "se_attesa_una_stagione": float(v.std(ddof=1)),
                "intervallo_95": [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))], "regola": regola}
        if oss is not None:
            o = oss[k]
            riga["osservato"] = o
            if tipo == "bilaterale":
                riga["fallimento"] = bool(o < riga["intervallo_95"][0] or o > riga["intervallo_95"][1])
            elif tipo == "inferiore":
                riga["fallimento"] = bool(o < riga["intervallo_95"][0])
            else:
                riga["fallimento"] = None
        righe[k] = riga
    gm = pred["medie_gol_estrazioni"]
    righe["gol_90"]["se_da_parametri"] = float(gm.std(ddof=1))       # μ_T, forze, stima
    # potenza dei controlli: segnale atteso se l'effetto non ci fosse, in unità di SE
    if pred["segnale_rot"] is not None and "rotazione_residuo_favorito" in righe:
        se = righe["rotazione_residuo_favorito"]["se_attesa_una_stagione"]
        righe["rotazione_residuo_favorito"]["segnale_senza_rotazione"] = pred["segnale_rot"]
        _z_o_nulla(righe["rotazione_residuo_favorito"], "z_atteso_senza_rotazione", pred["segnale_rot"], se)
    se_et = righe["supplementari"]["se_attesa_una_stagione"]
    righe["supplementari"]["attesi_con_eta_0"] = float(pred["q_et0"].sum())
    _z_o_nulla(righe["supplementari"], "z_atteso_senza_eta",
               float(pred["q_et0"].sum() - pred["q_et"].sum()), se_et)
    oss_xy = (x, y) if cal.osservate else None
    out = {"protocollo": cong["protocollo"], "stagione": cong["stagione"], "stima_id": cong["stima_id"],
           "partite": len(P), "partite_90_noto": int(valuta.sum()), "ritorni_esclusi": cal.escluse,
           "eliminazioni": int(pred["ko"].sum()),
           "fase1_champions": int(pred["rot"].sum()), "estrazioni": pred["r"], "stagioni_simulate": len(sim),
           "metriche": righe, "tabella_punteggi": _tabella_classi(oss, sim),
           "forma_condizionata_al_totale": _blocco_forma(pred, valuta, oss_xy)}
    if alternative:
        out["tabella_punteggi"]["potenza"] = _potenza_tabella(pred, valuta, sim)
    if oss is not None:
        out["logscore_M_osservato"] = oss["logscore_M"]
    if cong["protocollo"] == PROTOCOLLO_S15:
        out["ipotesi_sigillate"] = _ipotesi(pred, valuta, oss_xy)
    out["_valuta"], out["_oss_xy"] = valuta, oss_xy        # per report_s16; _pulito li toglie
    return out


# ── Protocollo s15-1: Silver Cup a parte, sensibilità, ipotesi sigillate ────
SILVER = "galactic silver cup"


def _sotto_calendario(cal: Calendario, tieni) -> Calendario:
    idx = [i for i, p in enumerate(cal.partite) if tieni(p)]
    return Calendario([cal.partite[i] for i in idx], cal.contesto.sotto(np.array(idx, int)), cal.osservate,
                      cal.escluse)


def _ipotesi(pred: dict, valuta: np.ndarray, oss_xy) -> dict:
    """H1 (meno pareggi) e H2 (più 2-1) dell'allegato sigillato s15: conteggi
    al 90' sulle partite con il 90' noto, quantili della predittiva,
    soglia unilaterale al 5%. Non decidono nulla."""
    X, Yy, _, _ = pred["sim"]
    v = valuta[None, :]
    sim = {"H1_pareggi": ((X == Yy) & v).sum(1),
           "H2_2-1": ((((X == 2) & (Yy == 1)) | ((X == 1) & (Yy == 2))) & v).sum(1)}
    out = {}
    for nome, c in sim.items():
        meno = nome.startswith("H1")
        soglia = float(np.percentile(c, 5 if meno else 95))
        r = {"direzione": "minore" if meno else "maggiore", "mediana_attesa": float(np.median(c)),
             "soglia_unilaterale_5": soglia}
        if oss_xy is not None:
            x, y = oss_xy
            o = int((((x == y) if meno else (((x == 2) & (y == 1)) | ((x == 1) & (y == 2)))) & valuta).sum())
            p = float(np.mean(c <= o)) if meno else float(np.mean(c >= o))
            r.update({"osservato": o, "p_unilaterale": p, "confermata": bool(p < 0.05)})
        out[nome] = r
    return out


def _descrittivo(rep_: dict) -> dict:
    for riga in rep_["metriche"].values():
        if "fallimento" in riga:
            riga["fallimento"] = None
    if "fallimento" in rep_.get("forma_condizionata_al_totale", {}):
        rep_["forma_condizionata_al_totale"]["fallimento"] = None
    rep_["nota"] = "descrittivo: riportato, non decide"
    return rep_


def _pulito(rep_: dict) -> dict:
    """Toglie i campi interni (_valuta, _oss_xy) prima di scrivere il report."""
    rep_.pop("_valuta", None); rep_.pop("_oss_xy", None)
    for v in rep_.values():
        if isinstance(v, dict):
            _pulito(v)
    return rep_


def report_s15(cal: Calendario, cong: dict, rec: dict, r: int | None = None, alternative: bool = False) -> dict:
    """Test principale sulle competizioni di S13 e S14 (Silver Cup esclusa);
    Silver Cup a parte, solo descrittiva; sensibilità su tutte le partite,
    che non decide; ipotesi sigillate su tutte le partite (come scritto
    nell'allegato)."""
    principale = report(_sotto_calendario(cal, lambda p: p.competizione != SILVER), cong, rec, r, alternative)
    principale.pop("ipotesi_sigillate", None)
    principale["test_principale"] = "competizioni di S13 e S14, Galactic Silver Cup esclusa"
    silver = [p for p in cal.partite if p.competizione == SILVER]
    if silver:
        principale["silver_cup"] = _descrittivo(
            report(_sotto_calendario(cal, lambda p: p.competizione == SILVER), cong, rec, r))
        tutte = report(cal, cong, rec, r)
        principale["ipotesi_sigillate"] = tutte.pop("ipotesi_sigillate")
        principale["sensibilita_tutte_le_partite"] = _descrittivo(tutte)
    else:
        principale["silver_cup"] = None
        principale["ipotesi_sigillate"] = report(cal, cong, rec, r)["ipotesi_sigillate"]
    return principale


# ── Protocollo s16-1: test principale sui pareggi al 90' ────────────────────
SOGLIA_CONFERMA = 0.05
SEMI_ROBUSTEZZA = (16001, 16002, 16003, 16004, 16005)


def _conteggio(X, Yy, maschera, quale: str) -> np.ndarray:
    if quale == "pareggi":
        c = X == Yy
    else:                                                  # "2-1": 2-1 o 1-2
        c = ((X == 2) & (Yy == 1)) | ((X == 1) & (Yy == 2))
    return (c & maschera).sum(axis=-1)


def _test_unilaterale(pred: dict, maschera: np.ndarray, oss_xy, quale: str, verso: str) -> dict:
    """Conteggio al 90' sulle partite in `maschera`, contro le stagioni
    simulate dalla predittiva. verso "minore": p = quota di simulate con
    conteggio ≤ osservato; "maggiore": ≥. Potenza contro le alternative in
    pred["sim_alt"], con la stessa regola (p < 0,05)."""
    X, Yy = pred["sim"][0], pred["sim"][1]
    nulla = _conteggio(X, Yy, maschera[None, :], quale)
    q = 5 if verso == "minore" else 95
    out = {"statistica": "pareggi al 90'" if quale == "pareggi" else "2-1 o 1-2 al 90'",
           "direzione": verso, "partite": int(maschera.sum()),
           "media_attesa": float(nulla.mean()), "mediana_attesa": float(np.median(nulla)),
           "quantile_unilaterale_5": float(np.percentile(nulla, q)),
           "intervallo_95": [float(np.percentile(nulla, 2.5)), float(np.percentile(nulla, 97.5))],
           "regola": "confermata se p unilaterale < 0,05 (p = quota di stagioni simulate con conteggio "
                     + ("≤" if verso == "minore" else "≥") + " osservato)"}

    def p_di(o):
        o = np.asarray(o)[..., None]
        return np.mean(nulla <= o, axis=-1) if verso == "minore" else np.mean(nulla >= o, axis=-1)

    potenza = {}
    for nome, (Xa, Ya) in pred.get("sim_alt", {}).items():
        ca = _conteggio(Xa, Ya, maschera[None, :], quale)
        potenza[nome] = {"potenza": float(np.mean(p_di(ca) < SOGLIA_CONFERMA)), "mediana": float(np.median(ca))}
    if potenza:
        out["potenza"] = potenza
    if oss_xy is not None:
        o = int(_conteggio(oss_xy[0], oss_xy[1], maschera, quale))
        p = float(p_di(o))
        out.update({"osservato": o, "p_unilaterale": p, "confermata": bool(p < SOGLIA_CONFERMA)})
    return out


def report_s16(cal: Calendario, cong: dict, rec: dict, r: int | None = None, alternative: bool = False,
               seme: int | None = None, pareggi: tuple = ()) -> dict:
    """Una sola popolazione: tutte le partite con il 90' noto, Silver Cup
    compresa. Test principale: meno pareggi al 90' (unilaterale, p < 0,05).
    Metriche di controllo sulla stessa popolazione. Secondarie, che non
    decidono: pareggi e forma senza Silver Cup, 2-1 verso l'alto, Silver Cup
    da sola."""
    pred = predittiva(cal, cong, rec, r, seme=seme, alternative=alternative, pareggi=pareggi)
    out = report(cal, cong, rec, r, alternative, pred=pred)
    valuta, oss_xy = out["_valuta"], out["_oss_xy"]
    out["forma_condizionata_al_totale"]["test"] = "metrica di controllo (soglia al 5%)"
    out["popolazione"] = "tutte le partite della stagione con il 90' noto, Galactic Silver Cup compresa"
    out["test_principale"] = _test_unilaterale(pred, valuta, oss_xy, "pareggi", "minore")
    senza = valuta & np.array([p.competizione != SILVER for p in cal.partite], bool)
    sec = {"pareggi_senza_silver_cup": _test_unilaterale(pred, senza, oss_xy, "pareggi", "minore"),
           "forma_senza_silver_cup": _blocco_forma(pred, senza, oss_xy),     # confrontabile con S13–S15
           "due_a_uno": _test_unilaterale(pred, valuta, oss_xy, "2-1", "maggiore")}
    for v in sec.values():
        v.pop("potenza", None)
        for k in ("confermata", "fallimento"):
            if k in v:
                v[k] = None                                # secondaria: riportata, non decide
        v["nota"] = "secondaria: riportata, non decide"
    sec["forma_senza_silver_cup"]["test"] = "secondaria, come il test principale di S13–S15"
    silver = [p for p in cal.partite if p.competizione == SILVER]
    sec["silver_cup"] = (_descrittivo(report(_sotto_calendario(cal, lambda p: p.competizione == SILVER),
                                             cong, rec, r)) if silver else None)
    out["secondarie"] = sec
    if seme is not None:
        out["seme"] = seme
    return _pulito(out)


def esiti_decisivi(rep_: dict) -> dict:
    """Solo le decisioni, per la tabella di robustezza (sezione 7 del protocollo)."""
    m = rep_["metriche"]
    return {"test_principale_confermato": rep_["test_principale"].get("confermata"),
            "p_test_principale": rep_["test_principale"].get("p_unilaterale"),
            **{f"{k}_fallimento": m[k].get("fallimento") for k in
               ("gol_90", "logscore_M_meno_A", "logscore_M_meno_B", "dss_A_meno_M", "dss_B_meno_M")},
            "forma_fallimento": rep_["forma_condizionata_al_totale"].get("fallimento")}


# ── Scomposizione del livello atteso ─────────────────────────────────────────

def scomposizione_livello(cal: Calendario, cong: dict, rec: dict, pred: dict) -> dict:
    """Dal μ previsto ai gol attesi per partita sul calendario: AR(1), campo,
    forze delle squadre (mix di competizioni e di avversari), rotazione,
    media sulle estrazioni (Jensen)."""
    stima = stima_da_record(rec)
    lv = cong["livello"]
    b = stima.stagioni.index(cong["stagione_base"])
    mu_b = float(stima.mu[b])
    mu_ar = lv["mu_medio"] + lv["rho"] * (mu_b - lv["mu_medio"])
    P = cal.partite
    idx = {q: i for i, q in enumerate(stima.squadre)}
    ci = np.array([idx[p.casa] for p in P]); ti = np.array([idx[p.trasferta] for p in P])
    h = np.array([0.0 if p.neutro else 1.0 for p in P])
    rot = np.array([rotazione_formazioni(p.competizione, p.giornata) for p in P])
    att, dif = stima.att[b], stima.dif[b]
    ha, hd = stima.h_att, stima.h_dif

    def gol(a, d_, con_rot):
        o = np.zeros(len(P))
        if con_rot and stima.c_rotazione is not None:
            delta = (a[ci] + d_[ci]) - (a[ti] + d_[ti])
            o = np.where(rot, 0.5 * stima.tetto_rotazione *
                         forma_rotazione(delta, stima.c_rotazione, stima.forma_rotazione)[0], 0.0)
        return float(np.mean(np.exp(mu_ar + a[ci] - d_[ti] + ha * h - o) + np.exp(mu_ar + a[ti] - d_[ci] - hd * h + o)))

    zero = np.zeros_like(att)
    g_casa = math.exp(mu_ar + ha) + math.exp(mu_ar - hd)
    g_campi = gol(zero, zero, False)
    g_forze = gol(att, dif, False)
    g_rot = gol(att, dif, True)
    g_pred = float(np.mean(pred["medie_gol_estrazioni"]))
    return {"mu_base": mu_b, "mu_previsto_ar1": mu_ar,
            "gol_forze_medie_in_casa": g_casa,
            "effetto_campi_neutri": g_campi - g_casa,
            "effetto_forze_e_avversari": g_forze - g_campi,
            "effetto_rotazione": g_rot - g_forze,
            "effetto_jensen_estrazioni": g_pred - g_rot,
            "gol_attesi_per_partita": g_pred,
            "quota_neutre": float(1 - h.mean())}


# ── CLI ──────────────────────────────────────────────────────────────────────

def _calendario(stagione: int, osservate: bool) -> Calendario:
    """Partite manuali con risultato della stagione, anche parziale: le
    metriche si calcolano su quelle già scritte."""
    st = partite_manuali(stagione)
    if not st.partite:
        raise SystemExit(f"nessuna partita manuale nella stagione {stagione}")
    partite, ctx, escluse = contesto_calendario(st.partite, osservate)
    return Calendario(partite, ctx, osservate, escluse)


def calendario_potenza(stagione: int, integra: int | None = None) -> Calendario:
    """Abbinamenti della `stagione` (anche senza risultati, solo righe
    manuali: il calendario generato dall'app); i turni non ancora generati si
    prendono dalla stagione `integra`, come approssimazione."""
    reg = RegistroSquadre.da_file()
    df = db.leggi_partite_per_stima()
    # Ordine canonico (come carica_partite): il Monte Carlo assegna le
    # estrazioni alle partite in quest'ordine, che così dipende solo dal
    # contenuto delle righe e non dagli id (che cambiano se un turno si rigenera).
    tutte = sorted(df.to_dict("records"), key=_riga_canonica)
    righe = [r for r in tutte if int(r["stagione"]) == stagione]

    def da_riga(r):
        return PartitaCalendario(int(r["stagione"]), str(r["Competizione"]), str(r["giornata"]),
                                 reg.id_di(r["squadra_casa"]), reg.id_di(r["squadra_trasferta"]),
                                 str(r.get("campo") or "").strip().casefold() == "neutro")
    partite = [da_riga(r) for r in righe]
    if integra is not None:
        presenti = {(p.competizione, p.giornata) for p in partite}
        altre = [r for r in tutte if int(r["stagione"]) == integra
                 and (str(r["Competizione"]), str(r["giornata"])) not in presenti]
        partite += [da_riga(r) for r in altre]
    if not partite:
        raise SystemExit(f"nessuna partita nel calendario della stagione {stagione}")
    partite, ctx, _ = contesto_calendario(partite, osservate=False)
    return Calendario(partite, ctx, False)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("comando", choices=["congela", "potenza", "valuta", "livello", "robustezza"])
    ap.add_argument("--stagione", type=int, required=True)
    ap.add_argument("--file", type=Path, required=True)
    ap.add_argument("--calendario", type=int, help="potenza/livello: stagione di cui usare gli abbinamenti")
    ap.add_argument("--integra", type=int, help="potenza/livello: stagione da cui prendere i turni non ancora generati")
    ap.add_argument("--estrazioni", type=int)
    ap.add_argument("--uscita", type=Path)
    ap.add_argument("--pareggi", type=str, help="potenza (s16-1): fattori delle alternative, es. 0.85,0.9")
    a = ap.parse_args(argv)
    if a.comando == "congela":
        if a.file.exists():
            raise SystemExit(f"{a.file} esiste già: un congelamento non si riscrive")
        cong = congela(a.stagione, a.estrazioni or R_PREDEFINITO)
        a.file.parent.mkdir(parents=True, exist_ok=True)
        a.file.write_text(json.dumps(cong, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({k: cong[k] for k in ("stagione", "commit", "stima_id", "stima_impronta")}, indent=2))
        return
    cong, rec = carica_congelamento(a.file)
    if cong["sorgente_valutazione_sha256"] != _sorgente():
        print("ATTENZIONE: lo script di valutazione è cambiato dopo il congelamento", file=sys.stderr)
    if a.comando in ("potenza", "livello"):
        cal = calendario_potenza(a.calendario, a.integra)
    else:                                              # valuta, robustezza
        if a.stagione != cong["stagione"]:
            raise SystemExit("la stagione non è quella congelata")
        cal = _calendario(a.stagione, osservate=True)
    if a.comando == "livello":
        pred = predittiva(cal, cong, rec, a.estrazioni)
        out = scomposizione_livello(cal, cong, rec, pred)
    elif cong["protocollo"] == VERSIONE_PROTOCOLLO:
        if a.comando == "robustezza":
            out = {"protocollo": cong["protocollo"], "stagione": cong["stagione"],
                   "esecuzioni": [{"seme": s, **esiti_decisivi(report_s16(cal, cong, rec, a.estrazioni, seme=s))}
                                  for s in SEMI_ROBUSTEZZA]}
        else:
            pareggi = tuple(float(v) for v in a.pareggi.split(",")) if a.pareggi else ()
            out = report_s16(cal, cong, rec, a.estrazioni, alternative=a.comando == "potenza", pareggi=pareggi)
    elif a.comando == "robustezza":
        raise SystemExit("robustezza: solo per il protocollo " + VERSIONE_PROTOCOLLO)
    else:
        fn = report if cong["protocollo"] == PROTOCOLLO_S13 else report_s15
        out = _pulito(fn(cal, cong, rec, a.estrazioni, alternative=a.comando == "potenza"))
    testo = json.dumps(out, indent=2, ensure_ascii=False)
    if a.uscita:
        # in cieco per l'autore: nel terminale solo righe di stato
        a.uscita.write_text(testo, encoding="utf-8")
        print(f"scritto {a.uscita} (sha256 {hashlib.sha256(testo.encode('utf-8')).hexdigest()})")
    else:
        print(testo)


if __name__ == "__main__":
    main()
