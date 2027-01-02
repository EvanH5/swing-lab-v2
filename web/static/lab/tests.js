// Lab · Phone tests: the test days sent from the phone app, each swing's reading beside what the club said
// (web/swinglab/labtests.py keeps the sheets; the app's own Lab tab uses the same test ids and goals).
import { api } from "../core/api.js";
import { h } from "../core/dom.js";
import { clock, f1, fmtDay, isNum } from "../core/fmt.js";
import { emptyState } from "../ui/empty.js";
import { labSwingHref } from "./swing.js";

const ENOUGH = 10;                                         // pairs before a goal is judged
const n2 = (v) => (isNum(v) ? v.toFixed(2) : "–"), n1 = (v) => (isNum(v) ? f1(v) : "–");
const sum = (a) => a.reduce((x, y) => x + y, 0);

/** Club less reading, for each kind of reading. off(): in the unit of the goal. */
const speed = { name: "Speed", unit: " %", average: 2, every: 5, off: (s) => pair(s.club.speed_mph, s.read.mph, (a, b) => (a / b - 1) * 100) };
const angle = (k, name) => ({ name, unit: "°", average: 1, every: 1.5, off: (s) => pair(s.club[k], s.read[k], (a, b) => a - b) });
const apart = (s) => (isNum(s.club.toe) && isNum(s.club.high) && isNum(s.read.toe) && isNum(s.read.high)
  ? Math.hypot(s.club.toe - s.read.toe, s.club.high - s.read.high) : null);
const pair = (a, b, f) => (isNum(a) && isNum(b) && b ? f(a, b) : null);
const COMPARE = { first: [speed], speed: [speed], angles: [angle("loft", "Loft"), angle("lie", "Lie")] };

function results(id, counted) {
  const out = [];
  for (const c of COMPARE[id] || []) {
    const d = counted.map(c.off).filter(isNum);
    if (!d.length) continue;
    const avg = sum(d.map(Math.abs)) / d.length, worst = Math.max(...d.map(Math.abs)), lean = sum(d) / d.length;
    const verdict = d.length < ENOUGH || id === "first" ? `${d.length} swings, too few to judge` : avg <= c.average && worst <= c.every ? "within the goal" : "outside the goal";
    out.push(`${c.name}: ${f1(avg)}${c.unit} off on average, ${f1(worst)}${c.unit} at worst, the club reads ${lean >= 0 ? "high" : "low"} (goal ${c.average}${c.unit} and ${c.every}${c.unit}; ${verdict}).`);
  }
  if (id === "foam") {
    const marked = counted.filter((s) => isNum(s.read.toe));
    const near = marked.map(apart).filter((d) => isNum(d) && d <= 9).length;
    if (marked.length) out.push(`Contact: ${near} of ${marked.length} within 9 mm of the marker print (goal 19 of 20).`);
  }
  if (id === "tee" || id === "foam") out.push(`The club noticed ${counted.filter((s) => s.club.hit === true).length} of ${counted.length} hits.`);
  if (id === "tempo") {
    const t = counted.map((s) => s.club.tempo).filter(isNum);
    out.push(`The club found a tempo on ${t.length} of ${counted.length} swings${t.length ? `, ${n2(sum(t) / t.length)} to 1 on average` : ""}.`);
  }
  return out;
}

/** What to show of a swing: [heading, cell] */
const COLUMNS = {
  first: [["Rapsodo", (s) => n1(s.read.mph)], ["Club, mph", (s) => n1(s.club.speed_mph)]],
  speed: [["Rapsodo", (s) => n1(s.read.mph)], ["Club, mph", (s) => n1(s.club.speed_mph)], ["Off, %", (s) => n1(speed.off(s))]],
  tempo: [["Tempo", (s) => n2(s.club.tempo)], ["Back, ms", (s) => (isNum(s.club.back_ms) ? Math.round(s.club.back_ms) : "–")], ["Down, ms", (s) => (isNum(s.club.down_ms) ? Math.round(s.club.down_ms) : "–")], ["Videos", (s) => s.videos]],
  angles: [["Gauge loft / lie", (s) => `${n1(s.read.loft)} / ${n1(s.read.lie)}`], ["Club loft / lie", (s) => `${n1(s.club.loft)} / ${n1(s.club.lie)}`]],
  line: [["Tempo", (s) => n2(s.club.tempo)], ["Club, mph", (s) => n1(s.club.speed_mph)], ["Videos", (s) => s.videos]],
  line2: [["Print toe / high", (s) => `${n1(s.read.toe)} / ${n1(s.read.high)}`], ["Club toe / high", (s) => `${n1(s.club.toe)} / ${n1(s.club.high)}`], ["Club, mph", (s) => n1(s.club.speed_mph)], ["Videos", (s) => s.videos]],
  tee: [["Club felt", (s) => (s.club.hit ? s.club.what || "a hit" : "nothing")]],
  foam: [["Print toe / high", (s) => `${n1(s.read.toe)} / ${n1(s.read.high)}`], ["Club toe / high", (s) => `${n1(s.club.toe)} / ${n1(s.club.high)}`], ["Apart, mm", (s) => n1(apart(s))]],
};

