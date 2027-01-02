#!/usr/bin/env python3
"""Writes test/fixtures/after_cases.json (one of them as if it had hit a ball, carried on by web/swinglab/after.py, for lib/logic/after.dart) and replay_cases.json: the club's turn through the made-up swings of web/test/swingpath_cases.json, as the
website works it out for its 3D replay (web/orient.py, web/swinglab/v2pages.py). test/orientation_test.dart holds
lib/logic/orientation.dart to it. Run it after a change to either.

    python3 app/swing_lab_app/tool/replay_cases.py        (needs GPP_PROJECT, as the website's tests do)
"""
import json
import math
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(APP.parents[1] / "web"), str(APP.parents[1] / "logger")]
import project_paths  # noqa: E402
sys.path += [str(project_paths.PROJECT / d) for d in ("tools", "analysis")]
import orient  # noqa: E402
from swinglab import after as goes_on  # noqa: E402
from swinglab.v2pages import _move  # noqa: E402

EVERY = 40                                     # of the track's points: enough to hold the whole of it


def after_case(c):
    """A swing without a hit, cut off at contact and its gyro shaken for 25 ms from there, with a small model made from the swing itself."""
    i, path = c["in"], dict(c["out"], hit=True)
    at = path["contact_ms"]
    events = dict(address_start=i["address_ms"], takeaway=i["takeaway_ms"], top=i["top_ms"], impact=at, finish=None)
    whole, cut = [orient.orientation(rows, events, i["bias"], lie_deg=62.5, mount=(i["shaft"], i["face"]), source="cal") for rows in (i["rows"], [r for r in i["rows"] if r[0] <= at + 0.01])]
    for o in (whole, cut):
        _move(o, path, None)
    own = [(g or [0] * 6) + (h or [0] * 3) for g, h in zip(goes_on.grid(i["rows"], i["bias"], at), goes_on.hands(whole, at))]
    model = dict(head="made up", rest=0.001, mean=[round(v, 4) for row in own for v in row],
                 shapes=[[round(0.05 * math.sin((m + 1) * k * 0.37 + m), 4) for k in range(9 * goes_on.N)] for m in range(3)])
    goes_on._MODEL[:] = [model]
    shaken = [[r[0], *(v + 900 * (-1) ** n for v in r[1:4]), *r[4:]] if at < r[0] < at + 25 else r for n, r in enumerate(i["rows"])]
    return dict(name=c["name"], model=model, shaken=dict(until=at + 25, by=900), says=goes_on.after(cut, path, shaken, i["bias"], "made up"))


def main():
    out = []
    for c in json.loads((APP.parents[1] / "web" / "test" / "swingpath_cases.json").read_text(encoding="utf-8")):
        i, path = c["in"], c["out"]
        for how in ("cal", "nominal"):
            events = dict(address_start=i["address_ms"], takeaway=i["takeaway_ms"], top=i["top_ms"], impact=path["contact_ms"], finish=None)
            end = path["end_ms"] if how == "cal" else None
            rows = i["rows"] if end is None else [r for r in i["rows"] if r[0] <= end + 0.01]
            o = orient.orientation(rows, events, i["bias"], lie_deg=62.5, mount=(i["shaft"], i["face"]) if how == "cal" else None, source="cal")
            _move(o, path if how == "cal" else None, end)
            n = len(o["t_ms"])
            pick = sorted({*range(0, n, EVERY), n - 1})
            out.append(dict(name=c["name"], how=how, events=events, end_ms=end, says=dict(
                n=n, axes={k: o["axes"][k] for k in ("up", "shaft", "face", "normal", "source")},
                at=[[k, o["t_ms"][k], o["q"][k], o["head_at"][k] if "head_at" in o else None] for k in pick])))
    cases = json.loads((APP.parents[1] / "web" / "test" / "swingpath_cases.json").read_text(encoding="utf-8"))
    (APP / "test" / "fixtures" / "after_cases.json").write_text(json.dumps([after_case(c) for c in cases if not c["out"]["hit"]], separators=(",", ":")) + "\n", encoding="utf-8")
    path = APP / "test" / "fixtures" / "replay_cases.json"
    path.write_text("[\n" + ",\n".join(json.dumps(c, separators=(",", ":")) for c in out) + "\n]\n", encoding="utf-8")
    print(f"{path.name}: {len(out)} cases, {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
