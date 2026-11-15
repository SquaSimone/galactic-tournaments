"""
Stima il modello dinamico con la configurazione scelta e la salva nel DB.

    python -m src.simulazione.salva_stima                 # partite dal DB
    python -m src.simulazione.salva_stima --json FILE     # partite da un export
    python -m src.simulazione.salva_stima --prova         # stima senza salvare
    python -m src.simulazione.salva_stima --non-corrente  # archivia senza attivarla
    python -m src.simulazione.salva_stima --attiva ID     # rende corrente una stima salvata

Una nuova stima diventa la stima corrente (tabella stima_corrente) e aggiorna
solo i valori stimati in forze_squadra: valori manuali e centrocampo restano
come sono. Ogni stima resta in stime_modello con la sua provenienza e la
covarianza completa; nessuna stima viene modificata o cancellata.
"""
from __future__ import annotations

import argparse
import time

from src.simulazione.dati import carica_json, carica_partite
from src.simulazione.dinamico import C_ROTAZIONE, FORMA_ROTAZIONE, PENALITA_SCELTA, ROTTURE_FORMATO, stima_dinamica
from src.simulazione.persistenza import record_stima, righe_forze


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
        attiva_stima(args.attiva, righe_forze(stima_da_record(rec)))
        print(f"stima {args.attiva} ({rec['versione_modello']}) ora corrente")
        return 0

    if args.json:
        storico = carica_json(args.json)
    else:
        from src.db import leggi_partite
        storico = carica_partite(leggi_partite(None).to_dict("records"))
    print(f"partite valide: {len(storico.partite)}, scartate: {len(storico.scartate)}")

    t = time.time()
    stima = stima_dinamica(storico, PENALITA_SCELTA, rotture=ROTTURE_FORMATO, c_rotazione=C_ROTAZIONE,
                           forma_rotazione=FORMA_ROTAZIONE)
    print(f"stima in {time.time() - t:.1f}s: iterazioni {stima.iterazioni}, "
          f"gradiente max {stima.gradiente_max:.1e}, phi {stima.phi:.3f}, "
          f"scala {stima.penalita.s}, scale effettive {stima.scale_effettive()}, "
          f"tetto rotazione {stima.tetto_rotazione:.3f}, gdl {stima.gdl_efficaci:.1f}")
    if args.prova:
        return 0

    from src.db import salva_stima
    stima_id = salva_stima(record_stima(stima), righe_forze(stima), note=args.note,
                           corrente=not args.non_corrente)
    stato = "archiviata, NON corrente" if args.non_corrente else "corrente"
    print(f"salvata come stima {stima_id} ({stato}): {len(stima.stagioni)} stagioni x {len(stima.squadre)} squadre")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
