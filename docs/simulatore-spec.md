# Nova League — specifica del simulatore di partite

Documento di riferimento per implementare il motore di simulazione dentro
`galactic-tournaments`. Scritto per essere letto da Claude Code in VS Code
all'inizio del lavoro.

## 1. Contesto

L'app gestisce un campionato fantascientifico giocato finora **a mano**:
36 squadre, 12 stagioni, 7082 partite registrate, media **3,44 gol a partita**
(molto sopra il calcio reale, ed è voluto).

Lo scopo del simulatore è **sostituire l'inserimento manuale dei risultati**
generando partite che somiglino statisticamente a quelle giocate finora, senza
appiattirle su una media comune.

Stack esistente: frontend React/TypeScript/Vite, backend Python/FastAPI,
PostgreSQL su Docker. Il simulatore va nel backend.

## 2. Che cosa NON deve essere

Un generatore con media gol fissa e rumore casuale. Produrrebbe un campionato
in cui tutte le squadre si equivalgono, e la gerarchia costruita in 12 stagioni
andrebbe persa.

## 3. Modello richiesto

**Poisson bivariata con forze di attacco e difesa per squadra**, nella famiglia
Dixon-Coles. Per una partita fra `i` (casa) e `j` (trasferta):

```
log(lambda_casa)       = mu + att_i - dif_j + home
log(lambda_trasferta)  = mu + att_j - dif_i
```

- `mu` — intercetta, cattura da sola la media gol alta della lega
- `att_x`, `dif_x` — forze della squadra, con vincolo di somma zero per
  identificabilità
- `home` — vantaggio del fattore campo

I gol delle due squadre si estraggono dalle rispettive Poisson, con una
correzione per la dipendenza sui punteggi bassi (0-0, 1-0, 0-1, 1-1), che è il
contributo specifico di Dixon-Coles.

### Fattore campo — verificato nei dati

Il campo è nel campo `campo` di ogni partita. Su **6260 partite su 7079** il
campo coincide con la squadra di casa; le restanti sono in campo neutro.
Differenza reti media per chi gioca in casa: **+0,568**. Il vantaggio esiste ed
è sostanziale: va stimato, e azzerato nelle partite in campo neutro.

## 4. Forze variabili nel tempo (requisito centrale)

Le forze **non** devono essere costanti sulle 12 stagioni. Due strade, in ordine
di preferenza:

1. **Modello state-space**: `att` e `dif` sono stati latenti che evolvono come
   random walk fra una stagione e l'altra, stimati con filtro di Kalman.
   È l'approccio corretto e restituisce anche l'incertezza.
2. **Dixon-Coles con decadimento temporale**: le partite recenti pesano più
   delle vecchie tramite un fattore `exp(-xi * dt)`. Più semplice, già
   sufficiente come primo passo.

### Caso di test obbligatorio: Pullsar

Pullsar ha una **rottura strutturale netta** alla stagione 5. Percentuale di
vittorie per stagione:

```
S1 19%  S2 17%  S3 23%  S4 25%  |  S5 45%  S6 43%  S7 39%  S8 34%
S9 46%  S10 38%  S11 45%  S12 36%
```

Un modello a forze costanti la colloca a metà classifica per sempre e sbaglia
entrambe le ere. **Un modello con forze variabili nel tempo deve mostrare il
salto fra S4 e S5.** È il criterio di validazione più importante.

## 5. Forze modificabili a mano

I parametri stimati sono il **punto di partenza**, non la verità finale.
Servono nel database e nell'interfaccia come valori editabili per squadra e
per stagione:

- **Attacco** — entra in `att_i`
- **Difesa** — entra in `dif_i`
- **Centrocampo** — *attenzione*: non esiste nel modello Poisson di base.
  Proposta: usarlo come moltiplicatore del ritmo della partita, cioè dei gol
  totali attesi, invece che della loro ripartizione. Una squadra con
  centrocampo alto tira la gara verso di sé e la rende più ricca di occasioni.
  Da discutere prima di implementare.

L'interfaccia deve permettere di modificare i valori e rilanciare la
simulazione senza ri-stimare il modello.

## 6. Dati

`sample-data/sample-all-seasons.json`, chiavi: `stagioni` (lista di interi) e
`partite`. Ogni partita:

```json
{
  "stagione": 1,
  "giornata": "Giornata 1",
  "squadra_casa": "Pirates",
  "risultato": "1-1",
  "squadra_trasferta": "Shining Swarm",
  "tipo": "League",
  "ordine": 0,
  "Competizione": "galactic league",
  "campo": "Pirates"
}
```

Note: 3 partite su 7082 hanno `risultato` non valorizzato o non interpretabile,
vanno scartate. Le competizioni sono 7, di dimensioni molto diverse (galactic
champions cup 2772 partite, galactic league 2268, Kings League 1410, galactic
cup 492, cup of 10 90, intergalactic supercup 36, cup of 8 14): valutare se
stimare un effetto competizione o ignorarlo nella prima versione. Dalla
stagione 15 le competizioni diventano 8, con la Galactic Silver Cup (10.19).

## 7. Deliverable, in ordine

1. `backend/src/simulazione/stima.py` — carica lo storico, stima il modello,
   salva i parametri per squadra e stagione
2. Tabella `forze_squadra` (squadra, stagione, attacco, difesa, centrocampo,
   stimato/modificato) + migration
3. `backend/src/simulazione/motore.py` — data una coppia di squadre e un campo,
   restituisce un risultato
4. Endpoint FastAPI per simulare una partita, una giornata, una stagione intera
5. Pagina frontend per vedere e modificare le forze

## 8. Validazione

- **Backtest**: stimare sulle stagioni 1-10, simulare 11 e 12 mille volte,
  confrontare le classifiche simulate con quelle reali
- **Distribuzione dei punteggi**: la frequenza simulata di 0-0, 1-0, 2-1, 3-2
  eccetera deve somigliare a quella storica, non solo la media
- **Gerarchia**: su mille stagioni simulate, Xenox e Real Galactic devono
  restare in testa e Twister, Titanium e Kobalts in fondo
- **Pullsar**: vedi sezione 4

## 9. Riferimenti

Dixon & Coles (1997), *Modelling Association Football Scores and Inefficiencies
in the Football Betting Market*, Applied Statistics 46(2).

## 10. Deviazioni dalla specifica (decise durante l'implementazione)

Ogni voce riporta la verifica sui dati che l'ha motivata. Le cifre si
riproducono con i test in `backend/tests/`.

### 10.1 Marginali sottodisperse: quasi-Poisson per la media, ρ = 0

I gol non seguono una Poisson: sono **sottodispersi**. Sul modello statico del
passo 1a la dispersione di Pearson dei gol al 90' per lato è
**φ = Σ (y − λ)² / λ / (N − p) ≈ 0,73** (Poisson: 1), sotto 1 in tutte le 12
stagioni (0,55–0,80 come rapporto Σ(y − λ)² / Σλ). Il modello statico ignora
la variazione nel tempo delle forze, che gonfia φ: il valore vero è più basso.

Gol per lato, osservati contro attesi Poisson: 0 gol 2526 contro 3041, 3 gol
2400 contro 1896, 5 gol 233 contro 399, 6 gol 59 contro 159, 7 gol 10 contro
60. Celle basse: 1-0 251 contro 459, 0-1 189 contro 365.

Conseguenze:

- **Media (passi 1a, 1b).** La Poisson resta come quasi-verosimiglianza per la
  media log-lineare della sezione 3, che è stimata in modo consistente anche
  con la varianza mal specificata. Errori standard robusti (sandwich sulle
  partite); φ entra nella covarianza di Laplace del passo 1b. La selezione di
  σ a una stagione avanti usa il punteggio di Dawid-Sebastiani (solo media e
  varianza), non la log-score.
- **Correzione Dixon-Coles disattivata (ρ = 0).** Stimata, ρ finisce contro il
  limite di ammissibilità di τ (≈ −0,19, imposto da partite con λ ≈ 5): cerca
  di correggere un deficit che riguarda tutte e quattro le celle 0-0, 1-0,
  0-1, 1-1, mentre τ sposta solo probabilità al loro interno. Non è evidenza
  di dipendenza.
- **Distribuzione condizionata (prima del passo 3).** Il motore ha bisogno
  della pmf completa. Candidata preferita: Poisson pesata sui conteggi 0..K,
  parametrizzata sulla media (E[y] = λ, risolvendo il parametro sottostante
  λ*), che contiene la Poisson come caso particolare (K + 1 parametri in più,
  peso della coda fissato a 1). La COM-Poisson (ν ≈ 1,55) migliora molto
  (LR 632 a medie fisse) ma non riproduce l'eccesso di squadre a 3 gol. La
  dipendenza fra i due punteggi va rivalutata dopo aver fissato le marginali.

### 10.2 Fattore campo su entrambe le λ

La sezione 3 mette il fattore campo solo su λ_casa. I dati la respingono:
con `log λ_trasferta = … − h_dif` si stima h_att ≈ 0,197 e h_dif ≈ 0,126
(z ≈ 6,7; LR di quasi-verosimiglianza ≈ 41 su 1 gdl). La scomposizione è
identificata solo grazie alle partite in campo neutro (66–69 per stagione), su
cui il fattore campo è nullo. h_att + h_dif ≈ 0,32 coincide con il vantaggio in
scala log ricavato dalle medie grezze.

### 10.3 Supplementari e rigori

La spec non li modella; il formato dei risultati e la verosimiglianza delle
partite ai rigori li richiedono.

- Si giocano fuori dalle fasi a punti e dalle andate: in gara secca se al 90'
  la differenza reti è 0, al ritorno se pareggia il totale. Nessuna regola dei
  gol in trasferta. La regola spiega tutto lo storico senza eccezioni.
- Incrementi dei supplementari: Pois(r λ/3) per lato, celle in parità × κ_tie,
  rinormalizzato. Con marginali Poisson r ≈ 0,72 e κ_tie ≈ 0,43 (z ≈ −5);
  ristimati a fedeltà piena con la distribuzione del passo 3 (10.14).
- Rigori: 0,5 fisso, parametro esposto ma non stimato (decisi a mano senza un
  meccanismo). L'avanzamento nelle coppe non va usato come segnale di forza.
- Notazione: nelle partite ai rigori il punteggio scritto è a fine
  supplementari, quindi il 90' è censurato (88 partite su 100):
  candidati (a − j, b − j), j = 0..min(a, b). Il motore scrive il formato
  combinato `a-b [c-d] (x-y)` per ogni partita ai rigori, anche senza gol
  nei supplementari (10.15).

### 10.4 Centrocampo (sezione 5)

Parametro d'autore, mai stimato: posizione m ∈ [−1, 1] su un asse di stile,
che entra come κ·|m_i − m_j| su entrambe le log λ e cambia solo quanti gol
produce un accoppiamento. Aggiustamento iterativo per squadra (a_i) che
conserva il totale atteso di ogni squadra sul calendario di riferimento
(frequenze delle coppie nelle ultime stagioni, totali attesi con i parametri
della stagione simulata). κ si tara sui moltiplicatori dopo l'aggiustamento.
Dettagli e verifiche nel passo dedicato.

### 10.5 Test di Pullsar sulla media

Finché la pmf non è fissata, il test per era (S1–4 contro S5–12) usa la
differenza reti al 90', osservata in tutte le partite, con varianza φλ più
l'incertezza dei parametri. Il modello statico lo fallisce (z ≈ −5,0 in S1–4,
+2,9 in S5–12); il modello dinamico scelto (10.6) lo passa (−1,66 e +1,10).
Poiché è un residuo in campione, z si calibra sulle 36 squadre: per ognuna il
massimo |z| su tutte le 11 divisioni S1..Sk | S(k+1)..S12 (la divisione S1–4 è
stata scelta guardando Pullsar). La tabella della sezione 4
(vittorie dopo i supplementari, rigori come pareggio) resta come verifica sui
dati.

### 10.6 Forze dinamiche: rottura di formato in S5

Cronologia dei formati ricostruita dai dati (partite per stagione):

| Passaggio | Cambiamento | Portata |
|---|---|---|
| S2 → S3 | Cup of 8 (8 squadre, 7 partite) sostituita da Cup of 10 (10 squadre, 9 partite) | coppa minore |
| S3 → S4 | Kings League: "Playout Lega B – Finali", solo in S4 (2 partite) | trascurabile |
| S4 → S5 | Kings League da due leghe (A 16, B 20) a tre (A 16, B 12, C 8); playoff/playout A-B e B-C | tutte le 36 squadre |
| S4 → S5 | Galactic Champions Cup, fase 2: le seconde della fase 1 tutte in fascia 2 (prima distribuite per ranking nelle fasce 2–4; le prime sempre in fascia 1) | 24 squadre |
| S4 → S5 | Galactic Champions Cup, fase 2: nessuna coppia già incontrata nella fase 1 (prima 1–5 coppie a stagione) | 24 squadre |
| S14 → S15 | Nuova competizione, la Galactic Silver Cup, per le 20 eliminate della Champions Cup: 33 partite (10.19) | 20 squadre |

Le altre competizioni hanno lo stesso numero di partite e di squadre in tutte
le 12 stagioni. La Silver Cup della S15 non è una rottura per il modello della
media: aggiunge partite, non cambia quelle che c'erano, e le sue regole di
gioco si leggono dai nomi delle giornate come per le altre competizioni. Simone conferma il cambiamento di S5. I due cambi della fase 2
della Champions sono una sua scelta, fatta insieme all'introduzione della Lega
C: coincidono con la rottura di S5 già nel modello e non chiedono altro.

Evento noto, non modellato: da S6 i risultati sono inseriti direttamente
nell'app. Nella fase 1 della
Champions questo significa compilazione in blocco, senza la classifica davanti
(10.10).

Modello scelto: innovazioni gaussiane, scala s = 0,03, moltiplicata per m = 3
per **tutte** le squadre nel passaggio S4 → S5 (scala effettiva ≈ 0,09).

- Scelta fuori campione con Dawid-Sebastiani a una stagione avanti su S5–S12;
  avere S5 fra gli obiettivi rende m stimabile. Conta solo la scala effettiva
  nel passaggio, s·m ≈ 0,09: lungo la cresta s·m ≈ 0,08–0,12 le combinazioni
  sono equivalenti, e m preso da solo non ha significato.
- **Ordine della scelta: il fatto esterno sceglie, il punteggio non obietta,
  Pullsar valida.**
  - *Scelta.* I due candidati ("0,05 uniforme" e "0,03 con rottura") non
    differiscono per quanta libertà danno al modello ma per dove la mettono.
    Il modello uniforme afferma che ogni stagione poteva muoversi di quel
    tanto, il che contraddice il fatto documentato che S5 è stata una
    riorganizzazione. La scelta è strutturale, non guidata dai dati; la
    diagnostica L1, senza rotture imposte, colloca comunque i salti in S4 → S5.
  - *Il punteggio non obietta.* Contro il miglior modello senza rottura
    (s = 0,05): 8,8 punti a favore della rottura, t appaiato −1,31, 4 stagioni
    su 8 (a parità di s = 0,03 sarebbe −12,9 e t −2,29, ma quel confronto
    penalizza il modello uniforme). Il punteggio a una stagione avanti ha poca
    potenza su questa distinzione: l'informazione su dove sta la libertà arriva
    quasi solo dalla stagione S5, e su S5 il modello uniforme prevede quasi
    altrettanto bene (−0,3 punti). Il suo silenzio è un non-risultato atteso,
    non un'obiezione; per lo stesso motivo non distingue le code.
  - *Pullsar valida.* Il modello uniforme s = 0,05 supera la soglia sul salto
    (z 2,4) ma non quella sulla quota (32% della variazione contro il 78% del
    modello scelto). È una validazione, non una prova della scelta: usare il
    criterio di validazione per scegliere il modello lo svuoterebbe.
