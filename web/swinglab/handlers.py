"""HTTP: the routes, the local handler, and the phone link's two handlers."""
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
import ipaddress
import json
import mimetypes
import re
import sys
import time
import traceback

from .common import CODE, RAW, ROOT, STATIC, VIDEO, num
from .api import (api_all_swings, api_ports, api_profile, api_raw_capture, api_raw_captures, api_raw_files,
    api_session, api_sessions, api_version)
from .clips import FRAMES_MAX, MAX_UPLOAD, save_auto, save_frames, upload_target
from .clubs import api_headmodels, head_mesh_path
from .inbox import _inbox_file, api_import_scan, api_import_swings, import_confirm, import_settings, import_swings
from .labtests import api_lab_tests, from_phone, import_sheet
from .media import frame_times_cached, media_path
from .phone import (PHONES, PHONE_COOKIE, PHONE_HTTPS_PORT, PHONE_OWN, PHONE_STATIC, SYNC_BODY_MAX, anchor_meta,
    phone_access, phone_events, phone_swings)
from .recorder import RECORDER, phone_sync
from .settings import api_settings, save_ui_settings
from .shotvideo import api_shot, api_shots, save_ref, save_shot
from . import pathvideo, tee
from .tee import api_tee
from .strike import api_strike, api_strike_marks, api_strikes, save_mark
from .swingpath import api_swingpath
from .v2pages import api_v2orient, api_v2raw
from .videoapi import api_auto, api_live_prior, api_sensor_curve, api_video_frames, api_videos
import bench
import phonesync


def firmware_version():
    """The version in this checkout's sketch, which is what the bench board should run."""
    try:
        m = re.search(r'#define FW_NAME "([^"]+)"', (CODE / "firmware" / "swing_lab_v2" / "swing_lab_v2.ino").read_text())
        return m.group(1) if m else None
    except OSError:
        return None


BENCH = bench.Bench(ROOT, RAW, firmware_version)


# ---------------------------------------------------------------- HTTP
ROUTES = [
    (r"/api/sessions", api_sessions),
    (r"/api/session/([^/]+)", api_session),
    (r"/api/profile/([^/]+)/(\d+)", api_profile),
    (r"/api/v2raw/([^/]+)/(\d+)", api_v2raw),
    (r"/api/v2orient/([^/]+)/(\d+)", api_v2orient),
    (r"/api/swingpath/([^/]+)/(\d+)", api_swingpath),
    (r"/api/strike", api_strike_marks),
    (r"/api/strike/([^/]+)/(\d+)", api_strike),
    (r"/api/strike/([^/]+)", api_strikes),
    (r"/api/shot", api_shot),
    (r"/api/shots", api_shots),
    (r"/api/swings", api_all_swings),
    (r"/api/videos", api_videos),
    (r"/api/video_frames", api_video_frames),
    (r"/api/video/auto", api_auto),
    (r"/api/video/sensor", api_sensor_curve),
    (r"/api/ports", api_ports),
    (r"/api/record/status", lambda q: RECORDER.status()),
    (r"/api/bench", lambda q: BENCH.overview()),
    (r"/api/raw/files", api_raw_files),
    (r"/api/raw/captures", api_raw_captures),
    (r"/api/raw/capture/([^/]+)", api_raw_capture),
    (r"/api/version", api_version),
    (r"/api/video/live_prior", api_live_prior),
    (r"/api/phone/status", lambda q: PHONES.status()),
    (r"/api/import/scan", api_import_scan),
    (r"/api/import/swings", api_import_swings),
    (r"/api/lab_tests", api_lab_tests),
    (r"/api/settings", api_settings),
    (r"/api/headmodels", api_headmodels),
]


