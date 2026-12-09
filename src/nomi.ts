// Nomi pubblici: strato di sola presentazione.
//
// La mappa è una sola, nel backend (backend/src/nomi-pubblici.json). Al browser
// arrivano solo i nomi pubblici, da GET /api/nomi-pubblici all'avvio, prima
// che l'app venga caricata: nessun nome interno di squadra.
//
// - Squadre: ogni richiesta al backend porta `X-Nomi: pubblici`, e il backend
//   risponde con i nomi pubblici delle squadre. Le scritture mandano id (i
//   risultati) o chiavi di competizione, mai nomi di squadra; i due punti che
//   rimandano un nome (drill-down, testa a testa) li riporta al nome interno
//   il backend. I backup (/api/export/*) restano sempre con i nomi interni.
// - Competizioni: nel codice le chiavi restano interne ("Kings League"),
//   perché servono a scegliere endpoint, colori e tabelloni. Si traduce solo
//   il testo mostrato, con `et()` (etichette), `comp()` (nomi) e `testo()`.
// - Nomi personalizzati (interruttore nell'intestazione): partono dai nomi
//   pubblici e restano nel browser. La logica è in `nomiPersonalizzati.ts`.

import {
  NESSUNA_SCELTA, avvolgiFetch, competizioniNelTesto, leggiStato, nome, salvaStato,
  type Catalogo, type Modo, type Scelte,
} from "./nomiPersonalizzati";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:3004/api";

type Mappa = {
  progetto: string;
  squadre: string[];                       // i 36 nomi pubblici (nessun nome interno)
  competizioni: Record<string, string>;
  etichette_interfaccia: Record<string, string>;
};

let mappa: Mappa = { progetto: "", squadre: [], competizioni: {}, etichette_interfaccia: {} };
let stato: { modo: Modo; scelte: Scelte } = { modo: "pubblici", scelte: NESSUNA_SCELTA };

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const personalizzati = () => stato.modo === "personalizzati";

/** Etichetta pubblica ("Galactic Kings League", "GKL", "KL"; le altre restano). */
const etPubblica = (testo: string): string => mappa.etichette_interfaccia[testo] ?? testo;
/** Nome pubblico di una competizione (chiave interna -> nome pubblico). */
const compPubblica = (nome: string): string => mappa.competizioni[nome] ?? nome;

/** Etichetta dell'interfaccia: sigla o nome lungo di competizione. */
export const et = (testo: string): string => {
  const p = etPubblica(testo);
  return personalizzati() ? nome(p, stato.scelte) : p;
};

/** Nome di una competizione. */
export const comp = (n: string): string => {
  const p = compPubblica(n);
  return personalizzati() ? nome(p, stato.scelte) : p;
};

/** Testo libero (ruoli, giornate, messaggi, descrizioni): prima le etichette
 *  lunghe ("Galactic Kings League"), poi i nomi di competizione; le sigle mai
 *  dentro un testo. Con i nomi personalizzati, poi, i nomi scelti. */
export const testo = (s: string | null | undefined): string => {
  if (!s) return s ?? "";
  let out = s;
  const voci = [...Object.entries(mappa.etichette_interfaccia), ...Object.entries(mappa.competizioni)]
    .filter(([k]) => k.length > 3)
    .sort((a, b) => b[0].length - a[0].length);
  for (const [da, a] of voci) out = out.replace(new RegExp(`(?<![\\w])${escape(da)}(?![\\w])`, "g"), a);
  return personalizzati() ? competizioniNelTesto(out, stato.scelte, catalogoNomi()) : out;
};

/** Nome pubblico del progetto. */
export const progetto = (): string => mappa.progetto;

/** Tutto ciò che si può rinominare, con i nomi pubblici: le 36 squadre e, per
 *  ogni competizione, i nomi e le sigle che l'interfaccia mostra. */
export const catalogoNomi = (): Catalogo => ({
  squadre: [...mappa.squadre],
  competizioni: [
    { voci: ["Galactic League", "GL", "G.L"] },
    { voci: ["Galactic Cup", "GC", "G.C"] },
    { voci: [etPubblica("Galactic Kings League"), compPubblica("Kings League"), etPubblica("GKL"), etPubblica("KL")] },
    { voci: ["Galactic Champions Cup", "Champions Cup", "Champions", "GCC", "CC", "C.C"] },
    { voci: ["Galactic Silver Cup", "SIL"] },
    { voci: ["Intergalactic SuperCup", "SuperCup", "ISC", "SC", "I.S.C"] },
    { voci: ["Cup of 10", "Cup of 8", "C10", "C8", "C8/10"] },
  ],
});

/** Modo e scelte correnti (per l'interruttore e il pop-up). */
export const statoNomi = (): { modo: Modo; scelte: Scelte } => stato;

const memoria = (): Storage | null => {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
};

/** Salva modo e scelte nel browser e ricarica la pagina, così ogni dato si
 *  rilegge con i nomi giusti. `false` se il browser non permette di salvare. */
export function applicaNomi(modo: Modo, scelte: Scelte): boolean {
  if (!salvaStato(memoria(), modo, scelte)) return false;
  window.location.reload();
  return true;
}

/** Da chiamare una volta, prima di caricare l'app. */
export async function caricaNomiPubblici(): Promise<void> {
  try {
    const r = await fetch(`${API_URL}/nomi-pubblici`);
    if (r.ok) mappa = await r.json();
  } catch {
    // backend non raggiungibile: l'app mostrerà comunque l'errore delle sue chiamate
  }
  stato = leggiStato(memoria(), catalogoNomi());
  const originale = window.fetch.bind(window);
  window.fetch = avvolgiFetch(originale, API_URL, () => ({ ...stato, catalogo: catalogoNomi() }));
  document.title = progetto();
}
