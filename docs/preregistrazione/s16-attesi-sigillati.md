# Attesi e potenza della S16 (allegato sigillato)

**Da non leggere per l'autore prima di aver finito la S16.** Nel protocollo (`docs/preregistrazione-s16.md`) si riportano solo commit e SHA-256 di questo file.

## Provvisorio (18/12/2026)

Stima 7 (S1–S15), calendario completo della S15 (624 partite, Silver Cup compresa), percorso `preregistrazione-s16-1` (`report_s16`), 1000 estrazioni, un thread. Codice al commit `32b76b9` senza modifiche non committate. Congelamento calcolato in memoria, né scritto né registrato. Alternative di potenza per il test principale: diagonale al 90' per f = 0,85, 0,90 e 0,95, rinormalizzata (oltre a Poisson e 2-0/3-1 attenuati, come nella S15). Il JSON qui sotto ha SHA-256 `78ba80c7cbab3b353de6166697b63b06bad7ac6d3fd90378301e4e00c121509b`.

```json
{
  "protocollo": "preregistrazione-s16-1",
  "stagione": 16,
  "stima_id": 7,
  "partite": 624,
  "partite_90_noto": 624,
  "ritorni_esclusi": 0,
  "eliminazioni": 110,
  "fase1_champions": 180,
  "estrazioni": 1000,
  "stagioni_simulate": 2000,
  "metriche": {
    "gol_90": {
      "media_attesa": 3.4058982371794873,
      "mediana_attesa": 3.3990384615384617,
      "se_attesa_una_stagione": 0.17334608531875087,
      "intervallo_95": [
        3.0656650641025642,
        3.753245192307692
      ],
      "regola": "fuori dall'intervallo predittivo al 95%",
      "se_da_parametri": 0.16030981899464133
    },
    "logscore_M_meno_A": {
      "media_attesa": 0.00024055511968782821,
      "mediana_attesa": 0.00023420092670883462,
      "se_attesa_una_stagione": 0.0022669033185947775,
      "intervallo_95": [
        -0.004075898753483319,
        0.004787068055475879
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "logscore_M_meno_B": {
      "media_attesa": 0.21835528981961164,
      "mediana_attesa": 0.2170754913464573,
      "se_attesa_una_stagione": 0.0399378269607246,
      "intervallo_95": [
        0.14308994793642535,
        0.29790573316376473
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "dss_A_meno_M": {
      "media_attesa": 0.0004471032405796591,
      "mediana_attesa": 0.0005771518008117784,
      "se_attesa_una_stagione": 0.004578162095251417,
      "intervallo_95": [
        -0.00871447453868259,
        0.009509674922121387
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "dss_B_meno_M": {
      "media_attesa": 0.49376337301790013,
      "mediana_attesa": 0.4889088477781079,
      "se_attesa_una_stagione": 0.10001582623462936,
      "intervallo_95": [
        0.31045367883092373,
        0.7003269938231851
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "rotazione_residuo_favorito": {
      "media_attesa": 0.0008883739176007383,
      "mediana_attesa": 4.670725093408971e-05,
      "se_attesa_una_stagione": 0.13098387040152143,
      "intervallo_95": [
        -0.24995329274906591,
        0.2611578183620452
      ],
      "regola": "controllo di massima: riportato, non decide",
      "segnale_senza_rotazione": 0.16812487328193976,
      "z_atteso_senza_rotazione": 1.283554019029712
    },
    "supplementari": {
      "media_attesa": 26.0945,
      "mediana_attesa": 26.0,
      "se_attesa_una_stagione": 4.371627307154205,
      "intervallo_95": [
        18.0,
        35.0
      ],
      "regola": "controllo di massima: riportato, non decide",
      "attesi_con_eta_0": 20.709024925516456,
      "z_atteso_senza_eta": -1.2254418015816855
    },
    "rigori": {
      "media_attesa": 8.631,
      "mediana_attesa": 9.0,
      "se_attesa_una_stagione": 2.9113703025412723,
      "intervallo_95": [
        3.0,
        15.0
      ],
      "regola": "controllo di massima: riportato, non decide"
    }
  },
  "tabella_punteggi": {
    "test": "secondario, descrittivo",
    "attese": {
      "0-0": 11.5,
      "1-0": 53.2,
      "2-0": 76.4,
      "2-1": 98.7,
      "3-1": 90.9,
      "1-1": 55.4,
      "2-2": 38.0,
      "oltre 5 gol": 63.7
    },
    "sd": {
      "0-0": 4.14,
      "1-0": 10.55,
      "2-0": 10.75,
      "2-1": 9.66,
      "3-1": 9.63,
      "1-1": 8.83,
      "2-2": 5.98,
      "oltre 5 gol": 14.16
    },
    "chi2_sim_95": 18.335934207676438,
    "potenza": {
      "poisson": 0.972,
      "attenuata": 0.421,
      "pareggi x0.85": 0.0685,
      "pareggi x0.9": 0.041,
      "pareggi x0.95": 0.0345
    }
  },
  "forma_condizionata_al_totale": {
    "test": "metrica di controllo (soglia al 5%)",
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
      "2-0": 5.72,
      "2-1": 5.42,
      "3-1": 5.61,
      "1-1": 5.72,
      "2-2": 5.09,
      "oltre 5 gol": 0.0
    },
    "soglia_somma_z2_95": 13.134676021892615,
    "gradi_effettivi": 5,
    "partite_nel_test_attese": 414.2375,
    "partite_nel_test_intervallo_95": [
      382.0,
      443.0
    ],
    "potenza": {
      "poisson": {
        "potenza": 0.7605,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": -7.2,
          "2-1": -1.1,
          "3-1": -19.0,
          "1-1": 7.2,
          "2-2": 6.2,
          "oltre 5 gol": 0.0
        }
      },
      "attenuata": {
        "potenza": 0.608,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": -10.3,
          "2-1": 0.1,
          "3-1": -10.4,
          "1-1": 10.3,
          "2-2": 8.1,
          "oltre 5 gol": 0.0
        }
      },
      "pareggi x0.85": {
        "potenza": 0.145,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": 5.0,
          "2-1": -0.2,
          "3-1": 3.8,
          "1-1": -5.0,
          "2-2": -4.1,
          "oltre 5 gol": 0.0
        }
      },
      "pareggi x0.9": {
        "potenza": 0.079,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": 3.1,
          "2-1": 0.0,
          "3-1": 2.6,
          "1-1": -3.1,
          "2-2": -2.8,
          "oltre 5 gol": 0.0
        }
      },
      "pareggi x0.95": {
        "potenza": 0.0505,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": 1.6,
          "2-1": 0.2,
          "3-1": 1.2,
          "1-1": -1.6,
          "2-2": -1.4,
          "oltre 5 gol": 0.0
        }
      }
    }
  },
  "popolazione": "tutte le partite della stagione con il 90' noto, Galactic Silver Cup compresa",
  "test_principale": {
    "statistica": "pareggi al 90'",
    "direzione": "minore",
    "partite": 624,
    "media_attesa": 116.743,
    "mediana_attesa": 117.0,
    "quantile_unilaterale_5": 99.95,
    "intervallo_95": [
      96.0,
      138.0
    ],
    "regola": "confermata se p unilaterale < 0,05 (p = quota di stagioni simulate con conteggio ≤ osservato)",
    "potenza": {
      "poisson": {
        "potenza": 0.0005,
        "mediana": 131.5
      },
      "attenuata": {
        "potenza": 0.003,
        "mediana": 127.0
      },
      "pareggi x0.85": {
        "potenza": 0.3585,
        "mediana": 102.0
      },
      "pareggi x0.9": {
        "potenza": 0.194,
        "mediana": 107.0
      },
      "pareggi x0.95": {
        "potenza": 0.0985,
        "mediana": 112.0
      }
    }
  },
  "secondarie": {
    "pareggi_senza_silver_cup": {
      "statistica": "pareggi al 90'",
      "direzione": "minore",
      "partite": 591,
      "media_attesa": 109.333,
      "mediana_attesa": 109.0,
      "quantile_unilaterale_5": 93.0,
      "intervallo_95": [
        89.0,
        130.0
      ],
      "regola": "confermata se p unilaterale < 0,05 (p = quota di stagioni simulate con conteggio ≤ osservato)",
      "nota": "secondaria: riportata, non decide"
    },
    "forma_senza_silver_cup": {
      "test": "secondaria, come il test principale di S13–S15",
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
        "2-0": 5.51,
        "2-1": 5.26,
        "3-1": 5.48,
        "1-1": 5.51,
        "2-2": 4.95,
        "oltre 5 gol": 0.0
      },
      "soglia_somma_z2_95": 12.949773190932289,
      "gradi_effettivi": 5,
      "partite_nel_test_attese": 391.7265,
      "partite_nel_test_intervallo_95": [
        360.0,
        420.0
      ],
      "nota": "secondaria: riportata, non decide"
    },
    "due_a_uno": {
      "statistica": "2-1 o 1-2 al 90'",
      "direzione": "maggiore",
      "partite": 624,
      "media_attesa": 98.6655,
      "mediana_attesa": 99.0,
      "quantile_unilaterale_5": 115.0,
      "intervallo_95": [
        80.0,
        118.0
      ],
      "regola": "confermata se p unilaterale < 0,05 (p = quota di stagioni simulate con conteggio ≥ osservato)",
      "nota": "secondaria: riportata, non decide"
    },
    "silver_cup": {
      "protocollo": "preregistrazione-s16-1",
      "stagione": 16,
      "stima_id": 7,
      "partite": 33,
      "partite_90_noto": 33,
      "ritorni_esclusi": 0,
      "eliminazioni": 15,
      "fase1_champions": 0,
      "estrazioni": 1000,
      "stagioni_simulate": 2000,
      "metriche": {
        "gol_90": {
          "media_attesa": 3.242181818181818,
          "mediana_attesa": 3.242424242424242,
          "se_attesa_una_stagione": 0.31441604724305894,
          "intervallo_95": [
            2.6666666666666665,
            3.878787878787879
          ],
          "regola": "fuori dall'intervallo predittivo al 95%",
          "se_da_parametri": 0.16231828596922354
        },
        "logscore_M_meno_A": {
          "media_attesa": 0.00010290015409213754,
          "mediana_attesa": 7.516544818050275e-05,
          "se_attesa_una_stagione": 0.004012306856112697,
          "intervallo_95": [
            -0.007657127348157563,
            0.007926077580342882
          ],
          "regola": "sotto il 2,5° percentile della predittiva"
        },
        "logscore_M_meno_B": {
          "media_attesa": 0.10091184199147868,
          "mediana_attesa": 0.10135575847429906,
          "se_attesa_una_stagione": 0.0809493270129023,
          "intervallo_95": [
            -0.057700021242666405,
            0.2648796749679703
          ],
          "regola": "sotto il 2,5° percentile della predittiva"
        },
        "dss_A_meno_M": {
          "media_attesa": 0.000159193119857298,
          "mediana_attesa": 0.00048196243208314867,
          "se_attesa_una_stagione": 0.008100611190730063,
          "intervallo_95": [
            -0.016059646650423233,
            0.015596744236344539
          ],
          "regola": "sotto il 2,5° percentile della predittiva"
        },
        "dss_B_meno_M": {
          "media_attesa": 0.22813284338938133,
          "mediana_attesa": 0.22826593935715966,
          "se_attesa_una_stagione": 0.19042445389902773,
          "intervallo_95": [
            -0.12910854339000882,
            0.6005572431010275
          ],
          "regola": "sotto il 2,5° percentile della predittiva"
        },
        "supplementari": {
          "media_attesa": 3.8745,
          "mediana_attesa": 4.0,
          "se_attesa_una_stagione": 1.7170392720992045,
          "intervallo_95": [
            1.0,
            7.0
          ],
          "regola": "controllo di massima: riportato, non decide",
          "attesi_con_eta_0": 3.097777044398281,
          "z_atteso_senza_eta": -0.46689892000087657
        },
        "rigori": {
          "media_attesa": 1.284,
          "mediana_attesa": 1.0,
          "se_attesa_una_stagione": 1.0995219298572987,
          "intervallo_95": [
            0.0,
            4.0
          ],
          "regola": "controllo di massima: riportato, non decide"
        }
      },
      "tabella_punteggi": {
        "test": "secondario, descrittivo",
        "attese": {
          "0-0": 0.8,
          "1-0": 3.1,
          "2-0": 4.1,
          "2-1": 5.5,
          "3-1": 4.6,
          "1-1": 3.6,
          "2-2": 2.4,
          "oltre 5 gol": 2.8
        },
        "sd": {
          "0-0": 0.9,
          "1-0": 1.75,
          "2-0": 1.91,
          "2-1": 2.14,
          "3-1": 1.99,
          "1-1": 1.8,
          "2-2": 1.51,
          "oltre 5 gol": 1.68
        },
        "chi2_sim_95": 16.425441990536477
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
          "2-0": 1.35,
          "2-1": 1.21,
          "3-1": 1.29,
          "1-1": 1.35,
          "2-2": 1.27,
          "oltre 5 gol": 0.0
        },
        "soglia_somma_z2_95": 13.52350951853264,
        "gradi_effettivi": 5,
        "partite_nel_test_attese": 22.518,
        "partite_nel_test_intervallo_95": [
          17.0,
          28.0
        ]
      },
      "nota": "descrittivo: riportato, non decide"
    }
  },
  "alternative_pareggi": {
    "fattori": [
      0.85,
      0.9,
      0.95
    ],
    "definizione": "tabella al 90' della predittiva con la diagonale (x = y) moltiplicata per f, poi rinormalizzata, partita per partita"
  },
  "congelamento_in_memoria": {
    "protocollo": "preregistrazione-s16-1",
    "stagione": 16,
    "stagione_base": 15,
    "commit": "32b76b9bac586a1526cb2b25b9fb7eeaf69f79b0",
    "modifiche_non_committate": false,
    "stima_id": 7,
    "stima_impronta": "4b13f52423ceb23272a280261a83fe2b0c2f4cb0d34bcbe23b0202221d8b3bf9",
    "estrazioni": 1000,
    "seme": 20261120
  },
  "nota": "PROVVISORIO: stima 7, calendario completo della S15 (Silver Cup compresa), 1000 estrazioni, un thread. Il definitivo si calcola al congelamento sul calendario iniziale della S16, con i turni mancanti presi dalla S15."
}
```

