"""Galactic Silver Cup (dalla stagione 15, spec 10.19).

Unità: tabellone degli ottavi su tutte le 45 combinazioni di provenienza delle
terze, turni successivi, classifiche fra gironi, punti ranking, stelle,
massimo teorico, regole di gioco lette dai nomi delle giornate.
Integrazione: una stagione intera simulata con la Silver Cup sul DB di prova
del campione (stagioni 1-12, SQLite in memoria): la prima stagione della
Silver Cup è portata alla 13 solo nei test. Le stagioni prima non cambiano."""
import itertools
import random
import re

import pandas as pd
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

import src.db as db
import src.main as main
from src import estrattore as E
from src.simulazione.dati import profondita_turno, rotazione_formazioni
from src.simulazione.motore import GARA_SECCA, NESSUNO, regola_supplementari_tipo

CC = "galactic champions cup"
SILVER = "galactic silver cup"
GIRONI_SILVER = E.SILVER_GIRONI
TURNI_KO_SILVER = [E.SILVER_OTTAVI, E.SILVER_QUARTI, E.SILVER_SEMIFINALE, E.SILVER_FINALE]


def _riga(comp, giornata, casa, trasf, ris, ordine=0):
    return {"stagione": 13, "Competizione": comp, "giornata": giornata, "squadra_casa": casa,
            "squadra_trasferta": trasf, "risultato": ris, "ordine": ordine, "campo": "Neutro", "tipo": ""}


def _girone4(comp, giornata, squadre, margine_terza):
    """4 squadre nell'ordine d'arrivo: la 1ª batte tutte 1-0, la 2ª batte 3ª e
    4ª 1-0, la 3ª batte la 4ª con `margine_terza` gol di scarto (così la terza
    ha 3 punti e differenza reti margine − 2)."""
    a, b, c, d = squadre
    esiti = [(a, b, "1-0"), (a, c, "1-0"), (a, d, "1-0"), (b, c, "1-0"), (b, d, "1-0"), (c, d, f"{margine_terza}-0")]
    return [_riga(comp, giornata, x, y, r, o) for o, (x, y, r) in enumerate(esiti)]


def _df_gironi(champions_eliminate, silver_esclusa):
    """Fase 2 della Champions e gironi della Silver Cup costruiti perché le 2
    terze eliminate della Champions vengano dai gironi `champions_eliminate`
    (la prima lettera è la 5ª, la seconda la 6ª) e la terza della Silver
    esclusa dal girone `silver_esclusa` (fra le altre due, la lettera più bassa
    è la miglior terza)."""
    righe = []
    margini_cc = iter([6, 5, 4, 3])
    for x in "ABCDEF":
        m = {champions_eliminate[0]: 2, champions_eliminate[1]: 1}.get(x) or next(margini_cc)
        righe += _girone4(CC, f"Fase 2 - Girone {x}", [f"C{x}{i}" for i in range(1, 5)], m)
    qualificate = [x for x in "ABC" if x != silver_esclusa]
    for x in "ABC":
        m = 1 if x == silver_esclusa else (3 if x == qualificate[0] else 2)
        righe += _girone4(SILVER, f"Galactic Silver Cup - Girone {x}", [f"S{x}{i}" for i in range(1, 5)], m)
    return pd.DataFrame(righe)


@pytest.fixture
def senza_cumulato(monkeypatch):
    """Le classifiche costruite qui non hanno parità: il ranking cumulato (ultimo
    criterio fra gironi) non serve e non si legge dal DB."""
    monkeypatch.setattr(main, "_cumulato_tiebreak_map", lambda s: {})


# ── Tabellone ────────────────────────────────────────────────────────────────

def test_tabellone_ottavi_in_tutte_le_45_combinazioni(senza_cumulato):
    casi = list(itertools.product(itertools.combinations("ABCDEF", 2), "ABC"))
    assert len(casi) == 45
    for (e1, e2), x in casi:
        df = _df_gironi((e1, e2), x)
        ott = main._tabellone_silver_ottavi(15, df)
        s1, s2 = [g for g in "ABC" if g != x]          # miglior terza e 2ª miglior terza della Silver
        atteso = [
            (f"C{e1}3", f"S{s2}3"),   # A: 5ª delle terze Champions – 2ª miglior terza Silver
            ("CA4", "CD4"),           # B
            ("SA1", "SB2"),           # C
            ("CB4", "CE4"),           # D
            (f"C{e2}3", f"S{s1}3"),   # E: 6ª delle terze Champions – miglior terza Silver
            ("SB1", "SC2"),           # F
            ("SC1", "SA2"),           # G
            ("CC4", "CF4"),           # H
        ]
        assert ott == atteso, ((e1, e2), x)
        squadre = [q for coppia in ott for q in coppia]
        partecipanti = ({f"C{g}4" for g in "ABCDEF"} | {f"C{e1}3", f"C{e2}3"}
                        | {f"S{g}{i}" for g in "ABC" for i in (1, 2)} | {f"S{s1}3", f"S{s2}3"})
        assert len(squadre) == 16 and set(squadre) == partecipanti   # ognuna una volta sola


def test_righe_degli_ottavi_e_turni_successivi(senza_cumulato):
    df = _df_gironi(("A", "B"), "C")
    ottavi = main._genera_silver_round("ottavi", 15, df)
    assert [r["ordine"] for r in ottavi] == list(range(8))
    assert all(r["giornata"] == E.SILVER_OTTAVI and r["campo"] == "Neutro" and r["Competizione"] == SILVER
               and r["tipo"] == "Galactic Silver Cup" and r["risultato"] == "" for r in ottavi)
    # vince sempre chi è in casa nello slot pari e in trasferta in quello dispari, con
    # parità ai rigori e supplementari: il turno dopo segue k → k // 2
    esiti = ["2-0", "0-1", "1-1 (4-3)", "1-2 [1-1]", "3-1", "2-2 (3-5)", "1-0", "0-2"]
    righe = df.to_dict("records") + [{**r, "risultato": e} for r, e in zip(ottavi, esiti)]
    vinc = [r["squadra_casa"] if i in (0, 2, 4, 6) else r["squadra_trasferta"] for i, r in enumerate(ottavi)]
    quarti = main._genera_silver_round("quarti", 15, pd.DataFrame(righe))
    assert [(r["squadra_casa"], r["squadra_trasferta"]) for r in quarti] == [
        (vinc[0], vinc[1]), (vinc[2], vinc[3]), (vinc[4], vinc[5]), (vinc[6], vinc[7])]   # A–B, C–D, E–F, G–H
    righe += [{**r, "risultato": "1-0"} for r in quarti]
    semi = main._genera_silver_round("semi", 15, pd.DataFrame(righe))
    assert [(r["squadra_casa"], r["squadra_trasferta"]) for r in semi] == [(vinc[0], vinc[2]), (vinc[4], vinc[6])]
    righe += [{**r, "risultato": "0-1"} for r in semi]
    finale = main._genera_silver_round("finale", 15, pd.DataFrame(righe))
    assert [(r["squadra_casa"], r["squadra_trasferta"]) for r in finale] == [(vinc[2], vinc[6])]
    assert [g for (g, _) in main.BRACKET_CASCATA[SILVER]] == TURNI_KO_SILVER


