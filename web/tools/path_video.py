"""The swing path from a clip filmed from behind, down the target line, together with the club's own recording of that swing.

    python3 web/tools/path_video.py CLIP SESSION_FOLDER SWING        one line of JSON: path_deg and its error, or why not

Swing Lab runs it by itself (swinglab/pathvideo.py). It needs numpy, scipy and opencv-python-headless; nothing else of Swing Lab does.

What it does: the club knows the shape of the head's way and its timing well, but not where it was aimed. The clip shows where the head
was against the tape on the mat. So the way from the club is laid over the head in the clip, turned and moved until it fits, and read there.
  place()     the 48 x 60 in turf mat, the tape along the target line and the short tape across it give where the camera stood
  heads()     the green head in every frame, and the frame it is lowest in
  shadows()   in sun, its shadow on the turf, which tells how high it is
  flight()    the plastic ball's flight, which tells the moment of a hit
  fit()       when, where and how far turned the club's way fits best
  moment()    for any other clip of the phone app, filmed from the front: only when the club met the ball, by how much moves in the picture
The path is against the tape, the club's own is against where the face pointed at address.

Made on 36 swings of 2026-12-31 (one player, one club, one phone 15 ft behind at 4 ft, 240 fps, 16 in sun and 20 in shade); there is no
independent path to score it against yet. Distances in metres, times in ms. Mat: x along the target line, y to the left, z up, from its near right corner.
"""
import json
import math
import os
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1])]
import cv2                                                      # noqa: E402
import numpy as np                                              # noqa: E402
from scipy.optimize import least_squares                        # noqa: E402
from scipy.spatial.transform import Rotation                    # noqa: E402
from swinglab.pathvideo import VERSION                          # noqa: E402

W, L = 1.524, 1.2192                                            # the mat, across and along the target line
TAPE = 0.024                                                    # half of the tape's width
FOCAL = (1336, 12)                                              # px at 1920 wide, 240 fps: the phone's main camera in both rounds (1328 and 1344)
READOUT = 3.0                                                   # ms from a picture's first row to its last
COVER = np.array([-.0121, .0015, .0118])                        # sensor axes: the middle of the green the clip shows from behind
BODY = np.array([-.008, .002, .004])                            # the middle of what throws the shadow
SOLED = .0206                                                   # m the middle of the face is above the mat with the club at rest
SLOPE = (1.52, 1.22)                                            # deg the patio rises away from the camera and to the left, off the tape's frame
REACH = -.03                                                    # m from the short tape along the target line: the path is read there when nothing was hit
LONG = 7200                                                     # pictures: half a minute
MOVES = (-200, 120)                                             # ms about contact that moment() compares
EARLY = 4                                                       # ms it comes late on average
CUT = (-1260, -960)                                             # ms from a clip's end: the phone app cuts 1 s after the hit, by a clock that runs up to 0.2 s late
STEADY = 1.0                                                    # deg: what every path may be off by alike. An estimate, nothing has measured it
SEEN = (-55, 25)                                                # ms about contact that are fitted
AXES = np.array([[0, -1, 0], [0, 0, -1], [1, 0, 0.]])           # mat -> camera (x right, y down, z ahead)


class No(Exception):
    """Why this clip gives no path."""


# ---------------------------------------------------------------- the pictures
def frames(clip):
    v = cv2.VideoCapture(str(clip), cv2.CAP_FFMPEG)
    i = 0
    while True:
        ok, f = v.read()
        if not ok:
            break
        yield i, f
        i += 1
    v.release()