- **Per prevedere o simulare stagioni future si usa s, mai s·m**: il
  moltiplicatore descrive una riorganizzazione avvenuta, non la variabilità
  normale fra stagioni (`StimaDinamica.scala_innovazione`).
- Il punteggio non discrimina le code: gaussiana e t con ν da 2 a 8 stanno
  entro 2,4 punti su ≈ 8230 (t appaiato < 2). Per questo la t resta un
  controllo di robustezza. Con la t i momenti predittivi non esistono
  (E[exp(η)] diverge): nel punteggio l'innovazione t è trattata come gaussiana
  di pari varianza. Una penalità t con parametro ν nell'obiettivo non riscalato
  corrisponde a una t con ν' = (ν + 1)/φ − 1 gradi di libertà.
- La diagnostica L1 (s = 0,05), senza alcuna rottura imposta, mette il 93%
  della variazione di Pullsar in S4 → S5 e salti simultanei a Xenox e Kobalts.
- Risultato su Pullsar: salto di forza S4 → S5 di +0,33 (sd 0,077, z ≈ 4,3),
  78% della variazione S1 → S12; z per era −1,66 e +1,10. Calibrazione sulle 36
  squadre: senza rottura Pullsar è un valore anomalo (3,20 contro 1,60 della
  seconda); con la rottura resta prima ma dentro il gruppo (1,66 contro 1,46),
  nessuna squadra supera 2.
- Calendario: la forza media degli avversari di Pullsar sale da −0,01 (S1–4) a
  +0,08 (S5–12), quindi il salto non è un effetto calendario. In S5 Pullsar
  gioca in Lega C, ma il calendario complessivo di quella stagione è nella
  media (0,00).
- φ ≈ 0,73 anche sul modello dinamico: la sottodispersione non dipende dalla
  staticità del passo 1a.

### 10.7 Persistenza delle stime (passo 2)

- `stime_modello`: una riga per ogni stima, mai sovrascritta. Contiene la
  provenienza completa (configurazione JSON: penalità, s, rotture e scala
  effettiva, ρ, φ, gradi di libertà efficaci, versione del parser e del
  modello, stagioni, squadre, parametri globali, impronta del dataset), i
  parametri (θ naturale e u libero) e l'incertezza completa: il **fattore di
  Cholesky della covarianza di Laplace sui parametri liberi u**, in forma
  triangolare compatta (metà dello spazio della covarianza piena). La somma
  zero per stagione è imposta per riparametrizzazione (θ = T u), quindi la
  covarianza su u è definita positiva e la Cholesky esiste; quella sui
  parametri naturali è singolare e si ricostruisce come T_l L Lᵀ T_lᵀ. Le
  estrazioni del passo 6 sono congiunte (`StimaDinamica.estrai`,
  θ = T (u + L z)): la somma zero correla le squadre fra loro e μ_s, h sono
  correlati con tutto, quindi deviazioni standard e covarianze fra stagioni
  consecutive non bastano.
