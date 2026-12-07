"""
Lettura dello storico partite per la stima del modello.

Notazione dei risultati (inserimento manuale storico, vedi docs/simulatore-spec.md):

    a-b              finita nei tempi regolamentari.
    a-b [c-d]        decisa ai supplementari: a-b finale, c-d al 90'.
    a-b (x-y)        decisa ai rigori: a-b a fine supplementari (include gli
                     eventuali gol dei supplementari), x-y rigori. Il 90' NON è
                     scritto.
    a-b [c-d] (x-y)  formato combinato: supplementari e poi rigori, c-d al 90'.
                     Storicamente non usato; il motore lo scrive per ogni
                     partita ai rigori, anche senza gol nei supplementari
                     (spec 10.15). Lo storico non si tocca.
    *                dopo il punteggio principale: squadra che passa il turno.
                     Solo informativo.

Punteggio al 90' nelle partite ai rigori senza quadre. Si va ai rigori solo se il
confronto (partita singola o totale andata/ritorno) è ancora in parità dopo i
supplementari. Poiché era in parità anche al 90', i gol dei supplementari sono
pari, (j, j), e il 90' è (a-j, b-j) per un j in 0..min(a, b). Lo stesso vale per
i ritorni con punteggio non in parità, es. 2-1 (3-4). Quando min(a, b) = 0
c'è un solo candidato e il 90' è osservato esattamente.

Modulo puro: niente pandas, niente DB.
"""
from __future__ import annotations

import enum
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping

from src.squadre import RegistroSquadre

Punteggio = tuple[int, int]

# Versione della lettura dei risultati: va salvata con ogni stima (provenienza).
# Incrementarla se cambia l'interpretazione della notazione o dei contesti.
VERSIONE_PARSER = "1"

_RX_RISULTATO = re.compile(
    r"""^\s*
        (?P<a>\d+)\s*-\s*(?P<b>\d+)\s*
        (?P<asterisco>\*)?\s*
        (?:\[\s*(?P<c>\d+)\s*-\s*(?P<d>\d+)\s*\])?\s*
        (?:\(\s*(?P<x>\d+)\s*-\s*(?P<y>\d+)\s*\))?\s*
    $""",
    re.VERBOSE,
)


class RisultatoNonValido(ValueError):
    """Stringa risultato non interpretabile o incoerente con la notazione."""


class Caso(enum.Enum):
    REGOLAMENTARE = "regolamentare"
    SUPPLEMENTARI = "supplementari"
    RIGORI = "rigori"


@dataclass(frozen=True)
class Risultato:
    finale: Punteggio
    """Punteggio scritto: a fine supplementari se giocati, altrimenti al 90'."""
    novanta_scritto: Punteggio | None
    """Punteggio al 90' tra quadre, se presente."""
    rigori: Punteggio | None
    asterisco: bool = False

    @property
    def caso(self) -> Caso:
        if self.rigori is not None:
            return Caso.RIGORI
        if self.novanta_scritto is not None:
            return Caso.SUPPLEMENTARI
        return Caso.REGOLAMENTARE

    @property
    def supplementari_giocati(self) -> bool:
        return self.caso is not Caso.REGOLAMENTARE

    def candidati_90(self) -> list[Punteggio]:
        """Punteggi al 90' compatibili con la notazione (sempre almeno uno)."""
        if self.novanta_scritto is not None or self.caso is Caso.REGOLAMENTARE:
            return [self.novanta_scritto or self.finale]
        a, b = self.finale
        return [(a - j, b - j) for j in range(min(a, b) + 1)]

    @property
    def novanta(self) -> Punteggio | None:
        """Punteggio al 90' se determinato univocamente, altrimenti None."""
        c = self.candidati_90()
        return c[0] if len(c) == 1 else None

    @property
    def novanta_osservato(self) -> bool:
        return self.novanta is not None

    def gol_supplementari(self, novanta: Punteggio) -> Punteggio:
        """Gol segnati nei supplementari dato un punteggio al 90' candidato."""
        return (self.finale[0] - novanta[0], self.finale[1] - novanta[1])


def parse_risultato(testo: str) -> Risultato:
    """Interpreta una stringa risultato. Solleva RisultatoNonValido."""
    m = _RX_RISULTATO.match(str(testo))
    if not m:
        raise RisultatoNonValido(f"formato non riconosciuto: {testo!r}")
    g = m.groupdict()
    finale = (int(g["a"]), int(g["b"]))
    novanta = (int(g["c"]), int(g["d"])) if g["c"] is not None else None
    rigori = (int(g["x"]), int(g["y"])) if g["x"] is not None else None
    r = Risultato(finale=finale, novanta_scritto=novanta, rigori=rigori,
                  asterisco=g["asterisco"] is not None)
    _valida(r, testo)
    return r


