#!/usr/bin/env python3
"""The bench test page itself, in headless Chrome against board_sim over simulated Bluetooth: record a part, watch the
checks fill in, tick, finish, save, and see the result kept.  python3 web/test/test_bench_ui.py  (throwaway project)"""
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "logger"))
import test_ble_record as tb  # noqa: E402
import ble_logger as bl  # noqa: E402
import fake_board  # noqa: E402
from cdp import Chrome  # noqa: E402


class UsbBoard(fake_board.Board):
    """Answers the upload check's letters with the lines the v2 sketch prints."""
    SAY = {"i": ["# WHO_AM_I=0x73", "# sensor: ok"],
           "f": ["# flash: JEDEC 0x856015, 2048 KB, store ok", "# store: 0 swing(s), 0 unsent, newest id 0, dropped 0, lost to a power cut or flash error 0, boot 9"],
           "k": ["# accel cal (stored): corrected = (raw - offset) / scale"], "x": ["# sensor self-test: keep the board still...", "# sensor self-test: PASS"],
           "n": ["STATIC_BEGIN", "# fw: swing_lab_v2 0.9.0", "window,gx_dps,gy_dps,gz_dps,ax_g,ay_g,az_g,hx_g,hy_g,hz_g,temp_c,samples",
                 "1,0.1,0,0,0,0,1,0,0,1,20,3869", "# samples: 3869", "# rate_hz: 1934.2", "# fifo_overruns: 0", "# timestamp_gaps: 0", "# incomplete_rows: 0", "# bus_errors: 0", "STATIC_END"],
           "l": ["# store: 0 swing(s), dropped 0, lost 0"], "m": ["# heap_free_bytes: 40000", "# loop_stack_free_bytes: 1500", "# up_s: 50"], "h": ["# swing_lab_v2 0.9.0 commands: h=help"]}
    got, report = "", []

    def _reader(self):
        import os
        import select
        while True:
            try:
                if not select.select([self.master], [], [], 0.2)[0]:
                    continue
                data = os.read(self.master, 256).decode("ascii", "replace")
            except OSError:
                return
            for ch in data.strip():
                self.got += ch
                for line in (self.report if ch == "S" else self.SAY.get(ch, [])):
                    self.send(line)
                if ch == "S":
                    self.send("# stored as swing id 1 (1900 ms)")


