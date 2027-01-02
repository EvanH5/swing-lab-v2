// The replay's club for /api/v2orient answers (JSON files), through static/replay/clubgeo.js: node replay_case.mjs clubgeo.mjs a.json …
// -> per file: how far the middle of the face is from its place at address at impact (m), whether its place was measured, and the face at impact (deg, + closed), as JSON (test_swingpath.py).
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const { axesAt, faceCentre, handsAt, divotOf, furthest, handsModel, qAt, readouts, toWorld, withAfter } = await import(pathToFileURL(process.argv[2]).href);
/** The face at an impact put half a millisecond after the last good reading, with and without an estimate after it, and where that begins. */
const held = (o) => {
  if (o.end_ms == null || !o.head_at) return null;
  const n = o.t_ms.length - 1, impact = o.t_ms[n] + 0.5, ev = { ...o.events, impact }, was = { ...o, events: ev };
  const after = { t_ms: [0.5, 2, 4].map((t) => o.t_ms[n] + t), q: [0, 0, 0].map(() => o.q[0]), head_at: [1, 2, 3].map((x) => [x, 0, 0]) }, j = withAfter({ ...was, after });
  return { off: Math.abs(readouts(j, qAt(j, impact)).face_deg - readouts(was, qAt(was, impact)).face_deg) + Math.hypot(...handsAt(j, impact).map((v, k) => v - handsAt(was, impact)[k])),
    from: j.est_from - impact, n: j.t_ms.length - o.t_ms.length, plain: withAfter(was) === was };
};
console.log(JSON.stringify(process.argv.slice(3).map((f) => {
  const o = JSON.parse(readFileSync(f, "utf8")), at = (t) => toWorld(o, axesAt(o, qAt(o, t)), faceCentre(o)).map((v, k) => v + handsAt(o, t)[k]);
  const a = at(o.t_ms[0]), b = at(o.events.impact), c = at(o.events.top);
  return { off: Math.hypot(...a.map((v, k) => v - b[k])), top: c[2] - a[2], measured: handsModel(o).measured, face: readouts(o, qAt(o, o.events.impact)).face_deg, held: held(o),
    divots: [[true, 3, 2.8], [true, 1.9, 2], [true, 3, null], [true, -3, -3], [false, 3, 2.8], [true, 3, 2.8, null], [true, 6, 6, 1.4]].map(([hit, descent_deg, low_point_in, tee_in = 0]) => divotOf({ ...o, hit, descent_deg, low_point_in, tee_in, rise_m: (tee_in || 0) * 0.0254 })), stays: furthest([-1, 0.1, 0.4, 0.2, -0.3]), way: [o.hit, o.descent_deg, o.low_point_in] };
})));