def test_ottavi_rifiutati_con_classifiche_incomplete(senza_cumulato):
    df = _df_gironi(("A", "B"), "C")
    for giornata in ("Fase 2 - Girone D", "Galactic Silver Cup - Girone B"):
        d2 = df.copy()
        d2.loc[d2.index[d2["giornata"] == giornata][0], "risultato"] = ""
        with pytest.raises(HTTPException) as e:
            main._tabellone_silver_ottavi(15, d2)
        assert e.value.status_code == 409


# ── Sorteggio dei gironi ────────────────────────────────────────────────────

def _accoppiamenti(squadre):
    """Tutti gli accoppiamenti perfetti di una lista (11·9·7·5·3·1 = 10395 per 12)."""
    if not squadre:
        yield []
        return
    a = squadre[0]
    for i in range(1, len(squadre)):
        resto = squadre[1:i] + squadre[i + 1:]
        for m in _accoppiamenti(resto):
            yield [(a, squadre[i])] + m


def test_sorteggio_gironi_vincolo_sempre_rispettabile_e_rispettato():
    """Le 12 eliminate in ordine di ranking (fasce 1-3, 4-6, 7-9, 10-12); ogni
    girone della Fase 1 della Champions ne manda 2. Si provano tutti i modi in
    cui le 6 coppie possono cadere nell'ordine di ranking: il sorteggio trova
    sempre gironi con una squadra per fascia e senza due squadre della stessa
    origine, e a parità di seme dà gli stessi gironi."""
    import random
    squadre = [f"Q{i:02d}" for i in range(1, 13)]
    fasce = [squadre[3 * f:3 * f + 3] for f in range(4)]
    n = 0
    for k, coppie in enumerate(_accoppiamenti(squadre)):
        origine = {q: f"Girone {'ABCDEF'[j]}" for j, coppia in enumerate(coppie) for q in coppia}
        gironi = main._sorteggia_gironi_silver(fasce, origine, random.Random(k))
        assert sorted(q for g in gironi for q in g) == squadre
        for g in gironi:
            assert [next(f for f in range(4) if q in fasce[f]) for q in g] == [0, 1, 2, 3]
            assert len({origine[q] for q in g}) == 4
        if k % 997 == 0:
            assert main._sorteggia_gironi_silver(fasce, origine, random.Random(k)) == gironi
        n += 1
    assert n == 10395
    # il seme conta: semi diversi danno sorteggi diversi
    origine = {q: f"Girone {'ABCDEF'[i // 2]}" for i, q in enumerate(squadre)}
    assert len({str(main._sorteggia_gironi_silver(fasce, origine, random.Random(s))) for s in range(50)}) > 1


# ── Classifiche fra gironi diversi ──────────────────────────────────────────

def _terza(girone, squadra, pt, gf, gs):
    return {"Girone": girone, "SQUADRA": squadra, "W": 0, "D": 0, "L": 0, "PT": pt, "GF": gf, "GS": gs,
            "DIFF": gf - gs}


def test_classifica_fra_gironi_punti_differenza_gol_ranking():
    righe = pd.DataFrame([
        _terza("Girone A", "Uno", 4, 3, 3),     # più punti di tutte
        _terza("Girone B", "Due", 3, 5, 3),     # differenza +2
        _terza("Girone C", "Tre", 3, 4, 3),     # differenza +1, 4 gol fatti
        _terza("Girone D", "Quattro", 3, 3, 2),  # differenza +1, 3 gol fatti
        _terza("Girone E", "Cinque", 3, 2, 2),  # pari a Sei in punti, differenza, gol: decide il ranking
        _terza("Girone F", "Sei", 3, 2, 2),
    ])
    ordine = E.ordina_fra_gironi(righe, {"Sei": 30.0, "Cinque": 20.0})["SQUADRA"].tolist()
    assert ordine == ["Uno", "Due", "Tre", "Quattro", "Sei", "Cinque"]
    ordine = E.ordina_fra_gironi(righe, {"Sei": 20.0, "Cinque": 30.0})["SQUADRA"].tolist()
    assert ordine[-2:] == ["Cinque", "Sei"]


def test_terze_della_silver_con_gli_stessi_criteri():
    righe = []
    for x, m in zip("ABC", (2, 2, 3)):
        righe += _girone4(SILVER, f"Galactic Silver Cup - Girone {x}", [f"S{x}{i}" for i in range(1, 5)], m)
    df = pd.DataFrame(righe)
    terze = E.costruisci_classifica_terze_galactic_silver_cup(df, {"SB3": 50.0, "SA3": 10.0})
    assert terze["SQUADRA"].tolist() == ["SC3", "SB3", "SA3"]        # A e B pari in tutto: decide il ranking
    cl = E.costruisci_classifica_galactic_silver_cup(df)
    assert sorted(cl["Girone"].unique()) == ["Girone A", "Girone B", "Girone C"]
    assert cl[cl["Posizione"] == 1]["SQUADRA"].tolist() == ["SA1", "SB1", "SC1"]


# ── Ranking, stelle, massimo teorico ────────────────────────────────────────

def _league(squadre):
    return pd.DataFrame({"SQUADRA": squadre})


def test_punti_ranking_della_silver_cup():
    squadre = ["V", "F", "S1", "S2", "Q"]
    for finale, semi in (("2-1", ["0-1", "1-2"]), ("1-1 (4-2)", ["1-1 (3-4)", "2-3 [2-2]"]),
                         ("1-2 [1-1]", ["0-1", "1-2"])):
        casa, trasf = ("V", "F") if not finale.startswith("1-2") else ("F", "V")
        df = pd.DataFrame([
            _riga(SILVER, E.SILVER_SEMIFINALE, "S1", "V", semi[0], 0),
            _riga(SILVER, E.SILVER_SEMIFINALE, "S2", "F", semi[1], 1),
            _riga(SILVER, E.SILVER_FINALE, casa, trasf, finale, 0),
            _riga(SILVER, E.SILVER_QUARTI, "Q", "S1", "0-1", 0),
        ])
        rk = E.costruisci_ranking_galactic_silver_cup(df, _league(squadre)).set_index("SQUADRA")[SILVER]
        assert rk.to_dict() == {"F": 1.0, "Q": 0.0, "S1": 0.5, "S2": 0.5, "V": 1.5}, finale
    vuoto = pd.DataFrame([_riga("galactic cup", "Finale Cup", "V", "F", "1-0")])
    assert E.costruisci_ranking_galactic_silver_cup(vuoto, _league(squadre))[SILVER].sum() == 0


def test_stelle_e_medaglie():
    assert main.STAR_POINTS_TROFEI[SILVER] == 0.5
    assert main._calcola_star_points({SILVER: 2}, {}) == 1.0
    # le medaglie vengono solo dal podio del ranking stagionale: nessuna coppa ne assegna
    assert set(main.STAR_POINTS_MEDAGLIE) == {"oro", "argento", "bronzo"}


def _girone6_vince_tutto(giornata, squadre):
    """Doppio girone a 6: la prima vince tutte le 10 partite, le altre pareggiano fra loro."""
    righe = []
    for i, j in itertools.permutations(range(6), 2):
        ris = "1-0" if i == 0 else ("0-1" if j == 0 else "1-1")
        righe.append(_riga(CC, giornata, squadre[i], squadre[j], ris))
    return righe


