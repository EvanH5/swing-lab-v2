# logger

Records what the `swing_lab` sketch (v1) and `swing_lab_v2` send over USB.

| File | What it does |
|---|---|
| `session_logger.py` | The normal logger. Saves each swing report and static test into `data/raw/<session>/` (session name `YYYY-MM-DD_<club>_NN`). |
| `swing_record.py` | v2 (2026-11-23): reassembles a stored swing sent over Bluetooth in numbered chunks (finds missing ones for a resend), checks its CRC and decodes it (summary text + raw rows). Used by `ble_logger.py`; format in `firmware/swing_lab_v2/src/swingcore/record.h` (header now also holds the board's uptime and boot count at the swing; format 2 since 0.6.0: a gap table for swings with a sensor restart). |
| `ble_logger.py` | v2 over Bluetooth (2026-11-23, tested against a fake board; first real run at G1): finds the board ("GPP Club"), sets its clock and (optionally) its club settings, fetches every swing the Mac doesn't have yet (oldest first), checks it, saves it through `session_logger.Session` (same files as USB) and only then acknowledges it. A dropped connection resumes with just the missing chunks; while the board's sensor runs (busy, 0.6.0) it waits and then fetches the rest; a swing overwritten on the board before it was sent is skipped. Needs `pip3 install bleak`. Since 2026-11-30 `save_swing` also writes `# record board_swing_id=<id> swing=<n> sha256=<hex>` in serial.log after each swing's files: Swing Lab uses it to know which records it already has (phone sync, `web/phonesync.py`). |
| `board_link.py` | v2 (2026-11-23): the board interface the Swing Lab recorder uses (`SerialLink` = `session_logger.open_port`), and `BoardDetector` (v1 or v2 from `WHO_AM_I` / the firmware line). |
| `stream_logger.py` | Raw mode: every sample of every axis at 1 kHz into one CSV (`n,btn,ax,ay,az,temp,gx,gy,gz`). |
| `requirements.txt` | `pip3 install -r requirements.txt` (pyserial; bleak for `ble_logger.py` only) |
| `launchers/` | Double-click macOS launchers (or run them from a terminal): **Start swing session**, **Bench test** (v2: `x` sensor self-test, `n`/`N` still test 20 s / 5 min, saved as a `bench` session), **Raw stream capture**. `_port.sh` finds the board's port (default `/dev/cu.usbmodem24101`). |

## Use
Close the Arduino Serial Monitor (only one program can use the port), then from this folder:
```bash
python3 session_logger.py /dev/cu.usbmodem24101 --club 7iron --notes "garage, foam balls"
```
Press the button → hold still (LED blinks) → LED solid = armed → swing. Type `:note …` (or `note …`) after a swing, `n` for a static test (v2: `N` for 5 min, `x` for the sensor self-test; a still test prints a line every 2 s and a summary at the end), `q` to finish. Any other text is refused instead of being sent to the board, where each letter would act as a command.

Raw stream:
```bash
python3 stream_logger.py /dev/cu.usbmodem24101 ../data/raw/2026-10-26_7iron_raw01.csv
```
Units in the raw CSV: accel = raw/2048 g, gyro = raw/16.4 °/s, temp = raw/340 + 36.53 °C.

Options for `session_logger.py`: `--notes`, `--no-test-log`, `--vault PATH`, `--no-vault` (the session summary for my project notes; skipped if the notes folder isn't there).

## v2 (swing_lab_v2, 2026-11-23)
`session_logger.py` reads the v2 USB report unchanged: the v1 keys go to the same `swings.csv` columns, the new `v2_…` keys (all estimates until checked against a reference) and `fw`, `bus_read_failures` become extra columns, and the raw block (`RAW_BEGIN … RAW_END`, after `SWING_END`) is saved as `raw_NN.csv` next to `swing_NN.csv` (`raw_file` column). WHO_AM_I 0x73 (LSM6DSV320X) is accepted as well as 0x68. Tested by replaying simulated v2 reports and a recorded v1 session (`make -C firmware/swing_lab_v2/test test`).

### Bluetooth (`ble_logger.py`)
```sh
python3 logger/ble_logger.py --scan                       # boards in range
python3 logger/ble_logger.py --club 7iron --notes "garage, printed head"
python3 logger/ble_logger.py --club 7iron --grip-to-face 0.84 --sensor-to-face 0.031,0,-0.012
```
While it runs: `:note`, `:club`, `a` arm, `x` cancel, `s` board status, `q` finish. A dropped connection is noted in serial.log (`# BLE disconnected…`).

**Discharge log (battery test 12c, 2026-12-05):**
```sh
python3 logger/ble_logger.py --club bench --notes "discharge log, 200 mAh" --status-every 30 --auto-arm 45
```
`--status-every N`: every N s a line `# status mv=4080 pct=87 charging=0 state=idle busy=0 boot=37 low=0` in serial.log (also printed; the line's timestamp dates it). `--auto-arm N`: every N s the board is armed if it is idle and not busy (`# auto-arm: armed`, or `# auto-arm: skipped (armed)` while it still is); with no swing it disarms itself after its arming timeout (`--arm-timeout`, default 60 s), so the real arming period is the first multiple of N past the timeout (45 s with 60 s → every 90 s, armed 60 of them). Status reads alone don't keep the board awake: on battery it sleeps after 10 min with nothing to do, so a discharge log needs `--auto-arm` of 600 s or less. When the link goes (the empty-battery sleep ends the log) serial.log gets `# BLE disconnected… (last status …)`. Both use only the Status read and the ARM request (`a`): no protocol or firmware change. Tested in § 12 against `board_sim` (fake clock). It writes the same session folder, vault Session log section, Swing tests rebuild and test-log row as `session_logger.py`. Extra `swings.csv` columns: `board_swing_id` (the board's id, never reused) and `time_source` (`board clock` once the Mac has set it; `board uptime` for a swing recorded before that but since the board's last restart; `received` otherwise). A swing is acknowledged (and its flash space freed) only after its files are written. Tested in `make -C firmware/swing_lab_v2/test test` § 12 against `board_sim` (the board's real protocol and store code behind a pipe).
