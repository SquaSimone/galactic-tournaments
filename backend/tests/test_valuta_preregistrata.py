"""Script della valutazione pre-registrata (docs/preregistrazione-s13.md):
legge solo partite manuali, verifica la stima congelata, non riscrive un
congelamento, e gira a secco su una stagione già giocata."""
import json
import warnings

import pytest

import src.db as db
import src.main as main
from src.simulazione import valuta_preregistrata as V


def test_legge_solo_partite_manuali(mondo):
    main.simula_stagione(main.SimulaStagioneRequest(stagione=13, max_turni=1))
    assert len(db.righe_partite(13)) == 144                           # gironi della League, simulati
    assert V.partite_manuali(13).partite == []                        # nessuna letta
    with pytest.raises(SystemExit, match="nessuna partita manuale"):
        V._calendario(13, osservate=True)
    assert len(V.partite_manuali(12).partite) > 580


def test_prova_a_secco_e_congelamento(mondo, tmp_path):
    f = tmp_path / "cong.json"
    V.main(["congela", "--stagione", "12", "--file", str(f), "--estrazioni", "3"])
    cong = json.loads(f.read_text(encoding="utf-8"))
    assert cong["stagione_base"] == 11 and cong["cursori"] == V.CURSORI
    with pytest.raises(SystemExit, match="non si riscrive"):
        V.main(["congela", "--stagione", "12", "--file", str(f)])
    out_f = tmp_path / "report.json"
    V.main(["valuta", "--stagione", "12", "--file", str(f), "--uscita", str(out_f)])
    out = json.loads(out_f.read_text(encoding="utf-8"))
    assert out["stagioni_simulate"] == 3 * V.STAGIONI_PER_ESTRAZIONE
    for k in ("gol_90", "logscore_M_meno_A", "logscore_M_meno_B", "dss_A_meno_M", "dss_B_meno_M",
              "rotazione_residuo_favorito", "supplementari", "rigori"):
        assert "osservato" in out["metriche"][k] and "se_attesa_una_stagione" in out["metriche"][k]
    assert set(out["tabella_punteggi"]["osservate"]) == set(V.CLASSI)
    with pytest.raises(SystemExit, match="non è quella congelata"):
        V.main(["valuta", "--stagione", "11", "--file", str(f)])


def test_rifiuta_una_stima_diversa_da_quella_congelata(mondo, tmp_path):
    f = tmp_path / "cong.json"
    V.main(["congela", "--stagione", "12", "--file", str(f), "--estrazioni", "2"])
    cong = json.loads(f.read_text(encoding="utf-8"))
    cong["stima_impronta"] = "0" * 64
    f.write_text(json.dumps(cong), encoding="utf-8")
    with pytest.raises(SystemExit, match="cambiata"):
        V.carica_congelamento(f)


def test_stagione_parziale(mondo, tmp_path):
    """Metriche sulle sole partite già scritte: righe senza risultato ignorate,
    ritorni senza l'andata scritta esclusi e contati."""
    from sqlalchemy import text
    with mondo.begin() as c:
        c.execute(text("UPDATE partite SET risultato = '' WHERE stagione = 12 AND "
                       "(giornata = 'Quarti League - Andata' OR \"Competizione\" = 'galactic champions cup')"))
    f = tmp_path / "cong.json"
    V.main(["congela", "--stagione", "12", "--file", str(f), "--estrazioni", "2"])
    out_f = tmp_path / "report.json"
    V.main(["valuta", "--stagione", "12", "--file", str(out_f.parent / "cong.json"), "--uscita", str(out_f)])
    out = json.loads(out_f.read_text(encoding="utf-8"))
    assert out["ritorni_esclusi"] == 4                         # ritorni dei quarti senza andata
    assert out["fase1_champions"] == 0 and out["partite"] < 591 - 231
    forma = out["forma_condizionata_al_totale"]
    assert set(forma["classi_attive"]) == {"2-0", "2-1", "3-1", "1-1", "2-2"}   # 0-0, 1-0, oltre 5: fissate dal totale
    assert "osservati_meno_attesi" in forma and "p" in forma


