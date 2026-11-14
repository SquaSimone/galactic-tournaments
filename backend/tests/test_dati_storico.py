"""Lo storico del campione riproduce i numeri della spec e le ipotesi del parser."""
from collections import Counter, defaultdict

from src.simulazione.dati import Caso


def test_righe_e_scarti(righe_campione, storico):
    assert len(righe_campione) == 7082
    assert len(storico.partite) == 7079
    # Le 3 righe scartate sono tutte senza risultato (stagione 12, Kings League).
    assert [s.motivo for s in storico.scartate] == ["senza risultato"] * 3
    assert {(s.riga["stagione"], s.riga["Competizione"]) for s in storico.scartate} == {(12, "Kings League")}


def test_squadre(storico, registro):
    ids = {p.casa for p in storico.partite} | {p.trasferta for p in storico.partite}
    assert len(ids) == 36
    assert ids == {s.id for s in registro}
    # Ogni squadra gioca in ognuna delle 12 stagioni.
    presenze = {(t, p.stagione) for p in storico.partite for t in (p.casa, p.trasferta)}
    assert len(presenze) == 36 * 12


def test_numeri_della_spec(storico):
    """Media 3,44 gol su tutte le partite; vantaggio casa +0,568 sulle non neutre.
    Entrambi sul punteggio scritto (supplementari inclusi), come nella spec."""
    P = storico.partite
    media = sum(sum(p.risultato.finale) for p in P) / len(P)
    assert round(media, 2) == 3.44

    non_neutre = [p for p in P if not p.neutro]
    assert len(non_neutre) == 6260
    diff = sum(p.risultato.finale[0] - p.risultato.finale[1] for p in non_neutre) / len(non_neutre)
    assert round(diff, 3) == 0.568


def test_casi(storico):
    casi = Counter(p.risultato.caso for p in storico.partite)
    assert casi == {Caso.REGOLAMENTARE: 6775, Caso.SUPPLEMENTARI: 204, Caso.RIGORI: 100}
    # Lo storico non usa mai il formato combinato.
    assert not any(p.risultato.caso is Caso.RIGORI and p.risultato.novanta_scritto
                   for p in storico.partite)


def test_rigori_classificazione(storico):
    pen = [p for p in storico.partite if p.risultato.caso is Caso.RIGORI]
    zero_zero = [p for p in pen if p.risultato.finale == (0, 0)]
    pari = [p for p in pen if p.risultato.finale[0] == p.risultato.finale[1]]
    ritorni = [p for p in pen if p.risultato.finale[0] != p.risultato.finale[1]]
    assert (len(zero_zero), len(pari) - len(zero_zero), len(ritorni)) == (9, 71, 20)
    # 90' osservato esattamente: i 9 0-0 più i ritorni con una squadra a 0 gol.
    assert sum(p.risultato.novanta_osservato for p in pen) == 12
    assert sum(p.risultato.novanta_osservato for p in ritorni) == 3


def test_ritorni_ai_rigori_hanno_totale_pari(storico):
    """Ipotesi alla base di candidati_90 per i ritorni: dopo i supplementari il
    totale andata+ritorno è in parità."""
    per_giornata = defaultdict(list)
    for p in storico.partite:
        per_giornata[(p.stagione, p.competizione, p.giornata)].append(p)

    ritorni = [p for p in storico.partite
               if p.risultato.caso is Caso.RIGORI and p.risultato.finale[0] != p.risultato.finale[1]]
    assert ritorni
    for r in ritorni:
        assert "Ritorno" in r.giornata, r
        andate = [q for q in per_giornata[(r.stagione, r.competizione, r.giornata.replace("Ritorno", "Andata"))]
                  if {q.casa, q.trasferta} == {r.casa, r.trasferta}]
        assert len(andate) == 1, r
        a = andate[0]
        gol = Counter()
        for partita in (a, r):
            gol[partita.casa] += partita.risultato.finale[0]
            gol[partita.trasferta] += partita.risultato.finale[1]
        assert gol[r.casa] == gol[r.trasferta], (r, a)


def test_supplementari_decisivi_mai_in_parita(storico):
    for p in storico.partite:
        if p.risultato.caso is Caso.SUPPLEMENTARI:
            e, f = p.risultato.gol_supplementari(p.risultato.novanta)
            assert e != f and e >= 0 and f >= 0


def test_contesti_supplementari_coerenti_con_lo_storico(storico):
    """La regola su quando si giocano i supplementari spiega tutto lo storico:
    - ogni partita con supplementari ha un contesto che li prevede, e il suo 90'
      (o ogni candidato, se censurato) soddisfa la condizione;
    - nessuna partita finita nei regolamentari soddisfa la condizione."""
    from src.simulazione.dati import contesti_supplementari
    ctx = contesti_supplementari(storico)
    assert set(ctx) == {p.indice for p in storico.partite}
    for p in storico.partite:
        d = ctx[p.indice]
        r = p.risultato
        if r.supplementari_giocati:
            assert d is not None, p
            assert all(x - y == d for x, y in r.candidati_90()), p
        elif d is not None:
            x, y = r.finale
            assert x - y != d, p


def test_pullsar_per_stagione(storico, registro, pullsar):
    """Tabella della spec (sezione 4), squadra identificata per id."""
    sid = pullsar["squadra_id"]
    assert sid in {s.id for s in registro}
    vinte, giocate = Counter(), Counter()
    for p in storico.partite:
        if sid in (p.casa, p.trasferta):
            giocate[p.stagione] += 1
            vinte[p.stagione] += p.esito_per(sid) == 1
    ottenuto = {str(s): round(100 * vinte[s] / giocate[s]) for s in sorted(giocate)}
    assert ottenuto == pullsar["vittorie_pct_per_stagione"]


# Impronta del campione congelato (spec 10.8). Il campione è una fixture: NON
# segue il DB di produzione. Se questo test fallisce, il file è stato cambiato:
# riallinearlo è una decisione esplicita che richiede di ribasare i test golden.
IMPRONTA_CAMPIONE = "cc4794dfc812aafd4be0774d8b0135bd29b710b5d2d54911c186d13242eef469"


def test_campione_congelato(storico):
    assert storico.impronta == {"righe": 7082, "sha256": IMPRONTA_CAMPIONE}


def test_impronta_indipendente_dall_ordine_e_sensibile_ai_risultati(righe_campione):
    from src.simulazione.dati import impronta_righe
    base = impronta_righe(righe_campione)
    assert impronta_righe(list(reversed(righe_campione))) == base
    modificate = [dict(r) for r in righe_campione]
    modificate[6831]["risultato"] = "1-0"  # una delle 3 partite vuote della S12
    assert impronta_righe(modificate)["sha256"] != base["sha256"]
    assert impronta_righe([{**r, "id": 99} for r in righe_campione]) == base  # l'id non conta


def test_snapshot_della_stima_1():
    """Lo snapshot versionato è esattamente il dataset della stima 1."""
    from conftest import REPO
    from src.simulazione.dati import carica_json
    st = carica_json(REPO / "snapshots" / "snapshot-2026-11-14.json")
    assert st.impronta == {"righe": 7082,
                           "sha256": "86aae77307eb9a3f8a9d5dde04f91dd21f26eb319ffd89e3b2ffdef334cf1475"}
    assert len(st.partite) == 7082 and not st.scartate
