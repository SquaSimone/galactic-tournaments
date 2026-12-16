"""Onorificenze (src/onorificenze.py): regole dei livelli, prime assolute,
progressione di carriera, bacheca ed endpoint senza la stagione sotto test."""
import src.db as db
import src.main as main
from src import onorificenze as O

L, C, K, CH = "galactic league", "galactic cup", "Kings League", "galactic champions cup"
SC, SIL = "intergalactic supercup", "galactic silver cup"


def _eventi(eventi, famiglia):
    return [(e["stagione"], e["squadra"], e["livello"], e["prima_assoluta"]) for e in eventi if e["famiglia"] == famiglia]


def test_livello_della_stagione():
    lv = O.livello_stagione
    assert lv({L}) is None
    assert lv({L, SC, "cup"}) is None                  # 3 coppe ma 1 sola principale
    assert lv({L, C}) == 0                             # bronzo: 2 principali
    assert lv({L, C, SC}) == 1                         # argento: 3 coppe, 2 principali
    assert lv({L, C, K}) == 1                          # 3 principali ma solo 3 coppe
    assert lv({L, C, SC, "cup"}) == 1                  # 4 coppe ma solo 2 principali
    assert lv({L, C, K, SC}) == 2                      # oro: 4 coppe, 3 principali
    assert lv({L, C, K, CH, SC}) == 2
    assert lv({L, C, K, CH, SC, "cup"}) == 3           # diamante: tutte e 6
    assert lv({L, C, SIL}) == 0                        # la Silver non conta


def test_cup_of_8_e_10_sono_la_stessa_coppa():
    v = {1: {L: "A", C: "A", K: "A", CH: "A", SC: "A", "cup of 8": "A"},
         2: {L: "A", C: "A", K: "A", CH: "A", SC: "A", "cup of 10": "A"}}
    st = _eventi(O.calcola(v, {}), "stagione")
    assert st == [(1, "A", "diamante", True), (2, "A", "diamante", False)]


def test_un_solo_livello_per_stagione_e_ranking():
    v = {1: {L: "A", C: "A", K: "A", SC: "A"}}
    p = {1: {"A": 93.0, "B": 64.9, "C": 65.0, "D": 80.0}}
    ev = O.calcola(v, p)
    assert _eventi(ev, "stagione") == [(1, "A", "oro", True)]
    assert _eventi(ev, "ranking") == [(1, "A", "diamante", True), (1, "C", "bronzo", True), (1, "D", "argento", True)]


def test_prima_assoluta_a_pari_merito_e_solo_la_prima_volta():
    p = {1: {"A": 70.0, "B": 66.0}, 2: {"C": 68.0}, 3: {"A": 76.0}}
    assert _eventi(O.calcola({}, p), "ranking") == [
        (1, "A", "bronzo", True), (1, "B", "bronzo", True),
        (2, "C", "bronzo", False), (3, "A", "argento", True)]


def test_collezione_progressiva_in_carriera():
    tutte = {L: "A", C: "A", K: "A", CH: "A", SC: "A", "cup": "A"}
    v = {s: dict(tutte) for s in range(1, 4)}
    v[1] = {k: "A" for k in (L, C, K, CH, SC)}         # manca la Cup: niente collezione
    v[2]["cup of 10"] = v[2].pop("cup")
    ev = _eventi(O.calcola(v, {}), "collezione")
    assert ev == [(2, "A", "bronzo", True)]            # tutte almeno una volta alla S2
    # alla S3 sono 2 per la Cup: l'argento (3 volte) non c'è ancora
    v[4] = dict(tutte)
    assert _eventi(O.calcola(v, {}), "collezione")[-1] == (4, "A", "argento", True)