def _valida(r: Risultato, testo: str) -> None:
    if r.rigori is not None and r.rigori[0] == r.rigori[1]:
        raise RisultatoNonValido(f"rigori in parità: {testo!r}")
    if r.novanta_scritto is None:
        return
    e, f = r.gol_supplementari(r.novanta_scritto)
    if e < 0 or f < 0:
        raise RisultatoNonValido(f"punteggio al 90' maggiore del finale: {testo!r}")
    if r.rigori is None and e == f:
        # Deciso ai supplementari: il confronto era pari al 90' e non lo è più,
        # quindi i gol dei supplementari non possono essere in parità.
        raise RisultatoNonValido(f"supplementari decisivi ma gol supplementari in parità: {testo!r}")
    if r.rigori is not None and e != f:
        # Formato combinato: i gol dei supplementari devono essere in parità per
        # arrivare ai rigori. Anche (0, 0): il motore scrive sempre il 90' delle
        # partite ai rigori (spec 10.15); lo storico non lo usa mai.
        raise RisultatoNonValido(f"formato combinato incoerente: {testo!r}")


def esito_punteggio_scritto(r: Risultato) -> int:
    """+1 vince la squadra di casa, 0 pari, -1 vince la trasferta.

    Usa il punteggio scritto (dopo i supplementari) e ignora i rigori: è la
    convenzione della tabella di Pullsar nella spec (vittoria ai rigori = pari).
    """
    a, b = r.finale
    return (a > b) - (a < b)


# ── Partite ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Partita:
    indice: int
    """Posizione della riga nella sorgente (per risalire al dato grezzo)."""
    stagione: int
    competizione: str
    giornata: str
    tipo: str | None
    ordine: int
    casa: int
    trasferta: int
    neutro: bool
    risultato: Risultato

    def esito_per(self, squadra_id: int) -> int:
        """Esito (+1/0/-1) dal punto di vista di `squadra_id`, rigori = pari."""
        e = esito_punteggio_scritto(self.risultato)
        if squadra_id == self.casa:
            return e
        if squadra_id == self.trasferta:
            return -e
        raise ValueError(f"la squadra {squadra_id} non gioca la partita {self.indice}")


@dataclass(frozen=True)
class Scarto:
    indice: int
    motivo: str
    riga: Mapping


@dataclass
class Storico:
    partite: list[Partita] = field(default_factory=list)
    scartate: list[Scarto] = field(default_factory=list)
    impronta: dict | None = None
    """Impronta del dataset da cui è stato letto (vedi `impronta_righe`);
    None per gli storici costruiti a mano (es. sottoinsiemi di stagioni)."""
    escluse_non_manuali: int = 0
    """Righe generate dal motore (o generate e corrette) lasciate fuori."""


def _riga_canonica(riga: Mapping) -> list:
    return [
        _intero(riga.get("stagione")), str(riga.get("Competizione") or ""), str(riga.get("giornata") or ""),
        str(riga.get("tipo") or ""), _intero(riga.get("ordine")), str(riga.get("squadra_casa") or ""),
        str(riga.get("squadra_trasferta") or ""), str(riga.get("campo") or "").strip(),
        str(riga.get("risultato") or "").strip(),
    ]


