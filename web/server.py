#!/usr/bin/env python3
"""
Swing Lab: a local website for browsing, comparing and recording swing_lab sessions.

    python3 web/server.py            # then open http://127.0.0.1:8765
    python3 web/server.py --port 9000 --no-browser

Reads data/raw/ (never writes to existing sessions), data/video/ and
data/session_corrections.csv. Recording goes through logger/session_logger.py's
Session class unchanged, so a session recorded here gets exactly the same files,
Session log section, Swing tests rebuild and test-log row as the launcher.

Standard library only, plus pyserial for recording. Works offline.
"""
import argparse
import errno
import json
import signal
import sys
import threading
import webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))     # web/, also when started by runpy (test/serve_test.py)
from swinglab.api import code_version  # noqa: E402
from swinglab.handlers import Handler  # noqa: E402
from swinglab.phone import PHONES, phone_access  # noqa: E402
from swinglab.recorder import RECORDER  # noqa: E402
# Older names the tests use as server.<name>.
from swinglab.library import MAX_RATE_DPS_V2, board_of, read_profile  # noqa: E402,F401
from swinglab.v2swing import calibrated_mount  # noqa: E402,F401


def already_running(port, url, browser):
    """The port is taken: open the copy that runs when it's a current Swing Lab, else say what to do (exit message)."""
    import urllib.request
    try:
        with urllib.request.urlopen(url + "api/version", timeout=5) as r:
            v = json.load(r)
        running, on_disk = v["running"], v["on_disk"]
    except (OSError, ValueError, KeyError, TypeError):
        return f"Port {port} is used by another program. Close it, or start with --port."
    if running == on_disk == code_version():
        print(f"Swing Lab is already running at {url}")
        if browser:
            webbrowser.open(url)
        return 0
    return (f"An older Swing Lab is still running at {url}. Double-click \"Open Swing Lab.command\": it closes the old "
            "one properly and starts this version.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    url = f"http://127.0.0.1:{a.port}/"
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        sys.exit(already_running(a.port, url, not a.no_browser))
    srv.daemon_threads = True
    print(f"Swing Lab running at {url}  (Ctrl+C to stop)")
    if phone_access():
        st = PHONES.start()
        print("Phone access on:", ", ".join(st.get("urls", [])) if st.get("ok") else st.get("error"))
    if not a.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    def stop(*_):                             # closed by the launcher or at log out: finish an open session, as Ctrl+C does
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)        # a server started in the background ignores Ctrl+C otherwise
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for sig in (signal.SIGTERM, signal.SIGINT):          # a second one mustn't cut the saving below short
            signal.signal(sig, signal.SIG_IGN)
        PHONES.stop()
        if RECORDER.sess:
            print("Finishing the open recording session...")
            RECORDER.stop()
        elif RECORDER.raw:
            print("Stopping the raw capture...")
            RECORDER.raw_stop()
        srv.server_close()


if __name__ == "__main__":
    main()
