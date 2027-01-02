#!/usr/bin/env python3
"""Phone -> Mac swing sync (web/phonesync.py), without a phone: the records come from board_sim (the board's
real Bluetooth protocol + swing store in C++) exactly as the app fetches them.

    make -C firmware/swing_lab_v2/test test     (builds board_sim and the simulated swing records)
    python3 web/test/test_phone_sync.py [-v]

Core (no server): the same swings saved through the phone path give the same session files as
ble_logger.sync_board (byte-identical swing_NN.csv / raw_NN.csv, same swings.csv rows incl. the health
columns, same Session log table rows, Swing tests and test-log rows); a repeat sync adds nothing; sessions
already in data/raw/ are never touched; a name taken meanwhile -> the next name; a swing that can't be saved
leaves nothing in data/raw/; two days -> two sessions; the phone's clock offset; the board's uptime.
Runs in a throwaway project folder (GPP_PROJECT): never touches the real data/raw/.
"""
import asyncio
import csv
import hashlib
import json
import os
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BUILD = REPO / "firmware" / "swing_lab_v2" / "test" / "build"
RECS = [BUILD / f"ble_{n}.bin.rec" for n in ("v2_ball_closed", "v2_air_fast", "v2_ball_tilted")]
READY = (BUILD / "board_sim").exists() and all(r.exists() for r in RECS)

TMP = Path(tempfile.mkdtemp(prefix="gpp_phone_sync_"))
os.environ["GPP_PROJECT"] = str(TMP / "project")
os.environ["GPP_VAULT"] = str(TMP / "vault")
sys.path[:0] = [str(REPO / "logger"), str(REPO / "web"), str(HERE)]
import ble_logger as bl  # noqa: E402
import phonesync  # noqa: E402
import session_logger as sl  # noqa: E402
import swing_record as sr  # noqa: E402

PROJECT, VAULT = Path(os.environ["GPP_PROJECT"]), Path(os.environ["GPP_VAULT"])
IDENTICAL = ("swing_", "raw_")                    # files that must be byte-identical
NOT_COMPARED = {"time", "notes"}                   # swings.csv columns that differ by design (checked apart)
U = 1795000000                                     # a board-clock time (2026-11-18) for the made-up records
JSON_DIFFER = {"name", "start", "end", "source", "port", "notes"}


def setup_project():
    (PROJECT / "data" / "raw").mkdir(parents=True, exist_ok=True)
    (VAULT / "Sessions").mkdir(parents=True, exist_ok=True)
    # the Swing tests rebuild is optional: copy it (read-only source) when the repo has it
    src = Path(__file__).resolve().parents[2] / "tools"
    if src.is_dir():
        (PROJECT / "tools").mkdir(exist_ok=True)
        for n in ("vault_tables.py", "prototype_versions.py", "session_corrections.py"):
            if (src / n).exists():
                shutil.copy(src / n, PROJECT / "tools" / n)


def tree_hashes(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(root).rglob("*")) if p.is_file()}


def read_rows(p):
    with open(p, newline="") as f:
        return list(csv.DictReader(f))


def rebuild_record(data, unix_time=None, summary=None, swing_id=None):
    """A copy of a record with a new header time / summary / id and a fresh CRC (test records)."""
    fmt, hsize, sid, unix, rows, slen = struct.unpack_from("<HHIIII", data, 4)
    head = bytearray(data[:hsize])
    body = data[hsize + slen:len(data) - 4]
    summ = data[hsize:hsize + slen] if summary is None else summary if isinstance(summary, bytes) else summary.encode()
    struct.pack_into("<HHIIII", head, 4, fmt, hsize, sid if swing_id is None else swing_id,
                     unix if unix_time is None else unix_time, rows, len(summ))
    out = bytes(head) + summ + body
    return out + struct.pack("<I", zlib.crc32(out) & 0xFFFFFFFF)


def fetch_from_sim():
    """board_sim with the three simulated swings: the reference session through ble_logger.sync_board (as Swing
    Lab records over Bluetooth), and the same swings' bytes + the Status the phone would hold."""
    import blesim
    t = blesim.SimTransport(BUILD / "board_sim")
    for r in RECS:
        t.cmd(f"store {r}")
    t.connect(247)
    board = bl.BoardClient(t, log=lambda m: None)
    got = []
    fetch = board.fetch

    async def capture(sid, rounds=6):
        data = await fetch(sid, rounds)
        got.append(data)
        return data
    board.fetch = capture
    seen = {}
    refresh = board.refresh_status

    async def keep_status():                  # the Status sync_board dates the swings with (the phone keeps it too)
        st = await refresh()
        seen.setdefault("status", dict(st))
        return st
    board.refresh_status = keep_status
    sess = sl.Session("7 Iron", "reference (Mac Bluetooth)", "ble", bl.DEVICE_NAME, VAULT, True)
    asyncio.run(bl.sync_board(board, sess, set(), log=lambda m: None))
    sess.close()
    t.p.stdin.close()
    t.p.wait()
    # the reference folder goes aside: its serial.log names the same records, so Swing Lab would (rightly)
    # answer "already here" to the phone; its vault section stays, so the phone's session gets the next name
    shutil.move(str(sl.RAW_DIR / sess.name), str(TMP / "reference"))
    return sess.name, got, seen["status"]


