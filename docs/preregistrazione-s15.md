# Valutazione pre-registrata della stagione 15

Protocollo `preregistrazione-s15-1`. Terza applicazione dopo S13 e S14
(`docs/preregistrazione-s13.md`, sezioni 7 e 8). Dove questo documento non
dice altro, definizioni, metriche e soglie sono quelle del protocollo della S13.

**Questo documento è leggibile dall'autore.** Contiene regole, metriche,
procedura e soglie astratte. Ogni numero che descrive punteggi o gol attesi
(tabella attesa, gol a partita attesi con mediana e intervallo, frequenze
attese, potenza) sta negli allegati sigillati, citati solo per hash.

## 1. Che cosa cambia rispetto a S13 e S14

- **Stima congelata:** la 6 (S1–S14, metodo attuale), corrente dal 29/11/2026.
  Impronta, commit del codice e SHA-256 del file di congelamento si scrivono
  nella sezione 9 al congelamento.
- **Predittiva:** la deriva delle forze dalla S14 alla S15 è quella del
  simulatore, `servizio.passo_assi` (richiamo verso il centro sugli assi forza
  e stile, spec 10.17bis), con i parametri scritti nel congelamento. Livello dei
  gol: ritorno verso la media, come prima.
- **Nuova competizione:** la Galactic Silver Cup (33 partite, spec 10.19).
- **90' obbligatorio:** ogni partita ai supplementari ha il 90' scritto, con la
  notazione `x-y [z-w] (a-b)`; l'app lo segnala con un avviso.
- **Autore in cieco** (sezione 6) e **allegati sigillati** (sezione 5).

## 2. Quali partite

- **Test principale e metriche decisive:** le partite delle competizioni di S13
  e S14 (Galactic League, Galactic Cup, Kings League, Galactic Champions Cup,
  Intergalactic SuperCup, Cup of 10), Galactic Silver Cup esclusa. Così i tre
  test restano confrontabili.
- **Galactic Silver Cup:** blocco a parte, solo descrittivo, senza regola di
  fallimento (con 33 partite la potenza è quasi nulla): gol a partita contro la
  predittiva, tabella dei punteggi, supplementari e rigori.
- **Sensibilità:** le stesse metriche su tutte le partite della S15, Silver Cup
  compresa. Si riporta, non decide.
- **Partite censurate:** con il 90' obbligatorio non dovrebbero essercene. Se
  restasse una partita ai rigori senza il 90', si esclude dalle metriche sul
  90' come in S13 e S14 e si riportano il numero e l'effetto (calcolo con i
  punteggi compatibili). Nessun 90' si aggiunge a posteriori.

## 3. Metriche e regole di fallimento

Come nel protocollo della S13 (sezione 2), calcolate sul calendario vero della
S15 con la predittiva congelata (almeno 1000 estrazioni dei parametri, deriva e
livello). Le soglie sono quantili empirici della predittiva, mai media ± 1,96
errori standard.

| Metrica | Fallimento |
|---|---|
| Gol a partita al 90' | fuori dall'intervallo predittivo al 95% |
| **Forma condizionata al totale (test principale)** | Σz² sulle classi attive oltre il 95° percentile della sua distribuzione simulata (p < 0,05) |
| Log-score contro A (senza deriva) e contro B (sola media di lega) | sotto il 2,5° percentile della predittiva |
| DSS contro A e contro B | sotto il 2,5° percentile della predittiva |
| Tabella dei punteggi | descrittiva, non decide |
| Rotazione, supplementari, rigori | controlli di massima, non decidono |

Valore critico di Σz² del test principale: provvisorio nell'allegato degli
attesi; quello che decide si calcola alla valutazione dalla predittiva sul
calendario vero.

## 4. Conseguenze dichiarate in anticipo

- **Test principale superato:** nessuna modifica al modello.
- **Test principale fallito sulla forma:** il candidato già individuato dopo la
  S14 (pesi più rapidi sulle stagioni recenti per i parametri della forma)
  viene progettato e testato con un protocollo pre-registrato sulla S16. Non
  si giustifica con la S15.
