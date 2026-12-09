"""Strato dei nomi pubblici: coerenza della mappa e invarianza di impronta e
stima. Lo strato è solo presentazione: stima, impronta, congelamento,
valutazione, sotto test, persistenza, backup ed estrattore non lo usano."""
import copy
import json
import re
from pathlib import Path

import numpy as np
import pytest

from src.nomi_pubblici import MAPPA_PATH, MappaNonValida, NomiPubblici, mappa
from src.simulazione.dati import carica_partite, impronta_righe
from src.simulazione.dinamico import C_ROTAZIONE, FORMA_ROTAZIONE, PENALITA_SCELTA, ROTTURE_FORMATO, stima_dinamica

SRC = Path(__file__).resolve().parents[1] / "src"
# Gli unici moduli che possono usare lo strato: l'API (interfaccia) e l'export
# pubblico dei CSV per il paper.
AMMESSI = {"main.py", "nomi_pubblici.py", "simulazione/export_grafici.py"}


def _competizioni_e_tipi(righe):
    return {r.get("Competizione") for r in righe}, {r.get("tipo") for r in righe if r.get("tipo")}


def _pubblica(righe, m):
    return [m.riga(r) for r in righe]


def _interna(righe, m):
    return [m.riga_interna(r) for r in righe]


# ── coerenza della mappa ──────────────────────────────────────────────────────

def test_contenuto_della_mappa():
    m = mappa()
    assert m.progetto == {"Galactic Tournaments": "Nova League"}
    assert m.squadre == {"Snow Kids": "Nivalis", "Wambas": "Wandara", "Tecnodroid": "Mekanoid",
                         "Akillians": "Akyra", "Gyras": "Gyrex", "Team Paradisia": "Team Empyrea"}
    assert m.competizioni == {"Kings League": "Ascension League"}
    assert m.etichette_interfaccia == {"Galactic Kings League": "Galactic Ascension League", "GKL": "GAL", "KL": "AL"}


def test_le_chiavi_sono_nomi_interni_esistenti(registro, righe_campione):
    m = mappa()
    for nome in m.squadre:
        assert nome in registro, nome
    competizioni, tipi = _competizioni_e_tipi(righe_campione)
    for nome in m.competizioni:
        assert nome in competizioni, nome
        assert any(t == nome or t.startswith(nome + " ") for t in tipi), nome


def test_nessuna_collisione_con_i_nomi_interni(registro, righe_campione):
    m = mappa()
    interne = {s.nome for s in registro}
    competizioni, tipi = _competizioni_e_tipi(righe_campione)
    pubblici_squadre = list(m.squadre.values())
    assert len(set(pubblici_squadre)) == len(pubblici_squadre)
    assert not set(pubblici_squadre) & interne
    pubblici_comp = list(m.competizioni.values())
    assert len(set(pubblici_comp)) == len(pubblici_comp)
    assert not set(pubblici_comp) & competizioni
    assert not any(t.startswith(p) for p in pubblici_comp for t in tipi)
    # nessun nome pubblico di squadra è il nome pubblico (o interno) di un'altra
    vista = [m.squadra(s.nome) for s in registro]
    assert len(set(vista)) == len(vista) == 36


def test_andata_e_ritorno_su_tutti_i_nomi(registro, righe_campione):
    m = mappa()
    for s in registro:
        assert m.squadra_interna(m.squadra(s.nome)) == s.nome
    competizioni, tipi = _competizioni_e_tipi(righe_campione)
    for c in competizioni:
        assert m.competizione_interna(m.competizione(c)) == c
    for t in tipi:
        assert m.tipo_interno(m.tipo(t)) == t
    assert m.tipo("Kings League Final Four") == "Ascension League Final Four"
    assert m.tipo("Kings League") == "Ascension League"
    assert m.tipo("Champions Cup") == "Champions Cup"
    assert m.squadra("Xenox") == "Xenox"


