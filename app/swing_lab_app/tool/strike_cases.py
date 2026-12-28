#!/usr/bin/env python3
"""Writes test/fixtures/strike_cases.json: made-up hits and what the website (web/swinglab/strike.py) says about each, for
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


if __name__ == "__main__":
    main()