def still(clip):
    """-> the clip with everything that moves taken out, and when each picture was taken (ms)."""
    v, keep, times = cv2.VideoCapture(str(clip), cv2.CAP_FFMPEG), [], []
    if (v.get(cv2.CAP_PROP_FRAME_HEIGHT), v.get(cv2.CAP_PROP_FRAME_WIDTH)) != (1080, 1920):
        raise No("the clip isn't 1920 x 1080, filmed sideways")
    n = int(v.get(cv2.CAP_PROP_FRAME_COUNT))
    if n > LONG:
        raise No("the clip is too long")
    step = max(22, n // 45)                                      # some 45 pictures at the most are kept
    while v.grab() and len(times) < LONG:
        times.append(v.get(cv2.CAP_PROP_POS_MSEC))
        if len(times) % step == 1:
            keep.append(v.retrieve()[1])
    v.release()
    if len(keep) < 9:
        raise No("the clip is too short")
    if keep[0].shape[:2] != (1080, 1920):                        # turned on its side
        raise No("the clip isn't 1920 x 1080, filmed sideways")
    return np.median(np.array(keep), 0).astype(np.uint8), np.array(times)


def turf(a):
    return a[..., 1] - (a[..., 0] + a[..., 2]) / 2


def crossing(p, xs, level, sign):
    s = (p - level) * sign
    for i in range(1, len(s)):
        if s[i - 1] < 0 <= s[i]:
            return xs[i - 1] + (xs[i] - xs[i - 1]) * s[i - 1] / (s[i - 1] - s[i])
    return np.nan


def line(at, value):
    """The straight line through most of the points: (slope, offset), scatter, how many."""
    y, x = np.array(at, float), np.array(value, float)
    k = np.isfinite(x)
    if k.sum() < 5:
        raise No("the edges of the mat can't be made out")
    for _ in range(6):
        c = np.polyfit(y[k], x[k], 1)
        r = x - np.polyval(c, y)
        k = np.isfinite(x) & (np.abs(r) < 2.5 * (1.5 * np.nanmedian(np.abs(r[k])) + .05))
    return c, float(np.std(r[k])), int(k.sum())


def mat(bg):
    """The mat's edges and the tapes in the still picture, each a line. Horizontal ones y(x), the others x(y)."""
    g = turf(cv2.GaussianBlur(bg, (0, 0), .7).astype(float))
    h, s, v = cv2.split(cv2.cvtColor(bg, cv2.COLOR_BGR2HSV))
    m = ((h > 45) & (h < 85) & (s > 110) & (g > 12)).astype(np.uint8)
    m[:540] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 31), np.uint8))
    k, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    if k < 2:
        raise No("no turf mat in the picture")
    j = 1 + int(np.argmax(st[1:, 4]))
    x0, y0, w, hh, area = st[j]
    if w < 250 or hh < 40 or area < .5 * w * hh or w < 3 * hh or x0 < 3 or x0 + w > 1917 or y0 + hh > 1077:
        raise No("the whole turf mat isn't in the picture, seen from behind")
    one, y1 = lab == j, y0 + hh
    level = .3 * float(np.median(g[one]))
    rows = np.arange(y0 + int(.15 * hh), y1 - int(.12 * hh))
    left = line(rows, [crossing(g[y - 1:y + 2].mean(0)[x0 - 25:x0 + w // 3], np.arange(x0 - 25, x0 + w // 3), level, 1) for y in rows])
    right = line(rows, [crossing(g[y - 1:y + 2].mean(0)[x0 + w // 2:x0 + w + 25][::-1], np.arange(x0 + w // 2, x0 + w + 25)[::-1], level, 1) for y in rows])
    # the long tape: the dip in the green that runs through every row of the right half
    a = [int(np.polyval(left[0], y)) + int(.55 * (np.polyval(right[0], y) - np.polyval(left[0], y))) for y in rows]
    b = [int(np.polyval(right[0], y)) - 10 for y in rows]
    flat = np.array([np.interp(np.linspace(0, 1, 260), np.linspace(0, 1, q - p), g[y - 1:y + 2].mean(0)[p:q]) for y, p, q in zip(rows, a, b)])
    dark = (flat < level).mean(0)
    best = None
    for c0 in np.arange(10, 250):                                # it may lean across the flattened mat a little
        for lean in np.linspace(-45, 45, 31):
            c = c0 + lean * np.linspace(-.5, .5, len(rows))
            if c.min() < 0 or c.max() > 259:
                continue
            q = (flat[np.arange(len(rows)), c.astype(int)] < level).mean()
            if best is None or q > best[0] + 1e-9:
                best = (q, [c0, c0], lean)
            elif abs(q - best[0]) < 1e-9 and lean == best[2]:
                best[1][1] = c0
    if best is None or best[0] < .8:
        raise No("no tape along the target line on the mat")
    mid = sum(best[1]) / 2 + best[2] * np.linspace(-.5, .5, len(rows))
    centre = np.polyfit(rows, [p + (q - p) * c / 259 for p, q, c in zip(a, b, mid)], 1)
    away, tl, tr = rows > y0 + .33 * hh, [], []                  # past the short tape
    r = max(16, int(.042 * w))
    for y in rows:
        c, p = int(round(np.polyval(centre, y))), g[y - 1:y + 2].mean(0)
        tl.append(crossing(p[c - r:c + 1], np.arange(c - r, c + 1), level, -1))
        tr.append(crossing(p[c:c + r], np.arange(c, c + r), level, 1))
    out = {"left": left, "right": right, "tl": line(rows[away], np.array(tl)[away]), "tr": line(rows[away], np.array(tr)[away])}
    T = float(np.polyval(centre, y0))
    span = lambda y: (np.polyval(left[0], y), np.polyval(right[0], y))
    fl, fr = span(y0)
    nl, nr = span(y1)
    # the far and the near edge, away from the player's feet and the tapes
    xs = [x for x in np.arange(fl + 12, fr - 8, 4) if not T - .3 * w < x < T - .1 * w and not -14 < x - T < 14]
    out["far"] = line(xs, [crossing(g[y0 - 30:y0 + 40, int(x) - 6:int(x) + 7].mean(1), np.arange(y0 - 30, y0 + 40), level, 1) for x in xs])
    Tn = float(np.polyval(centre, y1))
    xs = [x for x in np.arange(nl + 20, nr - 8, 6) if abs(x - Tn) > 24]
    out["near"] = line(xs, [crossing(g[y1 - 40:y1 + 30, int(x) - 6:int(x) + 7].mean(1)[::-1], np.arange(y1 - 40, y1 + 30)[::-1], level, 1) for x in xs])
    # the short tape: thin, so the middle of the dip on both sides of the long one
    if out["far"][1] > 2:                                       # sunlit lawn right behind it: no edge to see
        del out["far"]
    q0 = int(np.polyval(out["far"][0], T) if "far" in out else y0 + 1) + 10
    cx, cy = [], []
    for x in [*np.arange(T - 50, T - 10, 3), *np.arange(T + 28, min(T + 50, fr - 6), 3)]:
        q = g[q0:q0 + 18, int(x) - 1:int(x) + 2].mean(1)
        wt = np.clip(np.median(q) - 8 - q, 0, None)
        cx.append(x)
        cy.append((wt * np.arange(q0, q0 + 18)).sum() / wt.sum() if wt.sum() > 10 else np.nan)
    out["cross"] = line(cx, cy)
    return out, (x0, y0, x0 + w, y1)


# ---------------------------------------------------------------- where the camera stood
def project(P, cam):
    q = Rotation.from_rotvec(cam["r"]).apply((np.atleast_2d(P) - cam["C"]) @ AXES.T)
    return np.c_[960 + cam["f"] * q[:, 0] / q[:, 2], 540 + cam["f"] * q[:, 1] / q[:, 2]]


def ray(uv, cam):
    d = np.c_[(uv[:, 0] - 960) / cam["f"], (uv[:, 1] - 540) / cam["f"], np.ones(len(uv))]
    return Rotation.from_rotvec(cam["r"]).inv().apply(d) @ AXES


def place(F):
    """The camera from the mat's lines: f, C, r, and the tape: tape (its middle where the short one crosses), turn (off the mat's edge, rad)."""
    def unpack(p):
        return {"f": p[0] * 1000, "C": p[4:7], "r": p[7:10]}, p[1], p[2], p[3]

    def off(p):
        cam, tY, ta, cX = unpack(p)
        R = [np.array([(p[0] * 1000 - FOCAL[0]) / FOCAL[1], ta / .02])]

        def on(k, P, flat, s):
            uv, c = project(P, cam), F[k][0]
            R.append(((uv[:, 1] - np.polyval(c, uv[:, 0])) if flat else (uv[:, 0] - np.polyval(c, uv[:, 1]))) / s)
        xs = np.linspace(.1, L - .15, 4)
        on("left", np.c_[xs, xs * 0 + W, xs * 0], 0, 1)
        on("right", np.c_[xs, xs * 0, xs * 0], 0, 1)
        for k, o in (("tl", TAPE), ("tr", -TAPE)):
            on(k, np.c_[xs, tY + o + ta * xs, xs * 0], 0, .7)
        on("near", np.array([[0, .05, 0], [0, W - .05, 0]]), 1, 1.5)
        if "far" in F:
            on("far", np.array([[L, .35, 0], [L, W - .25, 0]]), 1, 1)
        on("cross", np.array([[cX, tY, 0]]), 1, 1)
        return np.concatenate(R)
    o = min((least_squares(off, [1.336, .2, 0, .95, -d, .45, h, 0, 0, 0], loss="soft_l1", x_scale=[.1, .1, .02, .1, 1, 1, 1, .02, .02, .02])
             for d, h in ((3.5, 1.05), (2.5, .8), (5, 1.5))), key=lambda o: o.cost)
    cam, tY, ta, cX = unpack(o.x)
    r = off(o.x)[2:]
    rms = float(np.sqrt(np.mean(r ** 2)))
    if rms > 3.5:
        raise No("the mat and tape don't line up with a 48 x 60 in mat")
    c, s = math.cos(ta), math.sin(ta)
    cam.update(tape=np.array([cX, tY + ta * cX, 0]), turn=np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.]]), rms=rms)
    back = (cam["tape"] - cam["C"]) @ cam["turn"]
    if not 1.5 < back[0] < 12 or abs(back[1]) > .35 * back[0]:
        raise No("it wasn't filmed from behind, along the tape")
    cam["feet"], cam["side"], cam["high"] = back[0] / .3048, back[1] / .3048, cam["C"][2] / .3048
    return cam


# ---------------------------------------------------------------- the head, its shadow, the ball
def lit(bg, box):
    """Is the sun on the mat? How green the turf is: 121 to 144 in sun, 83 to 88 in shade."""
    x0, y0, x1, y1 = box
    return bool(np.median(bg[y0:y1, x0 + (x1 - x0) // 8:x1 - (x1 - x0) // 8, 1]) > 105)


def heads(clip, bg, box, tape_x):
    """-> the head in each frame [(frame, x, y, how much green)], the frame it is lowest in on the way through, and the pictures around it (cut to corner)."""
    x0, y0, x1, y1 = box
    w = x1 - x0
    X, Y = max(0, x0 + int(.12 * w)), max(0, y0 - int(.78 * w))
    X2, Y2 = min(1920, x1 + int(.44 * w)), min(1080, y1 + 12)
    back = bg[Y:Y2, X:X2].astype(np.int16)
    under = np.clip(back[..., 1] - back[..., 2], 0, None)
    sunny = lit(bg, box)
    near = y0 + .27 * (y1 - y0)                                 # lower on the mat it is the tape's shine
    found, kept, last, was, three = [], {}, None, {}, np.ones((3, 3), np.uint8)
    for i, f in frames(clip):
        f = f[Y:Y2, X:X2]
        a = f.astype(np.int16)
        b, g, r = a[..., 0], a[..., 1], a[..., 2]
        s = (g - r) - under
        if sunny:
            m = (s > 18) & (g - r > 40) & (b - r > 10) & (g - b > 14) & (2 * g > 3 * r)
        else:
            m = (s > 22) & (g - r > 40) & (b - r > 18) & (g - b > 4) & (r < 65)
        m = m.astype(np.uint8)
        kept[i] = f.copy()
        for k in [k for k in kept if k < i - 50 and (last is None or not last - 50 <= k <= last + 36)]:
            del kept[k]
        if cv2.countNonZero(m) < 25:
            continue
        n, lab, st, c = cv2.connectedComponentsWithStats(m, 8)
        good = [j for j in range(1, n) if st[j, 4] >= 40 and c[j][1] + Y < near]
        if not good:
            continue
        j = max(good, key=lambda j: st[j, 4])
        px, py, pw, ph = st[j, :4]
        cut = np.s_[max(0, py - 2):py + ph + 2, max(0, px - 2):px + pw + 2]
        core = (lab[cut] == j) & (np.abs(a[cut] - back[cut]).max(2) > 12)
        if core.sum() < 25:
            continue
        part = s[cut].astype(float)
        wt = np.clip((part - 4) / (np.percentile(part[core], 70) - 4), 0, 1) * cv2.dilate(core.astype(np.uint8), three) * ((g - b)[cut] > 2)
        solid = cv2.morphologyEx(core.astype(np.uint8), cv2.MORPH_OPEN, three)
        if solid.sum() > 30:                                     # without the hosel
            wt = wt * cv2.dilate(solid, three)
        yy, xx = np.mgrid[cut[0].start:cut[0].start + wt.shape[0], cut[1].start:cut[1].start + wt.shape[1]]
        x, y = X + (wt * xx).sum() / wt.sum(), Y + (wt * yy).sum() / wt.sum()
        found.append((i, x, y, wt.sum()))
        was[i] = x
        if x > tape_x - .2 * w and y > y0 - .3 * w and i - 2 in was and x - was[i - 2] > 6:
            last = i
    down = [a for a in found if last is not None and last - 15 < a[0] <= last and a[1] > tape_x - .2 * w and a[1] - was.get(a[0] - 2, 9e9) > 6]
    if not down:
        raise No("the clubhead can't be followed through the ball")
    low = max(down, key=lambda a: a[2])[0]
    return np.array([a for a in found if abs(a[0] - low) < 26]), low, kept, (X, Y)


def shadows(kept, low, bg, corner, box, H):
    """The head's shadow on the turf, left of it: [(frame, x, y)]. In shade there is none."""
    X, Y = corner
    grey = np.array([.114, .587, .299])
    h, w = next(iter(kept.values())).shape[:2]
    still_ = bg[Y:Y + h, X:X + w].astype(float)
    on = cv2.morphologyEx((turf(still_) > 18).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    on = cv2.erode(on, np.ones((3, 3), np.uint8))
    base, at, out = cv2.GaussianBlur(still_ @ grey, (0, 0), .5) + 3, {int(a[0]): a for a in H}, []
    x0, y0 = box[:2]
    for i in range(low - 7, low + 2):
        if i not in kept or i not in at:
            continue
        dark = np.clip((.9 - cv2.GaussianBlur(kept[i].astype(float) @ grey, (0, 0), .5) / base) / .35, 0, 1) * on
        m = cv2.morphologyEx((dark > .45).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        n, lab, st, c = cv2.connectedComponentsWithStats(m, 8)
        good = [j for j in range(1, n) if st[j, 4] >= 14 and c[j][1] + Y > y0 - 12 and x0 + .55 * (box[2] - x0) < c[j][0] + X < at[i][1] - 8]
        if not good:
            continue
        j = max(good, key=lambda j: st[j, 4])
        wt = dark * cv2.dilate((lab == j).astype(np.uint8), np.ones((3, 3), np.uint8))
        yy, xx = np.mgrid[:h, :w]
        cx, cy = (wt * xx).sum() / wt.sum(), (wt * yy).sum() / wt.sum()
        end = st[j, 0] + st[j, 2]
        whole = end < w - 4 and on[int(cy) - 1:int(cy) + 2, end + 1:end + 4].min() > 0       # not cut off by the tape
        if whole and st[j, 2] >= 20 and wt.sum() > 85:
            out.append((i, cx + X, cy + Y))
    out = np.array(out)
    return out[np.r_[True, np.diff(out[:, 1]) > 5]] if len(out) else out


def flight(kept, low, times, bg, corner, box, cam, speed):
    """When the plastic ball left, ms after the frame the head is lowest in, or None: not seen, or it didn't fly off cleanly."""
    X, Y = corner
    h, w = next(iter(kept.values())).shape[:2]
    empty, W0 = bg[Y:Y + h, X:X + w].astype(float), box[2] - box[0]
    sunny = lit(bg, box)
    end = [kept[k] for k in range(low + 29, low + 35) if k in kept]
    after_ = np.median(end, 0).astype(float) if len(end) > 3 else empty
    spot, small = project(cam["tape"], cam)[0], W0 / 560
    at, rest = {}, []

    def blobs(f, against, tall=15):
        a = f.astype(float)
        lo = a.min(2)
        m = ((lo > (165 if sunny else 120)) & (a.max(2) - lo < 70) & (np.abs(a - against).max(2) > 35)).astype(np.uint8)
        n, _, st, c = cv2.connectedComponentsWithStats(m)
        return [(c[j][0] + X, c[j][1] + Y) for j in range(1, n) if st[j, 4] >= 28 * small ** 2 and 6 * small <= st[j, 2] <= 15 * small and 6 * small <= st[j, 3] <= tall * small]
    for k in sorted(kept):
        if low - 16 <= k < low - 7:
            rest += [b for b in blobs(kept[k], after_, 24) if abs(b[0] - spot[0]) < 45 * small and -30 * small < b[1] - spot[1] < 25 * small]
        elif low + 2 <= k <= low + 34:
            at[k] = [b for b in blobs(kept[k], empty) if b[1] < spot[1] + 5 and b[0] > X + .2 * w]
    if len(rest) < 3:
        return None
    rest, best = np.median(rest, 0), []
    P = np.array([(k, times[k] - times[low], *b) for k in at for b in at[k]])
    for i in range(len(P)):                                      # the longest run up the picture that begins at the tee
        for j in range(len(P)) if P[i, 0] <= low + 8 and math.dist(P[i, 2:], rest) < 120 * small else ():
            t = P[j, 1] - P[i, 1]
            if not 8 < t < 30 or P[i, 3] - P[j, 3] < .7 * small * t:
                continue
            miss = np.hypot(*(P[:, 2:] - P[i, 2:] - np.outer((P[:, 1] - P[i, 1]) / t, P[j, 2:] - P[i, 2:])).T)
            run = P[miss < (3 + .25 * np.abs(P[:, 1] - P[i, 1])) * small]
            if len(set(run[:, 0])) > len(set(best[:, 0]) if len(best) else ()):
                best = run
    for near in (9, 5, 3.5, 2.5) if len(best) > 5 else ():          # then only what lies on one smooth curve, one a frame
        c = [np.polyfit(best[:, 1], best[:, q], 2) for q in (2, 3)]
        miss = np.hypot(P[:, 2] - np.polyval(c[0], P[:, 1]), P[:, 3] - np.polyval(c[1], P[:, 1]))
        best = np.array([min(((m, tuple(p)) for m, p in zip(miss, P) if p[0] == k))[1] for k in sorted({p[0] for m, p in zip(miss, P) if m < near * small})])
        if len(best) < 6:
            break
    if len(best) < 6:
        return None
    best = best[:, [0, 2, 3]]
    T = times[best[:, 0].astype(int)] - times[low] + (best[:, 2] - 540) / 1080 * READOUT
    T, best = T[T < 62], best[T < 62]
    away = ray(rest[None], cam)[0] @ cam["turn"]
    C = (cam["C"] - cam["tape"]) @ cam["turn"]
    P0 = C - away * C[0] / away[0]

    def off(p):
        t, s, k = np.maximum(T - p[0], 0) / 1000, p[1] * 30, p[4]
        P = P0 + np.outer(np.log1p(k * s * t) / k, [math.cos(p[2]) * math.cos(p[3]), -math.cos(p[2]) * math.sin(p[3]), math.sin(p[2])])
        P[:, 2] -= 4.9 * t * t
        return np.r_[((project(P @ cam["turn"].T + cam["tape"], cam) - best[:, 1:3]) / .35).ravel(), (s - .98 * speed) / 1.5, (k - .1) / .05]
    o = min((least_squares(off, [a, 1, .2, b, .1], loss="soft_l1", bounds=([0, .2, -.4, -.6, .01], [35, 2.8, .9, .6, .6])) for a in (9, 14) for b in (-.1, .1)), key=lambda o: o.cost)
    rms = float(np.sqrt(((off(o.x)[:2 * len(best)] * .35) ** 2).mean()))
    return {"left": o.x[0], "rms": rms, "seen": len(best), "right": math.degrees(o.x[3]), "up": math.degrees(o.x[2]), "speed": o.x[1] * 30}


# ---------------------------------------------------------------- the club's way, laid over the clip
def club(session, swing):
    """The head's way from the club's recording: times about contact, and at each the green and the shadow's middle, the face, its tilt."""
    from swinglab.common import num, read_csv
    from swinglab.reread import found
    from swinglab.swingpath import SENSOR_TO_FACE, swing_path
    from swinglab.v2swing import calibrated_mount, read_raw_v2
    d = Path(session)
    row = next((r for r in read_csv(d / "swings.csv") if str(r.get("swing")) == str(swing)), None)
    row = row and found(d, row)
    mount = row and calibrated_mount(row)
    if not mount or not (d / (row.get("raw_file") or "-")).is_file():
        raise No("the club has no recording with its alignment calibration for this swing")
    rows = read_raw_v2(d / row["raw_file"])[1]
    bias, keep = tuple(num(row.get(f"gyro_bias_dps_{a}")) or 0.0 for a in "xyz"), {}
    said = swing_path(rows, *mount, bias, num(row.get("v2_takeaway_ms")), num(row.get("v2_top_ms")),
                      num(row.get("v2_impact_ms")) if row.get("v2_ball") == "yes" else None, num(row.get("v2_address_start_ms")), keep=keep)
    if not said["available"]:
        raise No("the club has no path of its own for this swing")
    t = np.array([k[0] for k in keep["way"]]) - said["contact_ms"]
    use = (t > -120) & (t < 60)
    face = np.array([k[1] for k in keep["way"]])[use]
    turns = Rotation.from_quat(np.array([k[0] for k in keep["turns"]])[use][:, [1, 2, 3, 0]])
    world = np.array(keep["axes"])
    arm = lambda p: turns.apply(p - np.array(SENSOR_TO_FACE)) @ world.T
    t, green_ = t[use], face + arm(COVER)
    if keep["way"][0][2][1] < 0:
        raise No("only right-handed swings have been tried")
    here = green_[np.argmin(np.abs(t))]
    return {"t": t, "green": green_ - here, "body": face + arm(BODY) - here, "face": face - here, "hit": said["hit"], "said": said,
            "rest": np.array(COVER - np.array(SENSOR_TO_FACE)) @ world.T}      # the green from the face, at address


def _slope():
    up = np.array([-math.tan(math.radians(SLOPE[0])), math.tan(math.radians(SLOPE[1])), 1.])
    return Rotation.align_vectors([up / np.linalg.norm(up)], [[0, 0, 1.]])[0].as_matrix()


LEVEL = _slope()                                                # level ground -> the tape's frame


def laid(C, what, t, q, cam):
    """Where a point of the head is on the mat at the times t about contact. q: when (ms), where the green is at contact (x, y, z), turned (yaw, pitch, roll)."""
    P = np.stack([np.interp(t, C["t"], C[what][:, k]) for k in range(3)], 1)
    if what == "green":
        P[:, 2] += P[:, 0] * math.tan(q[5])
    else:                                                        # the head keeps its own size: only its way is tilted
        P[:, 2] += np.interp(t, C["t"], C["green"][:, 0]) * math.tan(q[5])
    c, s = math.cos(q[6]), math.sin(q[6])
    P = np.c_[P[:, 0], c * P[:, 1] - s * P[:, 2], s * P[:, 1] + c * P[:, 2]]
    c, s = math.cos(q[4]), math.sin(q[4])
    P = np.c_[c * P[:, 0] - s * P[:, 1], s * P[:, 0] + c * P[:, 1], P[:, 2]] @ LEVEL.T + q[1:4]
    return P @ cam["turn"].T + cam["tape"]


def fit(C, H, S, times, low, cam, left=None):
    """-> q, sun, its covariance, how well it fits (px)."""
    row = lambda y: (y - 540) / 1080 * READOUT
    T, start = times[H[:, 0].astype(int)] + row(H[:, 2]), times[low]
    Ts = times[S[:, 0].astype(int)] + row(S[:, 2]) if len(S) else None
    p = np.r_[start + 7, -.05, -.05, .08, 0, -.03, 0, 1.9, .75]
    p = p if len(S) else p[:7]
    turn = np.radians([50, 2, 50])
    for _ in range(4):
        w = (T - p[0] > SEEN[0]) & (T - p[0] < (-.2 if C["hit"] else SEEN[1]))
        if w.sum() < 8:
            raise No("the clubhead is seen in too few pictures")

        def off(p):
            r = [((project(laid(C, "green", T[w] - p[0], p, cam), cam) - H[w, 1:3]) / .6).ravel(), p[4:7] / turn]
            if len(S):
                P = laid(C, "body", Ts - p[0], p, cam)
                r += [((project(np.c_[P[:, :2] + np.outer(P[:, 2], p[7:9]), P[:, 2] * 0], cam) - S[:, 1:3]) / 1.0).ravel(), (p[7:9] - [1.9, .75]) / 1.5]
            if left:
                r.append([(p[0] - left[0]) / left[1]])
            return np.concatenate(r)
        o = least_squares(off, p, loss="soft_l1", x_scale=np.r_[1, .02, .01, .01, .02, .02, .02, .1, .1][:len(p)])
        p = o.x
    r = (project(laid(C, "green", T[w] - p[0], p, cam), cam) - H[w, 1:3])
    return p, np.linalg.pinv(o.jac.T @ o.jac), float(np.sqrt((r ** 2).mean())), int(w.sum())


def way(C, q, cam):
    """The face's direction at the ball against the tape, deg: (path + in to out, descent)."""
    flat = {**cam, "turn": np.eye(3), "tape": np.zeros(3)}
    t = np.arange(-70, .01 if C["hit"] else 40, .25)
    G, F = laid(C, "green", t, q, flat), laid(C, "face", t, q, flat) @ LEVEL
    k = len(t) - 2 if C["hit"] or not (G[:, 0] >= REACH).any() else min(int(np.argmax(G[:, 0] >= REACH)), len(t) - 2)
    v = np.polyfit(t[k - 3:k + 2] / 1000, F[k - 3:k + 2], 1)[0]
    return math.degrees(math.atan2(-v[1], v[0])), -math.degrees(math.atan2(v[2], math.hypot(v[0], v[1])))


def at_rest(clip, ms, bg, box, cam):
    """Where the middle of the green is in the picture with the club at address, ms into the clip; None when it can't be told from the mat."""
    v, seen, t = cv2.VideoCapture(str(clip), cv2.CAP_FFMPEG), [], 0.0
    while v.grab() and t <= ms:
        t = v.get(cv2.CAP_PROP_POS_MSEC)
        if t > ms - 100 and len(seen) < 24:
            seen.append(v.retrieve()[1])
    v.release()
    if len(seen) < 6:
        return None
    k = (box[2] - box[0]) / 560                                  # the mat's size in the pictures this was made on
    cross = project(cam["tape"], cam)[0]
    x0, y0 = int(cross[0] - 45 * k), int(cross[1] - 40 * k)
    cut = np.s_[y0:y0 + int(60 * k), x0:x0 + int(100 * k)]
    a = np.median(np.array([f[cut] for f in seen[::4]]), 0)
    b, g, r = a[..., 0], a[..., 1], a[..., 2]
    m = (g - r > 40) & (b - r > 10) & (g - b > 4) & (np.abs(a - bg[cut]).max(2) > 25) & ((g > 150) if lit(bg, box) else (r < 45) & (g > 60))
    m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, _, st, c = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return None
    j = 1 + int(np.argmax(st[1:, 4]))
    return c[j] + [x0, y0] if 130 * k * k < st[j, 4] < 420 * k * k else None       # it was 188 to 288


def passed(C, q, cam, seen):
    """Where the face's middle is at contact, m from its place at address, in the club's own axes; seen: at_rest()'s answer."""
    flat = {**cam, "turn": np.eye(3), "tape": np.zeros(3)}
    c, s = math.cos(q[4]), math.sin(q[4])
    turn = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.]])
    d = ray(np.array([seen]), cam)[0] @ cam["turn"]
    eye = (cam["C"] - cam["tape"]) @ cam["turn"]
    was = turn @ C["rest"] + [0, 0, SOLED]                       # the green from the spot under the face: its height is known, so the picture gives its place
    start = eye + d * (was[2] - eye[2]) / d[2] - was
    return (laid(C, "face", np.array([0.]), q, flat)[0] - start - [0, 0, SOLED]) @ turn


def read(clip, session, swing):
    """-> {path_deg, error_deg (one standard deviation, partly an estimate), ...}. Raises No."""
    C = club(session, swing)                                     # first: it takes no time to find that the club has nothing
    bg, times = still(clip)
    F, box = mat(bg)
    cam = place(F)
    H, low, kept, corner = heads(clip, bg, box, float(np.polyval(F["tl"][0] + F["tr"][0], box[1]) / 2))
    S = shadows(kept, low, bg, corner, box, H)
    ball = C["hit"] and flight(kept, low, times, bg, corner, box, cam, C["said"]["speed_mph"] / 2.237)
    left = (times[low] + ball["left"] - .3, .4) if ball and ball["rms"] < 1.1 and 5 < ball["left"] < 13 else None
    q, cov, rms, seen = fit(C, H, S, times, low, cam, left)
    path, _ = way(C, q, cam)
    sd, turned, when = math.degrees(math.sqrt(cov[4, 4])), math.degrees(q[4]), q[0] - times[low]
    # the 36 swings it was made on stayed inside 1.6 px, 2.1 deg, 5.2 deg and 5 to 26 ms
    if not (rms < 1.8 and sd < 2.6 and abs(turned) < 10 and -3 < when < 35):
        raise No("the club's own way doesn't fit what the clip shows")
    there = None
    if not C["hit"]:                                             # nothing says where the club passed but the clip
        rest = at_rest(clip, q[0] - C["said"]["contact_ms"] + C["said"]["from_ms"] - 150, bg, box, cam)
        there = None if rest is None else passed(C, q, cam, rest)
        if there is not None and not (abs(there[0]) < .3 and abs(there[1]) < .5 and -.04 < there[2] < .5):
            there = None
    return {**({} if there is None else {"place": [round(float(v), 4) for v in there]}), "contact_ms": round(float(q[0]), 1), "path_deg": round(path, 2), "error_deg": round(math.hypot(sd, STEADY), 2), "turned_deg": round(turned, 2), "fit_px": round(rms, 2), "pictures": seen,
            "shadow": len(S) > 0, "ball_clock": left is not None}


def moment(clip, session, swing):
    """When the club met the ball or passed its place, ms into a clip filmed from the front, or None: what moves in the picture grows and falls off like
    the clubhead's speed seen from there. On 35 swings of 3 sessions it was 5 ms off on average, 19 at most, against pictures read by eye."""
    said = club(session, swing)["said"]
    X = np.array(said["points"])
    t = X[:, 0] - said["contact_ms"]
    v = np.diff(X[:, 1:4], axis=0) / np.diff(t)[:, None]
    until = min(MOVES[1], t[-1])                                 # after a hit the club can't be followed
    g = np.arange(MOVES[0], until, 2.)
    speed = np.interp(g, (t[1:] + t[:-1]) / 2, np.hypot(v[:, 0], v[:, 2]))
    c, last, T, E = cv2.VideoCapture(str(clip), cv2.CAP_FFMPEG), [], [], []
    while len(T) < LONG and c.grab():
        f = cv2.resize(cv2.cvtColor(c.retrieve()[1], cv2.COLOR_BGR2GRAY), (480, 270), interpolation=cv2.INTER_AREA).astype(np.int16)
        last = (last + [(c.get(cv2.CAP_PROP_POS_MSEC), f)])[-3:]
        if len(last) == 3:
            T.append(last[1][0])
            E.append(float(np.clip(np.abs(f - last[0][1]) - 12, 0, 60).sum()))
    c.release()
    if len(T) < 300:
        return None
    at = np.arange(T[-1] + CUT[0], T[-1] + CUT[1], 1.)
    seen = [np.interp(a + g, T, E) for a in at]
    like = np.array([np.corrcoef(speed, s)[0, 1] if s.std() > 0 else 0 for s in seen])
    k = int(np.argmax(like))
    return float(at[k] - EARLY) if like[k] > .85 and 0 < k < len(at) - 1 else None


def main():
    clip, session, swing = sys.argv[1:4]
    if hasattr(os, "nice"):
        os.nice(10)                                              # the club being recorded comes first
    try:
        out = read(clip, session, swing)
    except No as e:
        out = {"why": str(e)}
        try:
            when = moment(clip, session, swing)
            if when is not None:
                out["front_ms"] = round(when, 1)
        except No:
            pass                                                 # the club has nothing to compare with
    print(json.dumps({"version": VERSION, **out}))


if __name__ == "__main__":
    main()
