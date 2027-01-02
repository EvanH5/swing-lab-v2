"""The clubhead's path through a swing, from the club's own sensor. An estimate, checked against video from the front and from down the line.

The gyro turns the club from its resting position at address; the accelerometers, turned the same way and with gravity taken
off, are added up twice. Nothing is assumed about the hands, the shaft's length or the shape of the swing. Contact is the hit
itself; without one it is where the shaft leans 4.4 deg further ahead than at address, as it did at 30 real hits of one player.

World axes: the address is the origin, x the way the face pointed there (level), y to the left of that, z up. Metres.

What the numbers rest on (2026-12-30 and 31, one player, one club). "Down the line" is 16 swings of 2026-12-31 on 240 fps video, compared with
this model before anything was changed for them; that video is itself good to about 1 deg (an estimate):
- HG_*: the 320 g sensor reads a little high past the 16 g one's end. Found from 11 Tempo swings against 240 fps video from
  the front: the head's place was 4.4 cm rms off the video without it and 3.7 cm with it, on swings left out of the fit.
  On 14 other swings the path's top speed came from 2.2 % over the Rapsodo's to 0.1 % over (mean size of the miss 0.9 %, largest 2.3 %).
- The angle of descent agreed with that front video to 1.1 deg rms, but those swings were all much alike (0 to 2 deg down). Down the line it
  was 1.7 deg off (rms) on 10 swings without a hit. On 6 hits the club came down 3 to 4 deg steeper than this says; why isn't known, so
  nothing corrects it and the error given for a hit is wide. Read again by tools/path_video.py, 21 hits of both sessions were 1.4 deg steeper on
  average (largest 4.1). All of them were off a tee, but the ball's height isn't the reason: nothing here is worked out from it.
- The swing path was 2.7 deg off on average down the line (largest 5.3): normal, in to out and out to in swings came out apart. A second session the
  same day, 20 swings after the player was asked to square the face to the tape, in shade: 1.8 (largest 3.8). Part of both is one steady lean to in to
  out, so LEAN = 1.5 deg is taken off the path (and off the plane's way). It was picked from these same 36 swings: 1.3 off on average with it, largest
  3.8. Worked out on one session and tried on the other, which is the fair figure, it left 1.4 and 1.6 (largest 4.1). Read again by
  tools/path_video.py, which finds everything by itself, the video gave 1.9 (largest 4.9) without it,
  1.2 (3.4) with it, and 1.3 (3.8) worked out on one session and tried on the other. No new swings have checked it. The path's error below, 2 deg (one standard deviation), is from that fair figure: 1.6 to 1.9 rms. LEAN = 0 (library.py) turns it off.
  The path is measured from where the face pointed at address, the video from a tape on the mat, so some of the lean may be the player's aim.
  The board's own v2_path_deg_experimental measures it from square to the
  shaft instead, 5 to 10 deg to the right of the face when the hands are ahead of the ball, so the two differ by that much.
  Drift adds only about 1 deg, so one swing against another is better known than either.
- The swing plane is the one the head's way lies in over the last ARC metres before contact, as launch monitors give it (TrackMan: the
  2.5 ft either side; after a hit there is only the near side). On 31 swings without a hit that side alone came within 0.7 deg (one
  standard deviation) of both together, and made-up sensor errors moved it by 0.8. Down the line it was 1.1 deg off on average
  (rms 1.4, largest 2.9), and 0.7 (largest 2.7) in the second session.
- The errors of the lowest point (about 1 in for each deg of descent) and of the speed at contact are worked out from those of the others.
- Where the head is drifts much more than which way it goes: 27 cm (median of 56 swings) by the time it meets the ball. The points
  are brought back to the ball; along the way they were 3 cm off the front videos (rms), and toward or away from the golfer is unchecked.
CASES (web/test/swingpath_cases.json) hold any other version of this to it.
"""
import math
import re

from .common import num, read_csv
from .library import LEAN, safe_session
from .pathvideo import with_video
from .shock import BOARD_MS, first_shock
from .tee import tee_of
from .v2swing import calibrated_mount, read_raw_v2

