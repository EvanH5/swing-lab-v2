#!/usr/bin/env python3
"""Swing simulator: synthetic sensor streams with a known truth, for testing the v2
algorithms (tempo, phases, speed x3, address loft/lie, face angle, impact) before real
v2 data exists.

Model (kinematic, right-handed golfer, single swing plane):
  world: +x toward the target, +z up, +y = z x x toward the golfer (a right-hander
  faces -y, so the target is on the golfer's left).
  The swing plane holds the target line and the address shaft (tilted at the lie).
  Arm link (swing centre -> hands, ARM m) turns by alpha(t) in the plane; the club
  (hands -> head, CLUB m) adds the wrist hinge beta(t); the face rolls about the shaft
  by gamma(t) (negative = opening). Backswing and follow-through are cubic Hermite
  moves, the downswing accelerates into impact (arm u^p, release 1-(1-u)... late).
  The sensor sits in the head at OFFSET from the face centre (club axes), mounted like
  v1 / the v2 CAD: +Z out of the face, +X to the heel along the face, +Y = Z x X.
  Sensor output = rotation rate (body frame) and specific force (a - g) at the sensor,
  then bias, noise, quantisation and clipping per channel.
  --head v2.2 puts the sensor where the CAD of the printed head has it instead
  (hardware/cad/v2.2 mockup/sensor_pose_v2.2.json: +Z INTO the head, +Y to the toe), with
  the head's loft and lie, a 7-iron's length, and the face centre off the shaft axis as in
  the real head (so the face closing moves it). --pose-shift-mm and the mount tilts then
  say how far the real card is from the CAD.
  Ball strike (--ball): a ~0.5 ms half-sine shock along -face normal at impact and a
  speed loss; without it, an air swing.
  --strike TOE,HIGH,NS,MS (with --head v2.2, instead of --ball): what a push of NS newton-seconds, MS long, TOE mm toward
  the toe and HIGH mm up from the middle of the face, does to the printed head: it slows and twists. A foam ball is about
  0.4 N s, a rubber tee 0.06 to 0.25. From web/swinglab/strike_model.json, which web/tools/strike_model.py works out.

Realistic swings (all off by default, so older results stay the same; analysis/v2_monte_carlo.py draws them):
  --plane-top-deg / --plane-impact-deg  the club leaves the address plane: steeper (+) at the top, and by this much
                    again at impact. The change of plane on the way down is what gives a swing path that isn't 0.
  --pull-mm              the hands pull away from the target around the top: the head turns round before the club stops turning
  --sway-mm / --lift-mm  the swing centre moves away from the target and back past it / up through impact
  --lag-deg / --lead-deg / --droop-deg  the shaft bends: head behind the hands early in the downswing, ahead at
                    impact, and toe-down at impact (turning the head about the hands: a simple stand-in for bending)
  --tremor-deg      the hands are never quite still: slow wobble (0.4-3 Hz) at address and through the swing
  --ring-g / --ring-dps / --twist-dps  after a strike the head rings (60-150 Hz, dying in ~12 ms) and twists
  --sensor-errors K sensor errors a still period can't remove, K x their spread (see SENSOR_ERRORS)
  --hg-lag-ms       the high-g readings come this much later than the low-g ones
  --cal-level-deg   v2cal: the table the face lies on isn't level, x,y

Outputs (in --out, default <project>/data/processed/v2_sim/):
  <name>.csv        v2 raw format (data dictionary: "v2 raw swing"), or the v1 raw
                    stream format (n,btn,ax,ay,az,temp,gx,gy,gz) with --mode v1
  <name>_truth.json event times, club speed (peak, at impact, where), address
                    loft/lie, face angle/dynamic loft/lie at impact, sensor settings
Noise and bias figures for v2 come from the datasheet's typical values (DS14623 Table 3,
2026-11-23): noise density x bandwidth, zero-rate / zero-g offsets. The bench check (G1)
replaces them with measured ones.

Usage: python3 swing_sim.py --name sim_01 [--mode v2|v1] [--ratio 3.1] [--down-ms 450]
       [--loft 50] [--lie 64] [--face-impact 0] [--ball] [--seed 1] ...
Stdlib only.
"""
import argparse, json, math, random, sys
from pathlib import Path

G = 9.80665
REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "logger"))


# ------------------------------------------------------------------ math helpers
def add(a, b): return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
def sub(a, b): return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
def mul(a, k): return [a[0] * k, a[1] * k, a[2] * k]
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
def norm(a): return math.sqrt(dot(a, a))
def unit(a): n = norm(a); return mul(a, 1 / n)


def qaxis(axis, ang):
    s = math.sin(ang / 2)
    ax = unit(axis)
    return [math.cos(ang / 2), ax[0] * s, ax[1] * s, ax[2] * s]


def qmul(a, b):
    w, x, y, z = a
    W, X, Y, Z = b
    return [w * W - x * X - y * Y - z * Z, w * X + x * W + y * Z - z * Y,
            w * Y - x * Z + y * W + z * X, w * Z + x * Y - y * X + z * W]


def qconj(q): return [q[0], -q[1], -q[2], -q[3]]


def qrot(q, v):
    r = qmul(qmul(q, [0, *v]), qconj(q))
    return r[1:]


