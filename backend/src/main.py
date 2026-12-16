"""
FastAPI entry point.
"""
import copy
import json
import math
import random
import re
import tempfile
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Optional

import pandas as pd
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from src import estrattore, sorteggio, validazione_risultati
from src.nomi_pubblici import mappa as _mappa_nomi_pubblici
from src.db import (
    leggi_partite,
    salva_partite,
    stagioni_presenti,
    sostituisci_partite_competizione,
    aggiorna_risultato,
    info_partite,
    elimina_partite_competizione,
    partite_giornata,
    sostituisci_squadra_partita,
    template_recenti,
    registra_template,
    OrigineNonDichiarata,
    _dichiara_origine,
)


# Mappa Competizione → giornata che identifica la finale (per determinare
# la vincitrice della competizione di una stagione).
COMPETIZIONE_FINALI = {
    "galactic league":          "Finale League",
    "galactic cup":             "Finale Cup",
    "Kings League":             "Final Four - Finale",
    "galactic champions cup":   "Fase 3 - Finale",
    "intergalactic supercup":   "Finale SuperCup",
    "galactic silver cup":      "Galactic Silver Cup - Finale",
    "cup of 8":                 "Finale Cup of 8",
    "cup of 10":                "Finale Cup of 10",
}

# ── Cascata di invalidazione: SuperCup e Cup of 10 dipendono dai risultati
# delle 4 coppe principali (per stabilire chi vi partecipa/qualifica), dalla
# Galactic Silver Cup (dalla stagione 15: i suoi punti entrano nel ranking con
# cui si scelgono i sostituti della SuperCup e il tabellone della Cup of 10) e dal
# risultato della SuperCup stessa (per la Cup of 10). Se l'utente corregge un
# risultato "decisivo" (cioè una partita di una fase a eliminazione diretta,
# non una semplice partita di girone/fase a punti), le competizioni che ne
# dipendono non sono più coerenti con i dati e vanno azzerate, per essere
# rigenerate manualmente dall'utente.
#
# Giornate "decisive" = quelle che determinano un passaggio del turno (knock-out).
# Le giornate di sola fase a gironi/punti (Giornate 1-8 League, gironi Kings
# League, Fase 1/2 Champions Cup) NON sono incluse: contribuiscono a una
# classifica cumulata ma nessuna singola partita "decide" un passaggio diretto.
GIORNATE_DECISIVE_PRINCIPALI = {
    "galactic league": {
        "Play Off - Andata", "Play Off - Ritorno",
        "Ottavi League - Andata", "Ottavi League - Ritorno",
        "Quarti League - Andata", "Quarti League - Ritorno",
        "Semifinale League - Andata", "Semifinale League - Ritorno",
        "Finale League",
    },
    "galactic cup": {
        "Turno 1", "Turno 2", "Ottavi di Finale",
        "Quarti di Finale - Andata", "Quarti di Finale - Ritorno",
        "Semifinale - Andata", "Semifinale - Ritorno",
        "Finale Cup",
    },
    "Kings League": {
        "Playoff Lega B - Semifinali", "Playoff Lega B - Finale",
        "Playout Lega A - Finali", "Playout Lega B - Finali",
        "Playoff/Playout B-C - Turno 1", "Playoff/Playout B-C - Turno 2",
        "Playoff/Playout A-B - Turno 1", "Playoff/Playout A-B - Turno 2",
        "Final Four - Semifinali", "Final Four - Finale",
    },
    "galactic champions cup": {
        "Fase 3 - Ottavi di Finale", "Fase 3 - Quarti di Finale",
        "Fase 3 - Semifinale", "Fase 3 - Finale",
    },
    # Non dà il posto in SuperCup, ma i suoi punti decidono i sostituti.
    "galactic silver cup": {
        "Galactic Silver Cup - Ottavi di Finale", "Galactic Silver Cup - Quarti di Finale",
        "Galactic Silver Cup - Semifinale", "Galactic Silver Cup - Finale",
    },
}

# La SuperCup è interamente "decisiva" (sempre knockout): qualunque modifica
# a un suo risultato invalida la Cup of 10 (che dipende dal ranking
# qualificazione, costruito anche sull'esito della SuperCup).
COMPETIZIONI_CASCATA = set(GIORNATE_DECISIVE_PRINCIPALI.keys())


# ── Propagazione automatica del vincitore nei bracket a tabellone fisso ─────
# Per i turni in cui l'abbinamento del turno SUCCESSIVO è una funzione fissa
# e nota dell'`ordine` (non dipende da un sorteggio casuale non recuperabile),
# se cambia il vincitore di una sfida del turno N, sostituiamo la vecchia
# squadra con la nuova nel turno N+1 (stesso slot), azzerando il punteggio di
# quella sfida lì - e ripetiamo a cascata nei turni successivi.
#
# Ogni voce: (giornata_o_coppia, tipo) dove tipo è "single" (gara secca) o
# "legs" (andata/ritorno, sfida indicizzata per `ordine`). La funzione che
# combina l'ordine del turno N nel turno N+1 è SEMPRE k -> k // 2 per le
# voci elencate qui (i casi con sorteggio/abbinamento variabile - es. Playoff
# League, Turno 1/2 Cup, gironi e playoff/playout Kings League - sono
# volutamente esclusi: non c'è un seed salvato da cui ricostruire
# l'abbinamento, quindi l'utente li gestisce a mano).
BRACKET_CASCATA = {
    "galactic league": [
        (("Ottavi League - Andata", "Ottavi League - Ritorno"), "legs"),
        (("Quarti League - Andata", "Quarti League - Ritorno"), "legs"),
        (("Semifinale League - Andata", "Semifinale League - Ritorno"), "legs"),
        ("Finale League", "single"),
    ],
    "galactic cup": [
        ("Ottavi di Finale", "single"),
        (("Quarti di Finale - Andata", "Quarti di Finale - Ritorno"), "legs"),
        (("Semifinale - Andata", "Semifinale - Ritorno"), "legs"),
        ("Finale Cup", "single"),
    ],
    "galactic champions cup": [
        ("Fase 3 - Ottavi di Finale", "single"),
        ("Fase 3 - Quarti di Finale", "single"),
        ("Fase 3 - Semifinale", "single"),
        ("Fase 3 - Finale", "single"),
    ],
    "Kings League": [
        ("Final Four - Semifinali", "single"),
        ("Final Four - Finale", "single"),
    ],
    "galactic silver cup": [
        ("Galactic Silver Cup - Ottavi di Finale", "single"),
        ("Galactic Silver Cup - Quarti di Finale", "single"),
        ("Galactic Silver Cup - Semifinale", "single"),
        ("Galactic Silver Cup - Finale", "single"),
    ],
    "intergalactic supercup": [
        ("Semifinale SuperCup", "single"),
        ("Finale SuperCup", "single"),
    ],
    # Cup of 10: gli ottavi entrano nei quarti con uno schema che non è k -> k // 2
    # e che è diverso fra le stagioni importate dall'Excel e quelle generate;
    # per questo la propagazione è per squadra (vedi PROPAGA_PER_SQUADRA).
    "cup of 10": [
        ("Ottavi Cup of 10", "single"),
        ("Quarti Cup of 10", "single"),
        ("Semifinale Cup of 10", "single"),
        ("Finale Cup of 10", "single"),
    ],
}

# Competizioni in cui il vincitore nuovo prende il posto del perdente nella
# partita del turno successivo in cui il perdente compare (ex vincitore già
# propagato), qualunque sia lo slot. Vale solo per turni a gara secca.
PROPAGA_PER_SQUADRA = {"cup of 10"}


def _winner_of_match(row) -> Optional[str]:
    """Vincitore di un singolo match (gestisce rigori)."""
    ris = str(row["risultato"]).strip()
    m = re.match(r"^(\d+)-(\d+)", ris)
    if not m:
        return None
    gc, gt = int(m.group(1)), int(m.group(2))
    if "(" in ris:
        mp = re.search(r"\((\d+)-(\d+)\)", ris)
        if mp:
            a, b = int(mp.group(1)), int(mp.group(2))
            return row["squadra_casa"] if a > b else row["squadra_trasferta"]
    if gc > gt:
        return row["squadra_casa"]
    if gc < gt:
        return row["squadra_trasferta"]
    return None