G = 9.80665
MPH = 2.2369363
STILL = (650.0, 150.0)                                  # ms before the takeaway: the club rests, this is gravity
LOW_END, BLEND = 15.2, 1.5                              # g: from here down to 1.5 g less the 320 g sensor fades out
SHORT = 200.0                                           # ms of rest at the least, to begin where the board saw the club come to rest
HG_SCALE, HG_OFFSET = 0.983, (0.278, -0.030, -0.228)    # the 320 g sensor, after matching it to the other at address (g)
SENSOR_TO_FACE = (-0.00411, 0.00427, -0.00451)          # m, sensor axes: head v2.2 B
CONTACT_LEAN = 4.4                                      # deg: no hit, the shaft leans this much further ahead than at address (firmware 0.9.6)
MAX_OFF = 30.0                                          # deg: at contact the shaft is this close to its address direction
LATE = 8.0                                              # ms: a jolt this long after that lean is the mat or a knock, not the ball
ROCK, SHAKE = 20.0, 0.08                                # deg/s and g (rms): more than this and the club wasn't resting
DOWN, BACK, START = (200.0, 600.0), 2500.0, 20.0        # ms before a hit that the top can be, ms before the top that the swing can start; deg/s: the club sets off
SWUNG = 1000.0                                          # deg/s before the hit, or it was no swing (Evan's hits: 1800 and up)
GAP = 3.0                                               # ms without a sample: the path can't be carried over it
ARC = 0.762                                             # m of the head's way before contact that the swing plane is taken from (2.5 ft)
EVERY = 4.0                                             # ms between the points given back
STATUS = "estimate"
ERRORS = {"descent": (3.5, 2.0), "path": (2.0, 2.0), "low_point_in": (3.5, 2.0), "speed_mph": (1.0, 1.0), "plane": (1.5, 1.5)}    # one standard deviation: (hit, no hit)
PLACE_M = 0.10                                          # m, one standard deviation: the points between address and the ball
# No hit: nothing says where the head passes, so only the sensor's drift is taken out. What gives it away is the hands: full swings bring them to
# about the same place at the top and halfway down in time, whatever the head does at the bottom. Set on 36 swings filmed from down the line on
# 2026-12-31 (one player, one 7 iron): drift at contact = a + b x the hands at the top + c x the hands halfway down, for x, y and z.
GRIP = 0.80                                             # m from the face up the shaft: between the hands
HANDS = ((0.0637, 0.450, 0.693), (-0.2369, 0.592, 0.576), (-1.2314, 0.731, 0.515))
USUAL = ((-0.04, 0.11, 1.07), (-0.32, 0.14, 0.95))      # m from the hands at address: where they are then, and how far off them is no longer such a swing
NEAR = ((0.45, 0.30, 0.18), (0.55, 0.35, 0.30))
DRIFT, DRIFT_S = (-0.17, -0.09, 0.04), 1.66             # m: what the drift comes to on average, this long (s) after the takeaway
# Tried on the session it wasn't set on, the place at contact was 7.6 cm off along the target line, 4.6 sideways and 3.6 in height (rms, 15 swings).


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a):
    n = math.sqrt(_dot(a, a))
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-9 else None


def _less(a, b, k):
    return (a[0] - k * b[0], a[1] - k * b[1], a[2] - k * b[2])


def _turn(q, v):
    """v turned by the unit quaternion q (w, x, y, z)."""
    w, u = q[0], q[1:]
    t = _cross(u, v)
    t = (2 * t[0], 2 * t[1], 2 * t[2])
    c = _cross(u, t)
    return (v[0] + w * t[0] + c[0], v[1] + w * t[1] + c[1], v[2] + w * t[2] + c[2])


