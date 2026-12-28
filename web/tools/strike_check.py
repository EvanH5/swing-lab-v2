#!/usr/bin/env python3
"""How well a hit is noticed and placed on the face, in simulated swings of the printed head: the numbers behind PM, FOAM_KG
and FIT_MAX in swinglab/strike.py and STRIKE_JUMP_G in the firmware.

    python3 web/tools/strike_check.py [clubs, 60] [seed, 1]        needs numpy and scipy, the project folder, and
                                                                  make -C firmware/swing_lab_v2/test all

Every club has its own sensor errors, calibration, card position (analysis/v2_monte_carlo.py), head weight (72 to 104 % of
the CAD's), balance point, shaft and vibration, none of which strike.py knows. It makes 14 swings: 7 foam ball hits (9 to
13.5 g), 4 on a rubber tee (2 to 7 g of it moving), 2 in the air and 1 where the head is only shaken (a brushed mat). Each
goes through the board's own analysis, then strike.locate. About a minute for 60 clubs on 4 cores.
"""
import contextlib
import io
import json
import math
import os
import random
import subprocess
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
WEB = Path(__file__).resolve().parents[1]
TEST = WEB.parent / "firmware" / "swing_lab_v2" / "test"
sys.path[:0] = [str(WEB), str(WEB / "tools"), str(TEST / "sim")]
import numpy as np  # noqa: E402
import strike_model as sm  # noqa: E402  (also puts logger/ on the path)

sys.path += [str(sm.PROJECT / d) for d in ("analysis", "tools")]
import swing_sim  # noqa: E402
import v2_monte_carlo as mc  # noqa: E402
from swinglab import strike  # noqa: E402

CLI = TEST / "build" / "v2_cli"
KINDS = ["foam"] * 7 + ["tee"] * 4 + ["air"] * 2 + ["shake"]
HITS = {"foam": dict(kg=(.009, .0135), bounce=(.4, .7), s=(.0007, .002)), "tee": dict(kg=(.002, .007), bounce=(0, .15), s=(.0008, .0025))}
LEVER = sm.pose["in_sensor_axes"]["sensor_to_face_m"]
SENSOR = np.array(sm.pose["rotation_head_from_sensor"])
SPAN = .024
extra = {}                                              # what the hit adds, per m/s of club speed: read by sample()
plain = swing_sim.Swing.sample


def sample(s, t, h=2e-4):
    """swing_sim's sensor reading with the hit added."""
    w, f = plain(s, t, h)
    d = t - s.t_imp
    if extra and 0 < d < SPAN - 2 * sm.DT:
        v, i = extra.setdefault("speed", s.head_speed(s.t_imp - 1e-6)), int(d / sm.DT)
        w, f = [a + b * v for a, b in zip(w, extra["w"][i])], [a + b * v for a, b in zip(f, extra["a"][i])]
    return w, f


def noise(rng, n, hz):
    x = sm.low_pass(rng.normal(size=(n, 3)), hz)
    return x / x.std()


def hit(r, kind):
    """One hit for a club speed of 1 m/s, into `extra`; returns the truth."""
    u, g, t = r.uniform, r.gauss, np.arange(0, SPAN, sm.DT)
    rng = np.random.default_rng(r.randrange(1 << 30))
    if kind == "shake":                                 # turning and pushing with no contact on the face
        env = (np.exp(-t / .006) * np.minimum(1, t / 5e-4))[:, None]
        extra.update(w=noise(rng, len(t), 300) * env * u(8, 40), a=noise(rng, len(t), 500) * env * u(1, 4))
        return {}
    m, c, inertia = sm.head()
    lighter = u(.72, 1.04)
    club = sm.Club((m * lighter, c + np.array([g(0, .0012) for _ in range(3)]), inertia * lighter * (1 + g(0, .05))), u(.8, .9), u(.095, .13), u(.75, 1.25))
    keep = lambda v, a, b: max(a, min(b, v))
    toe, high = keep(g(-2, 11), -28, 22), keep(g(-1, 7), -14, 14) if kind == "foam" else u(-18, -4)
    p, k = sm.FACE + (sm.TOE * toe + sm.UP * high) / 1000, HITS[kind]
    kg, bounce, s = (u(*k[x]) for x in ("kg", "bounce", "s"))
    # weight of the head behind that spot, the shaft left out: it hardly matters in 1 to 2 ms
    arm = np.cross(p - c, sm.OUTW)
    behind = 1 / (1 / (m * lighter) + arm @ np.linalg.solve(inertia * lighter, arm))
    ns = (1 + bounce) * math.cos(math.radians(34 + g(0, 3))) / (1 / kg + 1 / behind)
    y = np.sin(np.pi * np.clip(t / s, 0, 1) ** (1 + u(-.25, .25))) * (t < s)
    w, a = club.hit(p, -(sm.OUTW + u(.03, .22) * sm.UP)[None] * (ns * y / (y.sum() * sm.DT))[:, None], damping=u(.01, .05))
    opened = -float((np.degrees(w[t < s]).sum(0) * sm.DT) @ sm.UP)
    top_w, top_a = np.abs(w).max(), np.abs(a).max()     # the plastic itself rings too
    a = a + noise(rng, len(t), 1500) * (np.exp(-t / .003) * np.minimum(1, t / 3e-4))[:, None] * top_a * .10
    w = w + noise(rng, len(t), 300) * (np.exp(-t / .01) * np.minimum(1, t / 3e-4))[:, None] * top_w * .04
    extra.update(w=sm.low_pass(np.degrees(w), 491 * u(.9, 1.1)) @ SENSOR, a=sm.low_pass(a / 9.80665, 960 * u(.7, 1.2)) @ SENSOR)
    return dict(toe=toe, high=high, ns=ns, opened=opened)


