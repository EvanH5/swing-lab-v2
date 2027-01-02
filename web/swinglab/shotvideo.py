"""What a slow-motion clip of the hit says: ball speed, launch and start direction, and with the club's sensor where on the
face it was met.

static/video/shottrack.js finds the ball and the clubhead in the pictures (px, ms). Here those places are explained by one
model of what was in front of the camera (solve): a camera at some height and distance, a ball that flies off, and a
clubhead that comes in along the path the sensor felt. The ball's own size, 42.7 mm, gives the scale. Every unknown has a
range it is likely in (PRIORS), so a clip that can't show something leaves it wide instead of wrong, and the +- of each
answer comes out of the same sums.

Two places to film from:
  behind    on the target line behind the ball, looking at the target: strike spot and start direction
  face-on   opposite the ball, square to the target line: ball speed and launch

The sensor's part (club_motion): how the club was turned at each moment, and how its path bends. Adding up acceleration
drifts by centimetres over a whole swing, but not over the last 40 ms: the clip gives the place and the speed there, the
sensor the bend.

SIMULATED so far: checked on made-up clips only (web/tools/shot_clips.py, shot_check.py). README.md has the numbers.
World axes, from the ball at rest: x to the target, y toward the golfer (left, right-hander), z up. m, s, radians.
"""
import json
import math
import re
import threading
from datetime import datetime

from .common import CAD, VIDEO, load_corr, apply_corr, num
from .clips import VIDEO_EXT, auto_rows, session_clip_files
from .clubs import HEAD_ERRORS, club_spec, head_meta
from .library import from_address, safe_session, video_picks
from .media import media_path, rotation
from .reread import reread
from .v2swing import V2_EVENTS, calibrated_mount, read_raw_v2
from . import strike
import headmodel
import importer
import orient

BALL_R = 0.02135
G = 9.80665
FOCAL = 26 / 36                 # px across the long side: an iPhone's main camera (1x), 26 mm on 36 mm film
READOUT = 3.8e-3                # s a 240 fps picture takes from its first row to its last: ASSUMED, not measured
VIEWS = ("behind", "face-on")
BALLS = {"real": dict(drag=(.0047, .002)), "foam": dict(drag=(.045, .02))}      # 1/m: speed lost per metre
MPH = 2.236936
BEFORE_MS = 60                  # how much of the way down the page gets

# what is likely before looking: (middle, spread). Angles in degrees here.
PRIORS = {"high": (.5, .35), "roll": (0, .7), "aim": {"behind": (0, 1.3), "face-on": (0, 4)}, "speed": (35, 25), "launch": (18, 12), "start": (0, 5),
          "spot": (0, 14), "gap_mm": 1.5, "path_deg": 3.0, "attack_deg": 2.5, "club_pct": 4.0, "size_pct": 3.0, "focal_pct": 3.0,
          "head_px": (1.5, 3.0)}           # what the clubhead's place is off by in every picture alike: its shadow, its shine


def rot(q, v):
    return orient.qrotate(q, v)