def test_collezione_un_livello_alla_volta():
    # il minimo fra le 6 coppe cresce al più di 1 a stagione e le soglie distano
    # almeno 2: la collezione sale sempre un livello alla volta
    v = {s: {k: "A" for k in (L, C, K, CH, SC)} for s in range(1, 6)}
    v[5]["cup"] = "A"                                  # la Cup arriva per ultima, il resto è già a 5
    v[5][SIL] = "B"
    ev = _eventi(O.calcola(v, {}), "collezione")
    assert ev == [(5, "A", "bronzo", True)]            # la Cup è a 1: solo bronzo
    for s in range(6, 10):
        v[s] = {"cup": "A"}
    ev = _eventi(O.calcola(v, {}), "collezione")
    assert ev == [(5, "A", "bronzo", True), (7, "A", "argento", True), (9, "A", "oro", True)]


def test_specialista_per_competizione():
    v = {s: {SIL: "A", L: "B" if s <= 5 else "C"} for s in range(1, 11)}
    ev = O.calcola(v, {})
    spec = [(e["stagione"], e["squadra"], e["livello"], e["dettaglio"]["competizione"], e["prima_assoluta"])
            for e in ev if e["famiglia"] == "specialista"]
    assert spec == [(5, "A", "bronzo", SIL, True), (5, "B", "bronzo", L, True),
                    (10, "A", "argento", SIL, True), (10, "C", "bronzo", L, False)]
    assert [e["dettaglio"]["titoli"] for e in ev if e["famiglia"] == "specialista"] == [5, 5, 10, 5]
    # la prima squadra a 5 titoli in un'altra competizione, anche più tardi, ha la medaglia grande
    v = {s: ({SIL: "A"} if s <= 5 else {L: "B"}) for s in range(1, 11)}
    spec = [(e["stagione"], e["squadra"], e["prima_assoluta"]) for e in O.calcola(v, {}) if e["famiglia"] == "specialista"]
    assert spec == [(5, "A", True), (10, "B", True)]


def test_sempre_sul_podio():
    def pos(*sul_podio):
        return {q: (1 if q in sul_podio else 9) for q in ("A", "B", "C")}
    p = {s: pos("A") for s in range(1, 13)}                # A sul podio 12 stagioni di fila
    for s in (1, 2, 3, 5, 6, 7):
        p[s] = pos("A", "B")                               # B: 3 di fila, poi fuori, poi altre 3
    p[4] = {"A": 3, "B": 4, "C": 9}                        # quarto posto: la serie di B si ferma
    ev = O.calcola({}, {}, p)
    pod = [(e["stagione"], e["squadra"], e["livello"], e["dettaglio"]["dal"], e["prima_assoluta"])
           for e in ev if e["famiglia"] == "podio"]
    assert pod == [(3, "A", "bronzo", 1, True), (3, "B", "bronzo", 1, True), (5, "A", "argento", 1, True),
                   (7, "B", "bronzo", 5, False), (8, "A", "oro", 1, True), (12, "A", "diamante", 1, True)]
    assert {e["dettaglio"]["stagioni_di_fila"] for e in ev if e["squadra"] == "A"} == {3, 5, 8, 12}
    # una stagione senza ranking interrompe la serie
    p2 = {1: pos("A"), 2: pos("A"), 3: {}, 4: pos("A"), 5: pos("A")}
    assert [e for e in O.calcola({}, {}, p2) if e["famiglia"] == "podio"] == []


def _riga(s, g, casa, ris, trasf, comp=L):
    return {"stagione": s, "giornata": g, "squadra_casa": casa, "risultato": ris, "squadra_trasferta": trasf,
            "Competizione": comp}


def test_riepilogo_league():
    righe = [_riga(1, "Giornata 1", "A", "2-0", "B"), _riga(1, "Giornata 2", "C", "1-1", "A"),
             _riga(1, "Play Off - Andata", "A", "0-0", "D"), _riga(1, "Ottavi League - Ritorno", "E", "1-1 [1-1] (3-4)", "A"),
             _riga(1, "Giornata 1", "A", "5-0", "B", comp=C), _riga(1, "Giornata 3", "A", "", "B")]
    a = O.riepilogo_league(righe)[1]["A"]
    assert a == {"vinte": 1, "pari": 3, "perse": 0, "giornate": 2, "vinte_giornate": 1, "ottavi": True}
    assert O.riepilogo_league(righe)[1]["B"]["perse"] == 1 and not O.riepilogo_league(righe)[1]["D"]["ottavi"]


