"""Onorificenze: riconoscimenti a quattro livelli (bronzo, argento, oro,
diamante), calcolati da vincitori e percentuali del ranking già letti (nessun
accesso al DB). Regole decise con Simone il 16/12/2026.

Famiglie:
- stagione:    coppe vinte nella stessa stagione (un solo livello, il più alto);
- ranking:     percentuale del ranking stagionale (un solo livello);
- collezione:  in carriera, ognuna delle 6 coppe vinta almeno N volte;
- specialista: in carriera, N titoli nella stessa competizione;
- podio:       N stagioni di fila fra le prime 3 del ranking stagionale (ogni
               serie assegna i livelli che raggiunge, uno per stagione);
- imbattibile: nessuna sconfitta in tutta la Galactic League (giornate, Play
               Off ed eliminazione diretta), avendo giocato almeno gli ottavi;
               poi campione; poi le 8 giornate tutte vinte; poi tutte le
               partite di League vinte (un solo livello per stagione);
- scalata:     posizioni guadagnate nel ranking rispetto alla stagione prima
               (un solo livello per stagione);
- qualificazione: in carriera, N partecipazioni alla Cup of 8/10;
- serie_vittorie, serie_imbattibilita: vittorie di fila e partite senza
               sconfitte su tutte le competizioni, nell'ordine del calendario
               (src/calendario.py), anche a cavallo fra due stagioni. Ogni livello
               una sola volta per squadra: una serie dà il livello più alto fra
               quelli che raggiunge e che la squadra non ha ancora (chi prende
               l'oro può prendere ancora bronzo, argento e diamante). La medaglia
               è della stagione in cui la serie tocca quella soglia; una serie
               ancora aperta può salire di livello.
Le onorificenze non danno Star Points: sono un premio a parte.
Le 4 principali sono League, Cup, Kings e Champions; le 6 coppe sono le 4
principali, la SuperCup e la Cup of 8/10. La Galactic Silver Cup non entra in
stagione e collezione; nello specialista conta come ogni competizione.

La prima volta in assoluto che una squadra ottiene un livello di una famiglia
(per lo specialista: di una competizione) riceve la versione grande; due
squadre che ci arrivano nella stessa stagione la ricevono entrambe.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Iterable, Mapping, Optional

from src.curiosita import punteggio

LIVELLI = ["bronzo", "argento", "oro", "diamante"]

PRINCIPALI = ["galactic league", "galactic cup", "Kings League", "galactic champions cup"]
SEI_COPPE = PRINCIPALI + ["intergalactic supercup", "cup"]
SPECIALISTA_COMPETIZIONI = SEI_COPPE + ["galactic silver cup"]

SOGLIE_RANKING = [65.0, 75.0, 85.0, 92.0]          # percentuale minima per livello
SOGLIE_COLLEZIONE = [1, 3, 5, 10]                  # volte ciascuna delle 6 coppe
SOGLIE_SPECIALISTA = [5, 10, 20, 50]               # titoli nella stessa competizione
SOGLIE_PODIO = [3, 5, 8, 12]                       # stagioni di fila fra le prime 3
SOGLIE_SCALATA = [10, 12, 15, 20]                  # posizioni guadagnate in una stagione
SOGLIE_QUALIFICAZIONE = [3, 7, 15, 30]             # partecipazioni alla Cup of 8/10
SOGLIE_SERIE = {
    "serie_vittorie": [9, 12, 16, 25],             # vittorie di fila, tutte le competizioni
    "serie_imbattibilita": [13, 18, 25, 35],       # partite senza sconfitte, tutte le competizioni
}

LEAGUE = "galactic league"
CUP = ("cup of 8", "cup of 10")


def riepilogo_league(righe: Iterable[Mapping]) -> dict[int, dict[str, dict]]:
    """Per stagione e squadra, il bilancio in tutta la Galactic League (punteggio
    finale: una partita decisa ai rigori è un pareggio), le vittorie nelle
    giornate e se ha giocato gli ottavi."""
    per: dict[int, dict[str, dict]] = defaultdict(dict)
    for r in righe:
        if str(r["Competizione"]) != LEAGUE or (p := punteggio(r["risultato"])) is None:
            continue
        g = str(r["giornata"])
        for q, a, b in ((r["squadra_casa"], p[0], p[1]), (r["squadra_trasferta"], p[1], p[0])):
            d = per[int(r["stagione"])].setdefault(q, {"vinte": 0, "pari": 0, "perse": 0, "giornate": 0,
                                                        "vinte_giornate": 0, "ottavi": False})
            d["vinte" if a > b else "pari" if a == b else "perse"] += 1
            if re.match(r"^Giornata \d+$", g):
                d["giornate"] += 1
                d["vinte_giornate"] += a > b
            elif g.startswith("Ottavi League"):
                d["ottavi"] = True
    return dict(per)


def partecipanti_cup(righe: Iterable[Mapping]) -> dict[int, set]:
    """Per stagione, le squadre che hanno giocato la Cup of 8/10."""
    per: dict[int, set] = defaultdict(set)
    for r in righe:
        if str(r["Competizione"]) in CUP:
            per[int(r["stagione"])].update((r["squadra_casa"], r["squadra_trasferta"]))
    return dict(per)


def livello_imbattibile(d: Mapping, campione: bool) -> Optional[int]:
    if not d["ottavi"] or d["perse"]:
        return None
    if not campione:
        return 0
    if d["pari"] == 0:
        return 3
    if d["giornate"] and d["vinte_giornate"] == d["giornate"]:
        return 2
    return 1


def chiave(comp: str) -> str:
    return "cup" if comp in ("cup of 8", "cup of 10") else comp


def livello_stagione(coppe: set[str]) -> Optional[int]:
    """Indice del livello per le coppe vinte in una stagione, o None.
    bronzo: almeno 2 principali; argento: almeno 3 coppe, di cui almeno 2
    principali; oro: almeno 4 coppe, di cui almeno 3 principali; diamante:
    tutte e 6."""
    p = sum(c in PRINCIPALI for c in coppe)
    t = sum(c in SEI_COPPE for c in coppe)
    if t == len(SEI_COPPE):
        return 3
    if t >= 4 and p >= 3:
        return 2
    if t >= 3 and p >= 2:
        return 1
    if p >= 2:
        return 0
    return None


def _per_soglia(valore: float, soglie: list) -> Optional[int]:
    livello = None
    for i, s in enumerate(soglie):
        if valore >= s:
            livello = i
    return livello


def calcola(vincitori: Mapping[int, Mapping[str, Optional[str]]],
            percentuali: Mapping[int, Mapping[str, float]],
            posizioni: Optional[Mapping[int, Mapping[str, int]]] = None,
            league: Optional[Mapping[int, Mapping[str, Mapping]]] = None,
            cup: Optional[Mapping[int, set]] = None,
            sequenza: Optional[Iterable[tuple[int, int, Mapping]]] = None) -> list[dict]:
    """Tutte le onorificenze in ordine di stagione. `vincitori`: {stagione:
    {competizione: squadra}}; `percentuali`: {stagione: {squadra: %}};
    `posizioni`: {stagione: {squadra: posizione nel ranking}}; `league`: da
    riepilogo_league; `cup`: da partecipanti_cup; `sequenza`: (stagione, turno,
    partita) nell'ordine del calendario, per le serie. Una stagione senza
    posizioni interrompe le serie sul podio e non conta per la scalata."""
    posizioni, league, cup = posizioni or {}, league or {}, cup or {}
    eventi: list[dict] = []
    titoli: dict[str, Counter] = defaultdict(Counter)
    collezione: dict[str, int] = {}                 # livello di collezione già raggiunto
    podio: dict[str, tuple[int, int]] = {}          # squadra → (stagioni di fila, dalla stagione)
    qualificazioni: Counter = Counter()
    stagione_prima: Optional[int] = None            # la stagione precedente nel ciclo
    for s in sorted(set(vincitori) | set(percentuali) | set(posizioni) | set(league) | set(cup)):
        precedente, stagione_prima = stagione_prima, s
        campione = (vincitori.get(s) or {}).get(LEAGUE)
        for q, d in sorted((league.get(s) or {}).items()):
            lv = livello_imbattibile(d, q == campione)
            if lv is not None:
                eventi.append({"stagione": s, "squadra": q, "famiglia": "imbattibile", "livello": LIVELLI[lv],
                               "dettaglio": {"vinte": d["vinte"], "pari": d["pari"], "campione": q == campione}})
        pos_prima = (posizioni.get(precedente) or {}) if precedente is not None else {}
        for q, p in sorted((posizioni.get(s) or {}).items()):
            if q in pos_prima:
                lv = _per_soglia(pos_prima[q] - p, SOGLIE_SCALATA)
                if lv is not None:
                    eventi.append({"stagione": s, "squadra": q, "famiglia": "scalata", "livello": LIVELLI[lv],
                                   "dettaglio": {"da": pos_prima[q], "a": p}})
        for q in sorted(cup.get(s) or ()):
            qualificazioni[q] += 1
            if qualificazioni[q] in SOGLIE_QUALIFICAZIONE:
                eventi.append({"stagione": s, "squadra": q, "famiglia": "qualificazione",
                               "livello": LIVELLI[SOGLIE_QUALIFICAZIONE.index(qualificazioni[q])],
                               "dettaglio": {"qualificazioni": qualificazioni[q]}})
        podio = {q: (podio[q][0] + 1, podio[q][1]) if q in podio else (1, s)
                 for q, p in (posizioni.get(s) or {}).items() if p <= 3}
        for q in sorted(podio):
            n, dal = podio[q]
            if n in SOGLIE_PODIO:
                eventi.append({"stagione": s, "squadra": q, "famiglia": "podio",
                               "livello": LIVELLI[SOGLIE_PODIO.index(n)],
                               "dettaglio": {"stagioni_di_fila": n, "dal": dal}})
        coppe: dict[str, set] = defaultdict(set)
        for comp, q in (vincitori.get(s) or {}).items():
            if q:
                coppe[q].add(chiave(comp))
        for q in sorted(coppe):
            lv = livello_stagione(coppe[q])
            if lv is not None:
                eventi.append({"stagione": s, "squadra": q, "famiglia": "stagione", "livello": LIVELLI[lv],
                               "dettaglio": {"coppe": [c for c in SEI_COPPE if c in coppe[q]]}})
        for q, perc in sorted((percentuali.get(s) or {}).items()):
            lv = _per_soglia(perc, SOGLIE_RANKING)
            if lv is not None:
                eventi.append({"stagione": s, "squadra": q, "famiglia": "ranking", "livello": LIVELLI[lv],
                               "dettaglio": {"percentuale": round(float(perc), 1)}})
        # carriera: titoli fino a questa stagione compresa
        for q in sorted(coppe):
            for c in coppe[q]:
                prima = titoli[q][c]
                titoli[q][c] += 1
                for i, soglia in enumerate(SOGLIE_SPECIALISTA):
                    if c in SPECIALISTA_COMPETIZIONI and prima < soglia <= titoli[q][c]:
                        eventi.append({"stagione": s, "squadra": q, "famiglia": "specialista",
                                       "livello": LIVELLI[i], "dettaglio": {"competizione": c, "titoli": soglia}})
            minimo = min(titoli[q][c] for c in SEI_COPPE)
            lv = _per_soglia(minimo, SOGLIE_COLLEZIONE)
            gia = collezione.get(q, -1)
            if lv is not None and lv > gia:
                for i in range(gia + 1, lv + 1):
                    eventi.append({"stagione": s, "squadra": q, "famiglia": "collezione", "livello": LIVELLI[i],
                                   "dettaglio": {"volte": SOGLIE_COLLEZIONE[i]}})
                collezione[q] = lv
    eventi += eventi_serie(sequenza or [])
    eventi.sort(key=lambda e: e["stagione"])        # stabile: dentro la stagione l'ordine resta
    _segna_prime(eventi)
    return eventi


def eventi_serie(sequenza: Iterable[tuple[int, int, Mapping]]) -> list[dict]:
    """Onorificenze delle serie su tutte le competizioni. `sequenza`:
    (stagione, turno, partita) nell'ordine del calendario. Una partita decisa ai
    rigori non è una vittoria, ma non interrompe l'imbattibilità."""
    per: dict[str, list] = defaultdict(list)
    for s, t, r in sequenza:
        if (p := punteggio(r["risultato"])) is None:
            continue
        for q, gf, gs in ((r["squadra_casa"], p[0], p[1]), (r["squadra_trasferta"], p[1], p[0])):
            per[q].append(("V" if gf > gs else "S" if gf < gs else "P", s, t))
    eventi = []
    for famiglia, dentro in (("serie_vittorie", lambda e: e == "V"), ("serie_imbattibilita", lambda e: e != "S")):
        soglie = SOGLIE_SERIE[famiglia]
        for q in sorted(per):
            esiti, presi, inizio = per[q], set(), None
            for i, x in enumerate(esiti + [None]):
                if x is not None and dentro(x[0]):
                    inizio = i if inizio is None else inizio
                    continue
                if inizio is not None:
                    n = i - inizio
                    nuovi = [lv for lv, soglia in enumerate(soglie) if soglia <= n and lv not in presi]
                    if nuovi:
                        lv = nuovi[-1]
                        presi.add(lv)
                        tocca = esiti[inizio + soglie[lv] - 1]
                        a, b = esiti[inizio], esiti[i - 1]
                        eventi.append({"stagione": tocca[1], "squadra": q, "famiglia": famiglia, "livello": LIVELLI[lv],
                                       "dettaglio": {"partite": n, "soglia": soglie[lv], "aperta": x is None,
                                                     "inizio": {"stagione": a[1], "turno": a[2]},
                                                     "fine": {"stagione": b[1], "turno": b[2]}}})
                inizio = None
    return eventi