def impronta_righe(righe: list[Mapping]) -> dict:
    """Conteggio e SHA-256 delle righe in forma canonica, indipendente
    dall'ordine e dai campi tecnici (id). Va salvata con ogni stima, così si sa
    sempre da quali dati viene."""
    canon = sorted(_riga_canonica(r) for r in righe)
    h = hashlib.sha256(json.dumps(canon, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return {"righe": len(canon), "sha256": h.hexdigest()}


def _intero(v, default: int = 0) -> int:
    if v is None:
        return default
    if isinstance(v, float) and math.isnan(v):
        return default
    return int(v)


def carica_partite(righe: Iterable[Mapping], registro: RegistroSquadre | None = None) -> Storico:
    """Converte le righe (formato export / tabella `partite`) in Partita.

    Le righe senza risultato o con risultato non interpretabile finiscono in
    `scartate`. Una squadra fuori registro o un `campo` incoerente sollevano
    eccezione: sono errori di integrità dei dati, non partite da scartare.
    """
    registro = registro or RegistroSquadre.da_file()
    # Solo risultati scritti a mano (spec 10.15): le righe generate dal motore,
    # anche corrette, non entrano mai nella stima. Le righe senza la colonna
    # vengono da export precedenti al simulatore, quindi sono tutte manuali.
    tutte = list(righe)
    righe = [r for r in tutte if r.get("origine") in (None, "manuale")]
    storico = Storico(impronta=impronta_righe(righe), escluse_non_manuali=len(tutte) - len(righe))
    # Ordine canonico: le partite si visitano nell'ordine della chiave
    # dell'impronta, che dipende solo dal contenuto. Così la stima non dipende
    # dall'ordine in cui arrivano le righe (ordine fisico di Postgres, che
    # cambia a ogni UPDATE, o ordine di un export). `indice` resta la
    # posizione nella sorgente.
    for i in sorted(range(len(righe)), key=lambda k: (_riga_canonica(righe[k]), k)):
        riga = righe[i]
        testo = str(riga.get("risultato") or "").strip()
        if not testo:
            storico.scartate.append(Scarto(i, "senza risultato", riga))
            continue
        try:
            risultato = parse_risultato(testo)
        except RisultatoNonValido as exc:
            storico.scartate.append(Scarto(i, str(exc), riga))
            continue

        casa_nome, trasf_nome = riga["squadra_casa"], riga["squadra_trasferta"]
        campo = str(riga.get("campo") or "").strip()
        neutro = campo.casefold() == "neutro"
        if not neutro and campo != casa_nome:
            raise ValueError(
                f"riga {i}: campo {campo!r} non è né 'Neutro' né la squadra di casa {casa_nome!r}"
            )
        storico.partite.append(Partita(
            indice=i,
            stagione=_intero(riga["stagione"]),
            competizione=str(riga.get("Competizione") or ""),
            giornata=str(riga.get("giornata") or ""),
            tipo=riga.get("tipo"),
            ordine=_intero(riga.get("ordine")),
            casa=registro.id_di(casa_nome),
            trasferta=registro.id_di(trasf_nome),
            neutro=neutro,
            risultato=risultato,
        ))
    return storico


def fase_a_punti(giornata: str) -> bool:
    """Giornate di campionato o di girone: nessun supplementare."""
    return "Giornata" in giornata or "Girone" in giornata


def profondita_turno(competizione: str, giornata: str) -> int:
    """Profondità del turno a eliminazione (spec 10.14), come la descrive
    l'autore ("dagli ottavi in poi, e soprattutto dai quarti"):
    0 primi turni, play off e playout; 1 ottavi; 2 quarti, semifinali, finali
    (comprese Final Four e Supercoppa). Andata e ritorno hanno la stessa."""
    if "Ottavi" in giornata:
        return 1
    if giornata.startswith("Playout"):
        return 0
    if re.search(r"Quarti|Semifinal|Finale|Final Four|SuperCup", giornata):
        return 2
    return 0


COMPETIZIONE_ROTAZIONE = "galactic champions cup"
FASE_ROTAZIONE = "Fase 1 - Girone"


def rotazione_formazioni(competizione: str, giornata: str) -> bool:
    """Prima fase a gironi della Champions Cup (gironi da 6, passano in 4).

    Lì l'autore schierava formazioni rimaneggiate (spec 10.10): il favorito
    rende meno di quanto dice la forza. La seconda fase a gironi (campo
    neutro) e la fase a eliminazione no."""
    return competizione == COMPETIZIONE_ROTAZIONE and giornata.startswith(FASE_ROTAZIONE)


def giornata_andata(giornata_ritorno: str) -> str:
    """Nome della giornata d'andata di un ritorno."""
    return giornata_ritorno.replace("Ritorno", "Andata")


def regola_supplementari(giornata: str, andata: Punteggio | None = None) -> int | None:
    """Regola dei supplementari per una partita (confermata da Simone): una
    sola funzione, usata dalla lettura dello storico e dal motore.

    None: mai (fase a punti, oppure andata di un doppio confronto).
    d (intero): si giocano se la differenza reti al 90' casa − trasferta vale d.
    Gara secca: d = 0. Ritorno: `andata` è il punteggio finale dell'andata
    (u, v), con u i gol di chi all'andata era in casa, cioè di chi al ritorno
    gioca in trasferta; il totale è pari quando x − y = u − v.
    La regola è ricavata dalla struttura dei nomi delle giornate; i test la
    confrontano con tutti i supplementari dello storico.
    """
    if fase_a_punti(giornata) or "Andata" in giornata:
        return None
    if "Ritorno" in giornata:
        if andata is None:
            raise ValueError(f"ritorno senza andata: {giornata!r}")
        return andata[0] - andata[1]
    return 0


def contesti_supplementari(storico: Storico) -> dict[int, int | None]:
    """Per ogni partita (per `indice`), quando si giocano i supplementari
    (`regola_supplementari`, con l'andata cercata nello storico)."""
    per_giornata: dict[tuple, list[Partita]] = {}
    for p in storico.partite:
        per_giornata.setdefault((p.stagione, p.competizione, p.giornata), []).append(p)

    contesti: dict[int, int | None] = {}
    for p in storico.partite:
        andata = None
        if "Ritorno" in p.giornata and not fase_a_punti(p.giornata):
            chiave = (p.stagione, p.competizione, giornata_andata(p.giornata))
            andate = [q for q in per_giornata.get(chiave, [])
                      if q.casa == p.trasferta and q.trasferta == p.casa]
            if len(andate) != 1:
                raise ValueError(f"ritorno senza andata univoca: partita {p.indice} ({p.giornata})")
            andata = andate[0].risultato.finale
        contesti[p.indice] = regola_supplementari(p.giornata, andata)
    return contesti


def carica_json(path: Path | str, registro: RegistroSquadre | None = None) -> Storico:
    """Carica un file di export dell'app (`{"tipo": ..., "partite": [...]}`)."""
    dati = json.loads(Path(path).read_text(encoding="utf-8"))
    return carica_partite(dati["partite"], registro)
