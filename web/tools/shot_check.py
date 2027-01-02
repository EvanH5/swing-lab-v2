#!/usr/bin/env python3
"""How well the shot video does on made-up clips (shot_clips.py): the numbers in README.md and behind what the pages say.

    python3 web/tools/shot_check.py <folder of clips> [-v]

Each clip goes the way a real one does: its recording through the board's own analysis (v2_cli), the pictures through
static/video/shottrack.js (in Node), both through swinglab/shotvideo.py. Prints how far off each number is, and how
often the truth lies inside the +- it gives. Needs node, ffmpeg and what shot_clips.py needs.
"""
import json
import os
import random
import subprocess
import sys
from multiprocessing.pool import ThreadPool
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WEB), str(WEB.parent / "logger")]
import headmodel  # noqa: E402
from swinglab import shotvideo as sv  # noqa: E402
from swinglab.common import CAD  # noqa: E402
from swinglab.v2swing import read_raw_v2  # noqa: E402

CLI = WEB.parent / "firmware" / "swing_lab_v2" / "test" / "build" / "v2_cli"
POSE = headmodel.pose_of_head(CAD, "v2.2")
MODEL = "v2.2 mockup/head_7iron_v2.2_B.json"
FELT = 4.5                      # mm, sd: how well strike.py places a hit (PM there is 95 %)
LEVER = POSE["in_sensor_axes"]["sensor_to_face_m"]


def club_of(folder, name, truth):
    """What the club itself says about a clip's swing."""
    o = json.loads(subprocess.run([CLI, "--head", "v2.2", "--cal", f"{folder}/{name}_cal.csv", "--board-align", "--sensor-to-face", ",".join(map(str, LEVER)),
                                   "--xl-offset", ",".join(map(str, truth["xl_offset"])), f"{folder}/{name}.csv"], capture_output=True, text=True).stdout or "{}")
    if not o.get("ok") or not o.get("ball"):
        return None
    scales, rows = read_raw_v2(folder / f"{name}.csv")
    ev = {k: (o["t"][k] if o["t"][k] >= 0 else None) for k in ("takeaway", "impact")}
    still = [r for r in rows if ev["takeaway"] - 650 < r[0] < ev["takeaway"] - 150]
    bias = [sum(r[1 + k] for r in still) / len(still) for k in range(3)]
    mo = sv.club_motion(rows, ev, bias, (tuple(o["shaft"]), tuple(o["face"])), LEVER, odr_hz=scales["odr_hz"], source="cal")
    return dict(motion=mo, rows=rows, impact=ev["impact"], speed=o["speed_c_impact"], path=o["path_deg"], attack=o["attack_deg"])


def one(folder, name, mesh):
    truth = json.loads((folder / f"{name}.json").read_text())
    club = club_of(folder, name, truth)
    if not club or "why" in club["motion"]:
        return dict(name=name, truth=truth, why="the club missed the swing")
    job = dict(clip=str(folder / f"{name}.mp4"), times=[f["ms"] for f in truth["frames"]], w=1920, h=1080, view=truth["view"], mesh=str(mesh),
               club=dict(t=club["motion"]["t"], turns=sv.turns(club["motion"]), speed=club["speed"], middle=headmodel.meta(CAD, MODEL)["face_centre"]))
    r = subprocess.run(["node", str(WEB / "tools" / "shot_track.mjs")], input=json.dumps(job), capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr)
    tr = json.loads(r.stdout)
    if "why" in tr:
        return dict(name=name, truth=truth, why=tr["why"])
    r = random.Random(name)                               # the hit's twist isn't in these recordings: strike_check.py's error instead
    felt = dict(toe=truth["strike"]["toe"] + r.gauss(0, FELT), high=truth["strike"]["high"] + r.gauss(0, FELT), sd=FELT)
    return dict(name=name, truth=truth, track=tr, felt=felt, clip=sv.solve(tr, club["motion"], club, truth["kind"]), both=sv.solve(tr, club["motion"], club, truth["kind"], felt))


def head_off(r):
    """The clubhead's places against the truth, px: how many, and the middle miss each way."""
    at = {f["ms"]: f["face"] for f in r["truth"]["frames"]}
    d = [(x + .5 - at[t][0], y + .5 - at[t][1]) for t, x, y in r["track"]["head"]]
    return f"{len(d)} head places, off " + " ".join(f"{a:+.0f},{b:+.0f}" for a, b in d)


