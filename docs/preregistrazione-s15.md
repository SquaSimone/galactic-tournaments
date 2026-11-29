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
- Da compilare al congelamento: commit del codice, stima e impronta, SHA-256 del
  file di congelamento, calendario al congelamento (conteggi), commit e SHA-256
  dell'allegato degli attesi definitivo.

## 10. Esito

Da compilare dopo la valutazione.
