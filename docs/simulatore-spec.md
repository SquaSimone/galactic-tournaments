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
