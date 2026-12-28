// Lab · Sensor health: how much of each sensor's range every swing used, which swings had a problem (clipping, bus
// failures, overruns, gaps, short capture), and the list of them by day.
import { h, s } from "../core/dom.js";
import { clock, f0, fmtDay, isNum } from "../core/fmt.js";
import { S, dayName } from "../core/state.js";
import { emptyState } from "../ui/empty.js";
import { issueTags } from "../ui/tables.js";
import { isV2 } from "../ui/v2.js";
import { strip } from "./strip.js";
import { labSwingHref } from "./swing.js";

const faults = (x) => issueTags(x).filter((t) => /\b(bad|warn)\b/.test(t.className));       // "bench test" and "dry run" aren't problems
const kindOf = (t) => t.textContent.replace(/\s*×.*$/, "");
const share = (v, fs) => (isNum(v) && fs ? v / fs : null);
const gyro = (x) => share(x.max_axis_dps, x.cfg_gyro_fs_dps || (isV2(x) ? 4000 : 2000));
const high = (x) => (isV2(x) ? share(x.v2_hg_peak_g, x.cfg_hg_fs_g || 320) : null);

/** How much of a sensor's range the swing used: a bar that turns amber near the end and red where it clipped. */
const range = (name, get, clipped) => ({ name, height: 74, scale: [[0, "limit"], [0.5, "half"], [1, ""]], draw: (x, X, w, Y) => {
  const v = get(x);
  if (!isNum(v)) return [];
  const y = Y(1 - Math.min(1, v));
  return s("rect", { class: clipped(x) ? "bad" : v >= 0.8 ? "near" : "sig", x: X + w * 0.16, width: w * 0.68, y, height: Y(1) - y });
} });

async function pageHealth(main) {
  const every = [...S.all, ...S.tests].sort((a, b) => String(a.time).localeCompare(String(b.time)));
  const seen = new Map(every.map((x) => [x, faults(x)]));
  const bad = every.filter((x) => seen.get(x).length);
  main.append(h("div", { class: "page-head" }, h("div", null, h("h1", null, "Sensor health"),
    h("p", { class: "lede" }, every.length ? `${bad.length} of ${every.length} swings had a reading the sensor could not take properly. Bench tests are included.` : "Swings where the sensor could not take a proper reading are listed here."))));
  if (!every.length) { main.append(emptyState("No swings yet", "Record a session and its sensor checks appear here.", "Record a session", "#/lab/record")); return; }
  const count = new Map();
  for (const x of bad) for (const t of seen.get(x)) count.set(kindOf(t), (count.get(kindOf(t)) || 0) + 1);
  const kinds = [...count].sort((a, b) => b[1] - a[1]);
  const lanes = [range("Rotation sensor, share of its range", gyro, (x) => x.gyro_clip_samples > 0)];
  if (every.some((x) => isNum(high(x)))) lanes.push(range("High-g total, share of one axis", high, (x) => x.v2_hg_clip_samples > 0));
  for (const [k, n] of kinds) lanes.push({ name: `${k[0].toUpperCase() + k.slice(1)}, ${n} of all ${every.length} swings`, height: 12, draw: (x, X, w, Y) => {
    const t = seen.get(x).find((e) => kindOf(e) === k);
    return s("rect", { class: t ? (t.classList.contains("bad") ? "bad" : "near") : "off", x: X + w * 0.12, width: w * 0.76, y: Y(0), height: 12 });
  } });
  const pct = (v) => f0(v * 100) + " %";
  main.append(strip(every, { label: "Sensor range used and problems, swing by swing", lanes, read: (x) => [
    isNum(gyro(x)) ? h("span", null, `rotation ${pct(gyro(x))}`) : null, isNum(high(x)) ? h("span", null, `high-g ${pct(high(x))}`) : null,
    h("span", null, seen.get(x).length ? seen.get(x).map((t) => t.textContent).join(", ") : "no problems")] }));
  if (!bad.length) { main.append(emptyState("All clear", "No swing has a health problem.", null)); return; }
  const days = new Map();
  for (const x of [...bad].reverse()) days.set(x.day, [...(days.get(x.day) || []), x]);
  main.append(h("div", { class: "card" }, h("div", { class: "card-head" }, h("h2", null, "By practice day")),
    [...days].map(([day, list], i) => h("details", { class: "day-row", open: i === 0 },
      h("summary", null, h("b", null, fmtDay(day + "T12:00")), h("span", null, `${list.length} of ${every.filter((x) => x.day === day).length} swings`),
        h("span", { class: "muted" }, [...new Set(list.flatMap((x) => seen.get(x).map(kindOf)))].join(", "))),
      h("ul", null, list.map((x) => h("li", null, h("a", { href: labSwingHref(x.session, x.swing) }, dayName(x)), h("span", { class: "muted" }, clock(x.time)),
        h("span", null, f0(x.max_axis_dps), " °/s"), h("span", null, seen.get(x)), h("span", { class: "muted file" }, `${x.session} #${x.swing}`))))))));
}

export { pageHealth };