def test_imbattibile():
    def d(vinte, pari, perse=0, giornate=8, vinte_giornate=None, ottavi=True):
        return {"vinte": vinte, "pari": pari, "perse": perse, "giornate": giornate,
                "vinte_giornate": vinte if vinte_giornate is None else vinte_giornate, "ottavi": ottavi}
    lv = O.livello_imbattibile
    # 1 vittoria e 7 pareggi, poi 2 pareggi al Play Off e fuori ai rigori: niente
    assert lv(d(1, 9, ottavi=False), False) is None
    assert lv(d(10, 5, vinte_giornate=6), False) == 0          # agli ottavi e mai sconfitta
    assert lv(d(12, 1, perse=1), True) is None                   # una sconfitta basta
    assert lv(d(10, 5, vinte_giornate=6), True) == 1             # e campione
    assert lv(d(14, 1, vinte_giornate=8), True) == 2             # tutte le giornate vinte
    assert lv(d(15, 0), True) == 3                               # tutte le partite vinte
    lg = {1: {"A": d(10, 5, vinte_giornate=6), "B": d(1, 9, ottavi=False)}, 2: {"A": d(15, 0)}}
    ev = O.calcola({2: {L: "A"}}, {}, league=lg)
    assert [(e["stagione"], e["squadra"], e["livello"], e["prima_assoluta"], e["dettaglio"]["campione"])
            for e in ev if e["famiglia"] == "imbattibile"] == [(1, "A", "bronzo", True, False), (2, "A", "diamante", True, True)]


def test_scalata():
    p = {1: {"A": 30, "B": 2, "C": 20}, 2: {"A": 20, "B": 14, "C": 8}, 3: {"A": 5, "B": 15, "C": 30},
         4: {}, 5: {"A": 36, "B": 1, "C": 9}, 6: {"A": 16, "B": 3, "C": 1}}
    ev = O.calcola({}, {}, p)
    assert [(e["stagione"], e["squadra"], e["livello"], e["dettaglio"], e["prima_assoluta"])
            for e in ev if e["famiglia"] == "scalata"] == [
        (2, "A", "bronzo", {"da": 30, "a": 20}, True), (2, "C", "argento", {"da": 20, "a": 8}, True),
        (3, "A", "oro", {"da": 20, "a": 5}, True),
        # S5 non conta (la S4 è senza ranking); alla S6 A guadagna 20 posizioni
        (6, "A", "diamante", {"da": 36, "a": 16}, True)]


def test_qualificazioni_alla_cup():
    righe = [_riga(s, "Quarti", "A", "1-0", "B" if s <= 3 else "C", comp="cup of 8" if s == 1 else "cup of 10")
             for s in range(1, 31)]
    righe += [_riga(s, "Semifinale", "A", "2-1", "D", comp="cup of 10") for s in range(2, 5)]   # stessa stagione: una volta
    cup = O.partecipanti_cup(righe)
    assert cup[1] == {"A", "B"} and cup[2] == {"A", "B", "D"}
    ev = O.calcola({}, {}, cup=cup)
    assert [(e["stagione"], e["squadra"], e["livello"], e["dettaglio"]["qualificazioni"], e["prima_assoluta"])
            for e in ev if e["famiglia"] == "qualificazione"] == [
        (3, "A", "bronzo", 3, True), (3, "B", "bronzo", 3, True), (4, "D", "bronzo", 3, False),
        (6, "C", "bronzo", 3, False), (7, "A", "argento", 7, True), (10, "C", "argento", 7, False),
        (15, "A", "oro", 15, True), (18, "C", "oro", 15, False), (30, "A", "diamante", 30, True)]


