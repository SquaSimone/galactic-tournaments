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
