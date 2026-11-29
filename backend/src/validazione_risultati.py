"""Controllo dei risultati scritti a mano, prima di salvarli.

Usa il parser della stima (src.simulazione.dati.parse_risultato), quindi un
risultato accettato qui è anche un risultato che la stima legge. In più i
controlli di contesto, dal nome della giornata:
- fase a punti e andate: niente supplementari né rigori;
- gara secca: con supplementari il 90' (se scritto) è pari; con i rigori il
  punteggio dopo i supplementari è pari; senza, serve un vincitore;
- ritorno (se l'andata ha un risultato): supplementari solo se l'aggregato al
  90' è pari; rigori solo se è pari anche dopo i supplementari; senza
  supplementari l'aggregato non può restare pari.
Un testo vuoto è sempre valido (slot di calendario, o risultato cancellato).

Avviso (non blocca): dalla stagione 15, partita ai rigori senza il 90'
scritto, cioè una nuova partita censurata.
"""
from __future__ import annotations

import re
from typing import Optional

from src.simulazione.dati import RisultatoNonValido, fase_a_punti, parse_risultato

PRIMA_STAGIONE_90_OBBLIGATORIO = 15


def _pari(p) -> bool:
    return p[0] == p[1]


def errori(testo: str, giornata: str, andata: Optional[str] = None) -> list[str]:
    """Motivi per cui `testo` non va salvato per una partita di `giornata`
    (lista vuota se va bene). `andata`: risultato dell'andata, per un ritorno,
    dal punto di vista di chi all'andata giocava in casa (cioè della squadra
    in trasferta al ritorno)."""
    testo = str(testo or "").strip()
    if not testo:
        return []
    try:
        r = parse_risultato(testo)
    except RisultatoNonValido as e:
        return [str(e)]
    supplementari = r.novanta_scritto is not None or r.rigori is not None
    out = []
    if fase_a_punti(giornata) or "Andata" in giornata:
        if supplementari:
            out.append(f"{giornata}: niente supplementari né rigori in una fase a punti o in un'andata ({testo!r})")
        return out
    if "Ritorno" in giornata:
        if not andata or not re.match(r"^\d+-\d+", str(andata).strip()):
            return out                                    # andata non ancora scritta: si controlla dopo
        try:
            u, v = parse_risultato(str(andata).strip()).finale  # u: gol di chi ora gioca in trasferta
        except RisultatoNonValido:
            return out
        a, b = r.finale
        if r.novanta_scritto is not None and (r.novanta_scritto[0] + v) != (r.novanta_scritto[1] + u):
            out.append(f"{giornata}: supplementari con l'aggregato al 90' non pari ({andata} all'andata, {testo!r})")
        if r.rigori is not None and (a + v) != (b + u):
            out.append(f"{giornata}: rigori con l'aggregato non pari dopo i supplementari ({andata}, {testo!r})")
        if r.rigori is None and (a + v) == (b + u):
            out.append(f"{giornata}: aggregato in parità senza rigori ({andata} all'andata, {testo!r})")
        return out
    # gara secca
    if r.novanta_scritto is not None and not _pari(r.novanta_scritto):
        out.append(f"{giornata}: supplementari in una gara secca con il 90' non pari ({testo!r})")
    if r.rigori is not None and not _pari(r.finale):
        out.append(f"{giornata}: rigori con il punteggio dopo i supplementari non pari ({testo!r})")
    if r.rigori is None and _pari(r.finale):
        out.append(f"{giornata}: gara secca in parità senza rigori ({testo!r})")
    return out


def avvisi(testo: str, giornata: str, stagione: int) -> list[str]:
    testo = str(testo or "").strip()
    if not testo or stagione < PRIMA_STAGIONE_90_OBBLIGATORIO:
        return []
    try:
        r = parse_risultato(testo)
    except RisultatoNonValido:
        return []
    if r.rigori is not None and r.novanta_scritto is None:
        return [f"{giornata}: partita ai rigori senza il 90' scritto; dalla stagione {PRIMA_STAGIONE_90_OBBLIGATORIO} "
                f"si scrive sempre, con la notazione x-y [z-w] (a-b)"]
    return []
