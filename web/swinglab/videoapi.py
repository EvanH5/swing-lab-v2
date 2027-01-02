"""Video against sensor: the comparison tables, automatic picks, the sync curve, live clips' clock placement."""
import re
import statistics as st

from .common import GOAL, THRESH, load_corr, num, read_csv, start_at
from .clips import auto_pick, auto_rows, read_frames_log
from .library import read_profile, safe_session, session_who, swing_row, video_picks
from .media import frame_times_cached, media_path
from .rawcapture import analyse_raw, raw_file, raw_video_picks


def api_videos(q):
    corr = load_corr()
    rows = []
    for v in video_picks():
        d = safe_session(v.get("session", ""))
        if not d:
            continue
        sw = next((r for r in read_csv(d / "swings.csv") if r.get("swing") == v.get("swing")), None)
        if not sw:
            continue
        row = swing_row(d.name, sw, corr, session_who(d))
        fps = num(v.get("fps")) or 240
        tk, tp, im = (num(v.get(k)) for k in ("takeaway_frame", "top_frame", "impact_frame"))
        # real ms of each event: the *_ms columns when present (clips that drop frames,
        # 2026-11-11), else frame / fps (evenly spaced clips)
        ms = [num(v.get(k)) for k in ("takeaway_ms", "top_ms", "impact_ms")]
        if None in ms:
            ms = [None if x is None else x / fps * 1000 for x in (tk, tp, im)]
        tk_ms, tp_ms, im_ms = ms
        rec = {"session": d.name, "swing": row["swing"], "club": row.get("club"), "video": v.get("video"),
               "fps": fps, "takeaway_frame": tk, "top_frame": tp, "impact_frame": im,
               "takeaway_ms": tk_ms, "top_ms": tp_ms, "impact_ms": im_ms, "notes": v.get("notes"),
               # down-the-line clips miss the early takeaway (2026-11-11), so they aren't scored
               "scored": "target-line" not in (v.get("notes") or ""),
               "method": v.get("method"), "picked_by": v.get("picked_by"),
               "sketch": {k: row.get(k) for k in ("tempo_start_ms", "tempo_top_ms", "tempo_peak_ms",
                                                  "backswing_ms", "downswing_ms", "tempo_ratio")},
               "board": row["board"],
               # v2: the 1 ms events too (top = the head turns back, up to 0.9.6 the rotation), scored as a second row
               "sketch_1ms": ({"backswing_ms": row.get("v2_backswing_1ms"), "downswing_ms": row.get("v2_downswing_1ms"),
                               "tempo_ratio": row.get("v2_ratio_1ms")} if row["board"] == "v2" else None)}
        if None not in (tk_ms, tp_ms, im_ms):
            vb, vd = tp_ms - tk_ms, im_ms - tp_ms
            rec["video_back"], rec["video_down"], rec["video_ratio"] = vb, vd, vb / vd if vd else None
            peak, top = row.get("tempo_peak_ms"), row.get("tempo_top_ms")
            if peak is not None:
                prof = read_profile(d / (sw.get("profile_file") or ""))
                t_take = peak - (im_ms - tk_ms)
                rec["video_on_sensor"] = {"takeaway": t_take, "top": peak - (im_ms - tp_ms), "impact": peak}
                if prof:
                    rec["rate_at_video_takeaway"] = min(prof, key=lambda p: abs(p[0] - t_take))[1]
                if top is not None and prof:
                    th = {}
                    for thr in THRESH:
                        s = row.get("tempo_start_ms") if thr == 20 else (start_at(prof, thr, top) if start_at else None)
                        th[str(thr)] = (top - s) if s is not None else None
                    rec["back_at"] = th
                    rec["down"] = peak - top
        rows.append(rec)
    # threshold scoring (same goals as video_tempo_compare.py)
    score = []
    for thr in THRESH:
        e_r, e_b = [], []
        for r in rows:
            b = (r.get("back_at") or {}).get(str(thr))
            if b is None or not r.get("down") or r.get("video_ratio") is None or not r.get("scored", True):
                continue
            e_b.append(b - r["video_back"])
            e_r.append((b / r["down"] / r["video_ratio"] - 1) * 100)
        if not e_r:
            continue
        sd = st.stdev(e_r) if len(e_r) > 1 else 0.0
        score.append({"thr": thr, "n": len(e_r), "ratio_mean": st.mean(e_r), "ratio_sd": sd,
                      "ratio_max": max(map(abs, e_r)), "back_mean": st.mean(e_b), "back_max": max(map(abs, e_b)),
                      "ratio_mae": st.mean(map(abs, e_r)), "back_mae": st.mean(map(abs, e_b)),
                      # average goal judged on the mean absolute error, so errors of opposite sign can't cancel
                      "ratio_ok": st.mean(map(abs, e_r)) <= GOAL["ratio"][0] and max(map(abs, e_r)) <= GOAL["ratio"][1],
                      "back_ok": st.mean(map(abs, e_b)) <= GOAL["back"][0] and max(map(abs, e_b)) <= GOAL["back"][1]})
    return {"videos": rows, "thresholds": score, "goals": GOAL}


