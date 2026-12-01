"""Migration del DB, solo esplicite (mai all'avvio o al ricaricamento del backend).

    python -m src.migrazioni stato
    python -m src.migrazioni applica --backup <file del backup>
    python -m src.migrazioni inizializza

`inizializza` è il passo di un volume nuovo (servizio `migrazioni` del compose,
prima del backend): su un DB vuoto (nessuna tabella) applica tutto senza
backup, perché non c'è niente da salvare; su un DB già aggiornato non fa
niente; su un DB con dati e migration in sospeso si ferma e chiede `applica
--backup`. È l'unica strada: db/init.sh non applica più file per conto suo.

`applica` esegue in ordine i file di db/migrations non ancora registrati, ognuno
nella sua transazione, e li registra in `migrazioni_applicate` (nome, SHA-256,
data). Le migration sono idempotenti: su un DB costruito prima di questo
registro (dall'init del container o dalle vecchie creazioni a runtime) la prima
esecuzione le riapplica senza effetti e le registra. Un file già registrato e
poi cambiato è un errore: una migration applicata non si riscrive. L'impronta
si calcola sul testo con i fine riga normalizzati a LF; un valore registrato
vale se corrisponde alla versione LF o CRLF dello stesso testo (un checkout
che riscrive i fine riga non è un cambiamento).
Prima di applicare serve un backup recente (meno di 24 ore), indicato per
percorso: il comando non lo fa da sé, perché il container dell'app non ha
pg_dump. Solo Postgres.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import time
from pathlib import Path

from sqlalchemy import text

CARTELLA = Path(__file__).resolve().parents[2] / "db" / "migrations"
BACKUP_MAX_ORE = 24

SQL_REGISTRO = """
CREATE TABLE IF NOT EXISTS migrazioni_applicate (
    nome      TEXT PRIMARY KEY,
    sha256    TEXT NOT NULL,
    applicata TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
)"""


class MigrazioneNonPossibile(RuntimeError):
    pass


def file_migrazioni(cartella: Path = CARTELLA) -> list[Path]:
    f = sorted(cartella.glob("[0-9][0-9][0-9]_*.sql"))
    if not f:
        raise MigrazioneNonPossibile(f"nessuna migration in {cartella}")
    return f


def _testo_lf(p: Path) -> bytes:
    return p.read_bytes().replace(b"\r\n", b"\n")


def _sha(p: Path) -> str:
    """Impronta registrata: SHA-256 del testo con i fine riga normalizzati a LF,
    così un checkout che riscrive i fine riga non cambia la migration."""
    return hashlib.sha256(_testo_lf(p)).hexdigest()


def _impronte_valide(p: Path) -> set[str]:
    """Un valore registrato è valido se è l'impronta della versione LF o CRLF
    dello stesso testo (le registrazioni fatte prima della normalizzazione
    contengono i byte com'erano sul disco, per esempio la 008 in CRLF)."""
    lf = _testo_lf(p)
    return {hashlib.sha256(lf).hexdigest(), hashlib.sha256(lf.replace(b"\n", b"\r\n")).hexdigest()}


def registrate(conn) -> dict[str, str]:
    esiste = conn.execute(text("SELECT to_regclass('migrazioni_applicate')")).scalar()
    if esiste is None:
        return {}
    return {r[0]: r[1] for r in conn.execute(text("SELECT nome, sha256 FROM migrazioni_applicate"))}


def stato(conn, cartella: Path = CARTELLA) -> list[dict]:
    reg = registrate(conn)
    out = []
    for p in file_migrazioni(cartella):
        out.append({"nome": p.name, "registrata": p.name in reg,
                    "modificata_dopo": p.name in reg and reg[p.name] not in _impronte_valide(p)})
    return out


def controlla_backup(backup: Path | None) -> None:
    if backup is None:
        raise MigrazioneNonPossibile("serve --backup con il file del backup appena fatto (pg_dump)")
    if not backup.is_file() or backup.stat().st_size == 0:
        raise MigrazioneNonPossibile(f"backup {backup} inesistente o vuoto")
    ore = (time.time() - backup.stat().st_mtime) / 3600
    if ore > BACKUP_MAX_ORE:
        raise MigrazioneNonPossibile(f"backup {backup} di {ore:.0f} ore fa: fanne uno nuovo prima di applicare")


def applica(engine, cartella: Path = CARTELLA) -> list[str]:
    """Applica le migration non registrate; ritorna i nomi applicati."""
    if engine.dialect.name != "postgresql":
        raise MigrazioneNonPossibile("le migration sono SQL per Postgres")
    with engine.begin() as c:
        c.exec_driver_sql(SQL_REGISTRO)
    fatte = []
    for voce in stato_engine(engine, cartella):
        if voce["modificata_dopo"]:
            raise MigrazioneNonPossibile(f"{voce['nome']} è già registrata ma il file è cambiato: "
                                         "una migration applicata non si riscrive, aggiungine una nuova")
    for p in file_migrazioni(cartella):
        with engine.begin() as c:
            if p.name in registrate(c):
                continue
            c.exec_driver_sql(p.read_text(encoding="utf-8"))
            c.execute(text("INSERT INTO migrazioni_applicate (nome, sha256) VALUES (:n, :s)"),
                      {"n": p.name, "s": _sha(p)})
        fatte.append(p.name)
    return fatte


def inizializza(engine, cartella: Path = CARTELLA) -> str:
    from sqlalchemy import inspect
    with engine.connect() as c:
        vuoto = not inspect(c).get_table_names()
    if vuoto:
        fatte = applica(engine, cartella)
        return f"DB vuoto: applicate e registrate {len(fatte)} migration"
    sospese = [v["nome"] for v in stato_engine(engine, cartella) if not v["registrata"] or v["modificata_dopo"]]
    if sospese:
        raise MigrazioneNonPossibile(
            "il DB contiene dati e ha migration non applicate o cambiate (" + ", ".join(sospese) + "): fai un backup "
            "ed esegui `python -m src.migrazioni applica --backup <file>`")
    return "DB già aggiornato: niente da fare"


def stato_engine(engine, cartella: Path = CARTELLA) -> list[dict]:
    with engine.connect() as c:
        return stato(c, cartella)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("comando", choices=["stato", "applica", "inizializza"])
    ap.add_argument("--backup", type=Path)
    ap.add_argument("--cartella", type=Path, default=CARTELLA)
    a = ap.parse_args(argv)
    import src.db as db
    engine = db.get_engine()
    try:
        if a.comando == "inizializza":
            print(inizializza(engine, a.cartella))
        if a.comando == "applica":
            controlla_backup(a.backup)
            fatte = applica(engine, a.cartella)
            print("applicate:", ", ".join(fatte) if fatte else "nessuna (tutte già registrate)")
        for v in stato_engine(engine, a.cartella):
            print(f"  {v['nome']}: {'registrata' if v['registrata'] else 'NON registrata'}"
                  f"{' (FILE CAMBIATO)' if v['modificata_dopo'] else ''}")
        with engine.connect() as c:
            mancano = db.mancanze_schema(c)
        print("schema:", "completo" if not mancano else "mancano " + ", ".join(mancano))
        return 0 if not mancano else 1
    except MigrazioneNonPossibile as e:
        print("ERRORE:", e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
