import { useEffect, useState, type ReactNode } from "react";
import { comp, et, testo } from "../nomi";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:3004/api";

type Partita = {
  stagione: number; competizione: string; giornata: string;
  casa: string; trasferta: string; risultato: string; scarto: number; gol: number;
};
type Dati = {
  stagioni: number[];
  esclusa_dalla_stagione: number | null;
  record: { scarto_piu_largo: Partita[]; piu_gol: Partita[]; scarto_per_competizione: Partita[]; partite_contate: number };
  dinastie: {
    titoli_consecutivi: { competizione: string; squadra: string; dal: number; al: number; titoli: number }[];
    triplete: { stagione: number; squadra: string }[];
  };
  finali: {
    per_squadra: { squadra: string; giocate: number; vinte: number; perse: number }[];
    ripetute: { squadre: string[]; finali: { stagione: number; competizione: string; vincitrice: string }[] }[];
  };
  rivalita: { squadra_a: string; squadra_b: string; partite: number; vinte_a: number; pari: number; vinte_b: number; gol_a: number; gol_b: number }[];
  ranking: {
    salti_in_su: Salto[]; salti_in_giu: Salto[];
    podio: { squadra: string; primo: number; secondo: number; terzo: number; totale: number }[];
  };
  serie_league: { vittorie_di_fila: Serie[]; imbattibilita: Serie[] };
};
type Salto = { squadra: string; da_stagione: number; a_stagione: number; da: number; a: number; salto: number };
type Serie = { squadra: string; stagione: number; partite: number };

/** Nome mostrato di una competizione (chiavi tecniche del backend). */
const NOME_COMP: Record<string, string> = {
  "galactic league": comp("Galactic League"),
  "galactic cup": comp("Galactic Cup"),
  "Kings League": et("Galactic Kings League"),
  "galactic champions cup": comp("Galactic Champions Cup"),
  "intergalactic supercup": comp("Intergalactic SuperCup"),
  "galactic silver cup": comp("Galactic Silver Cup"),
  cup: testo("Cup of 8 / 10"),
};
const nomeComp = (k: string) => NOME_COMP[k] ?? testo(k);

function Sezione({ titolo, sotto, children }: { titolo: string; sotto?: string; children: ReactNode }) {
  return (
    <section className="bg-slate-900/60 border border-slate-700 rounded-2xl p-5">
      <h3 className="text-lg font-bold text-cyan-300">{titolo}</h3>
      {sotto && <p className="text-xs text-slate-400 mt-1">{sotto}</p>}
      <div className="mt-4 space-y-4">{children}</div>
    </section>
  );
}

