#!/usr/bin/env python3
"""What the player's marked hits teach web/swinglab/shock.py: fits it, scores it on hits kept out, and with --write puts it
into web/swinglab/shock_model.json (then copy that to app/swing_lab_app/assets/ and run its tool/strike_cases.py).

    python3 web/tools/shock_marks.py [--write]      needs numpy, data/strike_marks.csv and the recordings of the marked swings

The spot is a mix of two guesses, half each: shock.match() (physics, no marks used) and a straight-line fit from the jolt's
first readings, summed along toe, up and out of the face, to the marks. The fit is ridge regression; how strongly it is held
back is chosen by leaving hits out. The mix is then stretched by STRETCH around the usual spot, because a careful guess
always sits too near the middle and the player wants hits near the edge shown there.
A harder hit read higher in these 40, so how hard counts too, but only as far as they went ("push"): a light tap or a much
harder hit is read as the lightest or hardest of them, not carried on past it.
Every score printed is for hits the fit didn't see. The half, STRETCH and which readings to sum were chosen while looking at
the same 40 hits, so only new marked hits can give a fully fair number.
"""
import json
import sys
from pathlib import Path

import numpy as np

WEB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WEB), str(WEB.parent / "logger")]
import project_paths  # noqa: E402

sys.path += [str(project_paths.PROJECT / d) for d in ("tools", "analysis")]
from swinglab import shock, strike  # noqa: E402
from swinglab.common import num  # noqa: E402
from swinglab.v2swing import calibrated_mount, read_raw_v2  # noqa: E402

OUT = WEB / "swinglab" / "shock_model.json"
FROM_FEEL, LESS = {"2026-12-30_7Iron_09"}, 0.3          # marks from feel and a faint print count this much; the others are from marker prints
HALF, STRETCH = 0.5, 1.2
HOLD = (.3, 1, 3, 10, 30)
GOAL, EDGE, LOW = 9, 12, -9                             # mm: the goal; this far from the middle is near the edge; a low hit


def hits():
    """-> names, weights, marks (n, 2), the match's spots (n, 2), the summed jolts (n, 3)."""
    names, w, marks, spots, felt = [], [], [], [], []
    for m in strike.marks():
        d, row, fname = strike._row(m["session"], m["swing"])
        mount = row and calibrated_mount(row)
        if not mount or not fname:
            continue
        rows = read_raw_v2(d / fname)[1]
        r = shock.match(rows, *mount, at=shock.first_shock(rows, num(row.get("v2_impact_ms")) if row.get("v2_ball") == "yes" else None))
        if "why" in r:
            continue
        names.append((m["session"], m["swing"]))
        w.append(LESS if m["session"] in FROM_FEEL else 1.0)
        marks.append((m["toe_mm"], m["high_mm"]))
        spots.append((r["toe"], r["high"]))
        felt.append(r["summed"])
    return names, *map(np.array, (w, marks, spots, felt))


def line(X, Y, w, hold):
    """Ridge regression -> (base (2), slopes (3, 2))."""
    mx, my = w @ X / w.sum(), w @ Y / w.sum()
    sd = np.sqrt(w @ (X - mx) ** 2 / w.sum())
    Z = (X - mx) / sd
    slope = np.linalg.solve(Z.T @ (w[:, None] * Z) + hold * np.eye(Z.shape[1]), Z.T @ (w[:, None] * (Y - my))) / sd[:, None]
    return my - mx @ slope, slope


def held(X, Y, w):
    """The hold that does best on hits left out one at a time."""
    def miss(h):
        total = 0.0
        for i in range(len(X)):
            k = np.arange(len(X)) != i
            base, slope = line(X[k], Y[k], w[k], h)
            total += w[i] * ((base + X[i] @ slope - Y[i]) ** 2).sum()
        return total
    return min(HOLD, key=miss)


def sized(felt, push):
    """The summed jolts, scaled to a push into the face within the range the fit knows."""
    into = np.maximum(1e-6, -felt[..., 2])
    return felt * (np.clip(into, *push) / into)[..., None]


def fit(X, Y, w):
    push = (-X[:, 2].max(), -X[:, 2].min())
    X = sized(X, push)
    base, slope = line(X, Y, w, held(X, Y, w))
    usual = w @ Y / w.sum()
    return {"share": STRETCH * (1 - HALF), "base": usual * (1 - STRETCH) + STRETCH * HALF * base, "per_g": STRETCH * HALF * slope.T, "push": push}


def use(f, spot, felt):
    return f["share"] * spot + f["base"] + sized(felt, f["push"]) @ f["per_g"].T


def score(name, P, Y):
    e, far, low = np.hypot(*(P - Y).T), np.hypot(*Y.T) >= EDGE, Y[:, 1] <= LOW
    part = lambda k: f"median {np.median(e[k]):.1f}, average {e[k].mean():.1f}, largest {e[k].max():.1f}, {(e[k] <= GOAL).sum()} of {k.sum()} within {GOAL} mm"
    print(f"{name}\n   all:           {part(e >= 0)}\n   near the edge: {part(far)}\n   low:           {part(low)}")


def main():
    names, w, Y, S, X = hits()
    left = np.zeros_like(Y)
    for i in range(len(Y)):
        k = np.arange(len(Y)) != i
        left[i] = use(fit(X[k], Y[k], w[k]), S[i], X[i])
    for day in sorted({n[0] for n in names}):
        d = np.array([n[0] == day for n in names])
        score(f"{day}: each hit left out in turn", left[d], Y[d])
        if not d.all():
            score(f"{day}: fitted on the other days only", use(fit(X[~d], Y[~d], w[~d]), S[d], X[d]), Y[d])
    f = fit(X, Y, w)
    pm = np.sqrt(w @ (left - Y) ** 2 / w.sum())
    marks = {"hits": len(Y), "share": round(f["share"], 4), "base": [round(v, 4) for v in f["base"]],
             "per_g": [[round(v, 6) for v in r] for r in f["per_g"]], "push": [round(v, 1) for v in f["push"]], "pm": [round(v, 1) for v in pm]}
    print(json.dumps(marks))
    if "--write" in sys.argv:
        m = json.loads(OUT.read_text(encoding="utf-8"))
        m.pop("marks", None)
        m = {k: v for key, val in m.items() for k, v in (((key, val), ("marks", marks)) if key == "friction" else ((key, val),))}
        OUT.write_text(json.dumps(m, separators=(",", ":")) + "\n", encoding="utf-8")
        print("written to", OUT)


if __name__ == "__main__":
    main()
