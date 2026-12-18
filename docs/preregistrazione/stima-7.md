# Stima 7 (18/12/2026): log del salvataggio

**Da non leggere per l'autore prima di aver finito la S16.** Stima 7: S1–S15, stessa specifica della stima 6 (`dinamico-2`), salvata e resa corrente. Backup prima del salvataggio: db-backup/galactic_tournaments-2026-12-18-prima-della-stima-7.dump (SHA-256 `16cbb003a42fc374825269fee2d1fd12a8092f97298c4b9f10f01a18e1cf3b3b`).

```
partite valide: 8888, scartate: 0
stima in 28.6s: iterazioni 12, gradiente max 6.2e-09, phi 0.725, scala 0.03, scale effettive {5: 0.09}, tetto rotazione 0.349, gdl 192.5
distribuzione in 298.4s: h 2.0, bersaglio S16, stagioni effettive 5.78, giri 3, r supplementari 0.516, kappa_tie 0.308
  gamma_2_casa     -0.235
  gamma_3_casa     -0.687
  gamma_4_casa     -1.178
  gamma_5_casa     -2.255
  gamma_2_trasf    -0.394
  gamma_3_trasf    -0.700
  gamma_4_trasf    -1.450
  gamma_5_trasf    -2.279
  psi_|1|          +0.067
  psi_+2           +0.348
  psi_+3           +0.235
  psi_>=+4         -0.476
  psi_-2           +0.588
  psi_-3           +0.176
  psi_<=-4         -0.968
  eta_eliminazioni +0.318
frequenze previste sul calendario della S15 (624 partite), con errore standard:
  vittoria casa            317.8 (2.8)
  pareggio                 115.3 (3.9)
  vittoria trasferta       190.9 (2.6)
  0-0                       10.5 (0.8)
  1-0                       28.9 (1.5)
  2-0                       46.1 (2.1)
  3-1                       53.3 (2.5)
  3-2                       23.4 (1.4)
  scarto 1                 203.0 (4.8)
  scarto 2                 195.6 (4.9)
  scarto >= 5                8.9 (0.6)
  squadra con >= 7 gol       1.9 (0.2)
  fedeltà 1             : supplementari 25.1, rigori 8.2 su 110 partite a eliminazione (osservati 21 e 7)
  tutto Poisson, η = 0  : supplementari 21.5, rigori 7.0 su 110 partite a eliminazione (osservati 21 e 7)
  fedeltà 1 con η = 0   : supplementari 20.0, rigori 6.6 su 110 partite a eliminazione (osservati 21 e 7)
media rispetto alla stima corrente 6: stessa impronta False, configurazione diversa in ['rotazione', 'stagioni'], max |Δθ| None, max |ΔL| None, Δφ +3.61e-03
salvata come stima 7 (corrente): 15 stagioni x 36 squadre
```