def _sensor_events(session=None, swing=None, raw=None):
    """(takeaway, top, peak) on the sensor clock (ms) for a swing or a raw-capture swing."""
    if raw:
        p = raw_file(raw)
        a = analyse_raw(p) if p else None
        sw = next((x for x in (a or {}).get("swings", []) if x["n"] == int(swing or 1)), None)
        if sw and "takeaway_ms" in sw:
            return sw["takeaway_ms"], sw["top_ms"], sw["impact_ms"]
        return None
    d = safe_session(session or "")
    if not d:
        return None
    r = next((x for x in read_csv(d / "swings.csv") if str(x.get("swing")) == str(swing)), None)
    ev = tuple(num((r or {}).get(k)) for k in ("tempo_start_ms", "tempo_top_ms", "tempo_peak_ms"))
    return ev if None not in ev else None


def _phases(tk, tp, im):
    if None in (tk, tp, im) or im <= tp:
        return None
    return {"back": tp - tk, "down": im - tp, "ratio": (tp - tk) / (im - tp)}


def api_auto(q):
    """Automatic video picks vs the hand picks and vs the sensor (scored against the notebook goals)."""
    hand = {}
    for v in video_picks():
        ms = [num(v.get(k)) for k in ("takeaway_ms", "top_ms", "impact_ms")]
        if None in ms:
            fps = num(v.get("fps")) or 240
            ms = [None if num(v.get(k)) is None else num(v.get(k)) / fps * 1000 for k in ("takeaway_frame", "top_frame", "impact_frame")]
        hand[v.get("video")] = (ms, v.get("method"))
    for rows in raw_video_picks().values():
        for v in rows:
            hand[v.get("video")] = ([num(v.get(k)) for k in ("takeaway_ms", "top_ms", "impact_ms")], v.get("method"))
    out = []
    for r in auto_rows():
        a = auto_pick(r)
        rec = dict(a, session=r.get("session") or None, raw=r.get("raw") or None, swing=int(num(r.get("swing")) or 1))
        rec["exists"] = bool(media_path(r.get("video") or ""))
        ev = _sensor_events(rec["session"], rec["swing"], rec["raw"])
        auto_ph = _phases(a["takeaway_ms"], a["top_ms"], a["impact_ms"])
        rec["video_phases"] = auto_ph
        if ev:
            rec["sensor"] = dict(_phases(*ev) or {}, takeaway=ev[0], top=ev[1], peak=ev[2])
            if auto_ph and rec["sensor"].get("ratio"):
                sp = rec["sensor"]
                rec["err_sensor"] = {"back": sp["back"] - auto_ph["back"], "down": sp["down"] - auto_ph["down"],
                                     "ratio_pct": (sp["ratio"] / auto_ph["ratio"] - 1) * 100}
        h = hand.get(r.get("video"))
        if h and None not in h[0]:
            hm = h[0]
            rec["hand"] = {"takeaway_ms": hm[0], "top_ms": hm[1], "impact_ms": hm[2], "method": h[1], **(_phases(*hm) or {})}
            if auto_ph:
                rec["err_hand"] = {"takeaway": a["takeaway_ms"] - hm[0], "top": a["top_ms"] - hm[1], "impact": a["impact_ms"] - hm[2],
                                   "back": auto_ph["back"] - rec["hand"]["back"], "down": auto_ph["down"] - rec["hand"]["down"],
                                   "ratio_pct": (auto_ph["ratio"] / rec["hand"]["ratio"] - 1) * 100}
        out.append(rec)
    # every filmed swing/capture that could be analysed (for "analyse all")
    todo = []
    for v in video_picks():
        if "target-line" in (v.get("notes") or ""):
            continue
        if _sensor_events(v.get("session"), v.get("swing")):
            todo.append({"video": v.get("video"), "session": v.get("session"), "swing": int(num(v.get("swing")) or 1), "fps": num(v.get("fps")) or 240})
    for name, rows in raw_video_picks().items():
        for v in rows:
            p = raw_file(v.get("raw") or "")
            if p and _sensor_events(raw=p.stem, swing=int(num(v.get("swing")) or 1)):
                todo.append({"video": v.get("video"), "raw": p.stem, "swing": int(num(v.get("swing")) or 1), "fps": num(v.get("fps")) or 240})
    return {"auto": out, "filmed": todo, "goals": GOAL}


