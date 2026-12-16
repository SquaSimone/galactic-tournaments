"""Calendario della stagione (src/calendario.py) e serie su tutte le
competizioni (curiosita.serie_tutte)."""
import pytest

import src.db as db
import src.main as main
from src import calendario as CAL
from src import curiosita as C


def _r(casa, trasf, giornata="Fase 1 - Girone A", comp="galactic champions cup", ris="1-0", s=1):
    return {"stagione": s, "Competizione": comp, "giornata": giornata, "squadra_casa": casa,
            "squadra_trasferta": trasf, "risultato": ris}


# girone da 6 a giornate: 1-2 3-4 5-6 | 1-3 2-5 4-6 | 1-4 2-6 3-5 | 1-5 2-4 3-6 | 1-6 2-3 4-5
ANDATA = [[(1, 2), (3, 4), (5, 6)], [(1, 3), (2, 5), (4, 6)], [(1, 4), (2, 6), (3, 5)],
          [(1, 5), (2, 4), (3, 6)], [(1, 6), (2, 3), (4, 5)]]


def test_girone_gia_a_giornate():
    rr = [_r(a, b) for g in ANDATA for a, b in g] + [_r(b, a) for g in ANDATA for a, b in g]
    assert [n for _, n in CAL.giornate_girone(rr)] == [g for g in range(1, 11) for _ in range(3)]


def test_girone_scritto_a_coppie():
    # S1-S6: andata e subito il ritorno; un'andata fuori posto (in cima) come nella S2
    coppie = [(a, b) for g in ANDATA for a, b in g]
    rr = [_r(1, 6)]
    for a, b in coppie:
        if (a, b) != (1, 6):
            rr += [_r(a, b), _r(b, a)]
        if (a, b) == (2, 3):
            rr.append(_r(6, 1))                    # il ritorno arriva dove sarebbe stata la coppia
    out = CAL.giornate_girone(rr)
    giornata = {(r["squadra_casa"], r["squadra_trasferta"]): n for r, n in out}
    for g, partite in enumerate(ANDATA, start=1):
        for a, b in partite:
            assert giornata[(a, b)] == g and giornata[(b, a)] == g + 5


def test_girone_a_4_di_sola_andata_si_riordina():
    rr = [_r("A", "C", "Fase 2 - Girone A"), _r("A", "D", "Fase 2 - Girone A"), _r("A", "B", "Fase 2 - Girone A"),
          _r("B", "D", "Fase 2 - Girone A"), _r("C", "B", "Fase 2 - Girone A"), _r("D", "C", "Fase 2 - Girone A")]
    with pytest.raises(ValueError):
        CAL.giornate_girone(rr)
    out = CAL.giornate_girone(rr, main.ordina_gironi_a_giornate)
    for g in (1, 2, 3):
        assert len(CAL._squadre([r for r, n in out if n == g])) == 4


def test_turni_delle_fasi():
    t = lambda comp, g: CAL.turni_stagione([_r("A", "B", g, comp)])[0][0]
    assert t("galactic cup", "Turno 1") == 1
    assert t("galactic league", "Giornata 1") == 2 and t("galactic league", "Giornata 8") == 24
    assert t("galactic league", "Finale League") == 50
    # Kings: spareggi con la Final Four (1° turno con le semifinali, 2° con la finale)
    assert t("Kings League", "Final Four - Semifinali") == t("Kings League", "Playoff/Playout A-B - Turno 1") == 38
    assert t("Kings League", "Final Four - Finale") == t("Kings League", "Playoff/Playout B-C - Turno 2") == 47
    assert t("Kings League", "Playoff Lega B - Semifinali") == 38 and t("Kings League", "Playoff Lega B - Finale") == 47
    # Silver con la Champions; SuperCup e Cup of 10 in fondo
    assert t("galactic silver cup", "Galactic Silver Cup - Ottavi di Finale") == t("galactic champions cup", "Fase 3 - Ottavi di Finale")
    assert t("intergalactic supercup", "Finale SuperCup") < t("cup of 10", "Ottavi Cup of 10") < t("cup of 10", "Finale Cup of 10") == CAL.N_TURNI
    with pytest.raises(ValueError):
        t("galactic cup", "Turno 7")