def test_bacheca():
    ev = O.calcola({1: {L: "A", C: "A"}, 2: {L: "B", C: "B", K: "B"}}, {1: {"C": 70.0}})
    b = O.bacheca(ev)
    assert [x["squadra"] for x in b] == ["B", "A", "C"]                # argento davanti al bronzo
    assert b[0]["conteggi"]["stagione"] == {"bronzo": 0, "argento": 1, "oro": 0, "diamante": 0}
    assert (b[1]["prime_assolute"], b[1]["totale"]) == (1, 1)


def test_bacheca_separa_le_prime_assolute():
    ev = O.calcola({1: {L: "A", C: "A"}, 2: {L: "B", C: "B"}, 3: {L: "A", C: "A"}}, {})
    a = next(x for x in O.bacheca(ev) if x["squadra"] == "A")
    assert a["conteggi"]["stagione"]["bronzo"] == 2 and a["prime"]["stagione"]["bronzo"] == 1
    b = next(x for x in O.bacheca(ev) if x["squadra"] == "B")
    assert b["conteggi"]["stagione"]["bronzo"] == 1 and b["prime"]["stagione"]["bronzo"] == 0


def test_endpoint_senza_la_stagione_sotto_test(mondo, monkeypatch):
    monkeypatch.setattr(O, "SOGLIE_RANKING", [0.0, 101.0, 102.0, 103.0])   # tutti bronzo nel ranking
    monkeypatch.setattr(O, "SOGLIE_PODIO", [1, 101, 102, 103])             # bronzo a ogni serie che comincia
    monkeypatch.setattr(O, "SOGLIE_QUALIFICAZIONE", [1, 101, 102, 103])    # bronzo alla prima Cup
    monkeypatch.setitem(O.SOGLIE_SERIE, "serie_imbattibilita", [1, 101, 102, 103])  # ogni squadra con una partita non persa
    ultima = max(db.stagioni_presenti())
    tutte = main.get_onorificenze()
    assert tutte["stagioni"] == db.stagioni_presenti() and tutte["esclusa_dalla_stagione"] is None
    assert ultima in {e["stagione"] for e in tutte["eventi"]}
    db.attiva_sotto_test(ultima)
    try:
        cieca = main.get_onorificenze()
    finally:
        db.disattiva_sotto_test(ultima, "prova")
    assert cieca["esclusa_dalla_stagione"] == ultima and ultima not in cieca["stagioni"]
    assert ultima not in {e["stagione"] for e in cieca["eventi"]}
    # podio: le prime 3 del ranking stagionale; una serie comincia quando la
    # squadra non era sul podio la stagione prima
    rl, prima = main._RankingLettura(), set()
    for s in db.stagioni_presenti():
        primi = {r["SQUADRA"] for r in rl.ordinato(s).to_dict("records") if int(r["POSIZIONE"]) <= 3}
        assert len(primi) == 3
        assert {e["squadra"] for e in tutte["eventi"] if e["famiglia"] == "podio" and e["stagione"] == s} == primi - prima
        prima = primi
    # qualificazioni: le squadre che hanno giocato almeno una Cup of 8/10
    df = main.leggi_partite()
    cup = df[df["Competizione"].isin(["cup of 8", "cup of 10"])]
    assert {e["squadra"] for e in tutte["eventi"] if e["famiglia"] == "qualificazione"} == \
        set(cup["squadra_casa"]) | set(cup["squadra_trasferta"])
    # le serie che proseguono nella stagione esclusa cambiano lunghezza: fuori dal confronto
    stabili = lambda e: e["famiglia"] != "ranking" and not e["famiglia"].startswith("serie_")
    assert [e for e in tutte["eventi"] if e["stagione"] < ultima and stabili(e)] == \
        [e for e in cieca["eventi"] if stabili(e)]
    # serie: con la soglia a 1, ogni squadra che ha giocato prende il bronzo senza sconfitte
    assert tutte["stagioni_senza_calendario"] == []
    assert {e["squadra"] for e in tutte["eventi"] if e["famiglia"] == "serie_imbattibilita"} == \
        set(df["squadra_casa"]) | set(df["squadra_trasferta"])
    assert tutte["specialista_competizioni"][-1] == "galactic silver cup"


