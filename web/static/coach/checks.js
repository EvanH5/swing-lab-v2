/* What has to be checked before a tip may be shown (user, 2026-12-21: each tip stays locked until the number behind it has been
 * checked against a reference). The goals are the notebook's Measurable performance goals; "contact" isn't in there, so its goal
 * is this project's own choice: 95 of 100 spots within what the site calls a solid hit.
 *
 * Two of them unlock by themselves, from what is measured here:
 *   tempo    the swings filmed and marked by hand (GET /api/videos, the same ones Lab > Video vs sensor scores)
 *   contact  the hits the player marked (GET /api/strike, swinglab/strike.py correction())
 * Face and speed need a launch monitor session. When it meets the goal, their key goes into V2_CHECKED (ui/v2.js), as before.
 */
import { api } from "../core/api.js";
import { f1, isNum, mean } from "../core/fmt.js";
import { V2_CHECKED } from "../ui/v2.js";
import { SOLID } from "../ui/strikemap.js";

const NEED = 10;                       // swings per check (notebook: at least 10 per test)
const GOALS = { tempo: [4, 8], speed: [2, 5], face: [1, 2] };       // average, every swing: %, %, degrees

/** The tempo check from the filmed swings of one board: { n, avg, worst, passed }. The average is of the error's size, so errors of opposite sign can't cancel. */
function scoreTempo(videos, board, [avgGoal, everyGoal] = GOALS.tempo) {
  const off = videos.filter((v) => v.scored !== false && v.board === board).map((v) => {
    const k = board === "v2" ? v.sketch_1ms || {} : v.sketch || {}, r = isNum(k.backswing_ms) && k.downswing_ms ? k.backswing_ms / k.downswing_ms : k.tempo_ratio;
    return isNum(r) && v.video_ratio ? Math.abs(r / v.video_ratio - 1) * 100 : null;
  }).filter(isNum);
  const avg = mean(off), worst = off.length ? Math.max(...off) : null;
  return { n: off.length, avg, worst, passed: off.length >= NEED && avg <= avgGoal && worst <= everyGoal };
}
/** The contact check from the marked hits: { n, worst (mm, 95 of 100), passed }. */
function scoreContact(m) {
  const worst = m && isNum(m.within) ? m.within : null;
  return { n: (m && m.marks) || 0, worst, passed: !!m && m.marks >= NEED && worst !== null && worst <= SOLID };
}

/**
 * The checks for a board, in the order the tips matter:
 * [{ id, name, passed, state: "passed" | "missed" | "open", now, takes, tips, link: [text, href] | null }]
 */
function checksFrom({ videos, marks, checked = V2_CHECKED }, board) {
  const v2 = board === "v2", out = [];
  const made = (id, name, passed, missed, now, takes, tips, link) => out.push({ id, name, passed, state: passed ? "passed" : missed ? "missed" : "open", now, takes, tips, link: link || null });
  if (v2) {
    const face = checked.v2_face_deg, speed = checked.v2_speed_c_mps, c = marks ? scoreContact(marks) : null;
    made("face", "Face at impact", !!face, false, face ? `Checked: ${face}.` : "Not checked yet.",
      `${NEED} real balls next to a launch monitor: ${GOALS.face[0]}° off on average or less, never more than ${GOALS.face[1]}°. This has to wait for a head with a metal face. Tips then count only swings made after the alignment calibration.`, "Open or closed face, a face that changes from swing to swing");
    made("contact", "Where you hit it", !!c && c.passed, !!c && !c.passed && c.n >= NEED, !c ? "Swing Lab couldn't read the marked hits." : `${c.n} of ${NEED} hits marked.${c.worst !== null ? ` 95 of 100 spots are within ${f1(c.worst)} mm.` : ""}`,
      `Mark where ${NEED} hits really were, on their swing pages. Foam balls and rubber tees count, but only for a club without the alignment calibration: a calibrated club's spots come from a newer method that marks don't check yet. 95 of 100 spots have to be within ${SOLID} mm.`, "Toe, heel, high or low hits, hits spread over the face", ["Pick a swing to mark", "#/swings"]);
    made("speed", "Club speed", !!speed, false, speed ? `Checked: ${speed}.` : "Not checked yet.",
      `${NEED} swings next to a launch monitor: ${GOALS.speed[0]} % off on average or less, never more than ${GOALS.speed[1]} %. No ball is needed if yours shows club speed without one.`, "Slowing down in a session. With the face: fast swings that cost you the face");
  }
  const t = videos ? scoreTempo(videos, board) : null, by = v2 && checked.v2_ratio_1ms;
  made("tempo", "Tempo", !!by || (!!t && t.passed), !by && !!t && !t.passed && t.n >= NEED,
    by ? `Checked: ${by}.` : !t ? "Swing Lab couldn't read the filmed swings." : !t.n ? "No swings of this club filmed and marked yet." : `${t.n} swing${t.n === 1 ? "" : "s"} filmed and marked: ${f1(t.avg)} % off on average, ${f1(t.worst)} % at worst.`,
    `${NEED} swings filmed in slow motion and marked by hand: ${GOALS.tempo[0]} % off on average or less, never more than ${GOALS.tempo[1]} %.`, "A quick or long backswing, a tempo that changes from swing to swing", ["Video vs sensor", "#/lab/video"]);
  return out;
}

/** GET, or null when it fails or doesn't answer in time: the page then says so instead of waiting for ever. */
const read = (path, sec = 10) => Promise.race([api(path).catch(() => null), new Promise((ok) => setTimeout(ok, sec * 1000, null))]);

/** The checks for a board as they stand. One that can't be read stays locked. */
async function loadChecks(board) {
  const [v, m] = await Promise.all([read("/api/videos"), board === "v2" ? read("/api/strike") : null]);
  return checksFrom({ videos: v && v.videos, marks: m && isNum(m.marks) ? m : null }, board);
}
const passedOf = (checks) => Object.fromEntries(checks.map((c) => [c.id, c.passed]));

export { NEED, checksFrom, loadChecks, passedOf, read, scoreContact, scoreTempo };
