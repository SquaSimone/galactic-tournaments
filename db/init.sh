#!/bin/bash
set -e

# Inizializzazione di un volume Postgres nuovo: crea solo il database (lo fa
# l'immagine da POSTGRES_DB). Le migration NON si applicano qui: c'è una sola
# strada, `python -m src.migrazioni` (spec 10.20). Su un volume nuovo la esegue
# il servizio `migrazioni` del compose (`inizializza`: DB vuoto → applica e
# registra tutto), prima del backend. Questo container non ha Python.
echo "=== Galactic Tournaments: database creato, schema dal servizio 'migrazioni' ==="