def _seq(esiti, s=1, t0=1):
    """Partite di A contro avversari diversi: V vittoria, P pari, R pari vinto ai rigori, S sconfitta."""
    ris = {"V": "2-0", "P": "1-1", "R": "1-1 (5-4)", "S": "0-1"}
    return [(s, t0 + i, {"squadra_casa": "A", "squadra_trasferta": f"X{i}", "risultato": ris[e]}) for i, e in enumerate(esiti)]


def _serie(ev, famiglia="serie_vittorie"):
    return [(e["stagione"], e["livello"], e["dettaglio"]["partite"], e["prima_assoluta"]) for e in ev
            if e["famiglia"] == famiglia and e["squadra"] == "A"]


def test_serie_ogni_livello_una_volta_sola(monkeypatch):
    monkeypatch.setitem(O.SOGLIE_SERIE, "serie_vittorie", [3, 5, 7, 20])
    seq = (_seq("VVVS", s=1) + _seq("VVVVVS", s=2) + _seq("VVVS", s=3)         # bronzo, argento, poi niente
           + _seq("VVVVVVVS", s=4) + _seq("VVVVVVVVS", s=5))                   # oro (8), poi niente
    assert _serie(O.calcola({}, {}, sequenza=seq)) == [(1, "bronzo", 3, True), (2, "argento", 5, True),
                                                       (4, "oro", 7, True)]
    # l'oro preso per primo lascia argento e bronzo da prendere; una serie lunga dà il più alto che manca
    seq = _seq("VVVVVVVS", s=1) + _seq("VVVVVVVVS", s=2) + _seq("VVVS", s=3) + _seq("VVVVS", s=4)
    assert _serie(O.calcola({}, {}, sequenza=seq)) == [(1, "oro", 7, True), (2, "argento", 8, True),
                                                       (3, "bronzo", 3, True)]


def test_serie_stagione_della_soglia_e_rigori(monkeypatch):
    monkeypatch.setitem(O.SOGLIE_SERIE, "serie_vittorie", [3, 5, 7, 20])
    monkeypatch.setitem(O.SOGLIE_SERIE, "serie_imbattibilita", [4, 6, 8, 20])
    # a cavallo fra due stagioni: l'argento (5) arriva nella S2
    seq = _seq("SVVV", s=1) + _seq("VVS", s=2)
    ev = O.calcola({}, {}, sequenza=seq)
    e = next(x for x in ev if x["famiglia"] == "serie_vittorie")
    assert (e["stagione"], e["livello"], e["dettaglio"]["partite"]) == (2, "argento", 5)
    assert e["dettaglio"]["inizio"] == {"stagione": 1, "turno": 2} and e["dettaglio"]["fine"] == {"stagione": 2, "turno": 2}
    # il pari vinto ai rigori ferma le vittorie ma non l'imbattibilità; l'ultima serie è ancora aperta
    seq = _seq("VVRVVVPV")
    ev = O.calcola({}, {}, sequenza=seq)
    assert _serie(ev) == [(1, "bronzo", 3, True)]
    imb = [e for e in ev if e["famiglia"] == "serie_imbattibilita"]
    assert [(e["livello"], e["dettaglio"]["partite"], e["dettaglio"]["aperta"]) for e in imb] == [("oro", 8, True)]


def test_bacheca_specialista_per_competizione():
    v = {s: {SIL: "A", L: "A" if s <= 5 else "B"} for s in range(1, 11)}
    a = next(x for x in O.bacheca(O.calcola(v, {})) if x["squadra"] == "A")
    assert a["specialista"][SIL]["bronzo"] == [1, 1] and a["specialista"][SIL]["argento"] == [1, 1]
    assert a["specialista"][L]["bronzo"] == [1, 1]
    b = next(x for x in O.bacheca(O.calcola(v, {})) if x["squadra"] == "B")
    assert b["specialista"][L]["bronzo"] == [1, 0]                # seconda a 5 titoli in League