/** What was measured once for a test, in words. */
const SETUP = { tape_line_in: ["tape line", "in"], mat_length_in: ["mat length", "in"], mat_width_in: ["mat width", "in"], club_length_in: ["club length", "in"], phone_ft: ["phone to ball spot", "ft"], lens_ft: ["lens height", "ft"], net_in: ["ball spot to net", "in"] };
const measured = (m) => Object.entries(SETUP).filter(([k]) => isNum((m || {})[k])).map(([k, [name, unit]]) => `${name} ${+m[k].toFixed(2)} ${unit}`).join(", ");

function testCard(t, swings, setup) {
  const mine = swings.filter((s) => s.test === t.id).sort((a, b) => a.n - b.n);
  if (!mine.length) return null;
  const counted = mine.filter((s) => s.counts), cols = COLUMNS[t.id] || [];
  return h("div", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, t.title), h("span", { class: "muted" }, `${counted.length} of ${t.planned} swings`)),
    measured(setup) ? h("p", { class: "muted" }, `Measured: ${measured(setup)}.`) : null,
    results(t.id, counted).map((x) => h("p", null, x)),
    h("div", { style: "overflow-x:auto" }, h("table", null,
      h("tr", null, h("th", null, "Swing"), h("th", null, "Sort"), h("th", null, "Time"), cols.map(([name]) => h("th", null, name)), h("th", null, "Note")),
      mine.map((s) => h("tr", { class: s.counts ? "" : "muted" },
        h("td", null, s.place ? h("a", { href: labSwingHref(s.place.session, s.place.swing) }, `Swing ${s.n}`) : `Swing ${s.n}`),
        h("td", null, s.kind), h("td", null, isNum(s.made_ms) ? clock(new Date(s.made_ms)) : "–"), cols.map(([, cell]) => h("td", null, cell(s))),
        h("td", { class: "small" }, [s.counts ? "" : "left out", s.no_reading ? "no reading" : "", s.place ? "" : "not on this Mac yet", s.note].filter(Boolean).join(", ")))))));
}

async function pageLabTests(main) {
  main.append(h("div", { class: "page-head" }, h("div", null, h("h1", null, "Phone tests"),
    h("p", { class: "lede" }, "Test days from the Lab in the phone app: what you read off the Rapsodo, the angle gauge or the marker print, beside what the club said."))));
  const host = h("div");
  main.append(host);
  const show = async () => {
    const r = await api("/api/lab_tests");
    const waiting = r.inbox.map((f) => {
      const go = h("button", { class: "primary" }, "Import");
      go.addEventListener("click", async () => {
        go.disabled = true;
        const res = await api("/api/lab_tests/import", { name: f.name });
        if (res.ok) show(); else go.replaceWith(h("span", { class: "bad" }, res.error));
      });
      return h("div", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, `Test sheet from ${f.phone}, ${f.swings} swings, in the inbox`), go),
        h("p", { class: "small muted" }, "Its swings come in under Import video."));
    });
    if (!r.days.length) {
      host.replaceChildren(...waiting, waiting.length ? "" : emptyState("No test day yet", "In the phone app, open Lab, do a test and tap Send everything to the Mac.", null));
      return;
    }
    host.replaceChildren(...waiting, ...r.days.flatMap((d) => {
      const away = d.swings.filter((s) => !s.place).length;
      return [h("div", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, d.started ? fmtDay(d.started) : d.id), h("span", { class: "muted" }, `${d.swings.length} swings from ${d.phone}`)),
        away ? h("p", { class: "warn" }, `${away} of these swings ${away === 1 ? "is" : "are"} not on this Mac yet. Send everything again from the phone.`) : h("p", null, "Every swing is on this Mac."),
        h("p", { class: "small muted" }, `As a table for the notebook: ${d.csv} in the project folder.`)),
      ...d.tests.map((t) => testCard(t, d.swings, (d.setup || {})[t.id])).filter(Boolean)];
    }));
  };
  await show();
}

export { pageLabTests };
