// The app's 3D replay page: Swing Lab's own replay (web/static/replay/replay3d.js) with a play button, a line to drag along and
// the camera views. lib/ui/pages/replay_page.dart opens it from the app's own files and hands it one swing:
//   replayOpen({ track, look, ball, spot, note, swing, view })      track: logic/orientation.dart's, what the site gets from /api/v2orient
//                                                      swing: the numbers the ball flight takes; view: the camera to start with
//   replayGhost({ track, name } | null)                another swing beside it, lined up at impact
//   replayLook("light" | "dark")                       the app's look changed
// It answers over the App channel: "ready", or "no: " and why there is no picture; "compare": the player wants to pick another swing.
import * as THREE from "../../../web/static/vendor/three/three.module.js";
import { makeReplay3D } from "../../../web/static/replay/replay3d.js";
import { shotCard } from "../../../web/static/ui/shotcard.js";

const $ = (id) => document.getElementById(id);
const tell = (x) => window.App && window.App.postMessage(x);
const isNum = (x) => typeof x === "number" && Number.isFinite(x);

// the replay asks for its pictures by their address on the site: here they are in FILES (build.mjs)
THREE.DefaultLoadingManager.setURLModifier((url) => window.FILES[url] || url);
const online = window.fetch;
window.fetch = async (url, ...more) => {
  const file = window.FILES[url];
  if (!file) return online(url, ...more);
  const text = atob(file.slice(file.indexOf(",") + 1)), bytes = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i++) bytes[i] = text.charCodeAt(i);
  return new Response(bytes);
};

/** Loads a look's pictures and font (light.js, dark.js), once. */
const had = {};
const pictures = (look) => (had[look] ??= new Promise((ok, no) => {
  const s = document.createElement("script");
  s.src = look + ".js";
  s.onload = async () => {
    try { document.fonts.add(await new FontFace("SL", `url(${window.FILES.font})`, { weight: "100 900" }).load()); } catch { /* the system's letters, then */ }
    ok();
  };
  s.onerror = () => { delete had[look]; no(new Error("its pictures didn't load")); };
  document.head.append(s);
}));

let replay = null, asked = 0, t = 0, from = 0, to = 1, ev = {}, playing = 0, last = 0, speed = 0.25, cam = "face-on", near = "above", shot = null, ghost = false, pulled = 0, short = false;

function show(ms) {
  t = Math.max(from, Math.min(to, ms));
  $("at").value = t;
  $("at").style.setProperty("--done", `${((t - from) / (to - from)) * 100}%`);
  for (const b of $("marks").children) b.classList.toggle("on", Math.abs(Number(b.dataset.t) - t) < 3);
  if (replay) replay.draw(t);
}
function pause() {
  cancelAnimationFrame(playing);
  playing = 0;
  $("play").classList.remove("on");
  $("play").setAttribute("aria-label", "Play");
}
function play() {
  if (t >= to - 1) show(isNum(ev.takeaway) ? Math.max(from, ev.takeaway - 100) : from);
  last = performance.now();
  $("play").classList.add("on");
  $("play").setAttribute("aria-label", "Pause");
  const step = (now) => {
    show(t + Math.min(100, Math.max(0, now - last)) * speed);
    last = now;
    if (t >= to) pause(); else playing = requestAnimationFrame(step);
  };
  playing = requestAnimationFrame(step);
}
/** A row of buttons, one of them on. */
function row(el, items, on, pick) {
  el.replaceChildren(...items.map(([v, words]) => {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = words; b.dataset.v = v;
    b.classList.toggle("on", v === on); b.setAttribute("aria-pressed", v === on);
    b.onclick = () => {
      for (const x of el.children) { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b); }
      pick(v);
    };
    return b;
  }));
}
function look(name) {
  document.documentElement.dataset.theme = name;
}
/** The moments' names under the line, each below its place, moved apart where they would touch. */
function marks() {
  const el = $("marks"), W = el.clientWidth, all = [...el.children], w = all.map((b) => b.offsetWidth);
  const left = all.map((b, i) => Math.max(0, Math.min(W - w[i], ((Number(b.dataset.t) - from) / (to - from)) * W - w[i] / 2)));
  for (let i = left.length - 1; i > 0; i--) left[i - 1] = Math.max(0, Math.min(left[i - 1], left[i] - w[i - 1]));
  all.forEach((b, i) => { b.style.left = `${left[i]}px`; });
}

