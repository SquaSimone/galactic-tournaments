"""
Nomi pubblici: strato di sola presentazione.

La mappa sta in `nomi-pubblici.json`, accanto a questo file, e associa il nome
interno (esattamente come nel DB) al nome pubblico, per il progetto, le
squadre, le competizioni e alcune etichette dell'interfaccia.

Regola: nel DB, negli Excel, nei protocolli, nei report e nella storia git
restano i nomi interni. Questo modulo serve solo dove si mostra o si esporta
per il pubblico (interfaccia, CSV per il paper), e per tradurre all'indietro i
nomi che l'interfaccia rimanda al backend. Non va mai importato da stima,
impronta, congelamento, valutazione, sotto test, persistenza, backup
(/api/export/*) ed estrattore degli Excel: lo verifica test_nomi_pubblici.

Una squadra o competizione che non è nella mappa ha nome pubblico uguale al
nome interno.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

MAPPA_PATH = Path(__file__).with_name("nomi-pubblici.json")
SEGNAPOSTO = "DA DECIDERE"
SEZIONI = ("progetto", "squadre", "competizioni", "etichette_interfaccia")


class MappaNonValida(ValueError):
    """La mappa dei nomi pubblici non è coerente o contiene un segnaposto."""


def _inverti(d: dict[str, str], sezione: str) -> dict[str, str]:
    inv: dict[str, str] = {}
    for interno, pubblico in d.items():
        if pubblico in inv:
            raise MappaNonValida(f"{sezione}: nome pubblico duplicato {pubblico!r}")
        inv[pubblico] = interno
    return inv


@dataclass(frozen=True)
class NomiPubblici:
    progetto: dict[str, str]
    squadre: dict[str, str]
    competizioni: dict[str, str]
    etichette_interfaccia: dict[str, str]

    def __post_init__(self):
        for sez in SEZIONI:
            d = getattr(self, sez)
            for interno, pubblico in d.items():
                if not isinstance(interno, str) or not isinstance(pubblico, str) or not interno or not pubblico:
                    raise MappaNonValida(f"{sez}: voce non valida {interno!r} -> {pubblico!r}")
                if SEGNAPOSTO in pubblico.upper():
                    raise MappaNonValida(f"{sez}: {interno!r} ha ancora il segnaposto {pubblico!r}")
            _inverti(d, sez)
        # Un nome pubblico non può essere il nome interno di un'altra voce:
        # la traduzione all'indietro sarebbe ambigua.
        for sez in ("squadre", "competizioni"):
            d = getattr(self, sez)
            for interno, pubblico in d.items():
                if pubblico in d and pubblico != interno:
                    raise MappaNonValida(f"{sez}: {pubblico!r} è anche un nome interno")

    @classmethod
    def da_file(cls, path: Path | str = MAPPA_PATH) -> "NomiPubblici":
        dati = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(**{s: dict(dati.get(s) or {}) for s in SEZIONI})

    # ── andata: interno -> pubblico ────────────────────────────────────────
    def squadra(self, nome: str) -> str:
        return self.squadre.get(nome, nome)

    def competizione(self, nome: str) -> str:
        """Valore della colonna `Competizione`."""
        return self.competizioni.get(nome, nome)

    def tipo(self, tipo: str) -> str:
        """Valore della colonna `tipo`: il nome della competizione può essere
        un prefisso ("Kings League Final Four")."""
        return _prefisso(tipo, self.competizioni)

    def etichetta(self, testo: str) -> str:
        return self.etichette_interfaccia.get(testo, testo)

    # ── ritorno: pubblico -> interno ───────────────────────────────────────
    def squadra_interna(self, nome: str) -> str:
        return _inverti(self.squadre, "squadre").get(nome, nome)

    def competizione_interna(self, nome: str) -> str:
        return _inverti(self.competizioni, "competizioni").get(nome, nome)

    def tipo_interno(self, tipo: str) -> str:
        return _prefisso(tipo, _inverti(self.competizioni, "competizioni"))

    # ── righe di partita (colonne della tabella `partite`) ────────────────
    def riga(self, r: dict) -> dict:
        """Copia della riga con i nomi pubblici. `campo` contiene il nome della
        squadra di casa (oppure "Neutro"), quindi si traduce come una squadra."""
        return _traduci_riga(r, self.squadra, self.competizione, self.tipo)

    def riga_interna(self, r: dict) -> dict:
        return _traduci_riga(r, self.squadra_interna, self.competizione_interna, self.tipo_interno)

    def come_dict(self) -> dict:
        return {s: dict(getattr(self, s)) for s in SEZIONI}


COLONNE_SQUADRA = ("squadra_casa", "squadra_trasferta", "campo")


def _traduci_riga(r: dict, squadra, competizione, tipo) -> dict:
    out = dict(r)
    for k in COLONNE_SQUADRA:
        if isinstance(out.get(k), str):
            out[k] = squadra(out[k])
    if isinstance(out.get("Competizione"), str):
        out["Competizione"] = competizione(out["Competizione"])
    if isinstance(out.get("tipo"), str):
        out["tipo"] = tipo(out["tipo"])
    return out


def _prefisso(testo: str, mappa: dict[str, str]) -> str:
    if not isinstance(testo, str):
        return testo
    for da, a in mappa.items():
        if testo == da:
            return a
        if testo.startswith(da + " "):
            return a + testo[len(da):]
    return testo


@lru_cache(maxsize=1)
def mappa() -> NomiPubblici:
    """La mappa versionata, letta una volta per processo."""
    return NomiPubblici.da_file()
