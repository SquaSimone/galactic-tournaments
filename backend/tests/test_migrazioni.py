"""Migration solo esplicite: l'avvio e le richieste non applicano DDL;
src.migrazioni costruisce un DB nuovo e registra ciò che applica."""
import hashlib
import os
import shutil
import time
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

import src.db as db
from src import migrazioni as M


def _sqlite_con_solo_partite():
    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with eng.begin() as c:
        c.execute(text("CREATE TABLE partite (id INTEGER PRIMARY KEY AUTOINCREMENT, stagione INTEGER NOT NULL, "
                       "giornata TEXT NOT NULL, squadra_casa TEXT NOT NULL, risultato TEXT NOT NULL, "
                       "squadra_trasferta TEXT NOT NULL, tipo TEXT, ordine INTEGER DEFAULT 0, "
                       "\"Competizione\" TEXT, campo TEXT)"))
    return eng


def _schema(eng):
    with eng.connect() as c:
        return sorted(tuple(r) for r in c.execute(text("SELECT type, name, sql FROM sqlite_master")))


def test_l_app_non_applica_migration(monkeypatch):
    """Con lo schema incompleto ogni accesso si ferma con SchemaNonAggiornato e
    il comando da eseguire; lo schema resta esattamente com'era. Vale anche per
    l'avvio dell'app (eventi di startup e prime richieste)."""
    monkeypatch.setattr(db, "CREA_SCHEMA_RUNTIME", False)
    eng = _sqlite_con_solo_partite()
    monkeypatch.setattr(db, "_engine", eng)
    prima = _schema(eng)
    for f, a in ((db.leggi_partite, (1,)), (db.leggi_stima, ()),
                 (db.leggi_deriva, ()), (db.sincronizza_squadre, ()), (db.template_recenti, ())):
        with pytest.raises(db.SchemaNonAggiornato, match="src.migrazioni applica"):
            f(*a)
    with pytest.raises(db.SchemaNonAggiornato):
        with db.transazione():
            pass
    import src.main as main
    try:
        from fastapi.testclient import TestClient
    except Exception:                                                   # httpx assente
        TestClient = None
    if TestClient is not None:
        with TestClient(main.app, raise_server_exceptions=False) as client:   # startup
            assert client.get("/api/health").status_code == 200
            assert client.get("/api/stagioni").status_code == 500
    assert _schema(eng) == prima


def test_lo_schema_completo_passa_la_verifica(mondo, monkeypatch):
    with mondo.connect() as c:
        db._ensure_generazione_table(c)                                 # nel DB di prova si crea al primo uso
        c.commit()
        assert db.mancanze_schema(c) == ["tabella congelamenti"]       # 009 è solo Postgres
        c.execute(text("CREATE TABLE congelamenti (id INTEGER, stima_id INTEGER, protocollo TEXT, file TEXT, "
                       "file_sha256 TEXT, stima_impronta TEXT)"))
        c.commit()
    monkeypatch.setattr(db, "CREA_SCHEMA_RUNTIME", False)
    assert db.stagioni_presenti()


def test_backup_obbligatorio(tmp_path):
    with pytest.raises(M.MigrazioneNonPossibile, match="serve --backup"):
        M.controlla_backup(None)
    with pytest.raises(M.MigrazioneNonPossibile, match="inesistente o vuoto"):
        M.controlla_backup(tmp_path / "manca.dump")
    vuoto = tmp_path / "vuoto.dump"; vuoto.write_bytes(b"")
    with pytest.raises(M.MigrazioneNonPossibile, match="inesistente o vuoto"):
        M.controlla_backup(vuoto)
    vecchio = tmp_path / "vecchio.dump"; vecchio.write_bytes(b"x")
    os.utime(vecchio, (time.time() - 30 * 3600,) * 2)
    with pytest.raises(M.MigrazioneNonPossibile, match="ore fa"):
        M.controlla_backup(vecchio)
    nuovo = tmp_path / "nuovo.dump"; nuovo.write_bytes(b"x")
    M.controlla_backup(nuovo)


def test_le_migration_sono_quelle_del_repo():
    nomi = [p.name for p in M.file_migrazioni()]
    assert nomi[0].startswith("001_") and nomi[-1] == "012_autore_cieco.sql" and len(nomi) == 12


@pytest.mark.skipif(os.getenv("SIM_TEST_PG") != "1", reason="richiede Postgres (SIM_TEST_PG=1)")
def test_un_db_nuovo_si_costruisce_con_il_comando(tmp_path):
    """Schema temporaneo vuoto: `applica` esegue 001–012, le registra, e lo
    schema risulta completo; una seconda esecuzione non fa niente; un file
    registrato e poi cambiato viene rifiutato. Lo schema si cancella alla fine."""
    nome = f"mig_{uuid.uuid4().hex[:8]}"
    base = create_engine(os.environ["DATABASE_URL"])
    with base.begin() as c:
        c.execute(text(f"CREATE SCHEMA {nome}"))
    eng = create_engine(os.environ["DATABASE_URL"], connect_args={"options": f"-csearch_path={nome}"})
    try:
        fatte = M.applica(eng)
        assert fatte == [p.name for p in M.file_migrazioni()]
        with eng.connect() as c:
            assert db.mancanze_schema(c) == []
        assert all(v["registrata"] and not v["modificata_dopo"] for v in M.stato_engine(eng))
        assert M.applica(eng) == []
        copia = tmp_path / "migrazioni"
        shutil.copytree(M.CARTELLA, copia)
        f = copia / "011_richiamo_forze.sql"
        f.write_text(f.read_text(encoding="utf-8") + "\n-- cambiata\n", encoding="utf-8")
        with pytest.raises(M.MigrazioneNonPossibile, match="non si riscrive"):
            M.applica(eng, copia)
    finally:
        eng.dispose()
        with base.begin() as c:
            c.execute(text(f"DROP SCHEMA {nome} CASCADE"))
        base.dispose()


