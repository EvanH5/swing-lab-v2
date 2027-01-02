#!/usr/bin/env python3
"""The setup angle test, indoors and without a swing: the club's loft and lie against a phone's level.

The club rests still on the USB cable, close to a normal setup. For each of 10 positions the board measures loft
and lie (its `g` command: the same calibration and formula as a swing's address angles), before and after you
type what the phone's level shows along the shaft (lie) and up the face (loft), twice each. A position where the
club moved doesn't count, and two phone readings that differ ask for a third. None of that looks at how well the
club and the phone agree; the club's numbers are shown only after yours. The typed numbers are saved as typed.
The result goes to data/lab_tests/setup_angles_<time>.csv in the project folder.

    python3 logger/setup_angles.py /dev/cu.usbmodem101
"""
import csv
import datetime
import statistics
import sys
import time

from project_paths import PROJECT

POSITIONS = 10
GOAL_AVG, GOAL_EACH = 1.0, 1.5      # degrees, the project's goal for loft and lie at address
RANGE = {"lie": (50, 75), "loft": (18, 42)}     # near a normal setup; a level can't show 53 as 37 there
MOVED_DEG = 0.5                     # the club, before against after the phone
REPEAT_DEG = 1                      # the phone, first against second time
FIELDS = ("n", "club_lie_deg", "phone_lie_deg", "lie_error_deg", "club_loft_deg", "phone_loft_deg", "loft_error_deg",
          "typed_lie", "typed_loft", "club_moved_deg")


def parse_angles(lines):
    """The board's ANGLES block -> {loft, lie, calibrated}, or the reason it gave none (a str)."""
    out, notes = {}, []
    for line in lines:
        line = line.strip()
        key, _, value = line.lstrip("# ").partition(": ")
        if key in ("loft_deg", "lie_deg"):
            out[key[:-4]] = float(value)
        elif key == "calibrated":
            out[key] = value == "yes"
        elif line.startswith("#"):
            notes.append(line.lstrip("# "))
    if "loft" in out and "lie" in out:
        return out
    return "; ".join(notes) or "the club gave no answer (is it armed? press its button to cancel)"


def phone_angle(typed):
    """A typed level reading -> degrees 0-90, or None."""
    try:
        v = abs(float(typed.strip().rstrip("°").strip()))
    except ValueError:
        return None
    return v if v <= 90 else None


def from_level(shown, what):
    """A phone's level can count from its other side: 63 degrees can show as 27. Within RANGE lie is over 45, loft under."""
    return max(shown, 90 - shown) if what == "lie" else min(shown, 90 - shown)


def out_of_range(a):
    """Why this position doesn't suit the test, or None."""
    for what, (lo, hi) in RANGE.items():
        if not lo <= a[what] <= hi:
            return "The club leans too far from a normal setup. Hands over the ball, sole flat"
    return None


def moved(a, b):
    return max(abs(a[k] - b[k]) for k in ("lie", "loft"))


def summary(rows, what):
    e = [r[f"{what}_error_deg"] for r in rows]
    avg, big = sum(map(abs, e)) / len(e), max(map(abs, e))
    return avg, big, sum(e) / len(e), avg <= GOAL_AVG and big <= GOAL_EACH


def read_angles(ser):
    ser.reset_input_buffer()
    ser.write(b"g")
    lines, end, started = [], time.time() + 15, False
    while time.time() < end:
        line = ser.readline().decode("utf-8", "replace").strip()
        if line == "ANGLES_BEGIN":
            started = True
        elif line == "ANGLES_END":
            break
        elif started and line:
            lines.append(line)
    return parse_angles(lines)


def by_phone(first, again, what):
    """Middle of the phone's readings of one angle: two that agree, else three. -> (degrees, as typed)"""
    typed = [first, again]
    if abs(from_level(first, what) - from_level(again, what)) > REPEAT_DEG:
        typed.append(ask(f"  Your two {what} numbers differ. Measure the {what} once more: "))
    return statistics.median(from_level(v, what) for v in typed), " ".join(f"{v:g}" for v in typed)


def ask(text):
    while True:
        v = phone_angle(input(text))
        if v is not None:
            return v
        print("  Type just the number, from 0 to 90.")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    from session_logger import open_port, serial_errors
    ser = open_port(sys.argv[1])
    if ser is None:
        return 1
    path = PROJECT / "data" / "lab_tests" / f"setup_angles_{datetime.datetime.now():%Y%m%dT%H%M%S}.csv"
    rows = []
    print(f"Setup angles: {POSITIONS} positions. Stand the club like you're about to hit, grip leaning on a chair.")
    try:
        while len(rows) < POSITIONS:
            n = len(rows) + 1
            if input(f"\nPosition {n} of {POSITIONS}: club resting still, hands off. Press Enter (q = stop). ").strip() == "q":
                break
            print("  Measuring for 6 seconds...")
            a = read_angles(ser)
            if isinstance(a, str):
                print(f"  No reading: {a}. Try this position again.")
                continue
            if not a.get("calibrated"):
                print("  The club's calibration is missing, so this test can't count. Stop here and tell Claude.")
                break
            why = out_of_range(a)
            if why:
                print(f"  {why}. Try this position again.")
                continue
            print("  Don't touch the club until it says so. Hold the phone upright, not leaning toward or away from you.")
            first = ask("  Phone's long edge along the SHAFT, number it shows: "), ask("  Phone's long edge up the FACE, number it shows: ")
            print("  Now take the phone away and measure both again.")
            again = ask("  SHAFT again: "), ask("  FACE again: ")
            (lie, typed_lie), (loft, typed_loft) = by_phone(first[0], again[0], "lie"), by_phone(first[1], again[1], "loft")
            print("  Phone away, hands off. Checking that the club didn't move...")
            b = read_angles(ser)
            if isinstance(b, str) or moved(a, b) > MOVED_DEG:
                print(f"  {'No reading: ' + b if isinstance(b, str) else 'The club moved while you measured'}. Try this position again.")
                continue
            a = {k: round((a[k] + b[k]) / 2, 2) for k in ("lie", "loft")} | {"moved": round(moved(a, b), 2)}
            rows.append(dict(zip(FIELDS, (n, a["lie"], lie, round(a["lie"] - lie, 2),
                                          a["loft"], loft, round(a["loft"] - loft, 2), typed_lie, typed_loft, a["moved"]))))
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", newline="") as f:      # after every position, so a stop loses nothing
                w = csv.DictWriter(f, FIELDS)
                w.writeheader()
                w.writerows(rows)
            print(f"  Club: lie {a['lie']:.1f}, loft {a['loft']:.1f}. Off by {a['lie'] - lie:+.1f} and {a['loft'] - loft:+.1f}.")
            print("  Move the club a little (a few degrees more upright or flatter, hands a little forward or back) for the next one.")
    except (KeyboardInterrupt, EOFError):
        print()
    except serial_errors() as e:
        print(f"\nThe cable came loose ({e}).")
    finally:
        ser.close()
    if rows:
        print(f"\n{len(rows)} positions, saved in {path}")
        for what in ("lie", "loft"):
            avg, big, signed, ok = summary(rows, what)
            verdict = ("goal met" if ok else "goal not met") if len(rows) >= POSITIONS else f"needs {POSITIONS} positions to count"
            print(f"  {what:4}  average {avg:.1f} (goal {GOAL_AVG:.0f}), largest {big:.1f} (goal {GOAL_EACH}), "
                  f"usually {signed:+.1f}: {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
