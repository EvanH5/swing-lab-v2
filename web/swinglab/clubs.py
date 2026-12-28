"""Clubs (Settings > Clubs), the clubhead model the replay draws, and the settings sent to the board."""
import re
import traceback

from .common import CAD, num
import headmodel
import importer


# ---- clubs (Settings > Clubs): length, loft and lie per club, typical values until the player
# enters their own. The replay pivots the club about the middle of the hands, so its length is the
# club's length minus how far down the grip the hands are.
CLUB_TYPICAL = {        # name: (length in, loft deg, lie deg): typical modern steel-shafted set, men's
    "Driver": (45.5, 10.5, 58.0), "3 Wood": (43.0, 15.0, 58.5), "5 Wood": (42.0, 18.0, 59.0),
    "3 Hybrid": (40.5, 19.0, 59.5), "4 Hybrid": (40.0, 22.0, 60.0),
    "4 Iron": (38.5, 21.0, 61.0), "5 Iron": (38.0, 24.0, 61.5), "6 Iron": (37.5, 27.0, 62.0),
    "7 Iron": (37.0, 31.0, 62.5), "8 Iron": (36.5, 35.0, 63.0), "9 Iron": (36.0, 40.0, 63.5),
    "Pitching Wedge": (35.75, 45.0, 64.0), "Approach Wedge": (35.5, 50.0, 64.0),
    "Sand Wedge": (35.25, 56.0, 64.0), "Lob Wedge": (35.0, 60.0, 64.0), "Putter": (34.0, 3.0, 70.0),
}
CLUB_FALLBACK = "Approach Wedge"       # the club every swing so far was made with
HANDS_IN_DEFAULT = 4.0                 # grip end to the middle of the hands (assumed until measured)
CLUB_LIMITS = {"length_in": (25.0, 50.0), "loft_deg": (0.0, 70.0), "lie_deg": (45.0, 80.0)}


def club_key(c):
    """'7iron', '7 Iron' and '7 iron' are the same club (clubpicker.js clubKey)."""
    return re.sub(r"[^a-z0-9]+", "", str(c or "").lower())


def club_spec(club, settings=None):
    """The club's length / loft / lie: the player's own (Settings), else typical, else assumed."""
    s = settings if settings is not None else importer.load_settings()
    mine = s.get("club_specs") or {}
    hands = num(s.get("hands_in"))
    hands = HANDS_IN_DEFAULT if hands is None else hands
    k = club_key(club)
    typ = {club_key(n): (n, v) for n, v in CLUB_TYPICAL.items()}
    base_name, source = club or CLUB_FALLBACK, "typical"
    if k in typ:
        base_name, (L, loft, lie) = typ[k][0], typ[k][1]
    else:
        L, loft, lie = CLUB_TYPICAL[CLUB_FALLBACK]
        source = "assumed"
    own = mine.get(k) if k else None
    if isinstance(own, dict):
        L = num(own.get("length_in")) or L
        loft = num(own.get("loft_deg")) if num(own.get("loft_deg")) is not None else loft
        lie = num(own.get("lie_deg")) or lie
        base_name, source = own.get("name") or base_name, "yours"
    return {"name": base_name, "club": club, "source": source, "length_in": L, "loft_deg": loft, "lie_deg": lie,
            "hands_in": hands, "hands_assumed": num(s.get("hands_in")) is None,
            "length_m": round((L - hands) * 0.0254, 4), "assumed": source != "yours"}


HEAD_ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError)    # a frame or pose file gone wrong


def head_meta(settings=None, swing_head=None):
    """The clubhead model the replay draws (Settings > Clubs, else the newest in hardware/cad). swing_head: the
    head the swing's sensor sat in (v2_head): then a model of that head, the chosen one if it is one."""
    s = settings if settings is not None else importer.load_settings()
    try:
        models = headmodel.list_models(CAD)
        if not models:
            return None
        want = s.get("head_model")
        mid = want if any(m["id"] == want for m in models) else models[0]["id"]
        if swing_head:
            of = [m["id"] for m in models if (headmodel.sensor_pose(CAD, m["id"]) or {}).get("head") == swing_head]
            mid = mid if mid in of or not of else of[0]
        return headmodel.meta(CAD, mid)
    except HEAD_ERRORS as e:
        return {"error": str(e)}


def chosen_head_lever(settings=None):
    """(sensor_to_face_m or None, note for the Record page, problem or None) for the head chosen in Settings >
    Clubs. No head chosen ("newest" is only for drawing: the board may be on the bench) = 0, 0, 0. None = a head
    is chosen but its files can't be read here: the board keeps what it has, and the page says so."""
    s = settings if settings is not None else importer.load_settings()
    want = s.get("head_model")
    if not want:
        return (0.0, 0.0, 0.0), "no clubhead chosen (sensor on the bench)", None
    try:
        m, why = headmodel.meta(CAD, want), "its files aren't in hardware/cad on this Mac"
    except HEAD_ERRORS as e:
        m, why = None, f"its files can't be read ({type(e).__name__}: {e})"
    if m and m["sensor"]:
        r = tuple(round(x, 4) for x in m["sensor"]["sensor_to_face_m"])
        return r, "sensor to face %+.1f, %+.1f, %+.1f mm (%s)" % (*(1000 * x for x in r), m["name"]), None
    if m and not list((CAD / want).parent.glob("sensor_pose*.json")):
        return (0.0, 0.0, 0.0), f"{m['name']}: no sensor position file, so no club angles", None
    if m:
        why = "its sensor_pose file is damaged or doesn't name this head"
    return None, "sensor position unchanged", (f"The clubhead chosen in Settings > Clubs ({want}) can't be used: {why}. The club keeps "
                                               "the sensor position it had, so check the club angles.")


def api_headmodels(q):
    s = importer.load_settings()
    models = headmodel.list_models(CAD)
    cur = head_meta(s)
    return {"models": [dict({k: m[k] for k in ("id", "name", "folder", "frame_assumed")},
                            sensor=bool(headmodel.sensor_pose(CAD, m["id"]))) for m in models],
            "selected": s.get("head_model") or "", "current": cur and cur.get("id"),
            "folder": "hardware/cad"}


def head_mesh_path(q):
    mid = (q.get("id") or [""])[0]
    if not mid or ".." in mid.split("/"):
        return None
    try:
        return headmodel.mesh_file(CAD, importer.APP_DIR / "head_cache", mid)
    except HEAD_ERRORS:
        traceback.print_exc()
        return None


def board_settings(club):
    """The board's club settings for a club (Settings > Clubs): its name, the hands-to-face length (club
    length minus how far down the grip the hands are) that speed (a) uses as the radius, and the sensor's
    distance to the face in the chosen head (sketch 0.7.0+ knows its head by it; 0, 0, 0 = not in a head).
    head_note / head_problem are for the Record page, not the board."""
    s = importer.load_settings()
    c = club_spec(club, s)
    arm = num(s.get("arm_timeout_s"))
    lever, note, problem = chosen_head_lever(s)
    out = {"club": str(club or c["name"] or "club")[:15],
            "grip_to_face_m": round(min(1.3, max(0.3, c["length_m"])), 4),
            "head_note": note, "head_problem": problem,
            "arm_timeout_s": int(arm) if arm else 60}       # sketch 0.5.6+: how long it stays armed
    if lever is not None:
        out["sensor_to_face_m"] = lever
    return out
