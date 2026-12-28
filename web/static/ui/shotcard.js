// The real-ball estimate on the swing page: a digital ball hit with this swing (flight/shot.js). Carry and side with their ±,
// and the flight from the side and from above. The printed head weighs a third of a real one, so with it this is only a
// rough guess: it stays folded away at the bottom of the page, and nothing is worked out until it's opened. A head that
// says another name (a real weight) gets it in the open.
import { h, s } from "../core/dom.js";
import { f0, f1 } from "../core/fmt.js";
import { MPH, YD } from "../flight/ballflight.js";
import { PRINTED, clubAtImpact, headMass, isPrinted, knownHead, simulate } from "../flight/shot.js";
import { fold } from "./card.js";
import { isV2 } from "./v2.js";

const way = (v, unit) => (Math.abs(v) < 0.5 ? "straight" : `${f0(Math.abs(v))} ${unit} ${v > 0 ? "right" : "left"}`);
/** One big number: its name, the value with its unit, and a line under it. */
const num = (k, name, val, unit, sub) => h("div", { class: "shot-num", "data-num": k }, h("span", { class: "shot-k" }, name), h("span", { class: "shot-v" }, h("b", null, val), unit ? h("i", null, unit) : null), sub ? h("span", { class: "shot-sub" }, sub) : null);

/** The flight from the side (top) and from above (bottom), one scale for all of it. */
function flightArt(shot) {
  const W = 640, P = shot.flight.points.map((p) => p.map((v) => v / YD)), r = shot.range, L = 34, carry = shot.flight.carry / YD;
  const far = Math.max(40, carry + (r ? r.carry / YD : 0)) * 1.04, k = (W - L - 14) / far;
  const wide = Math.max(Math.min(12, far * 0.14), Math.abs(shot.flight.side / YD) + (r ? r.side / YD : 0), ...P.map((p) => Math.abs(p[2]))) * 1.12;
  const hi = Math.max(Math.min(14, far * 0.16), shot.flight.height / YD) * 1.15, ground = 8 + hi * k, mid = ground + 34 + wide * k, H = mid + wide * k + 6;
  const X = (v) => L + v * k, line = (f) => "M" + P.map((p) => `${X(p[0]).toFixed(1)} ${f(p).toFixed(1)}`).join("L");
  const g = s("svg", { viewBox: `0 0 ${W} ${H.toFixed(0)}`, class: "shot-art", role: "img", "aria-label": `Flight from the side and from above: ${f0(carry)} yards, ${way(shot.flight.side / YD, "yards")}` });
  for (let y = 50; y < far; y += 50) g.append(s("path", { class: "shot-grid", d: `M${X(y)} 8V${ground}M${X(y)} ${mid - wide * k}V${mid + wide * k}` }), s("text", { class: "shot-ax", x: X(y), y: ground + 19, "text-anchor": "middle" }, `${y} yd`));
  g.append(s("path", { class: "shot-ground", d: `M${X(0)} ${ground}H${W - 6}` }), s("path", { class: "shot-target", d: `M${X(0)} ${mid}H${W - 6}` }));
  if (r) g.append(s("ellipse", { class: "shot-area", cx: X(carry), cy: mid + (shot.flight.side / YD) * k, rx: (r.carry / YD) * k, ry: Math.max(3, (r.side / YD) * k) }));
  g.append(s("path", { class: "shot-line", d: line((p) => ground - p[1] * k) }), s("path", { class: "shot-line", d: line((p) => mid + p[2] * k) }),
    s("circle", { class: "shot-end", cx: X(carry), cy: ground, r: 4.5 }), s("circle", { class: "shot-end", cx: X(carry), cy: mid + (shot.flight.side / YD) * k, r: 4.5 }),
    s("text", { class: "shot-ax", x: 0, y: ground - 4 }, "Side"), s("text", { class: "shot-ax", x: 0, y: mid - 5 }, "Top"));
  return g;
}

