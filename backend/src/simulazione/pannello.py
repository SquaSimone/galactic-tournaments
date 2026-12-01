"""
Endpoint del pannello delle forze (deliverable 5, spec 10.17).

Il pannello scrive solo su forze_squadra, estrazioni_deriva, deriva_stagioni e
impostazioni_simulatore, mai su partite: le partite le scrive il motore
attraverso i suoi endpoint. Un test chiama ogni rotta di questo modulo e
verifica che la tabella partite resti identica.

Deriva: per una stagione non stimata si salva lo spostamento normale standard z
(il dado), non la forza. La forza è forza della stagione prima + cursore · σ · z:
una nuova stima sposta la base senza riestrarre, il cursore riscala la stessa
estrazione. Una nuova estrazione si fa solo su richiesta esplicita.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Optional

import numpy as np

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import src.db as db
from src.simulazione import export_grafici, servizio
from src.simulazione.dati import carica_partite, rotazione_formazioni
from src.simulazione.dinamico import forma_rotazione
from src.squadre import RegistroSquadre

router = APIRouter()

NOTA_CONDIZIONATI = ("Valori condizionati alle forze correnti: gli errori standard sono quelli della stima per "
                     "le stagioni stimate; per le stagioni future le forze sono lo stato del mondo (estratto), "
                     "non intervalli di previsione.")


class CreaStagioneRequest(BaseModel):
    stagione: int
    cursore: float = servizio.CURSORE_DERIVA_NEUTRO
    cursore_livello: float = servizio.CURSORE_DERIVA_NEUTRO
    cursore_richiamo: float = servizio.CURSORE_RICHIAMO_NEUTRO
    impronta: Optional[str] = None     # dall'anteprima: si scrive esattamente ciò che si è visto


class EstraiRequest(BaseModel):
    stagione: int
    impronta: Optional[str] = None


class CursoreDerivaRequest(BaseModel):
    stagione: int
    cursore: Optional[float] = None            # forze
    cursore_livello: Optional[float] = None    # livello dei gol
    cursore_richiamo: Optional[float] = None   # richiamo delle forze verso il centro, in [0, 1]


class ManualeRequest(BaseModel):
    squadra_id: int
    stagione: int
    att: Optional[float] = None     # presente e null: cancella il valore manuale; assente: non toccare
    dif: Optional[float] = None


class ImpostazioniRequest(BaseModel):
    cursori: dict
    impronta: Optional[str] = None     # delle impostazioni lette: si salva solo se non sono cambiate


def _errore(messaggio: str, **extra):
    raise HTTPException(409, {"messaggio": messaggio, **extra})


def _visibile(stagione: int) -> None:
    try:
        servizio.controlla_visibile(stagione)
    except servizio.StagioneSottoTest as e:
        raise HTTPException(403, {"messaggio": str(e)})


def _risolutore() -> servizio.RisolutoreForze:
    try:
        return servizio.RisolutoreForze.da_db()
    except servizio.SimulazioneNonPossibile as e:
        _errore(str(e))


def _controlla_cursore(k: float) -> float:
    if not (math.isfinite(k) and 0.0 <= k <= servizio.CURSORE_DERIVA_MAX):
        _errore(f"il cursore di deriva sta fra 0 e {servizio.CURSORE_DERIVA_MAX:g} (neutro 1 = ampiezza stimata)")
    return float(k)


def _controlla_richiamo(k_r: float) -> float:
    if not (math.isfinite(k_r) and 0.0 <= k_r <= 1.0):
        _errore("il cursore del richiamo sta fra 0 (nessun richiamo) e 1 (neutro)")
    return float(k_r)


def _richiamo(ris: servizio.RisolutoreForze, base: dict, k: float, k_r: float) -> dict:
    """Deriva sugli assi e dispersione attesa dopo 20 stagioni generate con
    questi cursori, partendo dalle forze di `base`."""
    ax = ris.assi
    att = np.array(list(base["att"].values()))
    dif = np.array([base["dif"][q] for q in base["att"]])
    sd_f, sd_s = float((att + dif).std(ddof=1)), float((att - dif).std(ddof=1))
    return {
        "cursore": k_r, "neutro": servizio.CURSORE_RICHIAMO_NEUTRO, "rho": servizio.rho_effettivo(k_r),
        "rho_neutro": ax["rho"], "sigma_forza": ax["sigma_forza"], "sigma_stile": ax["sigma_stile"],
        "dispersione_dopo_20": {
            "forza": servizio.dispersione_attesa(sd_f, ax["sigma_forza"], k, k_r, 20),
            "stile": servizio.dispersione_attesa(sd_s, ax["sigma_stile"], k, k_r, 20),
            "forza_oggi": sd_f, "stile_oggi": sd_s,
            "forza_senza_richiamo": servizio.dispersione_attesa(sd_f, ax["sigma_forza"], k, 0.0, 20)},
        "spiegazione": ("ogni stagione generata richiama forza (att + dif) e stile (att − dif) verso il centro di "
                        "un fattore ρ e aggiunge il dado; 1 = ρ scelto, 0 = nessun richiamo (la dispersione cresce)"),
    }


def _blocco_simulate(stagione: int, azione: str) -> None:
    """Cambiare la deriva di una stagione cambia le forze di quella e delle
    successive: tutte le loro partite simulate risulterebbero generate con
    forze diverse. Il rimedio è esplicito e ordinato (dall'ultima stagione)."""
    sim = db.partite_simulate_da(stagione)
    if not sim:
        return
    stagioni = sorted(sim, reverse=True)
    elenco = ", ".join(f"{n} nella stagione {s}" for s, n in sorted(sim.items()))
    passi = ", poi ".join(f"annulla la stagione {s}" for s in stagioni)
    _errore(f"Ci sono partite simulate con le forze attuali ({elenco}): {azione} le renderebbe tutte generate "
            f"con forze diverse. Rimedio: {passi}, poi {azione}.",
            partite_simulate=sim,
            rimedio=[{"azione": "annulla_stagione", "stagione": s, "endpoint": "/api/simula/annulla",
                      "corpo": {"stagione": s}} for s in stagioni])


def _avviso_simulate(stagione: int) -> Optional[str]:
    sim = db.partite_simulate_da(stagione)
    if not sim:
        return None
    elenco = ", ".join(f"{n} nella stagione {s}" for s, n in sorted(sim.items()))
    return (f"Ci sono partite simulate con le forze di prima ({elenco}): restano come sono. Per rigenerarle "
            "con le forze nuove annulla e risimula quelle stagioni.")


def _creata(ris: servizio.RisolutoreForze, stagione: int) -> bool:
    return stagione <= ris.ultima_stimata or stagione in ris.deriva


def _propagazione(ris: servizio.RisolutoreForze, stagione: int) -> dict:
    """A quali stagioni arriva una modifica manuale delle forze di `stagione`:
    le stagioni non stimate partono dalla forza effettiva della precedente."""
    if stagione < ris.ultima_stimata:
        return {"stagioni": [], "messaggio": (
            f"La stagione {stagione + 1} è stimata e usa la propria stima: una modifica sulla {stagione} non ha "
            f"effetto su nessuna simulazione (le partite della {stagione} sono scritte a mano e non cambiano).")}
    future = set(ris.deriva) | set(db.partite_simulate_da(stagione + 1))
    ultima = max((x for x in future if x > stagione), default=stagione)
    stagioni = list(range(stagione + 1, ultima + 1))
    prima = (f"La stagione {stagione} è stimata: le sue partite sono scritte a mano e non cambiano. "
             if stagione <= ris.ultima_stimata else "")
    dove = (", ".join(str(x) for x in stagioni) if stagioni else "nessuna stagione futura è ancora creata")
    r20 = servizio.RHO_RICHIAMO ** 20
    return {"stagioni": stagioni, "messaggio": (
        f"{prima}La modifica si propaga alle stagioni successive, che partono dalla forza effettiva di questa: "
        f"{dove}; e a quelle che creerai dopo. Con il richiamo verso il centro il valore scritto a mano è lo "
        f"stato della squadra in questa stagione e poi evolve come gli altri: a cursore neutro si riduce di "
        f"{servizio.RHO_RICHIAMO} a stagione (×{r20:.3f} dopo 20 stagioni), più la deriva.")}


@router.get("/api/forze")
def leggi_forze_stagione(stagione: int):
    """Forze di una stagione come le usa il motore, con la loro provenienza
    (stimata, manuale, estratta, precedente) e lo stato della deriva."""
    _visibile(stagione)
    ris = _risolutore()
    try:
        r = ris.risolvi(stagione)
    except servizio.SimulazioneNonPossibile as e:
        _errore(str(e))
    prec = ris.risolvi(stagione - 1) if stagione - 1 >= min(ris.stima.stagioni) else None
    reg = RegistroSquadre.da_file()
    squadre = []
    for q in r["att"]:
        riga = ris.righe.get((stagione, q)) or {}
        squadre.append({
            "id": q, "nome": reg.nome_di(q), "att": r["att"][q], "dif": r["dif"][q],
            "forza": r["att"][q] + r["dif"][q], "provenienza": r["provenienza"][q],
            "variazione": None if prec is None else (r["att"][q] + r["dif"][q]) - (prec["att"][q] + prec["dif"][q]),
            "att_stimato": riga.get("att_stimato"), "dif_stimato": riga.get("dif_stimato"),
            "att_manuale": riga.get("att_manuale"), "dif_manuale": riga.get("dif_manuale"),
            "se_att": riga.get("se_att"), "se_dif": riga.get("se_dif"), "se_forza": riga.get("se_forza"),
            "z_att": riga.get("z_att"), "z_dif": riga.get("z_dif"), "centrocampo": riga.get("centrocampo"),
        })
    squadre.sort(key=lambda x: -x["forza"])
    for i, x in enumerate(squadre, 1):
        x["rango"] = i
    futura = stagione > ris.ultima_stimata
    d = ris.deriva.get(stagione)
    k = float(d["cursore"]) if d else None
    return {
        "stagione": stagione,
        "tipo": "stimata" if not futura else ("creata" if d else "non creata"),
        "ultima_stagione_stimata": ris.ultima_stimata,
        "stima_id": ris.stima_id,
        "creabile": futura and d is None and _creata(ris, stagione - 1),
        "livello": {"mu": r["mu"], "gol_attesi": ris.gol_attesi(stagione),
                    **({} if not futura else {**ris.livello,
                                              "cursore": None if d is None else float(d["cursore_livello"]),
                                              "z": None if d is None else float(d["z_livello"])})},
        "propagazione": _propagazione(ris, stagione),
        "deriva": None if not futura else {
            "cursore": k, "neutro": servizio.CURSORE_DERIVA_NEUTRO, "massimo": servizio.CURSORE_DERIVA_MAX,
            "sigma_componente": ris.sigma,
            "movimento_forza_stagione": None if k is None else k * ris.assi["sigma_forza"],
            "estrazione": r["deriva"],
            "richiamo": _richiamo(ris, r, servizio.CURSORE_DERIVA_NEUTRO if k is None else k,
                                  servizio.CURSORE_RICHIAMO_NEUTRO if d is None
                                  else float(d.get("cursore_richiamo", servizio.CURSORE_RICHIAMO_NEUTRO))),
        },
        "forze_motore": ris.descrizione(stagione),
        "partite_simulate": db.partite_simulate_da(stagione),
        "nota": NOTA_CONDIZIONATI,
        "squadre": squadre,
    }


def _estrai_e_scrivi(ris: servizio.RisolutoreForze, stagione: int, cursore: float, cursore_livello: float,
                     cursore_richiamo: float) -> int:
    base = ris.risolvi(stagione - 1)
    tentativo = db.prossimo_tentativo_deriva(stagione)
    z = servizio.estrai_z(servizio.SEME_PREDEFINITO, stagione, tentativo, base["att"].keys())
    z_l = servizio.estrai_livello(servizio.SEME_PREDEFINITO, stagione, tentativo)
    return db.scrivi_estrazione(stagione, stagione - 1, ris.stima_id, tentativo, servizio.SEME_PREDEFINITO,
                                ris.sigma, cursore, z, z_l, cursore_livello, cursore_richiamo)


@router.post("/api/forze/stagione")
def crea_stagione(req: CreaStagioneRequest):
    """Crea le forze di una stagione futura: estrae la deriva una volta e la salva."""
    _visibile(req.stagione)
    k = _controlla_cursore(req.cursore)
    k_l = _controlla_cursore(req.cursore_livello)
    k_r = _controlla_richiamo(req.cursore_richiamo)
    with db.transazione():
        ris = _risolutore()
        if req.impronta is not None and req.impronta != _anteprima(ris, req.stagione, k, k_l, k_r)["impronta"]:
            _errore("lo stato è cambiato dopo l'anteprima: rifai l'anteprima e conferma quella nuova")
        if req.stagione <= ris.ultima_stimata:
            _errore(f"la stagione {req.stagione} è stimata: le sue forze vengono dalla stima, non dalla deriva")
        if req.stagione in ris.deriva:
            _errore(f"la stagione {req.stagione} esiste già: per un'altra estrazione usa «Estrai di nuovo»")
        if not _creata(ris, req.stagione - 1):
            _errore(f"crea prima la stagione {req.stagione - 1}: ogni stagione parte dalla precedente")
        _blocco_simulate(req.stagione, f"creare le forze della stagione {req.stagione}")
        eid = _estrai_e_scrivi(ris, req.stagione, k, k_l, k_r)
    return {"stagione": req.stagione, "estrazione_id": eid, **leggi_forze_stagione(req.stagione)}


@router.post("/api/forze/estrai")
def estrai_di_nuovo(req: EstraiRequest):
    """Nuova estrazione della deriva di una stagione (tentativo successivo),
    con lo stesso cursore. Quella di prima resta nel registro."""
    _visibile(req.stagione)
    with db.transazione():
        ris = _risolutore()
        d = ris.deriva.get(req.stagione)
        if d is None:
            _errore(f"la stagione {req.stagione} non ha un'estrazione: creala prima")
        k_r = float(d.get("cursore_richiamo", servizio.CURSORE_RICHIAMO_NEUTRO))
        if req.impronta is not None and req.impronta != _anteprima(
                ris, req.stagione, float(d["cursore"]), float(d["cursore_livello"]), k_r)["impronta"]:
            _errore("lo stato è cambiato dopo l'anteprima: rifai l'anteprima e conferma quella nuova")
        _blocco_simulate(req.stagione, f"estrarre di nuovo la deriva della stagione {req.stagione}")
        eid = _estrai_e_scrivi(ris, req.stagione, float(d["cursore"]), float(d["cursore_livello"]), k_r)
    return {"stagione": req.stagione, "estrazione_id": eid, **leggi_forze_stagione(req.stagione)}


@router.put("/api/forze/deriva")
def cambia_cursore_deriva(req: CursoreDerivaRequest):
    """Riscala la stessa estrazione (forze e/o livello dei gol): stesso mondo,
    più o meno mobile."""
    _visibile(req.stagione)
    if req.cursore is None and req.cursore_livello is None and req.cursore_richiamo is None:
        _errore("indica cursore (forze), cursore_livello (livello dei gol) e/o cursore_richiamo")
    k = None if req.cursore is None else _controlla_cursore(req.cursore)
    k_l = None if req.cursore_livello is None else _controlla_cursore(req.cursore_livello)
    k_r = None if req.cursore_richiamo is None else _controlla_richiamo(req.cursore_richiamo)
    with db.transazione():
        ris = _risolutore()
        d = ris.deriva.get(req.stagione)
        if d is None:
            _errore(f"la stagione {req.stagione} non ha un'estrazione: creala prima")
        attuale_r = float(d.get("cursore_richiamo", servizio.CURSORE_RICHIAMO_NEUTRO))
        if ((k is not None and float(d["cursore"]) != k) or (k_l is not None and float(d["cursore_livello"]) != k_l)
                or (k_r is not None and attuale_r != k_r)):
            _blocco_simulate(req.stagione, f"cambiare il cursore di deriva della stagione {req.stagione}")
            db.imposta_cursore_deriva(req.stagione, k, k_l, k_r)
    return leggi_forze_stagione(req.stagione)


@router.put("/api/forze/manuale")
def imposta_forza_manuale(req: ManualeRequest):
    """Valori manuali di attacco e difesa (null cancella). Passano alle
    stagioni successive non stimate, che partono dalla forza effettiva: la
    risposta (come GET /api/forze) lo dice in `propagazione`, con l'elenco."""
    _visibile(req.stagione)
    campi = {k: getattr(req, k) for k in ("att", "dif") if k in req.model_fields_set}
    if not campi:
        _errore("indica att e/o dif (null per tornare al valore stimato o estratto)")
    for k, v in campi.items():
        if v is not None and not (math.isfinite(v) and abs(v) < 5):
            _errore(f"{k} fuori scala: {v}")
    with db.transazione():
        if not db.imposta_manuale(req.squadra_id, req.stagione, **campi):
            _errore(f"nessuna riga di forze per la squadra {req.squadra_id} nella stagione {req.stagione}: "
                    "per una stagione futura creala prima")
    return {"avviso": _avviso_simulate(req.stagione), **leggi_forze_stagione(req.stagione)}


def _impronta_impostazioni(salvate) -> str:
    return hashlib.sha256(json.dumps(salvate, sort_keys=True).encode()).hexdigest()


@router.get("/api/impostazioni/simulatore")
def leggi_impostazioni():
    salvate = db.leggi_impostazioni()
    return {"cursori": {**servizio.CURSORI_PREDEFINITI, **(salvate or {})}, "salvate": salvate is not None,
            "neutri": servizio.CURSORI_PREDEFINITI, "impronta": _impronta_impostazioni(salvate)}


@router.put("/api/impostazioni/simulatore")
def scrivi_impostazioni(req: ImpostazioniRequest):
    fuori = set(req.cursori) - set(servizio.CURSORI_PREDEFINITI)
    if fuori:
        _errore(f"cursori sconosciuti: {sorted(fuori)}")
    c = {**servizio.CURSORI_PREDEFINITI, **{k: float(v) for k, v in req.cursori.items()}}
    if not all(math.isfinite(v) and 0.0 <= v <= 1.0 for v in c.values()):
        _errore("i cursori della distribuzione stanno in [0, 1]")
    with db.transazione():
        if req.impronta is not None and req.impronta != _impronta_impostazioni(db.leggi_impostazioni()):
            _errore("le impostazioni sono cambiate dopo che le hai lette: ricarica e conferma di nuovo")
        db.scrivi_impostazioni(c)
    return leggi_impostazioni()


# ── Pannello, fase 1: stato, storia, anteprima della deriva ──────────────────

@router.get("/api/pannello/stato")
def stato_pannello():
    """Stima in uso, stagioni disponibili con il loro tipo, stagione sotto test."""
    ris = _risolutore()
    rec = db.leggi_stima()
    t = db.stagione_sotto_test()
    ultima = max([ris.ultima_stimata, *ris.deriva.keys()])
    stagioni = []
    for st in range(min(ris.stima.stagioni), ultima + 2):
        tipo = "stimata" if st <= ris.ultima_stimata else ("creata" if st in ris.deriva else "non creata")
        stagioni.append({"stagione": st, "tipo": tipo,
                         "visibile": t is None or st < t["stagione"]})
    return {
        "stima": {"id": int(rec["id"]), "nota": rec.get("note"), "creata": str(rec.get("creata")),
                  "versione_modello": rec.get("versione_modello")},
        "ultima_stagione_stimata": ris.ultima_stimata,
        "stagioni": stagioni,
        "sotto_test": None if t is None else {"stagione": t["stagione"], "attivata": str(t["attivata"]),
                                              "nota": t["nota"], "autore_cieco": t["autore_cieco"]},
        "deriva": {"sigma_componente": ris.sigma, "neutro": servizio.CURSORE_DERIVA_NEUTRO,
                   "massimo": servizio.CURSORE_DERIVA_MAX},
        "livello": ris.livello,
    }


@router.get("/api/pannello/storia")
def storia_forze():
    """Forza effettiva di ogni squadra in ogni stagione stimata o creata,
    escluse quelle nascoste da una stagione sotto test."""
    ris = _risolutore()
    t = db.stagione_sotto_test()
    ultima = max([ris.ultima_stimata, *ris.deriva.keys()])
    stagioni = [st for st in range(min(ris.stima.stagioni), ultima + 1)
                if t is None or st < t["stagione"]]
    reg = RegistroSquadre.da_file()
    squadre = {}
    for st in stagioni:
        r = ris.risolvi(st)
        for q in r["att"]:
            riga = ris.righe.get((st, q)) or {}
            squadre.setdefault(q, []).append({"stagione": st, "forza": r["att"][q] + r["dif"][q],
                                              "se": riga.get("se_forza") if st <= ris.ultima_stimata else None,
                                              "provenienza": r["provenienza"][q]})
    return {"stagioni": stagioni, "nascoste_da": None if t is None else t["stagione"],
            "squadre": [{"id": q, "nome": reg.nome_di(q), "forze": v} for q, v in sorted(squadre.items())]}


# ── Pannello, fase 4: lo storico ─────────────────────────────────────────────

NOTA_STORICO = ("Attesi in campione: calcolati con la stima corrente sulle stesse partite da cui è stimata. "
                "Descrivono l'adattamento del modello, non sono previsioni.")


NOTA_INTERVALLO_LIVELLO = "incertezza della stima del livello, non variabilità della stagione"


def _non_cieco() -> None:
    try:
        servizio.controlla_non_cieco()
    except servizio.AutoreInCieco as e:
        raise HTTPException(403, {"messaggio": str(e), "autore_cieco": True})


@router.get("/api/pannello/storico")
def storico():
    """Livello dei gol e supplementari per stagione, dai dati di export_grafici
    con la stima corrente. Sola lettura. La stagione sotto test e le successive
    sono escluse dai dati e dagli attesi; con l'autore in cieco, 403."""
    _non_cieco()
    rec = db.leggi_stima()
    if rec is None:
        _errore("nessuna stima salvata")
    t = db.stagione_sotto_test()
    fino_a = None if t is None else int(t["stagione"])
    c = export_grafici.calcola(int(rec["id"]), fino_a=fino_a, champions=False, squadre=False)
    tab = c["tabelle"]
    livello = [{"stagione": s, "partite": n, "gol_osservati": oss, "gol_attesi_calendario": cal,
                "gol_indice": ind, "gol_indice_95": list(i95)}
               for (s, n, oss, _mu, _se, ind, cal), i95 in zip(tab["livello_gol.csv"][1], c["livello_95"])]
    supplementari = [{"stagione": s, "partite": n, "osservati": et, "attesi_con_eta": a, "attesi_eta_zero": a0,
                      "rigori_osservati": po, "rigori_attesi": pa}
                     for s, n, et, a, a0, po, pa in tab["supplementari_stagione.csv"][1]]
    return {"stima": {"id": c["stima_id"]}, "in_campione": True, "nota": NOTA_STORICO,
            "stagioni": c["stagioni"], "esclusa_da": fino_a,
            "livello": livello, "nota_intervallo_livello": NOTA_INTERVALLO_LIVELLO,
            "supplementari": supplementari}


ESTRAZIONI_ANTEPRIMA = 400


def _calendario(stagione: int, ris) -> tuple:
    """Abbinamenti per i gol attesi: il calendario della stagione se esiste,
    altrimenti quello dell'ultima stagione che ne ha uno (approssimazione dichiarata in
    `calendario_usato`)."""
    reg = RegistroSquadre.da_file()
    for st in range(stagione, 0, -1):
        righe = db.righe_partite(st)
        if righe:
            idx = {q: i for i, q in enumerate(ris.stima.squadre)}
            ci = np.array([idx[reg.id_di(r["squadra_casa"])] for r in righe])
            ti = np.array([idx[reg.id_di(r["squadra_trasferta"])] for r in righe])
            h = np.array([0.0 if str(r.get("campo") or "").strip().casefold() == "neutro" else 1.0 for r in righe])
            rot = np.array([rotazione_formazioni(str(r["Competizione"]), str(r["giornata"])) for r in righe])
            return st, ci, ti, h, rot
    raise HTTPException(409, {"messaggio": "nessun calendario da cui calcolare i gol attesi"})


def _gol_medi(ris, cal, att: np.ndarray, dif: np.ndarray, mu: np.ndarray) -> np.ndarray:
    """Gol attesi per partita sul calendario, per ogni riga di att/dif (n, K) e mu (n,)."""
    _, ci, ti, h, rot = cal
    s = ris.stima
    o = 0.0
    if s.c_rotazione is not None and rot.any():
        delta = (att[:, ci] + dif[:, ci]) - (att[:, ti] + dif[:, ti])
        o = np.where(rot[None, :], 0.5 * s.tetto_rotazione * forma_rotazione(delta, s.c_rotazione,
                                                                              s.forma_rotazione)[0], 0.0)
    lc = np.exp(mu[:, None] + att[:, ci] - dif[:, ti] + s.h_att * h - o)
    lt = np.exp(mu[:, None] + att[:, ti] - dif[:, ci] - s.h_dif * h + o)
    return (lc + lt).mean(axis=1)


def _anteprima(ris, stagione: int, k: float, k_l: float, k_r: float = servizio.CURSORE_RICHIAMO_NEUTRO) -> dict:
    """Che cosa produrrebbe l'estrazione (il prossimo tentativo) con questi
    cursori, senza scrivere niente; più la distribuzione sui dadi possibili."""
    if stagione <= ris.ultima_stimata:
        _errore(f"la stagione {stagione} è stimata: le sue forze vengono dalla stima, non dalla deriva")
    if not _creata(ris, stagione - 1):
        _errore(f"crea prima la stagione {stagione - 1}: ogni stagione parte dalla precedente")
    base = ris.risolvi(stagione - 1)
    squadre = list(ris.stima.squadre)
    att_b = np.array([base["att"][q] for q in squadre])
    dif_b = np.array([base["dif"][q] for q in squadre])
    lv, ax = ris.livello, ris.assi
    passo = lambda a_, d_, za_, zd_: servizio.passo_assi(a_, d_, za_, zd_, k, k_r,  # noqa: E731
                                                          ax["sigma_forza"], ax["sigma_stile"])
    mu_atteso = lv["mu_medio"] + lv["rho"] * (base["mu"] - lv["mu_medio"])
    tentativo = db.prossimo_tentativo_deriva(stagione)
    z = servizio.estrai_z(servizio.SEME_PREDEFINITO, stagione, tentativo, squadre)
    z_l = servizio.estrai_livello(servizio.SEME_PREDEFINITO, stagione, tentativo)
    za = np.array([z[q][0] for q in squadre])
    zd = np.array([z[q][1] for q in squadre])
    manuali = {q for q in squadre if (ris.righe.get((stagione, q)) or {}).get("att_manuale") is not None
               or (ris.righe.get((stagione, q)) or {}).get("dif_manuale") is not None}
    att, dif = passo(att_b, dif_b, za, zd)
    mu = mu_atteso + k_l * lv["sigma"] * z_l
    cal = _calendario(stagione, ris)
    # distribuzione sui dadi possibili (stessi cursori)
    rng = np.random.default_rng(12345)
    K = len(squadre)
    ZA = rng.standard_normal((ESTRAZIONI_ANTEPRIMA, 2, K))
    ZA = (ZA - ZA.mean(axis=2, keepdims=True)) * math.sqrt(K / (K - 1))
    A, D = passo(att_b[None, :], dif_b[None, :], ZA[:, 0, :], ZA[:, 1, :])
    M = mu_atteso + k_l * lv["sigma"] * rng.standard_normal(ESTRAZIONI_ANTEPRIMA)
    gol_dadi = _gol_medi(ris, cal, A, D, M)
    sd_dadi = (A + D).std(axis=1, ddof=1)
    gol_questo = float(_gol_medi(ris, cal, att[None, :], dif[None, :], np.array([mu]))[0])
    reg = RegistroSquadre.da_file()
    mosse = sorted(((float((att[i] + dif[i]) - (att_b[i] + dif_b[i])), q) for i, q in enumerate(squadre)
                    if q not in manuali),
                   key=lambda x: -abs(x[0]))[:5]
    impronta = hashlib.sha256(json.dumps({
        "stima": ris.stima_id, "stagione": stagione, "tentativo": tentativo, "k": k, "k_l": k_l, "k_r": k_r,
        "base": [round(v, 12) for v in np.r_[att_b, dif_b, [base["mu"]]].tolist()],
        "manuali": sorted(manuali)}, sort_keys=True).encode()).hexdigest()
    # riferimento: gol al 90' osservati nella stagione prima (partite scritte a mano, 90' noto)
    righe_prec = [r for r in db.leggi_partite_per_stima().to_dict("records") if int(r["stagione"]) == stagione - 1]
    novanta = [p.risultato.novanta for p in carica_partite(righe_prec).partite if p.risultato.novanta_osservato]
    gol_osservati = float(np.mean([a + b for a, b in novanta])) if novanta else None
    return {
        "stagione": stagione, "operazione": "estrai di nuovo" if stagione in ris.deriva else "crea",
        "tentativo": tentativo, "cursore": k, "cursore_livello": k_l, "cursore_richiamo": k_r,
        "richiamo": _richiamo(ris, base, k, k_r), "impronta": impronta,
        "calendario_usato": int(cal[0]),
        "gol_attesi": {"questa_estrazione": gol_questo, "media": float(gol_dadi.mean()),
                       "mediana": float(np.median(gol_dadi)),
                       "stagione_prima_osservati": gol_osservati,
                       "intervallo_95": [float(np.percentile(gol_dadi, 2.5)), float(np.percentile(gol_dadi, 97.5))],
                       "stagione_prima": float(_gol_medi(ris, cal, att_b[None, :], dif_b[None, :],
                                                         np.array([base["mu"]]))[0])},
        "dispersione_forze": {"questa_estrazione": float((att + dif).std(ddof=1)),
                              "media": float(sd_dadi.mean()), "mediana": float(np.median(sd_dadi)),
                              "intervallo_95": [float(np.percentile(sd_dadi, 2.5)), float(np.percentile(sd_dadi, 97.5))],
                              "stagione_prima": float((att_b + dif_b).std(ddof=1)),
                              "definizione": "deviazione standard campionaria (n−1) della forza att + dif fra le squadre"},
        "squadre_che_si_muovono_di_piu": [{"id": q, "nome": reg.nome_di(q), "variazione_forza": v} for v, q in mosse],
        "manuali_invariate": len(manuali),
        "nota": ("I gol attesi sono valori attesi sul calendario indicato; l'intervallo viene dai dadi della "
                 "deriva, la variabilità delle singole partite si aggiunge. Nessuna scrittura."),
    }


@router.get("/api/pannello/anteprima-deriva")
def anteprima_deriva(stagione: int, cursore: float = servizio.CURSORE_DERIVA_NEUTRO,
                     cursore_livello: float = servizio.CURSORE_DERIVA_NEUTRO,
                     cursore_richiamo: float = servizio.CURSORE_RICHIAMO_NEUTRO):
    """Anteprima di «estrai» / «estrai di nuovo» con questi cursori: le forze
    che risulterebbero (le 5 che si muovono di più), i gol attesi con
    intervallo, la dispersione attesa. Si conferma passando l'impronta."""
    _visibile(stagione)
    ris = _risolutore()
    return _anteprima(ris, stagione, _controlla_cursore(cursore), _controlla_cursore(cursore_livello),
                      _controlla_richiamo(cursore_richiamo))


# ── Pannello, fase 2: frequenze dei punteggi ai cursori ──────────────────────

@router.get("/api/pannello/frequenze")
def tabella_frequenze(stagione: int, conteggi: float = 1.0, scarto: float = 1.0, eliminazioni: float = 1.0,
                      stima: Optional[int] = None):
    """Frequenze attese (analitiche) per stagione: modello base, con i cursori,
    differenza, banda del caso, osservate. Nessuna scrittura. `stima`: id di
    una stima salvata (predefinita: la corrente), per forme e forze."""
    from src.simulazione import frequenze as F
    _non_cieco()
    _visibile(stagione)
    c = {"conteggi": conteggi, "scarto": scarto, "eliminazioni": eliminazioni}
    if not all(math.isfinite(v) and 0.0 <= v <= 1.0 for v in c.values()):
        _errore("i cursori della distribuzione stanno in [0, 1]")
    try:
        if stima is None:
            ris = _risolutore()
        else:
            rec = db.leggi_stima(stima)
            if rec is None:
                _errore(f"la stima {stima} non esiste")
            ris = servizio.RisolutoreForze.da_db(rec)
        return F.frequenze(stagione, c, ris)
    except ValueError as e:
        _errore(str(e))
