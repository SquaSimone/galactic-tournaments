-- 011: cursore del richiamo delle forze verso il centro, per stagione generata.
-- Idempotente; l'app aggiunge la stessa colonna a runtime (db._ensure_deriva).
--
-- La deriva delle stagioni generate diventa un AR(1) sugli assi forza e stile
-- (spec 10.17): ρ_effettivo = 1 − cursore_richiamo·(1 − ρ), con ρ = 0,9976.
-- 1 = neutro (ρ scelto), 0 = nessun richiamo (la passeggiata casuale di prima).

ALTER TABLE deriva_stagioni ADD COLUMN IF NOT EXISTS cursore_richiamo DOUBLE PRECISION NOT NULL DEFAULT 1;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'ck_deriva_cursore_richiamo' AND conrelid = 'deriva_stagioni'::regclass) THEN
    ALTER TABLE deriva_stagioni ADD CONSTRAINT ck_deriva_cursore_richiamo
      CHECK (cursore_richiamo >= 0 AND cursore_richiamo <= 1);
  END IF;
END $$;