def test_massimo_teorico_per_chi_vince_la_silver_dopo_l_eliminazione():
    """Il percorso più ricco passando dalla Silver Cup: 3.0 nella Fase 1 della
    Champions, 0.5 nella Fase 2 (4ª), 1.5 vincendo la Silver Cup. Sempre sotto
    il massimo della sola Champions (il miglior percorso, che la esclude)."""
    mx = E.costruisci_ranking_max().iloc[0]
    assert mx["galactic champions cup"] == 12.5 and SILVER not in mx.index   # il denominatore non cambia
    f1 = _girone6_vince_tutto("Fase 1 - Girone A", ["X", "A2", "A3", "A4", "A5", "A6"])
    f2 = [_riga(CC, "Fase 2 - Girone A", a, b, "1-0") for a, b in
          [("B1", "X"), ("B2", "X"), ("B3", "X"), ("B1", "B2"), ("B1", "B3"), ("B2", "B3")]]
    finale = [_riga(SILVER, E.SILVER_FINALE, "X", "Y", "1-0")]
    df = pd.DataFrame(f1 + f2 + finale)
    sq = _league(["X", "Y", "A2", "B1", "B2", "B3"])
    cc = E.costruisci_ranking_galactic_champions_cup(df, sq).set_index("SQUADRA")["galactic champions cup"]
    sv = E.costruisci_ranking_galactic_silver_cup(df, sq).set_index("SQUADRA")[SILVER]
    assert cc["X"] == 3.5 and sv["X"] == 1.5                       # uscita nella Fase 2 (4ª)
    assert cc["X"] + sv["X"] == 5.0 <= mx["galactic champions cup"]
    # uscita nella Fase 1: al più 3.0 + 1.5, ancora sotto
    assert 3.0 + sv["X"] <= mx["galactic champions cup"]


# ── Regole di gioco dai nomi delle giornate ─────────────────────────────────

def test_regole_lette_dai_nomi():
    for g in GIRONI_SILVER:
        assert regola_supplementari_tipo(g) == NESSUNO
        assert not rotazione_formazioni(SILVER, g)
    for g in TURNI_KO_SILVER:
        assert regola_supplementari_tipo(g) == GARA_SECCA
        assert not rotazione_formazioni(SILVER, g)
    assert profondita_turno(SILVER, E.SILVER_OTTAVI) == 1
    assert [profondita_turno(SILVER, g) for g in TURNI_KO_SILVER[1:]] == [2, 2, 2]


def test_nomi_completi_e_unici():
    """Ogni giornata appartiene a una sola competizione (la finale si cerca per
    nome) e tutte sono nell'ordine canonico (altrimenti leggi_partite le perde)."""
    assert len(set(E.GIORNATE_ORDER)) == len(E.GIORNATE_ORDER)
    proprietarie: dict = {}
    for comp, turni in main.TURNI_COMPETIZIONE.items():
        for _, giornate in turni:
            for g in giornate:
                proprietarie.setdefault(g, set()).add(comp)
    doppie = {g: c for g, c in proprietarie.items() if len(c) > 1 and not g.startswith("Giornata")}
    assert doppie == {}
    for g in GIRONI_SILVER + TURNI_KO_SILVER:
        assert g in E.GIORNATE_ORDER and proprietarie[g] == {SILVER}
        assert g.startswith("Galactic Silver Cup - ")
    assert main.COMPETIZIONE_FINALI[SILVER] == E.SILVER_FINALE


# ── Stagioni senza Silver Cup ───────────────────────────────────────────────

def test_prima_della_15_non_esiste(mondo):
    assert main.PRIMA_STAGIONE_SILVER == 15 and not main.silver_prevista(14) and main.silver_prevista(15)
    st = main.get_silver_stato(14)
    assert not st["prevista"] and st["prossimo"] is None and "dalla stagione 15" in st["done_message"]
    with pytest.raises(HTTPException) as e:
        main.genera_silver_round(main.GeneraLeagueRequest(stagione=14, seed=1))
    assert e.value.status_code == 409 and "dalla stagione 15" in e.value.detail
    for s in range(1, 13):
        df_r, _ = main._calcola_ranking_stagione(s)
        assert (df_r[SILVER] == 0).all(), s


# ── Stagione intera con la Silver Cup (DB di prova del campione) ────────────

def _copia(eng):
    nuovo = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    eng.raw_connection().driver_connection.backup(nuovo.raw_connection().driver_connection)
    return nuovo


def _leghe():
    squadre = sorted({r["squadra_casa"] for r in db.righe_partite(12, "Kings League")})
    return {q: "Lega A" if i < 16 else "Lega B" if i < 28 else "Lega C" for i, q in enumerate(squadre)}


@pytest.fixture(scope="module")
def stagione_silver(base):
    """La stagione 13 simulata da capo a fondo con la Silver Cup (prima stagione
    portata alla 13), anteprima e conferma. Composizione Kings 16/12/8 come in
    test_simula (il campione congelato dà 14/13/9)."""
    eng = _copia(base)
    mp = pytest.MonkeyPatch()
    mp.setattr(db, "_engine", eng)
    mp.setattr(main, "PRIMA_STAGIONE_SILVER", 13)
    leghe = _leghe()
    mp.setattr(main, "_kings_membership", lambda s: dict(leghe))
    ant = main.simula_stagione(main.SimulaStagioneRequest(stagione=13, anteprima=True))
    assert db.righe_partite(13) == []
    out = main.simula_stagione(main.SimulaStagioneRequest(stagione=13, impronta=ant["impronta"]))
    mp.undo()
    yield eng, ant, out, leghe
    eng.dispose()


@pytest.fixture
def s13(stagione_silver, monkeypatch):
    eng0, ant, out, leghe = stagione_silver
    eng = _copia(eng0)
    monkeypatch.setattr(db, "_engine", eng)
    monkeypatch.setattr(main, "PRIMA_STAGIONE_SILVER", 13)
    monkeypatch.setattr(main, "_kings_membership", lambda s: dict(leghe))
    yield ant, out
    eng.dispose()


def _chiave(p):
    return (p["competizione"], p["giornata"], p["casa"], p["trasferta"], p.get("risultato_dopo") or p["risultato"])


