#!/usr/bin/env python3
"""Made-up 240 fps clips of a hit with everything about them known, to test the shot video (static/video/shottrack.js and
swinglab/shotvideo.py) before real clips exist.

    python3 web/tools/shot_clips.py <out folder> [clips, 4] [seed, 1] [--view behind|face-on] [--long] [--vp9]

needs numpy, ffmpeg, the project folder (the head's CAD and analysis/v2_monte_carlo.py) and make -C firmware/swing_lab_v2/test all

Each clip is one simulated swing of the printed v2.2 head B (swing_sim.py, with sensor errors), drawn as an iPhone would film
it: a camera on a tripod 2.4 to 3.6 m away, not quite level or square, 26 mm lens, one frame in five missing, motion blur,
the sensor read out row by row, noise, compression, a golfer's legs and arms, shadows and a bright line on the ground.
clip_NN.mp4 (slowed down 4 times, like an iPhone's), clip_NN.csv (the club's recording), clip_NN.json (the truth).
--long starts at address, for the takeaway and top picks. --vp9 is for browsers without H.264.
"""
import argparse
import contextlib
import io
import json
import math
import os
import random
import struct
import subprocess
import sys
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
WEB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WEB.parent / "logger"), str(WEB.parent / "firmware" / "swing_lab_v2" / "test" / "sim")]
import numpy as np  # noqa: E402
from project_paths import PROJECT  # noqa: E402

sys.path.append(str(PROJECT / "analysis"))
import swing_sim  # noqa: E402
import v2_monte_carlo as mc  # noqa: E402

CAD = PROJECT / "hardware" / "cad" / "v2.2 mockup"
W, H, FPS, R = 1920, 1080, 239.76, 0.02135              # R: a ball's radius, m
FOCAL = 26 / 36 * W                                     # px: the iPhone 15's main camera
READOUT = 3.8e-3                                        # s from the first row to the last (assumed; the fit doesn't know it)
GAPS = (1, 2, 3, 4), (.725, .04, .20, .035)             # frames to the next one kept: a real iPhone 15 clip (2026-11-12)
SUB = 7                                                 # pictures averaged into one exposure


def stl(path):
    d = path.read_bytes()
    n = struct.unpack_from("<I", d, 80)[0]
    return np.frombuffer(d, np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]), n, 84)["v"].reshape(-1, 3, 3).astype(float)


def skin(tri, n, rng):
    """n points spread evenly over the triangles, and their normals."""
    c = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    area = np.linalg.norm(c, axis=1)
    k = rng.choice(len(tri), n, p=area / area.sum())
    a, b = rng.random((2, n, 1))
    a, b = np.where(a + b > 1, 1 - a, a), np.where(a + b > 1, 1 - b, b)
    return tri[k, 0] + a * (tri[k, 1] - tri[k, 0]) + b * (tri[k, 2] - tri[k, 0]), c[k] / np.maximum(area[k], 1e-12)[:, None]


def club_skin(rng):
    """Points and normals of the club from the middle of the face, m, axes as swing_sim's world at address; part: 0 head, 1 cover, 2 shaft."""
    fr = json.loads((CAD / "head_7iron_v2.2_B.json").read_text())
    P, N, part = [], [], []
    for i, f in enumerate(fr["parts"]):
        cover = f.startswith("cover")
        p, n = skin(stl(CAD / f), 26000, rng)
        P.append(p); N.append(n); part.append(np.full(len(p), int(cover)))
    d, o = np.array(fr["shaft_axis_dir"]), np.array(fr["shaft_axis_point"])
    d = d / np.linalg.norm(d)
    e = np.cross(d, [0, 1, 0]); e /= np.linalg.norm(e)
    s, th = rng.uniform(55, 940, 36000), rng.uniform(0, 2 * np.pi, 36000)
    n = np.cos(th)[:, None] * e + np.sin(th)[:, None] * np.cross(d, e)
    P.append(o + s[:, None] * d + 4.7 * n); N.append(n); part.append(np.full(len(s), 2))
    P, N = (np.concatenate(P) - np.array(fr["face_centre"])) / 1000, np.concatenate(N)
    turn = lambda v: np.stack([v[:, 1], -v[:, 0], v[:, 2]], 1)
    return turn(P), turn(N), np.concatenate(part)