app = FastAPI(title="Galactic Tournaments API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Nomi pubblici (solo presentazione) ────────────────────────────────────────
# L'interfaccia manda `X-Nomi: pubblici` a ogni richiesta: le risposte JSON le
# arrivano con il nome pubblico delle squadre (src/nomi-pubblici.json), in
# valori e chiavi. Il DB e tutto il resto lavorano con i nomi interni: la
# traduzione avviene qui, dopo l'endpoint. Mai sui backup (/api/export/*), che si
# reimportano. Nei pochi punti in cui l'interfaccia rimanda un nome di squadra
# (drill-down e testa a testa) l'endpoint lo riporta al nome interno. Le
# competizioni l'interfaccia le traduce da sé, solo a schermo: le loro chiavi
# ("Kings League") restano interne anche nel frontend. Fanno eccezione i messaggi
# di errore (`detail` con stato >= 400): sono solo testo, e lì si traducono anche
# le competizioni, così ogni pagina li mostra già con il nome pubblico.
INTESTAZIONE_NOMI = "x-nomi"
ESCLUSI_DAI_NOMI_PUBBLICI = ("/api/export/", "/api/nomi-pubblici")


def _squadre_pubbliche(x):
    nomi = _mappa_nomi_pubblici()
    if not nomi.squadre:
        return x
    trova = re.compile(r"(?<!\w)(" + "|".join(re.escape(k) for k in sorted(nomi.squadre, key=len, reverse=True)) + r")(?!\w)")

    def tr(v):
        if isinstance(v, str):
            return trova.sub(lambda m: nomi.squadre[m.group(1)], v)
        if isinstance(v, dict):
            return {tr(k): tr(w) for k, w in v.items()}
        if isinstance(v, list):
            return [tr(w) for w in v]
        return v
    return tr(x)


def _competizioni_pubbliche(x):
    """Nomi di competizione nei messaggi di errore ("Serve la Kings League completa
    ..."): solo testo da mostrare, quindi si traducono anche le competizioni,
    come fa `testo()` nell'interfaccia. Prima le etichette lunghe ("Galactic
    Kings League"), poi i nomi; le sigle mai dentro un testo. Sempre per parola
    intera."""
    nomi = _mappa_nomi_pubblici()
    voci = {**nomi.competizioni, **nomi.etichette_interfaccia}
    voci = {k: v for k, v in voci.items() if len(k) > 3}
    if not voci:
        return x
    trova = re.compile(r"(?<!\w)(" + "|".join(re.escape(k) for k in sorted(voci, key=len, reverse=True)) + r")(?!\w)")

    def tr(v):
        if isinstance(v, str):
            return trova.sub(lambda m: voci[m.group(1)], v)
        if isinstance(v, dict):
            return {k: tr(w) for k, w in v.items()}
        if isinstance(v, list):
            return [tr(w) for w in v]
        return v
    return tr(x)


@app.middleware("http")
async def _nomi_pubblici_in_uscita(request, call_next):
    risposta = await call_next(request)
    if (request.headers.get(INTESTAZIONE_NOMI) != "pubblici"
            or request.url.path.startswith(ESCLUSI_DAI_NOMI_PUBBLICI)
            or not risposta.headers.get("content-type", "").startswith("application/json")):
        return risposta
    corpo = b"".join([pezzo async for pezzo in risposta.body_iterator])
    dati = _squadre_pubbliche(json.loads(corpo))
    if risposta.status_code >= 400 and isinstance(dati, dict) and "detail" in dati:
        dati["detail"] = _competizioni_pubbliche(dati["detail"])       # errori: solo testo da mostrare
    testo = json.dumps(dati, ensure_ascii=False, allow_nan=False,
                       separators=(",", ":"))
    intestazioni = {k: v for k, v in risposta.headers.items() if k.lower() != "content-length"}
    return Response(content=testo.encode("utf-8"), status_code=risposta.status_code, headers=intestazioni,
                    media_type="application/json")


@app.get("/api/nomi-pubblici")
def get_nomi_pubblici():
    """I nomi pubblici, per l'interfaccia (sola lettura). Solo i nomi pubblici:
    nessun nome interno di squadra arriva al browser. Le chiavi di competizione
    ("Kings League") e le etichette sono le chiavi tecniche che il frontend usa
    già nel suo codice; non si mostrano mai."""
    from src.squadre import RegistroSquadre
    m = _mappa_nomi_pubblici()
    (progetto,) = m.progetto.values()
    return {
        "progetto": progetto,
        "squadre": sorted(m.squadra(s.nome) for s in RegistroSquadre.da_file()),
        "competizioni": dict(m.competizioni),
        "etichette_interfaccia": dict(m.etichette_interfaccia),
    }


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/stagioni")
def get_stagioni():
    """Stagioni già caricate nel DB."""
    return {"stagioni": stagioni_presenti()}


def _stagione_da_filename(filename: str) -> int | None:
    """Estrae il numero stagione da 'Stagione X.xlsm' o simili."""
    m = re.search(r"stagione\s*(\d+)", filename, re.IGNORECASE)
    return int(m.group(1)) if m else None


@app.post("/api/upload")
async def upload(
    file: UploadFile = File(...),
    stagione: int | None = Form(None),
):
    """
    Riceve un file Excel di stagione, lo processa con estrai_partite_giornate,
    salva su DB con la colonna stagione e ritorna un riepilogo.

    Se `stagione` non viene passata, la deduce dal nome file.
    """
    if not file.filename:
        raise HTTPException(400, "File senza nome")

    # Stagione: usa quella passata, altrimenti deduci dal nome file
    if stagione is None:
        stagione = _stagione_da_filename(file.filename)
    if stagione is None:
        raise HTTPException(
            400,
            "Stagione non specificata e non deducibile dal nome file "
            "(atteso 'Stagione X.xlsm')",
        )

    # Salva il file su disco temporaneo (pandas/openpyxl richiedono un path)
    suffix = Path(file.filename).suffix or ".xlsm"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    try:
        df_partite = estrattore.estrai_partite_giornate(tmp_path)
    except Exception as e:
        raise HTTPException(500, f"Errore durante l'estrazione: {e}")
    finally:
        Path(tmp_path).unlink(missing_ok=True)

    if df_partite is None or len(df_partite) == 0:
        raise HTTPException(500, "Nessuna partita estratta dal file")

    # Riepilogo per Competizione (prima del salvataggio)
    riepilogo = (
        df_partite.groupby("Competizione", observed=True)
        .size()
        .to_dict()
    )

    # Salva su DB: il file Excel di stagione è scritto a mano
    inserite = salva_partite(df_partite, stagione, origine="manuale")

    return {
        "stagione": stagione,
        "filename": file.filename,
        "partite_totali": int(inserite),
        "partite_per_competizione": {k: int(v) for k, v in riepilogo.items()},
    }


# ── Generazione stagione (sorteggio) ────────────────────────────────────────
LEAGUE_GIORNATE = [f"Giornata {i}" for i in range(1, 9)]


class GeneraLeagueRequest(BaseModel):
    stagione: Optional[int] = None
    seed: Optional[int] = None  # opzionale, per generazioni riproducibili (test)


@app.post("/api/genera/league-phase")
def genera_league_phase(req: GeneraLeagueRequest):
    """
    Genera (sorteggia) la fase a gironi della Galactic League di una stagione:
    4 fasce da 9 dal ranking cumulato della stagione PRECEDENTE, un template tra
    i 40 (evitando quelli delle ultime 5 stagioni), posizioni rimescolate a caso.
    Scrive le 144 partite con risultato vuoto. Idempotente: rigenerando si
    sostituiscono solo le Giornate 1-8 della Galactic League.
    """
    presenti = stagioni_presenti()
    stagione = req.stagione if req.stagione is not None else (
        max(presenti) + 1 if presenti else 1
    )
    if stagione < 2:
        raise HTTPException(
            400,
            "La generazione richiede il ranking cumulato della stagione precedente "
            "(disponibile dalla stagione 2 in poi).",
        )

    cum = get_ranking_cumulato(stagione - 1)
    squadre = [r["SQUADRA"] for r in cum.get("ranking", [])]
    if len(squadre) != sorteggio.NUM_SQUADRE:
        raise HTTPException(
            409,
            f"Il ranking cumulato della stagione {stagione - 1} ha {len(squadre)} "
            f"squadre, ne servono {sorteggio.NUM_SQUADRE}. Importa/controlla le "
            f"stagioni precedenti.",
        )

    rng = random.Random(req.seed)  # seed None → casuale di sistema
    recenti = template_recenti(sorteggio.RECENT_WINDOW)
    template_idx = sorteggio.scegli_template(recenti, rng)
    fasce = sorteggio.build_fasce(squadre)
    righe = sorteggio.calendario_da_template(fasce, template_idx, rng)

    inserite = sostituisci_partite_competizione(
        righe, stagione, "galactic league", LEAGUE_GIORNATE
    )
    registra_template(stagione, template_idx)

    return {
        "stagione": stagione,
        "template": template_idx,
        "partite_inserite": inserite,
        "fasce": fasce,
    }


class RisultatoUpdate(BaseModel):
    id: int
    risultato: str


class RisultatiBatch(BaseModel):
    risultati: list[RisultatoUpdate]


def _step_index_giornata(competizione: str, giornata: str) -> Optional[int]:
    """Indice del turno (in BRACKET_CASCATA[competizione]) a cui appartiene
    `giornata`, oppure None se la competizione/giornata non è nella mappa."""
    steps = BRACKET_CASCATA.get(competizione)
    if not steps:
        return None
    for i, (g, _) in enumerate(steps):
        giornate_step = (g,) if isinstance(g, str) else g
        if giornata in giornate_step:
            return i
    return None


def _vincitori_step(stagione: int, competizione: str, step_idx: int) -> dict[int, Optional[str]]:
    """Vincitore per `ordine` del turno indicato (gestisce sia gara secca sia
    andata/ritorno)."""
    giornata, tipo = BRACKET_CASCATA[competizione][step_idx]
    if tipo == "single":
        out = {}
        for row in partite_giornata(stagione, competizione, giornata):
            out[int(row["ordine"])] = _winner_of_match(row)
        return out
    # legs: aggrego andata/ritorno per ordine
    g_and, g_rit = giornata
    andate = {int(r["ordine"]): r for r in partite_giornata(stagione, competizione, g_and)}
    ritorni = {int(r["ordine"]): r for r in partite_giornata(stagione, competizione, g_rit)}
    out = {}
    for k, a in andate.items():
        r = ritorni.get(k)
        out[k] = _aggregato_vincitore(a, r) if r else None
    return out


def _squadre_step(stagione: int, competizione: str, step_idx: int) -> dict[int, dict]:
    """Per ogni `ordine` del turno, le righe-partita coinvolte (1 per 'single',
    2 - andata/ritorno - per 'legs'), indicizzate per ordine."""
    giornata, tipo = BRACKET_CASCATA[competizione][step_idx]
    if tipo == "single":
        out = {}
        for row in partite_giornata(stagione, competizione, giornata):
            out[int(row["ordine"])] = {"single": row}
        return out
    g_and, g_rit = giornata
    out: dict[int, dict] = {}
    for row in partite_giornata(stagione, competizione, g_and):
        out.setdefault(int(row["ordine"]), {})["andata"] = row
    for row in partite_giornata(stagione, competizione, g_rit):
        out.setdefault(int(row["ordine"]), {})["ritorno"] = row
    return out


def _propaga_bracket(stagione: int, competizione: str, giornata_modificata: str) -> list[str]:
    """Se `giornata_modificata` appartiene a un turno con propagazione
    automatica nota (vedi BRACKET_CASCATA), confronta il vincitore di ogni
    sfida del turno con la squadra attualmente presente nello slot
    corrispondente del turno successivo: se sono diversi, sostituisce (e
    azzera SOLO il punteggio della/e partita/e coinvolta/e nel turno
    successivo). Ripete a cascata sui turni seguenti.

    Ritorna la lista delle giornate effettivamente toccate dalla
    propagazione (utile per includerle nella valutazione della cascata di
    invalidazione SuperCup/Cup of 10).
    """
    step_idx = _step_index_giornata(competizione, giornata_modificata)
    if step_idx is None:
        return []

    steps = BRACKET_CASCATA[competizione]
    toccate: list[str] = []

    while step_idx + 1 < len(steps):
        if competizione in PROPAGA_PER_SQUADRA:
            next_giornata = steps[step_idx + 1][0]
            successive = partite_giornata(stagione, competizione, next_giornata)
            cambiato_qualcosa = False
            for row in partite_giornata(stagione, competizione, steps[step_idx][0]):
                vincitore = _winner_of_match(row)
                if vincitore is None:
                    continue
                perdente = row["squadra_trasferta"] if vincitore == row["squadra_casa"] else row["squadra_casa"]
                for nxt in successive:
                    squadre = (nxt["squadra_casa"], nxt["squadra_trasferta"])
                    if perdente in squadre and vincitore not in squadre:
                        if sostituisci_squadra_partita(nxt["id"], perdente, vincitore):
                            cambiato_qualcosa = True
                            if next_giornata not in toccate:
                                toccate.append(next_giornata)
            if not cambiato_qualcosa:
                break
            step_idx += 1
            continue

        vincitori = _vincitori_step(stagione, competizione, step_idx)
        next_giornata, next_tipo = steps[step_idx + 1]
        next_squadre = _squadre_step(stagione, competizione, step_idx + 1)

        cambiato_qualcosa = False
        for k, vincitore in vincitori.items():
            if vincitore is None:
                continue  # sfida ancora non decisa: niente da propagare per questo slot
            next_k = k // 2
            slot = next_squadre.get(next_k)
            if not slot:
                continue  # il turno successivo non è ancora stato generato

            if next_tipo == "single":
                row = slot.get("single")
                if row is None:
                    continue
                lato_casa = (k % 2 == 0)  # convenzione: slot pari -> casa, dispari -> trasferta
                attuale = row["squadra_casa"] if lato_casa else row["squadra_trasferta"]
                if attuale and attuale != vincitore:
                    if sostituisci_squadra_partita(row["id"], attuale, vincitore):
                        cambiato_qualcosa = True
                        g = next_giornata if isinstance(next_giornata, str) else next_giornata[0]
                        if g not in toccate:
                            toccate.append(g)
            else:
                # legs: il vincitore del turno precedente entra come "lato k%2"
                # sia in andata sia in ritorno (stessa coppia, ruoli invertiti).
                lato_casa = (k % 2 == 0)
                for leg_key, g_leg in (("andata", next_giornata[0]), ("ritorno", next_giornata[1])):
                    row = slot.get(leg_key)
                    if row is None:
                        continue
                    # In ritorno i ruoli casa/trasferta sono invertiti rispetto all'andata.
                    casa_e_il_lato = lato_casa if leg_key == "andata" else (not lato_casa)
                    attuale = row["squadra_casa"] if casa_e_il_lato else row["squadra_trasferta"]
                    if attuale and attuale != vincitore:
                        if sostituisci_squadra_partita(row["id"], attuale, vincitore):
                            cambiato_qualcosa = True
                            if g_leg not in toccate:
                                toccate.append(g_leg)

        if not cambiato_qualcosa:
            break
        step_idx += 1

    return toccate


def _controlla_sfide_andata_ritorno(info: dict, nuovi: dict) -> None:
    """409 se, con i risultati `nuovi` (id → testo), una sfida andata/ritorno
    toccata ha l'aggregato in parità e il ritorno senza rigori."""
    viste = set()
    for pid, meta in info.items():
        g = meta["giornata"]
        if "Andata" not in g and "Ritorno" not in g:
            continue
        g_and, g_rit = g.replace("Ritorno", "Andata"), g.replace("Andata", "Ritorno")
        chiave = (meta["stagione"], meta["Competizione"], g_and)
        if chiave in viste:
            continue
        viste.add(chiave)
        andate = partite_giornata(meta["stagione"], meta["Competizione"], g_and)
        ritorni = partite_giornata(meta["stagione"], meta["Competizione"], g_rit)
        for a in andate:
            for r in ritorni:
                if (r["squadra_casa"], r["squadra_trasferta"]) != (a["squadra_trasferta"], a["squadra_casa"]):
                    continue
                if a["id"] not in nuovi and r["id"] not in nuovi:
                    continue
                a2 = {**a, "risultato": nuovi.get(a["id"], a["risultato"])}
                r2 = {**r, "risultato": nuovi.get(r["id"], r["risultato"])}
                try:
                    _aggregato_vincitore(a2, r2)
                except RitornoInParita as e:
                    raise HTTPException(409, f"{str(e)[0].upper()}{str(e)[1:]}. Nessun risultato è stato "
                                             "salvato: scrivi i supplementari (e i rigori se l'aggregato resta "
                                             "pari) nel ritorno.") from e


def _andata_di(stagione, competizione, giornata, casa, trasf, nuovi_per_chiave: dict) -> Optional[str]:
    """Risultato dell'andata di un ritorno: quello in arrivo nello stesso blocco, altrimenti quello salvato."""
    g_and = giornata.replace("Ritorno", "Andata")
    chiave = (stagione, competizione, g_and, trasf, casa)
    if chiave in nuovi_per_chiave:
        return nuovi_per_chiave[chiave]
    for a in partite_giornata(stagione, competizione, g_and):
        if (a["squadra_casa"], a["squadra_trasferta"]) == (trasf, casa):
            return a["risultato"]
    return None


def _valida_inserimenti(info: dict, nuovi: dict) -> list[str]:
    """409 con i motivi se un risultato non è leggibile o non è coerente con il
    turno (validazione_risultati); niente viene salvato. Ritorna gli avvisi."""
    per_chiave = {(m["stagione"], m["Competizione"], m["giornata"], m["squadra_casa"], m["squadra_trasferta"]):
                  nuovi[pid] for pid, m in info.items() if pid in nuovi}
    errori, avvisi = [], []
    for pid, testo in nuovi.items():
        m = info.get(pid)
        if m is None:
            continue
        andata = (_andata_di(m["stagione"], m["Competizione"], m["giornata"], m["squadra_casa"],
                             m["squadra_trasferta"], per_chiave) if "Ritorno" in m["giornata"] else None)
        quale = f"{m['squadra_casa']}-{m['squadra_trasferta']}"
        errori += [f"{quale}, {e}" for e in validazione_risultati.errori(testo, m["giornata"], andata)]
        avvisi += [f"{quale}, {a}" for a in validazione_risultati.avvisi(testo, m["giornata"], int(m["stagione"]))]
    if errori:
        raise HTTPException(409, {"messaggio": "Risultati non validi: nessun risultato è stato salvato.",
                                  "errori": errori})
    return avvisi


class TurniDaRivedere(Exception):
    """Con i risultati nuovi cambia chi passa un turno che ha già risultati
    scritti a mano."""
    def __init__(self, turni: list[dict]):
        super().__init__(f"{len(turni)} turni da rivedere con risultati scritti a mano")
        self.turni = turni


def _riga_turno(t: dict) -> str:
    return (f"S{t['stagione']} · {t['competizione']} · {', '.join(t['giornate'])}: "
            f"entrano {', '.join(t['entrano']) or 'nessuna'}; escono {', '.join(t['escono']) or 'nessuna'}")


def _salvate(righe_prima: dict, nuovi: dict) -> list[str]:
    return [_riga_partita({"stagione": r["stagione"], "competizione": r["Competizione"], "giornata": r["giornata"],
                           "casa": r["squadra_casa"], "trasferta": r["squadra_trasferta"],
                           "risultato": r["risultato"] or ""}) + f" → {nuovi[i] or '(cancellato)'}"
            for i, r in righe_prima.items() if (r["risultato"] or "") != (nuovi[i] or "")]


def _dettaglio_turni_da_rivedere(righe_prima: dict, nuovi: dict, turni: list[dict]) -> dict:
    salvate = _salvate(righe_prima, nuovi)
    scritte = [p for t in turni for p in t["scritte_a_mano"]]
    return {
        "messaggio": (f"Nessun risultato è stato salvato: con questi risultati cambia chi passa il turno in "
                      f"{len(turni)} turni che hanno già {len(scritte)} risultati scritti a mano. Per procedere "
                      f"cancella prima quei risultati (anche nello stesso salvataggio) e salva di nuovo; poi "
                      f"rigenera il turno dalla pagina della coppa."),
        "errori": ([f"Salvata: {x}" for x in salvate] + [f"Turno: {_riga_turno(t)}" for t in turni]
                   + [f"Scritta a mano: {_riga_partita(p)}" for p in scritte]),
        "salvate": salvate,
        "turni": turni,
    }


def _riga_partita(p: dict) -> str:
    return (f"S{p['stagione']} · {p['competizione']} · {p['giornata']}: "
            f"{p['casa']}-{p['trasferta']} {p['risultato'] or '(senza risultato)'}")


def _dettaglio_manuali_toccate(righe_prima: dict, nuovi: dict, toccate: list[dict]) -> dict:
    """Il 409 di un salvataggio a mano che toccherebbe partite scritte a mano:
    le partite salvate che lo causano (quelle il cui risultato cambia), le
    partite toccate con l'effetto, e che cosa fare."""
    salvate = _salvate(righe_prima, nuovi)
    return {
        "messaggio": (f"Nessun risultato è stato salvato: il salvataggio cambierebbe o cancellerebbe "
                      f"{len(toccate)} partite scritte a mano. Per procedere cancella prima i loro risultati "
                      f"(anche nello stesso salvataggio) e salva di nuovo."),
        "errori": ([f"Salvata: {x}" for x in salvate]
                   + [f"Toccata: {_riga_partita(p)} → {p['effetto']}" for p in toccate]),
        "salvate": salvate,
        "partite": toccate,
    }


def _salva_e_propaga(batch: RisultatiBatch, info_prima: dict) -> dict:
    """Scrive i risultati, propaga i vincitori e cancella a catena quello che
    ne dipende. Solo dentro dbm.correzione_manuale (una transazione)."""
    aggiornate = 0
    for u in batch.risultati:
        if aggiorna_risultato(u.id, u.risultato):
            aggiornate += 1

    # Propagazione automatica nei bracket a tabellone fisso.
    giornate_toccate_extra = []  # (stagione, competizione, giornata)
    for u in batch.risultati:
        meta = info_prima.get(u.id)
        if not meta:
            continue
        comp = meta["Competizione"]
        giornata = meta["giornata"]
        stagione = meta["stagione"]
        toccate = _propaga_bracket(stagione, comp, giornata)
        for g in toccate:
            giornate_toccate_extra.append({"Competizione": comp, "giornata": g, "stagione": stagione})

    # Determina, per ogni stagione coinvolta, se serve invalidare a cascata
    # (includendo sia le modifiche originali sia quelle propagate).
    stagioni_da_invalidare_tutto = set()   # → azzera supercup + cup of 10
    stagioni_da_invalidare_cup10 = set()   # → azzera solo cup of 10
    da_valutare = list(info_prima.values()) + giornate_toccate_extra

    # Galactic Silver Cup (dalla stagione 15): i gironi vengono dalla Fase 1
    # della Champions, gli ottavi dalla Fase 2 e dai gironi della Silver. Se le
    # classifiche non corrispondono più a ciò che è stato generato, quei turni
    # (e i successivi) si cancellano, e con loro SuperCup e Cup of 10.
    silver_azzerata = []
    for stagione in sorted({m["stagione"] for m in info_prima.values()
                            if (m["Competizione"] == "galactic champions cup"
                                and (m["giornata"] in CHAMPIONS_FASE1_GIORNATE
                                     or m["giornata"] in CHAMPIONS_FASE2_GIORNATE))
                            or (m["Competizione"] == SILVER and m["giornata"] in estrattore.SILVER_GIRONI)}):
        da = _coerenza_silver(stagione)
        if da:
            silver_azzerata.append({"stagione": stagione, "competizioni_azzerate": [SILVER], "da": da})
            stagioni_da_invalidare_tutto.add(stagione)
    for meta in da_valutare:
        comp = meta["Competizione"]
        giornata = meta["giornata"]
        stagione = meta["stagione"]
        if comp in COMPETIZIONI_CASCATA and giornata in GIORNATE_DECISIVE_PRINCIPALI[comp]:
            stagioni_da_invalidare_tutto.add(stagione)
        elif comp == "intergalactic supercup":
            stagioni_da_invalidare_cup10.add(stagione)

    invalidato = list(silver_azzerata)
    for stagione in stagioni_da_invalidare_tutto:
        n1 = elimina_partite_competizione(stagione, "intergalactic supercup")
        n2 = elimina_partite_competizione(stagione, "cup of 10")
        if n1 or n2:
            invalidato.append({
                "stagione": stagione,
                "competizioni_azzerate": ["intergalactic supercup", "cup of 10"],
            })
    # Evita di azzerare due volte la Cup of 10 per stagioni già coperte sopra.
    for stagione in stagioni_da_invalidare_cup10 - stagioni_da_invalidare_tutto:
        n = elimina_partite_competizione(stagione, "cup of 10")
        if n:
            invalidato.append({
                "stagione": stagione,
                "competizioni_azzerate": ["cup of 10"],
            })

    # Chi passa il turno: turni già generati che non corrispondono più ai
    # risultati. Con risultati scritti a mano dentro → si rifiuta tutto;
    # senza → si salva e si segnala (la coppa lo mostra finché non si rigenera).
    stagioni = sorted({int(m["stagione"]) for m in info_prima.values()})
    da_rivedere = []
    if stagioni:
        with _memo_cumulato(stagioni[0] - 1):
            for s in stagioni:
                toccate = {m["Competizione"] for m in info_prima.values() if int(m["stagione"]) == s}
                da_rivedere += turni_da_rivedere(s, toccate=toccate)
    bloccati = []
    for t in da_rivedere:
        scritte = [dbm._descrivi(r) for r in dbm.righe_partite(ids=t["ids"]) if dbm.scritta_a_mano(r)]
        if scritte:
            bloccati.append({**t, "scritte_a_mano": scritte})
    if bloccati:
        raise TurniDaRivedere(bloccati)

    return {"aggiornate": aggiornate, "invalidato": invalidato, "propagato": giornate_toccate_extra,
            "da_rivedere": da_rivedere}


@app.put("/api/partite/risultati")
def aggiorna_risultati(batch: RisultatiBatch):
    """Aggiorna in blocco il risultato di una o più partite (per id).

    Se una delle partite modificate appartiene a un turno con tabellone
    fisso (vedi BRACKET_CASCATA), propaga automaticamente il nuovo vincitore
    nei turni successivi della stessa competizione, sostituendo la squadra
    e azzerando il punteggio delle sfide toccate (a cascata).

    Se una delle partite modificate (originale o toccata dalla propagazione)
    è una giornata "decisiva" di una delle 4 coppe principali, oppure una
    partita della SuperCup, le competizioni che ne dipendono (SuperCup/Cup
    di 10, oppure solo Cup of 10) vengono azzerate per quella stagione: i
    dati non sarebbero più coerenti finché non vengono rigenerate
    manualmente.

    Tutto avviene in una transazione (dbm.correzione_manuale): se una di
    queste conseguenze cancellerebbe o cambierebbe una partita scritta a mano
    (origine manuale o simulata_corretta, con risultato), di qualunque
    stagione e fuori dalla richiesta, niente viene salvato e la risposta è 409
    con le partite salvate, quelle toccate e che cosa fare.
    """
    ids = [u.id for u in batch.risultati]
    info_prima = {r["id"]: r for r in info_partite(ids)}
    # Prima di scrivere: nessuna sfida andata/ritorno può restare in parità senza
    # rigori (la propagazione non saprebbe chi far passare). Si rifiuta tutto il
    # blocco, così non resta uno stato scritto a metà.
    nuovi = {u.id: u.risultato for u in batch.risultati}
    _controlla_sfide_andata_ritorno(info_prima, nuovi)
    avvisi = _valida_inserimenti(info_prima, nuovi)

    righe_prima = {r["id"]: r for r in dbm.righe_partite(ids=ids)}
    try:
        with dbm.correzione_manuale(nuovi):
            esito = _salva_e_propaga(batch, info_prima)
    except dbm.ManualiToccate as e:
        raise HTTPException(409, _dettaglio_manuali_toccate(righe_prima, nuovi, e.partite)) from e
    except TurniDaRivedere as e:
        raise HTTPException(409, _dettaglio_turni_da_rivedere(righe_prima, nuovi, e.turni)) from e
    return {**esito, "avvisi": avvisi}


# ── Export / Import (backup e trasferimento, in JSON) ───────────────────────
EXPORT_TIPO = "galactic-tournaments-export"


class ImportPartiteRequest(BaseModel):
    partite: list[dict]
    tipo: Optional[str] = None
    versione: Optional[int] = None
    stagioni: Optional[list] = None
    # Origine dei risultati per file senza la colonna `origine` (export precedenti
    # alla migration 006): va dichiarata, nessun valore predefinito (spec 10.15).
    origine: Optional[str] = None


def _export_payload(df) -> dict:
    if df.empty:
        return {"tipo": EXPORT_TIPO, "versione": 1, "stagioni": [], "partite": []}
    stagioni = sorted({int(s) for s in df["stagione"].unique()})
    df2 = df.drop(columns=["id"], errors="ignore")
    return {"tipo": EXPORT_TIPO, "versione": 1, "stagioni": stagioni, "partite": _df_to_records(df2)}


@app.get("/api/export/stagione/{stagione}")
def export_stagione(stagione: int):
    """Esporta in JSON tutte le partite di una stagione (backup / trasferimento)."""
    df = leggi_partite(stagione)
    if df.empty:
        raise HTTPException(404, f"Nessuna partita per la stagione {stagione}.")
    return _export_payload(df)


@app.get("/api/export/tutto")
def export_tutto():
    """Esporta in JSON tutte le partite di tutte le stagioni (backup completo)."""
    return _export_payload(leggi_partite(None))


@app.post("/api/import/partite")
def import_partite(payload: ImportPartiteRequest):
    """Importa partite da un file JSON esportato. Per ogni stagione presente nel
    file, sostituisce completamente le partite di quella stagione nel DB."""
    partite = payload.partite or []
    if not partite:
        raise HTTPException(400, "Nessuna partita da importare nel file.")
    per_stagione: dict = {}
    for r in partite:
        s = r.get("stagione")
        if s is None:
            continue
        per_stagione.setdefault(int(s), []).append(r)
    if not per_stagione:
        raise HTTPException(400, "Le partite del file non hanno il campo 'stagione'.")

    # Origine: dal file (export con la colonna) oppure dichiarata nella richiesta.
    # Mai un predefinito: simulare, esportare, ritoccare e reimportare non deve
    # far rientrare le partite simulate come manuali.
    con_origine = [("origine" in r and r["origine"] not in (None, "")) for r in partite]
    if not all(con_origine):
        if any(con_origine):
            raise HTTPException(400, "Alcune partite del file hanno l'origine e altre no.")
        if payload.origine is None:
            raise HTTPException(
                400, "Il file non indica l'origine dei risultati: dichiarare 'manuale', 'motore' "
                     "o 'simulata_corretta' (campo 'origine' della richiesta).")
    # Stesso controllo degli inserimenti a mano, prima di toccare il DB.
    errori = []
    chiavi = {(int(r["stagione"]), r.get("Competizione"), r.get("giornata"), r.get("squadra_casa"),
               r.get("squadra_trasferta")): r.get("risultato") for r in partite if r.get("stagione") is not None}
    for (s, comp, g, casa, trasf), testo in chiavi.items():
        g = str(g or "")
        andata = chiavi.get((s, comp, g.replace("Ritorno", "Andata"), trasf, casa)) if "Ritorno" in g else None
        errori += [f"stagione {s}, {comp}, {casa}-{trasf}, {e}"
                   for e in validazione_risultati.errori(testo, g, andata)]
    if errori:
        raise HTTPException(409, {"messaggio": "Il file contiene risultati non validi: niente è stato importato.",
                                  "errori": errori})
    df_per_stagione = {}
    for s, righe in per_stagione.items():
        df = pd.DataFrame(righe).drop(columns=["id", "stagione"], errors="ignore")
        try:
            df_per_stagione[s] = _dichiara_origine(df, None if all(con_origine) else payload.origine)
        except OrigineNonDichiarata as e:
            raise HTTPException(400, str(e))
    totale = 0
    for s, df in df_per_stagione.items():
        totale += salva_partite(df, s)  # cancella e reinserisce la stagione
    return {"stagioni": sorted(per_stagione.keys()), "partite_importate": totale}


# ── Fase a eliminazione Galactic League (generazione round-by-round) ─────────
# Il "ramo" del tabellone è codificato nel campo `ordine` di ogni partita
# (Ottavi A=0..H=7; Quarti 0..3; Semifinali 0..1; Finale 0), così ogni turno si
# ricostruisce dai vincitori del precedente. Schema confermato dall'utente.
LEAGUE_KO_ROUNDS = [
    ("playoff",    "Play Off",    ["Play Off - Andata", "Play Off - Ritorno"]),
    ("ottavi",     "Ottavi",      ["Ottavi League - Andata", "Ottavi League - Ritorno"]),
    ("quarti",     "Quarti",      ["Quarti League - Andata", "Quarti League - Ritorno"]),
    ("semifinali", "Semifinali",  ["Semifinale League - Andata", "Semifinale League - Ritorno"]),
    ("finale",     "Finale",      ["Finale League"]),
]


def _giornate_state(df, giornate: list[str]) -> dict:
    """Stato di un insieme di giornate: esiste (almeno una partita), completo
    (tutte con risultato parsabile), n (numero partite)."""
    if df.empty:
        return {"esiste": False, "completo": False, "n": 0}
    sub = df[df["giornata"].isin(giornate)]
    n = len(sub)
    if n == 0:
        return {"esiste": False, "completo": False, "n": 0}
    completo = all(re.match(r"^\d+-\d+", str(x).strip()) for x in sub["risultato"])
    return {"esiste": True, "completo": bool(completo), "n": n}


def _winners_by_ordine(df, andata_g: str, ritorno_g: str) -> dict:
    """Vincitore (aggregato andata/ritorno) di ogni sfida, indicizzato per il
    `ordine` (= ramo del tabellone). Lo usano i generatori del turno
    successivo: una sfida in parità senza rigori blocca la generazione con un
    409 esplicito invece di lasciar scegliere un vincitore."""
    andate = df[df["giornata"] == andata_g]
    ritorni = df[df["giornata"] == ritorno_g]
    out: dict = {}
    for _, a in andate.iterrows():
        k = int(a["ordine"])
        match = ritorni[ritorni["ordine"] == k]
        if match.empty:
            continue
        try:
            out[k] = _aggregato_vincitore(a, match.iloc[0])
        except RitornoInParita as e:
            raise HTTPException(409, f"{str(e)[0].upper()}{str(e)[1:]}. Correggi il ritorno (supplementari "
                                     "o rigori) prima di generare il turno successivo.") from e
    return out


def _riga_ko(giornata: str, casa: str, trasf: str, ordine: int, tipo: str,
             neutro: bool = False) -> dict:
    return {
        "giornata": giornata,
        "squadra_casa": casa,
        "risultato": "",
        "squadra_trasferta": trasf,
        "tipo": tipo,
        "ordine": ordine,
        "Competizione": "galactic league",
        "campo": "Neutro" if neutro else casa,
    }


def _coppia_andata_ritorno(rows: list, g_and: str, g_rit: str, ordine: int,
                           casa_andata: str, casa_ritorno: str, tipo: str) -> None:
    """Aggiunge andata (casa_andata in casa) e ritorno (casa_ritorno in casa)."""
    rows.append(_riga_ko(g_and, casa_andata, casa_ritorno, ordine, tipo))
    rows.append(_riga_ko(g_rit, casa_ritorno, casa_andata, ordine, tipo))


def _genera_round_league(round_key: str, pos_to_team: dict, df, rng) -> list:
    """Costruisce le righe-partita (risultato vuoto) del turno richiesto, a
    partire dalla classifica del girone (pos_to_team) e dai vincitori dei turni
    già giocati. I sorteggi binari sono rifatti qui con `rng`."""
    rows: list = []

    if round_key == "playoff":
        # 4 gruppi: {hi1,hi2} x {lo1,lo2}; incrocio binario; testa alta ospita il ritorno.
        gruppi = [(9, 10, 23, 24), (11, 12, 21, 22), (13, 14, 19, 20), (15, 16, 17, 18)]
        for i, (h1, h2, l1, l2) in enumerate(gruppi):
            if rng.random() < 0.5:
                primo, secondo = (h1, l2), (h2, l1)
            else:
                primo, secondo = (h1, l1), (h2, l2)
            # "primo" (testa alta del gruppo) → ramo i (A..D); "secondo" → ramo i+4 (E..H)
            for ramo_idx, (hp, lp) in ((i, primo), (i + 4, secondo)):
                high, low = pos_to_team[hp], pos_to_team[lp]
                _coppia_andata_ritorno(
                    rows, "Play Off - Andata", "Play Off - Ritorno",
                    ramo_idx, low, high, "Play Off",  # high (testa alta) ospita il ritorno
                )
        return rows

    if round_key == "ottavi":
        winners = _winners_by_ordine(df, "Play Off - Andata", "Play Off - Ritorno")
        coppie = {0: (7, 8), 1: (5, 6), 2: (3, 4), 3: (1, 2)}  # rami A,B,C,D ↔ E,F,G,H
        seed_ramo: dict = {}
        for p in range(4):
            hi, lo = coppie[p]
            if rng.random() < 0.5:
                seed_ramo[p], seed_ramo[p + 4] = hi, lo
            else:
                seed_ramo[p], seed_ramo[p + 4] = lo, hi
        for k in range(8):
            pw = winners.get(k)
            if pw is None:
                raise HTTPException(409, "Risultati del Play Off incompleti.")
            seed = pos_to_team[seed_ramo[k]]
            _coppia_andata_ritorno(
                rows, "Ottavi League - Andata", "Ottavi League - Ritorno",
                k, pw, seed, "Final Phase",  # testa di serie ospita il ritorno
            )
        return rows

    if round_key == "quarti":
        winners = _winners_by_ordine(df, "Ottavi League - Andata", "Ottavi League - Ritorno")
        for q in range(4):  # 1.0=A-B, 2.0=C-D, 3.0=E-F, 4.0=G-H
            left, right = winners.get(2 * q), winners.get(2 * q + 1)
            if left is None or right is None:
                raise HTTPException(409, "Risultati degli Ottavi incompleti.")
            _coppia_andata_ritorno(
                rows, "Quarti League - Andata", "Quarti League - Ritorno",
                q, left, right, "Final Phase",  # slot sinistro ospita l'andata, destro il ritorno
            )
        return rows

    if round_key == "semifinali":
        winners = _winners_by_ordine(df, "Quarti League - Andata", "Quarti League - Ritorno")
        for s in range(2):  # 1.0-2.0 e 3.0-4.0
            left, right = winners.get(2 * s), winners.get(2 * s + 1)
            if left is None or right is None:
                raise HTTPException(409, "Risultati dei Quarti incompleti.")
            _coppia_andata_ritorno(
                rows, "Semifinale League - Andata", "Semifinale League - Ritorno",
                s, left, right, "Final Phase",
            )
        return rows

    if round_key == "finale":
        winners = _winners_by_ordine(df, "Semifinale League - Andata", "Semifinale League - Ritorno")
        a, b = winners.get(0), winners.get(1)
        if a is None or b is None:
            raise HTTPException(409, "Risultati delle Semifinali incompleti.")
        rows.append(_riga_ko("Finale League", a, b, 0, "Final Phase", neutro=True))
        return rows

    raise HTTPException(400, f"Turno sconosciuto: {round_key}")


@app.get("/api/genera/league-stato")
def get_league_stato(stagione: int):
    """Stato della Galactic League di una stagione (per la UI di generazione):
    girone + ogni turno della fase a eliminazione, e quale turno è generabile."""
    df = leggi_partite(stagione)
    gruppo = _giornate_state(df, LEAGUE_GIORNATE)

    rounds = []
    prossimo = prossimo_label = None
    prossimo_abilitato = False
    prev_completo = gruppo["completo"]
    for key, label, giornate in LEAGUE_KO_ROUNDS:
        st = _giornate_state(df, giornate)
        rounds.append({"key": key, "label": label, **st})
        if prossimo is None and not st["esiste"]:
            prossimo, prossimo_label = key, label
            prossimo_abilitato = prev_completo
        prev_completo = st["completo"]

    return {
        "stagione": stagione,
        "gruppo": gruppo,
        "rounds": rounds,
        "prossimo": prossimo,
        "prossimo_label": prossimo_label,
        "prossimo_abilitato": prossimo_abilitato,
    }


@app.post("/api/genera/league-knockout")
def genera_league_knockout(req: GeneraLeagueRequest):
    """Genera il prossimo turno della fase a eliminazione della Galactic League
    (Play Off → Ottavi → Quarti → Semifinali → Finale), dalla classifica del
    girone e dai vincitori dei turni precedenti. Richiede il turno precedente
    completo."""
    presenti = stagioni_presenti()
    stagione = req.stagione if req.stagione is not None else (max(presenti) if presenti else 0)
    df = leggi_partite(stagione)

    gruppo = _giornate_state(df, LEAGUE_GIORNATE)
    if not gruppo["esiste"]:
        raise HTTPException(400, "Genera prima la fase a gironi.")
    if not gruppo["completo"]:
        raise HTTPException(
            409, "Completa i risultati di tutte le 8 giornate prima della fase a eliminazione."
        )

    next_key = next_label = next_giornate = None
    prev_completo, prev_label = gruppo["completo"], "fase a gironi"
    for key, label, giornate in LEAGUE_KO_ROUNDS:
        st = _giornate_state(df, giornate)
        if not st["esiste"]:
            next_key, next_label, next_giornate = key, label, giornate
            break
        prev_completo, prev_label = st["completo"], label
    if next_key is None:
        raise HTTPException(409, "La fase a eliminazione è già completa (Finale generata).")
    if not prev_completo:
        raise HTTPException(
            409, f"Completa i risultati del turno precedente ({prev_label}) prima di generare {next_label}."
        )

    df_cl = estrattore.costruisci_classifica_galactic_league(df)
    if df_cl is None or len(df_cl) < 24:
        raise HTTPException(409, "Classifica del girone incompleta (servono almeno 24 squadre).")
    pos_to_team = {int(r["Posizione"]): r["SQUADRA"] for _, r in df_cl.iterrows()}

    rng = random.Random(req.seed)
    righe = _genera_round_league(next_key, pos_to_team, df, rng)
    inserite = sostituisci_partite_competizione(righe, stagione, "galactic league", next_giornate)
    return {"stagione": stagione, "round": next_key, "label": next_label, "partite_inserite": inserite}


# ── Galactic Cup (generazione round-by-round) ───────────────────────────────
# Turno 1: le 8 ultime della classifica League della stagione PRECEDENTE.
# Turno 2: le altre 28 + le 4 vincitrici del Turno 1 (in trasferta, slot fissi
# alle partite 0/4/8/12). Poi Ottavi (secca) → Quarti/Semi (andata-ritorno) →
# Finale (neutra). Il ramo del tabellone è codificato in `ordine`.
CUP_ROUNDS = [
    ("turno1",     "Turno 1",     ["Turno 1"]),
    ("turno2",     "Turno 2",     ["Turno 2"]),
    ("ottavi",     "Ottavi",      ["Ottavi di Finale"]),
    ("quarti",     "Quarti",      ["Quarti di Finale - Andata", "Quarti di Finale - Ritorno"]),
    ("semifinali", "Semifinali",  ["Semifinale - Andata", "Semifinale - Ritorno"]),
    ("finale",     "Finale",      ["Finale Cup"]),
]


def _riga_cup(giornata: str, casa: str, trasf: str, ordine: int, neutro: bool = False) -> dict:
    return {
        "giornata": giornata,
        "squadra_casa": casa,
        "risultato": "",
        "squadra_trasferta": trasf,
        "tipo": "Cup",
        "ordine": ordine,
        "Competizione": "galactic cup",
        "campo": "Neutro" if neutro else casa,
    }


def _coppia_cup(rows: list, g_and: str, g_rit: str, ordine: int, top: str, bottom: str) -> None:
    """Andata in casa al 'top' (squadra in alto), ritorno in casa al 'bottom'."""
    rows.append(_riga_cup(g_and, top, bottom, ordine))
    rows.append(_riga_cup(g_rit, bottom, top, ordine))


def _winners_single_by_ordine(df, giornata: str) -> dict:
    """Vincitore di ogni gara secca di un turno, indicizzato per `ordine`."""
    out: dict = {}
    for _, row in df[df["giornata"] == giornata].iterrows():
        out[int(row["ordine"])] = _winner_of_match(row)
    return out


def _classifica_league_precedente(stagione: int):
    """Mappa posizione→squadra della classifica Galactic League della stagione
    precedente (serve come seeding della Galactic Cup). None se non disponibile."""
    if stagione <= 1:
        return None
    df_prev = leggi_partite(stagione - 1)
    if df_prev.empty:
        return None
    cl = estrattore.costruisci_classifica_galactic_league(df_prev)
    if cl is None or len(cl) < 36:
        return None
    return {int(r["Posizione"]): r["SQUADRA"] for _, r in cl.iterrows()}


def _genera_round_cup(round_key: str, stagione: int, df, rng) -> list:
    rows: list = []

    if round_key == "turno1":
        pos = _classifica_league_precedente(stagione)
        if pos is None:
            raise HTTPException(409, "Serve la Galactic League completa della stagione precedente.")
        ultime8 = [pos[p] for p in range(29, 37)]  # pos. 29-36
        rng.shuffle(ultime8)
        for k in range(4):
            a, b = ultime8[2 * k], ultime8[2 * k + 1]
            if rng.random() < 0.5:
                a, b = b, a  # casa casuale
            rows.append(_riga_cup("Turno 1", a, b, k))
        return rows

    if round_key == "turno2":
        pos = _classifica_league_precedente(stagione)
        if pos is None:
            raise HTTPException(409, "Serve la Galactic League completa della stagione precedente.")
        altre28 = [pos[p] for p in range(1, 29)]  # pos. 1-28
        rng.shuffle(altre28)
        winners = _winners_single_by_ordine(df, "Turno 1")
        idx = 0
        for m in range(16):
            if m % 4 == 0:  # partite 0,4,8,12: vincitrice T1 in trasferta, slot fisso
                w = winners.get(m // 4)
                if w is None:
                    raise HTTPException(409, "Risultati del Turno 1 incompleti (le parità richiedono i rigori, es. 1-1 (4-3)).")
                home = altre28[idx]; idx += 1
                rows.append(_riga_cup("Turno 2", home, w, m))  # squadra di pos.1-28 in casa
            else:
                a, b = altre28[idx], altre28[idx + 1]; idx += 2
                if rng.random() < 0.5:
                    a, b = b, a
                rows.append(_riga_cup("Turno 2", a, b, m))
        return rows

    if round_key == "ottavi":
        winners = _winners_single_by_ordine(df, "Turno 2")
        for j in range(8):  # accoppia in ordine (m0-m1), (m2-m3), ...
            top, bottom = winners.get(2 * j), winners.get(2 * j + 1)
            if top is None or bottom is None:
                raise HTTPException(409, "Risultati del Turno 2 incompleti (le parità richiedono i rigori).")
            rows.append(_riga_cup("Ottavi di Finale", top, bottom, j))  # 'top' in casa
        return rows

    if round_key == "quarti":
        winners = _winners_single_by_ordine(df, "Ottavi di Finale")
        for j in range(4):
            top, bottom = winners.get(2 * j), winners.get(2 * j + 1)
            if top is None or bottom is None:
                raise HTTPException(409, "Risultati degli Ottavi incompleti (le parità richiedono i rigori).")
            _coppia_cup(rows, "Quarti di Finale - Andata", "Quarti di Finale - Ritorno", j, top, bottom)
        return rows

    if round_key == "semifinali":
        winners = _winners_by_ordine(df, "Quarti di Finale - Andata", "Quarti di Finale - Ritorno")
        for j in range(2):
            top, bottom = winners.get(2 * j), winners.get(2 * j + 1)
            if top is None or bottom is None:
                raise HTTPException(409, "Risultati dei Quarti incompleti.")
            _coppia_cup(rows, "Semifinale - Andata", "Semifinale - Ritorno", j, top, bottom)
        return rows

    if round_key == "finale":
        winners = _winners_by_ordine(df, "Semifinale - Andata", "Semifinale - Ritorno")
        a, b = winners.get(0), winners.get(1)
        if a is None or b is None:
            raise HTTPException(409, "Risultati delle Semifinali incompleti.")
        rows.append(_riga_cup("Finale Cup", a, b, 0, neutro=True))
        return rows

    raise HTTPException(400, f"Turno sconosciuto: {round_key}")


@app.get("/api/genera/cup-stato")
def get_cup_stato(stagione: int):
    """Stato della Galactic Cup di una stagione e quale turno è generabile.
    Il Turno 1 richiede la classifica Galactic League della stagione precedente."""
    df = leggi_partite(stagione)
    prev_ok = _classifica_league_precedente(stagione) is not None

    rounds = []
    prossimo = prossimo_label = None
    prossimo_abilitato = False
    prev_completo = prev_ok  # prerequisito del Turno 1
    for key, label, giornate in CUP_ROUNDS:
        st = _giornate_state(df, giornate)
        rounds.append({"key": key, "label": label, **st})
        if prossimo is None and not st["esiste"]:
            prossimo, prossimo_label = key, label
            prossimo_abilitato = prev_completo
        prev_completo = st["completo"]

    return {
        "stagione": stagione,
        "prev_disponibile": prev_ok,
        "rounds": rounds,
        "prossimo": prossimo,
        "prossimo_label": prossimo_label,
        "prossimo_abilitato": prossimo_abilitato,
    }


@app.post("/api/genera/cup-round")
def genera_cup_round(req: GeneraLeagueRequest):
    """Genera il prossimo turno della Galactic Cup (Turno 1 → Turno 2 → Ottavi →
    Quarti → Semifinali → Finale). Il Turno 1 richiede la Galactic League completa
    della stagione precedente; gli altri turni il turno precedente completo."""
    presenti = stagioni_presenti()
    stagione = req.stagione if req.stagione is not None else (max(presenti) if presenti else 0)
    df = leggi_partite(stagione)

    prev_ok = _classifica_league_precedente(stagione) is not None
    next_key = next_label = next_giornate = None
    prev_completo, prev_label = prev_ok, "Galactic League della stagione precedente"
    for key, label, giornate in CUP_ROUNDS:
        st = _giornate_state(df, giornate)
        if not st["esiste"]:
            next_key, next_label, next_giornate = key, label, giornate
            break
        prev_completo, prev_label = st["completo"], label
    if next_key is None:
        raise HTTPException(409, "La Galactic Cup è già completa (Finale generata).")
    if not prev_completo:
        if next_key == "turno1":
            raise HTTPException(409, "Serve la Galactic League completa della stagione precedente.")
        raise HTTPException(
            409, f"Completa i risultati del turno precedente ({prev_label}) prima di generare {next_label}."
        )

    rng = random.Random(req.seed)
    righe = _genera_round_cup(next_key, stagione, df, rng)
    inserite = sostituisci_partite_competizione(righe, stagione, "galactic cup", next_giornate)
    return {"stagione": stagione, "round": next_key, "label": next_label, "partite_inserite": inserite}


# ── Galactic Kings League — Fase 1 (gironi) ─────────────────────────────────
# Formato S5+: Lega A 4 gironi (16), Lega B 3 (12), Lega C 2 (8) = 36.
# Composizione delle leghe = quella della stagione PRECEDENTE + promo/retrocessioni
# (lette dagli esiti già calcolati da costruisci_esiti_kings_league).
# Fasce: dentro ogni lega, ordine per ranking cumulato e split a metà.
# Schedule girone (doppio girone bilanciato, casa elencata prima), posizioni 0-3:
KINGS_SCHEDULE = [
    (0, 1), (2, 3),   # G1
    (1, 3), (0, 2),   # G2
    (2, 1), (3, 0),   # G3
    (1, 0), (3, 2),   # G4
    (1, 2), (0, 3),   # G5
    (3, 1), (2, 0),   # G6
]
KINGS_LEGHE = [("Lega A", 4), ("Lega B", 3), ("Lega C", 2)]
KINGS_GIRONE_GIORNATE = [
    f"Fase 1 - {lega} - Girone {chr(65 + i)}"
    for lega, n in KINGS_LEGHE for i in range(n)
]


def _kings_membership(stagione: int):
    """Composizione delle leghe (squadra → 'Lega A/B/C') per `stagione`, derivata
    dalla Kings League della stagione PRECEDENTE applicando promo/retrocessioni
    (dai 'colori' di costruisci_esiti_kings_league). None se non disponibile."""
    if stagione <= 1:
        return None
    df_prev = leggi_partite(stagione - 1)
    if df_prev.empty:
        return None
    df_class = estrattore.costruisci_classifica_kings_league(df_prev)
    if df_class is None or len(df_class) == 0:
        return None
    colore = estrattore.costruisci_esiti_kings_league(df_prev, df_class)
    prev_lega = {r["SQUADRA"]: r["Lega"] for r in df_class.to_dict("records")}

    nxt = {}
    for team, lega in prev_lega.items():
        c = colore.get(team, "neutro")
        if lega == "Lega A":
            nxt[team] = "Lega B" if c == "arancione" else "Lega A"
        elif lega == "Lega B":
            nxt[team] = "Lega A" if c == "verde" else ("Lega C" if c == "arancione" else "Lega B")
        elif lega == "Lega C":
            nxt[team] = "Lega B" if c == "verde" else "Lega C"
        else:
            nxt[team] = lega
    return nxt


def _genera_kings_gironi(stagione: int, rng) -> list:
    membership = _kings_membership(stagione)
    if membership is None:
        raise HTTPException(409, "Serve la Kings League completa della stagione precedente.")

    counts = {"Lega A": 0, "Lega B": 0, "Lega C": 0}
    for l in membership.values():
        if l in counts:
            counts[l] += 1
    if counts != {"Lega A": 16, "Lega B": 12, "Lega C": 8}:
        raise HTTPException(
            409,
            f"Composizione leghe non valida dalla stagione precedente: {counts} "
            f"(attese Lega A 16, Lega B 12, Lega C 8). Verifica che la Kings League "
            f"della stagione precedente sia completa (gironi + spareggi).",
        )

    cum = get_ranking_cumulato(stagione - 1)
    pos_of = {r["SQUADRA"]: r["POSIZIONE"] for r in cum.get("ranking", [])}

    rows: list = []
    for lega, n_gironi in KINGS_LEGHE:
        teams = sorted(
            [t for t, l in membership.items() if l == lega],
            key=lambda t: pos_of.get(t, 9999),
        )
        if len(teams) != n_gironi * 4:
            raise HTTPException(409, f"{lega}: {len(teams)} squadre, attese {n_gironi * 4}.")
        meta = len(teams) // 2
        fascia1, fascia2 = teams[:meta], teams[meta:]
        rng.shuffle(fascia1)
        rng.shuffle(fascia2)
        for g in range(n_gironi):
            four = fascia1[2 * g:2 * g + 2] + fascia2[2 * g:2 * g + 2]
            rng.shuffle(four)  # posizioni 1-4 casuali
            girone = f"Fase 1 - {lega} - Girone {chr(65 + g)}"
            for ordine, (h, a) in enumerate(KINGS_SCHEDULE):
                rows.append({
                    "giornata": girone,
                    "squadra_casa": four[h],
                    "risultato": "",
                    "squadra_trasferta": four[a],
                    "tipo": "Kings League",
                    "ordine": ordine,
                    "Competizione": "Kings League",
                    "campo": four[h],
                })
    return rows


# Fasi finali Kings (gare secche, campo neutro). Tre step: gironi → finali1 → finali2.
KINGS_FINALI_1 = [
    "Final Four - Semifinali",
    "Playoff/Playout A-B - Turno 1",
    "Playoff/Playout B-C - Turno 1",
]
KINGS_FINALI_2 = [
    "Final Four - Finale",
    "Playoff/Playout A-B - Turno 2",
    "Playoff/Playout B-C - Turno 2",
]
KINGS_STEPS = [
    ("gironi",  "Gironi (Fase 1)",                          KINGS_GIRONE_GIORNATE),
    ("finali1", "Semifinali Final Four + Spareggi (1° turno)", KINGS_FINALI_1),
    ("finali2", "Finale Final Four + Spareggi (2° turno)",     KINGS_FINALI_2),
]


def _riga_kings_neutro(giornata: str, casa: str, trasf: str, ordine: int, tipo: str) -> dict:
    return {
        "giornata": giornata, "squadra_casa": casa, "risultato": "",
        "squadra_trasferta": trasf, "tipo": tipo, "ordine": ordine,
        "Competizione": "Kings League", "campo": "Neutro",
    }


def _pair_random(teams: list, rng) -> list:
    t = list(teams)
    rng.shuffle(t)
    return [(t[i], t[i + 1]) for i in range(0, len(t), 2)]


def _kings_pos(recs: list, lega: str, pos: int) -> list:
    return [r["SQUADRA"] for r in recs if r["Lega"] == lega and r["Posizione"] == pos]


def _kings_sorted_pos(recs: list, lega: str, pos: int, cum_pos: dict) -> list:
    """Squadre a (lega, pos) ordinate per: PT desc, DIFF desc, GF desc, GS asc,
    ranking cumulato asc — la 'migliore' è la prima."""
    sub = [r for r in recs if r["Lega"] == lega and r["Posizione"] == pos]
    sub.sort(key=lambda r: (-r["PT"], -r["DIFF"], -r["GF"], r["GS"], cum_pos.get(r["SQUADRA"], 9999)))
    return [r["SQUADRA"] for r in sub]


def _losers_single(df, giornata: str) -> list:
    """Perdenti delle gare secche di una giornata (errore se parità senza rigori)."""
    out = []
    for _, row in df[df["giornata"] == giornata].iterrows():
        w = _winner_of_match(row)
        if w is None:
            raise HTTPException(
                409, f"'{giornata}': una partita è in parità senza vincitore — aggiungi i rigori (es. 1-1 (4-3))."
            )
        out.append(row["squadra_trasferta"] if w == row["squadra_casa"] else row["squadra_casa"])
    return out


def _kings_cum_pos(stagione: int) -> dict:
    cum = get_ranking_cumulato(stagione - 1)
    return {r["SQUADRA"]: r["POSIZIONE"] for r in cum.get("ranking", [])}


def _genera_kings_finali1(stagione: int, df, rng) -> list:
    cl = estrattore.costruisci_classifica_kings_league(df)
    if cl is None or len(cl) == 0:
        raise HTTPException(409, "Classifica dei gironi della Kings League mancante.")
    recs = cl.to_dict("records")
    cum_pos = _kings_cum_pos(stagione)

    a_firsts = _kings_pos(recs, "Lega A", 1)
    a_thirds = _kings_pos(recs, "Lega A", 3)
    b_thirds = _kings_sorted_pos(recs, "Lega B", 3, cum_pos)  # migliore in testa
    c_seconds = _kings_pos(recs, "Lega C", 2)
    if len(a_firsts) != 4 or len(a_thirds) != 4 or len(b_thirds) != 3 or len(c_seconds) != 2:
        raise HTTPException(409, "Classifica dei gironi della Kings League incompleta.")

    rows = []
    for o, (h, a) in enumerate(_pair_random(a_firsts, rng)):
        rows.append(_riga_kings_neutro("Final Four - Semifinali", h, a, o, "Kings League Final Four"))
    for o, (h, a) in enumerate(_pair_random(a_thirds, rng)):
        rows.append(_riga_kings_neutro("Playoff/Playout A-B - Turno 1", h, a, o, "Kings League Playoff/Playout A-B"))
    # Turno 1 B-C: le 2 terze rimanenti di Lega B si affrontano tra loro
    # (vince → salva in B, perde → Turno 2) e, separatamente, le 2 seconde
    # di Lega C si affrontano tra loro (vince → promossa in B, perde →
    # Turno 2). Le due partite NON vanno mischiate tra loro.
    b_rimanenti = b_thirds[1:]  # esclude la miglior terza di B (resta in B)
    h, a = _pair_random(b_rimanenti, rng)[0]
    rows.append(_riga_kings_neutro("Playoff/Playout B-C - Turno 1", h, a, 0, "Kings League Playoff/Playout B-C"))
    h, a = _pair_random(c_seconds, rng)[0]
    rows.append(_riga_kings_neutro("Playoff/Playout B-C - Turno 1", h, a, 1, "Kings League Playoff/Playout B-C"))
    return rows


def _genera_kings_finali2(stagione: int, df, rng) -> list:
    cl = estrattore.costruisci_classifica_kings_league(df)
    recs = cl.to_dict("records") if cl is not None else []
    cum_pos = _kings_cum_pos(stagione)

    rows = []
    # Final Four — Finale (vincenti delle semifinali)
    ffw = _winners_single_by_ordine(df, "Final Four - Semifinali")
    fa, fb = ffw.get(0), ffw.get(1)
    if fa is None or fb is None:
        raise HTTPException(409, "Semifinali Final Four incomplete (parità → aggiungi i rigori).")
    rows.append(_riga_kings_neutro("Final Four - Finale", fa, fb, 0, "Kings League Final Four"))

    # Playoff/Playout A-B — Turno 2: perdenti A (Turno 1) vs 2 peggiori seconde di B
    ab_losers = _losers_single(df, "Playoff/Playout A-B - Turno 1")
    b_seconds = _kings_sorted_pos(recs, "Lega B", 2, cum_pos)  # migliore in testa (promossa diretta)
    ab_b = b_seconds[1:]  # le 2 peggiori seconde
    if len(ab_losers) != 2 or len(ab_b) != 2:
        raise HTTPException(409, "Dati incompleti per il Turno 2 A-B.")
    rng.shuffle(ab_losers)
    rng.shuffle(ab_b)
    for o in range(2):  # incrocio: perdente A vs seconda B
        rows.append(_riga_kings_neutro("Playoff/Playout A-B - Turno 2", ab_losers[o], ab_b[o], o, "Kings League Playoff/Playout A-B"))

    # Playoff/Playout B-C — Turno 2: i 2 perdenti del Turno 1
    bc_losers = _losers_single(df, "Playoff/Playout B-C - Turno 1")
    if len(bc_losers) != 2:
        raise HTTPException(409, "Dati incompleti per il Turno 2 B-C.")
    rows.append(_riga_kings_neutro("Playoff/Playout B-C - Turno 2", bc_losers[0], bc_losers[1], 0, "Kings League Playoff/Playout B-C"))
    return rows


@app.get("/api/genera/kings-stato")
def get_kings_stato(stagione: int):
    """Stato della Kings League: gironi (Fase 1) → semifinali/spareggi (1° turno)
    → finale/spareggi (2° turno). Indica quale step è generabile."""
    df = leggi_partite(stagione)
    prev_ok = _kings_membership(stagione) is not None

    rounds = []
    prossimo = prossimo_label = prossimo_hint = None
    prossimo_abilitato = False
    prev_completo = prev_ok  # prerequisito dei gironi
    for key, label, giornate in KINGS_STEPS:
        st = _giornate_state(df, giornate)
        rounds.append({"key": key, "label": label, **st})
        if prossimo is None and not st["esiste"]:
            prossimo, prossimo_label = key, label
            prossimo_abilitato = prev_completo
            if not prev_completo and key == "gironi":
                prossimo_hint = "Serve la Kings League completa della stagione precedente."
        prev_completo = st["completo"]

    done_message = None
    if prossimo is None:
        done_message = ("Kings League completa (gironi + fasi finali). "
                        "Promo/retrocessioni pronte per la stagione successiva.")
    return {
        "stagione": stagione,
        "prev_disponibile": prev_ok,
        "rounds": rounds,
        "prossimo": prossimo,
        "prossimo_label": prossimo_label,
        "prossimo_abilitato": prossimo_abilitato,
        "prossimo_hint": prossimo_hint,
        "done_message": done_message,
    }


@app.post("/api/genera/kings-round")
def genera_kings_round(req: GeneraLeagueRequest):
    """Genera il prossimo step della Kings League (gironi → finali1 → finali2)."""
    presenti = stagioni_presenti()
    stagione = req.stagione if req.stagione is not None else (max(presenti) if presenti else 0)
    df = leggi_partite(stagione)
    prev_ok = _kings_membership(stagione) is not None

    next_key = next_label = next_giornate = None
    prev_completo, prev_label = prev_ok, "Kings League della stagione precedente"
    for key, label, giornate in KINGS_STEPS:
        st = _giornate_state(df, giornate)
        if not st["esiste"]:
            next_key, next_label, next_giornate = key, label, giornate
            break
        prev_completo, prev_label = st["completo"], label
    if next_key is None:
        raise HTTPException(409, "La Kings League è già completa (fasi finali generate).")
    if not prev_completo:
        if next_key == "gironi":
            raise HTTPException(409, "Serve la Kings League completa della stagione precedente.")
        raise HTTPException(
            409, f"Completa i risultati del turno precedente ({prev_label}) prima di generare {next_label}."
        )

    rng = random.Random(req.seed)
    if next_key == "gironi":
        righe = _genera_kings_gironi(stagione, rng)
    elif next_key == "finali1":
        righe = _genera_kings_finali1(stagione, df, rng)
    else:
        righe = _genera_kings_finali2(stagione, df, rng)
    inserite = sostituisci_partite_competizione(righe, stagione, "Kings League", next_giornate)
    return {"stagione": stagione, "round": next_key, "label": next_label, "partite_inserite": inserite}


# ── Galactic Champions Cup — Fase 1 (6 gironi da 6) ─────────────────────────
# 36 squadre in 6 fasce (ranking cumulato), 1 per fascia per girone (sorteggio).
# Doppio girone: ogni coppia 2 volte (casa/trasferta), mai 3 gare di fila stesso campo.
CHAMPIONS_FASE1_GIORNATE = [f"Fase 1 - Girone {chr(65 + i)}" for i in range(6)]
CHAMPIONS_FASE2_GIORNATE = [f"Fase 2 - Girone {chr(65 + i)}" for i in range(6)]
CHAMPIONS_STEPS = [
    ("fase1",  "Fase 1 (gironi)",      CHAMPIONS_FASE1_GIORNATE),
    ("fase2",  "Fase 2 (gironi)",      CHAMPIONS_FASE2_GIORNATE),
    ("ottavi", "Fase 3 — Ottavi",      ["Fase 3 - Ottavi di Finale"]),
    ("quarti", "Fase 3 — Quarti",      ["Fase 3 - Quarti di Finale"]),
    ("semi",   "Fase 3 — Semifinali",  ["Fase 3 - Semifinale"]),
    ("finale", "Fase 3 — Finale",      ["Fase 3 - Finale"]),
]

# Abbinamento delle 4 migliori terze a WB/WC/WE/WF negli Ottavi (sistema UEFA):
# chiave = i 4 gironi (ordinati) da cui provengono le terze qualificate;
# valore = (terza di WB, terza di WC, terza di WE, terza di WF).
CHAMPIONS_THIRDS_TABLE = {
    ("A", "B", "C", "D"): ("A", "D", "B", "C"),
    ("A", "B", "C", "E"): ("A", "E", "B", "C"),
    ("A", "B", "C", "F"): ("A", "F", "B", "C"),
    ("A", "B", "D", "E"): ("D", "E", "A", "B"),
    ("A", "B", "D", "F"): ("D", "F", "A", "B"),
    ("A", "B", "E", "F"): ("E", "F", "B", "A"),
    ("A", "C", "D", "E"): ("E", "D", "C", "A"),
    ("A", "C", "D", "F"): ("F", "D", "C", "A"),
    ("A", "C", "E", "F"): ("E", "F", "C", "A"),
    ("A", "D", "E", "F"): ("E", "F", "D", "A"),
    ("B", "C", "D", "E"): ("E", "D", "B", "C"),
    ("B", "C", "D", "F"): ("F", "D", "C", "B"),
    ("B", "C", "E", "F"): ("F", "E", "C", "B"),
    ("B", "D", "E", "F"): ("F", "E", "D", "B"),
    ("C", "D", "E", "F"): ("F", "E", "D", "C"),
}

# Gironi a 4 di sola andata (Fase 2 della Champions, gironi della Silver Cup):
# 3 giornate da 2 partite, posizioni 0-3 = fasce 1-4, ogni squadra gioca una
# volta per giornata. Lo scontro fra 1ª e 2ª fascia cade in giornate diverse a
# seconda del girone, come nei sorteggi veri: un terzo dei gironi alla prima
# giornata, un terzo alla seconda, un terzo all'ultima.
# Coppie (casa, trasferta): il campo è neutro, ma chi sta a sinistra fa da
# "casa" figurativa. Ogni squadra 2 volte a sinistra e 1 a destra o viceversa:
# 1ª e 3ª fascia 2 volte, 2ª e 4ª una (il minimo possibile di due volte di fila
# dallo stesso lato; la 1ª fascia comincia a sinistra). Nei gironi con lo
# stesso scenario metà usano il calendario ribaltato (1ª e 3ª una volta, 2ª e
# 4ª due).
GIRONE4_SCENARI = [
    [[(0, 1), (2, 3)], [(0, 2), (1, 3)], [(3, 0), (2, 1)]],   # 1ª–2ª alla prima giornata
    [[(0, 2), (3, 1)], [(1, 0), (2, 3)], [(0, 3), (2, 1)]],   # 1ª–2ª alla seconda
    [[(0, 2), (1, 3)], [(3, 0), (2, 1)], [(0, 1), (2, 3)]],   # 1ª–2ª all'ultima
]


def _scenari_gironi4(n_gironi: int, rng) -> list[list[tuple[int, int]]]:
    """Per ognuno degli `n_gironi` (multiplo di 3) la sequenza delle 6 partite
    (casa, trasferta): i tre scenari in parti uguali, assegnati ai gironi a
    sorte; per ogni scenario metà dei gironi col calendario ribaltato (con un
    girone solo per scenario, a sorte)."""
    k = len(GIRONE4_SCENARI)
    per_scenario = n_gironi // k
    ribalta = {}
    for s in range(k):
        primo = rng.random() < 0.5
        flag = [(i % 2 == 1) != primo for i in range(per_scenario)]
        rng.shuffle(flag)
        ribalta[s] = flag
    scelte = [s for s in range(k) for _ in range(per_scenario)]
    rng.shuffle(scelte)
    usati = {s: 0 for s in range(k)}
    out = []
    for s in scelte:
        inverti = ribalta[s][usati[s]]
        usati[s] += 1
        out.append([(b, a) if inverti else (a, b) for giornata in GIRONE4_SCENARI[s] for a, b in giornata])
    return out


def ordina_gironi_a_giornate(righe: list[dict]) -> list[dict]:
    """Solo per mostrare le partite: nei gironi a 4 squadre (6 o 12 partite,
    ogni coppia lo stesso numero di volte) raggruppa le partite per giornata,
    cioè a coppie in cui ogni squadra gioca una volta. Con 4 squadre le giornate
    possibili sono tre e la coppia di una partita determina la sua giornata
    (con l'andata e il ritorno, la prima o la seconda volta che si incontrano).
    Le giornate seguono l'ordine in cui compaiono; un girone già a giornate
    resta identico. Nessun dato cambia: i gironi passati tornano leggibili."""
    gruppi: dict = {}
    for i, r in enumerate(righe):
        gruppi.setdefault((r.get("stagione"), r.get("Competizione"), r.get("giornata")), []).append(i)
    out = list(righe)
    for idx in gruppi.values():
        partite = [(righe[i]["squadra_casa"], righe[i]["squadra_trasferta"]) for i in idx]
        squadre = sorted({q for p in partite for q in p})
        coppie = [frozenset(p) for p in partite]
        if len(squadre) != 4 or len(partite) not in (6, 12) or any(len(c) != 2 for c in coppie):
            continue
        volte = len(partite) // 6
        if any(coppie.count(c) != volte for c in set(coppie)) or len(set(coppie)) != 6:
            continue
        a = squadre[0]
        visti: dict = {}
        chiavi = []
        for c in coppie:
            # la giornata si riconosce dalla coppia che contiene la prima squadra
            altra = next(iter(c - {a})) if a in c else next(q for q in squadre[1:] if q not in c)
            k = visti.get(c, 0)
            visti[c] = k + 1
            chiavi.append((altra, k))
        primo = {}
        for pos, k in enumerate(chiavi):
            primo.setdefault(k, pos)
        nuovo = sorted(range(len(idx)), key=lambda pos: (primo[chiavi[pos]], pos))
        for dove, pos in zip(idx, nuovo):
            out[dove] = righe[idx[pos]]
    return out


# Round-robin a 6 (metodo del cerchio), posizioni 0-5.
_RR6_ROUNDS = [
    [(0, 5), (1, 4), (2, 3)],
    [(0, 4), (5, 3), (1, 2)],
    [(0, 3), (4, 2), (5, 1)],
    [(0, 2), (3, 1), (4, 5)],
    [(0, 1), (2, 5), (3, 4)],
]


def _schedule_girone6(rng) -> list:
    """Doppio girone (10 giornate) per 6 squadre (posizioni 0-5): ogni coppia due
    volte (una per campo); nessuna squadra gioca 3+ gare di fila in casa o fuori.
    Ritorna lista (giornata_idx 0-9, home_pos, away_pos), ordinata per giornata."""
    for _ in range(2000):
        leg1 = []  # per round: lista di (home, away)
        for rnd in _RR6_ROUNDS:
            leg1.append([(a, b) if rng.random() < 0.5 else (b, a) for (a, b) in rnd])

        venue = {t: [None] * 10 for t in range(6)}
        for r, md in enumerate(leg1):
            for (h, a) in md:
                venue[h][r] = "H"; venue[a][r] = "A"
                venue[h][r + 5] = "A"; venue[a][r + 5] = "H"  # ritorno a campi invertiti

        ok = True
        for t in range(6):
            seq = venue[t]
            if any(seq[i] == seq[i + 1] == seq[i + 2] for i in range(8)):
                ok = False
                break
        if not ok:
            continue

        matches = []
        for r, md in enumerate(leg1):
            for (h, a) in md:
                matches.append((r, h, a))
                matches.append((r + 5, a, h))
        matches.sort(key=lambda x: x[0])
        return matches
    raise HTTPException(500, "Impossibile generare un calendario valido per il girone Champions.")


def _genera_champions_fase1(stagione: int, rng) -> list:
    cum = get_ranking_cumulato(stagione - 1)
    order = [r["SQUADRA"] for r in cum.get("ranking", [])]
    if len(order) != 36:
        raise HTTPException(
            409, f"Il ranking cumulato della stagione {stagione - 1} ha {len(order)} squadre, ne servono 36."
        )
    fasce = [list(order[f * 6:(f + 1) * 6]) for f in range(6)]
    for f in fasce:
        rng.shuffle(f)

    rows = []
    for g in range(6):
        teams = [fasce[f][g] for f in range(6)]  # una squadra per fascia
        rng.shuffle(teams)  # posizioni 0-5 casuali
        girone = f"Fase 1 - Girone {chr(65 + g)}"
        for ordine, (_md, h, a) in enumerate(_schedule_girone6(rng)):
            rows.append({
                "giornata": girone,
                "squadra_casa": teams[h],
                "risultato": "",
                "squadra_trasferta": teams[a],
                "tipo": "Champions Cup",
                "ordine": ordine,
                "Competizione": "galactic champions cup",
                "campo": teams[h],
            })
    return rows


def _assegna_fascia_gironi(teams: list, origins_per_girone: list, origin: dict, rng):
    """Assegna i team di una fascia ai gironi (uno per girone) evitando che due
    squadre dello stesso girone di Fase 1 finiscano insieme. None se impossibile."""
    ng = len(origins_per_girone)
    used = [False] * ng
    result: list = []

    def bt(i: int) -> bool:
        if i == len(teams):
            return True
        gorder = list(range(ng))
        rng.shuffle(gorder)
        for g in gorder:
            if used[g] or origin[teams[i]] in origins_per_girone[g]:
                continue
            used[g] = True
            result.append((g, teams[i]))
            if bt(i + 1):
                return True
            used[g] = False
            result.pop()
        return False

    return result if bt(0) else None


def _draw_champions_fase2(fasce: list, origin: dict, rng) -> list:
    """Sorteggia 6 gironi da 4 (una squadra per fascia) col vincolo: niente due
    squadre dello stesso girone di Fase 1 nello stesso girone di Fase 2."""
    ng = 6
    for _ in range(2000):
        gironi = [[] for _ in range(ng)]
        origins = [set() for _ in range(ng)]
        ok = True
        for fascia in fasce:
            teams = list(fascia)
            rng.shuffle(teams)
            assegn = _assegna_fascia_gironi(teams, origins, origin, rng)
            if assegn is None:
                ok = False
                break
            for g, t in assegn:
                gironi[g].append(t)
                origins[g].add(origin[t])
        if ok:
            return gironi
    raise HTTPException(500, "Sorteggio Fase 2 Champions non riuscito (vincolo stesso girone di Fase 1).")


def _genera_champions_fase2(stagione: int, df, rng) -> list:
    cl1 = estrattore.costruisci_classifica_galactic_champions_cup(df, fase=1)
    if cl1 is None or len(cl1) == 0:
        raise HTTPException(409, "Classifica della Fase 1 Champions mancante.")
    recs = cl1.to_dict("records")
    firsts  = [r["SQUADRA"] for r in recs if r["Posizione"] == 1]
    seconds = [r["SQUADRA"] for r in recs if r["Posizione"] == 2]
    rest    = [r["SQUADRA"] for r in recs if r["Posizione"] in (3, 4)]
    origin  = {r["SQUADRA"]: r["Girone"] for r in recs if r["Posizione"] in (1, 2, 3, 4)}
    if len(firsts) != 6 or len(seconds) != 6 or len(rest) != 12:
        raise HTTPException(409, "Fase 1 Champions incompleta (servono 6 gironi con tutti i risultati).")

    cum_pos = {r["SQUADRA"]: r["POSIZIONE"] for r in get_ranking_cumulato(stagione - 1).get("ranking", [])}
    rest.sort(key=lambda t: cum_pos.get(t, 9999))  # migliori (cumulato) per prime
    fasce = [firsts, seconds, rest[:6], rest[6:]]  # fascia 1,2,3,4

    gironi = _draw_champions_fase2(fasce, origin, rng)
    sequenze = _scenari_gironi4(len(gironi), rng)
    rows = []
    for g, teams4 in enumerate(gironi):
        girone = f"Fase 2 - Girone {chr(65 + g)}"
        # round robin singolo (4 squadre → 6 partite in 3 giornate), gara secca campo neutro
        for ordine, (i, j) in enumerate(sequenze[g]):
            rows.append({
                "giornata": girone,
                "squadra_casa": teams4[i],
                "risultato": "",
                "squadra_trasferta": teams4[j],
                "tipo": "Champions Cup",
                "ordine": ordine,
                "Competizione": "galactic champions cup",
                "campo": "Neutro",
            })
    return rows


def _riga_champions_neutro(giornata: str, casa: str, trasf: str, ordine: int) -> dict:
    return {
        "giornata": giornata, "squadra_casa": casa, "risultato": "",
        "squadra_trasferta": trasf, "tipo": "Champions Cup", "ordine": ordine,
        "Competizione": "galactic champions cup", "campo": "Neutro",
    }


def _girone_letter(g: str) -> str:
    return str(g).split()[-1]


def _genera_champions_fase3_ottavi(stagione: int, df) -> list:
    """Ottavi di Finale della Champions Cup (sistema UEFA, abbinamenti
    deterministici): 6 vincenti gironi (W), 6 seconde (R), 4 migliori terze."""
    cl2 = estrattore.costruisci_classifica_galactic_champions_cup(df, fase=2)
    if cl2 is None or len(cl2) == 0:
        raise HTTPException(409, "Classifica della Fase 2 Champions mancante.")
    recs = cl2.to_dict("records")
    W = {_girone_letter(r["Girone"]): r["SQUADRA"] for r in recs if r["Posizione"] == 1}
    R = {_girone_letter(r["Girone"]): r["SQUADRA"] for r in recs if r["Posizione"] == 2}

    df_terze = estrattore.costruisci_classifica_migliori_terze_champions_cup(
        df, _cumulato_tiebreak_map(stagione)
    )
    top4 = df_terze.head(4).to_dict("records") if df_terze is not None else []
    third_by_group = {_girone_letter(r["Girone"]): r["SQUADRA"] for r in top4}

    if len(W) != 6 or len(R) != 6 or len(third_by_group) != 4:
        raise HTTPException(409, "Fase 2 Champions incompleta (servono 6 gironi con tutti i risultati).")
    key = tuple(sorted(third_by_group.keys()))
    if key not in CHAMPIONS_THIRDS_TABLE:
        raise HTTPException(409, "Impossibile determinare le 4 migliori terze.")
    tbl = CHAMPIONS_THIRDS_TABLE[key]  # (terza di WB, WC, WE, WF)
    t_wb, t_wc, t_we, t_wf = (third_by_group[g] for g in tbl)

    # Match 1..8 (ordine 0..7)
    ottavi = [
        (W["B"], t_wb),   # M1: WB v 3
        (W["A"], R["C"]),  # M2: WA v RC
        (W["F"], t_wf),   # M3: WF v 3
        (R["D"], R["E"]),  # M4: RD v RE
        (W["E"], t_we),   # M5: WE v 3
        (W["D"], R["F"]),  # M6: WD v RF
        (W["C"], t_wc),   # M7: WC v 3
        (R["A"], R["B"]),  # M8: RA v RB
    ]
    return [_riga_champions_neutro("Fase 3 - Ottavi di Finale", h, a, o) for o, (h, a) in enumerate(ottavi)]


def _genera_champions_fase3_round(round_key: str, df) -> list:
    """Quarti/Semifinali/Finale della Champions Cup, a tabellone fisso dai
    vincitori (gare secche, campo neutro)."""
    if round_key == "quarti":
        prev_g, giornata, pairs = "Fase 3 - Ottavi di Finale", "Fase 3 - Quarti di Finale", [(0, 1), (2, 3), (4, 5), (6, 7)]
    elif round_key == "semi":
        prev_g, giornata, pairs = "Fase 3 - Quarti di Finale", "Fase 3 - Semifinale", [(0, 1), (2, 3)]
    else:  # finale
        prev_g, giornata, pairs = "Fase 3 - Semifinale", "Fase 3 - Finale", [(0, 1)]
    w = _winners_single_by_ordine(df, prev_g)
    rows = []
    for ordine, (i, j) in enumerate(pairs):
        a, b = w.get(i), w.get(j)
        if a is None or b is None:
            raise HTTPException(409, f"'{prev_g}': risultati incompleti (le parità richiedono i rigori).")
        rows.append(_riga_champions_neutro(giornata, a, b, ordine))
    return rows


def _cumulato_prev_ok(stagione: int) -> bool:
    if stagione <= 1:
        return False
    try:
        return len(get_ranking_cumulato(stagione - 1).get("ranking", [])) == 36
    except Exception:
        return False


@app.get("/api/genera/champions-stato")
def get_champions_stato(stagione: int):
    """Stato della Galactic Champions Cup. Per ora gestisce la Fase 1 (gironi);
    Fase 2 e Fase 3 arriveranno dopo."""
    df = leggi_partite(stagione)
    prev_ok = _cumulato_prev_ok(stagione)

    rounds = []
    prossimo = prossimo_label = prossimo_hint = None
    prossimo_abilitato = False
    prev_completo = prev_ok
    for key, label, giornate in CHAMPIONS_STEPS:
        st = _giornate_state(df, giornate)
        rounds.append({"key": key, "label": label, **st})
        if prossimo is None and not st["esiste"]:
            prossimo, prossimo_label = key, label
            prossimo_abilitato = prev_completo
            if not prev_completo:
                prossimo_hint = "Serve il ranking cumulato della stagione precedente (36 squadre)."
        prev_completo = st["completo"]

    done_message = None
    if prossimo is None:
        done_message = "Galactic Champions Cup completa (Fasi 1, 2 e 3)."
    return {
        "stagione": stagione,
        "prev_disponibile": prev_ok,
        "rounds": rounds,
        "prossimo": prossimo,
        "prossimo_label": prossimo_label,
        "prossimo_abilitato": prossimo_abilitato,
        "prossimo_hint": prossimo_hint,
        "done_message": done_message,
    }


@app.post("/api/genera/champions-round")
def genera_champions_round(req: GeneraLeagueRequest):
    """Genera il prossimo step della Champions Cup (per ora: Fase 1 gironi)."""
    presenti = stagioni_presenti()
    stagione = req.stagione if req.stagione is not None else (max(presenti) if presenti else 0)
    df = leggi_partite(stagione)

    next_key = next_label = next_giornate = None
    prev_completo, prev_label = _cumulato_prev_ok(stagione), "ranking cumulato stagione precedente"
    for key, label, giornate in CHAMPIONS_STEPS:
        st = _giornate_state(df, giornate)
        if not st["esiste"]:
            next_key, next_label, next_giornate = key, label, giornate
            break
        prev_completo, prev_label = st["completo"], label
    if next_key is None:
        raise HTTPException(409, "La Galactic Champions Cup è già completa (Finale generata).")
    if not prev_completo:
        if next_key == "fase1":
            raise HTTPException(409, "Serve il ranking cumulato della stagione precedente (36 squadre).")
        raise HTTPException(409, f"Completa i risultati del turno precedente ({prev_label}) prima di generare {next_label}.")

    rng = random.Random(req.seed)
    if next_key == "fase1":
        righe = _genera_champions_fase1(stagione, rng)
    elif next_key == "fase2":
        righe = _genera_champions_fase2(stagione, df, rng)
    elif next_key == "ottavi":
        righe = _genera_champions_fase3_ottavi(stagione, df)
    else:  # quarti / semi / finale
        righe = _genera_champions_fase3_round(next_key, df)
    inserite = sostituisci_partite_competizione(righe, stagione, "galactic champions cup", next_giornate)
    return {"stagione": stagione, "round": next_key, "label": next_label, "partite_inserite": inserite}


# ── Galactic Silver Cup (dalla stagione 15, spec 10.19) ─────────────────────
# Gironi: le 12 eliminate nella Fase 1 della Champions Cup (5ª e 6ª di ogni
# girone), 4 fasce da 3 per ranking cumulato della stagione precedente (come la
# Fase 1 della Champions: conta solo il ranking), una squadra per fascia in
# ciascuno dei 3 gironi da 4, mai due squadre dello stesso girone della Fase 1
# insieme. Gare secche in campo neutro, niente supplementari.
# Passano le prime, le seconde e le 2 migliori terze.
# Ottavi: con le 8 eliminate nella Fase 2 della Champions (le 6 quarte e le 2
# peggiori terze), deterministici, senza sorteggio né vincoli sulle rivincite;
# gare secche in campo neutro, con supplementari e rigori:
#   A: 5ª delle terze della Fase 2 Champions – 2ª miglior terza Silver
#   B: 4ª girone A – 4ª girone D (Fase 2 Champions)
#   C: 1ª girone A – 2ª girone B (Silver)
#   D: 4ª girone B – 4ª girone E
#   E: 6ª delle terze della Fase 2 Champions – miglior terza Silver
#   F: 1ª girone B – 2ª girone C
#   G: 1ª girone C – 2ª girone A
#   H: 4ª girone C – 4ª girone F
# Le quarte restano accoppiate per girone (logica del calcio: conta la
# posizione, non i punti); le terze sono ordinate per classifica. Classifiche
# fra gironi diversi: punti, differenza reti, gol fatti, poi ranking cumulato,
# come per le migliori terze della Champions.
# Quarti A–B, C–D, E–F, G–H; semifinali (A/B)–(C/D), (E/F)–(G/H); finale.
# A..H = `ordine` 0..7: il turno dopo è sempre k → k // 2 (BRACKET_CASCATA).
SILVER = estrattore.SILVER
SILVER_TIPO = "Galactic Silver Cup"
PRIMA_STAGIONE_SILVER = 15
SILVER_STEPS = [
    ("gironi", "Gironi",           estrattore.SILVER_GIRONI),
    ("ottavi", "Ottavi di Finale", [estrattore.SILVER_OTTAVI]),
    ("quarti", "Quarti di Finale", [estrattore.SILVER_QUARTI]),
    ("semi",   "Semifinali",       [estrattore.SILVER_SEMIFINALE]),
    ("finale", "Finale",           [estrattore.SILVER_FINALE]),
]
SILVER_DOPO_GIRONI = [g for _, _, gs in SILVER_STEPS[1:] for g in gs]


def silver_prevista(stagione: int) -> bool:
    """La Galactic Silver Cup esiste dalla stagione 15 (le stagioni prima non cambiano)."""
    return stagione >= PRIMA_STAGIONE_SILVER


def _riga_silver(giornata: str, casa: str, trasf: str, ordine: int) -> dict:
    return {
        "giornata": giornata, "squadra_casa": casa, "risultato": "",
        "squadra_trasferta": trasf, "tipo": SILVER_TIPO, "ordine": ordine,
        "Competizione": SILVER, "campo": "Neutro",
    }


def _eliminate_champions_fase1(df) -> Optional[list[str]]:
    """Le 12 eliminate nella Fase 1 della Champions (5ª e 6ª di ogni girone),
    oppure None se la Fase 1 non è completa."""
    if not _giornate_state(df, CHAMPIONS_FASE1_GIORNATE)["completo"]:
        return None
    cl1 = estrattore.costruisci_classifica_galactic_champions_cup(df, fase=1)
    out = [r["SQUADRA"] for r in cl1.to_dict("records") if r["Posizione"] in (5, 6)]
    return out if len(out) == 12 else None


def _sorteggia_gironi_silver(fasce: list[list[str]], origine: dict, rng) -> list[list[str]]:
    """3 gironi da 4, una squadra per fascia (in ordine di fascia), mai due
    squadre dello stesso girone della Fase 1 della Champions nello stesso
    girone (come nella Fase 2 della Champions dalla S5). Ricerca esaustiva in
    ordine casuale: deterministica dato il seme, e trova sempre una soluzione
    quando esiste. Esiste sempre: squadre = vertici, archi = stessa fascia
    (4 triangoli disgiunti) e stessa origine (un accoppiamento, la 5ª e la 6ª
    di ogni girone); grado massimo 3 e nessun K4 (ogni squadra ha un solo arco
    d'origine), quindi per il teorema di Brooks il grafo si colora con 3
    colori, cioè con i 3 gironi."""
    ng = 3
    fasce = [list(f) for f in fasce]
    for f in fasce:
        rng.shuffle(f)
    squadre = [q for f in fasce for q in f]           # fascia per fascia
    gironi: list[list[str]] = [[] for _ in range(ng)]

    def bt(i: int) -> bool:
        if i == len(squadre):
            return True
        q, f = squadre[i], i // ng
        ordine = list(range(ng))
        rng.shuffle(ordine)
        for g in ordine:
            if len(gironi[g]) != f or any(origine[x] == origine[q] for x in gironi[g]):
                continue
            gironi[g].append(q)
            if bt(i + 1):
                return True
            gironi[g].pop()
        return False

    if not bt(0):
        raise HTTPException(500, "Sorteggio dei gironi della Silver Cup non riuscito (vincolo stesso girone "
                                 "della Fase 1 della Champions).")
    return gironi


def _genera_silver_gironi(stagione: int, df, rng) -> list:
    elim = _eliminate_champions_fase1(df)
    if elim is None:
        raise HTTPException(409, "Serve la Fase 1 della Galactic Champions Cup completa (6 gironi con tutti "
                                 "i risultati): le sue 12 eliminate formano i gironi.")
    cum_pos = {r["SQUADRA"]: r["POSIZIONE"] for r in get_ranking_cumulato(stagione - 1).get("ranking", [])}
    if any(t not in cum_pos for t in elim):
        raise HTTPException(409, f"Serve il ranking cumulato della stagione {stagione - 1} (36 squadre).")
    cl1 = estrattore.costruisci_classifica_galactic_champions_cup(df, fase=1)
    origine = {r["SQUADRA"]: r["Girone"] for r in cl1.to_dict("records")}
    elim.sort(key=lambda t: cum_pos[t])                 # migliori (cumulato) per prime
    fasce = [list(elim[f * 3:(f + 1) * 3]) for f in range(4)]
    gironi = _sorteggia_gironi_silver(fasce, origine, rng)
    sequenze = _scenari_gironi4(len(estrattore.SILVER_GIRONI), rng)
    rows = []
    for g, girone in enumerate(estrattore.SILVER_GIRONI):
        teams4 = gironi[g]                              # una squadra per fascia
        # girone all'italiana di sola andata (4 squadre → 6 partite in 3 giornate), gare secche in campo neutro
        for ordine, (i, j) in enumerate(sequenze[g]):
            rows.append(_riga_silver(girone, teams4[i], teams4[j], ordine))
    return rows


def _tabellone_silver_ottavi(stagione: int, df) -> list[tuple[str, str]]:
    """Le 8 sfide degli ottavi (A..H = ordine 0..7), dalle classifiche della
    Fase 2 della Champions e dei gironi della Silver Cup. 409 se incomplete."""
    if not _giornate_state(df, CHAMPIONS_FASE2_GIORNATE)["completo"]:
        raise HTTPException(409, "Serve la Fase 2 della Galactic Champions Cup completa: le sue 6 quarte e le "
                                 "2 peggiori terze entrano negli ottavi della Silver Cup.")
    if not _giornate_state(df, estrattore.SILVER_GIRONI)["completo"]:
        raise HTTPException(409, "Completa i risultati dei gironi della Galactic Silver Cup.")
    tb = _cumulato_tiebreak_map(stagione)
    cl2 = estrattore.costruisci_classifica_galactic_champions_cup(df, fase=2).to_dict("records")
    Q = {_girone_letter(r["Girone"]): r["SQUADRA"] for r in cl2 if r["Posizione"] == 4}
    terze_cc = [r["SQUADRA"] for r in
                estrattore.costruisci_classifica_migliori_terze_champions_cup(df, tb).to_dict("records")]
    cls = estrattore.costruisci_classifica_galactic_silver_cup(df).to_dict("records")
    P1 = {_girone_letter(r["Girone"]): r["SQUADRA"] for r in cls if r["Posizione"] == 1}
    P2 = {_girone_letter(r["Girone"]): r["SQUADRA"] for r in cls if r["Posizione"] == 2}
    terze_s = [r["SQUADRA"] for r in
               estrattore.costruisci_classifica_terze_galactic_silver_cup(df, tb).to_dict("records")]
    if len(Q) != 6 or len(terze_cc) != 6 or len(P1) != 3 or len(P2) != 3 or len(terze_s) != 3:
        raise HTTPException(409, "Classifiche incomplete: servono i 6 gironi della Fase 2 della Champions e i "
                                 "3 gironi della Silver Cup con tutti i risultati.")
    t5, t6 = terze_cc[4], terze_cc[5]          # le 2 peggiori terze della Fase 2 Champions
    s3_1, s3_2 = terze_s[0], terze_s[1]        # le 2 migliori terze della Silver Cup
    ottavi = [
        (t5, s3_2),            # A
        (Q["A"], Q["D"]),      # B
        (P1["A"], P2["B"]),    # C
        (Q["B"], Q["E"]),      # D
        (t6, s3_1),            # E
        (P1["B"], P2["C"]),    # F
        (P1["C"], P2["A"]),    # G
        (Q["C"], Q["F"]),      # H
    ]
    squadre = [q for coppia in ottavi for q in coppia]
    if len(set(squadre)) != 16:
        raise HTTPException(409, "Tabellone degli ottavi della Silver Cup non valido: una squadra compare due volte.")
    return ottavi


def _genera_silver_round(round_key: str, stagione: int, df) -> list:
    if round_key == "ottavi":
        return [_riga_silver(estrattore.SILVER_OTTAVI, a, b, o)
                for o, (a, b) in enumerate(_tabellone_silver_ottavi(stagione, df))]
    prev_g, giornata, n = {
        "quarti": (estrattore.SILVER_OTTAVI, estrattore.SILVER_QUARTI, 4),
        "semi": (estrattore.SILVER_QUARTI, estrattore.SILVER_SEMIFINALE, 2),
        "finale": (estrattore.SILVER_SEMIFINALE, estrattore.SILVER_FINALE, 1),
    }[round_key]
    w = _winners_single_by_ordine(df, prev_g)
    rows = []
    for ordine in range(n):
        a, b = w.get(2 * ordine), w.get(2 * ordine + 1)
        if a is None or b is None:
            raise HTTPException(409, f"'{prev_g}': risultati incompleti (le parità richiedono i rigori).")
        rows.append(_riga_silver(giornata, a, b, ordine))
    return rows


def _silver_mancante(key: str, stagione: int, df, prev_completo: bool, prev_label: str) -> Optional[str]:
    """Perché il turno `key` non si può ancora generare (None se si può)."""
    if key == "gironi":
        if not _cumulato_prev_ok(stagione):
            return "Serve il ranking cumulato della stagione precedente (36 squadre)."
        if _eliminate_champions_fase1(df) is None:
            return "Serve la Fase 1 della Galactic Champions Cup completa (le 12 eliminate formano i gironi)."
        return None
    if not prev_completo:
        return f"Completa i risultati del turno precedente ({prev_label})."
    if key == "ottavi" and not _giornate_state(df, CHAMPIONS_FASE2_GIORNATE)["completo"]:
        return "Serve la Fase 2 della Galactic Champions Cup completa (le 6 quarte e le 2 peggiori terze)."
    return None


@app.get("/api/genera/silver-stato")
def get_silver_stato(stagione: int):
    df = leggi_partite(stagione)
    rounds = []
    if not silver_prevista(stagione):
        for key, label, giornate in SILVER_STEPS:
            rounds.append({"key": key, "label": label, **_giornate_state(df, giornate)})
        return {"stagione": stagione, "prevista": False, "prima_stagione": PRIMA_STAGIONE_SILVER,
                "prev_disponibile": False, "rounds": rounds, "prossimo": None, "prossimo_label": None,
                "prossimo_abilitato": False, "prossimo_hint": None,
                "done_message": f"La Galactic Silver Cup si gioca dalla stagione {PRIMA_STAGIONE_SILVER}: "
                                f"nella stagione {stagione} non è prevista."}
    prossimo = prossimo_label = prossimo_hint = None
    prossimo_abilitato = False
    prev_completo, prev_label = True, ""
    for key, label, giornate in SILVER_STEPS:
        st = _giornate_state(df, giornate)
        rounds.append({"key": key, "label": label, **st})
        if prossimo is None and not st["esiste"]:
            prossimo, prossimo_label = key, label
            prossimo_hint = _silver_mancante(key, stagione, df, prev_completo, prev_label)
            prossimo_abilitato = prossimo_hint is None
        prev_completo, prev_label = st["completo"], label
    return {
        "stagione": stagione,
        "prevista": True,
        "prima_stagione": PRIMA_STAGIONE_SILVER,
        "prev_disponibile": _cumulato_prev_ok(stagione),
        "rounds": rounds,
        "prossimo": prossimo,
        "prossimo_label": prossimo_label,
        "prossimo_abilitato": prossimo_abilitato,
        "prossimo_hint": prossimo_hint,
        "done_message": "Galactic Silver Cup completa." if prossimo is None else None,
    }


@app.post("/api/genera/silver-round")
def genera_silver_round(req: GeneraLeagueRequest):
    presenti = stagioni_presenti()
    stagione = req.stagione if req.stagione is not None else (max(presenti) if presenti else 0)
    if not silver_prevista(stagione):
        raise HTTPException(409, f"La Galactic Silver Cup si gioca dalla stagione {PRIMA_STAGIONE_SILVER}: "
                                 f"nella stagione {stagione} non è prevista.")
    df = leggi_partite(stagione)
    next_key = next_label = next_giornate = None
    prev_completo, prev_label = True, ""
    for key, label, giornate in SILVER_STEPS:
        st = _giornate_state(df, giornate)
        if not st["esiste"]:
            next_key, next_label, next_giornate = key, label, giornate
            break
        prev_completo, prev_label = st["completo"], label
    if next_key is None:
        raise HTTPException(409, "La Galactic Silver Cup è già completa (Finale generata).")
    manca = _silver_mancante(next_key, stagione, df, prev_completo, prev_label)
    if manca:
        raise HTTPException(409, manca)
    if next_key == "gironi":
        righe = _genera_silver_gironi(stagione, df, random.Random(req.seed))
    else:
        righe = _genera_silver_round(next_key, stagione, df)
    inserite = sostituisci_partite_competizione(righe, stagione, SILVER, next_giornate)
    return {"stagione": stagione, "round": next_key, "label": next_label, "partite_inserite": inserite}


def _coerenza_silver(stagione: int) -> Optional[str]:
    """Dopo una correzione a mano nelle fasi a gironi della Champions o della
    Silver Cup: se i gironi o gli ottavi della Silver Cup già generati non
    corrispondono più alle classifiche, li cancella (con i turni dopo) e dice
    da dove ("gironi" o "ottavi"). Una classifica ancora incompleta non
    cancella niente: la verifica si ripete alla correzione successiva."""
    if not silver_prevista(stagione):
        return None
    df = leggi_partite(stagione)
    sc = df[df["Competizione"] == SILVER]
    if sc.empty:
        return None
    gironi = sc[sc["giornata"].isin(estrattore.SILVER_GIRONI)]
    elim = _eliminate_champions_fase1(df)
    if len(gironi) and elim is not None:
        presenti = set(gironi["squadra_casa"]) | set(gironi["squadra_trasferta"])
        if presenti != set(elim):
            elimina_partite_competizione(stagione, SILVER)
            return "gironi"
    ottavi = sc[sc["giornata"] == estrattore.SILVER_OTTAVI]
    if len(ottavi):
        try:
            attese = dict(enumerate(_tabellone_silver_ottavi(stagione, df)))
        except HTTPException:
            return None
        presenti = {int(r["ordine"]): (r["squadra_casa"], r["squadra_trasferta"]) for _, r in ottavi.iterrows()}
        if presenti != attese:
            elimina_partite_competizione(stagione, SILVER, SILVER_DOPO_GIRONI)
            return "ottavi"
    return None


# ── Intergalactic SuperCup ──────────────────────────────────────────────────
# Semifinale 1: Vincitrice Galactic League vs Vincitrice Galactic Cup
# Semifinale 2: Vincitrice Kings League vs Vincitrice Galactic Champions Cup
# Finale: vincenti delle due semifinali. Tutte gare secche, campo neutro.
# Plurivincitore: rappresenta solo il torneo più importante (League > Champions >
# Cup > Kings); lo slot liberato va alla squadra col ranking stagionale parziale
# (4 coppe, SuperCup esclusa) più alto, non già partecipante. Dalla stagione 15
# il ranking parziale contiene anche i punti della Galactic Silver Cup: vincerla
# non dà il posto (le fonti restano le 4 finali), ma la SuperCup aspetta la
# finale della Silver Cup, perché i suoi punti possono decidere i sostituti.
SUPERCUP_STEPS = [
    ("semifinali", "Semifinali", ["Semifinale SuperCup"]),
    ("finale",     "Finale",     ["Finale SuperCup"]),
]
# (competizione → giornata della finale che ne determina la vincitrice). Le
# chiavi sono i nomi delle competizioni, non sigle: Galactic Cup e Galactic
# Champions Cup sono due competizioni diverse e le sigle GC/CC si scambiano
# facilmente. Le chiavi restano interne (non sono salvate da nessuna parte).
SUPERCUP_FONTI = {
    "galactic league": "Finale League",
    "galactic champions cup": "Fase 3 - Finale",
    "galactic cup": "Finale Cup",
    "Kings League": "Final Four - Finale",
}
SUPERCUP_IMPORTANZA = ["galactic league", "galactic champions cup", "galactic cup",
                       "Kings League"]  # ordine di importanza decrescente


def _riga_supercup(giornata: str, casa: str, trasf: str, ordine: int) -> dict:
    return {
        "giornata": giornata, "squadra_casa": casa, "risultato": "",
        "squadra_trasferta": trasf, "tipo": "SuperCup", "ordine": ordine,
        "Competizione": "intergalactic supercup", "campo": "Neutro",
    }


def _vincitore_finale(df, giornata: str) -> Optional[str]:
    rows = df[df["giornata"] == giornata]
    return _winner_of_match(rows.iloc[0]) if len(rows) > 0 else None


def _supercup_pronta(df, stagione: int) -> bool:
    """True se le 4 coppe principali hanno la finale giocata (con vincitrice)
    e, dalla stagione 15, anche la Galactic Silver Cup."""
    if df.empty:
        return False
    if silver_prevista(stagione) and _vincitore_finale(df, estrattore.SILVER_FINALE) is None:
        return False
    return all(_vincitore_finale(df, g) is not None for g in SUPERCUP_FONTI.values())


def _supercup_hint(stagione: int) -> str:
    if silver_prevista(stagione):
        return ("Servono le finali giocate di League, Cup, Kings e Champions, e quella della Galactic Silver Cup "
                "(i suoi punti entrano nel ranking con cui si scelgono i sostituti).")
    return "Servono le finali giocate di League, Cup, Kings e Champions."


def _genera_supercup_semifinali(stagione: int, df, rng) -> list:
    winners = {comp: _vincitore_finale(df, g) for comp, g in SUPERCUP_FONTI.items()}
    if any(v is None for v in winners.values()):
        raise HTTPException(409, "Servono i vincitori delle 4 coppe principali (finali giocate).")
    if not _supercup_pronta(df, stagione):
        raise HTTPException(409, _supercup_hint(stagione))

    # Ogni squadra rappresenta solo il torneo più importante che ha vinto.
    team_best = {}
    for comp in SUPERCUP_IMPORTANZA:
        t = winners[comp]
        if t not in team_best:
            team_best[t] = comp

    slot_team, participants, vacant = {}, set(), []
    for comp in SUPERCUP_IMPORTANZA:
        t = winners[comp]
        if team_best[t] == comp:
            slot_team[comp] = t
            participants.add(t)
        else:
            vacant.append(comp)  # slot da riempire con un sostituto

    if vacant:
        df_r, df_max = _calcola_ranking_stagione(
            stagione, _cumulato_tiebreak_map(stagione), consenti_parziale=True
        )
        if df_r is None:
            raise HTTPException(409, "Ranking stagionale parziale non calcolabile (4 coppe complete?).")
        df_sorted = estrattore.aggiungi_posizione_e_percentuale(df_r, df_max)
        ordine_rank = df_sorted.sort_values("POSIZIONE")["SQUADRA"].tolist()
        subs = [t for t in ordine_rank if t not in participants]
        for comp in vacant:
            if not subs:
                raise HTTPException(409, "Squadre sostitute insufficienti.")
            s = subs.pop(0)
            slot_team[comp] = s
            participants.add(s)

    return [
        # SF1: League contro Galactic Cup; SF2: Kings League contro Galactic Champions Cup
        _riga_supercup("Semifinale SuperCup", slot_team["galactic league"], slot_team["galactic cup"], 0),
        _riga_supercup("Semifinale SuperCup", slot_team["Kings League"], slot_team["galactic champions cup"], 1),
    ]


def _genera_supercup_finale(df) -> list:
    w = _winners_single_by_ordine(df, "Semifinale SuperCup")
    a, b = w.get(0), w.get(1)
    if a is None or b is None:
        raise HTTPException(409, "Semifinali SuperCup incomplete (le parità richiedono i rigori).")
    return [_riga_supercup("Finale SuperCup", a, b, 0)]


@app.get("/api/genera/supercup-stato")
def get_supercup_stato(stagione: int):
    df = leggi_partite(stagione)
    prev_ok = _supercup_pronta(df, stagione)

    rounds = []
    prossimo = prossimo_label = prossimo_hint = None
    prossimo_abilitato = False
    prev_completo = prev_ok
    for key, label, giornate in SUPERCUP_STEPS:
        st = _giornate_state(df, giornate)
        rounds.append({"key": key, "label": label, **st})
        if prossimo is None and not st["esiste"]:
            prossimo, prossimo_label = key, label
            prossimo_abilitato = prev_completo
            if not prev_completo and key == "semifinali":
                prossimo_hint = _supercup_hint(stagione)
        prev_completo = st["completo"]

    done_message = None
    if prossimo is None:
        done_message = "Intergalactic SuperCup completa."
    return {
        "stagione": stagione,
        "prev_disponibile": prev_ok,
        "rounds": rounds,
        "prossimo": prossimo,
        "prossimo_label": prossimo_label,
        "prossimo_abilitato": prossimo_abilitato,
        "prossimo_hint": prossimo_hint,
        "done_message": done_message,
    }


@app.post("/api/genera/supercup-round")
def genera_supercup_round(req: GeneraLeagueRequest):
    presenti = stagioni_presenti()
    stagione = req.stagione if req.stagione is not None else (max(presenti) if presenti else 0)
    df = leggi_partite(stagione)

    next_key = next_label = next_giornate = None
    prev_completo, prev_label = _supercup_pronta(df, stagione), "finali delle 4 coppe principali"
    for key, label, giornate in SUPERCUP_STEPS:
        st = _giornate_state(df, giornate)
        if not st["esiste"]:
            next_key, next_label, next_giornate = key, label, giornate
            break
        prev_completo, prev_label = st["completo"], label
    if next_key is None:
        raise HTTPException(409, "La Intergalactic SuperCup è già completa (Finale generata).")
    if not prev_completo:
        if next_key == "semifinali":
            raise HTTPException(409, _supercup_hint(stagione))
        raise HTTPException(409, f"Completa i risultati del turno precedente ({prev_label}) prima di generare {next_label}.")

    rng = random.Random(req.seed)
    righe = _genera_supercup_semifinali(stagione, df, rng) if next_key == "semifinali" else _genera_supercup_finale(df)
    inserite = sostituisci_partite_competizione(righe, stagione, "intergalactic supercup", next_giornate)
    return {"stagione": stagione, "round": next_key, "label": next_label, "partite_inserite": inserite}


# ── Cup of 10 ───────────────────────────────────────────────────────────────
# Seeding dal ranking STAGIONALE completo (1°-10°). Richiede la stagione finita
# (tutte e 5 le competizioni principali, SuperCup inclusa).
# Ottavi: A=7v10, B=8v9 (casa al meglio classificato).
# Quarti: C=1 vs vinc(B), D=4v5, E=2 vs vinc(A), F=3v6 (casa al meglio classificato).
# Semifinali: G=C-D, H=E-F (neutro). Finale: G-H (neutro).
CUP10_STEPS = [
    ("ottavi",     "Ottavi (preliminare)", ["Ottavi Cup of 10"]),
    ("quarti",     "Quarti",               ["Quarti Cup of 10"]),
    ("semifinali", "Semifinali",           ["Semifinale Cup of 10"]),
    ("finale",     "Finale",               ["Finale Cup of 10"]),
]


def _riga_cup10(giornata: str, casa: str, trasf: str, ordine: int, neutro: bool) -> dict:
    return {
        "giornata": giornata, "squadra_casa": casa, "risultato": "",
        "squadra_trasferta": trasf, "tipo": "Cup of 10", "ordine": ordine,
        "Competizione": "cup of 10", "campo": "Neutro" if neutro else casa,
    }


def _cup10_hint(stagione: int) -> str:
    if silver_prevista(stagione):
        return "Serve la stagione completa (League, Cup, Kings, Champions, Silver Cup, SuperCup)."
    return "Serve la stagione completa (League, Cup, Kings, Champions, SuperCup)."


def _seasonal_ranking_order(stagione: int):
    """Squadre ordinate per ranking STAGIONALE completo (pos. 1 → 36), o None se
    la stagione non è completa (mancano competizioni). Dentro il controllo dei
    turni (che non scrive) si calcola una volta sola per stagione."""
    memo = _MEMO_CUMULATO.get()
    if memo is None:
        return _seasonal_ranking_order_calcolato(stagione)
    ordini = memo.setdefault("ordini_stagionali", {})
    if stagione not in ordini:
        ordini[stagione] = _seasonal_ranking_order_calcolato(stagione)
    return list(ordini[stagione]) if ordini[stagione] is not None else None


def _seasonal_ranking_order_calcolato(stagione: int):
    df_r, df_max = _calcola_ranking_stagione(stagione, _cumulato_tiebreak_map(stagione))
    if df_r is None:
        return None
    df_sorted = estrattore.aggiungi_posizione_e_percentuale(df_r, df_max).sort_values("POSIZIONE")
    return df_sorted["SQUADRA"].tolist()


def _genera_cup10_ottavi(stagione: int) -> list:
    order = _seasonal_ranking_order(stagione)
    if order is None or len(order) < 10:
        raise HTTPException(409, "Serve il ranking stagionale completo (tutte le competizioni della stagione).")
    p = lambda n: order[n - 1]  # noqa: E731  (1-based → squadra)
    return [
        _riga_cup10("Ottavi Cup of 10", p(7), p(10), 0, neutro=False),  # A: 7 vs 10
        _riga_cup10("Ottavi Cup of 10", p(8), p(9), 1, neutro=False),   # B: 8 vs 9
    ]


def _genera_cup10_quarti(stagione: int, df) -> list:
    order = _seasonal_ranking_order(stagione)
    if order is None or len(order) < 10:
        raise HTTPException(409, "Serve il ranking stagionale completo.")
    p = lambda n: order[n - 1]  # noqa: E731
    w = _winners_single_by_ordine(df, "Ottavi Cup of 10")
    wA, wB = w.get(0), w.get(1)
    if wA is None or wB is None:
        raise HTTPException(409, "Risultati degli Ottavi Cup of 10 incompleti (parità → rigori).")
    return [
        _riga_cup10("Quarti Cup of 10", p(1), wB,   0, neutro=False),  # C: 1 vs vinc(B)
        _riga_cup10("Quarti Cup of 10", p(4), p(5), 1, neutro=False),  # D: 4 vs 5
        _riga_cup10("Quarti Cup of 10", p(2), wA,   2, neutro=False),  # E: 2 vs vinc(A)
        _riga_cup10("Quarti Cup of 10", p(3), p(6), 3, neutro=False),  # F: 3 vs 6
    ]


def _genera_cup10_round(round_key: str, df) -> list:
    if round_key == "semifinali":
        prev, giornata, pairs = "Quarti Cup of 10", "Semifinale Cup of 10", [(0, 1), (2, 3)]
    else:  # finale
        prev, giornata, pairs = "Semifinale Cup of 10", "Finale Cup of 10", [(0, 1)]
    w = _winners_single_by_ordine(df, prev)
    rows = []
    for ordine, (i, j) in enumerate(pairs):
        a, b = w.get(i), w.get(j)
        if a is None or b is None:
            raise HTTPException(409, f"'{prev}': risultati incompleti (le parità richiedono i rigori).")
        rows.append(_riga_cup10(giornata, a, b, ordine, neutro=True))
    return rows


@app.get("/api/genera/cup10-stato")
def get_cup10_stato(stagione: int):
    df = leggi_partite(stagione)
    prev_ok = _seasonal_ranking_order(stagione) is not None

    rounds = []
    prossimo = prossimo_label = prossimo_hint = None
    prossimo_abilitato = False
    prev_completo = prev_ok
    for key, label, giornate in CUP10_STEPS:
        st = _giornate_state(df, giornate)
        rounds.append({"key": key, "label": label, **st})
        if prossimo is None and not st["esiste"]:
            prossimo, prossimo_label = key, label
            prossimo_abilitato = prev_completo
            if not prev_completo and key == "ottavi":
                prossimo_hint = _cup10_hint(stagione)
        prev_completo = st["completo"]

    done_message = None
    if prossimo is None:
        done_message = "Cup of 10 completa. La stagione è interamente generata! 🎉"
    return {
        "stagione": stagione,
        "prev_disponibile": prev_ok,
        "rounds": rounds,
        "prossimo": prossimo,
        "prossimo_label": prossimo_label,
        "prossimo_abilitato": prossimo_abilitato,
        "prossimo_hint": prossimo_hint,
        "done_message": done_message,
    }


@app.post("/api/genera/cup10-round")
def genera_cup10_round(req: GeneraLeagueRequest):
    presenti = stagioni_presenti()
    stagione = req.stagione if req.stagione is not None else (max(presenti) if presenti else 0)
    df = leggi_partite(stagione)

    next_key = next_label = next_giornate = None
    prev_completo, prev_label = _seasonal_ranking_order(stagione) is not None, "stagione completa"
    for key, label, giornate in CUP10_STEPS:
        st = _giornate_state(df, giornate)
        if not st["esiste"]:
            next_key, next_label, next_giornate = key, label, giornate
            break
        prev_completo, prev_label = st["completo"], label
    if next_key is None:
        raise HTTPException(409, "La Cup of 10 è già completa (Finale generata).")
    if not prev_completo:
        if next_key == "ottavi":
            raise HTTPException(409, _cup10_hint(stagione))
        raise HTTPException(409, f"Completa i risultati del turno precedente ({prev_label}) prima di generare {next_label}.")

    if next_key == "ottavi":
        righe = _genera_cup10_ottavi(stagione)
    elif next_key == "quarti":
        righe = _genera_cup10_quarti(stagione, df)
    else:  # semifinali / finale
        righe = _genera_cup10_round(next_key, df)
    inserite = sostituisci_partite_competizione(righe, stagione, "cup of 10", next_giornate)
    return {"stagione": stagione, "round": next_key, "label": next_label, "partite_inserite": inserite}


@app.get("/api/galactic-league/classifica")
def get_classifica_league(stagione: int):
    """
    Classifica League Phase (Giornate 1-8) della Galactic League per una stagione.
    Restituisce: Posizione, SQUADRA, W, D, L, PT, GF, GS, DIFF.
    """
    df = leggi_partite(stagione)
    if df.empty:
        return {"stagione": stagione, "classifica": []}
    df_cl = estrattore.costruisci_classifica_galactic_league(df)
    return {"stagione": stagione, "classifica": _df_to_records(df_cl)}


@app.get("/api/kings-league/classifica")
def get_classifica_kings_league(stagione: int):
    """
    Classifiche dei gironi Kings League (Lega A/B/C) per una stagione, con un
    campo 'colore' per ogni squadra che codifica l'esito
    (promozione/retrocessione/playout):
      verde · verde_chiaro · giallo · arancione · neutro.
    """
    df = leggi_partite(stagione)
    if df.empty:
        return {"stagione": stagione, "classifica": []}
    df_cl = estrattore.costruisci_classifica_kings_league(df)
    if df_cl is None or len(df_cl) == 0:
        return {"stagione": stagione, "classifica": []}
    colori = estrattore.costruisci_esiti_kings_league(df, df_cl)
    records = _df_to_records(df_cl)
    for r in records:
        r["colore"] = colori.get(r["SQUADRA"], "neutro")
    return {"stagione": stagione, "classifica": records}


@app.get("/api/champions-cup/classifica")
def get_classifica_champions_cup(stagione: int, fase: int = 1):
    """
    Classifiche dei gironi della Galactic Champions Cup per stagione e fase,
    con un campo 'colore' per ogni squadra.

    Fase 1 (6 gironi da 6): le migliori 4 passano alla Fase 2, le ultime 2 sono
    eliminate. Colori:
      1ª            → verde       (fascia 1 nel sorteggio della Fase 2)
      2ª-4ª         → neutro      (qualificate alla Fase 2)
      ultime 2      → arancione   (eliminate)

    Fase 2 (6 gironi da 4, gara secca):
      1ª            → verde
      2ª            → verde_chiaro
      3ª            → verde_chiaro se tra le 4 migliori terze, altrimenti arancione
      4ª            → arancione
    """
    df = leggi_partite(stagione)
    if df.empty:
        return {"stagione": stagione, "fase": fase, "classifica": []}
    df_cl = estrattore.costruisci_classifica_galactic_champions_cup(df, fase=fase)
    if df_cl is None or len(df_cl) == 0:
        return {"stagione": stagione, "fase": fase, "classifica": []}
    records = _df_to_records(df_cl)
    # Dimensione di ogni girone, per individuare le ultime 2 posizioni (Fase 1).
    size = {}
    for r in records:
        size[r["Girone"]] = max(size.get(r["Girone"], 0), r["Posizione"])
    # 4 migliori terze (Fase 2): stessa logica usata dal ranking.
    top_terze = set()
    if fase == 2:
        df_terze = estrattore.costruisci_classifica_migliori_terze_champions_cup(
            df, _cumulato_tiebreak_map(stagione)
        )
        if df_terze is not None and len(df_terze) > 0:
            top_terze = set(df_terze.head(4)["SQUADRA"])
    for r in records:
        pos, n = r["Posizione"], size[r["Girone"]]
        if fase == 1:
            r["colore"] = "verde" if pos == 1 else ("arancione" if pos >= n - 1 else "neutro")
        elif fase == 2:
            if pos == 1:
                r["colore"] = "verde"
            elif pos == 2:
                r["colore"] = "verde_chiaro"
            elif pos == 3:
                r["colore"] = "verde_chiaro" if r["SQUADRA"] in top_terze else "arancione"
            else:
                r["colore"] = "arancione"
        else:
            r["colore"] = "neutro"
    return {"stagione": stagione, "fase": fase, "classifica": records}


@app.get("/api/silver-cup/classifica")
def get_classifica_silver_cup(stagione: int):
    """
    Classifiche dei 3 gironi della Galactic Silver Cup (dalla stagione 15),
    con un campo 'colore' per ogni squadra, come la fase 2 della Champions:
      1ª, 2ª                         → verde, verde_chiaro (agli ottavi)
      3ª fra le 2 migliori terze     → verde_chiaro (agli ottavi)
      altre 3ª, 4ª                   → arancione (eliminate)
    Le terze si ordinano come nel generatore degli ottavi (stesso spareggio).
    """
    df = leggi_partite(stagione)
    if df.empty:
        return {"stagione": stagione, "classifica": []}
    df_cl = estrattore.costruisci_classifica_galactic_silver_cup(df)
    if df_cl is None or len(df_cl) == 0:
        return {"stagione": stagione, "classifica": []}
    records = _df_to_records(df_cl)
    terze = estrattore.costruisci_classifica_terze_galactic_silver_cup(df, _cumulato_tiebreak_map(stagione))
    top_terze = set(terze.head(2)["SQUADRA"]) if terze is not None and len(terze) > 0 else set()
    for r in records:
        pos = r["Posizione"]
        if pos == 1:
            r["colore"] = "verde"
        elif pos == 2:
            r["colore"] = "verde_chiaro"
        elif pos == 3:
            r["colore"] = "verde_chiaro" if r["SQUADRA"] in top_terze else "arancione"
        else:
            r["colore"] = "arancione"
    return {"stagione": stagione, "classifica": records}


def _calcola_raggiungimenti(competizione: str, stages: dict,
                            finale_giornata: str, sort_keys: list,
                            filter_key: str) -> list:
    """
    Statistiche cumulate (su TUTTE le stagioni) di una competizione a
    eliminazione: per ogni squadra conta quante volte ha raggiunto ciascuno
    `stage` (= ha disputato almeno una partita di quel turno) e quante volte
    ha vinto il titolo (vincitrice di `finale_giornata`).

    - stages: dict {chiave_stage: [label giornata, ...]}
    - sort_keys: ordine di ordinamento (desc) prima del nome
    - filter_key: include solo le squadre con quello stage > 0
    """
    keys = list(stages.keys())
    stats: dict[str, dict] = {}

    def ensure(team: str) -> dict:
        if team not in stats:
            stats[team] = {"SQUADRA": team, "vittorie": 0, **{k: 0 for k in keys}}
        return stats[team]

    for s in stagioni_presenti():
        df = leggi_partite(s)
        if df.empty:
            continue
        comp = df[df["Competizione"] == competizione]
        if comp.empty:
            continue
        for stage, giornate in stages.items():
            sub = comp[comp["giornata"].isin(giornate)]
            teams = set(sub["squadra_casa"]) | set(sub["squadra_trasferta"])
            for t in teams:
                if t is None or (isinstance(t, float) and pd.isna(t)):
                    continue
                ensure(t)[stage] += 1
        finale = comp[comp["giornata"] == finale_giornata]
        if len(finale) > 0:
            w = _winner_of_match(finale.iloc[0])
            if w:
                ensure(w)["vittorie"] += 1

    risultato = [v for v in stats.values() if v.get(filter_key, 0) > 0]
    risultato.sort(key=lambda r: tuple(-r[k] for k in sort_keys) + (r["SQUADRA"],))
    return risultato


@app.get("/api/galactic-league/raggiungimenti")
def get_raggiungimenti_league():
    """
    Fase a eliminazione Galactic League, cumulato su tutte le stagioni.
    Solo squadre arrivate almeno una volta agli Ottavi.
    """
    stages = {
        "ottavi":     ["Ottavi League - Andata", "Ottavi League - Ritorno"],
        "quarti":     ["Quarti League - Andata", "Quarti League - Ritorno"],
        "semifinali": ["Semifinale League - Andata", "Semifinale League - Ritorno"],
        "finali":     ["Finale League"],
    }
    risultato = _calcola_raggiungimenti(
        "galactic league", stages, "Finale League",
        ["vittorie", "finali", "semifinali", "quarti", "ottavi"], "ottavi",
    )
    return {"raggiungimenti": risultato}


@app.get("/api/galactic-league/raggiungimenti-posizione")
def get_raggiungimenti_posizione_league():
    """
    Per ogni posizione della fase a gironi (League Phase, 1..24) della Galactic
    League, quante volte — cumulato su tutte le stagioni — la squadra che
    occupava quella posizione ha raggiunto ciascuna fase a eliminazione
    (ottavi, quarti, semifinali, finali) e quante volte ha vinto il titolo.
    """
    stages = {
        "ottavi":     ["Ottavi League - Andata", "Ottavi League - Ritorno"],
        "quarti":     ["Quarti League - Andata", "Quarti League - Ritorno"],
        "semifinali": ["Semifinale League - Andata", "Semifinale League - Ritorno"],
        "finali":     ["Finale League"],
    }
    keys = list(stages.keys())
    MAX_POS = 24
    per_pos = {
        p: {"posizione": p, "vittorie": 0, **{k: 0 for k in keys}}
        for p in range(1, MAX_POS + 1)
    }

    for s in stagioni_presenti():
        df = leggi_partite(s)
        if df.empty:
            continue
        comp = df[df["Competizione"] == "galactic league"]
        if comp.empty:
            continue
        # Mappa squadra → posizione nella League Phase di questa stagione.
        df_cl = estrattore.costruisci_classifica_galactic_league(df)
        pos_of = {}
        if df_cl is not None and len(df_cl) > 0:
            for _, cr in df_cl.iterrows():
                pos_of[cr["SQUADRA"]] = int(cr["Posizione"])
        # Per ogni fase, le squadre che vi hanno disputato almeno una partita.
        for stage, giornate in stages.items():
            sub = comp[comp["giornata"].isin(giornate)]
            teams = set(sub["squadra_casa"]) | set(sub["squadra_trasferta"])
            for t in teams:
                if t is None or (isinstance(t, float) and pd.isna(t)):
                    continue
                p = pos_of.get(t)
                if p in per_pos:
                    per_pos[p][stage] += 1
        # Vincitrice della finale.
        finale = comp[comp["giornata"] == "Finale League"]
        if len(finale) > 0:
            w = _winner_of_match(finale.iloc[0])
            p = pos_of.get(w) if w else None
            if p in per_pos:
                per_pos[p]["vittorie"] += 1

    return {"raggiungimenti": [per_pos[p] for p in range(1, MAX_POS + 1)]}


@app.get("/api/galactic-cup/raggiungimenti")
def get_raggiungimenti_cup():
    """
    Fase a eliminazione Galactic Cup, cumulato su tutte le stagioni.
    Mappatura turni → step: Turno 2 = Sedicesimi (32 squadre), Ottavi di Finale
    = Ottavi (16), Quarti/Semifinale (andata-ritorno), Finale Cup.
    Il Turno 1 è preliminare e non è uno step con nome.
    Solo squadre arrivate almeno una volta ai Sedicesimi.
    """
    stages = {
        "sedicesimi": ["Turno 2"],
        "ottavi":     ["Ottavi di Finale"],
        "quarti":     ["Quarti di Finale - Andata", "Quarti di Finale - Ritorno"],
        "semifinali": ["Semifinale - Andata", "Semifinale - Ritorno"],
        "finali":     ["Finale Cup"],
    }
    risultato = _calcola_raggiungimenti(
        "galactic cup", stages, "Finale Cup",
        ["vittorie", "finali", "semifinali", "quarti", "ottavi", "sedicesimi"],
        "sedicesimi",
    )
    return {"raggiungimenti": risultato}


@app.get("/api/champions-cup/raggiungimenti")
def get_raggiungimenti_champions_cup():
    """
    Fase a eliminazione (Fase 3) della Galactic Champions Cup, cumulato su tutte
    le stagioni. Tutte gare secche: Ottavi → Quarti → Semifinale → Finale.
    Solo squadre arrivate almeno una volta agli ottavi.
    """
    stages = {
        "ottavi":     ["Fase 3 - Ottavi di Finale"],
        "quarti":     ["Fase 3 - Quarti di Finale"],
        "semifinali": ["Fase 3 - Semifinale"],
        "finali":     ["Fase 3 - Finale"],
    }
    risultato = _calcola_raggiungimenti(
        "galactic champions cup", stages, "Fase 3 - Finale",
        ["vittorie", "finali", "semifinali", "quarti", "ottavi"], "ottavi",
    )
    return {"raggiungimenti": risultato}


@app.get("/api/partite/conteggi")
def conteggi_partite(stagione: int):
    """
    Conteggio partite + vincitrice (se identificabile) per ogni Competizione
    di una stagione. Usato per popolare le card della vista 'Competizioni'.
    """
    df = leggi_partite(stagione)
    if df.empty:
        return {"stagione": stagione, "conteggi": {}}

    conteggi = {}
    for comp, group in df.groupby("Competizione"):
        vincitrice = None
        finale_giornata = COMPETIZIONE_FINALI.get(comp)
        if finale_giornata:
            finale_rows = group[group["giornata"] == finale_giornata]
            if len(finale_rows) > 0:
                vincitrice = _winner_of_match(finale_rows.iloc[0])
        conteggi[str(comp)] = {
            "partite": int(len(group)),
            "vincitrice": vincitrice,
        }
    return {"stagione": stagione, "conteggi": conteggi}


@app.get("/api/partite")
def get_partite(stagione: int, competizione: Optional[str] = None):
    """
    Lista partite di una stagione, opzionalmente filtrata per Competizione.
    """
    df = leggi_partite(stagione)
    if competizione:
        df = df[df["Competizione"] == competizione]
    if df.empty:
        return {"stagione": stagione, "competizione": competizione, "partite": []}

    # Pandas può avere NaN/NaT/numpy types — convertiamo in tipi Python puliti
    records = df.to_dict("records")
    cleaned = []
    for r in records:
        row = {}
        for k, v in r.items():
            if v is None or (isinstance(v, float) and math.isnan(v)) or pd.isna(v):
                row[k] = None
            else:
                row[k] = v
        cleaned.append(row)
    return {"stagione": stagione, "competizione": competizione, "partite": ordina_gironi_a_giornate(cleaned)}


def _df_to_records(df: pd.DataFrame) -> list:
    """Converte un DataFrame in lista di dict puliti per JSON (NaN → None)."""
    out = []
    for r in df.to_dict("records"):
        row = {}
        for k, v in r.items():
            if v is None or (isinstance(v, float) and math.isnan(v)) or pd.isna(v):
                row[k] = None
            else:
                row[k] = v
        out.append(row)
    return out


def _calcola_ranking_stagione(stagione: int, thirds_tiebreak: Optional[dict] = None,
                              consenti_parziale: bool = False):
    """
    Calcola il ranking completo di una singola stagione.
    Restituisce (df_ranking, df_ranking_max) oppure (None, None) se la
    stagione non è caricata.

    `thirds_tiebreak`: mappa {SQUADRA: ranking_cumulato} usata come ultimo
    spareggio per le "migliori terze" della Champions Cup. Se None (default,
    es. quando chiamata dal calcolo del cumulato stesso) si usa la logica base
    senza il tiebreak cumulato → nessuna ricorsione.
    """
    df_partite = leggi_partite(stagione)
    if df_partite.empty:
        return None, None

    # Una stagione produce un ranking stagionale SOLO se contiene tutte le 5
    # competizioni che vi concorrono. Le stagioni parziali (es. generate dalla
    # sezione "Genera Stagione" ma non ancora complete) non hanno un ranking
    # stagionale: ritorniamo (None, None) e tutti i chiamati le saltano.
    # (Cup of 8/10 non concorre al ranking, quindi non è richiesta.)
    # `consenti_parziale=True` salta questa guardia: usato per il ranking
    # parziale al termine delle 4 coppe (SuperCup esclusa) per la SuperCup.
    if not consenti_parziale:
        COMP_RICHIESTE_RANKING = {
            "galactic league", "galactic cup", "Kings League",
            "galactic champions cup", "intergalactic supercup",
        }
        comp_presenti = set(df_partite["Competizione"].dropna().unique())
        if not COMP_RICHIESTE_RANKING.issubset(comp_presenti):
            return None, None
        # Dalla stagione 15 anche la Galactic Silver Cup, finita (la Cup of 10
        # si sorteggia dal ranking completo).
        if silver_prevista(stagione) and _vincitore_finale(df_partite, estrattore.SILVER_FINALE) is None:
            return None, None

    df_class_league = estrattore.costruisci_classifica_galactic_league(df_partite)
    df_r_league    = estrattore.costruisci_ranking_galactic_league(df_partite, df_class_league)
    df_r_cup       = estrattore.costruisci_ranking_galactic_cup(df_partite, df_class_league)
    df_r_kings     = estrattore.costruisci_ranking_kings_league(df_partite, df_class_league)
    df_r_champions = estrattore.costruisci_ranking_galactic_champions_cup(df_partite, df_class_league, thirds_tiebreak)
    df_r_supercup  = estrattore.costruisci_ranking_intergalactic_supercup(df_partite, df_class_league)
    # Galactic Silver Cup: 0 per tutte nelle stagioni senza. Il massimo teorico
    # (denominatore della percentuale) non la contiene: il miglior percorso passa
    # dalla fase finale della Champions, e i due percorsi si escludono.
    df_r_silver    = estrattore.costruisci_ranking_galactic_silver_cup(df_partite, df_class_league)

    df_ranking = (df_r_league
                  .merge(df_r_cup,       on="SQUADRA")
                  .merge(df_r_kings,     on="SQUADRA")
                  .merge(df_r_champions, on="SQUADRA")
                  .merge(df_r_supercup,  on="SQUADRA")
                  .merge(df_r_silver,    on="SQUADRA"))
    df_ranking = estrattore.aggiungi_totale_ranking(df_ranking)

    df_ranking_max = estrattore.aggiungi_totale_ranking(
        estrattore.costruisci_ranking_max(df_partite)
    )
    return df_ranking, df_ranking_max


def _cumulato_tiebreak_map(stagione: int, cumulato_di=None) -> dict:
    """
    Mappa {SQUADRA: ranking_cumulato} fino alla stagione PRECEDENTE, usata come
    ultimo spareggio per le migliori terze della Champions Cup.
    Vuota per la stagione 1 (nessuna stagione precedente). Il cumulato è
    calcolato in modalità "base" (le sue chiamate interne a
    _calcola_ranking_stagione non applicano questo tiebreak) → niente ricorsione.
    `cumulato_di`: di norma get_ranking_cumulato; gli endpoint di lettura
    passano il cumulato già calcolato nella richiesta (_RankingLettura).
    """
    if stagione <= 1:
        return {}
    try:
        cum = (cumulato_di or get_ranking_cumulato)(stagione - 1)
        return {r["SQUADRA"]: r.get("TOTALE", 0.0) for r in cum.get("ranking", [])}
    except Exception:
        return {}


@app.get("/api/ranking")
def get_ranking(stagione: int):
    """
    Ranking stagionale completo: 36 squadre con punteggio per competizione,
    totale, posizione (1..36) e percentuale rispetto al massimo teorico.
    """
    df_ranking, df_ranking_max = _calcola_ranking_stagione(
        stagione, _cumulato_tiebreak_map(stagione)
    )
    if df_ranking is None:
        return {"stagione": stagione, "ranking": [], "max": None}

    df_ranking = estrattore.aggiungi_posizione_e_percentuale(df_ranking, df_ranking_max)
    return {
        "stagione": stagione,
        "ranking": _df_to_records(df_ranking),
        "max":     _df_to_records(df_ranking_max)[0] if not df_ranking_max.empty else None,
    }


# Pesi per il ranking cumulato: stagione corrente fino a 4 stagioni precedenti
PESI_CUMULATO = [1.0, 0.9, 0.8, 0.7, 0.6]


@app.get("/api/ranking/cumulato")
def get_ranking_cumulato(stagione: int):
    """
    Ranking cumulato pesato sulle ultime 5 stagioni (corrente + 4 precedenti).
    Pesi: corrente × 1.0, precedente × 0.9, ..., 4-anni-fa × 0.6.
    Disponibile da stagione 2 in poi (in S1 ha un solo addendo).
    """
    memo = _MEMO_CUMULATO.get()
    if memo is not None and stagione <= memo["fino_a"]:
        if stagione not in memo["valori"]:
            memo["valori"][stagione] = _cumulato_da_ranking(stagione, _calcola_ranking_stagione)
        return copy.deepcopy(memo["valori"][stagione])
    return _cumulato_da_ranking(stagione, _calcola_ranking_stagione)


# Memoria del cumulato per il controllo dei turni: vale solo per le stagioni
# fino a `fino_a`, che il controllo non può cambiare (precedenti a quelle
# toccate), e solo dentro il blocco `with _memo_cumulato(...)`. Nello stesso
# blocco anche l'ordine del ranking stagionale (_seasonal_ranking_order): il
# blocco avvolge solo il controllo, che non scrive.
_MEMO_CUMULATO: ContextVar = ContextVar("memo_cumulato", default=None)


@contextmanager
def _memo_cumulato(fino_a: int):
    if _MEMO_CUMULATO.get() is not None:
        yield
        return
    tok = _MEMO_CUMULATO.set({"fino_a": fino_a, "valori": {}})
    try:
        yield
    finally:
        _MEMO_CUMULATO.reset(tok)


def _cumulato_da_ranking(stagione: int, ranking_di) -> dict:
    """La regola del ranking cumulato, in un posto solo. `ranking_di(s)` dà
    (df_ranking, df_ranking_max) della stagione s nella versione base (senza
    spareggio cumulato delle terze, che dipende a sua volta dal cumulato):
    get_ranking_cumulato passa _calcola_ranking_stagione, gli endpoint di
    lettura i ranking già calcolati nella richiesta (_RankingLettura)."""
    if stagione < 1:
        raise HTTPException(400, "stagione deve essere >= 1")

    # Stagioni effettivamente da considerare (non sotto la 1)
    stagioni_incluse = []  # lista di (stagione_n, peso)
    for i, peso in enumerate(PESI_CUMULATO):
        s = stagione - i
        if s >= 1:
            stagioni_incluse.append((s, peso))
    # ordine: dalla più vecchia alla corrente (utile per la UI)
    stagioni_incluse.reverse()

    # Carica ranking di ogni stagione (solo TOTALE per squadra)
    per_squadra: dict[str, dict[str, float]] = {}  # team -> {f"S{n}": totale}
    pesi_per_stagione: dict[int, float] = {s: p for s, p in stagioni_incluse}
    stagioni_caricate = []

    for s, _peso in stagioni_incluse:
        df_r, _ = ranking_di(s)
        if df_r is None:
            continue  # stagione non in DB
        stagioni_caricate.append(s)
        for _, row in df_r.iterrows():
            team = row["SQUADRA"]
            tot  = float(row["TOTALE"])
            per_squadra.setdefault(team, {})[f"S{s}"] = round(tot, 2)

    # Calcola il totale pesato per squadra
    risultato = []
    for team, dati in per_squadra.items():
        totale = 0.0
        for s in stagioni_caricate:
            totale += dati.get(f"S{s}", 0.0) * pesi_per_stagione[s]
        risultato.append({
            "SQUADRA": team,
            **{f"S{s}": dati.get(f"S{s}", 0.0) for s in stagioni_caricate},
            "TOTALE": round(totale, 2),
        })

    # Ordina per TOTALE desc.
    # Tie-break (anche a parità di valore arrotondato): punteggio della
    # stagione più recente desc, poi precedente, e così via.
    # Tie-break finale: nome alfabetico per stabilità.
    stagioni_dal_recente = list(reversed(stagioni_caricate))

    def sort_key(r):
        key = [-r["TOTALE"]]
        for s in stagioni_dal_recente:
            v = r.get(f"S{s}", 0)
            key.append(-float(v) if isinstance(v, (int, float)) else 0)
        key.append(r["SQUADRA"])
        return tuple(key)

    risultato.sort(key=sort_key)
    for i, r in enumerate(risultato, start=1):
        r["POSIZIONE"] = i

    return {
        "stagione": stagione,
        "stagioni_incluse": [
            {"stagione": s, "peso": pesi_per_stagione[s]} for s in stagioni_caricate
        ],
        "ranking": risultato,
    }


@app.get("/api/squadre/stats")
def get_squadre_stats(stagione: int):
    """
    Per ogni squadra (36 canoniche), statistiche aggregate della stagione su
    TUTTE le competizioni: V/P/S, gol fatti/subiti, punteggio ranking.
    I match decisi ai rigori contano come pareggio per V/P/S.
    Ordine: alfabetico per squadra.
    """
    df = leggi_partite(stagione)
    stats: dict[str, dict] = {
        sq: {"SQUADRA": sq, "V": 0, "P": 0, "S": 0, "GF": 0, "GS": 0, "PTS": 0.0}
        for sq in sorted(estrattore.SQUADRE_CANONICHE)
    }

    if not df.empty:
        for _, row in df.iterrows():
            ris = str(row["risultato"]).strip()
            m = re.match(r"^(\d+)-(\d+)", ris)
            if not m:
                continue
            gc, gt = int(m.group(1)), int(m.group(2))
            casa = row["squadra_casa"]
            trasf = row["squadra_trasferta"]

            if casa in stats:
                stats[casa]["GF"] += gc
                stats[casa]["GS"] += gt
            if trasf in stats:
                stats[trasf]["GF"] += gt
                stats[trasf]["GS"] += gc

            if gc > gt:
                if casa in stats:  stats[casa]["V"]  += 1
                if trasf in stats: stats[trasf]["S"] += 1
            elif gc < gt:
                if casa in stats:  stats[casa]["S"]  += 1
                if trasf in stats: stats[trasf]["V"] += 1
            else:
                if casa in stats:  stats[casa]["P"]  += 1
                if trasf in stats: stats[trasf]["P"] += 1

    # Punteggio ranking stagionale (versione ufficiale, come /api/ranking)
    df_r, _ = _calcola_ranking_stagione(stagione, _cumulato_tiebreak_map(stagione))
    if df_r is not None:
        for _, row in df_r.iterrows():
            sq = row["SQUADRA"]
            if sq in stats:
                stats[sq]["PTS"] = round(float(row["TOTALE"]), 2)

    squadre = list(stats.values())
    return {"stagione": stagione, "squadre": squadre}


def _vincitori_competizioni(stagione: int) -> dict:
    """Per ogni competizione di una stagione, ritorna il vincitore (se identificabile)."""
    df = leggi_partite(stagione)
    out = {}
    if df.empty:
        return out
    for comp, group in df.groupby("Competizione"):
        finale_giornata = COMPETIZIONE_FINALI.get(comp)
        if not finale_giornata:
            continue
        finale_rows = group[group["giornata"] == finale_giornata]
        if len(finale_rows) > 0:
            out[str(comp)] = _winner_of_match(finale_rows.iloc[0])
    return out


def _vps_squadra_stagione(stagione: int, squadra: str) -> dict:
    """V/P/S per una squadra in una stagione (rigori → pareggio)."""
    df = leggi_partite(stagione)
    out = {"V": 0, "P": 0, "S": 0}
    if df.empty:
        return out
    for _, row in df.iterrows():
        casa = row["squadra_casa"]
        trasf = row["squadra_trasferta"]
        if casa != squadra and trasf != squadra:
            continue
        ris = str(row["risultato"]).strip()
        m = re.match(r"^(\d+)-(\d+)", ris)
        if not m:
            continue
        gc, gt = int(m.group(1)), int(m.group(2))
        is_home = casa == squadra
        if gc == gt:
            out["P"] += 1
        elif (gc > gt) == is_home:
            out["V"] += 1
        else:
            out["S"] += 1
    return out


def _comp_key_trofeo(comp: str) -> str:
    """Normalizza 'cup of 8' / 'cup of 10' → 'cup' per il conteggio trofei."""
    return "cup" if comp in ("cup of 8", "cup of 10") else comp


# Punti "Star Points" per ogni trofeo/medaglia
STAR_POINTS_TROFEI = {
    "galactic league":          5.00,
    "galactic cup":             2.50,
    "Kings League":             2.00,
    "galactic champions cup":   3.75,
    "intergalactic supercup":   0.75,
    "galactic silver cup":      0.50,
    "cup":                      1.25,
}
STAR_POINTS_MEDAGLIE = {
    "oro":     0.25,
    "argento": 0.10,
    "bronzo":  0.05,
}


def _calcola_star_points(trofei: dict, medaglie: dict) -> float:
    tot = 0.0
    for k, n in trofei.items():
        tot += n * STAR_POINTS_TROFEI.get(k, 0.0)
    for k, n in medaglie.items():
        tot += n * STAR_POINTS_MEDAGLIE.get(k, 0.0)
    return round(tot, 2)


MEMORIA_RANKING_ATTIVA = True       # i test la spengono (conftest), salvo i suoi


class _MemoriaRanking:
    """Ranking stagionali già calcolati, riusati FRA le richieste di lettura.

    Ogni valore è legato all'impronta del contenuto di tutta la tabella
    `partite` (db.impronta_partite): una scrittura qualsiasi, anche da fuori
    dall'app, cambia l'impronta e i valori vecchi non si usano più. Si tengono
    le ultime due impronte (una richiesta può leggere dentro una transazione di
    scrittura mentre un'altra legge i dati confermati). Chi legge riceve una
    copia: nessuno può modificare ciò che è in memoria.
    """

    GENERAZIONI = 2

    def __init__(self):
        import threading
        from collections import OrderedDict
        self._lock = threading.Lock()
        self._gen: "OrderedDict[tuple, dict]" = OrderedDict()

    def svuota(self) -> None:
        with self._lock:
            self._gen.clear()

    def prendi(self, impronta, chiave, calcola):
        if impronta is None:
            return calcola()
        with self._lock:
            valori = self._gen.get(impronta)
            if valori is not None and chiave in valori:
                return copy.deepcopy(valori[chiave])
        valore = calcola()
        with self._lock:
            valori = self._gen.setdefault(impronta, {})
            self._gen.move_to_end(impronta)
            while len(self._gen) > self.GENERAZIONI:
                self._gen.popitem(last=False)
            valori[chiave] = copy.deepcopy(valore)
        return valore


_MEMORIA_RANKING = _MemoriaRanking()


class _RankingLettura:
    """Ranking stagionali calcolati una volta sola dentro UNA richiesta di
    lettura (albo d'oro, storico Cup e SuperCup, cumulato squadre e squadra),
    che altrimenti ricalcolerebbero lo stesso ranking decine di volte.

    Fra una richiesta e l'altra i ranking passano da _MEMORIA_RANKING, legata
    all'impronta delle partite letta all'inizio della richiesta: dopo una
    scrittura si ricalcola tutto. Le regole non sono replicate qui:
    il ranking ufficiale è _calcola_ranking_stagione con lo spareggio delle
    terze di _cumulato_tiebreak_map (come /api/ranking e i sorteggi), il
    cumulato è _cumulato_da_ranking (come /api/ranking/cumulato).
    """

    def __init__(self):
        self._base: dict[int, tuple] = {}
        self._ufficiale: dict[int, tuple] = {}
        self._ordinato: dict[int, object] = {}
        self._vincitori: dict[int, dict] = {}
        self._cumulato: dict[int, dict] = {}
        from src.db import impronta_partite
        self._impronta = impronta_partite() if MEMORIA_RANKING_ATTIVA else None

    def _memoria(self, chiave, calcola):
        return _MEMORIA_RANKING.prendi(self._impronta, chiave, calcola)

    def base(self, s: int):
        """(df_ranking, df_ranking_max) senza spareggio cumulato delle terze:
        serve solo come addendo del cumulato (vedi _cumulato_da_ranking)."""
        if s not in self._base:
            self._base[s] = self._memoria(("base", s), lambda: _calcola_ranking_stagione(s))
        return self._base[s]

    def ufficiale(self, s: int):
        """(df_ranking, df_ranking_max) nella versione ufficiale, come /api/ranking."""
        if s not in self._ufficiale:
            self._ufficiale[s] = self._memoria(
                ("ufficiale", s),
                lambda: _calcola_ranking_stagione(s, _cumulato_tiebreak_map(s, self.cumulato)))
        return self._ufficiale[s]

    def ordinato(self, s: int):
        """Ranking ufficiale con POSIZIONE e PERCENTUALE, o None se la stagione non ha ranking."""
        if s not in self._ordinato:
            df_r, df_max = self.ufficiale(s)
            self._ordinato[s] = (
                None if df_r is None
                else estrattore.aggiungi_posizione_e_percentuale(df_r, df_max)
            )
        return self._ordinato[s]

    def posizione(self, s: int, squadra: str) -> Optional[int]:
        """Posizione della squadra nel ranking stagionale della stessa stagione,
        usata come posizione di qualifica per i tornei a invito di fine stagione
        (Cup of 8/10). None se la stagione non ha ranking o la squadra manca."""
        df_sorted = self.ordinato(s)
        if df_sorted is None:
            return None
        match = df_sorted[df_sorted["SQUADRA"] == squadra]
        if len(match) > 0:
            return int(match.iloc[0]["POSIZIONE"])
        return None

    def vincitori(self, s: int) -> dict:
        if s not in self._vincitori:
            self._vincitori[s] = self._memoria(("vincitori", s), lambda: _vincitori_competizioni(s))
        return self._vincitori[s]

    def vps(self, s: int, squadra: str) -> dict:
        """V/P/S della squadra nella stagione (_vps_squadra_stagione), dalla memoria."""
        return self._memoria(("vps", s, squadra), lambda: _vps_squadra_stagione(s, squadra))

    def cumulato(self, stagione: int) -> dict:
        """Come get_ranking_cumulato(stagione), dai ranking già calcolati.
        Il dizionario è condiviso dentro la richiesta: i chiamanti lo leggono soltanto."""
        if stagione not in self._cumulato:
            self._cumulato[stagione] = _cumulato_da_ranking(stagione, self.base)
        return self._cumulato[stagione]


@app.get("/api/cumulato/squadre")
def get_cumulato_squadre(stagione_max: Optional[int] = None):
    """
    Statistiche cumulate per ogni squadra calcolate sulle stagioni <= stagione_max:
    - trofei vinti per competizione
    - medaglie: numero di volte 1°/2°/3° nel ranking stagionale
    - cumulato_attuale: punteggio ranking cumulato calcolato a stagione_max
    Se stagione_max è omesso, usa la stagione più recente caricata.
    """
    return _cumulato_squadre(stagione_max, _RankingLettura())


def _cumulato_squadre(stagione_max: Optional[int], rl: "_RankingLettura") -> dict:
    """Corpo di get_cumulato_squadre, con i ranking della richiesta in `rl`."""
    stagioni_all = stagioni_presenti()
    stats = {
        sq: {
            "SQUADRA": sq,
            "trofei": {
                "galactic league": 0,
                "galactic cup": 0,
                "Kings League": 0,
                "galactic champions cup": 0,
                "intergalactic supercup": 0,
                "galactic silver cup": 0,
                "cup": 0,
            },
            "medaglie": {"oro": 0, "argento": 0, "bronzo": 0},
            "totale_trofei": 0,
            "cumulato_attuale": 0.0,
            "posizione_cumulato": None,
            "star_points": 0.0,
        }
        for sq in sorted(estrattore.SQUADRE_CANONICHE)
    }

    if not stagioni_all:
        return {"stagioni": [], "stagione_corrente": None, "squadre": list(stats.values())}

    if stagione_max is None or stagione_max > max(stagioni_all):
        stagione_max = max(stagioni_all)

    stagioni = [s for s in stagioni_all if s <= stagione_max]

    for s in stagioni:
        # Trofei: vincitori delle competizioni (7 dalla stagione 15)
        for comp, winner in rl.vincitori(s).items():
            if winner and winner in stats:
                k = _comp_key_trofeo(comp)
                if k in stats[winner]["trofei"]:
                    stats[winner]["trofei"][k] += 1

        # Medaglie: top 3 del ranking stagionale
        df_sorted = rl.ordinato(s)
        if df_sorted is not None:
            for _, row in df_sorted.iterrows():
                pos = int(row["POSIZIONE"])
                sq = row["SQUADRA"]
                if sq not in stats:
                    continue
                if pos == 1:
                    stats[sq]["medaglie"]["oro"] += 1
                elif pos == 2:
                    stats[sq]["medaglie"]["argento"] += 1
                elif pos == 3:
                    stats[sq]["medaglie"]["bronzo"] += 1

    # Totale trofei (somma delle competizioni) e Star Points
    for sq in stats:
        stats[sq]["totale_trofei"] = sum(stats[sq]["trofei"].values())
        stats[sq]["star_points"] = _calcola_star_points(
            stats[sq]["trofei"], stats[sq]["medaglie"]
        )

    # Cumulato attuale = cumulato calcolato a stagione_max
    last_s = stagione_max
    cum = rl.cumulato(last_s)
    for r in cum.get("ranking", []):
        sq = r["SQUADRA"]
        if sq in stats:
            stats[sq]["cumulato_attuale"] = r["TOTALE"]
            stats[sq]["posizione_cumulato"] = r.get("POSIZIONE")

    return {
        "stagioni": stagioni_all,
        "stagione_corrente": last_s,
        "squadre": list(stats.values()),
    }


@app.get("/api/cumulato/squadra/{nome}")
def get_cumulato_squadra(nome: str):
    """
    Drill-down di una squadra: per ogni stagione caricata restituisce
    V/P/S, punteggio ranking, posizione ranking, numero di titoli vinti.
    """
    nome = _mappa_nomi_pubblici().squadra_interna(nome)    # l'interfaccia mostra (e rimanda) il nome pubblico
    if nome not in estrattore.SQUADRE_CANONICHE:
        raise HTTPException(404, f"Squadra '{nome}' non riconosciuta")

    stagioni = stagioni_presenti()
    rl = _RankingLettura()
    rows = []
    for s in stagioni:
        vps = rl.vps(s, nome)

        pts = None
        pos = None
        df_sorted = rl.ordinato(s)
        if df_sorted is not None:
            match = df_sorted[df_sorted["SQUADRA"] == nome]
            if len(match) > 0:
                pts = round(float(match.iloc[0]["TOTALE"]), 2)
                pos = int(match.iloc[0]["POSIZIONE"])

        vincitori = _vincitori_competizioni(s)
        titoli = [comp for comp, w in vincitori.items() if w == nome]

        rows.append({
            "stagione": s,
            "V": vps["V"],
            "P": vps["P"],
            "S": vps["S"],
            "PTS": pts,
            "POS": pos,
            "titoli": len(titoli),
            "titoli_dettaglio": titoli,
        })

    return {"squadra": nome, "stagioni": rows}


def _loser_of_match(row) -> Optional[str]:
    """Sconfitta di un singolo match (None se finisce in parità senza rigori)."""
    w = _winner_of_match(row)
    if w is None:
        return None
    if w == row["squadra_casa"]:
        return row["squadra_trasferta"]
    if w == row["squadra_trasferta"]:
        return row["squadra_casa"]
    return None


def _flip_risultato(ris: str) -> str:
    """Inverte tutti i pair X-Y nel risultato (gestisce supplementari e rigori).
    Es. '1-2 [0-1] (3-4)' → '2-1 [1-0] (4-3)'.
    """
    return re.sub(r"(\d+)-(\d+)", lambda m: f"{m.group(2)}-{m.group(1)}", ris)


class RitornoInParita(ValueError):
    """Sfida andata/ritorno con l'aggregato in parità e il ritorno senza rigori:
    il risultato è incoerente (doveva andare ai supplementari e, se ancora pari,
    ai rigori). Nessun vincitore si sceglie: chi chiama blocca l'avanzamento."""


def _aggregato_vincitore(andata_row, ritorno_row) -> Optional[str]:
    """
    Vincitore di una sfida andata/ritorno calcolato sull'aggregato (gol dei
    supplementari compresi, nessuna regola dei gol in trasferta).
    None se manca un risultato. Aggregato pari: decidono i rigori del ritorno;
    senza rigori solleva RitornoInParita.
    """
    def parse(ris: str):
        m = re.match(r"^(\d+)-(\d+)", str(ris))
        return (int(m.group(1)), int(m.group(2))) if m else (None, None)

    a_gc, a_gt = parse(andata_row["risultato"])
    r_gc, r_gt = parse(ritorno_row["risultato"])
    if a_gc is None or r_gc is None:
        return None

    a_casa = andata_row["squadra_casa"]
    a_trasf = andata_row["squadra_trasferta"]
    # In ritorno i ruoli sono invertiti rispetto all'andata
    casa_agg = a_gc + r_gt
    trasf_agg = a_gt + r_gc

    if casa_agg > trasf_agg:
        return a_casa
    if casa_agg < trasf_agg:
        return a_trasf
    # Aggregato pari: decidono solo i rigori del ritorno
    if not re.search(r"\((\d+)-(\d+)\)", str(ritorno_row["risultato"])):
        raise RitornoInParita(
            f"ritorno in parità senza supplementari/rigori: {a_casa}-{a_trasf} {andata_row['risultato']}, "
            f"ritorno {ritorno_row['squadra_casa']}-{ritorno_row['squadra_trasferta']} {ritorno_row['risultato']} "
            f"(aggregato {casa_agg}-{trasf_agg})")
    return _winner_of_match(ritorno_row)


def _semifinaliste_due_legs(comp_df, andata_g: str, ritorno_g: str) -> list[str]:
    """Perdenti delle due semifinali andata/ritorno (Galactic League e Galactic Cup)."""
    andate = comp_df[comp_df["giornata"] == andata_g]
    ritorni = comp_df[comp_df["giornata"] == ritorno_g].copy()
    used_ritorno_idx: set = set()
    perdenti: list[str] = []
    for _, andata in andate.iterrows():
        pair = {andata["squadra_casa"], andata["squadra_trasferta"]}
        for idx, ritorno in ritorni.iterrows():
            if idx in used_ritorno_idx:
                continue
            if {ritorno["squadra_casa"], ritorno["squadra_trasferta"]} == pair:
                used_ritorno_idx.add(idx)
                try:
                    winner = _aggregato_vincitore(andata, ritorno)
                except RitornoInParita:
                    winner = None          # statistica: sfida incoerente, nessun perdente
                if winner is not None:
                    losers = list(pair - {winner})
                    if losers:
                        perdenti.append(losers[0])
                break
    return perdenti


def _semifinaliste_match_unico(comp_df, semi_g: str) -> list[str]:
    """Perdenti delle semifinali a partita secca."""
    out = []
    for _, row in comp_df[comp_df["giornata"] == semi_g].iterrows():
        loser = _loser_of_match(row)
        if loser:
            out.append(loser)
    return out


def _ranking_pre_supercup(stagione: int, rl: "_RankingLettura") -> Optional[list[str]]:
    """
    Squadre ordinate per ranking stagionale ufficiale ESCLUDENDO i punti della
    SuperCup (che al momento delle sostituzioni non è ancora stata giocata):
    l'ordine con cui _genera_supercup_semifinali sceglie i sostituti, cioè il
    ranking con lo spareggio cumulato delle terze, la SuperCup a zero e gli
    stessi criteri di aggiungi_posizione_e_percentuale.
    """
    df_r, df_max = rl.ufficiale(stagione)
    if df_r is None:
        return None
    df = df_r.copy()
    df["TOTALE"] = df["TOTALE"] - df["intergalactic supercup"]
    df["intergalactic supercup"] = 0
    df = estrattore.aggiungi_posizione_e_percentuale(df, df_max).sort_values("POSIZIONE")
    return df["SQUADRA"].tolist()


def _ruoli_supercup(stagione: int, rl: "_RankingLettura") -> dict[str, str]:
    """
    Per la SuperCup di una stagione, ritorna mapping team → ruolo:
    "Vincente <Coppa>" se la squadra ha vinto una delle 4 coppe principali
    (rappresenta quella con star points più alti se ne ha vinta più di una);
    "Sostituente <Coppa>" per le squadre che riempiono gli slot lasciati
    liberi (presi dal ranking stagionale in ordine, escluse le già qualificate).
    Le coppe in ordine di star points (alta priorità prima):
      Galactic League (5.00) > Champions Cup (3.75) > Galactic Cup (2.50) > Kings League (2.00).
    """
    coppe_ordinate = [
        ("Galactic League",        "galactic league"),
        ("Galactic Champions Cup", "galactic champions cup"),
        ("Galactic Cup",           "galactic cup"),
        ("Galactic Kings League",  "Kings League"),
    ]

    vincitori = _vincitori_competizioni(stagione)

    # 1) Assegna ogni squadra alla coppa di valore più alto che ha vinto
    team_to_cup: dict[str, str] = {}     # team → nice name
    cups_filled: set[str] = set()        # comp_key delle coppe i cui slot sono già rappresentati dal vincitore stesso
    for nice, comp_key in coppe_ordinate:
        winner = vincitori.get(comp_key)
        if winner is None:
            continue
        if winner in team_to_cup:
            # già rappresenta una coppa con star points più alti
            continue
        team_to_cup[winner] = nice
        cups_filled.add(comp_key)

    # 2) Per ogni coppa il cui slot è libero (in ordine di priorità star),
    #    assegna la squadra più in alto nel ranking stagionale PRE-SuperCup
    #    (esclusi i punti della SuperCup, non ancora giocata) non già qualificata.
    qualified: set[str] = set(team_to_cup.keys())
    sub_to_cup: dict[str, str] = {}
    ranking_order = _ranking_pre_supercup(stagione, rl)
    if ranking_order is not None:
        rank_idx = 0
        for nice, comp_key in coppe_ordinate:
            if comp_key in cups_filled:
                continue
            while rank_idx < len(ranking_order):
                candidate = ranking_order[rank_idx]
                rank_idx += 1
                if candidate not in qualified:
                    qualified.add(candidate)
                    sub_to_cup[candidate] = nice
                    break

    ruoli = {team: f"Vincente {nice}" for team, nice in team_to_cup.items()}
    for team, nice in sub_to_cup.items():
        ruoli[team] = f"Sostituente {nice}"
    return ruoli


# Configurazione per ogni competizione "semplice" (finale a partita secca)
STORICO_CONFIG = {
    "league": {
        "comp": "galactic league",
        "finale_g": "Finale League",
        "semi_legs": ("Semifinale League - Andata", "Semifinale League - Ritorno"),
    },
    "galactic-cup": {
        "comp": "galactic cup",
        "finale_g": "Finale Cup",
        "semi_legs": ("Semifinale - Andata", "Semifinale - Ritorno"),
    },
    "kings-league": {
        "comp": "Kings League",
        "finale_g": "Final Four - Finale",
        "semi_single": "Final Four - Semifinali",
    },
    "champions-cup": {
        "comp": "galactic champions cup",
        "finale_g": "Fase 3 - Finale",
        "semi_single": "Fase 3 - Semifinale",
    },
    "supercup": {
        "comp": "intergalactic supercup",
        "finale_g": "Finale SuperCup",
        "semi_single": "Semifinale SuperCup",
    },
    "silver-cup": {
        "comp": "galactic silver cup",
        "finale_g": "Galactic Silver Cup - Finale",
        "semi_single": "Galactic Silver Cup - Semifinale",
    },
}


@app.get("/api/storico-comp/{competizione}")
def get_storico_generico(competizione: str):
    """
    Storico di una competizione (esclusa Cup of 8/10 che ha endpoint dedicato).
    Per ogni stagione caricata: vincitrice, runner-up, risultato finale e
    le 2 semifinaliste (perdenti delle semifinali). Il risultato è espresso
    nella forma 'Vincitrice — Runner-up' (i pair X-Y vengono invertiti se
    la vincitrice giocava in trasferta).
    """
    if competizione not in STORICO_CONFIG:
        raise HTTPException(404, f"Competizione '{competizione}' non gestita")
    cfg = STORICO_CONFIG[competizione]

    rl = _RankingLettura()
    out = []
    for s in stagioni_presenti():
        df = leggi_partite(s)
        record = {
            "stagione": s,
            "competizione": competizione,
            "vincitrice": None,
            "runner_up": None,
            "risultato": None,
            "semifinaliste": [],
        }
        if df.empty:
            out.append(record)
            continue

        comp_df = df[df["Competizione"] == cfg["comp"]]
        if comp_df.empty:
            out.append(record)
            continue

        # Finale (sempre partita secca per le competizioni gestite qui)
        finale_rows = comp_df[comp_df["giornata"] == cfg["finale_g"]]
        if len(finale_rows) > 0:
            row = finale_rows.iloc[0]
            vincitrice = _winner_of_match(row)
            runner_up = _loser_of_match(row)
            ris_raw = str(row["risultato"])
            risultato = (
                _flip_risultato(ris_raw)
                if vincitrice is not None and vincitrice == row["squadra_trasferta"]
                else ris_raw
            )
            record["vincitrice"] = vincitrice
            record["runner_up"] = runner_up
            record["risultato"] = risultato

        # Semifinaliste
        if "semi_single" in cfg:
            record["semifinaliste"] = _semifinaliste_match_unico(comp_df, cfg["semi_single"])
        else:
            andata_g, ritorno_g = cfg["semi_legs"]
            record["semifinaliste"] = _semifinaliste_due_legs(comp_df, andata_g, ritorno_g)

        # Ruoli (solo per SuperCup: spiegano da quale coppa proviene ciascuna partecipante)
        if competizione == "supercup":
            record["ruoli"] = _ruoli_supercup(s, rl)

        # Posizione nella fase a gironi (solo Galactic League): per ogni squadra
        # presente nell'albo d'oro, il piazzamento nella League Phase (Giornate 1-8).
        if competizione == "league":
            posizioni_lp = {}
            df_cl = estrattore.costruisci_classifica_galactic_league(df)
            if df_cl is not None and len(df_cl) > 0:
                for _, cr in df_cl.iterrows():
                    posizioni_lp[cr["SQUADRA"]] = int(cr["Posizione"])
            record["posizioni_league_phase"] = posizioni_lp

        out.append(record)

    return {"competizione": competizione, "storico": out}


def _partecipanti_cup(cup_df, cup_name: str, stagione: int, rl: "_RankingLettura") -> list[dict]:
    """
    Per ogni squadra che ha partecipato alla Cup of 8 / Cup of 10:
    - posizione_ranking nel ranking stagionale
    - fasi_giocate: lista delle fasi a cui ha preso parte
    - vinto_torneo: True se ha vinto la finale
    Le fasi possibili sono: 'ottavi' (solo Cup of 10), 'quarti', 'semifinale', 'finale'.
    """
    stages_map = {
        "cup of 8": [
            ("quarti",     "Quarti Cup of 8"),
            ("semifinale", "Semifinale Cup of 8"),
            ("finale",     "Finale Cup of 8"),
        ],
        "cup of 10": [
            ("ottavi",     "Ottavi Cup of 10"),
            ("quarti",     "Quarti Cup of 10"),
            ("semifinale", "Semifinale Cup of 10"),
            ("finale",     "Finale Cup of 10"),
        ],
    }
    stages = stages_map.get(cup_name, [])

    teams_stages: dict[str, list[str]] = {}
    winner: Optional[str] = None
    for stage_name, giornata in stages:
        stage_rows = cup_df[cup_df["giornata"] == giornata]
        for _, row in stage_rows.iterrows():
            casa = row["squadra_casa"]
            trasf = row["squadra_trasferta"]
            teams_stages.setdefault(casa, []).append(stage_name)
            teams_stages.setdefault(trasf, []).append(stage_name)
            if stage_name == "finale":
                w = _winner_of_match(row)
                if w:
                    winner = w

    out = []
    for team, fasi in teams_stages.items():
        out.append({
            "squadra": team,
            "posizione_ranking": rl.posizione(stagione, team),
            "fasi_giocate": fasi,
            "vinto_torneo": team == winner,
        })
    return out


@app.get("/api/storico/cup")
def get_storico_cup():
    """
    Storico Cup of 8 / Cup of 10 per ogni stagione:
    vincitrice, runner-up, risultato finale, semifinaliste (i due perdenti
    delle semifinali) e posizione della vincitrice nel ranking di qualifica
    (cumulato della stagione precedente).
    """
    rl = _RankingLettura()
    out = []
    for s in stagioni_presenti():
        df = leggi_partite(s)
        if df.empty:
            out.append({
                "stagione": s,
                "competizione": None,
                "vincitrice": None,
                "runner_up": None,
                "semifinaliste": [],
                "posizione_qualifica": None,
                "partecipanti": [],
            })
            continue

        comp_set = set(df["Competizione"].unique())
        if "cup of 10" in comp_set:
            cup_name = "cup of 10"
            finale_g = "Finale Cup of 10"
            semi_g = "Semifinale Cup of 10"
        elif "cup of 8" in comp_set:
            cup_name = "cup of 8"
            finale_g = "Finale Cup of 8"
            semi_g = "Semifinale Cup of 8"
        else:
            out.append({
                "stagione": s,
                "competizione": None,
                "vincitrice": None,
                "runner_up": None,
                "semifinaliste": [],
                "posizione_qualifica": None,
                "partecipanti": [],
            })
            continue

        cup_df = df[df["Competizione"] == cup_name]

        vincitrice = None
        runner_up = None
        risultato = None
        finale_rows = cup_df[cup_df["giornata"] == finale_g]
        if len(finale_rows) > 0:
            row = finale_rows.iloc[0]
            vincitrice = _winner_of_match(row)
            runner_up = _loser_of_match(row)
            ris_raw = str(row["risultato"])
            # Se la vincitrice giocava in trasferta, inverti il risultato
            # in modo che si legga "Vincitrice — Runner-up"
            if vincitrice is not None and vincitrice == row["squadra_trasferta"]:
                risultato = _flip_risultato(ris_raw)
            else:
                risultato = ris_raw

        semifinaliste: list[str] = []
        semi_rows = cup_df[cup_df["giornata"] == semi_g]
        for _, row in semi_rows.iterrows():
            sq = _loser_of_match(row)
            if sq:
                semifinaliste.append(sq)

        pos_qualifica = rl.posizione(s, vincitrice) if vincitrice else None
        partecipanti = _partecipanti_cup(cup_df, cup_name, s, rl)

        out.append({
            "stagione": s,
            "competizione": cup_name,
            "vincitrice": vincitrice,
            "runner_up": runner_up,
            "risultato": risultato,
            "semifinaliste": semifinaliste,
            "posizione_qualifica": pos_qualifica,
            "partecipanti": partecipanti,
        })

    return {"storico": out}


@app.get("/api/h2h")
def get_h2h(squadra: str, avversaria: str):
    """
    Tutte le partite tra due squadre, attraverso tutte le stagioni caricate.
    Ritorna ogni partita con stagione, competizione, giornata, casa/trasferta,
    risultato e campo (Casa/Trasferta/Neutro).
    """
    nomi = _mappa_nomi_pubblici()                            # l'interfaccia mostra (e rimanda) il nome pubblico
    squadra, avversaria = nomi.squadra_interna(squadra), nomi.squadra_interna(avversaria)
    if squadra == avversaria:
        raise HTTPException(400, "Le due squadre devono essere diverse")
    if squadra not in estrattore.SQUADRE_CANONICHE:
        raise HTTPException(404, f"Squadra '{squadra}' non riconosciuta")
    if avversaria not in estrattore.SQUADRE_CANONICHE:
        raise HTTPException(404, f"Avversaria '{avversaria}' non riconosciuta")

    partite: list[dict] = []
    for s in stagioni_presenti():
        df = leggi_partite(s)
        if df.empty:
            continue
        mask = (
            ((df["squadra_casa"] == squadra) & (df["squadra_trasferta"] == avversaria))
            | ((df["squadra_casa"] == avversaria) & (df["squadra_trasferta"] == squadra))
        )
        for _, row in df[mask].iterrows():
            campo = row.get("campo")
            if campo is None or (isinstance(campo, float) and math.isnan(campo)) or pd.isna(campo):
                campo = None
            partite.append({
                "stagione": s,
                "Competizione": str(row["Competizione"]),
                "giornata": str(row["giornata"]),
                "squadra_casa": str(row["squadra_casa"]),
                "squadra_trasferta": str(row["squadra_trasferta"]),
                "risultato": str(row["risultato"]),
                "campo": campo,
            })

    return {"squadra": squadra, "avversaria": avversaria, "partite": partite}


@app.get("/api/curiosita")
def get_curiosita():
    """Record e curiosità (src/curiosita.py) sulle stagioni prima di quella
    sotto test: mentre l'autore scrive una stagione, la scheda non la mostra."""
    from src import curiosita as C
    from src.db import stagione_sotto_test
    sotto = stagione_sotto_test()
    limite = sotto["stagione"] if sotto else None
    stagioni = [s for s in stagioni_presenti() if limite is None or s < limite]
    df = leggi_partite()
    if limite is not None:
        df = df[df["stagione"] < limite]
    righe = df.to_dict("records")
    rl = _RankingLettura()
    vincitori = {s: rl.vincitori(s) for s in stagioni}
    posizioni = {}
    for s in stagioni:
        df_r = rl.ordinato(s)
        if df_r is not None:
            posizioni[s] = {r["SQUADRA"]: int(r["POSIZIONE"]) for r in df_r.to_dict("records")}
    return {
        "stagioni": stagioni,
        "esclusa_dalla_stagione": limite,
        "record": C.record_partite(righe),
        "dinastie": C.dinastie(vincitori),
        "finali": C.finali(righe, COMPETIZIONE_FINALI),
        "rivalita": C.rivalita(righe),
        "ranking": C.ranking(posizioni),
        "serie_league": C.serie_league(righe),
        **_serie_calendario(df, stagioni),
    }


def _sequenza_calendario(df, stagioni: list[int]) -> tuple[list, list[int]]:
    """(stagione, turno, partita) di tutte le partite nell'ordine del calendario
    (src/calendario.py), e le stagioni che il calendario non sa ordinare (per
    esempio con un girone a metà), che si saltano."""
    from src import calendario as CAL
    sequenza, senza = [], []
    ordinato = df.sort_values(["stagione", "ordine", "id"])
    for s in stagioni:
        try:
            turni = CAL.turni_stagione(ordinato[ordinato["stagione"] == s].to_dict("records"), ordina_gironi_a_giornate)
        except ValueError:
            senza.append(s)
            continue
        sequenza += [(s, t, r) for t, r in turni]
    return sequenza, senza


def _serie_calendario(df, stagioni: list[int]) -> dict:
    """Serie su tutte le competizioni nell'ordine del calendario."""
    from src import curiosita as C
    sequenza, senza = _sequenza_calendario(df, stagioni)
    return {"serie_tutte": C.serie_tutte(sequenza), "stagioni_senza_calendario": senza}


@app.get("/api/onorificenze")
def get_onorificenze():
    """Onorificenze (src/onorificenze.py) sulle stagioni prima di quella sotto
    test, con la bacheca per squadra e le soglie in uso."""
    from src import onorificenze as O
    from src.db import stagione_sotto_test
    sotto = stagione_sotto_test()
    limite = sotto["stagione"] if sotto else None
    stagioni = [s for s in stagioni_presenti() if limite is None or s < limite]
    rl = _RankingLettura()
    vincitori = {s: rl.vincitori(s) for s in stagioni}
    percentuali, posizioni = {}, {}
    for s in stagioni:
        df_r = rl.ordinato(s)
        if df_r is not None:
            righe = df_r.to_dict("records")
            percentuali[s] = {r["SQUADRA"]: float(r["PERCENTUALE"]) for r in righe}
            posizioni[s] = {r["SQUADRA"]: int(r["POSIZIONE"]) for r in righe}
    df = leggi_partite()
    df = df[df["stagione"].isin(stagioni)]
    partite = df.to_dict("records")
    sequenza, senza = _sequenza_calendario(df, stagioni)
    eventi = O.calcola(vincitori, percentuali, posizioni,
                       O.riepilogo_league(partite), O.partecipanti_cup(partite), sequenza)
    return {
        "stagioni": stagioni,
        "esclusa_dalla_stagione": limite,
        "eventi": eventi,
        "bacheca": O.bacheca(eventi),
        "soglie": {"ranking": O.SOGLIE_RANKING, "collezione": O.SOGLIE_COLLEZIONE,
                   "specialista": O.SOGLIE_SPECIALISTA, "podio": O.SOGLIE_PODIO,
                   "scalata": O.SOGLIE_SCALATA, "qualificazione": O.SOGLIE_QUALIFICAZIONE, **O.SOGLIE_SERIE},
        "specialista_competizioni": O.SPECIALISTA_COMPETIZIONI,
        "stagioni_senza_calendario": senza,
    }


@app.get("/api/albo-oro")
def get_albo_oro():
    """
    Albo d'oro: per ogni stagione caricata, restituisce:
      - vincitori delle competizioni (con la Galactic Silver Cup dalla stagione 15)
      - top 3 del ranking stagionale (1°, 2°, 3°)
      - 1° del ranking cumulato di quella stagione
    """
    stagioni = stagioni_presenti()
    albo = []
    rl = _RankingLettura()  # ogni ranking stagionale si calcola una volta sola

    for s in stagioni:
        # Vincitori competizioni
        vincitori = rl.vincitori(s)

        # Ranking stagionale → top 3
        df_r_sorted = rl.ordinato(s)
        top3 = []
        if df_r_sorted is not None:
            for _, row in df_r_sorted.head(3).iterrows():
                top3.append(str(row["SQUADRA"]))

        # Ranking cumulato di quella stagione → primo classificato
        primo_cumulato = None
        try:
            cum = rl.cumulato(s)
            if cum.get("ranking"):
                primo_cumulato = cum["ranking"][0]["SQUADRA"]
        except Exception:
            pass

        # Ranking cumulato per Star Points → primo classificato a quella stagione
        primo_star = None
        try:
            cs = _cumulato_squadre(s, rl)
            squadre = [sq for sq in cs.get("squadre", []) if sq.get("star_points", 0)]
            if squadre:
                primo_star = max(squadre, key=lambda x: x["star_points"])["SQUADRA"]
        except Exception:
            pass

        albo.append({
            "stagione": s,
            "vincitori": vincitori,
            "top3_ranking": top3,
            "primo_cumulato": primo_cumulato,
            "primo_star": primo_star,
        })

    return {"albo": albo}


# ── Simulazione (deliverable 4, spec 10.16) ─────────────────────────────────
# Ogni scrittura passa da db.operazione_motore: transazione, controllo a valle
# delle partite manuali, registro. Le regole del controllo (che cosa si
# cancella quando si risimula o si annulla) stanno qui; il controllo che
# nessuna manuale con risultato sia stata toccata sta in db e non dipende da
# queste regole.
from src import db as dbm
from src.simulazione import servizio
from src.simulazione.motore import GARA_SECCA as _GARA_SECCA, RITORNO as _RITORNO, regola_supplementari_tipo

# Turni di ogni competizione nell'ordine di generazione: un turno è ciò che un
# endpoint *-round genera in un solo sorteggio (la fase a gironi è un turno).
# ── Chi passa il turno (calcolo puro) ───────────────────────────────────────
# Per ogni turno già generato, le squadre che i generatori ci metterebbero con
# i risultati di adesso. Si usano i costruttori interni dei generatori (quelli
# che non scrivono), ciascuno con un random.Random locale a seme fisso: nessuna
# scrittura nel DB, nessun tocco allo stato casuale condiviso. Si confronta
# l'insieme delle squadre del turno, non gli abbinamenti (un sorteggio cambia
# gli abbinamenti, non chi c'è). Esclusi i primi turni che dipendono dalla
# stagione precedente (fase a gironi della League, Turno 1 della Galactic Cup,
# gironi della Kings League, Fase 1 della Champions).
SEME_CONTROLLO_TURNI = 0


def _posizioni_league(df) -> dict:
    df_cl = estrattore.costruisci_classifica_galactic_league(df)
    if df_cl is None or len(df_cl) < 24:
        raise HTTPException(409, "Classifica del girone incompleta.")
    return {int(r["Posizione"]): r["SQUADRA"] for _, r in df_cl.iterrows()}


def _costruttore_silver(key: str):
    def costruisci(s, df, rng):
        if _silver_mancante(key, s, df, True, ""):
            raise HTTPException(409, "Silver Cup non generabile")
        return _genera_silver_gironi(s, df, rng) if key == "gironi" else _genera_silver_round(key, s, df)
    return costruisci


def _costruttore_supercup(key: str):
    def costruisci(s, df, rng):
        if key == "semifinali":
            if not _supercup_pronta(df, s):
                raise HTTPException(409, "SuperCup non generabile")
            return _genera_supercup_semifinali(s, df, rng)
        return _genera_supercup_finale(df)
    return costruisci


COSTRUTTORI_TURNO = {
    **{("galactic league", k): (lambda k: lambda s, df, rng: _genera_round_league(k, _posizioni_league(df), df, rng))(k)
       for k, _, _ in LEAGUE_KO_ROUNDS},
    **{("galactic cup", k): (lambda k: lambda s, df, rng: _genera_round_cup(k, s, df, rng))(k)
       for k, _, _ in CUP_ROUNDS if k != "turno1"},
    ("Kings League", "finali1"): lambda s, df, rng: _genera_kings_finali1(s, df, rng),
    ("Kings League", "finali2"): lambda s, df, rng: _genera_kings_finali2(s, df, rng),
    ("galactic champions cup", "fase2"): lambda s, df, rng: _genera_champions_fase2(s, df, rng),
    ("galactic champions cup", "ottavi"): lambda s, df, rng: _genera_champions_fase3_ottavi(s, df),
    **{("galactic champions cup", k): (lambda k: lambda s, df, rng: _genera_champions_fase3_round(k, df))(k)
       for k in ("quarti", "semi", "finale")},
    **{(SILVER, k): _costruttore_silver(k) for k, _, _ in SILVER_STEPS},
    **{("intergalactic supercup", k): _costruttore_supercup(k) for k, _, _ in SUPERCUP_STEPS},
    ("cup of 10", "ottavi"): lambda s, df, rng: _genera_cup10_ottavi(s),
    ("cup of 10", "quarti"): lambda s, df, rng: _genera_cup10_quarti(s, df),
    ("cup of 10", "semifinali"): lambda s, df, rng: _genera_cup10_round("semifinali", df),
    ("cup of 10", "finale"): lambda s, df, rng: _genera_cup10_round("finale", df),
}


# Da quali competizioni della stessa stagione leggono i costruttori dei turni
# di ciascuna (verificato sul codice: le altre letture sono del ranking
# cumulato fino alla stagione precedente, che un salvataggio nella stagione
# non cambia). Serve a controllare, dopo un salvataggio, solo le competizioni
# che i risultati salvati possono cambiare.
DIPENDENZE_TURNI = {
    "galactic league": {"galactic league"},
    "galactic cup": {"galactic cup"},
    "Kings League": {"Kings League"},
    "galactic champions cup": {"galactic champions cup"},
    SILVER: {"galactic champions cup", SILVER},
    "intergalactic supercup": None,          # finali delle coppe e ranking stagionale: tutto
    "cup of 10": None,                       # ranking stagionale: tutto
}


def turni_da_rivedere(stagione: int, df=None, toccate: Optional[set] = None) -> list[dict]:
    """Turni già generati della stagione in cui le squadre presenti non sono
    più quelle che i risultati di adesso fanno passare. Sola lettura. Un turno
    il cui turno precedente è incompleto, o che il generatore rifiuta, non si
    verifica (non si sa ancora chi passa). Con `toccate` (le competizioni dei
    risultati salvati) solo le competizioni che ne dipendono."""
    with _memo_cumulato(stagione - 1):
        return _turni_da_rivedere(stagione, leggi_partite(stagione) if df is None else df, toccate)


def _turni_da_rivedere(stagione: int, df, toccate: Optional[set] = None) -> list[dict]:
    if df.empty:
        return []
    out = []
    for comp, turni in TURNI_COMPETIZIONE.items():
        if comp == SILVER and not silver_prevista(stagione):
            continue
        dipende = DIPENDENZE_TURNI[comp]
        if toccate is not None and dipende is not None and not (dipende & toccate):
            continue
        dc = df[df["Competizione"] == comp]
        for i, (key, giornate) in enumerate(turni):
            costruisci = COSTRUTTORI_TURNO.get((comp, key))
            presenti_righe = dc[dc["giornata"].isin(giornate)]
            if costruisci is None or presenti_righe.empty:
                continue
            if any(not _giornate_state(dc, g)["completo"] for _, g in turni[:i]):
                continue
            try:
                attese_righe = costruisci(stagione, df, random.Random(SEME_CONTROLLO_TURNI))
            except HTTPException:
                continue
            attese = {s for r in attese_righe for s in (r["squadra_casa"], r["squadra_trasferta"]) if s}
            presenti = set(presenti_righe["squadra_casa"]) | set(presenti_righe["squadra_trasferta"])
            if attese != presenti:
                out.append({"stagione": stagione, "competizione": comp, "turno": key, "giornate": list(giornate),
                            "entrano": sorted(attese - presenti), "escono": sorted(presenti - attese),
                            "ids": sorted(int(x) for x in presenti_righe["id"])})
                # Solo il primo turno della competizione: quelli dopo si
                # confronterebbero con un turno già sbagliato, e rigenerare
                # questo li cancella comunque.
                break
    return out


class RigeneraTurnoRequest(BaseModel):
    stagione: int
    competizione: str
    turno: str


@app.get("/api/turni-da-rivedere")
def get_turni_da_rivedere(stagione: int, competizione: Optional[str] = None):
    """Sola lettura: turni già generati le cui squadre non sono più quelle
    che i risultati fanno passare (vedi turni_da_rivedere). La pagina della
    coppa li mostra come avviso finché non si rigenerano."""
    turni = [t for t in turni_da_rivedere(stagione) if competizione is None or t["competizione"] == competizione]
    return {"stagione": stagione, "turni": turni}


@app.post("/api/genera/rigenera-turno")
def rigenera_turno(req: RigeneraTurnoRequest):
    """Cancella un turno da rivedere e quelli dopo della stessa competizione,
    con ciò che ne dipende come nella cascata dei salvataggi a mano (SuperCup
    e Cup of 10; la Silver Cup dagli ottavi se è la Fase 2 della Champions),
    così il turno si rigenera con il pulsante della coppa. Solo un turno da
    rivedere; mai partite scritte a mano: altrimenti 409 e niente cancellato."""
    da = [t for t in turni_da_rivedere(req.stagione)
          if t["competizione"] == req.competizione and t["turno"] == req.turno]
    if not da:
        raise HTTPException(409, "Il turno non è da rivedere: le sue squadre corrispondono ai risultati.")
    turni = TURNI_COMPETIZIONE[req.competizione]
    indice = next(i for i, (k, _) in enumerate(turni) if k == req.turno)
    giornate = [g for _, gs in turni[indice:] for g in gs]
    azzerate = []
    try:
        with dbm.correzione_manuale({}):
            n = elimina_partite_competizione(req.stagione, req.competizione, giornate)
            if req.competizione == "galactic champions cup" and req.turno == "fase2":
                if elimina_partite_competizione(req.stagione, SILVER, SILVER_DOPO_GIRONI):
                    azzerate.append(SILVER)
            dipendenti = (["intergalactic supercup", "cup of 10"] if req.competizione in COMPETIZIONI_CASCATA
                          else ["cup of 10"] if req.competizione == "intergalactic supercup" else [])
            for c in dipendenti:
                if elimina_partite_competizione(req.stagione, c):
                    azzerate.append(c)
    except dbm.ManualiToccate as e:
        raise HTTPException(409, {
            "messaggio": (f"Il turno non si può rigenerare: cancellerebbe {len(e.partite)} partite scritte a mano. "
                          "Cancella prima i loro risultati, poi rigenera."),
            "errori": [f"Toccata: {_riga_partita(p)} → {p['effetto']}" for p in e.partite],
            "partite": e.partite}) from e
    return {"stagione": req.stagione, "competizione": req.competizione, "turno": req.turno,
            "partite_cancellate": n, "competizioni_azzerate": azzerate}



TURNI_COMPETIZIONE: dict[str, list[tuple[str, list[str]]]] = {
    "galactic league": [("gironi", LEAGUE_GIORNATE)] + [(k, g) for k, _, g in LEAGUE_KO_ROUNDS],
    "galactic cup": [(k, g) for k, _, g in CUP_ROUNDS],
    "Kings League": [(k, g) for k, _, g in KINGS_STEPS],
    "galactic champions cup": [(k, g) for k, _, g in CHAMPIONS_STEPS],
    "galactic silver cup": [(k, g) for k, _, g in SILVER_STEPS],          # dalla stagione 15
    "intergalactic supercup": [(k, g) for k, _, g in SUPERCUP_STEPS],
    "cup of 10": [(k, g) for k, _, g in CUP10_STEPS],
}

MESSAGGIO_MANUALI = (
    "L'operazione modificherebbe o cancellerebbe {n} partite scritte a mano (anche risultati simulati e poi "
    "corretti a mano), e il motore non le tocca mai. Sono elencate qui sotto: sono turni che dipendono da quello "
    "che vuoi simulare o annullare. Per procedere cancella a mano quei risultati e ripeti l'operazione (oppure "
    "lasciali e scegli un'operazione che non li coinvolga)."
)


class SimulaBase(BaseModel):
    anteprima: bool = False
    impronta: Optional[str] = None     # dall'anteprima: la conferma scrive esattamente ciò che si è visto
    cursori: Optional[dict] = None     # conteggi, scarto, eliminazioni in [0, 1]; predefinito 1
    seme: Optional[int] = None


class SimulaPartitaRequest(SimulaBase):
    id: int


class SimulaGiornataRequest(SimulaBase):
    stagione: int
    competizione: str
    giornata: str


class SimulaStagioneRequest(SimulaBase):
    stagione: int
    max_turni: Optional[int] = None


class AnnullaRequest(BaseModel):
    stagione: int
    competizione: Optional[str] = None
    giornata: Optional[str] = None
    anteprima: bool = False
    impronta: Optional[str] = None


def _con_esito(fn):
    """Errori del simulatore come 409 che dicono che cosa fare."""
    try:
        return fn()
    except dbm.ManualiToccate as e:
        raise HTTPException(409, {"messaggio": MESSAGGIO_MANUALI.format(n=len(e.partite)), "partite": e.partite})
    except dbm.ImprontaCambiata as e:
        raise HTTPException(409, {"messaggio": str(e)})
    except servizio.SimulazioneNonPossibile as e:
        raise HTTPException(409, {"messaggio": str(e)})
    except servizio.StagioneSottoTest as e:
        raise HTTPException(403, {"messaggio": str(e)})


def _impronta(endpoint: str, req: BaseModel, extra: Optional[dict] = None) -> str:
    parametri = {"endpoint": endpoint, **req.model_dump(exclude={"anteprima", "impronta"}), **(extra or {})}
    imp = dbm.impronta_stato(parametri)
    if req.impronta is not None and req.impronta != imp:
        raise dbm.ImprontaCambiata(
            "Lo stato è cambiato dopo l'anteprima (partite, forze, stima corrente o tentativi): "
            "rifai l'anteprima e conferma quella nuova.")
    return imp


def _risposta(op, impronta: str, **extra) -> dict:
    c = op.conseguenze
    return {
        "anteprima": op.anteprima,
        "simulazione_id": None if op.anteprima else op.simulazione_id,
        "impronta": impronta,
        "conteggi": {k: len(v) for k, v in c.items()},
        "conseguenze": c,
        **extra,
    }


def _indice_turno(competizione: str, giornata: str) -> int:
    for i, (_, giornate) in enumerate(TURNI_COMPETIZIONE.get(competizione, [])):
        if giornata in giornate:
            return i
    raise servizio.SimulazioneNonPossibile(
        f"la giornata {giornata!r} non è un turno che l'app genera per {competizione!r}: il simulatore lavora "
        "solo sulle competizioni e sui turni del formato attuale")


def _vuota(r: dict) -> bool:
    return not str(r.get("risultato") or "").strip()


def _stagione_successiva(stagione: int) -> None:
    """La stagione s+1 è sorteggiata dal ranking della s: se ha risultati, la
    s non si tocca; se ha solo il calendario, il calendario va rifatto."""
    righe = dbm.righe_partite(stagione + 1)
    con_risultato = [r for r in righe if not _vuota(r)]
    manuali = [r for r in con_risultato if dbm.scritta_a_mano(r)]
    if manuali:
        raise servizio.SimulazioneNonPossibile(
            f"La stagione {stagione + 1} dipende da questa (sorteggi dal suo ranking) e contiene {len(manuali)} "
            f"risultati scritti a mano: la stagione {stagione} non si può risimulare né annullare finché ci sono.")
    if con_risultato:
        raise servizio.SimulazioneNonPossibile(
            f"La stagione {stagione + 1} dipende da questa (sorteggi dal suo ranking) e ha {len(con_risultato)} "
            f"risultati simulati: annulla prima la stagione {stagione + 1} (POST /api/simula/annulla con "
            f"stagione {stagione + 1}), poi ripeti l'operazione sulla {stagione}.")
    if righe:
        dbm.elimina_giornate(stagione + 1)


def _invalida_dopo(stagione: int, competizione: str, indice: int) -> None:
    """Che cosa dipende da un turno che cambia: i turni successivi della
    competizione (sorteggiati o abbinati dai suoi risultati); la Galactic
    Silver Cup se cambia la Fase 1 della Champions (tutta: ne escono le 12
    eliminate dei gironi) o la Fase 2 (dagli ottavi: ne escono le quarte e le
    2 peggiori terze); SuperCup se cambia una delle 4 coppe principali o la
    Silver Cup (finali e ranking stagionale parziale, che sceglie i
    sostituti); Cup of 10 se cambia qualunque altra competizione (ranking
    stagionale completo); il calendario della stagione successiva."""
    dopo = [g for _, gs in TURNI_COMPETIZIONE[competizione][indice + 1:] for g in gs]
    dbm.elimina_giornate(stagione, competizione, dopo)
    if competizione == "galactic champions cup" and indice <= 1:
        dbm.elimina_giornate(stagione, SILVER, None if indice == 0 else SILVER_DOPO_GIRONI)
    if competizione in COMPETIZIONI_CASCATA:
        dbm.elimina_giornate(stagione, "intergalactic supercup")
    if competizione != "cup of 10":
        dbm.elimina_giornate(stagione, "cup of 10")
    _stagione_successiva(stagione)


def _verifica_turno(stagione: int, competizione: str, giornate: list[str]) -> list[str]:
    """Il turno è chiuso: ogni partita ha un risultato leggibile, ogni
    eliminazione ha un vincitore (gara secca o aggregato), nessuna squadra
    gioca due volte nella stessa giornata."""
    righe = dbm.righe_partite(stagione, competizione, giornate)
    problemi = []
    per_coppia = {(r["giornata"], r["squadra_casa"], r["squadra_trasferta"]): r for r in righe}
    viste: set = set()
    for r in righe:
        nome = f"{r['giornata']}: {r['squadra_casa']}-{r['squadra_trasferta']}"
        for q in (r["squadra_casa"], r["squadra_trasferta"]):
            if (r["giornata"], q) in viste and "Girone" not in r["giornata"]:
                problemi.append(f"{r['giornata']}: {q} gioca due volte")
            viste.add((r["giornata"], q))
        if not re.match(r"^\d+-\d+", str(r["risultato"] or "").strip()):
            problemi.append(f"{nome} senza risultato")
            continue
        tipo = regola_supplementari_tipo(r["giornata"])
        if tipo == _GARA_SECCA and _winner_of_match(r) is None:
            problemi.append(f"{nome} ({r['risultato']}) non ha un vincitore: le parità richiedono i rigori")
        elif tipo == _RITORNO:
            a = per_coppia.get((r["giornata"].replace("Ritorno", "Andata"), r["squadra_trasferta"], r["squadra_casa"]))
            try:
                deciso = a is not None and _aggregato_vincitore(a, r) is not None
            except RitornoInParita as e:
                problemi.append(str(e))
                continue
            if not deciso:
                problemi.append(f"{nome} ({r['risultato']}) non decide la sfida andata/ritorno")
    return problemi


def _incoerenze_tabellone(stagione: int, competizione: str) -> list[str]:
    """Nei tabelloni fissi ogni vincitore deve stare nella sfida del turno dopo."""
    steps = BRACKET_CASCATA.get(competizione, [])
    out = []
    for i in range(len(steps) - 1):
        if competizione in PROPAGA_PER_SQUADRA:
            successive = partite_giornata(stagione, competizione, steps[i + 1][0])
            presenti = {s for r in successive for s in (r["squadra_casa"], r["squadra_trasferta"])}
            for v in _vincitori_step(stagione, competizione, i).values():
                if v is not None and successive and v not in presenti:
                    out.append(f"{competizione}: il vincitore {v} non è nel turno successivo")
            continue
        slots = _squadre_step(stagione, competizione, i + 1)
        for k, v in _vincitori_step(stagione, competizione, i).items():
            riga = slots.get(k // 2) or {}
            riga = riga.get("single") or riga.get("andata")
            if v is not None and riga is not None and v not in (riga["squadra_casa"], riga["squadra_trasferta"]):
                out.append(f"{competizione}: il vincitore {v} non è nella sfida {k // 2} del turno successivo")
    return out


def _simula_righe_giornata(ctx, stagione: int, competizione: str, giornata: str,
                           solo_id: Optional[int] = None) -> dict:
    """Dentro un'operazione: risimulare equivale ad annullare da qui in poi e
    simulare. Le partite manuali con risultato della giornata restano come sono;
    il ritorno di un'andata risimulata si azzera (il suo contesto cambia: se è
    scritto a mano, il controllo a valle rifiuta l'operazione)."""
    indice = _indice_turno(competizione, giornata)
    righe = dbm.righe_partite(stagione, competizione, [giornata])
    if solo_id is not None:
        righe = [r for r in righe if r["id"] == solo_id]
    if not righe:
        raise servizio.SimulazioneNonPossibile(
            f"nessuna partita in {competizione} / {giornata} della stagione {stagione}: genera prima il turno")
    bersaglio = [r for r in righe if not dbm.scritta_a_mano(r)]
    lasciate = [dbm._descrivi(r) for r in righe if dbm.scritta_a_mano(r)]
    if not bersaglio:
        raise servizio.SimulazioneNonPossibile(
            "le partite indicate sono tutte scritte a mano: il motore non le sovrascrive. Per simularle, "
            "cancella prima i risultati a mano.")
    da_azzerare = [r["id"] for r in bersaglio if not _vuota(r)]
    if "Andata" in giornata:
        coppie = {(r["squadra_casa"], r["squadra_trasferta"]) for r in bersaglio}
        ritorni = dbm.righe_partite(stagione, competizione, [giornata.replace("Andata", "Ritorno")])
        da_azzerare += [r["id"] for r in ritorni
                        if (r["squadra_trasferta"], r["squadra_casa"]) in coppie and not _vuota(r)]
    dbm.azzera_risultati(da_azzerare)
    _invalida_dopo(stagione, competizione, indice)
    dbm.scrivi_risultati_motore(servizio.simula_righe(ctx, [{**r, "risultato": ""} for r in bersaglio]))
    return {"risimulazione": bool(da_azzerare), "lasciate_manuali": lasciate}


@app.post("/api/simula/partita")
def simula_partita(req: SimulaPartitaRequest):
    """Simula (o risimula) una partita. Rifiuta le partite scritte a mano."""
    def esegui():
        righe = dbm.righe_partite(ids=[req.id])
        if not righe:
            raise HTTPException(404, f"Partita {req.id} inesistente.")
        r = righe[0]
        servizio.controlla_visibile(int(r["stagione"]))
        if dbm.scritta_a_mano(r):
            raise servizio.SimulazioneNonPossibile(
                f"La partita {req.id} ({r['squadra_casa']}-{r['squadra_trasferta']}, {r['risultato']}) è scritta "
                "a mano: il motore non la sovrascrive mai. Per simularla, cancella prima il risultato a mano.")
        ctx = servizio.contesto_motore(req.cursori, req.seme)
        imp = _impronta("partita", req, ctx.parametri())
        with dbm.operazione_motore("simula_partita", {"id": req.id}, anteprima=req.anteprima,
                                   stima_id=ctx.stima_id, cursori=ctx.cursori_registro(), seme=ctx.seme) as op:
            extra = _simula_righe_giornata(ctx, int(r["stagione"]), r["Competizione"], r["giornata"], req.id)
        return _risposta(op, imp, forze=ctx.forze_risolte.descrizione(int(r["stagione"])), **extra)
    return _con_esito(esegui)


@app.post("/api/simula/giornata")
def simula_giornata(req: SimulaGiornataRequest):
    """Simula le partite non manuali di una giornata: riempie gli slot vuoti e
    risimula quelle già simulate (con i turni successivi annullati)."""
    def esegui():
        servizio.controlla_visibile(req.stagione)
        ctx = servizio.contesto_motore(req.cursori, req.seme)
        imp = _impronta("giornata", req, ctx.parametri())
        ambito = {"stagione": req.stagione, "competizione": req.competizione, "giornata": req.giornata}
        with dbm.operazione_motore("simula_giornata", ambito, anteprima=req.anteprima,
                                   stima_id=ctx.stima_id, cursori=ctx.cursori_registro(), seme=ctx.seme) as op:
            extra = _simula_righe_giornata(ctx, req.stagione, req.competizione, req.giornata)
        return _risposta(op, imp, forze=ctx.forze_risolte.descrizione(req.stagione), **extra)
    return _con_esito(esegui)


def _genera_turno(competizione: str, stagione: int, seed: int) -> None:
    req = GeneraLeagueRequest(stagione=stagione, seed=seed)
    if competizione == "galactic league":
        if not dbm.righe_partite(stagione, competizione, LEAGUE_GIORNATE):
            genera_league_phase(req)
        else:
            genera_league_knockout(req)
        return
    {"galactic cup": genera_cup_round, "Kings League": genera_kings_round,
     "galactic champions cup": genera_champions_round, "galactic silver cup": genera_silver_round,
     "intergalactic supercup": genera_supercup_round,
     "cup of 10": genera_cup10_round}[competizione](req)


def _un_turno(ctx, stagione: int, ferme: dict) -> Optional[dict]:
    """Dentro un'operazione: il primo turno da fare (nell'ordine delle
    competizioni), generato se manca, simulato e verificato. None se non c'è
    niente da fare; `ferme` raccoglie perché una competizione non può andare avanti."""
    for comp, turni in TURNI_COMPETIZIONE.items():
        if comp == SILVER and not silver_prevista(stagione):
            continue
        for key, giornate in turni:
            righe = dbm.righe_partite(stagione, comp, giornate)
            generato = False
            if not righe:
                chiave = servizio.chiave_sorteggio(stagione, comp, key)
                t = dbm.leggi_tentativo(chiave) + 1
                try:
                    _genera_turno(comp, stagione, servizio.seme_sorteggio(ctx.seme, stagione, comp, key, t))
                except HTTPException as e:
                    ferme[comp] = {"turno": key, "motivo": e.detail}
                    break
                dbm.prossimo_tentativo(chiave)
                righe, generato = dbm.righe_partite(stagione, comp, giornate), True
            vuote = [r for r in righe if _vuota(r)]
            if not vuote:
                problemi = _verifica_turno(stagione, comp, giornate)
                if problemi:
                    ferme[comp] = {"turno": key, "motivo": "turno completo ma non decidibile: " + "; ".join(problemi)}
                    break
                continue
            dbm.scrivi_risultati_motore(servizio.simula_righe(ctx, vuote))
            problemi = _verifica_turno(stagione, comp, giornate) + _incoerenze_tabellone(stagione, comp)
            if problemi:
                raise servizio.SimulazioneNonPossibile(
                    f"{comp}, turno {key}: tabellone non coerente dopo la simulazione: " + "; ".join(problemi))
            return {"competizione": comp, "turno": key, "generato": generato, "partite": len(vuote)}
    return None


@app.post("/api/simula/stagione")
def simula_stagione(req: SimulaStagioneRequest):
    """Simula una stagione un turno alla volta: genera il turno se manca,
    simula gli slot vuoti, verifica il tabellone, commit; poi il turno dopo.
    Le partite manuali già scritte si usano come sono. Un'interruzione lascia
    solo turni completi. In anteprima l'intera stagione gira in una
    transazione annullata."""
    def esegui():
        servizio.controlla_visibile(req.stagione)
        ctx = servizio.contesto_motore(req.cursori, req.seme)
        imp = _impronta("stagione", req, ctx.parametri())
        ambito = {"stagione": req.stagione, "max_turni": req.max_turni}
        turni: list = []
        ferme: dict = {}
        limite = req.max_turni if req.max_turni is not None else 10_000

        if req.anteprima:
            with dbm.operazione_motore("simula_stagione", ambito, anteprima=True, stima_id=ctx.stima_id,
                                       cursori=ctx.cursori_registro(), seme=ctx.seme) as op:
                _stagione_successiva(req.stagione)
                while len(turni) < limite:
                    ferme.clear()
                    t = _un_turno(ctx, req.stagione, ferme)
                    if t is None:
                        break
                    turni.append(t)
            return _risposta(op, imp, turni=turni, ferme=dict(ferme), completata=not ferme and len(turni) < limite,
                             forze=ctx.forze_risolte.descrizione(req.stagione))

        sid = dbm.registra_simulazione("simula_stagione", ambito, ctx.stima_id, ctx.cursori_registro(), ctx.seme)
        totale = None
        motivo = None
        while len(turni) < limite:
            ferme.clear()
            try:
                with dbm.operazione_motore("simula_stagione", ambito, simulazione_id=sid) as op:
                    _stagione_successiva(req.stagione)
                    t = _un_turno(ctx, req.stagione, ferme)
            except (servizio.SimulazioneNonPossibile, dbm.ManualiToccate) as e:
                if not turni:
                    raise
                motivo = (MESSAGGIO_MANUALI.format(n=len(e.partite)) if isinstance(e, dbm.ManualiToccate)
                          else str(e))
                break
            if t is None:
                break
            turni.append(t)
            totale = op.conseguenze if totale is None else {k: totale[k] + v for k, v in op.conseguenze.items()}
        return {
            "anteprima": False, "simulazione_id": sid, "impronta": imp, "turni": turni, "ferme": dict(ferme),
            "forze": ctx.forze_risolte.descrizione(req.stagione),
            "completata": motivo is None and not ferme and len(turni) < limite, "interrotta": motivo,
            "conteggi": {k: len(v) for k, v in (totale or {}).items()}, "conseguenze": totale or {},
        }
    return _con_esito(esegui)


@app.post("/api/simula/annulla")
def annulla_simulazione(req: AnnullaRequest):
    """Annulla le partite simulate di una giornata o di una stagione: tornano
    slot vuoti; i turni che ne dipendono si cancellano. Le partite scritte a
    mano (anche le simulate poi corrette a mano) non si toccano mai: se
    l'annullamento le toccherebbe, 409."""
    def esegui():
        servizio.controlla_visibile(req.stagione)
        if req.giornata is not None and req.competizione is None:
            raise servizio.SimulazioneNonPossibile("per annullare una giornata serve anche la competizione")
        imp = _impronta("annulla", req)
        if req.giornata is not None:
            operazione = "annulla_giornata"
            ambito = {"stagione": req.stagione, "competizione": req.competizione, "giornata": req.giornata}
        else:
            operazione, ambito = "annulla_stagione", {"stagione": req.stagione}
        with dbm.operazione_motore(operazione, ambito, anteprima=req.anteprima) as op:
            if req.giornata is not None:
                indice = _indice_turno(req.competizione, req.giornata)
                giornate = [req.giornata] + ([req.giornata.replace("Andata", "Ritorno")]
                                             if "Andata" in req.giornata else [])
                simulate = [r for r in dbm.righe_partite(req.stagione, req.competizione, giornate)
                            if r["origine"] != dbm.MANUALE]
                if not any(r["giornata"] == req.giornata for r in simulate):
                    raise servizio.SimulazioneNonPossibile(
                        f"nessuna partita simulata in {req.competizione} / {req.giornata}: niente da annullare")
                dbm.azzera_risultati([r["id"] for r in simulate])
                _invalida_dopo(req.stagione, req.competizione, indice)
            else:
                simulate = [r for r in dbm.righe_partite(req.stagione) if r["origine"] != dbm.MANUALE]
                if not simulate:
                    raise servizio.SimulazioneNonPossibile(
                        f"nessuna partita simulata nella stagione {req.stagione}: niente da annullare")
                dbm.azzera_risultati([r["id"] for r in simulate])
                for comp in TURNI_COMPETIZIONE:
                    indici = [_indice_turno(comp, r["giornata"]) for r in simulate if r["Competizione"] == comp]
                    if indici:
                        _invalida_dopo(req.stagione, comp, min(indici))
        return _risposta(op, imp)
    return _con_esito(esegui)


# Pannello delle forze (deliverable 5, spec 10.17): scrive solo su forze e impostazioni.
from src.simulazione.pannello import router as _router_pannello  # noqa: E402

app.include_router(_router_pannello)
