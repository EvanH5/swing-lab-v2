# Swing Lab

Swing Lab is a golf club that measures its own swing. A motion sensor and a small Bluetooth controller sit
inside a 3D-printed head, and a push button in the grip arms it. The Swing Lab phone app and website show tempo,
club head speed, swing path, where the ball hit the face and a 3D replay.

**Version 2.0 is finished and has been swung.** I calibrated the finished club and recorded 100 swings with it in
one day of tests, with no data gaps and no sensor resets. It met its speed and tempo goals and its average swing
path goal. It missed the goals for the worst path swing and the contact spot. Face angle, launch angle, loft and
lie are not verified yet. One golfer swung one 7-iron, so other players and clubs may give different errors.

This repository follows an earlier snapshot, [`swing-lab`](https://github.com/EvanH5/swing-lab), which has
firmware 0.5.9 on a breadboard. The repository now holds firmware 0.9.7 and the matching website and phone app.

## V2 test results
Goals and results are written as average / worst error.

| Measurement | Goal | Result | Outcome | Checked with |
|---|---|---|---|---|
| Club head speed | 2 / 5% | 1.0 / 2.3% | Met | Rapsodo MLM2PRO, 15 swings |
| Tempo ratio | 4 / 8% | 0.8 / 2.2% | Met | 240 fps video, 12 swings |
| Backswing time | 10 / 25 ms | 6.1 / 16.2 ms | Met | Same 12 swings |
| Downswing time | 10 / 25 ms | 3.7 / 7.6 ms | Met | Same 12 swings |
| Feeling a ball hit | Every hit | 23 of 23 | Met | New plastic-ball hits |
| Swing path | 2 / 3° | 1.5 / 4.1° | Partly met | 240 fps video, 36 swings; the worst swing missed |
| Contact spot | Within 9 mm | 14 of 20 hits, average 10.1 mm | Not met | Marker prints on the face |
| Loft and lie | 1 / 1.5° | Loft within 1.5° in 7 of 10 positions, lie in 4 | Not proven | Phone level, no angle gauge |
| Face angle | 1 / 2° | 3.3 / 4.1° | Not verified | Ball direction on video, only 5 clean hits |
| Launch angle | 1 / 2° | No result | Not tested | Needs real golf balls |

The tempo figures come from running the recorded swings through firmware 0.9.7. The swing path code takes off a
steady 1.5° that was chosen from those same swings, so new swings have to confirm it. The swing-by-swing numbers
are in [`portfolio-site/src/content/v2-tests.json`](portfolio-site/src/content/v2-tests.json). The raw recordings
and videos from the V2 test day are not in this repository.

## Project status

### Version 1: completed proof of concept
Arduino Uno R3 with a GY-521 (MPU-6050) taped to the face of an approach wedge, wired down the shaft to a
laptop over USB. It covered data collection, calibration, swing testing, tempo analysis and a comparison with
240 fps video. Across all 19 filmed swings the tempo ratio's mean absolute error was 4.45%, against a ±4% goal,
so it narrowly missed. These are preliminary results from a small number of practice swings.

### Version 2.0: finished and tested
| Part | Status |
|---|---|
| Soldered board (XIAO nRF52840 + LSM6DSV320X, battery, RGB LED) | In the printed head, running firmware 0.9.7, calibrated in the club |
| Club head, hosel and cover | Printed and assembled; the cover is held by four bolts. The final tongue and groove hosel joint held through every test swing |
| Arm button | In a printed insert at the end of the grip |
| Bluetooth and phone app | The app runs on an iPhone, gets swings straight from the club, films them and replays them in 3D |
| Battery (200 mAh LiPo) | **Open problem:** it drains too fast while asleep (4.08 V to 3.97 V in 11 hours) and the cause is not found |

### Still to do
A heavier head (V2's weighs about 83 g against about 260 g for a real 7-iron), a custom circuit board and a metal
face. The circuit board and metal face have not been started.

## What's in this repository
| Folder | What it is |
|---|---|
| [`firmware/swing_lab/`](firmware/swing_lab/) | v1 firmware (Arduino Uno R3 + GY-521) |
| [`firmware/swing_lab_v2/`](firmware/swing_lab_v2/) | v2 firmware (0.9.7) with its [software tests](firmware/swing_lab_v2/test/) and swing simulator |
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
