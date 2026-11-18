"""
Collegamento fra il database e il motore (deliverable 4, spec 10.16): stima
corrente, forze per stagione, simulazione di righe della tabella `partite`.

Nessuna scrittura qui: i tentativi e i risultati passano da db (dentro
`db.operazione_motore`), gli endpoint decidono che cosa simulare.

Forze di una stagione non stimata (per esempio la 13): quelle dell'ultima
stagione stimata, cioè la media della passeggiata casuale (innovazione ε = 0).
I valori manuali si prendono solo dalle righe di forze_squadra della stagione
simulata, mai da quelle della stagione da cui le forze vengono copiate. È un
valore provvisorio finché il cursore di deriva (spec 10.16) non esiste.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

import src.db as db
from src.simulazione.dati import RisultatoNonValido, carica_partite, giornata_andata, parse_risultato
from src.simulazione.dinamico import StimaDinamica
from src.simulazione.motore import ForzeStagione, Motore, PartitaDaSimulare, SerieRigori
from src.simulazione.persistenza import DistribuzioneAssente, distribuzione_corrente, stima_da_record
from src.squadre import RegistroSquadre, SquadraSconosciuta

CURSORI_PREDEFINITI = {"conteggi": 1.0, "scarto": 1.0, "eliminazioni": 1.0}
SEME_PREDEFINITO = 0


class SimulazioneNonPossibile(ValueError):
    """Messaggio per l'interfaccia: che cosa manca e che cosa fare."""


def chiave_partita(stagione: int, competizione: str, giornata: str, casa: int, trasferta: int) -> str:
    return json.dumps(["partita", stagione, competizione, giornata, casa, trasferta], ensure_ascii=False)


def chiave_sorteggio(stagione: int, competizione: str, turno: str) -> str:
    return json.dumps(["sorteggio", stagione, competizione, turno], ensure_ascii=False)


def seme_sorteggio(seme: int, stagione: int, competizione: str, turno: str, tentativo: int) -> int:
    """Seme del sorteggio di un turno generato durante una simulazione: da
    identificativi stabili e dal tentativo, mai da hash() di Python."""
    testo = json.dumps([seme, stagione, competizione, turno, tentativo], ensure_ascii=False)
    return int.from_bytes(hashlib.sha256(testo.encode("utf-8")).digest()[:8], "little")


@dataclass
class ContestoMotore:
    motore: Motore
    stima: StimaDinamica
    stima_id: int
    cursori: dict
    seme: int
    registro: RegistroSquadre
    _forze: dict = field(default_factory=dict, repr=False)

    def forze(self, stagione: int) -> ForzeStagione:
        if stagione not in self._forze:
            stimate = [s for s in self.stima.stagioni if s <= stagione]
            if not stimate:
                raise SimulazioneNonPossibile(f"nessuna stagione stimata fino alla {stagione}")
            manuali = {r["squadra_id"]: (r["att_manuale"], r["dif_manuale"])
                       for r in db.leggi_forze(stagione) if r["modificato"]}
            self._forze[stagione] = ForzeStagione.da_stima(self.stima, max(stimate), manuali)
        return self._forze[stagione]

    def parametri(self) -> dict:
        return {"stima_id": self.stima_id, "cursori": self.cursori, "seme": self.seme}


def contesto_motore(cursori: dict | None = None, seme: int | None = None) -> ContestoMotore:
    """Motore alla posizione dei cursori sulla stima corrente (puntatore, mai
    un id scritto a mano), serie dei rigori dalle sole partite manuali."""
    rec = db.leggi_stima()
    try:
        modello, d = distribuzione_corrente(rec)
    except DistribuzioneAssente as exc:
        raise SimulazioneNonPossibile(str(exc)) from exc
    fuori = set(cursori or {}) - set(CURSORI_PREDEFINITI)
    if fuori:
        raise SimulazioneNonPossibile(f"cursori sconosciuti: {sorted(fuori)}")
    c = {**CURSORI_PREDEFINITI, **{k: float(v) for k, v in (cursori or {}).items()}}
    try:
        modello = modello.con_cursori(c["conteggi"], c["scarto"], c["eliminazioni"])
    except ValueError as exc:
        raise SimulazioneNonPossibile(str(exc)) from exc
    seme = SEME_PREDEFINITO if seme is None else int(seme)
    if seme < 0:
        raise SimulazioneNonPossibile("il seme è un intero non negativo")
    storico = carica_partite(db.leggi_partite_per_stima().to_dict("records"))
    motore = Motore(modello, d["supplementari"]["r"], d["supplementari"]["kappa_tie"],
                    SerieRigori.dallo_storico(storico))
    return ContestoMotore(motore, stima_da_record(rec), int(rec["id"]), c, seme, RegistroSquadre.da_file())


def _neutro(riga: dict) -> bool:
    return str(riga.get("campo") or "").strip().casefold() == "neutro"


def simula_righe(ctx: ContestoMotore, righe: list[dict]) -> dict[int, tuple[str, int]]:
    """Esiti delle righe (id → (testo, tentativo)). Ogni partita prende il
    tentativo successivo della sua chiave. Un ritorno senza la sua andata fra
    le righe usa il risultato dell'andata scritto nel DB."""
    partite: dict[int, PartitaDaSimulare] = {}
    for r in righe:
        s, comp, g = int(r["stagione"]), str(r["Competizione"]), str(r["giornata"])
        try:
            casa, trasf = ctx.registro.id_di(r["squadra_casa"]), ctx.registro.id_di(r["squadra_trasferta"])
        except SquadraSconosciuta as exc:
            raise SimulazioneNonPossibile(f"squadra fuori registro nella partita {r['id']}: {exc}") from exc
        t = db.prossimo_tentativo(chiave_partita(s, comp, g, casa, trasf))
        try:
            partite[int(r["id"])] = ctx.forze(s).partita(s, comp, g, casa, trasf, _neutro(r), t)
        except KeyError as exc:
            raise SimulazioneNonPossibile(
                f"squadra senza forza nella stima corrente: {r['squadra_casa']} o {r['squadra_trasferta']}") from exc
    chiavi = {p.chiave for p in partite.values()}
    andate = {}
    for p in partite.values():
        if p.ritorno and p.chiave_andata not in chiavi:
            andate[p.chiave_andata] = _andata_scritta(ctx, p)
    esiti = ctx.motore.simula(list(partite.values()), ctx.seme, andate)
    return {i: (esiti[p.chiave].testo, p.tentativo) for i, p in partite.items()}


def _andata_scritta(ctx: ContestoMotore, p: PartitaDaSimulare) -> tuple[int, int]:
    g = giornata_andata(p.giornata)
    casa, trasf = ctx.registro.nome_di(p.trasferta), ctx.registro.nome_di(p.casa)
    for r in db.partite_giornata(p.stagione, p.competizione, g):
        if r["squadra_casa"] == casa and r["squadra_trasferta"] == trasf:
            testo = str(r["risultato"] or "").strip()
            if not testo:
                break
            try:
                return parse_risultato(testo).finale
            except RisultatoNonValido as exc:
                raise SimulazioneNonPossibile(
                    f"andata {casa}-{trasf} ({g}) con risultato non leggibile {testo!r}: correggila") from exc
    raise SimulazioneNonPossibile(f"il ritorno {ctx.registro.nome_di(p.casa)}-{ctx.registro.nome_di(p.trasferta)} "
                                  f"richiede l'andata ({g}) con un risultato: simula o scrivi prima l'andata")
