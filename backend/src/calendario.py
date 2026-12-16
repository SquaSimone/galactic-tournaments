"""Calendario della stagione: l'ordine in cui si giocano i turni di tutte le
competizioni, deciso con Simone il 16/12/2026. Solo lettura e presentazione:
non cambia i dati nel DB, non entra nel modello né nella simulazione.

In un turno ogni squadra gioca al più una partita (verificato sulle S1-S15).
Le giornate dei gironi senza numero nel nome (Champions Fase 1 e 2, Kings
Fase 1, Silver) si ricavano dall'ordine delle partite nel girone:
- dalla S7 l'ordine segue già le giornate;
- nelle S1-S6 i gironi ad andata e ritorno sono scritti a coppie (andata e
  subito il ritorno): le coppie, ordinate per la posizione del ritorno, danno le
  giornate di andata; i ritorni seguono nello stesso ordine, come dalla S7;
- i gironi a 4 di sola andata si ordinano come nella vista
  (main.ordina_gironi_a_giornate).
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Callable, Iterable, Mapping, Optional

L, C, K, CH = "galactic league", "galactic cup", "Kings League", "galactic champions cup"
SC, SIL, C8, C10 = "intergalactic supercup", "galactic silver cup", "cup of 8", "cup of 10"


def _g(comp: str, n: int):
    return ("girone", comp, n)


def _f(comp: str, *prefissi: str):
    return ("fase", comp, prefissi)


# Ogni turno: le fasi che vi si giocano. ("girone", comp, n) è la n-esima
# giornata della fase a gironi; ("fase", comp, prefissi) le partite il cui nome
# comincia con uno dei prefissi.
TURNI: list[list] = [
    [_f(C, "Turno 1")],                                                   # 1
    [_g(L, 1)], [_g(CH, 1)], [_g(CH, 2)], [_g(K, 1)],                      # 2-5
    [_g(L, 2)], [_g(CH, 3)], [_f(C, "Turno 2")],                           # 6-8
    [_g(L, 3)], [_g(CH, 4)], [_g(L, 4)], [_g(CH, 5)], [_g(CH, 6)],         # 9-13
    [_g(K, 2)], [_f(C, "Ottavi di Finale")],                               # 14-15
    [_g(L, 5)], [_g(CH, 7)], [_g(L, 6)], [_g(CH, 8)], [_g(K, 3)],          # 16-20
    [_g(L, 7)], [_g(CH, 9)], [_g(CH, 10)], [_g(L, 8)],                     # 21-24
    [_g("champions fase 2", 1), _g(SIL, 1)],                               # 25
    [_g(K, 4)],                                                           # 26
    [_f(L, "Play Off - Andata")],                                          # 27
    [_g("champions fase 2", 2), _g(SIL, 2)],                               # 28
    [_f(L, "Play Off - Ritorno")],                                         # 29
    [_g(K, 5)],                                                           # 30
    [_g("champions fase 2", 3), _g(SIL, 3)],                               # 31
    [_f(C, "Quarti di Finale - Andata")],                                  # 32
    [_f(L, "Ottavi League - Andata")],                                     # 33
    [_f(CH, "Fase 3 - Ottavi"), _f(SIL, "Galactic Silver Cup - Ottavi")],  # 34
    [_f(L, "Ottavi League - Ritorno")],                                    # 35
    [_f(C, "Quarti di Finale - Ritorno")],                                 # 36
    [_g(K, 6)],                                                           # 37
    [_f(K, "Final Four - Semifinali", "Playoff/Playout A-B - Turno 1", "Playoff/Playout B-C - Turno 1",
        "Playoff Lega", "Playout Lega")],                                  # 38 (S1-S4: finale del Playoff al 47)
    [_f(L, "Quarti League - Andata")],                                     # 39
    [_f(CH, "Fase 3 - Quarti"), _f(SIL, "Galactic Silver Cup - Quarti")],  # 40
    [_f(L, "Quarti League - Ritorno")],                                    # 41
    [_f(C, "Semifinale - Andata")],                                        # 42
    [_f(L, "Semifinale League - Andata")],                                 # 43
    [_f(CH, "Fase 3 - Semifinale"), _f(SIL, "Galactic Silver Cup - Semifinale")],  # 44
    [_f(C, "Semifinale - Ritorno")],                                       # 45
    [_f(L, "Semifinale League - Ritorno")],                                # 46
    [_f(K, "Final Four - Finale", "Playoff/Playout A-B - Turno 2", "Playoff/Playout B-C - Turno 2")],  # 47
    [_f(C, "Finale Cup")],                                                 # 48
    [_f(CH, "Fase 3 - Finale"), _f(SIL, "Galactic Silver Cup - Finale")],  # 49
    [_f(L, "Finale League")],                                              # 50
    [_f(SC, "Semifinale SuperCup")], [_f(SC, "Finale SuperCup")],          # 51-52
    [_f(C10, "Ottavi Cup of 10")],                                         # 53
    [_f(C10, "Quarti Cup of 10"), _f(C8, "Quarti Cup of 8")],              # 54
    [_f(C10, "Semifinale Cup of 10"), _f(C8, "Semifinale Cup of 8")],      # 55
    [_f(C10, "Finale Cup of 10"), _f(C8, "Finale Cup of 8")],              # 56
]
N_TURNI = len(TURNI)
# S1-S4, Kings: la finale del Playoff di Lega si gioca con la finale della Final
# Four (turno 47); semifinali del Playoff e finali del Playout con le semifinali.


def _indice() -> tuple[dict, list]:
    gironi, fasi = {}, []
    for t, voci in enumerate(TURNI, start=1):
        for v in voci:
            if v[0] == "girone":
                gironi[(v[1], v[2])] = t
            else:
                fasi.append((v[1], v[2], t))
    return gironi, fasi


_GIRONI, _FASI = _indice()


def _fase_girone(comp: str, giornata: str) -> Optional[str]:
    """La chiave della fase a gironi di una partita, o None se non è a gironi."""
    if comp == L:
        return L if re.match(r"^Giornata \d+$", giornata) else None
    if comp == CH and giornata.startswith("Fase 1 - Girone"):
        return CH
    if comp == CH and giornata.startswith("Fase 2 - Girone"):
        return "champions fase 2"
    if comp == K and giornata.startswith("Fase 1 - "):
        return K
    if comp == SIL and " - Girone " in giornata:
        return SIL
    return None


def _squadre(rr: list[Mapping]) -> set:
    return {r["squadra_casa"] for r in rr} | {r["squadra_trasferta"] for r in rr}


def _a_blocchi(rr: list[Mapping], k: int) -> Optional[list[int]]:
    """Giornate 1, 2, ... a blocchi di k partite, se ogni blocco ha 2k squadre diverse."""
    for i in range(0, len(rr), k):
        if len(_squadre(rr[i:i + k])) != 2 * len(rr[i:i + k]):
            return None
    return [i // k + 1 for i in range(len(rr))]


def _a_coppie(rr: list[Mapping], k: int) -> Optional[list[int]]:
    """Andata e ritorno scritti a coppie: le coppie ordinate per la posizione del
    ritorno danno le giornate di andata (k coppie per giornata); i ritorni
    seguono nello stesso ordine."""
    viste: dict[frozenset, list[int]] = defaultdict(list)
    for i, r in enumerate(rr):
        viste[frozenset((r["squadra_casa"], r["squadra_trasferta"]))].append(i)
    if any(len(v) != 2 for v in viste.values()):
        return None
    coppie = sorted(viste.values(), key=lambda v: v[1])
    n_andata = len(coppie) // k
    out = [0] * len(rr)
    for j, (a, b) in enumerate(coppie):
        out[a], out[b] = j // k + 1, j // k + 1 + n_andata
    for g in set(out):
        if len(_squadre([rr[i] for i in range(len(rr)) if out[i] == g])) != 2 * k:
            return None
    return out


def giornate_girone(rr: list[Mapping], ordina: Optional[Callable] = None) -> list[tuple[Mapping, int]]:
    """(partita, giornata) per un girone, partite nell'ordine del DB."""
    k = len(_squadre(rr)) // 2
    g = _a_blocchi(rr, k) or _a_coppie(rr, k)
    if g is None and ordina is not None:
        rr = ordina(rr)
        g = _a_blocchi(rr, k)
    if g is None:
        raise ValueError(f"giornate non ricostruibili: {rr[0].get('stagione')} {rr[0].get('giornata')}")
    return list(zip(rr, g))


