/* The coaching engine: finds patterns across a golfer's swings with one club and picks the one to work on.
 *
 * Pure functions, no page and no server, so they can be tested on made-up golfers (web/test/test_coach.py).
 *   plan(rows, { goals, passed }) -> { focus, others, looked, waiting, counts }
 * rows:   oldest first, { day, face, speed, tempo, toe, high }: degrees (+ closed), mph, ratio, mm from the middle of
 *         the face (+ toe, + up); null where a number is missing or the club itself doubted it (coach/data.js).
 * passed: { face, contact, speed, tempo } -> true once that number has been checked against a reference (coach/checks.js).
 *
 * A pattern is only looked for when every number it needs has passed. A pattern that isn't looked for is never named with
 * what it would have said. Each one must be larger than chance (SURE standard errors) and large enough to matter.
 */
import { DRILLS } from "./drills.js";

const RECENT = 30, DAYS = 60;          // the swings that count: the last 30, none more than 60 days older than the newest
const LEAST = 10, PAIRS = 20;          // swings needed for a pattern in one number, and in two at once
const SURE = 2.6;                      // standard errors: about 1 in 100 by chance
const SOLID = 10, OFF = 5;             // mm: a solid hit (as in ui/strikemap.js), and an average that far out is a habit
const LAST = 10, DONE = 7;             // "done" is 7 of the last 10

const isNum = (v) => typeof v === "number" && isFinite(v);
const mean = (a) => a.reduce((p, q) => p + q, 0) / a.length;
const sd = (a) => { const m = mean(a); return Math.sqrt(a.reduce((p, v) => p + (v - m) ** 2, 0) / Math.max(1, a.length - 1)); };
const se = (a) => sd(a) / Math.sqrt(a.length);
const share = (a, test) => a.filter(test).length / a.length;
const r1 = (v) => (Math.round(Math.abs(v) * 10) / 10).toFixed(1);
const of = (a, test) => `${a.filter(test).length} of ${a.length}`;
/** Is this spread larger than `limit` for sure? The spread of n swings is itself only known to about 1 / sqrt(2 n). */
const wider = (a, limit) => sd(a) * (1 - 1.65 / Math.sqrt(2 * (a.length - 1))) > limit;
/** Two groups whose averages differ by at least `least`, and by more than chance. */
const apart = (a, b, least) => { const d = mean(a) - mean(b); return d >= least && d > SURE * Math.hypot(se(a), se(b)); };

/** Does y rise with x by more than chance? (the usual test on their correlation) */
const rises = (x, y) => {
  const a = mean(x), b = mean(y), sum = (f) => x.reduce((p, _, i) => p + f(x[i] - a, y[i] - b), 0), r = sum((u, v) => u * v) / Math.sqrt(sum((u) => u * u) * sum((_, v) => v * v) || 1);
  return r >= 1 || r * Math.sqrt((x.length - 2) / (1 - r * r)) > SURE;
};

/** The swings the coach looks at: rows, oldest first -> the recent ones. */
function recent(rows) {
  const last = rows[rows.length - 1];
  if (!last) return [];
  const from = new Date(last.day + "T12:00").getTime() - DAYS * 864e5;
  return rows.filter((r) => new Date(r.day + "T12:00").getTime() >= from).slice(-RECENT);
}

const inFace = (g) => (r) => (isNum(r.face) ? Math.abs(r.face) <= g.face_tol_deg : null);
const inTempo = (g) => (r) => (isNum(r.tempo) ? Math.abs(r.tempo / g.tempo_ratio - 1) * 100 <= g.tempo_tol_pct : null);
const inSpot = (r) => (isNum(r.toe) && isNum(r.high) ? Math.hypot(r.toe, r.high) <= SOLID : null);

/**
 * PATTERNS: id, needs (numbers), weight (how much it matters for the shot: face and contact first, the order the user
 * chose for the tips), find(rows, goals) -> null or { size: 0..1 (share of swings it spoils), title, says, metric, hit, aim, drill }.
 * hit(row) -> true / false / null (can't tell): what the last ten are judged on; aim: the same in words.
 */
