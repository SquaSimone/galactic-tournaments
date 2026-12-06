"""
Sensibilità ai 90' ricostruiti dopo (verifica descrittiva, non cambia il modello).

I 90' delle partite decise ai supplementari della S1 (4 certamente, scritti
mentre si compilava la S2 o la S3) e forse della S2 sono stati ricostruiti
dopo, quando l'autore ha adottato il formato [ ]; dalla S3 in poi sono stati
scritti insieme al risultato. Qui si ristima la stima 6 (S1-S14) trattando
quei 90' come sconosciuti, con lo stesso meccanismo delle partite censurate
(somma sui candidati al 90', con il fattore dei supplementari come offset).

    python -m src.simulazione.sensibilita_novanta --uscita FILE [--commit HASH]

Solo lettura: legge le partite e la stima 6 dal DB indicato da DATABASE_URL
(da eseguire su una copia), non scrive niente nel DB e non salva stime.

Varianti (partite mascherate):
  A  tutte le partite decise ai supplementari di S1 e S2 (13 + 14). Le celle
     degli Excel con l'asterisco e senza [ ] sono 3, tutte di partite ai
     rigori (S5: Hazars-Stella Rossa 2-2 (4-3), Red Devil-Wambas 2-2* (3-2)),
     il cui 90' è già trattato come sconosciuto: nessuna partita in più.
  B  le 4 della S1 ricostruite di certo (assenti in "Stagione 1 - orig.xlsm")
     e tutte quelle della S2.

Candidati al 90' di una partita mascherata, finale a-b: i punteggi (x, y)
con x − y = d, 0 ≤ x ≤ a, 0 ≤ y ≤ b, dove d è quello del contesto (gara secca
0, ritorno il risultato dell'andata: il 90' che porta ai supplementari). Il 90'
scritto deve essere fra i candidati: lo script lo verifica.

Criterio, dichiarato prima di eseguire:
  "invariato" se per r, κ_tie ed η (distribuzione a fedeltà piena) la
  differenza dalla stima 6 è sotto un errore standard della stima 6, e se le
  frequenze previste di supplementari e rigori per stagione (partite a
  eliminazione, S1-S14) cambiano di meno di 0,5 partite;
  altrimenti "cambia", riportato così com'è.

Prima delle varianti: l'impronta del dataset deve essere quella della stima 6,
e la ristima senza maschera deve riprodurla (si riportano gli scarti).
Si riportano anche, senza criterio: log-verosimiglianza della media e della
distribuzione valutate sugli stessi dati mascherati con i parametri della
stima 6 e con quelli ristimati, φ, scarto massimo delle forze di S1-S2 e
salto di Pullsar fra S4 e S5.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import time

import numpy as np

from src.simulazione.congiunta import (H_SCELTA, Contesto, FedeltaPiena, indicatori_eliminazione, osservazioni,
                                       pesi_stagioni, stima_fedelta_piena, verosimiglianza)
from src.simulazione.dati import Caso, Risultato, Storico, carica_partite
from src.simulazione.dinamico import (C_ROTAZIONE, FORMA_ROTAZIONE, PENALITA_SCELTA, ROTTURE_FORMATO,
                                      ModelloDinamico, stima_dinamica)
from src.simulazione.persistenza import confronta_media, distribuzione_da_record, record_stima, stima_da_record
from src.simulazione.stima import prepara

STIMA_RIFERIMENTO = 6
ULTIMA_STAGIONE = 14
PULLSAR = 16
SOGLIA_FREQUENZE = 0.5
# Le 4 partite della S1 il cui 90' manca in "Stagione 1 - orig.xlsm"
# (stagione, competizione, giornata, casa, trasferta, risultato nel DB).
RICOSTRUITE_S1 = (
    (1, "galactic champions cup", "Fase 3 - Ottavi di Finale", "Real Galactic", "Tecnodroid", "2-1 [0-0]"),
    (1, "galactic champions cup", "Fase 3 - Semifinale", "Rykers", "Team Paradisia", "3-1 [1-1]"),
    (1, "cup of 8", "Semifinale Cup of 8", "Xenox", "Shadow", "2-1 [1-1]"),
    (1, "cup of 8", "Finale Cup of 8", "Xenox", "Team Paradisia", "1-2 [1-1]"),
)
CRITERIO = ("invariato se per r, κ_tie ed η la differenza dalla stima 6 è sotto un errore standard della "
            "stima 6, e se le frequenze previste di supplementari e rigori per stagione cambiano di meno "
            "di 0,5 partite; altrimenti cambia")


@dataclasses.dataclass(frozen=True)
class RisultatoNovantaIgnoto(Risultato):
    """Deciso ai supplementari, 90' sconosciuto: candidati con x − y = d."""
    d: int = 0

    @property
    def caso(self) -> Caso:
        return Caso.SUPPLEMENTARI

    def candidati_90(self):
        a, b = self.finale
        return [(x, x - self.d) for x in range(max(0, self.d), a + 1) if 0 <= x - self.d <= b]


