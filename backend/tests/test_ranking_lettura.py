"""_RankingLettura: i ranking calcolati una volta per richiesta negli endpoint di
lettura (albo d'oro, storici, cumulato squadre) sono quelli ufficiali, gli stessi
di /api/ranking e /api/ranking/cumulato, e non sopravvivono alla richiesta."""
from sqlalchemy import text

import src.db as db
import src.main as main


def test_cumulato_uguale_a_get_ranking_cumulato(mondo):
    rl = main._RankingLettura()
    for s in db.stagioni_presenti():
        assert rl.cumulato(s) == main.get_ranking_cumulato(s), f"stagione {s}"


def test_ranking_ufficiale_uguale_a_get_ranking(mondo):
    """Posizioni con lo spareggio cumulato delle terze, come /api/ranking."""
    rl = main._RankingLettura()
    for s in db.stagioni_presenti():
        attese = main.get_ranking(s)["ranking"]
        if not attese:
            assert rl.ordinato(s) is None
            continue
        for r in attese:
            assert rl.posizione(s, r["SQUADRA"]) == r["POSIZIONE"], (s, r["SQUADRA"])
    assert rl.posizione(max(db.stagioni_presenti()), "Squadra inesistente") is None


def test_spareggio_delle_terze_usato_negli_endpoint_di_lettura(mondo, monkeypatch):
    """Il contenitore passa a _calcola_ranking_stagione la mappa dello spareggio
    (vuota solo per la prima stagione), non None come la versione base."""
    chiamate = []
    originale = main._calcola_ranking_stagione

    def spia(stagione, thirds_tiebreak=None, **kw):
        chiamate.append((stagione, thirds_tiebreak))
        return originale(stagione, thirds_tiebreak, **kw)

    monkeypatch.setattr(main, "_calcola_ranking_stagione", spia)
    ultima = max(db.stagioni_presenti())
    main._RankingLettura().ordinato(ultima)
    mappa = [tb for s, tb in chiamate if s == ultima and tb is not None]
    assert mappa and mappa[0] == main._cumulato_tiebreak_map(ultima)


def test_contenitore_condiviso_non_cambia_i_risultati(mondo):
    """L'albo d'oro chiama _cumulato_squadre per ogni stagione con lo stesso
    contenitore: deve dare quanto un contenitore nuovo per ciascuna."""
    condiviso = main._RankingLettura()
    for s in db.stagioni_presenti():
        assert main._cumulato_squadre(s, condiviso) == main.get_cumulato_squadre(s), f"stagione {s}"


def test_ogni_richiesta_rilegge_il_db(mondo):
    """Nessuno stato fra richieste: dopo una scrittura l'endpoint vede il dato nuovo."""
    ultima = max(db.stagioni_presenti())
    prima = main.get_albo_oro()["albo"]
    with db._engine.begin() as c:
        c.execute(text("DELETE FROM partite WHERE stagione = :s"), {"s": ultima})
    dopo = main.get_albo_oro()["albo"]
    assert [r["stagione"] for r in dopo] == [r["stagione"] for r in prima if r["stagione"] != ultima]
