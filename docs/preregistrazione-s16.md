# Valutazione pre-registrata della stagione 16

Protocollo `preregistrazione-s16-1`. Quarta applicazione dopo S13, S14 e S15
(`docs/preregistrazione-s13.md`, `docs/preregistrazione-s15.md`). Dove questo
documento non dice altro, definizioni e metriche sono quelle del protocollo
della S13, con la deriva della predittiva introdotta nella S15
(`servizio.passo_assi`).

**Questo documento è leggibile dall'autore.** Contiene ipotesi, regole,
metriche, procedura e soglie astratte. Ogni numero che descrive punteggi o gol
attesi (mediane, soglie in numeri, frequenze attese, potenza) sta
nell'allegato sigillato, citato solo per hash.

## 1. Che cosa cambia rispetto alla S15

- **Una prova di conferma.** Il test principale non è più la forma
  condizionata al totale, ma un'ipotesi con una direzione fissata: **meno
  pareggi al 90' di quanti ne preveda il modello** (sezione 3).
- **Una sola popolazione:** tutte le partite della S16 con il 90' noto,
  Galactic Silver Cup compresa, per il test principale e per le metriche di
  controllo. Senza Silver Cup solo un'analisi secondaria, dichiarata qui.
- **Stima 7:** stessa specifica della stima 6 (`dinamico-2`, metodo attuale),
  con i dati aggiornati alle stagioni S1–S15. Nessuna modifica al modello. La
  stima si fa dopo il commit di questo protocollo e prima di ogni calendario
  della S16.
- **Due commit prima dei dati,** per non ripetere la deviazione della S15
  (congelamento committato dopo i dati, sezione 9 di quel protocollo):
  1. prima del calendario: questo protocollo, ipotesi, regole e codice della
     valutazione;
  2. dopo il calendario e prima del primo risultato: congelamento della
     predittiva, registro, allegato definitivo. Commit e push del congelamento
     sono autorizzati fin d'ora, senza un OK separato.

## 2. Origine dell'ipotesi

L'ipotesi viene dai dati. Nell'analisi deriva o salto (S9–S14) i pareggi al
90' erano sotto il previsto in 5 stagioni su 6; è stata sigillata come H1 per
la S15 e lì non è stata confermata (109 pareggi contro una soglia inferiore di
101, p 0,21), ma l'osservato è rimasto sotto la mediana attesa. La S16 è una
**prova di conferma**: l'ipotesi, la direzione e la regola sono fissate prima
della stima 7 e del calendario, e una sola stagione decide.

La regolarità del 2-1 (H2 della S15, non confermata) non viene ritestata:
resta un'analisi secondaria descrittiva (sezione 5). Anche nel fallimento
della S14 sulla forma lo scarto stava altrove: 2-0 +14,9 e 1-1 −14,9
(circa 2,8 deviazioni standard ciascuno), 2-1 +5,8 (circa 1,1).

## 3. Test principale: meno pareggi al 90'

- **Partite:** tutte quelle della S16 scritte a mano con il 90' noto,
  Silver Cup compresa. Il pareggio al 90' (x = y sul punteggio al 90') è
  definito anche nelle partite andate ai supplementari.
- **Statistica:** N = numero di pareggi al 90'.
- **Predittiva:** quella congelata della S16 (stima 7, base S15, almeno 1000
  estrazioni dei parametri, deriva e livello, 2 stagioni simulate per
  estrazione), sul calendario vero e completo della S16 alla valutazione.
- **Test unilaterale**, nella direzione fissata: p = frazione delle stagioni
  simulate con un numero di pareggi minore o uguale all'osservato.
- **Ipotesi confermata se p < 0,05.** Le soglie sono quantili empirici della
  predittiva, mai approssimazioni normali.
- Valore che decide: si calcola alla valutazione, dalla predittiva congelata
  sul calendario vero. Nell'allegato sigillato ci sono la versione provvisoria
  (calendario della S15) e quella al congelamento (calendario iniziale della
  S16, con i turni mancanti presi dalla S15), insieme alla potenza.
- **Potenza:** stimata sul calendario al congelamento contro alternative con
  meno pareggi, definite nell'allegato sigillato prima del calendario.

## 4. Metriche di controllo

