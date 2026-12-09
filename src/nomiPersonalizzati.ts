// Nomi personalizzati: logica pura, senza React né DOM (si prova con `node --test`).
//
// Si parte sempre dai nomi PUBBLICI: la mappa personalizzata va da nome pubblico
// a nome scelto, e vive solo nel browser (localStorage). Non va mai al backend
// né al DB, e non tocca stima, impronta o backup. Qui non c'è nessun nome
// interno: il catalogo (squadre e competizioni) arriva da fuori, già pubblico.
//
// - Risposte del backend: i nomi pubblici delle squadre diventano quelli scelti,
//   per parola intera, in valori e chiavi (come fa il backend con i pubblici).
//   Negli errori anche le competizioni. Mai sui backup (/api/export/*).
// - Richieste al backend: un nome scelto che compare come segmento del percorso
//   o valore di un parametro torna al nome pubblico (dettaglio della squadra,
//   testa a testa).
// - Testo a schermo: `nome()` per un'etichetta intera, `nelTesto()` dentro un
//   testo (solo voci più lunghe di 3 caratteri: le sigle mai dentro un testo).

export const FORMATO = "nomi-personalizzati";
export const VERSIONE = 1;
export const LUNGHEZZA_MASSIMA = 40;

/** Una competizione con le sue voci pubbliche: nomi e sigle. */
export type Competizione = { voci: readonly string[] };
export type Catalogo = { squadre: readonly string[]; competizioni: readonly Competizione[] };

/** Nome pubblico -> nome scelto. Solo le voci cambiate. */
export type Scelte = { squadre: Record<string, string>; competizioni: Record<string, string> };
export const NESSUNA_SCELTA: Scelte = { squadre: {}, competizioni: {} };

export type Modo = "pubblici" | "personalizzati";

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Sostituzione per parola intera, le voci più lunghe prima. Le voci `protette`
 *  (tutte quelle del catalogo, anche non cambiate) partecipano alla ricerca e
 *  restano come sono: se si rinomina solo "Champions Cup", "Galactic Champions
 *  Cup" non diventa "Galactic <nome scelto>". */
function sostituto(voci: Record<string, string>, protette: readonly string[] = []): ((s: string) => string) | null {
  if (!Object.keys(voci).some((k) => voci[k] !== k)) return null;
  const chiavi = [...new Set([...Object.keys(voci), ...protette])].sort((a, b) => b.length - a.length);
  const re = new RegExp(`(?<![\\p{L}\\p{N}_])(${chiavi.map(escape).join("|")})(?![\\p{L}\\p{N}_])`, "gu");
  return (s) => s.replace(re, (m) => voci[m] ?? m);
}

/** Applica `f` a ogni stringa di un valore JSON, chiavi comprese. */
function ogniStringa(x: unknown, f: (s: string) => string): unknown {
  if (typeof x === "string") return f(x);
  if (Array.isArray(x)) return x.map((v) => ogniStringa(v, f));
  if (x && typeof x === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(x)) out[f(k)] = ogniStringa(v, f);
    return out;
  }
  return x;
}

/** Squadre: nomi pubblici -> nomi scelti, in tutta una risposta JSON. */
export function squadrePersonalizzate(x: unknown, scelte: Scelte, catalogo?: Catalogo): unknown {
  const f = sostituto(scelte.squadre, catalogo?.squadre);
  return f ? ogniStringa(x, f) : x;
}

/** Competizioni dentro un testo (le sigle mai). */
export function competizioniNelTesto(s: string, scelte: Scelte, catalogo?: Catalogo): string {
  const lunghe = (k: string) => k.length > 3;
  const voci = Object.fromEntries(Object.entries(scelte.competizioni).filter(([k]) => lunghe(k)));
  const f = sostituto(voci, (catalogo?.competizioni ?? []).flatMap((c) => c.voci).filter(lunghe));
  return f ? f(s) : s;
}

/** Un'etichetta intera (nome o sigla di competizione, nome di squadra). */
export function nome(pubblico: string, scelte: Scelte): string {
  return scelte.competizioni[pubblico] ?? scelte.squadre[pubblico] ?? pubblico;
}

/** Nome scelto -> nome pubblico (per le richieste al backend). */
export function squadraPubblica(nome: string, scelte: Scelte): string {
  for (const [pub, scelto] of Object.entries(scelte.squadre)) if (scelto === nome) return pub;
  return nome;
}

/** I soli punti in cui il frontend manda un nome di squadra al backend: il
 *  segmento dopo `/squadra/` (dettaglio della squadra) e i parametri
 *  `squadra` e `avversaria` (testa a testa). Gli altri parametri non si
 *  toccano mai: una squadra chiamata "12" non deve cambiare `stagione=12`. */
const PARAMETRI_SQUADRA = ["squadra", "avversaria"];

