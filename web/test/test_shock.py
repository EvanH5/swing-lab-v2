#!/usr/bin/env python3
"""swinglab/shock.py on made-up readings with a known spot: it finds the hit, puts the spot back, and says so when it can't.

    python3 web/test/test_shock.py
"""
import math
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WEB), str(WEB.parent / "logger")]
import project_paths  # noqa: E402

sys.path += [str(project_paths.PROJECT / d) for d in ("tools", "analysis")]     # the scripts the server borrows
from swinglab import shock  # noqa: E402
from shock_rows import FACE, SHAFT, made_up  # noqa: E402

FAILED = []


def check(name, ok, info=""):
    print(("ok    " if ok else "FAIL  ") + name, info)
    if not ok:
        FAILED.append(name)


R = shock.turned(SHAFT, FACE)
check("the turned axes stand square on each other", all(abs(sum(a * b for a, b in zip(R[i], R[j])) - (i == j)) < 1e-9 for i in range(3) for j in range(3)))
check("the sensor's y points to the toe, its x down the face", R[0][1] > 0.99 and R[1][0] < -0.99, [[round(v, 2) for v in r] for r in R])
check("a swing that hits nothing has no shock", shock.first_shock(made_up(0, 0, ns=0)) is None and "why" in shock.place(made_up(0, 0, ns=0), SHAFT, FACE))
check("the shock is found at the hit", abs(shock.first_shock(made_up(5, 5)) - 40) <= 1, shock.first_shock(made_up(5, 5)))

miss = []                                              # match(): the physics alone gives its own model's spots back; place() adds what the marks taught
for k, (toe, high) in enumerate([(0, 0), (15, 0), (-15, 0), (0, 12), (0, -12), (12, 8), (-10, -9)]):
    r = shock.match(made_up(toe, high, seed=k), SHAFT, FACE)
    miss.append((abs(r["toe"] - toe) / r["toe_pm"], abs(r["high"] - high) / r["high_pm"]))
    print("     ", (toe, high), "->", {a: round(b, 1) for a, b in r.items() if a != "summed"})
check("spots of its own model come back within twice what it says", max(max(m) for m in miss) < 2, [[round(v, 1) for v in m] for m in miss])

a, b = (shock.place(made_up(0, h), SHAFT, FACE)["high"] for h in (10, -10))
check("a higher hit reads higher", a > b + 10, (round(a, 1), round(b, 1)))
a, b = (shock.place(made_up(t, 0), SHAFT, FACE)["toe"] for t in (15, -15))
check("a hit nearer the toe reads nearer the toe", a > b + 10, (round(a, 1), round(b, 1)))

marks = shock.model()["marks"]
r, q = shock.match(made_up(12, 8), SHAFT, FACE), shock.place(made_up(12, 8), SHAFT, FACE)
size = min(max(-r["summed"][2], marks["push"][0]), marks["push"][1]) / -r["summed"][2]
check("the marks' share is mixed in as the model file says", all(abs(q[a] - (marks["share"] * r[a] + marks["base"][k] + sum(p * v * size for p, v in zip(marks["per_g"][k], r["summed"])))) < 1e-9
                                                                  and q[a + "_pm"] == marks["pm"][k] for k, a in enumerate(("toe", "high"))))
near = [shock.place(made_up(0, 0, ns=ns, noise=0), SHAFT, FACE)["high"] for ns in (0.015, 0.025)]
check("a tap lighter than any marked hit isn't carried on past them", abs(near[0] - near[1]) < 3, [round(v, 1) for v in near])

light, r = shock.place(made_up(0, 0, ns=0.02, noise=0), SHAFT, FACE), shock.match
check("and is never sure", light["sure"] is False and shock.match(made_up(0, 0, ns=0.02, noise=0), SHAFT, FACE)["sure"])
shock.match = lambda *a: dict(r(*a), summed=[-30.0, 40.0, 5.0])
check("a jolt that doesn't push into the face gets no spot", "why" in shock.place(made_up(0, 0), SHAFT, FACE))
shock.match = r

bad = made_up(0, 0)
for i in range(42, 49):
    bad[i][7:10] = [((-1) ** i) * 150, 90 * math.sin(i), -120]
check("readings unlike a hit are marked unsure", not shock.place(bad, SHAFT, FACE).get("sure"))
gap = made_up(0, 0)
del gap[43]
check("missing samples: no spot", "missing" in shock.place(gap, SHAFT, FACE).get("why", ""))
check("a recording that stops at the hit: no spot", "why" in shock.place(made_up(0, 0)[:45], SHAFT, FACE))

# through Swing Lab's own answers: a calibrated club, also on a swing the board called a miss
import csv, tempfile  # noqa: E401,E402
from swinglab import strike  # noqa: E402

