#!/usr/bin/env python3
"""Swing Lab recording over Bluetooth (web/blerec.py) against board_sim: the board's real Bluetooth
protocol + swing store in C++, no radio (web/test/blesim.py).

    make -C firmware/swing_lab_v2/test test     (builds board_sim and the simulated swing records)
    python3 web/test/test_ble_record.py [-v]

Checks: the Record API starts a session on port "ble"; a swing stored before the Mac connected and
one recorded while connected are fetched, saved as swing_NN.csv + raw_NN.csv like USB, and each gets
an impact time on this Mac's clock; the club's settings (hands-to-face length from Settings > Clubs)
go to the board at the start and again when the club changes; arming / armed / arm_abort events
from the board's Status; Bluetooth commands (a only, plus :note / :club); raw capture refused;
finishing tells the board to sleep. Never touches the real data/raw/.
"""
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
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BUILD = REPO / "firmware" / "swing_lab_v2" / "test" / "build"
RECS = [BUILD / f"ble_{n}.bin.rec" for n in ("v2_ball_closed", "v2_air_fast", "v2_ball_tilted")]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@unittest.skipUnless((BUILD / "board_sim").exists() and all(r.exists() for r in RECS),
                     "run `make -C firmware/swing_lab_v2/test test` first (board_sim + simulated records)")
class BleRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        warnings.simplefilter("ignore", ResourceWarning)
        cls.tmp = Path(tempfile.mkdtemp(prefix="gpp_ble_rec_"))
        subprocess.run([sys.executable, str(HERE / "make_v2_sessions.py"), str(cls.tmp)], check=True, capture_output=True)
        cls.cmds = cls.tmp / "sim_cmds.txt"
        cls.cmds.write_text(f"# stored while no Mac was connected\nstore {RECS[0]}\n")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, GPP_PROJECT=str(cls.tmp), GPP_VAULT=str(cls.tmp / "vault"), SWINGLAB_APP_DIR=str(cls.tmp / "app"),
                   SWINGLAB_PHONE_PORTS="%d,%d" % (free_port(), free_port()),
                   SWINGLAB_BLE_SIM=str(BUILD / "board_sim"), SWINGLAB_BLE_SIM_CMDS=str(cls.cmds))
        cls.srv = subprocess.Popen([sys.executable, str(HERE / "serve_test.py"), "--port", str(cls.port), "--no-browser"],
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                cls.get("/api/version")
                break
            except OSError:
                time.sleep(0.1)
        cls.since = 0

    @classmethod
    def tearDownClass(cls):
        try:
            cls.post("/api/record/stop", {})
        except Exception:
            pass
        cls.srv.terminate()
        cls.srv.wait()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def get(cls, path):
        return json.load(urllib.request.urlopen(cls.base + path, timeout=30))

    @classmethod
    def post(cls, path, body):
        req = urllib.request.Request(cls.base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req, timeout=30))

    def wait_event(self, pred, timeout=30):
        """The first new event matching pred (events since the last call)."""
        end = time.time() + timeout
        seen = []
        while time.time() < end:
            r = self.get(f"/api/record/events?since={type(self).since}")
            for ev in r["events"]:
                type(self).since = ev["i"] + 1
                seen.append(ev)
                if pred(ev):
                    return ev
        self.fail("event not seen; got: " + json.dumps([(e["kind"], e.get("text", "")[:60]) for e in seen])[:2000])

    def add(self, line):
        with open(self.cmds, "a") as f:
            f.write(line + "\n")

    def test_ble_session(self):
        p = self.get("/api/ports")
        self.assertEqual(p["ble"]["port"], "ble")
        self.assertTrue(p["ble"]["available"])
        self.assertTrue(self.post("/api/settings", {"club_specs": {"7 Iron": {"length_in": 36.0}}, "hands_in": 4, "arm_timeout_s": 120})["ok"])
        self.assertFalse(self.post("/api/settings", {"arm_timeout_s": 5})["ok"])
        r = self.post("/api/record/start", {"port": "ble", "club": "7iron", "notes": "ble test", "vault": False, "test_log": False})
        self.assertTrue(r["ok"], r)
        sess = r["session"]
        st = self.get("/api/record/status")
        self.assertEqual((st["link"], st["board"]), ("ble", "v2"))
        # settings: hands to face = (36 - 4) in = 0.8128 m, and the club's name
        ev = self.wait_event(lambda e: e["kind"] == "ble" and "Club settings on the board" in e["text"])
        self.assertIn("7iron, hands to face 0.813 m, stays armed 120 s", ev["text"])
        ev_settings = ev["text"]
        # the swing stored before the Mac connected
        ev = self.wait_event(lambda e: e["kind"] == "swing")
        self.assertEqual((ev["session"], ev["swing"], ev["link"]), (sess, 1, "ble"))
        self.assertIn("impact_wall_ms", ev)
        self.assertLess(abs(ev["impact_wall_ms"] / 1000 - time.time()), 600)      # on this Mac's clock, sane
        d = self.tmp / "data" / "raw" / sess
        self.assertTrue((d / "swing_01.csv").exists() and (d / "raw_01.csv").exists())
        # arming from the board's Status: arming, armed 2 s later; back to idle with no swing = arm_abort
        self.add("state 1")
        self.wait_event(lambda e: e["kind"] == "arming", 10)
        self.wait_event(lambda e: e["kind"] == "armed", 10)
        self.add("state 0")
        self.wait_event(lambda e: e["kind"] == "arm_abort", 10)
        # commands over Bluetooth: a goes to the board (as ARM / CANCEL), letters for USB don't
        r = self.post("/api/record/cmd", {"cmd": "x"})
        self.assertFalse(r["ok"])
        self.assertIn("Over Bluetooth", r["error"])
        r = self.post("/api/record/cmd", {"cmd": "a"})
        self.assertIn("ok", r)
        self.assertFalse(self.post("/api/raw/start", {"name": "nope"}).get("ok", False))
        # no clubhead chosen: the board is told its sensor isn't in a head
        self.assertIn("no clubhead chosen", ev_settings)
        # the head chosen in Settings > Clubs (with a sensor pose file) goes along with the next settings
        cad = self.tmp / "hardware" / "cad" / "vtest"
        cad.mkdir(parents=True)
        (cad / "head.stl").write_text("solid x\nendsolid x\n")
        (cad / "head.json").write_text(json.dumps({"kind": "clubhead", "name": "T", "parts": ["head.stl"], "units": "mm", "face_centre": [50, -12, 20]}))
        (cad / "sensor_pose.json").write_text(json.dumps({"kind": "sensor_pose", "head": "v2.2", "heads": ["head.json"], "units": "mm",
            "chip_centre": [45.7, -14.1, 14.7], "in_sensor_axes": {"shaft": [-0.763742, -0.45399, -0.458903], "face": [0, 0, -1],
                                                                  "sensor_to_face_m": [-0.00411, 0.00427, -0.00451]}}))
        self.assertTrue(self.post("/api/settings", {"head_model": "vtest/head.json"})["ok"])
        # a new club during the session: its settings go to the board (35.75 - 4 in = 0.806 m). The board is
        # armed (the `a` above) and 0.6.0 refuses settings while its sensor runs (busy): they wait for idle
        self.wait_event(lambda e: e["kind"] == "arming", 10)
        self.assertTrue(self.post("/api/record/cmd", {"cmd": ":club Pitching Wedge"})["ok"])
        self.wait_event(lambda e: e["kind"] == "ble" and "go to the board when this arming ends" in e["text"], 10)
        self.add("state 0")                                                   # the arming ends
        ev = self.wait_event(lambda e: e["kind"] == "ble" and "Club settings on the board" in e["text"])
        self.assertIn("Pitching Wedge, hands to face 0.806 m", ev["text"])
        self.assertIn("sensor to face -4.1, +4.3, -4.5 mm (T)", ev["text"])
        # the head's files disappear: the board keeps its value and the page says why, not "on the bench"
        (cad / "head.stl").rename(cad / "head.off")
        self.assertTrue(self.post("/api/record/cmd", {"cmd": ":club 7iron"})["ok"])
        ev = self.wait_event(lambda e: e["kind"] == "ble" and "Club settings on the board" in e["text"])
        self.assertIn("sensor position unchanged", ev["text"])
        self.assertIn("can't be used", self.wait_event(lambda e: e["kind"] == "error")["text"])
        (cad / "head.off").rename(cad / "head.stl")
        # back to "Newest" while recording: the board is told at once that it isn't in a head
        self.assertTrue(self.post("/api/settings", {"head_model": ""})["ok"])
        ev = self.wait_event(lambda e: e["kind"] == "ble" and "Club settings on the board" in e["text"])
        self.assertIn("no clubhead chosen", ev["text"])
        # a swing recorded while connected
        self.add("ms 5000")
        self.add(f"store {RECS[1]}")
        ev = self.wait_event(lambda e: e["kind"] == "swing")
        self.assertEqual(ev["swing"], 2)
        self.assertTrue((d / "raw_02.csv").exists())
        # 0.6.0: the club is armed after 120 chunks of the next transfer (busy): the loop keeps tracking the
        # arming (the camera's clip needs it), the transfer pauses once, and after the arming it resumes and
        # the swing is saved; the arming that ended without a swing is an arm_abort
        self.add("arm_after 120")
        self.add("ms 5000")
        self.add(f"store {RECS[1]}")
        self.wait_event(lambda e: e["kind"] == "board" and "transfer paused" in e["text"], 20)
        self.wait_event(lambda e: e["kind"] == "arming", 10)
        self.add("state 0")
        seen = []
        ev = self.wait_event(lambda e: seen.append(e) or e["kind"] == "swing", 30)
        self.assertEqual(ev["swing"], 3)
        self.assertEqual(sum(1 for e in seen if "transfer paused" in e.get("text", "")), 0)   # paused once only
        self.assertTrue((d / "raw_03.csv").exists())
        # finish: the board is told to sleep, the session closes with its swings
        r = self.post("/api/record/stop", {})
        self.assertTrue(r["ok"], r)
        ev = self.wait_event(lambda e: e["kind"] == "ble" and ("sleep" in e["text"] or "stays on" in e["text"]))
        self.wait_event(lambda e: e["kind"] == "stop")
        rows = (d / "swings.csv").read_text().splitlines()
        self.assertEqual(len(rows), 4)
        self.assertIn("board_swing_id", rows[0])
        self.assertIn("# BLE connected", (d / "serial.log").read_text())

    def test_pages(self):
        """Lab · Record offers Bluetooth; during a Bluetooth session it shows the link and only Arm / cancel."""
        sys.path.insert(0, str(HERE))
        from cdp import Chrome
        with Chrome(fake_camera=False) as c:
            t = c.open(self.base + "/#/lab/record")
            c.wait(t, "!!document.querySelector('#main .field select')", timeout=20)
            opts = c.eval(t, "[...document.querySelector('#main .field select').options].map(o => o.value)")
            self.assertIn("ble", opts)
            r = self.post("/api/record/start", {"port": "ble", "club": "7iron", "vault": False, "test_log": False})
            self.assertTrue(r["ok"], r)
            c.eval(t, "location.reload(); true")
            c.wait(t, "[...document.querySelectorAll('#main .tag')].some(e => e.textContent === 'Bluetooth')", timeout=20)
            c.wait(t, "[...document.querySelectorAll('#main button')].some(b => b.textContent === 'Arm / cancel')", timeout=10)
            self.assertFalse(c.eval(t, "[...document.querySelectorAll('#main button')].some(b => /Still test|Dry run|Self-test/.test(b.textContent))"))
            # Today's live view says when the club connects
            c.eval(t, "location.hash = '#/'; true")
            c.wait(t, "!!document.querySelector('.live-state')", timeout=20)
            self.assertTrue(self.post("/api/record/stop", {})["ok"])
            errs = [m for m in c.console if "EXCEPTION" in m]
            self.assertEqual(errs, [])