def hermite(u, p0, p1, m0, m1):
    """Cubic Hermite on u in [0,1]; m0/m1 are slopes per unit u."""
    u2, u3 = u * u, u * u * u
    return ((2 * u3 - 3 * u2 + 1) * p0 + (u3 - 2 * u2 + u) * m0
            + (-2 * u3 + 3 * u2) * p1 + (u3 - u2) * m1)


# ------------------------------------------------------------------ swing model
class Swing:
    def __init__(s, a):
        s.a = a
        s.t_addr = a.address_ms / 1000
        s.td = a.down_ms / 1000
        s.tb = s.td * a.ratio
        s.t_top = s.t_addr + s.tb
        s.t_imp = s.t_top + s.td
        s.tf = a.follow_ms / 1000
        s.t_fin = s.t_imp + s.tf
        s.t_end = s.t_fin + a.finish_still_ms / 1000
        r = math.radians
        s.A_top, s.B_top, s.C_top = r(a.arm_top), r(a.hinge_top), r(a.roll_top)
        s.C_imp = r(a.face_impact)   # face roll at impact vs address (+ = closed)
        s.p, s.k = a.arm_power, a.release_power
        lie = r(a.lie)
        # plane basis: e2 = from the hands down the shaft toward the ball at address
        s.e1 = [1.0, 0.0, 0.0]
        s.e2 = [0.0, -math.cos(lie), -math.sin(lie)]   # away from the golfer (-y) and down
        s.n_plane = cross(s.e1, s.e2)       # + about this turns e2 toward -x (away from the target)
        s.centre = [0.0, 0.0, a.centre_height]
        # address club frame (club axes): toe = +y (level), shaft = toward the grip, face normal
        loft = r(a.loft)
        s.shaft0 = mul(s.e2, -1.0)
        s.face0 = [math.cos(loft), 0.0, math.sin(loft)]
        s.toe0 = [0.0, -1.0, 0.0]          # toe away from the golfer
        # sensor axes at address: +Z out of the face, +X to the heel along the face
        z = unit(s.face0)
        x = unit(sub(mul(s.toe0, -1.0), mul(z, dot(mul(s.toe0, -1.0), z))))
        y = cross(z, x)
        if a.pose:                         # the CAD's sensor axes: columns of head<-sensor
            x, y, z = ([c[1], -c[0], c[2]] for c in zip(*a.pose["rotation_head_from_sensor"]))
        # mounting error: the sensor sits tilted in the head (the alignment calibration finds it)
        qm = qmul(qaxis([1, 0, 0], math.radians(a.mount_tilt_x)), qaxis([0, 1, 0], math.radians(a.mount_tilt_y)))
        if a.mount_tilt_z:
            qm = qmul(qm, qaxis([0, 0, 1], math.radians(a.mount_tilt_z)))
        R = lambda v: qrot(qmul(qaxis(x, 0), qm), v)   # tilt about the sensor's own axes
        mx = add(add(mul(x, R([1, 0, 0])[0]), mul(y, R([1, 0, 0])[1])), mul(z, R([1, 0, 0])[2]))
        my = add(add(mul(x, R([0, 1, 0])[0]), mul(y, R([0, 1, 0])[1])), mul(z, R([0, 1, 0])[2]))
        mz = add(add(mul(x, R([0, 0, 1])[0]), mul(y, R([0, 0, 1])[1])), mul(z, R([0, 0, 1])[2]))
        s.sens0 = (unit(mx), unit(my), unit(mz))
        # head position at address: on the ground in front of the golfer
        s.L = a.club_m
        s.arm = a.arm_m
        # where the face centre is relative to the hinge line, and sensor offset (club axes, m)
        s.offset = [a.offset_toe_mm / 1000, a.offset_shaft_mm / 1000, a.offset_face_mm / 1000]
        s.offset_w = add(add(mul(s.toe0, s.offset[0]), mul(s.shaft0, s.offset[1])), mul(s.face0, s.offset[2]))
        s.fc_w = None                      # face centre from the shaft axis's end (None: on it)
        if a.pose:
            # head axes (x heel->toe, y target, z up) -> world at address
            H = lambda v: [v[1], -v[0], v[2]]
            p = a.pose
            chip = [c + d for c, d in zip(p["chip_centre"], a.shift_head_mm)]
            s.offset_w = H([(c - f) / 1000 for c, f in zip(chip, p["face_centre"])])
            s.fc_w = H([(f - o) / 1000 for f, o in zip(p["face_centre"], p["shaft_axis_point"])])
        s.v_loss = a.ball_speed_loss if a.ball else 0.0
        s.real = any((a.plane_top_deg, a.plane_impact_deg, a.sway_mm, a.lift_mm, a.pull_mm, a.lag_deg, a.lead_deg, a.droop_deg, a.tremor_deg))
        rr = random.Random(a.seed + 5000)               # its own generator: the noise below stays the same
        s.tremor = [[(rr.uniform(0.4, 3.0), rr.uniform(0, 2 * math.pi), math.radians(a.tremor_deg) * rr.gauss(0, 1) / 2)
                     for _ in range(4)] for _ in range(3)]

    def extra(s, t):
        """Realistic extras at t: (plane turn, hinge from shaft bend, droop, tremor x3 [rad], centre shift [m])."""
        a, rad = s.a, math.radians
        smooth = lambda u: u * u * u * (10 - 15 * u + 6 * u * u)        # 0 to 1, no kink in rate or acceleration
        ramp = lambda t0, t1: smooth(min(1.0, max(0.0, (t - t0) / (t1 - t0))))
        up, down, after = ramp(s.t_addr, s.t_top), ramp(s.t_top, s.t_imp + 0.3 * s.td), ramp(s.t_imp, s.t_fin)
        d1 = smooth(1 / 1.3)                            # "down" at impact: these are still moving when the ball is hit
        k = down / d1
        plane = rad(a.plane_top_deg) * up + rad(a.plane_impact_deg - a.plane_top_deg) * k
        # shaft: loads (head lags) in the first half of the downswing, then swings through to lead + droop at impact
        u = min(1.0, max(0.0, (t - s.t_top) / s.td))
        load = (16 * u * u * (1 - u) ** 2) if 0 < u < 1 else 0.0
        late = smooth(min(1.0, max(0.0, (t - s.t_top - 0.5 * s.td) / (0.6 * s.td)))) / smooth(1 / 1.2) * (1 - after)
        bend = rad(a.lag_deg) * load - rad(a.lead_deg) * late       # + about the plane normal = away from the target
        droop = rad(a.droop_deg) * late
        w = [sum(A * math.sin(2 * math.pi * f * t + ph) for f, ph, A in c) for c in s.tremor]
        pull = ramp(s.t_top - 0.1, s.t_top + 0.1) - ramp(s.t_top + 0.1, s.t_imp - 0.05)
        shift = [((-up + 1.6 * k) * a.sway_mm - pull * a.pull_mm) / 1000, 0.0, k * a.lift_mm / 1000]
        return plane, bend, droop, w, shift

    # angles (arm alpha, hinge beta, roll gamma) at time t
    def angles(s, t):
        a = s
        if t <= s.t_addr:
            return 0.0, 0.0, 0.0
        if t <= s.t_top:                                   # backswing
            u = (t - s.t_addr) / s.tb
            return (hermite(u, 0, a.A_top, 0, 0), hermite(u, 0, a.B_top, 0, 0),
                    hermite(min(1, u * 1.05), 0, a.C_top, 0, 0))   # roll finishes slightly early
        if t <= s.t_imp:                                   # downswing
            u = (t - s.t_top) / s.td
            alpha = a.A_top * (1 - u ** s.p)
            beta = a.B_top * (1 - u ** s.k)
            gamma = a.C_top + (a.C_imp - a.C_top) * u ** s.a.roll_release   # monotone face closing
            return alpha, beta, gamma
        # follow-through: Hermite from the impact rates to a held finish
        u = min(1.0, (t - s.t_imp) / s.tf)
        da = -a.A_top * s.p * s.tf / s.td                 # slopes per unit u
        db = -a.B_top * s.k * s.tf / s.td
        dg = s.a.roll_release * (a.C_imp - a.C_top) * s.tf / s.td
        return (hermite(u, 0, -math.radians(110), da, 0), hermite(u, 0, -math.radians(60), db, 0),
                hermite(u, a.C_imp, a.C_imp + math.radians(70), dg, 0))

    def pose(s, t):
        """club rotation quaternion (address -> now) and face-centre position."""
        al, be, ga = s.angles(t)
        if s.real:
            return s.pose_real(t, al, be, ga)
        q_swing = qaxis(s.n_plane, al + be)
        q_roll = qaxis(s.shaft0, ga)
        q = qmul(q_swing, q_roll)
        d_arm = qrot(qaxis(s.n_plane, al), s.e2)
        d_club = qrot(q_swing, s.e2)
        hands = add(s.centre, mul(d_arm, s.arm))
        head = add(hands, mul(d_club, s.L))
        if s.fc_w:
            head = add(head, qrot(q, s.fc_w))
        return q, head

    def pose_real(s, t, al, be, ga):
        plane, bend, droop, w, shift = s.extra(t)
        q_plane = qaxis(s.e1, plane)                    # the whole swing tips about the target line through its centre
        al, be, ga = al + w[0], be + bend, ga + w[1]
        q_arm = qmul(q_plane, qaxis(s.n_plane, al))
        # droop: about the target line, at the hands (+ = toe down); part of the club's own frame, before the roll
        q_club = qmul(q_plane, qmul(qaxis(s.n_plane, al + be), qaxis(s.e1, droop + w[2])))
        q = qmul(q_club, qaxis(s.shaft0, ga))
        hands = add(add(s.centre, shift), mul(qrot(q_arm, s.e2), s.arm))
        head = add(hands, mul(qrot(q_club, s.e2), s.L))
        if s.fc_w:
            head = add(head, qrot(q, s.fc_w))
        return q, head

    def sensor_pos(s, t):
        q, head = s.pose(t)
        return add(head, qrot(q, s.offset_w)), q

    def sample(s, t, h=2e-4):
        """true rate (dps, sensor axes) and specific force (g, sensor axes) at t."""
        q0, _ = s.pose(t - h / 2)
        q1, _ = s.pose(t + h / 2)
        dq = qmul(qconj(q0), q1)               # body-frame increment (club frame = address axes)
        if dq[0] < 0:
            dq = [-c for c in dq]
        w_addr = mul(dq[1:], 2 / h)            # rad/s in address-club axes
        p_m, _ = s.sensor_pos(t - h)
        p_0, q = s.sensor_pos(t)
        p_p, _ = s.sensor_pos(t + h)
        acc = mul(add(sub(p_p, mul(p_0, 2)), p_m), 1 / (h * h))   # m/s^2, world
        f_world = add(acc, [0.0, 0.0, G])                         # a - g (g points down)
        f_addr = qrot(qconj(q), f_world)                          # into address-club axes
        x, y, z = s.sens0
        w = [math.degrees(dot(w_addr, e)) for e in (x, y, z)]
        f = [dot(f_addr, e) / G for e in (x, y, z)]
        return w, f

    def head_speed(s, t, h=1e-4):
        _, a = s.pose(t - h)
        _, b = s.pose(t + h)
        v = norm(sub(b, a)) / (2 * h)
        if t > s.t_imp:
            v *= 1 - s.v_loss
        return v


