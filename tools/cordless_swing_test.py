#!/usr/bin/env python3
"""Cordless bench test: 10 spoken hand swings over Bluetooth, on battery, no button needed.
Drives logger/ble_logger.py (arms with 'a', status every second) and watches the board's boot count:
  boot count went up            -> the board lost power or restarted (a joint, the battery or the firmware)
  link lost, same boot count    -> only Bluetooth dropped out
Leaves the board awake (--keep-awake): with no button fitted, a sleeping board only wakes when USB is plugged in
or the battery is unplugged and plugged back in. Use: python3 cordless_swing_test.py [swings]"""
import os, queue, re, subprocess, sys, threading, time
REPO = os.path.expanduser("~/Developer/Golf-Passion-Project")
N = int(sys.argv[1]) if len(sys.argv) > 1 else 10
CMD = os.environ.get("CORDLESS_CMD")          # only for trying this script without a board
LIMIT = 540
cmd = CMD.split("|") if CMD else [sys.executable, "-u", "logger/ble_logger.py", "--club", "bench", "--keep-awake",
      "--status-every", "1", "--notes", "cordless bench test: soldered XIAO + gyro on battery, Bluetooth, hand swings "
      "ending in a tap on the palm, firmware 0.9.2, no button fitted (armed over Bluetooth)"]
boot = state = None
boots = links = 0
q = queue.Queue()


def say(t):
    print("** " + t, flush=True)
    if not CMD:
        subprocess.run(["say", "-r", "170", t])


p = subprocess.Popen(cmd, cwd=REPO, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                     text=True, bufsize=1)


def reader():
    global boot, state, boots, links
    for line in p.stdout:
        m = re.search(r"# status .*state=(\S+) .*boot=(\d+)", line)
        if m:
            b, state = int(m[2]), m[1]
            if boot is not None and b != boot:
                boots += 1
                print(f"!! THE BOARD RESTARTED (boot {boot} -> {b})", flush=True)
            boot = b
            q.put("status")
            continue
        print(line, end="", flush=True)
        if "disconnected - reconnecting" in line:
            links += 1
            state = None
            q.put("lost")
        elif "saved as swing" in line:
            q.put("saved")
    q.put("end")


threading.Thread(target=reader, daemon=True).start()


def send(c):
    try:
        p.stdin.write(c + "\n"); p.stdin.flush()
    except (BrokenPipeError, ValueError):
        pass


def wait(keys, secs):
    end = time.time() + secs
    while time.time() < end:
        try:
            k = q.get(timeout=.3)
        except queue.Empty:
            continue
        if k in keys or k == "end":
            return k
    return None


def clear():
    while not q.empty():
        q.get_nowait()


t0, done, tries = time.time(), 0, 0
say("Looking for the club over Bluetooth. Saved swings come across first.")
ok = wait(["status"], 150) == "status"
if not ok:
    say("I can't reach the club over Bluetooth.")
while ok and done < N and tries < N + 8 and time.time() - t0 < LIMIT:
    tries += 1
    say(f"Number {done + 1}. Hold still.")
    time.sleep(.7); clear(); send("a"); time.sleep(3.5)
    if state != "armed":
        if state is None:
            say("The connection dropped. One moment.")
            wait(["status"], 60)
        else:
            say("Not still enough.")
        continue
    clear(); say("Swing.")
    k = wait(["saved", "lost"], 75)
    if k == "saved":
        done += 1
    elif k == "lost":
        say("The connection dropped. One moment.")
        wait(["status"], 60)
    elif k == "end":
        break
    else:
        send("x"); say("I didn't get that swing.")
if ok:
    wait(["status"], 20)
send("q")
try:
    p.wait(30)
except subprocess.TimeoutExpired:
    p.terminate()
print(f"\n==== {done} of {N} swings saved; board restarts: {boots}; Bluetooth dropouts: {links}; last boot count: {boot}")
say("All done. Put it down." if done == N else "Stopping here. Put it down.")