# ---------------------------------------------------------------- the sensor's part
def club_motion(rows, events, bias, mount, lever, lie_deg=63.0, odr_hz=None, source="cad"):
    """The club in the last BEFORE_MS before the hit, from a raw swing (read_raw_v2's rows).
    -> {t (ms before the hit, negative), q (sensor -> world), bend (m: where the middle of the face is, less a straight line through
    where it is at the hit)}, or {why}. World as in orient.py: x = where the face pointed at address, z = up."""
    hit = events.get("impact")
    if hit is None or events.get("takeaway") is None:
        return {"why": "the club didn't time this swing"}
    o = orient.orientation(rows, events, bias, lie_deg=lie_deg, step_ms=.1, odr_hz=odr_hz, mount=mount, source=source)
    if not o.get("available"):
        return {"why": o.get("why") or "no orientation"}
    at = dict(zip(o["t_ms"], o["q"]))
    use = [r for r in rows if hit - BEFORE_MS <= r[0] < hit - .05 and round(r[0], 2) in at]
    if len(use) < BEFORE_MS:                              # half of the samples
        return {"why": "samples are missing just before the hit"}
    still = [r for r in rows if o["address_ms"][0] <= r[0] <= o["address_ms"][1]]
    off = [sum(r[7 + k] - r[4 + k] for r in still) / len(still) for k in range(3)]          # high-g against low-g
    up = [sum(r[4 + k] for r in still) / len(still) for k in range(3)]
    size = math.sqrt(orient.dot(up, up))
    acc = []
    for r in use:
        f = r[4:7] if max(map(abs, r[4:7])) < 15.2 else [r[7 + k] - off[k] for k in range(3)]
        a = rot(at[round(r[0], 2)], f)
        acc.append([a[0] * G, a[1] * G, (a[2] - size) * G])
    # backwards from the hit: speed and place both 0 there
    q0 = at[round(use[-1][0], 2)]
    arm0, T, Q, B = rot(q0, lever), [], [], []
    v, p, t, a1 = [0.0] * 3, [0.0] * 3, hit, acc[-1]
    for r, a in zip(reversed(use), reversed(acc)):
        dt = (t - r[0]) / 1000
        m = [(x + y) / 2 for x, y in zip(a, a1)]
        p = [p[k] - v[k] * dt + m[k] * dt * dt / 2 for k in range(3)]
        v = [v[k] - m[k] * dt for k in range(3)]
        q = at[round(r[0], 2)]
        arm = rot(q, lever)
        T.append(r[0] - hit); Q.append(q); B.append([p[k] + arm[k] - arm0[k] for k in range(3)])
        t, a1 = r[0], a
    T.reverse(); Q.reverse(); B.reverse()
    shaft, face = o["axes"]["shaft"], o["axes"]["face"]
    return {"t": T, "q": Q, "bend": B, "shaft": shaft, "square": face, "normal": o["axes"]["normal"] or face}


def lerp(T, V, t):
    """V (a list of vectors at the times T) at t."""
    if t <= T[0]:
        return V[0]
    if t >= T[-1]:
        return V[-1]
    lo, hi = 0, len(T) - 1
    while hi - lo > 1:
        m = (lo + hi) // 2
        lo, hi = (m, hi) if T[m] <= t else (lo, m)
    f = (t - T[lo]) / (T[hi] - T[lo])
    return [a + (b - a) * f for a, b in zip(V[lo], V[hi])]


def turns(motion):
    """The club's own axes (headmodel.py: X, Y = shaft, Z = square to it) in the world at each sample: 9 numbers, by rows."""
    Y, Z = motion["shaft"], motion["square"]
    X = orient.cross(Y, Z)
    out = []
    for q in motion["q"]:
        c = [rot(q, v) for v in (X, Y, Z)]
        out.append([round(c[j][i], 5) for i in range(3) for j in range(3)])
    return out


def head_axes(motion, loft=31.0, lie=63.0):
    """At the hit, in the world: toward the toe, up the face, out of the face. loft and lie as built: how the shaft stands on the face."""
    q = motion["q"][-1]
    out, s = orient.unit(rot(q, motion["normal"])), rot(q, motion["shaft"])
    d = orient.dot(s, out)
    s = orient.unit([s[k] - out[k] * d for k in range(3)])                  # the shaft, laid flat on the face
    a = math.atan2(math.sin(math.radians(lie)) * math.cos(math.radians(loft)), math.cos(math.radians(lie)))
    p = orient.cross(out, s)
    return ([math.sin(a) * p[k] - math.cos(a) * s[k] for k in range(3)], [math.cos(a) * p[k] + math.sin(a) * s[k] for k in range(3)], list(out))


