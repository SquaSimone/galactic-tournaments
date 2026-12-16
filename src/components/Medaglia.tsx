// Medaglie delle onorificenze, disegnate in SVG. La forma dice la famiglia,
// il metallo il livello; la "prima assoluta" è più grande e ha un anello.
import { useId } from "react";

export type Famiglia =
  | "stagione" | "ranking" | "collezione" | "specialista" | "podio" | "imbattibile" | "scalata" | "qualificazione"
  | "serie_vittorie" | "serie_imbattibilita";
export type Livello = "bronzo" | "argento" | "oro" | "diamante";

const METALLO: Record<Livello, [string, string, string]> = {
  bronzo: ["#f3c08f", "#cd7f32", "#6e4119"],
  argento: ["#ffffff", "#cbd5e1", "#5b6676"],
  oro: ["#fff4b8", "#f5c542", "#9a5b06"],
  diamante: ["#f0fdff", "#8be9f7", "#0e6f86"],
};

const NASTRO: Record<Famiglia, string> = {
  stagione: "#0891b2",
  ranking: "#7c3aed",
  collezione: "#d97706",
  specialista: "#059669",
  podio: "#e11d48",
  imbattibile: "#1d4ed8",
  scalata: "#65a30d",
  qualificazione: "#c026d3",
  serie_vittorie: "#ca8a04",
  serie_imbattibilita: "#0f766e",
};

/** Colore del nastro dello specialista, una competizione per colore. */
export const NASTRO_COMPETIZIONE: Record<string, string> = {
  "galactic league": "#2563eb",
  "galactic cup": "#16a34a",
  "Kings League": "#9333ea",
  "galactic champions cup": "#0ea5e9",
  "intergalactic supercup": "#f59e0b",
  cup: "#db2777",
  "galactic silver cup": "#94a3b8",
};

function ottagono(cx: number, cy: number, r: number) {
  return Array.from({ length: 8 }, (_, i) => {
    const a = Math.PI / 8 + (i * Math.PI) / 4;
    return `${(cx + r * Math.cos(a)).toFixed(2)},${(cy + r * Math.sin(a)).toFixed(2)}`;
  }).join(" ");
}

export const NOME_LIVELLO: Record<Livello, string> = {
  bronzo: "Bronzo", argento: "Argento", oro: "Oro", diamante: "Diamante",
};

function stella(cx: number, cy: number, r: number, ri: number) {
  return Array.from({ length: 10 }, (_, i) => {
    const a = -Math.PI / 2 + (i * Math.PI) / 5;
    const rr = i % 2 ? ri : r;
    return `${(cx + rr * Math.cos(a)).toFixed(2)},${(cy + rr * Math.sin(a)).toFixed(2)}`;
  }).join(" ");
}

function esagono(cx: number, cy: number, r: number) {
  return Array.from({ length: 6 }, (_, i) => {
    const a = -Math.PI / 2 + (i * Math.PI) / 3;
    return `${(cx + r * Math.cos(a)).toFixed(2)},${(cy + r * Math.sin(a)).toFixed(2)}`;
  }).join(" ");
}

/** `grande`: prima assoluta nell'albo (più grande, con il cerchio e il bagliore);
 *  `anello`: solo il cerchio, alla dimensione normale (prima assoluta in bacheca). */