def test_stagione_intera_con_la_silver_cup(s13):
    ant, out = s13
    assert ant["completata"] and out["completata"] and out["ferme"] == {} and out["interrotta"] is None
    assert sorted(map(_chiave, out["conseguenze"]["generate"])) == sorted(map(_chiave, ant["conseguenze"]["generate"]))
    for stato in (main.get_league_stato, main.get_cup_stato, main.get_kings_stato, main.get_champions_stato,
                  main.get_silver_stato, main.get_supercup_stato, main.get_cup10_stato):
        assert stato(13)["prossimo"] is None, stato.__name__
    righe = db.righe_partite(13, SILVER)
    per_giornata = {g: sum(r["giornata"] == g for r in righe) for g in GIRONI_SILVER + TURNI_KO_SILVER}
    assert per_giornata == {**{g: 6 for g in GIRONI_SILVER}, E.SILVER_OTTAVI: 8, E.SILVER_QUARTI: 4,
                            E.SILVER_SEMIFINALE: 2, E.SILVER_FINALE: 1}
    assert len(righe) == 33 and all(r["campo"] == "Neutro" and r["tipo"] == "Galactic Silver Cup" for r in righe)
    assert all(re.fullmatch(r"\d+-\d+", r["risultato"]) for r in righe if r["giornata"] in GIRONI_SILVER)
    for _, giornate in main.TURNI_COMPETIZIONE[SILVER]:
        assert main._verifica_turno(13, SILVER, giornate) == []
    assert main._incoerenze_tabellone(13, SILVER) == []
    # le 12 eliminate nella Fase 1 della Champions, 3 per girone, una per fascia di ranking
    df = main.leggi_partite(13)
    elim = main._eliminate_champions_fase1(df)
    gironi = [{r["squadra_casa"] for r in righe if r["giornata"] == g} |
              {r["squadra_trasferta"] for r in righe if r["giornata"] == g} for g in GIRONI_SILVER]
    assert [len(g) for g in gironi] == [4, 4, 4] and set().union(*gironi) == set(elim)
    cum = {r["SQUADRA"]: r["POSIZIONE"] for r in main.get_ranking_cumulato(12)["ranking"]}
    fasce = sorted(elim, key=cum.get)
    for f in range(4):
        assert all(len(g & set(fasce[3 * f:3 * f + 3])) == 1 for g in gironi), f
    cl1 = E.costruisci_classifica_galactic_champions_cup(df, fase=1)
    origine = dict(zip(cl1["SQUADRA"], cl1["Girone"]))
    assert all(len({origine[q] for q in g}) == 4 for g in gironi)      # nessuna coppia della stessa origine
    # ottavi come da tabellone, dalle classifiche vere
    ottavi = sorted((r for r in righe if r["giornata"] == E.SILVER_OTTAVI), key=lambda r: r["ordine"])
    assert [(r["squadra_casa"], r["squadra_trasferta"]) for r in ottavi] == main._tabellone_silver_ottavi(13, df)
    # vincitrice, albo d'oro, storico, stelle
    vinc = main._vincitori_competizioni(13)[SILVER]
    assert vinc == main._winner_of_match(next(r for r in righe if r["giornata"] == E.SILVER_FINALE))
    assert vinc in {q for coppia in main._tabellone_silver_ottavi(13, df) for q in coppia}
    cs = {s["SQUADRA"]: s for s in main.get_cumulato_squadre(13)["squadre"]}
    assert cs[vinc]["trofei"][SILVER] == 1
    storico = {r["stagione"]: r for r in main.get_storico_generico("silver-cup")["storico"]}
    assert storico[13]["vincitrice"] == vinc and len(storico[13]["semifinaliste"]) == 2
    assert storico[12]["vincitrice"] is None                    # prima non c'era


def test_ranking_con_la_silver_cup_e_massimo_teorico(s13):
    df_r, df_max = main._calcola_ranking_stagione(13, main._cumulato_tiebreak_map(13))
    r = df_r.set_index("SQUADRA")
    mx = df_max.iloc[0]
    assert sorted(r[SILVER].tolist(), reverse=True)[:4] == [1.5, 1.0, 0.5, 0.5] and r[SILVER].sum() == 3.5
    # stessi punti calcolati in modo indipendente dalle partite
    df = main.leggi_partite(13)
    fin = df[df["giornata"] == E.SILVER_FINALE].iloc[0]
    v, p = main._winner_of_match(fin), main._loser_of_match(fin)
    semi = [main._loser_of_match(x) for _, x in df[df["giornata"] == E.SILVER_SEMIFINALE].iterrows()]
    assert (r.loc[v, SILVER], r.loc[p, SILVER], *r.loc[semi, SILVER]) == (1.5, 1.0, 0.5, 0.5)
    # il totale li contiene, il massimo no: per nessuna squadra il massimo è superato
    colonne = [c for c in r.columns if c != "TOTALE"]
    assert (r["TOTALE"] - r[colonne].sum(axis=1)).abs().max() < 1e-9
    assert SILVER not in mx.index
    for comp in mx.index:
        if comp != "TOTALE":
            assert (r[comp] <= mx[comp]).all(), comp
    assert (r[SILVER] <= 1.5).all()
    assert (r["galactic champions cup"] + r[SILVER] <= mx["galactic champions cup"]).all()
    assert (r["TOTALE"] <= mx["TOTALE"]).all()
    # chi prende punti nella Silver è uscito nella Fase 1 o nella Fase 2 della Champions
    fase3 = set(df[df["giornata"] == "Fase 3 - Ottavi di Finale"][["squadra_casa", "squadra_trasferta"]].values.ravel())
    assert not (set(r.index[r[SILVER] > 0]) & fase3)


def test_supercup_aspetta_la_silver_e_i_sostituti_ne_contano_i_punti(s13, monkeypatch):
    df = main.leggi_partite(13)
    fin = db.righe_partite(13, SILVER, [E.SILVER_FINALE])[0]
    db.elimina_partite_competizione(13, "intergalactic supercup")
    db.elimina_partite_competizione(13, "cup of 10")
    db.aggiorna_risultato(fin["id"], "")                       # finale della Silver non giocata
    st = main.get_supercup_stato(13)
    assert not st["prossimo_abilitato"] and "Galactic Silver Cup" in st["prossimo_hint"]
    with pytest.raises(HTTPException) as e:
        main.genera_supercup_round(main.GeneraLeagueRequest(stagione=13, seed=1))
    assert e.value.status_code == 409 and "Galactic Silver Cup" in e.value.detail
    assert main._seasonal_ranking_order(13) is None              # la Cup of 10 aspetta anche lei
    assert "Silver Cup" in main.get_cup10_stato(13)["prossimo_hint"]
    db.aggiorna_risultato(fin["id"], fin["risultato"])
    assert main.get_supercup_stato(13)["prossimo_abilitato"]
    # uno slot libero (la stessa squadra vince League e Galactic Cup): il sostituto
    # è la prima del ranking parziale non qualificata, con i punti della Silver Cup
    vinc = {g: main._vincitore_finale(df, g) for g in main.SUPERCUP_FONTI.values()}
    doppia = vinc["Finale League"]
    originale = main._vincitore_finale
    monkeypatch.setattr(main, "_vincitore_finale",
                        lambda d, g: doppia if g == "Finale Cup" else originale(d, g))
    qualificate = {doppia, vinc["Final Four - Finale"], vinc["Fase 3 - Finale"]}
    candidata = next(q for q in sorted(main.estrattore.SQUADRE_CANONICHE) if q not in qualificate)
    sv_orig = E.costruisci_ranking_galactic_silver_cup

    def silver_gonfiata(d, league):
        out = sv_orig(d, league)
        out.loc[out["SQUADRA"] == candidata, SILVER] = 100.0
        return out

    monkeypatch.setattr(E, "costruisci_ranking_galactic_silver_cup", silver_gonfiata)
    sf = main._genera_supercup_semifinali(13, df, None)
    assert sf[0]["squadra_trasferta"] == candidata                # slot della Galactic Cup
    monkeypatch.setattr(E, "costruisci_ranking_galactic_silver_cup", sv_orig)
    sf = main._genera_supercup_semifinali(13, df, None)
    df_r, df_max = main._calcola_ranking_stagione(13, main._cumulato_tiebreak_map(13), consenti_parziale=True)
    assert df_r[SILVER].sum() == 3.5                              # il ranking parziale contiene la Silver
    ordine = E.aggiungi_posizione_e_percentuale(df_r, df_max)["SQUADRA"].tolist()
    assert sf[0]["squadra_trasferta"] == next(q for q in ordine if q not in qualificate)


