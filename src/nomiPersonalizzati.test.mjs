// Test dei nomi personalizzati: `node --test src/` (Node 22, nessuna dipendenza).
// Le risposte in src/__fixtures__/ sono risposte vere del backend con i nomi
// pubblici (GET con `X-Nomi: pubblici`), ridotte.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  NESSUNA_SCELTA, avvolgiFetch, competizioniNelTesto, controlla, esporta, importa, leggiStato, nome,
  richiestaPubblica, rispostaPersonalizzata, salvaStato, squadraPubblica, squadrePersonalizzate,
} from "./nomiPersonalizzati.ts";

const fixture = (f) => JSON.parse(readFileSync(new URL(`./__fixtures__/${f}`, import.meta.url), "utf-8"));
const NOMI = fixture("nomi-pubblici.json");
const PARTITE = fixture("partite-s12.json");
const H2H = fixture("h2h-nivalis-gyrex.json");
const CUMULATO = fixture("cumulato-nivalis.json");
const API = "http://localhost:3004/api";

const CATALOGO = {
  squadre: NOMI.squadre,
  competizioni: [
    { voci: ["Galactic League", "GL", "G.L"] },
    { voci: ["Galactic Cup", "GC", "G.C"] },
    { voci: ["Galactic Ascension League", "Ascension League", "GAL", "AL"] },
    { voci: ["Galactic Champions Cup", "Champions Cup", "Champions", "GCC", "CC", "C.C"] },
    { voci: ["Galactic Silver Cup", "SIL"] },
    { voci: ["Intergalactic SuperCup", "SuperCup", "ISC", "SC", "I.S.C"] },
    { voci: ["Cup of 10", "Cup of 8", "C10", "C8", "C8/10"] },
  ],
};
// tutte le 36 squadre rinominate, più qualche competizione
const TUTTE = {
  squadre: Object.fromEntries(NOMI.squadre.map((s, i) => [s, `Squadra ${String(i + 1).padStart(2, "0")}`])),
  competizioni: { "Ascension League": "Coppa dei Re", "Galactic Ascension League": "Grande Coppa dei Re", GAL: "GCR" },
};

/** Riporta ai nomi pubblici una risposta personalizzata (per confrontare i dati). */
const inversa = (scelte) => ({
  squadre: Object.fromEntries(Object.entries(scelte.squadre).map(([a, b]) => [b, a])),
  competizioni: {},
});
/** Lo "scheletro" di un JSON: struttura, numeri e booleani; le stringhe no. */
const scheletro = (x) =>
  typeof x === "string" ? "§" : Array.isArray(x) ? x.map(scheletro)
    : x && typeof x === "object" ? Object.values(x).map(scheletro) : x;

// Che qui (fixture comprese) non ci siano nomi interni lo controlla il test Python
// test_il_frontend_non_cerca_niente_per_nome_di_squadra: in questo file non si scrivono.
test("il catalogo dei test è quello del backend: 36 squadre", () => {
  assert.equal(NOMI.squadre.length, 36);
  assert.equal(new Set(NOMI.squadre).size, 36);
  assert.equal(NOMI.progetto, "Nova League");
});

test("stessa pagina, due modi: gli stessi dati, cambiano solo i nomi", () => {
  assert.equal(controlla(TUTTE, CATALOGO).ok, true);
  for (const risposta of [PARTITE, H2H, CUMULATO]) {
    const pers = rispostaPersonalizzata(risposta, 200, TUTTE);
    assert.deepEqual(scheletro(pers), scheletro(risposta));                 // stessi numeri, stessa struttura
    assert.deepEqual(squadrePersonalizzate(pers, inversa(TUTTE)), risposta); // e riportata indietro è identica
    const testo = JSON.stringify(pers);
    for (const s of NOMI.squadre) assert.ok(!new RegExp(`"${s}"`).test(testo), s);
  }
  // modalità pubblica: nessuna scelta, risposta identica
  assert.equal(rispostaPersonalizzata(PARTITE, 200, NESSUNA_SCELTA), PARTITE);
  // le chiavi tecniche delle competizioni non cambiano (servono alla logica del frontend)
  const comp = (x) => x.partite.map((r) => r.Competizione);
  assert.deepEqual(comp(rispostaPersonalizzata(PARTITE, 200, TUTTE)), comp(PARTITE));
});

test("si traduce solo il nome intero, mai a pezzi", () => {
  const s = { squadre: { Gyrex: "Grifoni", Shadow: "Ombre" }, competizioni: {} };
  assert.deepEqual(
    squadrePersonalizzate({ a: "Gyrex", b: "Vincente Gyrex (2-1)", c: "Gyrexo", d: "Shadowland", Gyrex: 1, e: "Nivalis-Gyrex" }, s),
    { a: "Grifoni", b: "Vincente Grifoni (2-1)", c: "Gyrexo", d: "Shadowland", Grifoni: 1, e: "Nivalis-Grifoni" },
  );
  // nessuna catena: A -> B e B -> C non fa diventare A in C
  const catena = { squadre: { Gyrex: "Xenox", Xenox: "Vacor" }, competizioni: {} };
  assert.deepEqual(squadrePersonalizzate(["Gyrex", "Xenox"], catena), ["Xenox", "Vacor"]);
});

