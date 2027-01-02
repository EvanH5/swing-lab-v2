// Runs static/video/shottrack.js on clips without a browser: node shot_track.mjs < jobs > tracks, one JSON per line.
// A job: { clip, times (ms), w, h, view, impact?, near?, club?, mesh? (path), high? (m) }. Needs ffmpeg. Used by shot_check.py.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import { follow, makeClub } from "../static/video/shottrack.js";

/** The clip's red picture, as the browser's canvas gives it. */
function open(j) {
  const { w, h } = j, raw = execFileSync("ffmpeg", ["-v", "error", "-i", j.clip, "-vf", "format=gbrp,extractplanes=r", "-f", "rawvideo", "-pix_fmt", "gray", "-fps_mode", "passthrough", "-"], { maxBuffer: 2 ** 31 });
  return { times: j.times, w, h, get: async (idx, box, scale) => idx.map((i) => {
    const b = box || { x: 0, y: 0, w, h }, W = Math.floor(b.w / scale), H = Math.floor(b.h / scale), px = new Uint8Array(W * H), at = i * w * h;
    if (scale === 1) for (let y = 0; y < H; y++) px.set(raw.subarray(at + (b.y + y) * w + b.x, at + (b.y + y) * w + b.x + W), y * W);
    else for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) px[y * W + x] = raw[at + (b.y + y * scale) * w + b.x + x * scale];
    return { t: j.times[i], px, w: W, h: H };
  }) };
}

for (const line of fs.readFileSync(0, "utf8").split("\n").filter(Boolean)) {
  const j = JSON.parse(line);
  let out;
  try {
    const t = await follow(open(j), j), f = 26 / 36 * Math.max(j.w, j.h), far = f * 0.02135 / t.rest.r;
    out = { view: j.view, w: j.w, h: j.h, rest: t.rest, t0: t.t0, ball: t.ball, head: [] };
    if (j.club) out.head = t.head(makeClub(j.club, new Uint8Array(fs.readFileSync(j.mesh)).buffer), f, Math.asin((j.high || 0.5) / far));
  } catch (e) { out = { why: e.message, rest: e.rest || null }; }
  console.log(JSON.stringify(out));
}