function Tabella({ titolo, intestazioni, righe, vuota }: {
  titolo?: string; intestazioni: string[]; righe: ReactNode[][]; vuota?: string;
}) {
  return (
    <div>
      {titolo && <h4 className="text-sm font-semibold text-slate-200 mb-2">{titolo}</h4>}
      {righe.length === 0 ? (
        <p className="text-sm text-slate-400 italic">{vuota ?? "Ancora nessuno."}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wider text-slate-400 border-b border-slate-700">
                {intestazioni.map((h) => <th key={h} className="py-2 pr-3 font-medium">{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {righe.map((r, i) => (
                <tr key={i} className="border-b border-slate-800 last:border-0">
                  {r.map((c, j) => <td key={j} className="py-1.5 pr-3 text-slate-200">{c}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const S = (s: number) => `S${s}`;

const righePartite = (ps: Partita[], mostraComp = true) =>
  ps.map((p) => [
    S(p.stagione),
    ...(mostraComp ? [nomeComp(p.competizione)] : []),
    <span className="text-slate-400">{testo(p.giornata)}</span>,
    <span>{p.casa} <b className="text-white">{p.risultato}</b> {p.trasferta}</span>,
  ]);

export default function Curiosita() {
  const [dati, setDati] = useState<Dati | null>(null);
  const [errore, setErrore] = useState<string | null>(null);

  useEffect(() => {
    fetch(`${API_URL}/curiosita`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setDati)
      .catch((e) => setErrore(String(e.message ?? e)));
  }, []);

  if (errore) return <p className="text-rose-300">Errore nel caricamento: {errore}</p>;
  if (!dati) return <p className="text-slate-400">Caricamento dei record…</p>;

  const { record, dinastie, finali, rivalita, ranking, serie_league } = dati;
  const ultima = dati.stagioni[dati.stagioni.length - 1];

  return (
    <div className="space-y-6">
      <header>
        <h2 className="text-3xl font-bold">Record e curiosità</h2>
        <p className="text-sm text-slate-400 mt-1">
          {dati.stagioni.length ? `Stagioni ${S(dati.stagioni[0])}–${S(ultima)}, ${record.partite_contate} partite.` : "Nessuna stagione."}
          {dati.esclusa_dalla_stagione !== null &&
            ` La stagione ${dati.esclusa_dalla_stagione} è sotto test: non compare finché non è valutata.`}
          {" "}Il risultato è quello finale (dopo gli eventuali supplementari).
        </p>
      </header>

      <div className="grid lg:grid-cols-2 gap-6">
        <Sezione titolo="Vittorie più larghe">
          <Tabella intestazioni={["Stagione", "Competizione", "Fase", "Partita"]} righe={righePartite(record.scarto_piu_largo)} />
        </Sezione>
        <Sezione titolo="Partite con più gol">
          <Tabella intestazioni={["Stagione", "Competizione", "Fase", "Partita"]} righe={righePartite(record.piu_gol)} />
        </Sezione>
      </div>

      <Sezione titolo="La vittoria più larga di ogni competizione">
        <Tabella
          intestazioni={["Competizione", "Stagione", "Fase", "Partita"]}
          righe={record.scarto_per_competizione.map((p) => [nomeComp(p.competizione), ...righePartite([p], false)[0]])}
        />
      </Sezione>

      <div className="grid lg:grid-cols-2 gap-6">
        <Sezione titolo="Dinastie" sotto="Stessa competizione vinta in stagioni consecutive.">
          <Tabella
            intestazioni={["Squadra", "Competizione", "Titoli di fila", "Stagioni"]}
            righe={dinastie.titoli_consecutivi.map((d) => [d.squadra, nomeComp(d.competizione), d.titoli, `${S(d.dal)}–${S(d.al)}`])}
          />
          <Tabella
            titolo={`Triplete (${nomeComp("galactic league")}, ${nomeComp("galactic cup")} e ${nomeComp("galactic champions cup")} nella stessa stagione)`}
            intestazioni={["Squadra", "Stagione"]}
            righe={dinastie.triplete.map((t) => [t.squadra, S(t.stagione)])}
            vuota="Ancora nessuna squadra ci è riuscita."
          />
        </Sezione>

        <Sezione titolo="Finali" sotto="Tutte le finali di tutte le competizioni.">
          <Tabella
            intestazioni={["Squadra", "Giocate", "Vinte", "Perse"]}
            righe={finali.per_squadra.slice(0, 10).map((f) => [f.squadra, f.giocate, f.vinte, f.perse])}
          />
        </Sezione>
      </div>

      <Sezione titolo="Finali ripetute" sotto="Coppie di squadre che si sono giocate più di una finale.">
        <Tabella
          intestazioni={["Squadre", "Finali", "Dettaglio"]}
          righe={finali.ripetute.slice(0, 10).map((r) => [
            `${r.squadre[0]} – ${r.squadre[1]}`,
            r.finali.length,
            <span className="text-slate-400">
              {r.finali.map((f) => `${S(f.stagione)} ${nomeComp(f.competizione)}: ${f.vincitrice}`).join(" · ")}
            </span>,
          ])}
        />
      </Sezione>

      <Sezione titolo="Rivalità" sotto="Le coppie che si sono affrontate più spesso, in tutte le competizioni.">
        <Tabella
          intestazioni={["Sfida", "Partite", "Bilancio", "Gol"]}
          righe={rivalita.map((r) => [
            `${r.squadra_a} – ${r.squadra_b}`,
            r.partite,
            `${r.vinte_a} – ${r.pari} – ${r.vinte_b}`,
            `${r.gol_a} – ${r.gol_b}`,
          ])}
        />
      </Sezione>

      <div className="grid lg:grid-cols-2 gap-6">
        <Sezione titolo="Ranking: le scalate" sotto="Posizioni guadagnate da una stagione alla successiva.">
          <Tabella
            intestazioni={["Squadra", "Stagioni", "Posizione", "Salto"]}
            righe={ranking.salti_in_su.map((x) => [x.squadra, `${S(x.da_stagione)} → ${S(x.a_stagione)}`, `${x.da}ª → ${x.a}ª`, `+${x.salto}`])}
          />
        </Sezione>
        <Sezione titolo="Ranking: le cadute" sotto="Posizioni perse da una stagione alla successiva.">
          <Tabella
            intestazioni={["Squadra", "Stagioni", "Posizione", "Salto"]}
            righe={ranking.salti_in_giu.map((x) => [x.squadra, `${S(x.da_stagione)} → ${S(x.a_stagione)}`, `${x.da}ª → ${x.a}ª`, `${x.salto}`])}
          />
        </Sezione>
      </div>

      <Sezione titolo="Podio del ranking stagionale" sotto="Quante volte prima, seconda e terza.">
        <Tabella
          intestazioni={["Squadra", "1ª", "2ª", "3ª", "Totale"]}
          righe={ranking.podio.slice(0, 12).map((p) => [p.squadra, p.primo, p.secondo, p.terzo, p.totale])}
        />
      </Sezione>

      <div className="grid lg:grid-cols-2 gap-6">
        <Sezione titolo={`Serie in ${nomeComp("galactic league")}: vittorie di fila`} sotto="Dentro la stessa stagione.">
          <Tabella
            intestazioni={["Squadra", "Stagione", "Vittorie di fila"]}
            righe={serie_league.vittorie_di_fila.map((x) => [x.squadra, S(x.stagione), x.partite])}
          />
        </Sezione>
        <Sezione titolo={`Serie in ${nomeComp("galactic league")}: imbattibilità`} sotto="Partite senza sconfitte, dentro la stessa stagione.">
          <Tabella
            intestazioni={["Squadra", "Stagione", "Partite senza sconfitte"]}
            righe={serie_league.imbattibilita.map((x) => [x.squadra, S(x.stagione), x.partite])}
          />
        </Sezione>
      </div>
    </div>
  );
}