def _testi_fissi_del_backend(nomi_squadra):
    """Le stringhe scritte nel codice del backend (messaggi, etichette, pezzi di
    f-string), tranne le docstring, che non arrivano all'interfaccia, e le
    stringhe che sono esattamente il nome di una squadra (dati, non testo)."""
    import ast
    testi = []
    for f in SRC.rglob("*.py"):
        albero = ast.parse(f.read_text(encoding="utf-8"))
        docstring = {id(n.body[0].value) for n in ast.walk(albero)
                     if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                     and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        for n in ast.walk(albero):
            if (isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstring
                    and n.value not in nomi_squadra):
                testi.append((f.relative_to(SRC).as_posix(), n.lineno, n.value))
    return testi


def _dove_compare(parola, testi):
    trova = re.compile(r"(?<!\w)" + re.escape(parola) + r"(?!\w)")
    return [(f, riga) for f, riga, t in testi if trova.search(t)]


def test_nessuna_chiave_di_squadra_nei_testi_fissi_del_backend(registro):
    """Lo strato traduce i nomi di squadra per parola intera in tutte le risposte
    all'interfaccia: una chiave che fosse anche una parola dei testi fissi del
    backend (un nome comune come "Shadow") verrebbe tradotta dove non è una
    squadra. Le chiavi di competizione si traducono solo nei messaggi di errore,
    dove ogni occorrenza è la competizione stessa: per loro il controllo non
    serve."""
    testi = _testi_fissi_del_backend({s.nome for s in registro})
    assert _dove_compare("squadra", testi)          # il controllo vede davvero i testi
    assert _dove_compare("Squadra", testi)
    trovate = {k: _dove_compare(k, testi) for k in mappa().squadre}
    assert {k: v for k, v in trovate.items() if v} == {}


def test_nessun_nome_pubblico_di_squadra_nei_testi_fissi_del_backend(registro):
    """Con i nomi personalizzati è il browser a sostituire, per parola intera, i
    36 nomi pubblici nelle risposte: nessuno di loro deve essere anche una
    parola dei testi fissi del backend ("Shadow", "Lightning", "Pirates" sono
    nomi di squadra veri)."""
    m = mappa()
    testi = _testi_fissi_del_backend({s.nome for s in registro})
    pubblici = {m.squadra(s.nome) for s in registro}
    assert len(pubblici) == 36
    trovate = {k: _dove_compare(k, testi) for k in pubblici}
    assert {k: v for k, v in trovate.items() if v} == {}


@pytest.mark.parametrize("voce, errore", [
    ({"competizioni": {"Kings League": "<DA DECIDERE>"}}, "segnaposto"),
    ({"squadre": {"Snow Kids": "Nivalis", "Wambas": "Nivalis"}}, "duplicato"),
    ({"squadre": {"Snow Kids": "Wambas", "Wambas": "Wandara"}}, "nome interno"),
    ({"squadre": {"Snow Kids": ""}}, "non valida"),
])
def test_mappe_non_valide_rifiutate(tmp_path, voce, errore):
    dati = {**json.loads(MAPPA_PATH.read_text(encoding="utf-8")), **voce}
    f = tmp_path / "m.json"
    f.write_text(json.dumps(dati), encoding="utf-8")
    with pytest.raises(MappaNonValida, match=errore):
        NomiPubblici.da_file(f)


# ── invarianza ────────────────────────────────────────────────────────────────

def test_solo_api_ed_export_pubblico_usano_lo_strato():
    """Stima, impronta, congelamento, valutazione, sotto test, persistenza,
    backup ed estrattore non importano il modulo."""
    usano = set()
    for f in SRC.rglob("*.py"):
        if re.search(r"nomi_pubblici", f.read_text(encoding="utf-8")):
            usano.add(f.relative_to(SRC).as_posix())
    assert usano <= AMMESSI, usano - AMMESSI


def test_impronta_e_stima_non_cambiano_con_lo_strato_attivo(registro, righe_campione):
    righe = [r for r in righe_campione if r["stagione"] in (11, 12)]
    originali = copy.deepcopy(righe)

    def misura():
        st = carica_partite(righe, registro)
        s = stima_dinamica(st, PENALITA_SCELTA, rotture=ROTTURE_FORMATO, c_rotazione=C_ROTAZIONE,
                           forma_rotazione=FORMA_ROTAZIONE)
        return impronta_righe(righe), st.impronta, s

    prima = misura()
    # strato attivo: mappa caricata, vista pubblica prodotta e ritradotta
    m = mappa()
    pubbliche = _pubblica(righe, m)
    assert any(r["squadra_casa"] == "Nivalis" for r in pubbliche)
    assert any(r["Competizione"] == "Ascension League" for r in pubbliche)
    ritorno = _interna(pubbliche, m)
    assert ritorno == originali
    assert impronta_righe(ritorno) == prima[0]
    dopo = misura()
    assert righe == originali                                    # lo strato non tocca le righe
    assert dopo[0] == prima[0] and dopo[1] == prima[1]
    assert np.array_equal(dopo[2].u, prima[2].u)                  # identica, non entro una tolleranza
    assert dopo[2].loglik == prima[2].loglik and dopo[2].phi == prima[2].phi


def test_la_vista_pubblica_non_e_un_dataset_valido(registro, righe_campione):
    """I nomi pubblici non sono nel registro: righe pubbliche finite per errore
    nella stima vengono rifiutate, non stimate in silenzio."""
    righe = _pubblica([r for r in righe_campione if r["stagione"] == 12], mappa())
    with pytest.raises(KeyError):
        carica_partite(righe, registro)
