// "The path" on the swing page: the clubhead's way worked out from the club's own sensor (GET /api/swingpath,
// swinglab/swingpath.py), with swing path, swing plane, angle of descent and low point. Only for a club with its alignment calibration.
// These are estimates; the board's own v2_path_deg_experimental measures from another zero, so the two are never shown together.
// A swing filmed from behind, down the target line, gets its swing path from the video (r.path_from, swinglab/pathvideo.py) with the club's own next to it.
import { api } from "../core/api.js";
import { h, s } from "../core/dom.js";
import { f0, f1, isNum } from "../core/fmt.js";
import { num } from "./shotcard.js";
import { isV2 } from "./v2.js";

/** Does the path come from /api/swingpath for this swing (and not from the board's experimental numbers)? */
const hasPath = (sw) => isV2(sw) && sw.v2_aligned === "cal";
/** swingPath(sw) -> a promise of /api/swingpath's answer, asked once while the site is open and a few at a time (a day's card asks for every swing). */
const asked = new Map(), queue = [];
let busy = 0;
function next() {
  while (busy < 3 && queue.length) { busy++; queue.shift()().finally(() => { busy--; next(); }); }
}
function swingPath(sw) {
  const key = `${sw.session}/${sw.swing}/${sw.tee_in ?? ""}`;
  if (!asked.has(key)) {
    asked.set(key, new Promise((done, failed) => {
      queue.push(() => api(`/api/swingpath/${encodeURIComponent(sw.session)}/${sw.swing}`).then((r) => { if (r.video && r.video.state === "reading") asked.delete(key); done(r); }, (e) => { asked.delete(key); failed(e); }));
      next();
    }));
  }
  return asked.get(key);
}
/** How far the face was closed (+) or open (-) to the club's own path, degrees: both are measured from where the face pointed at address, a path from the video isn't. */
const faceToPath = (sw, r) => (r && r.available && isNum(sw.v2_face_deg) ? sw.v2_face_deg + (r.club_path_deg ?? r.path_deg) : null);
/** deg: the ± of face to path: the path's 4 and the face's 5 (core/rangeof.js TESTED) together. */
const FACE_PATH_PM = 6;
/** ± as everywhere on the site: where 95 of 100 should be, twice the model's standard deviation. */
const pm = (r, k) => f0(2 * r.plus_minus[k]);
const pathWords = (v) => (Math.round(v) === 0 ? "straight" : v > 0 ? "in to out" : "out to in");
const faceWords = (v) => (Math.abs(v) < .05 ? "square" : v > 0 ? "closed" : "open");
const lowWords = (v) => (isNum(v) ? (v < 0 ? "before the ball" : "past the ball") : "not found");

/** The head's way from in front of a right-handed player, the target to the right. */
function pathArt(r, topMs) {
  const P = r.points, W = 560, H = 300, pad = 14, foot = 34;
  const xs = [0, ...P.map((p) => p[1])], zs = [0, ...P.map((p) => p[3])];
  const [x0, x1, z0, z1] = [Math.min(...xs), Math.max(...xs), Math.min(...zs), Math.max(...zs)];
  const k = Math.min((W - 2 * pad) / Math.max(.1, x1 - x0), (H - pad - foot) / Math.max(.1, z1 - z0)), left = (W - k * (x1 - x0)) / 2;
  const X = (x) => (left + k * (x - x0)).toFixed(1), Y = (z) => (H - foot - k * (z - z0)).toFixed(1);
  const line = (cls, of) => s("polyline", { class: cls, points: P.filter(of).map((p) => `${X(p[1])},${Y(p[3])}`).join(" ") });
  const ball = P.filter((p) => p[0] <= r.contact_ms).pop() || P[P.length - 1];
  return s("svg", { viewBox: `0 0 ${W} ${H}`, class: "path-art", role: "img", "aria-label": "The clubhead's path, seen from the front" },
    s("path", { class: "shot-grid", d: `M0 ${Y(0)}H${W}` }),
    line("path-back", (p) => p[0] <= topMs + 4), line("path-back path-after", (p) => p[0] >= r.contact_ms),
    line("path-down", (p) => p[0] >= topMs && p[0] <= r.contact_ms),
    s("circle", { class: "shot-end", cx: X(ball[1]), cy: Y(ball[3]), r: 6 }),
    s("text", { class: "shot-ax", x: 0, y: H - 6 }, "Seen from the front, target to the right"));
}