# ---------------------------------------------------------------- the picture's part
class Camera:
    """A camera `far` metres from the ball and `high` above it, that sees the ball at px `rest`. aim: how far off its proper
    place it stands (rad, + = the target line swings to the right in the picture). side: +1, or -1 for a picture with the target on the left."""

    def __init__(c, view, w, h, rest, f, far, high, roll, aim, side=1):
        c.f, c.mid, c.side = f, (w / 2, h / 2), side
        c.cr, c.sr = math.cos(roll), math.sin(roll)
        dx, dy = (rest[0] - c.mid[0]) / f, (rest[1] - c.mid[1]) / f
        x, y = dx * c.cr - dy * c.sr, dx * c.sr + dy * c.cr                 # as a camera held level would see it
        down, long = high / far, math.sqrt(1 + x * x + y * y)
        tip = math.asin(max(-1, min(1, long * down / math.sqrt(1 + y * y)))) - math.atan(y)
        level = math.sqrt(max(1e-9, far * far - high * high))
        ct, st = math.cos(tip), math.sin(tip)
        # from the camera to the ball along the ground, and from there to where the camera points
        to = aim if view == "behind" else math.pi / 2 * side + aim
        look = to + math.atan2(x, ct - y * st)                              # angles from the target line, + = left (toward +y)
        fwd, right = (math.cos(look), math.sin(look), 0.0), (math.sin(look), -math.cos(look), 0.0)
        c.at = (-level * math.cos(to), -level * math.sin(to), high)
        c.x = right
        c.y = (-fwd[0] * st, -fwd[1] * st, -ct)
        c.z = (fwd[0] * ct, fwd[1] * ct, -st)

    def see(c, p):
        """A place in the world -> px, and the px a metre takes up there."""
        q = (p[0] - c.at[0], p[1] - c.at[1], p[2] - c.at[2])
        z = max(.05, orient.dot(q, c.z))
        x, y = orient.dot(q, c.x) / z, orient.dot(q, c.y) / z
        return c.mid[0] + c.f * (x * c.cr + y * c.sr), c.mid[1] + c.f * (y * c.cr - x * c.sr), c.f / z


def linear(A, y):
    """Solves A x = y and inverts A (Gauss-Jordan)."""
    n = len(y)
    M = [A[i][:] + [y[i]] + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i]))
        M[i], M[p] = M[p], M[i]
        d = M[i][i] or 1e-12
        M[i] = [v / d for v in M[i]]
        for r in range(n):
            if r != i and M[r][i]:
                k = M[r][i]
                M[r] = [a - k * b for a, b in zip(M[r], M[i])]
    return [r[n] for r in M], [r[n + 1:] for r in M]


