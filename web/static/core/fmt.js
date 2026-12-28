
const isNum = (v) => typeof v === "number" && isFinite(v);
/** Fastest rotation, °/s: the swing's own where the board gives it (0.9.3 on), else the filtered peak, which a hit can spike. */
const peakRate = (x) => (isNum(x.v2_peak_dps) ? x.v2_peak_dps : x.peak_rate_dps);
const f0 = (v) => (isNum(v) ? Math.round(v).toLocaleString() : "–");
const f1 = (v) => (isNum(v) ? v.toFixed(1) : "–");
const f2 = (v) => (isNum(v) ? v.toFixed(2) : "–");
const sg0 = (v) => (isNum(v) ? (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(Math.round(v)) : "–");
const sg1 = (v) => (isNum(v) ? (Math.abs(v) < 0.05 ? "" : v > 0 ? "+" : "−") + Math.abs(v).toFixed(1) : "–");
const sg2 = (v) => (isNum(v) ? (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(2) : "–");
const median = (xs) => {
  const a = xs.filter(isNum).sort((p, q) => p - q);
  if (!a.length) return null;
  const m = a.length >> 1;
  return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
};
const mean = (xs) => { const a = xs.filter(isNum); return a.length ? a.reduce((p, q) => p + q, 0) / a.length : null; };
function fmtWhen(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}
/** A date as YYYY-MM-DD on this computer's clock (toISOString would give London's day). */
const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
function fmtDay(iso) {
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}
function rollWord(r) { return !isNum(r) ? "" : r > 0.05 ? "heel up" : r < -0.05 ? "toe up" : "level"; }

function shortDay(d) {
  const x = new Date(d + "T12:00");
  return isNaN(x) ? d : x.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}
function clock(iso, sec) {
  const d = new Date(iso);
  if (!iso || isNaN(d)) return "";
  return d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", second: sec ? "2-digit" : undefined });
}

/** A club as people write it: "7iron" -> "7-iron", "ApproachWedge" -> "Approach wedge". */
const clubName = (c) => String(c || "").replace(/^(\d+)\s*(iron|wood|hybrid)$/i, (_, n, k) => `${n}-${k.toLowerCase()}`).replace(/([a-z])([A-Z])/g, (_, a, b) => `${a} ${b.toLowerCase()}`);

const fileName = (p) => (p ? String(p).split("/").pop() : "");

export { clock, clubName, f0, f1, f2, fileName, fmtDay, fmtWhen, isNum, peakRate, isoDay, mean, median, rollWord, sg0, sg1, sg2, shortDay };
