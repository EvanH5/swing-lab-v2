#!/usr/bin/env python3
"""
Tests web/static/camera.js in headless Google Chrome with its fake camera (no webcam needed):

    python3 web/test/camera_test.py [OUT_DIR]

The page feeds the Clipper the Record events of three armings: one ending in a swing
(clip kept), one cancelled (clip thrown away), one interrupted by a new arming (the first
thrown away, the second kept). Checks: exactly two clips, each with a frame log, a measured
frame rate, a container mp4/webm, and frame times that web/mediatimes.py can read and that
agree with the frame log. Exit code 1 on a failure. Writes only into OUT_DIR (default: a
temporary folder that is deleted).
"""
import json
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
WEB = HERE.parent
sys.path.insert(0, str(WEB))
import mediatimes  # noqa: E402

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

PAGE = """<!doctype html><meta charset="utf-8"><body><video id="v"></video>
<script src="/camera.js"></script><script>
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const post = (p, b) => fetch(p, { method: "POST", body: b });
(async () => {
  const log = [];
  try {
    const cam = new SwingCam.Camera(document.getElementById("v"));
    const got = await cam.open(null, { fps: 60 });
    const clips = [];
    const c = new SwingCam.Clipper(cam, {
      onClip: async (clip, target) => {
        clips.push(target.swing);
        await post(`/clip?name=swing_${String(target.swing).padStart(2, "0")}.${clip.ext}`, clip.blob);
        await post(`/clip?name=swing_${String(target.swing).padStart(2, "0")}.frames.csv`,
                   SwingCam.framesCsv(clip.frames, { fps_measured: clip.fps.toFixed(2), mime: clip.mime }));
        log.push({ swing: target.swing, fps: clip.fps, frames: clip.frames.length, mime: clip.mime, size: clip.blob.size,
                   start_wall_ms: clip.start_wall_ms });
      },
      onState: (s, m) => log.push({ state: s, msg: m }),
    });
    // 1: arming -> armed -> swing  (kept)
    await c.event({ kind: "arming" }); await sleep(800); await c.event({ kind: "armed" }); await sleep(1000);
    await c.event({ kind: "swing", session: "S", swing: 1 }); await sleep(2200);
    // 2: arming -> cancelled (thrown away)
    await c.event({ kind: "arming" }); await sleep(800);
    await c.event({ kind: "arm_abort", text: "# Cancelled." }); await sleep(300);
    // 3: arming, a second arming (first thrown away), swing (kept)
    await c.event({ kind: "arming" }); await sleep(600);
    await c.event({ kind: "arming" }); await sleep(1200);
    await c.event({ kind: "swing", session: "S", swing: 3 }); await sleep(2500);
    log.push({ settings: got.settings, liveFps: cam.liveFps(), type: SwingCam.pickType() });
  } catch (e) { log.push({ error: String(e && e.stack || e) }); }
  await post("/done", JSON.stringify(log));
})();
</script>"""


def main():
    keep = len(sys.argv) > 1
    out = Path(sys.argv[1]) if keep else Path(tempfile.mkdtemp(prefix="gpp_cam_"))
    out.mkdir(parents=True, exist_ok=True)
    done, result = threading.Event(), {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *x):
            pass

        def do_GET(self):
            body = (WEB / "static" / "camera.js").read_bytes() if self.path == "/camera.js" else PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript" if self.path == "/camera.js" else "text/html")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            u = urlparse(self.path)
            data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if u.path == "/clip":
                (out / Path(parse_qs(u.query)["name"][0]).name).write_bytes(data)
            else:
                result["log"] = json.loads(data)
                done.set()
            self.send_response(204)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    prof = Path(tempfile.mkdtemp(prefix="gpp_chrome_"))
    p = subprocess.Popen([CHROME, "--headless=new", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                          "--autoplay-policy=no-user-gesture-required", f"--user-data-dir={prof}", "--no-first-run",
                          f"http://127.0.0.1:{srv.server_address[1]}/"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ok = done.wait(60)
    finally:
        p.terminate()
        p.wait(10)
        srv.shutdown()
        shutil.rmtree(prof, ignore_errors=True)
    fails = []
    if not ok:
        fails.append("Chrome didn't finish")
    log = result.get("log", [])
    for e in log:
        if "error" in e:
            fails.append("page error: " + e["error"])
    clips = [e for e in log if "swing" in e]
    print("states:", " / ".join(e["msg"] for e in log if "state" in e))
    if [c["swing"] for c in clips] != [1, 3]:
        fails.append(f"expected clips for swings 1 and 3 only, got {[c['swing'] for c in clips]}")
    for c in clips:
        stem = out / f"swing_{c['swing']:02d}"
        vid = next((f for f in out.glob(stem.name + ".*") if f.suffix in (".mp4", ".webm")), None)
        if not vid:
            fails.append(f"swing {c['swing']}: no clip file")
            continue
        ft = mediatimes.frame_times(vid)
        rows = [l for l in (stem.with_suffix(".frames.csv")).read_text().splitlines() if l[:1].isdigit()]
        # the recorder starts a moment after the request and stops 1.5 s after the swing: the
        # container and the log should hold about the same number of frames (+-15 %)
        n_ok = ft and rows and abs(len(ft) - len(rows)) <= max(3, 0.15 * len(rows))
        print(f"swing {c['swing']}: {vid.name} {c['size'] // 1024} KB, {c['mime']}, container {len(ft or [])} frames "
              f"over {ft[-1] if ft else 0:.2f} s, frame log {len(rows)} rows, measured {c['fps']:.1f} fps")
        if not n_ok:
            fails.append(f"swing {c['swing']}: container frames and frame log disagree")
        if not c["fps"] or c["fps"] < 5:
            fails.append(f"swing {c['swing']}: no measured frame rate")
    extra = next((e for e in log if "settings" in e), {})
    print("camera settings:", {k: extra.get("settings", {}).get(k) for k in ("width", "height", "frameRate")},
          "type:", extra.get("type"))
    if not keep:
        shutil.rmtree(out, ignore_errors=True)
    print("PASS" if not fails else "FAIL\n- " + "\n- ".join(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
