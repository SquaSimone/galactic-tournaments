"""
Collegamento fra il database e il motore (deliverable 4, spec 10.16): stima
corrente, forze per stagione, simulazione di righe della tabella `partite`.

Nessuna scrittura qui: i tentativi e i risultati passano da db (dentro
`db.operazione_motore`), gli endpoint decidono che cosa simulare.

Forze di una stagione (spec 10.17), in quest'ordine: valore manuale della
stagione; valore stimato, se la stima corrente copre la stagione; forza
effettiva della stagione prima + cursore · σ · z, con z lo spostamento
normale standard estratto e salvato (`RisolutoreForze`). Senza estrazione la
deriva è nulla e lo si dichiara. σ = s·√φ della stima corrente.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field

import numpy as np

import src.db as db
from src.simulazione.dati import RisultatoNonValido, carica_partite, giornata_andata, parse_risultato
from src.simulazione.dinamico import StimaDinamica
from src.simulazione.motore import ForzeStagione, Motore, PartitaDaSimulare, SerieRigori
from src.simulazione.persistenza import DistribuzioneAssente, distribuzione_corrente, stima_da_record
from src.squadre import RegistroSquadre, SquadraSconosciuta

CURSORI_PREDEFINITI = {"conteggi": 1.0, "scarto": 1.0, "eliminazioni": 1.0}
SEME_PREDEFINITO = 0
CURSORE_DERIVA_NEUTRO = 1.0      # 1 = ampiezza stimata della passeggiata casuale
CURSORE_DERIVA_MAX = 3.0
# Livello dei gol (spec 10.17): ritorno verso la media storica. ρ è scelto per
# come si comporta estrapolando, non stimato (con 12 stagioni se(ρ) ≈ 0,23).
RHO_LIVELLO = 0.6
# Richiamo delle forze verso il centro (spec 10.17, 29/11/2026): la deriva
# delle stagioni generate è un AR(1) sugli assi forza = att + dif e stile =
# att − dif, con la stessa persistenza ρ su entrambi. ρ è scelto, non stimato
# (come per μ): la dispersione stazionaria della forza a cursore 1 è quella
# vera dell'ultima stagione stimata (S14, stima 6: ρ = 0,9976). σ_forza è la
# σ della deriva di oggi sull'asse (σ·√2); σ_stile = sd vera dello stile ·
# √(1 − ρ²): lo stile è persistente (analisi senza penalità indeterminata,
# decide la testimonianza di Simone). Il cursore del richiamo va da 0 (ρ = 1,
# nessun richiamo) a 1 (neutro, ρ scelto).
RHO_RICHIAMO = 0.9976
CURSORE_RICHIAMO_NEUTRO = 1.0
# Sotto questa deviazione standard vera dello stile (S14: 0,0575) lo stile non
# si distingue dal rumore di stima e σ_stile non ha senso: il calcolo si ferma.
SD_STILE_MINIMA = 0.01


def rho_effettivo(cursore_richiamo: float) -> float:
    """ρ in uso: 1 − c·(1 − ρ). c = 1 → ρ scelto; c = 0 → 1 (passeggiata casuale)."""
    return 1.0 - float(cursore_richiamo) * (1.0 - RHO_RICHIAMO)


def passo_assi(att, dif, za, zd, k: float, k_r: float, sigma_forza: float, sigma_stile: float):
    """Un passo della deriva sugli assi. I dadi salvati (z_att, z_dif) si
    combinano come z_forza = (z_att + z_dif)/√2 e z_stile = (z_att − z_dif)/√2,
    una rotazione ortonormale: la loro distribuzione non cambia.
    Ritorna (att, dif). Funziona su scalari e su array."""
    r = rho_effettivo(k_r)
    forza = r * (att + dif) + k * sigma_forza * (za + zd) / math.sqrt(2)
    stile = r * (att - dif) + k * sigma_stile * (za - zd) / math.sqrt(2)
    return (forza + stile) / 2, (forza - stile) / 2


def dispersione_attesa(sd0: float, sigma_asse: float, k: float, k_r: float, t: int) -> float:
    """Deviazione standard attesa fra squadre su un asse dopo t stagioni generate:
    ρ^(2t)·sd0² + (kσ)²·(1 − ρ^(2t))/(1 − ρ²); con ρ = 1, sd0² + t·(kσ)²."""
    r = rho_effettivo(k_r)
    v = (k * sigma_asse) ** 2
    if r >= 1.0:
        return math.sqrt(sd0 ** 2 + t * v)
    return math.sqrt(r ** (2 * t) * sd0 ** 2 + v * (1 - r ** (2 * t)) / (1 - r ** 2))


def sd_vere_assi(stima: StimaDinamica, stagione: int) -> tuple[float, float]:
    """Dispersione fra squadre delle forze vere su forza e stile in una stagione
    stimata: varianza campionaria delle stime meno l'errore standard medio al
    quadrato (covarianza di Laplace)."""
    i = stima.stagioni.index(stagione)
    C, L = np.asarray(stima.cov), stima.layout
    a, d = np.asarray(stima.att[i]), np.asarray(stima.dif[i])
    out = []
    for seg in (1.0, -1.0):
        se2 = []
        for j in range(len(stima.squadre)):
            ia, idf = L.att(i, j), L.dif(i, j)
            se2.append(C[ia, ia] + C[idf, idf] + 2 * seg * C[ia, idf])
        out.append(math.sqrt(max(float(np.var(a + seg * d, ddof=1)) - float(np.mean(se2)), 0.0)))
    return out[0], out[1]


class SimulazioneNonPossibile(ValueError):
    """Messaggio per l'interfaccia: che cosa manca e che cosa fare."""


