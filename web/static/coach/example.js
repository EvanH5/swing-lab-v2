/* Made-up golfers, so the coach can be seen before its tips unlock (#/coach?example=face). Never mixed with real swings. */
import { plan } from "./engine.js";

const EXAMPLES = { face: ["Open face", { face: -3.4 }], contact: ["Toe hits", { toe: 11 }], speed: ["Tiring", { fade: 9 }], tempo: ["Quick backswing", { tempo: 2.55 }] };

/** The same golfer every time: 33 swings on 3 days. */
function exampleRows(kind) {
  const o = EXAMPLES[kind][1], rows = [];
  let seed = 7;
  const u = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; }, n = () => Math.sqrt(-2 * Math.log(u() + 1e-12)) * Math.cos(2 * Math.PI * u());
  for (const [d, day] of ["2027-01-09", "2027-01-12", "2027-01-16"].entries()) for (let i = 0; i < [8, 10, 15][d]; i++)
    rows.push({ day, face: (o.face || 0) * (1.15 - 0.15 * d) + 1.1 * n(), speed: 74 + 1.2 * n() - ((o.fade || 0) * i) / 15, tempo: (o.tempo || 3) * (1 + 0.035 * n()), toe: (o.toe || 0) + 4 * n(), high: 4 * n() });
  return rows;
}
function example(kind, goals) {
  const rows = exampleRows(kind);
  return { rows, ...plan(rows, { goals: { ...goals, tempo_ratio: 3, tempo_tol_pct: 8, face_tol_deg: 2, tempo_confirmed: true }, passed: { face: true, contact: true, speed: true, tempo: true } }) };
}

export { EXAMPLES, example, exampleRows };
