#!/usr/bin/env python3
"""How much the sensor's place in the v2.2 head matters: simulated swings with the card off its CAD
place, analysed by the board's code (v2_cli) with the CAD lever arm and club axes.

    python3 analysis/v22_pose_sweep.py [--cli <v2_cli>] [--jobs 4]

Needs the host build (make -C firmware/swing_lab_v2/test) and hardware/cad/v2.2 mockup/sensor_pose_v2.2.json.
Simulated, noise-free swings (--ideal), so the numbers are the geometry's effect only, NOT the club's
accuracy: that needs the reference sessions. A "noisy" row gives the sensor noise's size next to it.
Every case runs on the same 4 swings (normal, fast, face 3 deg open, face 3 deg closed and slow).
Writes data/processed/v22_pose/: sweep.csv (every swing), summary.csv and summary.md (per case).
Stdlib only.
"""
import argparse, csv, json, os, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
CODE = Path(os.environ.get("GPP_CODE", Path.home() / "Developer" / "Golf-Passion-Project"))
SIM = CODE / "firmware" / "swing_lab_v2" / "test" / "sim" / "swing_sim.py"
POSE = PROJECT / "hardware" / "cad" / "v2.2 mockup" / "sensor_pose_v2.2.json"
OUT = PROJECT / "data" / "processed" / "v22_pose"

SWINGS = {"normal": [], "fast": ["--down-ms", "380", "--arm-power", "3.5"], "open": ["--face-impact", "-3"],
          "closed_slow": ["--face-impact", "3", "--down-ms", "520", "--ratio", "2.8"]}
# case: (sim args = how the real card differs from the CAD, lever arm the board is given: cad / zero)
shift = lambda u, v, w: [f"--pose-shift-mm={u},{v},{w}"]
CASES = {"CAD pose": ([], "cad"), "lever arm 0 (not set)": ([], "zero")}
for lab, k, vals in (("recess play, toe/heel", 0, (0.25, -0.25)), ("recess play, up/down the face", 1, (0.25, -0.25)),
                     ("pad squeeze / card not seated, in/out", 2, (0.25, -0.25)),
                     ("chip place on the card, toe/heel", 0, (0.4, -0.4)), ("chip place on the card, up/down", 1, (0.4, -0.4))):
    for x in vals:
        d = [0, 0, 0]; d[k] = x
        CASES[f"{lab} {x:+g} mm"] = (shift(*d), "cad")
for ax, what in (("x", "X (down the face)"), ("y", "Y (heel-toe line)"), ("z", "Z (turned in the recess)")):
    for x in (2, -2):
        CASES[f"tilt {x:+d} deg about {what}"] = ([f"--mount-tilt-{ax}={x}"], "cad")
