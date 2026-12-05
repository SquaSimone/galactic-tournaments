"""Pannello, fase 2: frequenze analitiche dei punteggi ai cursori.
DB di prova SQLite (campione S1-S12, stima salvata). Con SIM_TEST_LIVE=1 anche
la riproduzione delle frequenze della stima 5 sul DB vero (sola lettura)."""
import os

import numpy as np
import pytest
from fastapi import HTTPException

import src.db as db
from src.simulazione import frequenze as F
from src.simulazione import pannello as P
from src.simulazione import servizio
from src.simulazione.congiunta import NESSUNO, RITORNO, Contesto, indicatori_eliminazione
from src.simulazione.dati import carica_partite, giornata_andata
from src.simulazione.persistenza import distribuzione_corrente


def _riga(out, nome):
    return next(r for r in out["righe"] if r["riga"] == nome)


def test_gol_a_partita_fermi_e_neutro_uguale_alla_base(mondo):
    """Per costruzione i tre cursori lasciano esatte le medie: la riga dei gol
    resta ferma in ogni posizione. A cursori neutri base e cursori coincidono
    (vero per costruzione: non è un controllo, solo una guardia)."""
    ris = servizio.RisolutoreForze.da_db()
    neutro = F.frequenze(12, {}, ris)
    assert all(abs(r["differenza"]) < 1e-9 for r in neutro["righe"])
    for c in ({"conteggi": 0.0}, {"scarto": 0.0}, {"eliminazioni": 0.0},
              {"conteggi": 0.3, "scarto": 0.6, "eliminazioni": 0.2}):
        out = F.frequenze(12, c, ris)
        assert out["controllo_gol"]["ok"], (c, out["controllo_gol"])
    sc = F.frequenze(12, {"scarto": 0.0}, ris)
    assert _riga(sc, "3-1")["evidenzia"] and _riga(sc, "2-0")["evidenzia"]      # lo scarto muove i margini di 2
    el = F.frequenze(12, {"eliminazioni": 0.0}, ris)
    assert _riga(el, "supplementari")["differenza"] < -1                          # η a 0: meno supplementari
    assert abs(_riga(el, "oltre 7 gol")["differenza"]) < 0.1


def test_tabelle_contro_percorsi_indipendenti(mondo):
    """Fuori dai ritorni le tabelle coincidono con ModelloCongiunto.tabella e il
    contesto dello storico; nei ritorni la probabilità dei supplementari
    coincide con indicatori_eliminazione (andata enumerata, codice separato)."""
    rec = db.leggi_stima()
    modello, d = distribuzione_corrente(rec)
    righe = [r for r in db.leggi_partite_per_stima().to_dict("records") if int(r["stagione"]) == 12]
    st = carica_partite(righe)
    Pp = st.partite
    forze = servizio.RisolutoreForze.da_db().forze_stagione(12)
    lam = np.array([forze.medie(p.casa, p.trasferta, p.neutro, p.competizione, p.giornata) for p in Pp])
    T, p_et = F.tabelle(modello, Pp, lam[:, 0], lam[:, 1])
    ctx = Contesto.dallo_storico(st)
    Tref = modello.con_supporto(F.Y).tabella(lam[:, 0], lam[:, 1], ctx)
    non_rit = ctx.tipo != RITORNO
    assert np.abs(T[non_rit] - Tref[non_rit]).max() < 1e-12
    rit = np.flatnonzero(ctx.tipo == RITORNO)
    chiave = {(p.competizione, p.giornata, p.casa, p.trasferta): i for i, p in enumerate(Pp)}
    and_idx = np.array([chiave[(Pp[i].competizione, giornata_andata(Pp[i].giornata), Pp[i].trasferta, Pp[i].casa)]
                        for i in rit])
    ref = indicatori_eliminazione(modello.con_supporto(F.Y), d["supplementari"]["r"], d["supplementari"]["kappa_tie"],
                                  lam[rit, 0], lam[rit, 1], ctx.sotto(rit),
                                  andata=(lam[and_idx, 0], lam[and_idx, 1]))
    assert np.abs(np.asarray(ref["p_supplementari"]) - p_et[rit]).max() < 1e-6


def test_s1_e_s2_complete_con_la_cup_of_8(mondo):
    """S1 e S2 finiscono con la Cup of 8, non con la Cup of 10: sono complete e
    usano il proprio calendario (prima davano 409 'nessuna stagione completa')."""
    for s in (1, 2):
        assert any(r["giornata"] == "Finale Cup of 8" for r in db.righe_partite(s))
        assert not any(r["giornata"] == "Finale Cup of 10" for r in db.righe_partite(s))
        assert F.stagione_completa(s) and F.stagione_calendario(s) == s
    assert F.stagione_completa(3) and F.stagione_calendario(3) == 3
    out = P.tabella_frequenze(1)
    assert out["stagione_calendario"] == 1


def test_stagione_sotto_test_e_impronta_impostazioni(mondo):
    db.attiva_sotto_test(12)
    with pytest.raises(HTTPException) as e:
        P.tabella_frequenze(12)
    assert e.value.status_code == 403
    db.disattiva_sotto_test(12, "prova")
    lette = P.leggi_impostazioni()
    P.scrivi_impostazioni(P.ImpostazioniRequest(cursori={"scarto": 0.5}, impronta=lette["impronta"]))
    with pytest.raises(HTTPException) as e:                                       # impronta vecchia
        P.scrivi_impostazioni(P.ImpostazioniRequest(cursori={"scarto": 0.2}, impronta=lette["impronta"]))
    assert e.value.status_code == 409
    assert P.leggi_impostazioni()["cursori"]["scarto"] == 0.5


@pytest.mark.skipif(os.getenv("SIM_TEST_LIVE") != "1", reason="richiede il DB vero con la stima 5 (SIM_TEST_LIVE=1)")
def test_riproduce_le_frequenze_della_stima_5():
    """Controllo che può fallire: sulla S13, stima 5, calendario e forze della
    S13, cursori neutri, la colonna base riproduce le frequenze attese della
    sensibilità della stima 5 entro 0,5 partite."""
    rec = db.leggi_stima(5)                       # per id: indipendente dalla stima corrente
    assert rec is not None
    out = F.frequenze(13, {}, servizio.RisolutoreForze.da_db(rec))
    assert "stima 5" in out["forze"]
    via_api = P.tabella_frequenze(13, stima=5)
    assert [r["base"] for r in via_api["righe"]] == [r["base"] for r in out["righe"]]
    attese = {"2-1": 91.7, "1-0": 50.9, "2-0": 68.5, "3-1": 84.8, "pareggi": 114.2}
    for nome, v in attese.items():
        assert abs(_riga(out, nome)["base"] - v) < 0.5, (nome, _riga(out, nome)["base"], v)