class Handler(BaseHTTPRequestHandler):
    server_version = "SwingLab/1.0"

    def log_message(self, fmt, *args):  # quiet: only errors
        if args and str(args[1])[:1] in "45":
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    scheme = "http"     # the origin POSTs must come from (PhoneHandler: https)

    def host_ok(self, host):
        """The name this page was opened under. A web page elsewhere can point its own name at this Mac (DNS rebinding)
        and would then count as the same site, so only the names Swing Lab really has are answered."""
        return host in ("localhost", "127.0.0.1", "::1")

    def parse_request(self):
        if not super().parse_request():
            return False
        hosts = self.headers.get_all("Host") or []
        try:
            host = urlparse("//" + hosts[0]).hostname if len(hosts) == 1 else None
        except ValueError:
            host = None
        if host and self.host_ok(host.rstrip(".").lower()):
            return True
        self.close_connection = True
        self.send_error(421, "Unknown address")
        return False

    def send_json(self, obj, code=200, headers=None):
        body = json.dumps(obj, allow_nan=False, default=str).encode()
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        path = unquote(u.path)
        try:
            if path == "/api/record/events":
                since = int((q.get("since") or ["0"])[0])
                return self.send_json({"events": RECORDER.wait_events(since), "status": RECORDER.status()})
            for pat, fn in ROUTES:
                m = re.fullmatch(pat, path)
                if m:
                    res = fn(q, *m.groups())
                    return self.send_json(res) if res is not None else self.send_json({"error": "not found"}, 404)
            if path == "/api/import/media":
                p = _inbox_file((q.get("name") or [""])[0])
                return self.send_file(p) if p else self.send_error(404)
            if path == "/api/headmodel/mesh":
                p = head_mesh_path(q)
                return self.send_file(p) if p else self.send_error(404)
            if path.startswith("/media/"):
                p = media_path(path[len("/media/"):])
                return self.send_file(p) if p else self.send_error(404)
            if path == "/" or not path.startswith("/api/"):
                rel = path.lstrip("/") or "index.html"
                p = (STATIC / rel).resolve()
                try:
                    p.relative_to(STATIC.resolve())
                except ValueError:
                    return self.send_error(404)
                if not p.is_file():
                    if Path(rel).suffix:      # a missing script/style/image: 404, so a lazy import fails cleanly
                        return self.send_error(404)
                    p = STATIC / "index.html"
                return self.send_file(p)
            self.send_json({"error": "not found"}, 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            try:
                self.send_json({"error": str(e)}, 500)
            except Exception:
                pass

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            u = urlparse(self.path)
            path = u.path
            if self.headers.get("Origin") not in (None, f"{self.scheme}://{self.headers.get('Host')}"):
                return self.send_json({"error": "cross-origin request refused"}, 403)
            if path == "/api/video/upload":
                return self.receive_video(parse_qs(u.query), n)
            if path == "/api/video/frames":                       # frame log of a live clip from this Mac
                if not 0 < n <= FRAMES_MAX:
                    return self.send_json({"error": "empty or too large"}, 400)
                q = parse_qs(u.query)
                sess, sw = (q.get("session") or [""])[0], (q.get("swing") or [""])[0]
                return self.send_json(save_frames((q.get("video") or [""])[0], self.rfile.read(n),
                                                  dict(clock="mac", offset_ms=0, **anchor_meta(sess, sw))))
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            if path == "/api/phone/start":
                return self.send_json(PHONES.start())
            if path == "/api/phone/stop":
                return self.send_json(PHONES.stop())
            if path == "/api/phone/code":
                if not PHONES.servers:
                    return self.send_json({"ok": False, "error": "the phone link is off"})
                PHONES.pairing.new_code()
                return self.send_json(dict(PHONES.status(), ok=True))
            if path == "/api/phone/forget":
                if PHONES.pairing:
                    PHONES.pairing.forget(str(body.get("id") or ""))
                return self.send_json(dict(PHONES.status(), ok=True))
            if path == "/api/import/settings":
                return self.send_json(import_settings(body))
            if path == "/api/settings":
                return self.send_json(save_ui_settings(body))
            if path == "/api/strike/mark":                       # where a swing really hit, from the player
                return self.send_json(save_mark(body))
            if path == "/api/tee":                               # how high the ball was teed up, from the player
                return self.send_json(api_tee(body))
            if path == "/api/shot":                              # what the page found in a slow-motion clip of the hit
                return self.send_json(save_shot(body))
            if path == "/api/shot/ref":
                return self.send_json(save_ref(body))
            if path == "/api/lab_tests/import":
                return self.send_json(import_sheet(body))
            if path == "/api/import/confirm":
                return self.send_json(import_confirm(body))
            if path == "/api/import/swings":
                return self.send_json(import_swings(body))
            if path == "/api/video/auto":
                return self.send_json(save_auto(body))
            if path == "/api/record/start":
                return self.send_json(RECORDER.start(body.get("port", ""), body.get("club", ""),
                                                     body.get("notes", ""), body.get("vault", True),
                                                     body.get("test_log", True)))
            if path == "/api/record/cmd":
                return self.send_json(RECORDER.command(body.get("cmd", "")))
            if path == "/api/raw/start":
                return self.send_json(RECORDER.raw_start(body.get("name", ""), body.get("port")))
            if path == "/api/raw/stop":
                return self.send_json(RECORDER.raw_stop())
            if path == "/api/bench/judge":
                return self.send_json(BENCH.judge(str(body.get("test")), body.get("inputs")))
            if path == "/api/bench/save":
                if RECORDER.sess:
                    return self.send_json({"ok": False, "error": "Finish the recording first, so all of it counts."})
                return self.send_json(BENCH.save(str(body.get("test")), body.get("inputs"), body.get("note")))
            if path == "/api/bench/battery":
                return self.send_json(RECORDER.battery())
            if path == "/api/record/stop":
                return self.send_json(RECORDER.stop())
            self.send_json({"error": "not found"}, 404)
        except Exception as e:
            traceback.print_exc()
            self.send_json({"error": str(e)}, 500)

    def receive_video(self, q, n):
        """Streams a dropped video to disk (new file only), then answers with its data/video path."""
        target, err = upload_target(q)
        if err or not 0 < n <= MAX_UPLOAD:
            self.rfile.read(min(n, 1 << 20)) if n else None
            self.close_connection = True
            return self.send_json({"error": err or "empty or too large"}, 400)
        rel, ft = self.stream_to(target, n)
        if not ft:
            return self.send_json({"video": rel, "error": "saved, but no video track with frame times was found in the file"}, 200)
        return self.send_json({"video": rel, "frames": len(ft), "duration_s": ft[-1]})

    def stream_to(self, target, n):
        """Body of n bytes -> target (via .part). Returns (data/video path, frame times)."""
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        left = n
        try:
            with open(part, "wb") as f:
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        raise ConnectionError("upload interrupted")
                    f.write(chunk)
                    left -= len(chunk)
            part.replace(target)
        finally:
            if part.exists():
                part.unlink()
        rel = "data/video/" + target.relative_to(VIDEO).as_posix()
        return rel, frame_times_cached(target)

    def send_file(self, p):
        size = p.stat().st_size
        ctype = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
        ctype = {".mov": "video/quicktime", ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
                 ".crt": "application/x-x509-ca-cert"}.get(p.suffix.lower(), ctype)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        code = 200
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else size - 1
                else:
                    start = max(0, size - int(m.group(2)))
                end = min(end, size - 1)
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                code = 206
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if p.suffix in (".html", ".js", ".css", ".svg"):
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        with open(p, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 16, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)


class PhoneHandler(Handler):
    """The HTTPS listener on the LAN: ONLY the phone page and /api/phone/*. Everything else is refused,
    so the Swing Lab itself (data, recording, raw files) stays on 127.0.0.1."""
    server_version = "SwingLabPhone/1.0"
    timeout = 60

    def setup(self):
        super().setup()
        try:
            self.connection.do_handshake()
        except Exception:
            self.close_connection = True
            raise

    def handle(self):
        try:
            super().handle()
        except Exception:                      # TLS errors from untrusted/aborted connections
            pass

    scheme = "https"

    def host_ok(self, host):
        """This Mac's .local name, or any plain IP address (an address can't be rebound, and the Mac's may change)."""
        try:
            ipaddress.ip_address(host)
            return True
        except ValueError:
            return host == "localhost" or bool(PHONES.info) and host == PHONES.info["local_name"].lower()

    def phone(self):
        """(token, phone) from the camera page's X-Phone-Token header or the full app's cookie."""
        tok = self.headers.get("X-Phone-Token") or ""
        if not tok:
            from http.cookies import SimpleCookie
            try:
                c = SimpleCookie(self.headers.get("Cookie") or "")
                tok = c[PHONE_COOKIE].value if PHONE_COOKIE in c else ""
            except Exception:
                tok = ""
        p = PHONES.pairing.check(tok) if PHONES.pairing else None
        return (tok, p)

    def full_app(self):
        """A paired phone, with Phone access on in Settings: it may use the whole Swing Lab."""
        return phone_access() and bool(self.phone()[1])

    def cookie(self, token):
        return {"Set-Cookie": f"{PHONE_COOKIE}={token}; Path=/; Max-Age=31536000; Secure; HttpOnly; SameSite=Strict"}

    def refuse(self, code=403, msg="not available on the phone link"):
        return self.send_json({"error": msg}, code)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        path = unquote(u.path)
        try:
            if path in PHONE_STATIC and not (path == "/" and self.full_app()):
                return self.send_file(STATIC / PHONE_STATIC[path])
            if path == "/api/phone/access":                # what the camera page may offer
                tok, ph = self.phone()
                return self.send_json({"paired": bool(ph), "full_app": phone_access() and bool(ph)})
            if path not in PHONE_OWN and self.full_app():
                return super().do_GET()                    # the whole Swing Lab, same handlers as on the Mac
            if path == "/favicon.ico":
                return self.send_error(404)
            tok, ph = self.phone()
            if path in ("/api/phone/ping", "/api/phone/events"):
                if not ph:
                    return self.refuse(401, "not paired")
                if path == "/api/phone/ping":
                    return self.send_json({"server_ms": time.time() * 1000})
                return self.send_json(phone_events(q))
            return self.refuse()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            try:
                self.send_json({"error": str(e)}, 500)
            except Exception:
                pass

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            u = urlparse(self.path)
            path, q = u.path, parse_qs(u.query)
            if self.headers.get("Origin") not in (None, f"https://{self.headers.get('Host')}"):
                return self.refuse(403, "cross-origin request refused")
            if path == "/api/phone/pair":
                body = json.loads(self.rfile.read(min(n, 4096)) or b"{}") if n else {}
                token, err = PHONES.pairing.pair(body.get("code"), body.get("name")) if PHONES.pairing else (None, "off")
                if err:
                    return self.send_json({"error": err}, 400)
                RECORDER.emit("logger", f"Phone camera paired: {str(body.get('name') or 'Phone')[:40]}")
                return self.send_json({"token": token, "name": body.get("name")}, headers=self.cookie(token))
            tok, ph = self.phone()
            if path == "/api/phone/cookie" and ph:          # a phone paired before the cookie existed
                return self.send_json({"ok": True, "full_app": phone_access()}, headers=self.cookie(tok))
            if ph and phone_access() and path not in PHONE_OWN:
                return super().do_POST()                   # the whole Swing Lab (same origin check, https)
            if not ph:
                if n:
                    self.rfile.read(min(n, 1 << 20))
                self.close_connection = True
                return self.refuse(401, "not paired")
            if path == "/api/phone/swings/upload":           # one swing record, as the club sent it
                if not 0 < n <= phonesync.MAX_RECORD:
                    if n:
                        self.rfile.read(min(n, 1 << 20))
                    self.close_connection = True
                    return self.send_json({"error": "empty or too large for a swing record"}, 400)
                data = self.rfile.read(n)
                if len(data) != n:                           # the phone went away mid-upload: keep nothing
                    self.close_connection = True
                    return self.send_json({"error": "cut off"}, 400)
                try:
                    return self.send_json(dict(phone_sync().stage((q.get("sha256") or [""])[0], data), ok=True))
                except phonesync.SyncError as e:
                    return self.send_json(dict(e.extra, error=str(e)), e.code)
            if path in ("/api/phone/swings/commit", "/api/phone/swings/known", "/api/phone/tests", "/api/phone/tees", "/api/phone/paths"):
                if not 0 < n <= SYNC_BODY_MAX:
                    self.close_connection = True
                    return self.send_json({"error": "empty or too large"}, 400)
                try:
                    body = json.loads(self.rfile.read(n))
                except ValueError:
                    return self.send_json({"error": "not JSON"}, 400)
                if not isinstance(body, dict):
                    return self.send_json({"error": "not a JSON object"}, 400)
                if path == "/api/phone/tees":
                    return self.send_json(*tee.from_phone(body, phone_sync().known()))
                if path == "/api/phone/paths":
                    return self.send_json(*pathvideo.for_phone(body, phone_sync().known()))
                out, code = from_phone(body) if path == "/api/phone/tests" else phone_swings(path, body, ph["name"])
                return self.send_json(out, code)
            if path == "/api/phone/hello":
                body = json.loads(self.rfile.read(min(n, 1 << 16)) or b"{}") if n else {}
                st = body.get("settings") or {}
                PHONES.pairing.update(tok, camera=body.get("camera"), fps=body.get("fps"), offset_ms=body.get("offset_ms"),
                                      rtt_ms=body.get("rtt_ms"), width=st.get("width"), height=st.get("height"))
                return self.send_json({"ok": True})
            if path == "/api/phone/upload":
                ext = re.sub(r"[^a-z0-9]", "", ((q.get("ext") or ["mp4"])[0]).lower())[:5] or "mp4"
                tq = {"session": q.get("session") or [""], "swing": q.get("swing") or ["1"], "filename": [f"live.{ext}"]}
                target, err = upload_target(tq)
                if err or not 0 < n <= MAX_UPLOAD:
                    if n:
                        self.rfile.read(min(n, 1 << 20))
                    self.close_connection = True
                    return self.send_json({"error": err or "empty or too large"}, 400)
                rel, ft = self.stream_to(target, n)
                g = lambda k: (q.get(k) or [""])[0]
                PHONES.uploads[rel] = {"session": g("session"), "swing": int(num(g("swing")) or 1), "phone": ph["name"],
                                       "camera": g("camera")[:80], "fps": num(g("fps")), "offset_ms": num(g("offset_ms")),
                                       "rtt_ms": num(g("rtt_ms")), "start_wall_ms": num(g("start_wall_ms")),
                                       "frames": len(ft or [])}
                return self.send_json({"video": rel, "frames": len(ft or [])})
            if path == "/api/phone/frames":
                video = (q.get("video") or [""])[0]
                up = PHONES.uploads.pop(video, None)
                if not up or not 0 < n <= FRAMES_MAX:
                    return self.send_json({"error": "unknown clip or bad frame log"}, 400)
                extra = dict(clock="phone", phone=up["phone"], camera=up["camera"], offset_ms=up["offset_ms"],
                             rtt_ms=up["rtt_ms"], start_wall_ms=up["start_wall_ms"], fps_measured=up["fps"],
                             **anchor_meta(up["session"], up["swing"]))
                res = save_frames(video, self.rfile.read(n), extra)
                if res.get("ok"):
                    RECORDER.emit("clip", f"Clip from {up['phone']}: {video.split('/')[-1]}", video=video,
                                  session=up["session"], swing=up["swing"], fps=up["fps"], camera=up["camera"],
                                  source="live", phone=up["phone"], offset_ms=up["offset_ms"])
                return self.send_json(res)
            return self.refuse()
        except Exception as e:
            traceback.print_exc()
            try:
                self.send_json({"error": str(e)}, 500)
            except Exception:
                pass


class CAHandler(BaseHTTPRequestHandler):
    """Plain HTTP on the LAN, for one thing only: the local CA certificate (public), so the phone can trust it."""
    server_version = "SwingLabCA/1.0"

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/ca.crt" and PHONES.info:
            data = Path(PHONES.info["ca"]).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/x-x509-ca-cert")
            self.send_header("Content-Disposition", 'attachment; filename="Swing Lab CA.crt"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/" and PHONES.info:
            page = (f"<!doctype html><meta name=viewport content='width=device-width'><body style='font:18px -apple-system;padding:20px'>"
                    f"<h2>Swing Lab</h2><p>1. <a href='/ca.crt'>Download the Swing Lab certificate</a>, tap <b>Allow</b>.</p>"
                    f"<p>2. Settings &gt; <b>Profile Downloaded</b> &gt; Install.</p>"
                    f"<p>3. Settings &gt; General &gt; About &gt; <b>Certificate Trust Settings</b> &gt; turn on Swing Lab.</p>"
                    f"<p>4. Open <a href='https://{PHONES.info['local_name']}:{PHONE_HTTPS_PORT}/phone'>"
                    f"https://{PHONES.info['local_name']}:{PHONE_HTTPS_PORT}/phone</a></p></body>").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return
        self.send_error(404)