# ------------------------------------------------------------------ sensor models
CH_V2 = {   # full scale, units per LSB, noise rms, bias spread (sd). Noise measured in the bench
            # still tests (2026-11-26_bench_04 warm, bench_05 cold, 5 min each, same numbers): gyro
            # 0.096-0.100 dps, low-g 1.34-1.71 mg, high-g 29-32 mg (worst axis used). Bias spreads stay
            # at the datasheet limits (+/-1 dps, +/-12 mg, +/-1.5 g); one board measured 0.21 dps,
            # 0.03 g, 0.19 g, so they are pessimistic on purpose.
    "g": dict(fs=4000.0, lsb=0.140, noise=0.10, bias=2.0),
    "a": dict(fs=16.0, lsb=0.000488, noise=0.0017, bias=0.010),
    "h": dict(fs=341.0, lsb=0.010417, noise=0.032, bias=1.0),
}
CH_V1 = {   # MPU-6050 as configured in swing_lab (noise from the v1 statics)
    "g": dict(fs=2000.0, lsb=1 / 16.4, noise=0.15, bias=2.0),
    "a": dict(fs=16.0, lsb=1 / 2048, noise=0.004, bias=0.02),
}


# Errors that stay after the board's own corrections (spread, one standard deviation). gyro_scale: the datasheet's
# +/-0.3 % sensitivity tolerance (DS14623 Table 3). xl_left: what the accelerometer calibration left. The rest is NOT in the
# datasheet: gyro_cross (axis misalignment, 0.5 %; the low-g axes measured about 1 %), gyro_g (dps per g) and hg_scale are
# assumptions, until the board is measured.
SENSOR_ERRORS = {"gyro_scale": 0.003, "gyro_cross": 0.005, "gyro_g": 0.03, "xl_scale": 0.003, "xl_left": 0.004, "hg_scale": 0.02}


