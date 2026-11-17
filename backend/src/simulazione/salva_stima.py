"""
Stima il modello dinamico con la configurazione scelta e la salva nel DB.

    python -m src.simulazione.salva_stima                 # partite dal DB
    python -m src.simulazione.salva_stima --json FILE     # partite da un export
    python -m src.simulazione.salva_stima --prova         # stima senza salvare
    python -m src.simulazione.salva_stima --non-corrente  # archivia senza attivarla
    python -m src.simulazione.salva_stima --attiva ID     # rende corrente una stima salvata

Con la stima della media si stima la distribuzione al 90' e i supplementari a
fedeltà piena (congiunta.stima_fedelta_piena), salvata nella configurazione.

Una nuova stima diventa la stima corrente (tabella stima_corrente) e aggiorna
solo i valori stimati in forze_squadra: valori manuali e centrocampo restano
come sono. Ogni stima resta in stime_modello con la sua provenienza e la
covarianza completa; nessuna stima viene modificata o cancellata.
"""
from __future__ import annotations

import argparse
import time

import numpy as np

from src.simulazione.congiunta import (Contesto, classi_pannello, frequenze_previste, indicatori_eliminazione,
                                       osservazioni, stima_fedelta_piena)
from src.simulazione.dati import carica_json, carica_partite
from src.simulazione.dinamico import C_ROTAZIONE, FORMA_ROTAZIONE, PENALITA_SCELTA, ROTTURE_FORMATO, stima_dinamica
from src.simulazione.persistenza import confronta_media, record_stima, righe_forze


def riassunto_distribuzione(storico, stima, distr) -> None:
    """Curva dei pesi senza errori sui singoli coefficienti (mal determinati:
    correlazioni fino a 0,93 fra pesi adiacenti), incertezza sulle frequenze
    previste per classe nell'ultima stagione, supplementari e rigori."""
    m = distr.modello
    for nome, v in zip(m.struttura.nomi(), m.parametri):
        print(f"  {nome:16s} {v:+.3f}")
    ultima = max(p.stagione for p in storico.partite)
    sel = np.array([p.stagione == ultima for p in storico.partite])
    partite = [p for p, s in zip(storico.partite, sel) if s]
    ctx = Contesto.dallo_storico(storico).sotto(sel)
    lam = np.array([stima.medie_partita(p)[:2] for p in partite])
    n = len(partite)
    f = frequenze_previste(m, lam[:, 0], lam[:, 1], classi_pannello(m.struttura.Y), distr.forma.cov, ctx)
    print(f"frequenze previste sul calendario della S{ultima} ({n} partite), con errore standard:")
    for k, (q, se) in f.items():
        print(f"  {k:22s} {q * n:7.1f} ({se * n:.1f})")
    ko = ctx.tipo > 0
    if ko.any():
        cko = ctx.sotto(ko)
        sup = sum(p.risultato.supplementari_giocati for p, k in zip(partite, ko) if k)
        rig = sum(p.risultato.rigori is not None for p, k in zip(partite, ko) if k)
        for nome, mod in (("fedeltà 1", m), ("tutto Poisson, η = 0", m.con_cursori(0, 0, 0)),
                          ("fedeltà 1 con η = 0", m.con_cursori(1, 1, 0))):
            ind = indicatori_eliminazione(mod, distr.r_et, distr.kappa_tie, lam[ko, 0], lam[ko, 1], cko)
            print(f"  {nome:22s}: supplementari {ind['supplementari']:.1f}, rigori {ind['rigori']:.1f} "
                  f"su {int(ko.sum())} partite a eliminazione (osservati {sup} e {rig})")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", help="file di export dell'app invece del DB")
    ap.add_argument("--note", help="nota da salvare con la stima")
    ap.add_argument("--prova", action="store_true", help="stima senza salvare")
    ap.add_argument("--non-corrente", action="store_true", help="salva senza renderla corrente")
    ap.add_argument("--attiva", type=int, metavar="ID", help="rende corrente una stima già salvata")
    args = ap.parse_args(argv)

    if args.attiva is not None:
        from src.db import attiva_stima, leggi_stima
        from src.simulazione.persistenza import stima_da_record
        rec = leggi_stima(args.attiva)
        if rec is None:
            print(f"stima {args.attiva} inesistente")
            return 1
        from src.db import StimaSenzaDistribuzione
        try:
            attiva_stima(args.attiva, righe_forze(stima_da_record(rec)))
        except StimaSenzaDistribuzione as e:
            print(e)
            return 1
        print(f"stima {args.attiva} ({rec['versione_modello']}) ora corrente")
        return 0

    if args.json:
        storico = carica_json(args.json)
    else:
        from src.db import leggi_partite_per_stima   # solo origine manuale (spec 10.15)
        storico = carica_partite(leggi_partite_per_stima().to_dict("records"))
    print(f"partite valide: {len(storico.partite)}, scartate: {len(storico.scartate)}")

    t = time.time()
    stima = stima_dinamica(storico, PENALITA_SCELTA, rotture=ROTTURE_FORMATO, c_rotazione=C_ROTAZIONE,
                           forma_rotazione=FORMA_ROTAZIONE)
    print(f"stima in {time.time() - t:.1f}s: iterazioni {stima.iterazioni}, "
          f"gradiente max {stima.gradiente_max:.1e}, phi {stima.phi:.3f}, "
          f"scala {stima.penalita.s}, scale effettive {stima.scale_effettive()}, "
          f"tetto rotazione {stima.tetto_rotazione:.3f}, gdl {stima.gdl_efficaci:.1f}")
    t = time.time()
    oss = osservazioni(storico.partite, [stima.medie_partita(p)[:2] for p in storico.partite],
                       contesto=Contesto.dallo_storico(storico))
    distr = stima_fedelta_piena(oss)
    print(f"distribuzione in {time.time() - t:.1f}s: h {distr.h}, bersaglio S{distr.bersaglio}, "
          f"stagioni effettive {distr.stagioni_effettive:.2f}, giri {distr.giri}, "
          f"r supplementari {distr.r_et:.3f}, kappa_tie {distr.kappa_tie:.3f}")
    riassunto_distribuzione(storico, stima, distr)
    rec = record_stima(stima, distr)
    if not args.json:
        from src.db import leggi_stima
        corrente = leggi_stima()
        if corrente is not None:
            c = confronta_media(corrente, rec)
            print(f"media rispetto alla stima corrente {corrente['id']}: stessa impronta {c['stessa_impronta']}, "
                  f"configurazione diversa in {c['configurazione_diversa'] or 'nessuna voce'}, "
                  f"max |Δθ| {c['max_delta_theta']}, max |ΔL| {c['max_delta_chol']}, Δφ {c['delta_phi']:+.2e}")
    if args.prova:
        return 0

    from src.db import salva_stima
    stima_id = salva_stima(rec, righe_forze(stima), note=args.note, corrente=not args.non_corrente)
    stato = "archiviata, NON corrente" if args.non_corrente else "corrente"
    print(f"salvata come stima {stima_id} ({stato}): {len(stima.stagioni)} stagioni x {len(stima.squadre)} squadre")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