- **Fallimento sul livello dei gol o sui log-score:** analisi diagnostica di
  sola lettura; nessuna modifica prima di un nuovo protocollo.
- Le ipotesi sigillate (sezione 5) e il blocco della Silver Cup non hanno
  conseguenze: si riportano.

## 5. Allegati sigillati

Non si aprono prima che l'autore abbia finito la S15. Nel protocollo solo
commit e SHA-256.

- **Ipotesi secondarie** (`docs/preregistrazione/s15-ipotesi-sigillate.md`):
  commit `099763b`, SHA-256
  `9f94c2f029f7343c09b615fe036020382463a2653e44111ae4f8481a9ff13bec`. Si
  verificano dopo la S15, accanto al test principale, sulle partite indicate
  nell'allegato; non decidono nulla.
- **Attesi e potenza** (`docs/preregistrazione/s15-attesi-sigillati.md`):
  valori attesi delle metriche e potenza. Provvisori sul calendario della S14
  (commit e SHA-256 nella sezione 9); definitivi sul calendario vero della S15
  al congelamento, aggiunti nello stesso file con un nuovo commit, e i due hash
  nella sezione 9.

## 6. Autore in cieco

Simone non apre, prima di aver finito la S15:

- gli allegati sigillati;
- `docs/preregistrazione/analisi-deriva-salto.md` e `stima-6.md`;
- il file di congelamento `s15-congelamento.json` e il report di valutazione
  finché non è finita la stagione;
- previsioni, forze e pannello della S15 (l'app li blocca: la S15 è sotto test
  dal 29/11/2026, prima della generazione dei calendari).

In chat e nei terminali che l'autore vede: solo hash e righe di stato.

## 7. Regole per Simone

- Il calendario si genera con i generatori dell'app, come sempre; i risultati
  si scrivono solo a mano. Niente simulazione di partite della S15.
- Per ogni partita ai supplementari si scrive anche il 90':
  `x-y [z-w]` se decide un supplementare, `x-y [z-w] (a-b)` se si va ai rigori.
- Nessuna nuova stima finché la valutazione non è fatta.
- Non si leggono i file elencati nella sezione 6.

## 8. Procedura

1. La S15 va sotto test **prima** dei calendari (fatto il 29/11/2026, nota
   "S15 scritta a mano, protocollo preregistrazione-s15-1, autore in cieco"):
   altrimenti, mentre genera, il pannello mostrerebbe l'anteprima della S15.
   Controllo di sola lettura con la S15 sotto test: i generatori di calendario
   rispondono (stato di League, Cup, Kings League, Champions Cup, Silver Cup:
   200; nessuno controlla lo stato sotto test), mentre forze, anteprima della
   deriva e frequenze della S15 rispondono 403.
2. Simone genera i calendari iniziali della S15: fase a classifica della
   Galactic League, turno 1 della Galactic Cup, gironi della Kings League,
   fase 1 della Galactic Champions Cup. Nessun risultato.
3. Controllo di stato (solo conteggi): calendario presente, nessun risultato,
   stima corrente 6.
4. Congelamento: `python -m src.simulazione.valuta_preregistrata congela
   --stagione 15 --file ../docs/preregistrazione/s15-congelamento.json`,
   registrazione (`python -m src.simulazione.congelamenti registra`), potenza
   definitiva nell'allegato degli attesi, commit.
5. Simone scrive la S15.
6. Valutazione: `python -m src.simulazione.valuta_preregistrata valuta
   --stagione 15 --file ../docs/preregistrazione/s15-congelamento.json
   --uscita ../docs/preregistrazione/s15-valutazione.json` (nel terminale solo
   la riga di stato). Poi esito nella sezione 10, ipotesi sigillate, fine del
   cieco, S15 non più sotto test.

## 9. Congelamento

- Allegato degli attesi, versione provvisoria (calendario della S14, stima 6):
  commit `999b32e`, SHA-256 `ef57b5331539e144b1cf9301f6d42af48f6779db54ff9a25f485708e7f77f016`.
