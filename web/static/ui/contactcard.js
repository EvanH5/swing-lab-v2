// "The contact" on the swing page: what a foam ball or rubber tee hit says about the strike. Where on the face it was met and
// how far the hit turned the face, from what the hit did to the head (GET /api/strike, swinglab/strike.py). The player can
// drag the mark to where it really hit and save that as the truth (POST /api/strike/mark). Nothing here is about distance.
import { api } from "../core/api.js";
import { h, s } from "../core/dom.js";
import { f0, f1, isNum } from "../core/fmt.js";
import { num } from "./shotcard.js";
import { SOLID, faceArt, offMiddle, spotWords } from "./strikemap.js";
import { teeRow } from "./tee.js";
import { isV2 } from "./v2.js";

const REACH = { toe: [-34, 36], high: [-22, 24] };      // mm from the middle that still is face

/** The face with a dot to drag. at: { toe, high } in mm. */
function facePad(at, change) {
  const g = faceArt({ role: "group", "aria-label": "Strike spot: drag the ball mark, or use the arrow keys" });
  const dot = s("circle", { class: "face-dot", r: 6.5, tabindex: 0, role: "slider", "aria-label": "Strike spot", "aria-valuemin": REACH.toe[0], "aria-valuemax": REACH.toe[1] });
  const blur = s("ellipse", { class: "face-blur", visibility: "hidden" });
  const cross = s("path", { class: "face-mark", d: "M-3 -3L3 3M3 -3L-3 3", visibility: "hidden" });
  g.append(blur, cross, dot);
  const keep = (v, [a, b]) => Math.max(a, Math.min(b, v));
  const paint = () => { dot.setAttribute("cx", -at.toe); dot.setAttribute("cy", -at.high); dot.setAttribute("aria-valuenow", Math.round(at.toe)); dot.setAttribute("aria-valuetext", spotWords(at)); };
  const move = (toe, high, byHand = true) => { at.toe = keep(toe, REACH.toe); at.high = keep(high, REACH.high); paint(); change(byHand); };
  const pick = (e) => { const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(g.getScreenCTM().inverse()); move(-p.x, -p.y); };
  let down = false;
  // a finger moves the mark by dragging the mark itself, or by a tap: a swipe over the face scrolls the page
  g.addEventListener("pointerdown", (e) => { if (e.pointerType === "touch" && e.target !== dot) return; down = true; try { g.setPointerCapture(e.pointerId); } catch (_) { /* synthetic */ } pick(e); });
  g.addEventListener("pointermove", (e) => { if (down) pick(e); });
  for (const n of ["pointerup", "pointercancel"]) g.addEventListener(n, () => { down = false; });
  g.addEventListener("click", pick);
  dot.addEventListener("keydown", (e) => {
    const d = { ArrowLeft: [2, 0], ArrowRight: [-2, 0], ArrowUp: [0, 2], ArrowDown: [0, -2] }[e.key];
    if (d) { e.preventDefault(); e.stopPropagation(); move(at.toe + d[0], at.high + d[1]); }
  });
  paint();
  return { el: g, marked: (p) => {                           // the player's mark, where the dot shows the club's own spot
    cross.setAttribute("visibility", p ? "visible" : "hidden");
    if (p) cross.setAttribute("transform", `translate(${-p.toe} ${-p.high})`);
  }, go: (p) => move(p.toe, p.high, false), unsure: (pm) => {
    blur.setAttribute("visibility", pm ? "visible" : "hidden");
    if (pm) for (const [k, v] of Object.entries({ cx: -at.toe, cy: -at.high, rx: pm.toe, ry: pm.high })) blur.setAttribute(k, v);
  } };
}

