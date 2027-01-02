# Commands for prototype v2 (XIAO nRF52840)

Double-click a file in Finder, or run it from a VS Code terminal
(e.g. `commands/4\ Bench\ test.command`). Each one opens a Terminal window and explains itself.

| File | What it does | When |
|---|---|---|
| `1 Find the board` | Shows the board's port and whether a program is using it | Something says "port busy" or "no board" |
| `2 Upload firmware` | Compiles `firmware/swing_lab_v2` and uploads it; refuses uncommitted changes | After a code change |
| `3 Serial monitor` | Type command letters to the board and see the answers; saves nothing | Quick checks: `i`, `x`, `b`, `c`, `k`; the accel calibration `K` |
| `4 Bench test` | Saved bench tests: `x` sensor self-test, `n`/`N` still test 20 s / 5 min, `q` save | Bench tests (Lane 1 of the bench plan) |
| `5 Swing session (USB)` | Swing session over the cable (`session_logger.py`) | Once the swing loop is on the board |
| `6 Bluetooth logger` | Swing session over Bluetooth (`ble_logger.py`) | Bench test 11 and club sessions |
| `7 Swing Lab` | The Swing Lab website | Browsing swings, Record page, video |
| `8 Run Mac tests` | Host tests, no board needed | After a code change |
| `10 Setup angles (USB)` | Loft and lie of the resting club against a phone's level, 10 positions near a normal setup, no swing | The setup angle test |

Only one program can use the board's port at a time: close the serial monitor (Ctrl-C) or a logger (`q`)
before starting another. The loggers and these commands refuse a busy port and say who has it.

## The same from a terminal
From the repo folder (`cd swing-lab-v2`):

```sh
arduino-cli board list                                                        # 1 find the board
arduino-cli compile --fqbn Seeeduino:nrf52:xiaonRF52840 firmware/swing_lab_v2 # 2 build...
arduino-cli upload  --fqbn Seeeduino:nrf52:xiaonRF52840 -p /dev/cu.usbmodem101 firmware/swing_lab_v2   # ...and upload
arduino-cli monitor -p /dev/cu.usbmodem101 -c baudrate=115200                 # 3 serial monitor
python3 logger/session_logger.py /dev/cu.usbmodem101 --club bench --notes "…"  # 4 bench test / 5 swing session
python3 logger/ble_logger.py --club 7iron                                     # 6 Bluetooth
make -C firmware/swing_lab_v2/test test                                       # 8 host tests
```

`_board.sh` holds the shared part (port, busy check). The bench, swing-session and Swing Lab entries call
the launchers in `logger/launchers/` and `web/`, so there is one copy of each.
