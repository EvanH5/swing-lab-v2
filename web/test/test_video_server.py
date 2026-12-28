#!/usr/bin/env python3
"""
End-to-end tests of the Swing Lab's video features (live clips, phone link, 240 fps import),
against a TEMPORARY project folder (nothing is written to the real data/ or the vault):

    python3 web/test/test_video_server.py [-v]

Needs Google Chrome (for real MediaRecorder clips, via browser_fixtures.py) and pyserial.
What it does:
  * copies one real session (2026-11-11_ApproachWedge_03) and one of its iPhone clips into the
    temporary project (read-only use of the originals), plus a fake video inbox;
  * runs web/server.py (through serve_test.py) on free ports with SWINGLAB_APP_DIR in the temp folder;
  * records a session from web/test/fake_board.py: arming events, cancelled arming, swing anchor;
  * pairs a "phone" over HTTPS (trusting the test CA), checks refusals, uploads a Chrome clip + frame
    log, and checks the Mac gets the clip event, the frame log keeps the clock anchor and live_prior;
  * clip priority (240 fps before live, hand picks first);
  * 240 fps import: proposal, confirm (copy, never overwrite), not offered again, original untouched.
"""
import csv
import hashlib
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
WEB = HERE.parent
REPO = WEB.parent
sys.path.insert(0, str(REPO / "logger"))
from project_paths import PROJECT as REAL  # noqa: E402

