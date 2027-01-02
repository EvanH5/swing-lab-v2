#!/usr/bin/env python3
"""The swing path from a swing's clip: when it is read and kept (swinglab/pathvideo.py), what the pages get, and, where the programs it needs
are installed, that tools/path_video.py gets a known path back out of made-up pictures' places.

    python3 web/test/test_pathvideo.py
"""
import json
import math
import sys
import tempfile
import time
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WEB), str(WEB / "tools"), str(WEB.parent / "logger")]
import project_paths  # noqa: E402

sys.path += [str(project_paths.PROJECT / d) for d in ("tools", "analysis")]     # the scripts the server borrows
from swinglab import pathvideo as pv  # noqa: E402

FAILED = []


def check(name, ok, info=""):
    print(("ok    " if ok else "FAIL  ") + name, info)
    if not ok:
        FAILED.append(name)


def settled(session, swing):
    for _ in range(100):
        v = pv.video_path(session, swing)
        if v["state"] != "reading":
            return v
        time.sleep(0.02)
    return v


OWN = {"available": True, "path_deg": 8.0, "lean_off_deg": 1.5, "plane_way_deg": 5.0, "hit": False, "place": [0.0, 0.0, 0.1], "place_from": "hands", "from_ms": 100.0, "contact_ms": 300.0,
       "points": [[100.0, 0.0, 0.0, 0.0, 0.1, 0.2, 0.9], [300.0, 0.0, 0.0, 0.1, 0.1, 0.2, 0.9]], "plus_minus": {"path_deg": 3.0, "plane_deg": 1.5}}