export function Medaglia({ famiglia, livello, grande = false, anello = false, sigla, titolo, nastro }: {
  famiglia: Famiglia; livello: Livello; grande?: boolean; anello?: boolean; sigla?: string; titolo?: string;
  nastro?: string;
}) {
  const coloreNastro = nastro ?? NASTRO[famiglia];
  const id = useId().replace(/:/g, "");
  const [chiaro, medio, scuro] = METALLO[livello];
  const lato = grande ? 64 : 42;
  const g = `url(#m${id})`;
  const cx = 32, cy = 50;
  return (
    <svg width={lato} height={lato * 1.25} viewBox="0 0 64 80" role="img" aria-label={titolo}
      style={grande ? { filter: `drop-shadow(0 0 6px ${medio})` } : undefined}>
      {titolo && <title>{titolo}</title>}
      <defs>
        <linearGradient id={`m${id}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor={chiaro} />
          <stop offset="0.55" stopColor={medio} />
          <stop offset="1" stopColor={scuro} />
        </linearGradient>
      </defs>
      {/* nastro */}
      <polygon points="20,0 30,0 34,26 26,30" fill={coloreNastro} />
      <polygon points="44,0 34,0 30,26 38,30" fill={coloreNastro} opacity="0.8" />
      {(grande || anello) && (
        <circle cx={cx} cy={cy} r="29" fill="none" stroke={grande ? chiaro : "#fcd34d"}
          strokeWidth={grande ? 1.5 : 2.5} strokeDasharray={grande ? "3 2" : undefined} />
      )}
      {famiglia === "stagione" && (
        <g>
          <circle cx={cx} cy={cy} r="22" fill={g} stroke={scuro} strokeWidth="1.5" />
          <circle cx={cx} cy={cy} r="16" fill="none" stroke={scuro} strokeWidth="0.8" opacity="0.7" />
          {[-1, 1].map((v) =>
            [0, 1, 2, 3].map((i) => (
              <ellipse key={`${v}${i}`} cx={cx + v * (11 - i * 0.5)} cy={cy + 6 - i * 5} rx="2" ry="4"
                fill={scuro} opacity="0.55" transform={`rotate(${v * (25 + i * 12)} ${cx + v * (11 - i * 0.5)} ${cy + 6 - i * 5})`} />
            )),
          )}
          <polygon points={stella(cx, cy, 6, 2.6)} fill={chiaro} stroke={scuro} strokeWidth="0.6" />
        </g>
      )}
      {famiglia === "ranking" && (
        <g>
          <polygon points={stella(cx, cy, 25, 11)} fill={g} stroke={scuro} strokeWidth="1.5" strokeLinejoin="round" />
          <polygon points={stella(cx, cy, 12, 5.5)} fill="none" stroke={scuro} strokeWidth="0.8" opacity="0.6" />
        </g>
      )}
      {famiglia === "collezione" && (
        <g>
          <polygon points={esagono(cx, cy, 23)} fill={g} stroke={scuro} strokeWidth="1.5" strokeLinejoin="round" />
          {Array.from({ length: 6 }, (_, i) => {
            const a = -Math.PI / 2 + (i * Math.PI) / 3;
            return <circle key={i} cx={cx + 13 * Math.cos(a)} cy={cy + 13 * Math.sin(a)} r="3" fill={scuro} opacity="0.65" />;
          })}
          <circle cx={cx} cy={cy} r="4" fill={chiaro} stroke={scuro} strokeWidth="0.6" />
        </g>
      )}
      {famiglia === "specialista" && (
        <g>
          <path d={`M${cx - 20} ${cy - 22} H${cx + 20} V${cy - 2} Q${cx + 20} ${cy + 18} ${cx} ${cy + 26} Q${cx - 20} ${cy + 18} ${cx - 20} ${cy - 2} Z`}
            fill={g} stroke={scuro} strokeWidth="1.5" strokeLinejoin="round" />
          <text x={cx} y={cy + 4} textAnchor="middle" fontSize={sigla && sigla.length > 3 ? 9 : 12} fontWeight="800"
            fill={scuro} fontFamily="system-ui, sans-serif">{sigla ?? ""}</text>
        </g>
      )}
      {famiglia === "podio" && (
        <g>
          <rect x={cx - 22} y={cy - 22} width="44" height="44" rx="12" fill={g} stroke={scuro} strokeWidth="1.5" />
          {/* gradini 2 - 1 - 3 */}
          <rect x={cx - 17} y={cy + 1} width="11" height="12" fill={scuro} opacity="0.6" />
          <rect x={cx - 5.5} y={cy - 6} width="11" height="19" fill={scuro} opacity="0.75" />
          <rect x={cx + 6} y={cy + 5} width="11" height="8" fill={scuro} opacity="0.5" />
          <polygon points={stella(cx, cy - 13, 4.5, 2)} fill={chiaro} stroke={scuro} strokeWidth="0.6" />
        </g>
      )}
      {famiglia === "imbattibile" && (
        <g>
          {/* ottagono con una torre: nessuno è passato */}
          <polygon points={ottagono(cx, cy, 24)} fill={g} stroke={scuro} strokeWidth="1.5" strokeLinejoin="round" />
          <path d={`M${cx - 11} ${cy + 13} V${cy - 7} h4 v-5 h4 v5 h6 v-5 h4 v5 h4 V${cy + 13} Z`}
            fill={scuro} opacity="0.7" />
          <rect x={cx - 3} y={cy + 4} width="6" height="9" rx="3" fill={chiaro} />
        </g>
      )}
      {famiglia === "scalata" && (
        <g>
          {/* tre frecce verso l'alto */}
          <circle cx={cx} cy={cy} r="22" fill={g} stroke={scuro} strokeWidth="1.5" />
          {[0, 1, 2].map((i) => (
            <polyline key={i} points={`${cx - 11},${cy + 13 - i * 9} ${cx},${cy + 3 - i * 9} ${cx + 11},${cy + 13 - i * 9}`}
              fill="none" stroke={i === 2 ? chiaro : scuro} strokeWidth="4" strokeLinecap="round" strokeLinejoin="round"
              opacity={i === 2 ? 1 : 0.45 + i * 0.2} />
          ))}
        </g>
      )}
      {famiglia === "qualificazione" && (
        <g>
          {/* disco con una coppa */}
          <circle cx={cx} cy={cy} r="22" fill={g} stroke={scuro} strokeWidth="1.5" />
          <path d={`M${cx - 10} ${cy - 13} H${cx + 10} V${cy - 6} Q${cx + 10} ${cy + 4} ${cx} ${cy + 5} Q${cx - 10} ${cy + 4} ${cx - 10} ${cy - 6} Z`}
            fill={scuro} opacity="0.7" />
          <rect x={cx - 2} y={cy + 5} width="4" height="5" fill={scuro} opacity="0.7" />
          <rect x={cx - 7} y={cy + 10} width="14" height="4" rx="1" fill={scuro} opacity="0.7" />
          <path d={`M${cx - 10} ${cy - 10} q-6 0 -5 5 q1 5 6 5 M${cx + 10} ${cy - 10} q6 0 5 5 q-1 5 -6 5`}
            fill="none" stroke={scuro} strokeWidth="1.6" opacity="0.7" />
        </g>
      )}
      {famiglia === "serie_vittorie" && (
        <g>
          {/* disco con un fulmine: una vittoria dietro l'altra */}
          <circle cx={cx} cy={cy} r="22" fill={g} stroke={scuro} strokeWidth="1.5" />
          <polygon points={`${cx + 4},${cy - 16} ${cx - 9},${cy + 2} ${cx - 1},${cy + 2} ${cx - 4},${cy + 16} ${cx + 9},${cy - 3} ${cx + 1},${cy - 3}`}
            fill={scuro} opacity="0.75" stroke={chiaro} strokeWidth="0.8" strokeLinejoin="round" />
        </g>
      )}
      {famiglia === "serie_imbattibilita" && (
        <g>
          {/* quadrato arrotondato con una catena: nessun anello si spezza */}
          <rect x={cx - 22} y={cy - 22} width="44" height="44" rx="14" fill={g} stroke={scuro} strokeWidth="1.5" />
          {[-10, 0, 10].map((dx) => (
            <ellipse key={dx} cx={cx + dx} cy={cy} rx="7.5" ry="5" fill="none" stroke={scuro} strokeWidth="3" opacity="0.75" />
          ))}
        </g>
      )}
      {livello === "diamante" && (
        <g fill="#ffffff">
          <polygon points={stella(cx + 15, cy - 16, 4, 1)} />
          <polygon points={stella(cx - 16, cy + 14, 3, 0.8)} />
        </g>
      )}
    </svg>
  );
}