def sim(name, out, *args):
    was, sys.argv = sys.argv, ["swing_sim", "--head", "v2.2", "--name", name, "--out", out, *args]
    with contextlib.redirect_stdout(io.StringIO()):
        swing_sim.main()
    sys.argv = was
    return json.loads(Path(out, f"{name}_truth.json").read_text())


def club(seed):
    swing_sim.Swing.sample = sample
    r, res = random.Random(seed), []
    b = mc.draw_build(r)
    fixed = [*mc.args(b["mount"]), f"--seed-sensor={b['seed-sensor']}", "--sensor-errors=1"]
    with tempfile.TemporaryDirectory() as td:
        extra.clear()
        sim("cal", td, "--mode=v2cal", *fixed, f"--cal-level-deg={b['level']}")
        for kind in KINDS:
            base, motion, _, s = mc.draw_swing(r)
            extra.clear()
            truth = hit(r, kind) if kind != "air" else {}
            t = sim("s", td, *mc.args(base), *mc.args(motion), *fixed, f"--seed={s}")
            o = json.loads(subprocess.run([CLI, "--head", "v2.2", "--cal", f"{td}/cal.csv", "--board-align", "--sensor-to-face", ",".join(map(str, LEVER)),
                                           "--xl-offset", ",".join(map(str, t["sensor_bias"]["a"])), f"{td}/s.csv"], capture_output=True, text=True, check=True).stdout)
            if not o.get("ok"):
                continue
            e = dict(kind=kind, seen=o["ball"], shock=o["impact_shock_g"], face=abs(o["face_deg"] - t["impact"]["face_angle_deg"]))
            if o["ball"] and kind != "air":
                rows = [[int(v) for v in ln.split(",")] for ln in Path(td, "s.csv").read_text().splitlines() if ln[0].isdigit()]
                i = min(range(len(rows)), key=lambda j: abs((rows[j][0] - rows[0][0]) / 1000 - o["t"]["impact"]))
                near = [[(x[0] - rows[0][0]) / 1000, *[v * .14 for v in x[1:4]], *[v * .000488 for v in x[4:7]], *[v * .010417 for v in x[7:10]]] for x in rows[max(0, i - 40):i + 40]]
                f = strike.locate(near, o["t"]["impact"])
                e["why"] = f.get("why")
                if "ns" in f:
                    kg = strike.weight_behind(f["ns"], o["speed_c_impact"], o["dyn_loft_deg"], o["attack_deg"])
                    e.update(toe=f["toe"], high=f["high"], fit=f["fit"], grams=1000 * (kg or 0))
                    if truth:
                        e.update(opened=truth["opened"] * extra["speed"], off_opened=f["opened"] - truth["opened"] * extra["speed"], off_toe=f["toe"] - truth["toe"], off_high=f["high"] - truth["high"], ns=f["ns"] / (truth["ns"] * extra["speed"]) - 1)
            res.append(e)
    return res


def main():
    n, seed = int(sys.argv[1]) if len(sys.argv) > 1 else 60, int(sys.argv[2]) if len(sys.argv) > 2 else 1
    with Pool() as pool:
        res = [e for c in pool.imap_unordered(club, range(seed * 1000, seed * 1000 + n)) for e in c]
    q = lambda v, *p: " / ".join(f"{x:.1f}" for x in np.percentile(v, p)) if len(v) else "-"
    for kind in dict.fromkeys(KINDS):
        e = [x for x in res if x["kind"] == kind]
        f = [x for x in e if "fit" in x]
        print(f"{kind}: {len(e)} swings, called a hit {sum(x['seen'] for x in e)}, weakest/strongest jump {min(x['shock'] for x in e):.0f}/{max(x['shock'] for x in e):.0f} g, "
              f"face angle off by (50/95 %) {q([x['face'] for x in e], 50, 95)} deg")
        if f:
            print(f"   matched {len(f)}, fit (50/95/99/100 %) {q([x['fit'] for x in f], 50, 95, 99, 100)}, grams behind it (0/5/50/95/100 %) {q([x['grams'] for x in f], 0, 5, 50, 95, 100)}")
        for limit in (None, strike.FIT_MAX):
            g = [x for x in f if limit is None or x["fit"] <= limit]
            on = [x for x in g if strike.on_face(x)]
            print(f"   {'any fit' if limit is None else f'fit under {limit:g}'}: shown {len(on)} of {len(e)}", end="")
            if on and "off_toe" in on[0]:
                print("; off by (50/95 %) " + ", ".join(f"{k} {q([abs(x['off_' + k]) for x in on], 50, 95)} mm" for k in ("toe", "high")) + f", push {q([100 * x['ns'] for x in on], 5, 50, 95)} %, face opened {q([x['opened'] for x in on], 5, 50, 95)} deg, off by (50/95 %) {q([abs(x['off_opened']) for x in on], 50, 95)}", end="")
            print()


if __name__ == "__main__":
    main()