past = lambda toe, high, sure=True: strike.to_edge(dict(toe=toe, high=high, toe_pm=9, high_pm=7, sure=sure))
check("just past the edge is shown at the edge", (past(3, -28)["high"], past(44, 0)["toe"], past(3, -10)["high"]) == (-24, 38, -10))
check("far past it, or unlike a hit, is not", not strike.on_face(past(3, -40)) and not strike.on_face(past(40, 0, False)))

with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp) / "2026-12-30_7Iron_01"
    d.mkdir()
    cal = {f"v2_align_{k}_{a}": v for k, u in (("shaft", SHAFT), ("face", FACE)) for a, v in zip("xyz", u)}
    swings = [("yes", "cal", made_up(12, 0)), ("no", "cal", made_up(0, 9)), ("", "cal", made_up(0, 0)), ("no", "cal", made_up(0, 0, ns=0)), ("no", "cad", made_up(0, 0)), ("yes", "cal", made_up(0, 0)[:45])]
    with open(d / "swings.csv", "w", newline="") as f:
        w = csv.DictWriter(f, ["swing", "raw_file", "v2_ball", "v2_impact_ms", "v2_head", "v2_aligned", *cal])
        w.writeheader()
        for n, (ball, how, _) in enumerate(swings, 1):
            (d / f"raw_{n:02d}.csv").write_text("")
            w.writerow(dict(cal, swing=n, raw_file=f"raw_{n:02d}.csv", v2_ball=ball, v2_impact_ms=120, v2_head="v2.2", v2_aligned=how))
    strike.read_raw_v2 = lambda p: ({}, swings[int(Path(p).stem[4:]) - 1][2])
    strike.safe_session, strike.MARKS = (lambda name: d if name == d.name else None), Path(tmp) / "marks.csv"
    ask = lambda n: strike.api_strike({}, d.name, str(n))
    a = [ask(n) for n in range(1, 7)]
    check("a hit gets a spot, with its own +-", a[0]["available"] and a[0]["method"] == "jolt" and a[0]["pm"]["toe"] > 4 and not a[0]["missed"], a[0])
    check("so does one the board missed or gave no report on", all(r["available"] and r["hit"] == "yes" and r["missed"] for r in a[1:3]))
    check("a swing that hit nothing stays one", a[3]["hit"] == "no" and not a[3]["available"], a[3]["why"])
    check("a club without the calibration isn't read this way", a[4]["method"] == "twist" and not a[4]["available"])
    check("a hit that can't be read still counts as one", a[5]["hit"] == "yes" and not a[5]["available"], a[5]["why"])
    check("the day's list has them all", len(strike.api_strikes({}, d.name)["swings"]) == 6)
    with open(strike.MARKS, "w", newline="") as f:      # as an older Swing Lab left them: with what the gyro made of the hit
        w = csv.DictWriter(f, strike.MARK_COLS)
        w.writeheader()
        w.writerows(dict(session=d.name, swing=n, toe_mm=20, high_mm=10, felt_toe_mm=-10, felt_high_mm=-10, marked="") for n in range(1, 7) if n != 5)
    check("old marks on such hits correct nothing", strike.correction()["n"] == 0, strike.correction())
    for n in (1, 2, 3):
        strike.save_mark({"session": d.name, "swing": n, "toe": -10, "high": -10})
    check("marks are kept but don't move these spots", ask(1)["mark"] == {"toe": -10.0, "high": -10.0} and ask(1)["toe"] == a[0]["toe"] and strike.correction()["n"] == 0 and not ask(1)["checked"])

tap, real = made_up(-15, -10, ns=0.05, n=200), made_up(10, 5, n=200)       # a tap 20 readings into the swing, then the ball
both = [r[:7] + [a + b - c for a, b, c in zip(r[7:10], tap[i + 20][7:10] if i + 20 < 200 else tap[0][7:10], tap[0][7:10])] for i, r in enumerate(real)]
check("the hit the board felt wins over an earlier knock", abs(shock.first_shock(both, real[41][0]) - 40) <= 1 and shock.first_shock(both) < 30, (shock.first_shock(both, real[41][0]), shock.first_shock(both)))
still = [[r[0], 5, 0, 0] + r[4:] for r in made_up(0, 0)]
check("a knock on a club that isn't swinging is no hit", shock.first_shock(still) is None)
hard = made_up(0, 0, ns=0.6)
for r in hard:
    r[7:10] = [max(-320, min(320, v)) for v in r[7:10]]
check("a hit past the sensor's end is never sure", not shock.place(hard, SHAFT, FACE).get("sure"))

print("RESULT:", "FAILED " + ", ".join(FAILED) if FAILED else "all passed")
sys.exit(bool(FAILED))
