"""
Export dei dati dei grafici del paper (sola lettura).

    python -m src.simulazione.export_grafici --stima 5 --uscita ../export/grafici-paper

Per il paper i nomi delle squadre sono quelli pubblici (`src/nomi-pubblici.json`,
strato di sola presentazione): si traducono solo al momento di scrivere i CSV,
dopo tutti i calcoli. `--nomi interni` scrive i nomi del DB.

Scrive quattro CSV (intestazione, punto decimale, una riga per osservazione):

- livello_gol.csv: per stagione, gol al 90' osservati, μ stimato con errore
  standard, gol a forze medie in casa (indice), gol attesi sul calendario;
- squadre_stagioni.csv: per squadra e stagione, gol fatti e subiti osservati e
  attesi, forza (att + dif) con errore standard;
- supplementari_stagione.csv: per stagione, partite che possono andare ai
  supplementari, supplementari e rigori osservati e attesi (con η e con η = 0);
- champions_fase1_giornate.csv: per squadra e giornata della fase 1 della
  Galactic Champions Cup, nelle stagioni in cui le giornate si ricostruiscono
  dall'ordine delle partite (terne di squadre tutte diverse).

Modello completo della stima indicata: medie con campo neutro e rotazione,
forma dei punteggi congiunta con η, supplementari con r e κ. Gli attesi sulle
stagioni stimate sono in campione e le colonne lo dicono (`_in_campione`).
Le medie dei gol usano le partite con il 90' noto (escluse le partite ai
rigori senza il 90' scritto); la colonna `partite` conta quelle usate.
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import math
from pathlib import Path

import numpy as np

import src.db as db
from src.simulazione.congiunta import NESSUNO, Contesto
from src.simulazione.dati import carica_partite, rotazione_formazioni
from src.simulazione.persistenza import distribuzione_corrente, stima_da_record
from src.nomi_pubblici import mappa as mappa_nomi_pubblici
from src.squadre import RegistroSquadre

Y = 40


def _scrivi(cartella: Path, nome: str, intest: list, righe: list) -> int:
    with open(cartella / nome, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(intest)
        for r in righe:
            w.writerow([f"{v:.6f}" if isinstance(v, float) else v for v in r])
    return len(righe)


def giornate_ricostruibili(P: list, idx: list) -> dict[tuple, bool]:
    """Per (stagione, girone): True se l'ordine 0..29 dà 10 terne di partite
    con 6 squadre diverse (le giornate), come nelle partite generate dall'app."""
    gironi = collections.defaultdict(list)
    for i in idx:
        gironi[(P[i].stagione, P[i].giornata)].append(i)
    out = {}
    for k, ii in gironi.items():
        ii.sort(key=lambda i: P[i].ordine)
        ok = sorted(P[i].ordine for i in ii) == list(range(30))
        ok = ok and all(len({q for i in ii[3 * t:3 * t + 3] for q in (P[i].casa, P[i].trasferta)}) == 6
                        for t in range(10))
        out[k] = ok
    return out