def test_annullare_la_fase1_della_champions_cancella_la_silver(s13):
    ant = main.annulla_simulazione(main.AnnullaRequest(stagione=13, competizione=CC, giornata="Fase 1 - Girone A",
                                                       anteprima=True))
    assert len(db.righe_partite(13, SILVER)) == 33                              # l'anteprima non scrive
    elencate = [p for v in ant["conseguenze"].values() for p in v if p["competizione"] == SILVER]
    assert len(elencate) == 33                                                  # e le elenca tutte
    main.annulla_simulazione(main.AnnullaRequest(stagione=13, competizione=CC, giornata="Fase 1 - Girone A",
                                                 impronta=ant["impronta"]))
    assert db.righe_partite(13, SILVER) == []
    assert db.righe_partite(13, "intergalactic supercup") == [] and db.righe_partite(13, "cup of 10") == []


def test_annullare_la_fase2_della_champions_cancella_gli_ottavi_della_silver(s13):
    gironi_prima = db.righe_partite(13, SILVER, GIRONI_SILVER)
    main.annulla_simulazione(main.AnnullaRequest(stagione=13, competizione=CC, giornata="Fase 2 - Girone C"))
    assert db.righe_partite(13, SILVER, GIRONI_SILVER) == gironi_prima       # i gironi restano
    assert db.righe_partite(13, SILVER, TURNI_KO_SILVER) == []
    assert db.righe_partite(13, "intergalactic supercup") == []


def test_annullare_un_girone_della_silver_cancella_supercup_e_cup10(s13):
    main.annulla_simulazione(main.AnnullaRequest(stagione=13, competizione=SILVER, giornata=GIRONI_SILVER[1]))
    assert db.righe_partite(13, SILVER, TURNI_KO_SILVER) == []
    assert all(r["risultato"] == "" for r in db.righe_partite(13, SILVER, [GIRONI_SILVER[1]]))
    assert db.righe_partite(13, "intergalactic supercup") == [] and db.righe_partite(13, "cup of 10") == []
    assert db.righe_partite(13, "galactic champions cup")                      # la Champions non dipende dalla Silver


def test_correzione_a_mano_negli_ottavi_propaga_e_invalida(s13):
    ottavi = sorted(db.righe_partite(13, SILVER, [E.SILVER_OTTAVI]), key=lambda r: r["ordine"])
    r = ottavi[0]
    v = main._winner_of_match(r)
    nuovo = "0-3" if v == r["squadra_casa"] else "3-0"           # vince l'altra
    out = main.aggiorna_risultati(main.RisultatiBatch(risultati=[main.RisultatoUpdate(id=r["id"], risultato=nuovo)]))
    quarto = next(q for q in db.righe_partite(13, SILVER, [E.SILVER_QUARTI]) if q["ordine"] == 0)
    altra = r["squadra_trasferta"] if v == r["squadra_casa"] else r["squadra_casa"]
    assert quarto["squadra_casa"] == altra and quarto["risultato"] == ""
    assert {"stagione": 13, "competizioni_azzerate": ["intergalactic supercup", "cup of 10"]} in out["invalidato"]
    assert db.righe_partite(13, "intergalactic supercup") == [] and db.righe_partite(13, "cup of 10") == []


def _ribalta(r):
    """Risultato a gara secca che fa vincere l'altra squadra."""
    return "0-3" if main._winner_of_match(r) == r["squadra_casa"] else "3-0"


def _cup10(giornata):
    return sorted(db.righe_partite(13, "cup of 10", [giornata]), key=lambda r: r["ordine"])


def test_cup10_semifinale_corretta_a_mano_cambia_la_finale(s13):
    semi = _cup10("Semifinale Cup of 10")[1]
    vecchio = main._winner_of_match(semi)
    nuovo = semi["squadra_trasferta"] if vecchio == semi["squadra_casa"] else semi["squadra_casa"]
    finale_prima = _cup10("Finale Cup of 10")[0]
    altra = ({finale_prima["squadra_casa"], finale_prima["squadra_trasferta"]} - {vecchio}).pop()
    main.aggiorna_risultati(main.RisultatiBatch(risultati=[main.RisultatoUpdate(id=semi["id"], risultato=_ribalta(semi))]))
    finale = _cup10("Finale Cup of 10")[0]
    assert {finale["squadra_casa"], finale["squadra_trasferta"]} == {altra, nuovo}
    assert finale["risultato"] == "" and finale["campo"] == "Neutro"
    assert main._incoerenze_tabellone(13, "cup of 10") == []


def test_cup10_finale_scritta_a_mano_ferma_la_propagazione(s13):
    """Se la finale ha un risultato scritto a mano, cambiare il vincitore di una
    semifinale non cambia le squadre in silenzio: 409 e niente salvato.
    Cancellando la finale nello stesso blocco, la propagazione procede."""
    semi = _cup10("Semifinale Cup of 10")[0]
    finale = _cup10("Finale Cup of 10")[0]
    main.aggiorna_risultati(main.RisultatiBatch(risultati=[main.RisultatoUpdate(id=finale["id"],
                                                                                risultato=_ribalta(finale))]))
    finale = _cup10("Finale Cup of 10")[0]
    assert finale["origine"] != "motore"
    with pytest.raises(HTTPException) as e:
        main.aggiorna_risultati(main.RisultatiBatch(risultati=[main.RisultatoUpdate(id=semi["id"],
                                                                                    risultato=_ribalta(semi))]))
    d = e.value.detail
    assert e.value.status_code == 409 and [p["id"] for p in d["partite"]] == [finale["id"]]
    salvata, toccata = d["errori"]
    assert salvata.startswith("Salvata: S13 · cup of 10 · Semifinale Cup of 10:")
    assert toccata.startswith("Toccata: S13 · cup of 10 · Finale Cup of 10:") and finale["risultato"] in toccata
    assert "squadre cambiate" in toccata
    assert "cancella prima i loro risultati (anche nello stesso salvataggio)" in d["messaggio"]
    assert _cup10("Semifinale Cup of 10")[0] == semi and _cup10("Finale Cup of 10")[0] == finale
    # la stessa semifinale con un risultato che lascia passare la stessa squadra: nessun blocco
    stesso = "4-0" if main._winner_of_match(semi) == semi["squadra_casa"] else "0-4"
    main.aggiorna_risultati(main.RisultatiBatch(risultati=[main.RisultatoUpdate(id=semi["id"], risultato=stesso)]))
    assert _cup10("Finale Cup of 10")[0] == finale
    # finale cancellata nello stesso blocco: la nuova vincitrice entra in finale
    main.aggiorna_risultati(main.RisultatiBatch(risultati=[
        main.RisultatoUpdate(id=semi["id"], risultato=_ribalta(semi)),
        main.RisultatoUpdate(id=finale["id"], risultato="")]))
    nuova = semi["squadra_trasferta"] if main._winner_of_match(semi) == semi["squadra_casa"] else semi["squadra_casa"]
    f2 = _cup10("Finale Cup of 10")[0]
    assert nuova in (f2["squadra_casa"], f2["squadra_trasferta"]) and f2["risultato"] == ""


