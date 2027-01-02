"""The phone link: LAN listeners, pairing state, live events and the phone app's swing sync."""
from http.server import ThreadingHTTPServer
import threading
import time

from .common import num
from .recorder import RECORDER, phone_sync
import importer
import phonelink
import phonesync


def anchor_meta(session, swing):
    a = RECORDER.anchors.get((session, int(num(swing) or 0)), {})
    return {k: (round(v, 1) if isinstance(v, float) else v) for k, v in a.items()}


# ---- phone cameras: HTTPS on the LAN, only the phone page and /api/phone/* (see phonelink.py, certs.py)
PHONE_HTTP_PORT, PHONE_HTTPS_PORT = (int(x) for x in (__import__("os").environ.get("SWINGLAB_PHONE_PORTS") or "8766,8767").split(","))
PHONE_KINDS = {"start", "stop", "error", "arming", "armed", "arm_abort", "swing_begin", "swing"}
PHONE_STATIC = {"/phone": "phone.html", "/": "phone.html", "/phone.js": "phone.js", "/camera.js": "camera.js", "/logo.svg": "logo.svg"}
PHONE_COOKIE = "sl_phone"
# the phone link's own endpoints (camera page); every other path is the full app (paired + Phone access only)
PHONE_OWN = {"/api/phone/ping", "/api/phone/events", "/api/phone/hello", "/api/phone/upload", "/api/phone/frames",
             "/api/phone/pair", "/api/phone/cookie", "/api/phone/access",
             "/api/phone/swings/upload", "/api/phone/swings/commit", "/api/phone/swings/known",
             "/api/phone/tests", "/api/phone/tees", "/api/phone/paths"}
SYNC_BODY_MAX = 4 << 20


def phone_swings(path, body, phone):
    """/api/phone/swings/known and /commit (the app's MacSync). Returns (answer, http code)."""
    try:
        if path.endswith("/known"):
            hashes = body.get("sha256")
            if not isinstance(hashes, list) or len(hashes) > phonesync.MAX_BATCH:
                return {"error": "sha256 must be a list"}, 400
            return {"known": phone_sync().lookup([str(h).lower() for h in hashes])}, 200
        res = phone_sync().commit(body.get("swings"), phone=phone, offset_ms=body.get("offset_ms"), rtt_ms=body.get("rtt_ms"),
                                  test=body.get("test"))
    except phonesync.SyncError as e:
        return dict(e.extra, error=str(e)), e.code
    new = sorted({v["session"] for v in res.values() if v.get("new")})
    if new:
        k = sum(1 for v in res.values() if v.get("new"))
        RECORDER.emit("phone_sync", f"{k} swing(s) from {phone}: {', '.join(new)}", sessions=new, phone=phone)
    return {"ok": True, "swings": res, "sessions": new}, 200
_ACCESS = [0.0, False]


def phone_access():
    """Settings: may paired phones use the full Swing Lab over the phone link? (re-read at most every 2 s)"""
    if time.time() - _ACCESS[0] > 2:
        _ACCESS[:] = [time.time(), bool(importer.load_settings().get("phone_access"))]
    return _ACCESS[1]


class QuietServer(ThreadingHTTPServer):
    """LAN listener: a phone that doesn't trust the certificate yet aborts the TLS handshake; that's not an error."""
    def handle_error(self, request, client_address):
        pass


class PhoneHub:
    def __init__(self):
        self.pairing = None
        self.servers = []
        self.info = None
        self.error = None
        self.uploads = {}         # video path -> upload details, until its frame log arrives

    def status(self):
        on = bool(self.servers)
        out = {"on": on, "error": self.error, "phones": self.pairing.listing() if self.pairing else [],
               "code": self.pairing.code_info() if (on and self.pairing) else None}
        if on and self.info:
            names = [self.info["local_name"]] + self.info["ips"]
            out.update(local_name=self.info["local_name"], ips=self.info["ips"],
                       urls=[f"https://{n}:{PHONE_HTTPS_PORT}/phone" for n in names],
                       ca_url=f"http://{self.info['local_name']}:{PHONE_HTTP_PORT}/ca.crt",
                       ca_urls=[f"http://{n}:{PHONE_HTTP_PORT}/ca.crt" for n in names])
        return out

    def start(self):
        if self.servers:
            return dict(self.status(), ok=True)
        import certs
        from .handlers import CAHandler, PhoneHandler      # here, not at the top: handlers imports this module
        try:
            if self.pairing is None:
                self.pairing = phonelink.Pairing()
            self.info = certs.ensure()
            https = QuietServer(("0.0.0.0", PHONE_HTTPS_PORT), PhoneHandler)
            # handshake in the request thread, so a slow phone can't hold up the listener
            https.socket = certs.ssl_context(self.info).wrap_socket(https.socket, server_side=True,
                                                                     do_handshake_on_connect=False)
            plain = QuietServer(("0.0.0.0", PHONE_HTTP_PORT), CAHandler)
        except Exception as e:
            self.error = f"Could not start the phone camera link: {e}"
            self.stop()
            return dict(self.status(), ok=False)
        for srv in (https, plain):
            srv.daemon_threads = True
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers = [https, plain]
        self.error = None
        self.pairing.new_code()
        return dict(self.status(), ok=True)

    def stop(self):
        for srv in self.servers:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
        self.servers = []
        return dict(self.status(), ok=True)


PHONES = PhoneHub()


def phone_events(q):
    since = (q.get("since") or [""])[0]
    st = RECORDER.status()
    status = {"active": st["active"], "session": st["session"], "board": st.get("board"),
              "mac": PHONES.info["local_name"] if PHONES.info else None}
    if not since:                              # a phone that just connected starts from now
        return {"events": [], "next": st["next_event"], "status": status}
    since = int(num(since) or 0)
    evs = RECORDER.wait_events(since, timeout=10)
    nxt = evs[-1]["i"] + 1 if evs else since
    return {"events": [e for e in evs if e["kind"] in PHONE_KINDS], "next": nxt, "status": status}
