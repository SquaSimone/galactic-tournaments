"""
Connessione PostgreSQL e helper per salvataggio/lettura partite.
"""
import hashlib
import json
import os
import weakref
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey, Integer, LargeBinary, MetaData,
    PrimaryKeyConstraint, Table, Text, bindparam, create_engine, false, func, insert, text,
)
from sqlalchemy.engine import Engine
import pandas as pd

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://galactic:changeme_in_production@localhost:5435/galactic_tournaments",
)

_engine: Engine | None = None


def get_engine() -> Engine:
    """Lazy-init e riusa una singola Engine."""
    global _engine
    if _engine is None:
        _engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    return _engine


# ── Connessione di contesto (spec 10.16) ─────────────────────────────────────
# Dentro `transazione()` tutte le funzioni di questo modulo usano la stessa
# connessione invece di aprirne una propria: una sequenza di chiamate (genera
# un turno, simula, scrivi) diventa atomica e le letture vedono le scritture
# non ancora committate. Fuori, ogni funzione apre la sua transazione come prima.
_conn_attiva: ContextVar = ContextVar("conn_attiva", default=None)


@contextmanager
def _connessione():
    conn = _conn_attiva.get()
    if conn is not None:
        yield conn
        return
    with get_engine().begin() as conn:
        yield conn


@dataclass
class Transazione:
    conn: object
    annulla: bool = False       # True: rollback alla fine (anteprima)


@contextmanager
def transazione():
    """Una transazione che tutte le funzioni di db.py condividono. Commit
    all'uscita normale, rollback su eccezione o se `annulla` è impostato."""
    if _conn_attiva.get() is not None:
        raise RuntimeError("transazione annidata: le operazioni del simulatore non si compongono")
    with get_engine().begin() as conn:
        # schema pronto in una transazione propria: una DDL dentro un'anteprima
        # verrebbe annullata, ma la cache di _ensure_origine la darebbe per fatta
        _ensure_origine(conn)
    with get_engine().connect() as conn:
        tx = conn.begin()
        t = Transazione(conn)
        tok = _conn_attiva.set(conn)
        try:
            yield t
        except BaseException:
            tx.rollback()
            raise
        else:
            if t.annulla:
                tx.rollback()
            else:
                tx.commit()
        finally:
            _conn_attiva.reset(tok)


# ── Origine del risultato (spec 10.15, migration 006) ───────────────────────
# manuale: scritto a mano (anche il calendario con risultato ancora vuoto);
# motore: generato dal simulatore; simulata_corretta: generato e poi corretto a
# mano. La stima legge solo 'manuale' (leggi_partite_per_stima). Nessun valore
# predefinito: ogni percorso di scrittura dichiara l'origine.
MANUALE, MOTORE, SIMULATA_CORRETTA = "manuale", "motore", "simulata_corretta"
ORIGINI = (MANUALE, MOTORE, SIMULATA_CORRETTA)
_origine_verificata: "weakref.WeakSet" = weakref.WeakSet()   # engine già verificati


class OrigineNonDichiarata(ValueError):
    """Partite scritte senza dichiarare l'origine, o con un valore non ammesso."""


# ── Schema: solo migration esplicite ─────────────────────────────────────────
# L'app non applica migration all'avvio né alle richieste: verifica che lo
# schema ci sia e, se manca qualcosa, si ferma dicendo quale comando eseguire
# (`python -m src.migrazioni applica --backup <file>`, dopo un backup). Le
# funzioni _ensure_* creano lo schema solo se CREA_SCHEMA_RUNTIME è vero: lo
# accendono esplicitamente i test, sui loro DB di prova (SQLite in memoria,
# schemi temporanei di Postgres). Mai sul DB vero.
CREA_SCHEMA_RUNTIME = False
_schema_verificato: "weakref.WeakSet" = weakref.WeakSet()


class SchemaNonAggiornato(RuntimeError):
    """Il DB non ha lo schema che il codice si aspetta: mancano migration."""


def _schema_atteso() -> dict[str, set[str]]:
    atteso = {"partite": {"origine", "simulazione_id", "tentativo"},
              "stagioni_generate": {"stagione", "template_idx"}, "squadre": {"id", "nome"},
              "congelamenti": {"id", "stima_id", "protocollo", "file", "file_sha256", "stima_impronta"}}
    for t in (stime_modello, estrazioni_deriva, forze_squadra, stima_corrente, deriva_stagioni,
              impostazioni_simulatore, stagioni_sotto_test, simulazioni, tentativi):
        atteso[t.name] = {c.name for c in t.columns}
    return atteso


def mancanze_schema(conn) -> list[str]:
    """Tabelle e colonne attese che mancano nel DB (lista vuota se lo schema è completo)."""
    from sqlalchemy import inspect
    ins = inspect(conn)
    tabelle = set(ins.get_table_names())
    out = []
    for t, cols in sorted(_schema_atteso().items()):
        if t not in tabelle:
            out.append(f"tabella {t}")
            continue
        presenti = {c["name"] for c in ins.get_columns(t)}
        out += [f"colonna {t}.{c}" for c in sorted(cols - presenti)]
    return out


def _verifica_schema(conn) -> None:
    if conn.engine in _schema_verificato:
        return
    mancano = mancanze_schema(conn)
    if mancano:
        raise SchemaNonAggiornato(
            "schema del DB non aggiornato, mancano: " + ", ".join(mancano) + ". L'app non applica migration da "
            "sola: fai un backup ed esegui `python -m src.migrazioni applica --backup <file del backup>`.")
    _schema_verificato.add(conn.engine)