- Congelamento il 02/12/2026: `docs/preregistrazione/s15-congelamento.json`,
  SHA-256 `1f290b2246ca30030e861c44f3f9769de9c5f83194a75fea96802fc01a12e0cc`,
  registrato in `congelamenti` (id 3). Stima 6 (impronta nel file di
  congelamento), 1000 estrazioni. Codice: commit `964d780`, senza modifiche non
  committate; `valuta_preregistrata.py` SHA-256
  `a5a6f135eb0e7b4d50f56565b06f452ffd0950ec63a20cc85fc6bd3938d70665`.
- Calendario al congelamento: 436 partite della S15 senza risultati (fase a
  classifica della Galactic League 144, turno 1 della Galactic Cup 4, gironi
  della Kings League 108, fase 1 della Galactic Champions Cup 180; righe con id
  fino a 21096). S15 sotto test con autore in cieco (migration 012).
- Allegato degli attesi, versione definitiva (calendario al congelamento più i
  turni mancanti presi dalla S14; calcolata il 03/12/2026 senza risultati e
  senza le righe generate dopo il congelamento): nello stesso commit del file
  di congelamento e di questa nota, SHA-256
  `f12bb340910c8320d9ae11a8b93987ddf55c289a2f8dd332a936a8a77037190d`.

### Deviazione dal protocollo: congelamento committato dopo i dati

**Cosa è successo.** Il congelamento è stato calcolato e registrato prima
della S15, ma il file non è stato committato in git prima dei dati: il commit
aspettava un OK separato, e nel frattempo Simone ha cominciato a scrivere la
stagione. L'allegato definitivo degli attesi è stato calcolato dopo l'inizio
della scrittura (il primo calcolo del 02/12 si era interrotto), sul
calendario ricostruito al congelamento.

**Prova del momento del congelamento.** Registro `congelamenti`, id 3, creato
2026-12-01 23:07:25 UTC, `file_sha256`
`1f290b2246ca30030e861c44f3f9769de9c5f83194a75fea96802fc01a12e0cc`, uguale al
file. La tabella è protetta dal trigger della migration 009 (righe non
cancellabili né riscrivibili). L'impronta della stima 6,
`ba645fb13af28c061b0ce7304843b781992087623573cff9d6386795e4ad2f07`, è
registrata nella stessa riga ed è invariata; da quella registrazione la stima
è protetta dallo stesso trigger (non si modifica né si cancella).

**Prova di indipendenza dai dati.** File di congelamento e allegato
definitivo rigenerati con il codice di 964d780, a un thread:

- sul DB con la S15 completa: file di congelamento e allegato identici byte
  per byte;
- su una copia del DB con la S15 ridotta alle 436 righe dei calendari
  iniziali senza risultati: file di congelamento identico byte per byte;
  allegato identico con le righe nello stesso ordine del DB vero (vedi
  "Ordine delle righe").

Gli input sono committati prima dei dati (protocollo, codice) o registrati
prima dei dati (stima 6 con impronta).

**Cronologia.**

- Calendari iniziali della S15 generati da Simone, senza risultati (436
  righe, come nel file di congelamento): la sera dell'1/12/2026, comunque
  prima del congelamento (la conferma in chat è arrivata a ridosso della
  mezzanotte).
- Congelamento registrato il 2/12/2026 alle 00:07 ora italiana (registro
  `congelamenti`, id 3).
- Primo risultato della S15 scritto da Simone il 3/12/2026, dopo la conferma
  del congelamento.

**Dichiarazione dell'autore.** Simone conferma (in chat, 3/12/2026) che il
primo risultato della S15 è stato scritto da lui il 3/12/2026, dopo la
conferma del congelamento.

**Limite dichiarato.** Il timestamp del registro è prodotto dal DB, non da un
servizio esterno: la garanzia è forte per un progetto personale, non
assoluta.

