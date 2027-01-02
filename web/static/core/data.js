import { api } from "./api.js";
import { $ } from "./dom.js";
import { S } from "./state.js";

async function getProfile(session, swing) {
  const key = session + "/" + swing;
  if (!S.profiles.has(key)) {
    const r = await api(`/api/profile/${encodeURIComponent(session)}/${swing}`);
    S.profiles.set(key, r.points || []);
  }
  return S.profiles.get(key);
}

async function getV2Raw(session, swing) {
  const key = "v2raw:" + session + "/" + swing;
  if (!S.profiles.has(key)) S.profiles.set(key, await api(`/api/v2raw/${encodeURIComponent(session)}/${swing}`));
  return S.profiles.get(key);
}

/** [[t, deg/s]] for the curve of a v2 swing. It ends at a hit or a knock on the mat (but reaches impact): that shakes the gyro, and
 *  what it reads next isn't the club turning. */
function curvePoints(raw) {
  const end = raw.end_ms, pts = raw.points.filter((r) => end == null || r[0] <= end).map((r) => [r[0], r[4]]);
  if (end != null && pts.length) pts.push([Math.max(end, raw.events.impact ?? end), pts[pts.length - 1][1]]);
  return pts;
}

// ---------- video vs sensor
let _videos = null;
async function videosData() { if (!_videos) _videos = await api("/api/videos"); return _videos; }

function resetVideos() { _videos = null; }

export { _videos, curvePoints, getProfile, getV2Raw, resetVideos, videosData };