class StagioneSottoTest(PermissionError):
    """La stagione richiesta è sotto test (o successiva a quella sotto test):
    forze, estrazioni e previsioni non si vedono né si modificano (403)."""


def controlla_visibile(stagione: int) -> None:
    """Unico controllo per pannello e simulazione. Anche le stagioni dopo
    quella sotto test sono nascoste: le loro forze partono dalle sue."""
    t = db.stagione_sotto_test()
    if t is not None and stagione >= t["stagione"]:
        raise StagioneSottoTest(
            f"La stagione {t['stagione']} è sotto test (pre-registrazione): forze, estrazioni e previsioni "
            f"della stagione {t['stagione']} e delle successive non sono visibili né modificabili finché la "
            "valutazione non è fatta. Si disattiva solo dopo la valutazione, con "
            f"python -m src.simulazione.sotto_test disattiva --stagione {t['stagione']} --valutazione <report>.")


class AutoreInCieco(PermissionError):
    """Autore in cieco sulla stagione sotto test: frequenze dei punteggi e
    storico nascosti per tutte le stagioni (403)."""


def controlla_non_cieco() -> None:
    """Per le viste che rivelano lo stile dei punteggi (frequenze osservate
    contro attese, storico): con l'autore in cieco sono chiuse per ogni stagione."""
    t = db.stagione_sotto_test()
    if t is not None and t.get("autore_cieco"):
        raise AutoreInCieco(
            f"Autore in cieco: la stagione {t['stagione']} è sotto test e l'autore non deve vedere lo stile dei "
            "punteggi prima di averla finita. Frequenze osservate contro attese e storico sono nascosti per tutte "
            "le stagioni finché la valutazione non è fatta (poi la stagione si disattiva con "
            f"python -m src.simulazione.sotto_test disattiva --stagione {t['stagione']} --valutazione <report>).")


def chiave_partita(stagione: int, competizione: str, giornata: str, casa: int, trasferta: int) -> str:
    return json.dumps(["partita", stagione, competizione, giornata, casa, trasferta], ensure_ascii=False)


def chiave_sorteggio(stagione: int, competizione: str, turno: str) -> str:
    return json.dumps(["sorteggio", stagione, competizione, turno], ensure_ascii=False)


