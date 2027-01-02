// Opens a slow-motion clip in the browser so that shottrack.js can look at its pictures, one by one and in full size.
import { api } from "../core/api.js";
import { mediaUrl } from "../ui/video.js";

/** One picture's own time (s), once it is up; null when none came (it was up already). */
function seek(v, t) {
  return new Promise((res) => {
    const end = (mt) => { clearTimeout(guard); res(mt); }, guard = setTimeout(() => end(null), 1200);
    v.requestVideoFrameCallback((_, md) => end(md.mediaTime));
    v.currentTime = t;
  });
}

/** openClip("data/video/..", fps it was filmed at) -> { video (the element), slow (how many times slower it plays), times (real ms of each frame), w, h, get }: shottrack.js's src. */
async function openClip(path, fps) {
  const ft = (await api(`/api/video_frames?path=${encodeURIComponent(path)}`)).frame_times;
  if (!ft || ft.length < 30) throw new Error("No frame times were found in the file.");
  const v = Object.assign(document.createElement("video"), { muted: true, playsInline: true, preload: "auto", src: mediaUrl(path) });
  await new Promise((res, rej) => { v.onloadeddata = res; v.onerror = () => rej(new Error("This browser can't play the clip. Safari plays the iPhone's own files.")); });
  if (!v.requestVideoFrameCallback) throw new Error("This browser is too old to read single pictures from a clip.");
  const gaps = ft.slice(1).map((t, i) => t - ft[i]).sort((a, b) => a - b), slow = Math.max(1, fps * gaps[gaps.length >> 1]);
  const w = v.videoWidth, h = v.videoHeight, c = document.createElement("canvas"), g = c.getContext("2d", { willReadFrequently: true });
  const end = ft.length - 1, gap = gaps[gaps.length >> 1], nearest = (mt) => { let lo = 0, hi = end; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (ft[m] <= mt) lo = m; else hi = m; } return mt - ft[lo] < ft[hi] - mt ? lo : hi; };
  const src = { video: v, fps, slow, times: ft.map((t) => t * 1000 / slow), w, h, onpicture: null, async get(idx, box, scale) {
    const b = box || { x: 0, y: 0, w, h }, W = Math.floor(b.w / scale), H = Math.floor(b.h / scale), got = new Map(), n = idx.length, want = new Set(idx);
    c.width = W; c.height = H;
    const take = (i, mt) => {
      if (got.has(i) || !want.has(i)) return;
      g.drawImage(v, b.x, b.y, W * scale, H * scale, 0, 0, W, H);
      const d = g.getImageData(0, 0, W, H).data, px = new Uint8Array(W * H);
      for (let p = 0, j = 0; j < px.length; p += 4, j++) px[j] = d[p];          // red: a yellow ball hardly differs from grass in grey
      got.set(i, { t: mt * 1000 / slow, px, w: W, h: H });
      if (src.onpicture) src.onpicture(got.size / n);
    };
    const to = async (i) => { const mt = await seek(v, ft[i] + 0.3 * ((ft[i + 1] || ft[i] + gap) - ft[i])); take(i, mt === null ? ft[i] : mt); };
    if (n > 20 && idx[n - 1] - idx[0] === n - 1) {                               // every picture of a stretch: playing it is faster than looking each one up
      await to(idx[0]);
      v.playbackRate = 0.5;
      await new Promise((res, rej) => {
        const last = ft[idx[n - 1]], done = (e) => { clearTimeout(guard); v.pause(); if (e instanceof Error) rej(e); else res(); }, guard = setTimeout(done, (last - ft[idx[0]]) * 2000 + 4000);
        const up = (_, md) => { try { take(nearest(md.mediaTime), md.mediaTime); } catch (e) { return done(e); } if (md.mediaTime >= last || v.ended) done(); else v.requestVideoFrameCallback(up); };
        v.requestVideoFrameCallback(up);
        v.play().catch(() => done());
      });
    }
    for (const i of idx) if (!got.has(i)) await to(i);
    return idx.map((i) => got.get(i)).sort((p, q) => p.t - q.t).filter((f, k, all) => !k || f.t > all[k - 1].t);      // the same picture twice counts once
  } };
  return src;
}

export { openClip, seek };