test("testa a testa con i nomi scelti: stesso risultato che con i pubblici", async () => {
  const backend = async (input) => {
    const u = new URL(typeof input === "string" ? input : input.url);
    const ok = (d) => new Response(JSON.stringify(d), { status: 200, headers: { "content-type": "application/json" } });
    if (u.pathname.endsWith("/h2h") && u.searchParams.get("squadra") === "Nivalis" && u.searchParams.get("avversaria") === "Gyrex") return ok(H2H);
    if (u.pathname.endsWith("/cumulato/squadra/Nivalis")) return ok(CUMULATO);
    return new Response(JSON.stringify({ detail: `Squadra non riconosciuta: ${u}` }), { status: 404, headers: { "content-type": "application/json" } });
  };
  const pubblico = avvolgiFetch(backend, API, () => ({ modo: "pubblici", scelte: NESSUNA_SCELTA }));
  const personale = avvolgiFetch(backend, API, () => ({ modo: "personalizzati", scelte: TUTTE }));
  const io = TUTTE.squadre.Nivalis, lui = TUTTE.squadre.Gyrex;

  const a = await (await pubblico(`${API}/h2h?squadra=Nivalis&avversaria=Gyrex`)).json();
  const b = await (await personale(`${API}/h2h?squadra=${encodeURIComponent(io)}&avversaria=${encodeURIComponent(lui)}`)).json();
  assert.deepEqual(a, H2H);
  assert.deepEqual(b, squadrePersonalizzate(H2H, TUTTE));
  assert.deepEqual(squadrePersonalizzate(b, inversa(TUTTE)), a);
  assert.equal(b.squadra, io);

  const c = await (await personale(`${API}/cumulato/squadra/${encodeURIComponent(io)}`)).json();
  assert.deepEqual(squadrePersonalizzate(c, inversa(TUTTE)), CUMULATO);
});

test("la richiesta torna ai nomi pubblici solo dove c'è un nome di squadra", () => {
  const s = { squadre: { Nivalis: "12", Gyrex: "Grifoni" }, competizioni: {} };
  assert.equal(richiestaPubblica(`${API}/partite?stagione=12`, s), `${API}/partite?stagione=12`);
  assert.equal(richiestaPubblica(`${API}/h2h?squadra=12&avversaria=Grifoni&stagione=12`, s),
    `${API}/h2h?squadra=Nivalis&avversaria=Gyrex&stagione=12`);
  assert.equal(richiestaPubblica(`${API}/cumulato/squadra/Grifoni`, s), `${API}/cumulato/squadra/Gyrex`);
  assert.equal(squadraPubblica("Sconosciuta", s), "Sconosciuta");
});

test("le scritture e i backup non cambiano", async () => {
  const viste = [];
  const backend = async (input, init) => {
    viste.push({ url: typeof input === "string" ? input : input.url, corpo: init?.body ?? null, h: new Headers(init?.headers).get("x-nomi") });
    return new Response(JSON.stringify({ squadre: ["Nivalis"] }), { status: 200, headers: { "content-type": "application/json" } });
  };
  const f = avvolgiFetch(backend, API, () => ({ modo: "personalizzati", scelte: TUTTE }));
  const corpo = JSON.stringify({ risultati: [{ id: 18888, risultato: "2-1" }] });
  await f(`${API}/partite/risultati`, { method: "PUT", body: corpo });
  const backup = await (await f(`${API}/export/tutto`)).json();
  const mappa = await (await f(`${API}/nomi-pubblici`)).json();
  assert.equal(viste[0].corpo, corpo);                     // il corpo arriva così com'è (id e risultato)
  assert.deepEqual(backup, { squadre: ["Nivalis"] });      // i backup non si toccano
  assert.deepEqual(mappa, { squadre: ["Nivalis"] });
  assert.ok(viste.every((v) => v.h === "pubblici"));
  // fuori dal backend non si tocca niente
  await f("http://altro.example/x");
  assert.equal(viste.at(-1).h, null);
});

test("errori: anche le competizioni, solo per parola intera e mai le sigle", () => {
  const s = { squadre: { Nivalis: "Gelo" }, competizioni: { "Ascension League": "Coppa dei Re", "Galactic Ascension League": "Grande Coppa", AL: "CR" } };
  const err = { detail: "Serve la Ascension League completa (Nivalis); Galactic Ascension League; AL; Ascension Leaguex" };
  assert.deepEqual(rispostaPersonalizzata(err, 409, s),
    { detail: "Serve la Coppa dei Re completa (Gelo); Grande Coppa; AL; Ascension Leaguex" });
  // nelle risposte riuscite le competizioni restano (sono chiavi per la logica)
  assert.deepEqual(rispostaPersonalizzata({ c: "Ascension League" }, 200, s), { c: "Ascension League" });
  assert.equal(competizioniNelTesto("Vincente Galactic Ascension League", s), "Vincente Grande Coppa");
  assert.equal(nome("AL", s), "CR");
  assert.equal(nome("GL", s), "GL");
  assert.equal(nome("Nivalis", s), "Gelo");
});

