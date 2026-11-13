"""
Registro delle squadre con id stabili.

La fonte è `squadre.json`, accanto a questo file. Gli id non cambiano mai: per
rinominare una squadra si modifica solo il `nome`. Il codice di modellazione e
i test fanno riferimento alle squadre per id, non per nome.

Modulo puro: non dipende dal database, così il parser e i test girano anche
senza Postgres. La tabella `squadre` viene popolata da qui (vedi `db.py`).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

REGISTRO_PATH = Path(__file__).with_name("squadre.json")


@dataclass(frozen=True)
class Squadra:
    id: int
    nome: str


class SquadraSconosciuta(KeyError):
    """Nome o id non presente nel registro."""


class RegistroSquadre:
    def __init__(self, squadre: list[Squadra]):
        per_id: dict[int, Squadra] = {}
        per_nome: dict[str, Squadra] = {}
        for s in squadre:
            if s.id in per_id:
                raise ValueError(f"id squadra duplicato: {s.id}")
            if s.nome in per_nome:
                raise ValueError(f"nome squadra duplicato: {s.nome!r}")
            per_id[s.id] = s
            per_nome[s.nome] = s
        self._per_id = per_id
        self._per_nome = per_nome

    @classmethod
    def da_file(cls, path: Path | str = REGISTRO_PATH) -> "RegistroSquadre":
        dati = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls([Squadra(id=int(s["id"]), nome=str(s["nome"])) for s in dati["squadre"]])

    def id_di(self, nome: str) -> int:
        try:
            return self._per_nome[nome].id
        except KeyError:
            raise SquadraSconosciuta(nome) from None

    def nome_di(self, squadra_id: int) -> str:
        try:
            return self._per_id[squadra_id].nome
        except KeyError:
            raise SquadraSconosciuta(squadra_id) from None

    def __contains__(self, nome: str) -> bool:
        return nome in self._per_nome

    def __iter__(self):
        return iter(sorted(self._per_id.values(), key=lambda s: s.id))

    def __len__(self) -> int:
        return len(self._per_id)
