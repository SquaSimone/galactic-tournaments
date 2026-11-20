-- 010: stagioni sotto test (pre-registrazione). Idempotente; l'app crea la
-- stessa tabella a runtime (db._ensure_forze_tables).
--
-- Mentre una stagione è sotto test, forze, estrazioni e previsioni di quella
-- stagione e delle successive non si vedono né si modificano (403). Registro:
-- una riga per attivazione, mai cancellata; si chiude con la data di
-- disattivazione e il report di valutazione. Al più una attiva.

CREATE TABLE IF NOT EXISTS stagioni_sotto_test (
    id           SERIAL PRIMARY KEY,
    stagione     INTEGER NOT NULL,
    attivata     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    nota         TEXT,
    disattivata  TIMESTAMPTZ,
    valutazione  TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_stagioni_sotto_test_attiva
    ON stagioni_sotto_test ((disattivata IS NULL)) WHERE disattivata IS NULL;

-- Registro: niente cancellazioni; una riga si aggiorna solo per chiuderla.
CREATE OR REPLACE FUNCTION stagioni_sotto_test_registro() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND OLD.disattivata IS NULL AND NEW.disattivata IS NOT NULL
     AND NEW.id = OLD.id AND NEW.stagione = OLD.stagione AND NEW.attivata = OLD.attivata
     AND NEW.nota IS NOT DISTINCT FROM OLD.nota AND NEW.valutazione IS NOT NULL THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'stagioni_sotto_test è un registro: le righe non si cancellano né si riscrivono';
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS tr_stagioni_sotto_test_registro ON stagioni_sotto_test;
CREATE TRIGGER tr_stagioni_sotto_test_registro BEFORE UPDATE OR DELETE ON stagioni_sotto_test
  FOR EACH ROW EXECUTE FUNCTION stagioni_sotto_test_registro();
DROP TRIGGER IF EXISTS tr_stagioni_sotto_test_registro_truncate ON stagioni_sotto_test;
CREATE TRIGGER tr_stagioni_sotto_test_registro_truncate BEFORE TRUNCATE ON stagioni_sotto_test
  FOR EACH STATEMENT EXECUTE FUNCTION stagioni_sotto_test_registro();