def _then(q, r):
    """q followed, in the club's own axes, by the turn r (rad, as a vector)."""
    a = math.sqrt(_dot(r, r))
    s = 0.5 if a < 1e-9 else math.sin(a / 2) / a
    w, x, y, z = q
    c, i, j, k = math.cos(a / 2), r[0] * s, r[1] * s, r[2] * s
    out = (w * c - x * i - y * j - z * k, w * i + x * c + y * k - z * j, w * j - x * k + y * c + z * i, w * k + x * j - y * i + z * c)
    n = math.sqrt(sum(v * v for v in out))
    return tuple(v / n for v in out)


def _no(why):
    return {"available": False, "why": why}


def swing_path(rows, shaft, face, bias, takeaway_ms, top_ms, board_hit_ms=None, address_ms=None, keep=None, tee_in=None):
    """The path of the middle of the face.

    rows: read_raw_v2's (t_ms, gyro x y z deg/s, low-g x y z g, high-g x y z g). shaft, face, bias: sensor axes, unit
    vectors and deg/s. board_hit_ms: when the board felt a hit, if it did. address_ms: when the club came to rest (v2_address_start_ms).
    tee_in: inches from the mat to the bottom of the ball at a hit, 0 = on the mat, None = not known. It moves only the points: every number
    comes from the way the head was going, not from where it was.
    Which side the golfer stands on is read from the lean of the shaft.
    Returns {"available": False, "why"} or: status, hit (True/False), contact_ms, path_deg (+ = in to out, against where
    the face pointed at address, with LEAN taken off), lean_off_deg (what was taken off: the points below still have it), descent_deg (+ = coming down), plane_deg (how far the swing plane
    is tilted up from the ground, 90 = upright), plane_way_deg (which way that plane runs along the ground, signs and error as path_deg), low_point_in (inches past contact, - = before it), speed_mph
    (at contact), top_speed_mph, plus_minus {descent_deg, path_deg, plane_deg, low_point_in, speed_mph, place_m}, address, club and points.
    club: the face and shaft at contact by the board's own rules (v2swing.cpp): face_deg (+ closed) and lean_deg against
    square to the shaft at address, loft_deg, lie_deg, face_rate_dps, path_deg and attack_deg. address: its face_deg, loft_deg and lie_deg at rest.
    points: [t_ms, x, y, z, shaft x, y, z] every 4 ms from 150 ms before the takeaway (after a hit the gyro is upset, so they
    end there). end_ms: from there on the club can't be followed (a hit, a knock or missing samples), or None. peak_dps: the fastest turn
    up to contact. At a hit the points are brought back to the ball, rise_m above the address place. Without one nothing says that the club came back
    there: only the drift is taken out (_place), and place is where the head then passes, m from its address place. off_cm is the raw miss. What is
    taken out goes bit by bit from the takeaway on, and at contact neither the speed nor the direction changes. Against 11 front videos the path
    fitted as well with that as without (3.3 and 3.5 cm rms). Every number is worked out before it.
    keep: a dict that gets every reading for tools/path_video.py, before that is taken out: way [(t_ms, face, shaft, speed)], turns [(q, rad/s)], axes.
    """
    if takeaway_ms is None or top_ms is None or not takeaway_ms < top_ms:
        return _no("The start or the top of the swing wasn't found.")
    n = len(rows)
    since = takeaway_ms - STILL[0]
    if address_ms is not None and address_ms <= takeaway_ms - STILL[1] - SHORT:
        since = max(since, address_ms)                       # a rest shorter than SHORT says too little: ROCK and SHAKE judge it
    still = [i for i in range(n) if since <= rows[i][0] < takeaway_ms - STILL[1]]
    if len(still) < 20:
        return _no("The club rested too briefly before the swing.")
    start = still[-1] + 1
    late = next((i for i in range(start, n) if rows[i][0] > top_ms), n)
    shock = first_shock(rows[late:], board_hit_ms)          # the last reading before a jolt on the way down
    shock = None if shock is None else late + shock
    if board_hit_ms is not None and (shock is None or abs(rows[shock][0] - board_hit_ms) > BOARD_MS):
        return _no("The club felt a hit, but its moment can't be read well enough.")
    if shock is not None and rows[shock + 1][0] - rows[shock][0] > GAP:
        shock = None                                         # not a jolt: samples are missing in between
    end = n if shock is None else shock + 1               # from the jolt on the gyro is upset
    if end - late < 20:
        return _no("The recording stops before the club comes down.")

    mean = [sum(rows[i][k] for i in still) / len(still) for k in range(10)]
    g0 = math.sqrt(_dot(mean[4:7], mean[4:7]))
    rock = math.sqrt(sum((rows[i][1 + k] - bias[k]) ** 2 for i in still for k in range(3)) / len(still))
    shake = math.sqrt(sum((rows[i][4 + k] - mean[4 + k]) ** 2 for i in still for k in range(3)) / len(still))
    if not 0.9 < g0 < 1.1 or rock > ROCK or shake > SHAKE:
        return _no("The club wasn't at rest before the swing.")
    up = _unit(mean[4:7])
    ex = _unit(_less(face, up, _dot(face, up)))
    aim = _unit(_cross(up, _less(shaft, up, _dot(shaft, up))))      # square to the shaft, as the board measures lean
    if ex is None or aim is None:
        return _no("The club's directions at address can't be read.")
    if _dot(aim, ex) < 0:
        aim = tuple(-v for v in aim)
    ey = _cross(up, ex)

    def world(v):
        return (_dot(ex, v), _dot(ey, v), _dot(up, v))
    offset = [mean[7 + k] - mean[4 + k] for k in range(3)]
    want = math.degrees(math.asin(max(-1.0, min(1.0, _dot(shaft, aim))))) + CONTACT_LEAN
    ahead = _unit(world(aim))

    def force(r):
        """What the accelerometers feel, g: the 16 g sensor, and the 320 g one where that nears its end."""
        lo = r[4:7]
        k = max(0.0, min(1.0, (LOW_END - max(abs(v) for v in lo)) / BLEND))
        if k == 1.0:
            return lo
        return [k * lo[a] + (1 - k) * ((r[7 + a] - offset[a]) * HG_SCALE - HG_OFFSET[a]) for a in range(3)]

    q, v, p = (1.0, 0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
    w0 = tuple(math.radians(rows[start][1 + k] - bias[k]) for k in range(3))
    f = world(force(rows[start]))
    a0 = tuple((f[k] / g0 - (k == 2)) * G for k in range(3))
    lever0 = world(SENSOR_TO_FACE)
    path, turns, before, contact, rest, cut = [], [], None, None, world(shaft), end < n
    for i in range(start, end):
        r = rows[i]
        if i > start:
            dt = (r[0] - rows[i - 1][0]) / 1000
            if dt * 1000 > GAP:                              # the path ends here
                if contact is None:
                    return _no("Too many samples are missing during the swing.")
                shock, cut = None, True
                break
            w = tuple(math.radians(r[1 + k] - bias[k]) for k in range(3))
            q = _then(q, tuple((w[k] + w0[k]) / 2 * dt for k in range(3)))
            f = world(_turn(q, force(r)))
            a = tuple((f[k] / g0 - (k == 2)) * G for k in range(3))
            nv = tuple(v[k] + (a[k] + a0[k]) / 2 * dt for k in range(3))
            p = tuple(p[k] + (nv[k] + v[k]) / 2 * dt for k in range(3))
            w0, a0, v = w, a, nv
        lever, stick = world(_turn(q, SENSOR_TO_FACE)), world(_turn(q, shaft))
        rolling = _cross(world(_turn(q, w0)), lever)         # the face goes round the sensor; world() keeps the hand of the axes
        turns.append((q, w0))
        path.append((r[0], tuple(p[k] + lever[k] - lever0[k] for k in range(3)), stick, tuple(v[k] + rolling[k] for k in range(3))))
        if contact is None and r[0] > top_ms:
            to_go = math.degrees(math.asin(max(-1.0, min(1.0, _dot(stick, ahead))))) - want
            if to_go <= 0 and before is not None and before > 0 and _dot(stick, rest) > math.cos(math.radians(MAX_OFF)):
                contact = len(path) - 1 if before >= -to_go else len(path) - 2
            before = to_go
    hit = shock is not None and (board_hit_ms is not None or contact is None or path[-1][0] - path[contact][0] <= LATE)
    if hit:                                                  # the jolt itself; one after the ball's place leaves the lean's moment
        contact = len(path) - 1
        if _dot(path[contact][2], rest) < math.cos(math.radians(MAX_OFF)):
            return _no("Something struck the club before it was back at the ball.")
    if contact is None or contact < 10 or (not hit and contact > len(path) - 4):
        return _no("The club doesn't come back to the ball in this recording.")

    vx, vy, vz = path[contact][3]
    level, fast = math.hypot(vx, vy), math.sqrt(vx * vx + vy * vy + vz * vz)
    if fast < 3:
        return _no("The club is too slow at the ball.")
    descent = -math.degrees(math.atan2(vz, level))
    # how fast the way it goes turns upward, over the last 8 ms: carried on, it gives the lowest point (after a hit there is nothing to read)
    back = next(i for i in range(contact, -1, -1) if path[contact][0] - path[i][0] >= 8 or i == 0)
    ux, uy, uz = path[back][3]
    bend = (math.atan2(vz, level) - math.atan2(uz, math.hypot(ux, uy))) / ((path[contact][0] - path[back][0]) / 1000)
    low = level * math.radians(descent) / bend / 0.0254 if bend > 5 else None
    if low is not None and abs(low) > 20:
        low = None
    plane = _plane([s[1] for s in path[:contact + 1]], rest[1] < 0)
    top = max(math.sqrt(_dot(s[3], s[3])) for s in path)
    side, air = (vy if rest[1] < 0 else -vy), 0 if hit else 1      # rest[1] < 0: the shaft leans to a left-hander's side
    # the middle of the face rests as high as the middle of a ball on the mat (20.6 and 21.3 mm), so on a tee it meets the ball that much higher
    rise = tee_in * 0.0254 if hit and tee_in else 0.0
    raw, began = path[contact][1], takeaway_ms
    place, place_from = ((0.0, 0.0, rise), "ball") if hit else _place(path, contact, takeaway_ms, top_ms)
    miss = _less(raw, place, 1)
    if keep is not None:
        keep.update(way=path, turns=turns, axes=(ex, ey, up))
    points, last, off = [], -1e9, _less(raw, (0.0, 0.0, rise), 1)
    for i, (t, x, s, _) in enumerate(path):
        u = max(0.0, min(1.0, (t - began) / (path[contact][0] - began)))
        x = _less(x, miss, u * u * (3 - 2 * u))
        if t - last >= EVERY - 0.01 or i == contact:
            points.append([round(t, 2)] + [round(u, 4) for u in x + s])
            last = t
    return {"available": True, "status": STATUS, "hit": hit, "contact_ms": round(path[contact][0], 2),
            "path_deg": round(math.degrees(math.atan2(side, vx)) - LEAN, 2), "lean_off_deg": LEAN, "descent_deg": round(descent, 2),
            "plane_deg": plane and round(plane[0], 2), "plane_way_deg": plane and round(plane[1] - LEAN, 2),
            "low_point_in": None if low is None else round(low, 2), "speed_mph": round(fast * MPH, 2),
            "top_speed_mph": round(max(top, fast) * MPH, 2),
            "plus_minus": {"descent_deg": ERRORS["descent"][air], "path_deg": ERRORS["path"][air], "plane_deg": ERRORS["plane"][air],
                           "low_point_in": ERRORS["low_point_in"][air], "speed_mph": ERRORS["speed_mph"][air], "place_m": PLACE_M},
            "end_ms": round(path[-1][0], 2) if cut else None, "rise_m": round(rise, 4), "off_cm": round(100 * math.sqrt(_dot(off, off)), 1),
            "place": [round(v, 4) for v in place], "place_from": place_from, "from_ms": round(began, 2),
            "peak_dps": round(max(math.degrees(math.sqrt(_dot(t[1], t[1]))) for t in turns[:contact + 1])),
            "address": {k: v for k, v in _club(((1.0, 0.0, 0.0, 0.0), (0.0, 0.0, 0.0)), shaft, face, up, aim, aim).items() if k in ("face_deg", "loft_deg", "lie_deg")},
            "club": _club(turns[contact], shaft, face, up, aim, _turn_back((vx, vy, vz), ex, ey, up)),
            "points": points}


def _place(path, contact, takeaway_ms, top_ms):
    """Where the head passes at contact when nothing was hit, m from its address place: the raw way less its drift; and what gave that away:
    "hands", or "time" when the hands weren't where a full swing takes them: then it is only the usual drift for so long a swing."""
    t, x = path[contact][0], path[contact][1]
    side = -1.0 if path[0][2][1] < 0 else 1.0                  # a left-hander's is the mirror image

    def hands(ms):
        i = next(i for i, s in enumerate(path) if s[0] >= ms)
        h = tuple(path[i][1][k] - path[0][1][k] + GRIP * (path[i][2][k] - path[0][2][k]) for k in range(3))
        return (h[0], side * h[1], h[2])
    at = hands(top_ms), hands((top_ms + t) / 2)
    if all(abs(at[j][k] - USUAL[j][k]) <= NEAR[j][k] for j in range(2) for k in range(3)):
        drift, how = [a + b * at[0][k] + c * at[1][k] for k, (a, b, c) in enumerate(HANDS)], "hands"
    else:
        drift, how = [v * ((t - takeaway_ms) / 1000 / DRIFT_S) ** 2 for v in DRIFT], "time"
    return (x[0] - drift[0], x[1] - side * drift[1], max(0.0, x[2] - drift[2])), how       # not into the mat: that would have been felt


def moved(p, t, place):
    """How far a point at the time t of swing_path()'s answer p moves when the head passes at place (m) instead."""
    u = max(0.0, min(1.0, (t - p["from_ms"]) / (p["contact_ms"] - p["from_ms"])))
    return [(a - b) * u * u * (3 - 2 * u) for a, b in zip(place, p["place"])]


def _plane(way, left):
    """(tilt from the ground, way along the ground + = in to out), deg, of the plane that the last ARC metres of way lie in; None if they are too straight."""
    end, far, i = way[-1], 0.0, len(way) - 1
    total = (0.0, 0.0, 0.0)                                  # twice the area between the way and its chord, as a vector: square to the plane
    while i > 0 and far < ARC:
        a, b = _less(way[i - 1], end, 1), _less(way[i], end, 1)
        total, step = _less(total, _cross(a, b), -1), _less(a, b, 1)
        far += math.sqrt(_dot(step, step))
        i -= 1
    n = _unit(total)
    if n is None or far < ARC or math.sqrt(_dot(total, total)) < 0.004:      # m2; a real swing's is about 0.05
        return None
    if n[2] < 0:
        n = (-n[0], -n[1], -n[2])
    x, y = (n[1], -n[0]) if n[1] > 0 else (-n[1], n[0])      # along the ground in the plane, forwards
    return math.degrees(math.acos(min(1.0, n[2]))), math.degrees(math.atan2(y if left else -y, x))


def find_swing(rows, bias):
    """The start and the top of a swing that hit something, from the raw rows by the board's rules (phases.cpp), or None. For club software that
    took the shaking after the hit for the swing. -> {address_ms, takeaway_ms, top_ms (the turn reverses), valley_ms (the slowest moment)}."""
    shock = first_shock(rows)
    if shock is None:
        return None
    t, rate, ema, hist = [r[0] for r in rows[:shock + 1]], [], 0.0, []
    W = [[r[1 + k] - bias[k] for k in range(3)] for r in rows[:shock + 1]]
    for w in W:
        hist = [w] + hist[:2]
        ema += 0.5 * (math.sqrt(sum(sorted(x[k] for x in hist)[len(hist) // 2] ** 2 for k in range(3))) - ema)
        rate.append(ema)
    down = [i for i in range(shock + 1) if t[shock] - DOWN[1] <= t[i] <= t[shock] - DOWN[0]]
    if not down:
        return None
    valley = min(down, key=rate.__getitem__)
    first = next((i for i in range(valley) if t[i] >= t[valley] - BACK), 0)
    if valley - first < 100:
        return None
    fast = max(range(first, valley), key=rate.__getitem__)
    if rate[fast] < 2 * START or rate[valley] > 0.5 * rate[fast] or max(rate[valley:]) < SWUNG:
        return None                                          # no slowing down between the way back and the way down, or a waggle and a knock

    def smooth(i):
        a = rate[max(0, i - 14):i + 15]
        return sum(a) / len(a)
    start = fast
    while start > 0 and smooth(start) > START:
        start -= 1
    if start == 0:
        return None
    rest = start
    while rest > 0 and smooth(rest - 1) <= START:
        rest -= 1
    axis = _unit([sum(w[k] for w in W[start:valley + 1]) for k in range(3)])
    along = [_dot(w, axis) for w in W]
    five = [sum(along[i - 4:i + 1]) for i in range(fast + 4, shock + 1)]
    turns = [fast + 4 + i - 2 for i in range(1, len(five)) if five[i - 1] > 0 >= five[i]]
    top = min(turns, key=lambda i: abs(i - valley)) if turns else valley
    return {"address_ms": t[rest], "takeaway_ms": t[start], "top_ms": t[top], "valley_ms": t[valley]}


def _turn_back(v, ex, ey, up):
    """A world vector in the sensor's axes at address."""
    return tuple(v[0] * ex[k] + v[1] * ey[k] + v[2] * up[k] for k in range(3))


def _club(turn, shaft, face, up, aim, v):
    """The face and shaft after a turn (q, rad/s), as v2swing.cpp gives them. All in the sensor's axes at address."""
    q, w = turn
    s, f = _turn(q, shaft), _turn(q, face)
    side = _less(shaft, up, _dot(shaft, up))                 # the golfer's side
    flat = _less(f, up, _dot(f, up))
    deg, sine = math.degrees, lambda x: math.degrees(math.asin(max(-1.0, min(1.0, x))))
    hand = 1 if _dot(_cross(aim, side), up) >= 0 else -1
    right = _cross(aim, up)
    if _dot(right, side) > 0:
        right = tuple(-x for x in right)
    return {"face_deg": round(hand * deg(math.atan2(_dot(up, _cross(aim, flat)), _dot(aim, flat))), 2), "lean_deg": round(sine(_dot(s, aim)), 2),
            "loft_deg": round(sine(_dot(f, up)), 2), "lie_deg": round(sine(_dot(s, up)), 2), "face_rate_dps": round(deg(_dot(w, shaft)), 0),
            "path_deg": round(deg(math.atan2(_dot(v, right), _dot(v, aim))), 1), "attack_deg": round(sine(_dot(v, up) / math.sqrt(_dot(v, v))), 1)}


def api_swingpath(q, name, swing):
    """GET /api/swingpath/<session>/<swing>: swing_path() for a recorded v2 swing, with the path from its video if it has one (pathvideo.py)."""
    d = safe_session(name)
    if not d:
        return None
    row = next((r for r in read_csv(d / "swings.csv") if str(r.get("swing")) == str(swing)), None)
    fname = (row or {}).get("raw_file") or ""
    if not row or not re.fullmatch(r"raw_\d+\.csv", fname) or not (d / fname).exists():
        return _no("There is no raw recording of this swing.")
    from .reread import found                                # reread.py builds on this file
    row, mount = found(d, row), calibrated_mount(row)
    if not mount:
        return _no("The path needs the club's alignment calibration.")
    bias = tuple(num(row.get(f"gyro_bias_dps_{a}")) or 0.0 for a in "xyz")
    felt = row.get("v2_ball") == "yes"
    p = swing_path(read_raw_v2(d / fname)[1], *mount, bias, num(row.get("v2_takeaway_ms")), num(row.get("v2_top_ms")),
                   num(row.get("v2_impact_ms")) if felt else None, num(row.get("v2_address_start_ms")), tee_in=tee_of(name, swing))
    return with_video(p, name, swing)
