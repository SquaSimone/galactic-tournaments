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



Da aggiungere al congelamento, sul calendario vero della S15.
