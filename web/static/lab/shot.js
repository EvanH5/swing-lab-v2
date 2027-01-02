// Lab, Shot video: ball speed, launch and strike spot from a slow-motion clip of the hit. The pictures are looked at here
// (video/shottrack.js); the server puts them together with the club's sensor (swinglab/shotvideo.py) and keeps the result.
// Any club can be filmed; a clip of a recorded swing also gets the club's part.
import { api } from "../core/api.js";
import { h, s } from "../core/dom.js";
import { f0, f1, fileName, isNum, mean, sg1 } from "../core/fmt.js";
import { S, swingFull, swingHref } from "../core/state.js";
import { carryOf } from "../flight/measured.js";
import { fold, slimTable } from "../ui/card.js";
import { faceArt, spotWords } from "../ui/strikemap.js";
import { fpsSelect, progressBox, uploadVideo } from "../ui/video.js";
import { openClip, seek } from "../video/shotclip.js";
import { follow, makeClub } from "../video/shottrack.js";

const MPH = 2.236936, LENS = 26 / 36;                     // LENS: as FOCAL in shotvideo.py
const VIEW = { "face-on": "From the front", behind: "From behind the ball" }, BALL = { real: "Real ball", foam: "Foam ball" };
const REF = [["speed", "Ball speed", "mph"], ["launch", "Launch", "°"], ["start", "Start, + right", "°"], ["carry", "Carry", "yd"]];

/** What a kept shot says, as [name, value, unit, note]; nothing the view can't show well. */
function numbers(d) {
  const r = d.result, b = r.ball, out = [];
  if (d.view === "face-on") {
    out.push(["Ball speed", f1(b.speed * MPH), "mph", `±${f1(b.pm.speed * MPH)}`], ["Launch", f1(b.launch), "°", `±${f1(b.pm.launch)}`]);
    const far = d.kind === "real" ? carryOf(b) : null;
    if (far) out.push(["Carry", f0(far.carry), "yd", `±${f0(far.pm)}, spin assumed`]);
    if (r.club) out.push(["Club speed", f1(r.club.speed * MPH), "mph", `±${f1(r.club.pm * MPH)}`]);
  } else {
    if (r.strike) out.push(["From the middle", f0(Math.hypot(r.strike.toe, r.strike.high)), "mm", `${spotWords(r.strike)} (±${f0(r.strike.pm.toe)} across, ±${f0(r.strike.pm.high)} up and down)`]);
    out.push(["Starts", f1(Math.abs(b.start)), `° ${b.start > 0 ? "right" : "left"}`, `±${f1(b.pm.start)}, of where the camera points`]);
  }
  return out;
}

const readings = (rows) => h("dl", { class: "readings" }, rows.map(([k, v, unit, note]) => h("div", null, h("dt", null, k), h("dd", null, v, unit ? h("small", null, unit) : null), note ? h("dd", { class: "nt" }, note) : null)));