def _turno_fase(comp: str, giornata: str) -> int:
    if comp == K and giornata.startswith("Playoff Lega") and giornata.endswith("Finale"):
        return next(t for c, p, t in _FASI if c == K and "Final Four - Finale" in p)
    for c, prefissi, t in _FASI:
        if c == comp and any(giornata.startswith(p) for p in prefissi):
            return t
    raise ValueError(f"fase fuori dal calendario: {comp} / {giornata}")


def turni_stagione(righe: Iterable[Mapping], ordina: Optional[Callable] = None) -> list[tuple[int, Mapping]]:
    """(turno, partita) per tutte le partite di una stagione, nell'ordine del
    calendario. `righe` nell'ordine del DB (ordine, id); `ordina` riordina un
    girone a 4 di sola andata (main.ordina_gironi_a_giornate)."""
    gironi: dict[tuple, list] = defaultdict(list)
    out = []
    for r in righe:
        comp, g = str(r["Competizione"]), str(r["giornata"])
        fase = _fase_girone(comp, g)
        if fase == L:
            out.append((_GIRONI[(L, int(g.split()[1]))], r))
        elif fase is not None:
            gironi[(fase, g)].append(r)
        else:
            out.append((_turno_fase(comp, g), r))
    for (fase, _), rr in gironi.items():
        for r, n in giornate_girone(rr, ordina):
            out.append((_GIRONI[(fase, n)], r))
    return sorted(out, key=lambda x: x[0])


def doppie(turni: list[tuple[int, Mapping]]) -> list[tuple[int, str]]:
    """(turno, squadra) per ogni squadra che giocherebbe due volte nello stesso turno."""
    viste, out = set(), []
    for t, r in turni:
        for q in (r["squadra_casa"], r["squadra_trasferta"]):
            if (t, q) in viste:
                out.append((t, q))
            viste.add((t, q))
    return out
