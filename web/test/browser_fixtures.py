#!/usr/bin/env python3
"""
Records real MediaRecorder clips with headless Google Chrome and its fake camera, to test
web/mediatimes.py (and the live recorder) without a webcam:

    python3 web/test/browser_fixtures.py OUT_DIR [--seconds 3] [--fps 60]

Writes OUT_DIR/chrome_<n>.<mp4|webm> for each container Chrome can record, plus
chrome_<n>.frames.csv (the requestVideoFrameCallback log of the live preview, the same
columns as web/static/camera.js) and summary.json. Stdlib only. Nothing is written
outside OUT_DIR.
"""
import argparse
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

PAGE = """<!doctype html><meta charset="utf-8"><body><video id="v" muted playsinline></video><script>
const SECONDS = %(seconds)s, FPS = %(fps)s;
const TYPES = ["video/mp4;codecs=avc1", "video/webm;codecs=vp9", "video/webm;codecs=vp8"];
async function post(path, body) { await fetch(path, { method: "POST", body }); }
async function one(type, n) {
  const stream = await navigator.mediaDevices.getUserMedia({ video: { frameRate: { ideal: FPS }, width: 640, height: 480 } });
  const v = document.getElementById("v"); v.srcObject = stream; await v.play();
  const log = [];
  const cb = (now, md) => { log.push([md.presentedFrames, md.mediaTime, md.captureTime ?? "", md.expectedDisplayTime,
                                      performance.timeOrigin + now]); v.requestVideoFrameCallback(cb); };
  v.requestVideoFrameCallback(cb);
  const rec = new MediaRecorder(stream, { mimeType: type, videoBitsPerSecond: 4e6 });
  const parts = []; rec.ondataavailable = (e) => e.data.size && parts.push(e.data);
  const done = new Promise((r) => (rec.onstop = r));
  const t0 = performance.timeOrigin + performance.now();
  rec.start(500);
  await new Promise((r) => setTimeout(r, SECONDS * 1000));
  rec.stop(); await done;
  stream.getTracks().forEach((t) => t.stop());
  const ext = type.startsWith("video/mp4") ? "mp4" : "webm";
  await post(`/clip?name=chrome_${n}.${ext}`, new Blob(parts));
  const csv = "presented,media_time_s,capture_time_ms,expected_display_ms,wall_ms\\n" + log.map((r) => r.join(",")).join("\\n") + "\\n";
  await post(`/clip?name=chrome_${n}.frames.csv`, csv);
  return { type, ext, start_wall_ms: t0, frames_logged: log.length, settings: stream.getVideoTracks()[0]?.getSettings?.() };
}
(async () => {
  const out = []; let n = 1;
  for (const t of TYPES) {
    if (!MediaRecorder.isTypeSupported(t)) { out.push({ type: t, supported: false }); continue; }
    if (out.some((o) => o.ext && t.includes(o.ext))) continue;      // one clip per container
    try { out.push(await one(t, n++)); } catch (e) { out.push({ type: t, error: String(e) }); }
  }
  await post("/done", JSON.stringify({ ua: navigator.userAgent, clips: out }));
})();
</script>"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--seconds", type=float, default=3)
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--timeout", type=float, default=60)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    finished = threading.Event()
    page = (PAGE % {"seconds": a.seconds, "fps": a.fps}).encode()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *x):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(page)

        def do_POST(self):
            u = urlparse(self.path)
            data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if u.path == "/clip":
                name = Path(parse_qs(u.query)["name"][0]).name
                (a.out / name).write_bytes(data)
            elif u.path == "/done":
                (a.out / "summary.json").write_text(json.dumps(json.loads(data), indent=2))
                finished.set()
            self.send_response(204)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    profile = Path(tempfile.mkdtemp(prefix="gpp_chrome_"))
    cmd = [CHROME, "--headless=new", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
           "--autoplay-policy=no-user-gesture-required", f"--user-data-dir={profile}", "--no-first-run",
           f"http://127.0.0.1:{srv.server_address[1]}/"]
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ok = finished.wait(a.timeout)
    finally:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
        srv.shutdown()
        shutil.rmtree(profile, ignore_errors=True)
    if not ok:
        sys.exit("Chrome didn't finish in time")
    print((a.out / "summary.json").read_text())


if __name__ == "__main__":
    main()
