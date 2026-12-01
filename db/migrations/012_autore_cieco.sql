-- 012: autore in cieco sulla stagione sotto test. Idempotente; nei test l'app
-- aggiunge la stessa colonna a runtime (db._ensure_forze_tables).
--
-- Con autore_cieco attivo sulla stagione sotto test, il pannello nasconde per
-- tutte le stagioni ciò che rivela lo stile dei punteggi (frequenze osservate
-- contro attese, storico): 403 da /api/pannello/frequenze e /api/pannello/storico.
-- Si accende solo mentre la stagione è sotto test e non si spegne: finisce con
-- la disattivazione, cioè dopo la valutazione.

ALTER TABLE stagioni_sotto_test ADD COLUMN IF NOT EXISTS autore_cieco BOOLEAN NOT NULL DEFAULT FALSE;

-- Registro: niente cancellazioni; una riga attiva si aggiorna solo per
-- accendere autore_cieco o per chiuderla (con autore_cieco invariato).
CREATE OR REPLACE FUNCTION stagioni_sotto_test_registro() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND OLD.disattivata IS NULL
     AND NEW.id = OLD.id AND NEW.stagione = OLD.stagione AND NEW.attivata = OLD.attivata
     AND NEW.nota IS NOT DISTINCT FROM OLD.nota THEN
    IF NEW.disattivata IS NOT NULL AND NEW.valutazione IS NOT NULL
       AND NEW.autore_cieco = OLD.autore_cieco THEN
      RETURN NEW;                                   -- chiusura dopo la valutazione
    END IF;
    IF NEW.disattivata IS NULL AND NEW.valutazione IS NULL
       AND NOT OLD.autore_cieco AND NEW.autore_cieco THEN
      RETURN NEW;                                   -- autore in cieco acceso
    END IF;
  END IF;
  RAISE EXCEPTION 'stagioni_sotto_test è un registro: le righe non si cancellano né si riscrivono';
END $$ LANGUAGE plpgsql;