@unittest.skipUnless((BUILD / "board_sim").exists() and all(r.exists() for r in RECS),
                     "run `make -C firmware/swing_lab_v2/test test` first (board_sim + simulated records)")
class BleOverwritten(unittest.TestCase):
    """0.6.0: a swing the board overwrote (flash full) between its list and its fetch is skipped with a note,
    as ble_logger.sync_board does (no 'Board: unknown swing' error and reconnect); the next sync saves the rest.
    Also: armed in the middle of a transfer (busy). In-process against board_sim, in a temporary project."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="gpp_ble_link_"))
        cls.saved = ({k: os.environ.get(k) for k in ("GPP_PROJECT", "GPP_VAULT")}, list(sys.path))
        os.environ["GPP_PROJECT"], os.environ["GPP_VAULT"] = str(cls.tmp), str(cls.tmp / "vault")
        sys.path[:0] = [str(REPO / "logger"), str(REPO / "web"), str(HERE)]
        import session_logger as sl
        if not str(sl.RAW_DIR).startswith(str(cls.tmp)):      # imported earlier with other paths: never write
            raise unittest.SkipTest(f"session_logger already points at {sl.RAW_DIR}")

    @classmethod
    def tearDownClass(cls):
        env, path = cls.saved
        for k, v in env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        sys.path[:] = path
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_overwritten_swing_skipped(self):
        import asyncio
        import threading
        import ble_logger as bl
        import blerec
        import blesim
        import session_logger as sl
        self.assertTrue(str(sl.RAW_DIR).startswith(str(self.tmp)), sl.RAW_DIR)      # never the real project
        t = blesim.SimTransport(BUILD / "board_sim")
        try:
            t.cmd(f"store {RECS[0]}")
            t.connect(247)
            sess = sl.Session("simover", "", "ble", "board_sim", None, False)
            events = []
            link = blerec.BleLink(sess, lambda kind, text="", **kw: events.append((kind, text)), threading.Lock())
            link.board = bl.BoardClient(t, log=lambda m: None)
            fetch, filled = link.board.fetch, []

            async def fill_then_fetch(sid, *a, **kw):
                if sid == 1 and not filled:          # the club fills its flash while the Mac lists: swing 1 is gone
                    filled.append(1)
                    for _ in range(18):
                        t.cmd(f"store {RECS[1]}")
                return await fetch(sid, *a, **kw)
            link.board.fetch = fill_then_fetch
            asyncio.run(link._sync())                 # must not raise BoardError
            self.assertTrue(any(k == "board" and "overwritten" in x for k, x in events), events)
            self.assertEqual(len(sess.swings), 0)
            asyncio.run(link._sync())                 # the swings stored meanwhile
            self.assertGreaterEqual(len(sess.swings), 15)
            st = asyncio.run(link.board.refresh_status())
            self.assertGreaterEqual(st["dropped"], 1)
            sess.close()
        finally:
            t.p.stdin.close()
            t.p.wait()

    def test_armed_mid_transfer_pauses_and_resumes(self):
        """0.6.0: the club is armed in the middle of a transfer (busy): Swing Lab's fetch doesn't wait inside
        (its loop keeps tracking the arming and Stop), and once idle it asks only for the missing chunks; the
        saved swing is the exact record."""
        import asyncio
        import threading
        import ble_logger as bl
        import blerec
        import blesim
        import session_logger as sl
        self.assertTrue(str(sl.RAW_DIR).startswith(str(self.tmp)), sl.RAW_DIR)      # never the real project
        t = blesim.SimTransport(BUILD / "board_sim")
        try:
            t.cmd(f"store {RECS[1]}")
            t.connect(247)
            sess = sl.Session("simbusy", "", "ble", "board_sim", None, False)
            events = []
            link = blerec.BleLink(sess, lambda kind, text="", **kw: events.append((kind, text)), threading.Lock())
            link.board = bl.BoardClient(t, log=lambda m: None)
            t.cmd("arm_after 120")                    # the button, after 120 chunks
            t0 = time.monotonic()
            asyncio.run(link._sync())
            self.assertLess(time.monotonic() - t0, 5)  # back to the loop, not waiting for the swing
            self.assertTrue(link._resync)
            self.assertTrue(any("transfer paused" in x for _, x in events), events)
            self.assertEqual(len(sess.swings), 0)
            self.assertEqual(len(link.board._partial[1][0].parts), 120)
            gets = sum(1 for h in t.log if h.startswith("02"))
            t.cmd("state 0")                          # the arming ends
            asyncio.run(link._sync())
            self.assertEqual(len(sess.swings), 1)
            self.assertEqual(sum(1 for h in t.log if h.startswith("02")), gets)   # no new GET: only the rest
            sess.close_files()
            want = bl.sr.raw_csv(bl.sr.parse_record(RECS[1].read_bytes())).splitlines()   # the same rows, exactly
            got = (sl.RAW_DIR / sess.name / "raw_01.csv").read_text().splitlines()
            self.assertEqual(got, want)
        finally:
            t.p.stdin.close()
            t.p.wait()


if __name__ == "__main__":
    unittest.main()