def seme_sorteggio(seme: int, stagione: int, competizione: str, turno: str, tentativo: int) -> int:
    """Seme del sorteggio di un turno generato durante una simulazione: da
    identificativi stabili e dal tentativo, mai da hash() di Python."""
    testo = json.dumps([seme, stagione, competizione, turno, tentativo], ensure_ascii=False)
    return int.from_bytes(hashlib.sha256(testo.encode("utf-8")).digest()[:8], "little")


def sigma_deriva(stima: StimaDinamica) -> float:
    """Deviazione standard dell'innovazione per componente (att o dif) a una
    stagione: s·√φ, con s la scala dell'obiettivo non riscalato (s² = σ²/φ).
    Mai s·m: il moltiplicatore descrive una riorganizzazione avvenuta."""
    return float(stima.penalita.s * math.sqrt(stima.phi))


def estrai_z(seme: int, stagione: int, tentativo: int, squadre) -> dict[int, tuple[float, float]]:
    """Spostamenti normali standard (att, dif) per squadra, centrati sulla
    media delle squadre e riscalati di √(K/(K−1)), così che la varianza di
    ogni spostamento resti 1 dopo il centraggio. Squadre in ordine di id, seme
    da identificativi stabili."""
    if tentativo < 0 or seme < 0:
        raise ValueError("seme e tentativo sono interi non negativi")
    ordine = sorted(int(q) for q in squadre)
    k = len(ordine)
    if k < 2:
        raise ValueError("servono almeno due squadre")
    testo = json.dumps(["deriva", stagione, tentativo])
    parole = np.frombuffer(hashlib.sha256(testo.encode("utf-8")).digest(), dtype="<u4")
    g = np.random.Generator(np.random.PCG64(np.random.SeedSequence([int(seme), *map(int, parole)])))
    z = g.standard_normal((2, k))
    z = (z - z.mean(axis=1, keepdims=True)) * math.sqrt(k / (k - 1))
    return {q: (float(z[0, i]), float(z[1, i])) for i, q in enumerate(ordine)}


def parametri_livello(stima: StimaDinamica, rho: float = RHO_LIVELLO) -> dict:
    """Ritorno verso la media per μ: media storica μ̄, dispersione fra
    stagioni τ al netto della componente campionaria (momenti, covarianza di
    Laplace completa), innovazione τ·√(1−ρ²): la deviazione stazionaria è τ
    per costruzione."""
    mu = np.asarray(stima.mu, dtype=float)
    S = len(mu)
    V = np.asarray(stima.cov)[:S, :S]
    L = np.eye(S) - np.ones((S, S)) / S
    d = L @ mu
    tau2 = (float(d @ d) - float(np.trace(L @ V @ L.T))) / S
    tau = math.sqrt(max(tau2, 0.0))
    return {"mu_medio": float(mu.mean()), "tau": tau, "rho": rho, "sigma": tau * math.sqrt(1 - rho ** 2)}


def estrai_livello(seme: int, stagione: int, tentativo: int) -> float:
    """Dado del livello dei gol per una stagione (normale standard)."""
    testo = json.dumps(["deriva-livello", stagione, tentativo])
    parole = np.frombuffer(hashlib.sha256(testo.encode("utf-8")).digest(), dtype="<u4")
    return float(np.random.Generator(np.random.PCG64(np.random.SeedSequence([int(seme), *map(int, parole)])))
                 .standard_normal())


