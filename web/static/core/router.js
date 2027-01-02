// Hash routing. Player pages: #/ (Today), #/swings, #/d/<day>, #/s/<session>[/<n>], #/progress, #/coach, #/compare.
// Lab pages: #/lab/<page>. Old links (#/record, #/import, #/video, #/raw…) are redirected to their new home.
import { h } from "./dom.js";
import { S } from "./state.js";
import { setShell } from "../ui/shell.js";
import { pageToday } from "../pages/today.js";
import { pageSwings } from "../pages/swings.js";
import { pageDay } from "../pages/day.js";
import { pageSession } from "../pages/session.js";
import { pageSwing } from "../pages/swing.js";
import { pageCompare } from "../pages/compare.js";
import { pageProgress } from "../pages/progress.js";
import { pageCoach } from "../pages/coach.js";
import { pageVideo } from "../lab/video.js";
import { pageShot } from "../lab/shot.js";
import { pageRecord } from "../lab/record.js";
import { pageImport } from "../lab/import.js";
import { pageRaw, pageRawList } from "../lab/raw.js";
import { pageSessions } from "../lab/sessions.js";
import { pageHealth } from "../lab/health.js";
import { pageBench } from "../lab/bench.js";
import { pageLabTests } from "../lab/tests.js";
import { pageSettings } from "../pages/settings.js";
import { pageLabSwing } from "../lab/swing.js";
import { emptyState } from "../ui/empty.js";

/** Old path → new path (or null). Kept so bookmarks and links in notes still open. */
function redirectOf(path) {
  const m = path.match(/^\/(record|import|video|raw)(\/.*)?$/);
  if (m) return "/lab/" + m[1] + (m[1] === "raw" ? m[2] || "" : "");
  if (/^\/lab\/?$/.test(path)) return "/lab/record";
  if (path === "/lab/settings") return "/settings";
  if (path === "/goals") return "/settings";
  return null;
}

const TITLES = {
  today: "Today", swings: "Swings", progress: "Progress", coach: "Coach", compare: "Compare",
  record: "Record", import: "Import video", video: "Video vs sensor", shot: "Shot video", raw: "Raw captures",
  sessions: "Sessions", health: "Sensor health", bench: "Bench tests", tests: "Phone tests", settings: "Settings",
};

/** Runs a page's cleanup. A page that was still loading keeps its list (const cleanup = S.cleanup before its first await):
 *  list.gone tells it the player has moved on, and anything it still adds is cleaned up at once. */
function leave(list) {
  const run = (f) => { try { f(); } catch (e) { /* ignore */ } };
  list.gone = true;
  list.forEach(run);
  list.push = (...f) => { f.forEach(run); return 0; };
}

let routeSeq = 0, first = true;
/** opts.stay: the same page again (another level of detail), so keep the place on it. */
async function route(opts) {
  const seq = ++routeSeq;
  leave(S.cleanup);
  S.cleanup = [];
  S.rec.token = null;
  let raw = location.hash.slice(1) || "/";
  let [path, qs] = raw.split("?");
  const to = redirectOf(path);
  if (to) {
    path = to;
    history.replaceState(null, "", "#" + to + (qs ? "?" + qs : ""));
  }
  const query = new URLSearchParams(qs || "");
  const parts = path.split("/").filter(Boolean).map(decodeURIComponent);
  const lab = parts[0] === "lab";
  const p = lab ? parts.slice(1) : parts;
  const navKey = lab ? (p[0] === "s" ? "sessions" : p[0] || "record")
    : !p.length ? "today" : ["d", "s", "swings"].includes(p[0]) ? "swings" : p[0];
  const mode = lab ? "lab" : "player";                   // Settings has the Player's look, also when opened from the Lab
  setShell(mode, navKey, location.hash || "#/");
  document.title = "Swing Lab · " + (TITLES[navKey] || "Swing Lab");
  const main = document.getElementById("main");
  const fresh = h("div", { class: "page page-" + navKey + (opts && opts.stay ? " same" : "") });
  // a slow page shows a thin bar at the top (after 250 ms, so quick pages don't flash)
  const busy = setTimeout(() => { document.body.classList.add("loading"); main.setAttribute("aria-busy", "true"); }, 250);
  try {
    if (lab) {
      if (p[0] === "s" && p[1] && p[2]) await pageLabSwing(fresh, p[1], parseInt(p[2], 10));
      else if (p[0] === "record") await pageRecord(fresh);
      else if (p[0] === "import") await pageImport(fresh);
      else if (p[0] === "video") await pageVideo(fresh);
      else if (p[0] === "shot") await pageShot(fresh, query);
      else if (p[0] === "raw" && p[1]) await pageRaw(fresh, p[1], parseInt(p[2] || "0", 10));
      else if (p[0] === "raw") await pageRawList(fresh);
      else if (p[0] === "sessions") await pageSessions(fresh);
      else if (p[0] === "health") await pageHealth(fresh);
      else if (p[0] === "bench") await pageBench(fresh, p[1]);
      else if (p[0] === "tests") await pageLabTests(fresh);
      else notFound(fresh);
    } else if (!p.length) await pageToday(fresh);
    else if (p[0] === "swings") await pageSwings(fresh, query);
    else if (p[0] === "d" && p[1]) await pageDay(fresh, p[1]);
    else if (p[0] === "s" && p[2]) await pageSwing(fresh, p[1], parseInt(p[2], 10), query);
    else if (p[0] === "s" && p[1]) await pageSession(fresh, p[1]);
    else if (p[0] === "compare") await pageCompare(fresh, query);
    else if (p[0] === "progress") await pageProgress(fresh, query);
    else if (p[0] === "coach") await pageCoach(fresh, query);
    else if (p[0] === "settings") await pageSettings(fresh);
    else notFound(fresh);
  } catch (e) {
    console.error(e);
    const offline = e instanceof TypeError && /fetch|network|load/i.test(e.message);
    fresh.replaceChildren(emptyState(offline ? "Can't reach Swing Lab" : "This page didn't load",
      offline ? "The Mac running Swing Lab didn't answer. Check it's on, awake and on the same Wi-Fi, then try again." : "Something went wrong: " + e.message,
      "Try again", null, () => route()));
  }
  clearTimeout(busy);
  if (seq === routeSeq) { document.body.classList.remove("loading"); main.removeAttribute("aria-busy"); }
  if (seq !== routeSeq) return;
  const y = opts && opts.stay ? window.scrollY : 0;
  main.replaceChildren(fresh);
  window.scrollTo(0, y);
  if (!first) main.focus({ preventScroll: true });
  first = false;
  // charts measure their width once they are in the page
  requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
}

function notFound(main) {
  main.append(emptyState("Page not found", "That link doesn't match a page in Swing Lab.", "Go to Today", "#/"));
}

export { redirectOf, route };