/** The camera: "impact" is one of three close-ups, "shot" flies the ball a real club would hit with this swing. */
function view(v) {
  cam = v;
  if (v === "path" || v === "impact" || v === "shot") { pause(); show(ev.impact); }
  $("near").hidden = v !== "impact";
  $("shot").hidden = v !== "shot";
  $("speeds").hidden = $("more").hidden = $("note").hidden = v === "shot";
  document.body.classList.toggle("flies", v === "shot");
  $("controls").scrollTop = 0;
  replay.setShot(v === "shot" ? shot : null);          // only there: elsewhere the replay shows what was hit, if anything
  replay.preset(v === "impact" ? "impact:" + near : v);
}
const compared = (name) => { ghost = !!name; $("other").textContent = name ? `Compared with ${name} (tap to stop)` : "Compare with another swing"; };
$("other").onclick = () => { if (ghost) window.replayGhost(null); else tell("compare"); };
window.replayGhost = (x) => {
  if (!replay) return;
  const e = x && x.track.events;                         // lined up at impact, this swing's as it was before `pulled`
  replay.setGhost(x && { ...x.track, after: null, events: isNum(e.impact) ? { ...e, impact: e.impact - pulled } : e });
  compared(x && x.name);
};
/** Swing Lab's own ball flight card; its shot goes to `shot`. */
function flight(x) {
  shot = null;
  short = false;
  const card = x.swing && isNum(ev.impact) ? shotCard({ ...x.swing, board: "v2" }, { onshot: (s) => { shot = s.flight.carry > 0 ? s : null; short = !shot; } }) : null;
  if (card && (shot || short) && x.spot) card.setSpot(x.spot);
  if (!shot) return $("shot").replaceChildren();
  const again = document.createElement("button");
  again.type = "button"; again.id = "again"; again.textContent = "Hit it again";
  again.onclick = () => replay && replay.hit();
  $("shot").replaceChildren(again, card.el);
}

window.replayOpen = async (x) => {
  const mine = ++asked;
  try {
    look(x.look);
    await pictures(x.look);
    const o = { ...x.track, head: { ...window.HEAD, mesh: "/head" } };
    ev = { ...o.events };
    const end = o.t_ms[o.t_ms.length - 1];
    pulled = ev.impact > end && ev.impact < end + 3 ? ev.impact - end : 0;
    if (pulled) ev.impact = end;           // the last reading before the hit: the club can put the hit itself one later
    o.events = ev;
    from = isNum(ev.takeaway) ? Math.max(o.t_ms[0], ev.takeaway - 300) : o.t_ms[0];
    to = o.after ? Math.max(end, o.after.t_ms[o.after.t_ms.length - 1]) : end;      // after a hit: how it probably went on
    const start = isNum(ev.impact) ? Math.min(to, ev.impact) : from;
    const made = await makeReplay3D(o, { events: ev, t: start, ball: x.ball, spot: x.spot });
    if (mine !== asked) return made.dispose();
    if (replay) replay.dispose();
    replay = made;
    $("stage").replaceChildren(made.el);
    $("controls").hidden = false;
    Object.assign($("at"), { min: from, max: to, step: "any" });
    $("marks").replaceChildren(...[["Takeaway", ev.takeaway], ["Top", ev.top], ["Impact", ev.impact]].filter(([, ms]) => isNum(ms) && ms <= to).map(([name, ms]) => {
      const b = document.createElement("button");
      b.type = "button"; b.textContent = name; b.dataset.t = ms;
      b.onclick = () => { pause(); show(ms); };
      return b;
    }));
    const hit = isNum(ev.impact);
    flight(x);
    compared("");
    const cams = [["face-on", "Face-on"], ["down-the-line", "Down the line"], ["top", "Above"], ...(o.head_at && hit ? [["path", "Path"]] : []), ...(hit ? [["impact", "Impact"]] : []), ...(shot ? [["shot", "Shot"]] : [])];
    const first = cams.some(([v]) => v === x.view) ? x.view : "face-on";
    row($("cams"), cams, first, view);
    row($("near"), [["above", "From above"], ["face-on", "Face-on"], ["down-the-line", "Behind"]], near, (v) => { near = v; replay.preset("impact:" + v); });
    row($("speeds"), [["1", "Real speed"], ["0.25", "¼ speed"], ["0.05", "Very slow"]], String(speed), (v) => { speed = Number(v); });
    $("note").textContent = (x.view !== "shot" || shot ? "" : short ? "The ball wouldn't get off the ground with this swing, so there is no flight to show. " : "The ball flight can't be worked out for this swing: a number it needs can't be right. ") + (x.note || "");
    marks();
    show(start);
    view(first);
    if (first === "face-on") show(start);
    tell("ready");
  } catch (e) {
    if (mine !== asked) return;
    tell("no: " + (e && e.message ? e.message : e));
  }
};
let looked = 0;
window.replayLook = async (name) => {
  const mine = ++looked;
  try { await pictures(name); } catch { return; }
  if (mine !== looked) return;                                             // changed again meanwhile
  look(name);
  window.dispatchEvent(new CustomEvent("themechange", { detail: name }));
};
$("play").onclick = () => (playing ? pause() : play());
$("at").oninput = () => { pause(); show(Number($("at").value)); };
new ResizeObserver(marks).observe($("marks"));
document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); });
