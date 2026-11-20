-- 009: stime protette dai congelamenti delle valutazioni pre-registrate.
-- Idempotente. Solo migration, nessuna creazione a runtime: la protezione si
-- applica di proposito, dopo un backup.
--
-- Una stima referenziata da un congelamento (docs/preregistrazione/) non si
-- cancella né si modifica: il report della valutazione deve restare
-- riproducibile indicando quella stima. Anche il registro dei congelamenti non
-- si cancella né si riscrive. Le stime non referenziate restano libere.

CREATE TABLE IF NOT EXISTS congelamenti (
    id              SERIAL PRIMARY KEY,
    creato          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    stima_id        INTEGER NOT NULL REFERENCES stime_modello (id),
    protocollo      TEXT NOT NULL,
    file            TEXT NOT NULL,          -- percorso nel repository
    file_sha256     TEXT NOT NULL,
    stima_impronta  TEXT NOT NULL,          -- valuta_preregistrata.impronta_stima
    CONSTRAINT uq_congelamenti_file UNIQUE (file)
);

CREATE OR REPLACE FUNCTION congelamenti_registro() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'congelamenti è un registro: le righe non si cancellano né si riscrivono';
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS tr_congelamenti_registro ON congelamenti;
CREATE TRIGGER tr_congelamenti_registro BEFORE UPDATE OR DELETE ON congelamenti
  FOR EACH ROW EXECUTE FUNCTION congelamenti_registro();
DROP TRIGGER IF EXISTS tr_congelamenti_registro_truncate ON congelamenti;
CREATE TRIGGER tr_congelamenti_registro_truncate BEFORE TRUNCATE ON congelamenti
  FOR EACH STATEMENT EXECUTE FUNCTION congelamenti_registro();

CREATE OR REPLACE FUNCTION stime_congelate_protette() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'TRUNCATE' THEN
    IF EXISTS (SELECT 1 FROM congelamenti) THEN
      RAISE EXCEPTION 'stime_modello contiene stime congelate: non si svuota';
    END IF;
    RETURN NULL;
  END IF;
  IF EXISTS (SELECT 1 FROM congelamenti c WHERE c.stima_id = OLD.id) THEN
    RAISE EXCEPTION USING MESSAGE = 'la stima ' || OLD.id
      || ' è referenziata da un congelamento: non si cancella né si modifica';
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS tr_stime_congelate ON stime_modello;
CREATE TRIGGER tr_stime_congelate BEFORE UPDATE OR DELETE ON stime_modello
  FOR EACH ROW EXECUTE FUNCTION stime_congelate_protette();
DROP TRIGGER IF EXISTS tr_stime_congelate_truncate ON stime_modello;
CREATE TRIGGER tr_stime_congelate_truncate BEFORE TRUNCATE ON stime_modello
  FOR EACH STATEMENT EXECUTE FUNCTION stime_congelate_protette();