def solve(track, motion=None, club=None, kind="real", felt=None):
    """
    track: {view, w, h, rest: {x, y, r}, t0 (ms, when the ball left, roughly), ball: [[t, x, y]], head: [[t, x, y]], turn}
    motion: club_motion's; club: {speed m/s, path, attack (deg, as the sensor has them: path + = to the right)};
    felt: {toe, high, sd} (mm), the spot from the hit's twist (strike.py), to be weighed in
    -> {ball: {speed, launch, start, ...}, strike: {toe, high (mm), pm}, club: {speed}, ..} each with its 95 % range, or {why}
    """
    view, w, h, rest = track["view"], track["w"], track["h"], track["rest"]
    if view not in VIEWS or len(track.get("ball") or []) < 3:
        return {"why": "the ball can't be followed after the hit"}
    side = -1 if view == "face-on" and track["ball"][-1][1] < rest["x"] else 1
    # when each place was read out: a picture is read row by row, and a phone held upright has its rows standing
    turn = track.get("turn") or 0
    along = {0: lambda x, y: y / h, 180: lambda x, y: 1 - y / h, 90: lambda x, y: 1 - x / w, 270: lambda x, y: x / w}[turn]
    base = along(rest["x"], rest["y"])
    when = lambda t, x, y: t / 1000 + (along(x, y) - base) * READOUT
    px = lambda p: (p[0] + .5, p[1] + .5)                                    # shottrack counts from the middle of a pixel
    home = px((rest["x"], rest["y"]))
    balls = [(when(*b[:3]), *px(b[1:3])) for b in track["ball"]]
    heads = [(when(*b[:3]), *px(b[1:3])) for b in track.get("head") or []] if motion and club else []
    f0 = FOCAL * max(w, h)
    far0 = f0 * BALL_R / rest["r"]
    P = PRIORS
    size_pct = P["size_pct"] * (1 + 3 * max(0, .5 - rest.get("sure", 1)) / .5)          # a circle that was hard to find is a worse ruler
    d0, d1 = BALLS[kind]["drag"]
    # the unknowns: (name, likely, spread)
    U = [("t0", track["t0"] / 1000, .02), ("f", 0, P["focal_pct"] / 100), ("far", 0, .06), ("high", *P["high"]), ("roll", *map(math.radians, P["roll"])),
         ("aim", *map(math.radians, P["aim"][view])), ("speed", *P["speed"]), ("launch", *map(math.radians, P["launch"])),
         ("start", *map(math.radians, P["start"])), ("drag", d0, d1)]
    if heads:
        toe_ax, up_ax, out = head_axes(motion)
        v, a, b = club["speed"], math.radians(club["attack"]), math.radians(club["path"])
        ahead = math.cos(a) * math.cos(b)
        U += [("toe", *[k / 1000 for k in P["spot"]]), ("up", *[k / 1000 for k in P["spot"]]), ("gap", BALL_R, P["gap_mm"] / 1000),
              ("vx", v * ahead, v * P["club_pct"] / 100), ("vy", -v * math.cos(a) * math.sin(b), v * math.radians(P["path_deg"])),
              ("vz", v * math.sin(a), v * math.radians(P["attack_deg"])), ("ox", 0, P["head_px"][0]), ("oy", 0, P["head_px"][1])]
    names = [u[0] for u in U]
    x, sd = [u[1] for u in U], [u[2] for u in U]
    start = {"high": .4}
    x = [start.get(n, v) for n, v in zip(names, x)]

    def camera(k):
        return Camera(view, w, h, home, f0 * (1 + k["f"]), far0 * (1 + k["far"]), k["high"], k["roll"], k["aim"], side)

    def misses(v):
        """What every number in the clip is off by, in units of how sure it is: (miss, is it a place that can be a stray)."""
        k = dict(zip(names, v))
        cam = camera(k)
        out_ = [((k["f"] - k["far"]) * 100 / size_pct, False)]              # the ball at rest: its size
        d = max(1e-4, k["drag"])
        cl = math.cos(k["launch"])
        aim = (cl * math.cos(k["start"]), -cl * math.sin(k["start"]), math.sin(k["launch"]))
        for t, bx, by in balls:
            t -= k["t0"]
            if t <= 0:
                u, s, _ = cam.see((0, 0, 0))
            else:
                go = math.log1p(d * max(1.0, k["speed"]) * t) / d
                u, s, _ = cam.see((aim[0] * go, aim[1] * go, aim[2] * go - G * t * t / 2))
            out_ += [((bx - u) / .7, True), ((by - s) / .7, True)]
        for t, hx, hy in heads:
            t -= k["t0"]
            c = lerp(motion["t"], motion["bend"], min(0, t * 1000))
            mid = [-(toe_ax[j] * k["toe"] + up_ax[j] * k["up"] + out[j] * k["gap"]) for j in range(3)]
            u, s, _ = cam.see((mid[0] + k["vx"] * t + c[0], mid[1] + k["vy"] * t + c[1], mid[2] + k["vz"] * t + c[2]))
            out_ += [((hx - u - k["ox"]) / HEAD_PX, True), ((hy - s - k["oy"]) / HEAD_PX, True)]
        if heads and felt:
            out_ += [((k["toe"] * 1000 - felt["toe"]) / felt["sd"], False), ((k["up"] * 1000 - felt["high"]) / felt["sd"], False)]
        return out_

    n, cost, A = len(x), None, None
    step = [s * 1e-3 for s in sd]
    damp = 1e-3
    size = lambda r, v: sum((2 * (math.sqrt(1 + m * m / STRAY) - 1) * STRAY if can else m * m) for m, can in r) + sum(((a - u[1]) / u[2]) ** 2 for a, u in zip(v, U))
    r0 = misses(x)
    cost = size(r0, x)
    for _ in range(40):
        J = []
        for i in range(n):
            y = x[:]
            y[i] += step[i]
            J.append([(a[0] - b[0]) / step[i] for a, b in zip(misses(y), r0)])
        wt = [1 / math.sqrt(1 + m * m / STRAY) if can else 1.0 for m, can in r0]
        A = [[sum(w_ * p * q for w_, p, q in zip(wt, J[i], J[j])) + (1 / sd[i] ** 2 if i == j else 0) for j in range(n)] for i in range(n)]
        g = [-sum(w_ * p * m[0] for w_, p, m in zip(wt, J[i], r0)) - (x[i] - U[i][1]) / sd[i] ** 2 for i in range(n)]
        for _ in range(8):
            B = [[A[i][j] * (1 + damp if i == j else 1) for j in range(n)] for i in range(n)]
            dx, _inv = linear(B, g)
            y = [a + b for a, b in zip(x, dx)]
            r1 = misses(y)
            c1 = size(r1, y)
            if c1 <= cost:
                break
            damp *= 10
        else:
            break
        done = cost - c1 < 1e-3
        x, r0, cost, damp = y, r1, c1, max(1e-6, damp / 10)
        if done:
            break
    _, C = linear(A, [0.0] * n)
    k = dict(zip(names, x))
    seen = [m for m, can in r0 if can]
    rough = math.sqrt(sum(min(m * m, 9) for m in seen) / max(1, len(seen) - 4))
    wide = 1.96 * max(1.0, rough)
    pm = {a: wide * math.sqrt(max(0, C[i][i])) for i, a in enumerate(names)}
    iv, il = names.index("speed"), names.index("launch")
    out_ = {"fit": round(rough, 2), "impact_ms": round(1000 * k["t0"], 2), "frames": len(balls), "head_frames": len(heads),
            "ball": {"speed": k["speed"], "launch": math.degrees(k["launch"]), "start": math.degrees(k["start"]),
                     "pm": {"speed": pm["speed"], "launch": math.degrees(pm["launch"]), "start": math.degrees(pm["start"])}},
            "camera": {"far": far0 * (1 + k["far"]), "high": k["high"], "aim": math.degrees(k["aim"])}}
    if heads:
        ix = names.index("vx")
        out_["strike"] = {"toe": 1000 * k["toe"], "high": 1000 * k["up"], "pm": {"toe": 1000 * pm["toe"], "high": 1000 * pm["up"]}}
        out_["club"] = {"speed": math.sqrt(k["vx"] ** 2 + k["vy"] ** 2 + k["vz"] ** 2), "pm": wide * math.sqrt(max(0, C[ix][ix])),
                        "path": -math.degrees(math.atan2(k["vy"], k["vx"])), "attack": math.degrees(math.atan2(k["vz"], math.hypot(k["vx"], k["vy"])))}
    if abs(math.degrees(k["start"])) > 35 or not -15 < math.degrees(k["launch"]) < 70:
        out_["why"] = "this ball would have gone off sideways or straight up: was the clip filmed from the other place"
    if rough > FIT_MAX:
        out_["why"] = "the places found in the clip don't add up to one shot"
    return out_