/** The clip with what was found drawn over it. show(saved) paints, pick(cb) waits for a press on the ball. */
function screen() {
  const pic = h("canvas", { class: "sv-pic" }), over = s("svg", { class: "sv-over", "aria-hidden": "true" }), wait = h("p", { class: "sv-wait" }, "No clip open");
  const scrub = h("input", { type: "range", min: 0, max: 1, step: 1, value: 0, "aria-label": "Move through the clip", disabled: true });
  const el = h("div", { class: "scope sv" }, h("div", { class: "sv-frame" }, pic, over, wait), scrub);
  let clip = null, picked = null, busy = false, want = null;
  const paint = () => pic.getContext("2d").drawImage(clip.video, 0, 0, pic.width, pic.height);
  async function go(i) {
    want = i;
    if (busy) return;
    busy = true;
    try { while (want !== null && clip) { const k = want, c = clip; want = null; await seek(c.video, c.times[Math.min(k, c.times.length - 1)] * c.slow / 1000 + 0.001); if (c === clip) paint(); else if (clip && want === null) want = 0; } } finally { busy = false; }
  }
  scrub.addEventListener("input", () => clip && go(+scrub.value));
  pic.addEventListener("click", (e) => { if (!picked || !clip) return; 
    const b = pic.getBoundingClientRect(), k = Math.min(b.width / clip.w, b.height / clip.h);            // shown whole, in the middle
    picked({ x: (e.clientX - b.left - (b.width - clip.w * k) / 2) / k, y: (e.clientY - b.top - (b.height - clip.h * k) / 2) / k });
  });
  const ring = (x, y, r, cls) => s("circle", { cx: x, cy: y, r, class: cls });
  return { el, get now() { return clip ? clip.times[+scrub.value] : null; },
    async open(c) { clip = c; pic.width = c.w; pic.height = c.h; over.setAttribute("viewBox", `0 0 ${c.w} ${c.h}`); over.replaceChildren(); wait.hidden = true; scrub.max = c.times.length - 1; scrub.disabled = false; await go(0); },
    close(text) { clip = null; over.replaceChildren(); wait.hidden = false; wait.textContent = text; scrub.disabled = true; pic.width = pic.width; },
    lock(on) { scrub.disabled = on || !clip; },
    pick(cb) { picked = cb; pic.classList.toggle("aim", !!cb); },
    circle(b) { over.replaceChildren(...(b ? [ring(b.x + 0.5, b.y + 0.5, b.r, "sv-ball")] : [])); },
    async at(t) { if (!clip) return; let k = 0; clip.times.forEach((x, i) => { if (Math.abs(x - t) < Math.abs(clip.times[k] - t)) k = i; }); scrub.value = k; await go(k); },
    async show(at) {
      await this.at(at.t0);
      over.replaceChildren(ring(at.rest.x + 0.5, at.rest.y + 0.5, at.rest.r, "sv-ball"),
        s("path", { class: "sv-line", d: "M" + [[0, at.rest.x, at.rest.y], ...at.ball].map((p) => `${(p[1] + 0.5).toFixed(1)} ${(p[2] + 0.5).toFixed(1)}`).join("L") }),
        ...at.ball.map((p) => ring(p[1] + 0.5, p[2] + 0.5, at.rest.r * 0.45, "sv-dot")),
        ...at.head.map((p) => s("path", { class: "sv-head", d: `M${p[1] - 7} ${p[2]}h14M${p[1]} ${p[2] - 7}v14` })));
    } };
}

const FILM = [["Hold still", "Put the phone on a tripod or lean it on something, sideways, about knee high. It must not move."],
  ["From the front", "Stand it across from the ball, 2.5 to 3 m away, square to the target line. Keep the ball in the left third, so its first 2 m of flight are in the picture. Gives ball speed and launch."],
  ["From behind", "Put it on the target line, 2.5 to 3 m behind the ball, looking at the target. Gives where on the face you hit it, and the start direction."],
  ["Lots of light", "Slo-mo at 240 fps and 1080p, 1x lens, outside in daylight if you can. Indoors the ball smears."],
  ["Clear ball", "A ball that stands out from the ground. No white line or mat edge right behind it, and no second ball in the picture."],
  ["Before and after", "Keep half a second before the hit and a quarter of a second after it when you trim the clip."]];