def matrix(q):
    return np.array([swing_sim.qrot(q, e) for e in ([1, 0, 0], [0, 1, 0], [0, 0, 1])]).T


class Camera:
    """Looks along `look` (level), tipped down by `pitch` and rolled by `roll`."""

    def __init__(c, at, look, pitch, roll, f):
        fwd = np.array([*look, 0.0]) / np.hypot(*look)
        right, up = np.cross(fwd, [0, 0, 1]), np.array([0, 0, 1.0])
        z = fwd * math.cos(pitch) - up * math.sin(pitch)
        y = -(up * math.cos(pitch) + fwd * math.sin(pitch))            # image y runs down
        x, y = right * math.cos(roll) + y * math.sin(roll), y * math.cos(roll) - right * math.sin(roll)
        c.at, c.R, c.f = np.array(at, float), np.stack([x, y, z]), f

    def see(c, p):
        q = (np.asarray(p, float) - c.at) @ c.R.T
        z = np.maximum(q[..., 2], .05)
        return np.stack([W / 2 + c.f * q[..., 0] / z, H / 2 + c.f * q[..., 1] / z], -1), z

    def when(c, t, p_of_t):
        """The moment this camera's rows reach a thing that moves as p_of_t, for a frame that starts at t."""
        x = t
        for _ in range(3):
            x = t + float(np.clip(c.see(p_of_t(x))[0][1] / H, 0, 1)) * READOUT
        return x


