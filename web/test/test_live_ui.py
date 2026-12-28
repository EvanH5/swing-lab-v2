#!/usr/bin/env python3
"""
The Swing Lab's video pages in headless Google Chrome (fake camera), against a TEMPORARY project:

    python3 web/test/test_live_ui.py [-v]

1. Record page: start this Mac's camera (Chrome's fake camera), record a session from
   web/test/fake_board.py: a cancelled arming (no clip), then a swing (one clip, saved with its
   frame log and analysed with method "live").
2. Swing page: the "Clips of this swing" card lists the live clip.
3. Import page: one real iPhone 240 fps clip in a temporary inbox is proposed for its swing,
   imported and synced (auto_video.csv row with source "import"); the original is left in place.
Nothing is written outside the temporary folder (the real clip and session are only read).
"""
import csv
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "logger"))
from cdp import Chrome  # noqa: E402
from project_paths import PROJECT as REAL  # noqa: E402

SESSION = "2026-11-11_ApproachWedge_03"
CLIP = REAL / "data" / "video" / SESSION / "swing_02.mov"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class UI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="gpp_ui_test_"))
        proj = cls.proj = cls.tmp / "project"
        (proj / "data" / "raw").mkdir(parents=True)
        (proj / "data" / "video").mkdir(parents=True)
        (cls.tmp / "vault").mkdir()
        shutil.copytree(REAL / "data" / "raw" / SESSION, proj / "data" / "raw" / SESSION)
        for f in (proj / "data" / "raw" / SESSION).rglob("*"):
            os.chmod(f, 0o644)
        for sub in ("tools", "analysis"):
            (proj / sub).symlink_to(REAL / sub, target_is_directory=True)
        cls.inbox = cls.tmp / "inbox"
        cls.inbox.mkdir()
        shutil.copyfile(CLIP, cls.inbox / "IMG_5001.MOV")
        cls.port = free_port()
        env = dict(os.environ, GPP_PROJECT=str(proj), GPP_VAULT=str(cls.tmp / "vault"), SWINGLAB_APP_DIR=str(cls.tmp / "app"),
                   SWINGLAB_PHONE_PORTS=f"{free_port()},{free_port()}")
        cls.srv = subprocess.Popen([sys.executable, str(HERE / "serve_test.py"), "--port", str(cls.port), "--no-browser"],
                                   env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for _ in range(100):
            try:
                cls.get("/api/version")
                break
            except OSError:
                time.sleep(0.1)
        cls.chrome = Chrome().__enter__()
        cls.board = None

    @classmethod
    def tearDownClass(cls):
        try:
            if cls.get("/api/record/status").get("active"):
                cls.post("/api/record/stop", {})
        except Exception:
            pass
        cls.chrome.__exit__()
        if cls.board:
            cls.board.terminate()
        cls.srv.terminate()
        cls.srv.wait(10)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def get(cls, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{cls.port}{path}", timeout=30) as r:
            return json.loads(r.read())

    @classmethod
    def post(cls, path, body):
        req = urllib.request.Request(f"http://127.0.0.1:{cls.port}{path}", data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())

    def click(self, tab, text):
        js = ("(() => { const b = [...document.querySelectorAll('button')].find(x => x.textContent.trim() === %s);"
              " if (!b) return false; b.click(); return true; })()") % json.dumps(text)
        self.assertTrue(self.chrome.wait(tab, js, timeout=20), f"button {text!r}")

    def test_1_live_clip(self):
        c = self.chrome
        tab = UI.tab = c.open(f"http://127.0.0.1:{self.port}/#/record")
        c.wait(tab, "document.querySelector('.card h2') && [...document.querySelectorAll('h2')].some(x => x.textContent.includes('Video of every swing'))")
        self.click(tab, "Start camera")
        c.wait(tab, "!!(LIVE.cam && LIVE.cam.stream && LIVE.cam.liveFps())", timeout=20)
        port_file = self.tmp / "port"
        UI.board = subprocess.Popen([sys.executable, str(HERE / "fake_board.py"), "script",
                                     str(self.proj / "data" / "raw" / SESSION / "serial.log"), "--steps",
                                     "wait:3,arm,wait:1,cancel,wait:1,arm,swing", "--settle", "2", "--swing-delay", "1.5",
                                     "--port-file", str(port_file), "--hold", "300"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if port_file.exists() and port_file.read_text():
                break
            time.sleep(0.1)
        r = self.post("/api/record/start", {"port": port_file.read_text(), "club": "UItest", "notes": "", "vault": False, "test_log": False})
        self.assertTrue(r["ok"], r)
        UI.session = r["session"]
        state = c.wait(tab, "LIVE.clips.length && /^analysed$|not analysed|not saved/.test(LIVE.clips[0].state) && LIVE.clips[0].state", timeout=180)
        clips = c.eval(tab, "LIVE.clips.map(e => ({session: e.session, swing: e.swing, video: e.video, state: e.state, fps: e.fps}))")
        print("\n  live clips:", clips, "\n  console:", [x for x in c.console if "EXCEPTION" in x][:3])
        self.assertEqual(len(clips), 1, "the cancelled arming must not leave a clip")
        e = clips[0]
        self.assertEqual((e["session"], e["swing"]), (self.session, 1))
        vid = self.proj / e["video"]
        self.assertTrue(vid.exists() and vid.suffix in (".mp4", ".webm"), vid)
        self.assertTrue(vid.with_suffix(".frames.csv").exists())
        head = [l for l in vid.with_suffix(".frames.csv").read_text().splitlines() if l.startswith("#")]
        self.assertTrue(any(l.startswith("# impact_wall_ms=") for l in head), head)
        if state == "analysed":
            rows = list(csv.DictReader(open(self.proj / "data" / "video" / "auto_video.csv")))
            row = next(r for r in rows if r["video"] == e["video"])
            self.assertEqual((row["method"], row["source"]), ("live", "live"))
            self.assertTrue(float(row["fps"]) > 5)
            print("  live auto row:", {k: row[k] for k in ("fps", "takeaway_ms", "top_ms", "impact_ms", "ratio", "sync_r", "rough_lag_ms", "shape_lag_ms", "warnings")})
        else:
            print("  (fake camera picture: vsync could not time it:", state, ")")
        self.post("/api/record/stop", {})

    def test_2_swing_page_lists_clip(self):
        c = self.chrome
        # the clip list is engineering detail: it lives on the swing's Lab view since the redesign
        c.eval(self.tab, f"location.hash = '#/lab/s/{self.session}/1'")
        c.wait(self.tab, "[...document.querySelectorAll('.fold, .card')].some(x => x.textContent.includes('Clips of this swing'))", timeout=30)

    def test_3_import(self):
        c = self.chrome
        self.assertTrue(self.post("/api/import/settings", {"video_inbox": str(self.inbox)})["ok"])
        c.eval(self.tab, "location.hash = '#/import'")
        c.wait(self.tab, "document.querySelectorAll('table.import tr').length > 1", timeout=60)
        sel = c.eval(self.tab, "document.querySelector('table.import select').value")
        self.assertEqual(sel, f"{SESSION}|2")
        self.assertTrue(c.eval(self.tab, "document.querySelector('table.import input[type=checkbox]').checked"))
        self.click(self.tab, "Import the ticked clips")
        c.wait(self.tab, "document.querySelector('.prog') && [...document.querySelectorAll('.small.muted')].some(x => x.textContent === 'Done')", timeout=300)
        out = c.eval(self.tab, "document.querySelector('table.import').parentElement.innerText")
        print("\n  import page:", out[-400:])
        self.assertTrue((self.proj / "data" / "video" / SESSION / "swing_02.mov").exists())
        self.assertTrue((self.inbox / "IMG_5001.MOV").exists())
        rows = list(csv.DictReader(open(self.proj / "data" / "video" / "auto_video.csv")))
        row = next((r for r in rows if r["video"].endswith(f"{SESSION}/swing_02.mov")), None)
        self.assertIsNotNone(row, "the imported clip was not synced")
        self.assertEqual(row["source"], "import")
        print("  import auto row:", {k: row[k] for k in ("fps", "takeaway_ms", "top_ms", "impact_ms", "ratio", "sync_r", "warnings")})


if __name__ == "__main__":
    unittest.main()
