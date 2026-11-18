-- 008: deriva delle stagioni future e impostazioni del simulatore (spec 10.17).
-- Idempotente. L'app applica le stesse modifiche a runtime (db._ensure_forze_tables).

-- Registro delle estrazioni: seme e tentativo bastano a rifarle; mai cancellato.
CREATE TABLE IF NOT EXISTS estrazioni_deriva (
    id             SERIAL PRIMARY KEY,
    creata         TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    stagione       INTEGER NOT NULL,
    stagione_base  INTEGER NOT NULL,
    stima_id       INTEGER REFERENCES stime_modello (id),
    tentativo      INTEGER NOT NULL,
    seme           BIGINT NOT NULL,
    sigma          DOUBLE PRECISION NOT NULL,
    cursore        DOUBLE PRECISION NOT NULL,
    CONSTRAINT ck_estrazioni_tentativo CHECK (tentativo >= 0),
    CONSTRAINT ck_estrazioni_cursore CHECK (cursore >= 0 AND cursore <= 3)
);

-- Spostamento normale standard (il dado) per squadra e stagione futura.
ALTER TABLE forze_squadra ADD COLUMN IF NOT EXISTS z_att DOUBLE PRECISION;
ALTER TABLE forze_squadra ADD COLUMN IF NOT EXISTS z_dif DOUBLE PRECISION;
ALTER TABLE forze_squadra ADD COLUMN IF NOT EXISTS estrazione_id INTEGER REFERENCES estrazioni_deriva (id);

-- Estrazione in uso e cursori di deriva per stagione (0-3, neutro 1): forze e
-- livello dei gol (un dado per stagione, ritorno verso la media).
CREATE TABLE IF NOT EXISTS deriva_stagioni (
    stagione         INTEGER PRIMARY KEY,
    estrazione_id    INTEGER NOT NULL REFERENCES estrazioni_deriva (id),
    cursore          DOUBLE PRECISION NOT NULL,
    z_livello        DOUBLE PRECISION NOT NULL,
    cursore_livello  DOUBLE PRECISION NOT NULL,
    aggiornata       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_deriva_cursore CHECK (cursore >= 0 AND cursore <= 3),
    CONSTRAINT ck_deriva_cursore_livello CHECK (cursore_livello >= 0 AND cursore_livello <= 3)
);

-- Cursori della distribuzione in uso (una riga).
CREATE TABLE IF NOT EXISTS impostazioni_simulatore (
    id          INTEGER PRIMARY KEY,
    cursori     TEXT NOT NULL,
    aggiornate  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_impostazioni_unica CHECK (id = 1)
);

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
