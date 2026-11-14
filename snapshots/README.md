# Snapshot dei dati

Fotografie del DB di produzione in formato di export dell'app, committate solo
quando servono a ricostruire esattamente una stima importante. Non si crea uno
snapshot a ogni stima: ogni stima registra comunque l'impronta del dataset
(`stime_modello.impronta_dataset`).

| File | Impronta (sha256) | Righe | Stima |
|---|---|---|---|
| `snapshot-2026-11-14.json` | `86aae77307eb9a3f8a9d5dde04f91dd21f26eb319ffd89e3b2ffdef334cf1475` | 7082 | stima 1 (prima stima salvata, commit 965b662) |

Diverso dal campione congelato `sample-data/sample-all-seasons.json`, che è la
fixture dei test (spec, sezione 10.8).
