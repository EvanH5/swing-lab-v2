#!/usr/bin/env python3
"""How far off the club's numbers can be expected to be: many random, realistic simulated swings, analysed
by the board's own code (v2_cli) and compared with the simulator's truth.

    python3 analysis/v2_monte_carlo.py [--builds 40] [--swings 10] [--head v2.2] [--jobs 5]

Each "build" is one club: its own sensor errors, a card a little off its CAD place, and its own alignment
calibration on a table that isn't quite level. It then makes --swings random swings (speed, tempo, plane, shaft
bend, sway, face, strike). The same swings are run again with only some of the errors on, to show where they come from.

SIMULATED: this says what the method can reach if the model of the swing is right. It is NOT the club's measured
accuracy; that needs the reference sessions (analysis/score_v2.py). The assumed spreads are in draw_build() and
draw_swing() here and SENSOR_ERRORS in firmware/swing_lab_v2/test/sim/swing_sim.py.
Needs the host build (make -C firmware/swing_lab_v2/test). Writes data/processed/v2_monte_carlo/: swings.csv (every swing),
summary.json and summary.md. Stdlib only.

--publish then writes the ranges the website and the app show next to each number (the 95 % column), from the
last summary.json: web/static/core/ranges.js and app/swing_lab_app/lib/logic/ranges.dart. Run it after a new full run.
"""
import argparse, csv, json, math, os, random, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROJECT = Path(os.environ.get("GPP_PROJECT") or Path(__file__).resolve().parents[1])
CODE = Path(os.environ.get("GPP_CODE", Path.home() / "Developer" / "Golf-Passion-Project"))
SIM = CODE / "firmware" / "swing_lab_v2" / "test" / "sim" / "swing_sim.py"
CLI = SIM.parents[1] / "build" / "v2_cli"
OUT = PROJECT / "data" / "processed" / "v2_monte_carlo"

# goal (average, every swing), unit; from the vault's Measurable performance goals
METRICS = {"speed": (2, 5, "%"), "tempo": (4, 8, "%"), "back": (10, 25, "ms"), "down": (10, 25, "ms"), "face": (1, 2, "°"),
           "dyn_loft": (1, 2, "°"), "path": (1, 2, "°"), "attack": (1, 2, "°"), "lean": (1, 2, "°"),
           "dyn_lie": (1, 2, "°"), "addr_loft": (1, 1.5, "°"), "addr_lie": (1, 1.5, "°")}
NAMES = {"speed": "Club head speed", "tempo": "Tempo ratio", "back": "Backswing time", "down": "Downswing time", "face": "Face angle at impact",
         "dyn_loft": "Loft at impact", "path": "Swing path", "attack": "Attack angle", "lean": "Shaft lean at impact", "dyn_lie": "Lie at impact",
         "addr_loft": "Loft at address", "addr_lie": "Lie at address"}
VARIANTS = {"all": "everything", "motion": "only the swing's own complexity", "sensor": "only the sensor's errors", "mount": "only the card's place and the calibration",
            "cad": "everything, and no alignment calibration"}
# metric here -> the website's and the app's name for it
SHOWN = {"speed": "speed", "tempo": "tempo", "back": "backswing", "down": "downswing", "face": "face", "dyn_loft": "dyn_loft", "dyn_lie": "dyn_lie",
         "lean": "shaft_lean", "path": "path", "attack": "attack", "addr_loft": "loft", "addr_lie": "lie"}


def clip(x, lo, hi): return max(lo, min(hi, x))


def draw_build(r):
    g = r.gauss
    return {"mount": {"mount-tilt-x": g(0, 1), "mount-tilt-y": g(0, 1), "mount-tilt-z": g(0, 1),
                      "pose-shift-mm": ",".join(f"{g(0, .2):.3f}" for _ in range(3))},
            "level": ",".join(f"{g(0, .3):.3f}" for _ in range(2)), "seed-sensor": r.randrange(10**6)}


def draw_swing(r):
    g, u = r.gauss, r.uniform
    # the shape of the user's own v1 swings (34 recorded wedge swings, Nov 2026: down 385-525 ms, ratio 2.1-3.3, peak
    # 1340-1940 dps, and the rate at 15/30/50/70/85 % of the downswing 6/13/23/45/75 % of the peak), a little faster for a 7-iron
    base = {"down-ms": clip(g(425, 45), 320, 530), "ratio": clip(g(2.75, .32), 2.1, 3.6), "address-ms": u(900, 1800),
            "arm-top": clip(g(102, 7), 85, 118), "hinge-top": clip(g(92, 8), 75, 110), "roll-top": clip(g(-90, 12), -115, -65),
            "arm-power": u(1.7, 2.3), "release-power": u(3.3, 4.6), "roll-release": u(2.6, 4.5), "face-impact": clip(g(0, 3), -8, 8)}
    motion = {"plane-top-deg": g(1, 4), "plane-impact-deg": g(1, 1), "sway-mm": g(20, 20), "lift-mm": g(20, 12), "lag-deg": abs(g(1.5, .8)),
              "lead-deg": g(2, 1), "droop-deg": g(1, .5), "tremor-deg": u(.03, .15)}
    ball = {"shock-g": u(800, 2500), "ring-g": u(10, 60), "ring-dps": u(100, 500), "twist-dps": g(0, 500)} if r.random() < .75 else None
    return base, motion, ball, r.randrange(10**6)


