#!/usr/bin/env python3
"""Bench and synthetic swings are marked as tests, keep their own numbers, and never reach goals or progress; and the
server answers a taken port and a stop signal properly.  python3 web/test/test_tests_flag.py"""
import csv
import http.client
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "logger"))
from project_paths import PROJECT  # noqa: E402
from screenshots import free_port  # noqa: E402


class Flag(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        raw = Path(cls.tmp.name) / "data" / "raw"
        rows = [("2026-12-01_7iron_01", "7 iron", "swing_lab_v2 0.9.0", "10:00"), ("2026-12-01_7iron_01", "7 iron", "swing_lab_v2 0.9.0 dry run - x", "10:01"),
                ("2026-12-01_bench_01", "bench", "swing_lab_v2 0.9.0", "10:02"), ("2026-12-01_7iron_02", "7 iron", "swing_lab_v2 0.9.0", "10:03"),
                ("2026-12-01_bench_02", "", "swing_lab_v2 0.9.0", "10:04"), ("2026-12-01_bench_03", "7 iron", "swing_lab_v2 0.9.0", "10:05")]
        by = {}
        for s, club, fw, t in rows:
            by.setdefault(s, []).append({"swing": len(by.get(s, [])) + 1, "time": f"2026-12-01T{t}:00", "club": club, "fw": fw})
        for s, rr in by.items():
            (raw / s).mkdir(parents=True)
            with open(raw / s / "swings.csv", "w", newline="") as f:
                w = csv.DictWriter(f, rr[0]); w.writeheader(); w.writerows(rr)
        (Path(cls.tmp.name) / "tools").symlink_to(PROJECT / "tools")      # session_corrections.py lives there
        cls.port = free_port()
        cls.env = dict(os.environ, GPP_PROJECT=cls.tmp.name, GPP_VAULT=cls.tmp.name)
        cls.srv = cls.start(cls.env)
        for _ in range(100):
            try:
                cls.get("/api/version"); break
            except OSError:
                time.sleep(0.1)

    @classmethod
    def start(cls, env):
        return subprocess.Popen([sys.executable, str(HERE.parent / "server.py"), "--port", str(cls.port), "--no-browser"],
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    @classmethod
    def get(cls, p):
        with urllib.request.urlopen(f"http://127.0.0.1:{cls.port}{p}", timeout=5) as r:
            return json.load(r)

    @classmethod
    def tearDownClass(cls):
        if cls.srv.poll() is None:
            cls.srv.kill()
        cls.srv.communicate()
        cls.tmp.cleanup()

    def test_1_flag_and_numbers(self):
        got = [(x["session"][11:], x["test"], x["day_n"]) for x in self.get("/api/swings")["swings"]]
        self.assertEqual(got, [("7iron_01", None, 1), ("7iron_01", "dry run", 1), ("bench_01", "bench", 2), ("7iron_02", None, 2),
                               ("bench_02", "bench", 3), ("bench_03", None, 3)])   # a club named (or corrected) = a real swing

    def test_2_port_taken_by_the_same_version(self):
        p = self.start(self.env)
        out = p.communicate(timeout=20)[0]
        self.assertEqual(p.returncode, 0, out)
        self.assertIn("already running", out)

    def test_2b_only_its_own_address(self):
        """A foreign Host (DNS rebinding) is refused before anything is read or recorded."""
        def ask(host, method="GET", path="/api/swings"):
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            c.putrequest(method, path, skip_host=True)
            for h in host:
                c.putheader("Host", h)
            c.putheader("Content-Length", "0")
            c.endheaders()
            r = c.getresponse(); r.read(); c.close()
            return r.status
        for h in ("localhost", "127.0.0.1", "[::1]", "LOCALHOST."):
            self.assertEqual(ask([f"{h}:{self.port}"]), 200, h)
        for h in ([f"evil.example:{self.port}"], ["127.0.0.1.evil.example"], [], ["localhost", "evil.example"], ["[bad"], ["192.168.1.9"]):
            self.assertEqual(ask(h), 421, h)
        self.assertEqual(ask([f"evil.example:{self.port}"], "POST", "/api/record/stop"), 421)

    def test_3_stop_signal(self):
        self.srv.send_signal(signal.SIGTERM)
        self.assertEqual(self.srv.wait(timeout=10), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
