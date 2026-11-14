-- Simulatore, passo 2: stime del modello e forze per squadra e stagione.
-- Stessa struttura delle tabelle definite in backend/src/db.py, che l'app crea
-- comunque a runtime (le migrazioni girano solo su un volume nuovo).
-- Richiede la tabella squadre (003).

-- Una riga per ogni stima: provenienza completa (configurazione JSON con
-- penalità, s, rotture e scala effettiva, phi, versioni, impronta del
-- dataset), parametri e incertezza: fattore di Cholesky della covarianza di
-- Laplace sui parametri liberi (triangolare compatta, .npy), cioè l'oggetto
-- che serve per le estrazioni congiunte del backtest.
CREATE TABLE IF NOT EXISTS stime_modello (
    id                SERIAL PRIMARY KEY,
    creata            TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    modello           TEXT NOT NULL,
    configurazione    TEXT NOT NULL,
    versione_parser   TEXT NOT NULL,
    versione_modello  TEXT NOT NULL,
    phi               DOUBLE PRECISION,
    loglik            DOUBLE PRECISION,
    obiettivo         DOUBLE PRECISION,
    n_partite         INTEGER,
    impronta_dataset  TEXT,
    theta             BYTEA NOT NULL,
    u                 BYTEA NOT NULL,
    chol_u            BYTEA NOT NULL,
    note              TEXT
);

-- Valori stimati (aggiornati a ogni nuova stima) e valori manuali (mai toccati
-- da una stima). Il motore usa COALESCE(manuale, stimato). Centrocampo:
-- parametro d'autore, unico per squadra e replicato sulle stagioni; 0 = neutro.
CREATE TABLE IF NOT EXISTS forze_squadra (
    squadra_id      INTEGER NOT NULL REFERENCES squadre(id),
    stagione        INTEGER NOT NULL,
    stima_id        INTEGER REFERENCES stime_modello(id),
    att_stimato     DOUBLE PRECISION,
    dif_stimato     DOUBLE PRECISION,
    se_att          DOUBLE PRECISION,
    se_dif          DOUBLE PRECISION,
    se_forza        DOUBLE PRECISION,
    se_salto_forza  DOUBLE PRECISION,
    att_manuale     DOUBLE PRECISION,
    dif_manuale     DOUBLE PRECISION,
    centrocampo     DOUBLE PRECISION NOT NULL DEFAULT 0,
    aggiornato      TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (squadra_id, stagione),
    CONSTRAINT ck_forze_centrocampo CHECK (centrocampo >= -1 AND centrocampo <= 1)
);
