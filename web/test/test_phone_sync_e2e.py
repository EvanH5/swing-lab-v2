#!/usr/bin/env python3
"""Phone -> Mac swing sync end to end, without a phone:
board_sim -> the app's ClubLink + MacSync (Dart, app/swing_lab_app/test/mac_sync_e2e_test.dart, run by flutter
test) -> Swing Lab's phone link (this script starts the real server on a throwaway project, opens the phone
link, makes a pairing code) -> data/raw/<session>/. Then the same swings go through logger/ble_logger.py's
sync_board from a fresh board_sim (as Swing Lab records over Bluetooth), and the two sessions are compared:
byte-identical swing_NN.csv / raw_NN.csv, the same swings.csv rows (time and notes apart: the two board_sims
ran at different moments), the same session.json apart from name / times / source / port / notes, the same
Session log table rows, and both in the test log. Sending twice adds nothing (checked on the Dart side).

    make -C firmware/swing_lab_v2/test test     (board_sim + simulated records)
    python3 web/test/test_phone_sync_e2e.py [-v]      (needs Flutter in ~/development/flutter)
Never touches the real data/raw/.
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_phone_sync as tps  # noqa: E402  (sets GPP_PROJECT to its own temp project: the reference goes there)

bl, sl = tps.bl, tps.sl
APP = tps.REPO / "app" / "swing_lab_app"
FLUTTER = shutil.which("flutter") or str(Path.home() / "development" / "flutter" / "bin" / "flutter")


@unittest.skipUnless(tps.READY and Path(FLUTTER).exists(), "needs board_sim (make -C firmware/swing_lab_v2/test test) and Flutter")
class PhoneSyncEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tps.setup_project()
        cls.tmp = Path(tempfile.mkdtemp(prefix="gpp_phone_e2e_"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.proj, cls.vault, cls.app = cls.tmp / "project", cls.tmp / "vault", cls.tmp / "app"
        (cls.proj / "data" / "raw").mkdir(parents=True)
        (cls.vault / "Sessions").mkdir(parents=True)
        if (tps.PROJECT / "tools").is_dir():
            shutil.copytree(tps.PROJECT / "tools", cls.proj / "tools")
        cls.port, ca, cls.pport = tps.free_port(), tps.free_port(), tps.free_port()
        env = dict(os.environ, GPP_PROJECT=str(cls.proj), GPP_VAULT=str(cls.vault), SWINGLAB_APP_DIR=str(cls.app),
                   SWINGLAB_PHONE_PORTS=f"{ca},{cls.pport}")
        cls.srv = subprocess.Popen([sys.executable, str(HERE / "serve_test.py"), "--port", str(cls.port), "--no-browser"],
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.addClassCleanup(cls.srv.wait, 10)
        cls.addClassCleanup(cls.srv.terminate)
        for _ in range(150):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/api/version", timeout=5).read()
                break
            except OSError:
                time.sleep(0.1)
        req = urllib.request.Request(f"http://127.0.0.1:{cls.port}/api/phone/start", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        st = json.loads(urllib.request.urlopen(req, timeout=30).read())
        assert st["ok"], st
        cls.code = st["code"]["code"]

    def test_phone_path_matches_mac_bluetooth(self):
        out = self.tmp / "e2e_out.json"
        env = dict(os.environ, SWINGLAB_E2E_URL=f"https://127.0.0.1:{self.pport}/", SWINGLAB_E2E_CODE=self.code,
                   SWINGLAB_E2E_CA=str(self.app / "certs" / "ca.crt"), SWINGLAB_E2E_OUT=str(out))
        r = subprocess.run([FLUTTER, "test", "test/mac_sync_e2e_test.dart"], cwd=APP, env=env,
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-4000:])
        self.assertTrue(out.exists(), "the Dart test was skipped?\n" + r.stdout[-2000:])
        got = json.loads(out.read_text())
        name = got["session"]
        phone_dir = self.proj / "data" / "raw" / name
        self.assertEqual(sorted(p.name for p in (self.proj / "data" / "raw").iterdir()), [name])   # sent twice: one session

        # the reference: the same swings through ble_logger.sync_board (Swing Lab's Bluetooth recording)
        ref_name, ref_recs, _ = tps.fetch_from_sim()
        ref_dir = tps.TMP / "reference"
        phone_recs = [base64.b64decode(s["rec_b64"]) for s in got["swings"]]
        self.assertEqual([bl.record_hash(d) for d in phone_recs], [bl.record_hash(d) for d in ref_recs],
                         "the phone fetched other bytes than the Mac's Bluetooth logger")
        files = sorted(p.name for p in ref_dir.iterdir())
        self.assertEqual(files, sorted(p.name for p in phone_dir.iterdir()))
        for f in files:
            if f.startswith(tps.IDENTICAL):
                self.assertEqual((ref_dir / f).read_bytes(), (phone_dir / f).read_bytes(), f)
        ra, rb = tps.read_rows(ref_dir / "swings.csv"), tps.read_rows(phone_dir / "swings.csv")
        self.assertEqual(len(ra), 3)
        self.assertEqual(len(rb), 3)
        for x, y in zip(ra, rb):
            self.assertEqual({k: v for k, v in x.items() if k not in tps.NOT_COMPARED},
                             {k: v for k, v in y.items() if k not in tps.NOT_COMPARED})
        ja, jb = (json.loads((d / "session.json").read_text()) for d in (ref_dir, phone_dir))
        self.assertEqual({k: v for k, v in ja.items() if k not in tps.JSON_DIFFER},
                         {k: v for k, v in jb.items() if k not in tps.JSON_DIFFER})
        self.assertEqual((jb["source"], jb["port"]), ("phone", "E2E phone app"))
        rows = lambda log, n: [l for l in log.split(f"## {n}\n", 1)[1].split("\n---\n", 1)[0].splitlines()
                               if l.startswith("> | ") and l[4:5].isdigit()]
        self.assertEqual(rows((tps.VAULT / "Sessions" / sl.LOG_NOTE).read_text(), ref_name),
                         rows((self.vault / "Sessions" / sl.LOG_NOTE).read_text(), name))
        self.assertIn(f"data/raw/{name}/", (self.proj / "docs" / "test-log.md").read_text())
        log = (phone_dir / "serial.log").read_text()
        self.assertIn("# phone sync: E2E phone app, clock offset", log)
        self.assertEqual(log.count(" # record board_swing_id="), 3)
        self.assertEqual([(r["session"], r["swing"], r["tee_in"]) for r in tps.read_rows(self.proj / "data" / "tee_heights.csv")],
                         [(name, "1", "1.4"), (name, "2", "0")])
        table, = (self.proj / "data" / "lab_tests").glob("*.csv")      # the Lab's test sheet, beside the swings it names
        tests = tps.read_rows(table)
        self.assertEqual([(r["test"], r["session"], r["swing"]) for r in tests], [("Club speed", name, str(i)) for i in (1, 2, 3)])
        self.assertEqual([r["rapsodo_mph"] for r in tests], ["61.5", "", ""])


def tearDownModule():
    shutil.rmtree(tps.TMP, ignore_errors=True)     # test_phone_sync's temp project (made when it was imported)


if __name__ == "__main__":
    unittest.main()
