# Pre-registrazione: stagione 13 scritta a mano

Protocollo fissato prima che Simone scriva la prima partita della S13. Serve a
misurare l'errore del simulatore su dati che non ha mai visto: tutte le scelte
del modello (rottura in S5, rotazione, η, forma della distribuzione, deriva)
sono state fatte guardando S1–S12, quindi ogni verifica fatta finora è in
qualche misura sul campione di stima. La S13 è il primo test pulito.

Niente in questo protocollo modifica il modello. Lo script di valutazione è
`backend/src/simulazione/valuta_preregistrata.py`; i test sono in
`backend/tests/test_valuta_preregistrata.py`.

## 1. Cosa si congela

Dopo il commit di questo protocollo e dello script, e prima della prima partita
della S13:

```
python -m src.simulazione.valuta_preregistrata congela --stagione 13 \
    --file ../docs/preregistrazione/s13-congelamento.json
```

Il file si committa subito e non si riscrive (lo script rifiuta di
sovrascriverlo). Contiene:

- hash del commit e hash dello script di valutazione;
- la stima (id e impronta SHA-256 di configurazione e parametri), il suo
  dataset (7082 partite, `86aae773…`) e la versione del modello;
- i parametri della distribuzione congiunta, r e κ dei supplementari;
- i cursori: tutti a 1 (la stima, cioè la posizione neutra);
- la deriva: s = 0,03, φ = 0,721, σ = s·√φ = 0,0255 per componente;
- il livello: μ̄, τ, ρ = 0,6, σ_μ (ritorno verso la media, spec 10.17);
- la versione del motore e del parser, il supporto delle tabelle;
- il seme e il numero di estrazioni: 1000 estrazioni dei parametri, 2 stagioni
  simulate ciascuna (2000 stagioni), per avere quantili al 95% e soglie dei
  Σz² stabili.

Al momento della valutazione lo script rilegge la stima per id e la confronta
byte per byte con l'impronta: se la stima non c'è più o è cambiata, la
valutazione non parte.

