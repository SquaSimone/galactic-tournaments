"""Controllo dei risultati scritti a mano (PUT /api/partite/risultati e import)."""
import pytest
from fastapi import HTTPException

import src.db as db
import src.main as main
from src import validazione_risultati as VR

SECCA = "Fase 3 - Quarti di Finale"
RITORNO = "Quarti di Finale - Ritorno"


@pytest.mark.parametrize("testo, giornata, andata, motivo", [
    # gli esempi incoerenti del report
    ("1-1 (3-3)", SECCA, None, "rigori in parità"),
    ("1-1 [2-1] (4-3)", SECCA, None, "90' maggiore del finale"),
    # parser
    ("2-1 [1-1] (4-3)", SECCA, None, "formato combinato incoerente"),
    ("1-1 [1-1]", SECCA, None, "gol supplementari in parità"),
    ("due a uno", SECCA, None, "formato non riconosciuto"),
    # fase a punti e andate
    ("2-1 [1-1]", "Giornata 3", None, "fase a punti"),
    ("1-1 (4-3)", "Fase 1 - Girone A", None, "fase a punti"),
    ("1-1 (4-3)", "Galactic Silver Cup - Girone B", None, "fase a punti"),
    ("1-1 (4-3)", "Quarti di Finale - Andata", None, "andata"),
    # gara secca
    ("3-1 [2-1]", SECCA, None, "90' non pari"),
    ("2-1 (4-3)", SECCA, None, "non pari"),
    ("1-1", SECCA, None, "parità senza rigori"),
    # ritorno (andata dal punto di vista di chi ora gioca in trasferta)
    ("2-0 [1-0]", RITORNO, "2-0", "aggregato al 90' non pari"),
    ("1-1 (4-3)", RITORNO, "2-0", "aggregato non pari dopo i supplementari"),
    ("1-0", RITORNO, "1-0", "aggregato in parità senza rigori"),
])
def test_risultati_rifiutati(testo, giornata, andata, motivo):
    e = VR.errori(testo, giornata, andata)
    assert e and any(motivo in x for x in e), e


@pytest.mark.parametrize("testo, giornata, andata", [
    ("", SECCA, None), ("  ", "Giornata 1", None),
    ("2-1", "Giornata 1", None), ("1-1", "Fase 1 - Girone A", None), ("0-0", "Quarti di Finale - Andata", None),
    ("2-1", SECCA, None), ("2-1 [1-1]", SECCA, None), ("1-1 (4-3)", SECCA, None),
    ("1-1 [1-1] (4-3)", SECCA, None), ("2-2 [1-1] (3-5)", SECCA, None), ("1-2*", SECCA, None),
    ("3-1", RITORNO, "1-0"), ("2-0 [1-0]", RITORNO, "1-0"), ("2-1 [1-0] (3-4)", RITORNO, "2-1"),
    ("1-1 (4-3)", RITORNO, "1-1"), ("1-0", RITORNO, None),       # andata non scritta: si controlla dopo
])
def test_risultati_accettati(testo, giornata, andata):
    assert VR.errori(testo, giornata, andata) == []


def test_avviso_dalla_15_se_manca_il_90():
    assert VR.avvisi("1-1 (4-3)", SECCA, 14) == []
    assert VR.avvisi("1-1 [1-1] (4-3)", SECCA, 15) == []
    assert VR.avvisi("2-1", SECCA, 15) == []
    assert "90' scritto" in VR.avvisi("1-1 (4-3)", SECCA, 15)[0]


def test_lo_storico_del_campione_passa(righe_campione):
    chiavi = {(r["stagione"], r["Competizione"], r["giornata"], r["squadra_casa"], r["squadra_trasferta"]): r
              for r in righe_campione}
    falliti = []
    for r in righe_campione:
        a = chiavi.get((r["stagione"], r["Competizione"], r["giornata"].replace("Ritorno", "Andata"),
                        r["squadra_trasferta"], r["squadra_casa"])) if "Ritorno" in r["giornata"] else None
        falliti += VR.errori(r["risultato"], r["giornata"], a["risultato"] if a else None)
    # le 3 righe non interpretabili del campione congelato (spec 6) e nient'altro
    assert len(falliti) <= 3 and all("formato non riconosciuto" in f or "vuot" in f for f in falliti), falliti


def _409(fn, *a):
    with pytest.raises(HTTPException) as e:
        fn(*a)
    assert e.value.status_code == 409
    return e.value.detail


def _put(*coppie):
    return main.aggiorna_risultati(main.RisultatiBatch(
        risultati=[main.RisultatoUpdate(id=i, risultato=t) for i, t in coppie]))


def test_put_rifiuta_tutto_il_blocco(mondo):
    secca = db.righe_partite(12, "galactic champions cup", [SECCA])[0]
    girone = db.righe_partite(12, "galactic league", ["Giornata 1"])[0]
    d = _409(_put, (girone["id"], "3-0"), (secca["id"], "1-1 (3-3)"))
    assert "nessun risultato è stato salvato" in d["messaggio"] and "rigori in parità" in d["errori"][0]
    assert db.righe_partite(ids=[girone["id"]])[0]["risultato"] == girone["risultato"]   # niente scritto


def test_put_ritorno_con_andata_nello_stesso_blocco(mondo):
    andate = {(r["squadra_casa"], r["squadra_trasferta"]): r
              for r in db.righe_partite(12, "galactic cup", ["Quarti di Finale - Andata"])}
    rit = db.righe_partite(12, "galactic cup", [RITORNO])[0]
    a = andate[(rit["squadra_trasferta"], rit["squadra_casa"])]
    d = _409(_put, (a["id"], "1-0"), (rit["id"], "1-0"))          # aggregato pari senza rigori
    assert "parità" in str(d)                                    # lo intercetta il controllo degli aggregati
    # stesso vincitore di prima (niente da propagare), aggregato deciso
    v = main._aggregato_vincitore(a, rit)
    nuovi = ((a["id"], "1-0" if v == a["squadra_casa"] else "0-1"),
             (rit["id"], "2-0" if v == rit["squadra_casa"] else "0-2"))
    # la S12 è tutta scritta a mano: il quarto è decisivo e la cascata
    # cancellerebbe SuperCup e Cup of 10, quindi il salvataggio è rifiutato
    d = _409(_put, *nuovi)
    assert {p["competizione"] for p in d["partite"]} == {"intergalactic supercup", "cup of 10"}
    assert all(p["effetto"] == "cancellata" for p in d["partite"])
    # senza le competizioni a valle il salvataggio passa
    db.elimina_partite_competizione(12, "intergalactic supercup")
    db.elimina_partite_competizione(12, "cup of 10")
    out = _put(*nuovi)
    assert out["aggiornate"] == 2 and out["avvisi"] == []


def test_import_rifiuta_il_file(mondo):
    righe = [{**r, "stagione": 12} for r in db.righe_partite(12)]
    for r in righe:
        r.pop("id", None)
    i = next(k for k, r in enumerate(righe) if r["giornata"] == SECCA)
    righe[i]["risultato"] = "1-1"
    prima = db.righe_partite(12)
    d = _409(main.import_partite, main.ImportPartiteRequest(partite=righe))
    assert "niente è stato importato" in d["messaggio"] and len(d["errori"]) == 1
    assert db.righe_partite(12) == prima
