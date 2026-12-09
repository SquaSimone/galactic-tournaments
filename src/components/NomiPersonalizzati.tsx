// Interruttore "Nomi: Pubblici / Personalizzati" e pop-up per scegliere i nomi.
// Il pop-up parte dai nomi pubblici e mostra solo quelli: i nomi interni non
// arrivano mai al browser. Le scelte restano nel browser (localStorage).
import { useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { applicaNomi, catalogoNomi, statoNomi } from "../nomi";
import { LUNGHEZZA_MASSIMA, controlla, esporta, importa, type Scelte } from "../nomiPersonalizzati";

type Valori = { squadre: Record<string, string>; competizioni: Record<string, string> };

function valoriDa(scelte: Scelte, catalogo: ReturnType<typeof catalogoNomi>): Valori {
  return {
    squadre: Object.fromEntries(catalogo.squadre.map((s) => [s, scelte.squadre[s] ?? s])),
    competizioni: Object.fromEntries(
      catalogo.competizioni.flatMap((c) => c.voci).map((v) => [v, scelte.competizioni[v] ?? v]),
    ),
  };
}

/** Le sigle sono le voci corte (fino a 5 caratteri: "GL", "C8/10", "I.S.C"). */
const eSigla = (v: string) => v.length <= 5;

export function InterruttoreNomi() {
  const { modo } = statoNomi();
  const catalogo = useMemo(catalogoNomi, []);
  const [aperto, setAperto] = useState(false);
  const [errore, setErrore] = useState<string | null>(null);
  if (catalogo.squadre.length === 0) return null; // nomi non caricati: niente da personalizzare

  const pubblici = () => {
    if (modo === "pubblici") return;
    if (!applicaNomi("pubblici", statoNomi().scelte)) setErrore("Il browser non permette di salvare la scelta.");
  };
  const bottone = (attivo: boolean) =>
    "px-2 py-1 text-xs font-medium rounded-md transition-colors " +
    (attivo ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400 hover:text-white");

  return (
    <div className="flex items-center gap-1 text-xs text-slate-400">
      <span className="mr-1">Nomi:</span>
      <button className={bottone(modo === "pubblici")} onClick={pubblici}>Pubblici</button>
      <button className={bottone(modo === "personalizzati")} onClick={() => setAperto(true)}
        title={modo === "personalizzati" ? "Modifica i nomi personalizzati" : "Scegli i nomi"}>
        Personalizzati{modo === "personalizzati" ? " ✎" : ""}
      </button>
      {errore && <span className="ml-2 text-rose-300">{errore}</span>}
      {aperto && <PopupNomi onClose={() => setAperto(false)} />}
    </div>
  );
}

function PopupNomi({ onClose }: { onClose: () => void }) {
  const catalogo = useMemo(catalogoNomi, []);
  const [valori, setValori] = useState<Valori>(() => valoriDa(statoNomi().scelte, catalogo));
  const [messaggio, setMessaggio] = useState<string | null>(null);
  const [erroriFile, setErroriFile] = useState<string[]>([]);
  const file = useRef<HTMLInputElement>(null);

  const esito = useMemo(() => controlla(valori, catalogo), [valori, catalogo]);
  const errori = esito.ok ? [] : esito.errori;

  const cambia = (sezione: keyof Valori, chiave: string, v: string) =>
    setValori((x) => ({ ...x, [sezione]: { ...x[sezione], [chiave]: v } }));

  const ripristina = () => {
    setValori(valoriDa({ squadre: {}, competizioni: {} }, catalogo));
    setErroriFile([]);
    setMessaggio("Ripristinati i nomi pubblici: salva per applicarli.");
  };

  const scarica = () => {
    if (!esito.ok) return;
    const url = URL.createObjectURL(new Blob([esporta(esito.scelte)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "nomi-personalizzati.json";
    a.click();
    URL.revokeObjectURL(url);
  };

  const carica = async (f: File | undefined) => {
    if (!f) return;
    const e = importa(await f.text(), catalogo);
    if (file.current) file.current.value = "";
    if (!e.ok) {
      setErroriFile(e.errori);
      setMessaggio(null);
      return;
    }
    setErroriFile([]);
    setValori(valoriDa(e.scelte, catalogo));
    setMessaggio(`Caricato "${f.name}": controlla i nomi e salva per applicarli.`);
  };

  const salva = () => {
    if (!esito.ok) return;
    if (!applicaNomi("personalizzati", esito.scelte))
      setMessaggio("Il browser non permette di salvare i nomi (localStorage non disponibile).");
  };

  const campo = (sezione: keyof Valori, chiave: string, etichetta: string) => {
    const v = valori[sezione][chiave];
    const cambiato = v.trim() !== chiave;
    return (
      <label key={chiave} className="flex items-center gap-2 text-xs">
        <span className="w-40 shrink-0 truncate text-slate-400" title={chiave}>{etichetta}</span>
        <input
          value={v}
          maxLength={LUNGHEZZA_MASSIMA + 10}
          onChange={(e) => cambia(sezione, chiave, e.target.value)}
          className={
            "flex-1 min-w-0 rounded-md bg-slate-800 border px-2 py-1 text-slate-100 " +
            (v.trim() === "" ? "border-rose-500" : cambiato ? "border-cyan-600" : "border-slate-700")
          }
        />
      </label>
    );
  };

  // Il pop-up va in document.body: l'intestazione ha backdrop-blur, che per un
  // elemento fixed al suo interno fa da riquadro al posto della finestra.
  return createPortal(
    <div className="fixed inset-0 z-[100] bg-black/60 backdrop-blur-sm flex items-center justify-center p-4" onClick={onClose}>
      <div
        className="bg-slate-900 border border-slate-700 rounded-2xl max-w-4xl w-full max-h-[85vh] flex flex-col shadow-2xl"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-label="Nomi personalizzati"
      >
        <div className="shrink-0 border-b border-slate-700 px-6 py-4 flex items-center justify-between">
          <div>
            <h3 className="text-xl font-bold text-cyan-300">Nomi personalizzati</h3>
            <p className="text-xs text-slate-400 mt-1">
              Si parte dai nomi pubblici. I nomi scelti restano in questo browser: non vanno al server e non
              cambiano dati, stima o backup.
            </p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white text-2xl leading-none" aria-label="Chiudi">×</button>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto px-6 py-4 grid md:grid-cols-2 gap-6 text-sm">
          <section>
            <h4 className="font-bold text-slate-200 mb-2">Squadre</h4>
            <div className="space-y-1">{catalogo.squadre.map((s) => campo("squadre", s, s))}</div>
          </section>
          <section>
            <h4 className="font-bold text-slate-200 mb-2">Competizioni e sigle</h4>
            <div className="space-y-3">
              {catalogo.competizioni.map((c) => (
                <div key={c.voci[0]} className="rounded-lg border border-slate-700 p-2 space-y-1">
                  {c.voci.map((v) => campo("competizioni", v, `${eSigla(v) ? "Sigla" : "Nome"}: ${v}`))}
                </div>
              ))}
            </div>
          </section>
        </div>

        <div className="shrink-0 border-t border-slate-700 px-6 py-3 space-y-2">
          {errori.length > 0 && (
            <ul className="text-xs text-rose-300 list-disc pl-5 max-h-24 overflow-y-auto">
              {errori.map((e) => <li key={e}>{e}</li>)}
            </ul>
          )}
          {erroriFile.length > 0 && (
            <ul className="text-xs text-rose-300 list-disc pl-5 max-h-24 overflow-y-auto">
              <li className="list-none -ml-5 font-semibold">File non importato:</li>
              {erroriFile.map((e) => <li key={e}>{e}</li>)}
            </ul>
          )}
          {messaggio && <p className="text-xs text-cyan-300">{messaggio}</p>}
          <div className="flex flex-wrap items-center gap-2">
            <button onClick={ripristina} className="px-3 py-1.5 rounded-md text-xs bg-slate-800 hover:bg-slate-700 text-slate-200">
              Ripristina i pubblici
            </button>
            <button onClick={scarica} disabled={!esito.ok}
              className="px-3 py-1.5 rounded-md text-xs bg-slate-800 hover:bg-slate-700 text-slate-200 disabled:opacity-40">
              Esporta JSON
            </button>
            <button onClick={() => file.current?.click()} className="px-3 py-1.5 rounded-md text-xs bg-slate-800 hover:bg-slate-700 text-slate-200">
              Importa JSON
            </button>
            <input ref={file} type="file" accept="application/json,.json" className="hidden"
              onChange={(e) => carica(e.target.files?.[0])} />
            <span className="flex-1" />
            <button onClick={onClose} className="px-3 py-1.5 rounded-md text-xs text-slate-300 hover:text-white">Annulla</button>
            <button onClick={salva} disabled={!esito.ok}
              className="px-4 py-1.5 rounded-md text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-40">
              Salva e usa questi nomi
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