const PATTERNS = [
  { id: "face-side", needs: ["face"], weight: 1, find(rows, g) {
    const a = rows.filter((r) => isNum(r.face)).map((r) => r.face), tol = g.face_tol_deg;
    if (a.length < LEAST) return null;
    const m = mean(a);
    if (Math.abs(m) < Math.max(1, tol / 2) || Math.abs(m) < SURE * se(a)) return null;
    const way = m > 0 ? "closed" : "open";
    return { size: share(a, (v) => Math.abs(v) > tol), title: `The face comes in ${way}`, metric: "face", hit: inFace(g), aim: `inside ±${tol}°`, drill: DRILLS["face-" + way],
      says: `On average it pointed ${r1(m)}° ${way} at impact, and ${of(a, (v) => Math.abs(v) > tol)} swings were outside your ±${tol}° goal.` };
  } },
  { id: "face-spread", needs: ["face"], weight: 1, find(rows, g) {
    const a = rows.map((r) => r.face).filter(isNum), tol = g.face_tol_deg;
    if (a.length < LEAST || !wider(a, tol * 0.8)) return null;          // then about 1 in 5 or more miss the goal, even around square
    return { size: share(a, (v) => Math.abs(v) > tol), title: "The face changes from swing to swing", metric: "face", hit: inFace(g), aim: `inside ±${tol}°`, drill: DRILLS["face-spread"],
      says: `Two of three swings came within ${r1(sd(a))}° of your average, and ${of(a, (v) => Math.abs(v) > tol)} were outside your ±${tol}° goal.` };
  } },
  ...[["toe", "contact-side"], ["high", "contact-height"]].map(([k, id]) => ({ id, needs: ["contact"], weight: 0.95, find(rows) {
    const hits = rows.filter((r) => inSpot(r) !== null), a = hits.map((r) => r[k]);
    if (a.length < LEAST) return null;
    const m = mean(a);
    if (Math.abs(m) < OFF || Math.abs(m) < SURE * se(a)) return null;
    const [title, where, drill] = k === "toe" ? (m > 0 ? ["You hit it toward the toe", "toward the toe", "toe"] : ["You hit it toward the heel", "toward the heel", "heel"])
      : m > 0 ? ["You hit it high on the face", "above the middle", "high"] : ["You hit it low on the face", "below the middle", "low"];
    return { size: share(hits, (r) => !inSpot(r)), title, metric: k, hit: inSpot, aim: `within ${SOLID} mm of the middle`, drill: DRILLS[drill],
      says: `On average the hit was ${Math.round(Math.abs(m))} mm ${where}. ${of(hits, inSpot)} were solid, within ${SOLID} mm of the middle.` };
  } })),
  { id: "contact-spread", needs: ["contact"], weight: 0.9, find(rows) {
    const hits = rows.filter((r) => inSpot(r) !== null);
    if (hits.length < LEAST) return null;
    const p = share(hits, inSpot);
    if (p + 1.65 * Math.sqrt((p * (1 - p)) / hits.length) >= DONE / LAST) return null;
    return { size: 1 - p, title: "The hits are spread over the face", metric: "off", hit: inSpot, aim: `within ${SOLID} mm of the middle`, drill: DRILLS["contact-spread"],
      says: `${of(hits, inSpot)} were solid, within ${SOLID} mm of the middle, and the rest went to no one side.` };
  } },
  { id: "speed-costs-face", needs: ["speed", "face"], weight: 0.95, find(rows, g) {
    const a = rows.filter((r) => isNum(r.speed) && isNum(r.face)).sort((p, q) => p.speed - q.speed);
    if (a.length < PAIRS) return null;
    const third = Math.floor(a.length / 3), slow = a.slice(0, third), fast = a.slice(-third), off = (r) => Math.abs(r.face);
    if (mean(fast.map((r) => r.speed)) < 1.04 * mean(slow.map((r) => r.speed)) || mean(fast.map(off)) - mean(slow.map(off)) < 1 || !rises(a.map((r) => r.speed), a.map(off))) return null;
    const top = Math.round(fast[0].speed);
    return { size: share(fast, (r) => off(r) > g.face_tol_deg), title: "Your fastest swings cost you the face", metric: "face", hit: (r) => (isNum(r.speed) && r.speed >= fast[0].speed ? inFace(g)(r) : null), aim: `at ${top} mph or more inside ±${g.face_tol_deg}°`, drill: DRILLS["speed-costs-face"],
      says: `Above ${top} mph the face was ${r1(mean(fast.map(off)))}° off square on average. In your slowest third it was ${r1(mean(slow.map(off)))}°.` };
  } },
  { id: "speed-fades", needs: ["speed"], weight: 0.75, find(rows, g, all) {          // the whole last day, also past the last 30
    const day = rows.length ? rows[rows.length - 1].day : "", a = all.filter((r) => r.day === day && isNum(r.speed)).map((r) => r.speed);
    if (a.length < 12) return null;
    const third = Math.floor(a.length / 3), first = a.slice(0, third), end = a.slice(-third), drop = mean(first) - mean(end);
    if (!apart(first, end, 0.04 * mean(first))) return null;
    const floor = 0.96 * mean(first);
    return { size: Math.min(1, share(end, (v) => v < floor)), title: "You slow down as the session goes on", metric: "speed", hit: (r) => (r.day === day && isNum(r.speed) ? r.speed >= floor : null), aim: `at ${Math.ceil(floor)} mph or more`, drill: DRILLS["speed-fades"],
      says: `The last ${end.length} swings of the day averaged ${r1(mean(end))} mph, ${r1(drop)} mph under the first ${first.length}.` };
  } },
  { id: "tempo-side", needs: ["tempo"], weight: 0.7, wants: "tempo_confirmed", find(rows, g) {
    const a = rows.map((r) => r.tempo).filter(isNum), goal = g.tempo_ratio, tol = g.tempo_tol_pct / 100;
    if (a.length < LEAST) return null;
    const m = mean(a);
    if (Math.abs(m / goal - 1) < tol || Math.abs(m - goal) < SURE * se(a)) return null;
    const quick = m < goal;
    return { size: share(a, (v) => Math.abs(v / goal - 1) > tol), title: quick ? "Your backswing is quick for your tempo goal" : "Your backswing is long for your tempo goal", metric: "tempo", hit: inTempo(g), aim: `within ${g.tempo_tol_pct} % of ${goal} to 1`, drill: DRILLS[quick ? "tempo-quick" : "tempo-long"],
      says: `Back took ${m.toFixed(2)} times as long as down on average. Your goal is ${goal} to 1.` };
  } },
  { id: "tempo-spread", needs: ["tempo"], weight: 0.65, find(rows, g) {
    const a = rows.map((r) => r.tempo).filter(isNum);
    if (a.length < LEAST || !wider(a, (mean(a) * g.tempo_tol_pct * 0.8) / 100)) return null;
    const m = mean(a), near = (v) => Math.abs(v / m - 1) * 100 <= g.tempo_tol_pct;
    return { size: 1 - share(a, near), title: "Your tempo changes from swing to swing", metric: "tempo", hit: (r) => (isNum(r.tempo) ? near(r.tempo) : null), aim: `within ${g.tempo_tol_pct} % of your usual ${m.toFixed(2)} to 1`, drill: DRILLS["tempo-spread"],
      says: `It ran from ${Math.min(...a).toFixed(2)} to ${Math.max(...a).toFixed(2)} to 1. ${of(a, near)} swings were within ${g.tempo_tol_pct} % of your usual ${m.toFixed(2)}.` };
  } },
];