@unittest.skipUnless(READY, "run `make -C firmware/swing_lab_v2/test test` first (board_sim + simulated records)")
class PhoneSyncCore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        setup_project()
        cls.ref, cls.recs, cls.status = fetch_from_sim()
        cls.sync = phonesync.PhoneSync(PROJECT / "inbox", VAULT, True)
        cls.phone_status = {"boot_id": cls.status["boot_id"], "uptime_ms": cls.status["uptime_ms"],
                            "read_at_ms": cls.status["read_at"] * 1000}

    def items(self, recs, club="7 Iron", **kw):
        return [dict({"sha256": bl.record_hash(d), "club": club, "time_ms": None, "time_source": "club clock",
                      "status": self.phone_status}, **kw) for d in recs]

    def send(self, recs, items=None, **kw):
        for d in recs:
            self.sync.stage(bl.record_hash(d), d)
        return self.sync.commit(items or self.items(recs), phone="Test phone", **kw)

    def raw_dirs(self):
        return sorted(p.name for p in sl.RAW_DIR.iterdir())

    def test_1_same_files_as_mac_bluetooth(self):
        res = self.send(self.recs)
        names = {v["session"] for v in res.values()}
        self.assertEqual(len(names), 1, res)
        name = names.pop()
        self.assertNotEqual(name, self.ref)
        self.assertEqual([res[bl.record_hash(d)]["swing"] for d in self.recs], [1, 2, 3])
        a, b = TMP / "reference", sl.RAW_DIR / name
        fa = sorted(p.name for p in a.iterdir())
        self.assertEqual(fa, sorted(p.name for p in b.iterdir()))
        for f in fa:
            if f.startswith(IDENTICAL):
                self.assertEqual((a / f).read_bytes(), (b / f).read_bytes(), f)
        ra, rb = read_rows(a / "swings.csv"), read_rows(b / "swings.csv")
        self.assertEqual(len(ra), 3)
        for x, y in zip(ra, rb):
            self.assertEqual({k: v for k, v in x.items() if k not in NOT_COMPARED},
                             {k: v for k, v in y.items() if k not in NOT_COMPARED})
            self.assertEqual((x["time"], x["time_source"]), (y["time"], y["time_source"]))   # same Status, offset 0
        for k in ("v2_sensor_resets", "bus_read_failures", "timing_overruns", "gyro_clip_samples", "v2_sample_gaps",
                  "v2_hg_clip_samples", "board_swing_id"):
            self.assertIn(k, rb[0], k)
        ja, jb = (json.loads((d / "session.json").read_text()) for d in (a, b))
        self.assertEqual({k: v for k, v in ja.items() if k not in JSON_DIFFER},
                         {k: v for k, v in jb.items() if k not in JSON_DIFFER})
        self.assertEqual((jb["source"], jb["port"]), ("phone", "Test phone"))
        self.assertEqual(jb["start"][:19], rb[0]["time"][:19])   # dated by its first swing
        log = (VAULT / "Sessions" / sl.LOG_NOTE).read_text()
        sec = lambda n: log.split(f"## {n}\n", 1)[1].split("\n---\n", 1)[0]
        rows = lambda s: [l for l in s.splitlines() if l.startswith("> | ") and l[4:5].isdigit()]
        self.assertEqual(rows(sec(self.ref)), rows(sec(name)))
        self.assertIn("· phone", sec(name))
        self.assertIn(f"data/raw/{name}/", sl.TEST_LOG.read_text())
        if (PROJECT / "tools" / "vault_tables.py").exists():
            tests = (VAULT / "Swing tests.md").read_text() if (VAULT / "Swing tests.md").exists() else \
                "".join(p.read_text() for p in VAULT.rglob("Swing tests.md"))
            self.assertIn(name, tests)
        self.assertEqual(list((PROJECT / "inbox").glob("*.rec")), [])      # staged files cleared
        self.assertFalse(any((PROJECT / "data" / ".phone_staging").glob("*")))
        type(self).first = name

    def test_2_repeat_adds_nothing(self):
        before, dirs = tree_hashes(sl.RAW_DIR), self.raw_dirs()
        log = (VAULT / "Sessions" / sl.LOG_NOTE).read_text()
        for d in self.recs:
            self.assertEqual(self.sync.stage(bl.record_hash(d), d), {"have": True})
        res = self.sync.commit(self.items(self.recs), phone="Test phone")
        self.assertTrue(all(not v["new"] and v["session"] == self.first for v in res.values()), res)
        self.assertEqual(self.raw_dirs(), dirs)
        self.assertEqual(tree_hashes(sl.RAW_DIR), before)
        self.assertEqual((VAULT / "Sessions" / sl.LOG_NOTE).read_text(), log)
        # a swing the Mac saved itself over Bluetooth is known too (the phone fetched it again: a lost ack)
        d = rebuild_record(self.recs[0], swing_id=555, unix_time=U - 600)
        sess = sl.Session("7 Iron", "Mac Bluetooth", "ble", bl.DEVICE_NAME, None, False)
        bl.save_swing(sess, d, None)
        sess.close()
        self.sync.stage(bl.record_hash(d), d)
        res = self.sync.commit(self.items([d]), phone="Test phone")
        self.assertEqual(res[bl.record_hash(d)], {"session": sess.name, "swing": 1, "new": False})

    def test_3_refusals(self):
        d = rebuild_record(self.recs[0], swing_id=777)
        h = bl.record_hash(d)
        with self.assertRaises(phonesync.SyncError):
            self.sync.stage(h, d[:-10])                       # cut off
        with self.assertRaises(phonesync.SyncError):
            self.sync.stage("0" * 64, d)                      # wrong hash
        bad = bytearray(d)
        bad[200] ^= 1
        with self.assertRaises(phonesync.SyncError):
            self.sync.stage(bl.record_hash(bytes(bad)), bytes(bad))   # CRC
        with self.assertRaises(phonesync.SyncError) as e:
            self.sync.commit(self.items([d]))                 # never uploaded
        self.assertEqual((e.exception.code, e.exception.extra["missing"]), (409, [h]))
        self.assertFalse(self.sync.staged(h))

    def test_4_name_taken_meanwhile(self):
        d = rebuild_record(self.recs[1], swing_id=801, unix_time=U + 3600)
        intruder = {}
        orig = sl.Session.close_files

        def close_files(sess, end=None):
            orig(sess, end)
            if not intruder:                                  # a Mac session takes the name first
                p = sl.RAW_DIR / sess.name
                p.mkdir()
                (p / "serial.log").write_text("someone else's\n")
                intruder["name"] = sess.name
        sl.Session.close_files = close_files
        try:
            res = self.send([d])
        finally:
            sl.Session.close_files = orig
        got = res[bl.record_hash(d)]["session"]
        self.assertNotEqual(got, intruder["name"])
        self.assertEqual((sl.RAW_DIR / intruder["name"] / "serial.log").read_text(), "someone else's\n")
        self.assertEqual(sorted(p.name for p in (sl.RAW_DIR / intruder["name"]).iterdir()), ["serial.log"])
        self.assertTrue((sl.RAW_DIR / got / "raw_01.csv").exists())

    def test_5_failure_leaves_nothing(self):
        good = rebuild_record(self.recs[2], swing_id=901, unix_time=U + 7200)
        broken = rebuild_record(self.recs[2], swing_id=902, unix_time=U + 7300)
        self.sync.stage(bl.record_hash(broken), broken)
        self.sync.stage(bl.record_hash(good), good)
        with self.assertRaises(phonesync.SyncError) as e:                  # caught at upload: not a whole report
            bad = rebuild_record(broken, swing_id=903, summary="# not a swing report\n")
            self.sync.stage(bl.record_hash(bad), bad)
        self.assertEqual(e.exception.code, 422)
        # a disk error half-way through building the session: nothing in data/raw/, both still staged
        dirs, before = self.raw_dirs(), tree_hashes(sl.RAW_DIR)
        orig_ws = sl.Session.write_swings
        sl.Session.write_swings = lambda s: (_ for _ in ()).throw(OSError("disk full"))
        try:
            with self.assertRaises(OSError):
                self.sync.commit(self.items([good, broken]), phone="Test phone")
        finally:
            sl.Session.write_swings = orig_ws
        self.assertEqual(self.raw_dirs(), dirs)
        self.assertEqual(tree_hashes(sl.RAW_DIR), before)
        self.assertFalse(any((PROJECT / "data" / ".phone_staging").glob("*")))
        self.assertTrue(self.sync.staged(bl.record_hash(good)) and self.sync.staged(bl.record_hash(broken)))
        # one swing whose report the logger can't save: dropped with the reason, the others saved
        orig = bl.save_swing

        def save(sess, data, status=None):
            if sr.parse_record(data)["swing_id"] == 902:
                raise sr.RecordError("record summary had no complete SWING block")
            return orig(sess, data, status)
        bl.save_swing = save
        try:
            res = self.sync.commit(self.items([good, broken]), phone="Test phone")
        finally:
            bl.save_swing = orig
        self.assertIn("can't be read", res[bl.record_hash(broken)]["error"])
        g = res[bl.record_hash(good)]
        self.assertTrue(g["new"])
        self.assertEqual(len(read_rows(sl.RAW_DIR / g["session"] / "swings.csv")), 1)
        self.assertFalse(self.sync.staged(bl.record_hash(broken)))       # dropped, not kept for ever
        self.assertFalse(any((PROJECT / "data" / ".phone_staging").glob("*")))

    def test_7_junk_numbers_and_known_leftovers(self):
        d = rebuild_record(self.recs[0], swing_id=1201, unix_time=0)
        e = rebuild_record(self.recs[1], swing_id=1202, unix_time=U + 86400 * 5)
        items = self.items([d], status={"boot_id": float("inf"), "uptime_ms": 1e300, "read_at_ms": -5},
                           time_ms=1e20) + self.items([e])
        before = time.time()
        res = self.send([d, e], items, offset_ms=float("nan"))
        rows = read_rows(sl.RAW_DIR / res[bl.record_hash(d)]["session"] / "swings.csv")
        import datetime as dt
        self.assertEqual(rows[0]["time_source"], "received")                # no usable time: when it arrived
        self.assertGreaterEqual(dt.datetime.fromisoformat(rows[0]["time"]).timestamp(), int(before))
        # a record staged again after it was saved (its answer was lost) is cleared from the inbox by the commit
        (PROJECT / "inbox" / f"{bl.record_hash(e)}.rec").write_bytes(e)
        res2 = self.sync.commit(self.items([e]), phone="Test phone")
        self.assertFalse(res2[bl.record_hash(e)]["new"])
        self.assertFalse(self.sync.staged(bl.record_hash(e)))
        with self.assertRaises(phonesync.SyncError):
            self.sync.commit("not a list")

    @unittest.skipUnless((BUILD / "ble_fault_gap.bin.rec").exists(), "make test builds the format-2 record (§ 15)")
    def test_8_format2_sensor_gap(self):
        """0.6.0 record format 2 (a sensor restart at impact, a gap table after the rows) through the phone path:
        accepted, the same swing_NN / raw_NN files as the Mac's own save_swing, the gap keys kept."""
        d = rebuild_record((BUILD / "ble_fault_gap.bin.rec").read_bytes(), swing_id=1301, unix_time=U + 86400 * 7)
        rec = sr.parse_record(d)
        self.assertEqual(rec["format"], 2)
        ref = sl.Session("7 Iron", "format 2 reference", "ble", bl.DEVICE_NAME, None, False, raw_dir=TMP / "ref8")
        bl.save_swing(ref, d, None)
        ref.close_files()
        res = self.send([d])
        got = res[bl.record_hash(d)]
        self.assertTrue(got["new"], got)
        a, b = TMP / "ref8" / ref.name, sl.RAW_DIR / got["session"]
        n = got["swing"]
        for f in (f"swing_{n:02d}.csv", f"raw_{n:02d}.csv"):
            self.assertEqual((a / "swing_01.csv" if f.startswith("swing") else a / "raw_01.csv").read_bytes(),
                             (b / f).read_bytes(), f)
        row = read_rows(b / "swings.csv")[n - 1]
        self.assertEqual(row.get("v2_ball"), "unknown")
        self.assertGreaterEqual(int(row.get("v2_sensor_gaps") or 0), 1, row)
        # the gap table decoded: the raw times step over 65.535 ms once (a 16-bit step can't hold it)
        lines = [l for l in (b / f"raw_{n:02d}.csv").read_text().splitlines() if not l.startswith("#")]
        times = [float(r["t_us"]) for r in csv.DictReader(lines)]
        self.assertGreater(max(y - x for x, y in zip(times, times[1:])), 65535)
        self.assertEqual(self.sync.stage(bl.record_hash(d), d), {"have": True})       # a repeat adds nothing

    def test_9_replay_doesnt_claim_records(self):
        """A session replayed from a Bluetooth session's serial.log is another session: it gets the swings
        but not the `# record … sha256=` marks (else Swing Lab would think the records live there)."""
        src = TMP / "reference" / "serial.log"
        self.assertIn("# record ", src.read_text())
        before = self.sync.known()
        sess = sl.Session("7 Iron", "replay", "replay", str(src), None, False)
        sl.run_replay(sess, src)
        sess.close_files()
        self.assertEqual(len(sess.swings), 3)
        self.assertNotIn("# record ", (sl.RAW_DIR / sess.name / "serial.log").read_text())
        self.assertEqual(self.sync.known(), before)

    def test_6_two_days_offset_and_uptime(self):
        u = U
        day1 = rebuild_record(self.recs[0], swing_id=1101, unix_time=u - 86400 * 3)
        day2 = rebuild_record(self.recs[1], swing_id=1102, unix_time=u - 86400 * 2)
        no_clock = rebuild_record(self.recs[2], swing_id=1103, unix_time=0)
        rec = sr.parse_record(no_clock)
        # the phone read the Status 2 s after the swing's capture ended, on a clock 5 s behind the Mac's
        phone_read_ms = (u - 86400 * 2 + 100) * 1000
        st = {"boot_id": rec["boot_id"], "uptime_ms": rec["uptime_ms"] + 2000, "read_at_ms": phone_read_ms}
        items = self.items([day1, day2], club="Driver") + self.items([no_clock], club="7 Iron", status=st)
        res = self.send([day1, day2, no_clock], items, offset_ms=5000.4, rtt_ms=12)
        s1, s2, s3 = (res[bl.record_hash(d)] for d in (day1, day2, no_clock))
        self.assertNotEqual(s1["session"], s2["session"])
        self.assertEqual(s2["session"], s3["session"])
        self.assertIn("_Driver_", s1["session"])
        rows = read_rows(sl.RAW_DIR / s2["session"] / "swings.csv")
        import datetime as dt
        t2 = dt.datetime.fromisoformat(rows[0]["time"]).timestamp()
        t3 = dt.datetime.fromisoformat(rows[1]["time"]).timestamp()
        self.assertEqual(t2, u - 86400 * 2 + 5)                     # board clock + whole-second offset
        self.assertEqual(rows[0]["time_source"], "board clock")
        self.assertEqual(rows[1]["time_source"], "board uptime")
        self.assertAlmostEqual(t3, int(phone_read_ms / 1000 + 5.0004 - 2), delta=1)
        self.assertEqual((rows[0]["club"], rows[1]["club"]), ("Driver", "7 Iron"))   # :club inside the day
        self.assertEqual(json.loads((sl.RAW_DIR / s2["session"] / "session.json").read_text())["clubs"], ["Driver", "7 Iron"])
        log = (sl.RAW_DIR / s2["session"] / "serial.log").read_text()
        self.assertIn("# phone sync: Test phone, clock offset 5000 ms (rtt 12 ms), 2 swing(s)", log)
        self.assertTrue(s1["session"].startswith(dt.date.fromtimestamp(u - 86400 * 3).isoformat()))


    def test_8_airdrop_inbox(self):
        inbox = TMP / "Downloads"
        inbox.mkdir()
        a = rebuild_record(self.recs[0], swing_id=1301, unix_time=U + 86400 * 9)
        b = rebuild_record(self.recs[1], swing_id=1302, unix_time=U + 86400 * 9 + 60)
        (inbox / "swing_1301.rec").write_bytes(a)
        (inbox / "swing_1302.rec").write_bytes(b)
        (inbox / "notes.rec").write_bytes(b"not a record")
        (inbox / "swing_lab_swings_x.json").write_text(json.dumps({"kind": phonesync.MANIFEST_KIND, "phone": "Test phone",
            "swings": [{"sha256": bl.record_hash(a), "club": "Driver", "time_ms": None, "status": None}]}))
        before = tree_hashes(inbox)
        r = phonesync.scan_inbox(self.sync, inbox)
        rows = {x["name"]: x for x in r["swings"]}
        self.assertIn("error", rows["notes.rec"])
        self.assertEqual((rows["swing_1301.rec"]["club"], rows["swing_1301.rec"]["phone"]), ("Driver", "Test phone"))
        self.assertIsNone(rows["swing_1302.rec"]["club"])
        self.assertIsNone(rows["swing_1301.rec"]["known"])
        res = phonesync.import_inbox(self.sync, inbox, ["swing_1301.rec", "swing_1302.rec", "../escape.rec",
                                                        str(inbox / "swing_1301.rec"), "a\x00.rec"], club="7 Iron")
        self.assertIn("error", res["../escape.rec"])
        self.assertIn("error", res["a\x00.rec"])
        s1, s2 = res["swing_1301.rec"], res["swing_1302.rec"]
        self.assertTrue(s1["new"] and s1["session"] == s2["session"])
        rows2 = read_rows(sl.RAW_DIR / s1["session"] / "swings.csv")
        self.assertEqual([x["club"] for x in rows2], ["Driver", "7 Iron"])
        self.assertIn("_Driver_", s1["session"])
        self.assertEqual(json.loads((sl.RAW_DIR / s1["session"] / "session.json").read_text())["port"], "Phone (AirDrop)")
        self.assertEqual(tree_hashes(inbox), before)                       # the originals are left as they are
        r2 = phonesync.scan_inbox(self.sync, inbox)
        self.assertTrue(all(x.get("known") for x in r2["swings"] if "error" not in x))
        dirs = self.raw_dirs()
        again = phonesync.import_inbox(self.sync, inbox, ["swing_1301.rec"])
        self.assertFalse(again["swing_1301.rec"]["new"])
        self.assertEqual(self.raw_dirs(), dirs)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@unittest.skipUnless(READY, "run `make -C firmware/swing_lab_v2/test test` first (board_sim + simulated records)")
