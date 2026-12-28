import { api } from "./api.js";
import { setRecDot } from "../ui/shell.js";
import { shortDay } from "./fmt.js";

// ------------------------------------------------------------------ state
const S = {
  sessions: [],
  all: [],                 // every real swing in time order (/api/swings), with day + day_n
  tests: [],               // the same for bench and synthetic swings: never in goals, tips or progress
  byKey: new Map(),        // "session:swing" -> swing, tests too
  openDays: new Set(),     // days expanded in the sidebar
  profiles: new Map(),
  cleanup: [],
  rec: { since: 0, polling: false, status: null, log: [], onEvent: null },
};

// ------------------------------------------------------------------ swing names
// A day's swings are numbered 1, 2, 3… in time order across every session that day (USB unplugs split
// a day into several sessions, each restarting at swing 1). "Nov 11 · Swing 7" is the 7th swing that
// day, so it lines up with the 7th clip on the phone, and the time of day matches the clip's time.
const skey = (session, swing) => session + ":" + swing;
const info = (session, swing) => S.byKey.get(skey(session, swing)) || null;

/** "Swing 7", or "Test 7" for a bench or synthetic one. */
const dayName = (x) => `${x.test ? "Test" : "Swing"} ${x.day_n || x.swing}`;
/** The swings a swing is numbered with: that day's, real ones or tests. */
const dayMates = (x) => (x.test ? S.tests : S.all).filter((y) => y.day === x.day);
function swingName(session, swing) { const x = info(session, swing); return x ? dayName(x) : `Swing ${swing}`; }
function swingFull(session, swing) { const x = info(session, swing); return x ? `${shortDay(x.day)} · ${dayName(x)}` : `${session} #${swing}`; }

const swingHref = (session, swing) => `#/s/${session}/${swing}`;
const dayHref = (day) => `#/d/${day}`;
const dayOfSession = (x) => (x.start || x.name).slice(0, 10);

/** Reloads the session and swing lists (S.sessions, S.all) and the recording indicator. */
async function refreshSessions() {
  const [r, sw] = await Promise.all([api("/api/sessions"), api("/api/swings")]);
  S.sessions = r.sessions;
  S.tests = (sw.swings || []).filter((x) => x.test);
  S.all = (sw.swings || []).filter((x) => !x.test);
  // an older server.py doesn't send day / day_n: number them here the same way
  let day = null, n = 0;
  for (const x of S.all) {
    if (x.day_n) continue;
    x.day = (x.time || x.session).slice(0, 10);
    n = x.day === day ? n + 1 : 1;
    day = x.day;
    x.day_n = n;
  }
  S.byKey = new Map([...S.all, ...S.tests].map((x) => [skey(x.session, x.swing), x]));
  setRecDot(r.recording);
}

export { S, dayHref, dayMates, dayName, dayOfSession, info, refreshSessions, skey, swingFull, swingHref, swingName };