def show(what, e, pm=None):
    e = sorted(abs(x) for x in e) if pm is None else e
    if not e:
        return print(f"   {what}: none")
    inside = "" if pm is None else f", inside its ± {sum(abs(x) <= p for x, p in zip(e, pm))} of {len(e)} (± {sorted(pm)[len(pm) // 2]:.1f})"
    a = sorted(map(abs, e))
    print(f"   {what}: half within {a[len(a) // 2]:.1f}, 9 of 10 within {a[int(len(a) * .9)]:.1f}, worst {a[-1]:.1f}{inside}")


def main():
    folder, loud = Path(sys.argv[1]), "-v" in sys.argv
    names = sorted(p.stem for p in folder.glob("clip_??.mp4")) + sorted(p.stem for p in folder.glob("clip_???.mp4"))
    fr, stls, _ = headmodel.resolve(CAD, MODEL)
    mesh = headmodel.mesh_file(CAD, folder / "mesh", MODEL)
    with ThreadPool(os.cpu_count()) as pool:
        res = pool.map(lambda n: one(folder, n, mesh), names)
    for view in sv.VIEWS:
        all_ = [r for r in res if r["truth"]["view"] == view]
        if not all_:
            continue
        ok = [r for r in all_ if "clip" in r and "why" not in r["clip"]]
        print(f"{view}: {len(ok)} of {len(all_)} clips worked out")
        for r in all_:
            t = r["truth"]
            if r not in ok:
                print(f"   {r['name']} ({t['kind']}): {r.get('why') or r['clip']}")
            elif loud:
                c, b, k = r["clip"], r["both"], r["clip"]["camera"]
                q = head_off(r)
                print(f"   {r['name']} {t['kind']:4} fit {c['fit']:.1f} ball {c['ball']['speed'] / t['ball']['speed'] * 100 - 100:+.1f}% launch {c['ball']['launch'] - t['ball']['launch']:+.1f} start {c['ball']['start'] - t['ball']['start']:+.1f} "
                      f"t0 {c['impact_ms'] - t['impact_ms'] + t['frames'][0]['ball'][1] / 1080 * t['readout_ms'] + t['open_ms'] / 2:+.2f} cam {k['far']:.2f}/{t['camera']['far']:.2f} {k['high']:.2f}/{t['camera']['high']:.2f}"
                      + (f" toe {c['strike']['toe'] - t['strike']['toe']:+.1f} high {c['strike']['high'] - t['strike']['high']:+.1f} | {b['strike']['toe'] - t['strike']['toe']:+.1f} {b['strike']['high'] - t['strike']['high']:+.1f} ({q}) club {c['club']['speed'] / t['club']['speed'] * 100 - 100:+.1f}%" if "strike" in c else f" no head {q}"))
        for what, get, true in (("ball speed, mph", lambda c: (c["ball"]["speed"] * sv.MPH, c["ball"]["pm"]["speed"] * sv.MPH), lambda t: t["ball"]["speed"] * sv.MPH),
                                ("launch, deg", lambda c: (c["ball"]["launch"], c["ball"]["pm"]["launch"]), lambda t: t["ball"]["launch"]),
                                ("start, deg", lambda c: (c["ball"]["start"], c["ball"]["pm"]["start"]), lambda t: t["ball"]["start"]),
                                ("club speed, mph", lambda c: "club" in c and (c["club"]["speed"] * sv.MPH, c["club"]["pm"] * sv.MPH), lambda t: t["club"]["speed"] * sv.MPH),
                                ("toe-heel, mm", lambda c: "strike" in c and (c["strike"]["toe"], c["strike"]["pm"]["toe"]), lambda t: t["strike"]["toe"]),
                                ("up-down, mm", lambda c: "strike" in c and (c["strike"]["high"], c["strike"]["pm"]["high"]), lambda t: t["strike"]["high"])):
            for which in ("clip", "both"):
                if which == "both" and what[-2:] != "mm":
                    continue
                g = [(get(r[which]), true(r["truth"])) for r in ok if get(r[which])]
                show(what + (" (with what the club felt)" if which == "both" else ""), [a[0] - t for a, t in g], [a[1] for a, _ in g])

if __name__ == "__main__":
    main()