Le stesse della S15 (sezione 3 di quel protocollo), sulla stessa popolazione
del test principale (Silver Cup compresa). Non sono il test principale:
controllano che il modello nel suo insieme regga.

| Metrica | Fallimento |
|---|---|
| Gol a partita al 90' | fuori dall'intervallo predittivo al 95% |
| Forma condizionata al totale | Σz² sulle classi attive oltre il 95° percentile della sua distribuzione simulata |
| Log-score contro A (senza deriva) e contro B (sola media di lega) | sotto il 2,5° percentile della predittiva |
| DSS contro A e contro B | sotto il 2,5° percentile della predittiva |
| Tabella dei punteggi | descrittiva, non decide |
| Rotazione, supplementari, rigori | controlli di massima, non decidono |

## 5. Analisi secondarie (dichiarate prima, non decidono)

- **Pareggi senza Silver Cup:** lo stesso test della sezione 3 sulle partite
  delle competizioni di S13 e S14 (Silver Cup esclusa), per il confronto con
  il controllo indicativo della S15.
- **Forma condizionata al totale senza Silver Cup:** la stessa statistica
  (Σz², soglia al 95° percentile) sulla popolazione del test principale di
  S13–S15, così la serie resta confrontabile.
- **2-1 al 90'** (2-1 o 1-2), su tutte le partite: osservato, mediana attesa,
  p unilaterale verso l'alto. Descrittivo.
- **Silver Cup da sola:** gol a partita, tabella dei punteggi, supplementari e
  rigori. Descrittivo.
- **Partite censurate:** con il 90' obbligatorio non dovrebbero essercene. Se
  restasse una partita ai rigori senza il 90', si esclude dalle metriche sul
  90' e si riportano numero ed effetto. Nessun 90' si aggiunge a posteriori.

## 6. Conseguenze dichiarate in anticipo

- **Ipotesi confermata:** il difetto di pareggi si considera stabilito. Un
  modello correttivo della probabilità del pareggio al 90' viene progettato
  dopo la S16 e si testa **solo sulla S17, con un protocollo nuovo**
  pre-registrato. La S16, che ha suggerito la correzione, non serve a
  validarla, e il modello non cambia sulla sola base della S16.
- **Ipotesi non confermata:** nessuna modifica al modello. Dopo due prove
  non confermate (S15 e S16) l'ipotesi si chiude; si riapre solo con un
  protocollo nuovo e motivato.
- **Fallimento di una metrica di controllo:** analisi diagnostica di sola
  lettura; nessuna modifica prima di un nuovo protocollo.
- Le analisi secondarie non hanno conseguenze: si riportano.

## 7. Robustezza al Monte Carlo (fissata prima)

**Ordine delle partite, fissato prima dei dati.** Nella S15 l'allegato
dipendeva dall'ordine fisico delle righe nel DB: il Monte Carlo assegna le
estrazioni casuali alle partite nell'ordine in cui le legge, e
`db.leggi_partite_per_stima` legge senza `ORDER BY` (sezione 9 di quel
protocollo). Da allora le partite si ordinano per contenuto, con un ordine
canonico che non dipende né dagli id né dall'ordine fisico:

- nella stima e nella valutazione, `carica_partite` (commit `1588b56`,
  7/12/2026);
- nel calendario della potenza e del congelamento, `calendario_potenza`
  (commit `30f4351`, 16/12/2026).

Due righe con lo stesso contenuto sono la stessa partita, quindi scambiarle non
cambia niente. Lo verifica `test_ordine_canonico.py`: le stesse righe
reinserite con id nuovi e in ordine inverso danno lo stesso calendario, nello
stesso ordine. Per questo il controllo con le permutazioni dell'ordine delle
righe, usato nella S15, qui non serve: resta solo il rumore Monte Carlo, che si
controlla cambiando il seme.

- Valutazione ufficiale: codice e seme del congelamento, sul DB vero, a un
  thread. Report in `docs/preregistrazione/s16-valutazione.json`.
- Controllo: la stessa valutazione con 5 semi diversi (16001, 16002, 16003,
  16004, 16005). Per ogni esecuzione solo l'esito del test principale e delle
  metriche di controllo che decidono, in
  `docs/preregistrazione/s16-robustezza.json`.
