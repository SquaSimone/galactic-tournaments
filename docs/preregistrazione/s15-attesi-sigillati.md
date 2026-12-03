# Attesi e potenza della S15 (allegato sigillato)

**Da non leggere per l'autore prima di aver finito la S15.** Nel protocollo (`docs/preregistrazione-s15.md`) si riportano solo commit e SHA-256 di questo file.

## Provvisorio (29/11/2026)

Stima 6, calendario della S14 (591 partite, nessuna Silver Cup), percorso `preregistrazione-s15-1` (`report_s15`, alternative di potenza: Poisson e 2-0/3-1 attenuati al 70%), 1000 estrazioni. Congelamento calcolato in memoria, né scritto né registrato. Script: scratchpad `attesi_s15.py`.

```json
{
  "protocollo": "preregistrazione-s15-1",
  "stagione": 15,
  "stima_id": 6,
  "partite": 591,
  "partite_90_noto": 591,
  "ritorni_esclusi": 0,
  "eliminazioni": 95,
  "fase1_champions": 180,
  "estrazioni": 1000,
  "stagioni_simulate": 2000,
  "metriche": {
    "gol_90": {
      "media_attesa": 3.4329763113367173,
      "mediana_attesa": 3.431472081218274,
      "se_attesa_una_stagione": 0.1738636341455345,
      "intervallo_95": [
        3.099746192893401,
        3.76992385786802
      ],
      "regola": "fuori dall'intervallo predittivo al 95%",
      "se_da_parametri": 0.16390145202394485
    },
    "logscore_M_meno_A": {
      "media_attesa": 0.0003637685022528787,
      "mediana_attesa": 0.00033859893124913625,
      "se_attesa_una_stagione": 0.0028536823191777977,
      "intervallo_95": [
        -0.0048377359212367875,
        0.0060985155394849425
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "logscore_M_meno_B": {
      "media_attesa": 0.23065056196978603,
      "mediana_attesa": 0.22948701121381163,
      "se_attesa_una_stagione": 0.04245389841854429,
      "intervallo_95": [
        0.1476866343233168,
        0.3176934929312385
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "dss_A_meno_M": {
      "media_attesa": 0.0006967711289439616,
      "mediana_attesa": 0.0008387579626943501,
      "se_attesa_una_stagione": 0.0057486072640867214,
      "intervallo_95": [
        -0.010369159429221444,
        0.011712994738150028
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "dss_B_meno_M": {
      "media_attesa": 0.5230062262385978,
      "mediana_attesa": 0.5192736667660858,
      "se_attesa_una_stagione": 0.10396138897802126,
      "intervallo_95": [
        0.32910920464881643,
        0.7415680154171633
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "rotazione_residuo_favorito": {
      "media_attesa": 0.0005275215790273759,
      "mediana_attesa": 0.00527474380124957,
      "se_attesa_una_stagione": 0.12980687184562764,
      "intervallo_95": [
        -0.24472525619875038,
        0.26638585491236066
      ],
      "regola": "controllo di massima: riportato, non decide",
      "segnale_senza_rotazione": 0.16755431174261456,
      "z_atteso_senza_rotazione": 1.290796930549855
    },
    "supplementari": {
      "media_attesa": 23.414,
      "mediana_attesa": 23.0,
      "se_attesa_una_stagione": 4.148518904928876,
      "intervallo_95": [
        15.0,
        32.0
      ],
      "regola": "controllo di massima: riportato, non decide",
      "attesi_con_eta_0": 18.373300317897044,
      "z_atteso_senza_eta": -1.2269599789334755
    },
    "rigori": {
      "media_attesa": 7.7515,
      "mediana_attesa": 8.0,
      "se_attesa_una_stagione": 2.7366937161926113,
      "intervallo_95": [
        3.0,
        13.024999999999864
      ],
      "regola": "controllo di massima: riportato, non decide"
    }
  },
  "tabella_punteggi": {
    "test": "secondario, descrittivo",
    "attese": {
      "0-0": 10.0,
      "1-0": 47.6,
      "2-0": 70.3,
      "2-1": 92.9,
      "3-1": 87.1,
      "1-1": 53.0,
      "2-2": 36.2,
      "oltre 5 gol": 60.6
    },
    "sd": {
      "0-0": 3.69,
      "1-0": 10.0,
      "2-0": 9.89,
      "2-1": 8.92,
      "3-1": 9.05,
      "1-1": 8.25,
      "2-2": 5.87,
      "oltre 5 gol": 13.64
    },
    "chi2_sim_95": 17.43653788853827,
    "potenza": {
      "poisson": 0.9895,
      "attenuata": 0.5125
    }
  },
  "forma_condizionata_al_totale": {
    "test": "principale (soglia al 5%)",
    "classi_attive": [
      "2-0",
      "2-1",
      "3-1",
      "1-1",
      "2-2"
    ],
    "sd_osservati_meno_attesi": {
      "0-0": 0.0,
      "1-0": 0.0,
      "2-0": 5.25,
      "2-1": 5.11,
      "3-1": 5.54,
      "1-1": 5.25,
      "2-2": 5.01,
      "oltre 5 gol": 0.0
    },
    "soglia_somma_z2_95": 12.77248173745021,
    "gradi_effettivi": 5,
    "partite_nel_test_attese": 393.914,
    "partite_nel_test_intervallo_95": [
      362.0,
      422.02499999999986
    ],
    "potenza": {
      "poisson": {
        "potenza": 0.6885,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": -5.3,
          "2-1": -1.1,
          "3-1": -17.4,
          "1-1": 5.3,
          "2-2": 6.2,
          "oltre 5 gol": 0.0
        }
      },
      "attenuata": {
        "potenza": 0.624,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": -9.5,
          "2-1": -0.1,
          "3-1": -10.2,
          "1-1": 9.5,
          "2-2": 7.7,
          "oltre 5 gol": 0.0
        }
      }
    }
  },
  "test_principale": "competizioni di S13 e S14, Galactic Silver Cup esclusa",
  "silver_cup": null,
  "ipotesi_sigillate": {
    "H1_pareggi": {
      "direzione": "minore",
      "mediana_attesa": 111.0,
      "soglia_unilaterale_5": 96.0
    },
    "H2_2-1": {
      "direzione": "maggiore",
      "mediana_attesa": 93.0,
      "soglia_unilaterale_5": 108.0
    }
  },
  "nota": "PROVVISORIO: stima 6, calendario della S14 (nessuna Silver Cup), 1000 estrazioni. Il definitivo si calcola sul calendario vero della S15 al congelamento."
}
```



