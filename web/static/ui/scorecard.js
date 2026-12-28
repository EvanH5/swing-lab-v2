// A practice day as a golf scorecard: a column per swing, a row per number. As on a real card, a circle marks a good
// one (inside the goal) and a square a poor one (outside it). Nine swings to a card, six on a phone, then the averages.
import { h } from "../core/dom.js";
import { clock, f0, f1, f2, isNum, mean, sg1 } from "../core/fmt.js";
import { dayName, swingHref } from "../core/state.js";
import { camIcon } from "./card.js";
import { atLeast } from "./detail.js";
import { evalMetric, onGoal, speedOf, tempoOf } from "./goalrows.js";
import { V2_CHECKED, isV2 } from "./v2.js";

const ROWS = {
  speed: { name: "Speed", unit: "mph", get: speedOf, fmt: f0, avg: f1 },
  face: { name: "Face", unit: "°", get: (x) => x.v2_face_deg, fmt: sg1, avg: (v) => sg1(v) },
  tempo: { name: "Tempo", unit: "to 1", get: tempoOf, fmt: f1, avg: f2 },
  strike: { name: "Strike", unit: "", get: (x) => x.v2_ball, fmt: (v) => (v === "yes" ? "●" : v === "no" ? "○" : "–"), say: (v) => (v === "yes" ? "ball struck" : v === "no" ? "air swing" : "not detected") },
  back: { name: "Back", unit: "ms", get: (x) => (isV2(x) ? x.v2_backswing_1ms ?? x.backswing_ms : x.backswing_ms), fmt: f0, avg: f0 },
  down: { name: "Down", unit: "ms", get: (x) => (isV2(x) ? x.v2_downswing_1ms ?? x.downswing_ms : x.downswing_ms), fmt: f0, avg: f0 },
};

/** scorecard(sw, ctx, level) -> element. ctx: { goals, day }. */
function scorecard(sw, ctx, level) {
  const v2 = sw.some(isV2), per = matchMedia("(max-width: 700px)").matches ? 6 : 9;
  const rows = [...(v2 ? ["speed", "face"] : []), "tempo", ...(v2 && atLeast(level, "standard") ? ["strike"] : []), ...(atLeast(level, "full") || !v2 ? ["back", "down"] : [])];
  const cards = [];
  for (let i = 0; i < sw.length; i += per) {
    const part = sw.slice(i, i + per), last = i + per >= sw.length, blank = Math.max(0, per - part.length);
    const pad = (cls) => (blank ? h("td", { colspan: blank, class: cls, "aria-hidden": "true" }) : null);
    cards.push(h("table", { class: "scorecard" + (last ? " last" : "") },
      h("thead", null, h("tr", null, h("th", { scope: "col" }, "Swing"),
        part.map((x) => h("th", { scope: "col", class: isNum(tempoOf(x)) && onGoal(x, ctx) ? "on" : "" }, h("a", { href: swingHref(x.session, x.swing), title: `${dayName(x)}, ${clock(x.time)}`, "aria-label": `${dayName(x)}, ${clock(x.time)}: open its replay` }, x.day_n || x.swing, x.video ? camIcon("filmed") : null))),
        pad("blank"), h("th", { scope: "col", class: "avg" }, last ? (sw.length > per ? "All" : "Avg") : ""))),
      h("tbody", null, rows.map((k) => {
        const r = ROWS[k];
        return h("tr", null, h("th", { scope: "row" }, r.name, r.unit ? h("small", null, " " + r.unit) : null),
          part.map((x) => {
            const v = r.get(x), st = ["speed", "face", "tempo"].includes(k) ? evalMetric(k, x, ctx).st : null;
            return h("td", null, h("span", { class: "mark" + (st ? " " + st : "") + (k === "strike" ? " " + v : ""), title: r.say ? r.say(v) : null, "aria-label": (r.say ? r.say(v) : r.fmt(v)) + (st === "good" ? ", inside your goal" : st === "warn" ? ", outside your goal" : ""), role: "img" }, r.say || isNum(v) ? r.fmt(v) : "–"));
          }), pad("blank"),
          h("td", { class: "avg" }, last ? (k === "strike" ? `${sw.filter((x) => x.v2_ball === "yes").length}/${sw.filter((x) => x.v2_ball === "yes" || x.v2_ball === "no").length}` : r.avg(mean(sw.map(r.get).filter(isNum)))) : ""));
      }))));
  }
  return h("div", { class: "cards" }, cards);
}
/** What the marks mean, and which numbers are estimates. */
function cardKey(sw) {
  const est = sw.some(isV2) ? [["v2_speed_c_mps", "speed"], ["v2_face_deg", "face"], ["v2_ratio_1ms", "tempo"], ["v2_ball", "strike"]].filter(([k]) => !V2_CHECKED[k]).map(([, n]) => n) : [];
  return h("p", { class: "card-key" }, h("span", null, h("i", { class: "mark good" }), "inside your goal"), h("span", null, h("i", { class: "mark warn" }), "outside it"),
    est.length ? h("span", null, `${est.length > 3 ? "All of these numbers" : est.join(", ")} are estimates`) : null);
}

export { cardKey, scorecard };
