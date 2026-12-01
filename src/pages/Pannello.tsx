import { useEffect, useMemo, useState, type ReactNode } from "react";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:3004/api";

// ── Tipi delle risposte del backend (src/simulazione/pannello.py) ─────────────

type StagioneInfo = { stagione: number; tipo: "stimata" | "creata" | "non creata"; visibile: boolean };
type Stato = {
  stima: { id: number; nota: string | null; creata: string; versione_modello: string };
  ultima_stagione_stimata: number;
  stagioni: StagioneInfo[];
  sotto_test: { stagione: number; attivata: string; nota: string | null; autore_cieco: boolean } | null;
  deriva: { sigma_componente: number; neutro: number; massimo: number };
};
type Squadra = {
  id: number; nome: string; att: number; dif: number; forza: number; provenienza: string;
  variazione: number | null; se_forza: number | null; rango: number;
};
type Forze = {
  stagione: number; tipo: string; squadre: Squadra[];
  deriva: {
    cursore: number | null; estrazione: { tentativo: number; cursore_livello: number } | null;
    richiamo?: { cursore: number };
  } | null;
  livello: { mu: number; gol_attesi: number; cursore?: number | null };
  partite_simulate: Record<string, number>;
  propagazione: { stagioni: number[]; messaggio: string };
};
type Storia = {
  stagioni: number[]; nascoste_da: number | null;
  squadre: { id: number; nome: string; forze: { stagione: number; forza: number; se: number | null }[] }[];
};
type Storico = {
  stima: { id: number }; in_campione: boolean; nota: string;
  stagioni: number[]; esclusa_da: number | null;
  livello: { stagione: number; partite: number; gol_osservati: number; gol_attesi_calendario: number;
    gol_indice: number; gol_indice_95: [number, number] }[];
  nota_intervallo_livello: string;
  supplementari: { stagione: number; partite: number; osservati: number; attesi_con_eta: number;
    attesi_eta_zero: number; rigori_osservati: number; rigori_attesi: number }[];
};
type Anteprima = {
  stagione: number; operazione: string; tentativo: number; cursore: number; cursore_livello: number;
  cursore_richiamo: number;
  richiamo: {
    rho: number; rho_neutro: number;
    dispersione_dopo_20: { forza: number; stile: number; forza_oggi: number; stile_oggi: number; forza_senza_richiamo: number };
  };
  impronta: string; calendario_usato: number;
  gol_attesi: {
    questa_estrazione: number; media: number; mediana: number; intervallo_95: [number, number];
    stagione_prima: number; stagione_prima_osservati: number | null;
  };
  dispersione_forze: {
    questa_estrazione: number; media: number; mediana: number; intervallo_95: [number, number]; stagione_prima: number;
  };
  squadre_che_si_muovono_di_piu: { id: number; nome: string; variazione_forza: number }[];
  manuali_invariate: number; nota: string;
};

async function chiama<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, init);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = body?.detail;
    throw new Error(typeof d === "string" ? d : d?.messaggio ?? `errore ${res.status}`);
  }
  return body as T;
}

const f2 = (v: number | null | undefined, d = 3) => (v === null || v === undefined ? "—" : v.toFixed(d));
const segno = (v: number | null | undefined, d = 3) =>
  v === null || v === undefined ? "—" : (v > 0 ? "+" : "") + v.toFixed(d);

const PROVENIENZA: Record<string, { label: string; cls: string }> = {
  stimata: { label: "stimata", cls: "bg-sky-500/15 text-sky-200 border-sky-500/30" },
  manuale: { label: "a mano", cls: "bg-amber-500/15 text-amber-200 border-amber-500/30" },
  estratta: { label: "estratta", cls: "bg-violet-500/15 text-violet-200 border-violet-500/30" },
  precedente: { label: "come la prima", cls: "bg-slate-500/15 text-slate-300 border-slate-500/30" },
};

type Colonna = "rango" | "nome" | "forza" | "att" | "dif" | "se_forza" | "variazione" | "provenienza";

// ── Pagina ────────────────────────────────────────────────────────────────────

export default function Pannello() {
  const [stato, setStato] = useState<Stato | null>(null);
  const [stagione, setStagione] = useState<number | null>(null);
  const [forze, setForze] = useState<Forze | null>(null);
  const [storia, setStoria] = useState<Storia | null>(null);
  const [errore, setErrore] = useState<string | null>(null);
  const [ordina, setOrdina] = useState<{ col: Colonna; giu: boolean }>({ col: "forza", giu: true });
  // collegamento diretto: ?stagione=12&squadra=16#pannello
  const parametri = new URLSearchParams(window.location.search);
  const [selezionata, setSelezionata] = useState<number | null>(
    parametri.get("squadra") ? Number(parametri.get("squadra")) : null,
  );
  const [versione, setVersione] = useState(0); // ricarica dopo una scrittura

  useEffect(() => {
    chiama<Stato>("/pannello/stato")
      .then((s) => {
        setStato(s);
        setStagione((cur) => cur ?? (Number(parametri.get("stagione")) || s.ultima_stagione_stimata));
      })
      .catch((e) => setErrore(e.message));
    chiama<Storia>("/pannello/storia").then(setStoria).catch(() => setStoria(null));
  }, [versione]);

  useEffect(() => {
    if (stagione === null) return;
    setForze(null);
    chiama<Forze>(`/forze?stagione=${stagione}`)
      .then((f) => { setForze(f); setErrore(null); })
      .catch((e) => setErrore(e.message));
  }, [stagione, versione]);

  const squadreOrdinate = useMemo(() => {
    if (!forze) return [];
    const v = [...forze.squadre];
    const { col, giu } = ordina;
    v.sort((a, b) => {
      const x = a[col] as number | string | null, y = b[col] as number | string | null;
      if (x === null) return 1;
      if (y === null) return -1;
      const c = typeof x === "string" ? x.localeCompare(y as string) : (x as number) - (y as number);
      return giu ? -c : c;
    });
    return v;
  }, [forze, ordina]);

  const info = stato?.stagioni.find((s) => s.stagione === stagione);
  const nuova = stato?.stagioni.find((s) => s.tipo === "non creata" && s.visibile)?.stagione ?? null;
  const ultimaCreata = stato?.stagioni.filter((s) => s.tipo === "creata" && s.visibile).map((s) => s.stagione).pop() ?? null;

  return (
    <div>
      <div className="flex items-end justify-between mb-6 flex-wrap gap-4">
        <div>
          <h1 className="text-5xl font-bold text-cyan-300 tracking-wide drop-shadow-[0_0_30px_rgba(103,232,249,0.3)]">
            Pannello delle forze
          </h1>
          <p className="text-slate-400 mt-1 text-sm">
            Le forze che il simulatore usa, da dove vengono, e la deriva per la stagione nuova.
            Ogni scrittura passa da un'anteprima con conferma.
          </p>
        </div>
      </div>

      {/* Stagione sotto test: avviso ben visibile */}
      {stato?.sotto_test && (
        <div className="rounded-2xl border-2 border-rose-500/60 bg-rose-500/10 p-5 mb-6">
          <div className="text-rose-200 font-semibold text-lg">
            ⛔ Stagione {stato.sotto_test.stagione} sotto test
          </div>
          <p className="text-rose-100/80 text-sm mt-1">
            Forze, estrazioni e previsioni della stagione {stato.sotto_test.stagione} e delle successive sono
            nascoste finché la valutazione non è fatta. {stato.sotto_test.nota}
          </p>
        </div>
      )}

      <StatoPannello stato={stato} stagione={stagione} setStagione={setStagione} info={info} />

      {errore && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 text-rose-200 p-4 mb-6 text-sm">{errore}</div>
      )}

      {forze && (
        <TabellaSquadre
          forze={forze}
          righe={squadreOrdinate}
          ordina={ordina}
          setOrdina={setOrdina}
          selezionata={selezionata}
          setSelezionata={setSelezionata}
        />
      )}

      {storia && (
        <GraficoStoria storia={storia} selezionata={selezionata} setSelezionata={setSelezionata}
          ultimaStimata={stato?.ultima_stagione_stimata ?? null} stima={stato?.stima.id ?? null} />
      )}

      {stato && (
        <NuovaStagione
          stato={stato}
          nuova={nuova}
          ultimaCreata={ultimaCreata}
          dopoScrittura={(s) => { setVersione((v) => v + 1); setStagione(s); }}
        />
      )}

      {stato && stagione !== null && (stato.sotto_test?.autore_cieco
        ? <AvvisoCieco titolo="Punteggi" stato={stato} />
        : <Punteggi stagione={stagione} stato={stato} />)}

      <StoricoPannello versione={versione} stato={stato} />
    </div>
  );
}

