#!/usr/bin/env python3
"""The reference session kit: the recording workbook, its import, and the scores against the goals.

    ~/.venvs/gpp-cad/bin/python analysis/reference_session.py sheet [OUT.xlsx]     make an empty workbook (needs openpyxl)
    python3 analysis/reference_session.py score FILE.xlsx [--rapsodo EXPORT.csv]   import a filled-in one and score it

`score` reads the workbook (no packages needed), writes new files in data/reference/ (speed_, address_, impact_
<session>.csv; it never replaces one with different contents unless told --replace) and runs analysis/score_v2.py on
each. --rapsodo fills Rapsodo cells left empty in the Shots sheet from an exported session: rows are matched by the
Rapsodo shot number (the export's own shot column, else its order). A typed value always wins, and a typed value that
disagrees with the export is reported.

The launch monitor is a Rapsodo MLM2PRO. What that means for the goals (rapsodo.com, read 2026-12-21):
- It lists club speed, club path, angle of attack, launch angle and launch direction as measured. No face angle.
- Its own test against a Foresight GCQuad (1,021 shots): average error 1.19 deg for path, 1.05 deg for attack. That is
  as large as the 1 deg path goal, so a path score near the goal can't say which of the two is off.
- It gives no published accuracy for club speed.
- The signs it uses for path and direction aren't documented, so the workbook asks for them; nothing is guessed.
"""
import argparse
import csv
import io
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import score_v2 as S  # noqa: E402

SHOT_ROWS, ADDRESS_ROWS = 30, 12
SHOTS = [("shot", "Shot", 7), ("swing", "Club's swing number", 11), ("rapsodo", "Rapsodo shot number", 11),
         ("effort", "Effort (easy, normal, fast)", 13), ("speed", "Club speed (mph)", 11), ("path", "Club path (°)", 10),
         ("attack", "Angle of attack (°)", 11), ("ldir", "Launch direction (°)", 11), ("lang", "Launch angle (°)", 10),
         ("ball", "Ball speed (mph)", 11), ("strike", "Strike (good, toe, heel, thin, fat)", 16), ("video", "Video filmed (y)", 9),
         ("notes", "Notes", 34)]
ADDRESS = [("swing", "Club's swing number", 11), ("loft", "Gauge loft (°)", 11), ("lie", "Gauge lie (°)", 11), ("notes", "Notes", 40)]
INFO = [("date", "Date (YYYY-MM-DD)", ""), ("session", "Club session name (from Swing Lab, such as 2027-01-10_7iron_01)", ""),
        ("club", "Club", "7 iron"), ("ball", "Ball", ""),
        ("path_plus", "In the Rapsodo app, a + club path means (in-to-out or out-to-in)", ""),
        ("dir_plus", "In the Rapsodo app, a + launch direction means (right or left)", ""),
        ("hand", "Right- or left-handed swing", "right")]
STEPS = [
    ("Before you can start", [
        "The bench tests are done and the board runs the newest firmware.",
        "The alignment calibration is done with the sensor in the club. Without it the face can be about 5° off.",
        "For ball shots: the head has a metal face and hosel. Never hit a ball with the all-plastic head. The address and tempo parts below need no ball.",
        "The Rapsodo reads real balls only. Rapsodo says foam and plastic balls are not captured."]),
    ("Set up", [
        "Put the Rapsodo about 7.5 ft behind the ball on level ground, pointed at a target you can see, with club data turned on (it needs the membership).",
        "Wait for the app's level check to turn green, and place the ball in the orange box. In the yellow box it records the ball but not the club.",
        "Put the phone face-on at 240 fps, with the club in the picture from address to the finish.",
        "Start a session in Swing Lab. Write its name on the Session sheet.",
        "Hit one shot that clearly goes right and one that clearly swings in-to-out. Fill in the two sign rows on the Session sheet from what the app shows."]),
    ("Address angles (10 times, no ball needed)", [
        "Arm the club, set it on the ground and hold still for 2 seconds.",
        "Read loft and lie off the angle gauge without moving the club, then make a swing so the club saves its own numbers.",
        "Write one row on the Address sheet each time. Change the lie a few degrees between rows."]),
    ("Shots (at least 15, so 10 good ones are left)", [
        "Set the face square to the target. The club measures its face angle from address, the Rapsodo measures from the target line.",
        "Hold still for a full second before every takeaway. Moving hands at address caused the largest errors in the simulations.",
        "Hit 5 easy, 5 normal and 5 fast. Different speeds show whether an error grows with speed.",
        "After each shot write the club's swing number and the Rapsodo's shot number side by side. If one of them missed the shot, leave that cell empty."]),
    ("Afterwards", [
        "Type in the Rapsodo numbers, or export the session as a CSV from Rapsodo's website if it offers that.",
        "Save this workbook under a new name. Run: python3 analysis/reference_session.py score \"your file.xlsx\""]),
]