HEAD_PX = 1.5                   # px the clubhead's place jumps about by
STRAY = 9.0                     # misses past 3 times that count less and less
FIT_MAX = 3.0


# ---------------------------------------------------------------- the pages' side
# A clip's shot is kept next to it: swing_03.mov -> swing_03.mov.shot.json {video, session, swing, view, kind, fps, track, result, club_used,
# ref, made}. Clips without a swing (another club, for checking against a launch monitor) go to data/video/shots/.
SHOTS = VIDEO / "shots"
REF = {"speed": (5, 250), "launch": (-20, 80), "start": (-60, 60), "carry": (0, 400), "spin": (0, 15000)}      # a launch monitor's: mph, deg, deg, yd, rpm
_LOCK = threading.Lock()


def _rel(p):
    return "data/video/" + p.relative_to(VIDEO.resolve()).as_posix()


def _clip(video):
    p = media_path(str(video or ""))
    return p if p and p.suffix.lower() in VIDEO_EXT else None


def _side(p):
    return p.with_name(p.name + ".shot.json")


def _read(p):
    """What is kept for a clip, or {}."""
    try:
        d = json.loads(_side(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("video") == _rel(p) else {}
    except (OSError, ValueError):
        return {}


def _write(p, d):
    tmp = _side(p).with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, allow_nan=False), encoding="utf-8")
    tmp.replace(_side(p))