**Ordine delle righe.** Sulla copia del DB con la S15 senza risultati il
file di congelamento è uscito identico, l'allegato no (72 campi in tutti i
blocchi). Causa: `db.leggi_partite_per_stima` legge senza `ORDER BY`, quindi
nell'ordine fisico della tabella, che nella copia è diverso (ripristino e
aggiornamento delle righe); l'ordine delle partite decide quale estrazione
casuale va a quale partita. Il calendario non porta risultati
(`PartitaCalendario.risultato` sempre vuoto). Prova che poteva fallire:
l'allegato ricalcolato sulla copia senza risultati, con le righe nello stesso
ordine fisico del DB vero (solo gli id), è identico byte per byte. L'indipendenza
dai risultati della S15 è dimostrata; la differenza dipendeva solo
dall'ordine fisico delle righe.

**Robustezza all'ordine (fissata prima della valutazione).** L'ordine fisico
delle righe dipende anche dall'ordine in cui sono stati scritti i risultati.

- Valutazione ufficiale: codice fissato (`valuta_preregistrata.py` di
  2910834, invariato in 964d780; il resto di 964d780), sul DB vero, a un
  thread: la configurazione che riproduce l'allegato byte per byte. Report in
  `docs/preregistrazione/s15-valutazione.json`.
- Controllo di robustezza: la stessa valutazione con le partite in ordine di
  id e con 5 permutazioni casuali dell'ordine delle righe, semi 15001, 15002,
  15003, 15004, 15005 (`numpy.random.default_rng(seme).permutation`). Per
  ogni esecuzione solo l'esito di ogni metrica decisiva (passa o fallisce),
  in `docs/preregistrazione/s15-robustezza.json`.
- Metriche decisive: gol a partita al 90', forma condizionata al totale (test
  principale), log-score contro A e contro B, DSS contro A e contro B, tutte
  sul test principale (Silver Cup esclusa).
- Regola: se tutte le esecuzioni (ufficiale compresa) danno la stessa
  decisione su una metrica, l'esito di quella metrica è robusto. Se una
  metrica cambia decisione fra esecuzioni, è dichiarata "al limite,
  dipendente dal rumore Monte Carlo" e non conta né come superata né come
  fallita.

## 10. Esito

Report: `docs/preregistrazione/s15-valutazione.json` (SHA-256
`95cf8b1496c598ce60665ef00c8588895d4739cb4f4a6a64be7f1e7bdfc3c213`); tabella di
robustezza: `docs/preregistrazione/s15-robustezza.json` (SHA-256
`a03661802d0106f9c9fc2a684e4e5d57e3a2e22a134026d627ddee1f62872162`); commit
`5cea2fa`.

- **Test principale (forma condizionata al totale): superato.** Σz² = 6,82
  con soglia 13,53 (5 gradi effettivi), p = 0,24; 394 partite nel test contro
  393 attese. Decisione robusta: la stessa in 7 esecuzioni su 7 (ordine
  fisico, ordine per id, 5 permutazioni).
- **Altre metriche decisive: tutte superate**, ognuna robusta in 7 esecuzioni
  su 7: gol a partita al 90' (3,44), log-score contro A e contro B, DSS contro
  A e contro B.
- **Ipotesi sigillate: H1 e H2 non confermate** secondo la regola sigillata.
  La regola usa la predittiva della S15 su tutte le 624 partite con il 90'
  noto: pareggi 109 contro una soglia inferiore di 101 (p 0,21), 2-1 112
  contro una soglia superiore di 114 (p 0,097). Come controllo indicativo,
  sulle 591 partite del test principale, Silver Cup esclusa, gli osservati
  sono 103 pareggi e 106 2-1, contro le soglie dell'allegato di 95 e 109:
  l'esito è lo stesso. Il confronto è solo indicativo, perché l'allegato
  sostituisce i turni della S15 non ancora generati con 155 partite della S14.
- **Conseguenza dichiarata: nessuna modifica al modello.**
- **Nota descrittiva (non decide):** supplementari 18 contro 22 attesi
  (intervallo al 95% 14–30), vicini al valore atteso con η = 0 (17,2). Si
  osserva e non si decide.
- **Limite:** la S15 è stata scritta conoscendo il fallimento della S14 sulla
  forma.