/** pathCard(sw) -> element, or null for a swing without the club's calibration. */
function pathCard(sw) {
  if (!hasPath(sw)) return null;
  const body = h("div", null, h("p", { class: "muted contact-none" }, "Working out the path…"));
  const el = h("section", { class: "contact path", "data-path": "loading" },
    h("div", { class: "band-head" }, h("h2", { class: "band-title" }, "The path"), h("span", { class: "est", title: "Checked against video of 36 swings, all from one day." }, "estimate")), body);
  const no = (why) => { el.dataset.path = "none"; body.replaceChildren(h("p", { class: "muted contact-none" }, why)); };
  // ask again until the clip is read; the card is only drawn anew when it is
  let waited = false;
  const later = () => { waited = true; setTimeout(() => { if (el.isConnected) swingPath(sw).then((r) => (r.video && r.video.state === "reading" ? later() : show(r)), later); }, 3000); };
  const show = (r) => {
    if (!r.available) return no(r.why);
    const fp = faceToPath(sw, r), d = r.descent_deg, low = r.low_point_in, seen = r.path_from === "video", clip = r.video || {};
    body.replaceChildren(h("div", { class: "strike-in" }, pathArt(r, sw.v2_top_ms), h("div", null,
      h("div", { class: "shot-nums contact-nums" },
        num("path", "Swing path", f0(Math.abs(r.path_deg)), "°", `${pathWords(r.path_deg)}${seen ? ", from the video" : ""} (±${pm(r, "path_deg")})`),
        seen ? num("club-path", "Path from the club alone", f0(Math.abs(r.club_path_deg)), "°", `${pathWords(r.club_path_deg)} (±${pm(r, "club_path_deg")})`) : null,
        num("face-path", "Face to path", isNum(fp) ? f0(Math.abs(fp)) : "–", isNum(fp) ? "°" : "", isNum(fp) ? `${faceWords(Math.round(fp))} (±${FACE_PATH_PM})` : "no face angle"),
        num("plane", "Swing plane", isNum(r.plane_deg) ? f0(r.plane_deg) : "–", isNum(r.plane_deg) ? "°" : "", isNum(r.plane_deg) ? `from the ground (±${pm(r, "plane_deg")})` : "not found"),
        num("descent", "Angle of descent", f1(Math.abs(d)), "°", `${d < -.05 ? "coming up" : "coming down"} (±${pm(r, "descent_deg")})`),
        num("low", "Low point", isNum(low) ? f0(Math.abs(low)) : "–", isNum(low) ? "in" : "", `${lowWords(low)}${isNum(low) ? ` (±${pm(r, "low_point_in")})` : ""}`)),
      clip.state === "reading" ? h("p", { class: "muted path-video", role: "status" }, "Reading the video for a closer swing path…") : null,
      seen && waited ? h("p", { class: "muted path-video", role: "status" }, "The video has been read. The replay takes it up when you open this page again.") : null,
      clip.state === "no" ? h("p", { class: "muted path-video" }, `The swing path is the club's alone. The video couldn't be used: ${clip.why}.`) : null,
      h("p", { class: "muted path-note" }, seen
        ? "The swing path is measured against the tape on the mat, with the video and the club together; its ± is partly an estimate. The club alone, the face and face to path are measured from where the face pointed at address, so an open or closed setup changes them, but not face to path."
        : "The path and the face are both measured from where the face pointed at address, so an open or closed setup changes them, but not face to path.",
      ` The swing plane is how far the club's way down to the ball is tilted up from the ground: 90° would be straight up and down. ${r.hit ? "The drawing is adjusted so that the club comes back to the ball." : "With no ball hit, the drawing isn't brought back to where the club started."} On 36 swings filmed on one day, the club's own swing path was about 1.5° off on average and 4° at most, the swing plane 1° on average. At hits the club came down up to 4° steeper than shown here.`))));
    el.dataset.path = "yes";
    if (clip.state === "reading") later();
  };
  swingPath(sw).then(show, () => no("The server didn't answer."));
  return el;
}

export { FACE_PATH_PM, faceToPath, faceWords, hasPath, lowWords, pathCard, pathWords, pm, swingPath };
