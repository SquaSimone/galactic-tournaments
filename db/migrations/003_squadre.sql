-- Registro squadre con id stabili (prerequisito di forze_squadra, simulatore).
-- Gli id non cambiano mai: per rinominare una squadra si aggiorna solo `nome`.
-- La tabella viene popolata a runtime da backend/src/squadre.json, che è la
-- fonte unica dell'elenco (vedi db.py, sincronizza_squadre).
-- NB: come per 002, l'app crea comunque la tabella a runtime, perché le
-- migrazioni girano solo su un volume nuovo.

CREATE TABLE IF NOT EXISTS squadre (
    id    INTEGER PRIMARY KEY,
    nome  TEXT NOT NULL UNIQUE
);