def test_cup10_ottavo_corretto_a_mano_scende_a_cascata(s13):
    for o in (0, 1):                                       # ogni ottavo ha il suo quarto
        ottavo = _cup10("Ottavi Cup of 10")[o]
        vecchio = main._winner_of_match(ottavo)
        nuovo = ottavo["squadra_trasferta"] if vecchio == ottavo["squadra_casa"] else ottavo["squadra_casa"]
        quarti_prima = {r["id"]: r for r in _cup10("Quarti Cup of 10")}
        q = next(r for r in quarti_prima.values() if vecchio in (r["squadra_casa"], r["squadra_trasferta"]))
        main.aggiorna_risultati(main.RisultatiBatch(risultati=[main.RisultatoUpdate(id=ottavo["id"],
                                                                                    risultato=_ribalta(ottavo))]))
        quarti = {r["id"]: r for r in _cup10("Quarti Cup of 10")}
        assert quarti[q["id"]]["squadra_trasferta"] == nuovo and quarti[q["id"]]["risultato"] == ""
        assert quarti[q["id"]]["squadra_casa"] == q["squadra_casa"] and quarti[q["id"]]["campo"] == q["squadra_casa"]
        assert all(quarti[i] == quarti_prima[i] for i in quarti if i != q["id"])  # gli altri quarti restano
    # il quarto azzerato non ha vincitore: semifinale e finale restano come erano
    assert main._incoerenze_tabellone(13, "cup of 10") == []


def test_cup10_quarto_corretto_a_mano_porta_il_nuovo_vincitore_fino_alla_finale(s13):
    finale = _cup10("Finale Cup of 10")[0]
    campione = main._winner_of_match(finale)
    semi = next(r for r in _cup10("Semifinale Cup of 10") if campione in (r["squadra_casa"], r["squadra_trasferta"]))
    quarto = next(r for r in _cup10("Quarti Cup of 10") if campione in (r["squadra_casa"], r["squadra_trasferta"]))
    nuovo = quarto["squadra_trasferta"] if campione == quarto["squadra_casa"] else quarto["squadra_casa"]
    main.aggiorna_risultati(main.RisultatiBatch(risultati=[main.RisultatoUpdate(id=quarto["id"],
                                                                                risultato=_ribalta(quarto))]))
    s2 = next(r for r in _cup10("Semifinale Cup of 10") if r["id"] == semi["id"])
    assert nuovo in (s2["squadra_casa"], s2["squadra_trasferta"]) and s2["risultato"] == ""
    f2 = _cup10("Finale Cup of 10")[0]
    # la semifinale azzerata non ha vincitore: la finale si ferma lì e tiene il vecchio campione
    assert campione in (f2["squadra_casa"], f2["squadra_trasferta"])


def test_correzione_a_mano_nella_champions_verifica_la_silver(s13):
    df = main.leggi_partite(13)
    elim = set(main._eliminate_champions_fase1(df))
    girone = [r for r in db.righe_partite(13, CC, ["Fase 1 - Girone A"])]
    # una correzione che non cambia le eliminate (un gol in più a chi già vinceva,
    # scelta fra quelle che lasciano le 12 eliminate uguali): la Silver resta
    cl = E.costruisci_classifica_galactic_champions_cup(df, fase=1)

    def un_gol_in_piu(x):
        gc, gt = map(int, re.match(r"(\d+)-(\d+)", x["risultato"]).groups())
        return f"{gc + 1}-{gt}" if gc > gt else f"{gc}-{gt + 1}"

    def elim_con(x, ris):
        d2 = df.copy()
        d2.loc[d2["id"] == x["id"], "risultato"] = ris
        return set(main._eliminate_champions_fase1(d2))

    r = next(x for x in girone if main._winner_of_match(x) and elim_con(x, un_gol_in_piu(x)) == elim)
    piu = un_gol_in_piu(r)
    n_silver = len(db.righe_partite(13, SILVER))
    out = main.aggiorna_risultati(main.RisultatiBatch(risultati=[main.RisultatoUpdate(id=r["id"], risultato=piu)]))
    assert len(db.righe_partite(13, SILVER)) == n_silver and out["invalidato"] == []
    # una 6ª del girone A vince tutte le sue partite: esce dalle eliminate, la Silver si cancella
    sesta = cl[(cl["Girone"] == "Girone A") & (cl["Posizione"] == 6)]["SQUADRA"].iloc[0]
    assert sesta in elim
    agg = [main.RisultatoUpdate(id=x["id"], risultato="9-0" if x["squadra_casa"] == sesta else "0-9")
           for x in girone if sesta in (x["squadra_casa"], x["squadra_trasferta"])]
    out = main.aggiorna_risultati(main.RisultatiBatch(risultati=agg))
    assert db.righe_partite(13, SILVER) == []
    assert {"stagione": 13, "competizioni_azzerate": [SILVER], "da": "gironi"} in out["invalidato"]
    assert db.righe_partite(13, "intergalactic supercup") == [] and db.righe_partite(13, "cup of 10") == []


def test_classifica_dei_gironi_per_la_vista_fasi(s13):
    """GET /api/silver-cup/classifica: 3 gironi da 4 con i colori della vista
    fasi; le squadre colorate come qualificate sono esattamente quelle degli
    ottavi che vengono dalla Silver (prime, seconde, 2 migliori terze)."""
    righe = main.get_classifica_silver_cup(13)["classifica"]
    assert len(righe) == 12 and sorted({r["Girone"] for r in righe}) == ["Girone A", "Girone B", "Girone C"]
    col = {r["SQUADRA"]: r["colore"] for r in righe}
    pos = {r["SQUADRA"]: r["Posizione"] for r in righe}
    assert [pos[q] for q, c in col.items() if c == "verde"] == [1, 1, 1]
    passano = {q for q, c in col.items() if c in ("verde", "verde_chiaro")}
    assert len(passano) == 8 and sorted(pos[q] for q in passano) == [1, 1, 1, 2, 2, 2, 3, 3]
    assert all(pos[q] in (3, 4) for q, c in col.items() if c == "arancione")
    df = main.leggi_partite(13)
    negli_ottavi = {q for coppia in main._tabellone_silver_ottavi(13, df) for q in coppia}
    assert passano <= negli_ottavi and not (set(col) - passano) & negli_ottavi
    assert main.get_classifica_silver_cup(12)["classifica"] == []       # prima non c'era


# ── Correzioni a mano: nessuna partita scritta a mano si tocca ──────────────
# Un salvataggio che, propagando o cancellando a catena, cambierebbe o
# cancellerebbe una partita con risultato scritto a mano (manuale o simulata
# corretta) è rifiutato con 409 e non salva niente. Sulla S13 simulata (tutto
# 'motore'): una partita a valle viene prima corretta a mano.

def _salva(*coppie):
    return main.aggiorna_risultati(main.RisultatiBatch(
        risultati=[main.RisultatoUpdate(id=i, risultato=r) for i, r in coppie]))


def _rifiutato(*coppie):
    prima = db.righe_partite(13)
    with pytest.raises(HTTPException) as e:
        _salva(*coppie)
    assert e.value.status_code == 409
    assert db.righe_partite(13) == prima                               # niente salvato
    return e.value.detail


