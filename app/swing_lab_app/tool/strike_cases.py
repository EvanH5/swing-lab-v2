#!/usr/bin/env python3
"""Writes test/fixtures/strike_cases.json (and shock_cases.json, for web/swinglab/shock.py and logic/shock.dart): made-up hits and what the website (web/swinglab/strike.py) says about each, for
test/strike_test.dart to hold lib/logic/strike.dart against. Run it after a change to strike.py or strike_model.json, and
copy the model to assets/ then too.

    python3 app/swing_lab_app/tool/strike_cases.py        (needs what web/test/test_strike.py needs)
"""
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP.parents[1] / "web" / "test"))
import test_strike as ts  # noqa: E402  (its made-up recordings; works on a throwaway project)

# toe, high (mm), push (N s), contact (ms), how fast the swing turns
HITS = [(-20, 6, .4, 1.2, 1), (-9, -4, .4, 1.2, 1), (0, 0, .4, 1.2, 1), (5, 8, .3, .8, 1), (12, -6, .4, 1.8, 1), (18, 3, .5, 1.0, 1),
        (-4, -12, .15, 1.5, 1), (30, 14, .4, 1.2, 1), (48, 0, .4, 1.2, 1), (15, 5, .55, .8, 1.5), (-25, -15, .8, 1.0, 1.4), (22, -8, 3.5, .6, 1.6)]


def main():
    cases = []
    for n, (toe, high, ns, ms, spin) in enumerate(HITS):
        full = ts.rows(toe, high, ns, ms, seed=n + 1, spin=spin)
        rows = [[round(v, 3) for v in r] for r in full[36:76]]
        cases.append(dict(name=f"{toe} toe, {high} high, {ns} N s, {ms} ms", rows=rows))
    still = [[round(v, 3) for v in r] for r in ts.rows(ns=0)[36:76]]
    cases.append(dict(name="no hit at all", rows=still))
    cases.append(dict(name="samples missing at the hit", rows=cases[0]["rows"][:26] + cases[0]["rows"][29:]))
    cases.append(dict(name="too short", rows=cases[0]["rows"][10:]))
    for c in cases:
        c["impact_ms"] = round(ts.IMPACT, 4)
        r = ts.strike.locate(c["rows"], c["impact_ms"])
        r.pop("fit", None) if "why" in r else None
        c["says"] = dict(r, on_face=ts.strike.on_face(r)) if "toe" in r else r
        print(c["name"], "->", {k: round(v, 2) if isinstance(v, float) else v for k, v in c["says"].items()})
    out = APP / "test" / "fixtures" / "strike_cases.json"
    out.write_text("[\n" + ",\n".join(json.dumps(c, separators=(",", ":")) for c in cases) + "\n]\n", encoding="utf-8")
    print(f"{out.name}: {len(cases)} cases, {out.stat().st_size // 1024} KB")
    shocks()


def shocks():
    import shock_rows as t
    rows, cases = t.made_up, []
    hits = [(0, 0, {}), (15, 0, {}), (-15, 0, {}), (0, 12, {}), (0, -12, {}), (12, 8, {}), (-10, -9, dict(ns=.1, contact=6)), (45, 0, {}),
            (5, 5, dict(ns=.6)), (3, -3, dict(ns=.05, contact=1, drag=.1)), (0, 0, dict(ns=.02, noise=0))]
    for n, (toe, high, more) in enumerate(hits):
        cases.append((f"{toe} toe, {high} high {more or ''}".strip(), rows(toe, high, seed=n + 1, **more)))
    gap = rows(0, 0)
    del gap[43]
    cases += [("no hit", rows(0, 0, ns=0)), ("samples missing", gap), ("stops at the hit", rows(0, 0)[:45]), ("begins at the hit", rows(0, 0)[25:]),
              ("not swinging", [[r[0], 5] + r[2:] for r in rows(0, 0)])]
    # a knock before the ball: which one, with and without the board's time
    tap, real = rows(-15, -10, ns=.05, n=130), rows(10, 5, n=130)
    cases.append(("a knock first", [r[:7] + [a + b - c for a, b, c in zip(r[7:10], tap[i + 20][7:10] if i + 20 < 130 else tap[0][7:10], tap[0][7:10])]
                                    for i, r in enumerate(real)]))
    out = []
    for name, data in cases:
        data = [[round(v, 3) for v in r] for r in data]
        for ms in (None, 120.7) if name == "a knock first" else (None,):
            at = t.shock.first_shock(data, ms)
            says = t.shock.place(data, t.SHAFT, t.FACE, at=at)
            out.append(dict(name=name + (" (board's time)" if ms else ""), board_ms=ms, at=at, says=says, rows=data))
            print(out[-1]["name"], "->", {k: round(v, 2) if isinstance(v, float) else v for k, v in says.items()})
    path = APP / "test" / "fixtures" / "shock_cases.json"
    path.write_text(json.dumps(dict(shaft=t.SHAFT, face=t.FACE, cases=out), separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