- Impronta del dataset: numero di righe e SHA-256 delle partite in forma
  canonica (indipendente dall'ordine e dagli id), salvata in
  `stime_modello.impronta_dataset` e nella configurazione.
- `forze_squadra`: una riga per squadra e stagione con valori stimati,
  deviazioni standard (attacco, difesa, forza, salto di forza dalla stagione
  precedente), valori manuali e centrocampo. Una nuova stima aggiorna solo le
  colonne stimate; il motore usa il manuale quando c'è, altrimenti lo stimato.
- Centrocampo: unico per squadra, replicato su tutte le sue stagioni (anche
  quelle aggiunte da stime successive), valore neutro 0, vincolo [−1, 1].
- Stima e salvataggio: `python -m src.simulazione.salva_stima` (partite dal
  DB; `--json` da un export, `--prova` senza salvare).

**Stima corrente.** La tabella `stima_corrente` (una riga, migration 005)
punta alla stima che motore e pagine leggono; `leggi_stima()` senza id
restituisce quella, non l'ultima inserita. Salvare una stima la rende
corrente e riscrive i valori stimati in `forze_squadra` nella stessa
transazione, quindi `forze_squadra.stima_id` dichiara riga per riga da quale
stima vengono i valori (`da_stima_corrente` segnala le righe di stagioni non
coperte dalla corrente). Si può archiviare senza attivare (`--non-corrente`)
e riattivare una stima salvata (`--attiva ID`). Le stime salvate in
dinamico-1 (senza termine di rotazione) restano leggibili con τ = 0.

**Guardia sul puntatore (dal passo 3).** Motore e pannello leggono la
distribuzione al 90' dal record corrente, quindi la corrente può puntare solo a
una stima che la contiene: salvarne una senza come corrente, o attivarla, è
rifiutato (`StimaSenzaDistribuzione`); le stime 1 e 2 restano archiviate e
leggibili. Ingresso unico per motore e pannello:
`persistenza.distribuzione_corrente(db.leggi_stima())`, senza id. Se il
puntatore è stato ricavato da `forze_squadra` su un database precedente
(migration 005) e punta a una stima senza distribuzione, solleva
`DistribuzioneAssente` con un messaggio da mostrare, invece di rompersi. Un
test vieta id di stima letterali nel codice dell'applicazione. `salva_stima`
confronta la media appena stimata con quella della corrente
(`confronta_media`: impronta del dataset, configurazione, max |Δθ| e
|ΔL| sulla Cholesky), così una ri-stima che prende un'altra strada è visibile
prima di salvarla.

### 10.8 Campione congelato e dati di produzione

`sample-data/sample-all-seasons.json` è una **fixture congelata**: è lo storico
al 2 novembre 2026, con 3 partite della S12 senza risultato (7079 valide su
7082). Tutti i numeri di questa specifica e i test golden (3,4383 gol,
+0,5679 in casa, tabella di Pullsar, φ, rottura) sono riferiti a quel file, la
cui impronta è fissata in un test: se il file cambia, il test fallisce e
riallinearlo diventa una decisione esplicita.

Il DB di produzione evolve per conto suo (la S12 è stata completata con le 3
partite mancanti, 7082 valide su 7082; arriveranno nuove stagioni). Le stime
salvate dal DB portano la propria impronta del dataset, quindi si sa sempre da
quali dati vengono. Il campione non va riallineato a ogni cambiamento del DB.

**Limite della fixture: non può generare stagioni nuove.** Le 3 partite senza
risultato sono i ritorni degli spareggi Kings League della S12
(Playoff/Playout A-B, Turno 2: Elektras-Vacor, Tech Poznan-Akillians;
Playoff/Playout B-C, Turno 2: TecnoFull-Orion), cioè proprio quelle che
decidono promozioni e retrocessioni. Dal campione la composizione delle leghe
della S13 risulta 14/13/9 invece di 16/12/8, quindi la Kings League della S13
(e con lei SuperCup e Cup of 10) non si può generare. È un limite della
fixture, non del simulatore: sul DB di produzione, dove quei risultati ci
sono, la composizione è 16/12/8 (10.16).

I dati esatti della prima stima salvata (stima 1) sono versionati in
`snapshots/snapshot-2026-11-14.json`, con impronta verificata da un test. Gli
snapshot si committano solo per i passaggi che vale la pena poter ricostruire.

### 10.9 Test di gerarchia (passo 6): contro la classifica reale

La sezione 8 chiede che, su mille stagioni simulate, Xenox e Real Galactic
restino in testa e Twister, Titanium e Kobalts in fondo. Il riferimento è la
**classifica reale**, non l'ordine implicito delle forze stimate.

- Metrica: punti per partita su tutte le competizioni, 3/1/0 sul punteggio
  scritto (dopo i supplementari), rigori contati come pareggio: la stessa
  convenzione della tabella di Pullsar, calcolata allo stesso modo sulle
  stagioni simulate e su quelle reali.
- Il backtest (stima su S1–10, simulazione di S11–12) si confronta con le
  classifiche reali di S11–12, non con quella su tutte le stagioni.
- Discrepanze fra la classifica reale e l'ordine delle forze sono attese per le
  squadre con calendari diversi, perché il modello corregge per gli avversari.
  Esempio: in S12 il modello mette Real Galactic seconda per forza, mentre per
  punti per partita su S9–12 era terza dietro Shadow. Non è un fallimento del
  modello; il test deve misurare la classifica simulata contro quella reale.
- **Calibrazione delle squadre per era: distribuzione nulla vera.** Il
  criterio del passo 1b sul rapporto fra il |z| massimo di Pullsar e quello
  della squadra successiva era descrittivo (10.10). Al passo 6, dove diventa
  portante per il backtest, va reso misurato con un bootstrap parametrico:
  simulare dal modello stimato (estrazioni congiunte dei parametri e gol),
  ristimare, ricalcolare gli z per era delle 36 squadre su tutte le divisioni
  e ottenere la distribuzione nulla del massimo e del rapporto massimo /
  secondo. A 5–6 s per stima, un paio di centinaia di replicazioni costano
  circa venti minuti.

### 10.10 Rotazione delle formazioni nella prima fase a gironi della Champions

**Meccanismo (dall'autore).** La fase 1 della Galactic Champions Cup è fatta di
6 gironi da 6, con andata e ritorno, e ne passano 4. Lì Simone schierava
formazioni rimaneggiate; nelle fasi che contano, la migliore. Nella fase 1 il
favorito rende quindi meno di quanto dice la sua forza. Le prime forze sono
esentate in pratica: la seconda squadra di una big resta superiore alla prima
squadra di una media.

**Rotazione, non partite senza posta in gioco** (verifica del 19/11/2026, modello
senza il termine di rotazione, scarto del favorito in gol a partita; le giornate
della fase 1 si ricostruiscono solo in S7–S12):

- Lo scarto è presente per tutto il girone, già dalla prima giornata (−0,36),
  e anche nelle partite in cui nessuna squadra è già decisa (−0,14, z −2,8,
  915 partite). È rotazione: un atteggiamento fisso sulla fase 1. Le giornate
  9–10 sono il 20% delle partite e pesano il 33% dello scarto (−0,30 contro
  −0,15 nelle giornate 1–8, differenza z −1,3): non la maggior parte, quindi
  il criterio fissato prima della verifica non chiede di rivedere l'ipotesi.
- In S7–S12 le partite senza posta in gioco non possono agire. Da S6 i
  risultati sono inseriti direttamente nell'app, e la fase 1 è compilata
  tutta insieme, senza guardare la classifica. Lo scarto maggiore nelle
  partite con una squadra già decisa (−0,39 su 165 partite, contro −0,14;
  differenza z ≈ −1,9) non è significativo e fa da controllo negativo:
  rumore o confondimento (quelle partite stanno tutte nelle giornate 8–10 e
  probabilmente hanno divari di forza più ampi; non verificato).
- Prima di S6 un piccolo effetto da partite già decise è possibile (Simone
  non esclude di averne tenuto conto, anche senza volerlo), ma non è
  misurabile: in S1–S6 le giornate non si ricostruiscono. Non è modellato.

**Come è giustificato** (stessa impalcatura della rottura in S5, 10.6): il
meccanismo esterno sceglie (la rotazione delle formazioni, raccontata
dall'autore); l'adattamento in campione a gradi di libertà controllati e la
pulizia dei residui sostengono; il punteggio fuori campione non obietta ma non
conferma.

**Dati.** Differenza reti del favorito (per forza) osservata meno attesa, per
quintile del divario |Δ|, modello senza termine:

| | q1 | q2 | q3 | q4 | q5 |
|---|---|---|---|---|---|
| Fase 1 gironi (2160 partite) | −0,07 | −0,43 (z −5,3) | −0,45 (−6,0) | −0,47 (−7,0) | −0,02 |
| Fase 2 gironi (432, campo neutro) | +0,22 | +0,20 | −0,11 | +0,08 | +0,76 (+4,2) |

L'effetto è solo nella fase 1; nella fase 2 il favorito stravince. Esposizione
alla fase 1: 30–42% delle partite per squadra, correlata negativamente con la
forza (−0,59). Non è fattore campo (il favorito rende meno sia in casa sia in
trasferta) né totale dei gol (invariato).

**Termine.** Sulle sole partite della fase 1, Δ = forza_casa − forza_trasf:

    log λc −= o,   log λt += o,   o = ½ τ g(Δ/c),   g(x) = x sech²(x) / 0,4486

g è dispari, liscia, con massimo 1 (τ è la riduzione massima della differenza
dei log λ) e **torna a zero sui divari grandi**. Il totale log λc + log λt non
cambia. Forme scartate: lineare (proporzionale, +9: colpisce di più i divari
grandi, dove l'effetto non c'è); saturante c·tanh (+59 con c = 0,15) che
sovracorregge sui divari grandi (fase 1 quintile 5 +0,22, z +3,6) e peggiora
il test di Pullsar (z S1–4 −2,08).

- c = 0,6 **fissato per ispezione**: la verosimiglianza è quasi piatta per c
  fra 0,5 e 0,8 (+71 … +78); c = 0,6 dà i residui più equilibrati. L'errore
  standard di τ è condizionato a c.
- Stima (snapshot 2026-11-14): τ = 0,380 (se 0,032); Δℓ/φ = +76,6 con gradi di
  libertà effettivi 164,7 → 166,8; forze più ampie del 9%; φ 0,721.
- Fuori campione (DSS una stagione avanti, S5–S12, s = 0,03, m = 3): −26,3,
  t appaiato −0,96, migliore in 5 stagioni su 8. **Non conferma**: il
  punteggio non obietta, ma il termine non è validato fuori campione. La scala
  della penalità non cambia: con il termine s = 0,03 e m = 3 restano i
  migliori (griglia s 0,03–0,05, m 3–4; 10.11).
- Residui della fase 1 per rango del favorito e dello sfavorito: tutte le
  celle con |z| < 2 (senza termine fino a −6,7). Resta +0,24 (z 1,9) per le
  prime 4 contro le ultime 12.
- Gerarchia S12 invariata (prime 9 identiche, 10ª–11ª scambiate fra squadre
  pari; in fondo Kobalts, Twister, Titanium). Salto di Pullsar S4→S5 +0,339
  (z 4,4).
- **Test di Pullsar.** Ere: z −1,90 (S1–4) e +1,18 (S5–12), entro 2.
  Calibrazione sulle 36 squadre: Pullsar 1,90 contro 1,42 della successiva
  (×1,34), oltre il criterio ×1,3 del passo 1b (era ×1,14). Causa: nella fase
  1 di S1–4 Pullsar era uno sfavorito debole e non ha beneficiato delle
  rotazioni avversarie quanto prevede il termine; resta il caso delle prime 4
  contro le ultime, la coda del limite noto 10.12. **Decisione: accettato.**
  Il criterio ×1,3 era una soglia descrittiva (fissata guardando 1,14) su una
  quantità rumorosa, il rapporto fra massimo e secondo massimo di 36
  statistiche correlate, che non può discriminare a 0,04. Ciò che è misurato
  regge: |z| di Pullsar 1,90, nessuna squadra oltre 2. Il test ora controlla
  questo, più che senza rottura Pullsar resti un valore anomalo netto.
  Attenzione: per questi z il riferimento N(0, 1) non vale (residui in
  campione, statistiche correlate fra divisioni ed ere), quindi non si può
  dire nemmeno "sotto il massimo atteso"; la distribuzione nulla vera è un
  compito del passo 6 (10.9).
- Previsto come cursore "sorprese in Champions" (10.13), con la convenzione
  degli altri cursori della distribuzione: da 0 a 1, 1 = rotazione come
  stimata (neutro), 0 = spenta. **Non ancora implementato** (21/11/2026): oggi
  le forze usano sempre il tetto stimato.

### 10.11 Regole di metodo

- **La scala della penalità fa da spugna.** Nel modello dinamico la scala
  della penalità sugli incrementi (s, e s·m nelle rotture) e la scala delle
  forze sono confuse per costruzione: un termine che restringe le forze di un
  fattore k equivale, per la penalità, ad allentare s di k. Qualunque
  parametro nuovo che tocchi la scala effettiva delle forze va valutato
  **insieme** a s (e m), fuori campione. È successo due volte: la correzione
  per φ del passo 1b viene assorbita dal σ scelto fuori campione, e
  l'amplificazione saturante del divario (10.12) guadagnava in campione quasi
  quanto un semplice allentamento di s (+150 contro +152).
- **Gradi di libertà effettivi accanto a ogni miglioramento in campione.**
  Sempre. È ciò che distingue un termine credibile (rotazione: 164,7 → 166,8)
  da uno che compra flessibilità rescalando (amplificazione: 164 → 223–262).
  Senza quel numero i due casi sembrano identici.
- **Termini non lineari nelle forze: limitati, mai polinomiali.** L'editor
  manuale permette forze fuori dall'intervallo osservato; un termine cubico
  esploderebbe proprio lì. Ogni termine che dipende dalle forze in modo non
  lineare deve restare limitato (tanh, campana).
- **Un parametro senza informazione si fissa per ispezione e si dichiara.**
  Esempio: c del termine di rotazione. Gli errori standard degli altri
  parametri sono allora condizionati a quel valore e sottostimano un po'
  l'incertezza vera.
- **Eccessi relativi su baseline diverse non si confrontano.** Tre rapporti
  osservati/previsti su probabilità di partenza diverse possono raccontare
  una storia coerente (6% / 35% / 64% per fase a punti, gara secca e ritorno)
  che un parametro solo produce da sé (10.14, η). Si confrontano le stime.
- **Un residuo statisticamente chiaro si riporta anche in partite per
  stagione.** Uno z senza quella traduzione sembra un difetto grave; con la
  traduzione si vede se vale un parametro (10.14: circa 2 qualificazioni
  larghe in meno a stagione, z −4,6).

### 10.12 Limiti noti del modello della media

- **Partite squilibrate (residuo comune a tutte le competizioni).** Dopo il
  termine di rotazione resta un residuo sulla differenza reti del favorito per
  quintile del divario di forza: un po' sotto il previsto sui divari
  intermedi, sopra sui divari grandi (fuori dalla fase 1, con il termine di
  10.10: quintili 3 e 4 −0,17, z −3,4 e −3,3; quintile 5 +0,26, z +4,2). Non
  è concentrato nell'eliminazione diretta. Un tentativo con amplificazione saturante, Δ(1 + a tanh²(Δ/d)), è
  fallito: il profilo non ha massimo interno (a cresce mentre le forze si
  restringono) e il guadagno è in gran parte la penalità che si allenta
  (10.11). Nella versione che conserva la scala il guadagno vero è circa +11.
  Per riprenderlo:
  - ripartire dalla decomposizione per **forza assoluta del favorito** su
    tutte le competizioni, non da un'altra forma nel divario: l'ipotesi è che
    le prime vincessero largo con regolarità e le medie no, lo stesso schema
    che esentava le prime 4 dalla rotazione;
  - guardarla insieme alla seconda metà del ragionamento dell'autore: nelle
    partite che contano si schiera il meglio (seconda fase dei gironi di
    Champions +0,49, z 2,7, eliminazione diretta +0,25, z 2,0 nel quintile
    alto);
  - un'eventuale amplificazione va parametrizzata in modo neutro rispetto
    alla scala (per esempio normalizzando la dispersione delle forze in una
    stagione di riferimento), altrimenti si confonde con s.
  Nota: che il residuo non sia monotono nel divario non esclude da solo una
  trasformazione monotona di Δ: lo scarto fra una funzione convessa e la retta
  è negativo ai divari medi e positivo ai grandi.
- **Fattore campo in Kings League** più forte del resto (+0,12 gol per
  partita, z 2,8), su una decina di confronti: lasciato fuori.
- **Primo decile della dispersione** (passo 3): con un vettore unico di pesi la
  dispersione implicata a λ basso è 0,88 contro 0,78 osservata. Limite
  strutturale di un tilt indipendente da λ (a λ basso la massa sta su 0–2 e la
  libertà è assorbita da λ*); non si insegue con pesi dipendenti da λ.
- **Il 90' delle 88 partite ai rigori senza quadre resta ignoto (deciso, da
  non riaprire).** Non si completa lo storico nel formato combinato, anche se
  il motore lo scrive per le partite nuove: un dato mancante, oggi trattato
  correttamente come osservazione censurata (`candidati_90`), diventerebbe un
  dato fabbricato con precisione falsa, e il valore verrebbe dal modello
  stesso, che poi stimerebbe su di esso confermando le proprie supposizioni
  (10.15).

### 10.13 Firma d'autore, cursori e preferenze

Alcune regolarità dello storico non sono proprietà della lega ma abitudini di
chi scriveva i risultati: la sottodispersione (pochi 0 e poche goleade), la
preferenza per lo scarto di 2 (2-0, 3-1 invece di 1-0, 3-2), le sorprese nella
prima fase dei gironi di Champions, le parità cercate nelle eliminazioni per
arrivare ai supplementari (involontaria, e giudicata eccessiva da Simone una
volta misurata: la terza abitudine che giudica troppo forte). Schema comune: **si stimano** (altrimenti
sporcano le forze), **si congelano**, e si espongono come cursori da 0 a 1:
1 = l'abitudine come stimata (il valore neutro, quello che riproduce lo
storico), 0 = spenta. L'autore sceglie se il simulatore le riproduce. Sono
implementati i cursori dei conteggi, dello scarto e delle eliminazioni (η);
quello delle sorprese in Champions (rotazione) non ancora.

- Spegnere un cursore non riporta al modello precedente: le forze sono stimate
  con il termine. Esempio: "sorprese in Champions" a 0 dà le forze nuove senza
  attenuazione, cioè gironi più prevedibili di qualunque stagione giocata.
- Dove l'autore si è espresso esplicitamente, la direzione è coerente in
  quattro occasioni (più goleade; meno 3-1 e 2-0, già corretti a mano nelle
  stagioni recenti; sorprese in Champions; partite squilibrate meno scontate):
  **meno determinismo e meno stile del suo storico**. Non vale per tutto lo
  stile: i pesi sullo scarto con segno (passo 3, 10.14) mostrano che la
  correzione dello scarto di 2 è quasi completa sulle vittorie in casa (2-0,
  3-1, quelle nominate), mentre sulle vittorie in trasferta (0-2, 1-3) la
  preferenza per lo scarto di 2 è **cresciuta** nelle stagioni recenti. Accanto
  alle correzioni consapevoli ci sono abitudini non esaminate che vanno in
  senso opposto. Quando un parametro può essere esposto o fissato, il default
  è esporlo: non perché la direzione delle preferenze sia una, ma perché non
  lo è.

### 10.14 Passo 3: bersaglio e criterio di arresto

- **Bersaglio della fedeltà.** Lo stile di scrittura è cambiato di proposito:
  dalla S10 più 1-0 (osservati/attesi da 0,5–0,7 a 0,84–0,97), meno scarti di
  2 (da 1,43 a 1,16), dispersione da 0,59 (S1) a 0,79 (S12). La fedeltà piena
  dei cursori si stima con **pesi sulle stagioni esponenzialmente
  decrescenti** verso il passato; le stagioni di validazione sono quelle
  recenti. La scelta di K (fatta su 6 coppie di stagioni lungo tutto lo
  storico) va rifatta così, e i pesi ristimati.
- **Scelta di K sulle stagioni recenti: K = 5, h = 4.** Bersagli S10, S11,
  S12 a una stagione avanti; pesi 0,5^((T − 1 − s)/h) sulle stagioni s < T
  (h = 4: circa 8,6 stagioni effettive); medie dal modello corrente. Il
  log-score fuori campione non distingue le varianti (K da 5 a 8, h da 1 a ∞:
  3 punti in tutto su circa 3500 prestazioni). **K = 5 per parsimonia**: quando
  due modelli sono empiricamente indistinguibili il più semplice è il default.
  Log-score (K = 5 è il migliore, di 1,6 punti) e tabella dei conteggi sono
  non-obiezioni, non argomenti: lo sforamento di K ≥ 6 sui 4 gol (circa 60,5
  prestazioni a stagione contro 68,3, z ≈ 1,6) è compatibile col caso, perché
  la banda per classe è di circa un sigma (vedi il criterio di arresto sotto).
  Pesi per la S13 con le sole marginali: γ_2..γ_5 = −0,274, −0,455, −1,141,
  −2,579, coda lineare oltre 5 (ristimati nella stima congiunta).
  Il requisito precedente "pesi liberi che coprano 5 e 6 gol" (K = 7, scelto
  su tutto lo storico) è **superato, non allentato**: nasceva dal deficit di
  goleade su tutto lo storico, dove i log-pesi accelerano e una retta tirata
  dal quinto gol penalizza troppo poco il sesto e il settimo. Con il bersaglio
  spostato sulle stagioni recenti la curva è più piatta (dispersione 0,72–0,78
  contro 0,59 delle prime stagioni), l'estrapolazione lineare basta, e la
  verifica diretta lo conferma: prestazioni da 6 gol 2,2 previste contro 2,3
  osservate a stagione.
- **Fedeltà 1 = fit pesato sulle stagioni recenti.** L'estremo t = 1 dei
  cursori è la stima congiunta con i pesi sulle stagioni (h = 2 comune a
  conteggi e scarto, bersaglio S13, 5,66 stagioni effettive), non quella su
  tutto lo storico. È questo l'oggetto che si salva con la stima
  (configurazione → "distribuzione", `congiunta.FedeltaPiena`) e su cui si
  calcola la colonna "posizione dei cursori" del pannello.
- **Struttura scelta (modello congiunto).**
  p(x, y) ∝ Pois(x; a*) Pois(y; b*) · exp(w_c(x) + w_t(y) + ψ(x − y)), con
  (a*, b*) risolti in 2-D perché E[x] = λ_c ed E[y] = λ_t restino esatte.
  - Pesi sui conteggi separati per casa e trasferta, K = 5 ciascuno, γ_0 =
    γ_1 = 0 su ciascun lato (le due coppie di direzioni affini sono assorbite
    da normalizzazione e medie interne, verificato numericamente).
  - Pesi sullo scarto con segno, M = 4: ψ_0 = 0 e ψ_{+1} = ψ_{−1} (il termine
    c·(x − y) è assorbito dalle medie interne: non duplica il fattore campo).
  - Stima **congiunta**, non a stadi: aggiungere ψ sposta γ_3 da −0,45 a
    −0,66 (2,7 errori standard; correlazioni canoniche fra i blocchi 0,63 /
    0,37 / 0,18 / 0,04) e la stima a stadi perde 8 punti fuori campione.
  - Contesto del turno: un termine η sulle celle che mandano ai supplementari
    (x − y = d) nelle partite a eliminazione, a medie esatte, stimato con la
    forma (vedi "Parità cercate nelle eliminazioni" sotto). La distribuzione
    di una partita dipende dalle due medie **e dal contesto** (tipo,
    profondità del turno, d), che il motore passa partita per partita.
  - Partite ai rigori senza 90' scritto: contributo log Σ_j p(a − j, b − j) ·
    p_sup(j, j); forma e supplementari si stimano alternando (3 giri).
  - Perché questa struttura (residui di ψ simmetrico su S10–S12): vittorie in
    casa di 2 gol sovrastimate (z −2,9), in trasferta sottostimate (z +2,4);
    3 gol in casa sovrastimati in ogni variante con pesi comuni (117 contro
    98,5 a stagione, z −3,4: 3-0, 3-1, 3-2). Log-score fuori campione (S10–S12,
    stima congiunta, M = 4; ottimistici per selezione, vedi sotto):

    | | h = ∞ | 4 | 2 | 1 | 0,5 |
    |---|---|---|---|---|---|
    | ψ = 0 (K5 indipendenti) | −5047,0 | | | | |
    | ψ simmetrico | −5034,3 | −5027,7 | −5024,9 | −5023,9 | −5024,1 |
    | ψ con segno | −5029,1 | −5023,1 | −5021,1 | −5022,0 | −5026,1 |
    | con segno + lati | −5026,2 | −5019,9 | **−5017,7** | −5018,4 | |

    La memoria conta sugli scarti (8–10 punti fra h = ∞ e l'ottimo) molto
    più che sui conteggi (1,5). M = 4 batte M = 3 di 8 punti, M = 5 è
    uguale. Σz² sui 15 punteggi: 76,8 (ψ = 0), 40,7, 31,6, 20,3.
  - Curva a fedeltà 1 (S13, con η): log-pesi γ_2..γ_5 in casa −0,182,
    −0,571, −0,926, −2,203, in trasferta −0,503, −0,656, −1,541, −2,637;
    ψ_|1| −0,029; ψ_{+2..+3, ≥+4} 0,170, 0,188, −0,382; ψ_{−2..−3, ≤−4}
    0,573, 0,224, −0,691. Senza η (stima 3) ψ_|1| era −0,097: il "deficit di
    vittorie di un gol" era in buona parte il trasferimento 1 → 0 delle
    eliminazioni assorbito dalla forma comune. **Non si riportano errori standard dei singoli
    coefficienti**: i pesi adiacenti dello stesso lato sono correlati fino a
    0,94 (casa 0,88/0,93/0,94, trasferta 0,80/0,84/0,78), quindi i singoli γ
    sono mal determinati mentre la curva è ben determinata, e un γ "non
    significativo" direbbe qualcosa della parametrizzazione, non dei dati.
    L'incertezza si riporta sulle quantità osservabili: frequenze previste per
    classe con errore delta dalla covarianza sandwich
    (`congiunta.frequenze_previste`; gli errori sandwich sono circa 1,46 volte
    quelli dell'hessiana pesata, come atteso da √(12/5,66)). Sul calendario
    della S12 (588 partite), partite per stagione, fedeltà 1 (errore) contro
    Poisson: 0-0 15,6 (1,0) / 25,8; 1-0 33,6 (1,7) / 44,5; 3-1 43,9 (2,2) /
    30,7; scarto 2 173,0 (4,6) / 133,2; scarto ≥ 5 6,8 (0,5) / 22,3; 3 gol in
    casa 104,2 (3,3) / 88,7; 5 gol in trasferta 2,3 (0,4) / 7,9. Errori
    relativi fra 1% e 8%, 16% solo per le classi da 1–2 partite a stagione.
  - Unico contrasto riportato sui coefficienti, perché identificato
    dall'ancoraggio e con una lettura diretta (asimmetria dello scarto di 2):
    ψ_{−2} − ψ_{+2} = 0,40, z 2,8 (con e senza η). Al calare di h, ψ_{+2} va da 0,12 a −0,03 e
    ψ_{−2} da 0,42 a 0,70: la correzione dello scarto di 2 è quasi completa in
    casa, mentre in trasferta la preferenza è cresciuta (10.13).
- **Criterio di arresto, fissato prima di stimare.** Per i 15 punteggi più
  comuni e per la distribuzione dello scarto, la frequenza prevista fuori
  campione deve stare entro il più largo fra ±10%, ±2 partite a stagione e
  √Σp(1−p)/√n, con la somma sul calendario e n il numero di stagioni di
  validazione. La deviazione standard fra le stagioni **non** è il pavimento
  giusto: contiene la deriva di stile (1-0: 15,6 partite contro 6,9 della sola
  variabilità casuale).
  **Rivisto dopo la stima di ψ.** Per molte classi la banda è l'errore
  standard della media su tre stagioni, cioè circa un sigma: "tutte le classi
  entro la banda" non lo passa quasi mai nemmeno il modello vero (in media 4,9
  sforamenti su 21 classi, 95° percentile 8). Criterio primario: **Σz² sui 15
  punteggi più comuni** (z = (osservato − previsto)/√Σp(1−p), medie su S10–S12),
  confrontato con la sua distribuzione nulla; il numero di sforamenti delle
  bande resta come descrittivo. Nulla per bootstrap parametrico che ripete la
  procedura fuori campione: per ogni bersaglio T si simulano le stagioni ≤ T dal
  modello stimato su < T, si ristima la forma sulla replica con gli stessi
  pesi, si prevede la replica di T (medie fisse come nella procedura osservata;
  struttura fissa, la selezione non è ripetuta; ristima con tre passi di
  Newton a hessiana fissa, entro 0,1–0,26 errori standard dalla stima
  completa). Fuori campione la ristima *allarga* la nulla (aggiunge la
  variabilità della stima alla previsione): Σz² medio 15,9 con ristima contro
  14,5 senza; ignorarla penalizzerebbe il modello. Modello scelto: Σz² 20,2,
  p = 0,22 (sforamenti 8, p = 0,08; Σz² sullo scarto, 6 classi, 5,9, p = 0,47).
  L'ottimismo da selezione (h, M, segno, lati e K scelti su S10–S12) non è nella
  nulla: controllo a parte selezionando su S10–S11 e verificando su S12 una
  volta, senza riselezionare. La struttura scelta su S10–S11 è prima anche su
  S12 (su 27 varianti), quindi nessun artefatto grossolano. I guadagni di
  log-score su S10–S12 restano stime ottimistiche e non vanno citati come
  imparziali.
- **Cursori della distribuzione.** Tre, separati: pesi sui conteggi, pesi
  sullo scarto e parità cercate nelle eliminazioni (η), ciascuno moltiplicato
  per t ∈ [0, 1] (0 = Poisson / nessun eccesso, 1 = stima; le medie restano
  esatte in ogni posizione). Accanto, la tabella delle
  frequenze per stagione (vittorie casa/pareggi/trasferta, 0-0, 1-0, 2-0, 3-1,
  3-2, scarti 1, 2 e ≥ 5, squadra con ≥ 7 gol) in tre colonne: posizione dei
  cursori e Poisson sul calendario da simulare con le forze correnti, storico
  sulle stagioni recenti. Calcolata analiticamente, non per simulazione; dove
  serve un'incertezza è quella delle frequenze (errore delta), mai quella dei
  coefficienti. Fra gli indicatori, per le partite a eliminazione del
  calendario: **supplementari e rigori attesi nella posizione corrente dei
  cursori** (`congiunta.indicatori_eliminazione`; gara secca, ritorno con
  andata giocata, ritorno con andata da simulare), accanto a fedeltà 1 e
  storico. Nello stesso pannello gli indicatori del centrocampo (10.4).
  **Corrispondenza leggibile fra cursori e righe**: con tre leve il pannello
  dichiara per ogni riga quale cursore la muove (per esempio raggruppando le
  righe sotto il proprio cursore, o con un'etichetta per riga), calcolata, non
  scritta a mano: per ogni riga la variazione fra t = 0 e t = 1 di ciascun
  cursore, con gli altri fermi. Righe e cursori: conteggi (0-0, ≥ 7 gol, gol
  per lato) → pesi sui conteggi; scarti 1, 2, ≥ 5, 2-0, 3-1 → pesi sullo
  scarto; **supplementari e rigori → solo il terzo cursore** (η): i primi due
  li muovono di pochi punti percentuali (rigori sullo storico da 60 a 65 a
  η = 0), η da 60 a 86. Senza questa corrispondenza tre leve diventano
  tentativi a caso.
- **Supplementari.** κ_tie e r si stimano a fedeltà piena (con gli stessi
  pesi sulle stagioni, a distribuzione al 90' fissata) e restano fissi. r =
  0,601 (errore sandwich su log r 0,15), κ_tie = 0,299 (0,25) con η (0,605
  e 0,301 senza: η non li tocca, sono stimati sulle partite arrivate ai
  supplementari); senza pesi 0,705 e 0,423, con il 90' Poisson del modello
  della media 0,721 e 0,433. Il calo è nei dati: supplementari finiti ai
  rigori 0,36–0,41 in S1–S6, 0,27 in S10–S12. Tenerli fissi è
  un'approssimazione più grossa di quanto sembrasse, ma i cursori della forma
  li toccano poco: con le medie esatte la probabilità di parità al 90' quasi
  non dipende dalla forma (pareggi S12: 119,7 a fedeltà 1, 122,3 Poisson).
  Quello che muove supplementari e rigori è η. Sulle 1127 partite a
  eliminazione dello storico (osservati 304 supplementari, 100 rigori):
  fedeltà 1 295,2 e 86,2; η a 0,5 248,5 e 72,6; η a 0 206,2 e 60,2; forma
  Poisson con η 309,0 e 89,8. In S10–S12 (82 e 22): 77,4 e 24,0 a fedeltà 1,
  54,4 e 16,8 con η a 0. Quota rigori/supplementari circa 0,29 in ogni
  posizione (osservata 0,33; 0,31 contro 0,27 in S10–S12).
- **Parità cercate nelle eliminazioni (η).** Senza termine di contesto il
  modello prevede troppo pochi supplementari, in ogni posizione dei cursori:
  215 contro 304 osservati sullo storico, 56,6 contro 82 in S10–S12. Parità
  al 90' (o totale pari al ritorno) previste contro osservate: fase a punti
  1062,6 / 1130 (z +2,3), gara secca 164,0 / 221 (z +5,0), ritorno 50,6 / 83
  (z +4,9); osservati sopra i previsti in 19 delle 20 fasi più numerose. È una
  firma d'autore (10.13), involontaria secondo Simone, che la giudica
  eccessiva ("sono stato troppo generoso"): ci si aspetta che il cursore
  venga messo sotto la stima.
  - Perché ψ non lo cattura: le eliminazioni sono il 16% delle partite, e un
    eccesso del 35% al loro interno vale meno del 6% sul totale. Non è solo
    diluizione, però: senza η l'eccesso **filtrava nella forma comune** (pareggi
    della fase a punti in S7–S12 sovrastimati, 518 contro 555,6, z −1,8; con η
    529, z −0,5; ψ_|1| da −0,097 a −0,029). η è un termine di contesto, non
    una correzione di ψ, e i due non sono in conflitto.
  - Distribuzione completa dello scarto prima di stimare (|x − y − d|,
    osservati / previsti senza η): nessuna polarizzazione. In gara secca
    l'eccesso sullo 0 (221 / 164) è compensato dal deficit sull'1 (181 / 254,
    z −5,6), con scarti larghi esatti (≥ 4: 34 / 33,9) e nessun eccesso di
    vittorie larghe del favorito (≥ +3: z −0,3 / +1,3 / +0,2 per livello): è
    un trasferimento 1 → 0. Nei ritorni l'eccesso sullo 0 (83 / 50,6) va con un
    **deficit** di totali decisi di 4 o più (36 / 61, z −4,4): i ritorni sono
    tenuti vicini al totale pari.
  - Specificazioni confrontate fuori campione (protocollo delle altre scelte:
    bersagli S10–S12, h = 2, log-score del 90'; somme di differenze appaiate
    per partita contro nessun η): η comune +6,0 (t 2,05); separato gara secca /
    ritorno +5,8 (η 0,505 e 0,525); per profondità del turno su tre livelli
    +6,3 (primi turni 0,558, ottavi 0,724, dai quarti 0,327), su due +5,7.
    Le varianti sono indistinguibili fra loro (|differenza| ≤ 0,5, t < 0,7):
    **η comune per parsimonia**. Il gradiente grezzo 35% / 64% fra gara secca e
    ritorno non sopravvive alla stima (stesso η, la differenza viene dalle
    probabilità di base diverse); la profondità non ha il gradiente che Simone
    ricordava ("dagli ottavi, soprattutto dai quarti"), dai quarti è anzi il
    livello più basso.
  - Valore a fedeltà 1: η = 0,528 (0,109), rapporto di quote 1,70 sulla cella
    che manda ai supplementari, z 4,8. Unico coefficiente di cui si riporta
    l'errore: è un parametro solo, con lettura diretta.
  - **A η = 0 il simulatore non ignora che le eliminazioni sono combattute.**
    Le squadre che si affrontano nei turni a eliminazione sono più vicine
    (|λ_c − λ_t| medio 0,78 nelle gare secche contro 1,00 nella fase a punti),
    quindi già a η = 0 la parità al 90' è più probabile (0,197 contro 0,180).
    η misura solo l'eccesso oltre quello che le forze spiegano (osservato
    0,279).
  - Residui con η comune (storico, osservati / previsti per |x − y − d|): gara
    secca 0: 221 / 220,8, 1: 181 / 222,3 (z −3,3), 2: 243 / 210,1 (z +2,7);
    ritorno 0: 83 / 70,9 (z +1,7), ≥ 4: 36 / 62,7 (z −4,6). η sposta la massa
    proporzionalmente, mentre i dati la tolgono dall'1: la metà "1 → 0" del
    fenomeno resta. **Limiti noti, non corretti (deciso)**, con la traduzione
    in partite per stagione: statisticamente chiari, praticamente piccoli,
    quindi non valgono parametri.
    - Gare secche, scarto 1 sottostimato e scarto 2 sovrastimato: 181 contro
      222,3 e 243 contro 210,1 su 12 stagioni, cioè circa 3,4 partite a
      stagione spostate dall'1 al 2 (4,3 in S7–S12, su circa 66 gare secche a
      stagione). Un secondo termine sullo scarto 1 nelle gare secche (−0,455,
      errore 0,149) li toglie e guadagna +3,6 fuori campione (t 1,44), ma
      scelto su S10–S11 perde su S12 (−0,8), fallendo il controllo pulito, e
      con esso η comune scende a 0,339 e il residuo dei ritorni sullo 0 sale a
      z +2,8: servirebbero di nuovo η separati, un parametro che ne chiede altri
      due.
    - Ritorni lontani dal totale pari: totali decisi di 4 o più 36 contro 62,7,
      circa 2,2 qualificazioni larghe in meno a stagione (2,1 in S7–S12, su 28
      ritorni a stagione). Il termine dedicato vale −0,58 con errore 0,47 e
      nessun guadagno fuori campione.
  - Riconciliazione con il residuo del favorito (10.12: +0,25, z 2,0 nel
    quintile alto del divario nelle eliminazioni dirette): non contraddice gli
    scarti larghi "esatti" delle gare secche. Il primo è condizionato a un
    divario di forza grande, il secondo è marginale su tutti i divari; le
    eliminazioni accoppiano per lo più squadre simili, quindi i pochi casi
    molto squilibrati non spostano la distribuzione marginale. Due sezioni
    diverse dei dati, entrambe vere.
  - Lezione di metodo (10.11): il gradiente grezzo 6% / 35% / 64% (fase a
    punti / gara secca / ritorno) sembrava descrivere un meccanismo, ma era un
    artefatto di baseline: eccessi relativi su probabilità di partenza
    diverse, che un parametro solo produce da sé. Gli eccessi relativi si
    confrontano dopo la stima, non prima.
  - Rigori: 86 previsti contro 100 osservati a fedeltà 1, dentro il rumore
    (con 100 eventi l'incertezza è circa 10). È la quantità da guardare nella
    validazione del motore, dove molte stagioni simulate la risolvono.
  - Interfaccia: la distribuzione riceve il contesto (`congiunta.Contesto`:
    tipo, profondità, d). Nei ritorni d dipende dall'andata, quindi il motore
    simula l'andata, calcola d e poi il ritorno; il pannello calcola
    P(supplementari) di un ritorno con andata da simulare come
    Σ_k P_and(k) P_rit(k | d = k).

### 10.15 Motore: progetto (deliverable 3)

Decisioni confermate da Simone (16–17/11/2026) e controlli fatti prima del
codice. Il motore è `backend/src/simulazione/motore.py`, modulo puro: riceve
le partite da simulare con il loro contesto, restituisce le stringhe dei
risultati; la scrittura nel DB è a parte.

- **Contrassegno delle partite generate.** Colonna `partite.origine`, NOT
  NULL con vincolo CHECK sui valori ammessi (un errore di battitura non crea
  una categoria che il filtro della stima non intercetta): 'manuale',
  'motore', 'simulata_corretta' (generata e poi corretta a mano: esclusa
  dalla stima come le simulate, perché le correzioni riguarderebbero solo i
  risultati proposti dal modello che non piacciono; confermato da Simone).
  Migration 006 più creazione all'avvio (`db._ensure_origine`). Le righe
  esistenti sono marcate 'manuale' esplicitamente in migration, non lasciate
  nulle. Nessun valore predefinito: ogni percorso di scrittura dichiara
  l'origine, con un test per ciascuno.
  - Upload del file Excel di stagione: 'manuale'.
  - Calendario generato dall'app (`sostituisci_partite_competizione`):
    'manuale' con risultato vuoto (rifiutato se non è vuoto); la stima scarta
    comunque le righe senza risultato.
  - Correzione a mano (`aggiorna_risultato`): un risultato del motore diventa
    'simulata_corretta' (e lo resta), gli altri 'manuale'; lo stesso testo di
    prima non cambia l'origine. Squadra sostituita nel tabellone: risultato
    azzerato, la riga torna 'manuale'.
  - Motore: `scrivi_risultati_motore`, unico percorso, 'motore'.
  - Export JSON: include `origine` (tutte le colonne). Import: l'origine
    viene dal file; se il file non la indica (export precedenti al simulatore)
    va dichiarata nella richiesta, e la pagina chiede conferma esplicita
    ("importare tutte le partite come scritte a mano?"), altrimenti 400. Così
    simulare, esportare, ritoccare e reimportare non fa rientrare le simulate
    come manuali.
  **La lettura per la stima filtra origine = 'manuale'**
  (`db.leggi_partite_per_stima`; anche `dati.carica_partite` scarta le righe
  di altra origine prima di calcolare l'impronta, così la stima da un export
  JSON ha la stessa impronta di quella dal DB): senza il filtro una
  ri-stima imparerebbe dai propri output e confermerebbe le proprie
  assunzioni, senza lasciare tracce visibili. Dopo la migration sul DB vero:
  7082 partite 'manuale' e impronta del dataset di stima uguale a quella
  della stima 4 (86aae773…).
- **Regola dei supplementari: una funzione sola**, condivisa da `dati.py` e
  dal motore (si estrae da `contesti_supplementari` la regola per una
  partita: fase a punti e andata mai; gara secca d = 0; ritorno d = u − v
  dall'andata). Confermata da Simone, anche il fatto che non tutte le
  partite li prevedono.
- **Distribuzione al 90'.** `distribuzione_corrente(leggi_stima())` e
  `ModelloCongiunto.con_cursori(t_conteggi, t_scarto, t_eliminazioni)`, con il
  `Contesto` della partita. λ dal modello della media corrente con i valori
  manuali di `forze_squadra` dove ci sono (campo neutro, rotazione in
  Champions); il centrocampo (10.4) entrerà nelle λ nel suo passo, senza
  cambiare l'interfaccia del motore.
- **Supporto dimensionato da λ, medie esatte senza condizioni.** Y per
  partita: il primo dei gradini 16, 24, 32, 48, 64, 96, 128, 192, 255 con
  massa sul bordo < 10⁻¹⁴ (un gradino su cui la media è irraggiungibile si
  salta). La coda lineare dei log-pesi continua oltre i 30 gol della forma
  1-D; fuori dalla griglia 1-D ([0,1; 10]) l'inversione parte dalla
  condizione di moda e usa passi di Newton limitati a 1 in log (mai attivi
  nel campo delle stime). Verificato da 0,005 a 40 gol attesi.
  L'inversione tiene E[x] = λ_c ed E[y] = λ_t esatte sul supporto scelto. Con modifiche plausibili λ resta sotto 5 e il troncamento
  a 16 è irrilevante; lo si fa perché rende incondizionata l'invariante su
  cui si reggono i cursori, invece di limitare l'editor. Test a λ estremi
  (13 e oltre: l'editor delle forze non ha ancora limiti).
- **Estrazione e determinismo.** Invariante documentato: si estrae x dalla
  marginale (ordine 0, 1, 2, …) e poi y | x, per inversione della funzione di
  ripartizione con un uniforme ciascuno. Così allargare il supporto aggiunge
  celle solo in coda e, a parità di seme, non cambia i punteggi già estratti
  salvo nelle code. Generatore numpy PCG64 per partita, da
  `SeedSequence([seme, parole])` con le parole da SHA-256 di identificativi
  stabili: stagione, competizione, giornata (turno e andata/ritorno), id delle
  due squadre (mai i nomi, che cambiano con la rinomina). Mai `hash()` di
  Python (cambia a ogni processo con PYTHONHASHSEED: un test lo verifica in un
  processo separato), mai l'id della riga o la posizione in una lista. Ogni
  partita consuma sempre 6 uniformi nello stesso ordine. Simulare una
  partita, una giornata o la stagione intera dà gli stessi risultati, in
  qualunque ordine. Nessuna promessa fra versioni diverse di numpy.
- **Andata e ritorno.** Il motore simula l'andata, ne ricava d e poi il
  ritorno con quel contesto: la distribuzione del ritorno dipende
  dall'andata (η, 10.14).
- **Supplementari.** Incrementi Pois(r λ/3) per lato con le celle in parità
  × κ_tie, rinormalizzati: esattamente il modello stimato (10.3), con r e
  κ_tie della distribuzione corrente. Il messaggio del 17/11 indicava la
  forma alla posizione dei cursori; a 0,35 gol per squadra le due
  distribuzioni coincidono quasi (la forma agisce dai 2 gol in su), quindi si
  tiene quella con cui r e κ_tie sono stati stimati. P(4 o più gol nei
  supplementari) ≈ 0,5%, nello storico zero: la coda sottile descritta da
  Simone è già quella del modello. Il parametro che conta è κ_tie.
- **Rigori.** Vincitore con probabilità 0,5 (parametro esposto, non
  stimato). Punteggio della serie estratto dalle serie dello storico
  condizionatamente a chi vince (coppia vincente-perdente). Controllo di
  validità fatto: le 100 serie dello storico sono tutte possibili (si fermano
  appena decise; a oltranza scarto esattamente 1), nessuna scartata.
  Distribuzione: 4-2 e 4-3 22 ciascuna, 3-2 17, 5-3 14, 5-4 8, 6-5 5, 3-1 4,
  9-8 e 7-6 3, 8-7 e 3-0 1. In casa 50 vittorie su 100.
- **Notazione delle partite generate: forma completa.** `a-b` nei
  regolamentari; `a-b [c-d]` ai supplementari (a-b a fine supplementari, c-d
  al 90'); ai rigori sempre `a-b [c-d] (x-y)`, anche senza gol nei
  supplementari, perché il motore conosce il 90' che ha generato. Nei
  ritorni, come nello storico, a-b è il punteggio di quella partita a fine
  supplementari, i gol dei supplementari contano nel totale, i rigori fra
  tonde. Niente asterisco (nello storico è informativo e usato in 20 partite
  su 7082). Il formato combinato è già letto da `dati.parse_risultato`,
  `main._winner_of_match` e `parsePenalties` del frontend (primo punteggio
  = finale, tonde = rigori). Unico cambiamento al parser: il vincolo "il
  formato combinato si scrive solo se i supplementari hanno avuto gol"
  (dalla 10.3) cade, perché il motore scrive `1-1 [1-1] (4-3)`; resta che i
  gol dei supplementari siano in parità. Lo storico non lo usa, quindi la
  sua lettura non cambia.
- **Lo storico non si tocca (deciso, da non riaprire).** Nelle 88 partite ai
  rigori senza quadre il 90' non è noto: per questo esistono le osservazioni
  censurate e `candidati_90`. Riempirlo trasformerebbe un dato mancante,
  trattato correttamente, in un dato fabbricato con precisione falsa, e il
  valore verrebbe dal modello stesso, che poi stimerebbe su di esso
  confermando le proprie supposizioni.
- **Test di andata e ritorno sulle stringhe vere.** Per partite reali dello
  storico (gara secca, ritorno con e senza supplementari, rigori) il motore
  riceve lo stesso contesto, e la stringa che produce deve essere letta dalle
  funzioni esistenti con la stessa convenzione dello storico: stesso
  vincitore, stesso totale nei ritorni, 90' coerente con la regola dei
  supplementari.
- **Validazione del motore** (test in `tests/test_motore.py`, stagioni
  simulate fuori dai test).
  - Estrazioni: 10⁵ per tre accoppiamenti (gara secca, fase a punti
    sbilanciata, ritorno con d = −1) e per i supplementari, χ² con le code
    accorpate (attese < 5) contro la tabella teorica, soglia z di
    Wilson–Hilferty < 3,5; medie entro 4 errori Monte Carlo, anche a λ = 13,
    25, 40 e 0,02.
  - Rilettura: ogni stringa prodotta si rilegge con `parse_risultato` (finale,
    90', rigori, candidati), con `_winner_of_match`, `_aggregato_vincitore` e
    `_winners_by_ordine` dell'app (test nell'immagine), e con la convenzione
    dei ritorni dello storico: ritorni e gare secche di S10–S12 rigenerati con
    l'andata reale, chi passa ricalcolato dal totale scritto e dai rigori.
  - Riproducibilità: stesso seme, stessi risultati per partita, giornata e
    stagione, in qualunque ordine; semi uguali in un processo con un altro
    PYTHONHASHSEED.
  - Stagioni simulate (400 repliche, andate simulate, fedeltà 1 sul campione
    congelato): supplementari sulle eliminazioni di tutto lo storico 287,0
    (sd 14,8) contro 304 osservati, z +1,15; in S10–S12 76,5 (7,2) contro 82.
    Rigori 83,8 (8,4) contro 100, z +1,93; **in S10–S12 23,9 (4,4) contro
    22**. Lo scarto dei rigori sta nelle stagioni vecchie: κ_tie è stimato con
    i pesi verso le recenti (0,30 contro 0,42 senza pesi), e la quota di
    supplementari finiti ai rigori è scesa da 0,36–0,41 a 0,27 (10.14). È la
    deriva voluta del bersaglio, non un difetto del motore: la questione
    "86 contro 100" è chiusa. Tabella dei 15 punteggi più comuni su S10–S12
    (90', partite non ai rigori): Σz² 9,6 contro una nulla calibrata sulle
    repliche (media 15,1, 95° percentile 24,9), p 0,84. In campione (la
    fedeltà 1 usa S10–S12), quindi ottimistico: la verifica fuori campione è
    quella della 10.14 (Σz² 20,2, p 0,22).

### 10.16 Endpoint di simulazione (deliverable 4)

Decisioni confermate da Simone e dal revisore (17–18/11/2026). Codice in
`backend/src/main.py` (sezione "Simulazione"), `backend/src/db.py`
(operazioni, registro) e `backend/src/simulazione/servizio.py` (stima
corrente, forze, simulazione di righe). Migration 007.

**Endpoint.** Tutti in POST, tutti con `anteprima` e `impronta`.

| Endpoint | Che cosa fa |
|---|---|
| `/api/simula/partita` | simula o risimula una partita per id; rifiuta le partite scritte a mano |
| `/api/simula/giornata` | simula le partite non manuali di una giornata (riempie gli slot, risimula le simulate) |
| `/api/simula/stagione` | un turno alla volta, con `max_turni` facoltativo |
| `/api/simula/annulla` | giornata (con competizione) o stagione |

**Invariante: il motore non tocca mai una partita scritta a mano.** "Scritta a
mano" significa risultato non vuoto con origine `manuale` o `simulata_corretta`
(un risultato simulato e poi corretto a mano è dell'autore quanto uno scritto
da zero; dal 05/12/2026, prima contava solo `manuale`). Una manuale vuota è
uno slot di calendario (così le segna `sostituisci_partite_competizione`), e
riempirla è il compito del motore.

- *Controllo a valle, non a monte.* Ogni scrittura del simulatore passa da
  `db.operazione_motore`, una transazione. Prima del commit
  `_verifica_manuali` confronta tutte le partite con l'istantanea iniziale.
  Se una manuale con risultato è cambiata o sparita, per qualunque via
  (scrittura diretta, azzeramento, turno cancellato, invalidazione a
  cascata), l'operazione si annulla e il 409 la elenca. Si verifica il
  risultato, non l'intenzione: regge anche per conseguenze che nessuno ha
  previsto.
- *Strutturale.* Le funzioni che scrivono per il motore
  (`scrivi_risultati_motore`, `azzera_risultati`, `elimina_giornate`, i
  tentativi) sollevano `FuoriOperazione` fuori da un'operazione. Un test
  enumera le rotte `/api/simula/*` e verifica che ciascuna passi da
  `_verifica_manuali`: una rotta nuova senza il suo caso nel test lo fa
  fallire.
- *Anche il percorso manuale.* `PUT /api/partite/risultati` (scrittura,
  propagazione nei tabelloni, cancellazioni a catena verso Silver Cup,
  SuperCup e Cup of 10) gira in una transazione sola, `db.correzione_manuale`,
  con lo stesso confronto su tutte le partite di tutte le stagioni. Escluse
  solo le partite della richiesta; a quelle a cui la richiesta dà un
  risultato, però, nessuna conseguenza può cancellare o cambiare risultato e
  squadre. Se qualcosa di scritto a mano verrebbe toccato, niente viene
  salvato e il 409 elenca le partite salvate (quelle il cui risultato cambia),
  le partite toccate con stagione, competizione, turno, risultato ed effetto
  (cancellata, squadre cambiate, risultato azzerato) e dice di cancellarne
  prima i risultati, anche nello stesso salvataggio. Senza partite scritte a
  mano a valle la propagazione e la cascata restano quelle di sempre.
- *Chi passa il turno* (dal 05/12/2026). La propagazione copre solo i
  tabelloni fissi; un turno sorteggiato o costruito da una classifica (play
  off e ottavi della League, Turno 2 e ottavi della Galactic Cup, Final Four
  e spareggi della Kings League, Fase 2 e ottavi della Champions, Silver Cup,
  semifinali della SuperCup, ottavi e quarti della Cup of 10) resta con le
  squadre di quando è stato generato. `turni_da_rivedere(stagione)` confronta,
  per ogni turno già generato, l'insieme delle squadre presenti con quello che
  i costruttori dei generatori danno con i risultati di adesso (gli
  abbinamenti di un sorteggio non contano, solo chi c'è). È un calcolo puro:
  usa i costruttori interni, che non scrivono, ciascuno con un
  `random.Random(SEME_CONTROLLO_TURNI)` locale, quindi non scrive nel DB e non
  tocca lo stato casuale condiviso (test: due stagioni simulate con lo stesso
  seme, una con il controllo dopo ogni turno, danno le stesse partite e lo
  stesso stato casuale). Non si verificano un turno con un turno precedente
  incompleto, uno che il generatore rifiuta, e i primi turni che dipendono
  dalla stagione precedente (fase a gironi della League, Turno 1 della
  Galactic Cup, gironi della Kings League, Fase 1 della Champions): le
  dipendenze fra stagioni sono un'estensione a parte. Per competizione si
  segnala solo il primo turno che non corrisponde. Dopo un salvataggio a mano
  si controllano le competizioni che dipendono da quelle salvate
  (`DIPENDENZE_TURNI`: ciascuna da sé, la Silver Cup anche dalla Champions,
  SuperCup e Cup of 10 da tutto; le altre letture sono del cumulato fino alla
  stagione precedente, che il salvataggio non cambia). Se un turno da
  rivedere ha risultati scritti a mano: 409, niente salvato, con le partite
  salvate, il turno (chi entra, chi esce) e le partite scritte a mano da
  cancellare prima. Altrimenti si salva e la risposta ha `da_rivedere`; la
  pagina della coppa mostra il turno finché non si rigenera
  (`GET /api/turni-da-rivedere`). `POST /api/genera/rigenera-turno` cancella
  un turno da rivedere e i turni dopo della competizione, con ciò che ne
  dipende come nella cascata (SuperCup e Cup of 10; gli ottavi della Silver
  dalla Fase 2 della Champions), dentro `db.correzione_manuale`: mai una
  partita scritta a mano. Poi il turno si rigenera con il pulsante della
  coppa. Costo: un salvataggio tipico (una partita di una giornata della
  League, S15, 8888 partite) da 5 ms a circa 0,9 s di mediana, quasi tutto il
  ranking cumulato della stagione precedente che serve alla Cup of 10.

**Che cosa dipende da che cosa.** Risimulare equivale ad annullare da quel
punto in poi e simulare. Annullare e risimulare cancellano quello che dipende
dai risultati toccati:

- i turni successivi della stessa competizione, sorteggiati o abbinati da quei
  risultati. Una giornata dei gironi trascina tutto il tabellone a
  eliminazione;
- la SuperCup, se cambia una delle 4 coppe principali: dipende dalle finali e,
  per i sostituti, dal ranking stagionale parziale. Dalla stagione 15 anche
  se cambia la Galactic Silver Cup, i cui punti entrano in quel ranking;
- la Galactic Silver Cup (dalla stagione 15), se cambia la Champions Cup:
  tutta se cambia la fase 1, dagli ottavi se cambia la fase 2 (10.19);
- la Cup of 10, se cambia qualunque altra competizione: dipende dal ranking
  stagionale completo;
- il ritorno di un'andata risimulata viene azzerato, perché il suo contesto
  (lo scarto d) cambia. Se il ritorno è manuale, il controllo a valle rifiuta;
- la stagione s+1, sorteggiata dal ranking della s:
  - se ha risultati, l'operazione sulla s è rifiutata e il 409 dice di
    annullare prima la s+1;
  - se contiene risultati manuali, dice che la s non si può toccare finché ci
    sono;
  - se ha solo slot vuoti, il suo calendario viene cancellato.

Queste regole sono più severe della cascata manuale, che per esempio non
invalida la Cup of 10 per una giornata dei gironi. Lo sono perché il ranking
stagionale cambia davvero. L'anteprima le rende visibili.

**Annullamento.** Le partite `motore` tornano slot vuoti (origine `manuale`,
senza tentativo né simulazione); i turni che ne dipendono si cancellano. Le
simulate poi corrette a mano con un risultato sono scritte a mano: risimulare
le lascia come sono, annullarle è rifiutato con il 409 che dice di cancellarne
prima il risultato a mano. (Fino al 05/12/2026 l'operazione le includeva e le
elencava a parte in `corrette_perse` / `avviso_corrette`, ora rimossi; nel DB
vero non ce n'era nessuna.)

**Tentativo e seme.**

- La tabella `tentativi` tiene l'ultimo tentativo per chiave. La chiave di una
  partita è fatta di stagione, competizione, giornata e id delle due squadre;
  quella di un sorteggio di stagione, competizione e turno.
- Il contatore sopravvive alla cancellazione delle partite. Dopo un
  annullamento la nuova estrazione è quindi nuova, non la ripetizione della
  precedente.
- Il tentativo entra nel testo dell'hash dal numero 1 in poi: il tentativo 0 è
  la derivazione originale.
- La riga della partita salva il tentativo e la simulazione che l'ha prodotta.
  Stesso tentativo, stessa stima e stessi cursori danno lo stesso risultato.
- Il seme dei sorteggi dei turni generati durante una simulazione viene da
  SHA-256 di (seme, stagione, competizione, turno, tentativo).

**Registro `simulazioni`.** Non si cancella mai, come `stime_modello`.

- Ogni operazione vi lascia una riga: simulazioni, annullamenti e
  importazioni di partite del motore. La riga contiene stima, cursori, seme,
  ambito ed esito cumulato.
- Su Postgres un trigger vieta DELETE, TRUNCATE e la riscrittura di ogni
  campo tranne l'esito.
- Le partite annullate tornano vuote, ma la riga che le aveva prodotte resta.
- Il vincolo `ck_partite_provenienza` impone che una riga non manuale abbia
  una simulazione.
- All'importazione l'id di simulazione letto dal file non si conserva (rimanda
  al registro di un altro database): le righe del motore rimandano a una riga
  `importazione` di qui.

**Anteprima e impronta.**

- L'anteprima esegue lo stesso codice in una transazione annullata, quindi
  mostra anche i turni che verrebbero generati.
- Mostra le conseguenze, non solo i risultati: scritte, riscritte, azzerate,
  cancellate (simulate e slot di calendario), generate, corrette perse.
- L'impronta è SHA-256 di parametri, partite, tentativi e forze. La conferma
  con l'impronta dell'anteprima scrive esattamente ciò che si è visto; se
  qualcosa è cambiato, il 409 chiede di rifare l'anteprima.
- L'anteprima di una stagione gira tutta in una transazione.

**Stagione, un turno alla volta.** Un turno è ciò che un endpoint `*-round`
genera in un solo sorteggio: la fase a gironi è un turno. Ogni turno ha la sua
transazione e segue questi passi:

1. trova il primo turno da fare, nell'ordine League, Cup, Kings, Champions,
   SuperCup, Cup of 10;
2. lo genera col generatore dell'app, se manca;
3. simula gli slot vuoti, le andate prima dei ritorni;
4. verifica il turno:
   - ogni risultato è leggibile;
   - ogni eliminazione ha un vincitore, in gara secca o sull'aggregato;
   - nessuna squadra gioca due volte nella stessa giornata;
   - nei tabelloni fissi ogni vincitore sta nella sfida dopo;
5. fa il controllo a valle e il commit.

Altri comportamenti:

- Un'interruzione lascia solo turni completi, cioè uno stato raggiungibile
  anche a mano.
- I risultati manuali già presenti si usano come sono.
- Una competizione che non può andare avanti è riportata in `ferme`, con il
  messaggio del generatore.

**Forze di una stagione non stimata (per esempio la 13).** *Superato da
10.17.*

- Si usano le forze dell'ultima stagione stimata. È l'innovazione ε = 0, cioè
  il valore atteso della passeggiata casuale senza deriva. Oggi è il caso
  "senza estrazione" di 10.17, dichiarato nelle risposte.
- La regola "i manuali della 12 non si applicano alla 13" è superata
  dall'ordine di precedenza di 10.17: la 13 parte dalla forza *effettiva* della
  12, manuali compresi. Una stagione stimata non si simula (le sue partite sono
  scritte a mano), quindi un valore manuale su di essa può avere effetto solo
  sulle stagioni dopo.

**Cursore di deriva: requisito, non rifinitura.** Senza deriva, simulando più
stagioni in avanti le forze resterebbero ferme e la gerarchia si
cristallizzerebbe. Le classifiche oscillerebbero per l'estrazione dei gol, ma
nessuna squadra crescerebbe o crollerebbe: nessuna potrebbe avere un momento
come quello di Pullsar. È il difetto che il modello a forze variabili è stato
costruito per evitare.

- *Che cosa fa.* Il cursore moltiplica la scala dell'innovazione, non imposta
  valori:
  - a 0 le forze restano quelle di fine stagione;
  - a 1 si muovono quanto si sono mosse storicamente;
  - sopra 1 si muovono di più, e il cursore deve poter andare sopra 1.

  Le correzioni manuali in `forze_squadra` restano l'altro controllo: fissano
  i valori squadra per squadra.
- *Ampiezza al valore stimato.* La scala dell'obiettivo non riscalato è
  s = 0,03, con s² = σ²/φ (`Penalita.s`). L'innovazione di attacco e di
  difesa ha quindi deviazione standard σ = s·√φ ≈ 0,03·√0,73 ≈ 0,026 per
  componente. Attacco e difesa sono penalizzati separatamente, quindi la
  forza (att + dif) si muove di circa σ·√2 ≈ 0,036 a stagione (0,0357 col
  ricentraggio su 36 squadre).

  | Orizzonte | Movimento tipico della forza |
  |---|---|
  | 1 stagione | 0,036 |
  | 4 stagioni | 0,071 |
  | 12 stagioni | 0,124 |

  Il salto di Pullsar (+0,33 in S4 → S5) vale circa 2,7 volte il movimento
  tipico di dodici stagioni. Al valore stimato il campionato evolve, ma
  lentamente.
- *Come va implementato.*
  - ε si estrae una volta per stagione e per squadra, per attacco e difesa,
    gaussiano con scala `cursore · s·√φ`. Si usa s, mai s·m
    (`StimaDinamica.scala_innovazione`).
  - Si parte dalle forze della stagione precedente, anche se estratte a loro
    volta: così ogni stagione eredita la storia della precedente.
  - Dopo l'estrazione si ricentra, perché att e dif restino a somma zero in
    ogni stagione.
  - Il seme viene da identificativi stabili (stagione, id squadra, tentativo).
  - Il risultato si scrive in `forze_squadra` per quella stagione: le partite
    di tutta la stagione usano le stesse forze, che restano modificabili a
    mano.
  - Se ε si riestraesse a ogni partita, la passeggiata fra stagioni non
    vorrebbe più dire niente.

**Connessione di contesto.** Dentro `db.transazione()` tutte le funzioni di
`db.py` usano la stessa connessione. Le letture vedono così le scritture non
ancora committate, e la generazione di un turno (con i generatori esistenti,
invariati), la simulazione e la scrittura sono atomiche. Fuori da una
transazione ogni funzione apre la propria, come prima.

**La Kings League del campione e la prova sul DB vero.** Sul campione
congelato `_kings_membership(13)` dà leghe 14/13/9: mancano i ritorni degli
spareggi della S12 (10.8). La simulazione della stagione si ferma lì e lo
riporta in `ferme`; per arrivare a SuperCup e Cup of 10 il test usa una
composizione valida costruita a mano. Il percorso vero, che ricava le leghe
dai risultati, è stato quindi eseguito una volta da capo a fondo su una copia
del DB di produzione (18/11/2026): database temporaneo ripristinato dal backup
prima della 007, migrato e cancellato alla fine. Risultato:

- leghe della S13 16/12/8;
- 27 turni e 591 partite, come le stagioni storiche, con tutte le
  competizioni complete e ogni turno che passa la verifica;
- anteprima e conferma identiche partita per partita;
- leghe della S14, ricavate dalla S13 simulata, ancora 16/12/8;
- impronta delle partite manuali invariata (`86aae773…`, quella della
  stima 4);
- una riga nel registro, con la stima 4 e il seme 0, e 618 tentativi (591
  partite e 27 sorteggi).

**Validazione** (`tests/test_simula.py`: SQLite col campione e una stima vera
salvata come corrente, più la migration 007 su Postgres in uno schema
temporaneo):

- controllo strutturale: rotte enumerate; scritture fuori da un'operazione
  rifiutate;
- manuali rifiutate direttamente, con il messaggio. Rifiutate anche
  indirettamente: degli ottavi scritti a mano bloccano la risimulazione e
  l'annullamento di una giornata dei gironi, e né il DB né il registro
  cambiano;
- stagione s+1: 409 con l'ordine da seguire, poi annullamento possibile;
- risimulazione: il tentativo passa da 0 a 1 e l'estrazione cambia; il motore,
  chiamato a parte col tentativo 1, rifà lo stesso risultato; annullare e
  rifare usa il tentativo 1;
- anteprima: non scrive né registra nulla; la conferma con l'impronta scrive
  gli stessi risultati; un'impronta vecchia dà 409. L'anteprima elenca i
  turni cancellati e le corrette a parte;
- stagione intera: anteprima e conferma coincidono partita per partita
  (sorteggi inclusi); tutte le competizioni sono complete e ogni turno passa
  la verifica. Per arrivare a SuperCup e Cup of 10 il test usa una
  composizione delle leghe valida al posto di quella del campione. Un altro
  test verifica che, senza, la stagione si fermi dicendo perché;
- interruzione al terzo turno: restano i due turni completi e nient'altro;
  rilanciando si riparte dal turno dopo;
- importazione registrata, con l'id del file ignorato;
- semi: nessuna collisione fra (partita, tentativo) per i tentativi 0–3 di
  tutto lo storico; il tentativo 0 coincide con la derivazione originale.

### 10.17 Pannello delle forze e deriva (deliverable 5)

Decisioni confermate da Simone e dal revisore (18/11/2026). Codice in
`backend/src/simulazione/pannello.py` (endpoint), `servizio.RisolutoreForze`
(forze effettive, le stesse per motore e pannello) e `db.py`; migration 008.

**Si salva il dado, non la forza.** Per una stagione non stimata si salva, per
squadra, lo spostamento normale standard estratto (z_att, z_dif in
`forze_squadra`). La forza si ricostruisce quando serve:

  forza_s = forza effettiva_{s−1} + cursore_s · σ · z_s, per attacco e difesa

Così restano separate tre cose: da dove si parte, quanto il mondo può
cambiare, come è caduto il dado.

- Una nuova stima che sposta la stagione 12 sposta anche la 13, senza
  riestrarre.
- Muovere il cursore riscala la stessa estrazione: stesso mondo, più o meno
  mobile.

**Ordine di precedenza** per squadra e stagione:

1. il valore manuale della stagione;
2. il valore stimato, se la stima corrente copre la stagione;
3. la forza effettiva della stagione prima più la deriva estratta.

Conseguenze:

- Una correzione a mano nella 13 passa alla 14, che parte dalla forza
  effettiva della 13: "il caso propone, tu disponi".
- Lo stesso vale per l'ultima stagione stimata: un manuale sulla 12 passa alla
  13 (supera la regola di 10.16). Non cambia il passato, perché le partite
  della 12 sono scritte a mano e restano come sono; se non passasse, una
  correzione sulla 12 sarebbe inerte. Un manuale su una stagione stimata che
  non è l'ultima non ha effetto su nessuna simulazione, perché la stagione
  dopo usa la propria stima.
- *Avviso di propagazione.* Il pannello mostra, per la stagione che si
  modifica, a quali stagioni arriva la modifica, con l'elenco
  (`propagazione` in `GET /api/forze` e nella risposta della modifica). Una
  modifica che non arriva da nessuna parte lo dice. Altrimenti Simone potrebbe
  correggere la 12 pensando di sistemare il passato e ritrovarsi la 13
  cambiata.
- *Interazione con il filtro `origine`, da non scambiare per un difetto.* Le
  partite simulate sono escluse dalla stima, quindi la regola 2 si attiva solo
  per una stagione giocata a mano. Una stagione simulata non entra mai nella
  stima e le sue forze restano per sempre quelle estratte. È giusto: quei
  risultati sono stati prodotti dalle forze e non contengono informazione
  indipendente su di esse, quindi imparare da loro sarebbe il modello che
  conferma se stesso. Una stagione simulata non insegna niente al modello: se
  nella 13 simulata Pullsar domina, nella 14 non sarà più forte per questo. Nel
  lungo periodo una squadra cresce per meriti suoi solo se lo decide Simone, a
  mano.

**Estrazione.**

- Si fa una volta sola, quando si crea la stagione nel pannello, e resta
  salvata: le forze non cambiano a ogni caricamento della pagina.
- Una nuova estrazione si fa solo su richiesta esplicita («Estrai di nuovo»),
  con il tentativo successivo.
- Il registro `estrazioni_deriva` non si cancella mai (trigger su Postgres) e
  contiene stagione, base, stima, tentativo, seme, σ e cursore di allora. Seme
  e tentativo bastano a rifare l'estrazione.
- z si estrae in ordine di id squadra, con un seme da identificativi stabili.
  Poi si centra sulla media delle 36 squadre (la somma resta zero) e si
  moltiplica per √(36/35). Il centraggio riduce la varianza di 35/36: senza la
  correzione il σ realizzato sarebbe lo 0,7% sotto quello nominale.
- σ = s·√φ della stima corrente, per componente: 0,03·√0,721 = 0,0255 con la
  stima 4. Mai s·m.
- Le stagioni si creano in ordine, ciascuna dalla precedente.

**Stagione senza estrazione.** Gli endpoint di simulazione possono essere
chiamati prima che il pannello crei la stagione. In quel caso le forze sono
quelle della stagione precedente, cioè deriva nulla, e la risposta lo dichiara
(`forze.nota`). Nessun dado viene estratto in silenzio.

**Cursore di deriva: da 0 a 3, neutro 1** (1 = ampiezza stimata della
passeggiata casuale).

| Cursore | Forza: movimento a stagione | Forza: movimento su 12 stagioni |
|---|---|---|
| 1 | 0,036 | 0,12 |
| 3 | 0,107 | 0,37 |

Il salto di Pullsar (0,33) vale circa 3 deviazioni standard di una stagione
con il cursore a 3. La posizione è salvata per stagione (`deriva_stagioni`).

**Blocco con rimedio.** Una nuova estrazione o un cambio di cursore per la
stagione s sono rifiutati se s o una stagione successiva ha partite
simulate: cambiando la deriva, tutte quelle partite risulterebbero generate
con forze diverse, non solo alcune.

- Il 409 contiene il rimedio esatto ("annulla la stagione 14, poi annulla la
  stagione 13, poi …").
- Contiene anche, in `rimedio`, la lista ordinata delle chiamate di
  annullamento, che il pannello offre come azione diretta dall'avviso.
- Una correzione a mano delle forze resta libera, con un avviso.

**Il pannello non scrive mai su `partite`.** Scrive solo su `forze_squadra`,
`estrazioni_deriva`, `deriva_stagioni` e `impostazioni_simulatore`; le
partite le scrive il motore con i suoi controlli. Un test enumera le rotte del
pannello, le chiama tutte e verifica che `partite` resti identica: una rotta
nuova senza il suo caso nel test lo fa fallire.

**Stato del mondo e previsione.**

- *Il mondo in cui si gioca usa le forze come stato vero:* le stimate per le
  stagioni stimate, le estratte per le future. Così il mondo è stabile.
- *Le previsioni e il backtest (passo 6) devono includere anche l'incertezza
  della stima* (`StimaDinamica.estrai`). L'errore standard medio della forza
  stimata in S12 è 0,073 (da 0,065 a 0,084), il doppio del movimento di una
  stagione: una stagione futura è incerta soprattutto per la stima, non per la
  deriva.
- I numeri mostrati dal pannello sono condizionati alle forze correnti: non
  sono intervalli di previsione. La risposta di `/api/forze` lo dichiara.

**Impostazioni.** `impostazioni_simulatore`, una riga: posizione dei tre
cursori della distribuzione. Gli endpoint di simulazione la usano quando la
richiesta non indica cursori. Il registro delle simulazioni salva la posizione
usata e la deriva in uso (estrazione e cursore per stagione).

**Endpoint.**

| Endpoint | Che cosa fa |
|---|---|
| `GET /api/forze?stagione=s` | forze effettive, provenienza, errori standard, z, stato della deriva, partite simulate |
| `POST /api/forze/stagione` | crea la stagione: estrae e salva |
| `POST /api/forze/estrai` | estrae di nuovo |
| `PUT /api/forze/deriva` | cambia il cursore delle forze e/o quello del livello |
| `PUT /api/forze/manuale` | att e/o dif; null cancella, campo assente non tocca |
| `GET`/`PUT /api/impostazioni/simulatore` | posizione dei tre cursori della distribuzione |

**Livello dei gol (μ): ritorno verso la media, deciso.** Portare avanti il μ
dell'ultima stagione stimata congelerebbe il livello dei gol, che in dodici
stagioni vere non è mai stato fermo.

Diagnostica sulla stima 4, con la covarianza di Laplace completa (μ in scala
log; errore standard di ogni μ_s ≈ 0,025):

| Stagione | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| μ_s | 0,398 | 0,387 | 0,410 | 0,490 | 0,547 | 0,538 | 0,403 | 0,395 | 0,423 | 0,382 | 0,308 | 0,363 |
| Gol per partita* | 3,15 | 3,11 | 3,18 | 3,45 | 3,65 | 3,62 | 3,16 | 3,14 | 3,23 | 3,10 | 2,88 | 3,04 |

\* Gol attesi per partita a forze medie, con il campo di casa.

- Omogeneità: Q = 154,4 su 11 gradi di libertà. μ si muove.
- *Livelli.* Deviazione standard grezza 0,067, di cui campionaria 0,018; al
  netto τ = 0,065, cioè circa ±7% dei gol, ±0,2 gol a partita.
- *Incrementi da una stagione alla successiva.* Grezzi 0,060, campionari
  0,027; al netto τ = 0,054 a stagione, circa 0,17 gol a partita. È
  dell'ordine dei decimi di gol: per il criterio fissato la questione non si
  chiude, serve una deriva sul livello. Togliere il passaggio S4 → S5 non
  cambia nulla (0,054).
- Autocorrelazione a un passo degli scarti dalla media: 0,60.
- *Passeggiata casuale o ritorno verso la media?* Dodici punti non bastano a
  distinguerle.
  - Una passeggiata casuale con passo 0,054 darebbe livelli con deviazione
    standard attesa ≈ 0,079, contro 0,065 osservata.
  - Un processo che torna verso la media con ρ ≈ 0,6 e deviazione standard
    stazionaria 0,065 darebbe incrementi ≈ 0,058, contro 0,054 osservati.
  - Le due ipotesi divergono solo sul lungo periodo. Dopo 20 stagioni la
    passeggiata casuale arriva a ≈ ±27% dei gol. Il ritorno verso la media
    resta entro ≈ ±7%, come in dodici stagioni vere, dove μ è sempre rimasto
    fra 0,31 e 0,55.
- *Scelta, e con quale argomento.* Ritorno verso la media:

  μ_s = μ̄ + ρ·(μ_{s−1} − μ̄) + cursore_livello · σ_μ · z_s

  - μ̄ e τ si calcolano dalla stima corrente (`servizio.parametri_livello`);
    con la stima 4 sono μ̄ = 0,420 e τ = 0,065. ρ = 0,6 è fissato
    (`RHO_LIVELLO`); σ_μ = τ·√(1 − ρ²) ≈ 0,052. Senza estrazione, μ della 13
    vale 0,386 (3,11 gol a partita contro i 3,04 della 12).
  - Non si sceglie perché si adatta meglio. Con dodici stagioni l'errore
    standard di ρ è circa √((1 − ρ²)/12) ≈ 0,23: ρ potrebbe valere 0,15 come
    1,0, e i dati non distinguono le due dinamiche. Si sceglie per come si
    comporta estrapolando: resta nella dispersione storica invece di
    allontanarsene senza limite.
  - È la stessa struttura della rottura in S5: un argomento esterno sceglie, i
    dati non obiettano. Va letto così, non come un risultato.
- *Coerenza dei parametri.* Che la deviazione stazionaria
  σ_μ/√(1 − ρ²) valga τ = 0,065 è vero per costruzione, perché σ_μ è ricavato
  da τ: non è una conferma. La verifica che dice qualcosa è sugli incrementi.
  Il ritorno verso la media prevede τ·√(2(1 − ρ)) = 0,058 a stagione, contro
  0,054 osservati al netto della componente campionaria. I dati non obiettano.
- *Cursore del livello.* Da 0 a 3, neutro 1 (variabilità storica), salvato per
  stagione come quello delle forze. Lo 0 non è neutro: toglie l'innovazione e
  lascia solo il ritorno deterministico verso μ̄.
- *Il dado del livello.* Uno per stagione (`z_livello` in
  `deriva_stagioni`), estratto insieme a quelli delle forze, con un seme
  proprio da identificativi stabili. «Estrai di nuovo» rifà tutti i dadi.
- *Senza estrazione,* il livello è il valore atteso μ̄ + ρ·(μ_{s−1} − μ̄),
  senza innovazione, e la risposta lo dichiara.

**Limite noto (superato il 29/11/2026, vedi sotto): le forze non hanno
richiamo.** Le forze erano una passeggiata casuale senza ritorno verso la
media, quindi su orizzonti lunghi la dispersione fra squadre cresceva senza
limite e il campionato diventava sempre più diseguale. Numeri di allora:

- Alla scala di Simone conta poco con il cursore a 1. La forza della S12 ha
  deviazione standard 0,529 fra squadre (deviazione standard campionaria,
  divisore n−1, della forza att + dif fra le 36 squadre nella S12, stima 5);
  ogni stagione aggiunge 2σ²·35/36 ≈ 0,0013 di varianza. Dopo 20 stagioni
  simulate la dispersione cresce del 4,4%, dopo 100 del 20,5%.
- Con il cursore a 3 la crescita è del 35% in 20 stagioni e del 125% in 100:
  un mondo più mobile è anche un mondo che si allarga.
- Se diventasse un problema, il rimedio ha la stessa forma di quello su μ:
  un richiamo verso zero sulle forze.

**La dispersione storica cala, e non per la penalità** (verifica del
20/11/2026). La deviazione standard della forza fra le squadre (popolazione,
36 squadre) scende da 0,568 nella S1 a 0,521 nella S12 (stima 5; 0,519 nella
S13), con circa metà del calo fra S4 e S5. Il calo c'è già nella stima 4
(0,568 → 0,534). Non è un effetto della penalità, per tre motivi:

- le stagioni hanno tutte lo stesso numero di partite (587–591), quindi la
  penalità non ha stagioni più povere da comprimere;
- l'errore standard medio delle forze ha la forma a U dello smoothing (più alto
  agli estremi, 0,077 nella S1 e 0,067–0,073 alla fine, più basso al centro),
  mentre la dispersione scende in modo monotono e la S1, la più incerta, è la
  più dispersa: una compressione dovuta alla penalità seguirebbe l'errore
  standard;
- al netto del rumore della stima (varianza meno errore standard medio al
  quadrato) la tendenza resta la stessa (0,568 → 0,521).

*Cautela sulla collocazione nel tempo.* La concentrazione del calo in S5
dipende in parte dal fatto che il modello permette salti grandi solo lì (scala
effettiva 0,09 nel passaggio S4 → S5): un avvicinamento graduale fra S4 e S6
verrebbe comunque attribuito alla S5. Il totale del calo è un dato; la sua
collocazione nel tempo lo è solo in parte.

**Validazione** (`tests/test_pannello.py`, più la migration 008 su Postgres in
uno schema temporaneo):

- rotte enumerate, `partite` identica dopo ognuna;
- deriva nulla dichiarata, anche dal motore;
- estrazione stabile fra due caricamenti e riproducibile da seme e tentativo,
  con somma zero;
- il cursore riscala la stessa estrazione (0, 2, 3) e rifiuta i valori fuori
  intervallo;
- nuova estrazione col tentativo 1, la prima resta nel registro;
- varianza realizzata 1 su 400 estrazioni;
- precedenze e catena: un manuale nella 12 sposta la 13 con lo stesso dado,
  un manuale nella 13 passa alla 14, null lo cancella;
- blocco con rimedio esatto, eseguito così com'è e poi accettato; ordine
  14 → 13;
- il motore usa le forze del pannello e il registro salva la deriva;
- le impostazioni sono usate dagli endpoint, e la richiesta vince sulle
  impostazioni;
- livello: senza estrazione è il valore atteso del ritorno verso la media;
  con estrazione aggiunge σ_μ·z, riproducibile da seme e tentativo; il cursore
  del livello riscala lo stesso dado senza toccare le forze; il motore usa lo
  stesso μ; «Estrai di nuovo» rifà anche il dado del livello;
- propagazione: un manuale sulla 12 arriva alla 13 e alla 14, con l'elenco;
  uno sulla 10 dichiara che non ha effetto.

### 10.18 Valutazione pre-registrata della stagione 13

Protocollo, congelamento, potenza ed esito in `docs/preregistrazione-s13.md`
(sezione 7) e in `docs/preregistrazione/`. La S13, scritta a mano da Simone
dopo il congelamento, è il primo test del simulatore su dati mai visti.
Nessuna metrica fallisce; il test principale sulla forma passa al limite
(p = 0,061), guidato da un eccesso di 2-1.

- L'eccesso di 2-1 non è trattato come difetto del modello: il test è passato,
  e i 2-1 sono anche l'unico punto in cui Simone si è forse sentito
  influenzato dal sapere che il modello li guarda, quindi la casella è
  sospettata di contaminazione e non vale come prova contro il modello.
- La S13 è stata composta più rapidamente delle precedenti: possibile spinta
  verso i punteggi più ovvi, ipotesi non verificata.
- Le forze hanno reso un po' meno del previsto (log-score contro la sola media
  di lega +0,18 contro +0,23, dentro l'intervallo): da riguardare alla
  prossima stagione nuova.
- Nessuna modifica al modello in seguito alla valutazione.

### 10.19 Galactic Silver Cup (dalla stagione 15)

Nuova competizione, decisa da Simone. Nel DB e nel codice c'è sempre il nome
completo: `Competizione` = `galactic silver cup`, `tipo` = `Galactic Silver
Cup`, giornate `Galactic Silver Cup - Girone A/B/C`, `- Ottavi di Finale`,
`- Quarti di Finale`, `- Semifinale`, `- Finale`. I nomi delle giornate sono
unici fra le competizioni (la finale si cerca per nome) e stanno nell'ordine
canonico delle giornate. Le stagioni fino alla 14 non cambiano:
`PRIMA_STAGIONE_SILVER = 15`; prima il generatore risponde «non prevista» e
la simulazione la salta.

**Formato.**

- Gironi: le 12 eliminate nella fase 1 della Champions (5ª e 6ª di ogni
  girone), in 4 fasce da 3 per ranking cumulato della stagione precedente
  (conta solo il ranking, come nella fase 1 della Champions), una squadra per
  fascia in ognuno dei 3 gironi da 4, con sorteggio. Come nella fase 2 della
  Champions dalla S5, due squadre dello stesso girone della fase 1 non
  finiscono nello stesso girone. Il vincolo è sempre rispettabile: con le
  squadre come vertici e come archi le coppie da separare (stessa fascia,
  stessa origine), il grafo ha grado massimo 3 e nessun K4, quindi si colora
  con 3 colori (teorema di Brooks). Il test lo verifica su tutte le 10.395
  configurazioni. Il sorteggio è una ricerca esaustiva in ordine casuale,
  deterministica dato il seme. Gare secche in campo neutro, niente
  supplementari. Passano le prime, le seconde e le 2 migliori terze.
- Ottavi, con le 8 eliminate nella fase 2 della Champions (6 quarte e 2
  peggiori terze). Deterministici, senza sorteggio né vincoli sulle rivincite.
  Gare secche in campo neutro, con supplementari e rigori.

  | Sfida | Squadre |
  |---|---|
  | A | 5ª delle terze della fase 2 Champions – 2ª miglior terza Silver |
  | B | 4ª girone A – 4ª girone D (fase 2 Champions) |
  | C | 1ª girone A – 2ª girone B (Silver) |
  | D | 4ª girone B – 4ª girone E |
  | E | 6ª delle terze della fase 2 Champions – miglior terza Silver |
  | F | 1ª girone B – 2ª girone C |
  | G | 1ª girone C – 2ª girone A |
  | H | 4ª girone C – 4ª girone F |

  Le quarte restano accoppiate per girone (A–D, B–E, C–F): conta la posizione
  nel girone, non i punti, come agli Europei. Le terze sono ordinate per
  classifica.
- Classifiche fra gironi diversi: punti, differenza reti, gol fatti, poi
  ranking cumulato della stagione precedente, come per le migliori terze della
  Champions.
- Quarti A–B, C–D, E–F, G–H; semifinali (A/B)–(C/D), (E/F)–(G/H); finale.
  A–H sono gli `ordine` 0–7, il turno dopo segue k → k // 2 e la
  propagazione automatica del tabellone vale come per le altre coppe.
- 18 partite nei gironi e 15 nella fase finale: 33 a stagione.

**Ranking, stelle, SuperCup.**

- Ranking: vincitrice 1,5, finalista 1, semifinaliste 0,5. Nessun punto per
  le partite. Le stagioni senza Silver Cup hanno 0 per tutte.
- Il massimo teorico, denominatore della percentuale, non cambia. Il miglior
  percorso passa sempre dalla fase finale della Champions, e i due percorsi
  si escludono. Il percorso più ricco con la Silver Cup vale al più 3 (fase 1
  Champions) + 0,5 (fase 2) + 1,5 = 5, contro 12,5 della sola Champions. I
  test lo verificano per costruzione e su una stagione simulata.
- Stelle: 0,5 alla vincitrice. Nessuna medaglia: come per le altre coppe, le
  medaglie vengono solo dal podio del ranking stagionale.
- SuperCup: vincere la Silver Cup non dà il posto, perché le fonti restano le
  4 finali. I suoi punti entrano però nel ranking parziale con cui si
  scelgono i sostituti, quindi dalla stagione 15 la SuperCup aspetta la
  finale della Silver Cup. L'attesa vale sempre, anche quando non serve un
  sostituto: la dipendenza resta fissa e prevedibile.
- Cup of 10: dalla stagione 15 il ranking stagionale completo richiede la
  Silver Cup finita.

**Dipendenze.**

- Simulazione e annullamento (10.16):
  - fase 1 della Champions → tutta la Silver Cup;
  - fase 2 della Champions → la Silver Cup dagli ottavi;
  - Silver Cup → i suoi turni successivi, la SuperCup e la Cup of 10;
  - la stagione dopo, tramite il ranking cumulato, come sempre.
- Correzioni a mano (`PUT /api/partite/risultati`):
  - nei turni a eliminazione della Silver Cup valgono propagazione e cascata
    su SuperCup e Cup of 10, come per le coppe principali;
  - dopo una correzione nelle fasi a gironi della Champions o della Silver Cup
    si ricalcolano le classifiche. Se le 12 squadre dei gironi della Silver o
    gli abbinamenti degli ottavi non corrispondono più, quei turni e i
    successivi si cancellano, e con loro SuperCup e Cup of 10;
  - una classifica ancora incompleta non cancella niente.

**Simulatore.** Nessuna regola nuova: le regole si leggono dai nomi delle
giornate.

- "Girone": fase a punti, niente supplementari.
- Turni a eliminazione: gara secca, con η e supplementari; profondità 1 negli
  ottavi e 2 dai quarti.
- `campo = Neutro`; nessuna rotazione, che riguarda solo la fase 1 della
  Champions.
- Le partite scritte a mano entrano nella stima come le altre.

### 10.17bis Richiamo delle forze: deriva sugli assi forza e stile (29/11/2026)

Riguarda **solo la generazione delle stagioni future** (deriva del pannello e
motore). La stima non cambia.

**Forma.** Un AR(1) verso il centro, non su att e dif separati ma sugli assi
naturali forza = att + dif e stile = att − dif:

  forza_s = ρ_eff · forza_{s−1} + k·σ_forza·z_forza
  stile_s = ρ_eff · stile_{s−1} + k·σ_stile·z_stile
  ρ_eff = 1 − c·(1 − ρ),  c = cursore del richiamo in [0, 1]

- Perché sugli assi. Attacco e difesa sono molto correlati (correlazione vera
  +0,976 nella S14, stima 6): la forza varia molto fra le squadre, lo stile
  poco. Con un AR separato su att e dif e disturbi indipendenti la covarianza
  decade come ρ^(2t) e la correlazione sparirebbe (+0,42 dopo 100 stagioni
  simulate, contro +0,98 sugli assi).
- I dadi salvati restano validi: z_forza = (z_att + z_dif)/√2 e
  z_stile = (z_att − z_dif)/√2 sono una rotazione ortonormale, con la stessa
  distribuzione. A c = 0 e σ_stile = σ_forza il passo è esattamente la
  passeggiata casuale di prima (`servizio.passo_assi`, test).

**Parametri, scelti e non stimati** (come ρ di μ):

- ρ = 0,9976 su entrambi gli assi (`RHO_RICHIAMO`). σ_forza = σ·√2 = 0,0360,
  la σ della deriva di oggi sull'asse; con ρ = 0,9976 la dispersione
  stazionaria della forza a cursore 1 è 0,520, quella vera della S14
  (0,5164: varianza delle stime meno errore standard medio al quadrato).
- σ_stile = sd vera dello stile · √(1 − ρ²) = 0,0575 · 0,0693 = 0,00398, dalla
  stima in uso (`RisolutoreForze.assi`, ultima stagione stimata).
- La σ di oggi messa anche sullo stile lo farebbe esplodere (da 0,058 a 0,187
  in 20 stagioni): la deriva estraeva att e dif indipendenti, quindi dava allo
  stile la stessa varianza della forza.
- Cursore del richiamo: 1 = ρ scelto (neutro), 0 = nessun richiamo; salvato
  per stagione (`deriva_stagioni.cursore_richiamo`, migration 011). Il
  cursore di deriva k moltiplica entrambe le σ. Senza estrazione le forze sono
  il valore atteso, ρ·forza della stagione prima.
- Le forze scritte a mano sono lo stato della squadra in quella stagione e poi
  evolvono come le altre: a cursore neutro si riducono di ρ a stagione
  (×0,953 dopo 20). L'avviso di propagazione del pannello lo dice.

**Persistenza dello stile.** Gli incrementi della stima non possono sceglierla:
sono lisciati da una penalità che tratta att e dif come indipendenti (rapporto
stile/forza 0,88 fuori dalla S5, in buona parte imposto dalla penalità).
Controllo senza penalità (`python -m src.simulazione.persistenza_stile
--stima 6`), criterio fissato prima di guardare: stime per stagione senza
penalità fra stagioni, corr(k) = R·ρ^k per k = 1…5 escluse le coppie che
attraversano S4→S5, intervallo bootstrap per squadre.

- Forza: ρ 0,9958 [0,9905; 1], R 0,93. Il metodo funziona (estremo inferiore
  sopra 0,9) e l'intervallo contiene il valore scelto 0,9976.
- Stile: ρ 1,000 [0,788; 1], R 0,23 (lo stile di una sola stagione ha molto
  rumore). Esito **indeterminato** per la regola fissata.
- La curva dello stile è quasi piatta: corr(5)/corr(1) ≈ 0,9, mentre con
  ρ = 0,78 sarebbe circa 0,29.
- Decide quindi la **testimonianza di Simone**: lo stile di una squadra
  dipende dalla sua identità, quella del pianeta; resta simile per molte
  stagioni, può cambiare lentamente, come una tendenza, mai con oscillazioni
  brusche da una stagione all'altra. Corrisponde allo stile persistente
  (ρ = 0,9976), non a quello che si rinnova (ρ_stile = 0,7795). I dati sono
  compatibili, ma da soli non lo dimostrano.

**Effetto** (simulazioni dalla S14 della stima 6, 2000 repliche; la formula
ρ^(2t)·sd0² + (kσ)²·(1 − ρ^(2t))/(1 − ρ²) coincide entro lo 0,2%):

| Cursore | Stagioni | sd forza | sd stile | corr att–dif | persistenza stile |
|---|---|---|---|---|---|
| 1 | 20 | 0,522 | 0,091 | +0,94 | +0,999 |
| 1 | 100 | 0,522 | 0,082 | +0,95 | +0,999 |
| 3 | 20 | 0,687 | 0,103 | +0,96 | +0,993 |
| 3 | 100 | 1,046 | 0,130 | +0,97 | +0,996 |

Senza richiamo, a cursore 1: forza 0,546 dopo 20 stagioni e 0,635 dopo 100.
Lo stile parte dalla dispersione delle stime puntuali (0,094, con il rumore di
stima) e scende lentamente verso 0,058.

**Confronto con la storia.** La dispersione vera della forza è scesa da 0,565
(S1) a 0,516 (S14); l'AR partito dalla S1 resta piatto (circa 0,571). Il calo
osservato è più ripido: il richiamo ferma la crescita, non spiega lo storico.

**Lavoro futuro, non ora.** La penalità della stima (passeggiata casuale)
tratta att e dif come indipendenti. Metterla sugli assi forza e stile, con
scale diverse, è una modifica possibile del modello di stima: va scelta fuori
campione e pre-registrata.

**Protezione su σ_stile.** Se la dispersione vera dello stile (varianza delle
stime meno errore standard medio al quadrato) è sotto 0,01 (`SD_STILE_MINIMA`;
S14: 0,0575), o la varianza vera non è positiva, il calcolo si ferma con un
errore che lo dice: sotto quella soglia lo stile non si distingue dal rumore di
stima e σ_stile non ha senso.

**Predittiva dei congelamenti.** Dai congelamenti della S15 (protocollo
`preregistrazione-s15-1`) la predittiva usa la stessa funzione della deriva del
simulatore, `servizio.passo_assi`, con ρ, σ_forza, σ_stile e cursore del
richiamo scritti nel congelamento. I congelamenti `preregistrazione-s13-1` (S13
e S14) restano con la deriva di allora e i loro report si riproducono uguali.

### 10.20 Migration solo esplicite (29/11/2026)

Come deciso per la 009: nessuna migration si applica all'avvio o al
ricaricamento del backend. L'app verifica soltanto che lo schema ci sia
(`db.mancanze_schema`) e, se manca qualcosa, si ferma con l'elenco e il comando:

    python -m src.migrazioni stato
    python -m src.migrazioni applica --backup <file del backup, meno di 24 ore>

`applica` esegue in ordine i file di `db/migrations` non ancora registrati, ognuno
nella sua transazione, e li registra in `migrazioni_applicate` (nome, SHA-256,
data). Un file registrato e poi cambiato è rifiutato: si aggiunge una migration
nuova. Le migration sono idempotenti. Il DB vero (29/11/2026): schema completo,
001–011 riapplicate e registrate dopo il backup
`galactic_tournaments-2026-11-29-prima-del-registro-migrazioni.dump`. La creazione
a runtime resta solo per i DB di prova dei test, che la chiedono esplicitamente
(`db.CREA_SCHEMA_RUNTIME`). Un test fallisce se l'app esegue DDL su uno schema
incompleto; un altro costruisce un DB nuovo con il comando.

Volume nuovo: `db/init.sh` (container di Postgres, senza Python) crea solo il
database e non applica più file. Lo schema lo costruisce il servizio
`migrazioni` del compose con `python -m src.migrazioni inizializza`, prima del
backend: DB vuoto → applica e registra tutto senza backup (non c'è niente da
salvare); DB aggiornato → niente; DB con dati e migration in sospeso → si ferma
e chiede `applica --backup`, e il backend non parte. Verificato su un volume
nuovo (container usa e getta, 29/11/2026): 11 migration registrate, schema
completo, seconda esecuzione senza effetti.

### 10.21 Una sola versione del ranking stagionale (29/11/2026)

Decisione di Simone: il ranking stagionale ufficiale è quello con lo spareggio
delle migliori terze della Champions basato sul ranking cumulato della stagione
precedente (`_calcola_ranking_stagione(s, _cumulato_tiebreak_map(s))`). Era già
quello di `/api/ranking`, della Cup of 10 e della scelta dei sostituti della
SuperCup. Ora lo usano anche albo d'oro (podio), medaglie, stelle, storico della
Cup of 8/10 (posizioni di qualifica), ruoli della SuperCup nello storico,
cumulato per squadra e `/api/squadre/stats`, che prima usavano la versione senza
spareggio cumulato (a parità piena decideva l'ordine alfabetico). I ruoli della
SuperCup nello storico seguono ora lo stesso ordine della generazione: ranking
ufficiale con la SuperCup a zero e i criteri di `aggiungi_posizione_e_percentuale`
(prima: totale meno SuperCup, poi nome).

Unica eccezione: gli addendi del ranking cumulato sono i ranking stagionali di
base, senza questo spareggio (`_cumulato_da_ranking`, `_cumulato_tiebreak_map`).
Decisione di Simone (30/11/2026), per due ragioni:

- lo spareggio dipende dal cumulato stesso. Con lo spareggio anche negli
  addendi, ogni stagione richiederebbe il cumulato della precedente, e così a
  catena fino alla S1;
- in 14 stagioni lo spareggio non ha mai cambiato un risultato.

Il prezzo è un secondo calcolo del ranking per stagione negli endpoint che
mostrano il ranking ufficiale. Per ora niente memoria condivisa fra richieste.

Effetto sui dati S1–S14: nessuno. Lo spareggio decide solo se 4ª e 5ª miglior
terza sono pari su punti, differenza reti, gol fatti e subiti: è successo una
volta (S7, Team Paradisia e TecnoFull), e l'ordine alfabetico e il cumulato S6
(3ª contro 25ª) danno la stessa qualificata. Verifica: le risposte di albo d'oro,
storici, ranking, cumulati e statistiche per squadra (102) sono identiche byte
per byte prima e dopo.

Gli endpoint di lettura calcolano ogni ranking una volta per richiesta
(`_RankingLettura`, nessuno stato fra richieste): l'albo d'oro passa da 239
calcoli del ranking a 28, lo storico della Cup da 150 a 27.

### 10.22 Pannello, fase 4: storico e autore in cieco (01/12/2026)

**Storico.** `GET /api/pannello/storico`, sola lettura, dai dati di
`export_grafici.calcola` con la stima corrente: livello dei gol per stagione
(osservati, attesi sul calendario, gol a forze medie) e supplementari per
stagione (osservati, attesi con η e con η = 0). Attesi in campione, e la
pagina lo dice. La stagione sotto test e le successive sono escluse dai dati
e dagli attesi; la risposta dichiara `esclusa_da`. Intervallo del livello:
exp(μ ± 1,96·SE) trasformato in gol con la stessa funzione dei gol a forze
medie, cioè incertezza della stima del livello, non variabilità della
stagione. Il grafico delle forze resta uno solo, "Storia della forza" (forze
effettive del simulatore): fino all'ultima stagione stimata coincidono con la
stima pura, dopo comprendono le stagioni generate e le correzioni a mano.
I CSV di `export_grafici.esporta` non cambiano.

**Autore in cieco** (migration 012, `stagioni_sotto_test.autore_cieco`). Con
il campo acceso sulla stagione sotto test, `/api/pannello/frequenze` e
`/api/pannello/storico` rispondono 403 per tutte le stagioni, e il pannello
mostra un avviso al loro posto: rivelano lo stile dei punteggi. Si accende
con `python -m src.simulazione.sotto_test cieco --stagione N` (o
`attiva --autore-cieco`); il registro lo lascia solo accendere su una riga
attiva, mai spegnere, e resta invariato alla chiusura: finisce con la
disattivazione, dopo la valutazione.