def test_potenza_sul_calendario_generato(mondo, tmp_path):
    """Potenza sul calendario della stagione nuova (righe vuote generate
    dall'app), con i turni non ancora generati presi da un'altra stagione."""
    main.genera_league_phase(main.GeneraLeagueRequest(stagione=13, seed=3))
    cal = V.calendario_potenza(13, integra=12)
    assert len(cal.partite) == 591 and sum(p.stagione == 13 for p in cal.partite) == 144
    f = tmp_path / "cong.json"
    V.main(["congela", "--stagione", "13", "--file", str(f), "--estrazioni", "2"])
    out_f = tmp_path / "potenza.json"
    V.main(["potenza", "--stagione", "13", "--file", str(f), "--calendario", "13", "--integra", "12",
            "--uscita", str(out_f)])
    out = json.loads(out_f.read_text(encoding="utf-8"))
    assert set(out["forma_condizionata_al_totale"]["potenza"]) == {"poisson", "attenuata"}
    assert set(out["tabella_punteggi"]["potenza"]) == {"poisson", "attenuata"}


def test_protocollo_s15_silver_a_parte_e_ipotesi(mondo, tmp_path):
    """s15-1: test principale senza la Silver Cup; Silver Cup descrittiva;
    sensibilità su tutte le partite; ipotesi sigillate su tutte. Con
    --uscita il terminale riceve solo una riga di stato."""
    from sqlalchemy import text
    with mondo.begin() as c:   # 6 partite manuali della Silver Cup nella 12 (copie di un girone di Fase 2)
        c.execute(text(
            "INSERT INTO partite (stagione, giornata, squadra_casa, risultato, squadra_trasferta, tipo, ordine, "
            "\"Competizione\", campo, origine) SELECT stagione, 'Galactic Silver Cup - Girone A', squadra_casa, "
            "risultato, squadra_trasferta, 'Galactic Silver Cup', ordine, 'galactic silver cup', 'Neutro', 'manuale' "
            "FROM partite WHERE stagione = 12 AND giornata = 'Fase 2 - Girone A'"))
    f = tmp_path / "cong.json"
    V.main(["congela", "--stagione", "12", "--file", str(f), "--estrazioni", "2"])
    cong = json.loads(f.read_text(encoding="utf-8"))
    cong["protocollo"] = "preregistrazione-s15-1"          # dalla S16 congela scrive s16-1
    f.write_text(json.dumps(cong), encoding="utf-8")
    out_f = tmp_path / "report.json"
    # Le 6 partite di Silver Cup del test sono solo di girone e poche: nessuna
    # eliminazione (SE dei supplementari 0) e classi dei punteggi mai uscite
    # nelle stagioni simulate (sd 0). Quelle z valgono null con la nota, senza
    # divisioni: nessuna avvertenza.
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        V.main(["valuta", "--stagione", "12", "--file", str(f), "--uscita", str(out_f)])
    testo = out_f.read_text(encoding="utf-8")
    assert "NaN" not in testo and "Infinity" not in testo
    out = json.loads(testo)
    sup = out["silver_cup"]["metriche"]["supplementari"]
    assert sup["z_atteso_senza_eta"] is None and sup["nota_z_atteso_senza_eta"] == V.NON_CALCOLABILE
    tab = out["silver_cup"]["tabella_punteggi"]
    nulle = [c for c, v in tab["z"].items() if v is None]
    assert nulle and tab["nota_z"] == {c: V.NON_CALCOLABILE for c in nulle}
    assert all(tab["sd"][c] == 0 for c in nulle) and all(tab["sd"][c] > 0 for c in tab["z"] if c not in nulle)
    for blocco in (out, out["sensibilita_tutte_le_partite"]):          # qui tutto calcolabile
        assert "nota_z" not in blocco["tabella_punteggi"]
        assert None not in blocco["tabella_punteggi"]["z"].values()
        assert isinstance(blocco["metriche"]["supplementari"]["z_atteso_senza_eta"], float)
    assert out["silver_cup"]["partite"] == 6                          # (la 12 del campione ha 3 righe vuote)
    assert out["sensibilita_tutte_le_partite"]["partite"] == out["partite"] + 6
    assert all(r.get("fallimento") is None for r in out["silver_cup"]["metriche"].values())
    assert all(r.get("fallimento") is None for r in out["sensibilita_tutte_le_partite"]["metriche"].values())
    for h in ("H1_pareggi", "H2_2-1"):
        r = out["ipotesi_sigillate"][h]
        assert {"osservato", "mediana_attesa", "soglia_unilaterale_5", "p_unilaterale", "confermata"} <= set(r)


