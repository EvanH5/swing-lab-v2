// Coach (#/coach?club=&example=): the one thing to work on with a club, the drill for it, how it has gone, and what each tip is
// waiting for. A tip is only shown once the numbers behind it have been checked (coach/checks.js); the finding itself comes from
// coach/engine.js. ?example= shows the page on a made-up golfer.
import { h } from "../core/dom.js";
import { clubName, f0, f1, f2, fmtDay, shortDay } from "../core/fmt.js";
import { getSettings } from "../core/settings.js";
import { S, info, dayName, swingHref } from "../core/state.js";
import { LEAST } from "../coach/engine.js";
import { coach } from "../coach/data.js";
import { EXAMPLES, example } from "../coach/example.js";
import { emptyState } from "../ui/empty.js";
import { openGoalsSheet } from "../ui/goalsform.js";
import { bigTrend, perDay } from "../ui/trend.js";

const side = (a, b) => (v) => (Math.abs(v) < 0.05 ? "" : v > 0 ? a : b);
/** How the number behind a tip is drawn: value, how it's written, the words after it, the band that is the goal. */
const METRIC = {
  face: { name: "Face at impact", get: (r) => r.face, fmt: (v) => f1(Math.abs(v)) + "°", word: side("closed", "open"), band: (g) => [-g.face_tol_deg, g.face_tol_deg], says: "Up is closed, down is open." },
  toe: { name: "Toe or heel", get: (r) => r.toe, fmt: (v) => f0(Math.abs(v)) + " mm", word: side("toward the toe", "toward the heel"), band: () => [-10, 10], says: "Up is the toe, down is the heel." },
  high: { name: "High or low", get: (r) => r.high, fmt: (v) => f0(Math.abs(v)) + " mm", word: side("high", "low"), band: () => [-10, 10], says: "Up is high on the face, down is low." },
  off: { name: "Distance from the middle", get: (r) => (r.toe === null ? null : Math.hypot(r.toe, r.high)), fmt: (v) => f0(v) + " mm", word: () => "", band: () => [0, 10], says: "" },
  speed: { name: "Club speed", get: (r) => r.speed, fmt: (v) => f1(v) + " mph", word: () => "", band: () => null, says: "" },
  tempo: { name: "Tempo", get: (r) => r.tempo, fmt: (v) => f2(v) + " to 1", word: () => "", band: (g) => (g.tempo_confirmed ? [g.tempo_ratio * (1 - g.tempo_tol_pct / 100), g.tempo_ratio * (1 + g.tempo_tol_pct / 100)] : null), says: "" },
};
/** Keeps a number and its unit on one line. */
const whole = (t) => t.replace(/(\d) (%|mm)/g, "$1\u00a0$2");
const nums = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

/** The last ten swings as marks: a circle is inside, a square outside (as on the scorecard). */
function tenMarks(f) {
  const ok = f.last.filter((e) => e.ok).length, all = f.last.length;
  return h("div", { class: "coach-ten" }, h("p", { class: "coach-count" }, h("b", null, ok), ` of your last ${all} ${f.aim}`),
    h("div", { class: "ten-row" }, f.last.map(({ row, ok }) => {
      const x = row.session && info(row.session, row.swing), say = `${x ? `${dayName(x)}, ${shortDay(x.day)}` : "Swing"}: ${ok ? "inside" : "outside"}`, cls = "ten " + (ok ? "in" : "out");
      return x ? h("a", { class: cls, href: swingHref(row.session, row.swing), "aria-label": say, title: say }) : h("span", { class: cls, role: "img", "aria-label": say });
    })), h("p", { class: "coach-done" }, `This tip goes away once ${f.need} in 10 are.`));
}

function drillBand(f) {
  const d = f.drill;
  return h("section", { class: "band coach-drill" }, h("div", { class: "band-in" },
    h("div", null, h("h2", { class: "band-title" }, d.name), h("p", { class: "muted" }, "Air swings and foam balls only. The printed head can't take a real ball."),
      d.from ? h("p", { class: "muted small" }, "Adapted from ", h("a", { href: d.from.url, target: "_blank", rel: "noopener" }, d.from.name), ".") : null),
    h("div", null, h("ol", { class: "steps" }, d.steps.map((t) => h("li", null, t))), h("p", { class: "coach-then" }, h("b", null, "If it works: "), d.then))));
}