test("nel testo vince la voce più lunga del catalogo, anche se non è stata cambiata", () => {
  const s = { squadre: {}, competizioni: { "Champions Cup": "Coppa", SuperCup: "Supercoppa" } };
  const t = "Galactic Champions Cup, Champions Cup, Intergalactic SuperCup, SuperCup";
  assert.equal(competizioniNelTesto(t, s, CATALOGO), "Galactic Champions Cup, Coppa, Intergalactic SuperCup, Supercoppa");
  // senza catalogo la voce corta entrerebbe in quella lunga
  assert.equal(competizioniNelTesto(t, s), "Galactic Coppa, Coppa, Intergalactic Supercoppa, Supercoppa");
});

test("controlli: vuoti, duplicati, nomi di altre squadre, voci sconosciute", () => {
  const errori = (p) => { const e = controlla(p, CATALOGO); return e.ok ? [] : e.errori; };
  const sq = (o) => ({ squadre: o, competizioni: {} });
  assert.match(errori(sq({ Nivalis: "   " })).join(), /vuoto/);
  assert.match(errori(sq({ Nivalis: "Gelo", Gyrex: "gelo" })).join(), /più volte/);          // anche con maiuscole diverse
  assert.match(errori(sq({ Nivalis: "Gyrex" })).join(), /più volte/);                        // uguale a un'altra squadra
  assert.match(errori(sq({ Nivalis: "Gyrex", Gyrex: "Grifoni" })).join(), /nome pubblico di squadra "Gyrex"/);
  assert.match(errori(sq({ Nivalis: "Galactic Cup" })).join(), /più volte/);                 // uguale a una competizione
  assert.match(errori(sq({ "Squadra Inesistente": "X" })).join(), /sconosciuta/);        // solo voci del catalogo
  assert.match(errori(sq({ Nivalis: "x".repeat(41) })).join(), /40 caratteri/);
  assert.match(errori({ squadre: {}, competizioni: { GL: "GC" } }).join(), /più volte/);
  // scambio di due nomi: no (ognuno sarebbe il pubblico dell'altro)
  assert.ok(errori(sq({ Nivalis: "Gyrex", Gyrex: "Nivalis" })).length > 0);
  // spazi in più si tolgono; un nome uguale al pubblico non è una scelta
  const e = controlla(sq({ Nivalis: "  Gelo   Eterno ", Gyrex: "Gyrex" }), CATALOGO);
  assert.deepEqual(e, { ok: true, scelte: { squadre: { Nivalis: "Gelo Eterno" }, competizioni: {} } });
});

test("esporta e importa: andata e ritorno; file non validi rifiutati", () => {
  const file = esporta(TUTTE);
  assert.deepEqual(importa(file, CATALOGO), { ok: true, scelte: TUTTE });
  assert.equal(importa("non json", CATALOGO).ok, false);
  assert.equal(importa(JSON.stringify({ squadre: {} }), CATALOGO).ok, false);
  assert.equal(importa(JSON.stringify({ formato: "nomi-personalizzati", versione: 2 }), CATALOGO).ok, false);
  assert.equal(importa(JSON.stringify({ formato: "nomi-personalizzati", versione: 1, squadre: { Nivalis: "" } }), CATALOGO).ok, false);
  assert.equal(importa(JSON.stringify({ formato: "nomi-personalizzati", versione: 1, squadre: [] }), CATALOGO).ok, false);
});

test("localStorage: salva, rilegge; se manca o si rompe si torna ai pubblici", () => {
  const mem = new Map();
  const memoria = { getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v) };
  assert.deepEqual(leggiStato(memoria, CATALOGO), { modo: "pubblici", scelte: NESSUNA_SCELTA });
  assert.equal(salvaStato(memoria, "personalizzati", TUTTE), true);
  assert.deepEqual(leggiStato(memoria, CATALOGO), { modo: "personalizzati", scelte: TUTTE });
  const rotta = { getItem: () => { throw new Error("SecurityError"); }, setItem: () => { throw new Error("QuotaExceeded"); } };
  assert.deepEqual(leggiStato(rotta, CATALOGO), { modo: "pubblici", scelte: NESSUNA_SCELTA });
  assert.equal(salvaStato(rotta, "personalizzati", TUTTE), false);
  assert.deepEqual(leggiStato(null, CATALOGO), { modo: "pubblici", scelte: NESSUNA_SCELTA });
  // scelte salvate che non passano più i controlli: si ignorano
  mem.set("nomi.personalizzati", esporta({ squadre: { Nivalis: "Gyrex" }, competizioni: {} }));
  assert.deepEqual(leggiStato(memoria, CATALOGO).scelte, NESSUNA_SCELTA);
});