def _swing_of(p):
    """(session, swing) a clip was filmed of, by where it lies (data/video/<session>/swing_NN.mov), or (None, None)."""
    m = re.fullmatch(r"swing_(\d+)(?:_\d+)?", p.stem)
    name = p.parent.name
    if m and p.parent.parent == VIDEO.resolve() and safe_session(name):
        return name, int(m.group(1))
    rel = _rel(p)
    for r in [*auto_rows(), *video_picks()]:                 # clips picked by hand may lie anywhere
        if r.get("video") == rel and safe_session(r.get("session") or "") and num(r.get("swing")):
            return r["session"], int(num(r["swing"]))
    return None, None


def club_of(name, swing):
    """The club's own part of a swing: {motion, speed, path, attack, head (headmodel.meta)}, or {why}."""
    d, row, fname = strike._row(name, swing)
    if not row:
        return {"why": "no such swing"}
    if not fname:
        return {"why": "this swing has no raw recording"}
    if row.get("v2_motion"):
        return {"why": "samples are missing just before the hit"}
    row = dict(reread(d, row))
    apply_corr(load_corr(), name, row, row.get("swing"))
    try:
        pose, settings = headmodel.pose_of_head(CAD, row.get("v2_head")), importer.load_settings()
        head = head_meta(settings, pose and pose["head"])
    except HEAD_ERRORS:
        pose = head = None
    if not pose or not head or not head.get("face_centre"):
        return {"why": "the head this swing was made with has no model in hardware/cad"}
    row.update(from_address(row))                            # club_motion's ahead is where the face pointed at address
    v = [num(row.get(k)) for k in ("v2_speed_c_mps", "v2_path_deg_experimental", "v2_attack_deg_experimental")]
    if None in v or not 3 < v[0] < 90:
        return {"why": "the club has no speed, path and attack for this swing"}
    ev = {k: num(row.get(f"v2_{k}_ms")) for k in V2_EVENTS}
    ev = {k: x if x is not None and x >= 0 else None for k, x in ev.items()}
    measured, ax = calibrated_mount(row), pose["in_sensor_axes"]
    scales, rows = read_raw_v2(d / fname)
    mo = club_motion(rows, ev, tuple(num(row.get(f"gyro_bias_dps_{a}")) or 0.0 for a in "xyz"), measured or (tuple(ax["shaft"]), tuple(ax["face"])),
                     ax["sensor_to_face_m"], club_spec(row.get("club"), settings)["lie_deg"], scales.get("odr_hz"), "cal" if measured else "cad")
    if "why" in mo:
        return mo
    return dict(motion=mo, speed=v[0], path=v[1], attack=v[2], head=head)