- Regola: se tutte e 6 le esecuzioni danno la stessa decisione, l'esito è
  robusto. Se il test principale cambia decisione fra esecuzioni, è
  dichiarato "al limite, dipendente dal rumore Monte Carlo": non conta né come
  confermato né come non confermato, e si riporta il p di ogni esecuzione.

## 8. Allegato sigillato e autore in cieco

**Attesi e potenza** (`docs/preregistrazione/s16-attesi-sigillati.md`):
alternative per la potenza, valori attesi delle metriche, soglie in numeri,
potenza. Prima versione sul calendario della S15 con la stima 7, prima del
calendario della S16; versione definitiva al congelamento. Nel protocollo
solo commit e SHA-256 (sezione 10).

Simone non apre, prima di aver finito la S16:

- l'allegato sigillato;
- `docs/preregistrazione/stima-7.md` (log del salvataggio della stima 7);
- il file di congelamento `s16-congelamento.json` e il report di
  valutazione;
- previsioni, forze e pannello della S16 (l'app li blocca: la S16 va sotto
  test, con autore in cieco, prima della generazione dei calendari).

In chat e nei terminali che l'autore vede: solo hash e righe di stato.

## 9. Regole per Simone e procedura

**Regole per Simone.**

- Il calendario si genera con i generatori dell'app, come sempre; i risultati
  si scrivono solo a mano. Niente simulazione di partite della S16.
- Per ogni partita ai supplementari si scrive anche il 90': `x-y [z-w]` se
  decide un supplementare, `x-y [z-w] (a-b)` se si va ai rigori.
- **Nessun risultato prima della conferma** in chat che il congelamento è
  committato e pubblicato, con l'hash del commit.
- Nessuna nuova stima finché la valutazione non è fatta.
- Non si leggono i file elencati nella sezione 8.

**Procedura.**

1. Commit e push di questo protocollo e del codice della valutazione
   (`report_s16` in `valuta_preregistrata.py`, con i test).
2. Backup del DB, poi stima 7 (S1–S15, stessa specifica della 6): salvata,
   resa corrente; log in `stima-7.md`, sigillato per l'autore.
3. Allegato sigillato, versione provvisoria (stima 7, calendario della S15):
   commit.
4. La S16 va sotto test con autore in cieco, **prima** dei calendari.
5. Simone genera i calendari iniziali della S16. Nessun risultato.
6. Controllo di stato (solo conteggi): calendario presente, nessun risultato,
   stima corrente 7.
7. Congelamento (`valuta_preregistrata congela --stagione 16`), registrazione
   nel registro `congelamenti`, allegato definitivo, nota nella sezione 10;
   commit e push. Conferma a Simone con l'hash.

**Regola sul congelamento** (autorizzata da Simone e dal revisore il
18/12/2026). Appena calcolato, il congelamento si committa e si pubblica con
il push, senza aspettare un altro OK: nella S15 la deviazione è nata proprio
da quell'attesa. Se il calcolo si interrompe o fallisce, Simone non scrive
risultati finché il commit del congelamento non è pubblicato.
8. Simone scrive la S16.
9. Valutazione ufficiale e robustezza; esito nella sezione 11; fine del
   cieco, S16 non più sotto test.

## 10. Congelamento

**Protocollo.** Questa versione (protocollo, codice di `report_s16` e test) è
committata e pubblicata il 18/12/2026, prima della stima 7 e di ogni riga
della S16. Un file non può contenere l'hash del commit che lo crea: l'hash si
annota qui con un secondo commit, subito dopo e sempre prima dei dati.

- Commit `4c15af33212c19fd5f4015caf5da923d7b256649`, 18/12/2026 09:39:47
  (+01:00), pubblicato con il push su `origin/simulatore/stima`.
- SHA-256 dei file in quel commit (come salvati nel repository):
  `docs/preregistrazione-s16.md`
  `3531e86eb0d519caf31a08929cb6c5d04dfec7d2391a615d7ed80a31abcba450`;
  `backend/src/simulazione/valuta_preregistrata.py`
  `1b7a6f513ce0b7552e445644a14fb31e8e26d2b81dc4c019967306369ade1d25`.
- Stato del DB a quel momento: nessuna riga della S16, stima corrente 6,
  nessuna stagione sotto test.