class SensorErrors:
    def __init__(e, a):
        r, k = random.Random(a.seed_sensor if a.seed_sensor is not None else a.seed + 7000), a.sensor_errors
        d = lambda n, sd: [k * r.gauss(0, sd) for _ in range(n)]
        E = SENSOR_ERRORS
        e.M = [[(1 if i == j else 0) + d(1, E["gyro_scale"] if i == j else E["gyro_cross"])[0] for j in range(3)] for i in range(3)]
        e.gg = [d(3, E["gyro_g"]) for _ in range(3)]
        e.xs, e.xl_left, e.hs = d(3, E["xl_scale"]), d(3, E["xl_left"]), d(3, E["hg_scale"])
        e.on = k > 0

    def gyro(e, w, f):
        return [dot(e.M[i], w) + dot(e.gg[i], f) for i in range(3)] if e.on else w

    def low(e, f): return [v * (1 + c) + o for v, c, o in zip(f, e.xs, e.xl_left)] if e.on else f
    def high(e, f): return [v * (1 + c) for v, c in zip(f, e.hs)] if e.on else f


def quant(v, ch):
    c = round(v / ch["lsb"])
    lim = min(32767, int(ch["fs"] / ch["lsb"]))
    return max(-lim, min(lim, c))


def shock(t, t_imp, amp_g, width_s=0.00045):
    if t_imp <= t < t_imp + width_s:
        return amp_g * math.sin(math.pi * (t - t_imp) / width_s)
    return 0.0


def address_truth(s):
    """Loft and lie at address: the set ones, or with a tremor the mean over the last 0.3 s before the club moves."""
    if not s.real:
        return {"loft_deg": s.a.loft, "lie_deg": s.a.lie, "face_deg": 0.0}
    qs = [s.pose(s.t_addr - 0.3 * k / 30)[0] for k in range(31)]
    mean = lambda v: unit([sum(c) for c in zip(*(qrot(q, v) for q in qs))])
    f, h = mean(s.face0), mean(s.shaft0)
    return {"loft_deg": round(math.degrees(math.asin(f[2])), 3), "lie_deg": round(math.degrees(math.asin(h[2])), 3),
            "face_deg": round(math.degrees(math.atan2(f[1], f[0])), 3)}


