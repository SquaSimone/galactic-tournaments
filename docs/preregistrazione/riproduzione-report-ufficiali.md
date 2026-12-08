# Riproduzione dei report ufficiali di S13, S14 e S15

I report ufficiali sono quelli committati e non si rigenerano. Questo registro
dice con quale codice e con quale dump si riproducono.

## Perché serve il dump

`valuta_preregistrata` estrae i numeri casuali in blocco, nell'ordine delle
partite. I report ufficiali sono stati prodotti quando `carica_partite`
visitava le righe nell'ordine fisico di Postgres, che non è l'ordine per id e
cambia a ogni UPDATE. Dal commit che introduce l'ordine canonico (le righe si
visitano nell'ordine della chiave dell'impronta) la stima non dipende più
dall'ordine, ma la realizzazione Monte Carlo della valutazione sì. Per
riprodurre i report ufficiali servono quindi:

- il codice di prima dell'ordine canonico;
- l'ordine fisico delle righe di allora, conservato nel dump.

## Codice e dati

| | |
|---|---|
| Codice | commit `b8561cb` (ultimo commit prima dell'ordine canonico) |
| Dump | `galactic_tournaments-2026-12-07-riproduzione-report-s13-s15.dump` (`pg_dump -Fc`, 21.585.381 byte) |
| SHA-256 del dump | `4a4a19238dc6fe503f2fa8aeda94e7a5ef7fc431ec67de8feddff41fa121ca40` |

**Il dump non è nel repository.** Sta nella cartella `db-backup/` che si trova
accanto al repository, nella cartella superiore, non dentro. Chi ha solo il
repository non può riprodurre i report ufficiali: serve una copia di quel
file. Prima di usarla, verifica che nome, dimensione e SHA-256 siano quelli
della tabella (`sha256sum <file>`). Un dump con un altro SHA-256 non è lo
stesso, anche se contiene le stesse partite, perché l'ordine fisico delle righe
fa parte dei dati.

Il dump resta in `db-backup/` e non va cancellato. Dopo il ripristino, l'ordine
fisico delle partite di S13–S15 è identico a quello del DB vero al 07/12/2026
(md5 dei ctid `275d65ddeacea8a3c7f5b42b9d302812`). L'unica riga in posizione
diversa è della S1 (id 11826).

## Report

| Stagione | Report ufficiale | SHA-256 del report | Commit della valutazione | Congelamento (SHA-256) | Scarto massimo con `b8561cb` dal dump |
|---|---|---|---|---|---|
| S13 | `s13-valutazione.json` | `b25bc8d6ca1f239189650f0c4ad8c2ec44501c2ee1c28906fc446ae3304b04f6` | `6942c41` | `2b09d2a1b7124d464d4b3b6bd45b8a80f6946d491e29f3efeeab72b8c87fd2cb` | 7,1e-15 |
| S14 | `s14-valutazione.json` | `1d4606af23b07b06747124a511898dcbf6afb8bb2312bd00100f79a90985b646` | `af8e25d` | `c0a9eaec4f6d4f2771f35f1db645e74244f2e846a77db724d955ae4e56bbc352` | 3,6e-15 |
| S15 | `s15-valutazione.json` | `95cf8b1496c598ce60665ef00c8588895d4739cb4f4a6a64be7f1e7bdfc3c213` | `5cea2fa` | `1f290b2246ca30030e861c44f3f9769de9c5f83194a75fea96802fc01a12e0cc` | 0 (identico) |

Gli scarti di S13 e S14 sono arrotondamenti in virgola mobile su Σz² e sulla
soglia. Nessuna decisione cambia. `valuta_preregistrata.py` non è cambiato
dalla S15 (ultimo commit che lo tocca: `2910834`).

## Procedura

1. Ripristina il dump in un DB temporaneo, mai nel DB vero:
   `createdb <tmp>` e poi `pg_restore -d <tmp> <dump>`.
2. Fai il checkout del codice `b8561cb` in una cartella a parte, ad esempio
   con `git archive b8561cb`.
3. Non riordinare le righe e non fare UPDATE sul DB temporaneo: l'ordine fisico
   è parte dei dati.
4. Imposta `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1` e
   `MKL_NUM_THREADS=1`.
5. Con `DATABASE_URL` sul DB temporaneo, esegui dalla cartella `backend`:
   `python -m src.simulazione.valuta_preregistrata valuta --stagione <s> --file docs/preregistrazione/s<s>-congelamento.json --uscita <file>`.
6. Confronta il risultato con il report committato.
7. Elimina il DB temporaneo.

Con il codice attuale (ordine canonico) le stesse valutazioni danno una
realizzazione Monte Carlo diversa. Le differenze su S13 e S14 sono riportate in
`robustezza-s13-s14.json`, un controllo a posteriori.
