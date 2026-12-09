"""Nomi pubblici nell'interfaccia: andata e ritorno.

L'interfaccia manda `X-Nomi: pubblici` a ogni richiesta e vede i nomi
pubblici delle squadre. Un risultato scritto da lì (per id, come fa
GeneraStagione) finisce nel DB con i nomi interni: il DB e l'impronta sono
identici a quelli dello stesso inserimento fatto senza lo strato. I backup
(/api/export/*) restano con i nomi interni. Il drill-down e il testa a testa,
che rimandano un nome, lo riportano al nome interno.

L'app si chiama come ASGI, senza client HTTP (httpx non è tra le dipendenze)."""
import asyncio
import json
from urllib.parse import urlencode

import pytest
from sqlalchemy import text

import src.db as db
import src.main as main
from src.nomi_pubblici import mappa
from src.simulazione.dati import carica_partite

from conftest import _motore_sqlite

PUBBLICI = {"x-nomi": "pubblici"}


def _chiama(metodo, percorso, corpo=None, intestazioni=None, **query):
    """Una richiesta all'app FastAPI, passando dai middleware come il browser."""
    dati = b"" if corpo is None else json.dumps(corpo).encode()
    h = [(k.lower().encode(), v.encode()) for k, v in (intestazioni or {}).items()]
    if corpo is not None:
        h.append((b"content-type", b"application/json"))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": metodo,
             "scheme": "http", "path": percorso, "raw_path": percorso.encode(), "root_path": "",
             "query_string": urlencode(query).encode(), "headers": h, "client": ("test", 1),
             "server": ("test", 80)}
    inviati = [False]
    uscita = {"status": None, "corpo": b""}

    async def ricevi():
        if not inviati[0]:
            inviati[0] = True
            return {"type": "http.request", "body": dati, "more_body": False}
        return {"type": "http.disconnect"}

    async def manda(msg):
        if msg["type"] == "http.response.start":
            uscita["status"] = msg["status"]
        elif msg["type"] == "http.response.body":
            uscita["corpo"] += msg.get("body", b"")

    asyncio.run(main.app(scope, ricevi, manda))
    return uscita["status"], json.loads(uscita["corpo"] or b"null")


def _tutte(eng):
    with eng.connect() as c:
        return [dict(r) for r in c.execute(text("SELECT * FROM partite ORDER BY id")).mappings()]


def _impronta(eng, registro):
    return carica_partite([r for r in _tutte(eng) if r.get("origine") in (None, "manuale")], registro).impronta


def _copia(eng):
    altra = _motore_sqlite()
    eng.raw_connection().driver_connection.backup(altra.raw_connection().driver_connection)
    return altra


def _contiene(x, nomi):
    s = json.dumps(x, ensure_ascii=False)
    return {n for n in nomi if n in s}


@pytest.fixture
def con_s13(mondo):
    """DB di prova con il calendario della S13 generato (righe del motore)."""
    main.genera_league_phase(main.GeneraLeagueRequest(stagione=13, seed=3))
    return mondo


def test_risultato_dall_interfaccia_finisce_nel_db_con_i_nomi_interni(con_s13, registro, monkeypatch):
    m = mappa()
    interni, pubblici = set(m.squadre), set(m.squadre.values())
    gemello = _copia(con_s13)                         # stesso DB, per l'inserimento senza lo strato

    # 1. l'interfaccia vede solo nomi pubblici
    st, risposta = _chiama("GET", "/api/partite", intestazioni=PUBBLICI, stagione=13)
    partite = risposta["partite"]
    assert st == 200 and partite
    assert _contiene(partite, interni) == set() and _contiene(partite, pubblici)
    p = next(r for r in partite if r["squadra_casa"] == "Nivalis" and not r.get("risultato"))
    assert p["campo"] in ("Nivalis", "Neutro")

    # 2. senza lo strato la stessa riga ha i nomi interni
    st, interne = _chiama("GET", "/api/partite", stagione=13)
    interne = interne["partite"]
    assert _contiene(interne, pubblici) == set()
    q = next(r for r in interne if r["id"] == p["id"])
    assert q["squadra_casa"] == "Snow Kids" and q["squadra_trasferta"] == m.squadra_interna(p["squadra_trasferta"])

    # 3. salvataggio dall'interfaccia: per id, come GeneraStagione
    corpo = {"risultati": [{"id": p["id"], "risultato": "2-1"}]}
    st, esito = _chiama("PUT", "/api/partite/risultati", corpo, intestazioni=PUBBLICI)
    assert st == 200 and esito["aggiornate"] == 1, esito
    riga = next(r for r in _tutte(con_s13) if r["id"] == p["id"])
    assert riga["squadra_casa"] == "Snow Kids" and riga["risultato"] == "2-1"
    assert riga["campo"] in ("Snow Kids", "Neutro")
    assert not any(n in json.dumps(_tutte(con_s13), ensure_ascii=False) for n in pubblici)

    # 4. stesso inserimento senza lo strato, sul gemello: DB e impronta identici
    monkeypatch.setattr(db, "_engine", gemello)
    st, _ = _chiama("PUT", "/api/partite/risultati", corpo)
    assert st == 200
    assert _tutte(gemello) == _tutte(con_s13)
    assert _impronta(gemello, registro) == _impronta(con_s13, registro)
    gemello.dispose()


def test_backup_sempre_con_i_nomi_interni(con_s13):
    m = mappa()
    st, dati = _chiama("GET", "/api/export/stagione/12", intestazioni=PUBBLICI)
    assert st == 200
    assert _contiene(dati, set(m.squadre.values())) == set() and _contiene(dati, set(m.squadre))
    st, dati = _chiama("GET", "/api/export/tutto", intestazioni=PUBBLICI)
    assert st == 200 and _contiene(dati, set(m.squadre.values())) == set()


