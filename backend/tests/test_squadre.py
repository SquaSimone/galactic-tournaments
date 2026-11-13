import pytest

from src.squadre import RegistroSquadre, Squadra, SquadraSconosciuta


def test_registro_file(registro):
    assert len(registro) == 36
    assert [s.id for s in registro] == list(range(1, 37))
    for s in registro:
        assert registro.id_di(s.nome) == s.id
        assert registro.nome_di(s.id) == s.nome


def test_sconosciuta(registro):
    with pytest.raises(SquadraSconosciuta):
        registro.id_di("Squadra inesistente")
    with pytest.raises(SquadraSconosciuta):
        registro.nome_di(999)


@pytest.mark.parametrize("squadre", [
    [Squadra(1, "A"), Squadra(1, "B")],
    [Squadra(1, "A"), Squadra(2, "A")],
])
def test_duplicati(squadre):
    with pytest.raises(ValueError):
        RegistroSquadre(squadre)