def calcola(stima_id: int, fino_a: int | None = None, champions: bool = True, squadre: bool = True) -> dict:
    """Le tabelle dei grafici, senza scrivere niente: {nome del file:
    (intestazione, righe)} più i conteggi. `fino_a`: si tengono solo le
    stagioni precedenti (una stagione sotto test e le successive restano fuori
    dai dati e dagli attesi). `champions=False` salta la tabella della fase 1,
    `squadre=False` quella per squadra. `livello_95`: per stagione, i gol a
    forze medie agli estremi di μ ± 1,96 SE (incertezza della stima del
    livello, non variabilità della stagione)."""
    reg = RegistroSquadre.da_file()
    rec = db.leggi_stima(stima_id)
    if rec is None:
        raise SystemExit(f"stima {stima_id} inesistente")
    stima = stima_da_record(rec)
    modello, d = distribuzione_corrente(rec)
    modello0 = modello.con_cursori(1.0, 1.0, 0.0)
    r_et, kappa = d["supplementari"]["r"], d["supplementari"]["kappa_tie"]
    st = carica_partite(db.leggi_partite_per_stima().to_dict("records"))
    tenute = [(i, s) for i, s in enumerate(stima.stagioni) if fino_a is None or s < fino_a]
    P = [p for p in st.partite if p.stagione in {s for _, s in tenute}]
    st.partite = P
    ctx = Contesto.dallo_storico(st)
    lam = np.array([stima.medie_partita(p)[:2] for p in P])
    lc, lt = lam[:, 0], lam[:, 1]
    noto = np.array([p.risultato.novanta_osservato for p in P])
    x = np.array([(p.risultato.novanta or (0, 0))[0] for p in P])
    y = np.array([(p.risultato.novanta or (0, 0))[1] for p in P])
    stag = np.array([p.stagione for p in P])
    casa_id = np.array([p.casa for p in P])
    trasf_id = np.array([p.trasferta for p in P])
    L = stima.layout
    g = np.arange(Y)
    diff = g[:, None] - g[None, :]

    def tabelle(mod, m):
        return mod.con_supporto(Y).tabella(lc[m], lt[m], ctx.sotto(m))

    uscite = {}

    def gol_forze_medie(mu: float) -> float:
        """Gol di una partita fra squadre medie, in casa, al livello μ."""
        return math.exp(mu + stima.h_att) + math.exp(mu - stima.h_dif)

    righe, livello_95 = [], []
    for i, s in tenute:
        m = (stag == s) & noto
        mu = float(stima.mu[i])
        se = float(math.sqrt(stima.cov[i, i]))
        righe.append([s, int(m.sum()), float(np.mean(x[m] + y[m])), mu, se,
                      gol_forze_medie(mu), float(np.mean(lc[m] + lt[m]))])
        livello_95.append((gol_forze_medie(mu - 1.96 * se), gol_forze_medie(mu + 1.96 * se)))
    uscite["livello_gol.csv"] = ([
        "stagione", "partite", "gol_90_osservati_media", "mu_stimato_in_campione", "mu_err_std",
        "gol_indice_in_campione", "gol_attesi_calendario_in_campione"], righe)

    righe, ids = [], []
    for si, s in (tenute if squadre else []):
        for j, q in enumerate(stima.squadre):
            casa = (stag == s) & noto & (casa_id == q)
            fuori = (stag == s) & noto & (trasf_id == q)
            n = int(casa.sum() + fuori.sum())
            nan = float("nan")
            v = np.zeros(L.Pn)
            v[L.att(si, j)] = 1.0
            v[L.dif(si, j)] = 1.0
            righe.append([reg.nome_di(q), s, n,
                          float((x[casa].sum() + y[fuori].sum()) / n) if n else nan,
                          float((y[casa].sum() + x[fuori].sum()) / n) if n else nan,
                          float((lc[casa].sum() + lt[fuori].sum()) / n) if n else nan,
                          float((lt[casa].sum() + lc[fuori].sum()) / n) if n else nan,
                          float(stima.att[si, j] + stima.dif[si, j]), float(math.sqrt(v @ stima.cov @ v))])
            ids.append(int(q))
    if squadre:
        uscite["squadre_stagioni.csv"] = ([
        "squadra", "stagione", "partite", "gol_fatti_media", "gol_subiti_media", "attesi_fatti_media_in_campione",
            "attesi_subiti_media_in_campione", "forza_in_campione", "forza_err_std"], righe)

    ko = ctx.tipo != NESSUNO
    lg = np.array([math.lgamma(v + 1) for v in g])

    def q_parita(a, b):
        pc = np.exp(g * np.log(r_et * a[:, None] / 3) - r_et * a[:, None] / 3 - lg)
        pt = np.exp(g * np.log(r_et * b[:, None] / 3) - r_et * b[:, None] / 3 - lg)
        D = (pc * pt).sum(1)
        return kappa * D / (kappa * D + 1 - D)

    cella = diff[None] == ctx.d[ko][:, None, None]
    pet = (tabelle(modello, ko) * cella).sum((1, 2))
    pet0 = (tabelle(modello0, ko) * cella).sum((1, 2))
    pen = pet * q_parita(lc[ko], lt[ko])
    sk = stag[ko]
    et_oss = np.array([p.risultato.supplementari_giocati for p in P])[ko]
    pen_oss = np.array([p.risultato.rigori is not None for p in P])[ko]
    righe = [[s, int((sk == s).sum()), int(et_oss[sk == s].sum()), float(pet[sk == s].sum()),
              float(pet0[sk == s].sum()), int(pen_oss[sk == s].sum()), float(pen[sk == s].sum())]
             for _, s in tenute]
    uscite["supplementari_stagione.csv"] = ([
        "stagione", "partite_che_possono_andare_ai_supplementari", "supplementari_osservati",
        "supplementari_attesi_con_eta_in_campione", "supplementari_attesi_eta_zero_in_campione",
        "rigori_osservati", "rigori_attesi_in_campione"], righe)

    f1 = [i for i, p in enumerate(P) if champions and rotazione_formazioni(p.competizione, p.giornata)]
    ok = giornate_ricostruibili(P, f1)
    stagioni_ok = sorted({s for (s, _), v in ok.items() if v and all(w for (t, _), w in ok.items() if t == s)})
    idx = [i for i in f1 if P[i].stagione in stagioni_ok]
    m = np.zeros(len(P), bool)
    m[idx] = True
    righe = []
    if idx:
        T = tabelle(modello, m)
        pv, pp, ps = (T * (diff > 0)).sum((1, 2)), (T * (diff == 0)).sum((1, 2)), (T * (diff < 0)).sum((1, 2))
        for n, i in enumerate(np.flatnonzero(m)):
            p = P[i]
            gior = p.ordine // 3 + 1
            a, b = p.risultato.finale
            righe.append([p.stagione, reg.nome_di(p.casa), gior, a, b, float(lc[i]), float(lt[i]),
                          3 if a > b else 1 if a == b else 0, float(3 * pv[n] + pp[n])])
            righe.append([p.stagione, reg.nome_di(p.trasferta), gior, b, a, float(lt[i]), float(lc[i]),
                          3 if b > a else 1 if a == b else 0, float(3 * ps[n] + pp[n])])
        righe.sort(key=lambda r: (r[0], r[1], r[2]))
    if champions:
        uscite["champions_fase1_giornate.csv"] = ([
            "stagione", "squadra", "giornata", "gol_fatti", "gol_subiti", "attesi_fatti_in_campione",
            "attesi_subiti_in_campione", "punti", "punti_attesi_in_campione"], righe)

    return {"stima_id": int(rec["id"]), "stagioni": [s for _, s in tenute], "tabelle": uscite, "livello_95": livello_95,
            "squadre_id": ids, "partite_lette": len(P), "partite_90_noto": int(noto.sum()),
            "stagioni_giornate_champions": stagioni_ok}