with tempfile.TemporaryDirectory() as tmp:
    tmp, asked = Path(tmp), []
    (tmp / "s").mkdir()
    clips = {n: tmp / f"{n}.mov" for n in ("good", "front", "broken", "second")}
    for p in clips.values():
        p.write_bytes(b"clip")
    has = {1: ["good"], 2: ["front"], 3: ["broken"], 4: ["front", "second"]}
    says = {"good": {"path_deg": 5.0, "error_deg": 1.1, "place": [0.03, -0.12, 0.14]}, "front": {"why": "no turf mat in the picture"}, "broken": None, "second": {"path_deg": -2.0, "error_deg": 1.4}}

    def reads(clip, session, swing):
        asked.append(clip.stem)
        return says[clip.stem]
    real, pv._read = pv._read, reads
    pv.KEPT, pv.NEEDS = tmp / "path_video.json", ()
    pv.safe_session = lambda s: tmp / s if (tmp / s).is_dir() else None
    pv.session_clip_files = lambda s: has
    pv.media_path = lambda rel: clips.get(rel)

    check("no clip: the club's path stands", pv.video_path("s", 9) == {"state": "none"} and pv.video_path("gone", 1) == {"state": "none"})
    first = pv.with_video(OWN, "s", "1")
    check("until the clip is read the page has the club's path", first["path_deg"] == 8.0 and first["path_from"] == "club" and first["video"] == {"state": "reading"}, first)
    settled("s", 1)
    p = pv.with_video(OWN, "s", 1)
    check("then the video's, with its own error, and the club's beside it", p["path_deg"] == 5.0 and p["path_from"] == "video" and p["club_path_deg"] == 8.0
          and p["plus_minus"]["path_deg"] == 1.1 and p["plus_minus"]["club_path_deg"] == 3.0, p)
    check("the points pass where the video saw the head, and start where they did", p["place_from"] == "video" and p["points"][1] == [300.0, 0.03, -0.12, 0.14, 0.1, 0.2, 0.9] and p["points"][0] == OWN["points"][0], p["points"])
    hit = pv.with_video({**OWN, "hit": True, "place_from": "ball"}, "s", 1)
    check("a hit stays at the ball", hit["path_from"] == "video" and hit["place_from"] == "ball" and hit["points"] == OWN["points"])
    check("the replay's directions stay what they were", p["path_deg"] + p["lean_off_deg"] == 9.5 and p["plane_way_deg"] + p["lean_off_deg"] == 6.5, p)
    check("the club's answer itself isn't changed", OWN["path_deg"] == 8.0 and OWN["plus_minus"] == {"path_deg": 3.0, "plane_deg": 1.5})
    check("a clip from the front: why, and the club's path", settled("s", 2) == {"state": "no", "why": says["front"]["why"]} and pv.with_video(OWN, "s", 2)["path_deg"] == 8.0)
    settled("s", 4)
    check("a second clip of the swing is tried too", settled("s", 4).get("path_deg") == -2.0)
    check("a clip that broke the reading says so", settled("s", 3)["state"] == "no")
    at = {"a": {"session": "s", "swing": 1}, "b": {"session": "s", "swing": "2"}, "c": {"session": "s", "swing": 9}}
    check("the phone gets them by recording, and nothing of one the Mac hasn't", pv.for_phone({"sha256": ["a", "b", "c", "d"]}, at) == ({"ok": True, "paths": {
        "a": {"state": "yes", **says["good"]}, "b": {"state": "no", "why": says["front"]["why"]}, "c": {"state": "none"}}}, 200))
    check("a question it can't read is refused", all(pv.for_phone(b, at)[1] == 400 for b in ({}, {"sha256": "a"}, {"sha256": [1]}, {"sha256": ["a"] * 201})))
    pv._read = lambda clip, session, swing: {"version": pv.VERSION, "why": "no mat", "front_ms": 2301.5} if swing == 21 else {"version": pv.VERSION, "path_deg": 1.0, "error_deg": 1.0, "contact_ms": 2298.0}
    for k in (21, 22):
        has[k], clips[f"m{k}"] = [f"m{k}"], tmp / f"m{k}.mov"
        clips[f"m{k}"].write_bytes(b"clip")
        settled("s", k)
    got = pv.for_phone({"sha256": ["a", "b"]}, {"a": {"session": "s", "swing": 21}, "b": {"session": "s", "swing": 22}})[0]["paths"]
    check("the phone hears when the club met the ball in the clip", got == {"a": {"state": "no", "why": "no mat", "front_ms": 2301.5}, "b": {"state": "yes", "path_deg": 1.0, "error_deg": 1.0, "contact_ms": 2298.0}}, got)
    pv._read = reads
    n = len(asked)
    pv._kept = None                                              # as after a restart
    pv._failed.clear()
    check("each clip is read once, also after a restart", settled("s", 1)["path_deg"] == 5.0 and len(asked) == n and sorted(asked) == ["broken", "front", "good", "second"], asked)
    check("but one that broke is tried again", settled("s", 3)["state"] == "no" and len(asked) == n + 1, asked)
    clips["good"].write_bytes(b"another clip")
    check("a new clip in its place is read", pv.video_path("s", 1)["state"] == "reading" and settled("s", 1)["path_deg"] == 5.0 and len(asked) == n + 2, asked)
    check("no path of the club's own: nothing to add", pv.with_video({"available": False, "why": "x"}, "s", 1) == {"available": False, "why": "x"} and pv.with_video(None, "s", 1) is None)
    order, gate = [], __import__("threading").Event()
    pv._read = lambda clip, session, swing: (gate.wait(5), order.append(swing), {"path_deg": 1.0, "error_deg": 1.0})[2]
    has.update({n: [f"q{n}"] for n in (11, 12, 13, 14)})
    for n in (11, 12, 13, 14):
        clips[f"q{n}"] = tmp / f"q{n}.mov"
        clips[f"q{n}"].write_bytes(b"clip")
        pv.video_path("s", n)
        time.sleep(0.05)
    pv.video_path("s", 12)                                       # the page that is open asks again
    gate.set()
    [settled("s", n) for n in (11,)]
    for _ in range(100):
        time.sleep(0.02 * (len(order) < 4))
    check("the swing whose page keeps asking is read next", order[:2] == [11, 12] and len(order) == 4, order)
    pv.NEEDS = ("a_program_that_is_not_there",)
    check("without the programs it needs the club's path stands, and the page says why", "opencv" in pv.video_path("s", 1)["why"] and pv.with_video(OWN, "s", 1)["path_from"] == "club")
    check("on the phone it is the Mac that needs them", "this computer" not in pv.for_phone({"sha256": ["a"]}, at)[0]["paths"]["a"]["why"])
    pv._read = real
    try:
        import cv2, scipy  # noqa: E401,F401
        check("a real call of the reading answers, with why there's no path", "no recording" in (pv._read(clips["good"], tmp / "s", 1) or {}).get("why", ""))
    except ImportError:
        check("the reading can't start: nothing breaks", pv._read(clips["good"], tmp / "s", 1) is None)