@dataclass
class RisolutoreForze:
    """Forze effettive per stagione, dalla stima corrente, da forze_squadra e
    dalla deriva. Lo usano il motore e il pannello, allo stesso modo."""
    stima: StimaDinamica
    stima_id: int
    righe: dict          # (stagione, squadra_id) → riga di forze_squadra
    deriva: dict         # stagione → cursore ed estrazione in uso
    _cache: dict = field(default_factory=dict, repr=False)

    @classmethod
    def da_db(cls, rec: dict | None = None) -> "RisolutoreForze":
        rec = rec if rec is not None else db.leggi_stima()
        if rec is None:
            raise SimulazioneNonPossibile("nessuna stima corrente: eseguire python -m src.simulazione.salva_stima")
        righe = {(int(r["stagione"]), int(r["squadra_id"])): r for r in db.leggi_forze()}
        return cls(stima_da_record(rec), int(rec["id"]), righe, db.leggi_deriva())

    @property
    def ultima_stimata(self) -> int:
        return max(self.stima.stagioni)

    @property
    def sigma(self) -> float:
        return sigma_deriva(self.stima)

    @property
    def assi(self) -> dict:
        """Deriva sugli assi: ρ, σ_forza, σ_stile e le dispersioni vere dell'ultima stagione stimata."""
        if "_assi" not in self._cache:
            sd_f, sd_s = sd_vere_assi(self.stima, self.ultima_stimata)
            if not sd_s >= SD_STILE_MINIMA:
                raise SimulazioneNonPossibile(
                    f"dispersione vera dello stile nella stagione {self.ultima_stimata} pari a {sd_s:.4f} "
                    f"(varianza stimata meno errore standard medio al quadrato), sotto la soglia "
                    f"{SD_STILE_MINIMA}: σ_stile della deriva non si può ricavare. Controlla la stima.")
            self._cache["_assi"] = {
                "rho": RHO_RICHIAMO, "sigma_forza": self.sigma * math.sqrt(2),
                "sigma_stile": sd_s * math.sqrt(1 - RHO_RICHIAMO ** 2),
                "sd_vera_forza": sd_f, "sd_vera_stile": sd_s, "stagione_riferimento": self.ultima_stimata}
        return self._cache["_assi"]

    @property
    def livello(self) -> dict:
        if "_livello" not in self._cache:
            self._cache["_livello"] = parametri_livello(self.stima)
        return self._cache["_livello"]

    def gol_attesi(self, stagione: int) -> float:
        """Gol attesi per partita a forze medie, con il campo di casa."""
        mu = self.risolvi(stagione)["mu"]
        return math.exp(mu + self.stima.h_att) + math.exp(mu - self.stima.h_dif)

    def risolvi(self, stagione: int) -> dict:
        """{att, dif: {squadra: valore}, mu, provenienza: {squadra: ...}, deriva}."""
        if stagione in self._cache:
            return self._cache[stagione]
        if stagione < min(self.stima.stagioni):
            raise SimulazioneNonPossibile(f"la stagione {stagione} precede la prima stimata")
        if stagione in self.stima.stagioni:
            i = self.stima.stagioni.index(stagione)
            att = {q: float(self.stima.att[i, j]) for j, q in enumerate(self.stima.squadre)}
            dif = {q: float(self.stima.dif[i, j]) for j, q in enumerate(self.stima.squadre)}
            mu, prov, deriva = float(self.stima.mu[i]), {q: "stimata" for q in att}, None
        else:
            prec = self.risolvi(stagione - 1)
            d = self.deriva.get(stagione)
            k = float(d["cursore"]) if d else 0.0
            k_r = float(d.get("cursore_richiamo", CURSORE_RICHIAMO_NEUTRO)) if d else CURSORE_RICHIAMO_NEUTRO
            ax = self.assi
            att, dif, prov = {}, {}, {}
            for q in prec["att"]:
                r = self.righe.get((stagione, q)) or {}
                za, zd = (r.get("z_att") or 0.0, r.get("z_dif") or 0.0) if d else (0.0, 0.0)
                att[q], dif[q] = passo_assi(prec["att"][q], prec["dif"][q], za, zd, k, k_r,
                                            ax["sigma_forza"], ax["sigma_stile"])
                prov[q] = "estratta" if d else "precedente"
            # livello: ritorno verso la media, μ_s = μ̄ + ρ(μ_{s−1} − μ̄) + k_l·σ_μ·z_l
            lv = self.livello
            k_l = float(d["cursore_livello"]) if d else 0.0
            z_l = float(d["z_livello"]) if d else 0.0
            mu = lv["mu_medio"] + lv["rho"] * (prec["mu"] - lv["mu_medio"]) + k_l * lv["sigma"] * z_l
            deriva = ({"estrazione_id": d["estrazione_id"], "tentativo": d["tentativo"], "cursore": k,
                       "cursore_livello": k_l, "z_livello": z_l, "cursore_richiamo": k_r,
                       "rho": rho_effettivo(k_r), "stagione_base": stagione - 1} if d else None)
        for q in att:
            r = self.righe.get((stagione, q)) or {}
            if r.get("att_manuale") is not None:
                att[q] = float(r["att_manuale"])
            if r.get("dif_manuale") is not None:
                dif[q] = float(r["dif_manuale"])
            if r.get("att_manuale") is not None or r.get("dif_manuale") is not None:
                prov[q] = "manuale"
        out = {"att": att, "dif": dif, "mu": mu, "provenienza": prov, "deriva": deriva}
        self._cache[stagione] = out
        return out

    def forze_stagione(self, stagione: int) -> ForzeStagione:
        r = self.risolvi(stagione)
        s = self.stima
        return ForzeStagione(r["mu"], s.h_att, s.h_dif, r["att"], r["dif"], s.tetto_rotazione,
                             s.c_rotazione, s.forma_rotazione)

    def descrizione(self, stagione: int) -> dict:
        """Che forze usa una stagione, da dichiarare nelle risposte."""
        r = self.risolvi(stagione)
        if stagione <= self.ultima_stimata:
            return {"stagione": stagione, "origine": "stima", "stima_id": self.stima_id}
        d = r["deriva"]
        out = {"stagione": stagione, "origine": "deriva", "stima_id": self.stima_id,
               "ultima_stagione_stimata": self.ultima_stimata, "estrazione": d,
               "livello": {"mu": r["mu"], "gol_attesi": self.gol_attesi(stagione), **self.livello}}
        if d is None:
            out["nota"] = (f"nessuna estrazione per la stagione {stagione}: forze della stagione {stagione - 1} "
                           f"richiamate verso il centro (×{RHO_RICHIAMO}, valore atteso, nessuna innovazione) e "
                           "livello dei gol al valore atteso del ritorno verso la media. Crea la stagione nel "
                           "pannello per estrarla.")
        return out


