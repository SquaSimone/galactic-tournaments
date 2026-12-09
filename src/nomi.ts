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
//   il testo mostrato, con `et()` (etichette) e `comp()` (nomi).

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:3004/api";

type Mappa = {
  progetto: string;
  squadre: string[];                       // i 36 nomi pubblici (nessun nome interno)
  competizioni: Record<string, string>;
  etichette_interfaccia: Record<string, string>;
};

let mappa: Mappa = { progetto: "", squadre: [], competizioni: {}, etichette_interfaccia: {} };

/** Etichetta dell'interfaccia ("Galactic Kings League", "GKL", "KL"). */
export const et = (testo: string): string => mappa.etichette_interfaccia[testo] ?? testo;

/** Nome di una competizione (chiave interna -> nome pubblico). */
export const comp = (nome: string): string => mappa.competizioni[nome] ?? nome;

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Testo libero dal backend (ruoli, giornate, messaggi): sostituisce prima le
 *  etichette lunghe ("Galactic Kings League"), poi i nomi di competizione. */
export const testo = (s: string | null | undefined): string => {
  if (!s) return s ?? "";
  let out = s;
  const voci = [...Object.entries(mappa.etichette_interfaccia), ...Object.entries(mappa.competizioni)]
    .filter(([k]) => k.length > 3)                         // le sigle solo come etichette intere, mai dentro un testo
    .sort((a, b) => b[0].length - a[0].length);
  for (const [da, a] of voci) out = out.replace(new RegExp(`(?<![\\w])${escape(da)}(?![\\w])`, "g"), a);
  return out;
};

/** Nome pubblico del progetto. */
export const progetto = (): string => mappa.progetto;

/** I nomi pubblici delle 36 squadre. */
export const squadrePubbliche = (): readonly string[] => mappa.squadre;


/** Aggiunge `X-Nomi: pubblici` a ogni richiesta al backend. */
function installaIntestazione() {
  const originale = window.fetch.bind(window);
  window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    if (!url.startsWith(API_URL)) return originale(input, init);
    const headers = new Headers(init?.headers ?? (input instanceof Request ? input.headers : undefined));
    headers.set("X-Nomi", "pubblici");
    return originale(input, { ...init, headers });
  };
}

/** Da chiamare una volta, prima di caricare l'app. */
export async function caricaNomiPubblici(): Promise<void> {
  try {
    const r = await fetch(`${API_URL}/nomi-pubblici`);
    if (r.ok) mappa = await r.json();
  } catch {
    // backend non raggiungibile: l'app mostrerà comunque l'errore delle sue chiamate
  }
  installaIntestazione();
  document.title = progetto();
}
