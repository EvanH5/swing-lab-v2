// How far off a v2 swing's numbers may be. On its own so that the phone app's replay can take it along with the ball flight (app/swing_lab_app/replay).
import { isNum } from "./fmt.js";
import { V2_RANGES } from "./ranges.js";

const isV2 = (x) => x && x.board === "v2";
const V2_1MS = { tempo: "v2_ratio_1ms", backswing: "v2_backswing_1ms", downswing: "v2_downswing_1ms" };
// What this club's own tests of 2026-12-31 gave, where that is wider than the simulated range: wide enough for every swing in them. Speed: 15 swings
// against a Rapsodo (largest 2.3 %). Tempo: 12 on 240 fps video (largest 2.2 %). Face: only against the way 9 plastic balls set off (largest 4.1 deg),
// so not a real check of it; that needs a launch monitor. The path's is in swinglab/swingpath.py, the shot's in flight/shot.js.
const TESTED = { speed: 2.5, tempo: 2.5, face: 5 };
/** How far off a v2 number may be, in its own unit (TESTED, or else simulated: core/ranges.js). null = no range: v1, a tempo from the older
 *  5 ms method, a number the board calls uncertain, samples missing before impact, or firmware before the simulated 0.9.1.
 *  The app has the same rules (lib/logic/goals.dart). */
function rangeOf(k, x, v) {
  const r = V2_RANGES[k], time = V2_1MS[k];
  if (!r || !isV2(x) || !isNum(v)) return null;
  const fw = /swing_lab_v2 (\d+)\.(\d+)\.(\d+)/.exec(x.fw || "");
  if (fw && fw[1] * 1e6 + fw[2] * 1e3 + +fw[3] < 9001) return null;
  const doubt = String(x.v2_uncertain || "");
  if (time && (!isNum(x[time]) || doubt.includes("tempo"))) return null;
  if (!time && k !== "loft" && k !== "lie" && (doubt.includes("impact") || x.v2_gap_bridged_ms > 0)) return null;
  const size = Math.max(x.v2_aligned === "cad" ? r[2] : r[1], TESTED[k] || 0);
  return r[0] === "pct" ? Math.abs(v) * size / 100 : size;
}

export { TESTED, isV2, rangeOf };
