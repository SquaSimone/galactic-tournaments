# Deriva o salto? Analisi di sola lettura dopo la S14 (29/11/2026)

**Da non leggere per l'autore prima di aver finito la S15** (protocollo,
sezione 8): contiene gli scarti per punteggio, stagione per stagione.

## Criterio, fissato prima di guardare i dati (28/11/2026)

Per ogni stagione T da S9 a S14: modello stimato sulle sole stagioni < T con il
metodo attuale (media dinamica; forma, η e supplementari con pesi h = 2 e
bersaglio T); medie di T dalle forze di T−1; partite di T con il 90' noto.

- D1 = osservati − attesi delle vittorie con un gol di scarto (1-0 e 2-1, senza
  ordine casa/trasferta); D2 = lo stesso con due gol di scarto (2-0 e 3-1).
- Contrasto C = D2 − D1, z_C = C / sd(C), con la varianza multinomiale per
  partita.
- **Deriva** se z_C > 0 in almeno 3 delle 4 stagioni S11–S14 e la pendenza ai
  minimi quadrati di z_C su S9–S13 (senza la S14) è positiva.
- **Salto** se z_C(S14) > 2 e z_C ≤ 1 in tutte le stagioni S9–S13.
- Altrimenti **indeterminato**. Salto e indeterminato: nessuna modifica.

## Esito: indeterminato. Nessuna modifica al modello.

| Stagione | D1 | D2 | z_C |
|---|---|---|---|
| S9 | +11,9 | +7,7 | −0,24 |
| S10 | +21,9 | −0,3 | −1,32 |
| S11 | +26,7 | +0,3 | −1,53 |
| S12 | −6,1 | −5,6 | +0,03 |
| S13 | +5,2 | +0,4 | −0,27 |
| S14 | −5,8 | +25,3 | +1,82 |

- Deriva: no. z_C positivo in 2 stagioni su 4 (S12, S14); la pendenza su
  S9–S13 è positiva (+0,13 per stagione) solo perché S10–S11 partono da valori
  negativi, cioè da un eccesso di vittorie di misura, non di due gol.
- Salto: no per il criterio, perché z_C della S14 è 1,82, sotto 2. Di fatto la
  S14 è l'unica stagione con z_C sopra 1 e con lo scarto concentrato sui due
  gol: il quadro somiglia più a un salto che a una tendenza, ma il criterio
  fissato dice indeterminato.

## Dettaglio per classe (osservati, attesi, z; senza ordine casa/trasferta)

| Stagione | 1-0 | 2-0 | 1-1 | 2-1 | 3-1 | pareggi |
|---|---|---|---|---|---|---|
| S9 | 38 / 47,5 (−1,44) | 79 / 75,1 (+0,49) | 54 / 61,2 (−0,97) | 101 / 79,7 (+2,58) | 90 / 86,2 (+0,45) | 106 / 126,2 (−2,06) |
| S10 | 52 / 45,3 (+1,04) | 79 / 70,0 (+1,14) | 58 / 56,0 (+0,28) | 98 / 82,8 (+1,82) | 81 / 90,2 (−1,05) | 120 / 119,4 (+0,06) |
| S11 | 66 / 53,6 (+1,79) | 80 / 75,2 (+0,59) | 59 / 59,8 (−0,11) | 100 / 85,7 (+1,68) | 79 / 83,4 (−0,53) | 110 / 120,3 (−1,07) |
| S12 | 63 / 67,6 (−0,59) | 80 / 82,4 (−0,29) | 59 / 66,6 (−1,00) | 88 / 89,5 (−0,18) | 74 / 77,1 (−0,39) | 115 / 124,4 (−0,96) |
| S13 | 42 / 59,4 (−2,40) | 74 / 75,4 (−0,17) | 60 / 62,0 (−0,27) | 112 / 89,4 (+2,61) | 81 / 79,2 (+0,22) | 107 / 119,1 (−1,26) |
| S14 | 32 / 50,8 (−2,78) | 87 / 68,0 (+2,46) | 45 / 56,7 (−1,64) | 104 / 91,0 (+1,49) | 90 / 83,7 (+0,75) | 95 / 112,9 (−1,90) |

Forma condizionata al totale (Σz² sulle classi del test principale; p da 4000
repliche condizionate al totale di ogni partita):

| Stagione | Σz² | p | 2-0 | 2-1 | 3-1 | 1-1 | 2-2 |
|---|---|---|---|---|---|---|---|
| S9 | 6,12 | 0,30 | +4,9 | +4,5 | +9,9 | −4,9 | −4,0 |
| S10 | 5,57 | 0,33 | +3,5 | +10,8 | +4,8 | −3,5 | −0,1 |
| S11 | 4,43 | 0,44 | +1,5 | +5,8 | +5,3 | −1,5 | −6,8 |
| S12 | 0,88 | 0,93 | +2,6 | +2,2 | −2,5 | −2,6 | +1,1 |
| S13 | 11,19 | 0,08 | +1,1 | +16,9 | +5,2 | −1,1 | −3,6 |
| S14 | 17,84 | 0,012 | +15,0 | +5,5 | +8,7 | −15,0 | −1,2 |

## Note

- La S14 fuori campione riproduce la valutazione ufficiale (Σz² 17,8 contro
  18,8, p 0,012): le differenze vengono dalle medie (forze di T−1 invece della
  predittiva) e dalla soglia (qui p da repliche condizionate).
- Due regolarità, osservate a posteriori e quindi solo ipotesi: i pareggi sono
  sotto il previsto in 5 stagioni su 6, e 2-1 sopra in 5 su 6. Il modello pesa
  le stagioni recenti (h = 2) ma resta indietro di una stagione su un difetto
  che si ripete. Non decidono nulla: se si vuole intervenire, serve un
  protocollo pre-registrato sulla S15.
- Calcolo interrotto dopo la S11 e ripreso: le stagioni già finite sono state
  recuperate dal log; dalla S12 il p della forma usa un seme per stagione.
  Il criterio non dipende dal p.
- Script: scratchpad `deriva_o_salto.py` (non versionato), sola lettura sul DB.
