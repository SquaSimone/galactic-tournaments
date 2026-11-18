-- Simulatore: origine del risultato di ogni partita (spec 10.15). Prima
-- migration che modifica `partite` invece di aggiungere tabelle.
--
--   manuale            scritto a mano (import da Excel, correzioni, calendario
--                      generato dall'app con risultato ancora vuoto);
--   motore             generato dal motore di simulazione;
--   simulata_corretta  generato dal motore e poi corretto a mano: escluso dalla
--                      stima come le simulate, perché le correzioni riguardano
--                      solo i risultati proposti dal modello che non piacciono.
--
-- La lettura per la stima filtra origine = 'manuale': senza il filtro una
-- ri-stima imparerebbe dai propri output. Le righe esistenti sono tutte scritte
-- a mano e vengono marcate esplicitamente; dopo il riempimento la colonna non
-- ha valore predefinito: ogni percorso di scrittura dichiara l'origine.
-- Stessa definizione dell'app (backend/src/db.py, _ensure_origine), che la
-- applica anche a runtime. Idempotente.

ALTER TABLE partite ADD COLUMN IF NOT EXISTS origine TEXT;

UPDATE partite SET origine = 'manuale' WHERE origine IS NULL;

ALTER TABLE partite ALTER COLUMN origine SET NOT NULL;
ALTER TABLE partite ALTER COLUMN origine DROP DEFAULT;

DO $$
BEGIN
    -- il nome di un vincolo è unico solo per tabella: si cerca su questa
    -- (partite dello schema corrente), non in tutto il database
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_partite_origine'
                   AND conrelid = 'partite'::regclass) THEN
        ALTER TABLE partite ADD CONSTRAINT ck_partite_origine
            CHECK (origine IN ('manuale', 'motore', 'simulata_corretta'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_partite_origine ON partite (origine);