**Stima 7** (18/12/2026, dopo il commit del protocollo). Backup prima del
salvataggio: `db-backup/galactic_tournaments-2026-12-18-prima-della-stima-7.dump`,
SHA-256 `16cbb003a42fc374825269fee2d1fd12a8092f97298c4b9f10f01a18e1cf3b3b`.
Stima 7, `dinamico-2`, S1–S15, 8888 partite, resa corrente. Log sigillato:
`docs/preregistrazione/stima-7.md`, SHA-256
`86cce4978efde05e5dc525f7ba7b4affb5e37cfd3d591f5b3f1f5157fcb3ea94`.

**Allegato degli attesi, versione provvisoria** (stima 7, calendario della
S15, codice al commit `32b76b9`): `docs/preregistrazione/s16-attesi-sigillati.md`,
SHA-256 `2eb6e53bfd8e9b7de75edcf9bca510b23186302e6af3cc4e0d41342c9aaa9909`.
Commit di questi due file: `87278d4`.

**S16 sotto test** dal 18/12/2026, 10:01 ora italiana (registro
`stagioni_sotto_test`, id 3, autore in cieco), prima dei calendari. Controllo
di sola lettura: i generatori di League, Cup, Kings League, Champions Cup e
Silver Cup rispondono 200; forze, anteprima della deriva, frequenze della S16
e storico del pannello rispondono 403.

**Calendario al congelamento:** 436 partite della S16 senza risultati, tutte
con origine manuale (fase a classifica della Galactic League 144, turno 1 della
Galactic Cup 4, gironi della Kings League 108, fase 1 della Galactic Champions
Cup 180; righe con id fino a 21732). Stima corrente 7.

**Congelamento** il 18/12/2026 alle 10:27 ora italiana:
`docs/preregistrazione/s16-congelamento.json`, SHA-256
`4b6412c888a6515771924180aef817ea33f6e256dc5b31f5f1982a4da0ddbcea`, registrato
in `congelamenti` (id 4, stesso SHA-256). Stima 7, impronta
`4b13f52423ceb23272a280261a83fe2b0c2f4cb0d34bcbe23b0202221d8b3bf9`, 1000
estrazioni, seme 20261120. Codice: commit `87278d4`, senza modifiche non
committate. Committato e pubblicato subito, prima di ogni risultato, come da
regola della sezione 9: commit `cabd1e5`, 18/12/2026 10:27:54 (+01:00).

**Allegato degli attesi, versione definitiva** (congelamento id 4, calendario
al congelamento più 188 partite della S15 per i turni non ancora generati;
calcolato prima di ogni risultato, con il DB ricontrollato dopo il calcolo:
436 righe della S16, nessun risultato): stesso file,
`docs/preregistrazione/s16-attesi-sigillati.md`, SHA-256
`fa48fdbac2df9ea2e762a5bc7212920e89b4f2e9dc46864183a77e85be9f113e`, nello
stesso commit di questa nota. Dopo questo commit Simone riceve la conferma e
può scrivere la S16.

Da compilare al congelamento: impronta della stima 7, commit del codice,
SHA-256 del file di congelamento e dell'allegato (provvisorio e definitivo),
id nel registro, calendario al congelamento (righe per fase), cronologia.

## 11. Esito

**Valutazione** del 23/12/2026, sul DB vero, a un thread, con il codice e il
seme del congelamento. Nessun avviso di codice cambiato dopo il congelamento.
La S16 completa ha 624 partite, tutte scritte a mano e tutte con il 90' noto.
Le fasi hanno lo stesso numero di partite della S15 e le 436 righe del
congelamento sono presenti con gli stessi id.

- `s16-valutazione.json`, SHA-256
  `43c5f790c6ae00426483192d3dbb52e19711221210c8631f04d8c607511d502d`
  (11:41–14:32 UTC);
- `s16-robustezza.json`, SHA-256
  `3a57cdd6984633d0103d67cc624fca675e5700ded6eb69787bbacc91939ed17f`
  (14:32–15:15 UTC).

**Test principale: non confermato.** I pareggi al 90' sono 102 su 624
partite, contro 114,0 attesi (mediana 114; quantile unilaterale al 5%: 97).
p unilaterale = 0,140, sopra la soglia di 0,05.

**Robustezza: decisione stabile rispetto al seme.** Tutte e 6 le esecuzioni
danno la stessa decisione. I semi misurano solo l'errore Monte Carlo, non
l'incertezza del modello. Il p del test principale con i 5 semi è 0,1395, 0,1375, 0,125,
0,132 e 0,130; nessuna metrica di controllo fallisce in nessuna esecuzione.