## Definitivo



Congelamento `docs/preregistrazione/s15-congelamento.json` (stima 6, registrato con id 3, SHA-256 `1f290b2246ca30030e861c44f3f9769de9c5f83194a75fea96802fc01a12e0cc`, commit del codice 964d780). Calendario della S15 al congelamento: 436 partite generate (id fino a 21096: fase a classifica della Galactic League, turno 1 della Galactic Cup, gironi della Kings League, fase 1 della Galactic Champions Cup) più 155 partite dei turni non ancora generati prese dalla S14, come prevede `calendario_potenza`; Silver Cup assente (i suoi gironi dipendono dalla fase 1), quindi nessun blocco Silver. Percorso `report_s15`, alternative di potenza come nel provvisorio, 1000 estrazioni, un thread BLAS.

Calcolato il 03/12/2026, dopo che l'autore aveva cominciato a scrivere la S15: il calcolo usa solo gli abbinamenti, mai i risultati, e le righe generate dopo il congelamento (turno 2 della Galactic Cup, che dipende dai risultati del turno 1) sono escluse e sostituite dal turno della S14, come al congelamento. Il risultato è quello che si sarebbe ottenuto il giorno del congelamento. Script: scratchpad `attesi_definitivi.py`.

```json
{
  "protocollo": "preregistrazione-s15-1",
  "stagione": 15,
  "stima_id": 6,
  "partite": 591,
  "partite_90_noto": 591,
  "ritorni_esclusi": 0,
  "eliminazioni": 95,
  "fase1_champions": 180,
  "estrazioni": 1000,
  "stagioni_simulate": 2000,
  "metriche": {
    "gol_90": {
      "media_attesa": 3.427715736040609,
      "mediana_attesa": 3.4179357021996615,
      "se_attesa_una_stagione": 0.17587283572920087,
      "intervallo_95": [
        3.1014382402707272,
        3.7665820642977996
      ],
      "regola": "fuori dall'intervallo predittivo al 95%",
      "se_da_parametri": 0.16373080682700142
    },
    "logscore_M_meno_A": {
      "media_attesa": 0.00035486918654264364,
      "mediana_attesa": 0.00032179718638631206,
      "se_attesa_una_stagione": 0.0028662808429655803,
      "intervallo_95": [
        -0.004850119621056803,
        0.005811656269650214
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "logscore_M_meno_B": {
      "media_attesa": 0.22391878189158904,
      "mediana_attesa": 0.22297512913353154,
      "se_attesa_una_stagione": 0.04024380160126462,
      "intervallo_95": [
        0.14718274940488044,
        0.3032552629070765
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "dss_A_meno_M": {
      "media_attesa": 0.0006722526206720601,
      "mediana_attesa": 0.0008177440102247167,
      "se_attesa_una_stagione": 0.005774032884042923,
      "intervallo_95": [
        -0.010368492708944025,
        0.011375588321384354
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "dss_B_meno_M": {
      "media_attesa": 0.5066114904221618,
      "mediana_attesa": 0.5009350036780659,
      "se_attesa_una_stagione": 0.09802181144472508,
      "intervallo_95": [
        0.3229912548612674,
        0.7006582420670588
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "rotazione_residuo_favorito": {
      "media_attesa": -0.0011242673002803088,
      "mediana_attesa": -0.002465933966946955,
      "se_attesa_una_stagione": 0.12304037133108432,
      "intervallo_95": [
        -0.24135482285583584,
        0.24753406603305303
      ],
      "regola": "controllo di massima: riportato, non decide",
      "segnale_senza_rotazione": 0.1659231260286365,
      "z_atteso_senza_rotazione": 1.3485258881587792
    },
    "supplementari": {
      "media_attesa": 23.4995,
      "mediana_attesa": 23.0,
      "se_attesa_una_stagione": 4.236150638978512,
      "intervallo_95": [
        15.0,
        32.0
      ],
      "regola": "controllo di massima: riportato, non decide",
      "attesi_con_eta_0": 18.402638280394772,
      "z_atteso_senza_eta": -1.203790992597935
    },
    "rigori": {
      "media_attesa": 7.823,
      "mediana_attesa": 8.0,
      "se_attesa_una_stagione": 2.7199945193129613,
      "intervallo_95": [
        3.0,
        14.0
      ],
      "regola": "controllo di massima: riportato, non decide"
    }
  },
  "tabella_punteggi": {
    "test": "secondario, descrittivo",
    "attese": {
      "0-0": 10.2,
      "1-0": 47.9,
      "2-0": 70.2,
      "2-1": 92.9,
      "3-1": 87.2,
      "1-1": 53.3,
      "2-2": 36.3,
      "oltre 5 gol": 60.2
    },
    "sd": {
      "0-0": 3.76,
      "1-0": 10.16,
      "2-0": 10.24,
      "2-1": 9.14,
      "3-1": 9.17,
      "1-1": 8.31,
      "2-2": 6.06,
      "oltre 5 gol": 13.8
    },
    "chi2_sim_95": 17.345650204514033,
    "potenza": {
      "poisson": 0.9885,
      "attenuata": 0.485
    }
  },
  "forma_condizionata_al_totale": {
    "test": "principale (soglia al 5%)",
    "classi_attive": [
      "2-0",
      "2-1",
      "3-1",
      "1-1",
      "2-2"
    ],
    "sd_osservati_meno_attesi": {
      "0-0": 0.0,
      "1-0": 0.0,
      "2-0": 5.39,
      "2-1": 5.14,
      "3-1": 5.68,
      "1-1": 5.39,
      "2-2": 5.3,
      "oltre 5 gol": 0.0
    },
    "soglia_somma_z2_95": 13.551438614981715,
    "gradi_effettivi": 5,
    "partite_nel_test_attese": 393.863,
    "partite_nel_test_intervallo_95": [
      362.0,
      422.0
    ],
    "potenza": {
      "poisson": {
        "potenza": 0.62,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": -5.1,
          "2-1": -1.3,
          "3-1": -17.3,
          "1-1": 5.1,
          "2-2": 6.2,
          "oltre 5 gol": 0.0
        }
      },
      "attenuata": {
        "potenza": 0.5745,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": -9.8,
          "2-1": 0.0,
          "3-1": -10.2,
          "1-1": 9.8,
          "2-2": 7.8,
          "oltre 5 gol": 0.0
        }
      }
    }
  },
  "test_principale": "competizioni di S13 e S14, Galactic Silver Cup esclusa",
  "silver_cup": null,
  "ipotesi_sigillate": {
    "H1_pareggi": {
      "direzione": "minore",
      "mediana_attesa": 111.0,
      "soglia_unilaterale_5": 95.0
    },
    "H2_2-1": {
      "direzione": "maggiore",
      "mediana_attesa": 93.0,
      "soglia_unilaterale_5": 109.0
    }
  },
  "nota": "DEFINITIVO: congelamento registrato (stima 6, 1000 estrazioni); calendario della S15 al congelamento (436 partite generate, id <= 21096) integrato con i turni non ancora generati presi dalla S14 (155 partite); Silver Cup assente dal calendario al congelamento (0 partite)."
}
```