def _impact(rel):
    """The moment of the hit already picked in a clip (real ms), or None."""
    for r in [*video_picks(), *auto_rows()]:
        if r.get("video") == rel:
            ms, fr = num(r.get("impact_ms")), num(r.get("impact_frame"))
            return ms if ms is not None else None if fr is None else fr / (num(r.get("fps")) or 240) * 1000
    return None


def _fps(rel):
    """The frame rate a clip was timed with before, or None."""
    return next((num(r.get("fps")) for r in [*video_picks(), *auto_rows()] if r.get("video") == rel and num(r.get("fps"))), None)


def _clips_of(name, swing):
    """data/video paths of every clip of a swing: the ones saved for it, and ones picked by hand from elsewhere."""
    rels = list(session_clip_files(name).get(int(swing), []))
    rels += [r["video"] for r in [*video_picks(), *auto_rows()] if r.get("session") == name and num(r.get("swing")) == swing and _clip(r.get("video"))]
    return list(dict.fromkeys(rels))


def api_shot(q):
    """GET /api/shot?video=data/video/..: what following the ball in this clip needs, and what was found before."""
    p = _clip((q.get("video") or [""])[0])
    if not p:
        return None
    name, swing = _swing_of(p)
    out = {"video": _rel(p), "session": name, "swing": swing, "impact_ms": _impact(_rel(p)), "fps": _fps(_rel(p)), "saved": _public(_read(p)) or None, "club": None}
    if name:
        c = club_of(name, swing)
        out["club"] = {"why": c["why"]} if "why" in c else {"t": [round(t, 3) for t in c["motion"]["t"]], "turns": turns(c["motion"]), "speed": c["speed"],
                                                            "middle": c["head"]["face_centre"], "mesh": c["head"]["mesh"]}
    return out


def _public(d):
    return {k: v for k, v in d.items() if k != "track"} | {"at": d["track"]} if d else {}


def api_shots(q):
    """GET /api/shots: every clip a shot was worked out from, newest first, the clips without a swing, and ?session=&swing='s clips."""
    root = VIDEO.resolve()
    done, loose, mine = [], [], []
    for f in root.rglob("*.shot.json") if root.is_dir() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if _clip(d["video"]) and _side(_clip(d["video"])) == f:
                done.append({k: d.get(k) for k in ("video", "session", "swing", "view", "kind", "result", "ref", "made", "club_used")})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    if SHOTS.is_dir():
        have = {d["video"] for d in done if d.get("result")}
        loose = [_rel(p.resolve()) for p in sorted(SHOTS.iterdir()) if p.suffix.lower() in VIDEO_EXT and _rel(p.resolve()) not in have]
    name, swing = (q.get("session") or [""])[0], num((q.get("swing") or [""])[0])
    if safe_session(name) and swing:
        mine = _clips_of(name, swing)
    done.sort(key=lambda d: d.get("made") or "", reverse=True)
    return {"shots": done, "loose": loose, "mine": mine}


def _track(t, view, turn):
    """The page's track, checked: numbers only, and not too many."""
    def nums(rows, n, most):
        if not isinstance(rows, list) or len(rows) > most:
            raise ValueError
        out = [[float(v) for v in r[:n]] for r in rows]
        if any(len(r) < n or not all(math.isfinite(v) and abs(v) < 1e7 for v in r) for r in out):
            raise ValueError
        return out
    try:
        r = t["rest"]
        (w, h, x, y, rad, sure, t0), = nums([[t["w"], t["h"], r["x"], r["y"], r["r"], r.get("sure", 1), t["t0"]]], 7, 1)
        if not (100 < w < 9000 and 100 < h < 9000 and 2 < rad < 200):
            return None
        return {"view": view, "w": w, "h": h, "turn": turn, "rest": {"x": x, "y": y, "r": rad, "sure": sure}, "t0": t0, "ball": nums(t["ball"], 3, 200), "head": nums(t.get("head") or [], 3, 200)}
    except (KeyError, TypeError, ValueError):
        return None


