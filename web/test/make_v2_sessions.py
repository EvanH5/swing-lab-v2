#!/usr/bin/env python3
"""Simulated v2 sessions for testing the Swing Lab, in a throwaway project folder.

    python3 web/test/make_v2_sessions.py <tmp project> [--v1-session 2026-11-08_ApproachWedge_01]

Each swing goes the board's way: test/sim/swing_sim.py (v2 swing + its alignment
calibration recording) -> v2_cli --report --capture (the board's 3.5 s ring, analysis and
USB report) -> logger/session_logger.py --replay (GPP_PROJECT = the tmp folder). Makes:
  - <today>_7iron_NN     6 swings: tempo 2.7-3.5, ball and air, face open/closed
  - <today>_7iron_NN     4 swings with the sensor tilted 5 deg in the head
  - a mixed day: a COPY of a real v1 session (read-only source) plus a v2 session whose
    copy is re-dated to that day (session.json start, swings.csv times, folder name)
Writes <tmp>/v2_sessions.json (what was made, with each swing's truth file).
Never touches the real data/raw/. Stdlib only.
"""
import argparse
import csv
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FW_TEST = REPO / "firmware" / "swing_lab_v2" / "test"
SIM = FW_TEST / "sim" / "swing_sim.py"
V2CLI = FW_TEST / "build" / "v2_cli"
LOGGER = REPO / "logger" / "session_logger.py"
sys.path.insert(0, str(REPO / "logger"))

SESSIONS = {
    "main": [
        ("a", ["--ratio", "3.0", "--ball", "--seed", "11"]),
        ("b", ["--ratio", "3.4", "--down-ms", "470", "--seed", "12"]),
        ("c", ["--ratio", "2.7", "--ball", "--face-impact", "-3", "--seed", "13"]),
        ("d", ["--ratio", "3.2", "--down-ms", "400", "--ball", "--face-impact", "2", "--seed", "14"]),
        ("e", ["--ratio", "3.5", "--seed", "15"]),
        ("f", ["--ratio", "3.1", "--ball", "--loft", "46", "--seed", "16"]),
    ],
    "tilted": [
        ("g", ["--ratio", "3.0", "--ball", "--mount-tilt-x", "5", "--mount-tilt-y", "-3", "--seed", "21"]),
        ("h", ["--ratio", "3.3", "--mount-tilt-x", "5", "--mount-tilt-y", "-3", "--seed", "22"]),
        ("i", ["--ratio", "2.9", "--ball", "--mount-tilt-x", "5", "--mount-tilt-y", "-3", "--seed", "23"]),
        ("j", ["--ratio", "3.2", "--ball", "--mount-tilt-x", "5", "--mount-tilt-y", "-3", "--seed", "24"]),
    ],
    "mixed": [
        ("k", ["--ratio", "3.1", "--ball", "--seed", "31"]),
        ("l", ["--ratio", "2.8", "--ball", "--seed", "32"]),
    ],
}
TILT = ("--mount-tilt-x", "--mount-tilt-y")


def sim(out, name, args):
    # the calibration recording is the same sensor in the same club: same seed (= sensor
    # bias and noise), mounting tilt, loft and lie
    keep = TILT + ("--seed", "--loft", "--lie")
    tilt = [a for i, a in enumerate(args) if a in keep or (i and args[i - 1] in keep)]
    subprocess.run([sys.executable, str(SIM), "--name", name, "--out", str(out), *args], check=True, capture_output=True)
    subprocess.run([sys.executable, str(SIM), "--name", name + "_cal", "--mode", "v2cal", "--out", str(out), *tilt],
                   check=True, capture_output=True)
    tr = json.load(open(out / f"{name}_truth.json"))
    xoff = ",".join(str(x) for x in tr["sensor_bias"]["a"])
    r = subprocess.run([str(V2CLI), "--report", "--capture", "--cal", str(out / f"{name}_cal.csv"), "--xl-offset", xoff,
                        str(out / f"{name}.csv")], check=True, capture_output=True, text=True)
    return r.stdout


def replay(project, report, club):
    before = set((project / "data" / "raw").iterdir())
    env = dict(os.environ, GPP_PROJECT=str(project), GPP_VAULT=str(project / "vault"))
    subprocess.run([sys.executable, str(LOGGER), "--replay", str(report), "--club", club, "--no-vault", "--no-test-log"],
                   check=True, capture_output=True, text=True, env=env)
    new = sorted(set((project / "data" / "raw").iterdir()) - before)
    return new[0]


def redate(sess, day):
    """Moves a session copy (folder name, session.json start, swing times) to another day."""
    js = json.loads((sess / "session.json").read_text())
    new_name = day + sess.name[10:].replace("_7iron_", "_7ironv2_")
    old_day = js["start"][:10]
    js["start"] = day + js["start"][10:]
    js["end"] = (day + js["end"][10:]) if js.get("end") else None
    js["name"] = new_name
    (sess / "session.json").write_text(json.dumps(js, indent=2))
    rows = list(csv.DictReader(open(sess / "swings.csv", newline="")))
    for r in rows:
        if r.get("time", "").startswith(old_day):
            r["time"] = day + "T23" + r["time"][13:]      # late in the day, after the v1 swings
    with open(sess / "swings.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    dest = sess.with_name(new_name)
    sess.rename(dest)
    return dest


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", type=Path)
    ap.add_argument("--v1-session", default="2026-11-08_ApproachWedge_01", help="real v1 session to copy for the mixed day")
    a = ap.parse_args()
    from project_paths import PROJECT as REAL
    proj = a.project.resolve()
    if proj == REAL.resolve() or str(proj).startswith(str((REAL / "data").resolve())):
        sys.exit("refusing: that's the real project folder")
    (proj / "data" / "raw").mkdir(parents=True, exist_ok=True)
    (proj / "data" / "video").mkdir(parents=True, exist_ok=True)
    (proj / "vault").mkdir(exist_ok=True)
    for sub in ("tools", "analysis"):                # the server imports local scripts from here
        if not (proj / sub).exists():
            (proj / sub).symlink_to(REAL / sub)
    subprocess.run(["make", "-s", "-C", str(FW_TEST), "all"], check=True)
    simdir = proj / "sim"
    simdir.mkdir(exist_ok=True)
    made = {"sessions": {}, "v1_copy": None}
    for key, swings in SESSIONS.items():
        rep = simdir / f"report_{key}.txt"
        with open(rep, "w") as f:
            for tag, args in swings:
                f.write(sim(simdir, f"web_{tag}", args))
        sess = replay(proj, rep, "7iron")
        made["sessions"][key] = {"dir": sess.name, "truth": [str(simdir / f"web_{t}_truth.json") for t, _ in swings]}
    src = REAL / "data" / "raw" / a.v1_session
    if src.is_dir():
        dst = proj / "data" / "raw" / src.name
        if not dst.exists():
            shutil.copytree(src, dst)                 # copy; the source is only read
        made["v1_copy"] = src.name
        mixed = proj / "data" / "raw" / made["sessions"]["mixed"]["dir"]
        made["sessions"]["mixed"]["dir"] = redate(mixed, src.name[:10]).name
    (proj / "v2_sessions.json").write_text(json.dumps(made, indent=1))
    print(json.dumps(made, indent=1))


if __name__ == "__main__":
    main()