async function pageShot(main, query) {
  const cleanup = S.cleanup, of = { session: query.get("session") || "", swing: parseInt(query.get("swing"), 10) || 0 };
  const own = !!(of.session && of.swing), listUrl = "/api/shots" + (own ? `?session=${encodeURIComponent(of.session)}&swing=${of.swing}` : "");
  let list = await api(listUrl), clip = null, info = null, path = null, near = null, run = 0;
  const st = { view: "face-on", kind: "foam" };
  const scr = screen(), pb = progressBox(), err = h("div", { class: "note bad", role: "alert", hidden: true }), out = h("div", { "aria-live": "polite" }), table = h("div");
  const fail = (m) => { err.hidden = !m; err.textContent = m || ""; };
  const seg = (key, names, label) => {
    const el = h("div", { class: "seg", role: "group", "aria-label": label }, Object.entries(names).map(([k, name]) => h("button", { type: "button", "data-k": k, onclick: () => { st[key] = k; mark(); } }, name)));
    const mark = () => { for (const b of el.children) { const on = b.dataset.k === st[key]; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); } };
    mark();
    return { el, mark };
  };
  const view = seg("view", VIEW, "Where the phone stood"), kind = seg("kind", BALL, "What was hit"), fps = fpsSelect();
  const go = h("button", { type: "button", class: "primary", disabled: true, onclick: () => work() }, "Work out the shot");
  const here = h("input", { type: "checkbox" }), size = h("input", { type: "range", min: 4, max: 45, step: 0.25, "aria-label": "Size of the circle" });
  const help = h("div", { class: "sv-help", hidden: true }, h("p", null, "Press the ball in the picture, before the hit. If the circle doesn't fit it, change its size."),
    h("label", null, "Circle ", size), h("label", null, here, " The slider above stands at the hit"), h("button", { type: "button", onclick: () => { near = null; scr.circle(null); here.checked = false; } }, "Clear"));
  const helpBtn = h("button", { type: "button", class: "link", disabled: true, onclick: () => { help.hidden = !help.hidden; aim(); } }, "Point at the ball yourself");
  const aim = () => scr.pick(help.hidden ? null : (p) => { near = { ...p, r: near ? near.r : (clip ? clip.w / 200 : 10), hand: near ? near.hand : false }; size.value = near.r; scr.circle(near); });
  size.addEventListener("input", () => { if (near) { near.r = +size.value; near.hand = true; scr.circle(near); } });

  const drop = h("input", { type: "file", accept: "video/*,.mov,.mp4,.m4v", hidden: true });
  drop.addEventListener("change", async () => {
    const file = drop.files[0];
    drop.value = "";
    if (!file) return;
    const me = ++run;
    fail(); go.disabled = helpBtn.disabled = true;
    try {
      const up = await uploadVideo(file, own ? of : { shot: 1 }, (f) => pb.set(`Saving ${file.name}`, f));
      if (cleanup.gone || me !== run) return;
      list = await api(listUrl);
      await open(up.video);
    } catch (e) { if (me === run) fail(e.message); }
    if (me === run || !clip) pb.el.hidden = true;
    if (me === run && clip) ready();
  });

  function result(d) {
    if (!d || !d.result) { out.replaceChildren(); return; }
    const r = d.result, ref = d.ref || {}, inputs = REF.map(([k, name, unit]) => [k, h("label", null, `${name}, ${unit}`, h("input", { type: "number", step: "0.1", value: ref[k] ?? "", "data-ref": k }))]), said = h("span", { class: "muted small", role: "status" });
    const save = h("button", { type: "button", onclick: async () => {
      const x = await api("/api/shot/ref", { video: d.video, ...Object.fromEntries(inputs.map(([k, l]) => [k, l.lastChild.value])) }).catch((e) => ({ error: e.message }));
      said.textContent = x.ok ? "Saved." : `Not saved: ${x.error}`;
      if (x.ok) { d.ref = x.ref; list = await api(listUrl); shots(); }
    } }, "Save these");
    const lines = [`Followed the ball in ${r.frames} pictures${r.head_frames ? ` and the clubhead in ${r.head_frames}` : ""}, at ${d.fps} fps.`,
      d.session ? (d.club_used ? `Without the club: ${d.club_used}.` : r.club || d.felt ? "The club's own sensor is counted in." : "") : "No recorded swing goes with this clip, so this is the ball alone.",
      r.strike_why ? `${r.strike_why[0].toUpperCase()}${r.strike_why.slice(1)}.` : d.view === "behind" && !r.strike && !d.club_used && d.session ? "The clubhead couldn't be followed, so there's no strike spot." : "",
      d.view === "face-on" ? "The spot on the face needs a clip from behind." : "Ball speed and launch need a clip from the front.",
      d.kind === "foam" ? "" : "Carry: no wind, 20 °C, no roll."].filter(Boolean).join(" ");
    const pad = r.strike && d.view === "behind" ? faceArt({ role: "img", "aria-label": `Strike spot: ${spotWords(r.strike)}` }) : null;
    if (pad) pad.append(s("ellipse", { class: "face-blur", cx: -r.strike.toe, cy: -r.strike.high, rx: r.strike.pm.toe, ry: r.strike.pm.high }), s("circle", { class: "face-dot", cx: -r.strike.toe, cy: -r.strike.high, r: 4 }));
    out.replaceChildren(h("section", { class: "sv-out", "data-shot-result": d.view }, readings(numbers(d)), pad, h("p", { class: "muted" }, lines),
      h("div", { class: "card" }, h("h2", null, "What the launch monitor said"), h("p", { class: "muted small" }, "Type in the Rapsodo's numbers for this shot. The table below then shows how far the video is off."), h("div", { class: "sv-ref" }, inputs.map(([, l]) => l), save, said))));
  }

  const ready = () => { go.disabled = helpBtn.disabled = false; scr.lock(false); };
  /** keepFps: the player has just chosen the frame rate; otherwise it is the one this clip was worked out with before. */
  async function open(video, keepFps = false) {
    const me = ++run;
    clip = null; pb.el.hidden = true;
    fail(); near = null; scr.pick(null); help.hidden = true; here.checked = false; go.disabled = helpBtn.disabled = true; out.replaceChildren();
    scr.close("Opening the clip");
    path = video; shots();
    try {
      const i = await api(`/api/shot?video=${encodeURIComponent(video)}`);
      if (cleanup.gone || me !== run) return;
      if (i.error) throw new Error(i.error);
      const was = (i.saved && i.saved.fps) || i.fps;
      if (!keepFps) fps.value = String([...fps.options].some((o) => +o.value === was) ? was : 240);
      const c = await openClip(video, +fps.value);
      if (cleanup.gone || me !== run) return;
      info = i; clip = c;
      if (i.saved) { st.view = i.saved.view; st.kind = i.saved.kind; view.mark(); kind.mark(); }
      await scr.open(c);
      if (me !== run) return;
      ready();
      if (i.saved && i.saved.fps === c.fps) { await scr.show(i.saved.at); result(i.saved); }
    } catch (e) { if (me === run) { scr.close("This clip couldn't be opened"); fail(e.message); } }
  }
  fps.addEventListener("change", () => path && open(path, true));

  async function work() {
    const me = ++run, stop = () => { if (cleanup.gone || me !== run) throw Object.assign(new Error("stopped"), { stopped: true }); };
    fail(); go.disabled = helpBtn.disabled = true; scr.lock(true); out.replaceChildren();
    let stage = "Reading the clip";
    const c = clip, { view: from, kind: hit } = st, say = (t) => { stop(); stage = t; pb.set(t, 0); };
    c.onpicture = (f) => { stop(); pb.set(stage, f); };
    try {
      const o = { view: from, near: near && (near.hand ? { x: near.x, y: near.y, r: near.r } : { x: near.x, y: near.y }), impact: !help.hidden && here.checked ? scr.now : isNum(info.impact_ms) ? info.impact_ms : undefined, say };
      const t = await follow(c, o);
      let head = [];
      if (info.club && info.club.t) {
        say("Following the clubhead");
        await new Promise((r) => setTimeout(r));
        const mesh = await fetch(info.club.mesh);
        if (mesh.ok) try { const f = LENS * Math.max(c.w, c.h); head = t.head(makeClub(info.club, await mesh.arrayBuffer()), f, Math.asin(Math.min(0.5, 0.5 / (f * 0.02135 / t.rest.r)))); } catch (e) { console.warn("clubhead:", e); }           // the ball still counts
      }
      say("Working it out");
      const x = await api("/api/shot", { video: path, view: from, kind: hit, fps: c.fps, track: { w: c.w, h: c.h, rest: t.rest, t0: t.t0, ball: t.ball, head } });
      stop();
      if (!x.ok) throw new Error(x.error || "The server didn't answer.");
      info.saved = x.saved;
      await scr.show(x.saved.at);
      result(x.saved);
      list = await api(listUrl);
      shots();
    } catch (e) {
      if (!e.stopped && me === run && !cleanup.gone) { fail(e.message); if (e.rest) scr.circle(e.rest); if (help.hidden) { help.hidden = false; aim(); } }
    }
    c.onpicture = null;
    if (me === run) { pb.el.hidden = true; ready(); }
  }

  /** The clips to choose from, and every shot so far beside the launch monitor. */
  function shots() {
    const pickBtn = (v) => h("button", { type: "button", class: v === path ? "on" : "", "aria-pressed": v === path, onclick: () => open(v) }, fileName(v));
    const waiting = [...new Set([...list.mine, ...(own ? [] : list.loose)])];
    clips.replaceChildren(...(waiting.length ? [h("div", { class: "seg sv-clips", role: "group", "aria-label": "Clips" }, waiting.map(pickBtn))] : []));
    const rows = list.shots, off = { speed: [], launch: [], start: [], carry: [] };
    const body = rows.map((d) => {
      const b = d.result.ball, far = d.kind === "real" && d.view === "face-on" ? carryOf(b) : null, ref = d.ref || {};
      const cell = (k, v) => { const e = isNum(ref[k]) && isNum(v) ? v - ref[k] : null; if (e !== null) off[k].push(e); return h("td", { class: "r" }, isNum(v) ? (k === "start" ? sg1(v) || "0" : f1(v)) : "", e !== null ? h("span", { class: "muted" }, ` (${sg1(e) || "0"})`) : null); };
      const front = d.view === "face-on";
      return h("tr", { class: "click" + (d.video === path ? " on" : ""), onclick: () => open(d.video) }, h("td", null, h("button", { type: "button", class: "link", onclick: (e) => { e.stopPropagation(); open(d.video); } }, d.session ? swingFull(d.session, d.swing) : fileName(d.video))),
        h("td", null, VIEW[d.view]), h("td", null, BALL[d.kind]), cell("speed", front ? b.speed * MPH : null), cell("launch", front ? b.launch : null), cell("start", front ? null : b.start), cell("carry", far && far.carry),
        h("td", null, d.result.strike && !front ? spotWords(d.result.strike) : ""));
    });
    const both = Object.entries(off).filter(([, v]) => v.length).map(([k, v]) => { const [, name, unit] = REF.find((x) => x[0] === k); return `${name.split(",")[0].toLowerCase()} ${sg1(mean(v)) || "0"} ${unit} (${v.length} ${v.length === 1 ? "shot" : "shots"})`; });
    table.replaceChildren(...(rows.length ? [h("section", { class: "card" }, h("h2", null, "Shots so far"), h("p", { class: "muted small" }, both.length ? `Video minus launch monitor, on average: ${both.join(", ")}.` : "In brackets: how far the video is from the launch monitor, once you've typed its numbers in."),
      slimTable(h("table", null, h("thead", null, h("tr", null, ["Clip", "Filmed", "Ball", "Speed mph", "Launch °", "Start °", "Carry yd", "Spot"].map((t, i) => h("th", { class: i > 2 && i < 7 ? "r" : "" }, t)))), h("tbody", null, body))))] : []));
  }
  const clips = h("div");
  main.append(h("div", { class: "page-head" }, h("div", null, h("h1", null, "Shot video"),
    h("p", { class: "lede" }, own ? ["A slow-motion clip of ", h("a", { href: swingHref(of.session, of.swing) }, swingFull(of.session, of.swing)), ". From behind it shows where on the face you hit it, from the front ball speed and launch."]
      : "Ball speed and launch from a slow-motion clip filmed from the front, start direction from one filmed from behind. Works with any club. Clips of a recorded swing also give the strike spot: open them from that swing's page."),
    h("p", { class: "note warn sv-warn" }, "Tested on made-up clips only. Film some shots next to the Rapsodo before you trust these numbers."))),
    clips, scr.el, h("div", { class: "card sv-set" }, h("div", { class: "row" }, h("button", { type: "button", onclick: () => drop.click() }, "Choose a clip"), drop, h("label", { class: "small" }, "Filmed at ", fps)),
      h("div", { class: "row" }, view.el, kind.el), h("div", { class: "row" }, go, helpBtn), help, pb.el, err), out, table,
    fold("How to film it", "where to put the phone", () => h("ol", { class: "arm-steps" }, FILM.map(([a, b]) => h("li", null, h("b", null, a), h("br"), b)))));
  shots();
  cleanup.push(() => { run++; });
  const first = query.get("video") || list.mine[0];
  if (first) open(first);
}

export { numbers, pageShot };