def blob(shape, scale, rng):
    """Smooth noise about 0, sd 1."""
    a = rng.normal(size=(shape[0] // scale + 3, shape[1] // scale + 3))
    y, x = np.arange(shape[0]) / scale, np.arange(shape[1]) / scale
    i, j, fy, fx = y.astype(int), x.astype(int), (y % 1)[:, None], x % 1
    return (a[i][:, j] * (1 - fx) + a[i][:, j + 1] * fx) * (1 - fy) + (a[i + 1][:, j] * (1 - fx) + a[i + 1][:, j + 1] * fx) * fy


def scene(cam, ground, rng, sun):
    """The still part of the picture: ground, what's behind it, a line on the ground."""
    v, u = np.mgrid[0:H, 0:W]
    ray = np.stack([(u - W / 2) / cam.f, (v - H / 2) / cam.f, np.ones((H, W))], -1).reshape(-1, 3) @ cam.R
    down = np.minimum(ray[:, 2], -1e-4)
    k = (ground - cam.at[2]) / down
    gx, gy = cam.at[0] + ray[:, 0] * k, cam.at[1] + ray[:, 1] * k
    level = rng.uniform(70, 130)
    grass = blob((H, W), 2, rng) * rng.uniform(4, 13) + blob((H, W), 40, rng) * 7 + blob((H, W), 160, rng) * 6
    back = blob((H, W), 9, rng) * 14 + blob((H, W), 70, rng) * 25 + rng.uniform(80, 150)
    far = (ray[:, 2] > -.02) | (k > 25)
    g = np.where(far.reshape(H, W), back, level + grass)
    at = rng.uniform(.16, .5) * rng.choice([-1, 1])                    # the edge of the mat: a pale line
    line = (np.abs(gy - at) < .02) & ~far
    g = np.where(line.reshape(H, W), 185 + grass * .3, g)
    tint = np.array([.86, 1.05, .72]) if rng.random() < .7 else np.array([1, 1, 1.02])
    return np.clip(g[..., None] * tint, 0, 255).astype(np.uint8)


def paint(img, x0, y0, alpha, rgb):
    """Lays rgb (h, w, 3) with alpha (h, w) over img at x0, y0."""
    h, w = alpha.shape
    X0, Y0, X1, Y1 = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if X1 <= X0 or Y1 <= Y0:
        return
    a = alpha[Y0 - y0:Y1 - y0, X0 - x0:X1 - x0, None]
    c = rgb[Y0 - y0:Y1 - y0, X0 - x0:X1 - x0] if rgb.ndim == 3 else rgb
    roi = img[Y0:Y1, X0:X1]
    roi[:] = np.clip(roi * (1 - a) + c * a + .5, 0, 255).astype(np.uint8)


def capsule(img, a, b, r, shade):
    """A limb: a thick line from a to b (px)."""
    lo, hi = np.floor(np.minimum(a, b) - r - 2).astype(int), np.ceil(np.maximum(a, b) + r + 2).astype(int)
    lo, hi = np.maximum(lo, 0), np.minimum(hi, [W, H])
    if (hi <= lo).any():
        return
    x, y = np.arange(lo[0], hi[0], dtype=np.float32), np.arange(lo[1], hi[1], dtype=np.float32)[:, None]
    d = b - a
    k = np.clip(((x - a[0]) * d[0] + (y - a[1]) * d[1]) / max(1e-6, d @ d), 0, 1)
    dist = np.hypot(x - a[0] - k * d[0], y - a[1] - k * d[1])
    paint(img, lo[0], lo[1], np.clip(r - dist + .5, 0, 1), np.asarray(shade, np.float32))


def draw_points(img, cam, poses, P, N, tone, sun, ss=2):
    """The club at each pose of one exposure, averaged. poses: [(R, at)]."""
    seen = [cam.see(P @ M.T + at) for M, at in poses]
    uv = np.stack([s[0] for s in seen])
    inside = (uv[..., 0] > -40) & (uv[..., 0] < W + 40) & (uv[..., 1] > -40) & (uv[..., 1] < H + 40)
    if inside.sum() < 50:
        return
    lo, hi = np.floor(uv[inside].min(0)).astype(int) - 2, np.ceil(uv[inside].max(0)).astype(int) + 3
    w, h = hi - lo
    if w * h > 500000:
        ss = 1
    acc, cov = np.zeros((h, w), np.float32), np.zeros((h, w), np.float32)
    for (xy, z), ok, (M, _) in zip(seen, inside, poses):
        light = np.clip((N @ M.T) @ sun, 0, 1)
        c = (tone * (.45 + .6 * light))[ok]
        i = ((xy[ok] - lo) * ss).astype(int)
        flat = i[:, 1] * (w * ss) + i[:, 0]
        o = np.argsort(-z[ok], kind="stable")                         # far first: the nearest point is written last
        val, hit = np.zeros(h * w * ss * ss, np.float32), np.zeros(h * w * ss * ss, np.float32)
        val[flat[o]], hit[flat[o]] = c[o], 1
        val, hit = val.reshape(h * ss, w * ss), hit.reshape(h * ss, w * ss)
        fill = np.zeros_like(hit); fv = np.zeros_like(val)             # close pinholes from the four neighbours
        fill[1:-1, 1:-1] = hit[:-2, 1:-1] + hit[2:, 1:-1] + hit[1:-1, :-2] + hit[1:-1, 2:]
        fv[1:-1, 1:-1] = val[:-2, 1:-1] + val[2:, 1:-1] + val[1:-1, :-2] + val[1:-1, 2:]
        hole = (hit == 0) & (fill >= 3)
        val[hole], hit[hole] = fv[hole] / fill[hole], 1
        acc += val.reshape(h, ss, w, ss).mean((1, 3)); cov += hit.reshape(h, ss, w, ss).mean((1, 3))
    a = cov / len(poses)
    g = np.where(cov > 0, acc / np.maximum(cov, 1e-6), 0)
    paint(img, lo[0], lo[1], a, np.repeat(g[..., None], 3, 2))


def draw_ball(img, cam, places, rgb, sun):
    uv, z = cam.see(np.array(places))
    r = cam.f * R / z
    lo, hi = np.floor((uv - r[:, None]).min(0)).astype(int) - 2, np.ceil((uv + r[:, None]).max(0)).astype(int) + 3
    if (hi < 0).any() or lo[0] > W or lo[1] > H or (hi - lo).max() > 900:
        return
    s = cam.R @ sun                                                    # the sun in the picture's axes
    x, y = np.arange(lo[0], hi[0]) + .5, np.arange(lo[1], hi[1])[:, None] + .5
    A, S = np.zeros((hi[1] - lo[1], hi[0] - lo[0]), np.float32), np.zeros((hi[1] - lo[1], hi[0] - lo[0]), np.float32)
    for (cx, cy), rr in zip(uv, r):
        dx, dy = (x - cx) / rr, (y - cy) / rr
        q = dx * dx + dy * dy
        a = np.clip((1 - np.sqrt(q)) * rr + .5, 0, 1)
        nz = -np.sqrt(np.clip(1 - q, 0, 1))
        S += a * (.62 + .38 * np.clip(dx * s[0] + dy * s[1] + nz * s[2], 0, 1)); A += a
    shade = (S / np.maximum(A, 1e-6))[..., None] * rgb
    paint(img, lo[0], lo[1], A / len(places), shade)


def shadow(img, cam, pts, sun, ground, dark):
    """What pts (world, m) keep the sun off, on the ground."""
    k = (pts[:, 2] - ground) / sun[2]
    p = pts - k[:, None] * sun
    p[:, 2] = ground
    uv, _ = cam.see(p)
    ok = (uv[:, 0] > 1) & (uv[:, 0] < W - 2) & (uv[:, 1] > 1) & (uv[:, 1] < H - 2)
    if ok.sum() < 30:
        return
    uv = uv[ok]
    lo, hi = np.floor(uv.min(0)).astype(int) - 1, np.ceil(uv.max(0)).astype(int) + 2
    w, h = hi - lo
    if w * h > 900000:
        return
    m = np.zeros((h, w), np.float32)
    i = (uv - lo).astype(int)
    m[i[:, 1], i[:, 0]] = 1
    for ax in (0, 1):
        m = np.maximum(m, np.maximum(np.roll(m, 1, ax), np.roll(m, -1, ax)))
    for ax in (0, 1):
        m = (m + np.roll(m, 1, ax) + np.roll(m, -1, ax)) / 3
    paint(img, lo[0], lo[1], m * dark, np.zeros(3, np.float32))


def swing(r, folder, name, kind, build):
    """One simulated swing with a hit: its Swing, truth and strike. Writes the club's recording and calibration."""
    base, motion, _, seed = mc.draw_swing(r)
    toe, high = max(-24, min(20, r.gauss(-2, 9))), max(-12, min(12, r.gauss(-1, 6)))
    strike = (toe, high, r.uniform(.3, .5), r.uniform(.7, 1.8))
    fixed = [*mc.args(build["mount"]), f"--seed-sensor={build['seed-sensor']}", "--sensor-errors=1"]
    keep, real = {}, swing_sim.simulate
    swing_sim.simulate = lambda a: keep.setdefault("r", real(a))
    was = sys.argv
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            sys.argv = ["x", "--head", "v2.2", "--name", name + "_cal", "--out", str(folder), "--mode=v2cal", *fixed, f"--cal-level-deg={build['level']}"]
            swing_sim.main()
            keep.clear()
            sys.argv = ["x", "--head", "v2.2", "--name", name, "--out", str(folder), *mc.args(base), *mc.args(motion), *fixed, f"--seed={seed}",
                        "--strike=" + ",".join(f"{v:.4f}" for v in strike)]
            swing_sim.main()
    finally:
        swing_sim.simulate, sys.argv = real, was
    truth = json.loads((folder / f"{name}_truth.json").read_text())
    return keep["r"][0], truth, strike


def make(job):
    folder, i, seed, view, long, vp9 = job
    r, rng = random.Random(seed * 7919 + i), np.random.default_rng(seed * 7919 + i)
    name, kind = f"clip_{i:02d}", r.choice(["foam", "real"])
    s, truth, strike = swing(r, folder, name, kind, mc.draw_build(r))
    P, N, part = club_skin(rng)
    t0 = s.t_imp
    pose = lambda t: s.pose(t)
    q, face = pose(t0)
    M, face = matrix(q), np.array(face)
    toe, out = M @ np.array(s.toe0), M @ np.array(s.face0)
    up = np.cross(out, toe) if np.cross(out, toe)[2] > 0 else np.cross(toe, out)
    ball = face + toe * strike[0] / 1000 + up * strike[1] / 1000 + out * R
    ground = ball[2] - R - r.uniform(0, .02)                          # some are teed up a little
    # the ball: a foam one is slow and soon slower
    speed = truth["speed"]["at_impact_mps"] * (r.uniform(.75, 1.0) if kind == "foam" else r.uniform(1.15, 1.4))
    launch, start = math.radians(r.uniform(12, 28)), math.radians(r.gauss(0, 2.5))       # start: + right
    v = speed * np.array([math.cos(launch) * math.cos(start), -math.cos(launch) * math.sin(start), math.sin(launch)])
    drag = (.5 * 1.2 * math.pi * R * R) * (.55 / .010 if kind == "foam" else .25 / .0459)
    fl = [(0.0, ball.copy(), v.copy())]
    while fl[-1][0] < .4:
        t, p, u = fl[-1]
        a = -drag * np.linalg.norm(u) * u - [0, 0, 9.81]
        fl.append((t + .0005, p + u * .0005, u + a * .0005))
    ft, fp = np.array([x[0] for x in fl]), np.array([x[1] for x in fl])
    where = lambda t: ball if t <= t0 else np.array([np.interp(t - t0, ft, fp[:, k]) for k in range(3)])
    # the camera
    far, high, f = r.uniform(2.4, 3.6), r.uniform(.2, .7), FOCAL * r.gauss(1, .03)
    off, roll = math.radians(r.gauss(0, 1.2 if view == "behind" else 3)), math.radians(r.gauss(0, .5))
    if view == "behind":
        at = ball + [-far * math.cos(off), far * math.sin(off), high]
        aim = math.radians(r.gauss(0, 3))
        look = (math.cos(aim), math.sin(aim))
    else:
        at = ball + [far * math.sin(off) + r.uniform(0, .5), -far * math.cos(off), high]
        aim = math.radians(r.gauss(0, 2))
        look = (math.sin(aim), math.cos(aim))
    cam = Camera(at, look, math.radians(r.uniform(-1, 9)), roll, f)
    a = math.radians(r.uniform(0, 360))
    sun = np.array([math.cos(a) * .6, math.sin(a) * .6, .8])
    sun /= np.linalg.norm(sun)
    open_s = 1 / math.exp(r.uniform(math.log(1000), math.log(4000)))
    # frames
    first = t0 - (.45 if not long else t0 - .1)
    grid, k = [], 0
    last = int((t0 + (.22 if not long else .45) - first) * FPS)
    k = 0
    while k <= last:
        grid.append(k)
        k += int(rng.choice(GAPS[0], p=GAPS[1]))
    keep = set(grid)
    shift = r.uniform(0, 1 / FPS)
    still = scene(cam, ground, rng, sun)
    head_tone, cover_tone = r.choice([(60, 45), (185, 70), (120, 60), (210, 190)])
    tone = np.array([head_tone, cover_tone, 150.0])[part]
    rgb = np.array([245, 245, 240.0]) if kind == "real" or r.random() < .4 else np.array([240, 225, 90.0])
    grain = np.clip(rng.normal(0, r.uniform(1.5, 4), (H + 200, W + 200, 1)), -20, 20).astype(np.int16)
    skinny = P[rng.choice(len(P), 9000)]
    legs = [np.array([x, .78, ground]) + ball * [1, 1, 0] for x in (-.22, .22)]
    codec = ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-b:v", "0", "-crf", "30"] if vp9 else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21"]
    drop = "+".join(f"eq(n,{j})" for j in range(last + 1) if j not in keep) or "0"
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "60000/1001", "-i", "-", "-vf", f"select='not({drop})'",
                           "-fps_mode", "vfr", *codec, "-threads", "1", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(folder / f"{name}.mp4")], stdin=subprocess.PIPE)
    img, seen = still, []
    for j in range(last + 1):
        if j not in keep:
            ff.stdin.write(img)
            continue
        t = first + shift + j / FPS
        img = still.copy()
        th = cam.when(t, lambda x: np.array(pose(x)[1]))
        poses = []
        blur = SUB if abs(t - t0) < .12 else 1
        for e in range(blur):
            q, c = pose(th + (e + .5) / blur * open_s)
            poses.append((matrix(q), np.array(c)))
        mid = poses[len(poses) // 2]
        shadow(img, cam, skinny @ mid[0].T + mid[1], sun, ground, .45)
        bt = cam.when(t, where)
        bs = [where(bt + (e + .5) / SUB * open_s) for e in range(SUB)]
        ring = np.linspace(0, 2 * np.pi, 40)
        shadow(img, cam, np.concatenate([bs[SUB // 2] + R * k * np.stack([np.cos(ring), np.sin(ring), 0 * ring], 1) for k in (.2, .5, .8, 1)]), sun, ground, .45)
        # the golfer: legs that sway a little, arms down to the hands
        sway = .03 * math.sin(2 * math.pi * .7 * (t - t0))
        hip = ball * [1, 1, 0] + np.array([sway, .95, ground + .95])
        hands = mid[0] @ (np.array(s.shaft0) * s.L) + mid[1]
        chest = ball * [1, 1, 0] + np.array([sway, .72, ground + 1.35])
        px = lambda p: cam.see(p)
        body = [(legs[0], hip, .075, 55), (legs[1], hip, .075, 60), (hip, chest, .17, 140), (chest, hands, .05, 165)]
        for a_, b_, wide, shade in body:
            (ua, za), (ub, zb) = px(a_), px(b_)
            if za > .4 and zb > .4:
                capsule(img, ua, ub, cam.f * wide / ((za + zb) / 2), np.array([shade * 1.02, shade, shade * .96]))
        things = [(cam.see(bs[SUB // 2])[1], lambda: draw_ball(img, cam, bs, rgb, sun)), (cam.see(mid[1])[1], lambda: draw_points(img, cam, poses, P, N, tone, sun))]
        for _, d in sorted(things, key=lambda x: -x[0]):
            d()
        gy, gx = rng.integers(0, 200, 2)
        img = np.clip(img + grain[gy:gy + H, gx:gx + W], 0, 255).astype(np.uint8)
        ff.stdin.write(img)
        seen.append(dict(ms=round(1000 * j / FPS, 3), after_ms=round(1000 * (t - t0), 3), ball=[round(float(x), 2) for x in cam.see(bs[SUB // 2])[0]], face=[round(float(x), 2) for x in cam.see(mid[1])[0]]))
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError("ffmpeg failed")
    out = dict(view=view, kind=kind, fps=FPS, strike=dict(toe=strike[0], high=strike[1]), ball=dict(speed=speed, launch=math.degrees(launch), start=math.degrees(start)),
               club=dict(speed=truth["speed"]["at_impact_mps"], **truth["impact"]), impact_ms=1000 * (t0 - first - shift), sensor_impact_ms=1000 * t0, camera=dict(far=far, high=high, f=f, off=math.degrees(off), roll=math.degrees(roll)),
               open_ms=1000 * open_s, readout_ms=1000 * READOUT, tone=[head_tone, cover_tone], xl_offset=truth["sensor_bias"]["a"], frames=seen)
    (folder / f"{name}.json").write_text(json.dumps(out))
    return name


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("clips", type=int, nargs="?", default=4)
    ap.add_argument("seed", type=int, nargs="?", default=1)
    ap.add_argument("--view", choices=["behind", "face-on"])
    ap.add_argument("--long", action="store_true")
    ap.add_argument("--vp9", action="store_true")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    jobs = [(a.out, i, a.seed, a.view or ("behind", "face-on")[i % 2], a.long, a.vp9) for i in range(a.clips)]
    with Pool(min(len(jobs), os.cpu_count() or 1)) as pool:
        for n in pool.imap_unordered(make, jobs):
            print(n, flush=True)


if __name__ == "__main__":
    main()
