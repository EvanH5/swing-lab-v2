#!/usr/bin/env python3
"""The shapes behind web/swinglab/after.py: writes web/swinglab/after_model.json, learnt from swings that hit nothing.

    python3 web/tools/after_model.py [--check] SESSION_FOLDER ...        needs numpy

2026-12-30: sessions 7Iron_03 to _06, 30 swings without a hit. --check writes nothing: it leaves out one swing at a time, hides its
gyro for a while after the ball as a hit would, fills it in and compares the clubhead with where the whole recording put it.
Learn them again when the golfer or the head changes.
"""
import json
import sys
from pathlib import Path

import numpy as np

WEB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WEB), str(WEB.parent / "logger")]
import orient  # noqa: E402
from swinglab import after as af  # noqa: E402
from swinglab.common import num, read_csv  # noqa: E402
from swinglab.reread import path_of, raw_of, reread  # noqa: E402
from swinglab.v2pages import _move  # noqa: E402
from swinglab.v2swing import V2_EVENTS, calibrated_mount, read_raw_v2  # noqa: E402

SHAPES, NOISE = 6, 0.03


def track(rows, row, path, until=None):
    ev = {k: num(row.get(f"v2_{k}_ms")) for k in V2_EVENTS}
    o = orient.orientation([r for r in rows if until is None or r[0] <= until + 0.01], {k: v if v is not None and v >= 0 else None for k, v in ev.items()},
                           bias_of(row), mount=calibrated_mount(row), source="cal")
    _move(o, path, None)
    return o


def bias_of(row):
    return tuple(num(row.get(f"gyro_bias_dps_{a}")) or 0.0 for a in "xyz")


def learn(X, head):
    mean = np.nanmean(X, 0)
    Y = np.nan_to_num(X - mean).reshape(len(X), -1)
    _, S, V = np.linalg.svd(Y, full_matrices=False)
    q, dof = min(SHAPES, len(S)), len(X) - 1
    rest = max(NOISE ** 2, float((S[q:] ** 2).sum()) / dof / Y.shape[1])
    return {"head": head, "swings": len(X), "rest": round(rest, 6), "mean": [round(float(v), 4) for v in mean.ravel()],
            "shapes": [[round(float(v), 4) for v in s] for s in V[:q] * (S[:q, None] / np.sqrt(dof))]}


def main(argv):
    check, swings = "--check" in argv, []
    for d in map(Path, (a for a in argv if a != "--check")):
        for row in read_csv(d / "swings.csv"):
            raw, path = raw_of(d, row), path_of(d, row)
            if raw and path and path["available"] and not path["hit"]:
                rows, row, c = read_raw_v2(raw)[1], reread(d, row), path["contact_ms"]
                o = track(rows, row, path)
                G, H = af.grid(rows, bias_of(row), c), af.hands(o, c)
                X = np.array([[*(g or [np.nan] * 6), *(h or [np.nan] * 3)] for g, h in zip(G, H)])
                swings.append((X, rows, row, path, o))
    X, head = np.array([s[0] for s in swings]), swings[0][2]["v2_head"]
    if not check:
        af.MODEL.write_text(json.dumps(learn(X, head), separators=(",", ":")) + "\n", encoding="utf-8")
        return print(f"{len(X)} swings -> {af.MODEL}")
    for calm in (30, 60, 100, 150, 200):
        E, none, at = [], 0, (30, 60, 100, 150, 200, 245)
        for i, (_, rows, row, path, o) in enumerate(swings):
            af._MODEL[:] = [json.loads(json.dumps(learn(np.delete(X, i, 0), head)))]
            c = path["contact_ms"]
            e = af.after(track(rows, row, path, c), path, rows, bias_of(row), head, calm)
            if not e:
                none += 1
                continue
            E.append([100 * np.linalg.norm([np.interp(c + t, e["t_ms"], np.array(e["head_at"])[:, k]) - np.interp(c + t, o["t_ms"], np.array(o["head_at"])[:, k]) for k in range(3)]) for t in at])
        print(f"gyro hidden for {calm} ms: head off, cm, at {at} ms: mean {np.mean(E, 0).round(1)}, worst {np.max(E, 0).round(0)}; no estimate {none}")


if __name__ == "__main__":
    main(sys.argv[1:])
