-- 007: registro delle simulazioni, tentativi e provenienza delle partite (spec 10.16).
-- Idempotente. L'app applica le stesse modifiche a runtime (db._ensure_registro).

CREATE TABLE IF NOT EXISTS simulazioni (
    id          SERIAL PRIMARY KEY,
    creata      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    operazione  TEXT NOT NULL,
    stima_id    INTEGER REFERENCES stime_modello (id),
    cursori     TEXT,
    seme        BIGINT,
    ambito      TEXT NOT NULL,
    esito       TEXT,
    CONSTRAINT ck_simulazioni_operazione CHECK (operazione IN (
        'simula_partita', 'simula_giornata', 'simula_stagione',
        'annulla_giornata', 'annulla_stagione', 'importazione'))
);

CREATE TABLE IF NOT EXISTS tentativi (
    chiave  TEXT PRIMARY KEY,
    ultimo  INTEGER NOT NULL,
    CONSTRAINT ck_tentativi_ultimo CHECK (ultimo >= 0)
);

-- Provenienza: le righe del motore (anche corrette) rimandano alla simulazione
-- che le ha prodotte; il tentativo entra nel seme dal numero 1 in poi.
ALTER TABLE partite ADD COLUMN IF NOT EXISTS simulazione_id INTEGER REFERENCES simulazioni (id);
ALTER TABLE partite ADD COLUMN IF NOT EXISTS tentativo INTEGER;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_partite_provenienza'
                 AND conrelid = 'partite'::regclass) THEN
    ALTER TABLE partite ADD CONSTRAINT ck_partite_provenienza
      CHECK (origine = 'manuale' OR simulazione_id IS NOT NULL);
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_partite_simulazione ON partite (simulazione_id);

-- Il registro non si cancella né si riscrive: si aggiorna solo l'esito.
CREATE OR REPLACE FUNCTION simulazioni_registro() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.id = OLD.id AND NEW.creata = OLD.creata
     AND NEW.operazione = OLD.operazione AND NEW.ambito = OLD.ambito
     AND NEW.stima_id IS NOT DISTINCT FROM OLD.stima_id
     AND NEW.cursori IS NOT DISTINCT FROM OLD.cursori
     AND NEW.seme IS NOT DISTINCT FROM OLD.seme THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'simulazioni è un registro: le righe non si cancellano né si riscrivono';
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS tr_simulazioni_registro ON simulazioni;
CREATE TRIGGER tr_simulazioni_registro BEFORE UPDATE OR DELETE ON simulazioni
  FOR EACH ROW EXECUTE FUNCTION simulazioni_registro();
DROP TRIGGER IF EXISTS tr_simulazioni_registro_truncate ON simulazioni;
CREATE TRIGGER tr_simulazioni_registro_truncate BEFORE TRUNCATE ON simulazioni
  FOR EACH STATEMENT EXECUTE FUNCTION simulazioni_registro();