def _una(comp, giornata, **k):
    return next(r for r in db.righe_partite(13, comp, [giornata])
                if all(r[c] == v for c, v in k.items()))


def _con(comp, giornata, squadra):
    return next(r for r in db.righe_partite(13, comp, [giornata])
                if squadra in (r["squadra_casa"], r["squadra_trasferta"]))


def _ribalta_sfida(comp, giornate, squadra):
    """Risultati di una sfida (gara secca o andata/ritorno) che la fanno vincere
    all'avversaria di chi la vince ora; `squadra` è una delle due."""
    if isinstance(giornate, str):
        r = _con(comp, giornate, squadra)
        return [(r["id"], _ribalta(r))]
    a = _con(comp, giornate[0], squadra)
    rit = _con(comp, giornate[1], squadra)
    vince = main._aggregato_vincitore(a, rit)
    perde = a["squadra_trasferta"] if vince == a["squadra_casa"] else a["squadra_casa"]
    return [(x["id"], "5-0" if x["squadra_casa"] == perde else "0-5") for x in (a, rit)]


def _margine(r):
    """Stesso vincitore, risultato diverso (gara secca senza supplementari)."""
    return "7-0" if main._winner_of_match(r) == r["squadra_casa"] else "0-7"


TABELLONI = [
    ("galactic league", ("Semifinale League - Andata", "Semifinale League - Ritorno"), "Finale League"),
    ("galactic cup", ("Semifinale - Andata", "Semifinale - Ritorno"), "Finale Cup"),
    (CC, "Fase 3 - Semifinale", "Fase 3 - Finale"),
    ("Kings League", "Final Four - Semifinali", "Final Four - Finale"),
    (SILVER, E.SILVER_SEMIFINALE, E.SILVER_FINALE),
    ("intergalactic supercup", "Semifinale SuperCup", "Finale SuperCup"),
    ("cup of 10", "Semifinale Cup of 10", "Finale Cup of 10"),
]


@pytest.mark.parametrize("comp,semifinale,finale", TABELLONI, ids=[t[0] for t in TABELLONI])
def test_tabellone_non_cambia_una_finale_scritta_a_mano(s13, comp, semifinale, finale):
    """Per ogni coppa a tabellone fisso: finale corretta a mano, poi il vincitore
    di una semifinale cambia → 409 che nomina la finale. Cancellando la finale
    nello stesso salvataggio, la nuova squadra entra in finale."""
    f = _una(comp, finale)
    _salva((f["id"], _ribalta(f)))
    f = _una(comp, finale)
    assert f["origine"] == "simulata_corretta" and db.scritta_a_mano(f)
    finalista = f["squadra_casa"]
    cambio = _ribalta_sfida(comp, semifinale, finalista)
    d = _rifiutato(*cambio)
    assert [p["id"] for p in d["partite"]] == [f["id"]]
    assert any(x.startswith(f"Toccata: S13 · {comp} · {finale}:") for x in d["errori"])
    assert sum(x.startswith("Salvata:") for x in d["errori"]) == len(cambio)
    _salva(*cambio, (f["id"], ""))
    f2 = _una(comp, finale, id=f["id"])
    assert finalista not in (f2["squadra_casa"], f2["squadra_trasferta"]) and f2["risultato"] == ""


CATENA_SUPERCUP = [("galactic league", "Finale League"), ("galactic cup", "Finale Cup"),
                   ("Kings League", "Final Four - Finale"), (CC, "Fase 3 - Finale"), (SILVER, E.SILVER_FINALE)]


@pytest.mark.parametrize("comp,finale", CATENA_SUPERCUP, ids=[c for c, _ in CATENA_SUPERCUP])
def test_catena_verso_la_supercup_scritta_a_mano(s13, comp, finale):
    """Correggere un turno decisivo di una coppa principale (o della Silver)
    cancellerebbe la SuperCup: con una sua partita scritta a mano, 409."""
    sc = _una("intergalactic supercup", "Finale SuperCup")
    _salva((sc["id"], _ribalta(sc)))
    f = _una(comp, finale)
    d = _rifiutato((f["id"], _margine(f)))
    assert [p["id"] for p in d["partite"]] == [sc["id"]]
    assert any(x.startswith("Toccata: S13 · intergalactic supercup · Finale SuperCup:") and x.endswith("cancellata")
               for x in d["errori"])


def test_catena_dalla_supercup_verso_la_cup_of_10(s13):
    """Correggere la SuperCup cancellerebbe la Cup of 10: con una sua partita
    scritta a mano, 409; cancellandola nello stesso salvataggio si procede."""
    c10 = _una("cup of 10", "Finale Cup of 10")
    _salva((c10["id"], _ribalta(c10)))
    semi = _una("intergalactic supercup", "Semifinale SuperCup", ordine=0)
    d = _rifiutato((semi["id"], _margine(semi)))
    assert [p["id"] for p in d["partite"]] == [c10["id"]]
    out = _salva((semi["id"], _margine(semi)), (c10["id"], ""))
    assert db.righe_partite(13, "cup of 10") == []
    assert {"stagione": 13, "competizioni_azzerate": ["cup of 10"]} in out["invalidato"]


def test_catena_dalle_coppe_principali_verso_la_cup_of_10(s13):
    """Una coppa principale cancellerebbe anche la Cup of 10. Vale anche per un
    risultato nuovo della richiesta che la catena cancellerebbe: non si perde
    in silenzio."""
    c10 = _una("cup of 10", "Finale Cup of 10")
    _salva((c10["id"], _ribalta(c10)))
    f = _una("galactic league", "Finale League")
    d = _rifiutato((f["id"], _margine(f)))
    assert [p["id"] for p in d["partite"]] == [c10["id"]]
    q = _una("cup of 10", "Quarti Cup of 10", ordine=0)
    d = _rifiutato((f["id"], _margine(f)), (q["id"], _ribalta(q)), (c10["id"], ""))
    assert [p["id"] for p in d["partite"]] == [q["id"]] and d["partite"][0]["effetto"] == "cancellata"


def test_catena_dai_gironi_della_silver_agli_ottavi(s13):
    """Un girone della Silver che cambia chi passa cancellerebbe gli ottavi:
    con un ottavo scritto a mano, 409."""
    ottavo = _una(SILVER, E.SILVER_OTTAVI, ordine=0)
    _salva((ottavo["id"], _ribalta(ottavo)))
    negli_ottavi = {s for r in db.righe_partite(13, SILVER, [E.SILVER_OTTAVI])
                    for s in (r["squadra_casa"], r["squadra_trasferta"])}
    girone = db.righe_partite(13, SILVER, [GIRONI_SILVER[0]])
    fuori = next(s for r in girone for s in (r["squadra_casa"], r["squadra_trasferta"]) if s not in negli_ottavi)
    d = _rifiutato(*[(r["id"], "9-0" if r["squadra_casa"] == fuori else "0-9")
                     for r in girone if fuori in (r["squadra_casa"], r["squadra_trasferta"])])
    assert ottavo["id"] in {p["id"] for p in d["partite"]}