def test_protocollo_s13_resta_quello_di_allora(mondo, tmp_path):
    f = tmp_path / "cong.json"
    V.main(["congela", "--stagione", "12", "--file", str(f), "--estrazioni", "2"])
    cong = json.loads(f.read_text(encoding="utf-8"))
    cong["protocollo"] = V.PROTOCOLLO_S13
    f.write_text(json.dumps(cong), encoding="utf-8")
    out_f = tmp_path / "report.json"
    V.main(["valuta", "--stagione", "12", "--file", str(f), "--uscita", str(out_f)])
    out = json.loads(out_f.read_text(encoding="utf-8"))
    assert out["protocollo"] == V.PROTOCOLLO_S13
    assert "silver_cup" not in out and "ipotesi_sigillate" not in out and "sensibilita_tutte_le_partite" not in out


def _silver_nella_12(mondo):
    """6 partite manuali della Silver Cup nella 12 (copie di un girone di Fase 2)."""
    from sqlalchemy import text
    with mondo.begin() as c:
        c.execute(text(
            "INSERT INTO partite (stagione, giornata, squadra_casa, risultato, squadra_trasferta, tipo, ordine, "
            "\"Competizione\", campo, origine) SELECT stagione, 'Galactic Silver Cup - Girone A', squadra_casa, "
            "risultato, squadra_trasferta, 'Galactic Silver Cup', ordine, 'galactic silver cup', 'Neutro', 'manuale' "
            "FROM partite WHERE stagione = 12 AND giornata = 'Fase 2 - Girone A'"))


def test_protocollo_s16_pareggi_su_tutte_le_partite(mondo, tmp_path):
    """s16-1: congela scrive s16-1; una sola popolazione (Silver Cup compresa)
    per il test principale e le metriche di controllo; il test principale è il
    conteggio dei pareggi al 90' con p unilaterale ≤; secondarie che non
    decidono. I conteggi osservati si rifanno a mano dai risultati."""
    _silver_nella_12(mondo)
    f = tmp_path / "cong.json"
    V.main(["congela", "--stagione", "12", "--file", str(f), "--estrazioni", "3"])
    assert json.loads(f.read_text(encoding="utf-8"))["protocollo"] == "preregistrazione-s16-1"
    out_f = tmp_path / "report.json"
    V.main(["valuta", "--stagione", "12", "--file", str(f), "--uscita", str(out_f)])
    testo = out_f.read_text(encoding="utf-8")
    assert "_valuta" not in testo and "_oss_xy" not in testo
    out = json.loads(testo)
    st = V.partite_manuali(12)
    nov = [p.risultato.novanta for p in st.partite if p.risultato.novanta_osservato]
    silver = [p.risultato.novanta for p in st.partite
              if p.risultato.novanta_osservato and p.competizione == V.SILVER]
    assert out["partite_90_noto"] == len(nov) and len(silver) == 6
    tp = out["test_principale"]
    assert tp["partite"] == len(nov) and tp["direzione"] == "minore"
    assert tp["osservato"] == sum(x == y for x, y in nov)
    assert tp["confermata"] == (tp["p_unilaterale"] < 0.05)
    sec = out["secondarie"]
    assert sec["pareggi_senza_silver_cup"]["partite"] == len(nov) - 6
    assert sec["pareggi_senza_silver_cup"]["osservato"] == tp["osservato"] - sum(x == y for x, y in silver)
    assert sec["due_a_uno"]["osservato"] == sum({x, y} == {1, 2} for x, y in nov)
    assert sec["pareggi_senza_silver_cup"]["confermata"] is None and sec["due_a_uno"]["confermata"] is None
    assert sec["silver_cup"]["partite"] == 6
    assert all(r.get("fallimento") is None for r in sec["silver_cup"]["metriche"].values())
    assert out["forma_condizionata_al_totale"]["test"].startswith("metrica di controllo")
    assert isinstance(out["forma_condizionata_al_totale"]["fallimento"], bool)
    forma, senza = out["forma_condizionata_al_totale"], sec["forma_senza_silver_cup"]
    in_test = lambda righe: sum(x + y in (2, 3, 4) for x, y in righe)                  # noqa: E731
    assert forma["partite_nel_test"] == in_test(nov)
    assert senza["partite_nel_test"] == in_test(nov) - in_test(silver) and in_test(silver) > 0
    assert senza["fallimento"] is None and senza["test"].startswith("secondaria")
    assert "ipotesi_sigillate" not in out and "sensibilita_tutte_le_partite" not in out


