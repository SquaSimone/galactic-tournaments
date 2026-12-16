import { useEffect, useState, type ReactNode } from "react";
import { comp, et, testo } from "../nomi";
import { Medaglia, NASTRO_COMPETIZIONE, NOME_LIVELLO, type Famiglia, type Livello } from "../components/Medaglia";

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
  serie_tutte: { vittorie_di_fila: SerieLunga[]; imbattibilita: SerieLunga[] };
  stagioni_senza_calendario: number[];
};
type Punto = { stagione: number; turno: number; competizione: string; giornata: string };
type SerieLunga = { squadra: string; partite: number; dal: Punto; al: Punto; aperta: boolean };

const cellaPunto = (p: Punto) => (
  <span>
    <b className="text-white">S{p.stagione}</b> <span className="text-slate-500">· turno {p.turno}</span>
    <span className="block text-xs text-slate-400">{nomeComp(p.competizione)} – {testo(p.giornata)}</span>
  </span>
);

const righeSerie = (xs: SerieLunga[]) =>
  xs.map((x) => [
    x.squadra,
    <span>{x.partite}{x.aperta && <span className="ml-2 text-xs text-emerald-300">ancora aperta</span>}</span>,
    cellaPunto(x.dal),
    cellaPunto(x.al),
  ]);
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

const SIGLA_COMP: Record<string, string> = {
  "galactic league": et("GL"),
  "galactic cup": et("GC"),
  "Kings League": et("GKL"),
  "galactic champions cup": et("GCC"),
  "intergalactic supercup": et("ISC"),
  "galactic silver cup": et("SIL"),
  cup: et("C8/10"),
};

// ── Onorificenze ─────────────────────────────────────────────────────────────

type Evento = {
  stagione: number; squadra: string; famiglia: Famiglia; livello: Livello; prima_assoluta: boolean;
  dettaglio: {
    coppe?: string[]; percentuale?: number; volte?: number; competizione?: string; titoli?: number;
    stagioni_di_fila?: number; dal?: number;
    vinte?: number; pari?: number; campione?: boolean; da?: number; a?: number; qualificazioni?: number;
    partite?: number; soglia?: number; aperta?: boolean;
    inizio?: { stagione: number; turno: number }; fine?: { stagione: number; turno: number };
  };
};
type Bacheca = {
  squadra: string;
  conteggi: Partial<Record<Famiglia, Record<Livello, number>>>;
  prime: Partial<Record<Famiglia, Record<Livello, number>>>;
  specialista: Record<string, Record<Livello, [number, number]>>;
  prime_assolute: number; totale: number;
};
type Onori = {
  eventi: Evento[];
  bacheca: Bacheca[];
  soglie: {
    ranking: number[]; collezione: number[]; specialista: number[]; podio: number[];
    scalata: number[]; qualificazione: number[]; serie_vittorie: number[]; serie_imbattibilita: number[];
  };
  specialista_competizioni: string[];
};

const FAMIGLIE: Famiglia[] = [
  "stagione", "ranking", "podio", "imbattibile", "scalata", "collezione", "specialista", "qualificazione",
  "serie_vittorie", "serie_imbattibilita",
];
/** Colonne della bacheca: le due serie stanno insieme (la forma le distingue). */
const COLONNE: { titolo: string; famiglie: Famiglia[] }[] = [
  ...FAMIGLIE.filter((f) => !f.startsWith("serie_")).map((f) => ({ titolo: "", famiglie: [f] })),
  { titolo: "Serie", famiglie: ["serie_vittorie", "serie_imbattibilita"] },
];
const LIVELLI: Livello[] = ["bronzo", "argento", "oro", "diamante"];
const NOME_FAMIGLIA: Record<Famiglia, string> = {
  stagione: "Stagione da record",
  ranking: "Ranking",
  collezione: "Collezione",
  specialista: "Specialista",
  podio: "Sempre sul podio",
  imbattibile: "Imbattibile",
  scalata: "Scalata",
  qualificazione: "Qualificazioni alla Cup",
  serie_vittorie: "Vittorie di fila",
  serie_imbattibilita: "Serie senza sconfitte",
};
const titoloColonna = (c: { titolo: string; famiglie: Famiglia[] }) => c.titolo || NOME_FAMIGLIA[c.famiglie[0]];