def _con_nomi_pubblici(intest: list, righe: list) -> list:
    """Le righe con il nome pubblico nelle colonne `squadra`. Solo in uscita:
    `calcola` lavora sempre con i nomi interni."""
    m = mappa_nomi_pubblici()
    col = [i for i, h in enumerate(intest) if h == "squadra"]
    return [[m.squadra(v) if i in col else v for i, v in enumerate(r)] for r in righe]


def esporta(stima_id: int, uscita: Path, nomi: str = "pubblici") -> dict:
    if nomi not in ("pubblici", "interni"):
        raise ValueError(f"nomi: {nomi!r} (pubblici o interni)")
    uscita = Path(uscita)
    uscita.mkdir(parents=True, exist_ok=True)
    c = calcola(stima_id)
    conteggi = {nome: _scrivi(uscita, nome, intest, _con_nomi_pubblici(intest, righe) if nomi == "pubblici" else righe)
                for nome, (intest, righe) in c["tabelle"].items()}
    return {"stima_id": c["stima_id"], "nomi": nomi, "righe": conteggi, "partite_lette": c["partite_lette"],
            "partite_90_noto": c["partite_90_noto"], "stagioni_giornate_champions": c["stagioni_giornate_champions"]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stima", type=int, required=True, help="id della stima (anche archiviata)")
    ap.add_argument("--uscita", type=Path, required=True, help="cartella dei CSV (fuori da git)")
    ap.add_argument("--nomi", choices=("pubblici", "interni"), default="pubblici",
                    help="nomi delle squadre nei CSV (predefinito: pubblici, per il paper)")
    a = ap.parse_args(argv)
    print(json.dumps(esporta(a.stima, a.uscita, a.nomi), indent=1))


if __name__ == "__main__":
    main()