def args(d): return [f"--{k}={v if isinstance(v, str) else round(v, 4)}" for k, v in d.items()]


def errors(t, d):
    im, ad = t["impact"], t["address"]
    face = lambda a, b: (a - b + 180) % 360 - 180
    return {"speed": 100 * (d["speed_c_impact"] / t["speed"]["at_impact_mps"] - 1), "tempo": 100 * (d["ratio_rev"] / t["tempo_ratio"] - 1),
            "back": d["back_rev_ms"] - t["backswing_ms"], "down": d["down_rev_ms"] - t["downswing_ms"], "face": face(d["face_deg"], im["face_angle_deg"] - ad["face_deg"]),
            "dyn_loft": d["dyn_loft_deg"] - im["dynamic_loft_deg"], "path": d["path_deg"] - im["path_deg"] + ad["face_deg"], "attack": d["attack_deg"] - im["attack_deg"],
            "dyn_lie": d["dyn_lie_deg"] - im["dynamic_lie_deg"], "lean": d["shaft_lean_deg"] - im["shaft_lean_deg"], "addr_loft": d["address_loft_deg"] - ad["loft_deg"], "addr_lie": d["address_lie_deg"] - ad["lie_deg"]}


def pct(v, q):
    v = sorted(v); i = (len(v) - 1) * q; k = int(i)
    return v[k] + (v[min(k + 1, len(v) - 1)] - v[k]) * (i - k)