function regole(f: Famiglia, s: Onori["soglie"]): string[] {
  const p = "delle 4 principali";
  if (f === "stagione")
    return [`almeno 2 ${p}`, `almeno 3 coppe, di cui 2 ${p}`, `almeno 4 coppe, di cui 3 ${p}`, "tutte e 6 le coppe"];
  if (f === "ranking") return s.ranking.map((x) => `almeno il ${x}% nel ranking`);
  if (f === "podio") return s.podio.map((x) => `${x} stagioni di fila fra le prime 3 del ranking`);
  if (f === "imbattibile") {
    const l = nomeComp("galactic league");
    return [
      `nessuna sconfitta in tutta la ${l} (Play Off compreso), arrivando almeno agli ottavi`,
      `imbattuta e campione della ${l}`,
      "imbattuta e campione, con tutte le giornate vinte",
      `campione vincendo tutte le partite della ${l}`,
    ];
  }
  if (f === "scalata") return s.scalata.map((x) => `+${x} posizioni nel ranking rispetto alla stagione prima`);
  if (f === "qualificazione") return s.qualificazione.map((x) => `${x} partecipazioni alla ${nomeComp("cup")}`);
  if (f === "collezione") return s.collezione.map((x) => (x === 1 ? "ognuna delle 6 coppe almeno una volta" : `ognuna delle 6 coppe almeno ${x} volte`));
  if (f === "serie_vittorie") return s.serie_vittorie.map((x) => `${x} vittorie di fila, in tutte le competizioni`);
  if (f === "serie_imbattibilita") return s.serie_imbattibilita.map((x) => `${x} partite di fila senza sconfitte`);
  return s.specialista.map((x) => `${x} titoli nella stessa competizione`);
}

function descrizione(e: Evento): string {
  const d = e.dettaglio;
  if (e.famiglia === "stagione") return `Vince ${(d.coppe ?? []).map(nomeComp).join(", ")}`;
  if (e.famiglia === "ranking") return `${d.percentuale}% nel ranking stagionale`;
  if (e.famiglia === "podio") return `${d.stagioni_di_fila} stagioni di fila sul podio del ranking (${S(d.dal ?? 0)}–${S(e.stagione)})`;
  if (e.famiglia === "imbattibile")
    return `${nomeComp("galactic league")} senza sconfitte: ${d.vinte} vittorie e ${d.pari} pareggi${d.campione ? ", campione" : ""}`;
  if (e.famiglia === "scalata") return `Dal ${d.da}° al ${d.a}° posto del ranking (+${(d.da ?? 0) - (d.a ?? 0)})`;
  if (e.famiglia === "qualificazione") return `${d.qualificazioni}ª partecipazione alla ${nomeComp("cup")}`;
  if (e.famiglia === "collezione") return d.volte === 1 ? "Ha vinto tutte e 6 le coppe" : `Tutte e 6 le coppe almeno ${d.volte} volte`;
  if (e.famiglia === "serie_vittorie" || e.famiglia === "serie_imbattibilita") {
    const cosa = e.famiglia === "serie_vittorie" ? "vittorie di fila" : "partite senza sconfitte";
    const da = d.inizio, a = d.fine;
    const periodo = da && a ? (da.stagione === a.stagione ? S(da.stagione) : `${S(da.stagione)}–${S(a.stagione)}`) : "";
    return `${d.partite} ${cosa} (${periodo}${d.aperta ? ", ancora aperta" : ""})`;
  }
  return `${d.titoli} titoli in ${nomeComp(d.competizione ?? "")}`;
}

const titoloMedaglia = (e: Evento) =>
  `${NOME_FAMIGLIA[e.famiglia]} – ${NOME_LIVELLO[e.livello]}${e.prima_assoluta ? " (prima assoluta)" : ""}`;

