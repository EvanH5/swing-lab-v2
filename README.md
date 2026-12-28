# Swing Lab

Swing Lab is a project to build a golf club that measures its own swing. The goal is a motion sensor and a
small Bluetooth microcontroller inside a 3D-printed club head, armed by a push button on the shaft. The club
would measure **tempo** (backswing : downswing), **club head speed**, **face angle at impact** and **loft / lie
at address**, send each swing to a website on a Mac and to a phone app, and compare it against measurable
accuracy goals.

**The new prototype is assembled except for its cover.** The electronics are in the printed head, the button is in
the grip and the board registered a press from it on December 27. The sensor is not calibrated in the club and the club
has not been swung. This repository holds the software and data as they stand, together with the finished proof of
concept (version 1). The status below says what has been tested and how.

This repository follows an earlier snapshot, [`swing-lab`](https://github.com/EvanH5/swing-lab), which has
firmware 0.5.9 on a breadboard.

## What changed since the earlier snapshot
| Area | Change | How far it is tested |
|---|---|---|
| Electronics | A second XIAO and sensor soldered and glued, with a battery and an RGB LED, now fitted in the printed head | Bench tests; 10 of 10 cordless hand swings (firmware 0.9.2) |
| Firmware | 0.5.9 to 0.9.5: power-cut-safe saving, restart after a sensor reset or a hang, sensor position in the printed head, alignment calibration, downswing ending at the strike, memory chip waking after sleep, button moved to D7 | Software and replay tests; see below for what ran on the board |
| Website | New light and dark looks, 3D replay, every page redesigned, contact map for foam balls and tees, guided bench tests | Software tests; contact position on simulated hits only |
| Phone app | Works without the Mac, keeps history and progress, has the website's two looks and contact map | Software tests and the iPhone simulator with a simulated club; not on a real phone |
| Analysis | Monte Carlo error ranges for the v2 numbers, sensor position study, reference session scoring | Simulation only |

## Project status

### Version 1: completed proof of concept
Arduino Uno R3 with a GY-521 (MPU-6050) taped to the face of an approach wedge, wired down the shaft to a
laptop over USB. It covered data collection, calibration, swing testing, tempo analysis and a comparison with
240 fps video. Against hand-picked video moments the tempo ratio's mean absolute error was 4.26% (10 swings)
and 5.00% (6 swings), and 4.45% across all 19 filmed swings, against a ±4% goal. These are preliminary results from a small number of practice swings.

### Version 2.0: assembled except for its cover
| Part | Status | Verification so far |
|---|---|---|
| Soldered board (XIAO nRF52840 + LSM6DSV320X, battery, RGB LED) | Built, running firmware 0.9.5, fitted in the printed head | Self-test passed in the head. Firmware 0.9.3 passed self-test, still test, dry run and two armings. **0.9.5 has not recorded a swing yet.** The 10 of 10 cordless hand swings (ending in a tap on the palm) ran on 0.9.2 |
| Arm button | In the grip; wired to D7 (D0 reads as held to ground on this board) | All 7 test signals on its wires registered on D7. One press from the grip registered on December 27 |
| Calibrations on the soldered board | Not done | No accelerometer or alignment calibration stored |
| Battery and charging (200 mAh LiPo) | Incomplete | Runs and charges fully, but **drains too fast and the cause is not found yet**. Reading not checked against a multimeter, sleep current not measured |
| Club head and hosel | Printed; electronics fitted, cover not yet on | Parts fitted by hand. A second back cover and a tighter hosel joint are still to try; two pinned hosel joints failed by hand, the tongue and groove did not break (no measured force) |
| Custom circuit board | Future plan, not started | None |
| Metal club face | Future plan, not started | None |
| Bluetooth to a Mac | Works on the bench | Real radio; downloaded swings identical to the USB copies |
| Website (`web/`) | Used with v1; recorded the v2.0 board on the bench | Contact map and most v2 pages checked with simulated swings |
| Phone app (`app/swing_lab_app/`) | Not run on a phone or with the real club | Software tests and the iPhone simulator |
| v2.0 measurements on real golf swings (tempo, speed, face, loft, lie) | **Not tested** | Simulated swings only; nothing is checked against a reference |

Full-speed swings and ball strikes have not been tried on version 2.0.

## The new prototype: photos and data (to come)
| What | Where it goes |
|---|---|
| Photos of the assembled club | [`docs/images/club_prototype/`](docs/images/club_prototype/) |
| Sessions recorded with it | `data/raw/<date>_<club>_<NN>/` |
| Results compared with a reference | `data/processed/`, using `analysis/reference_session.py` and `analysis/score_v2.py` |

## What's in this repository
| Folder | What it is |
|---|---|
| [`firmware/swing_lab/`](firmware/swing_lab/) | v1 firmware (Arduino Uno R3 + GY-521) |
| [`firmware/swing_lab_v2/`](firmware/swing_lab_v2/) | v2 firmware (0.9.5) with its [software tests](firmware/swing_lab_v2/test/) and swing simulator |
| [`web/`](web/) | Swing Lab website: records, replays and scores swings |
| [`app/`](app/) | Swing Lab phone app (Flutter) |
| [`logger/`](logger/) | USB and Bluetooth recorders |
| [`commands/`](commands/) | One-click macOS commands for the v2 board |
| [`analysis/`](analysis/) | Python scripts behind the notebook's results and the v2 studies |
| [`data/`](data/) | Logged sessions, video frame picks and results |
| [`tools/`](tools/) | Label corrections and the cordless swing test |
| [`docs/images/`](docs/images/) | Photos and diagrams |
| [`portfolio-site/`](portfolio-site/) | Source of my portfolio website (Astro), live at https://evanh5.github.io/swing-lab-v2/; separate from the app in `web/` |

`hardware/cad/` holds only the printed head's mesh files and the sensor's position in it, which the website and
the simulator read. The engineering notebook, the slow-motion videos and the rest of the CAD are kept separately.


## Photos and diagrams
| | |
|---|---|
| ![v1 on the club](docs/images/v1_prototype_on_club.jpg) | ![v2.0 bench prototype](docs/images/v2_bench_prototype.jpg) |
| **Photo, prototype v1:** the Uno in a printed cradle at the grip, GY-521 on the wedge's face | **Photo, v2.0 breadboard** (the earlier bench build, not the soldered board) |
| ![v2.0 breadboard layout](docs/images/v2_breadboard_layout.png) | ![v2.0 data pipeline](docs/images/v2_data_pipeline.png) |
| **Diagram:** wiring of the breadboard | **Conceptual diagram:** the v2.0 data pipeline as designed |

## Setup, running and testing
```sh
# v2 firmware (Seeed nRF52 core for arduino-cli; upload needs the XIAO on USB)
arduino-cli compile --fqbn Seeeduino:nrf52:xiaonRF52840 firmware/swing_lab_v2

# firmware software and replay tests (no hardware; C++ compiler and Python 3)
make -C firmware/swing_lab_v2/test test

# website (recording needs a board; replaying data/raw/ does not)
pip3 install -r logger/requirements.txt
python3 web/server.py            # opens http://127.0.0.1:8765

# app (needs Xcode or Android Studio)
cd app/swing_lab_app && flutter run
```

## Use of AI
Most of the code, the analysis scripts and the documentation in this repository were written with Claude
(Anthropic's AI assistant), working from my requirements and design decisions. I built and tested the hardware,
ran the physical tests and picked the video reference points. The engineering notebook's Use of AI section
describes this in detail.

Author: Evan Hall