def test_drill_down_e_testa_a_testa_con_il_nome_pubblico(con_s13):
    st, pub = _chiama("GET", "/api/h2h", intestazioni=PUBBLICI, squadra="Nivalis", avversaria="Gyrex")
    st2, inte = _chiama("GET", "/api/h2h", squadra="Snow Kids", avversaria="Gyras")
    assert st == st2 == 200
    assert pub == json.loads(json.dumps(main._squadre_pubbliche(inte)))
    assert "Snow Kids" not in json.dumps(pub) and "Nivalis" in json.dumps(pub)
    st, pub = _chiama("GET", "/api/cumulato/squadra/Nivalis", intestazioni=PUBBLICI)
    st2, inte = _chiama("GET", "/api/cumulato/squadra/Snow Kids")
    assert st == st2 == 200 and pub == main._squadre_pubbliche(inte)


def test_si_traduce_solo_il_nome_intero():
    """Un nome di squadra si traduce solo come parola intera: da solo, come chiave
    o dentro una frase ("Vincente Gyras", "Snow Kids-Gyras"). Mai a pezzi, dentro
    una parola più lunga; numeri e altri tipi restano come sono."""
    prima = {"sola": "Gyras", "frase": "Vincente Gyras (2-1)", "coppia": "Snow Kids-Gyras",
             "Gyras": 3, "dentro": "Gyrasco", "prima": "XGyras", "dopo": "Snow Kidsx", "trattino_basso": "Gyras_2",
             "minuscolo": "gyras", "numeri": [1, 2.5, None, True], "elenco": ["Wambas", "Wambas FC"]}
    dopo = main._squadre_pubbliche(prima)
    assert dopo == {"sola": "Gyrex", "frase": "Vincente Gyrex (2-1)", "coppia": "Nivalis-Gyrex",
                    "Gyrex": 3, "dentro": "Gyrasco", "prima": "XGyras", "dopo": "Snow Kidsx", "trattino_basso": "Gyras_2",
                    "minuscolo": "gyras", "numeri": [1, 2.5, None, True], "elenco": ["Wandara", "Wandara FC"]}


def test_il_frontend_non_cerca_niente_per_nome_di_squadra():
    """Colori, loghi e ricerche del frontend non dipendono dal nome delle squadre:
    nel codice dell'interfaccia non c'è nessun nome interno di squadra, quindi
    le 6 squadre rinominate si comportano come le altre 30."""
    from pathlib import Path
    src = Path(__file__).resolve().parents[2] / "src"
    sorgenti = [p for p in src.rglob("*") if p.suffix in (".ts", ".tsx", ".mjs", ".css", ".json", ".html")]
    sorgenti.append(src.parent / "index.html")
    assert len(sorgenti) > 1
    interni = set(mappa().squadre) | set(mappa().progetto)          # anche il nome interno del progetto
    trovati = {(p.name, n) for p in sorgenti for n in interni if n in p.read_text(encoding="utf-8")}
    assert trovati == set()


def test_messaggi_di_errore_con_il_nome_pubblico_della_competizione(mondo):
    """Gli errori sono solo testo da mostrare: con lo strato anche "Kings League"
    diventa il nome pubblico, in qualunque pagina li mostri. Senza lo strato il
    messaggio resta quello interno; il resto della risposta non cambia."""
    corpo = {"stagione": 12}
    st, interno = _chiama("POST", "/api/genera/kings-round", corpo)
    st2, pubblico = _chiama("POST", "/api/genera/kings-round", corpo, intestazioni=PUBBLICI)
    assert st == st2 == 409
    assert "Kings League" in interno["detail"] and "Ascension League" not in interno["detail"]
    assert pubblico["detail"] == interno["detail"].replace("Kings League", "Ascension League")
    # nel testo: etichetta lunga prima del nome, sigle mai, sempre per parola intera
    assert main._competizioni_pubbliche(
        {"messaggio": "Galactic Kings League: Kings League Final Four, KL, Kings Leaguex", "n": [1]}
    ) == {"messaggio": "Galactic Ascension League: Ascension League Final Four, KL, Kings Leaguex", "n": [1]}


def test_senza_intestazione_l_api_resta_con_i_nomi_interni(con_s13):
    st, dati = _chiama("GET", "/api/partite", stagione=12)
    assert st == 200 and _contiene(dati, {"Snow Kids", "Gyras"}) and not _contiene(dati, {"Nivalis", "Gyrex"})


def test_al_browser_arrivano_solo_i_nomi_pubblici(registro):
    """GET /api/nomi-pubblici non contiene nessun nome interno di squadra, né il
    nome interno del progetto: chi apre l'app non li vede. Le squadre sono le 36
    come le mostra l'interfaccia."""
    m = mappa()
    for intestazioni in (PUBBLICI, None):
        st, n = _chiama("GET", "/api/nomi-pubblici", intestazioni=intestazioni)
        assert st == 200
        assert set(n) == {"progetto", "squadre", "competizioni", "etichette_interfaccia"}
        assert n["progetto"] == "Nova League"
        assert n["squadre"] == sorted(m.squadra(s.nome) for s in registro) and len(set(n["squadre"])) == 36
        assert {"Nivalis", "Wandara", "Mekanoid", "Akyra", "Gyrex", "Team Empyrea"} <= set(n["squadre"])
        assert _contiene(n, set(m.squadre) | set(m.progetto)) == set()
        assert n["competizioni"] == m.competizioni and n["etichette_interfaccia"] == m.etichette_interfaccia