def truth(s):
    """event times, speeds and impact geometry from the noiseless model."""
    a = s.a
    ts = [i / 4000 for i in range(int(s.t_end * 4000))]
    sp = [(t, s.head_speed(t)) for t in ts if s.t_top <= t <= s.t_imp + 0.05]
    # the top: where the club head turns round. A bending shaft makes that a little later than the hands' turn.
    t_top = s.t_top
    if s.real:
        turn = lambda t: sum(s.angles(t)[:2]) + s.extra(t)[1] + s.extra(t)[3][0]
        t_top = max((t for t in ts if s.t_top - 0.15 <= t <= s.t_imp - 0.05 and turn(t + 1e-4) >= turn(t - 1e-4)), default=s.t_top)
    td = s.t_imp - t_top
    # the same two moments as a camera facing the player sees them: the sensor 5 mm from its address spot (depth left out),
    # and its furthest point toward the target near the top
    p0 = s.sensor_pos(s.t_addr)[0]
    seen = [(t, sub(s.sensor_pos(t)[0], p0)) for t in ts if s.t_addr <= t <= t_top + 0.1]
    head_start = max((t for t, p in seen if t < t_top and math.hypot(p[0], p[2]) < 0.005), default=s.t_addr)
    head_top = max(((p[0], t) for t, p in seen if t > t_top - 0.1))[1]
    tpk, vpk = max(sp, key=lambda x: x[1])
    q_imp, _ = s.pose(s.t_imp)
    shaft = qrot(q_imp, s.shaft0)
    face = qrot(q_imp, s.face0)
    # face angle at impact: horizontal direction of the face normal vs the target (+ = closed = left for RH)
    face_ang = math.degrees(math.atan2(face[1], face[0]))   # +y = toward the golfer = left of target
    dyn_loft = math.degrees(math.asin(max(-1, min(1, face[2]))))
    dyn_lie = math.degrees(math.asin(max(-1, min(1, shaft[2]))))
    shaft_lean = math.degrees(math.atan2(shaft[0], math.hypot(shaft[1], shaft[2])))   # + = grip toward the target
    # face-centre velocity just before impact: path (+ = in-to-out, i.e. toward -y) and attack (+ = up)
    _, h0 = s.pose(s.t_imp - 2e-4)
    _, h1 = s.pose(s.t_imp - 1e-6)
    vel = sub(h1, h0)
    path = math.degrees(math.atan2(-vel[1], vel[0]))
    attack = math.degrees(math.atan2(vel[2], math.hypot(vel[0], vel[1])))
    # takeaway the way the sensor rule defines it: noiseless |w| (15 ms mean) first above 20 dps
    t20 = None
    win = []
    for i in range(int(s.t_addr * 4000), int(s.t_top * 4000)):
        t = i / 4000
        w, _ = s.sample(t)
        win.append(norm(w))
        win = win[-60:]
        if len(win) == 60 and sum(win) / 60 > 20:
            t20 = t - 0.0075
            break
    return {
        "events_ms": {"address_start": 0, "first_motion": round(s.t_addr * 1000, 2),
                      "takeaway": round(t20 * 1000, 2) if t20 else None,
                      "top": round(t_top * 1000, 2), "impact": round(s.t_imp * 1000, 2),
                      "finish": round(s.t_fin * 1000, 2),
                      "head_start": round(head_start * 1000, 2), "head_top": round(head_top * 1000, 2)},
        "backswing_ms": round(t_top * 1000 - (t20 or s.t_addr) * 1000, 2),
        "downswing_ms": round(td * 1000, 2),
        "tempo_ratio": round((t_top - (t20 or s.t_addr)) / td, 4),
        "tempo_ratio_from_first_motion": round(s.tb / s.td, 4),
        "speed": {"at_impact_mps": round(s.head_speed(s.t_imp - 1e-6), 3),
                  "peak_mps": round(vpk, 3), "peak_ms": round(tpk * 1000, 2),
                  "at_impact_mph": round(s.head_speed(s.t_imp - 1e-6) / 0.44704, 2)},
        "address": address_truth(s),
        "impact": {"face_angle_deg": round(face_ang, 3), "dynamic_loft_deg": round(dyn_loft, 3),
                   "dynamic_lie_deg": round(dyn_lie, 3), "shaft_lean_deg": round(shaft_lean, 3),
                   "path_deg": round(path, 3), "attack_deg": round(attack, 3),
                   "ball": bool(a.ball or a.strike), "strike": a.strike},
        "notes": "face angle + = closed (toward the left of the target for a right-hander); "
                 "events: first_motion = club starts moving, takeaway = noiseless rate (15 ms mean) above "
                 "20 dps (the sensor rule), top = arm + hinge at rest (with the realistic options: the head turning round), impact = club back at its address "
                 "position; backswing_ms/ratio use takeaway; head_start, head_top = as a camera facing the player sees them",
    }


