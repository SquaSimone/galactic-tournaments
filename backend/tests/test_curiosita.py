"""Record e curiosità (src/curiosita.py e /api/curiosita): regole su casi
costruiti a mano, e l'endpoint sul DB di prova, che non mostra la stagione
sotto test."""
import src.db as db
import src.main as main
from src import curiosita as C


def _r(s, comp, giornata, casa, ris, trasf):
    return {"stagione": s, "Competizione": comp, "giornata": giornata,
            "squadra_casa": casa, "risultato": ris, "squadra_trasferta": trasf}


def test_record_usano_il_punteggio_finale():
    righe = [_r(1, "galactic league", "Giornata 1", "A", "5-0", "B"),
             _r(1, "galactic cup", "Finale Cup", "C", "3-3 [2-2] (5-4)", "D"),   # 6 gol dopo i supplementari
             _r(2, "cup of 10", "Quarti Cup of 10", "E", "1-6", "F"),
             _r(2, "galactic league", "Giornata 2", "A", "", "B")]                 # senza risultato: fuori
    r = C.record_partite(righe)
    assert r["partite_contate"] == 3
    assert [p["risultato"] for p in r["scarto_piu_largo"]] == ["1-6", "5-0", "3-3 [2-2] (5-4)"]
    assert [p["gol"] for p in r["piu_gol"]] == [7, 6, 5]
    assert [p["competizione"] for p in r["scarto_per_competizione"]] == ["galactic league", "galactic cup", "cup"]


def test_dinastie_e_triplete():
    v = {1: {"galactic league": "A", "galactic cup": "A", "galactic champions cup": "A", "cup of 8": "B"},
         2: {"galactic league": "A", "galactic cup": "B", "cup of 10": "B"},
         3: {"galactic league": "A", "cup of 10": "C"},
         5: {"galactic league": "A"}}                                   # la 4 manca: la serie si interrompe
    d = C.dinastie(v)
    assert d["titoli_consecutivi"] == [
        {"competizione": "galactic league", "squadra": "A", "dal": 1, "al": 3, "titoli": 3},
        {"competizione": "cup", "squadra": "B", "dal": 1, "al": 2, "titoli": 2}]
    assert d["triplete"] == [{"stagione": 1, "squadra": "A"}]


def test_finali_vinte_ai_rigori_e_ripetute():
    fin = {"galactic cup": "Finale Cup", "cup of 10": "Finale Cup of 10"}
    righe = [_r(1, "galactic cup", "Finale Cup", "A", "1-1 (3-4)", "B"),
             _r(2, "cup of 10", "Finale Cup of 10", "A", "2-0", "B"),
             _r(2, "galactic cup", "Semifinale", "A", "9-0", "C")]          # non è una finale
    f = C.finali(righe, fin)
    assert f["per_squadra"] == [{"squadra": "A", "giocate": 2, "vinte": 1, "perse": 1},
                                {"squadra": "B", "giocate": 2, "vinte": 1, "perse": 1}]
    assert f["ripetute"][0]["squadre"] == ["A", "B"]
    assert [x["vincitrice"] for x in f["ripetute"][0]["finali"]] == ["B", "A"]


def test_rivalita_bilancio_dalla_prima_in_ordine_alfabetico():
    righe = [_r(1, "galactic league", "Giornata 1", "B", "2-1", "A"),
             _r(1, "galactic league", "Giornata 2", "A", "0-0", "B"),
             _r(1, "galactic cup", "Turno 1", "A", "3-1", "B"),
             _r(1, "galactic league", "Giornata 3", "C", "1-0", "D")]
    top = C.rivalita(righe)[0]
    assert top == {"squadra_a": "A", "squadra_b": "B", "partite": 3, "vinte_a": 1, "pari": 1, "vinte_b": 1,
                   "gol_a": 4, "gol_b": 3}


def test_salti_e_podio_del_ranking():
    pos = {1: {"A": 1, "B": 20, "C": 3}, 2: {"A": 15, "B": 2, "C": 3}, 4: {"A": 1, "B": 30, "C": 2}}
    r = C.ranking(pos)
    assert r["salti_in_su"] == [{"squadra": "B", "da_stagione": 1, "a_stagione": 2, "da": 20, "a": 2, "salto": 18}]
    assert r["salti_in_giu"][0]["squadra"] == "A" and r["salti_in_giu"][0]["salto"] == -14   # 2 -> 4: non consecutive
    # ordine olimpico: prima i primi posti, poi i secondi, poi i terzi (non il totale)
    assert r["podio"] == [{"squadra": "A", "primo": 2, "secondo": 0, "terzo": 0, "totale": 2},
                          {"squadra": "C", "primo": 0, "secondo": 1, "terzo": 2, "totale": 3},
                          {"squadra": "B", "primo": 0, "secondo": 1, "terzo": 0, "totale": 1}]


def test_serie_nella_league():
    esiti = ["2-0", "1-0", "1-1", "3-0", "0-1", "2-0"]
    righe = [_r(1, "galactic league", f"Giornata {i}", "A", e, f"X{i}") for i, e in enumerate(esiti)]
    righe.append(_r(1, "galactic cup", "Turno 1", "A", "0-5", "Y"))      # altra competizione: non conta
    s = C.serie_league(righe)
    assert s["vittorie_di_fila"][0] == {"squadra": "A", "stagione": 1, "partite": 2}
    assert s["imbattibilita"][0] == {"squadra": "A", "stagione": 1, "partite": 4}


def test_endpoint_senza_la_stagione_sotto_test(mondo):
    tutte = main.get_curiosita()
    ultima = max(db.stagioni_presenti())
    assert tutte["stagioni"] == db.stagioni_presenti() and tutte["esclusa_dalla_stagione"] is None
    db.attiva_sotto_test(ultima)
    try:
        cieca = main.get_curiosita()
    finally:
        db.disattiva_sotto_test(ultima, "prova")
    assert cieca["esclusa_dalla_stagione"] == ultima and ultima not in cieca["stagioni"]
    stagioni_viste = {p["stagione"] for k in ("scarto_piu_largo", "piu_gol") for p in cieca["record"][k]}
    stagioni_viste |= {x["stagione"] for x in cieca["serie_league"]["imbattibilita"]}
    stagioni_viste |= {f["stagione"] for r in cieca["finali"]["ripetute"] for f in r["finali"]}
    assert ultima not in stagioni_viste
    assert cieca["record"]["partite_contate"] < tutte["record"]["partite_contate"]