Script (`python attesi_s16.py <uscita>`, nel container del backend con il repository in /repo):

```python
"""Allegato sigillato della S16, versione provvisoria: stima corrente (7),
calendario completo della S15 (Silver Cup compresa), congelamento calcolato in
memoria (né scritto né registrato), percorso report_s16 con le alternative.
Nel terminale solo lo SHA-256 del JSON scritto."""
import hashlib
import json
import sys

import src.db as db
from src.simulazione import valuta_preregistrata as V

PAREGGI = (0.85, 0.90, 0.95)          # alternative di potenza: diagonale al 90' per f

cong = V.congela(16)
rec = db.leggi_stima(cong["stima_id"])
cal = V.calendario_potenza(15)
out = V.report_s16(cal, cong, rec, alternative=True, pareggi=PAREGGI)
out["alternative_pareggi"] = {"fattori": list(PAREGGI),
                              "definizione": "tabella al 90' della predittiva con la diagonale (x = y) "
                                             "moltiplicata per f, poi rinormalizzata, partita per partita"}
out["congelamento_in_memoria"] = {k: cong[k] for k in ("protocollo", "stagione", "stagione_base", "commit",
                                                       "modifiche_non_committate", "stima_id", "stima_impronta",
                                                       "estrazioni", "seme")}
out["nota"] = ("PROVVISORIO: stima 7, calendario completo della S15 (Silver Cup compresa), 1000 estrazioni, "
               "un thread. Il definitivo si calcola al congelamento sul calendario iniziale della S16, con i turni "
               "mancanti presi dalla S15.")
testo = json.dumps(out, indent=2, ensure_ascii=False)
with open(sys.argv[1], "w", encoding="utf-8") as f:
    f.write(testo)
print("scritto, sha256", hashlib.sha256(testo.encode("utf-8")).hexdigest())
```