def test_catena_dalla_champions_ai_gironi_della_silver(s13):
    """La Fase 1 della Champions che cambia le eliminate cancellerebbe la
    Silver: con una partita dei gironi della Silver scritta a mano, 409."""
    gs = db.righe_partite(13, SILVER, [GIRONI_SILVER[0]])[0]
    _salva((gs["id"], _ribalta(gs)))
    gs = _una(SILVER, GIRONI_SILVER[0], id=gs["id"])
    assert db.scritta_a_mano(gs)
    df = main.leggi_partite(13)
    cl = E.costruisci_classifica_galactic_champions_cup(df, fase=1)
    sesta = cl[(cl["Girone"] == "Girone A") & (cl["Posizione"] == 6)]["SQUADRA"].iloc[0]
    girone = db.righe_partite(13, CC, ["Fase 1 - Girone A"])
    d = _rifiutato(*[(x["id"], "9-0" if x["squadra_casa"] == sesta else "0-9")
                     for x in girone if sesta in (x["squadra_casa"], x["squadra_trasferta"])])
    assert gs["id"] in {p["id"] for p in d["partite"]}


# ── Chi passa il turno ──────────────────────────────────────────────────────
# Il Turno 2 della Galactic Cup non è a tabellone fisso: chi lo vince entra
# negli ottavi sorteggiati, e una correzione non li cambia da sola. Gli ottavi
# restano con la squadra di prima: se hanno risultati scritti a mano, 409;
# altrimenti si salva e il turno risulta da rivedere finché non si rigenera.

GC = "galactic cup"
OTTAVI_GC = "Ottavi di Finale"


def _turno2():
    r = db.righe_partite(13, GC, ["Turno 2"])[0]
    vince = main._winner_of_match(r)
    perde = r["squadra_trasferta"] if vince == r["squadra_casa"] else r["squadra_casa"]
    return r, vince, perde


def test_turni_da_rivedere_e_calcolo_puro(s13):
    assert main.turni_da_rivedere(13) == []
    r, vince, perde = _turno2()
    _salva((r["id"], _ribalta(r)))
    prima, stato = db.righe_partite(), random.getstate()
    turni = main.turni_da_rivedere(13)
    assert db.righe_partite() == prima and random.getstate() == stato     # niente scritto, stato casuale intatto
    assert main.turni_da_rivedere(13) == turni                            # seme fisso: stesso esito


def test_correzione_che_cambia_chi_passa_segnala_il_turno(s13):
    r, vince, perde = _turno2()
    out = _salva((r["id"], _ribalta(r)))
    gc = [t for t in out["da_rivedere"] if t["competizione"] == GC]
    assert [(t["turno"], t["entrano"], t["escono"]) for t in gc] == [("ottavi", [perde], [vince])]
    ottavi = db.righe_partite(13, GC, [OTTAVI_GC])
    assert sorted(gc[0]["ids"]) == sorted(x["id"] for x in ottavi)      # salvato, ottavi lasciati come sono
    assert main.get_turni_da_rivedere(13, GC)["turni"] == gc
    assert main.get_turni_da_rivedere(13, "galactic league")["turni"] == []
    # rigenerare: si cancellano gli ottavi e i turni dopo, poi il pulsante della coppa li rifà
    esito = main.rigenera_turno(main.RigeneraTurnoRequest(stagione=13, competizione=GC, turno="ottavi"))
    assert esito["partite_cancellate"] >= len(ottavi)
    assert db.righe_partite(13, GC, [OTTAVI_GC]) == []
    assert main.get_cup_stato(13)["prossimo"] == "ottavi"
    assert [t for t in main.turni_da_rivedere(13) if t["competizione"] == GC] == []
    main.genera_cup_round(main.GeneraLeagueRequest(stagione=13, seed=1))
    nuovi = {s for x in db.righe_partite(13, GC, [OTTAVI_GC]) for s in (x["squadra_casa"], x["squadra_trasferta"])}
    assert perde in nuovi and vince not in nuovi
    # un turno che non è da rivedere non si rigenera
    with pytest.raises(HTTPException) as e:
        main.rigenera_turno(main.RigeneraTurnoRequest(stagione=13, competizione=GC, turno="ottavi"))
    assert e.value.status_code == 409


def test_correzione_che_cambia_chi_passa_con_il_turno_dopo_scritto_a_mano(s13):
    r, vince, perde = _turno2()
    o = _con(GC, OTTAVI_GC, vince)
    _salva((o["id"], _margine(o)))                                      # stesso vincitore, scritto a mano
    assert db.scritta_a_mano(_una(GC, OTTAVI_GC, id=o["id"]))
    d = _rifiutato((r["id"], _ribalta(r)))
    assert "cambia chi passa il turno" in d["messaggio"]
    [t] = d["turni"]
    assert (t["competizione"], t["turno"], t["entrano"], t["escono"]) == (GC, "ottavi", [perde], [vince])
    assert [p["id"] for p in t["scritte_a_mano"]] == [o["id"]]
    assert any(x.startswith(f"Scritta a mano: S13 · {GC} · {OTTAVI_GC}:") for x in d["errori"])
    assert any(x.startswith("Turno: S13 · galactic cup · Ottavi di Finale: entrano ") for x in d["errori"])
    # cancellando quel risultato nello stesso salvataggio si procede, con la segnalazione
    out = _salva((r["id"], _ribalta(r)), (o["id"], ""))
    assert [(t["competizione"], t["turno"]) for t in out["da_rivedere"]] == [(GC, "ottavi")]
    # la rigenerazione non tocca mai una partita scritta a mano: 409 e niente cancellato
    f = _una(GC, "Finale Cup")
    _salva((f["id"], _margine(f)))
    prima = db.righe_partite(13)
    with pytest.raises(HTTPException) as e:
        main.rigenera_turno(main.RigeneraTurnoRequest(stagione=13, competizione=GC, turno="ottavi"))
    assert e.value.status_code == 409 and [p["id"] for p in e.value.detail["partite"]] == [f["id"]]
    assert db.righe_partite(13) == prima


def test_rigenerare_un_turno_con_risultati_scritti_a_mano_e_rifiutato(s13):
    """rigenera-turno passa dallo stesso controllo unico dei salvataggi: se il
    turno da rigenerare ha un risultato scritto a mano, 409 e niente
    cancellato. Lo stato (turno da rivedere con una partita scritta a mano)
    non si raggiunge con un salvataggio, che sarebbe rifiutato: si prepara
    scrivendo direttamente nel DB di prova."""
    r, vince, perde = _turno2()
    _salva((r["id"], _ribalta(r)))
    o = _con(GC, OTTAVI_GC, vince)
    with db._engine.begin() as c:
        c.execute(text("UPDATE partite SET origine = 'simulata_corretta' WHERE id = :i"), {"i": o["id"]})
    assert db.scritta_a_mano(_una(GC, OTTAVI_GC, id=o["id"]))
    assert [(t["competizione"], t["turno"]) for t in main.get_turni_da_rivedere(13, GC)["turni"]] == [(GC, "ottavi")]
    prima = db.righe_partite(13)
    with pytest.raises(HTTPException) as e:
        main.rigenera_turno(main.RigeneraTurnoRequest(stagione=13, competizione=GC, turno="ottavi"))
    assert e.value.status_code == 409
    assert [p["id"] for p in e.value.detail["partite"]] == [o["id"]]
    assert all(x.startswith("Toccata: ") and x.endswith("cancellata") for x in e.value.detail["errori"])
    assert db.righe_partite(13) == prima