CASES["all at once"] = (shift(0.65, 0.65, 0.25) + ["--mount-tilt-x=2", "--mount-tilt-y=2", "--mount-tilt-z=2"], "cad")
METRICS = ["speed_pct", "face", "dyn_loft", "path", "attack", "addr_loft", "addr_lie"]
GOALS = {"speed_pct": (2, 5), "face": (1, 2), "dyn_loft": (1, 2), "path": (1, 2), "attack": (1, 2), "addr_loft": (1, 1.5), "addr_lie": (1, 1.5)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cli", default=str(SIM.parents[1] / "build" / "v2_cli"))
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    r = ",".join(f"{x:.4f}" for x in json.load(open(POSE))["in_sensor_axes"]["sensor_to_face_m"])   # as the settings round it
    rows = []
    with tempfile.TemporaryDirectory(prefix="v22_pose_") as td:
        td = Path(td)

        def sim(name, args, mode="v2"):
            subprocess.run([sys.executable, str(SIM), "--head", "v2.2", "--name", name, "--mode", mode, "--out", str(td), *args],
                           check=True, capture_output=True, text=True)
            return json.load(open(td / f"{name}_truth.json"))

        def cli(name, lever, cal, bias):
            extra = ["--cal", str(td / f"{cal}.csv")] if cal else []
            return json.loads(subprocess.run([a.cli, "--head", "v2.2", *extra, "--sensor-to-face", r if lever == "cad" else "0,0,0",
                                              "--xl-offset", ",".join(map(str, bias)), str(td / f"{name}.csv")],
                                             check=True, capture_output=True, text=True).stdout)

        mounts = {}                                   # the same card position: one set of sims
        for args, _ in CASES.values():
            mounts.setdefault(tuple(args), f"m{len(mounts)}")
        jobs = [(f"{m}_{s}", ["--ideal", *args, *sw], "v2") for args, m in mounts.items() for s, sw in SWINGS.items()]
        jobs += [(f"{m}_cal", ["--ideal", *args], "v2cal") for args, m in mounts.items()]
        jobs += [(f"noisy{i}_{s}", ["--ball", "--seed", str(100 * i + k), *sw], "v2") for i in (1, 2, 3) for k, (s, sw) in enumerate(SWINGS.items())]
        with ThreadPoolExecutor(a.jobs) as ex:
            truth = dict(zip((j[0] for j in jobs), ex.map(lambda j: sim(*j), jobs)))
        todo = [(case, axes, s, f"{mounts[tuple(args)]}_{s}", lever, f"{mounts[tuple(args)]}_cal" if axes == "cal" else None)
                for case, (args, lever) in CASES.items() for axes in ("cad", "cal") for s in SWINGS]
        todo += [("sensor noise, ball strike (CAD pose)", "cad", f"{s}_{i}", f"noisy{i}_{s}", "cad", None) for i in (1, 2, 3) for s in SWINGS]
        for case, axes, s, name, lever, cal in todo:
            tr, d = truth[name], cli(name, lever, cal, truth[name]["sensor_bias"]["a"])
            if not d.get("ok") or not d.get("aligned"):
                sys.exit(f"{case} / {axes} / {s}: {d.get('why') or 'not aligned'}")
            im, ad = tr["impact"], tr["address"]
            e = {"speed_pct": 100 * (d["speed_c_impact"] / tr["speed"]["at_impact_mps"] - 1), "face": d["face_deg"] - im["face_angle_deg"],
                 "dyn_loft": d["dyn_loft_deg"] - im["dynamic_loft_deg"], "path": d["path_deg"] - im["path_deg"],
                 "attack": d["attack_deg"] - im["attack_deg"], "addr_loft": d["address_loft_deg"] - ad["loft_deg"],
                 "addr_lie": d["address_lie_deg"] - ad["lie_deg"]}
            rows.append({"case": case, "axes": axes, "swing": s, "speed_true_mps": tr["speed"]["at_impact_mps"],
                         "cad_angle_deg": d["align_cad_deg"] if axes == "cal" else "", **{k: round(v, 4) for k, v in e.items()}})
    base = {(x["axes"], x["swing"]): x for x in rows if x["case"] == "CAD pose"}
    OUT.mkdir(parents=True, exist_ok=True)
    summ = []
    for case, axes in dict.fromkeys((x["case"], x["axes"]) for x in rows):
        g = [x for x in rows if (x["case"], x["axes"]) == (case, axes)]
        o = {"case": case, "axes": axes, "n": len(g)}
        for k in METRICS:
            o[f"{k}_mae"] = round(sum(abs(x[k]) for x in g) / len(g), 3)
            o[f"{k}_mean"] = round(sum(x[k] for x in g) / len(g), 3)
            o[f"{k}_max"] = round(max((x[k] for x in g), key=abs), 3)
            if not case.startswith("sensor noise"):   # what this case adds to the CAD pose, swing by swing
                o[f"{k}_change_max"] = round(max((x[k] - base[(axes, x["swing"])][k] for x in g), key=abs), 3)
        summ.append(o)
    for fn, rs in (("sweep.csv", rows), ("summary.csv", summ)):
        with open(OUT / fn, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rs[0])); w.writeheader(); w.writerows(rs)
    md = ["# Sensor pose sweep, v2.2 head (simulated)", "",
          "Largest change over 4 noise-free simulated swings against the same swing with the card at its CAD place "
          "(first row: error against the simulator's truth). Axes: cad = no alignment calibration, the CAD stands in; "
          "cal = aligned by a calibration recording with the same mount.", "",
          "| Case | Axes | Speed % | Face ° | Dyn. loft ° | Path ° | Attack ° | Address loft ° | Address lie ° |", "|---|---|---|---|---|---|---|---|---|"]
    for o in summ:
        key = "max" if o["case"] == "CAD pose" or o["case"].startswith("sensor noise") else "change_max"
        md.append(f"| {o['case']} | {o['axes']} | " + " | ".join(f"{o[f'{k}_{key}']:+.2f}" for k in METRICS) + " |")
    md.append("| **Goal, average / every swing** | | " + " | ".join(f"±{GOALS[k][0]:g} / ±{GOALS[k][1]:g}" for k in METRICS) + " |")
    (OUT / "summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