def decise_ai_supplementari(p) -> bool:
    return p.risultato.caso is Caso.SUPPLEMENTARI


def maschera(storico: Storico, ctx: Contesto, scelta) -> tuple[Storico, list[dict]]:
    """Storico con i 90' delle partite scelte resi sconosciuti, e l'elenco."""
    partite, elenco = [], []
    for k, p in enumerate(storico.partite):
        if not scelta(p):
            partite.append(p)
            continue
        r = p.risultato
        nuovo = RisultatoNovantaIgnoto(finale=r.finale, novanta_scritto=None, rigori=None,
                                       asterisco=r.asterisco, d=int(ctx.d[k]))
        cand = nuovo.candidati_90()
        if r.novanta_scritto not in cand:
            raise AssertionError(f"90' scritto fuori dai candidati: {p}")
        partite.append(dataclasses.replace(p, risultato=nuovo))
        elenco.append({"stagione": p.stagione, "competizione": p.competizione, "giornata": p.giornata,
                       "indice": p.indice, "finale": list(r.finale), "novanta_scritto": list(r.novanta_scritto),
                       "d": int(ctx.d[k]), "candidati": [list(c) for c in cand]})
    return dataclasses.replace(storico, partite=partite), elenco


def adatta(storico: Storico):
    stima = stima_dinamica(storico, PENALITA_SCELTA, rotture=ROTTURE_FORMATO, c_rotazione=C_ROTAZIONE,
                           forma_rotazione=FORMA_ROTAZIONE)
    oss = osservazioni(storico.partite, [stima.medie_partita(p)[:2] for p in storico.partite],
                       contesto=Contesto.dallo_storico(storico))
    return stima, stima_fedelta_piena(oss)


def parametri(modello, r, k, cov_forma, cov_log) -> dict:
    nomi = modello.struttura.nomi()
    i = nomi.index("eta_eliminazioni")
    return {"r": r, "se_r": r * math.sqrt(cov_log[0][0]),
            "kappa_tie": k, "se_kappa_tie": k * math.sqrt(cov_log[1][1]),
            "eta": float(modello.parametri[i]), "se_eta": math.sqrt(cov_forma[i][i])}


def frequenze_per_stagione(storico: Storico, stima, modello, r, k) -> dict:
    ctx = Contesto.dallo_storico(storico)
    ko = ctx.tipo > 0
    lam = np.array([stima.medie_partita(p)[:2] for p in storico.partite])
    ind = indicatori_eliminazione(modello, r, k, lam[ko, 0], lam[ko, 1], ctx.sotto(ko))
    st = np.array([p.stagione for p in storico.partite])[ko]
    return {int(s): {"supplementari": float(ind["p_supplementari"][st == s].sum()),
                     "rigori": float(ind["p_rigori"][st == s].sum())} for s in sorted(set(st))}


def loglik_media(storico: Storico, u) -> float:
    mod = ModelloDinamico(prepara(storico), PENALITA_SCELTA, ROTTURE_FORMATO, C_ROTAZIONE, FORMA_ROTAZIONE)
    return float(mod.derivate(u)[1])