/** Riporta ai nomi pubblici i nomi scelti che una richiesta manda al backend. */
export function richiestaPubblica(url: string, scelte: Scelte): string {
  if (Object.keys(scelte.squadre).length === 0) return url;
  const u = new URL(url);
  const segmenti = u.pathname.split("/");
  const i = segmenti.indexOf("squadra");
  if (i >= 0 && i + 1 < segmenti.length) {
    const d = decodeURIComponent(segmenti[i + 1]);
    const p = squadraPubblica(d, scelte);
    if (p !== d) segmenti[i + 1] = encodeURIComponent(p);
    u.pathname = segmenti.join("/");
  }
  for (const k of PARAMETRI_SQUADRA) {
    const v = u.searchParams.get(k);
    const p = v === null ? null : squadraPubblica(v, scelte);
    if (v !== null && p !== null && p !== v) u.searchParams.set(k, p);
  }
  return u.toString();
}

/** Risposta JSON del backend vista con i nomi scelti. Negli errori anche le
 *  competizioni, come fa il backend con i nomi pubblici. */
export function rispostaPersonalizzata(dati: unknown, stato: number, scelte: Scelte, catalogo?: Catalogo): unknown {
  const out = squadrePersonalizzate(dati, scelte, catalogo);
  if (stato >= 400 && out && typeof out === "object" && "detail" in out) {
    const o = out as Record<string, unknown>;
    return { ...o, detail: ogniStringa(o.detail, (s) => competizioniNelTesto(s, scelte, catalogo)) };
  }
  return out;
}

// ── controlli ─────────────────────────────────────────────────────────────────

export type Esito = { ok: true; scelte: Scelte } | { ok: false; errori: string[] };

/** Controlla le scelte sul catalogo. Si confrontano i nomi come li vede chi usa
 *  l'app: per ogni voce il nome scelto, o il pubblico se non l'ha cambiato.
 *  - niente nomi vuoti (spazi tolti), niente oltre LUNGHEZZA_MASSIMA caratteri;
 *  - niente voci che il catalogo non conosce;
 *  - niente duplicati: tra le squadre, tra le voci delle competizioni, e tra
 *    squadre e competizioni (un nome di squadra uguale a una competizione
 *    renderebbe ambigua la sostituzione nei testi);
 *  - niente nome uguale al nome pubblico di un'altra voce, anche se quella è
 *    stata rinominata. */
export function controlla(proposta: Scelte, catalogo: Catalogo): Esito {
  const errori: string[] = [];
  const squadre = new Set(catalogo.squadre);
  const vociComp = new Set(catalogo.competizioni.flatMap((c) => c.voci));
  const pulite: Scelte = { squadre: {}, competizioni: {} };

  const leggi = (sezione: "squadre" | "competizioni", note: Set<string>, etichetta: string) => {
    for (const [pub, v] of Object.entries(proposta[sezione] ?? {})) {
      if (!note.has(pub)) { errori.push(`${etichetta} sconosciuta: "${pub}"`); continue; }
      if (typeof v !== "string") { errori.push(`"${pub}": il nome deve essere un testo`); continue; }
      const t = v.trim().replace(/\s+/g, " ");
      if (t === "") { errori.push(`"${pub}": il nome non può essere vuoto`); continue; }
      if (t.length > LUNGHEZZA_MASSIMA) { errori.push(`"${pub}": al massimo ${LUNGHEZZA_MASSIMA} caratteri`); continue; }
      if (/[\u0000-\u001f\u007f]/.test(t)) { errori.push(`"${pub}": caratteri non ammessi`); continue; }
      if (t !== pub) pulite[sezione][pub] = t;
    }
  };
  leggi("squadre", squadre, "Squadra");
  leggi("competizioni", vociComp, "Voce di competizione");

  // nome visto di ogni voce
  const viste: { pub: string; visto: string; tipo: string }[] = [
    ...catalogo.squadre.map((p) => ({ pub: p, visto: pulite.squadre[p] ?? p, tipo: "squadra" })),
    ...[...vociComp].map((p) => ({ pub: p, visto: pulite.competizioni[p] ?? p, tipo: "competizione" })),
  ];
  const chiave = (s: string) => s.toLocaleLowerCase("it");
  const perNome = new Map<string, typeof viste>();
  for (const v of viste) perNome.set(chiave(v.visto), [...(perNome.get(chiave(v.visto)) ?? []), v]);
  for (const [, gruppo] of perNome) {
    if (gruppo.length > 1)
      errori.push(`"${gruppo[0].visto}" è usato più volte: ${gruppo.map((g) => `${g.tipo} "${g.pub}"`).join(", ")}`);
  }
  const pubblici = new Map(viste.map((v) => [chiave(v.pub), v]));
  for (const v of viste) {
    const altro = pubblici.get(chiave(v.visto));
    if (altro && altro.pub !== v.pub && chiave(altro.visto) !== chiave(v.visto))
      errori.push(`"${v.visto}" (${v.tipo} "${v.pub}") è il nome pubblico di ${altro.tipo} "${altro.pub}"`);
  }
  return errori.length ? { ok: false, errori } : { ok: true, scelte: pulite };
}