def test_s16_p_unilaterale_e_potenza():
    """p = quota di simulate con conteggio ≤ osservato (≥ per il 2-1);
    potenza = quota di stagioni alternative con p < 0,05."""
    import numpy as np
    nulla_x = np.array([[0, 0, 0, 0], [0, 0, 0, 1], [0, 1, 2, 3], [1, 0, 0, 1]])
    nulla_y = np.array([[0, 0, 1, 1], [0, 1, 1, 1], [1, 0, 2, 3], [1, 0, 1, 1]])
    # pareggi per stagione simulata: [2, 2, 2, 3]
    pred = {"sim": (nulla_x, nulla_y), "sim_alt": {"meno": (np.array([[0, 0, 0, 0]] * 4), np.array([[1, 1, 1, 1]] * 4))}}
    maschera = np.ones(4, bool)
    r = V._test_unilaterale(pred, maschera, (np.array([0, 0, 1, 2]), np.array([0, 1, 1, 0])), "pareggi", "minore")
    assert r["osservato"] == 2 and r["p_unilaterale"] == 0.75 and r["confermata"] is False
    assert r["potenza"]["meno"] == {"potenza": 1.0, "mediana": 0.0}      # 0 pareggi: p = 0
    r = V._test_unilaterale(pred, np.array([True, True, False, False]), (np.array([1, 1, 0, 0]), np.array([1, 1, 0, 0])),
                            "pareggi", "minore")
    assert r["partite"] == 2 and r["osservato"] == 2 and r["p_unilaterale"] == 1.0
    due = V._test_unilaterale(pred, maschera, (np.array([2, 1, 0, 0]), np.array([1, 2, 0, 0])), "2-1", "maggiore")
    assert due["osservato"] == 2 and due["p_unilaterale"] == 0.0            # nessuna simulata con 2-1


def test_s16_potenza_con_meno_pareggi(mondo, tmp_path):
    """Alternative di potenza della s16-1: la diagonale al 90' per f. Con
    f = 0,5 i pareggi simulati calano e il test li coglie più spesso di f = 1."""
    f = tmp_path / "cong.json"
    V.main(["congela", "--stagione", "12", "--file", str(f), "--estrazioni", "4"])
    out_f = tmp_path / "potenza.json"
    V.main(["potenza", "--stagione", "12", "--file", str(f), "--calendario", "12", "--pareggi", "0.5,1",
            "--uscita", str(out_f)])
    tp = json.loads(out_f.read_text(encoding="utf-8"))["test_principale"]
    meta, uno = tp["potenza"]["pareggi x0.5"], tp["potenza"]["pareggi x1"]
    assert meta["mediana"] < 0.7 * uno["mediana"]
    assert abs(uno["mediana"] - tp["mediana_attesa"]) < 0.2 * tp["mediana_attesa"]
    assert meta["potenza"] == 1.0 and uno["potenza"] < 0.5