/** The number behind the tip, day by day. */
function trendBand(f, rows, goals, others) {
  const m = METRIC[f.metric], by = new Map();
  for (const r of rows) { if (!by.has(r.day)) by.set(r.day, []); by.get(r.day).push(r); }
  const data = perDay([...by], m.get).slice(-12), more = others.length ? h("p", { class: "muted" }, `Also seen, for later: ${others.map((o) => o.title[0].toLowerCase() + o.title.slice(1)).join("; ")}.`) : null;
  if (data.length < 2) return more ? h("section", { class: "band day-band" }, h("div", { class: "band-in" }, more)) : null;
  const write = (v) => [m.fmt(v), m.word(v)].filter(Boolean).join(" "), idle = `${m.name}, average of each practice day. ${m.says}`, note = h("p", { class: "muted", role: "status" }, idle);
  return h("section", { class: "band day-band" }, h("div", { class: "band-in" }, h("h2", { class: "band-title" }, "How it has gone"), note,
    bigTrend({ data, label: m.name, summary: `latest day average ${write(data[data.length - 1].v)}`, fmt: write, tick: (v) => m.fmt(v).replace(/ .*/, ""), band: m.band(goals),
      onPoint: (d) => { note.textContent = d ? `${fmtDay(d.day + "T12:00")}: ${write(d.v)} on average, ${nums(d.pts.length, "swing")}` : idle; } }), more));
}

const SHORT = { face: "the face", contact: "where you hit it", speed: "club speed", tempo: "tempo" };
const STATE = { passed: "Checked", missed: "Not close enough", open: "Locked" };
function checksBand(c, goals) {
  const n = c.checks.filter((x) => x.passed).length, tempo = c.checks.find((x) => x.id === "tempo");
  return h("section", { class: "band checks-band" }, h("div", { class: "band-in" },
    h("div", { class: "band-head" }, h("div", null, h("h2", { class: "band-title" }, "What unlocks the tips"),
      h("p", { class: "muted" }, n === c.checks.length ? "Every number behind the tips has been checked." : `A tip built on a wrong number teaches the wrong thing. So each one waits until its number has been checked against something that measures better.`))),
    h("div", { class: "checks" }, c.checks.map((x) => h("section", { class: "check", "data-check": x.id, "data-state": x.state },
      h("div", null, h("h3", null, x.name), h("p", { class: "check-state" }, STATE[x.state])),
      h("div", null, h("p", { class: "check-now" }, whole(x.now)), x.passed ? null : h("p", { class: "muted" }, whole(x.takes)), x.link && !x.passed ? h("a", { href: x.link[1] }, x.link[0]) : null),
      h("p", { class: "check-tips" }, h("span", { class: "muted" }, x.passed ? "Tips it opened" : "Tips it opens"), x.tips)))),
    tempo && tempo.passed && !goals.tempo_confirmed ? h("p", { class: "coach-confirm" }, "The tip about a quick or long backswing also needs your tempo goal confirmed. ", h("button", { class: "link", onclick: openGoalsSheet }, "Open the goals")) : null));
}

/** The words at the top when there is no tip: nothing checked yet, too few swings, or nothing that stands out. */
function quiet(c, goals) {
  const n = c.checks.filter((x) => x.passed).length, all = c.checks.length;
  if (!n) return ["No tips yet", `The coach is ready, but none of the ${all === 1 ? "numbers" : `${all} numbers`} it reads has been checked. Your swings are being saved, so the first tip can come as soon as one passes.`];
  const open = c.checks.filter((x) => x.passed), judged = open.filter((x) => c.counts[x.id] >= LEAST), short = open.filter((x) => c.counts[x.id] < LEAST), list = (a) => a.map((x) => SHORT[x.id]).join(" and ");
  if (!judged.length) return ["A few more swings first", `A pattern needs at least ${LEAST} recent swings with the same club. So far ${open.map((x) => `${c.counts[x.id]} can be used for ${SHORT[x.id]}`).join(" and ")}.`];
  // an all-clear only for what was really looked at
  if (!c.waiting.length && !short.length) return ["Nothing stands out", `Your last ${nums(c.swings.length, "swing")} show no habit worth changing. Keep swinging the same way.`];
  const tempo = judged.some((x) => x.id === "tempo") && !goals.tempo_confirmed;
  return ["No tip right now", `Nothing stands out in ${list(judged)}.${tempo ? " Whether your backswing is quick or long can't be judged until you confirm your tempo goal." : ""}${short.length ? ` There are too few swings to judge ${list(short)}.` : ""}${n < all ? " The other numbers haven't been checked yet." : ""}`];
}

