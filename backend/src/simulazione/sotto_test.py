"""
Stagione sotto test (pre-registrazione, migration 010).

    python -m src.simulazione.sotto_test attiva    --stagione 14 --nota "protocollo docs/preregistrazione-s14.md" [--autore-cieco]
    python -m src.simulazione.sotto_test cieco     --stagione 14
    python -m src.simulazione.sotto_test disattiva --stagione 14 --valutazione ../docs/preregistrazione/s14-valutazione.json
    python -m src.simulazione.sotto_test stato

Mentre è attiva, pannello e simulazione non mostrano né modificano forze,
estrazioni e previsioni di quella stagione e delle successive (403). Si
disattiva solo indicando il report di valutazione di quella stagione.

Autore in cieco (migration 012): frequenze dei punteggi e storico del pannello
nascosti per tutte le stagioni (403). Si accende con --autore-cieco o con
`cieco` mentre la stagione è sotto test; non si spegne, finisce con la
disattivazione.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import src.db as db

RADICE = Path(__file__).resolve().parents[3]


def disattiva(stagione: int, valutazione: Path) -> str:
    valutazione = Path(valutazione).resolve()
    if not valutazione.is_file():
        raise SystemExit(f"report di valutazione inesistente: {valutazione}")
    rep = json.loads(valutazione.read_text(encoding="utf-8"))
    if rep.get("stagione") != stagione or "metriche" not in rep:
        raise SystemExit(f"{valutazione} non è il report di valutazione della stagione {stagione}")
    try:
        nome = valutazione.relative_to(RADICE).as_posix()
    except ValueError:
        nome = valutazione.as_posix()
    db.disattiva_sotto_test(stagione, nome)
    return nome


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comando", choices=["attiva", "cieco", "disattiva", "stato"])
    ap.add_argument("--stagione", type=int)
    ap.add_argument("--nota")
    ap.add_argument("--valutazione", type=Path)
    ap.add_argument("--autore-cieco", action="store_true", help="attiva: anche l'autore in cieco")
    a = ap.parse_args(argv)
    if a.comando == "stato":
        print(db.stagione_sotto_test() or "nessuna stagione sotto test")
        return
    if a.stagione is None:
        raise SystemExit("serve --stagione")
    if a.comando == "attiva":
        db.attiva_sotto_test(a.stagione, a.nota, autore_cieco=a.autore_cieco)
        print(f"stagione {a.stagione} sotto test" + (", autore in cieco" if a.autore_cieco else ""))
    elif a.comando == "cieco":
        db.accendi_autore_cieco(a.stagione)
        print(f"stagione {a.stagione} sotto test, autore in cieco")
    else:
        if a.valutazione is None:
            raise SystemExit("serve --valutazione: si disattiva solo dopo la valutazione")
        print(f"stagione {a.stagione} non più sotto test (valutazione {disattiva(a.stagione, a.valutazione)})")


if __name__ == "__main__":
    main()
