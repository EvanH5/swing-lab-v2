/* From Swing Lab's swings to the coach's rows (coach/engine.js): one club, one board, only numbers the club itself didn't doubt. */
import { api } from "../core/api.js";
import { S } from "../core/state.js";
import { speedOf, tempoOf } from "../ui/goalrows.js";
import { isV2, rangeOf } from "../ui/v2.js";
import { loadChecks, passedOf, read } from "./checks.js";
import { plan, recent } from "./engine.js";

const clubKey = (c) => String(c || "").toLowerCase().replace(/[\s-]+/g, "");
// The face counts only from a calibrated sensor: placed by the CAD alone it can be a steady 5 degrees off, and mixing the two looks like a habit.
/** The value, or null where the club doubted it (samples missing, an uncertain impact or top, older firmware: ui/v2.js rangeOf). */
const sure = (k, x, v) => (typeof v !== "number" || !isFinite(v) || (isV2(x) && rangeOf(k, x, v) === null) ? null : v);

function rowOf(x) {
  return { session: x.session, swing: x.swing, day: x.day, face: isV2(x) && x.v2_aligned === "cal" ? sure("face", x, x.v2_face_deg) : null,
    speed: isV2(x) ? sure("speed", x, speedOf(x)) : null, tempo: sure("tempo", x, tempoOf(x)), toe: null, high: null };
}

/** The clubs with swings, the latest one first: [{ key, club, board }]. A club's board is that of its latest swing. */
function clubsOf(all) {
  const out = new Map();
  for (const x of [...all].reverse()) if (x.club && !out.has(clubKey(x.club))) out.set(clubKey(x.club), { key: clubKey(x.club), club: x.club, board: isV2(x) ? "v2" : "v1" });
  return [...out.values()];
}

/** Everything the coach knows about a club: { club, checks, rows, ...plan() }, or null without a swing. key: "" = the latest club. */
async function coach(goals, key = "") {
  const clubs = clubsOf(S.all), club = clubs.find((c) => c.key === key) || clubs[0];
  if (!club) return null;
  const checks = await loadChecks(club.board), passed = passedOf(checks);
  const rows = S.all.filter((x) => clubKey(x.club) === club.key && isV2(x) === (club.board === "v2")).map(rowOf);
  if (passed.contact) {          // worked out swing by swing on the Mac, so only when it may be used, and only for the swings that count
    const now = recent(rows), by = {};
    await Promise.all([...new Set(now.map((r) => r.session))].map(async (n) => { by[n] = ((await read(`/api/strike/${encodeURIComponent(n)}`, 30)) || {}).swings || {}; }));
    for (const r of now) {
      const f = by[r.session][r.swing], at = f && f.hit === "yes" ? f.mark || (f.available && f.method !== "jolt" ? f : null) : null;
      if (at) { r.toe = at.toe; r.high = at.high; }
    }
  }
  return { club, clubs, checks, rows, ...plan(rows, { goals, passed }) };
}

export { clubsOf, coach, rowOf };
