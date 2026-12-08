"""Export dei dati dei grafici (sola lettura): file, intestazioni e righe attese
sul DB di prova (campione S1-S12, una stima salvata)."""
import csv

import src.db as db
from src.simulazione import export_grafici


def test_export(mondo, tmp_path):
    prima = db.righe_partite(12)
    sid = db.stima_corrente_id()
    out = export_grafici.esporta(sid, tmp_path)
    assert out["righe"] == {"livello_gol.csv": 12, "squadre_stagioni.csv": 432,
                            "supplementari_stagione.csv": 12,
                            "champions_fase1_giornate.csv": 36 * 10 * len(out["stagioni_giornate_champions"])}
    assert out["stagioni_giornate_champions"] == [7, 8, 9, 10, 11, 12]
    with open(tmp_path / "livello_gol.csv", encoding="utf-8") as f:
        r = list(csv.DictReader(f))
    assert r[0]["mu_stimato_in_campione"] and "." in r[0]["gol_90_osservati_media"]
    assert db.righe_partite(12) == prima                     # sola lettura


def test_export_con_nomi_pubblici(mondo, tmp_path):
    """Nomi pubblici solo nella colonna `squadra`, solo in uscita: i numeri sono
    identici all'export con i nomi interni, e nessun nome interno della mappa
    resta nei CSV pubblici (né un nome pubblico in quelli interni)."""
    from src.nomi_pubblici import mappa
    m = mappa()
    sid = db.stima_corrente_id()
    pub, inte = tmp_path / "pubblici", tmp_path / "interni"
    assert export_grafici.esporta(sid, pub)["nomi"] == "pubblici"          # predefinito per il paper
    assert export_grafici.esporta(sid, inte, nomi="interni")["nomi"] == "interni"
    for nome in ("livello_gol.csv", "squadre_stagioni.csv", "supplementari_stagione.csv",
                 "champions_fase1_giornate.csv"):
        tp, ti = (pub / nome).read_text(encoding="utf-8"), (inte / nome).read_text(encoding="utf-8")
        for interno, pubblico in m.squadre.items():
            assert interno not in tp and pubblico not in ti
        with open(pub / nome, encoding="utf-8") as f:
            rp = list(csv.DictReader(f))
        with open(inte / nome, encoding="utf-8") as f:
            ri = list(csv.DictReader(f))
        assert len(rp) == len(ri)
        for a, b in zip(rp, ri):
            assert a == {**b, **({"squadra": m.squadra(b["squadra"])} if "squadra" in b else {})}
    with open(pub / "squadre_stagioni.csv", encoding="utf-8") as f:
        squadre = {r["squadra"] for r in csv.DictReader(f)}
    assert set(m.squadre.values()) <= squadre and len(squadre) == 36
