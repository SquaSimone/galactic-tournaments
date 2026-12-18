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

## Definitivo

Da aggiungere al congelamento, sul calendario iniziale della S16 con i turni mancanti presi dalla S15.
