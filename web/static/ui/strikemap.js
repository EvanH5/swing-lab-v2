// The clubface seen from the front, and a day's hits on it: where each foam ball or rubber tee was met, felt by the club
// (GET /api/strike/<session>, swinglab/strike.py) or marked by the player. Pressing one opens its swing.
import { api } from "../core/api.js";
import { h, s } from "../core/dom.js";
import { f0, f1, isNum, mean } from "../core/fmt.js";
import { dayName, swingHref } from "../core/state.js";
import { isV2 } from "./v2.js";

/** The face, a right-hander's: toe on the left. 1 unit = 1 mm from its middle, + = toward the heel and down. */
function faceArt(attrs) {
  let grooves = "";
  for (let y = 18; y > -23; y -= 4.6) grooves += `M${y > -8 ? 24 : 24 - (-8 - y) * 2.7} ${y}H${y < -16 ? -22 : -26}`;
  return s("svg", { viewBox: "-46 -52 112 84", class: "face-pad", ...attrs },
    s("path", { class: "face-metal", d: "M40 23C20 26 -14 26 -26 23C-36 20 -40 8 -38 -6C-36 -20 -30 -29 -20 -28L30 -9C36 -8 39 -12 41 -18L51 -48L63 -44L51 6C49 16 46 22 40 23Z" }),
    s("path", { class: "face-grooves", d: grooves }), s("path", { class: "face-mid", d: "M-4 0H4M0 -4V4" }),
    s("text", { class: "face-t", x: -44, y: 31 }, "toe"), s("text", { class: "face-t", x: 50, y: 31 }, "heel"));
}

/** { toe, high } (mm) in words. */
function spotWords({ toe, high }) {
  const a = Math.round(toe), b = Math.round(high);
  return !a && !b ? "middle" : [a ? `${Math.abs(a)} mm toward the ${a > 0 ? "toe" : "heel"}` : "", b ? `${Math.abs(b)} mm ${b > 0 ? "high" : "low"}` : ""].filter(Boolean).join(", ");
}

const SOLID = 10;                    // mm from the middle that counts as solid: a choice, about as fine as the spot is known (±9)
/** A distance from the middle (mm) in words. */
const offMiddle = (mm) => (mm <= SOLID ? "Solid: close to the middle" : mm <= 2 * SOLID ? "A little off the middle" : "Well off the middle");