def save_shot(body):
    """POST /api/shot {video, view, kind, fps (filmed at), track}: works the shot out from what the page found in the clip, and keeps it."""
    p, view, kind = _clip(body.get("video")), body.get("view"), body.get("kind")
    fps = num(body.get("fps", 240))
    if not p or view not in VIEWS or kind not in BALLS or not fps or not 20 <= fps <= 2000:
        return {"ok": False, "error": "unknown clip, view or ball"}
    track = _track(body.get("track"), view, rotation(p))
    if not track:
        return {"ok": False, "error": "the places found in the clip can't be read"}
    name, swing = _swing_of(p)
    c = club_of(name, swing) if name else {"why": "no swing goes with this clip"}
    felt = None
    if view == "behind" and "why" not in c:
        r = strike.api_strike({}, name, swing) or {}
        if r.get("available") and r.get("sure", True):
            felt = {"toe": r["toe"], "high": r["high"], "sd": max(r["pm"].values()) / 1.96}
    r = solve(track, None if "why" in c else c["motion"], None if "why" in c else c, kind, felt)
    if "why" in r:
        return {"ok": False, "error": r["why"][0].upper() + r["why"][1:] + ("?" if ": was " in r["why"] else ".")}
    if "strike" in r and not strike.on_face(r["strike"]):
        r["strike_why"] = "the spot came out off the face, so it isn't shown"
        del r["strike"]
    with _LOCK:
        old = _read(p)
        d = {"video": _rel(p), "session": name, "swing": swing, "view": view, "kind": kind, "fps": fps, "track": track, "result": _round(r), "felt": felt,
             "club_used": None if "why" not in c else c["why"], "ref": old.get("ref"), "made": datetime.now().strftime("%Y-%m-%d %H:%M")}
        _write(p, d)
    return {"ok": True, "saved": _public(d)}


def _round(v):
    if isinstance(v, dict):
        return {k: _round(x) for k, x in v.items()}
    return round(v, 3) if isinstance(v, float) else v


def save_ref(body):
    """POST /api/shot/ref {video, speed mph, launch deg, start deg, carry yd, spin rpm}: what a launch monitor said about the same shot."""
    p, ref = _clip(body.get("video")), {}
    if not p:
        return {"ok": False, "error": "unknown clip"}
    for k, (lo, hi) in REF.items():
        if body.get(k) in (None, ""):
            continue
        v = num(body[k])
        if v is None or not lo <= v <= hi:
            return {"ok": False, "error": f"{k} must be between {lo} and {hi}"}
        ref[k] = v
    with _LOCK:
        d = _read(p)
        if not d:
            return {"ok": False, "error": "work out the shot first"}
        d["ref"] = ref or None
        _write(p, d)
    return {"ok": True, "ref": ref or None}


def spot(name, swing):
    """The strike spot from a clip filmed from behind: {toe, high (mm), pm, felt (weighed in)}, or None. The newest clip counts."""
    best = None
    for rel in _clips_of(name, num(swing) or 0):
        d = _read(_clip(rel)) if _clip(rel) else {}
        r = d.get("result") or {}
        if d.get("view") == "behind" and r.get("strike") and (best is None or d["made"] > best["made"]):
            best = d
    if not best:
        return None
    k = best["result"]["strike"]
    return {"toe": round(k["toe"], 1), "high": round(k["high"], 1), "pm": {a: round(v, 1) for a, v in k["pm"].items()}, "felt": bool(best.get("felt")), "video": best["video"]}


def shot_target(ext):
    """Where a clip without a swing goes: data/video/shots/<day>_NN.mov, never over one that's there."""
    day, n = datetime.now().strftime("%Y-%m-%d"), 1
    while any(SHOTS.glob(f"{day}_{n:02d}.*")):
        n += 1
    return SHOTS / f"{day}_{n:02d}{ext}"