// ── file JSON e localStorage ──────────────────────────────────────────────────

/** Il file da esportare: solo nomi pubblici e nomi scelti. */
export function esporta(scelte: Scelte): string {
  return JSON.stringify({ formato: FORMATO, versione: VERSIONE, ...scelte }, null, 2) + "\n";
}

/** Legge un file esportato e lo controlla sul catalogo. */
export function importa(testo: string, catalogo: Catalogo): Esito {
  let dati: unknown;
  try {
    dati = JSON.parse(testo);
  } catch {
    return { ok: false, errori: ["Il file non è JSON valido"] };
  }
  const d = dati as Record<string, unknown>;
  if (!d || typeof d !== "object" || d.formato !== FORMATO)
    return { ok: false, errori: [`Il file non è una mappa di nomi (formato "${FORMATO}")`] };
  if (d.versione !== VERSIONE) return { ok: false, errori: [`Versione del file non supportata: ${String(d.versione)}`] };
  const oggetto = (x: unknown) => (x && typeof x === "object" && !Array.isArray(x) ? (x as Record<string, string>) : null);
  const squadre = oggetto(d.squadre ?? {});
  const competizioni = oggetto(d.competizioni ?? {});
  if (!squadre || !competizioni) return { ok: false, errori: ["Sezioni 'squadre' e 'competizioni' non valide"] };
  return controlla({ squadre, competizioni }, catalogo);
}

export const CHIAVE_MODO = "nomi.modo";
export const CHIAVE_SCELTE = "nomi.personalizzati";

/** Lo stato salvato nel browser. Se localStorage non c'è o non si legge, o se
 *  le scelte salvate non passano più i controlli (catalogo cambiato), si torna
 *  ai nomi pubblici. */
export function leggiStato(memoria: Pick<Storage, "getItem"> | null, catalogo: Catalogo): { modo: Modo; scelte: Scelte } {
  try {
    const modo = memoria?.getItem(CHIAVE_MODO) === "personalizzati" ? "personalizzati" : "pubblici";
    const testo = memoria?.getItem(CHIAVE_SCELTE);
    const esito = testo ? importa(testo, catalogo) : null;
    return { modo, scelte: esito && esito.ok ? esito.scelte : NESSUNA_SCELTA };
  } catch {
    return { modo: "pubblici", scelte: NESSUNA_SCELTA };
  }
}

/** Salva modo e scelte. `false` se il browser non lo permette. */
export function salvaStato(memoria: Pick<Storage, "setItem"> | null, modo: Modo, scelte: Scelte): boolean {
  try {
    if (!memoria) return false;
    memoria.setItem(CHIAVE_MODO, modo);
    memoria.setItem(CHIAVE_SCELTE, esporta(scelte));
    return true;
  } catch {
    return false;
  }
}

// ── fetch ─────────────────────────────────────────────────────────────────────

const ESCLUSI = ["/export/", "/nomi-pubblici"];

/** Avvolge `fetch` per le richieste al backend: aggiunge `X-Nomi: pubblici`;
 *  con i nomi personalizzati riporta al pubblico i nomi nella richiesta e
 *  mostra i nomi scelti nelle risposte JSON. Le altre richieste passano così. */
export function avvolgiFetch(
  originale: typeof fetch,
  apiUrl: string,
  stato: () => { modo: Modo; scelte: Scelte; catalogo?: Catalogo },
): typeof fetch {
  return async (input: RequestInfo | URL, init?: RequestInit) => {
    let url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    if (!url.startsWith(apiUrl)) return originale(input, init);
    const headers = new Headers(init?.headers ?? (input instanceof Request ? input.headers : undefined));
    headers.set("X-Nomi", "pubblici");
    const { modo, scelte, catalogo } = stato();
    const percorso = url.slice(apiUrl.length);
    if (modo !== "personalizzati" || ESCLUSI.some((e) => percorso.startsWith(e)))
      return originale(input instanceof Request ? input : url, { ...init, headers });
    url = richiestaPubblica(url, scelte);
    const r = await originale(input instanceof Request ? new Request(url, input) : url, { ...init, headers });
    if (!(r.headers.get("content-type") ?? "").startsWith("application/json")) return r;
    const dati = rispostaPersonalizzata(await r.json(), r.status, scelte, catalogo);
    const h = new Headers(r.headers);
    h.delete("content-length");
    return new Response(JSON.stringify(dati), { status: r.status, statusText: r.statusText, headers: h });
  };
}
