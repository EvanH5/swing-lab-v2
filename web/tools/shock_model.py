#!/usr/bin/env python3
"""The tuned club model behind web/swinglab/shock.py: writes web/swinglab/shock_model.json.

    python3 web/tools/shock_model.py             needs numpy and scipy, and the project folder's hardware/cad

It is strike_model.py's head on its shaft, with eleven of its guesses (TUNED) set so that the model best repeats what the
320 g sensor recorded in 30 real hits of 2026-12-30 (sessions 7Iron_07 to _09: 10 rubber tee, 20 plastic ball). The spots
the player marked for those hits were NOT used. The tuning was a random search over all eleven at once; other sets fit nearly
as well and move a spot by about 2 mm (one standard deviation), which shock.py adds to its uncertainty.
What the marked hits taught is added to the same file by shock_marks.py: run that after this, or it is left out.
Tune it again when the head, the shaft or the kind of ball changes.
"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy.signal import butter, lfilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import strike_model as sm  # noqa: E402

OUT = sm.WEB / "swinglab" / "shock_model.json"
TUNED = {"filter_hz": 1136.2, "damping": 0.1426, "shaft_stiffness": 1.1314, "shaft_kg": 0.1127, "extra_kg": 0.018,
         "balance_moved_mm": (2.44, 8.28, 2.46), "twist_resistance": 0.9166, "friction": 0.2543, "length_m": 0.8168}
CONTACT_S = (.0003, .00045, .0006, .0008, .001, .0012, .0015, .0018)
DT, STEP, SPAN = 2e-5, 1e-4, .0055


def loads(tuned=TUNED):
    """{contact time: [step][toe, up, out][load]}: g at the sensor for 1 N s into the middle of the face, the same per mm
    toward the toe and per mm up the face, and for 1 N s along the face (up, toe)."""
    m, c, inertia = sm.head()
    kg = m + tuned["extra_kg"]
    club = sm.Club((kg, c + np.array(tuned["balance_moved_mm"]) / 1000 @ sm.FRAME, inertia * tuned["twist_resistance"] * kg / m),
                   length=tuned["length_m"], shaft_kg=tuned["shaft_kg"], stiff=tuned["shaft_stiffness"])
    into, at = -sm.OUTW, sm.FACE - club.end
    push = [np.hstack(p) for p in ((into, np.cross(at, into)), (0 * into, np.cross(sm.TOE / 1000, into)), (0 * into, np.cross(sm.UP / 1000, into)),
                                   (sm.UP, np.cross(at, sm.UP)), (sm.TOE, np.cross(at, sm.TOE)))]
    keep = club.w < 2 * np.pi * 4000
    w, shape, z, t = club.w[keep], club.modes[:6][:, keep], tuned["damping"], np.arange(0, SPAN, DT)
    s = np.sqrt(1 - z * z)
    ring = np.exp(-z * w * t[:, None]) * (np.cos(s * w * t[:, None]) - z / s * np.sin(s * w * t[:, None]))
    arm = sm.CHIP - club.end
    chip = shape[:3] + np.cross(shape[3:].T, arm).T
    speed = np.einsum("cm,tm,ml->tcl", sm.FRAME @ chip, ring, np.stack([shape.T @ p for p in push], 1))
    b, a = butter(2, tuned["filter_hz"] * 2 * DT)
    out = {}
    for tc in CONTACT_S:
        n = round(tc / DT)
        pulse = np.sin(np.pi * (np.arange(n) + .5) / n)
        v = lfilter(pulse / pulse.sum(), [1.0], speed, axis=0)
        out[tc] = lfilter(b, a, np.diff(v, axis=0, prepend=0 * v[:1]) / DT / 9.80665, axis=0)[::round(STEP / DT)]
    return out


def main():
    y = loads()
    OUT.write_text(json.dumps({
        "note": "Written by web/tools/shock_model.py; don't edit by hand. Tuned on 30 real hits; 'marks' comes from web/tools/shock_marks.py.",
        "heads": ["v2.2"], "tuned": TUNED, "friction": TUNED["friction"], "step_ms": STEP * 1000, "contact_ms": [round(tc * 1000, 2) for tc in CONTACT_S],
        "cols": ["acceleration along toe, up, out (g)"], "per": ["N s on the middle", "N s mm toward the toe", "N s mm up the face", "N s up along the face", "N s toward the toe along the face"],
        "loads": [[[[float(f"{v:.4g}") for v in row] for row in x] for x in y[tc]] for tc in CONTACT_S]}, separators=(",", ":")) + "\n", encoding="utf-8")
    print(OUT, f"{OUT.stat().st_size / 1000:.0f} kB")


if __name__ == "__main__":
    main()