/** The last ten swings that can be judged, oldest first: [{ row, ok }]. */
const lastTen = (rows, hit) => rows.map((row) => ({ row, ok: hit(row) })).filter((e) => e.ok !== null).slice(-LAST);

/**
 * focus:   the one thing to work on, or null; it carries `last` (lastTen), `need` (DONE) and `id`.
 * others:  what else was found, most important first (for later).
 * counts:  how many of the recent swings have each number.
 * looked:  ids of the patterns that were looked for. waiting: ids that need a number that hasn't passed, or the tempo goal confirmed.
 */
function plan(rows, { goals, passed }) {
  const now = recent(rows), looked = [], waiting = [], found = [];
  for (const p of PATTERNS) {
    if (!p.needs.every((k) => passed[k]) || (p.wants && !goals[p.wants])) { waiting.push(p.id); continue; }
    looked.push(p.id);
    const f = p.find(now, goals, rows);
    if (!f || f.size < 1 - DONE / LAST) continue;          // it spoils too few swings to be worth a tip
    const last = lastTen(now, f.hit);
    if (last.filter((e) => e.ok).length >= last.length * (DONE / LAST)) continue;          // already where it should be
    found.push({ id: p.id, score: p.weight * f.size, last, need: DONE, ...f });
  }
  const has = { face: (r) => isNum(r.face), contact: (r) => inSpot(r) !== null, speed: (r) => isNum(r.speed), tempo: (r) => isNum(r.tempo) };
  const counts = Object.fromEntries(Object.entries(has).map(([k, t]) => [k, now.filter(t).length]));
  found.sort((a, b) => b.score - a.score);
  return { swings: now, focus: found[0] || null, others: found.slice(1), looked, waiting, counts };
}

export { DONE, LAST, LEAST, PATTERNS, SOLID, plan, recent };