def cal_rows(s, a, rnd, chans, bias):
    """Alignment calibration recording: 2 s with the face flat on a level table (face
    down), 1 s still, then a slow roll about the shaft (club held at its address lie,
    ~120 dps back and forth). Same v2 row format as a swing."""
    fs = a.odr
    x, y, z = s.sens0
    rows = []
    # orientation taking the face normal to straight down (club frame -> world)
    f = s.face0
    err = SensorErrors(a)
    axis = cross(f, [0, 0, -1])
    ang = math.acos(max(-1, min(1, dot(f, [0, 0, -1]))))
    q_down = qaxis(axis, ang) if norm(axis) > 1e-9 else [1, 0, 0, 0]
    if any(a.cal_level_deg):
        q_down = qmul(qmul(qaxis([1, 0, 0], math.radians(a.cal_level_deg[0])), qaxis([0, 1, 0], math.radians(a.cal_level_deg[1]))), q_down)
    T1, T2, T3 = 2.0, 1.0, 4.0
    n = int((T1 + T2 + T3) * fs)
    for i in range(n):
        t = i / fs
        if t < T1:
            q, w_addr = q_down, [0.0, 0.0, 0.0]
        elif t < T1 + T2:
            q, w_addr = [1, 0, 0, 0], [0.0, 0.0, 0.0]
        else:
            u = (t - T1 - T2) / T3
            th = math.radians(120) * math.sin(2 * math.pi * u)            # roll angle
            dth = math.radians(120) * 2 * math.pi / T3 * math.cos(2 * math.pi * u)
            q = qaxis(s.shaft0, th)
            w_addr = mul(s.shaft0, dth)                                    # body = address axes
        g_body = qrot(qconj(q), [0.0, 0.0, 1.0])                           # specific force at rest = up
        w = [math.degrees(dot(w_addr, e)) for e in (x, y, z)]
        fsens = [dot(g_body, e) for e in (x, y, z)]
        w, fsens = err.gyro(w, fsens), err.low(fsens)
        g = [quant(w[k] + bias["g"][k] + rnd.gauss(0, chans["g"]["noise"]), chans["g"]) for k in range(3)]
        lo = [quant(fsens[k] + bias["a"][k] + rnd.gauss(0, chans["a"]["noise"]), chans["a"]) for k in range(3)]
        hi = [quant(fsens[k] + bias["h"][k] + rnd.gauss(0, chans["h"]["noise"]), chans["h"]) for k in range(3)]
        rows.append((int(round(t * 1e6)), *g, *lo, *hi, int(round((a.temp_c - 25) * 256))))
    return rows


STRIKE_MODEL = REPO / "web" / "swinglab" / "strike_model.json"


def strike_load(a):
    """--strike: a function (seconds since contact) -> what the hit adds to the rate (deg/s) and acceleration (g), sensor axes."""
    m = json.loads(STRIKE_MODEL.read_text(encoding="utf-8"))
    toe, high, ns, ms = a.strike
    load = m["loads"][min(range(len(m["contact_ms"])), key=lambda i: abs(m["contact_ms"][i] - ms))]
    R, last = m["axes_from_sensor"], len(load[0]) - 1

    def at(dt):
        u = dt * 1000 / m["step_ms"]
        j = int(u)
        if not 0 <= u or j >= last:
            return [0.0] * 3, [0.0] * 3
        v = [ns * sum(k * (x[j][c] * (1 - u + j) + x[j + 1][c] * (u - j)) for k, x in zip((1, toe, high), load)) for c in range(6)]
        return tuple([sum(R[i][k] * w[i] for i in range(3)) for k in range(3)] for w in (v[:3], v[3:]))
    return at


def simulate(a):
    rnd = random.Random(a.seed)
    s = Swing(a)
    fs = a.odr
    n = int(s.t_end * fs)
    chans = CH_V2 if a.mode in ("v2", "v2cal") else CH_V1
    if a.ideal:   # no noise, no bias: isolates the algorithms' own error
        chans = {k: dict(c, noise=0.0, bias=0.0) for k, c in chans.items()}
    bias = {k: [rnd.gauss(0, c["bias"]) for _ in range(3)] for k, c in chans.items()}
    if a.seed_sensor is not None:                       # one sensor: the same offsets in all its recordings
        rs = random.Random(a.seed_sensor + 9000)
        bias = {k: [rs.gauss(0, c["bias"]) for _ in range(3)] for k, c in chans.items()}
    clock = 1 + a.clock_ppm * 1e-6
    rows = []
    err = SensorErrors(a)
    ring = random.Random(a.seed + 6000)
    ring_f, ring_ph = [ring.uniform(60, 150) for _ in range(6)], [ring.uniform(0, 2 * math.pi) for _ in range(6)]
    ring_a = [ring.gauss(0, 1) for _ in range(6)]
    strike = strike_load(a) if a.strike else None
    for i in range(n):
        t = i / fs
        w, f = s.sample(t)
        s_f = f
        if strike:
            dw, df = strike(t - s.t_imp)
            w, f = add(w, dw), add(f, df)
        if a.ball and t >= s.t_imp and (a.ring_g or a.ring_dps or a.twist_dps):
            dt = t - s.t_imp
            amp = math.exp(-dt / 0.012) * (1 - math.exp(-dt / 0.0004))
            c = [ring_a[j] * amp * math.sin(2 * math.pi * ring_f[j] * dt + ring_ph[j]) for j in range(6)]
            f = [f[k] + a.ring_g * c[k] for k in range(3)]
            w = [w[k] + a.ring_dps * c[3 + k] for k in range(3)]
            tw = a.twist_dps * math.exp(-dt / 0.008) * (1 - math.exp(-dt / 0.0004))
            w = [w[k] + tw * dot(s.shaft0, s.sens0[k]) for k in range(3)]
        # the sensor's output is low-pass filtered: average the shock over the sample
        # interval (a 0.45 ms shock can fall between two point samples at 1.92 kHz)
        sh = (sum(shock(t - (j + 0.5) / (8 * fs), s.t_imp, a.shock_g) for j in range(8)) / 8) if a.ball else 0.0
        if sh and a.pose:   # shock along -face normal, in the sensor's axes
            f = [f[k] - sh * dot(s.face0, s.sens0[k]) for k in range(3)]
        elif sh:   # shock along -face normal (club axes) -> sensor +Z is the face normal
            f = [f[0], f[1], f[2] - sh]
        fl, fh = err.low(f), err.high(f)
        if a.hg_lag_ms:      # what high-g showed a moment ago (its filter's delay against low-g's)
            past = s.sample(max(0.0, t - a.hg_lag_ms / 1000))[1]
            fh = err.high([past[k] + f[k] - s_f[k] for k in range(3)])
        w = err.gyro(w, f)
        g = [quant(w[k] + bias["g"][k] + rnd.gauss(0, chans["g"]["noise"]), chans["g"]) for k in range(3)]
        lo = [quant(fl[k] + bias["a"][k] + rnd.gauss(0, chans["a"]["noise"]), chans["a"]) for k in range(3)]
        if a.mode == "v2":
            hi = [quant(fh[k] + bias["h"][k] + rnd.gauss(0, chans["h"]["noise"]), chans["h"]) for k in range(3)]
            tus = int(round(t * 1e6 * clock))
            rows.append((tus, *g, *lo, *hi, int(round((a.temp_c - 25) * 256))))
        else:
            rows.append((i, 0, *lo, int(round((a.temp_c - 36.53) * 340)), *g))
    return s, rows, bias