## Definitivo (18/12/2026)

Congelamento `docs/preregistrazione/s16-congelamento.json` (stima 7, registro id 4, SHA-256 `4b6412c888a6515771924180aef817ea33f6e256dc5b31f5f1982a4da0ddbcea`, commit `cabd1e5`). Calendario: le 436 partite della S16 presenti al congelamento, senza risultati, più 188 partite della S15 per i turni non ancora generati. 1000 estrazioni, un thread, stesse alternative della versione provvisoria. Calcolato prima di ogni risultato della S16 (controllo dopo il calcolo: 436 righe, nessun risultato). Il JSON qui sotto ha SHA-256 `56723a44afd69dfc0b767a0c7468bb5e4b14b38f234d69321d44a3b4855b6442`.

```json
{
  "protocollo": "preregistrazione-s16-1",
  "stagione": 16,
  "stima_id": 7,
  "partite": 624,
  "partite_90_noto": 624,
  "ritorni_esclusi": 0,
  "eliminazioni": 110,
  "fase1_champions": 180,
  "estrazioni": 1000,
  "stagioni_simulate": 2000,
  "metriche": {
    "gol_90": {
      "media_attesa": 3.411296474358974,
      "mediana_attesa": 3.4086538461538463,
      "se_attesa_una_stagione": 0.1731255724453872,
      "intervallo_95": [
        3.076923076923077,
        3.7628605769230767
      ],
      "regola": "fuori dall'intervallo predittivo al 95%",
      "se_da_parametri": 0.16048281350924212
    },
    "logscore_M_meno_A": {
      "media_attesa": 0.00025903309420260284,
      "mediana_attesa": 0.00022732043831589913,
      "se_attesa_una_stagione": 0.002282739457713942,
      "intervallo_95": [
        -0.004143920565336005,
        0.004856055741644347
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "logscore_M_meno_B": {
      "media_attesa": 0.22629187034244683,
      "mediana_attesa": 0.2253528853415388,
      "se_attesa_una_stagione": 0.041082015742500824,
      "intervallo_95": [
        0.14343747255582248,
        0.30866016143137787
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "dss_A_meno_M": {
      "media_attesa": 0.0004669135310522165,
      "mediana_attesa": 0.00046032294179459006,
      "se_attesa_una_stagione": 0.004584185440857635,
      "intervallo_95": [
        -0.008705519656170606,
        0.00929556265681988
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "dss_B_meno_M": {
      "media_attesa": 0.5127441830784228,
      "mediana_attesa": 0.5110790955225085,
      "se_attesa_una_stagione": 0.10226943495383027,
      "intervallo_95": [
        0.31424499434562675,
        0.7149840195133096
      ],
      "regola": "sotto il 2,5° percentile della predittiva"
    },
    "rotazione_residuo_favorito": {
      "media_attesa": 0.002593636161770964,
      "mediana_attesa": 0.0006019694951043227,
      "se_attesa_una_stagione": 0.128742671791176,
      "intervallo_95": [
        -0.25495358606045126,
        0.2506019694951043
      ],
      "regola": "controllo di massima: riportato, non decide",
      "segnale_senza_rotazione": 0.1678484077884879,
      "z_atteso_senza_rotazione": 1.3037511607708627
    },
    "supplementari": {
      "media_attesa": 25.871,
      "mediana_attesa": 26.0,
      "se_attesa_una_stagione": 4.460976255773762,
      "intervallo_95": [
        17.0,
        35.0
      ],
      "regola": "controllo di massima: riportato, non decide",
      "attesi_con_eta_0": 20.65179565090151,
      "z_atteso_senza_eta": -1.1973043323952772
    },
    "rigori": {
      "media_attesa": 8.4605,
      "mediana_attesa": 8.0,
      "se_attesa_una_stagione": 2.899248621847675,
      "intervallo_95": [
        3.0,
        15.0
      ],
      "regola": "controllo di massima: riportato, non decide"
    }
  },
  "tabella_punteggi": {
    "test": "secondario, descrittivo",
    "attese": {
      "0-0": 11.4,
      "1-0": 52.9,
      "2-0": 76.6,
      "2-1": 98.2,
      "3-1": 90.6,
      "1-1": 55.2,
      "2-2": 37.9,
      "oltre 5 gol": 64.3
    },
    "sd": {
      "0-0": 4.07,
      "1-0": 10.69,
      "2-0": 10.66,
      "2-1": 9.59,
      "3-1": 9.71,
      "1-1": 8.54,
      "2-2": 6.06,
      "oltre 5 gol": 14.11
    },
    "chi2_sim_95": 17.754988037518416,
    "potenza": {
      "poisson": 0.9785,
      "attenuata": 0.433,
      "pareggi x0.85": 0.0735,
      "pareggi x0.9": 0.054,
      "pareggi x0.95": 0.047
    }
  },
  "forma_condizionata_al_totale": {
    "test": "metrica di controllo (soglia al 5%)",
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
      "2-0": 5.6,
      "2-1": 5.49,
      "3-1": 5.69,
      "1-1": 5.6,
      "2-2": 5.17,
      "oltre 5 gol": 0.0
    },
    "soglia_somma_z2_95": 12.864721027757797,
    "gradi_effettivi": 5,
    "partite_nel_test_attese": 413.7975,
    "partite_nel_test_intervallo_95": [
      382.0,
      442.0
    ],
    "potenza": {
      "poisson": {
        "potenza": 0.756,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": -7.2,
          "2-1": -1.2,
          "3-1": -19.1,
          "1-1": 7.2,
          "2-2": 6.2,
          "oltre 5 gol": 0.0
        }
      },
      "attenuata": {
        "potenza": 0.5965,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": -10.0,
          "2-1": -0.2,
          "3-1": -10.4,
          "1-1": 10.0,
          "2-2": 8.0,
          "oltre 5 gol": 0.0
        }
      },
      "pareggi x0.85": {
        "potenza": 0.152,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": 4.8,
          "2-1": -0.1,
          "3-1": 3.7,
          "1-1": -4.8,
          "2-2": -4.1,
          "oltre 5 gol": 0.0
        }
      },
      "pareggi x0.9": {
        "potenza": 0.0785,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": 3.1,
          "2-1": -0.0,
          "3-1": 2.3,
          "1-1": -3.1,
          "2-2": -2.5,
          "oltre 5 gol": 0.0
        }
      },
      "pareggi x0.95": {
        "potenza": 0.068,
        "scarto_medio_per_classe": {
          "0-0": 0.0,
          "1-0": 0.0,
          "2-0": 1.5,
          "2-1": -0.1,
          "3-1": 1.3,
          "1-1": -1.5,
          "2-2": -1.3,
          "oltre 5 gol": 0.0
        }
      }
    }
  },
  "popolazione": "tutte le partite della stagione con il 90' noto, Galactic Silver Cup compresa",
  "test_principale": {
    "statistica": "pareggi al 90'",
    "direzione": "minore",
    "partite": 624,
    "media_attesa": 116.236,
    "mediana_attesa": 116.0,
    "quantile_unilaterale_5": 99.0,
    "intervallo_95": [
      97.0,
      137.0
    ],
    "regola": "confermata se p unilaterale < 0,05 (p = quota di stagioni simulate con conteggio ≤ osservato)",
    "potenza": {
      "poisson": {
        "potenza": 0.001,
        "mediana": 131.0
      },
      "attenuata": {
        "potenza": 0.005,
        "mediana": 126.0
      },
      "pareggi x0.85": {
        "potenza": 0.379,
        "mediana": 102.0
      },
      "pareggi x0.9": {
        "potenza": 0.198,
        "mediana": 107.0
      },
      "pareggi x0.95": {
        "potenza": 0.112,
        "mediana": 112.0
      }
    }
  },
  "secondarie": {
    "pareggi_senza_silver_cup": {
      "statistica": "pareggi al 90'",
      "direzione": "minore",
      "partite": 591,
      "media_attesa": 108.826,
      "mediana_attesa": 109.0,
      "quantile_unilaterale_5": 93.0,
      "intervallo_95": [
        90.0,
        129.0
      ],
      "regola": "confermata se p unilaterale < 0,05 (p = quota di stagioni simulate con conteggio ≤ osservato)",
      "nota": "secondaria: riportata, non decide"
    },
    "forma_senza_silver_cup": {
      "test": "secondaria, come il test principale di S13–S15",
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
        "2-0": 5.41,
        "2-1": 5.36,
        "3-1": 5.5,
        "1-1": 5.41,
        "2-2": 5.02,
        "oltre 5 gol": 0.0
      },
      "soglia_somma_z2_95": 12.733407019760076,
      "gradi_effettivi": 5,
      "partite_nel_test_attese": 391.2865,
      "partite_nel_test_intervallo_95": [
        360.975,
        419.0
      ],
      "nota": "secondaria: riportata, non decide"
    },
    "due_a_uno": {
      "statistica": "2-1 o 1-2 al 90'",
      "direzione": "maggiore",
      "partite": 624,
      "media_attesa": 98.2245,
      "mediana_attesa": 98.0,
      "quantile_unilaterale_5": 114.0,
      "intervallo_95": [
        80.0,
        117.0
      ],
      "regola": "confermata se p unilaterale < 0,05 (p = quota di stagioni simulate con conteggio ≥ osservato)",
      "nota": "secondaria: riportata, non decide"
    },
    "silver_cup": {
      "protocollo": "preregistrazione-s16-1",
      "stagione": 16,
      "stima_id": 7,
      "partite": 33,
      "partite_90_noto": 33,
      "ritorni_esclusi": 0,
      "eliminazioni": 15,
      "fase1_champions": 0,
      "estrazioni": 1000,
      "stagioni_simulate": 2000,
      "metriche": {
        "gol_90": {
          "media_attesa": 3.242181818181818,
          "mediana_attesa": 3.242424242424242,
          "se_attesa_una_stagione": 0.31441604724305894,
          "intervallo_95": [
            2.6666666666666665,
            3.878787878787879
          ],
          "regola": "fuori dall'intervallo predittivo al 95%",
          "se_da_parametri": 0.16231828596922354
        },
        "logscore_M_meno_A": {
          "media_attesa": 0.00010290015409213754,
          "mediana_attesa": 7.516544818050275e-05,
          "se_attesa_una_stagione": 0.004012306856112697,
          "intervallo_95": [
            -0.007657127348157563,
            0.007926077580342882
          ],
          "regola": "sotto il 2,5° percentile della predittiva"
        },
        "logscore_M_meno_B": {
          "media_attesa": 0.10091184199147868,
          "mediana_attesa": 0.10135575847429906,
          "se_attesa_una_stagione": 0.0809493270129023,
          "intervallo_95": [
            -0.057700021242666405,
            0.2648796749679703
          ],
          "regola": "sotto il 2,5° percentile della predittiva"
        },
        "dss_A_meno_M": {
          "media_attesa": 0.000159193119857298,
          "mediana_attesa": 0.00048196243208314867,
          "se_attesa_una_stagione": 0.008100611190730063,
          "intervallo_95": [
            -0.016059646650423233,
            0.015596744236344539
          ],
          "regola": "sotto il 2,5° percentile della predittiva"
        },
        "dss_B_meno_M": {
          "media_attesa": 0.22813284338938133,
          "mediana_attesa": 0.22826593935715966,
          "se_attesa_una_stagione": 0.19042445389902773,
          "intervallo_95": [
            -0.12910854339000882,
            0.6005572431010275
          ],
          "regola": "sotto il 2,5° percentile della predittiva"
        },
        "supplementari": {
          "media_attesa": 3.8745,
          "mediana_attesa": 4.0,
          "se_attesa_una_stagione": 1.7170392720992045,
          "intervallo_95": [
            1.0,
            7.0
          ],
          "regola": "controllo di massima: riportato, non decide",
          "attesi_con_eta_0": 3.097777044398281,
          "z_atteso_senza_eta": -0.46689892000087657
        },
        "rigori": {
          "media_attesa": 1.284,
          "mediana_attesa": 1.0,
          "se_attesa_una_stagione": 1.0995219298572987,
          "intervallo_95": [
            0.0,
            4.0
          ],
          "regola": "controllo di massima: riportato, non decide"
        }
      },
      "tabella_punteggi": {
        "test": "secondario, descrittivo",
        "attese": {
          "0-0": 0.8,
          "1-0": 3.1,
          "2-0": 4.1,
          "2-1": 5.5,
          "3-1": 4.6,
          "1-1": 3.6,
          "2-2": 2.4,
          "oltre 5 gol": 2.8
        },
        "sd": {
          "0-0": 0.9,
          "1-0": 1.75,
          "2-0": 1.91,
          "2-1": 2.14,
          "3-1": 1.99,
          "1-1": 1.8,
          "2-2": 1.51,
          "oltre 5 gol": 1.68
        },
        "chi2_sim_95": 16.425441990536477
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
          "2-0": 1.35,
          "2-1": 1.21,
          "3-1": 1.29,
          "1-1": 1.35,
          "2-2": 1.27,
          "oltre 5 gol": 0.0
        },
        "soglia_somma_z2_95": 13.52350951853264,
        "gradi_effettivi": 5,
        "partite_nel_test_attese": 22.518,
        "partite_nel_test_intervallo_95": [
          17.0,
          28.0
        ]
      },
      "nota": "descrittivo: riportato, non decide"
    }
  },
  "alternative_pareggi": {
    "fattori": [
      0.85,
      0.9,
      0.95
    ],
    "definizione": "tabella al 90' della predittiva con la diagonale (x = y) moltiplicata per f, poi rinormalizzata, partita per partita"
  },
  "calendario": {
    "partite_s16": 436,
    "partite_dalla_s15": 188
  },
  "nota": "DEFINITIVO: congelamento s16-congelamento.json (stima 7), calendario iniziale della S16 con i turni mancanti presi dalla S15, 1000 estrazioni, un thread."
}
```

