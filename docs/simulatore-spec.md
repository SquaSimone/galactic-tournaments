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
stimare un effetto competizione o ignorarlo nella prima versione.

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
  rinormalizzato. Con marginali Poisson r ≈ 0,72 e κ_tie ≈ 0,43 (z ≈ −5):
  valori da ristimare quando sarà scelta la famiglia della sezione 10.1.
- Rigori: 0,5 fisso, parametro esposto ma non stimato (decisi a mano senza un
  meccanismo). L'avanzamento nelle coppe non va usato come segnale di forza.
- Notazione: nelle partite ai rigori il punteggio scritto è a fine
  supplementari, quindi il 90' è censurato (88 partite su 100):
  candidati (a − j, b − j), j = 0..min(a, b). Il motore scriverà il formato
  combinato `a-b [c-d] (x-y)` quando ci sono gol nei supplementari e poi i
  rigori.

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

Le altre competizioni hanno lo stesso numero di partite e di squadre in tutte
le 12 stagioni. Simone conferma il cambiamento di S5.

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

I dati esatti della prima stima salvata (stima 1) sono versionati in
`snapshots/snapshot-2026-11-14.json`, con impronta verificata da un test. Gli
snapshot si committano solo per i passaggi che vale la pena poter ricostruire.
