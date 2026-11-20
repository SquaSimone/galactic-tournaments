"""
Registro dei congelamenti (migration 009): le stime referenziate da una
valutazione pre-registrata non si cancellano né si modificano.

    python -m src.simulazione.congelamenti registra --file ../docs/preregistrazione/s13-congelamento.json

Prima di registrare verifica che la stima nel DB abbia ancora l'impronta
scritta nel congelamento. Nessuna creazione a runtime: la tabella e i trigger
vengono dalla migration 009, applicata di proposito dopo un backup.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from sqlalchemy import text

import src.db as db
from src.simulazione.valuta_preregistrata import impronta_stima

RADICE = Path(__file__).resolve().parents[3]


class TabellaAssente(RuntimeError):
    """La migration 009 non è applicata."""


def registra(conn, file: Path) -> int:
    """Registra il congelamento `file` (JSON di valuta_preregistrata). Idempotente
    sullo stesso file; rifiuta se la stima non ha più l'impronta congelata."""
    file = Path(file).resolve()
    cong = json.loads(file.read_text(encoding="utf-8"))
    try:
        relativo = file.relative_to(RADICE).as_posix()     # percorso nel repository
    except ValueError:
        relativo = file.as_posix()                         # fuori dal repository (test)
    sha = hashlib.sha256(file.read_bytes()).hexdigest()
    esiste = conn.execute(text("SELECT to_regclass('congelamenti')")).scalar() \
        if conn.dialect.name == "postgresql" else \
        conn.execute(text("SELECT name FROM sqlite_master WHERE name = 'congelamenti'")).scalar()
    if esiste is None:
        raise TabellaAssente("tabella congelamenti assente: applica la migration 009")
    rec = conn.execute(text("SELECT * FROM stime_modello WHERE id = :i"), {"i": cong["stima_id"]}).mappings().first()
    if rec is None or impronta_stima(dict(rec)) != cong["stima_impronta"]:
        raise ValueError(f"la stima {cong['stima_id']} non ha l'impronta del congelamento: non si registra")
    gia = conn.execute(text("SELECT id, file_sha256 FROM congelamenti WHERE file = :f"), {"f": relativo}).first()
    if gia is not None:
        if gia[1] != sha:
            raise ValueError(f"{relativo} è già registrato con un altro contenuto")
        return int(gia[0])
    return int(conn.execute(text(
        "INSERT INTO congelamenti (stima_id, protocollo, file, file_sha256, stima_impronta) "
        "VALUES (:s, :p, :f, :h, :i) RETURNING id"),
        {"s": cong["stima_id"], "p": cong["protocollo"], "f": relativo, "h": sha,
         "i": cong["stima_impronta"]}).scalar())


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("comando", choices=["registra"])
    ap.add_argument("--file", type=Path, required=True)
    a = ap.parse_args(argv)
    with db.get_engine().begin() as conn:
        cid = registra(conn, a.file)
    print(f"congelamento registrato (id {cid}): {a.file}")


if __name__ == "__main__":
    main()
