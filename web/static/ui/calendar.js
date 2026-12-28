// The practice calendar: a column per week, a dot per day, bigger with more swings and filled by how many were on goal.
import { h } from "../core/dom.js";
import { fmtDay, isoDay } from "../core/fmt.js";
import { dayHref } from "../core/state.js";

/** calendar(days) -> element. days: Map day -> { n: swings, good: on goal }. Shows at least 12 weeks, at most 30, ending this week. */
function calendar(days) {
  const now = new Date(), end = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 12);
  end.setDate(end.getDate() + 6 - ((end.getDay() + 6) % 7));                       // this week's Sunday
  const first = [...days.keys()].sort()[0] || isoDay(now), span = Math.ceil((end - new Date(first + "T12:00")) / 6048e5);
  const weeks = Math.min(30, Math.max(12, span + 1)), most = Math.max(1, ...[...days.values()].map((d) => d.n)), today = isoDay(now), cols = [];
  let month = -1;
  for (let w = weeks - 1; w >= 0; w--) {
    const cells = [];
    let label = "";
    for (let k = 0; k < 7; k++) {
      const d = new Date(end); d.setDate(end.getDate() - w * 7 - (6 - k));
      const key = isoDay(d), v = days.get(key);
      if (k === 0 && d.getMonth() !== month) { month = d.getMonth(); label = d.toLocaleDateString(undefined, { month: "short" }); }
      cells.push(v ? h("a", { class: "cal-day", href: dayHref(key), style: `--s:${(0.42 + 0.58 * Math.sqrt(v.n / most)).toFixed(2)};--g:${v.n ? Math.round((v.good / v.n) * 100) : 0}%`,
        title: `${fmtDay(key + "T12:00")}: ${v.n} swing${v.n === 1 ? "" : "s"}, ${v.good} on goal`, "aria-label": `${fmtDay(key + "T12:00")}: ${v.n} swings, ${v.good} on goal` }, h("i"))
        : h("span", { class: "cal-day" + (key > today ? " later" : "") + (key === today ? " today" : "") }, h("i")));
    }
    cols.push(h("div", { class: "cal-week" }, h("span", { class: "cal-month" }, label), cells));
  }
  return h("div", { class: "cal", style: `--w:${weeks}`, role: "group", "aria-label": "Practice days by week" },
    h("div", { class: "cal-week cal-names", "aria-hidden": "true" }, h("span", { class: "cal-month" }), ["Mon", "", "Wed", "", "Fri", "", "Sun"].map((t) => h("span", null, t))), cols);
}

export { calendar };