SHAFT_HEADS = {"v2.2": ("v2.2 mockup/sensor_pose_v2.2.json", 37.0)}   # pose file, typical 7-iron length (in)
HANDS_M = 0.038                     # hands below the top of the grip (user, 2026-12-18: 25-50 mm, use 38)


def load_head(a):
    """--head: the pose file's geometry into the arguments (always its loft and lie; its length unless
    --club-m is given). --offset-*-mm don't apply: --pose-shift-mm moves the card."""
    from project_paths import PROJECT
    f, length_in = SHAFT_HEADS[a.head]
    a.pose = json.loads((PROJECT / "hardware" / "cad" / f).read_text(encoding="utf-8"))
    u, v, w = a.pose_shift_mm
    L = math.radians(a.pose["loft_deg"])   # face frame (toe, up the face, out of the face) -> head axes
    a.shift_head_mm = [u, -v * math.sin(L) + w * math.cos(L), v * math.cos(L) + w * math.sin(L)]
    a.loft = a.pose["loft_deg"]
    a.lie = a.pose["lie_deg"]
    if a.club_m is None:
        a.club_m = round(length_in * 0.0254 - HANDS_M, 4)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", default="sim_01")
    ap.add_argument("--out", default=None)
    ap.add_argument("--mode", choices=["v2", "v1", "v2cal"], default="v2",
                    help="v2 swing, v1 swing (v1 stream format), or v2cal = alignment calibration recording")
    ap.add_argument("--mount-tilt-x", type=float, default=0, help="deg, sensor tilt in the head about its X")
    ap.add_argument("--mount-tilt-y", type=float, default=0, help="deg, sensor tilt in the head about its Y")
    ap.add_argument("--mount-tilt-z", type=float, default=0, help="deg, sensor turned in the head about its Z")
    ap.add_argument("--head", choices=sorted(SHAFT_HEADS), help="the sensor sits in this printed head (CAD pose; sets loft, lie, length)")
    ap.add_argument("--pose-shift-mm", type=lambda t: [float(x) for x in t.split(",")], default=[0.0, 0.0, 0.0],
                    help="with --head: card off its CAD place, toe,up-the-face,out-of-the-face")
    ap.add_argument("--odr", type=float, default=None, help="Hz (v2 default 1920, v1 1000)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--address-ms", type=float, default=1200)
    ap.add_argument("--ratio", type=float, default=3.1)
    ap.add_argument("--down-ms", type=float, default=450)
    ap.add_argument("--follow-ms", type=float, default=500)
    ap.add_argument("--finish-still-ms", type=float, default=600)
    ap.add_argument("--arm-top", type=float, default=80, help="deg, arm turn in the plane at the top")
    ap.add_argument("--hinge-top", type=float, default=60, help="deg, wrist hinge at the top")
    ap.add_argument("--roll-top", type=float, default=-64, help="deg, face roll about the shaft at the top")
    ap.add_argument("--face-impact", type=float, default=0, help="deg, face roll at impact vs address (+ closed)")
    ap.add_argument("--arm-power", type=float, default=3.0)
    ap.add_argument("--release-power", type=float, default=5.0)
    ap.add_argument("--roll-release", type=float, default=5.0, help="face-closing rate at impact, x the mean")
    ap.add_argument("--loft", type=float, default=50)
    ap.add_argument("--lie", type=float, default=64)
    ap.add_argument("--club-m", type=float, default=None, help="hands to face centre, m (0.89; with --head a 7-iron's)")
    ap.add_argument("--arm-m", type=float, default=0.60)
    ap.add_argument("--centre-height", type=float, default=1.40)
    ap.add_argument("--offset-toe-mm", type=float, default=-15)
    ap.add_argument("--offset-shaft-mm", type=float, default=-5)
    ap.add_argument("--offset-face-mm", type=float, default=-12, help="sensor behind the face (negative)")
    ap.add_argument("--ball", action="store_true")
    ap.add_argument("--strike", type=lambda t: [float(x) for x in t.split(",")], default=None, help="toe mm, high mm, N s, ms: a hit on the printed head")
    ap.add_argument("--shock-g", type=float, default=1500)
    ap.add_argument("--ball-speed-loss", type=float, default=0.2)
    ap.add_argument("--clock-ppm", type=float, default=0)
    ap.add_argument("--temp-c", type=float, default=28)
    xy = lambda t: [float(x) for x in t.split(",")]
    for k, h in (("plane-top-deg", "the club above the address plane at the top"), ("plane-impact-deg", "... and at impact"),
                 ("sway-mm", "swing centre away from the target at the top"), ("lift-mm", "swing centre up at impact"),
                 ("pull-mm", "hands away from the target around the top"),
                 ("lag-deg", "shaft bend, head behind"), ("lead-deg", "shaft bend at impact, head ahead"),
                 ("droop-deg", "shaft bend at impact, toe down"), ("tremor-deg", "size of the hands' wobble"),
                 ("ring-g", "head ringing after a strike"), ("ring-dps", "the same on the gyro"),
                 ("twist-dps", "head twist after an off-centre strike"), ("hg-lag-ms", "high-g readings this much later than low-g"),
                 ("sensor-errors", "x the spreads in SENSOR_ERRORS")):
        ap.add_argument(f"--{k}", type=float, default=0.0, help=h)
    ap.add_argument("--seed-sensor", type=int, default=None, help="one sensor for many swings (default: from --seed)")
    ap.add_argument("--cal-level-deg", type=xy, default=[0.0, 0.0], help="v2cal: tilt of the table, x,y")
    ap.add_argument("--ideal", action="store_true", help="no sensor noise or bias")
    a = ap.parse_args()
    a.pose = None
    if a.strike and (len(a.strike) != 4 or a.head != "v2.2" or a.ball):
        ap.error("--strike takes four numbers, with --head v2.2 and without --ball")
    if a.head:
        load_head(a)
    if a.club_m is None:
        a.club_m = 0.89
    if a.odr is None:
        a.odr = 1000.0 if a.mode == "v1" else 1920.0
    # the centre must put the head on the ground at address
    lie = math.radians(a.lie)
    a.centre_height = (a.arm_m + a.club_m) * math.sin(lie)
    if a.out:
        out = Path(a.out)
    else:
        from project_paths import PROJECT
        out = PROJECT / "data" / "processed" / "v2_sim"
    out.mkdir(parents=True, exist_ok=True)

    s, rows, bias = simulate(a)
    if a.mode == "v2cal":
        rnd = random.Random(a.seed + 1000)
        ch = {k: dict(c, noise=0.0, bias=0.0) for k, c in CH_V2.items()} if a.ideal else CH_V2
        rows = cal_rows(s, a, rnd, ch, bias)
    tr = truth(s)
    tr["settings"] = {k: v for k, v in vars(a).items() if k not in ("out", "pose")}
    tr["sensor_bias"] = bias
    xs, ys, zs = s.sens0
    tr["club_in_sensor_axes"] = {   # unit vectors (sensor axes) of the club's directions
        "shaft": [round(dot(s.shaft0, e), 6) for e in (xs, ys, zs)],
        "face": [round(dot(unit(s.face0), e), 6) for e in (xs, ys, zs)],
        "up_at_address": [round(dot([0, 0, 1], e), 6) for e in (xs, ys, zs)],
        "face_centre_to_sensor_m": [round(dot(s.offset_w, e), 6) for e in (xs, ys, zs)],
    }
    path = out / f"{a.name}.csv"
    with open(path, "w") as f:
        if a.mode in ("v2", "v2cal"):
            ch = CH_V2
            f.write("# swing_lab_v2 raw swing, format 1 (simulated by swing_sim.py)\n")
            f.write(f"# odr_hz={a.odr:g} gyro_mdps_per_lsb={ch['g']['lsb'] * 1000:g} xl_mg_per_lsb={ch['a']['lsb'] * 1000:g} "
                    f"hg_mg_per_lsb={ch['h']['lsb'] * 1000:g} temp_lsb_per_c=256 temp_offset_c=25\n")
            f.write("t_us,gx,gy,gz,ax,ay,az,hx,hy,hz,temp\n")
        else:
            f.write("n,btn,ax,ay,az,temp,gx,gy,gz\n")
        for r in rows:
            f.write(",".join(map(str, r)) + "\n")
    (out / f"{a.name}_truth.json").write_text(json.dumps(tr, indent=1))
    sp = tr["speed"]
    print(f"{path}: {len(rows)} samples at {a.odr:g} Hz; ratio {tr['tempo_ratio']:.2f}, "
          f"speed at impact {sp['at_impact_mps']:.1f} m/s ({sp['at_impact_mph']:.1f} mph), "
          f"face at impact {tr['impact']['face_angle_deg']:+.1f} deg")


if __name__ == "__main__":
    main()
