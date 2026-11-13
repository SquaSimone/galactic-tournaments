import json
from pathlib import Path

import pytest

from src.simulazione.dati import carica_json
from src.squadre import RegistroSquadre

REPO = Path(__file__).resolve().parents[2]
CAMPIONE = REPO / "sample-data" / "sample-all-seasons.json"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(scope="session")
def registro() -> RegistroSquadre:
    return RegistroSquadre.da_file()


@pytest.fixture(scope="session")
def righe_campione() -> list[dict]:
    return json.loads(CAMPIONE.read_text(encoding="utf-8"))["partite"]


@pytest.fixture(scope="session")
def storico(registro):
    return carica_json(CAMPIONE, registro)


@pytest.fixture(scope="session")
def pullsar() -> dict:
    return json.loads((FIXTURES / "pullsar.json").read_text(encoding="utf-8"))