SESSION = "2026-11-11_ApproachWedge_03"
CLIP = REAL / "data" / "video" / SESSION / "swing_02.mov"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="gpp_video_test_"))
        proj, cls.vault = cls.tmp / "project", cls.tmp / "vault"
        (proj / "data" / "raw").mkdir(parents=True)
        (proj / "data" / "video").mkdir(parents=True)
        (cls.vault / "Sessions").mkdir(parents=True)
        shutil.copytree(REAL / "data" / "raw" / SESSION, proj / "data" / "raw" / SESSION)
        for f in (proj / "data" / "raw" / SESSION).rglob("*"):
            os.chmod(f, 0o644)
        for sub in ("tools", "analysis"):            # the server imports helpers from there (read only)
            (proj / sub).symlink_to(REAL / sub, target_is_directory=True)
        cls.inbox = cls.tmp / "inbox"
        cls.inbox.mkdir()
        cls.clip_sha = sha(CLIP)
        shutil.copyfile(CLIP, cls.inbox / "IMG_4021.MOV")
        cls.proj = proj
        # real MediaRecorder clips from headless Chrome
        cls.fx = cls.tmp / "fixtures"
        subprocess.run([sys.executable, str(HERE / "browser_fixtures.py"), str(cls.fx)], check=True, capture_output=True)
        cls.port, ph, pp = free_port(), free_port(), free_port()
        cls.phone_port = pp
        env = dict(os.environ, GPP_PROJECT=str(proj), GPP_VAULT=str(cls.vault), SWINGLAB_APP_DIR=str(cls.tmp / "app"),
                   SWINGLAB_PHONE_PORTS=f"{ph},{pp}")
        cls.ca_port = ph
        cls.srv = subprocess.Popen([sys.executable, str(HERE / "serve_test.py"), "--port", str(cls.port), "--no-browser"],
                                   env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for _ in range(100):
            try:
                cls.get("/api/version")
                break
            except OSError:
                time.sleep(0.1)
        else:
            cls.srv.terminate()
            raise RuntimeError("server didn't start:\n" + cls.srv.stdout.read()[-3000:])
        cls.board = None

    @classmethod
    def tearDownClass(cls):
        try:
            cls.post("/api/phone/stop", {})
            if cls.get("/api/record/status").get("active"):
                cls.post("/api/record/stop", {})
        except Exception:
            pass
        cls.srv.terminate()
        cls.srv.wait(10)
        if cls.board:
            cls.board.terminate()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ---- helpers
    @classmethod
    def get(cls, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{cls.port}{path}", timeout=30) as r:
            return json.loads(r.read())

    @classmethod
    def post(cls, path, body, raw=False, ctype="application/json"):
        data = body if raw else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{cls.port}{path}", data=data, method="POST",
                                     headers={"Content-Type": ctype})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())

    def phone(self, path, body=None, token=None, raw=False, ctype="application/json"):
        ctx = ssl.create_default_context(cafile=str(self.tmp / "app" / "certs" / "ca.crt"))
        h = {"Content-Type": ctype}
        if token:
            h["X-Phone-Token"] = token
        data = None if body is None else (body if raw else json.dumps(body).encode())
        req = urllib.request.Request(f"https://127.0.0.1:{self.phone_port}{path}", data=data,
                                     method="GET" if body is None else "POST", headers=h)
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def events_until(self, since, kinds, timeout=25):
        got, end = [], time.time() + timeout
        while time.time() < end:
            r = self.get(f"/api/record/events?since={since}")
            for ev in r["events"]:
                since = ev["i"] + 1
                got.append(ev)
            if kinds <= {e["kind"] for e in got}:
                break
        return got, since

    # ---- tests (run in name order)
    def test_1_frame_times_of_browser_clips(self):
        d = self.proj / "data" / "video" / "fixtures"
        d.mkdir()
        for f in self.fx.glob("chrome_*.*"):
            if f.suffix in (".mp4", ".webm"):
                shutil.copyfile(f, d / f.name)
                ft = self.get(f"/api/video_frames?path=data/video/fixtures/{f.name}")["frame_times"]
                self.assertTrue(ft and len(ft) > 30, f.name)

    def test_2_record_arming_events_and_anchor(self):
        port_file = self.tmp / "port"
        steps = "wait:3,arm,swing,wait:1,arm,cancel,wait:1,arm,calfail"
        T.board = subprocess.Popen([sys.executable, str(HERE / "fake_board.py"), "script",
                                    str(self.proj / "data" / "raw" / SESSION / "serial.log"), "--steps", steps,
                                    "--settle", "0.5", "--swing-delay", "0.3", "--port-file", str(port_file), "--hold", "120"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if port_file.exists() and port_file.read_text():
                break
            time.sleep(0.1)
        since = self.get("/api/record/status")["next_event"]
        r = self.post("/api/record/start", {"port": port_file.read_text(), "club": "Test", "notes": "video test",
                                            "vault": False, "test_log": False})
        self.assertTrue(r["ok"], r)
        T.session = r["session"]
        evs, _ = self.events_until(since, {"arming", "armed", "swing_begin", "swing", "arm_abort"})
        kinds = [e["kind"] for e in evs if e["kind"] in ("arming", "armed", "swing_begin", "swing", "arm_abort")]
        self.assertEqual(kinds[:4], ["arming", "armed", "swing_begin", "swing"], kinds)
        sw = next(e for e in evs if e["kind"] == "swing")
        self.assertIn("impact_wall_ms", sw)
        # impact is before the report started, by (profile end - peak) = 250 ms on v1
        self.assertAlmostEqual(sw["swing_begin_wall_ms"] - sw["impact_wall_ms"], 250, delta=10)
        aborts = [e["line"] for e in evs if e["kind"] == "arm_abort"]
        self.assertTrue(any(a.startswith("# Cancelled") for a in aborts), aborts)

    def test_3_phone_link(self):
        st = self.post("/api/phone/start", {})
        self.assertTrue(st["ok"], st)
        code = st["code"]["code"]
        # CA download on plain http, nothing else there
        with urllib.request.urlopen(f"http://127.0.0.1:{self.ca_port}/ca.crt", timeout=10) as r:
            self.assertIn(b"BEGIN CERTIFICATE", r.read())
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(f"http://127.0.0.1:{self.ca_port}/api/sessions", timeout=10)
        # the phone page is there; the Swing Lab itself is not
        self.assertEqual(self.phone("/api/sessions")[0], 403)
        self.assertEqual(self.phone("/api/phone/ping")[0], 401)
        wrong = "000000" if code != "000000" else "111111"
        self.assertEqual(self.phone("/api/phone/pair", {"code": wrong, "name": "x"})[0], 400)
        c, r = self.phone("/api/phone/pair", {"code": code, "name": "Test phone"})
        self.assertEqual(c, 200, r)
        tok = r["token"]
        self.assertEqual(self.phone("/api/phone/pair", {"code": code, "name": "again"})[0], 400)   # one use
        c, r = self.phone(f"/api/phone/ping?t0={time.time() * 1000}", token=tok)
        self.assertEqual(c, 200)
        self.assertLess(abs(r["server_ms"] - time.time() * 1000), 2000)
        c, r = self.phone("/api/phone/events?since=", token=tok)
        self.assertEqual(c, 200)
        self.assertIn("next", r)
        # upload a clip for swing 1 of the recorded session, then its frame log
        mp4 = next(self.fx.glob("chrome_*.mp4"))
        since = self.get("/api/record/status")["next_event"]
        c, up = self.phone(f"/api/phone/upload?session={self.session}&swing=1&ext=mp4&fps=20&offset_ms=-12&rtt_ms=8"
                           f"&start_wall_ms=0&camera=Fake", mp4.read_bytes(), token=tok, raw=True, ctype="video/mp4")
        self.assertEqual(c, 200, up)
        self.assertTrue(up["video"].endswith(f"{self.session}/swing_01.mp4"), up)
        frames = (self.fx / (mp4.stem + ".frames.csv")).read_bytes()
        c, fr = self.phone(f"/api/phone/frames?video={up['video']}", frames, token=tok, raw=True, ctype="text/csv")
        self.assertEqual(c, 200, fr)
        evs, _ = self.events_until(since, {"clip"})
        clip = next(e for e in evs if e["kind"] == "clip")
        self.assertEqual((clip["session"], clip["swing"], clip["source"]), (self.session, 1, "live"))
        log = (self.proj / up["video"].replace("data/video/", "data/video/", 1)).with_suffix(".frames.csv")
        log = self.proj / "data" / "video" / self.session / "swing_01.frames.csv"
        head = [l for l in log.read_text().splitlines() if l.startswith("#")]
        self.assertTrue(any(l.startswith("# impact_wall_ms=") for l in head), head)
        self.assertTrue(any(l.startswith("# offset_ms=-12") for l in head), head)
        pr = self.get(f"/api/video/live_prior?video={up['video']}&session={self.session}&swing=1")
        self.assertIn("L", pr, pr)
        # never overwrite: a second upload for the same swing gets a new name
        c, up2 = self.phone(f"/api/phone/upload?session={self.session}&swing=1&ext=mp4", mp4.read_bytes(), token=tok,
                            raw=True, ctype="video/mp4")
        self.assertTrue(up2["video"].endswith("swing_01_2.mp4"), up2)
        T.live_video = up["video"]

    def test_4_clip_priority(self):
        base = {"session": self.session, "swing": 1, "fps": 20, "takeaway_ms": 100, "top_ms": 1300, "impact_ms": 1700,
                "back_ms": 1200, "down_ms": 400, "ratio": 3.0, "sync_r": 0.9, "shape_lag_ms": 0, "warnings": []}
        r = self.post("/api/video/auto", dict(base, video=self.live_video, method="live", source="live", camera="Fake"))
        self.assertTrue(r.get("ok"), r)
        s = next(x for x in self.get(f"/api/session/{self.session}")["swings"] if x["swing"] == 1)
        self.assertEqual(s["auto"]["source"], "live")
        # a 240 fps clip of the same swing (dropped) wins the scoring
        drop = self.proj / "data" / "video" / self.session / "swing_01.mov"
        shutil.copyfile(next(self.fx.glob("chrome_*.mp4")), drop)
        r = self.post("/api/video/auto", dict(base, video=f"data/video/{self.session}/swing_01.mov", fps=240, method="auto-1"))
        self.assertTrue(r.get("ok"), r)
        s = next(x for x in self.get(f"/api/session/{self.session}")["swings"] if x["swing"] == 1)
        self.assertEqual(s["auto"]["source"], "drop")
        # scored 240 fps clip first, then the analysed live clip, then test 3's second upload (saved, never
        # analysed, no frame log: listed last, unscored; clip_list in server.py)
        self.assertEqual([v["source"] for v in s["videos"]], ["drop", "live", "drop"])
        self.assertEqual([v["scored"] for v in s["videos"]], [True, False, False])
        self.assertTrue(s["videos"][2]["video"].endswith("swing_01_2.mp4"), s["videos"][2])
        self.assertIsNone(s["videos"][2]["auto"])
        rows = list(csv.DictReader(open(self.proj / "data" / "video" / "auto_video.csv")))
        self.assertEqual({r["source"] for r in rows}, {"live", "drop"})

    def test_5_import(self):
        r = self.post("/api/import/settings", {"video_inbox": str(self.inbox)})
        self.assertTrue(r["ok"], r)
        sc = self.get("/api/import/scan")
        self.assertIsNone(sc["error"])
        c = next(x for x in sc["clips"] if x["name"] == "IMG_4021.MOV")
        self.assertEqual(c["capture_source"], "creationdate")
        self.assertEqual(c["proposal"][:2], [SESSION, 2], c)
        r = self.post("/api/import/confirm", {"items": [{"name": "IMG_4021.MOV", "session": SESSION, "swing": 2}]})
        got = r["imported"][0]
        self.assertEqual(got.get("video"), f"data/video/{SESSION}/swing_02.mov", r)
        self.assertEqual(sha(self.proj / got["video"]), self.clip_sha)
        self.assertTrue((self.inbox / "IMG_4021.MOV").exists())                 # original left in place
        sc = self.get("/api/import/scan")
        self.assertFalse([x for x in sc["clips"] if x["name"] == "IMG_4021.MOV"])   # not offered twice
        # a second import of the same swing never overwrites
        shutil.copyfile(CLIP, self.inbox / "IMG_4021 copy.MOV")
        with open(self.inbox / "IMG_4021 copy.MOV", "ab") as f:
            f.write(b"\0")                                                      # different size
        r = self.post("/api/import/confirm", {"items": [{"name": "IMG_4021 copy.MOV", "session": SESSION, "swing": 2}]})
        self.assertTrue(r["imported"][0]["video"].endswith("swing_02_2.mov"), r)
        self.assertEqual(sha(CLIP), self.clip_sha)                              # the real clip untouched

    def test_6_finish(self):
        r = self.post("/api/record/stop", {})
        self.assertTrue(r["ok"], r)


if __name__ == "__main__":
    unittest.main()