def _segna_prime(eventi: list[dict]) -> None:
    prima: dict[tuple, int] = {}
    for e in eventi:
        k = (e["famiglia"], e["livello"], e["dettaglio"].get("competizione"))
        prima.setdefault(k, e["stagione"])
    for e in eventi:
        k = (e["famiglia"], e["livello"], e["dettaglio"].get("competizione"))
        e["prima_assoluta"] = e["stagione"] == prima[k]


def bacheca(eventi: list[dict]) -> list[dict]:
    """Per squadra: quante onorificenze per famiglia e livello (`conteggi`), di
    cui quante prime assolute (`prime`); per lo specialista anche per
    competizione (`specialista`: {competizione: {livello: [quante, prime]}});
    e i totali."""
    per: dict[str, dict] = {}
    for e in eventi:
        b = per.setdefault(e["squadra"], {"squadra": e["squadra"], "conteggi": {}, "prime": {}, "specialista": {},
                                          "prime_assolute": 0, "totale": 0})
        fam = b["conteggi"].setdefault(e["famiglia"], {lv: 0 for lv in LIVELLI})
        fam[e["livello"]] += 1
        prime = b["prime"].setdefault(e["famiglia"], {lv: 0 for lv in LIVELLI})
        prime[e["livello"]] += e["prima_assoluta"]
        if e["famiglia"] == "specialista":
            c = b["specialista"].setdefault(e["dettaglio"]["competizione"], {lv: [0, 0] for lv in LIVELLI})
            c[e["livello"]][0] += 1
            c[e["livello"]][1] += e["prima_assoluta"]
        b["prime_assolute"] += e["prima_assoluta"]
        b["totale"] += 1
    peso = {lv: 10 ** i for i, lv in enumerate(LIVELLI)}
    valore = lambda b: sum(peso[lv] * n for f in b["conteggi"].values() for lv, n in f.items())
    return sorted(per.values(), key=lambda b: (-valore(b), -b["prime_assolute"], b["squadra"]))
