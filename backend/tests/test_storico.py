"""Pannello, fase 4: lo storico (GET /api/pannello/storico). Dati di
export_grafici con la stima corrente, attesi in campione; la stagione sotto
test e le successive escluse dai dati e dagli attesi; nessuna scrittura su
partite. Con l'autore in cieco: 403 (test_sotto_test). DB di prova: campione
S1-S12, una stima salvata."""
import math

import src.db as db
from src.simulazione import export_grafici
from src.simulazione import pannello as P
from src.simulazione.persistenza import stima_da_record


def _partite(eng):
    with eng.connect() as c:
        return db._istantanea(c)


def _stagioni_presenti(out) -> set:
    return {r["stagione"] for r in out["livello"]} | {r["stagione"] for r in out["supplementari"]}


def test_storico_dati_di_export_grafici(mondo):
    prima = _partite(mondo)
    out = P.storico()
    assert _partite(mondo) == prima                                   # sola lettura
    sid = db.stima_corrente_id()
    assert out["stima"]["id"] == sid and out["in_campione"] and "in campione" in out["nota"]
    assert out["stagioni"] == list(range(1, 13)) and out["esclusa_da"] is None
    assert _stagioni_presenti(out) == set(range(1, 13))
    assert "forze" not in out                                         # il grafico delle forze resta la storia
    c = export_grafici.calcola(sid)
    liv = c["tabelle"]["livello_gol.csv"][1]
    for r, riga in zip(out["livello"], liv):
        assert (r["stagione"], r["gol_osservati"], r["gol_attesi_calendario"], r["gol_indice"]) == \
            (riga[0], riga[2], riga[6], riga[5])
    sup = c["tabelle"]["supplementari_stagione.csv"][1]
    assert [(r["stagione"], r["osservati"], r["attesi_con_eta"], r["attesi_eta_zero"]) for r in out["supplementari"]] \
        == [(x[0], x[2], x[3], x[4]) for x in sup]


def test_intervallo_del_livello_da_mu(mondo):
    """exp(μ ± 1,96·SE) trasformato in gol con la stessa funzione dei gol a
    forze medie: incertezza della stima del livello, non della stagione."""
    out = P.storico()
    st = stima_da_record(db.leggi_stima())
    gol = lambda mu: math.exp(mu + st.h_att) + math.exp(mu - st.h_dif)   # noqa: E731
    assert out["nota_intervallo_livello"] == "incertezza della stima del livello, non variabilità della stagione"
    for i, r in enumerate(out["livello"]):
        mu, se = float(st.mu[i]), math.sqrt(st.cov[i, i])
        assert r["gol_indice"] == gol(mu)
        assert r["gol_indice_95"] == [gol(mu - 1.96 * se), gol(mu + 1.96 * se)]
        assert r["gol_indice_95"][0] < r["gol_indice"] < r["gol_indice_95"][1]


def test_storico_esclude_la_stagione_sotto_test(mondo):
    senza = P.storico()
    prima = _partite(mondo)
    db.attiva_sotto_test(10)
    out = P.storico()
    assert _partite(mondo) == prima
    assert out["esclusa_da"] == 10 and out["stagioni"] == list(range(1, 10))
    assert _stagioni_presenti(out) == set(range(1, 10))               # né dati né attesi dalla 10
    # le stagioni visibili restano quelle di prima, valori compresi
    assert out["livello"] == senza["livello"][:9]
    assert out["supplementari"] == senza["supplementari"][:9]
    db.disattiva_sotto_test(10, "prova")


def test_storico_stagione_sotto_test_oltre_la_stima(mondo):
    """Come nella S15: la stagione sotto test non è nella stima; si vede tutto
    lo stimato e la pagina dichiara l'esclusione."""
    db.attiva_sotto_test(13)
    out = P.storico()
    assert out["esclusa_da"] == 13 and out["stagioni"] == list(range(1, 13))
    db.disattiva_sotto_test(13, "prova")