@pytest.mark.skipif(os.getenv("SIM_TEST_LIVE") != "1", reason="richiede il DB vero (SIM_TEST_LIVE=1)")
def test_il_db_vero_ha_lo_schema_completo():
    """Sola lettura: tutte le tabelle e colonne di 001–012 ci sono."""
    eng = create_engine(os.environ["DATABASE_URL"])
    with eng.connect() as c:
        assert db.mancanze_schema(c) == []
    eng.dispose()


@pytest.mark.skipif(os.getenv("SIM_TEST_PG") != "1", reason="richiede Postgres (SIM_TEST_PG=1)")
def test_inizializza_volume_nuovo_e_db_esistente():
    """`inizializza`: schema vuoto → applica e registra tutto, senza backup;
    seconda volta → niente; DB con dati e migration in sospeso → si ferma."""
    nome = f"ini_{uuid.uuid4().hex[:8]}"
    base = create_engine(os.environ["DATABASE_URL"])
    with base.begin() as c:
        c.execute(text(f"CREATE SCHEMA {nome}"))
    eng = create_engine(os.environ["DATABASE_URL"], connect_args={"options": f"-csearch_path={nome}"})
    try:
        assert "DB vuoto" in M.inizializza(eng)
        with eng.connect() as c:
            assert db.mancanze_schema(c) == []
        assert all(v["registrata"] for v in M.stato_engine(eng))
        assert "niente da fare" in M.inizializza(eng)
        with eng.begin() as c:                                       # una migration "in sospeso"
            c.execute(text("DELETE FROM migrazioni_applicate WHERE nome = '011_richiamo_forze.sql'"))
        with pytest.raises(M.MigrazioneNonPossibile, match="applica --backup"):
            M.inizializza(eng)
    finally:
        eng.dispose()
        with base.begin() as c:
            c.execute(text(f"DROP SCHEMA {nome} CASCADE"))
        base.dispose()


def test_impronta_indipendente_dal_fine_riga(tmp_path):
    """Lo stesso testo in LF e in CRLF ha la stessa impronta e vale contro una
    registrazione fatta con l'una o l'altra; un cambiamento vero no."""
    lf, crlf = tmp_path / "lf.sql", tmp_path / "crlf.sql"
    testo = b"-- prova\nALTER TABLE t ADD COLUMN IF NOT EXISTS c INTEGER;\n"
    lf.write_bytes(testo)
    crlf.write_bytes(testo.replace(b"\n", b"\r\n"))
    assert M._sha(lf) == M._sha(crlf) == hashlib.sha256(testo).hexdigest()
    registrata_crlf = hashlib.sha256(crlf.read_bytes()).hexdigest()           # come la 008
    assert registrata_crlf in M._impronte_valide(lf) and M._sha(lf) in M._impronte_valide(crlf)
    cambiato = tmp_path / "cambiato.sql"
    cambiato.write_bytes(testo.replace(b"INTEGER", b"TEXT"))
    assert not ({M._sha(lf), registrata_crlf} & M._impronte_valide(cambiato))


@pytest.mark.skipif(os.getenv("SIM_TEST_PG") != "1", reason="richiede Postgres (SIM_TEST_PG=1)")
def test_checkout_che_riscrive_i_fine_riga(tmp_path):
    """Schema temporaneo: migration applicate da file LF (e una registrata con
    i byte CRLF, come la 008 vera); riscritte tutte in CRLF restano invariate e
    `applica` non fa niente; tornate in LF idem; un cambiamento vero si rifiuta."""
    nome = f"eol_{uuid.uuid4().hex[:8]}"
    base = create_engine(os.environ["DATABASE_URL"])
    with base.begin() as c:
        c.execute(text(f"CREATE SCHEMA {nome}"))
    eng = create_engine(os.environ["DATABASE_URL"], connect_args={"options": f"-csearch_path={nome}"})
    copia = tmp_path / "migrazioni"
    shutil.copytree(M.CARTELLA, copia)
    try:
        M.applica(eng, copia)
        otto = copia / "008_deriva.sql"
        with eng.begin() as c:                                        # registrazione vecchia, byte CRLF
            c.execute(text("UPDATE migrazioni_applicate SET sha256 = :s WHERE nome = '008_deriva.sql'"),
                      {"s": hashlib.sha256(otto.read_bytes().replace(b"\r\n", b"\n")
                                           .replace(b"\n", b"\r\n")).hexdigest()})
        for converti in (lambda b: b.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"),   # checkout CRLF
                         lambda b: b.replace(b"\r\n", b"\n")):                          # e di nuovo LF
            for f in copia.glob("*.sql"):
                f.write_bytes(converti(f.read_bytes()))
            assert all(v["registrata"] and not v["modificata_dopo"] for v in M.stato_engine(eng, copia))
            assert M.applica(eng, copia) == []
            assert "niente da fare" in M.inizializza(eng, copia)
        f = copia / "012_autore_cieco.sql"
        f.write_bytes(f.read_bytes() + b"-- cambiata\n")
        with pytest.raises(M.MigrazioneNonPossibile, match="non si riscrive"):
            M.applica(eng, copia)
    finally:
        eng.dispose()
        with base.begin() as c:
            c.execute(text(f"DROP SCHEMA {nome} CASCADE"))
        base.dispose()