@dataclass
class ContestoMotore:
    motore: Motore
    forze_risolte: RisolutoreForze
    cursori: dict
    seme: int
    registro: RegistroSquadre

    @property
    def stima_id(self) -> int:
        return self.forze_risolte.stima_id

    def forze(self, stagione: int) -> ForzeStagione:
        return self.forze_risolte.forze_stagione(stagione)

    def parametri(self) -> dict:
        return {"stima_id": self.stima_id, "cursori": self.cursori, "seme": self.seme}

    def cursori_registro(self) -> dict:
        """Cursori della distribuzione e deriva in uso: ciò che il registro
        deve tenere per poter rifare una simulazione."""
        deriva = {str(s): {"estrazione_id": d["estrazione_id"], "cursore": d["cursore"],
                           "cursore_livello": d["cursore_livello"]}
                  for s, d in sorted(self.forze_risolte.deriva.items())}
        return {**self.cursori, "deriva": deriva}


def contesto_motore(cursori: dict | None = None, seme: int | None = None) -> ContestoMotore:
    """Motore alla posizione dei cursori sulla stima corrente (puntatore, mai
    un id scritto a mano), serie dei rigori dalle sole partite manuali."""
    rec = db.leggi_stima()
    try:
        modello, d = distribuzione_corrente(rec)
    except DistribuzioneAssente as exc:
        raise SimulazioneNonPossibile(str(exc)) from exc
    if cursori is None:
        cursori = db.leggi_impostazioni()            # posizione salvata dal pannello
    fuori = set(cursori or {}) - set(CURSORI_PREDEFINITI)
    if fuori:
        raise SimulazioneNonPossibile(f"cursori sconosciuti: {sorted(fuori)}")
    c = {**CURSORI_PREDEFINITI, **{k: float(v) for k, v in (cursori or {}).items()}}
    try:
        modello = modello.con_cursori(c["conteggi"], c["scarto"], c["eliminazioni"])
    except ValueError as exc:
        raise SimulazioneNonPossibile(str(exc)) from exc
    seme = SEME_PREDEFINITO if seme is None else int(seme)
    if seme < 0:
        raise SimulazioneNonPossibile("il seme è un intero non negativo")
    storico = carica_partite(db.leggi_partite_per_stima().to_dict("records"))
    motore = Motore(modello, d["supplementari"]["r"], d["supplementari"]["kappa_tie"],
                    SerieRigori.dallo_storico(storico))
    return ContestoMotore(motore, RisolutoreForze.da_db(rec), c, seme, RegistroSquadre.da_file())


