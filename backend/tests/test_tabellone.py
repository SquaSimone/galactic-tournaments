"""Sfide andata/ritorno con l'aggregato in parità e il ritorno senza rigori:
nessun vincitore scelto, errore esplicito che blocca l'avanzamento (generatori,
modifica manuale, verifica dei turni del simulatore). Nessuna regola dei gol in
trasferta."""
import pytest
from fastapi import HTTPException
from sqlalchemy import text

import src.db as db
import src.main as main

GL = "galactic league"
MSG = "ritorno in parità senza supplementari/rigori"


def _riga(casa, trasf, ris):
    return {"squadra_casa": casa, "squadra_trasferta": trasf, "risultato": ris}


def test_aggregato_vincitore():
    a = _riga("A", "B", "2-1")
    assert main._aggregato_vincitore(a, _riga("B", "A", "0-0")) == "A"
    assert main._aggregato_vincitore(a, _riga("B", "A", "2-0")) == "B"
    assert main._aggregato_vincitore(a, _riga("B", "A", "")) is None              # ritorno da giocare
    # aggregato pari: decidono solo i rigori del ritorno
    assert main._aggregato_vincitore(a, _riga("B", "A", "2-1 [1-0] (4-3)")) == "B"
    assert main._aggregato_vincitore(a, _riga("B", "A", "1-0 (3-5)")) == "A"
    # aggregato pari senza rigori: nessun vincitore scelto (prima vinceva il ritorno)
    for ris in ("1-0", "2-1 [1-0]", "1-0 [1-0]"):
        with pytest.raises(main.RitornoInParita, match=MSG):
            main._aggregato_vincitore(a, _riga("B", "A", ris))
    # niente gol in trasferta: 1-1 all'andata e 1-1 al ritorno è parità, non passa chi ha segnato fuori
    with pytest.raises(main.RitornoInParita):
        main._aggregato_vincitore(_riga("A", "B", "1-1"), _riga("B", "A", "1-1"))


def _sfide_storiche(righe_campione):
    """Tutte le sfide andata/ritorno dello storico, S1–S12: (andata, ritorno)."""
    per = {}
    for r in righe_campione:
        per.setdefault((r["stagione"], r["Competizione"], r["giornata"]), []).append(r)
    sfide = []
    for (s, comp, g), andate in per.items():
        if "Andata" not in g:
            continue
        ritorni = per[(s, comp, g.replace("Andata", "Ritorno"))]
        for a in andate:
            (r,) = [x for x in ritorni
                    if (x["squadra_casa"], x["squadra_trasferta"]) == (a["squadra_trasferta"], a["squadra_casa"])]
            sfide.append((a, r))
    return sfide


def test_ritorno_vinto_nei_supplementari_dallo_storico(righe_campione):
    """S1, ottavi della League: OEM-Rykers 3-1, ritorno Rykers-OEM 3-2 [3-1].
    Al 90' l'aggregato è 4-4, nei supplementari OEM segna e passa 5-4: i gol
    dei supplementari contano, nessun rigore serve, nessuna eccezione."""
    (a, r), = [(a, r) for a, r in _sfide_storiche(righe_campione)
               if a["stagione"] == 1 and a["giornata"] == "Ottavi League - Andata" and a["squadra_casa"] == "OEM"]
    assert (a["risultato"], r["squadra_casa"], r["risultato"]) == ("3-1", "Rykers", "3-2 [3-1]")
    assert main._aggregato_vincitore(a, r) == "OEM"


def test_nessuna_sfida_storica_solleva_l_eccezione(righe_campione):
    """336 sfide andata/ritorno (League 264, Cup 72): 253 decise al 90', 53 nei
    supplementari senza rigori, 30 ai rigori, nessuna eccezione."""
    esiti = {"90": 0, "supplementari": 0, "rigori": 0}
    for a, r in _sfide_storiche(righe_campione):
        assert main._aggregato_vincitore(a, r) is not None
        esiti["rigori" if "(" in r["risultato"] else "supplementari" if "[" in r["risultato"] else "90"] += 1
    assert esiti == {"90": 253, "supplementari": 53, "rigori": 30}


@pytest.fixture
def ottavi(mondo):
    """Stagione 13 simulata fino agli ottavi della League (gironi, play off, ottavi)."""
    out = main.simula_stagione(main.SimulaStagioneRequest(stagione=13, max_turni=3))
    assert [t["turno"] for t in out["turni"]] == ["gironi", "playoff", "ottavi"]
    righe = db.righe_partite(13, GL, ["Ottavi League - Andata", "Ottavi League - Ritorno"])
    a = next(r for r in righe if r["giornata"].endswith("Andata") and r["ordine"] == 0)
    r = next(x for x in righe if x["giornata"].endswith("Ritorno") and x["ordine"] == 0)
    return a, r


def _rendi_pari(eng, andata, ritorno, testo_andata="2-1", testo_ritorno="1-0"):
    with eng.begin() as c:
        c.execute(text("UPDATE partite SET risultato = :r WHERE id = :i"), {"r": testo_andata, "i": andata["id"]})
        c.execute(text("UPDATE partite SET risultato = :r WHERE id = :i"), {"r": testo_ritorno, "i": ritorno["id"]})


def test_il_generatore_si_blocca_con_un_errore_esplicito(mondo, ottavi):
    a, r = ottavi
    _rendi_pari(mondo, a, r)
    with pytest.raises(HTTPException) as e:
        main.genera_league_knockout(main.GeneraLeagueRequest(stagione=13, seed=1))
    assert e.value.status_code == 409 and MSG in e.value.detail.lower() and "turno successivo" in e.value.detail
    assert db.righe_partite(13, GL, ["Quarti League - Andata"]) == []          # quarti non generati
    # il simulatore della stagione si ferma e dice perché
    out = main.simula_stagione(main.SimulaStagioneRequest(stagione=13, max_turni=1))
    assert out["turni"] == [] or out["turni"][0]["competizione"] != GL
    assert MSG in str(out["ferme"][GL]["motivo"])
    assert any(MSG in p for p in main._verifica_turno(13, GL, ["Ottavi League - Andata", "Ottavi League - Ritorno"]))


def test_la_modifica_manuale_viene_rifiutata_senza_scrivere(mondo, ottavi):
    a, r = ottavi
    _rendi_pari(mondo, a, r, "2-1", "3-3")                     # coerente: aggregato 5-4 per chi giocava in casa all'andata
    prima = {x["id"]: x["risultato"] for x in db.righe_partite(13, GL)}
    for batch in ([main.RisultatoUpdate(id=r["id"], risultato="1-0")],               # ritorno che pareggia l'aggregato
                  [main.RisultatoUpdate(id=a["id"], risultato="1-1")]):              # andata che lo fa pareggiare
        with pytest.raises(HTTPException) as e:
            main.aggiorna_risultati(main.RisultatiBatch(risultati=batch))
        assert e.value.status_code == 409 and MSG in e.value.detail.lower() and "Nessun risultato" in e.value.detail
        assert {x["id"]: x["risultato"] for x in db.righe_partite(13, GL)} == prima
    # con i rigori nel ritorno passa
    out = main.aggiorna_risultati(main.RisultatiBatch(risultati=[
        main.RisultatoUpdate(id=r["id"], risultato="1-0 [1-0] (5-4)")]))
    assert out["aggiornate"] == 1
