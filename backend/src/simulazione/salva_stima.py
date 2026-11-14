"""
Stima il modello dinamico con la configurazione scelta e la salva nel DB.

    python -m src.simulazione.salva_stima                 # partite dal DB
    python -m src.simulazione.salva_stima --json FILE     # partite da un export
    python -m src.simulazione.salva_stima --prova         # stima senza salvare

Una nuova stima aggiorna solo i valori stimati in forze_squadra: valori
manuali e centrocampo restano come sono. Ogni stima resta in stime_modello con
la sua provenienza e la covarianza completa.
"""
from __future__ import annotations

import argparse
import time

from src.simulazione.dati import carica_json, carica_partite
from src.simulazione.dinamico import PENALITA_SCELTA, ROTTURE_FORMATO, stima_dinamica
from src.simulazione.persistenza import record_stima, righe_forze


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", help="file di export dell'app invece del DB")
    ap.add_argument("--note", help="nota da salvare con la stima")
    ap.add_argument("--prova", action="store_true", help="stima senza salvare")
    args = ap.parse_args(argv)

    if args.json:
        storico = carica_json(args.json)
    else:
        from src.db import leggi_partite
        storico = carica_partite(leggi_partite(None).to_dict("records"))
    print(f"partite valide: {len(storico.partite)}, scartate: {len(storico.scartate)}")

    t = time.time()
    stima = stima_dinamica(storico, PENALITA_SCELTA, rotture=ROTTURE_FORMATO)
    print(f"stima in {time.time() - t:.1f}s: iterazioni {stima.iterazioni}, "
          f"gradiente max {stima.gradiente_max:.1e}, phi {stima.phi:.3f}, "
          f"scala {stima.penalita.s}, scale effettive {stima.scale_effettive()}")
    if args.prova:
        return 0

    from src.db import salva_stima
    stima_id = salva_stima(record_stima(stima), righe_forze(stima), note=args.note)
    print(f"salvata come stima {stima_id}: {len(stima.stagioni)} stagioni x {len(stima.squadre)} squadre")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
