"""Goals and UI settings, kept per Mac."""
import json

from .common import CAD, num
from .clubs import CLUB_LIMITS, CLUB_TYPICAL, HANDS_IN_DEFAULT, club_key
from .phone import PHONES, _ACCESS
from .recorder import RECORDER
from . import tee
import headmodel
import importer


# ---- goals and UI settings (per Mac, same settings.json as the video inbox)
# Player targets, not accuracy goals. Defaults from vault Notebook/Measurable performance goals.md
# where it has one; the tempo target itself is not confirmed there, so it is editable and flagged.
GOAL_DEFAULTS = {
    "tempo_ratio": 3.0,          # backswing : downswing target
    "tempo_tol_pct": 8.0,        # every swing within ± this % of the target
    "tempo_confirmed": False,    # the user hasn't confirmed the tempo target yet
    "face_tol_deg": 2.0,         # face at impact within ± this many degrees of square
    "speed_target_mph": None,    # club speed target (none until the user sets one)
}
GOAL_LIMITS = {"tempo_ratio": (1.0, 6.0), "tempo_tol_pct": (1.0, 30.0), "face_tol_deg": (0.5, 15.0),
               "speed_target_mph": (10.0, 150.0)}


def api_settings(q=None):
    s = importer.load_settings()
    goals = dict(GOAL_DEFAULTS)
    goals.update({k: v for k, v in (s.get("goals") or {}).items() if k in GOAL_DEFAULTS})
    return {"goals": goals, "goal_defaults": GOAL_DEFAULTS, "ui": s.get("ui") or {},
            "phone_access": bool(s.get("phone_access")), "video_inbox": s.get("video_inbox"),
            "club_specs": s.get("club_specs") or {},
            "club_typical": [{"name": n, "key": club_key(n), "length_in": v[0], "loft_deg": v[1], "lie_deg": v[2]}
                             for n, v in CLUB_TYPICAL.items()],
            "club_limits": CLUB_LIMITS, "hands_in": num(s.get("hands_in")), "hands_default": HANDS_IN_DEFAULT,
            "head_model": s.get("head_model") or "", "arm_timeout_s": num(s.get("arm_timeout_s"))}


def _clean_club_specs(cur, upd):
    """{club name or key: {length_in, loft_deg, lie_deg} | null}: null (or all empty) removes a club's own values."""
    out = dict(cur)
    if not isinstance(upd, dict) or len(upd) > 60:
        return None, "club_specs must be a small object"
    for name, spec in upd.items():
        k = club_key(name)
        if not k:
            return None, "a club needs a name"
        if spec is None:
            out.pop(k, None)
            continue
        if not isinstance(spec, dict):
            return None, f"{name}: expected length_in, loft_deg and lie_deg"
        row = {"name": str(spec.get("name") or name)[:40]}
        for f, (lo, hi) in CLUB_LIMITS.items():
            v = spec.get(f)
            if v in (None, ""):
                continue
            x = num(v)
            if x is None or not lo <= x <= hi:
                return None, f"{name}: {f.split('_')[0]} must be between {lo:g} and {hi:g}"
            row[f] = round(x, 2)
        if len(row) == 1:
            out.pop(k, None)
        else:
            out[k] = row
    return out, None


def save_ui_settings(body):
    """Partial update: {goals: {...}, ui: {...}, phone_access: bool}. Other keys (video_inbox) untouched."""
    s = importer.load_settings()
    kw = {}
    if "goals" in body:
        g = dict(s.get("goals") or {})
        for k, v in (body.get("goals") or {}).items():
            if k not in GOAL_DEFAULTS:
                return {"ok": False, "error": f"unknown goal {k}"}
            if k == "tempo_confirmed":
                g[k] = bool(v)
                continue
            if v is None and k == "speed_target_mph":
                g[k] = None
                continue
            x = num(v)
            lo, hi = GOAL_LIMITS[k]
            if x is None or not lo <= x <= hi:
                return {"ok": False, "error": f"{k} must be between {lo:g} and {hi:g}"}
            g[k] = round(x, 3)
        kw["goals"] = g
    if "ui" in body:
        if not isinstance(body["ui"], dict) or len(json.dumps(body["ui"])) > 4000:
            return {"ok": False, "error": "ui must be a small object"}
        if "tee_in" in body["ui"]:
            v = body["ui"]["tee_in"]
            if v is not None and tee._good(v) is None:
                return {"ok": False, "error": f"the tee height must be between 0 and {tee.MOST:g} in"}
            kw["tee_log"] = tee.noted(s.get("tee_log"), v)
        kw["ui"] = dict(s.get("ui") or {}, **body["ui"])
    if "phone_access" in body:
        kw["phone_access"] = bool(body["phone_access"])
    if "club_specs" in body:
        specs, err = _clean_club_specs(s.get("club_specs") or {}, body["club_specs"])
        if err:
            return {"ok": False, "error": err}
        kw["club_specs"] = specs
    if "hands_in" in body:
        v = body["hands_in"]
        x = None if v in (None, "") else num(v)
        if v not in (None, "") and (x is None or not 0 <= x <= 12):
            return {"ok": False, "error": "hands from the grip end must be between 0 and 12 in"}
        kw["hands_in"] = None if x is None else round(x, 2)
    if "arm_timeout_s" in body:
        v = body["arm_timeout_s"]
        x = None if v in (None, "") else num(v)
        if v not in (None, "") and (x is None or not 10 <= x <= 600):
            return {"ok": False, "error": "the club stays armed 10 to 600 s"}
        kw["arm_timeout_s"] = None if x is None else int(round(x))
    if "head_model" in body:
        hm = str(body["head_model"] or "")
        if hm and not any(m["id"] == hm for m in headmodel.list_models(CAD)):
            return {"ok": False, "error": "no such clubhead model in hardware/cad"}
        kw["head_model"] = hm
    if kw:
        importer.save_settings(**kw)
        if kw.get("head_model", s.get("head_model") or "") != (s.get("head_model") or ""):
            RECORDER.settings_changed()
        _ACCESS[0] = 0.0                      # phone_access() re-reads the file on the next request
    out = dict(api_settings(), ok=True)
    if kw.get("phone_access"):
        st = PHONES.start()                   # the full app needs the phone link running
        if not st.get("ok"):
            out.update(ok=False, error=st.get("error") or "could not start the phone link")
    return out