// ── Stato ─────────────────────────────────────────────────────────────────────

function StatoPannello({ stato, stagione, setStagione, info }: {
  stato: Stato | null; stagione: number | null; setStagione: (s: number) => void; info?: StagioneInfo;
}) {
  if (!stato) return <div className="text-slate-400 mb-6">Caricamento…</div>;
  return (
    <div className="rounded-2xl bg-slate-900/50 border border-slate-700 p-5 mb-6 grid md:grid-cols-3 gap-5">
      <div>
        <div className="text-xs uppercase tracking-wider text-slate-400 mb-2">Stagione</div>
        <select
          value={stagione ?? ""}
          onChange={(e) => setStagione(Number(e.target.value))}
          className="px-4 py-2 rounded-lg bg-slate-800 border border-slate-600 text-white focus:outline-none focus:border-cyan-400"
        >
          {stato.stagioni.map((s) => (
            <option key={s.stagione} value={s.stagione} disabled={!s.visibile || s.tipo === "non creata"}>
              {s.stagione} · {s.visibile ? s.tipo : "nascosta (sotto test)"}
            </option>
          ))}
        </select>
        {info && (
          <div className="text-xs text-slate-400 mt-2">
            {info.tipo === "stimata" && "Forze stimate dai risultati scritti a mano (più le correzioni a mano)."}
            {info.tipo === "creata" && "Stagione futura: forze della stagione prima più la deriva estratta."}
          </div>
        )}
      </div>
      <div>
        <div className="text-xs uppercase tracking-wider text-slate-400 mb-2">Stima in uso</div>
        <div className="text-cyan-300 font-mono text-lg">stima {stato.stima.id}</div>
        <div className="text-xs text-slate-400 mt-1">{stato.stima.nota}</div>
        <div className="text-xs text-slate-500 mt-1">ultima stagione stimata: S{stato.ultima_stagione_stimata}</div>
      </div>
      <div>
        <div className="text-xs uppercase tracking-wider text-slate-400 mb-2">Da dove vengono le forze</div>
        <div className="flex flex-wrap gap-2">
          {Object.values(PROVENIENZA).map((p) => (
            <span key={p.label} className={"px-2 py-0.5 rounded border text-xs " + p.cls}>{p.label}</span>
          ))}
        </div>
        <div className="text-xs text-slate-500 mt-2">
          Precedenza: a mano › stimata › stagione prima + deriva estratta.
        </div>
      </div>
    </div>
  );
}

// ── Squadre ───────────────────────────────────────────────────────────────────

