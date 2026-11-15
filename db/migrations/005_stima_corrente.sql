-- Simulatore: puntatore alla stima corrente (quella che motore e pagine leggono).
-- Stessa struttura della tabella definita in backend/src/db.py, che l'app crea
-- comunque a runtime. Richiede 004.
--
-- stime_modello è append-only; i valori stimati in forze_squadra sono sempre
-- quelli della stima corrente, e forze_squadra.stima_id lo dichiara riga per
-- riga. Salvare una stima la rende corrente (salvo --non-corrente).

CREATE TABLE IF NOT EXISTS stima_corrente (
    id         INTEGER PRIMARY KEY,
    stima_id   INTEGER NOT NULL REFERENCES stime_modello(id),
    impostata  TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_stima_corrente_unica CHECK (id = 1)
);

-- Database già in uso: la corrente è quella i cui valori stanno in forze_squadra.
INSERT INTO stima_corrente (id, stima_id)
SELECT 1, MAX(stima_id) FROM forze_squadra HAVING MAX(stima_id) IS NOT NULL
ON CONFLICT (id) DO NOTHING;