def api_sensor_curve(q):
    """The sensor curve a video is synced to: 200 Hz profile (swing) or the raw capture's filtered rate in 5 ms bins."""
    raw, sess, swing = (q.get("raw") or [""])[0], (q.get("session") or [""])[0], int(num((q.get("swing") or ["1"])[0]) or 1)
    ev = _sensor_events(sess or None, swing, raw or None)
    if not ev:
        return {"error": "the sensor did not time this swing (no takeaway/top/peak), so a video cannot be synced to it"}
    if raw:
        a = analyse_raw(raw_file(raw))
        t, ema = a["_t"], a["_ema"]
        lo, hi = ev[2] - 2600, ev[2] + 400
        bins = {}
        for j in range(len(t)):
            if lo <= t[j] <= hi:
                b = t[j] // 5 * 5
                bins[b] = max(bins.get(b, 0), ema[j])
        pts = [[b, round(v, 1)] for b, v in sorted(bins.items())]
    else:
        d = safe_session(sess)
        row = next((r for r in read_csv(d / "swings.csv") if str(r.get("swing")) == str(swing)), None)
        fname = (row or {}).get("profile_file") or f"swing_{swing:02d}.csv"
        pts = read_profile(d / fname) if re.fullmatch(r"[A-Za-z0-9_.-]+", fname) else []
    return {"pts": pts, "takeaway": ev[0], "top": ev[1], "peak": ev[2]}


def api_video_frames(q):
    rel = (q.get("path") or [""])[0]
    p = media_path(rel)
    if not p:
        return None
    ft = frame_times_cached(p)
    return {"frame_times": ft}


def _raw_video(name, a):
    """Video picks for this capture (data/video/raw_video.csv), compared with the sketch's events."""
    out = []
    picks = list(raw_video_picks().get(name.lower(), []))
    have = {int(num(v.get("swing")) or 1) for v in picks}
    for r in auto_rows():
        if (r.get("raw") or "").lower() == name.lower() and int(num(r.get("swing")) or 1) not in have and media_path(r.get("video") or ""):
            picks.append(dict(r, method=r.get("method"), picked_by="Swing Lab (automatic)", auto="1"))
    for v in picks:
        n = int(num(v.get("swing")) or 1)
        sw = next((x for x in a["swings"] if x["n"] == n), None)
        tk, tp, im = (num(v.get(k)) for k in ("takeaway_ms", "top_ms", "impact_ms"))
        rec = {"swing": n, "video": v.get("video"), "fps": num(v.get("fps")) or 240, "takeaway_ms": tk, "top_ms": tp,
               "impact_ms": im, "method": v.get("method"), "notes": v.get("notes"), "picked_by": v.get("picked_by"),
               "auto": bool(v.get("auto"))}
        if None not in (tk, tp, im) and sw and "ratio" in sw and sw["ratio"]:
            vb, vd = tp - tk, im - tp
            rec.update(video_back=vb, video_down=vd, video_ratio=vb / vd,
                       err_back=sw["back"] - vb, err_down=sw["down"] - vd,
                       err_ratio_pct=(sw["ratio"] / (vb / vd) - 1) * 100,
                       # video events on the sensor clock, lined up at impact = peak
                       video_on_sensor={"takeaway": sw["impact_ms"] - (im - tk), "top": sw["impact_ms"] - (im - tp),
                                        "impact": sw["impact_ms"]},
                       offset_ms=sw["impact_ms"] - im)
        out.append(rec)
    return out


def live_prior(video_rel, session=None, swing=None):
    """Where the clocks put the impact in a live clip, as vsync's shape lag L (video ms = sensor ms + L).
    Video ms 0 = the first recorded frame ~ the first logged frame at or after the recorder started."""
    fl = read_frames_log(video_rel)
    if not fl:
        return {"error": "no frame log for this clip"}
    m, walls = fl["meta"], fl["wall_ms"]
    off = num(m.get("offset_ms")) or 0.0                    # Mac clock - camera device clock
    start = num(m.get("start_wall_ms"))
    first = next((w for w in walls if start is None or w >= start), walls[0] if walls else None)
    imp, peak = num(m.get("impact_wall_ms")), num(m.get("sensor_peak_ms"))
    if peak is None and session and swing:
        ev = _sensor_events(session, swing)
        peak = ev[2] if ev else None
    if first is None or imp is None or peak is None:
        return {"error": "the clip's frame log has no clock anchor"}
    d = sorted(b - a for a, b in zip(walls, walls[1:]) if b > a)
    fps = 1000 / d[len(d) // 2] if d else num(m.get("fps_measured"))
    return {"L": round(imp - (first + off) - peak, 1), "win": 400, "fps": fps, "offset_ms": off, "frames": len(walls)}


def api_live_prior(q):
    return live_prior((q.get("video") or [""])[0], (q.get("session") or [""])[0] or None, (q.get("swing") or [""])[0] or None)
