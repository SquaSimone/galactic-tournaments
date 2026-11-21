# Nota alla valutazione della S13 (22/11/2026)

Nota aggiunta dopo la valutazione ufficiale (`s13-valutazione.json`, commit
`6942c41`), senza rifare il report.

**Basi delle due tabelle dei punteggi.** Attesi e osservati usano la stessa
base: le 585 partite della S13 con il 90' noto, perché le stagioni simulate si
contano sulle stesse posizioni. Non c'è un confronto 591 contro 585.

**Esclusione selezionata sull'esito.** Le 6 partite escluse sono quelle ai
rigori senza il 90' scritto (Turno 2, quarti della Champions, finale della
League, ottavi della Cup, ritorno dei quarti della Cup, finale della SuperCup):
5 sono gare secche, quindi pari al 90' per costruzione. Escluderle toglie
pareggi agli osservati più di quanto ne tolga agli attesi. L'effetto è stato
misurato a posteriori con la stima congelata (medie puntuali, sola lettura):

- **test principale (forma condizionata al totale):** includendo le 6 partite,
  ripartite sui punteggi compatibili con le probabilità del modello, Σz² passa
  da 12,10 a circa 11,75 (soglia 12,89). Gli scarti cambiano su 2-0 (+0,8 →
  −0,8), 3-1 (+5,3 → +4,6), 1-1 (−0,8 → +0,8), 2-2 (−3,2 → −2,4); il 2-1
  (+17,5) non cambia. L'esclusione aveva reso il test leggermente più severo:
  il superamento regge a maggior ragione;
- **tabella secondaria (descrittiva):** 1-1 da 60 a 63,6, 2-2 da 26 a 27,3,
  0-0 da 13 a 14; le altre classi invariate.

Il pannello (fase 2) conta invece tutte le partite, con le censurate ripartite
sui punteggi compatibili. Per una prossima pre-registrazione conviene fare lo
stesso, deciso prima.