@unittest.skipUnless((tb.BUILD / "board_sim").exists() and all(r.exists() for r in tb.RECS), "needs board_sim + simulated records")
class BenchPage(unittest.TestCase):
    get, post, add = tb.BleRecord.__dict__["get"], tb.BleRecord.__dict__["post"], tb.BleRecord.add

    @classmethod
    def setUpClass(cls):
        tb.BleRecord.setUpClass.__func__(cls)
        cls.cmds.write_text(f"offline store {tb.RECS[0]}\n")
        cls.chrome = Chrome().__enter__()
        cls.tab = cls.chrome.open(cls.base + "/#/lab/bench/14")

    @classmethod
    def tearDownClass(cls):
        cls.chrome.__exit__(None, None, None)
        tb.BleRecord.tearDownClass.__func__(cls)

    def click(self, text):
        js = f"(() => {{ const b = [...document.querySelectorAll('.bench-body button')].find((x) => x.textContent === {json.dumps(text)} && !x.disabled); if (b) b.click(); return !!b; }})()"
        self.chrome.wait(self.tab, js)

    def text(self):
        return self.chrome.eval(self.tab, "document.querySelector('.bench-body').innerText")

    def wait_text(self, s, t=30):
        try:
            self.chrome.wait(self.tab, f"document.querySelector('.bench-body').innerText.includes({json.dumps(s)})", timeout=t)
        except Exception:
            self.fail(f"{s!r} not on the page:\n{self.text()}")

    def test_1_record_judge_save(self):
        self.click("Start a Bluetooth part")
        self.wait_text("Connected to the club over Bluetooth")
        self.wait_text("1 swing(s) made before this test stay on the club")
        for i in (1, 1):
            self.add(f"store {tb.RECS[i]}")
        self.add(f"store {tb.RECS[2]}")
        self.chrome.wait(self.tab, "[...document.querySelectorAll('.bench-checks li')].some((l) => l.innerText.startsWith('Swings recorded') && l.querySelector('.st-good'))", timeout=40)
        self.chrome.eval(self.tab, "[...document.querySelectorAll('.bench-fields input')][0].click(); true")
        self.click("Finish this part")
        self.wait_text("Start a Bluetooth part")
        self.assertFalse(self.get("/api/record/status")["active"])
        self.click("Save the result")
        self.wait_text("Press again to save it anyway")
        self.click("Save as not finished")
        self.wait_text("Saved results")
        t = next(x for x in self.get("/api/bench")["tests"] if x["id"] == "14")
        self.assertEqual(len(t["history"]), 1)
        self.assertEqual((t["history"][0]["verdict"], t["history"][0]["inputs"]), ("open", {"pages": True}))
        got = {c["name"]: c["ok"] for c in t["history"][0]["checks"]}
        self.assertTrue(got["Swings recorded over Bluetooth"] and got["The swing's pages show it"])
        self.assertIsNone(got["Armed during a transfer"])
        time.sleep(0.5)
        self.assertEqual(self.post("/api/bench/judge", {"test": "14"})["sessions"], [])        # a new attempt

    def test_2_usb_copy_is_not_saved_again(self):
        """The swing left on the club in test 1 is one the cable already brought in: a normal session must not add it again."""
        d = self.tmp / "data" / "raw" / "2026-01-01_bench_01"
        d.mkdir()
        (d / "session.json").write_text('{"source": "live", "notes": ""}')
        (d / "raw_01.csv").write_text("\n".join(bl.sr.raw_csv(bl.sr.parse_record(tb.RECS[0].read_bytes())).splitlines()) + "\n")
        type(self).since = self.get("/api/record/status")["next_event"]
        self.assertTrue(self.post("/api/record/start", {"port": "ble", "club": "7iron", "vault": False, "test_log": False})["ok"])
        ev = tb.BleRecord.wait_event(self, lambda e: "already in Swing Lab" in e.get("text", ""))
        self.assertIn("2026-01-01_bench_01", ev["text"])
        self.assertEqual(self.get("/api/record/status")["swings"], 0)
        self.post("/api/record/stop", {})

    def test_3_upload_check_over_usb(self):
        """Every letter is answered as the logger prints it, so the run goes through to the last one."""
        _, swings, _ = fake_board.blocks(fake_board.parse_log(self.tmp / "sim" / "report_main.txt"))
        b = UsbBoard()
        b.report = [l.replace("# fw: ", "# fw: swing_lab_v2 0.9.0 dry run - synthetic ") if l.startswith("# fw:") else l for l in swings[0]]
        self.chrome.eval(self.tab, f"""(() => {{ const f = window.fetch; window.fetch = async (u, o) => u === "/api/ports"
            ? new Response(JSON.stringify({{ ports: [{json.dumps(b.port)}], default: {json.dumps(b.port)}, ble: {{ available: true }} }})) : f(u, o);
            location.hash = "#/lab/bench/0"; return true; }})()""")
        self.wait_text("Upload check")
        self.click("Start the test")
        self.click("Run the checks")
        self.wait_text("1,500 bytes", 60)
        self.assertEqual(b.got.lstrip("h"), "ifkxnSm")
        self.click("Finish this part")
        self.wait_text("Start the test")
        got = {c["name"]: c["ok"] for c in self.post("/api/bench/judge", {"test": "0"})["checks"]}
        self.assertEqual({k for k, v in got.items() if not v} - {"Firmware on the board"}, set(), got)
        self.assertNotIn("didn't answer", self.text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