/** strikeMap(swings) -> a promise of an element, or of null when no hit of the day could be placed. */
async function strikeMap(sw) {
  const v2 = sw.filter(isV2), by = {};
  await Promise.all([...new Set(v2.map((x) => x.session))].map(async (n) => { by[n] = (await api(`/api/strike/${encodeURIComponent(n)}`)).swings || {}; }));
  const jolt = (r) => r.method === "jolt" && r.available && !r.video;         // the club's own estimate; the player's mark is on the swing's page
  const all = v2.map((x, i) => ({ x, n: i + 1, r: by[x.session][x.swing] })).filter((e) => e.r && e.r.hit === "yes");
  const hits = all.map((e) => ({ ...e, at: e.r.video || !jolt(e.r) ? e.r.mark || e.r.video || (e.r.available ? e.r : null) : e.r })).filter((e) => e.at);
  if (!hits.length) return null;
  const mid = { toe: mean(hits.map((e) => e.at.toe)), high: mean(hits.map((e) => e.at.high)) };
  const off = hits.map((e) => Math.hypot(e.at.toe - mid.toe, e.at.high - mid.high)).sort((a, b) => a - b);
  const tees = hits.filter((e) => e.r.what === "tee").length, balls = hits.filter((e) => e.r.what === "foam").length, unsure = hits.filter((e) => !e.r.what && e.r.method !== "jolt").length, lost = all.length - hits.length, solid = hits.filter((e) => Math.hypot(e.at.toe, e.at.high) <= SOLID).length, jolts = hits.filter((e) => jolt(e.r)), shaky = jolts.filter((e) => e.r.sure === false).length, twist = hits.filter((e) => !e.r.mark && !e.r.video && !jolt(e.r)), r = (twist[0] || hits[0]).r, seen = hits.filter((e) => !e.r.mark && e.r.video), felt = twist.length > 0 || (!seen.length && !jolts.length);
  const turns = hits.filter((e) => e.r.what === "foam" && isNum(e.r.opened)), openBy = (k) => { const v = mean(turns.map((e) => e.r[k])); return `${f1(Math.abs(v))}° ${v > 0 ? "open" : "closed"}`; };
  const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const g = faceArt({ role: "group", "aria-label": `Where on the face: ${count(hits.length, "hit")}, on average ${spotWords(mid)}` });
  for (const e of hits) {
    const link = s("a", { href: swingHref(e.x.session, e.x.swing), class: "strike" + (e.r.what === "tee" ? " tee" : "") + (jolt(e.r) && e.r.sure === false ? " shaky" : ""), "aria-label": `${dayName(e.x)}: ${spotWords(e.at)}` },
      s("title", {}, `${dayName(e.x)}${e.r.what ? `, ${e.r.what === "tee" ? "rubber tee" : "ball"}` : ""}: ${spotWords(e.at)}${jolt(e.r) ? (e.r.sure === false ? " (less sure)" : "") : e.r.mark ? " (your mark)" : ""}`),
      s("circle", { cx: -e.at.toe, cy: -e.at.high, r: 2.6 }));
    g.append(link);
  }
  return h("section", { class: "band strike-band", "data-strikes": hits.length }, h("div", { class: "band-in strike-in" }, g, h("div", null,
    h("h2", { class: "band-title" }, "Where you hit it"),
    h("p", { class: "strike-say" }, hits.length > 2 ? `On average ${spotWords(mid) === "middle" ? "in the middle" : spotWords(mid)}, and two of three within ${f0(off[Math.ceil(off.length * 2 / 3) - 1])} mm of that.` : `${count(hits.length, "hit")} so far. Three or more show a pattern.`),
    h("p", { class: "strike-solid" }, `${solid} of ${hits.length} solid: within ${SOLID} mm of the middle.${turns.length > 2 ? ` The ball turned the face ${openBy("opened")} on average; hits in the middle would give ${openBy("opened_middle")}.` : ""}`),
    !(tees + balls + unsure) ? (lost ? h("p", { class: "muted" }, `${count(lost, "more hit")} couldn't be placed.`) : null) : h("p", { class: "muted" }, `By how heavy each hit felt: ${[balls ? `${count(balls, "ball")} (filled)` : "", tees ? `${count(tees, "tee")} (rings)` : "", unsure ? `${unsure} that could be either` : ""].filter(Boolean).join(", ")}.${lost ? ` ${count(lost, "more hit")} couldn't be placed.` : ""}`),
    seen.length ? h("p", { class: "muted" }, `${count(seen.length, "spot")} from a slow-motion clip, good to about ${f0(Math.max(...seen.map((e) => Math.max(e.at.pm.toe, e.at.pm.high))))} mm in made-up clips. No real clip has checked it yet.`) : null,
    jolts.length ? h("p", { class: "muted" }, `${jolts.length === hits.length ? "These spots are" : `${count(jolts.length, "spot")} ${jolts.length === 1 ? "is an" : "are"}`} estimate${jolts.length === 1 ? "" : "s"} from the jolt the 320 g sensor felt.${shaky ? ` The club is less sure of the ${shaky} faint ${shaky === 1 ? "one" : "ones"}.` : ""} On 40 marked hits they were typically 6 to 9 mm off; low hits often read too close to the middle.${jolts.some((e) => e.r.mark) ? " Your own marks are on each swing's page." : ""}`) : null,
    !felt ? null : h("p", { class: "muted" }, `${seen.length || jolts.length ? "The rest are worked" : "Worked"} out from how each hit twisted the head, good to about ${f0(Math.max(r.pm ? r.pm.toe : 9, r.pm ? r.pm.high : 9))} mm ${r.checked ? "on the hits you marked." : "in simulated hits. No real hit has checked it yet."}`))));
}

export { SOLID, faceArt, offMiddle, spotWords, strikeMap };