function TabellaSquadre({ forze, righe, ordina, setOrdina, selezionata, setSelezionata }: {
  forze: Forze; righe: Squadra[];
  ordina: { col: Colonna; giu: boolean }; setOrdina: (o: { col: Colonna; giu: boolean }) => void;
  selezionata: number | null; setSelezionata: (id: number | null) => void;
}) {
  const testa = (col: Colonna, label: string, destra = true) => (
    <th
      onClick={() => setOrdina({ col, giu: ordina.col === col ? !ordina.giu : true })}
      className={"py-2 px-3 cursor-pointer select-none hover:text-white " + (destra ? "text-right" : "text-left")}
    >
      {label}{ordina.col === col ? (ordina.giu ? " ▾" : " ▴") : ""}
    </th>
  );
  const simulate = Object.entries(forze.partite_simulate);
  return (
    <div className="rounded-2xl bg-slate-900/50 border border-slate-700 p-5 mb-6">
      <div className="flex items-baseline justify-between flex-wrap gap-2 mb-3">
        <h2 className="text-xl font-semibold text-white">Squadre — stagione {forze.stagione}</h2>
        <div className="text-xs text-slate-400">
          Livello: μ {f2(forze.livello.mu)} · {f2(forze.livello.gol_attesi, 2)} gol a partita fra due squadre medie, in casa
        </div>
      </div>
      {simulate.length > 0 && (
        <div className="text-xs text-amber-200/80 mb-3">
          Partite simulate con queste forze: {simulate.map(([s, n]) => `${n} nella S${s}`).join(", ")}.
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-slate-400 text-xs uppercase tracking-wider border-b border-slate-700">
            <tr>
              {testa("rango", "#")}
              {testa("nome", "Squadra", false)}
              {testa("forza", "Forza")}
              {testa("att", "Attacco")}
              {testa("dif", "Difesa")}
              {testa("se_forza", "Err. std")}
              {testa("variazione", "Δ stag. prima")}
              {testa("provenienza", "Provenienza", false)}
            </tr>
          </thead>
          <tbody>
            {righe.map((q) => {
              const p = PROVENIENZA[q.provenienza] ?? PROVENIENZA.stimata;
              const sel = q.id === selezionata;
              return (
                <tr
                  key={q.id}
                  onClick={() => setSelezionata(sel ? null : q.id)}
                  className={"border-b border-slate-800 cursor-pointer " + (sel ? "bg-cyan-500/10" : "hover:bg-white/5")}
                >
                  <td className="py-1.5 px-3 text-right text-slate-500 font-mono">{q.rango}</td>
                  <td className={"py-1.5 px-3 " + (sel ? "text-cyan-200 font-semibold" : "text-white")}>{q.nome}</td>
                  <td className="py-1.5 px-3 text-right font-mono text-cyan-200">{f2(q.forza)}</td>
                  <td className="py-1.5 px-3 text-right font-mono text-slate-300">{f2(q.att)}</td>
                  <td className="py-1.5 px-3 text-right font-mono text-slate-300">{f2(q.dif)}</td>
                  <td className="py-1.5 px-3 text-right font-mono text-slate-400">{f2(q.se_forza)}</td>
                  <td className={"py-1.5 px-3 text-right font-mono " + ((q.variazione ?? 0) > 0 ? "text-emerald-300" : (q.variazione ?? 0) < 0 ? "text-rose-300" : "text-slate-400")}>
                    {segno(q.variazione)}
                  </td>
                  <td className="py-1.5 px-3"><span className={"px-2 py-0.5 rounded border text-xs " + p.cls}>{p.label}</span></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="text-xs text-slate-500 mt-3">
        Le variazioni fra stagioni stimate sono piccole perché la stima le regolarizza: non vuol dire che le
        squadre non siano cambiate. Clicca una squadra per vederne la storia nel grafico qui sotto. Gli errori
        standard sono quelli della stima; per le stagioni future le forze sono lo stato del mondo estratto, non
        intervalli di previsione.
      </div>
    </div>
  );
}

// ── Storia della forza ────────────────────────────────────────────────────────

function GraficoStoria({ storia, selezionata, setSelezionata, ultimaStimata, stima }: {
  storia: Storia; selezionata: number | null; setSelezionata: (id: number | null) => void;
  ultimaStimata: number | null; stima: number | null;
}) {
  const W = 1000, H = 340, ml = 50, mr = 20, mt = 20, mb = 36;
  const xs = storia.stagioni;
  const tutte = storia.squadre.flatMap((q) => q.forze.map((f) => f.forza));
  const lo = Math.floor(Math.min(...tutte) * 4) / 4, hi = Math.ceil(Math.max(...tutte) * 4) / 4;
  const X = (s: number) => ml + ((s - xs[0]) / Math.max(1, xs[xs.length - 1] - xs[0])) * (W - ml - mr);
  const Y = (v: number) => mt + (1 - (v - lo) / (hi - lo)) * (H - mt - mb);
  const linea = (pts: { stagione: number; forza: number }[]) =>
    pts.map((p, i) => `${i ? "L" : "M"}${X(p.stagione).toFixed(1)},${Y(p.forza).toFixed(1)}`).join("");
  const sel = storia.squadre.find((q) => q.id === selezionata);
  const tick = [];
  for (let v = lo; v <= hi + 1e-9; v += 0.25) tick.push(v);
  const banda = sel
    ? sel.forze.filter((f) => f.se !== null).map((f) => ({ s: f.stagione, a: f.forza + 1.96 * (f.se as number), b: f.forza - 1.96 * (f.se as number) }))
    : [];
  return (
    <div className="rounded-2xl bg-slate-900/50 border border-slate-700 p-5 mb-6">
      <div className="flex items-baseline justify-between flex-wrap gap-2 mb-2">
        <h2 className="text-xl font-semibold text-white">
          Storia della forza {sel ? <span className="text-cyan-300">— {sel.nome}</span> : <span className="text-slate-400 text-base">(clicca una squadra)</span>}
        </h2>
        <div className="flex items-center gap-2">
          <select
            value={selezionata ?? ""}
            onChange={(e) => setSelezionata(e.target.value ? Number(e.target.value) : null)}
            className="px-3 py-1.5 rounded-lg bg-slate-800 border border-slate-600 text-white text-sm"
          >
            <option value="">— nessuna —</option>
            {storia.squadre.slice().sort((a, b) => a.nome.localeCompare(b.nome)).map((q) => (
              <option key={q.id} value={q.id}>{q.nome}</option>
            ))}
          </select>
        </div>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto">
        {tick.map((v) => (
          <g key={v}>
            <line x1={ml} x2={W - mr} y1={Y(v)} y2={Y(v)} stroke={Math.abs(v) < 1e-9 ? "#64748b" : "#1e293b"} strokeWidth={1} />
            <text x={ml - 8} y={Y(v) + 4} textAnchor="end" fontSize={11} fill="#94a3b8">{v.toFixed(2)}</text>
          </g>
        ))}
        {xs.map((s) => (
          <text key={s} x={X(s)} y={H - 12} textAnchor="middle" fontSize={11} fill="#94a3b8">S{s}</text>
        ))}
        {storia.squadre.filter((q) => q.id !== selezionata).map((q) => (
          <path key={q.id} d={linea(q.forze)} fill="none" stroke="#94a3b8" strokeOpacity={sel ? 0.18 : 0.35} strokeWidth={1.2}
            onClick={() => setSelezionata(q.id)} className="cursor-pointer" />
        ))}
        {sel && banda.length > 1 && (
          <path
            d={banda.map((p, i) => `${i ? "L" : "M"}${X(p.s)},${Y(p.a)}`).join("") +
               banda.slice().reverse().map((p) => `L${X(p.s)},${Y(p.b)}`).join("") + "Z"}
            fill="#22d3ee" fillOpacity={0.12} stroke="none"
          />
        )}
        {sel && (
          <g>
            <path d={linea(sel.forze)} fill="none" stroke="#22d3ee" strokeWidth={3} />
            {sel.forze.map((f) => (
              <circle key={f.stagione} cx={X(f.stagione)} cy={Y(f.forza)} r={3.5} fill="#22d3ee" />
            ))}
          </g>
        )}
      </svg>
      <div className="text-xs text-slate-500 mt-1">
        Forza = attacco + difesa (somma zero fra le squadre in ogni stagione). Banda: ±1,96 errori standard della stima.
        {" "}Sono le forze effettive del simulatore
        {ultimaStimata !== null && `: fino alla S${ultimaStimata} coincidono con la stima pura${stima !== null ? ` (stima ${stima})` : ""}, dopo comprendono le stagioni generate e le correzioni a mano`}.
        {storia.nascoste_da !== null && ` Stagioni dalla ${storia.nascoste_da} in poi nascoste (sotto test).`}
      </div>
    </div>
  );
}

// ── Nuova stagione: deriva, anteprima, estrazione ─────────────────────────────

function NuovaStagione({ stato, nuova, ultimaCreata, dopoScrittura }: {
  stato: Stato; nuova: number | null; ultimaCreata: number | null; dopoScrittura: (s: number) => void;
}) {
  const [bersaglio, setBersaglio] = useState<number | null>(nuova);
  const [k, setK] = useState(1);
  const [kl, setKl] = useState(1);
  const [kr, setKr] = useState(1);   // richiamo verso il centro: 1 neutro, 0 nessuno
  const [ant, setAnt] = useState<Anteprima | null>(null);
  const [errore, setErrore] = useState<string | null>(null);
  const [conferma, setConferma] = useState(false);
  const [lavoro, setLavoro] = useState(false);
  const [forzeCreata, setForzeCreata] = useState<Forze | null>(null);

  const opzioni = [nuova, ultimaCreata].filter((s): s is number => s !== null);
  const creata = bersaglio !== null && bersaglio === ultimaCreata;

  useEffect(() => { setBersaglio(nuova); }, [nuova]);

  // per una stagione già creata i cursori sono quelli salvati: «estrai di nuovo» li mantiene
  useEffect(() => {
    if (!creata || bersaglio === null) { setForzeCreata(null); return; }
    chiama<Forze>(`/forze?stagione=${bersaglio}`).then((f) => {
      setForzeCreata(f);
      if (f.deriva?.cursore !== null && f.deriva?.cursore !== undefined) setK(f.deriva.cursore);
      if (f.livello.cursore !== null && f.livello.cursore !== undefined) setKl(f.livello.cursore);
      if (f.deriva?.richiamo) setKr(f.deriva.richiamo.cursore);
    }).catch((e) => setErrore(e.message));
  }, [bersaglio, creata]);

  useEffect(() => {
    if (bersaglio === null) return;
    const t = setTimeout(() => {
      chiama<Anteprima>(`/pannello/anteprima-deriva?stagione=${bersaglio}&cursore=${k}&cursore_livello=${kl}&cursore_richiamo=${kr}`)
        .then((a) => { setAnt(a); setErrore(null); })
        .catch((e) => { setAnt(null); setErrore(e.message); });
    }, 250);
    return () => clearTimeout(t);
  }, [bersaglio, k, kl, kr]);

  const esegui = async () => {
    if (!ant || bersaglio === null) return;
    setLavoro(true);
    try {
      const corpo = creata
        ? { stagione: bersaglio, impronta: ant.impronta }
        : { stagione: bersaglio, cursore: k, cursore_livello: kl, cursore_richiamo: kr, impronta: ant.impronta };
      await chiama(creata ? "/forze/estrai" : "/forze/stagione", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo),
      });
      setConferma(false);
      dopoScrittura(bersaglio);
    } catch (e) {
      setErrore((e as Error).message);
      setConferma(false);
    } finally {
      setLavoro(false);
    }
  };

  if (opzioni.length === 0) {
    return (
      <div className="rounded-2xl bg-slate-900/50 border border-slate-700 p-5 mb-6 text-slate-400 text-sm">
        Nessuna stagione nuova disponibile{stato.sotto_test ? " (stagione sotto test in corso)" : ""}.
      </div>
    );
  }

  const cursore = (label: string, val: number, set: (v: number) => void, spiega: string) => (
    <div>
      <div className="flex items-baseline justify-between">
        <label className="text-sm text-slate-200 font-medium">{label}</label>
        <span className="font-mono text-cyan-300">{val.toFixed(1)}{val === 1 ? " (neutro)" : ""}</span>
      </div>
      <input type="range" min={0} max={stato.deriva.massimo} step={0.1} value={val}
        disabled={creata} onChange={(e) => set(Number(e.target.value))} className="w-full accent-cyan-400" />
      <div className="flex justify-between text-[11px] text-slate-500"><span>0 fermo</span><span>1 come la storia</span><span>3 molto mobile</span></div>
      <div className="text-xs text-slate-400 mt-1">{spiega}</div>
    </div>
  );

  return (
    <div className="rounded-2xl bg-slate-900/50 border border-slate-700 p-5 mb-6">
      <div className="flex items-baseline justify-between flex-wrap gap-3 mb-4">
        <h2 className="text-xl font-semibold text-white">Nuova stagione</h2>
        <div className="flex items-center gap-2 text-sm">
          <span className="text-slate-400">Stagione:</span>
          {opzioni.map((s) => (
            <button key={s} onClick={() => setBersaglio(s)}
              className={"px-3 py-1 rounded-lg border " + (bersaglio === s ? "border-cyan-400 text-cyan-200 bg-cyan-500/10" : "border-slate-600 text-slate-300")}>
              S{s} {s === nuova ? "· da creare" : "· creata"}
            </button>
          ))}
        </div>
      </div>

      <div className="grid md:grid-cols-2 gap-6 mb-5">
        {cursore("Deriva delle forze", k, setK,
          `Quanto possono cambiare le squadre da una stagione all'altra. A ${k.toFixed(1)} la forza di una squadra si muove in media di ±${(k * stato.deriva.sigma_componente * Math.SQRT2).toFixed(3)} (1 = quanto si sono mosse nella storia).`)}
        {cursore("Deriva del livello dei gol", kl, setKl,
          "Quanto può cambiare il numero di gol a partita, con ritorno verso la media storica.")}
        <div>
          <div className="flex items-baseline justify-between">
            <label className="text-sm text-slate-200 font-medium">Richiamo verso il centro</label>
            <span className="font-mono text-cyan-300">{kr.toFixed(2)}{kr === 1 ? " (neutro)" : ""}</span>
          </div>
          <input type="range" min={0} max={1} step={0.05} value={kr}
            disabled={creata} onChange={(e) => setKr(Number(e.target.value))} className="w-full accent-cyan-400" />
          <div className="flex justify-between text-[11px] text-slate-500"><span>0 nessun richiamo</span><span>1 come scelto</span></div>
          <div className="text-xs text-slate-400 mt-1">
            Ogni stagione forza e stile delle squadre tornano un poco verso il centro{ant ? ` (×${ant.richiamo.rho.toFixed(4)})` : ""}:
            il divario resta stabile invece di crescere senza limite.
            {ant && (
              <> Divario dopo 20 stagioni con questi cursori: <span className="font-mono text-cyan-300">{f2(ant.richiamo.dispersione_dopo_20.forza)}</span>
                {" "}(oggi {f2(ant.richiamo.dispersione_dopo_20.forza_oggi)}, senza richiamo {f2(ant.richiamo.dispersione_dopo_20.forza_senza_richiamo)}).</>
            )}
          </div>
        </div>
      </div>
      {creata && forzeCreata && (
        <div className="text-xs text-slate-400 mb-4">
          La S{bersaglio} è già creata (tentativo {forzeCreata.deriva?.estrazione?.tentativo}): «Estrai di nuovo» rifà i dadi
          con gli stessi cursori. Cambiare i cursori di una stagione creata arriverà in una fase successiva.
        </div>
      )}

      {errore && <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 text-rose-200 p-3 mb-4 text-sm">{errore}</div>}

      {ant && (
        <div className="grid md:grid-cols-3 gap-4 mb-5">
          <Riquadro titolo="Gol a partita attesi"
            valore={f2(ant.gol_attesi.questa_estrazione, 2)}
            etichetta="con questa estrazione"
            righe={[
              `mediana sulle estrazioni possibili: ${f2(ant.gol_attesi.mediana, 2)} (95%: ${f2(ant.gol_attesi.intervallo_95[0], 2)}–${f2(ant.gol_attesi.intervallo_95[1], 2)})`,
              `S${bersaglio! - 1} osservata: ${f2(ant.gol_attesi.stagione_prima_osservati, 2)} gol al 90'`,
            ]} />
          <Riquadro titolo="Divario fra le squadre"
            valore={f2(ant.dispersione_forze.questa_estrazione)}
            etichetta="con questa estrazione (dev. std. della forza)"
            righe={[
              `mediana sulle estrazioni possibili: ${f2(ant.dispersione_forze.mediana)} (95%: ${f2(ant.dispersione_forze.intervallo_95[0])}–${f2(ant.dispersione_forze.intervallo_95[1])})`,
              `S${bersaglio! - 1} stimata: ${f2(ant.dispersione_forze.stagione_prima)}`,
            ]} />
          <div className="rounded-xl bg-slate-800/60 border border-slate-700 p-4">
            <div className="text-xs uppercase tracking-wider text-slate-400 mb-2">Chi si muove di più</div>
            {ant.squadre_che_si_muovono_di_piu.map((m) => (
              <div key={m.id} className="flex justify-between text-sm">
                <span className="text-white">{m.nome}</span>
                <span className={"font-mono " + (m.variazione_forza > 0 ? "text-emerald-300" : "text-rose-300")}>{segno(m.variazione_forza)}</span>
              </div>
            ))}
          </div>
        </div>
      )}
      {ant && (
        <div className="text-xs text-slate-500 mb-4">
          Anteprima del tentativo {ant.tentativo}: è esattamente l'estrazione che verrebbe salvata. Gol attesi sul
          calendario della S{ant.calendario_usato}. {ant.nota}
        </div>
      )}

      <button onClick={() => setConferma(true)} disabled={!ant || lavoro}
        className="px-5 py-2.5 rounded-lg bg-cyan-500/20 border border-cyan-500/40 text-cyan-100 font-medium hover:bg-cyan-500/30 disabled:opacity-50">
        {creata ? `Estrai di nuovo la S${bersaglio}…` : `Estrai la S${bersaglio}…`}
      </button>

      {conferma && ant && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-20">
          <div className="rounded-2xl bg-slate-900 border border-slate-600 p-6 max-w-lg w-full mx-4">
            <h3 className="text-lg font-semibold text-white mb-2">
              {creata ? `Estrai di nuovo la stagione ${bersaglio}` : `Crea la stagione ${bersaglio}`}
            </h3>
            <ul className="text-sm text-slate-300 list-disc pl-5 space-y-1 mb-4">
              <li>Si salva il tentativo {ant.tentativo} con deriva {ant.cursore.toFixed(1)} sulle forze, {ant.cursore_livello.toFixed(1)} sul livello e richiamo {ant.cursore_richiamo.toFixed(2)}.</li>
              <li>Gol a partita attesi {f2(ant.gol_attesi.questa_estrazione, 2)}, divario {f2(ant.dispersione_forze.questa_estrazione)}.</li>
              {creata && <li>L'estrazione di prima resta nel registro; le stagioni successive partono dalle forze nuove.</li>}
              {ant.manuali_invariate > 0 && <li>{ant.manuali_invariate} squadre con valori a mano restano come sono.</li>}
              <li>Nessuna partita viene toccata. Se nel frattempo qualcosa è cambiato, la scrittura viene rifiutata.</li>
            </ul>
            <div className="flex justify-end gap-3">
              <button onClick={() => setConferma(false)} className="px-4 py-2 rounded-lg border border-slate-600 text-slate-300">Annulla</button>
              <button onClick={esegui} disabled={lavoro}
                className="px-4 py-2 rounded-lg bg-cyan-500/30 border border-cyan-400 text-cyan-50 font-medium disabled:opacity-50">
                {lavoro ? "Scrittura…" : "Conferma"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function Riquadro({ titolo, valore, etichetta, righe }: {
  titolo: string; valore: string; etichetta: string; righe: string[];
}) {
  return (
    <div className="rounded-xl bg-slate-800/60 border border-slate-700 p-4">
      <div className="text-xs uppercase tracking-wider text-slate-400 mb-1">{titolo}</div>
      <div className="flex items-baseline gap-2">
        <span className="text-3xl font-mono text-cyan-200">{valore}</span>
        <span className="text-xs text-slate-400">{etichetta}</span>
      </div>
      {righe.map((r) => (
        <div key={r} className="text-xs text-slate-400 mt-1">{r}</div>
      ))}
    </div>
  );
}

// ── Punteggi: cursori della distribuzione e frequenze per stagione ────────────

type RigaFreq = {
  riga: string; base: number; cursori: number; differenza: number; banda: [number, number];
  osservata: number; fuori_banda: boolean; evidenzia: boolean;
};
type Frequenze = {
  stagione: number; stagione_calendario: number; calendario: string; forze: string; osservata: string;
  partite: number; partite_90_non_scritto: number; eliminazioni: number; righe: RigaFreq[];
  controllo_gol: { variazione: number; ok: boolean; spiegazione: string }; nota_banda: string;
};
type Impostazioni = { cursori: Cursori; salvate: boolean; impronta: string };
type Cursori = { conteggi: number; scarto: number; eliminazioni: number };

const CURSORI_INFO: { chiave: keyof Cursori; nome: string; spiega: string }[] = [
  { chiave: "conteggi", nome: "Forma dei gol di ogni squadra",
    spiega: "Quanto i gol di una squadra seguono il tuo stile invece di una Poisson: 0-0, goleade, partite da 6 gol e più." },
  { chiave: "scarto", nome: "Preferenza per certi scarti",
    spiega: "La tua preferenza per alcuni margini (le vittorie di due gol, gli 1-0): sposta 2-0, 3-1, 2-1 e pareggi." },
  { chiave: "eliminazioni", nome: "Parità cercate nelle eliminazioni",
    spiega: "Le partite a eliminazione portate in parità per arrivare ai supplementari: muove supplementari e rigori." },
];

function Punteggi({ stagione, stato }: { stagione: number; stato: Stato }) {
  const parametri = new URLSearchParams(window.location.search);
  const iniziali = (k: keyof Cursori) => (parametri.get(k) !== null ? Number(parametri.get(k)) : null);
  const [imp, setImp] = useState<Impostazioni | null>(null);
  const [c, setC] = useState<Cursori | null>(null);
  const [freq, setFreq] = useState<Frequenze | null>(null);
  const [errore, setErrore] = useState<string | null>(null);
  const [conferma, setConferma] = useState(false);
  const [lavoro, setLavoro] = useState(false);
  const [versione, setVersione] = useState(0);

  useEffect(() => {
    chiama<Impostazioni>("/impostazioni/simulatore").then((i) => {
      setImp(i);
      setC((cur) => cur ?? {
        conteggi: iniziali("conteggi") ?? i.cursori.conteggi,
        scarto: iniziali("scarto") ?? i.cursori.scarto,
        eliminazioni: iniziali("eliminazioni") ?? i.cursori.eliminazioni,
      });
    }).catch((e) => setErrore(e.message));
  }, [versione]);

  useEffect(() => {
    if (!c) return;
    const t = setTimeout(() => {
      chiama<Frequenze>(`/pannello/frequenze?stagione=${stagione}&conteggi=${c.conteggi}&scarto=${c.scarto}&eliminazioni=${c.eliminazioni}`)
        .then((f) => { setFreq(f); setErrore(null); })
        .catch((e) => { setFreq(null); setErrore(e.message); });
    }, 250);
    return () => clearTimeout(t);
  }, [stagione, c]);

  const salva = async () => {
    if (!c || !imp) return;
    setLavoro(true);
    try {
      await chiama("/impostazioni/simulatore", {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cursori: c, impronta: imp.impronta }),
      });
      setConferma(false);
      setVersione((v) => v + 1);
    } catch (e) {
      setErrore((e as Error).message);
      setConferma(false);
    } finally {
      setLavoro(false);
    }
  };

  if (!c || !imp) return null;
  const neutro = c.conteggi === 1 && c.scarto === 1 && c.eliminazioni === 1;
  const uguali = imp && c.conteggi === imp.cursori.conteggi && c.scarto === imp.cursori.scarto &&
    c.eliminazioni === imp.cursori.eliminazioni;
  const fmt = (r: RigaFreq, v: number) => (r.riga === "gol a partita" ? v.toFixed(3) : v.toFixed(1));

  return (
    <div className="rounded-2xl bg-slate-900/50 border border-slate-700 p-5 mb-6">
      <div className="flex items-baseline justify-between flex-wrap gap-3 mb-1">
        <h2 className="text-xl font-semibold text-white">Punteggi</h2>
        <div className="text-xs text-slate-400">
          Salvati: conteggi {imp.cursori.conteggi.toFixed(2)} · scarto {imp.cursori.scarto.toFixed(2)} · eliminazioni {imp.cursori.eliminazioni.toFixed(2)}
          {!imp.salvate && " (neutri, mai cambiati)"}
        </div>
      </div>
      <p className="text-xs text-slate-400 mb-4">
        Cursori da 0 a 1: 1 è il tuo stile come stimato, 0 lo spegne. Nessuno dei tre cambia quanti gol si segnano:
        la riga dei gol a partita deve restare ferma.
      </p>

      <div className="grid md:grid-cols-3 gap-5 mb-4">
        {CURSORI_INFO.map((info) => (
          <div key={info.chiave}>
            <div className="flex items-baseline justify-between">
              <label className="text-sm text-slate-200 font-medium">{info.nome}</label>
              <span className="font-mono text-cyan-300">{c[info.chiave].toFixed(2)}{c[info.chiave] === 1 ? " (neutro)" : ""}</span>
            </div>
            <input type="range" min={0} max={1} step={0.05} value={c[info.chiave]}
              onChange={(e) => setC({ ...c, [info.chiave]: Number(e.target.value) })} className="w-full accent-cyan-400" />
            <div className="flex justify-between text-[11px] text-slate-500"><span>0 spento</span><span>1 come stimato</span></div>
            <div className="text-xs text-slate-400 mt-1">{info.spiega}</div>
          </div>
        ))}
      </div>

      {errore && <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 text-rose-200 p-3 mb-4 text-sm">{errore}</div>}

      {freq && (
        <>
          <div className="text-xs text-slate-400 mb-2">
            Calendario {freq.calendario} ({freq.partite} partite, {freq.eliminazioni} a eliminazione) · forze {freq.forze} ·
            colonna osservata: {freq.osservata}
            {freq.stagione_calendario !== freq.stagione && `, l'ultima completa e visibile`}
            {stato.sotto_test && ` · S${stato.sotto_test.stagione} sotto test: nessuna sua previsione`}
          </div>
          {!freq.controllo_gol.ok && (
            <div className="rounded-xl border border-rose-500/60 bg-rose-500/15 text-rose-100 p-3 mb-3 text-sm">
              ⚠ La riga dei gol a partita si è mossa di {freq.controllo_gol.variazione.toFixed(4)}: non dovrebbe. {freq.controllo_gol.spiegazione}
            </div>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-slate-400 text-xs uppercase tracking-wider border-b border-slate-700">
                <tr>
                  <th className="py-2 px-3 text-left">Per stagione</th>
                  <th className="py-2 px-3 text-right">Modello base</th>
                  <th className="py-2 px-3 text-right">Con i cursori</th>
                  <th className="py-2 px-3 text-right">Differenza</th>
                  <th className="py-2 px-3 text-right">± dal caso</th>
                  <th className="py-2 px-3 text-right">{freq.osservata} osservata</th>
                </tr>
              </thead>
              <tbody>
                {freq.righe.map((r) => (
                  <tr key={r.riga} className={"border-b border-slate-800 " + (r.evidenzia ? "bg-cyan-500/10" : "")}>
                    <td className={"py-1.5 px-3 " + (r.evidenzia ? "text-cyan-200 font-semibold" : "text-white")}>{r.riga}</td>
                    <td className="py-1.5 px-3 text-right font-mono text-slate-300">{fmt(r, r.base)}</td>
                    <td className="py-1.5 px-3 text-right font-mono text-cyan-200">{fmt(r, r.cursori)}</td>
                    <td className={"py-1.5 px-3 text-right font-mono " + (r.evidenzia ? (r.differenza > 0 ? "text-emerald-300" : "text-rose-300") : "text-slate-500")}>
                      {conSegno(r.differenza, r.riga === "gol a partita" ? 3 : 1)}
                    </td>
                    <td className="py-1.5 px-3 text-right font-mono text-slate-500">{fmt(r, r.banda[0])}–{fmt(r, r.banda[1])}</td>
                    <td className={"py-1.5 px-3 text-right font-mono " + (r.fuori_banda ? "text-amber-300 font-semibold" : "text-slate-300")}>
                      {fmt(r, r.osservata)}{r.fuori_banda ? " ●" : ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="text-xs text-slate-500 mt-2 space-y-1">
            <div>Righe evidenziate: con questi cursori cambiano di più di 1 partita a stagione rispetto al modello base.</div>
            <div>± dal caso: {freq.nota_banda} ● = osservata fuori dalla banda.</div>
            <div>
              Tutto calcolato analiticamente (nessuna simulazione). Punteggi al 90' senza distinguere casa e trasferta;
              «oltre 5 gol» = 6 o più, «oltre 7 gol» = 8 o più.
              {freq.partite_90_non_scritto > 0 && ` ${freq.partite_90_non_scritto} partite ai rigori senza il 90' scritto contano con la probabilità dei punteggi compatibili.`}
            </div>
          </div>
        </>
      )}

      <div className="flex gap-3 mt-4">
        <button onClick={() => setC({ conteggi: 1, scarto: 1, eliminazioni: 1 })} disabled={neutro}
          className="px-4 py-2 rounded-lg border border-slate-600 text-slate-200 hover:bg-white/5 disabled:opacity-40">
          Ripristina neutro
        </button>
        <button onClick={() => setConferma(true)} disabled={!!uguali || lavoro}
          className="px-5 py-2 rounded-lg bg-cyan-500/20 border border-cyan-500/40 text-cyan-100 font-medium hover:bg-cyan-500/30 disabled:opacity-40">
          Salva questi cursori…
        </button>
      </div>

      {conferma && freq && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-20">
          <div className="rounded-2xl bg-slate-900 border border-slate-600 p-6 max-w-lg w-full mx-4">
            <h3 className="text-lg font-semibold text-white mb-2">Salva i cursori dei punteggi</h3>
            <ul className="text-sm text-slate-300 list-disc pl-5 space-y-1 mb-4">
              {CURSORI_INFO.map((i) => (
                <li key={i.chiave}>{i.nome}: {imp.cursori[i.chiave].toFixed(2)} → {c[i.chiave].toFixed(2)}</li>
              ))}
              <li>
                Le simulazioni da qui in poi useranno questi valori. Cambia di più:{" "}
                {freq.righe.filter((r) => r.evidenzia).map((r) => `${r.riga} ${r.differenza > 0 ? "+" : ""}${r.differenza.toFixed(1)}`).join(", ") || "niente oltre 1 partita"}.
              </li>
              <li>Nessuna partita viene toccata. Se nel frattempo le impostazioni sono cambiate, la scrittura viene rifiutata.</li>
            </ul>
            <div className="flex justify-end gap-3">
              <button onClick={() => setConferma(false)} className="px-4 py-2 rounded-lg border border-slate-600 text-slate-300">Annulla</button>
              <button onClick={salva} disabled={lavoro}
                className="px-4 py-2 rounded-lg bg-cyan-500/30 border border-cyan-400 text-cyan-50 font-medium disabled:opacity-50">
                {lavoro ? "Scrittura…" : "Conferma"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// Differenza con segno, senza «−0.000» per i residui numerici.
function conSegno(v: number, cifre: number): string {
  const t = Math.abs(v) < 0.5 * 10 ** -cifre ? 0 : v;
  return (t > 0 ? "+" : t < 0 ? "" : "±") + t.toFixed(cifre);
}

// ── Storico (fase 4): livello dei gol, forze, supplementari ───────────────────

function AvvisoCieco({ titolo, stato }: { titolo: string; stato: Stato }) {
  return (
    <div className="rounded-2xl border-2 border-amber-500/50 bg-amber-500/10 p-5 mb-6">
      <h2 className="text-xl font-semibold text-amber-200">🙈 {titolo}: nascosto (autore in cieco)</h2>
      <p className="text-amber-100/80 text-sm mt-1">
        La stagione {stato.sotto_test?.stagione} è sotto test con l'autore in cieco: questa sezione mostra lo stile dei
        punteggi (osservati contro attesi) e resta nascosta per tutte le stagioni finché la valutazione non è fatta.
      </p>
    </div>
  );
}

function StoricoPannello({ versione, stato }: { versione: number; stato: Stato | null }) {
  const [dati, setDati] = useState<Storico | null>(null);
  const [errore, setErrore] = useState<string | null>(null);
  const cieco = !!stato?.sotto_test?.autore_cieco;

  useEffect(() => {
    setDati(null);
    if (!stato || cieco) return;
    chiama<Storico>("/pannello/storico")
      .then((d) => { setDati(d); setErrore(null); })
      .catch((e) => setErrore(e.message));
  }, [versione, stato, cieco]);

  if (stato && cieco) return <AvvisoCieco titolo="Storico" stato={stato} />;
  return (
    <div className="mb-6">
      <div className="flex items-baseline justify-between flex-wrap gap-2 mb-3">
        <h2 className="text-2xl font-semibold text-white">Storico</h2>
        {dati && <div className="text-xs text-slate-400">stima {dati.stima.id} · stagioni S{dati.stagioni[0]}–S{dati.stagioni[dati.stagioni.length - 1]}</div>}
      </div>
      {errore && <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 text-rose-200 p-3 mb-4 text-sm">{errore}</div>}
      {!dati && !errore && <div className="text-slate-400 text-sm mb-4">Caricamento dello storico…</div>}
      {dati && (
        <>
          <div className="rounded-xl border border-slate-700 bg-slate-900/40 p-4 mb-4 text-sm text-slate-300 space-y-1">
            <div>
              <span className="text-slate-400">Stagioni mostrate:</span> solo quelle visibili, S{dati.stagioni[0]}–S{dati.stagioni[dati.stagioni.length - 1]}.
              {dati.esclusa_da !== null
                ? <> La stagione {dati.esclusa_da} è sotto test: lei e le successive sono escluse dai grafici dello storico, nei dati e negli attesi.</>
                : <> Nessuna stagione sotto test.</>}
            </div>
            <div><span className="text-slate-400">Attesi:</span> stima corrente (stima {dati.stima.id}), in campione. {dati.nota}</div>
          </div>
          <GraficoLivello righe={dati.livello} notaIntervallo={dati.nota_intervallo_livello} />
          <GraficoSupplementari righe={dati.supplementari} />
        </>
      )}
    </div>
  );
}

type Serie = { nome: string; colore: string; tratteggio?: string; punti: { x: number; y: number }[]; pallini?: boolean };

function AssiStagioni({ xs, lo, hi, passo, W, H, ml, mr, mt, mb, fmt, children }: {
  xs: number[]; lo: number; hi: number; passo: number; W: number; H: number;
  ml: number; mr: number; mt: number; mb: number; fmt: (v: number) => string; children: ReactNode;
}) {
  const X = (s: number) => ml + ((s - xs[0]) / Math.max(1, xs[xs.length - 1] - xs[0])) * (W - ml - mr);
  const Y = (v: number) => mt + (1 - (v - lo) / (hi - lo)) * (H - mt - mb);
  const tick: number[] = [];
  for (let v = lo; v <= hi + 1e-9; v += passo) tick.push(v);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto">
      {tick.map((v) => (
        <g key={v}>
          <line x1={ml} x2={W - mr} y1={Y(v)} y2={Y(v)} stroke="#1e293b" strokeWidth={1} />
          <text x={ml - 8} y={Y(v) + 4} textAnchor="end" fontSize={11} fill="#94a3b8">{fmt(v)}</text>
        </g>
      ))}
      {xs.map((s) => (
        <text key={s} x={X(s)} y={H - 12} textAnchor="middle" fontSize={11} fill="#94a3b8">S{s}</text>
      ))}
      {children}
    </svg>
  );
}

function Legenda({ voci }: { voci: { nome: string; colore: string; tratteggio?: string; area?: boolean; barra?: boolean }[] }) {
  return (
    <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-300 mb-1">
      {voci.map((v) => (
        <span key={v.nome} className="flex items-center gap-1.5">
          <svg width="22" height="10">
            {v.area || v.barra
              ? <rect x="2" y="1" width="18" height="8" fill={v.colore} fillOpacity={v.area ? 0.25 : 0.7} />
              : <line x1="1" x2="21" y1="5" y2="5" stroke={v.colore} strokeWidth={2.5} strokeDasharray={v.tratteggio} />}
          </svg>
          {v.nome}
        </span>
      ))}
    </div>
  );
}

function scala(valori: number[], passo: number): [number, number] {
  const lo = Math.floor(Math.min(...valori) / passo) * passo, hi = Math.ceil(Math.max(...valori) / passo) * passo;
  return hi > lo ? [lo, hi] : [lo - passo, hi + passo];
}

function GraficoLivello({ righe, notaIntervallo }: { righe: Storico["livello"]; notaIntervallo: string }) {
  const W = 1000, H = 300, ml = 50, mr = 20, mt = 16, mb = 36;
  const xs = righe.map((r) => r.stagione);
  const passo = 0.25;
  const [lo, hi] = scala(righe.flatMap((r) => [r.gol_osservati, r.gol_attesi_calendario, ...r.gol_indice_95]), passo);
  const X = (s: number) => ml + ((s - xs[0]) / Math.max(1, xs[xs.length - 1] - xs[0])) * (W - ml - mr);
  const Y = (v: number) => mt + (1 - (v - lo) / (hi - lo)) * (H - mt - mb);
  const linea = (pts: { x: number; y: number }[]) => pts.map((p, i) => `${i ? "L" : "M"}${X(p.x).toFixed(1)},${Y(p.y).toFixed(1)}`).join("");
  const serie: Serie[] = [
    { nome: "gol a forze medie (livello μ)", colore: "#a78bfa", tratteggio: "6 4", punti: righe.map((r) => ({ x: r.stagione, y: r.gol_indice })) },
    { nome: "attesi sul calendario", colore: "#22d3ee", punti: righe.map((r) => ({ x: r.stagione, y: r.gol_attesi_calendario })) },
    { nome: "osservati", colore: "#f8fafc", punti: righe.map((r) => ({ x: r.stagione, y: r.gol_osservati })), pallini: true },
  ];
  const banda = righe.map((r) => `${X(r.stagione)},${Y(r.gol_indice_95[1])}`).join(" L") + " L" +
    righe.slice().reverse().map((r) => `${X(r.stagione)},${Y(r.gol_indice_95[0])}`).join(" L");
  return (
    <div className="rounded-2xl bg-slate-900/50 border border-slate-700 p-5 mb-6">
      <h3 className="text-xl font-semibold text-white mb-2">Livello dei gol per stagione</h3>
      <Legenda voci={[
        { nome: "osservati al 90'", colore: "#f8fafc" },
        { nome: "attesi sul calendario (in campione)", colore: "#22d3ee" },
        { nome: "gol a forze medie, in casa (livello μ)", colore: "#a78bfa", tratteggio: "6 4" },
        { nome: `${notaIntervallo} (μ ± 1,96 SE)`, colore: "#a78bfa", area: true },
      ]} />
      <AssiStagioni xs={xs} lo={lo} hi={hi} passo={passo} W={W} H={H} ml={ml} mr={mr} mt={mt} mb={mb} fmt={(v) => v.toFixed(2)}>
        <path d={"M" + banda + "Z"} fill="#a78bfa" fillOpacity={0.15} stroke="none" />
        {serie.map((s) => (
          <g key={s.nome}>
            <path d={linea(s.punti)} fill="none" stroke={s.colore} strokeWidth={s.pallini ? 1.5 : 2.5} strokeDasharray={s.tratteggio}
              strokeOpacity={s.pallini ? 0.6 : 1} />
            {s.pallini && s.punti.map((p) => <circle key={p.x} cx={X(p.x)} cy={Y(p.y)} r={4} fill={s.colore} />)}
          </g>
        ))}
      </AssiStagioni>
      <div className="text-xs text-slate-500 mt-1">
        Gol a partita al 90' (partite con il 90' noto). Gli attesi sul calendario usano le forze stimate di ogni partita;
        i gol a forze medie misurano il livello della lega (μ) al netto del calendario. La banda è μ ± 1,96 errori standard trasformato in gol con la stessa funzione: {notaIntervallo}.
      </div>
    </div>
  );
}

function GraficoSupplementari({ righe }: { righe: Storico["supplementari"] }) {
  const W = 1000, H = 300, ml = 50, mr = 20, mt = 16, mb = 36;
  const xs = righe.map((r) => r.stagione);
  const massimo = Math.max(...righe.flatMap((r) => [r.osservati, r.attesi_con_eta, r.attesi_eta_zero]));
  const passo = massimo > 40 ? 10 : 5;
  const hi = Math.ceil(massimo / passo) * passo || passo, lo = 0;
  const X = (s: number) => ml + ((s - xs[0]) / Math.max(1, xs[xs.length - 1] - xs[0])) * (W - ml - mr);
  const Y = (v: number) => mt + (1 - (v - lo) / (hi - lo)) * (H - mt - mb);
  const linea = (f: (r: Storico["supplementari"][number]) => number) =>
    righe.map((r, i) => `${i ? "L" : "M"}${X(r.stagione).toFixed(1)},${Y(f(r)).toFixed(1)}`).join("");
  const larg = Math.min(36, ((W - ml - mr) / Math.max(1, xs.length)) * 0.55);
  return (
    <div className="rounded-2xl bg-slate-900/50 border border-slate-700 p-5 mb-6">
      <h3 className="text-xl font-semibold text-white mb-2">Supplementari per stagione</h3>
      <Legenda voci={[
        { nome: "osservati", colore: "#94a3b8", barra: true },
        { nome: "attesi con η (in campione)", colore: "#22d3ee" },
        { nome: "attesi senza η (η = 0)", colore: "#fbbf24", tratteggio: "6 4" },
      ]} />
      <AssiStagioni xs={xs} lo={lo} hi={hi} passo={passo} W={W} H={H} ml={ml} mr={mr} mt={mt} mb={mb} fmt={(v) => v.toFixed(0)}>
        {righe.map((r) => (
          <g key={r.stagione}>
            <rect x={X(r.stagione) - larg / 2} y={Y(r.osservati)} width={larg} height={Y(0) - Y(r.osservati)}
              fill="#94a3b8" fillOpacity={0.55} rx={3} />
            <title>{`S${r.stagione}: osservati ${r.osservati}, attesi con η ${r.attesi_con_eta.toFixed(1)}, senza η ${r.attesi_eta_zero.toFixed(1)} (${r.partite} partite che possono andare ai supplementari)`}</title>
          </g>
        ))}
        <path d={linea((r) => r.attesi_eta_zero)} fill="none" stroke="#fbbf24" strokeWidth={2.5} strokeDasharray="6 4" />
        <path d={linea((r) => r.attesi_con_eta)} fill="none" stroke="#22d3ee" strokeWidth={2.5} />
        {righe.map((r) => <circle key={r.stagione} cx={X(r.stagione)} cy={Y(r.attesi_con_eta)} r={3} fill="#22d3ee" />)}
      </AssiStagioni>
      <div className="text-xs text-slate-500 mt-1">
        Partite a eliminazione che possono andare ai supplementari (gara secca o ritorno). η è il termine sulle celle
        che mandano ai supplementari (x − y = d), le parità cercate nelle eliminazioni; senza η: stessa stima con η = 0,
        a medie invariate.
      </div>
    </div>
  );
}