def publish(out):
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    up = lambda v, unit: math.ceil(v - 1e-9) if unit == "ms" else math.ceil(v * 10 - 1e-9) / 10
    t = {k: ["pct" if s["metrics"][m]["unit"] == "%" else "ms" if s["metrics"][m]["unit"] == "ms" else "deg",
             up(s["metrics"][m]["all"]["p95"], s["metrics"][m]["unit"]), up(s["metrics"][m]["cad"]["p95"], s["metrics"][m]["unit"])] for m, k in SHOWN.items()}
    head = [f"Written by analysis/v2_monte_carlo.py --publish ({s['builds']} simulated clubs x {s['swings_per_build']} swings); don't edit by hand.",
            "95 of 100 simulated swings are within this of the truth. SIMULATED: not the club's measured accuracy.",
            "Unit, with an alignment calibration, without one (the CAD's sensor place). pct = % of the value."]
    js = "".join(f"// {x}\n" for x in head) + "const V2_RANGES = {\n" + "".join(f'  {k}: ["{u}", {a:g}, {b:g}],\n' for k, (u, a, b) in t.items()) + "};\n\nexport { V2_RANGES };\n"
    dart = "".join(f"// {x}\n" for x in head) + "const v2Ranges = <String, (String, double, double)>{\n" + "".join(f"  '{k}': ('{u}', {a:g}, {b:g}),\n" for k, (u, a, b) in t.items()) + "};\n"
    for f, x in ((CODE / "web/static/core/ranges.js", js), (CODE / "app/swing_lab_app/lib/logic/ranges.dart", dart)):
        f.write_text(x, encoding="utf-8"); print("wrote", f)
    print(js)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--builds", type=int, default=40)
    ap.add_argument("--swings", type=int, default=10)
    ap.add_argument("--head", default="v2.2")
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--publish", action="store_true", help="only write the ranges for the website and the app, from the last run")
    a = ap.parse_args()
    if a.publish:
        return publish(a.out)
    lever = ",".join(f"{x:.4f}" for x in json.loads((PROJECT / "hardware/cad/v2.2 mockup/sensor_pose_v2.2.json").read_text())["in_sensor_axes"]["sensor_to_face_m"])
    env = dict(os.environ, GPP_PROJECT=str(PROJECT))
    rows, failed = [], []
    with tempfile.TemporaryDirectory(prefix="v2_mc_") as td:
        def sim(name, extra):
            subprocess.run([sys.executable, str(SIM), "--head", a.head, "--name", name, "--out", td, *extra], check=True, capture_output=True, text=True, env=env)

        def build(b):
            r = random.Random(a.seed * 100003 + b)
            B, S = draw_build(r), [draw_swing(r) for _ in range(a.swings)]
            out, bad = [], []
            for var in VARIANTS:
                mount = args(B["mount"]) if var in ("all", "mount", "cad") else []
                sensor = [f"--seed-sensor={B['seed-sensor']}", "--sensor-errors=1"] if var in ("all", "sensor", "cad") else ["--ideal"]
                cal = f"b{b}_{var}_cal"
                sim(cal, ["--mode=v2cal", *mount, *sensor, *([f"--cal-level-deg={B['level']}"] if mount else [])])
                for i, (base, motion, ball, seed) in enumerate(S):
                    n = f"b{b}_{var}_{i}"
                    x = args(base) + (args(motion) if var in ("all", "motion", "cad") else []) + mount + sensor + [f"--seed={seed}"]
                    if ball:
                        x += ["--ball"] + args(ball if var in ("all", "cad") else {"shock-g": ball["shock-g"]})
                    sim(n, x)
                    t = json.loads((Path(td) / f"{n}_truth.json").read_text())
                    p = subprocess.run([str(CLI), "--head", a.head, *([] if var == "cad" else ["--cal", f"{td}/{cal}.csv", "--board-align"]), "--capture", "--sensor-to-face", lever,
                                        "--xl-offset", ",".join(map(str, t["sensor_bias"]["a"])), f"{td}/{n}.csv"], capture_output=True, text=True)
                    d = json.loads(p.stdout) if p.stdout.strip() else {"why": p.stderr.strip()}
                    if not d.get("ok") or not d.get("aligned"):
                        bad.append((var, b, i, d.get("error") or d.get("why") or "not aligned"))
                    else:
                        out.append({"variant": var, "build": b, "swing": i, "ball": int(bool(ball)), "speed_mps": t["speed"]["at_impact_mps"], "ratio": t["tempo_ratio"],
                                    "face_true": t["impact"]["face_angle_deg"], "path_true": t["impact"]["path_deg"], **{k: round(v, 4) for k, v in errors(t, d).items()}})
                    for f in (f"{n}.csv", f"{n}_truth.json"):
                        (Path(td) / f).unlink()
            return out, bad
        with ThreadPoolExecutor(a.jobs) as ex:
            for k, (o, bad) in enumerate(ex.map(build, range(a.builds)), 1):
                rows += o; failed += bad
                print(f"\r{k}/{a.builds} clubs", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)
    summ = {"simulated": True, "head": a.head, "builds": a.builds, "swings_per_build": a.swings, "seed": a.seed,
            "failed": [dict(zip(("variant", "build", "swing", "why"), f)) for f in failed], "metrics": {}}
    for m, (avg, every, unit) in METRICS.items():
        o = {"name": NAMES[m], "unit": unit, "goal_avg": avg, "goal_every": every}
        for var in VARIANTS:
            g = [x for x in rows if x["variant"] == var]
            e = [abs(x[m]) for x in g]
            by = {}
            for x in g: by.setdefault(x["build"], []).append(x[m])
            means = [sum(v) / len(v) for v in by.values()]
            o[var] = {"n": len(e), "mean_abs": round(sum(e) / len(e), 3), "p95": round(pct(e, .95), 3), "max": round(max(e), 3), "mean": round(sum(x[m] for x in g) / len(g), 3),
                      "within_goal_pct": round(100 * sum(v <= every for v in e) / len(e), 1),
                      # the part that is the same for every swing of one club, and the part that changes swing to swing
                      "club_sd": round(math.sqrt(sum(v * v for v in means) / len(means)), 3),
                      "swing_sd": round(math.sqrt(sum((q - sum(v) / len(v)) ** 2 for v in by.values() for q in v) / max(1, len(g) - len(by))), 3)}
        summ["metrics"][m] = o
    a.out.mkdir(parents=True, exist_ok=True)
    with open(a.out / "swings.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    (a.out / "summary.json").write_text(json.dumps(summ, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    md = [f"# Many random simulated swings, {a.head} head", "",
          f"{a.builds} simulated clubs x {a.swings} swings each. **Simulated, not measured:** what the method can reach if the swing model is right.", "",
          "| Number | Average error | 95 % of swings within | Largest | Goal (average / every) | Swings inside the goal | Same for one club | Swing to swing |", "|---|---|---|---|---|---|---|---|"]
    for m, o in summ["metrics"].items():
        v = o["all"]; u = o["unit"] if o["unit"] == "°" else " " + o["unit"]
        md.append(f"| {o['name']} | {v['mean_abs']:.2f}{u} | {v['p95']:.2f}{u} | {v['max']:.2f}{u} | ±{o['goal_avg']} / ±{o['goal_every']}{u} | {v['within_goal_pct']:.0f} % | ±{v['club_sd']:.2f} | ±{v['swing_sd']:.2f} |")
    md += ["", "95 % range with only some of the errors on:", "", "| Number | " + " | ".join(VARIANTS.values()) + " |", "|---" * (len(VARIANTS) + 1) + "|"]
    md += [f"| {o['name']} ({o['unit']}) | " + " | ".join(f"{o[v]['p95']:.2f}" for v in VARIANTS) + " |" for o in summ["metrics"].values()]
    md += ["", f"Swings the analysis turned down or missed: {len(failed)} of {len(rows) + len(failed)}."]
    (a.out / "summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    for f in failed[:10]: print("  failed:", f)


if __name__ == "__main__":
    main()