def _neutro(riga: dict) -> bool:
    return str(riga.get("campo") or "").strip().casefold() == "neutro"


def simula_righe(ctx: ContestoMotore, righe: list[dict]) -> dict[int, tuple[str, int]]:
    """Esiti delle righe (id → (testo, tentativo)). Ogni partita prende il
    tentativo successivo della sua chiave. Un ritorno senza la sua andata fra
    le righe usa il risultato dell'andata scritto nel DB."""
    partite: dict[int, PartitaDaSimulare] = {}
    for r in righe:
        s, comp, g = int(r["stagione"]), str(r["Competizione"]), str(r["giornata"])
        try:
            casa, trasf = ctx.registro.id_di(r["squadra_casa"]), ctx.registro.id_di(r["squadra_trasferta"])
        except SquadraSconosciuta as exc:
            raise SimulazioneNonPossibile(f"squadra fuori registro nella partita {r['id']}: {exc}") from exc
        t = db.prossimo_tentativo(chiave_partita(s, comp, g, casa, trasf))
        try:
            partite[int(r["id"])] = ctx.forze(s).partita(s, comp, g, casa, trasf, _neutro(r), t)
        except KeyError as exc:
            raise SimulazioneNonPossibile(
                f"squadra senza forza nella stima corrente: {r['squadra_casa']} o {r['squadra_trasferta']}") from exc
    chiavi = {p.chiave for p in partite.values()}
    andate = {}
    for p in partite.values():
        if p.ritorno and p.chiave_andata not in chiavi:
            andate[p.chiave_andata] = _andata_scritta(ctx, p)
    esiti = ctx.motore.simula(list(partite.values()), ctx.seme, andate)
    return {i: (esiti[p.chiave].testo, p.tentativo) for i, p in partite.items()}


def _andata_scritta(ctx: ContestoMotore, p: PartitaDaSimulare) -> tuple[int, int]:
    g = giornata_andata(p.giornata)
    casa, trasf = ctx.registro.nome_di(p.trasferta), ctx.registro.nome_di(p.casa)
    for r in db.partite_giornata(p.stagione, p.competizione, g):
        if r["squadra_casa"] == casa and r["squadra_trasferta"] == trasf:
            testo = str(r["risultato"] or "").strip()
            if not testo:
                break
            try:
                return parse_risultato(testo).finale
            except RisultatoNonValido as exc:
                raise SimulazioneNonPossibile(
                    f"andata {casa}-{trasf} ({g}) con risultato non leggibile {testo!r}: correggila") from exc
    raise SimulazioneNonPossibile(f"il ritorno {ctx.registro.nome_di(p.casa)}-{ctx.registro.nome_di(p.trasferta)} "
                                  f"richiede l'andata ({g}) con un risultato: simula o scrivi prima l'andata")