async function pageCoach(main, query) {
  const cleanup = S.cleanup, settings = await getSettings();
  if (cleanup.gone) return;
  const goals = settings.goals, kind = query.get("example"), made = Object.hasOwn(EXAMPLES, kind || "") ? kind : null;
  main.classList.add("page-wide");
  if (made) {
    const c = example(made, goals), f = c.focus;
    main.append(h("section", { class: "scene coach-scene" }, h("div", { class: "scene-in" },
      h("div", { class: "coach-note", role: "note" }, h("p", null, h("b", null, "Example."), " These swings are made up, not yours."), h("a", { class: "btn", href: "#/coach" }, "Back to my coach")),
      h("div", { class: "seg", role: "group", "aria-label": "Which example" }, Object.entries(EXAMPLES).map(([k, [name]]) => h("button", { class: k === made ? "on" : "", "aria-pressed": String(k === made), onclick: () => { location.hash = "#/coach?example=" + k; } }, name))),
      h("div", { class: "coach-top" }, h("div", null, h("h1", null, f.title), h("p", { class: "scene-sub" }, f.says)), tenMarks(f)))), drillBand(f), trendBand(f, c.rows, { ...goals, tempo_ratio: 3, tempo_tol_pct: 8, face_tol_deg: 2, tempo_confirmed: true }, []) || "");
    return;
  }
  const c = await coach(goals, query.get("club") || "");
  if (cleanup.gone) return;
  if (!c) { main.append(emptyState("No swings yet", "The coach looks for habits across your swings. Record a session first.", "Go to Today", "#/")); return; }
  const f = c.focus, [title, says] = f ? [f.title, f.says] : quiet(c, goals);
  const pick = c.clubs.length > 1 ? h("select", { "aria-label": "Club", onchange: (e) => { location.hash = "#/coach?club=" + encodeURIComponent(e.target.value); } }, c.clubs.map((x) => h("option", { value: x.key, selected: x.key === c.club.key }, clubName(x.club)))) : null;
  main.append(h("section", { class: "scene coach-scene", "data-focus": f ? f.id : "none" }, h("div", { class: "scene-in" },
    h("div", { class: "coach-bar" }, h("p", null, f ? `Work on this first, from your last ${nums(c.swings.length, "swing")} with the ${clubName(c.club.club)}` : `Coach, ${clubName(c.club.club)}`), pick),
    h("div", { class: "coach-top" }, h("div", null, h("h1", null, title), h("p", { class: "scene-sub" }, says), f ? null : h("a", { class: "btn", href: "#/coach?example=face" }, "See an example")), f ? tenMarks(f) : null))));
  if (f) { main.append(drillBand(f)); const t = trendBand(f, c.rows, goals, c.others); if (t) main.append(t); }
  main.append(checksBand(c, goals));
}

/** For Today: the tip in one line, or what the tips wait for. null without swings. */
async function coachLine(goals) {
  const c = await coach(goals);
  if (!c) return null;
  const f = c.focus, any = c.checks.some((x) => x.passed), [title, says] = f ? [f.title, f.says] : any ? quiet(c, goals) : ["No tips yet", "The numbers behind them have to be checked first."];
  return h("section", { class: "band coach-line", "data-focus": f ? f.id : "none" }, h("div", { class: "band-in" },
    h("div", null, h("h2", { class: "band-title" }, f ? title : "Coach"), h("p", { class: "muted" }, f ? `${says} Drill: ${f.drill.name.toLowerCase()}.` : `${title}. ${says}`)),
    h("a", { class: "btn", href: "#/coach" }, f ? "Open the drill" : "See what unlocks the tips")));
}

export { coachLine, pageCoach };
