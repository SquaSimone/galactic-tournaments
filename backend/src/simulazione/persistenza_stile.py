"""Persistenza di forza e stile senza la penalità fra stagioni (sola lettura).

    python -m src.simulazione.persistenza_stile --stima 6 [--uscita file.json]

Serve a scegliere la persistenza della deriva sugli assi (spec 10.17): gli
incrementi della stima non possono dirla, perché sono lisciati da una penalità
che tratta att e dif come indipendenti. Criterio, fissato prima di guardare
(29/11/2026):
- att e dif per stagione senza penalità fra stagioni: stesso modello della
  media della stima indicata (rotazione), scala delle innovazioni resa
  trascurabile (s = 10), somma zero per stagione; le stagioni della stima;
- corr(k), k = 1..5, su tutte le coppie (squadra, s, s+k), separatamente per
  forza = att + dif e stile = att − dif; decidono le coppie che non
  attraversano S4→S5 (rottura di formato), le altre si riportano;
- corr(k) = R·ρ^k ai minimi quadrati (R assorbe il rumore delle stime di una
  stagione); intervallo al 95% con bootstrap per squadre (1000 repliche);
- metodo valido se l'estremo inferiore di ρ_forza è ≥ 0,9;
- stile: inferiore > 0,9 persistente; superiore < 0,9 si rinnova; altrimenti
  indeterminato (decide la testimonianza dell'autore).
Esito con la stima 6: forza ρ 0,9958 [0,9905; 1], stile ρ 1 [0,788; 1]:
indeterminato, deciso persistente.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

import src.db as db
from src.simulazione.dati import Storico, carica_partite
from src.simulazione.dinamico import Penalita, stima_dinamica
from src.simulazione.persistenza import stima_da_record

KS = np.arange(1, 6)
GRIGLIA = np.linspace(0.0, 1.0, 10001)
POT = GRIGLIA[:, None] ** KS[None, :]
SOGLIA = 0.9
ROTTURA = 5
REPLICHE = 1000
SEME = 2911


def adatta(c: np.ndarray) -> tuple[float, float]:
    """Minimi quadrati di R·ρ^k: per ogni ρ della griglia, R in forma chiusa."""
    R = (POT @ c) / np.maximum((POT ** 2).sum(1), 1e-300)
    sse = ((R[:, None] * POT - c[None, :]) ** 2).sum(1)
    j = int(np.argmin(sse))
    return float(R[j]), float(GRIGLIA[j])


def curva(X: np.ndarray, stagioni: list[int], squadre: np.ndarray, con_rottura: bool) -> tuple[np.ndarray, list]:
    c, n = [], []
    for k in KS:
        xs, ys = [], []
        for i in range(len(stagioni) - k):
            if not con_rottura and stagioni[i] < ROTTURA <= stagioni[i + k]:
                continue
            xs.append(X[i, squadre]); ys.append(X[i + k, squadre])
        x, y = np.concatenate(xs), np.concatenate(ys)
        c.append(float(np.corrcoef(x, y)[0, 1])); n.append(len(x))
    return np.array(c), n


def analisi(stima_id: int) -> dict:
    rec = db.leggi_stima(stima_id)
    if rec is None:
        raise SystemExit(f"la stima {stima_id} non esiste")
    rif = stima_da_record(rec)
    tutto = carica_partite(db.leggi_partite_per_stima().to_dict("records"))
    storico = Storico(partite=[p for p in tutto.partite if p.stagione in set(rif.stagioni)])
    st = stima_dinamica(storico, Penalita("gauss", 10.0), c_rotazione=rif.c_rotazione,
                        forma_rotazione=rif.forma_rotazione)
    stagioni = list(st.stagioni)
    a, d = np.asarray(st.att), np.asarray(st.dif)
    tutte = np.arange(a.shape[1])
    rng = np.random.default_rng(SEME)
    out = {"stima_id": stima_id, "stagioni": stagioni, "assi": {}}
    for nome, X in (("forza", a + d), ("stile", a - d)):
        out["assi"][nome] = {}
        for con_rottura in (False, True):
            c, n = curva(X, stagioni, tutte, con_rottura)
            R, rho = adatta(c)
            boot = [adatta(curva(X, stagioni, rng.choice(tutte, len(tutte)), con_rottura)[0])[1]
                    for _ in range(REPLICHE)]
            lo, hi = np.percentile(boot, [2.5, 97.5])
            out["assi"][nome]["con_rottura" if con_rottura else "senza_rottura"] = {
                "corr": c.round(4).tolist(), "coppie": n, "R": R, "rho": rho,
                "intervallo_95": [float(lo), float(hi)]}
    f, s = out["assi"]["forza"]["senza_rottura"], out["assi"]["stile"]["senza_rottura"]
    if f["intervallo_95"][0] < SOGLIA:
        out["esito"] = "metodo non valido"
    elif s["intervallo_95"][0] > SOGLIA:
        out["esito"] = "persistente"
    elif s["intervallo_95"][1] < SOGLIA:
        out["esito"] = "si rinnova"
    else:
        out["esito"] = "indeterminato"
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--stima", type=int, required=True)
    ap.add_argument("--uscita", type=Path)
    a = ap.parse_args(argv)
    out = analisi(a.stima)
    testo = json.dumps(out, indent=2, ensure_ascii=False)
    if a.uscita:
        a.uscita.write_text(testo, encoding="utf-8")
    print(testo)


if __name__ == "__main__":
    main()
