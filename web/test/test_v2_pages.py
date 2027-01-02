#!/usr/bin/env python3
"""Tests for v2 swings in the Swing Lab (E20 part 1), in a throwaway project folder.

    python3 web/test/test_v2_pages.py            (about a minute)

1. make_v2_sessions.py builds simulated v2 sessions and a mixed v1/v2 day (copies only).
2. The server (web/test/serve_test.py) runs against that folder; the API is checked:
   board per swing, v1 rows unchanged in kind, /api/v2raw (1 ms, events, ranges from the
   report), the per-board profile limit, the 1 ms video-scoring numbers.
3. Recorder + fake board: a recorded v1 serial.log played through web/test/fake_board.py
   into the Swing Lab's Record API must give the same swings.csv / swing_NN.csv /
   statics.csv as were logged (time, notes and club aside); a v2 report stream is detected
   as board v2 and its raw swings are saved.
Nothing is written to the real data/raw/. Stdlib + pyserial.
"""
import csv
import json
import warnings
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "logger"))
from project_paths import PROJECT as REAL  # noqa: E402
import board_link  # noqa: E402

V1_SESSION = "2026-11-08_ApproachWedge_01"


def read_rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class SwingLabV2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        warnings.simplefilter("ignore", ResourceWarning)    # pyserial / subprocess pipes
        cls.tmp = Path(tempfile.mkdtemp(prefix="gpp_swinglab_"))
        subprocess.run([sys.executable, str(HERE / "make_v2_sessions.py"), str(cls.tmp), "--v1-session", V1_SESSION],
                       check=True, capture_output=True)
        cls.made = json.loads((cls.tmp / "v2_sessions.json").read_text())
        cls.port = free_port()
        cls.env = dict(os.environ, GPP_PROJECT=str(cls.tmp), GPP_VAULT=str(cls.tmp / "vault"))
        cls.srv = subprocess.Popen([sys.executable, str(HERE / "serve_test.py"), "--port", str(cls.port), "--no-browser"],
                                   env=cls.env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        for _ in range(100):
            try:
                cls.get("/api/version")
                break
            except OSError:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.srv.terminate()
        cls.srv.wait()
        import shutil
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def get(cls, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{cls.port}{path}", timeout=30) as r:
            return json.loads(r.read())

    @classmethod
    def post(cls, path, body):
        req = urllib.request.Request(f"http://127.0.0.1:{cls.port}{path}", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())

    # ------------------------------------------------------------ API
    def test_board_per_swing(self):
        sw = self.get("/api/swings")["swings"]
        v1 = [x for x in sw if x["session"] == V1_SESSION]
        v2 = [x for x in sw if x["session"] != V1_SESSION]
        self.assertTrue(v1 and v2)
        self.assertTrue(all(x["board"] == "v1" and x["address"] for x in v1), "v1 rows keep the v1 address maths")
        self.assertTrue(all(x["board"] == "v2" and x["address"] is None for x in v2), "no v1 calibration on v2")
        self.assertTrue(all(isinstance(x.get("v2_speed_c_mps"), float) for x in v2))
        # the mixed day holds both boards
        day = V1_SESSION[:10]
        boards = {x["board"] for x in sw if x["day"] == day}
        self.assertEqual(boards, {"v1", "v2"})

    def test_v2raw(self):
        sess = self.made["sessions"]["main"]["dir"]
        rows = self.get(f"/api/session/{sess}")["swings"]
        for x in rows:
            d = self.get(f"/api/v2raw/{sess}/{x['swing']}")
            self.assertTrue(d["available"])
            ev = d["events"]
            self.assertLess(ev["address_start"], ev["takeaway"])
            self.assertLess(ev["takeaway"], ev["top"])
            self.assertLess(ev["top"], ev["impact"])
            if ev["finish"] is not None:       # often after the capture's end (300 ms past the peak)
                self.assertLess(ev["impact"], ev["finish"])
            P = d["points"]
            self.assertAlmostEqual(len(P), d["rows"] / 1.92, delta=5, msg="1 ms bins")
            self.assertEqual(d["gaps"], 0)
            self.assertEqual(d["fs"], {"gyro_dps": 4000, "lowg_g": 16, "highg_g": 320}, "ranges from the report's cfg")
            self.assertAlmostEqual(d["clip"]["gyro_dps"], 4000)
            self.assertAlmostEqual(d["clip"]["highg_g"], 320)
            # impact: a ball strike is the high-g peak, an air swing is near the rate peak
            if x.get("v2_ball") == "yes":
                t_hg = max(P, key=lambda r: r[7])[0]
                self.assertLessEqual(abs(t_hg - ev["impact"]), 2, "impact = high-g shock")
            t_rate = max(P, key=lambda r: r[4])[0]
            self.assertLessEqual(abs(t_rate - ev["impact"]), 15)
            # the filtered 1 ms rate peaks where the board's 5 ms profile does
            filt = max(r[5] for r in P)
            self.assertAlmostEqual(filt, x["peak_rate_dps"], delta=0.1 * x["peak_rate_dps"])
            # events on the raw clock, tempo_*_ms on the profile clock: raw = profile + t0
            # (tempo_peak_ms is the fastest moment, so it belongs with v2_peak_ms: impact lies some ms off it)
            self.assertLessEqual(abs(x["tempo_peak_ms"] + x["v2_profile_t0_ms"] - x["v2_peak_ms"]), 10)

    def test_swingpath(self):
        """The route answers for every swing: a path, or why there is none (test_swingpath.py checks the numbers)."""
        sess = self.made["sessions"]["main"]["dir"]
        for x in self.get(f"/api/session/{sess}")["swings"]:
            d = self.get(f"/api/swingpath/{sess}/{x['swing']}")
            self.assertTrue(d["points"] if d["available"] else d["why"], d)
            if x.get("v2_aligned") != "cal":
                self.assertIn("calibration", d["why"])

    def test_profile_limit_per_board(self):
        sys.path.insert(0, str(REPO / "web"))
        os.environ.update(GPP_PROJECT=str(self.tmp), GPP_VAULT=str(self.tmp / "vault"))
        import importlib
        server = importlib.import_module("server")
        p = self.tmp / "limit.csv"
        p.write_text("t_ms,rate_dps\n0,100\n5,5200\n10,141730\n")
        self.assertEqual([v for _, v in server.read_profile(p)], [100])                 # v1: > 3500 is garbage
        self.assertEqual([v for _, v in server.read_profile(p, server.MAX_RATE_DPS_V2)], [100, 5200])
        self.assertEqual(server.board_of({"fw": "swing_lab_v2 0.3.0"}), "v2")
        self.assertEqual(server.board_of({"raw_file": "raw_01.csv"}), "v2")
        self.assertEqual(server.board_of({}, "0x73"), "v2")
        self.assertEqual(server.board_of({}, "0x68"), "v1")

    def test_board_detector(self):
        d = board_link.BoardDetector()
        self.assertFalse(d.feed("# Hold still..."))
        self.assertTrue(d.feed("# WHO_AM_I=0x68"))
        self.assertEqual(d.board, "v1")
        d = board_link.BoardDetector()
        self.assertTrue(d.feed("# fw: swing_lab_v2 (host replay)"))
        self.assertEqual(d.board, "v2")
        d = board_link.BoardDetector()
        d.t0 -= 5
        self.assertTrue(d.tick())
        self.assertEqual(d.board, "v2?")

    # ------------------------------------------------------------ Recorder + fake board
    def _record(self, file, steps, club, want_swings, timeout=120):
        pf = self.tmp / f"port_{time.time_ns()}.txt"
        fb = subprocess.Popen([sys.executable, str(HERE / "fake_board.py"), "script", str(file), "--steps", steps,
                               "--settle", "0.2", "--swing-delay", "0.2", "--port-file", str(pf), "--hold", "60"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if pf.exists() and pf.read_text():
                    break
                time.sleep(0.05)
            r = self.post("/api/record/start", {"port": pf.read_text(), "club": club, "vault": False, "test_log": False})
            self.assertTrue(r.get("ok"), r)
            end = time.time() + timeout
            st = {}
            while time.time() < end:
                st = self.get("/api/record/status")
                if st["swings"] >= want_swings:
                    break
                time.sleep(0.3)
            time.sleep(1.0)                    # a RAW block may follow the last SWING_END
            st = self.get("/api/record/status")
            self.post("/api/record/stop", {})
            return r["session"], st
        finally:
            fb.terminate()
            fb.wait()

    def test_recorder_v1_identical(self):
        src = REAL / "data" / "raw" / V1_SESSION
        old = read_rows(src / "swings.csv")
        steps = "wait:3,boot," + ",".join(["arm,swing"] * len(old))
        name, st = self._record(src / "serial.log", steps, "ApproachWedge", len(old))
        self.assertEqual(st["board"], "v1")
        d = self.tmp / "data" / "raw" / name
        new = read_rows(d / "swings.csv")
        skip = {"time", "notes", "club"}
        self.assertEqual(len(new), len(old))
        self.assertEqual(list(new[0].keys()), list(old[0].keys()), "same columns in the same order")
        for a, b in zip(old, new):
            self.assertEqual({k: v for k, v in a.items() if k not in skip}, {k: v for k, v in b.items() if k not in skip})
        for i in range(1, len(old) + 1):
            self.assertEqual(*[(p / f"swing_{i:02d}.csv").read_bytes().replace(b"\r\n", b"\n") for p in (src, d)])  # line endings depend on the checkout

    def test_recorder_v2_board(self):
        rep = self.tmp / "sim" / "report_main.txt"
        name, st = self._record(rep, "wait:3,arm,swing,arm,swing", "7iron", 2)
        self.assertEqual(st["board"], "v2")
        d = self.tmp / "data" / "raw" / name
        rows = read_rows(d / "swings.csv")
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r.get("raw_file") and (d / r["raw_file"]).exists() for r in rows))
        sw = self.get(f"/api/session/{name}")["swings"]
        self.assertTrue(all(x["board"] == "v2" for x in sw))


# run with these, so the commit check covers them: the replay maths, and tests kept out of progress
from test_orient import *  # noqa: E402,F401,F403
from test_tests_flag import Flag  # noqa: E402,F401
from test_bench import BenchRules  # noqa: E402,F401

if __name__ == "__main__":
    unittest.main(verbosity=2)