def test_vincoli_di_ordine():
    """Ogni fase dopo quelle da cui dipendono le squadre che la giocano."""
    t = lambda comp, g: CAL.turni_stagione([_r("A", "B", g, comp)])[0][0]
    fine_f1 = max(CAL._GIRONI[("galactic champions cup", n)] for n in range(1, 11))
    fine_f2 = max(CAL._GIRONI[("champions fase 2", n)] for n in range(1, 4))
    assert CAL._GIRONI[("galactic silver cup", 1)] > fine_f1
    assert t("galactic silver cup", "Galactic Silver Cup - Ottavi di Finale") > fine_f2
    assert t("galactic league", "Play Off - Andata") > CAL._GIRONI[("galactic league", 8)]
    assert t("Kings League", "Final Four - Semifinali") > CAL._GIRONI[("Kings League", 6)]
    finali = [t("galactic league", "Finale League"), t("galactic cup", "Finale Cup"), t("Kings League", "Final Four - Finale"),
              t("galactic champions cup", "Fase 3 - Finale"), t("galactic silver cup", "Galactic Silver Cup - Finale")]
    assert t("intergalactic supercup", "Semifinale SuperCup") > max(finali)


def test_ogni_partita_ha_un_turno_e_nessuna_squadra_gioca_due_volte(mondo):
    df = main.leggi_partite().sort_values(["stagione", "ordine", "id"])
    for s in db.stagioni_presenti():
        rr = df[df["stagione"] == s].to_dict("records")
        turni = CAL.turni_stagione(rr, main.ordina_gironi_a_giornate)
        assert len(turni) == len(rr)
        assert CAL.doppie(turni) == []
        assert [t for t, _ in turni] == sorted(t for t, _ in turni)      # in ordine di calendario


def test_turni_in_ordine_di_calendario_anche_se_il_db_no():
    rr = [_r("A", "B", "Giornata 1", "galactic league"), _r("C", "D", "Turno 1", "galactic cup")]
    assert [r["giornata"] for _, r in CAL.turni_stagione(rr)] == ["Turno 1", "Giornata 1"]


def test_serie_tutte():
    seq = [(1, 1, _r("A", "B", ris="1-0")), (1, 2, _r("C", "A", ris="0-2")), (1, 3, _r("A", "D", ris="1-1 (4-3)")),
           (2, 1, _r("A", "B", ris="2-0", s=2)), (2, 4, _r("B", "A", ris="3-1", s=2)), (2, 5, _r("A", "C", ris="1-0", s=2))]
    out = C.serie_tutte(seq)
    v ={(x["squadra"], x["dal"]["stagione"], x["dal"]["turno"]): (x["partite"], x["aperta"]) for x in out["vittorie_di_fila"]}
    assert v[("A", 1, 1)] == (2, False)                # la vittoria ai rigori interrompe
    assert v[("A", 2, 1)] == (1, False) and v[("A", 2, 5)] == (1, True)
    i = {(x["squadra"], x["dal"]["stagione"], x["dal"]["turno"]): x for x in out["imbattibilita"]}
    assert i[("A", 1, 1)]["partite"] == 4                # a cavallo fra S1 e S2, i rigori non la fermano
    assert i[("A", 1, 1)]["al"] == {"stagione": 2, "turno": 1, "competizione": "galactic champions cup",
                                    "giornata": "Fase 1 - Girone A"}
    assert i[("B", 2, 4)]["aperta"] is True and i[("B", 2, 4)]["partite"] == 1


def test_endpoint_serie_senza_la_stagione_sotto_test(mondo, monkeypatch):
    monkeypatch.setattr(C, "QUANTI", 10 ** 6)          # tutte le serie, non solo le prime 10
    tutte = main.get_curiosita()
    assert tutte["stagioni_senza_calendario"] == []
    ultima = max(db.stagioni_presenti())
    assert ultima in {x[k]["stagione"] for lista in tutte["serie_tutte"].values() for x in lista for k in ("dal", "al")}
    db.attiva_sotto_test(ultima)
    try:
        cieca = main.get_curiosita()
    finally:
        db.disattiva_sotto_test(ultima, "prova")
    viste = {x[k]["stagione"] for lista in cieca["serie_tutte"].values() for x in lista for k in ("dal", "al")}
    assert ultima not in viste