/** contactCard(sw, { onspot({ toe, high, pm } mm), day, ontee() }) -> element, or null for a v1 swing. onspot: at every change of the spot; day: the day's swings; ontee: the tee height was changed. */
function contactCard(sw, { onspot, day = [], ontee } = {}) {
  if (!isV2(sw)) return null;
  const at = { toe: 0, high: 0 }, home = { toe: 0, high: 0 };
  let felt = null, spot = null, touched = false;          // spot: where the club or a clip says it hit; touched: the player has put the mark somewhere
  const say = h("p", { class: "strike-say" }), nums = h("div", { class: "shot-nums contact-nums" }), what = h("p", { class: "muted contact-felt" });
  const reset = h("button", { type: "button", class: "link small", hidden: true, onclick: () => { touched = false; pad.go(home); } }), mark = h("button", { type: "button", class: "btn small-btn", onclick: () => save(at) }, "It really hit here");
  const unmark = h("button", { type: "button", class: "link small", hidden: true, onclick: () => save(null) }, "Remove my mark"), said = h("p", { class: "muted small", role: "status" });
  const clip = h("a", { class: "small", href: `#/lab/shot?session=${encodeURIComponent(sw.session)}&swing=${sw.swing}` }, "Use a slow-motion clip");
  const moved = () => Math.round(at.toe) !== Math.round(home.toe) || Math.round(at.high) !== Math.round(home.high);
  const jolt = () => felt && felt.method === "jolt" && felt.available && !felt.video;       // the club's spot and the player's mark are shown side by side
  const sure = () => felt && spot && (!felt.mark || jolt()) && !moved();
  const pad = facePad(at, (byHand) => { touched = touched || byHand; update(); });
  function update() {
    if (!felt) return;
    const known = felt.mark || spot || touched, off = Math.hypot(at.toe, at.high), o = felt.opened;
    say.textContent = known ? offMiddle(off) : "Where on the face couldn't be worked out";
    nums.replaceChildren(...[
      num("middle", "From the middle", known ? f0(off) : "–", known ? "mm" : "", known ? (off < 0.5 ? "right on it" : spotWords(at)) + (sure() ? (spot.sure === false ? " (less sure)" : ` (±${f0(Math.max(spot.pm.toe, spot.pm.high))})`) : "") : "drag the mark if you saw it"),
      isNum(o) ? num("turned", "Turned the face", f1(Math.abs(o)), `°${Math.abs(o) < 0.05 ? "" : o > 0 ? " open" : " closed"}`, `a hit in the middle: ${f1(Math.abs(felt.opened_middle))}° ${felt.opened_middle > 0 ? "open" : "closed"}`) : null,
      felt.method === "jolt" ? null : num("what", "You hit", { foam: "a ball", tee: "a tee" }[felt.what] || "–", "", felt.what ? "by how heavy it felt" : "a ball or a tee: can't tell")].filter(Boolean));
    pad.unsure(sure() && spot.sure !== false ? spot.pm : null);
    reset.hidden = !moved();
    mark.disabled = jolt() && felt.mark ? !moved() : !(felt.mark || spot || touched);          // a mark isn't swapped for the club's own spot by a stray press; nothing felt and nothing pointed at: the middle is no answer
    if (onspot) onspot({ ...at, pm: sure() ? spot.pm : null });
  }
  const hitBody = h("div", { class: "strike-in", hidden: true }, pad.el, h("div", null, say, nums, h("div", { class: "shot-acts" }, mark, reset, unmark, clip), what, said, ontee ? teeRow(sw, day.filter((x) => x.v2_ball === "yes" && !isNum(x.tee_in) && !(x.session === sw.session && x.swing === sw.swing)), ontee) : null));
  const none = h("p", { class: "muted contact-none" }, "Reading the hit…");
  /** What the server says about the hit. */
  function tell(r) {
    felt = r;
    touched = false;
    spot = r.video || (r.available ? r : null);
    const hit = r.hit === "yes", from = jolt() ? spot : r.mark || spot;
    hitBody.hidden = !hit; none.hidden = hit;
    el.dataset.contact = hit ? (from ? "yes" : "unplaced") : "none";
    if (!hit) { none.textContent = r.hit === "no" ? "Nothing was hit on this swing." : `Can't tell on this swing: ${r.why || "the hit can't be read"}.`; return; }
    Object.assign(home, from ? { toe: from.toe, high: from.high } : { toe: 0, high: 0 });
    pad.marked(jolt() ? r.mark : null);
    reset.textContent = r.mark && !jolt() ? "Back to my mark" : r.video ? "Back to the video's spot" : r.available ? "Back to where it was felt" : "Back to the middle";
    unmark.hidden = !r.mark;
    const left = r.marks_min - r.marks;
    what.textContent = [r.mark && !jolt() ? "You marked this spot." : r.video ? `Seen in your clip from behind${r.video.felt ? ", with what the club felt counted in" : ""}. Made-up clips gave the ±; no real one has checked it yet.` : r.available && r.method === "jolt" ? `An estimate from the jolt the 320 g sensor felt.${r.missed ? " The club itself missed this hit; the recording shows it." : ""}${r.sure ? "" : " This one is less sure: the jolt doesn't look much like the model's."} On 40 marked hits it was typically 6 to 9 mm off; low hits often read too close to the middle.${r.mark ? ` The cross is your mark, ${f0(Math.hypot(r.toe - r.mark.toe, r.high - r.mark.high))} mm away.` : ""}` : r.available ? `Felt by the gyro: the hit twisted the head. ${r.checked ? "Checked on the hits you marked." : "Simulated hits gave the ±; no real hit has checked it yet."}` : `${r.why[0].toUpperCase()}${r.why.slice(1)}.`,
      r.method === "jolt" ? "If you can see where it really hit, drag the mark there and save it." : left > 0 ? `If you can see where it really hit, drag the mark there and save it. After ${left} more, your marks correct the rest.` : `Corrected with your ${r.marks} marked hits.`].join(" ");
    pad.go(home);
  }
  const load = () => api(`/api/strike/${encodeURIComponent(sw.session)}/${sw.swing}`).then((r) => tell(r), () => { if (!felt) tell({ why: "the server didn't answer", hit: null }); });
  async function save(p) {
    mark.disabled = unmark.disabled = true;
    try {
      const r = await api("/api/strike/mark", { session: sw.session, swing: sw.swing, ...(p ? { toe: Math.round(p.toe), high: Math.round(p.high) } : { remove: true }) });
      if (!r.ok) throw new Error(r.error || "not saved");
      said.textContent = p ? "Saved." : "Removed.";
      await load();
    } catch (e) { said.textContent = `Not saved: ${e.message}`; }
    unmark.disabled = false;
    update();
  }
  const el = h("section", { class: "contact", "data-contact": "loading" },
    h("div", { class: "band-head" }, h("h2", { class: "band-title" }, "The contact"), h("span", { class: "est", title: `Worked out from what the hit did to the head. Within ${SOLID} mm of the middle counts as solid here.` }, "estimate")), none, hitBody);
  load();
  return el;
}

export { contactCard };