**Le probabilità non si congelano partita per partita.** Gli abbinamenti
dell'eliminazione diretta dipendono dai risultati, quindi le predittive si
calcolano dopo, con il modello congelato, sulle partite reali della S13 (per i
ritorni, il contesto viene dall'andata reale).

**La predittiva della S13.** Per ogni estrazione dei parametri
dall'approssimazione di Laplace (incertezza della stima):

- forze della S13 = forze della S12 + σ·z, con z normale standard centrata e
  riscalata, per attacco e difesa: la varianza della deriva si somma. Non si
  usa il dado salvato nel pannello;
- μ_13 = μ̄ + ρ·(μ_12 − μ̄) + σ_μ·ξ;
- per ogni partita la tabella p(x, y) della distribuzione congelata.

La predittiva di una partita è la media delle tabelle sulle estrazioni. Una
stagione simulata usa la stessa estrazione per tutte le partite, così la
correlazione dentro la stagione (lo stesso μ_13, le stesse forze) resta nelle
distribuzioni attese.

**Riferimenti** per il log-score e il DSS:

- **A, senza deriva:** forze e μ della S12, con la stessa incertezza della stima;
- **B, sola media di lega:** tutte le forze a zero, stesso μ_13 e stessi campi.

**Partite valutate:** solo quelle della S13 con origine `manuale` e con un
risultato. Lo script le legge con il filtro sull'origine e non può leggere
partite simulate (test). Le partite ai rigori senza il 90' scritto restano
fuori dalle metriche sul 90'.

**Stagione parziale.** Lo script lavora sulle partite già scritte, senza
richiedere la stagione completa: le righe ancora vuote si ignorano, e un
ritorno la cui andata non ha ancora un risultato si esclude e si conta
(`ritorni_esclusi`), perché senza l'andata il suo contesto non è definito.
Le distribuzioni attese si ricalcolano sulle sole partite valutate. La
valutazione ufficiale resta quella a stagione completa.

## 2. Metriche e soglie

**Calendario.** Le distribuzioni attese dipendono dagli abbinamenti. I numeri
di questa sezione sono provvisori: vengono dal calendario della S12 (591
partite, 95 eliminazioni, 180 partite della fase 1 della Champions). Prima del
congelamento ufficiale la potenza si rifà sul calendario vero della S13, cioè
i turni che l'app ha già generato (fasi a gironi e primi turni); i turni non
ancora generati, che dipendono dai risultati, si prendono dalla S12:

```
python -m src.simulazione.valuta_preregistrata potenza --stagione 13 \
    --file ../docs/preregistrazione/s13-congelamento.json --calendario 13 --integra 12
```

Il report della potenza si committa insieme al congelamento. Nella valutazione
vera tutto si ricalcola sulle partite reali della S13.

### Il livello dei gol atteso

Due numeri diversi per due grandezze diverse. Il centro della soglia è il
secondo.

| Passo | Gol per partita | Effetto |
|---|---|---|
| μ_13 previsto dal ritorno verso la media: μ̄ + ρ(μ_12 − μ̄) = 0,420 + 0,6·(0,363 − 0,420) = 0,386 | | |
| Gol attesi a forze medie, con il campo di casa: e^(μ+h_att) + e^(μ−h_dif) | **3,108** | indice del livello (il "3,11" del report precedente) |
| Campi neutri del calendario (11,7% delle partite) | 3,089 | −0,019 |
| Forze delle squadre e avversari reali (mix di competizioni e di partite) | 3,274 | +0,185 |
| Rotazione nella fase 1 della Champions | 3,247 | −0,027 |
| Media sulle estrazioni (Jensen: innovazione di μ_13, deriva, incertezza della stima) | **3,265** | +0,018 |

- Il 3,11 è un indice del livello: i gol di una partita fra due squadre medie,
  in casa. Non è la media dei gol a partita di una stagione.
- La media su un calendario reale è più alta soprattutto per Jensen fra le
  squadre: e^(att−dif) mediato su partite fra squadre diverse supera e^0, e
  le forze della S12 sono disperse (deviazione standard della forza 0,529:
  campionaria, divisore n−1, att + dif fra le 36 squadre nella S12, stima 5). È
  lo stesso scarto che si vede nella S12: indice 3,04, gol osservati 3,17.
- Il Jensen sulle estrazioni è piccolo (+0,018), perché la varianza di μ_13
  (≈ 0,003 in scala log) è piccola.
- Nel report precedente l'attesa era 3,24 invece di 3,26: 200 estrazioni
  invece di 1000.

**La varianza della deriva entra una volta sola.** Stesso calendario (S12),
forze della S12 (deviazione standard della forza fra squadre 0,529:
campionaria, divisore n−1, att + dif fra le 36 squadre nella S12, stima 5):

| | Gol a partita | Rispetto all'indice |
|---|---|---|
| S12, confronto alla pari: indice a μ_12 | 3,038 | |
| S12: calendario, forze puntuali, μ_12 (osservati 3,17) | 3,173 | +4,46% |
| S13: indice a μ_13 | 3,108 | |
| S13: calendario, forze della S12 puntuali, nessuna incertezza | 3,247 | +4,46% |
| + deriva integrata (20000 dadi) | 3,249 | +0,07 punti; atteso analitico e^(σ²) − 1 = +0,065% |
| + innovazione di μ_13 | 3,254 | +0,14 punti |
| + incertezza della stima (predittiva completa) | 3,265 | +0,35 punti |

- Confrontato alla pari, lo scarto fra indice e calendario è identico nella S12
  e nella S13 (+4,46%): stesse forze, stesso calendario, e μ si semplifica.
- Il +6,0% è il solo passo "forze e avversari" (3,274 / 3,089), che non
  comprende la rotazione (−0,8%): non va confrontato con il +4,3% della S12, che
  la comprende.
- La deriva aggiunge lo 0,07%, esattamente il fattore e^(σ²) atteso, quindi
  entra una volta sola. Il resto del +5,05% fra indice e predittiva viene
  dall'innovazione di μ (+0,14%) e dall'incertezza della stima (+0,35%).

**Soglie dai quantili.** Tutti gli intervalli di questo protocollo sono i
quantili empirici al 2,5% e al 97,5% delle stagioni simulate, mai media ± 1,96
errori standard: le predittive non sono simmetriche (quella dei gol a partita è
asimmetrica a destra). Il report riporta media, mediana e i due quantili.

### Metriche principali

| Metrica | Statistica | Attesa | Errore standard con una stagione | Fallimento |
|---|---|---|---|---|
| Gol a partita | media dei gol al 90' | 3,26 (95%: 2,91–3,64) | 0,19, di cui 0,18 dall'incertezza su μ_13 e sulle forze, 0,07 dal campionamento | fuori dall'intervallo al 95% |
| **Forma condizionata al totale (test principale sulla forma)** | per ogni classe, osservati − attesi, con gli attesi condizionati al totale dei gol di ciascuna partita; Σz² | 0 per classe | da 4,8 a 5,5 partite per classe | Σz² oltre il 95° percentile della sua distribuzione simulata (12,4), cioè p < 0,05 |
| Tabella dei punteggi (secondaria, descrittiva) | conteggi di 0-0, 1-0, 2-0, 2-1, 3-1, 1-1, 2-2 (senza ordine casa/trasferta) e partite con più di 5 gol; Σz² sulle 8 classi | vedi sotto | vedi sotto | nessuno: si riportano Σz² e p, non decide |
| Log-score contro A | media per partita di log p_modello − log p_A | +0,002 | 0,007 | sotto il 2,5° percentile (−0,011) |
| Log-score contro B | media per partita di log p_modello − log p_B | +0,239 | 0,046 | sotto il 2,5° percentile (+0,152) |
| DSS contro A | DSS_A − DSS_modello, gol di casa e di trasferta | +0,004 | 0,016 | sotto il 2,5° percentile (−0,025) |
| DSS contro B | DSS_B − DSS_modello | +0,54 | 0,11 | sotto il 2,5° percentile (+0,34) |

Tabella dei punteggi, conteggi attesi in una stagione e deviazione standard:

| | 0-0 | 1-0 | 2-0 | 2-1 | 3-1 | 1-1 | 2-2 | oltre 5 gol |
|---|---|---|---|---|---|---|---|---|
| Attese | 15,2 | 56,1 | 72,3 | 87,0 | 80,8 | 61,2 | 33,4 | 50,3 |
| Deviazione standard | 5,2 | 11,3 | 10,1 | 8,9 | 9,5 | 8,9 | 5,7 | 12,9 |

### Forma dei punteggi condizionata al totale

La tabella non condizionata è dominata dall'incertezza sul livello: una
stagione con più gol sposta tutte le classi insieme. Il test condizionato
toglie il livello. Per ogni partita si prende il totale dei gol osservato e si
calcola, con il modello congelato, la probabilità di ciascuna classe dato quel
totale; gli attesi sono la somma su tutte le partite. Resta solo la forma:
come si ripartiscono i gol, a parità di totale.

- 0-0, 1-0 e "oltre 5 gol" sono determinate dal totale (scarto sempre zero) e
  non entrano. Il test lavora su 2-0 contro 1-1 (totale 2), 2-1 contro 3-0
  (totale 3), 3-1 e 2-2 contro 4-0 (totale 4): 5 classi attive.
- Σz² calibrato per simulazione con lo stesso condizionamento: nelle stagioni
  simulate dal modello si calcola lo stesso Σz² con i totali di ciascuna.

**Potenza** (probabilità di superare la soglia al 95% in una stagione,
stagioni simulate dall'alternativa con le stesse medie):

| Alternativa | Forma condizionata | Tabella non condizionata | Scarto atteso nella forma per stagione |
|---|---|---|---|
| Pesi dei punteggi della Poisson pura (cursori conteggi e scarto a 0, η invariato) | 0,60 | 0,90 | 3-1 −16, 2-2 +6,5, 1-1 +3,3, 2-0 −3,3, 2-1 +2,8 |
| 2-0 e 3-1 al 70% della stima, tabella rinormalizzata | 0,61 | 0,38 | 2-0 −10,3, 3-1 −9,5, 1-1 +10,3, 2-2 +6,7 |

- Contro l'attenuazione dei 2-0 e 3-1, che è ciò che interessa, il test
  condizionato ha il 61% di potenza in una stagione, contro il 38% della
  tabella non condizionata.
- Contro la Poisson pura la tabella non condizionata è più forte (0,90),
  perché la Poisson cambia anche la distribuzione dei totali (dispersione),
  che il test condizionato per costruzione non vede.
- **Test principale dichiarato.** Sulla forma dei punteggi decide solo il test
  condizionato al totale, con soglia al 5%. La tabella non condizionata è
  secondaria e descrittiva: si riportano Σz² e p, ma non decide. Così il
  falso allarme resta al 5% invece di salire a circa il 10% con due test.
- **Partite che entrano nel test condizionato:** quelle con totale 2, 3 o 4,
  l'unico compatibile con più di un esito nelle classi attive (0-0, 1-0, più
  di 5 gol hanno la classe fissata dal totale; con totale 5 nessuna delle 8
  classi è possibile). Il report riporta il numero osservato e quello atteso,
  con il suo intervallo.

### Controlli di massima (riportati, non decidono)

| Controllo | Statistica | Attesa | Errore standard | Potenza |
|---|---|---|---|---|
| Rotazione nella fase 1 della Champions | scarto medio del favorito (gol osservati − attesi, col termine di rotazione) | 0,00 | 0,13 | se la rotazione non ci fosse, lo scarto atteso sarebbe +0,16: z ≈ 1,2. La S13 da sola non può confermarla né smentirla. |
| η | supplementari nelle eliminazioni | 27,5 | 4,5 | con η = 0 se ne attenderebbero 19,3: z ≈ 1,8. Una stagione dà un indizio, non una prova. |
| Supplementari | come sopra | 27,5 (95%: 19–37) | 4,5 | |
| Rigori | rigori nelle eliminazioni | 8,3 (95%: 3–14) | 2,9 | molto bassa |

**Cosa il test può vedere e cosa no.**

- Vede bene se il modello batte la sola media di lega, cioè se le forze
  contano: margine atteso di circa 5 errori standard.
- Vede bene il livello dei gol, che però misura soprattutto se il ritorno
  verso la media ha preso la direzione giusta.
- Vede la forma dei punteggi con potenza moderata: circa 60% contro
  un'attenuazione del 30% dei 2-0 e 3-1, o contro i pesi della Poisson pura.
  Differenze più piccole di forma una stagione non le vede.
- **Non può distinguere la deriva dalla sua assenza** (log-score contro A:
  attesa 0,002, errore standard 0,007). Il fallimento lì scatta solo se la
  deriva peggiora nettamente le previsioni.
- Per rotazione, η e rigori la potenza è bassa e lo diciamo prima.

## 3. Regole per Simone

- Mentre scrive la S13 non apre previsioni, pannello delle forze o stime che
  riguardano la S13, e non chiede a Claude di mostrargliele.
- Il calendario della S13 si genera con i generatori dell'app, come sempre. I
  risultati si scrivono solo a mano: niente simulazione di partite della S13,
  niente creazione delle forze della S13 nel pannello.
- Nessuna nuova stima finché la valutazione non è fatta (la S13 entrerebbe
  nella stima e cambierebbe il puntatore; la valutazione usa comunque la stima
  congelata).
- **Intenzioni di stile (nota di Simone, prima della prima partita):** "Scrivo
  come ho sempre fatto, quindi cercherò di essere il meno influenzato possibile
  e non terrò fede alle considerazioni, nel limite del possibile. Poi comunque
  i 3-1 e 2-0 si stavano attenuando, ma non so di quanto, quindi non sarei
  tanto influenzato."
- Se Simone cambia stile di proposito durante la S13, la tabella dei punteggi e
  la forma condizionata vengono dichiarate non valide come test. L'attenuazione dei 3-1 e 2-0 già in
  corso non è un cambio di proposito: il modello la segue in parte con i pesi
  verso le stagioni recenti (h = 2), e se continua la tabella lo mostrerà.

## 4. Procedura

1. Commit di protocollo, script e test.
2. Simone genera nell'app il calendario della S13, vuoto.
3. `congela`, poi `potenza` sul calendario vero della S13 (integrato con la
   S12); commit del congelamento e del report della potenza.
4. Simone scrive la S13.
5. `valuta --stagione 13 --file ../docs/preregistrazione/s13-congelamento.json`
   e commit del report, qualunque sia l'esito.
6. Solo dopo, eventuali nuove stime o modifiche al modello.

**Correzione di procedura (03/12/2026, dopo la deviazione della S15).** Il
commit del congelamento fa parte del comando di congelamento e non aspetta
un OK separato: `congela`, registrazione, attesi definitivi e commit sono un
unico passo. L'autore comincia a scrivere la stagione solo dopo aver ricevuto
l'hash di quel commit.

**Correzione di procedura (03/12/2026): ordine delle partite.** Dai
prossimi protocolli, una nuova versione del codice: `ORDER BY id` nella
lettura delle partite e un ordinamento canonico del calendario, così il Monte
Carlo non dipende dall'ordine fisico delle righe nel DB (che cambia con il
ripristino e con l'ordine in cui si scrivono i risultati). Non vale per la
S15, valutata con il codice fissato (sezione 9 del protocollo s15-1).

## 5. Prova a secco sulla S12

Lo script è stato provato sulla S12 con la stima corrente (base S11, stessa
procedura, 200 estrazioni, prima dell'aggiunta della forma condizionata). Serve a verificare il funzionamento, non il modello: la S12 è fra
i dati della stima, quindi i risultati sono ottimistici.

| Metrica | Osservato | Intervallo al 95% | Esito |
|---|---|---|---|
| Gol a partita | 3,17 | 2,78–3,55 | passa |
| Tabella dei punteggi | Σz² 0,49 | soglia 19,5 | passa (in campione: troppo bene per essere informativo) |
| Log-score contro A | +0,005 | ≥ −0,017 | passa |
| Log-score contro B | +0,226 | ≥ +0,145 | passa |
| DSS contro A | +0,014 | ≥ −0,039 | passa |
| DSS contro B | +0,547 | ≥ +0,328 | passa |
| Rotazione (controllo) | −0,03 | −0,26–+0,25 | |
| Supplementari (controllo) | 25 | 19–35 | |
| Rigori (controllo) | 7 | 3–14 | |

## 6. Limiti dichiarati

- I numeri attesi della sezione 2 usano il calendario della S12; quelli veri
  si calcolano sulla S13.
- μ̄ e ρ del ritorno verso la media sono fissati, non estratti: l'incertezza
  sul livello è quella dell'innovazione e della stima di μ_12.
- Una stagione sola: per la gerarchia delle squadre il test non dice quasi
  nulla, e per rotazione, η e rigori la potenza è bassa.

## 7. Esito della valutazione (20/11/2026)

Valutazione ufficiale: `docs/preregistrazione/s13-valutazione.json`, commit
`6942c41`, con il modello congelato in `2f30f23`. Stagione 13: 591 partite,
tutte manuali, nessuna simulazione o estrazione della deriva prima della
valutazione. **Nessun fallimento.**

| Metrica | Osservato | Mediana attesa | Intervallo al 95% | Esito |
|---|---|---|---|---|
| Gol a partita al 90' | 3,37 | 3,26 | 2,92–3,65 | passa |
| Forma condizionata al totale (principale) | Σz² 12,10 | | soglia 12,89 | passa, p = 0,061 |
| Log-score contro B (sola media di lega) | +0,184 | +0,232 | ≥ +0,146 | passa |
| Log-score contro A (senza deriva) | +0,005 | +0,001 | ≥ −0,011 | passa |
| DSS contro B | +0,412 | +0,526 | ≥ +0,327 | passa |
| DSS contro A | +0,011 | +0,003 | ≥ −0,026 | passa |

Controlli di massima: rotazione −0,15 (errore standard 0,13); supplementari 21
(26,3 attesi con η, 18,4 con η = 0); rigori 7 (7,9 attesi). Tabella non
condizionata (descrittiva): Σz² 11,4, p 0,19; 2-1 112 contro 87 attesi (z 2,8).

**Note decise con il revisore (nessuna modifica al modello):**

- **L'eccesso di 2-1 non è trattato come difetto del modello.** Il test
  principale è passato (p = 0,061 contro la soglia dichiarata al 5%), e
  intervenire su un quasi-fallimento annullerebbe il senso della
  pre-registrazione. Inoltre Simone ha indicato i 2-1 come l'unico punto in cui
  si è forse sentito influenzato, sapendo che il modello li guarda. L'unica
  casella che quasi fa fallire il test è anche la sola sospettata di
  contaminazione, quindi non può essere usata come prova contro il modello.
- **La S13 è stata composta più rapidamente delle precedenti:** possibile spinta
  verso i punteggi più ovvi. Ipotesi non verificata.
- **Le forze hanno reso un po' meno del previsto** (log-score contro la sola
  media di lega +0,18 contro +0,23 atteso, dentro l'intervallo): da riguardare
  alla prossima stagione nuova, non ora.

**Nota successiva (22/11/2026):** le due tabelle dei punteggi usano la stessa
base per attesi e osservati (585 partite col 90' noto), ma l'esclusione delle 6
partite ai rigori senza il 90' scritto è selezionata sull'esito (sono pareggi
al 90'). Includendole, il Σz² del test principale passerebbe da 12,10 a circa
11,75: il superamento regge a maggior ragione. Dettagli in
`docs/preregistrazione/s13-valutazione-nota.md`. Il report non è stato rifatto.

## 8. Seconda applicazione: stagione 14 (28/11/2026)

Stesso protocollo (`preregistrazione-s13-1`), applicato alla S14 senza
modifiche. Congelamento `docs/preregistrazione/s14-congelamento.json`
(stima 5, commit `cdf8a8b`; codice congelato `7c827c4`), registrato nel DB
come congelamento id 2 prima del primo risultato: calendario di 436 partite,
tutte vuote. Valutazione ufficiale: `docs/preregistrazione/s14-valutazione.json`.
Stagione 14: 591 partite, tutte manuali, 585 col 90' noto. **Il test
principale fallisce.**

| Metrica | Osservato | Atteso | Soglia o intervallo | Esito |
|---|---|---|---|---|
| Gol a partita al 90' | 3,48 | 3,38 | 3,01–3,76 | passa |
| Forma condizionata al totale (principale) | Σz² 18,84 | | soglia 13,15 | **fallisce, p = 0,012** |
| Log-score contro B (sola media di lega) | +0,209 | +0,230 | ≥ +0,148 | passa |
| Log-score contro A (senza deriva) | −0,0002 | +0,0001 | ≥ −0,0009 | passa |
| DSS contro B | +0,480 | +0,518 | ≥ +0,328 | passa |
| DSS contro A | −0,0007 | +0,0001 | ≥ −0,0021 | passa |

Controlli di massima: rotazione +0,03 (errore standard 0,13); supplementari 18
(23,9 attesi con η, 17,9 con η = 0); rigori 8 (7,2 attesi).

Forma condizionata al totale, osservati − attesi: 2-0 +14,9 (z +2,8), 1-1
−14,9 (z −2,8), 3-1 +8,7, 2-1 +5,8, 2-2 −1,0. A 2 gol totali le classi sono
solo 2-0 e 1-1, quindi i primi due scarti sono un fenomeno solo; la soglia
viene dalla distribuzione simulata della stessa statistica e ne tiene conto.
Tabella descrittiva: 1-0 32 contro 51,5 attesi (z −1,8), 2-0 87 contro 68
(z +1,9), 2-1 104 contro 89,5 (z +1,6); Σz² 12,28, p 0,16. Lettura: meno
pareggi e meno vittorie di misura, più vittorie con due gol di scarto, oltre
quanto la stima 5 abbia catturato.

**Partite censurate.** 6 partite ai rigori senza il 90' scritto (4 a 1-1 e 2 a
2-2 alla fine dei supplementari). Escluderle seleziona sull'esito, come nella
S13; contandole con i punteggi compatibili (calcolo approssimato, forze
puntuali) il Σz² scende a circa 15,4, ancora sopra la soglia: il fallimento
non dipende da loro. **Restano censurate:** nessun 90' viene aggiunto a
posteriori, né per la valutazione né per la stima, perché sarebbe un dato
creato dopo aver visto il risultato. Il modello le tratta già come censurate
(somma sui 90' compatibili).

**Testimonianza di Simone.** Dopo aver letto la valutazione della S13 pensa di
aver evitato i 2-1, che lì risultavano in eccesso. I dati la confermano solo in
parte: nella S14 i 2-1 sono ancora un po' sopra il previsto (+5,8 a parità di
gol), e lo scarto principale è un altro, 2-0 al posto di 1-1. Annotata come
testimonianza, come quella sui 2-1 della S13, non come spiegazione. È la
seconda volta che l'autore legge la propria valutazione e cambia: da qui in
poi un test può misurare la reazione al test precedente invece dello stile.
Per questo l'analisi successiva (deriva o salto) è in cieco per l'autore fino
a quando non avrà scritto la S15.

**Regola dalla S15:** per ogni partita che va ai supplementari Simone scrive
anche il 90', con la notazione `x-y [z-w] (a-b)`.

**Conseguenze.** Il fallimento resta tale: nessuna soglia cambia e nessuna
modifica del modello si giustifica con la S14. L'ipotesi che lo stile sui
margini si muova più in fretta dei pesi del modello (S13: eccesso di 2-1; S14:
2-0 contro 1-1) è nata guardando i dati: si controlla prima con un'analisi di
sola lettura (deriva o salto, criterio fissato prima di guardare) e, se porta
a una modifica, con un nuovo protocollo pre-registrato sulla S15.
