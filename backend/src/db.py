"""
Connessione PostgreSQL e helper per salvataggio/lettura partite.
"""
import json
import os
import weakref
from sqlalchemy import (
    CheckConstraint, Column, DateTime, Float, ForeignKey, Integer, LargeBinary, MetaData,
    PrimaryKeyConstraint, Table, Text, bindparam, create_engine, func, insert, text,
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


def _ensure_origine(conn) -> None:
    """Colonna `origine` su `partite`, come la migration 006 (idempotente)."""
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
    _origine_verificata.add(conn.engine)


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

    engine = get_engine()
    with engine.begin() as conn:
        _ensure_origine(conn)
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
    engine = get_engine()
    with engine.begin() as conn:
        _ensure_origine(conn)
    if stagione is None:
        df = pd.read_sql("SELECT * FROM partite", engine)
    else:
        df = pd.read_sql(
            "SELECT * FROM partite WHERE stagione = %(s)s",
            engine,
            params={"s": stagione},
        )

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
    engine = get_engine()
    with engine.begin() as conn:
        _ensure_origine(conn)
        return pd.read_sql(text("SELECT * FROM partite WHERE origine = :o"), conn, params={"o": MANUALE})


def stagioni_presenti() -> list[int]:
    """Elenco delle stagioni già caricate nel DB."""
    engine = get_engine()
    with engine.connect() as conn:
        result = conn.execute(text("SELECT DISTINCT stagione FROM partite ORDER BY stagione"))
        return [row[0] for row in result]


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

    engine = get_engine()
    with engine.begin() as conn:
        _ensure_origine(conn)
        conn.execute(del_stmt, {"s": stagione, "c": competizione, "g": giornate})
        df.to_sql("partite", conn, if_exists="append", index=False)
    return len(df)


def aggiorna_risultato(partita_id: int, risultato: str) -> bool:
    """Aggiorna a mano il risultato di una singola partita. True se ha
    modificato una riga. Origine: un risultato del motore corretto a mano
    diventa 'simulata_corretta' (resta fuori dalla stima); altrimenti
    'manuale'. Lo stesso testo di prima non cambia l'origine."""
    engine = get_engine()
    with engine.begin() as conn:
        _ensure_origine(conn)
        res = conn.execute(
            text("UPDATE partite SET "
                 "  origine = CASE WHEN risultato = :r THEN origine "
                 "                 WHEN origine IN ('motore', 'simulata_corretta') THEN 'simulata_corretta' "
                 "                 ELSE 'manuale' END, "
                 "  risultato = :r "
                 "WHERE id = :id"),
            {"r": risultato, "id": partita_id},
        )
    return res.rowcount > 0


def scrivi_risultati_motore(risultati: dict[int, str]) -> int:
    """Risultati generati dal motore (id riga → testo): origine 'motore'.
    Unico percorso con cui il motore scrive nel DB."""
    if not risultati:
        return 0
    engine = get_engine()
    with engine.begin() as conn:
        _ensure_origine(conn)
        res = conn.execute(
            text("UPDATE partite SET risultato = :r, origine = 'motore' WHERE id = :id"),
            [{"r": r, "id": i} for i, r in risultati.items()],
        )
    return res.rowcount


def info_partite(ids: list[int]) -> list[dict]:
    """Per ogni id, ritorna stagione/Competizione/giornata (righe non trovate
    vengono semplicemente omesse)."""
    if not ids:
        return []
    engine = get_engine()
    stmt = text(
        'SELECT id, stagione, "Competizione", giornata FROM partite WHERE id IN :ids'
    ).bindparams(bindparam("ids", expanding=True))
    with engine.connect() as conn:
        rows = conn.execute(stmt, {"ids": ids}).mappings().all()
    return [dict(r) for r in rows]


def elimina_partite_competizione(stagione: int, competizione: str) -> int:
    """Elimina tutte le partite di una competizione per una stagione
    (usato per invalidare SuperCup/Cup of 10 quando cambia un risultato
    a monte). Ritorna il numero di righe eliminate."""
    engine = get_engine()
    with engine.begin() as conn:
        res = conn.execute(
            text('DELETE FROM partite WHERE stagione = :s AND "Competizione" = :c'),
            {"s": stagione, "c": competizione},
        )
    return res.rowcount


def partite_giornata(stagione: int, competizione: str, giornata: str) -> list[dict]:
    """Tutte le partite di una giornata/competizione/stagione (per ordine)."""
    engine = get_engine()
    stmt = text(
        'SELECT id, ordine, squadra_casa, squadra_trasferta, risultato, campo '
        'FROM partite '
        'WHERE stagione = :s AND "Competizione" = :c AND giornata = :g'
    )
    with engine.connect() as conn:
        rows = conn.execute(stmt, {"s": stagione, "c": competizione, "g": giornata}).mappings().all()
    return [dict(r) for r in rows]


def sostituisci_squadra_partita(partita_id: int, vecchia: str, nuova: str) -> bool:
    """In una partita, sostituisce `vecchia` con `nuova` (in squadra_casa o
    squadra_trasferta, qualunque sia) e azzera il risultato. Aggiorna anche
    `campo` se coincideva col nome della vecchia squadra (partite non neutre).
    True se ha modificato una riga."""
    engine = get_engine()
    with engine.begin() as conn:
        _ensure_origine(conn)
        res = conn.execute(
            text(
                "UPDATE partite SET "
                "  squadra_casa = CASE WHEN squadra_casa = :vecchia THEN :nuova ELSE squadra_casa END, "
                "  squadra_trasferta = CASE WHEN squadra_trasferta = :vecchia THEN :nuova ELSE squadra_trasferta END, "
                "  campo = CASE WHEN campo = :vecchia THEN :nuova ELSE campo END, "
                "  risultato = '', "
                "  origine = 'manuale' "   # risultato azzerato: torna slot del calendario
                "WHERE id = :id"
            ),
            {"vecchia": vecchia, "nuova": nuova, "id": partita_id},
        )
    return res.rowcount > 0


# ── Persistenza dei template di sorteggio usati per stagione ────────────────
# Crea la tabella a runtime (CREATE TABLE IF NOT EXISTS), così funziona anche su
# volumi DB già inizializzati senza ri-eseguire le migrazioni.

def _ensure_generazione_table(conn) -> None:
    conn.execute(text(
        "CREATE TABLE IF NOT EXISTS stagioni_generate ("
        "  stagione     INTEGER PRIMARY KEY,"
        "  template_idx INTEGER NOT NULL"
        ")"
    ))


def template_recenti(limit: int = 5) -> list[int]:
    """Indici dei template usati nelle ultime `limit` stagioni generate,
    ordinati dalla più vecchia alla più recente."""
    engine = get_engine()
    with engine.begin() as conn:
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
    engine = get_engine()
    with engine.begin() as conn:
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
    engine = get_engine()
    with engine.begin() as conn:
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
    PrimaryKeyConstraint("squadra_id", "stagione"),
    CheckConstraint("centrocampo >= -1 AND centrocampo <= 1", name="ck_forze_centrocampo"),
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

# Serve solo a risolvere la chiave esterna: la tabella la crea _ensure_squadre_table.
Table("squadre", _meta_simulatore,
      Column("id", Integer, primary_key=True, autoincrement=False),
      Column("nome", Text, nullable=False, unique=True))

_NON_TOCCARE = object()


def _ensure_forze_tables(conn) -> None:
    from src.squadre import RegistroSquadre
    _ensure_squadre_table(conn)
    _seed_squadre(conn, RegistroSquadre.da_file())
    _meta_simulatore.create_all(conn, tables=[stime_modello, forze_squadra, stima_corrente], checkfirst=True)
    # Database con stime ma senza puntatore (prima della migration 005): la
    # corrente è quella i cui valori stanno in forze_squadra.
    if conn.execute(text("SELECT COUNT(*) FROM stima_corrente")).scalar() == 0:
        sid = conn.execute(text("SELECT MAX(stima_id) FROM forze_squadra")).scalar()
        if sid is not None:
            _imposta_corrente(conn, int(sid))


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
        "  f.se_att, f.se_dif, f.se_forza, f.se_salto_forza, f.centrocampo "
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
    with get_engine().begin() as conn:
        return _salva_stima(conn, record, righe, note, corrente)


def attiva_stima(stima_id: int, righe: list[dict]) -> None:
    with get_engine().begin() as conn:
        _attiva_stima(conn, stima_id, righe)


def stima_corrente_id() -> int | None:
    with get_engine().begin() as conn:
        return _stima_corrente_id(conn)


def leggi_forze(stagione: int | None = None) -> list[dict]:
    with get_engine().begin() as conn:
        return _leggi_forze(conn, stagione)


def imposta_manuale(squadra_id: int, stagione: int, att=_NON_TOCCARE, dif=_NON_TOCCARE) -> bool:
    with get_engine().begin() as conn:
        return _imposta_manuale(conn, squadra_id, stagione, att, dif)


def imposta_centrocampo(squadra_id: int, valore: float) -> int:
    with get_engine().begin() as conn:
        return _imposta_centrocampo(conn, squadra_id, valore)


def leggi_stima(stima_id: int | None = None) -> dict | None:
    with get_engine().begin() as conn:
        return _leggi_stima(conn, stima_id)