/** shotCard(sw, { onshot(shot), onwatch() }) -> { el, folded, setSpot({ toe, high, pm } mm) }, or null for a v1 swing.
 *  Calls onshot on every change once it's in the open. Without onwatch (no replay to fly it in) there's no "Watch it fly". */
function shotCard(sw, { onshot, onwatch }) {
  if (!isV2(sw)) return null;
  const printed = isPrinted(sw), real = headMass(sw.club);
  let at = { toe: 0, high: 0, pm: null }, shown = false;
  const nums = h("div", { class: "shot-nums" }), art = h("div", { class: "shot-pic" }), lead = h("p", { class: "muted shot-lead" });
  const watch = h("button", { type: "button", class: "btn small-btn", onclick: () => onwatch() }, "Watch it fly");
  function update() {
    if (!shown) return;
    const p = clubAtImpact(sw).kind === "iron" ? at : { toe: 0, high: 0, pm: null };         // the spot is on an iron's face
    const shot = simulate(sw, { toe: p.toe / 1000, high: p.high / 1000, pm: p.pm ? { toe: p.pm.toe / 1000, high: p.pm.high / 1000 } : null });
    const { ball, flight, range } = shot, side = flight.side / YD, mph = (v) => f0(v / MPH);
    const curve = Math.abs(ball.tilt) < 1.5 ? "flies nearly straight" : `curves ${ball.tilt > 0 ? "right" : "left"}`;
    lead.textContent = (printed ? `A rough guess, not a prediction. The printed head weighs ${f0(PRINTED.mass * 1000)} g and ${knownHead(sw.club) ? "a real one" : "a real wedge (assumed)"} about ${f0(real * 1000)} g, so this first guesses how fast the same effort would swing the real one: your ${mph(shot.club.swung)} mph becomes ${mph(shot.club.speed)}.`
      : "A real ball, hit with this swing.") + " Straight is where the face pointed at address. No wind, 20 °C, and it stops where it lands.";
    nums.replaceChildren(
      num("carry", "Carry", f0(flight.carry / YD), "yd", range ? `±${f0(range.carry / YD)} yd` : "estimate"),
      num("side", "Side", Math.abs(side) < 0.5 ? "0" : f0(Math.abs(side)), Math.abs(side) < 0.5 ? "yd" : `yd ${side > 0 ? "right" : "left"}`, range ? `±${f0(range.side / YD)} yd · ${curve}` : curve),
      num("ball", "Ball speed", mph(ball.speed), "mph", `club ${mph(shot.club.speed)} mph`),
      num("launch", "Launch", f1(ball.launch), "°", `starts ${Math.abs(ball.start) < 0.05 ? "at the target" : `${f1(Math.abs(ball.start))}° ${ball.start > 0 ? "right" : "left"}`}`),
      num("spin", "Spin", f0(Math.round(ball.rpm / 50) * 50), "rpm"),
      num("height", "Height", f0(flight.height / YD), "yd", `lands at ${f0(flight.land)}°`));
    art.replaceChildren(flight.carry > 0 ? flightArt(shot) : h("p", { class: "muted" }, "This one wouldn't get off the ground."));
    watch.disabled = !(flight.carry > 0);
    if (onshot) onshot(shot);
  }
  const setSpot = (p) => { at = p; update(); };
  const inside = () => {
    if (!simulate(sw)) return h("p", { class: "muted", "data-shot": "none" }, "Not for this swing: it needs the club's speed, face, loft, path and attack angle at impact, and at least one is missing.");
    shown = true;
    update();
    return h("div", { class: "shot", "data-shot": "yes" }, lead, nums, art, onwatch ? h("div", { class: "shot-acts" }, watch) : null);
  };
  const el = printed ? fold("Real ball, very roughly", "not a prediction until the head weighs what a real one does", inside)
    : h("section", { class: "contact" }, h("div", { class: "band-head" }, h("h2", { class: "band-title" }, "The shot"), h("span", { class: "est", title: "Worked out from this swing's estimates; no launch monitor has checked it" }, "simulated")), inside());
  el.classList.add("shot-fold");
  return { el, folded: printed, setSpot };
}

export { num, shotCard };