Script (`python attesi_s16_def.py <uscita>`):

```python
"""Allegato sigillato della S16, versione definitiva: congelamento scritto e
registrato (id 4), calendario iniziale della S16 con i turni mancanti presi
dalla S15, percorso report_s16 con le alternative. Nel terminale solo lo SHA-256."""
import hashlib
import json
import sys
from pathlib import Path

from src.simulazione import valuta_preregistrata as V

PAREGGI = (0.85, 0.90, 0.95)

cong, rec = V.carica_congelamento(Path("../docs/preregistrazione/s16-congelamento.json"))
cal = V.calendario_potenza(16, integra=15)
out = V.report_s16(cal, cong, rec, alternative=True, pareggi=PAREGGI)
out["alternative_pareggi"] = {"fattori": list(PAREGGI),
                              "definizione": "tabella al 90' della predittiva con la diagonale (x = y) "
                                             "moltiplicata per f, poi rinormalizzata, partita per partita"}
out["calendario"] = {"partite_s16": sum(p.stagione == 16 for p in cal.partite),
                     "partite_dalla_s15": sum(p.stagione == 15 for p in cal.partite)}
out["nota"] = ("DEFINITIVO: congelamento s16-congelamento.json (stima 7), calendario iniziale della S16 "
               "con i turni mancanti presi dalla S15, 1000 estrazioni, un thread.")
testo = json.dumps(out, indent=2, ensure_ascii=False)
with open(sys.argv[1], "w", encoding="utf-8") as f:
    f.write(testo)
print("scritto, sha256", hashlib.sha256(testo.encode("utf-8")).hexdigest(), out["calendario"])
```
