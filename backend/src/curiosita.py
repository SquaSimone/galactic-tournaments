"""Record e curiosità: calcoli puri sulle partite, i vincitori e i ranking già
letti (nessun accesso al DB). Restano fuori di proposito le frequenze dei
punteggi, i pareggi in quanto tali, i supplementari e i rigori: sono le cose
che una pre-registrazione può voler misurare mentre l'autore scrive.

Il risultato di una partita è il primo `a-b` della stringa: il punteggio
finale (dopo gli eventuali supplementari); i rigori `(x-y)` decidono solo chi
passa il turno e non contano come vittoria nel calcolo delle serie.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Callable, Iterable, Mapping, Optional

# Le 4 competizioni principali e le altre coppe, con la Cup of 8 / Cup of 10
# riunite in "cup" (come i trofei delle cumulate).
PRINCIPALI = ["galactic league", "galactic cup", "Kings League", "galactic champions cup"]
TUTTE = PRINCIPALI + ["intergalactic supercup", "galactic silver cup", "cup"]
TRIPLETE = ["galactic league", "galactic cup", "galactic champions cup"]
QUANTI = 10                                  # righe per classifica


def chiave_competizione(comp: str) -> str:
    return "cup" if comp in ("cup of 8", "cup of 10") else comp


def punteggio(risultato) -> Optional[tuple[int, int]]:
    m = re.match(r"^\s*(\d+)-(\d+)", str(risultato or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def _vincitore(casa: str, trasferta: str, risultato: str) -> Optional[str]:
    """Chi passa: punteggio finale, poi i rigori (come _winner_of_match)."""
    p = punteggio(risultato)
    if p is None:
        return None
    if p[0] != p[1]:
        return casa if p[0] > p[1] else trasferta
    r = re.search(r"\((\d+)-(\d+)\)", str(risultato))
    if r and int(r.group(1)) != int(r.group(2)):
        return casa if int(r.group(1)) > int(r.group(2)) else trasferta
    return None


def _partita(r: Mapping, p: tuple[int, int]) -> dict:
    return {"stagione": int(r["stagione"]), "competizione": chiave_competizione(str(r["Competizione"])),
            "giornata": str(r["giornata"]), "casa": r["squadra_casa"], "trasferta": r["squadra_trasferta"],
            "risultato": str(r["risultato"]).strip(), "scarto": abs(p[0] - p[1]), "gol": p[0] + p[1]}


def record_partite(righe: list[Mapping]) -> dict:
    partite = [_partita(r, p) for r in righe if (p := punteggio(r["risultato"])) is not None]
    per_scarto = sorted(partite, key=lambda x: (-x["scarto"], -x["gol"], x["stagione"]))
    per_gol = sorted(partite, key=lambda x: (-x["gol"], -x["scarto"], x["stagione"]))
    migliore = {}
    for x in per_scarto:
        migliore.setdefault(x["competizione"], x)
    return {"scarto_piu_largo": per_scarto[:QUANTI], "piu_gol": per_gol[:QUANTI],
            "scarto_per_competizione": [migliore[c] for c in TUTTE if c in migliore],
            "partite_contate": len(partite)}


def dinastie(vincitori: Mapping[int, Mapping[str, Optional[str]]]) -> dict:
    """Titoli vinti in stagioni consecutive nella stessa competizione (2 o
    più), e i triplete (League, Cup e Champions nella stessa stagione)."""
    stagioni = sorted(vincitori)
    serie = []
    for comp in TUTTE:
        corrente, da, n = None, None, 0
        for s in stagioni + [None]:
            v = None if s is None else {chiave_competizione(k): w for k, w in vincitori[s].items()}.get(comp)
            if v is not None and v == corrente and s == da + n:
                n += 1
                continue
            if corrente is not None and n >= 2:
                serie.append({"competizione": comp, "squadra": corrente, "dal": da, "al": da + n - 1, "titoli": n})
            corrente, da, n = v, s, 1 if v is not None else 0
    serie.sort(key=lambda x: (-x["titoli"], x["dal"]))
    triplete = []
    for s in stagioni:
        v = {chiave_competizione(k): w for k, w in vincitori[s].items()}
        if v.get(TRIPLETE[0]) and all(v.get(c) == v[TRIPLETE[0]] for c in TRIPLETE):
            triplete.append({"stagione": s, "squadra": v[TRIPLETE[0]]})
    return {"titoli_consecutivi": serie, "triplete": triplete}


def finali(righe: list[Mapping], giornate_finali: Mapping[str, str]) -> dict:
    per_squadra: dict[str, Counter] = defaultdict(Counter)
    coppie: dict[frozenset, list] = defaultdict(list)
    for r in righe:
        comp = str(r["Competizione"])
        if giornate_finali.get(comp) != str(r["giornata"]):
            continue
        v = _vincitore(r["squadra_casa"], r["squadra_trasferta"], r["risultato"])
        if v is None:
            continue
        for q in (r["squadra_casa"], r["squadra_trasferta"]):
            per_squadra[q]["giocate"] += 1
            per_squadra[q]["vinte" if q == v else "perse"] += 1
        coppie[frozenset((r["squadra_casa"], r["squadra_trasferta"]))].append(
            {"stagione": int(r["stagione"]), "competizione": chiave_competizione(comp), "vincitrice": v})
    squadre = sorted(({"squadra": q, "giocate": c["giocate"], "vinte": c["vinte"], "perse": c["perse"]}
                      for q, c in per_squadra.items()),
                     key=lambda x: (-x["giocate"], -x["vinte"], x["squadra"]))
    ripetute = sorted(({"squadre": sorted(k), "finali": sorted(v, key=lambda f: f["stagione"])}
                       for k, v in coppie.items() if len(v) >= 2),
                      key=lambda x: (-len(x["finali"]), x["squadre"]))
    return {"per_squadra": squadre, "ripetute": ripetute}


def rivalita(righe: list[Mapping]) -> list[dict]:
    """Le coppie che si sono affrontate più spesso, col bilancio dal punto di
    vista della prima in ordine alfabetico (come il testa a testa)."""
    tab: dict[tuple, Counter] = defaultdict(Counter)
    for r in righe:
        p = punteggio(r["risultato"])
        if p is None:
            continue
        a, b = sorted((r["squadra_casa"], r["squadra_trasferta"]))
        ga, gb = (p if r["squadra_casa"] == a else (p[1], p[0]))
        c = tab[(a, b)]
        c["partite"] += 1
        c["vinte_a" if ga > gb else "vinte_b" if gb > ga else "pari"] += 1
        c["gol_a"] += ga
        c["gol_b"] += gb
    out = [{"squadra_a": a, "squadra_b": b, **{k: c[k] for k in ("partite", "vinte_a", "pari", "vinte_b",
                                                                   "gol_a", "gol_b")}}
           for (a, b), c in tab.items()]
    out.sort(key=lambda x: (-x["partite"], x["squadra_a"], x["squadra_b"]))
    return out[:QUANTI]


def ranking(posizioni: Mapping[int, Mapping[str, int]]) -> dict:
    """`posizioni`: {stagione: {squadra: posizione}}. Salti fra stagioni
    consecutive con ranking e volte sul podio."""
    stagioni = sorted(posizioni)
    salti = []
    for prima, dopo in zip(stagioni, stagioni[1:]):
        if dopo != prima + 1:
            continue
        for q, pos in posizioni[dopo].items():
            if q in posizioni[prima]:
                salti.append({"squadra": q, "da_stagione": prima, "a_stagione": dopo,
                              "da": posizioni[prima][q], "a": pos, "salto": posizioni[prima][q] - pos})
    su = sorted((x for x in salti if x["salto"] > 0), key=lambda x: (-x["salto"], x["a_stagione"]))
    giu = sorted((x for x in salti if x["salto"] < 0), key=lambda x: (x["salto"], x["a_stagione"]))
    podi: dict[str, Counter] = defaultdict(Counter)
    for s in stagioni:
        for q, pos in posizioni[s].items():
            if pos <= 3:
                podi[q][pos] += 1
    podio = sorted(({"squadra": q, "primo": c[1], "secondo": c[2], "terzo": c[3], "totale": sum(c.values())}
                    for q, c in podi.items()),
                   key=lambda x: (-x["primo"], -x["secondo"], -x["terzo"], x["squadra"]))   # come alle Olimpiadi
    return {"salti_in_su": su[:QUANTI], "salti_in_giu": giu[:QUANTI], "podio": podio}


def serie_league(righe: Iterable[Mapping], competizione: str = "galactic league") -> dict:
    """Vittorie di fila e imbattibilità più lunghe nella Galactic League,
    dentro la stagione (le righe arrivano nell'ordine delle giornate). Una
    partita decisa ai rigori non è una vittoria, ma non interrompe
    l'imbattibilità."""
    per: dict[tuple, list] = defaultdict(list)
    for r in righe:
        if str(r["Competizione"]) != competizione or (p := punteggio(r["risultato"])) is None:
            continue
        for q, gf, gs in ((r["squadra_casa"], p[0], p[1]), (r["squadra_trasferta"], p[1], p[0])):
            per[(int(r["stagione"]), q)].append("V" if gf > gs else "S" if gf < gs else "P")
    vittorie, imbattute = [], []
    for (s, q), esiti in per.items():
        v = i = mv = mi = 0
        for e in esiti:
            v = v + 1 if e == "V" else 0
            i = i + 1 if e != "S" else 0
            mv, mi = max(mv, v), max(mi, i)
        vittorie.append({"squadra": q, "stagione": s, "partite": mv})
        imbattute.append({"squadra": q, "stagione": s, "partite": mi})
    ordina = lambda xs: sorted(xs, key=lambda x: (-x["partite"], x["stagione"], x["squadra"]))[:QUANTI]
    return {"vittorie_di_fila": ordina(vittorie), "imbattibilita": ordina(imbattute)}


def serie_tutte(sequenza: Iterable[tuple[int, int, Mapping]]) -> dict:
    """Vittorie di fila e imbattibilità più lunghe su tutte le competizioni,
    nell'ordine del calendario (src/calendario.py) e anche a cavallo fra due
    stagioni. `sequenza`: (stagione, turno, partita) già in ordine. Una partita
    decisa ai rigori non è una vittoria, ma non interrompe l'imbattibilità. Per
    ogni serie: da dove a dove, e se è ancora aperta (arriva all'ultima partita
    giocata dalla squadra)."""
    per: dict[str, list] = defaultdict(list)
    for s, t, r in sequenza:
        if (p := punteggio(r["risultato"])) is None:
            continue
        for q, gf, gs in ((r["squadra_casa"], p[0], p[1]), (r["squadra_trasferta"], p[1], p[0])):
            per[q].append(("V" if gf > gs else "S" if gf < gs else "P", s, t, r))

    def punto(x) -> dict:
        _, s, t, r = x
        return {"stagione": s, "turno": t, "competizione": chiave_competizione(str(r["Competizione"])),
                "giornata": str(r["giornata"])}

    def serie(esiti: list, dentro: Callable[[str], bool], q: str) -> list[dict]:
        out, inizio = [], None
        for i, x in enumerate(esiti + [None]):
            if x is not None and dentro(x[0]):
                inizio = i if inizio is None else inizio
                continue
            if inizio is not None:
                out.append({"squadra": q, "partite": i - inizio, "dal": punto(esiti[inizio]),
                            "al": punto(esiti[i - 1]), "aperta": x is None})
            inizio = None
        return out

    vittorie = [x for q, es in per.items() for x in serie(es, lambda e: e == "V", q)]
    imbattute = [x for q, es in per.items() for x in serie(es, lambda e: e != "S", q)]
    ordina = lambda xs: sorted(xs, key=lambda x: (-x["partite"], x["dal"]["stagione"], x["dal"]["turno"], x["squadra"]))[:QUANTI]
    return {"vittorie_di_fila": ordina(vittorie), "imbattibilita": ordina(imbattute)}