class PhoneSyncServer(unittest.TestCase):
    """The phone link's routes (/api/phone/swings/*) with a fake phone client over HTTPS (trusting the test CA)."""

    @classmethod
    def setUpClass(cls):
        setup_project()
        cls.proj, cls.vault, cls.app = TMP / "srv_project", TMP / "srv_vault", TMP / "srv_app"
        (cls.proj / "data" / "raw").mkdir(parents=True)
        (cls.vault / "Sessions").mkdir(parents=True)
        shutil.copytree(PROJECT / "tools", cls.proj / "tools") if (PROJECT / "tools").is_dir() else None
        cls.port, ca, cls.pport = free_port(), free_port(), free_port()
        env = dict(os.environ, GPP_PROJECT=str(cls.proj), GPP_VAULT=str(cls.vault), SWINGLAB_APP_DIR=str(cls.app),
                   SWINGLAB_PHONE_PORTS=f"{ca},{cls.pport}")
        cls.srv = subprocess.Popen([sys.executable, str(HERE / "serve_test.py"), "--port", str(cls.port), "--no-browser"],
                                   env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for _ in range(150):
            try:
                cls.get("/api/version")
                break
            except OSError:
                time.sleep(0.1)
        else:
            cls.srv.terminate()
            raise RuntimeError("server didn't start:\n" + cls.srv.stdout.read()[-3000:])
        st = cls.post("/api/phone/start", {})
        assert st["ok"], st
        cls.code = st["code"]["code"]
        cls.recs = [r.read_bytes() for r in RECS]
        cls.token = None

    @classmethod
    def tearDownClass(cls):
        try:
            cls.post("/api/phone/stop", {})
        except Exception:
            pass
        cls.srv.terminate()
        cls.srv.wait(10)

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

    def ctx(self):
        return ssl.create_default_context(cafile=str(self.app / "certs" / "ca.crt"))

    def phone(self, path, body=None, raw=False, token="mine"):
        """(status, json) from the phone link, as the app's MacSync calls it (X-Phone-Token, no Origin)."""
        h = {"Content-Type": "application/octet-stream" if raw else "application/json"}
        tok = self.token if token == "mine" else token
        if tok:
            h["X-Phone-Token"] = tok
        data = None if body is None else (body if raw else json.dumps(body).encode())
        req = urllib.request.Request(f"https://127.0.0.1:{self.pport}{path}", data=data,
                                     method="GET" if body is None else "POST", headers=h)
        try:
            with urllib.request.urlopen(req, context=self.ctx(), timeout=60) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def upload(self, d, sha=None):
        return self.phone(f"/api/phone/swings/upload?sha256={sha or bl.record_hash(d)}", d, raw=True)

    def items(self, recs):
        return [{"sha256": bl.record_hash(d), "club": "7 Iron", "time_ms": None, "time_source": "club clock",
                 "status": None} for d in recs]

    def test_1_pair_and_refusals(self):
        c, r = self.phone("/api/phone/pair", {"code": self.code, "name": "Test phone app"}, token=None)
        self.assertEqual(c, 200, r)
        type(self).token = r["token"]
        self.assertEqual(self.upload(self.recs[0])[0], 200)
        # not paired: refused, nothing kept
        self.assertEqual(self.phone(f"/api/phone/swings/upload?sha256={bl.record_hash(self.recs[1])}", self.recs[1],
                                    raw=True, token=None)[0], 401)
        self.assertEqual(self.phone("/api/phone/swings/commit", {"swings": []}, token="not-a-token")[0], 401)
        # wrong hash, damaged record, not JSON
        self.assertEqual(self.upload(self.recs[1], sha="0" * 64)[0], 400)
        bad = bytearray(self.recs[1])
        bad[300] ^= 1
        self.assertEqual(self.upload(bytes(bad))[0], 422)                 # sound hash, bad CRC: never send again
        c, r = self.upload(rebuild_record(self.recs[1], swing_id=4242, summary=b"SWING_BEGIN\n\xff\xfe\nSWING_END\n"))
        self.assertEqual(c, 422, r)                                      # a report that isn't UTF-8
        spoof = rebuild_record(self.recs[1], swing_id=4243, summary="SWING_BEGIN\n# record board_swing_id=1 swing=1 "
                               f"sha256={'a' * 64}\nSWING_END\n")
        self.assertEqual(self.upload(spoof)[0], 422)                      # Swing Lab's own bookkeeping line
        for line in (" # record", "x # record"):                         # anywhere in a line
            spoof = rebuild_record(self.recs[1], swing_id=4244, summary=f"SWING_BEGIN\n{line} board_swing_id=1 swing=1 "
                                   f"sha256={'b' * 64}\nSWING_END\n")
            self.assertEqual(self.upload(spoof)[0], 422)
        self.assertEqual(self.phone("/api/phone/swings/commit", b"{nope", raw=True)[0], 400)

    def test_2_cut_off_upload_keeps_nothing(self):
        d = self.recs[1]
        raw = socket.create_connection(("127.0.0.1", self.pport), timeout=10)
        s = self.ctx().wrap_socket(raw, server_hostname="127.0.0.1")
        s.sendall((f"POST /api/phone/swings/upload?sha256={bl.record_hash(d)} HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                   f"X-Phone-Token: {self.token}\r\nContent-Length: {len(d)}\r\n\r\n").encode() + d[:len(d) // 2])
        s.close()                                            # the phone walks out of Wi-Fi range
        time.sleep(0.5)
        c, r = self.phone("/api/phone/swings/commit", {"swings": self.items([d])})
        self.assertEqual((c, r.get("missing")), (409, [bl.record_hash(d)]), r)
        self.assertEqual(list((self.app / "phone_inbox").glob(f"{bl.record_hash(d)}*")), [])

    def test_3_send_twice(self):
        since = self.get("/api/record/status")["next_event"]
        for d in self.recs:
            c, r = self.upload(d)
            self.assertEqual(c, 200, r)
        self.assertEqual(self.upload(self.recs[2])[1], {"have": True, "ok": True})
        c, r = self.phone("/api/phone/swings/commit", {"swings": self.items(self.recs), "offset_ms": 3, "rtt_ms": 9})
        self.assertEqual(c, 200, r)
        self.assertEqual(len(r["sessions"]), 1)
        name = r["sessions"][0]
        self.assertEqual(sorted(v["swing"] for v in r["swings"].values()), [1, 2, 3])
        raw = self.proj / "data" / "raw"
        self.assertEqual(json.loads((raw / name / "session.json").read_text())["port"], "Test phone app")
        before = tree_hashes(raw)
        c, r2 = self.phone("/api/phone/swings/commit", {"swings": self.items(self.recs)})
        self.assertEqual((c, r2["sessions"]), (200, []))
        self.assertEqual({k: (v["session"], v["swing"]) for k, v in r2["swings"].items()},
                         {k: (v["session"], v["swing"]) for k, v in r["swings"].items()})
        self.assertEqual(tree_hashes(raw), before)
        c, k = self.phone("/api/phone/swings/known", {"sha256": [bl.record_hash(d) for d in self.recs] + ["f" * 64]})
        self.assertEqual(c, 200)
        self.assertEqual(sum(1 for v in k["known"].values() if v and v["session"] == name), 3)
        self.assertIsNone(k["known"]["f" * 64])
        evs = self.get(f"/api/record/events?since={since}")["events"]
        self.assertTrue(any(e["kind"] == "phone_sync" and name in e.get("sessions", []) for e in evs), evs)
        self.assertIn(name, json.dumps(self.get("/api/sessions")))
        self.assertIn(f"## {name}", (self.vault / "Sessions" / sl.LOG_NOTE).read_text())

    def sheet(self, recs, rev=1, **swing):
        return {"kind": "swing_lab_phone_tests", "version": 1, "id": "20261230T093000", "started_ms": 1798641000000, "rev": rev,
                "phone": "iPhone", "tests": [{"id": "foam", "title": "Contact: foam balls", "planned": 20}],
                "swings": [dict({"sha256": bl.record_hash(d), "test": "foam", "kind": "middle", "n": i + 1, "counts": True,
                                 "read": {}, "club": {"hit": True, "speed_mph": 60.5}, "made_ms": 1798641060000}, **swing)
                           for i, d in enumerate(recs)]}

    def test_5_test_sheet(self):
        """The app's test day: kept whole, found by the recordings' hashes, sent again safely."""
        self.assertEqual(self.phone("/api/phone/tests", self.sheet(self.recs), token=None)[0], 401)
        days = self.proj / "data" / "lab_tests"
        for bad in ({"kind": "x"}, dict(self.sheet(self.recs), id="../../evil"), dict(self.sheet(self.recs), version=2),
                    self.sheet([self.recs[0]] * 2), self.sheet(self.recs, test="../x"), {**self.sheet([]), "swings": [7]}):
            self.assertEqual(self.phone("/api/phone/tests", bad)[0], 400, bad)
        self.assertFalse(days.exists())
        raw = tree_hashes(self.proj / "data" / "raw")
        other = rebuild_record(self.recs[0], swing_id=777)
        sheet = self.sheet([*self.recs, other], read={"toe": 4.0, "high": float(-3), "mph": 9999}, note="=cmd|x\nwind")
        sheet["setup"] = {"line": {"phone_ft": 15, "lens_ft": 900, "x": 1, "net_in": 96}, "../x": {"phone_ft": 15}, "tee": 7}
        c, r = self.phone("/api/phone/tests", sheet)
        self.assertEqual((c, r["placed"], r["missing"]), (200, 3, 1), r)
        self.assertEqual(json.loads((days / "20261230T093000.json").read_text())["setup"], {"line": {"phone_ft": 15, "net_in": 96}})
        rows = read_rows(days / "20261230T093000.csv")
        self.assertEqual(len(rows), 4)
        self.assertEqual((rows[0]["test"], rows[0]["print_toe_mm"], rows[0]["rapsodo_mph"], rows[0]["club_mph"]),
                         ("Contact: foam balls", "4.0", "", "60.5"))
        self.assertTrue(rows[0]["session"] and rows[0]["swing"])
        self.assertEqual(rows[3]["session"], "")
        self.assertEqual(rows[0]["note"], "'=cmd x wind")             # never a formula in a spreadsheet
        # the missing swing arrives with its test's name, and the sheet comes again
        self.assertEqual(self.upload(other)[0], 200)
        c, k = self.phone("/api/phone/swings/commit", {"swings": self.items([other]), "test": "Contact: foam balls|\n"})
        self.assertEqual(c, 200, k)
        notes = json.loads((self.proj / "data" / "raw" / k["sessions"][0] / "session.json").read_text())["notes"]
        self.assertEqual(notes, "Contact: foam balls, from the phone app (Test phone app)")
        c, r = self.phone("/api/phone/tests", dict(sheet, rev=5))
        self.assertEqual((c, r["placed"], r["missing"]), (200, 4, 0), r)
        # an older copy that comes in late changes nothing
        c, r = self.phone("/api/phone/tests", self.sheet(self.recs[:1], rev=2))
        self.assertEqual((c, r["placed"], r["rev"]), (200, 4, 5))
        day = self.get("/api/lab_tests")["days"][0]
        self.assertEqual((day["rev"], len(day["swings"])), (5, 4))
        self.assertTrue(all(s["place"] for s in day["swings"]))
        now = tree_hashes(self.proj / "data" / "raw")
        self.assertEqual({k: v for k, v in now.items() if k in raw}, raw)   # sessions are never touched by a sheet
        # the marker prints are on the contact map; one corrected here stays, one the phone takes back goes
        def marks():
            return {(m["session"], m["swing"]): m["toe_mm"] for m in read_rows(self.proj / "data" / "strike_marks.csv")}
        put = marks()
        self.assertTrue(put and set(put.values()) == {"4.0"}, put)
        session, swing = next(iter(put))
        self.assertTrue(self.post("/api/strike/mark", {"session": session, "swing": swing, "toe": 9, "high": 1})["ok"])
        self.assertEqual(self.phone("/api/phone/tests", dict(sheet, rev=6))[0], 200)
        self.assertEqual(marks()[session, swing], "9.0")
        self.assertEqual(self.phone("/api/phone/tests", self.sheet([*self.recs, other], rev=7))[0], 200)
        self.assertEqual(marks(), {(session, swing): "9.0"})
        # a damaged file: the copy before it
        (days / "20261230T093000.json").write_text("{")
        self.assertEqual(self.get("/api/lab_tests")["days"][0]["id"], "20261230T093000")

    def test_6_tee_heights(self):
        """The player's tee heights: from the phone by recording, changed on the Mac, never in data/raw/."""
        self.assertEqual(self.phone("/api/phone/tees", {"tees": {}}, token=None)[0], 401)
        rec = rebuild_record(self.recs[0], swing_id=881)
        self.assertEqual(self.upload(rec)[0], 200)
        c, k = self.phone("/api/phone/swings/commit", {"swings": self.items([rec])})
        at = k["swings"][bl.record_hash(rec)]
        raw, sha = tree_hashes(self.proj / "data" / "raw"), bl.record_hash(rec)
        tee = lambda: next(s["tee_in"] for s in self.get(f"/api/session/{at['session']}")["swings"] if s["swing"] == at["swing"])
        self.assertIsNone(tee())
        for bad in ({}, {"tees": [1]}, {"tees": {sha: 9}}, {"tees": {sha: True}}, {"tees": {sha: "x"}}):
            self.assertEqual(self.phone("/api/phone/tees", bad)[0], 400, bad)
        c, r = self.phone("/api/phone/tees", {"tees": {sha: 1.4, "f" * 64: 2}})
        self.assertEqual((c, r["saved"], tee()), (200, [sha], 1.4))
        self.assertEqual(self.get(f"/api/v2orient/{at['session']}/{at['swing']}")["tee_in"], 1.4)
        mine = {"session": at["session"], "swing": at["swing"]}
        self.assertFalse(self.post("/api/tee", {"tee_in": 1, "swings": [mine, dict(mine, swing=99)]})["ok"])
        self.assertFalse(self.post("/api/tee", {"tee_in": -1, "swings": [mine]})["ok"])
        self.assertEqual(tee(), 1.4)
        self.assertTrue(self.post("/api/tee", {"tee_in": 0, "swings": [mine]})["ok"])
        self.assertEqual(tee(), 0)
        self.assertEqual(self.phone("/api/phone/tees", {"tees": {sha: None}})[0], 200)
        self.assertIsNone(tee())
        self.assertEqual(tree_hashes(self.proj / "data" / "raw"), raw)

    def test_6b_paths_from_the_videos(self):
        self.assertEqual(self.phone("/api/phone/paths", {"sha256": []}, token=None)[0], 401)
        rec = rebuild_record(self.recs[0], swing_id=882)
        self.assertEqual(self.upload(rec)[0], 200)
        self.phone("/api/phone/swings/commit", {"swings": self.items([rec])})
        sha = bl.record_hash(rec)
        self.assertEqual(self.phone("/api/phone/paths", {"sha256": [sha, "f" * 64]}), (200, {"ok": True, "paths": {sha: {"state": "none"}}}))
        self.assertEqual(self.phone("/api/phone/paths", {"sha256": sha})[0], 400)

    def test_7_tee_of_recorded_swings(self):
        """What the Mac records gets the height set when the swing was made; nothing that goes wrong there stops the recording."""
        code = """if 1:
            import time, json
            from swinglab import tee, settings
            from swinglab.recorder import RECORDER
            now = lambda: time.time() * 1000
            old = now() - 5000
            assert settings.save_ui_settings({"ui": {"tee_in": 1.5}})["ok"]
            assert not settings.save_ui_settings({"ui": {"tee_in": 9}})["ok"]
            time.sleep(.01); between = now(); time.sleep(.01)
            settings.save_ui_settings({"ui": {"tee_in": 0}})
            time.sleep(.01)
            for n, ms in enumerate((old, between, now(), None), 1):
                RECORDER.emit("swing", "", session="s", swing=n, **({} if ms is None else {"impact_wall_ms": ms}))
            got = [tee.tee_of("s", n) for n in (1, 2, 3, 4)]
            text = tee.TEES.read_text()
            tee.TEES.write_text("\\ufeff" + text, encoding="utf-8")          # saved by a spreadsheet program
            got.append(tee.tee_of("s", 2)); tee.set_tees({("s", 9): 2}); got.append(tee.tee_of("s", 2))
            tee.TEES.write_text("nothing,here\\n1,2\\n")
            RECORDER.emit("swing", "", session="s", swing=5, impact_wall_ms=now())
            print(json.dumps([got, tee.TEES.read_text(), RECORDER.events[-1]["kind"]]))"""
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([sys.executable, "-c", code], cwd=REPO / "web", capture_output=True, text=True,
                               env=dict(os.environ, GPP_PROJECT=tmp, GPP_VAULT=tmp, SWINGLAB_APP_DIR=tmp + "/app",
                                        PYTHONPATH=str(REPO / "tools")))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout.splitlines()[-1]), [[None, 1.5, 0, None, 1.5, 1.5], "nothing,here\n1,2\n", "swing"])

    def test_4_full_app_routes_still_refused(self):
        self.assertEqual(self.phone("/api/sessions")[0], 403)       # Phone access is off: only /api/phone/*


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
