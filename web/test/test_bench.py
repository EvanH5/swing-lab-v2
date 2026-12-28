#!/usr/bin/env python3
"""The guided bench tests' pass rules (web/bench.py), on made-up session folders.  python3 web/test/test_bench.py"""
import csv
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import bench  # noqa: E402

def SWING(i):
    return ["SWING_BEGIN", "SWING_END", f"# stored as swing id {i} (1900 ms)"]


T0 = dt.datetime.now().replace(microsecond=0) - dt.timedelta(hours=5)


class BenchRules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = Path(self.tmp.name) / "data" / "raw"
        self.b = bench.Bench(self.tmp.name, self.raw, lambda: "swing_lab_v2 0.9.0")
        self.n = 0

    def tearDown(self):
        self.tmp.cleanup()

    def sess(self, test, lines=(), swings=(), statics=(), ble=False, minute=None, raw="same"):
        self.n += 1
        d = self.raw / f"s_{self.n:02d}"
        d.mkdir(parents=True)
        t = T0 + dt.timedelta(minutes=self.n * 5 if minute is None else minute)
        (d / "session.json").write_text(json.dumps({"notes": f"Guided bench test {test}: x", "source": "ble" if ble else "live",
                                                    "port": "GPP Club" if ble else "/dev/cu.x", "start": t.isoformat()}))
        (d / "serial.log").write_text("".join(f"{(t + dt.timedelta(seconds=i)).isoformat(timespec='milliseconds')} {l}\n" for i, l in enumerate(lines)))
        for name, rows in (("swings.csv", swings), ("statics.csv", statics)):
            if rows:
                rows = [dict({"swing": i + 1, "fw": "swing_lab_v2 0.9.0", "raw_file": f"raw_{i + 1:02d}.csv", "profile_file": f"swing_{i + 1:02d}.csv"}, **r)
                        for i, r in enumerate(rows)]
                keys = list(dict.fromkeys(k for r in rows for k in r))
                with open(d / name, "w", newline="") as f:
                    w = csv.DictWriter(f, keys); w.writeheader(); w.writerows(rows)
                for r in rows:
                    for k in ("raw_file", "profile_file"):
                        (d / r[k]).write_text(raw)
        return d

    def judge(self, test, **inputs):
        r = self.b.judge(test, inputs)
        return r["verdict"], {c["name"]: c["ok"] for c in r["checks"]}

    UP = ["# WHO_AM_I=0x73", "# sensor: ok", "# flash: JEDEC 0x856015, 2048 KB, store ok", "# store: 3 swing(s), 0 unsent, newest id 9, dropped 0, lost to a power cut or flash error 0, boot 40",
          "# accel cal (stored): corrected = (raw - offset) / scale", "# sensor self-test: PASS", "# fw: swing_lab_v2 0.9.0", "# loop_stack_free_bytes: 1500", "# up_s: 90"]
    STILL = {"rate_hz": "1934.2", "timestamp_gaps": "0", "fifo_overruns": "0", "bus_errors": "0", "incomplete_rows": "0"}
    DRY = {"fw": "swing_lab_v2 0.9.0 dry run - x"}

    def test_upload(self):
        self.assertEqual(self.judge("0")[0], "open")
        self.sess("0", self.UP, [self.DRY], [self.STILL])
        self.assertEqual(self.judge("0"), ("pass", dict.fromkeys(self.judge("0")[1], True)))
        self.sess("0", [l.replace("0.9.0", "0.8.0") for l in self.UP], [self.DRY], [dict(self.STILL, timestamp_gaps="2")])
        v, c = self.judge("0")
        self.assertEqual((v, c["Firmware on the board"], c["Lost samples in the still test"]), ("fail", False, False))

    def hand(self, n, **bad):
        return [l for i in range(n) for l in ("SWING_BEGIN", "SWING_END", f"# stored as swing id {i + 1} (1900 ms)")], [dict({"timing_overruns": "0"}, **(bad if i == 0 else {})) for i in range(n)]

    def test_hand_swings(self):
        l, s = self.hand(6)
        self.sess("9", l, s + [self.DRY][:0])
        self.assertEqual(self.judge("9")[0], "open")
        self.sess("9", l, s)                                             # 12 over two sessions
        self.assertEqual(self.judge("9")[0], "pass")
        self.sess("9", *self.hand(1, v2_sensor_resets="2"))
        self.assertEqual((self.judge("9")[0], self.judge("9")[1]["Sensor restarts"]), ("fail", False))

    def test_hand_swing_not_stored(self):
        l, s = self.hand(10)
        l[11] = "# stored as swing id 4 FAILED (1900 ms)"
        self.sess("9", l, s)
        self.assertIs(self.judge("9")[1]["Every swing stored on the board"], False)

    @staticmethod
    def store(ids, lost, up=5):
        return [f"# store: {len(ids)} swing(s), dropped 0, lost {lost}"] + [f"#   id {i}, 100 bytes, sector 1, unsent" for i in ids] + [f"# up_s: {up}"]

    def test_power_cuts(self):
        self.sess("10", self.store([1, 2], 0) + SWING(3), [{}])
        self.sess("10", self.store([1, 2, 3], 1))                         # id 4 lost
        self.sess("10", self.store([1, 2, 3], 2))                         # id 5 lost
        self.sess("10", self.store([1, 2, 3, 6], 2))                      # id 6 saved complete
        self.sess("10", self.store([1, 2, 3, 6], 3) + SWING(8), [{}])   # id 7 lost
        self.assertEqual(self.judge("10")[0], "open")
        self.sess("10", self.store([1, 2, 3, 6, 8], 3))                   # a normal unplug
        self.sess("10", ["# BLE connected: x"], [{"board_swing_id": "3"}, {"board_swing_id": "8"}], ble=True)
        v, c = self.judge("10")
        self.assertEqual((v, c), ("pass", dict.fromkeys(c, True)))

    def test_power_cut_failures(self):
        self.sess("10", self.store([1, 2, 3], 0))
        self.sess("10", self.store([1, 3], 2) + SWING(4), [{}])
        _, c = self.judge("10")
        self.assertIs(c["No cut counted twice"], False)
        self.assertIs(c["Swings stored before are still there"], False)
        self.assertIs(c["No swing number used twice"], False)

    PRACTICE = ["# Dry run: a synthetic swing", "# dry run: 5760 rows through the swing loop in 900 ms"]

    def test_a_lost_swing_that_was_not_counted(self):
        self.sess("10", self.store([1, 2], 0) + self.PRACTICE)            # its save had begun
        self.sess("10", self.store([1, 2], 0))
        v, c = self.judge("10")
        self.assertEqual((v, c["Every lost swing counted"], c["A normal unplug loses nothing"]), ("fail", False, None))

    def test_unplugged_while_armed_is_neither(self):
        self.sess("10", self.store([1, 2], 0) + ["# ARMED - swing when ready."])
        self.sess("10", self.store([1, 2], 0))
        _, c = self.judge("10")
        self.assertEqual((c["Every lost swing counted"], c["A normal unplug loses nothing"], c["Cuts while a swing was being saved"]), (None, None, None))

    def test_lost_count_going_down(self):
        self.sess("10", self.store([1], 4))
        self.sess("10", self.store([1], 0))
        self.assertEqual(self.judge("10")[0], "fail")

    def test_only_whole_swings_is_not_enough(self):
        for n in range(1, 7):
            self.sess("10", self.store(range(1, n + 1), 0))
        self.assertIsNone(self.judge("10")[1]["Cuts while a swing was being saved"])

    def test_lost_id_given_out_again(self):
        self.sess("10", self.store([1], 0))
        self.sess("10", self.store([1], 1))                               # id 2 lost
        self.sess("10", self.store([1, 2], 1))                            # and used again
        self.assertIs(self.judge("10")[1]["No swing number used twice"], False)

    def test_sensor_trouble_without_a_swing(self):
        l, s = self.hand(10)
        for bad in ("# sensor restarted: it reset (CTRL1 0x0, WHO_AM_I 0x73) after 15 ms without data; restarts this arming: 1",
                    "# Calibration failed: sensor read errors (check wiring)", "# Sensor stopped mid-swing - keeping the swing up to that moment."):
            self.sess("9", l + [bad], s)
            self.assertEqual(self.judge("9")[0], "fail", bad)
            self.b.save("9"); self.n += 60 * 6                            # later than the save: a new attempt
        self.sess("9", l, s[:9] + [{"v2_capture": "cut short: the sensor stopped mid-swing"}], minute=60 * 40)
        self.assertEqual(self.judge("9")[0], "fail")

    def test_usb_copies(self):
        self.sess("9", *self.hand(2), raw="a,b\n1,2\n")
        self.assertEqual(bench.usb_ids(self.raw), {1, 2})
        self.assertEqual(bench.usb_copy(self.raw, ["a,b", "1,2"]), "s_01")
        self.assertIsNone(bench.usb_copy(self.raw, ["a,b", "1,3"]))
        self.sess("14", ["# BLE connected: x"], [{"board_swing_id": "1"}], ble=True, raw="c,d\n1,2\n")
        self.assertIsNone(bench.usb_copy(self.raw, ["c,d", "1,2"]))       # only the cable's copies count

    def test_no_restart_is_no_cut(self):
        self.sess("10", self.store([1], 0))
        self.sess("10", self.store([1, 2], 0, up=900))                    # up for 15 min: never unplugged
        self.assertIsNone(self.judge("10")[1]["Cuts while a swing was being saved"])

    def test_wireless(self):
        self.sess("14", SWING(1) + SWING(2), [{}, {}])
        self.sess("14", ["# BLE connected: x", "# transfer paused swing=2"], [{"board_swing_id": str(i), "timing_overruns": "0"} for i in (1, 2, 3)], ble=True)
        self.assertEqual(self.judge("14")[0], "open")
        self.assertEqual(self.judge("14", pages=True)[0], "pass")
        self.sess("14", ["# BLE connected: x"], [{"board_swing_id": "1"}], ble=True, raw="different")
        self.assertIs(self.judge("14")[1]["Swings match their USB copies"], False)

    def test_battery_sleep_discharge(self):
        ok = [{"board": 4100, "meter": "4080"}, {"board": 3800, "meter": "3820"}, {"board": 3600, "meter": 3590}]
        self.assertEqual(self.judge("12a", readings=ok, red=True, green=True)[0], "pass")
        self.assertEqual(self.judge("12a", readings=ok + [{"board": 3900, "meter": "3700"}])[0], "fail")
        self.assertEqual(self.judge("12a", readings=ok + [{"board": 3900, "meter": "x"}], red=True, green=True)[0], "pass")
        inp = {k: True for k, _ in bench.TRIGGERS}
        inp.update({"ma_" + k: "1.5" for k, _ in bench.STATES}, tries="20", wakes="20", mah="150")
        self.assertEqual(self.judge("13", **inp)[0], "pass")
        self.assertIn("4 days", self.b.judge("13", inp)["extra"][0])
        self.assertEqual(self.judge("13", **dict(inp, wakes="19"))[0], "fail")
        self.assertEqual(self.judge("12c")[0], "open")
        self.sess("12c", [f"# status mv={4150 - i * 10} pct=9 charging=0 state=idle busy=0 boot=4 low=0" for i in range(70)])
        self.assertEqual(self.judge("12c")[0], "pass")

    def test_saving_starts_a_new_attempt(self):
        self.assertFalse(self.b.save("9")["ok"])
        self.sess("9", *self.hand(10))
        self.assertEqual(self.b.save("9", {}, "first try")["saved"]["verdict"], "pass")
        self.assertEqual(self.judge("9"), ("open", {}))
        self.assertEqual(self.b.history()[0]["note"], "first try")
        self.b.file.write_text(self.b.file.read_text() + "broken\n")
        self.assertEqual(len(self.b.history()), 1)
        self.assertFalse(self.b.judge("nope")["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