/** Le medaglie di un livello in bacheca: prima le prime assolute (con il cerchio), poi le altre. */
function pezzi(f: Famiglia, lv: Livello, tot: number, prime: number, nome: string, chiave: string,
  extra: { sigla?: string; nastro?: string } = {}) {
  return [
    prime > 0 && (
      <span key={`${chiave}p`} className="flex items-center text-xs text-amber-200">
        <Medaglia famiglia={f} livello={lv} anello titolo={`${nome} (prima assoluta)`} {...extra} />×{prime}
      </span>
    ),
    tot - prime > 0 && (
      <span key={chiave} className="flex items-center text-xs text-slate-300">
        <Medaglia famiglia={f} livello={lv} titolo={nome} {...extra} />×{tot - prime}
      </span>
    ),
  ];
}

function SezioneOnorificenze({ onori }: { onori: Onori }) {
  const perStagione = new Map<number, Evento[]>();
  for (const e of onori.eventi) perStagione.set(e.stagione, [...(perStagione.get(e.stagione) ?? []), e]);
  return (
    <Sezione
      titolo="Onorificenze"
      sotto="Bronzo, argento, oro e diamante: un premio a parte, che non dà Star Points. In una stagione si riceve un solo livello per famiglia. La prima squadra a ottenere un livello (per lo specialista, in ciascuna competizione) riceve la medaglia grande; a pari merito, tutte. Coppe principali: League, Cup, Kings e Champions; le 6 coppe: le principali, la SuperCup e la Cup of 8/10. Serie: in tutte le competizioni, nell'ordine del calendario; ogni livello una sola volta per squadra."
    >
      <div className="grid sm:grid-cols-2 xl:grid-cols-5 gap-4">
        {FAMIGLIE.map((f) => (
          <div key={f} className="rounded-xl border border-slate-700 p-3">
            <h4 className="text-sm font-semibold text-slate-200 mb-2">{NOME_FAMIGLIA[f]}</h4>
            <ul className="space-y-1">
              {regole(f, onori.soglie).map((r, i) => (
                <li key={i} className="flex items-center gap-2 text-xs text-slate-300">
                  <span className="shrink-0">
                    <Medaglia famiglia={f} livello={LIVELLI[i]} sigla={f === "specialista" ? "★" : undefined}
                      titolo={NOME_LIVELLO[LIVELLI[i]]} />
                  </span>
                  <span><b>{NOME_LIVELLO[LIVELLI[i]]}</b>: {r}</span>
                </li>
              ))}
            </ul>
            {f === "specialista" && (
              <div className="mt-2">
                <p className="text-xs text-slate-400 mb-1">Uno scudo per competizione:</p>
                <div className="flex flex-wrap gap-1">
                  {onori.specialista_competizioni.map((c) => (
                    <Medaglia key={c} famiglia="specialista" livello="oro" sigla={SIGLA_COMP[c]}
                      nastro={NASTRO_COMPETIZIONE[c]} titolo={nomeComp(c)} />
                  ))}
                </div>
              </div>
            )}
          </div>
        ))}
      </div>

      <h4 className="text-sm font-semibold text-slate-200 pt-2">Albo delle onorificenze</h4>
      {onori.eventi.length === 0 ? (
        <p className="text-sm text-slate-400 italic">Ancora nessuna onorificenza.</p>
      ) : (
        <div className="space-y-3">
          {[...perStagione.entries()].map(([s, es]) => (
            <div key={s} className="flex gap-4 items-start border-b border-slate-800 pb-3 last:border-0">
              <span className="w-10 shrink-0 text-slate-400 font-semibold pt-3">{S(s)}</span>
              <div className="flex flex-wrap gap-4">
                {es.map((e, i) => (
                  <div key={i} className="flex items-center gap-2">
                    <span className="shrink-0">
                      <Medaglia famiglia={e.famiglia} livello={e.livello} grande={e.prima_assoluta}
                        sigla={SIGLA_COMP[e.dettaglio.competizione ?? ""]} titolo={titoloMedaglia(e)}
                        nastro={e.famiglia === "specialista" ? NASTRO_COMPETIZIONE[e.dettaglio.competizione ?? ""] : undefined} />
                    </span>
                    <div className="text-sm">
                      <div className="font-semibold text-white">{e.squadra}</div>
                      <div className="text-xs text-slate-300">{NOME_FAMIGLIA[e.famiglia]} · {NOME_LIVELLO[e.livello]}
                        {e.prima_assoluta && <span className="text-amber-300"> · prima assoluta</span>}</div>
                      <div className="text-xs text-slate-400">{descrizione(e)}</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      <Tabella
        titolo="Bacheca (con il cerchio dorato: prime assolute)"
        intestazioni={["Squadra", ...COLONNE.map(titoloColonna), "Prime assolute"]}
        righe={onori.bacheca.map((b) => [
          b.squadra,
          ...COLONNE.map((col) => (
            <span className="flex flex-wrap gap-1">
              {col.famiglie.flatMap((f) =>
                f === "specialista"
                  ? Object.entries(b.specialista).flatMap(([c, livelli]) =>
                      LIVELLI.flatMap((lv) =>
                        pezzi(f, lv, livelli[lv][0], livelli[lv][1], `${NOME_FAMIGLIA[f]} ${nomeComp(c)} – ${NOME_LIVELLO[lv]}`,
                          `${c}${lv}`, { sigla: SIGLA_COMP[c], nastro: NASTRO_COMPETIZIONE[c] })))
                  : LIVELLI.flatMap((lv) =>
                      pezzi(f, lv, b.conteggi[f]?.[lv] ?? 0, b.prime[f]?.[lv] ?? 0,
                        `${NOME_FAMIGLIA[f]} – ${NOME_LIVELLO[lv]}`, `${f}${lv}`)),
              )}
            </span>
          )),
          b.prime_assolute,
        ])}
      />
    </Sezione>
  );
}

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
  const [onori, setOnori] = useState<Onori | null>(null);

  useEffect(() => {
    fetch(`${API_URL}/curiosita`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setDati)
      .catch((e) => setErrore(String(e.message ?? e)));
    fetch(`${API_URL}/onorificenze`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setOnori)
      .catch(() => setOnori(null));
  }, []);

  if (errore) return <p className="text-rose-300">Errore nel caricamento: {errore}</p>;
  if (!dati) return <p className="text-slate-400">Caricamento dei record…</p>;

  const { record, dinastie, finali, rivalita, ranking, serie_league, serie_tutte } = dati;
  const notaCalendario = dati.stagioni_senza_calendario.length
    ? ` Escluse (calendario non ricostruibile): ${dati.stagioni_senza_calendario.map(S).join(", ")}.`
    : "";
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

      {onori && <SezioneOnorificenze onori={onori} />}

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

      <Sezione titolo="Podio del ranking stagionale" sotto="Quante volte prima, seconda e terza; in ordine olimpico (prima i primi posti, poi i secondi, poi i terzi).">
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

      <div className="grid lg:grid-cols-2 gap-6">
        <Sezione titolo="Serie su tutte le competizioni: vittorie di fila"
          sotto={`Nell'ordine del calendario della stagione, anche a cavallo fra due stagioni. Una vittoria ai rigori non conta come vittoria.${notaCalendario}`}>
          <Tabella intestazioni={["Squadra", "Vittorie di fila", "Dal", "Al"]} righe={righeSerie(serie_tutte.vittorie_di_fila)} />
        </Sezione>
        <Sezione titolo="Serie su tutte le competizioni: imbattibilità"
          sotto={`Partite senza sconfitte, nell'ordine del calendario; i rigori non interrompono la serie.${notaCalendario}`}>
          <Tabella intestazioni={["Squadra", "Senza sconfitte", "Dal", "Al"]} righe={righeSerie(serie_tutte.imbattibilita)} />
        </Sezione>
      </div>
    </div>
  );
}