**Metriche di controllo: nessun fallimento.**

| Metrica | Osservato | Atteso / intervallo al 95% | Esito |
|---|---|---|---|
| Gol al 90' per partita | 3,325 | 3,429 [3,099; 3,782] | dentro |
| Log score M − A | 0,0013 | 0,0001 [−0,0025; 0,0029] | dentro |
| Log score M − B | 0,269 | 0,237 [0,158; 0,320] | dentro |
| DSS A − M | 0,0022 | 0,0002 [−0,0050; 0,0053] | dentro |
| DSS B − M | 0,596 | 0,536 [0,348; 0,750] | dentro |
| Forma condizionata al totale | Σz² = 7,24 | soglia 12,93 | p = 0,221 |

Riportati, non decidono: supplementari 22 (attesi 25,3 [17; 34]), rigori 7
(8,3 [3; 14]), tabella dei punteggi Σz² = 7,69 (p = 0,42), residuo del
favorito −0,131 ([−0,259; 0,252]).

**Analisi secondarie** (non decidono):

- pareggi al 90' senza Silver Cup: 93 su 591, attesi 106,8, p unilaterale
  0,086;
- forma senza Silver Cup: Σz² = 7,44, p = 0,217. Gli scarti hanno lo stesso
  segno della S14 (2-0 +6,3, 1-1 −6,3), ma sono circa metà;
- 2-1 o 1-2 al 90': 90, attesi 97,5, p (verso maggiore) 0,80. Nessun eccesso;
- Silver Cup da sola (33 partite): nessun valore fuori dall'intervallo.

**Lettura.** L'osservato è il 10,5% sotto l'atteso (102 contro 114,0).
Le alternative di potenza moltiplicano la diagonale al 90' e poi
rinormalizzano, quindi riducono i pareggi meno del fattore. Sul calendario al
congelamento (116,2 pareggi attesi) le mediane erano 107 con × 0,90 (−7,9%) e
102 con × 0,85 (−12,2%): lo scarto osservato sta fra le due. La potenza contro
queste alternative era 0,20 e 0,38. La S16 non conferma il difetto di
pareggi; con una potenza tra 0,20 e 0,38 per le alternative considerate, il
risultato non permette nemmeno di escluderlo. Lo scarto ha lo stesso segno
della S14 e della S15. Questa è solo una descrizione, non una conferma:
l'ipotesi è nata proprio da quelle stagioni.

**Conseguenze, come dichiarate nella sezione 6.** Nessuna modifica al
modello. Dopo due prove non confermate (S15 e S16) l'ipotesi si chiude; si
riapre solo con un protocollo nuovo e motivato. Un protocollo così dovrebbe
fissare prima il numero di stagioni nuove, in base alla potenza simulata, e
fare una sola analisi finale. Secondo una stima approssimata del revisore,
per arrivare all'80% di potenza servono almeno 4 stagioni contro × 0,85 e 8
contro × 0,90. Non si combinano a posteriori S14–S16: non era previsto.

**Fine del cieco** (23/12/2026). Backup prima della modifica al DB:
`../db-backup/galactic_tournaments-2026-12-23-prima-della-fine-del-cieco-s16.dump`,
SHA-256 `959bba8b5cc1232ed6554cf41105582db5d20ed0cce2257382b334db5b1b6a99`.
Poi `sotto_test disattiva --stagione 16` con il report di valutazione: nessuna
stagione sotto test; record e onorificenze comprendono la S16.

## Limiti dichiarati

- **L'autore conosce l'ipotesi e la sua direzione.** È stata discussa in
  chiaro (sezione 10 del protocollo della S15 e conversazione del
  16/12/2026). I risultati sono scritti a mano: non si può escludere che
  questa conoscenza li influenzi. Restano in cieco i numeri: attesi, soglie,
  previsioni partita per partita.
- **L'ipotesi viene dai dati** (S9–S15): la S16 è la prima stagione in cui
  è verificata senza averla usata per formularla.
- **Il registro dei congelamenti** prende il timestamp dal DB. Il push del
  commit del congelamento prima del primo risultato aggiunge una traccia
  esterna, che resta comunque non certificata.