def loglik_distribuzione(storico: Storico, stima, modello, r, k) -> float:
    oss = osservazioni(storico.partite, [stima.medie_partita(p)[:2] for p in storico.partite],
                       contesto=Contesto.dallo_storico(storico))
    w = pesi_stagioni(oss.stagione, int(oss.stagione.max()) + 1, H_SCELTA)
    return float(verosimiglianza(modello, oss.con_offset_supplementari(r, k), w)[0])


def forza(stima, stagione, squadra) -> float:
    s, i = stima.stagioni.index(stagione), stima.squadre.index(squadra)
    return float(stima.att[s, i] + stima.dif[s, i])


def riassunto_stima(storico, stima, modello, r, k, cov_forma, cov_log) -> dict:
    return {"parametri": parametri(modello, r, k, cov_forma, cov_log),
            "frequenze": frequenze_per_stagione(storico, stima, modello, r, k),
            "phi": stima.phi, "loglik_media_propria": stima.loglik,
            "salto_pullsar_s4_s5": forza(stima, 5, PULLSAR) - forza(stima, 4, PULLSAR)}


def confronto(rif: dict, var: dict) -> dict:
    out, invariato = {}, True
    for nome in ("r", "kappa_tie", "eta"):
        delta = var["parametri"][nome] - rif["parametri"][nome]
        se = rif["parametri"]["se_" + nome]
        ok = abs(delta) < se
        invariato &= ok
        out[nome] = {"stima_6": rif["parametri"][nome], "variante": var["parametri"][nome], "differenza": delta,
                     "se_stima_6": se, "differenza_su_se": delta / se, "sotto_un_se": ok}
    freq = {}
    for s, f6 in rif["frequenze"].items():
        fv = var["frequenze"][s]
        d = {q: fv[q] - f6[q] for q in ("supplementari", "rigori")}
        ok = all(abs(v) < SOGLIA_FREQUENZE for v in d.values())
        invariato &= ok
        freq[s] = {"stima_6": f6, "variante": fv, "differenza": d, "sotto_0_5": ok}
    out["frequenze_per_stagione"] = freq
    out["esito"] = "invariato" if invariato else "cambia"
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--uscita", required=True)
    ap.add_argument("--commit", help="commit su cui gira lo script, da registrare nei risultati")
    args = ap.parse_args(argv)
    from src.db import leggi_partite_per_stima, leggi_stima

    t0 = time.time()
    righe = [r for r in leggi_partite_per_stima().to_dict("records") if int(r["stagione"]) <= ULTIMA_STAGIONE]
    storico = carica_partite(righe)
    rec6 = leggi_stima(STIMA_RIFERIMENTO)
    if storico.impronta["sha256"] != rec6["impronta_dataset"]:
        raise SystemExit(f"impronta del dataset diversa da quella della stima {STIMA_RIFERIMENTO}: "
                         f"{storico.impronta['sha256']} contro {rec6['impronta_dataset']}")
    stima6 = stima_da_record(rec6)
    d6 = distribuzione_da_record(rec6)
    mod6 = FedeltaPiena.modello_da_dict(d6)
    r6, k6 = d6["supplementari"]["r"], d6["supplementari"]["kappa_tie"]
    rif = riassunto_stima(storico, stima6, mod6, r6, k6, d6["cov_sandwich"], d6["supplementari"]["cov_log"])
    print(f"stima {STIMA_RIFERIMENTO}: r {r6:.4f}, kappa {k6:.4f}, eta {rif['parametri']['eta']:.4f}", flush=True)

    # Riproduzione senza maschera
    stima0, distr0 = adatta(storico)
    c0 = confronta_media(rec6, record_stima(stima0, distr0))
    rip = {"stessa_impronta": c0["stessa_impronta"], "max_delta_theta": c0["max_delta_theta"],
           "delta_r": distr0.r_et - r6, "delta_kappa_tie": distr0.kappa_tie - k6,
           "max_delta_parametri_distribuzione": float(np.abs(distr0.modello.parametri - mod6.parametri).max())}
    print(f"riproduzione: {rip}", flush=True)

    ctx = Contesto.dallo_storico(storico)
    chiavi_b = {k[:5] for k in RICOSTRUITE_S1}
    for p in storico.partite:
        r = righe[p.indice]
        k = (p.stagione, p.competizione, p.giornata, r["squadra_casa"], r["squadra_trasferta"])
        if k in chiavi_b and str(r["risultato"]).strip() != dict((x[:5], x[5]) for x in RICOSTRUITE_S1)[k]:
            raise SystemExit(f"risultato diverso da quello atteso per {k}: {r['risultato']}")
    trovate_b = sum((p.stagione, p.competizione, p.giornata, righe[p.indice]["squadra_casa"],
                     righe[p.indice]["squadra_trasferta"]) in chiavi_b for p in storico.partite)
    if trovate_b != len(RICOSTRUITE_S1):
        raise SystemExit(f"partite ricostruite della S1 trovate: {trovate_b} su {len(RICOSTRUITE_S1)}")

    scelte = {
        "A": lambda p: p.stagione in (1, 2) and decise_ai_supplementari(p),
        "B": lambda p: decise_ai_supplementari(p) and (
            p.stagione == 2 or (p.stagione, p.competizione, p.giornata, righe[p.indice]["squadra_casa"],
                                righe[p.indice]["squadra_trasferta"]) in chiavi_b),
    }
    varianti = {}
    for nome, scelta in scelte.items():
        t = time.time()
        sm, elenco = maschera(storico, ctx, scelta)
        for e in elenco:
            e["id"] = int(righe[e["indice"]]["id"])
            r = righe[e["indice"]]
            e["partita"] = f"{r['squadra_casa']}-{r['squadra_trasferta']} {r['risultato']}"
        st, di = adatta(sm)
        var = riassunto_stima(sm, st, di.modello, di.r_et, di.kappa_tie, di.forma.cov, di.cov_supplementari)
        s12 = [st.stagioni.index(s) for s in (1, 2)]
        varianti[nome] = {
            "partite_mascherate": len(elenco),
            "per_stagione": {s: sum(e["stagione"] == s for e in elenco) for s in (1, 2)},
            "elenco": elenco,
            "confronto": confronto(rif, var),
            "descrittivo": {
                "phi": {"stima_6": rif["phi"], "variante": var["phi"]},
                "loglik_media_su_dati_mascherati": {"parametri_stima_6": loglik_media(sm, stima6.u),
                                                    "parametri_ristimati": loglik_media(sm, st.u)},
                "loglik_distribuzione_pesata_su_dati_mascherati": {
                    "parametri_stima_6": loglik_distribuzione(sm, stima6, mod6, r6, k6),
                    "parametri_ristimati": loglik_distribuzione(sm, st, di.modello, di.r_et, di.kappa_tie)},
                "max_delta_forze_s1_s2": float(max(np.abs(st.att[s12] - stima6.att[s12]).max(),
                                                   np.abs(st.dif[s12] - stima6.dif[s12]).max())),
                "max_delta_forze_tutte": float(max(np.abs(st.att - stima6.att).max(),
                                                   np.abs(st.dif - stima6.dif).max())),
                "salto_pullsar_s4_s5": {"stima_6": rif["salto_pullsar_s4_s5"],
                                        "variante": var["salto_pullsar_s4_s5"]},
            },
            "secondi": round(time.time() - t, 1),
        }
        print(f"variante {nome}: {len(elenco)} partite, esito {varianti[nome]['confronto']['esito']}", flush=True)

    out = {
        "titolo": "Sensibilità ai 90' ricostruiti dopo (S1-S2), verifica descrittiva",
        "criterio": CRITERIO,
        "stima_riferimento": {"id": STIMA_RIFERIMENTO, "impronta_dataset": rec6["impronta_dataset"],
                              "partite": len(storico.partite), "stagioni": f"1-{ULTIMA_STAGIONE}",
                              **rif["parametri"]},
        "codice": {"commit_base": args.commit,
                   "sha256_script": hashlib.sha256(open(__file__, "rb").read()).hexdigest()},
        "riproduzione_senza_maschera": rip,
        "varianti": varianti,
        "secondi_totali": round(time.time() - t0, 1),
    }
    with open(args.uscita, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=float)
        f.write("\n")
    print(json.dumps({k: v["confronto"]["esito"] for k, v in varianti.items()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