def _ensure_origine(conn) -> None:
    """Colonna `origine` su `partite`, come la migration 006 (idempotente)."""
    if not CREA_SCHEMA_RUNTIME:
        _verifica_schema(conn)
        return
    if conn.engine in _origine_verificata:
        return
    from sqlalchemy import inspect
    colonne = {c["name"] for c in inspect(conn).get_columns("partite")}
    if "origine" not in colonne:
        conn.execute(text("ALTER TABLE partite ADD COLUMN origine TEXT"))
        conn.execute(text("UPDATE partite SET origine = 'manuale' WHERE origine IS NULL"))
        if conn.dialect.name == "postgresql":
            conn.execute(text("ALTER TABLE partite ALTER COLUMN origine SET NOT NULL"))
            conn.execute(text(
                "ALTER TABLE partite ADD CONSTRAINT ck_partite_origine "
                "CHECK (origine IN ('manuale', 'motore', 'simulata_corretta'))"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_partite_origine ON partite (origine)"))
    _ensure_registro(conn, colonne)
    _origine_verificata.add(conn.engine)


def _ensure_registro(conn, colonne: set) -> None:
    """Registro delle simulazioni, tentativi e provenienza delle partite, come
    la migration 007 (idempotente)."""
    _ensure_forze_tables(conn)
    _meta_simulatore.create_all(conn, tables=[simulazioni, tentativi], checkfirst=True)
    if "simulazione_id" not in colonne:
        conn.execute(text("ALTER TABLE partite ADD COLUMN simulazione_id INTEGER REFERENCES simulazioni (id)"))
    if "tentativo" not in colonne:
        conn.execute(text("ALTER TABLE partite ADD COLUMN tentativo INTEGER"))
    if conn.dialect.name == "postgresql":
        conn.exec_driver_sql(SQL_REGISTRO_POSTGRES)


# Vincolo di provenienza e registro non cancellabile (stesso testo nella migration 007).
SQL_REGISTRO_POSTGRES = """
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_partite_provenienza'
                 AND conrelid = 'partite'::regclass) THEN
    ALTER TABLE partite ADD CONSTRAINT ck_partite_provenienza
      CHECK (origine = 'manuale' OR simulazione_id IS NOT NULL);
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_partite_simulazione ON partite (simulazione_id);
CREATE OR REPLACE FUNCTION simulazioni_registro() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.id = OLD.id AND NEW.creata = OLD.creata
     AND NEW.operazione = OLD.operazione AND NEW.ambito = OLD.ambito
     AND NEW.stima_id IS NOT DISTINCT FROM OLD.stima_id
     AND NEW.cursori IS NOT DISTINCT FROM OLD.cursori
     AND NEW.seme IS NOT DISTINCT FROM OLD.seme THEN
    RETURN NEW;                       -- solo l'esito si aggiorna (turno dopo turno)
  END IF;
  RAISE EXCEPTION 'simulazioni è un registro: le righe non si cancellano né si riscrivono';
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS tr_simulazioni_registro ON simulazioni;
CREATE TRIGGER tr_simulazioni_registro BEFORE UPDATE OR DELETE ON simulazioni
  FOR EACH ROW EXECUTE FUNCTION simulazioni_registro();
DROP TRIGGER IF EXISTS tr_simulazioni_registro_truncate ON simulazioni;
CREATE TRIGGER tr_simulazioni_registro_truncate BEFORE TRUNCATE ON simulazioni
  FOR EACH STATEMENT EXECUTE FUNCTION simulazioni_registro();
"""


def _dichiara_origine(df: pd.DataFrame, origine: str | None) -> pd.DataFrame:
    """Colonna origine per righe da inserire: dal file (export che la contiene)
    oppure dichiarata dal chiamante; mai un valore predefinito."""
    df = df.copy()
    if "origine" in df.columns:
        if df["origine"].isna().any():
            raise OrigineNonDichiarata("righe con origine vuota")
        if origine is not None and set(df["origine"]) != {origine}:
            raise OrigineNonDichiarata("origine dichiarata diversa da quella delle righe")
    elif origine is None:
        raise OrigineNonDichiarata("partite senza origine: dichiarare 'manuale', 'motore' o 'simulata_corretta'")
    else:
        df["origine"] = origine
    fuori = set(df["origine"]) - set(ORIGINI)
    if fuori:
        raise OrigineNonDichiarata(f"origine non ammessa: {sorted(map(str, fuori))}")
    return df


def salva_partite(df_partite: pd.DataFrame, stagione: int, origine: str | None = None) -> int:
    """
    Salva il DataFrame partite nella tabella `partite` aggiungendo la colonna
    stagione. Se esistono già righe per quella stagione, vengono prima
    eliminate (idempotente per ri-importazione).

    `origine`: dichiarata dal chiamante se le righe non hanno la colonna
    (OrigineNonDichiarata se manca in entrambi: nessun predefinito).

    Restituisce il numero di righe inserite.
    """
    if df_partite.empty:
        return 0

    df = _dichiara_origine(df_partite, origine)
    df["stagione"] = stagione

    # giornata può essere Categorical → converto a stringa per il DB
    if "giornata" in df.columns:
        df["giornata"] = df["giornata"].astype(str)

    with _connessione() as conn:
        _ensure_origine(conn)
        # Provenienza: un id di simulazione letto da un file rimanda al registro
        # di un altro database (o di prima di un ripristino), quindi non si
        # conserva. Le righe del motore importate rimandano a una riga
        # 'importazione' del registro di qui; il tentativo resta quello del file.
        df = df.drop(columns=["simulazione_id"], errors="ignore")
        df["simulazione_id"] = None
        non_manuali = df["origine"] != MANUALE
        if non_manuali.any():
            df.loc[non_manuali, "simulazione_id"] = _registra(
                conn, "importazione", {"stagione": stagione, "righe": int(non_manuali.sum())})
        conn.execute(text("DELETE FROM partite WHERE stagione = :s"), {"s": stagione})
        df.to_sql("partite", conn, if_exists="append", index=False)
    return len(df)


def leggi_partite(stagione: int | None = None) -> pd.DataFrame:
    """Carica le partite dal DB. Se `stagione` è None, ritorna tutte.

    Applica l'ordine canonico delle giornate (GIORNATE_ORDER) così che
    Andata e Ritorno di ogni round siano consecutivi (anziché tutte le
    Andate seguite da tutti i Ritorni).
    """
    from src.estrattore import GIORNATE_ORDER
    with _connessione() as conn:
        _ensure_origine(conn)
        if stagione is None:
            df = pd.read_sql(text("SELECT * FROM partite"), conn)
        else:
            df = pd.read_sql(text("SELECT * FROM partite WHERE stagione = :s"), conn, params={"s": stagione})

    if not df.empty and "giornata" in df.columns:
        df["giornata"] = pd.Categorical(
            df["giornata"], categories=GIORNATE_ORDER, ordered=True
        )
        df = df.sort_values(
            ["stagione", "giornata", "ordine"], na_position="last"
        ).reset_index(drop=True)
        # Riconverto in stringa per la serializzazione JSON downstream
        df["giornata"] = df["giornata"].astype(str)

    return df


def leggi_partite_per_stima() -> pd.DataFrame:
    """Le sole partite scritte a mano: è il dataset della stima (spec 10.15).
    Le generate dal motore e le generate poi corrette restano fuori, altrimenti
    una ri-stima imparerebbe dai propri output."""
    with _connessione() as conn:
        _ensure_origine(conn)
        return pd.read_sql(text("SELECT * FROM partite WHERE origine = :o ORDER BY id"), conn, params={"o": MANUALE})


def stagioni_presenti() -> list[int]:
    """Elenco delle stagioni già caricate nel DB."""
    with _connessione() as conn:
        result = conn.execute(text("SELECT DISTINCT stagione FROM partite ORDER BY stagione"))
        return [row[0] for row in result]


def impronta_partite() -> tuple | None:
    """Impronta del contenuto di tutta la tabella `partite` (ogni colonna di
    ogni riga), per riusare fra richieste i calcoli che dipendono solo dalle
    partite: cambia con qualunque inserimento, modifica o cancellazione, da
    qualunque programma. (motore, md5) su Postgres; None altrove (nessun riuso)."""
    with _connessione() as conn:
        if conn.dialect.name != "postgresql":
            return None
        md5 = conn.execute(text(
            "SELECT count(*), md5(coalesce(string_agg(p::text, chr(10) ORDER BY p.id), '')) FROM partite p"
        )).fetchone()
        return (id(conn.engine), md5[0], md5[1])


def sostituisci_partite_competizione(
    righe: list[dict], stagione: int, competizione: str, giornate: list[str]
) -> int:
    """Inserisce le righe-partita generate per una stagione, rimuovendo prima
    SOLO quelle della stessa competizione e nelle `giornate` indicate
    (idempotente per ri-generazione). Non tocca le altre competizioni né le
    altre fasi della stessa competizione.

    Restituisce il numero di righe inserite.
    """
    if not righe:
        return 0

    # Calendario generato dall'app: risultati vuoti, da scrivere a mano (o da
    # simulare: scrivi_risultati_motore li segna 'motore').
    df = _dichiara_origine(pd.DataFrame(righe), MANUALE)
    if "risultato" in df.columns and (df["risultato"].fillna("").astype(str).str.strip() != "").any():
        raise OrigineNonDichiarata("il calendario generato deve avere risultati vuoti")
    df["stagione"] = stagione

    del_stmt = text(
        'DELETE FROM partite '
        'WHERE stagione = :s AND "Competizione" = :c AND giornata IN :g'
    ).bindparams(bindparam("g", expanding=True))

    with _connessione() as conn:
        _ensure_origine(conn)
        conn.execute(del_stmt, {"s": stagione, "c": competizione, "g": giornate})
        df.to_sql("partite", conn, if_exists="append", index=False)
    return len(df)


def aggiorna_risultato(partita_id: int, risultato: str) -> bool:
    """Aggiorna a mano il risultato di una singola partita. True se ha
    modificato una riga. Origine: un risultato del motore corretto a mano
    diventa 'simulata_corretta' (resta fuori dalla stima); altrimenti
    'manuale'. Lo stesso testo di prima non cambia l'origine."""
    with _connessione() as conn:
        _ensure_origine(conn)
        # Le colonne a destra di SET leggono i valori di prima dell'UPDATE.
        # Un risultato del motore corretto tiene simulazione e tentativo (resta
        # tracciabile); una partita manuale non ne ha.
        res = conn.execute(
            text("UPDATE partite SET "
                 "  origine = CASE WHEN risultato = :r THEN origine "
                 "                 WHEN origine IN ('motore', 'simulata_corretta') THEN 'simulata_corretta' "
                 "                 ELSE 'manuale' END, "
                 "  simulazione_id = CASE WHEN risultato = :r OR origine IN ('motore', 'simulata_corretta') "
                 "                        THEN simulazione_id ELSE NULL END, "
                 "  tentativo = CASE WHEN risultato = :r OR origine IN ('motore', 'simulata_corretta') "
                 "                   THEN tentativo ELSE NULL END, "
                 "  risultato = :r "
                 "WHERE id = :id"),
            {"r": risultato, "id": partita_id},
        )
    return res.rowcount > 0


# ── Operazioni del simulatore (spec 10.16) ───────────────────────────────────
# Ogni scrittura del simulatore passa da `operazione_motore`: una transazione
# in cui, prima del commit, `_verifica_manuali` confronta lo stato delle
# partite con quello iniziale. Si verifica il risultato, non l'intenzione: se
# una partita manuale con risultato è stata modificata o cancellata, per
# qualunque via (scrittura diretta, propagazione, invalidazione a cascata),
# l'operazione viene annullata. Le funzioni che scrivono per il motore
# rifiutano di lavorare fuori da un'operazione.
_operazione_attiva: ContextVar = ContextVar("operazione_attiva", default=None)

_COLONNE_ISTANTANEA = ('id', 'stagione', '"Competizione"', 'giornata', 'ordine', 'squadra_casa',
                       'squadra_trasferta', 'risultato', 'campo', 'tipo', 'origine', 'tentativo',
                       'simulazione_id')


class ManualiToccate(RuntimeError):
    """L'operazione modificherebbe o cancellerebbe partite scritte a mano."""
    def __init__(self, partite: list[dict]):
        super().__init__(f"{len(partite)} partite scritte a mano verrebbero modificate o cancellate")
        self.partite = partite


class ImprontaCambiata(RuntimeError):
    """Lo stato è cambiato fra l'anteprima e la conferma."""


class FuoriOperazione(RuntimeError):
    """Scrittura del motore fuori da operazione_motore."""


def scritta_a_mano(riga: dict) -> bool:
    """Partita protetta: risultato non vuoto messo dall'autore, cioè origine
    manuale o simulata e poi corretta a mano. Una manuale vuota è uno slot di
    calendario, che il motore può riempire."""
    return riga["origine"] in (MANUALE, SIMULATA_CORRETTA) and str(riga["risultato"] or "").strip() != ""


def _istantanea(conn) -> dict[int, dict]:
    righe = conn.execute(text(f"SELECT {', '.join(_COLONNE_ISTANTANEA)} FROM partite")).mappings().all()
    return {int(r["id"]): dict(r) for r in righe}


def _descrivi(r: dict, dopo: dict | None = None) -> dict:
    d = {"id": int(r["id"]), "stagione": int(r["stagione"]), "competizione": r["Competizione"],
         "giornata": r["giornata"], "casa": r["squadra_casa"], "trasferta": r["squadra_trasferta"],
         "risultato": r["risultato"] or "", "origine": r["origine"]}
    if dopo is not None:
        d["risultato_dopo"] = dopo["risultato"] or ""
    return d


def _verifica_manuali(prima: dict[int, dict], dopo: dict[int, dict]) -> list[dict]:
    """Partite scritte a mano (prima dell'operazione) che non sono più identiche."""
    return [_descrivi(r) for i, r in prima.items() if scritta_a_mano(r) and dopo.get(i) != r]


def _effetto(r: dict, d: dict | None) -> str:
    if d is None:
        return "cancellata"
    if (d["squadra_casa"], d["squadra_trasferta"]) != (r["squadra_casa"], r["squadra_trasferta"]):
        return f"squadre cambiate in {d['squadra_casa']}-{d['squadra_trasferta']}"
    if (d["risultato"] or "") != (r["risultato"] or ""):
        return f"risultato cambiato in «{d['risultato'] or ''}»" if (d["risultato"] or "").strip() else "risultato azzerato"
    return "riga modificata"


@contextmanager
def correzione_manuale(richiesta: dict[int, str]):
    """Salvataggio a mano di risultati (PUT /api/partite/risultati) in una
    transazione sola, con lo stesso principio del motore: nessuna partita
    scritta a mano, di nessuna stagione, può essere cancellata o cambiata da
    conseguenze del salvataggio (propagazione, cancellazioni a catena).
    Escluse dal confronto le partite della richiesta; quelle a cui la
    richiesta dà un risultato devono però ritrovarsi con quel risultato e le
    stesse squadre. Altrimenti ManualiToccate e rollback: niente salvato."""
    # Il confronto avviene nel database (tabella temporanea delle sole partite
    # scritte a mano e join alla fine): stesse colonne di _istantanea, ma senza
    # portare in Python l'intera tabella due volte a ogni salvataggio.
    colonne = ", ".join(_COLONNE_ISTANTANEA)
    diverse = " OR ".join(f"NOT (d.{c} = p.{c} OR (d.{c} IS NULL AND p.{c} IS NULL))"
                          for c in _COLONNE_ISTANTANEA if c != "id")
    with transazione() as t:
        conn = t.conn
        conn.execute(text("DROP TABLE IF EXISTS manuali_prima"))
        conn.execute(text(f"CREATE TEMP TABLE manuali_prima AS SELECT {colonne} FROM partite "
                          f"WHERE origine IN ('{MANUALE}', '{SIMULATA_CORRETTA}') "
                          "AND TRIM(COALESCE(risultato, '')) <> ''"))
        ids = list(richiesta)
        prima_rich = {int(r["id"]): dict(r) for r in conn.execute(
            text(f"SELECT {colonne} FROM partite WHERE id IN :ids").bindparams(bindparam("ids", expanding=True)),
            {"ids": ids or [-1]}).mappings()}
        yield t
        toccate = []
        dopo_sel = ", ".join(f"d.{c} AS dopo_{c.strip(chr(34))}" for c in
                             ("id", "squadra_casa", "squadra_trasferta", "risultato"))
        for r in conn.execute(text(f"SELECT p.*, {dopo_sel} FROM manuali_prima p LEFT JOIN partite d "
                                   f"ON d.id = p.id WHERE d.id IS NULL OR {diverse} ORDER BY p.id")).mappings():
            r = dict(r)
            if int(r["id"]) in richiesta:
                continue
            d = None if r["dopo_id"] is None else {"squadra_casa": r["dopo_squadra_casa"],
                                                    "squadra_trasferta": r["dopo_squadra_trasferta"],
                                                    "risultato": r["dopo_risultato"]}
            toccate.append({**_descrivi(r), "effetto": _effetto(r, d)})
        dopo_rich = {int(r["id"]): dict(r) for r in conn.execute(
            text(f"SELECT {colonne} FROM partite WHERE id IN :ids").bindparams(bindparam("ids", expanding=True)),
            {"ids": ids or [-1]}).mappings()}
        for i, testo in richiesta.items():
            r, d = prima_rich.get(i), dopo_rich.get(i)
            if r is None or not str(testo or "").strip():
                continue
            if d is None or d["risultato"] != testo or \
                    (d["squadra_casa"], d["squadra_trasferta"]) != (r["squadra_casa"], r["squadra_trasferta"]):
                toccate.append({**_descrivi(r), "risultato": testo, "effetto": _effetto({**r, "risultato": testo}, d)})
        if toccate:
            raise ManualiToccate(toccate)
        conn.execute(text("DROP TABLE manuali_prima"))


def conseguenze(prima: dict[int, dict], dopo: dict[int, dict]) -> dict:
    """Che cosa l'operazione ha scritto, riscritto, azzerato, cancellato e
    generato. Le simulate poi corrette a mano con un risultato sono scritte a
    mano (scritta_a_mano): non compaiono qui, l'operazione le rifiuta."""
    c = {k: [] for k in ("scritte", "riscritte", "azzerate", "cancellate_simulate", "cancellate_calendario",
                         "generate", "modificate")}
    for i, r in prima.items():
        d = dopo.get(i)
        if d == r or scritta_a_mano(r):
            continue                       # le manuali toccate le riporta _verifica_manuali
        vuota_prima, vuota_dopo = not (r["risultato"] or "").strip(), d is None or not (d["risultato"] or "").strip()
        effetto = ("cancellata" if d is None else "azzerata" if vuota_dopo and not vuota_prima
                   else "scritta" if vuota_prima and not vuota_dopo else "riscritta" if not vuota_dopo
                   else "modificata")
        if effetto == "cancellata":
            c["cancellate_simulate" if r["origine"] == MOTORE else "cancellate_calendario"].append(_descrivi(r))
        else:
            c[{"azzerata": "azzerate", "scritta": "scritte", "riscritta": "riscritte",
               "modificata": "modificate"}[effetto]].append(_descrivi(r, d))
    for i, d in dopo.items():
        if i not in prima:
            c["generate"].append(_descrivi(d))
    return c


@dataclass
class Operazione:
    conn: object
    simulazione_id: int | None
    anteprima: bool
    prima: dict = field(repr=False, default_factory=dict)
    conseguenze: dict | None = None


def _registra(conn, operazione: str, ambito: dict, stima_id: int | None = None,
              cursori: dict | None = None, seme: int | None = None) -> int:
    r = conn.execute(insert(simulazioni).values(
        operazione=operazione, ambito=json.dumps(ambito, sort_keys=True), stima_id=stima_id,
        cursori=None if cursori is None else json.dumps(cursori, sort_keys=True), seme=seme))
    return int(r.inserted_primary_key[0])


def registra_simulazione(operazione: str, ambito: dict, stima_id: int | None = None,
                         cursori: dict | None = None, seme: int | None = None) -> int:
    """Riga del registro in una transazione propria (simulazione di una
    stagione: i turni la richiamano, uno per transazione)."""
    with _connessione() as conn:
        _ensure_origine(conn)
        return _registra(conn, operazione, ambito, stima_id, cursori, seme)


def impronta_stato(parametri: dict) -> str:
    """Impronta degli input di un'operazione: parametri, partite, tentativi e
    forze. Stessa impronta = stesso esito (il motore è deterministico)."""
    with _connessione() as conn:
        _ensure_origine(conn)
        h = hashlib.sha256(json.dumps(parametri, sort_keys=True, default=str).encode())
        for r in sorted(_istantanea(conn).items()):
            h.update(json.dumps(r, sort_keys=True, default=str).encode())
        for r in conn.execute(text("SELECT chiave, ultimo FROM tentativi ORDER BY chiave")).fetchall():
            h.update(json.dumps(list(r)).encode())
        for r in _leggi_forze(conn):
            h.update(json.dumps({k: r[k] for k in ("squadra_id", "stagione", "att", "dif", "centrocampo",
                                                   "z_att", "z_dif", "estrazione_id")},
                                sort_keys=True, default=str).encode())
        for r in conn.execute(text("SELECT stagione, estrazione_id, cursore, z_livello, cursore_livello "
                                   "FROM deriva_stagioni ORDER BY stagione")).fetchall():
            h.update(json.dumps(list(r)).encode())
        h.update(json.dumps(_leggi_impostazioni(conn), sort_keys=True).encode())
        return h.hexdigest()


@contextmanager
def operazione_motore(operazione: str, ambito: dict, *, anteprima: bool = False,
                      simulazione_id: int | None = None, stima_id: int | None = None,
                      cursori: dict | None = None, seme: int | None = None):
    """Unico ingresso delle scritture del simulatore. Registra l'operazione
    (o usa `simulazione_id` già registrato), esegue il blocco, calcola le
    conseguenze, verifica le partite manuali e fa commit; in anteprima annulla."""
    with transazione() as t:
        prima = _istantanea(t.conn)
        sid = simulazione_id if simulazione_id is not None else _registra(
            t.conn, operazione, ambito, stima_id, cursori, seme)
        op = Operazione(t.conn, sid, anteprima, prima)
        tok = _operazione_attiva.set(op)
        try:
            yield op
            dopo = _istantanea(t.conn)
            toccate = _verifica_manuali(prima, dopo)
            if toccate:
                raise ManualiToccate(toccate)
            op.conseguenze = conseguenze(prima, dopo)
            if not anteprima:
                # esito cumulato: una stagione aggiorna la stessa riga turno dopo turno
                vecchio = t.conn.execute(text("SELECT esito FROM simulazioni WHERE id = :i"), {"i": sid}).scalar()
                esito = json.loads(vecchio) if vecchio else {}
                for k, v in op.conseguenze.items():
                    esito[k] = esito.get(k, 0) + len(v)
                t.conn.execute(text("UPDATE simulazioni SET esito = :e WHERE id = :i"),
                               {"e": json.dumps(esito, sort_keys=True), "i": sid})
            t.annulla = anteprima
        finally:
            _operazione_attiva.reset(tok)


def _op() -> Operazione:
    op = _operazione_attiva.get()
    if op is None:
        raise FuoriOperazione("il motore scrive solo dentro db.operazione_motore")
    return op


def leggi_tentativo(chiave: str) -> int:
    """Ultimo tentativo usato per la chiave, −1 se mai usata (non scrive)."""
    v = _op().conn.execute(text("SELECT ultimo FROM tentativi WHERE chiave = :k"), {"k": chiave}).scalar()
    return -1 if v is None else int(v)


def prossimo_tentativo(chiave: str) -> int:
    """Tentativo successivo per una chiave (partita o sorteggio). Il contatore
    sopravvive alla cancellazione delle partite: dopo un annullamento la
    nuova estrazione è comunque diversa dalle precedenti."""
    conn = _op().conn
    ultimo = conn.execute(text("SELECT ultimo FROM tentativi WHERE chiave = :k"), {"k": chiave}).scalar()
    nuovo = 0 if ultimo is None else int(ultimo) + 1
    conn.execute(text("INSERT INTO tentativi (chiave, ultimo) VALUES (:k, :u) "
                      "ON CONFLICT (chiave) DO UPDATE SET ultimo = excluded.ultimo"), {"k": chiave, "u": nuovo})
    return nuovo


def scrivi_risultati_motore(risultati: dict[int, tuple[str, int]]) -> int:
    """Risultati generati dal motore (id riga → (testo, tentativo)): origine
    'motore', con la simulazione che li ha prodotti. Unico percorso con cui il
    motore scrive risultati; solo dentro operazione_motore."""
    op = _op()
    if not risultati:
        return 0
    res = op.conn.execute(
        text("UPDATE partite SET risultato = :r, origine = 'motore', tentativo = :t, simulazione_id = :s "
             "WHERE id = :id"),
        [{"r": r, "t": t, "s": op.simulazione_id, "id": i} for i, (r, t) in risultati.items()],
    )
    return res.rowcount


def azzera_risultati(ids: list[int]) -> int:
    """Risultati del motore (anche corretti) tornati slot di calendario. Solo
    dentro operazione_motore; una manuale con risultato fa fallire la verifica."""
    if not ids:
        return 0
    stmt = text("UPDATE partite SET risultato = '', origine = 'manuale', tentativo = NULL, "
                "simulazione_id = NULL WHERE id IN :ids").bindparams(bindparam("ids", expanding=True))
    return _op().conn.execute(stmt, {"ids": list(ids)}).rowcount


def elimina_giornate(stagione: int, competizione: str | None = None, giornate: list[str] | None = None) -> int:
    """Cancella le partite di giornate generate (turni successivi da rifare),
    di una competizione intera, o di una stagione intera. Solo dentro
    operazione_motore."""
    conn = _op().conn
    sql, p = "DELETE FROM partite WHERE stagione = :s", {"s": stagione}
    if competizione is not None:
        sql, p["c"] = sql + ' AND "Competizione" = :c', competizione
    if giornate is not None:
        if not giornate:
            return 0
        stmt = text(sql + " AND giornata IN :g").bindparams(bindparam("g", expanding=True))
        return conn.execute(stmt, {**p, "g": list(giornate)}).rowcount
    return conn.execute(text(sql), p).rowcount


def info_partite(ids: list[int]) -> list[dict]:
    """Per ogni id, ritorna stagione/Competizione/giornata/squadre (righe non trovate
    vengono semplicemente omesse)."""
    if not ids:
        return []
    stmt = text(
        'SELECT id, stagione, "Competizione", giornata, squadra_casa, squadra_trasferta FROM partite WHERE id IN :ids'
    ).bindparams(bindparam("ids", expanding=True))
    with _connessione() as conn:
        rows = conn.execute(stmt, {"ids": ids}).mappings().all()
    return [dict(r) for r in rows]


def elimina_partite_competizione(stagione: int, competizione: str, giornate: list[str] | None = None) -> int:
    """Elimina le partite di una competizione per una stagione (tutte, o solo
    le `giornate` indicate). Usato per invalidare SuperCup/Cup of 10 (e i turni
    della Galactic Silver Cup) quando cambia un risultato a monte. Ritorna il
    numero di righe eliminate."""
    sql, p = 'DELETE FROM partite WHERE stagione = :s AND "Competizione" = :c', {"s": stagione, "c": competizione}
    with _connessione() as conn:
        if giornate is None:
            res = conn.execute(text(sql), p)
        elif not giornate:
            return 0
        else:
            res = conn.execute(text(sql + " AND giornata IN :g").bindparams(bindparam("g", expanding=True)),
                               {**p, "g": list(giornate)})
    return res.rowcount


def partite_giornata(stagione: int, competizione: str, giornata: str) -> list[dict]:
    """Tutte le partite di una giornata/competizione/stagione (per ordine)."""
    stmt = text(
        'SELECT id, ordine, squadra_casa, squadra_trasferta, risultato, campo '
        'FROM partite '
        'WHERE stagione = :s AND "Competizione" = :c AND giornata = :g'
    )
    with _connessione() as conn:
        rows = conn.execute(stmt, {"s": stagione, "c": competizione, "g": giornata}).mappings().all()
    return [dict(r) for r in rows]


def righe_partite(stagione: int | None = None, competizione: str | None = None,
                  giornate: list[str] | None = None, ids: list[int] | None = None) -> list[dict]:
    """Righe complete (origine e provenienza incluse), senza la conversione
    delle giornate di leggi_partite: per gli endpoint del simulatore."""
    cond, p = [], {}
    if stagione is not None:
        cond.append("stagione = :s"); p["s"] = stagione
    if competizione is not None:
        cond.append('"Competizione" = :c'); p["c"] = competizione
    if giornate is not None:
        cond.append("giornata IN :g"); p["g"] = list(giornate) or [""]
    if ids is not None:
        cond.append("id IN :ids"); p["ids"] = list(ids) or [-1]
    stmt = text("SELECT * FROM partite" + (" WHERE " + " AND ".join(cond) if cond else "") + " ORDER BY id")
    if giornate is not None:
        stmt = stmt.bindparams(bindparam("g", expanding=True))
    if ids is not None:
        stmt = stmt.bindparams(bindparam("ids", expanding=True))
    with _connessione() as conn:
        _ensure_origine(conn)
        return [dict(r) for r in conn.execute(stmt, p).mappings().all()]


def sostituisci_squadra_partita(partita_id: int, vecchia: str, nuova: str) -> bool:
    """In una partita, sostituisce `vecchia` con `nuova` (in squadra_casa o
    squadra_trasferta, qualunque sia) e azzera il risultato. Aggiorna anche
    `campo` se coincideva col nome della vecchia squadra (partite non neutre).
    True se ha modificato una riga."""
    with _connessione() as conn:
        _ensure_origine(conn)
        res = conn.execute(
            text(
                "UPDATE partite SET "
                "  squadra_casa = CASE WHEN squadra_casa = :vecchia THEN :nuova ELSE squadra_casa END, "
                "  squadra_trasferta = CASE WHEN squadra_trasferta = :vecchia THEN :nuova ELSE squadra_trasferta END, "
                "  campo = CASE WHEN campo = :vecchia THEN :nuova ELSE campo END, "
                "  risultato = '', "
                "  origine = 'manuale', "   # risultato azzerato: torna slot del calendario
                "  tentativo = NULL, simulazione_id = NULL "
                "WHERE id = :id"
            ),
            {"vecchia": vecchia, "nuova": nuova, "id": partita_id},
        )
    return res.rowcount > 0


# ── Persistenza dei template di sorteggio usati per stagione ────────────────
# Crea la tabella a runtime (CREATE TABLE IF NOT EXISTS), così funziona anche su
# volumi DB già inizializzati senza ri-eseguire le migrazioni.

def _ensure_generazione_table(conn) -> None:
    if not CREA_SCHEMA_RUNTIME:
        _verifica_schema(conn)
        return
    conn.execute(text(
        "CREATE TABLE IF NOT EXISTS stagioni_generate ("
        "  stagione     INTEGER PRIMARY KEY,"
        "  template_idx INTEGER NOT NULL"
        ")"
    ))


def template_recenti(limit: int = 5) -> list[int]:
    """Indici dei template usati nelle ultime `limit` stagioni generate,
    ordinati dalla più vecchia alla più recente."""
    with _connessione() as conn:
        _ensure_generazione_table(conn)
        rows = conn.execute(
            text(
                "SELECT template_idx FROM stagioni_generate "
                "ORDER BY stagione DESC LIMIT :n"
            ),
            {"n": limit},
        ).fetchall()
    return [r[0] for r in reversed(rows)]


def registra_template(stagione: int, template_idx: int) -> None:
    """Memorizza (o aggiorna) quale template è stato usato per una stagione."""
    with _connessione() as conn:
        _ensure_generazione_table(conn)
        conn.execute(
            text(
                "INSERT INTO stagioni_generate (stagione, template_idx) "
                "VALUES (:s, :t) "
                "ON CONFLICT (stagione) DO UPDATE SET template_idx = EXCLUDED.template_idx"
            ),
            {"s": stagione, "t": template_idx},
        )


# ── Registro squadre (id stabili, vedi squadre.py) ────────────────────────────
# Stessa logica di stagioni_generate: tabella creata a runtime perché le
# migrazioni non girano sui volumi già inizializzati.

def _ensure_squadre_table(conn) -> None:
    if not CREA_SCHEMA_RUNTIME:
        _verifica_schema(conn)
        return
    conn.execute(text(
        "CREATE TABLE IF NOT EXISTS squadre ("
        "  id    INTEGER PRIMARY KEY,"
        "  nome  TEXT NOT NULL UNIQUE"
        ")"
    ))


def _seed_squadre(conn, registro) -> None:
    """Inserisce le squadre del registro mancanti nella tabella. Non modifica
    le righe esistenti (un nome già cambiato nel DB resta com'è)."""
    righe = [{"id": s.id, "nome": s.nome} for s in registro]
    conn.execute(
        text("INSERT INTO squadre (id, nome) VALUES (:id, :nome) ON CONFLICT DO NOTHING"),
        righe,
    )


def sincronizza_squadre() -> list[dict]:
    """Crea la tabella `squadre` se manca, la popola dal registro
    (`squadre.json`) e ritorna l'elenco {id, nome} ordinato per id."""
    from src.squadre import RegistroSquadre
    with _connessione() as conn:
        _ensure_squadre_table(conn)
        _seed_squadre(conn, RegistroSquadre.da_file())
        rows = conn.execute(text("SELECT id, nome FROM squadre ORDER BY id")).mappings().all()
    return [dict(r) for r in rows]


# ── Stime del modello e forze per squadra (simulatore, passo 2) ──────────────
# Stessa definizione per Postgres e SQLite (test). La migration 004 è la
# versione SQL per Postgres; l'app crea comunque le tabelle a runtime.

_meta_simulatore = MetaData()

stime_modello = Table(
    "stime_modello", _meta_simulatore,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("creata", DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()),
    Column("modello", Text, nullable=False),
    Column("configurazione", Text, nullable=False),   # JSON: provenienza completa
    Column("versione_parser", Text, nullable=False),
    Column("versione_modello", Text, nullable=False),
    Column("phi", Float),
    Column("loglik", Float),
    Column("obiettivo", Float),
    Column("n_partite", Integer),
    Column("impronta_dataset", Text),                   # sha256 delle partite usate
    Column("theta", LargeBinary, nullable=False),       # parametri naturali (npy)
    Column("u", LargeBinary, nullable=False),           # parametri liberi (npy)
    Column("chol_u", LargeBinary, nullable=False),      # Cholesky della covarianza su u liberi (npy, compatta)
    Column("note", Text),
)

forze_squadra = Table(
    "forze_squadra", _meta_simulatore,
    Column("squadra_id", Integer, ForeignKey("squadre.id"), nullable=False),
    Column("stagione", Integer, nullable=False),
    Column("stima_id", Integer, ForeignKey("stime_modello.id")),
    Column("att_stimato", Float),
    Column("dif_stimato", Float),
    Column("se_att", Float),
    Column("se_dif", Float),
    Column("se_forza", Float),
    Column("se_salto_forza", Float),        # sd di (att+dif)_s − (att+dif)_{s−1}
    Column("att_manuale", Float),           # NULL = si usa il valore stimato
    Column("dif_manuale", Float),
    Column("centrocampo", Float, nullable=False, server_default=text("0")),
    Column("aggiornato", DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()),
    # Deriva (spec 10.17): spostamento normale standard estratto per le
    # stagioni non stimate; la forza si ricostruisce come forza della stagione
    # prima + cursore · σ · z. Migration 008.
    Column("z_att", Float),
    Column("z_dif", Float),
    Column("estrazione_id", Integer, ForeignKey("estrazioni_deriva.id")),
    PrimaryKeyConstraint("squadra_id", "stagione"),
    CheckConstraint("centrocampo >= -1 AND centrocampo <= 1", name="ck_forze_centrocampo"),
)

# Registro delle estrazioni della deriva: mai cancellato né riscritto (trigger
# su Postgres). Il seme e il tentativo bastano a rifare l'estrazione.
estrazioni_deriva = Table(
    "estrazioni_deriva", _meta_simulatore,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("creata", DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()),
    Column("stagione", Integer, nullable=False),
    Column("stagione_base", Integer, nullable=False),
    Column("stima_id", Integer, ForeignKey("stime_modello.id")),
    Column("tentativo", Integer, nullable=False),
    Column("seme", BigInteger, nullable=False),
    Column("sigma", Float, nullable=False),         # s·√φ della stima di allora (informativo)
    Column("cursore", Float, nullable=False),       # posizione al momento dell'estrazione
    CheckConstraint("tentativo >= 0", name="ck_estrazioni_tentativo"),
    CheckConstraint("cursore >= 0 AND cursore <= 3", name="ck_estrazioni_cursore"),
)

# Estrazione in uso e posizione dei cursori di deriva per stagione: forze
# (cursore), livello dei gol (cursore_livello, z_livello: un dado per stagione)
# e richiamo delle forze verso il centro (cursore_richiamo, migration 011).
deriva_stagioni = Table(
    "deriva_stagioni", _meta_simulatore,
    Column("stagione", Integer, primary_key=True, autoincrement=False),
    Column("estrazione_id", Integer, ForeignKey("estrazioni_deriva.id"), nullable=False),
    Column("cursore", Float, nullable=False),
    Column("z_livello", Float, nullable=False),
    Column("cursore_livello", Float, nullable=False),
    Column("aggiornata", DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()),
    Column("cursore_richiamo", Float, nullable=False, server_default="1"),
    CheckConstraint("cursore >= 0 AND cursore <= 3", name="ck_deriva_cursore"),
    CheckConstraint("cursore_livello >= 0 AND cursore_livello <= 3", name="ck_deriva_cursore_livello"),
    CheckConstraint("cursore_richiamo >= 0 AND cursore_richiamo <= 1", name="ck_deriva_cursore_richiamo"),
)

# Stagioni sotto test (pre-registrazione, migration 010): mentre una stagione è
# sotto test, forze, estrazioni e previsioni di quella stagione e delle
# successive non si vedono né si modificano. Registro: una riga per
# attivazione, mai cancellata; si chiude con la data di disattivazione e il
# report di valutazione. Al più una attiva.
stagioni_sotto_test = Table(
    "stagioni_sotto_test", _meta_simulatore,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("stagione", Integer, nullable=False),
    Column("attivata", DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()),
    Column("nota", Text),
    Column("disattivata", DateTime(timezone=True)),
    Column("valutazione", Text),            # report che ha permesso la disattivazione
    # migration 012: frequenze e storico nascosti per tutte le stagioni; si
    # accende mentre la stagione è sotto test e finisce con la disattivazione
    Column("autore_cieco", Boolean, nullable=False, server_default=false()),
)

# Posizione corrente dei cursori della distribuzione (una riga). Gli endpoint
# di simulazione la usano quando la richiesta non ne indica una.
impostazioni_simulatore = Table(
    "impostazioni_simulatore", _meta_simulatore,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("cursori", Text, nullable=False),
    Column("aggiornate", DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()),
    CheckConstraint("id = 1", name="ck_impostazioni_unica"),
)

# Puntatore alla stima corrente: quella che motore e pagine leggono. Una sola
# riga (id = 1). stime_modello è append-only; i valori stimati in forze_squadra
# sono sempre quelli della stima corrente (forze_squadra.stima_id lo dichiara).
stima_corrente = Table(
    "stima_corrente", _meta_simulatore,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("stima_id", Integer, ForeignKey("stime_modello.id"), nullable=False),
    Column("impostata", DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()),
    CheckConstraint("id = 1", name="ck_stima_corrente_unica"),
)

# Registro delle operazioni del simulatore (spec 10.16, migration 007): mai
# cancellato, come stime_modello. Le partite annullate tornano vuote, la riga
# che le aveva prodotte resta con stima, cursori e seme; anche gli
# annullamenti e le importazioni vi sono registrati. Su Postgres un trigger
# impedisce cancellazioni e riscritture (si aggiorna solo l'esito).
simulazioni = Table(
    "simulazioni", _meta_simulatore,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("creata", DateTime(timezone=True), nullable=False, server_default=func.current_timestamp()),
    Column("operazione", Text, nullable=False),
    Column("stima_id", Integer, ForeignKey("stime_modello.id")),
    Column("cursori", Text),            # JSON, posizione dei cursori della distribuzione
    Column("seme", BigInteger),
    Column("ambito", Text, nullable=False),   # JSON: stagione, competizione, giornata, id
    Column("esito", Text),                    # JSON: conteggi delle conseguenze
    CheckConstraint("operazione IN ('simula_partita', 'simula_giornata', 'simula_stagione', "
                    "'annulla_giornata', 'annulla_stagione', 'importazione')", name="ck_simulazioni_operazione"),
)

# Ultimo tentativo usato per chiave (partita o sorteggio di un turno): non si
# cancella con le partite, così un'estrazione rifatta dopo un annullamento è
# nuova e non la ripetizione della precedente.
tentativi = Table(
    "tentativi", _meta_simulatore,
    Column("chiave", Text, primary_key=True),
    Column("ultimo", Integer, nullable=False),
    CheckConstraint("ultimo >= 0", name="ck_tentativi_ultimo"),
)

# Serve solo a risolvere la chiave esterna: la tabella la crea _ensure_squadre_table.
Table("squadre", _meta_simulatore,
      Column("id", Integer, primary_key=True, autoincrement=False),
      Column("nome", Text, nullable=False, unique=True))

_NON_TOCCARE = object()


def _ensure_forze_tables(conn) -> None:
    from src.squadre import RegistroSquadre
    _ensure_squadre_table(conn)
    _seed_squadre(conn, RegistroSquadre.da_file())          # dati di riferimento, non schema
    if CREA_SCHEMA_RUNTIME:
        _meta_simulatore.create_all(conn, tables=[stime_modello, estrazioni_deriva, forze_squadra, stima_corrente,
                                                  deriva_stagioni, impostazioni_simulatore, stagioni_sotto_test],
                                    checkfirst=True)
        _ensure_deriva(conn)
    # Database con stime ma senza puntatore (prima della migration 005): la
    # corrente è quella i cui valori stanno in forze_squadra.
    if conn.execute(text("SELECT COUNT(*) FROM stima_corrente")).scalar() == 0:
        sid = conn.execute(text("SELECT MAX(stima_id) FROM forze_squadra")).scalar()
        if sid is not None:
            _imposta_corrente(conn, int(sid))


_deriva_verificata: "weakref.WeakSet" = weakref.WeakSet()


def _ensure_deriva(conn) -> None:
    """Colonne della deriva su forze_squadra e registro non cancellabile, come
    la migration 008 (idempotente; le tabelle nuove le crea create_all)."""
    if not CREA_SCHEMA_RUNTIME:
        _verifica_schema(conn)
        return
    if conn.engine in _deriva_verificata:
        return
    from sqlalchemy import inspect
    colonne = {c["name"] for c in inspect(conn).get_columns("forze_squadra")}
    for nome, tipo in (("z_att", "DOUBLE PRECISION"), ("z_dif", "DOUBLE PRECISION")):
        if nome not in colonne:
            conn.execute(text(f"ALTER TABLE forze_squadra ADD COLUMN {nome} {tipo}"))
    if "estrazione_id" not in colonne:
        conn.execute(text("ALTER TABLE forze_squadra ADD COLUMN estrazione_id INTEGER "
                          "REFERENCES estrazioni_deriva (id)"))
    # migration 011: cursore del richiamo per stagione (1 = neutro)
    if "cursore_richiamo" not in {c["name"] for c in inspect(conn).get_columns("deriva_stagioni")}:
        vincolo = (" CONSTRAINT ck_deriva_cursore_richiamo CHECK (cursore_richiamo >= 0 AND cursore_richiamo <= 1)"
                   if conn.dialect.name == "postgresql" else "")
        conn.execute(text("ALTER TABLE deriva_stagioni ADD COLUMN cursore_richiamo DOUBLE PRECISION "
                          "NOT NULL DEFAULT 1" + vincolo))
    # migration 012: autore in cieco sulla stagione sotto test
    if "autore_cieco" not in {c["name"] for c in inspect(conn).get_columns("stagioni_sotto_test")}:
        conn.execute(text("ALTER TABLE stagioni_sotto_test ADD COLUMN autore_cieco BOOLEAN NOT NULL DEFAULT FALSE"))
    if conn.dialect.name == "postgresql":
        conn.exec_driver_sql(SQL_DERIVA_POSTGRES)
    _deriva_verificata.add(conn.engine)


SQL_DERIVA_POSTGRES = """
CREATE OR REPLACE FUNCTION estrazioni_deriva_registro() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'estrazioni_deriva è un registro: le righe non si cancellano né si riscrivono';
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS tr_estrazioni_deriva_registro ON estrazioni_deriva;
CREATE TRIGGER tr_estrazioni_deriva_registro BEFORE UPDATE OR DELETE ON estrazioni_deriva
  FOR EACH ROW EXECUTE FUNCTION estrazioni_deriva_registro();
DROP TRIGGER IF EXISTS tr_estrazioni_deriva_registro_truncate ON estrazioni_deriva;
CREATE TRIGGER tr_estrazioni_deriva_registro_truncate BEFORE TRUNCATE ON estrazioni_deriva
  FOR EACH STATEMENT EXECUTE FUNCTION estrazioni_deriva_registro();
"""


def _imposta_corrente(conn, stima_id: int) -> None:
    conn.execute(text(
        "INSERT INTO stima_corrente (id, stima_id, impostata) VALUES (1, :s, CURRENT_TIMESTAMP) "
        "ON CONFLICT (id) DO UPDATE SET stima_id = excluded.stima_id, impostata = CURRENT_TIMESTAMP"),
        {"s": stima_id})


def _stima_corrente_id(conn) -> int | None:
    _ensure_forze_tables(conn)
    v = conn.execute(text("SELECT stima_id FROM stima_corrente WHERE id = 1")).scalar()
    return None if v is None else int(v)


class StimaSenzaDistribuzione(ValueError):
    """La stima non contiene la distribuzione al 90' (passo 3): non può essere
    corrente, perché motore e pannello la leggono dal record corrente."""


def _ha_distribuzione(configurazione: str) -> bool:
    return json.loads(configurazione).get("distribuzione") is not None


def _salva_stima(conn, record: dict, righe: list[dict], note: str | None = None,
                 corrente: bool = True) -> int:
    """Inserisce la stima. Con `corrente` (default) la rende la stima corrente:
    scrive i suoi valori stimati in forze_squadra e sposta il puntatore, nella
    stessa transazione. Con corrente=False la archivia soltanto. Una stima senza
    distribuzione si può solo archiviare (StimaSenzaDistribuzione)."""
    if corrente and not _ha_distribuzione(record["configurazione"]):
        raise StimaSenzaDistribuzione("una stima senza distribuzione non può diventare corrente: "
                                      "salvala con corrente=False")
    _ensure_forze_tables(conn)
    stima_id = int(conn.execute(insert(stime_modello).values(**record, note=note)).inserted_primary_key[0])
    if corrente:
        _scrivi_forze(conn, stima_id, righe)
        _imposta_corrente(conn, stima_id)
    return stima_id


def _attiva_stima(conn, stima_id: int, righe: list[dict]) -> None:
    """Rende corrente una stima già salvata; `righe` sono le sue righe di forze
    (persistenza.righe_forze sulla stima ricostruita dal record)."""
    _ensure_forze_tables(conn)
    conf = conn.execute(text("SELECT configurazione FROM stime_modello WHERE id = :i"), {"i": stima_id}).scalar()
    if conf is None:
        raise ValueError(f"stima {stima_id} inesistente")
    if not _ha_distribuzione(conf):
        raise StimaSenzaDistribuzione(f"la stima {stima_id} non ha la distribuzione al 90' "
                                      "e non può diventare corrente")
    _scrivi_forze(conn, stima_id, righe)
    _imposta_corrente(conn, stima_id)


def _scrivi_forze(conn, stima_id: int, righe: list[dict]) -> None:
    """Valori stimati in forze_squadra. Non tocca mai att_manuale, dif_manuale e
    centrocampo delle righe esistenti; le righe nuove ereditano il centrocampo
    già assegnato alla squadra."""
    centro = dict(conn.execute(text(
        "SELECT squadra_id, MAX(centrocampo) FROM forze_squadra GROUP BY squadra_id")).fetchall())
    parametri = [{**r, "stima_id": stima_id, "centrocampo": centro.get(r["squadra_id"], 0.0)} for r in righe]
    conn.execute(text(
        "INSERT INTO forze_squadra (squadra_id, stagione, stima_id, att_stimato, dif_stimato, "
        "  se_att, se_dif, se_forza, se_salto_forza, centrocampo, aggiornato) "
        "VALUES (:squadra_id, :stagione, :stima_id, :att_stimato, :dif_stimato, "
        "  :se_att, :se_dif, :se_forza, :se_salto_forza, :centrocampo, CURRENT_TIMESTAMP) "
        "ON CONFLICT (squadra_id, stagione) DO UPDATE SET "
        "  stima_id = excluded.stima_id, att_stimato = excluded.att_stimato, "
        "  dif_stimato = excluded.dif_stimato, se_att = excluded.se_att, se_dif = excluded.se_dif, "
        "  se_forza = excluded.se_forza, se_salto_forza = excluded.se_salto_forza, "
        "  aggiornato = CURRENT_TIMESTAMP"
    ), parametri)


def _leggi_forze(conn, stagione: int | None = None) -> list[dict]:
    """Forze per squadra e stagione. att e dif sono i valori effettivi: il
    manuale quando c'è, altrimenti lo stimato (il motore legge questi).
    `da_stima_corrente` è falso per le righe i cui valori stimati vengono da
    un'altra stima (per esempio stagioni non coperte dalla stima corrente)."""
    _ensure_forze_tables(conn)
    sql = (
        "SELECT f.squadra_id, s.nome, f.stagione, f.stima_id, "
        "  CASE WHEN f.stima_id = (SELECT stima_id FROM stima_corrente WHERE id = 1) "
        "       THEN 1 ELSE 0 END AS da_stima_corrente, "
        "  COALESCE(f.att_manuale, f.att_stimato) AS att, COALESCE(f.dif_manuale, f.dif_stimato) AS dif, "
        "  f.att_stimato, f.dif_stimato, f.att_manuale, f.dif_manuale, "
        "  f.se_att, f.se_dif, f.se_forza, f.se_salto_forza, f.centrocampo, "
        "  f.z_att, f.z_dif, f.estrazione_id "
        "FROM forze_squadra f JOIN squadre s ON s.id = f.squadra_id "
        + ("WHERE f.stagione = :st " if stagione is not None else "")
        + "ORDER BY f.stagione, f.squadra_id"
    )
    righe = conn.execute(text(sql), {"st": stagione}).mappings().all()
    return [{**dict(r), "da_stima_corrente": bool(r["da_stima_corrente"]),
             "modificato": r["att_manuale"] is not None or r["dif_manuale"] is not None}
            for r in righe]


def _imposta_manuale(conn, squadra_id: int, stagione: int, att=_NON_TOCCARE, dif=_NON_TOCCARE) -> bool:
    """Valori manuali di attacco/difesa. None li cancella (torna lo stimato);
    un argomento omesso resta com'è."""
    campi = {k: v for k, v in (("att_manuale", att), ("dif_manuale", dif)) if v is not _NON_TOCCARE}
    if not campi:
        return False
    sets = ", ".join(f"{k} = :{k}" for k in campi)
    res = conn.execute(text(
        f"UPDATE forze_squadra SET {sets}, aggiornato = CURRENT_TIMESTAMP "
        "WHERE squadra_id = :sid AND stagione = :st"), {**campi, "sid": squadra_id, "st": stagione})
    return res.rowcount > 0


def _imposta_centrocampo(conn, squadra_id: int, valore: float) -> int:
    """Centrocampo della squadra, replicato su tutte le sue stagioni."""
    if not -1.0 <= valore <= 1.0:
        raise ValueError("il centrocampo deve stare fra -1 e +1")
    res = conn.execute(text(
        "UPDATE forze_squadra SET centrocampo = :v, aggiornato = CURRENT_TIMESTAMP "
        "WHERE squadra_id = :sid"), {"v": valore, "sid": squadra_id})
    return res.rowcount


def _leggi_stima(conn, stima_id: int | None = None) -> dict | None:
    """Record completo di una stima: quella CORRENTE se stima_id è None (non
    l'ultima inserita: si può archiviare una stima senza attivarla)."""
    if stima_id is None:
        stima_id = _stima_corrente_id(conn)
        if stima_id is None:
            return None
    _ensure_forze_tables(conn)
    r = conn.execute(text("SELECT * FROM stime_modello WHERE id = :i"), {"i": stima_id}).mappings().first()
    return dict(r) if r else None


def salva_stima(record: dict, righe: list[dict], note: str | None = None, corrente: bool = True) -> int:
    with _connessione() as conn:
        return _salva_stima(conn, record, righe, note, corrente)


def attiva_stima(stima_id: int, righe: list[dict]) -> None:
    with _connessione() as conn:
        _attiva_stima(conn, stima_id, righe)


def stima_corrente_id() -> int | None:
    with _connessione() as conn:
        return _stima_corrente_id(conn)


def leggi_forze(stagione: int | None = None) -> list[dict]:
    with _connessione() as conn:
        return _leggi_forze(conn, stagione)


def imposta_manuale(squadra_id: int, stagione: int, att=_NON_TOCCARE, dif=_NON_TOCCARE) -> bool:
    with _connessione() as conn:
        return _imposta_manuale(conn, squadra_id, stagione, att, dif)


def imposta_centrocampo(squadra_id: int, valore: float) -> int:
    with _connessione() as conn:
        return _imposta_centrocampo(conn, squadra_id, valore)


def leggi_stima(stima_id: int | None = None) -> dict | None:
    with _connessione() as conn:
        return _leggi_stima(conn, stima_id)


# ── Deriva e impostazioni del pannello (spec 10.17) ──────────────────────────
# Il pannello scrive solo qui (forze_squadra, estrazioni_deriva,
# deriva_stagioni, impostazioni_simulatore), mai su partite.

def _leggi_impostazioni(conn) -> dict | None:
    _ensure_forze_tables(conn)
    v = conn.execute(text("SELECT cursori FROM impostazioni_simulatore WHERE id = 1")).scalar()
    return None if v is None else json.loads(v)


def leggi_impostazioni() -> dict | None:
    with _connessione() as conn:
        return _leggi_impostazioni(conn)


def scrivi_impostazioni(cursori: dict) -> None:
    with _connessione() as conn:
        _ensure_forze_tables(conn)
        conn.execute(text(
            "INSERT INTO impostazioni_simulatore (id, cursori, aggiornate) VALUES (1, :c, CURRENT_TIMESTAMP) "
            "ON CONFLICT (id) DO UPDATE SET cursori = excluded.cursori, aggiornate = CURRENT_TIMESTAMP"),
            {"c": json.dumps(cursori, sort_keys=True)})


def leggi_deriva() -> dict[int, dict]:
    """Per stagione: cursore e estrazione in uso (con i dati del registro)."""
    with _connessione() as conn:
        _ensure_forze_tables(conn)
        righe = conn.execute(text(
            "SELECT d.stagione, d.cursore, d.z_livello, d.cursore_livello, d.cursore_richiamo, d.estrazione_id, "
            "  e.tentativo, e.seme, e.sigma, e.stima_id, "
            "  e.stagione_base, e.creata "
            "FROM deriva_stagioni d JOIN estrazioni_deriva e ON e.id = d.estrazione_id")).mappings().all()
        return {int(r["stagione"]): dict(r) for r in righe}


def prossimo_tentativo_deriva(stagione: int) -> int:
    with _connessione() as conn:
        _ensure_forze_tables(conn)
        v = conn.execute(text("SELECT MAX(tentativo) FROM estrazioni_deriva WHERE stagione = :s"),
                         {"s": stagione}).scalar()
        return 0 if v is None else int(v) + 1


def scrivi_estrazione(stagione: int, stagione_base: int, stima_id: int | None, tentativo: int, seme: int,
                      sigma: float, cursore: float, z: dict[int, tuple[float, float]], z_livello: float,
                      cursore_livello: float, cursore_richiamo: float = 1.0) -> int:
    """Registra l'estrazione e la mette in uso: z nelle righe di forze_squadra
    della stagione (create se mancano, col centrocampo della squadra)."""
    with _connessione() as conn:
        _ensure_forze_tables(conn)
        eid = int(conn.execute(insert(estrazioni_deriva).values(
            stagione=stagione, stagione_base=stagione_base, stima_id=stima_id, tentativo=tentativo,
            seme=seme, sigma=sigma, cursore=cursore)).inserted_primary_key[0])
        centro = dict(conn.execute(text(
            "SELECT squadra_id, MAX(centrocampo) FROM forze_squadra GROUP BY squadra_id")).fetchall())
        conn.execute(text(
            "INSERT INTO forze_squadra (squadra_id, stagione, z_att, z_dif, estrazione_id, centrocampo, aggiornato) "
            "VALUES (:q, :s, :za, :zd, :e, :c, CURRENT_TIMESTAMP) "
            "ON CONFLICT (squadra_id, stagione) DO UPDATE SET z_att = excluded.z_att, z_dif = excluded.z_dif, "
            "  estrazione_id = excluded.estrazione_id, aggiornato = CURRENT_TIMESTAMP"),
            [{"q": q, "s": stagione, "za": za, "zd": zd, "e": eid, "c": centro.get(q, 0.0)}
             for q, (za, zd) in z.items()])
        conn.execute(text(
            "INSERT INTO deriva_stagioni (stagione, estrazione_id, cursore, z_livello, cursore_livello, "
            "cursore_richiamo, aggiornata) "
            "VALUES (:s, :e, :k, :zl, :kl, :kr, CURRENT_TIMESTAMP) ON CONFLICT (stagione) DO UPDATE SET "
            "estrazione_id = excluded.estrazione_id, cursore = excluded.cursore, z_livello = excluded.z_livello, "
            "cursore_livello = excluded.cursore_livello, cursore_richiamo = excluded.cursore_richiamo, "
            "aggiornata = CURRENT_TIMESTAMP"),
            {"s": stagione, "e": eid, "k": cursore, "zl": z_livello, "kl": cursore_livello, "kr": cursore_richiamo})
        return eid


def imposta_cursore_deriva(stagione: int, cursore: float | None = None, cursore_livello: float | None = None,
                           cursore_richiamo: float | None = None) -> bool:
    campi = {k: v for k, v in (("cursore", cursore), ("cursore_livello", cursore_livello),
                               ("cursore_richiamo", cursore_richiamo)) if v is not None}
    if not campi:
        return False
    sets = ", ".join(f"{k} = :{k}" for k in campi)
    with _connessione() as conn:
        _ensure_forze_tables(conn)
        return conn.execute(text(f"UPDATE deriva_stagioni SET {sets}, aggiornata = CURRENT_TIMESTAMP "
                                 "WHERE stagione = :s"), {**campi, "s": stagione}).rowcount > 0


def partite_simulate_da(stagione: int) -> dict[int, int]:
    """Partite generate dal motore (anche corrette) per stagione, dalla `stagione` in poi."""
    with _connessione() as conn:
        _ensure_origine(conn)
        righe = conn.execute(text("SELECT stagione, COUNT(*) FROM partite WHERE stagione >= :s "
                                  "AND origine <> 'manuale' GROUP BY stagione ORDER BY stagione"),
                             {"s": stagione}).fetchall()
        return {int(s): int(n) for s, n in righe}


# ── Stagione sotto test (migration 010) ──────────────────────────────────────

def stagione_sotto_test() -> dict | None:
    """La stagione sotto test attiva ({id, stagione, attivata, nota,
    autore_cieco}) o None."""
    with _connessione() as conn:
        _ensure_forze_tables(conn)
        r = conn.execute(text("SELECT id, stagione, attivata, nota, autore_cieco FROM stagioni_sotto_test "
                              "WHERE disattivata IS NULL ORDER BY id DESC")).mappings().first()
        if r is None:
            return None
        out = dict(r)
        out["autore_cieco"] = bool(out["autore_cieco"])
        return out


def attiva_sotto_test(stagione: int, nota: str | None = None, autore_cieco: bool = False) -> int:
    with _connessione() as conn:
        _ensure_forze_tables(conn)
        attiva = conn.execute(text("SELECT stagione FROM stagioni_sotto_test WHERE disattivata IS NULL")).scalar()
        if attiva is not None:
            raise ValueError(f"la stagione {attiva} è già sotto test: disattivala prima (dopo la valutazione)")
        return int(conn.execute(insert(stagioni_sotto_test).values(stagione=stagione, nota=nota,
                                                                    autore_cieco=autore_cieco))
                   .inserted_primary_key[0])


def accendi_autore_cieco(stagione: int) -> None:
    """Autore in cieco sulla stagione sotto test attiva. Non si spegne: finisce
    con la disattivazione (dopo la valutazione)."""
    with _connessione() as conn:
        _ensure_forze_tables(conn)
        n = conn.execute(text("UPDATE stagioni_sotto_test SET autore_cieco = TRUE "
                              "WHERE disattivata IS NULL AND stagione = :s AND NOT autore_cieco"),
                         {"s": stagione}).rowcount
        if n != 1:
            gia = conn.execute(text("SELECT COUNT(*) FROM stagioni_sotto_test WHERE disattivata IS NULL "
                                    "AND stagione = :s AND autore_cieco"), {"s": stagione}).scalar()
            if not gia:
                raise ValueError(f"la stagione {stagione} non è sotto test")


def disattiva_sotto_test(stagione: int, valutazione: str) -> None:
    with _connessione() as conn:
        _ensure_forze_tables(conn)
        n = conn.execute(text("UPDATE stagioni_sotto_test SET disattivata = CURRENT_TIMESTAMP, valutazione = :v "
                              "WHERE disattivata IS NULL AND stagione = :s"),
                         {"v": valutazione, "s": stagione}).rowcount
        if n != 1:
            raise ValueError(f"la stagione {stagione} non è sotto test")