# ---------------------------------------------------------------- the workbook
def make_sheet(out):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    head, fillin = PatternFill("solid", fgColor="1F4D3A"), PatternFill("solid", fgColor="FBF7E9")
    line = Side(style="thin", color="C9C4B2")
    box, wrap = Border(left=line, right=line, top=line, bottom=line), Alignment(wrap_text=True, vertical="top")
    wb = Workbook()
    ws = wb.active
    ws.title = "Steps"
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 5, 105
    ws["A1"] = "Reference session: the club against the Rapsodo, the angle gauge and video"
    ws["A1"].font = Font(bold=True, size=14)
    r = 3
    for title, items in STEPS:
        ws.cell(r, 1, title).font = Font(bold=True, size=12, color="1F4D3A")
        r += 1
        for i, t in enumerate(items, 1):
            ws.cell(r, 1, i).alignment = wrap
            ws.cell(r, 2, t).alignment = wrap
            ws.row_dimensions[r].height = 15.5 * (1 + len(t) // 108)
            r += 1
        r += 1

    def setup(ws, landscape=True):
        ws.page_setup.orientation = "landscape" if landscape else "portrait"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True

    def table(ws, cols, rows, first=None):
        for c, (_, label, width) in enumerate(cols, 1):
            x = ws.cell(1, c, label)
            x.font, x.fill, x.border = Font(bold=True, color="FFFFFF"), head, box
            x.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
            ws.column_dimensions[get_column_letter(c)].width = width
        ws.row_dimensions[1].height = 62
        for i in range(2, rows + 2):
            for c in range(1, len(cols) + 1):
                x = ws.cell(i, c)
                x.border, x.fill = box, fillin
            if first:
                ws.cell(i, 1, i - 1)
            ws.row_dimensions[i].height = 19
        ws.freeze_panes = "B2"
        ws.print_title_rows = "1:1"

    def pick(ws, ref, options):
        dv = DataValidation(type="list", formula1='"' + ",".join(options) + '"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(ref)

    si = wb.create_sheet("Session")
    si.column_dimensions["A"].width, si.column_dimensions["B"].width = 66, 36
    for i, (_, label, v) in enumerate(INFO, 1):
        si.cell(i, 1, label).border = box
        x = si.cell(i, 2, v or None)
        x.border, x.fill, x.number_format = box, fillin, "@"
        si.row_dimensions[i].height = 20
    keys = [k for k, _, _ in INFO]
    pick(si, f"B{keys.index('path_plus') + 1}", ["in-to-out", "out-to-in"])
    pick(si, f"B{keys.index('dir_plus') + 1}", ["right", "left"])
    pick(si, f"B{keys.index('hand') + 1}", ["right", "left"])
    sh = wb.create_sheet("Shots")
    table(sh, SHOTS, SHOT_ROWS, first=True)
    pick(sh, f"D2:D{SHOT_ROWS + 1}", ["easy", "normal", "fast"])
    pick(sh, f"K2:K{SHOT_ROWS + 1}", ["good", "toe", "heel", "thin", "fat"])
    ad = wb.create_sheet("Address")
    table(ad, ADDRESS, ADDRESS_ROWS)
    setup(ws, False), setup(si, False), setup(sh), setup(ad, False)
    wb.save(out)
    print(f"wrote {out}")


# ---------------------------------------------------------------- reading it back (stdlib)
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def read_xlsx(path):
    """{sheet: {(row, col): text}}, 1-based."""
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        out = {}
        for s in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", NS):
            target = rels[s.get(RID)]
            cells = {}
            for c in ET.fromstring(z.read(target.lstrip("/") if target.startswith("/") else "xl/" + target)).iter(f"{{{NS['m']}}}c"):
                v, t = c.find("m:v", NS), c.get("t")
                text = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t")) if t == "inlineStr" else \
                    None if v is None else shared[int(v.text)] if t == "s" else v.text
                if text is None or not str(text).strip():
                    continue
                col, row = re.fullmatch(r"([A-Z]+)(\d+)", c.get("r")).groups()
                n = 0
                for ch in col:
                    n = n * 26 + ord(ch) - 64
                cells[(int(row), n)] = str(text).strip()
            out[s.get("name")] = cells
    return out


def rows_of(cells, cols):
    """The table's rows as dicts, columns found by their heading (so moved columns still work)."""
    where = {t: c for (r, c), t in cells.items() if r == 1}
    missing = [label for _, label, _ in cols if label not in where]
    if missing:
        raise SystemExit(f"the workbook is missing the column(s): {', '.join(missing)}")
    last = max((r for r, _ in cells), default=1)
    return [{k: cells.get((r, where[label])) for k, label, _ in cols} for r in range(2, last + 1)]


def number(v, what):
    """A typed number; '3.2 R' or words stop the import instead of being guessed at."""
    if v is None:
        return None
    x = S.num(str(v).replace("°", "").replace("−", "-").replace("+", "").strip())
    if x is None:
        raise SystemExit(f"{what}: '{v}' isn't a number")
    return x


def whole(v, what):
    x = number(v, what)
    if x is None:
        return None
    if x != int(x):
        raise SystemExit(f"{what}: '{v}' isn't a whole number")
    return int(x)


EXPORT = {"rapsodo": r"^(shot|shot ?(no|number|#|id)\.?|#|no\.?)$", "speed": r"^club ?(head)? ?speed", "path": r"^club ?path",
          "attack": r"^(angle of attack|attack ?angle|aoa)", "ldir": r"^launch ?direction", "lang": r"^launch ?angle", "ball": r"^ball ?speed"}


def read_export(path):
    """A Rapsodo CSV: {shot number: values}. Its columns aren't documented, so they are found by name and listed."""
    text = Path(path).read_text(encoding="utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    norm = lambda s: re.sub(r"[_\s]+", " ", re.sub(r"[(\[].*", "", s)).strip().lower()     # noqa: E731
    for i, r in enumerate(rows):
        cols = {}
        for k, pat in EXPORT.items():
            hit = [j for j, c in enumerate(r) if re.search(pat, norm(c))]
            if len(hit) > 1:
                raise SystemExit(f"{path}: more than one column looks like {k}: {[r[j] for j in hit]}")
            if hit:
                cols[k] = hit[0]
        if "speed" in cols:
            break
    else:
        raise SystemExit(f"{path}: no club speed column found. Type the numbers into the Shots sheet instead.")
    units = " ".join(q[cols["speed"]] for q in rows[i:i + 2] if cols["speed"] < len(q))      # in the heading or a units row
    if re.search(r"m/s|mps|km|kph", units.lower()):
        raise SystemExit(f"{path}: club speed isn't in mph ({rows[i][cols['speed']]}). Switch the app to mph and export again.")
    print(f"  export columns used: " + ", ".join(f"{k} = '{rows[i][j]}'" for k, j in cols.items()))
    out, n = {}, 0
    for r in rows[i + 1:]:
        get = lambda k: S.num(r[cols[k]]) if k in cols and cols[k] < len(r) else None      # noqa: E731
        if get("speed") is None:
            continue                                   # units and club headings
        if any(re.match(r"\s*(average|avg|mean|std|standard dev|median|min|max|total)", c, re.I) for c in r):
            continue                                   # summary rows
        n += 1
        shot = get("rapsodo")
        if "rapsodo" in cols and shot is None:
            continue                                   # a row that isn't a shot
        shot = int(shot) if shot is not None else n
        if shot in out:
            raise SystemExit(f"{path}: shot {shot} is there twice (two clubs or sessions in one export?). Keep one of them and try again.")
        out[shot] = {k: get(k) for k in cols if k != "rapsodo"}
    return out


def table(cols, rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def save(files, replace):
    """files: {path: (columns, rows)}. All are checked before any is written."""
    text = {p: table(*cr) for p, cr in files.items()}
    old = [p.name for p in text if p.exists() and p.read_text(encoding="utf-8") != text[p]]
    if old and not replace:
        raise SystemExit(f"already in data/reference with other contents: {', '.join(old)}. Nothing was written. Check them, then add --replace.")
    for p, t in text.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(t, encoding="utf-8")
        print(f"  {p.name}: {len(files[p][1])} rows")


def import_book(path, export=None, replace=False):
    book = read_xlsx(path)
    for s in ("Session", "Shots", "Address"):
        if s not in book:
            raise SystemExit(f"{path}: no sheet called {s}")
    by_label = {t: r for (r, c), t in book["Session"].items() if c == 1}
    info = {k: book["Session"].get((by_label.get(label, -1), 2)) for k, label, _ in INFO}
    if not info["session"] or not (S.RAW / info["session"] / "swings.csv").exists():
        raise SystemExit(f"Session sheet: the club session '{info['session'] or ''}' isn't in data/raw")
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", info["date"] or ""):
        raise SystemExit("Session sheet: write the date as YYYY-MM-DD")
    session, ref = info["session"], S.ROOT / "data" / "reference"
    shots = rows_of(book["Shots"], SHOTS)
    ex, seen = read_export(export) if export else {}, set()
    speed, impact, lost_path, lost_dir = [], [], False, False
    # + = in-to-out and + = right, whatever the app shows; None = not filled in, so not scored
    sp = {"in-to-out": 1, "out-to-in": -1}.get((info["path_plus"] or "").lower())
    sd = {"right": 1, "left": -1}.get((info["dir_plus"] or "").lower())
    rh = (info["hand"] or "right").lower() != "left"
    for r in shots:
        at = f"Shots, shot {r['shot']}"
        n, shot = whole(r["swing"], at + ", swing number"), whole(r["rapsodo"], at + ", Rapsodo shot")
        v = {k: number(r[k], f"{at}, {k}") for k in ("speed", "path", "attack", "ldir", "lang", "ball")}
        for k, x in (ex.get(shot) or {}).items():
            if v[k] is None:
                v[k] = x
            elif x is not None and abs(x - v[k]) > 0.051:
                print(f"  CHECK {at}: {k} is typed as {v[k]:g} but the export says {x:g} (the typed value is used)")
        if n is None:
            continue
        if n in seen:
            raise SystemExit(f"{at}: swing {n} is on two rows")
        seen.add(n)
        if S.swing(session, n) is None:
            raise SystemExit(f"{at}: session {session} has no swing {n}")
        note = "; ".join(x for x in (r["effort"], r["strike"], r["notes"]) if x)
        base = {"session": session, "swing": n, "device": "Rapsodo MLM2PRO", "notes": note}
        if v["speed"] is not None:
            speed.append(dict(base, ref_speed=v["speed"], unit="mph"))
        lost_path, lost_dir = lost_path or (sp is None and v["path"] is not None), lost_dir or (sd is None and v["ldir"] is not None)
        path_io = None if sp is None or v["path"] is None else sp * v["path"]
        right = None if sd is None or v["ldir"] is None else sd * v["ldir"]
        if any(x is not None for x in (path_io, v["attack"], right, v["lang"])):
            impact.append(dict(base, face_deg=None, path_deg=path_io, attack_deg=v["attack"],
                               launch_out_deg=None if right is None else right if rh else -right, launch_angle_deg=v["lang"]))
    if lost_path:
        print("  club path not scored: say on the Session sheet which way + is")
    if lost_dir:
        print("  launch direction not used: say on the Session sheet which way + is")
    address = []
    for i, r in enumerate(rows_of(book["Address"], ADDRESS), 1):
        at = f"Address, row {i}"
        n, loft, lie = whole(r["swing"], at), number(r["loft"], at + ", loft"), number(r["lie"], at + ", lie")
        if n is None or (loft is None and lie is None):
            continue
        if S.swing(session, n) is None:
            raise SystemExit(f"{at}: session {session} has no swing {n}")
        address.append({"session": session, "swing": n, "gauge_loft_deg": loft, "gauge_lie_deg": lie, "notes": r["notes"]})
    files = {}
    for kind, rows, cols in (("speed", speed, ["ref_speed", "unit", "device"]),
                             ("address", address, ["gauge_loft_deg", "gauge_lie_deg"]),
                             ("impact", impact, ["face_deg", "path_deg", "attack_deg", "launch_out_deg", "launch_angle_deg", "device"])):
        if rows:
            files[kind] = (ref / f"{kind}_{session}.csv", (["session", "swing", *cols, "notes"], rows))
    if not files:
        raise SystemExit("nothing to score: no row has both a swing number and a reference value")
    save(dict(files.values()), replace)
    return {kind: p for kind, (p, _) in files.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sheet")
    p.add_argument("out", nargs="?", default="Reference session.xlsx")
    p = sub.add_parser("score")
    p.add_argument("book")
    p.add_argument("--rapsodo", help="the session exported from Rapsodo as CSV")
    p.add_argument("--replace", action="store_true", help="write over this session's files in data/reference")
    a = ap.parse_args()
    if a.cmd == "sheet":
        return make_sheet(a.out)
    for kind, f in import_book(a.book, a.rapsodo, a.replace).items():
        print(f"\n===== {kind} =====", flush=True)
        subprocess.run([sys.executable, str(HERE / "score_v2.py"), kind, str(f)], check=True)
    print("\nTempo is scored from the hand-picked video frames: python3 analysis/score_v2.py tempo <session>")


if __name__ == "__main__":
    main()