try:
    import numpy as np
    import path_video as tool
except ImportError as e:
    print("skip  the reading itself:", e)
else:
    cam = {"f": 1336.0, "C": np.array([-3.5, .95, 1.05]), "r": np.array([.02, 0, 0])}
    tilt = math.radians(-.4)
    cam.update(tape=np.array([.61, .7, 0]), turn=np.array([[math.cos(tilt), -math.sin(tilt), 0], [math.sin(tilt), math.cos(tilt), 0], [0, 0, 1.]]))
    P = np.random.default_rng(1).uniform([0, 0, 0], [1.2, 1.5, .5], (20, 3))
    d = tool.ray(tool.project(P, cam), cam)
    check("a place in the picture leads back to the place", np.allclose(np.cross(P - cam["C"], d) / np.linalg.norm(P - cam["C"], axis=1)[:, None], 0, atol=1e-6))
    t = np.arange(-120, 60, .5)
    for own, hit in ((6.0, False), (-5.0, False), (3.0, True)):
        a, s = math.radians(own), .034 * t
        round_ = np.c_[1.5 * np.sin(s / 1.5) * math.cos(a), -1.5 * np.sin(s / 1.5) * math.sin(a) - .75 * (1 - np.cos(s / 1.5)) * -1, 1.3 * (1 - np.cos(s / 1.5)) - .01 * s]
        C = {"t": t, "green": round_, "body": round_ + [0, 0, .01], "face": round_ + [.01, 0, 0], "hit": hit}
        for off in (0, 3.0, -4.0):                               # how far the club's own way is turned from the tape
            q = np.r_[107.3, -.02, -.06, .07, math.radians(off), .004, -.01]
            at = np.arange(0, 60) * 1000 / 240
            rows, H = np.zeros(60), []
            for _ in range(4):                                   # the picture is taken row by row
                uv = tool.project(tool.laid(C, "green", at + rows - q[0], q, cam), cam)
                rows = (uv[:, 1] - 540) / 1080 * tool.READOUT
            H = np.c_[np.arange(60), uv, np.ones(60)][(at - q[0] > -50) & (at - q[0] < (-1 if hit else 24))]
            H[:, 1:3] += np.random.default_rng(2).normal(0, .2, (len(H), 2))
            low = int(H[np.argmax(H[:, 2]), 0])
            got, _, rms, _ = tool.fit(C, H, np.zeros((0, 3)), at, low, cam, (q[0], .4) if hit else None)
            rest = np.array([-.012, .004, .012])
            C["rest"], a_, b_ = rest, math.cos(got[4]), math.sin(got[4])
            green = np.array([[a_, -b_, 0], [b_, a_, 0], [0, 0, 1.]]) @ rest + [-.05, -.01, tool.SOLED]       # the club at address, 5 cm behind the cross
            at_ = tool.passed(C, got, cam, tool.project(np.array([green]) @ cam["turn"].T + cam["tape"], cam)[0])
            face = tool.laid(C, "face", np.array([0.]), got, {**cam, "turn": np.eye(3), "tape": np.zeros(3)})[0] - [-.05, -.01, tool.SOLED]
            check("where the head passed, from its place at address in the picture", np.allclose(at_, [a_ * face[0] + b_ * face[1], -b_ * face[0] + a_ * face[1], face[2]], atol=1e-4), at_.round(3))
            want, have = tool.way(C, q, cam)[0], tool.way(C, got, cam)[0]
            check(f"a club path of {own:+.0f} turned {off:+.0f}{', a hit' if hit else ''}: read back within 0.8 deg", abs(want - have) < .8 and rms < .5, (round(want, 2), round(have, 2)))
    try:
        tool.mat(np.full((1080, 1920, 3), 120, np.uint8))
        check("a picture without the mat gives no path", False)
    except tool.No as e:
        check("a picture without the mat gives no path", True, e)

print("RESULT:", "all passed" if not FAILED else "FAIL " + "; ".join(FAILED))
sys.exit(1 if FAILED else 0)
