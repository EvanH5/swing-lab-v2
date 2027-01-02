# Phone app (iPhone + Android)

`swing_lab_app/`: Flutter app for the club (prototype v2.0, XIAO nRF52840). Started 2026-11-26.
User's brief: **iPhone and Android, without making the iPhone version any worse.** So: one Flutter
app (Dart) for the screens, the club's Bluetooth protocol and storage, with Material 3 that keeps
iOS's own page transitions, fonts and scrolling; anything a cross-platform plugin would do worse
on the iPhone (first of all the **240 fps slow-motion camera**) gets native code (Swift on iOS,
Kotlin on Android) behind a platform channel.

## The app works without the Mac (2026-12-21)
It opens on its own screens and needs no Mac for anything on them: connecting, arming, storing swings, history,
progress, goals and settings. The Mac is optional, for the Lab tools, videos and replay, and as a second home for swings.

**Swing Lab from the Mac (an extra page):** with its address in Settings › *Swing Lab on your Mac*, the laptop button in the
top bar opens the website from the Mac in a web view (`lib/web/mac_swing_lab.dart`, `https://<Mac>.local:8767/`), with
*Back to the app* above it. If the Mac can't be reached, the page closes and a note says why, with *Try again*.
- Address: in Settings (or built in: `--dart-define=SWINGLAB_MAC_URL=https://<Mac>.local:8767/`;
  not in the code, so no Mac name in Git).
- On the Mac: Swing Lab running, Settings › **Phone access** on. On the phone, once: allow *Local Network*,
  install and trust Swing Lab's certificate (Safari → `http://<Mac>.local:8766/ca.crt`, then Settings → General →
  About → Certificate Trust Settings), then pair in the app with the 6-digit code from Lab › Record.
- Camera: the web view may film (iOS camera / microphone permission; Android asks at run time,
  `MainActivity.kt`). Android trusts the user-installed certificate through `res/xml/network_security_config.xml`.

## The two looks (2026-12-23)
The website's: **Modern clubhouse** (light: green, cream, Gloock) and **Night range** (dark: near black, amber, Archivo).
The sun / moon button in the top bar switches; Settings › *Looks* has both, and *Follow the phone's own light or dark
setting* (how a new install starts). The colors and letters are in `lib/ui/tokens.dart`, the same values as
`web/static/style.css`; fonts and pictures are in `assets/` (see its README for where each comes from).

## The contact (2026-12-23, real hits 2026-12-30)
Where a ball or a tee met the face, on a picture of the printed head, to scale: the last swing on Today, *The contact*
on a swing, and *Where you hit it* with every hit on a day. It is the website's strike finder (`web/swinglab/strike.py`)
in Dart (`lib/logic/strike.dart`), worked out from the recording on the phone when a page asks, and never stored. Only for
swings recorded with the printed v2.2 head. `test/strike_test.dart` holds it to the Python's answers; after a change to
`strike.py`, run `tool/strike_cases.py`, and copy a new `strike_model.json` to `assets/`. No distances: light balls and tees only
measure contact. **A club with the alignment calibration** is read by `lib/logic/shock.dart` instead (`web/swinglab/shock.py`,
`shock_model.json`, `test/shock_test.dart`, the same way): real hits upset the gyro, so it uses the 320 g sensor alone, and it also finds
hits the club missed. On 20 recordings of 2026-12-30 the phone gives Swing Lab's answers (`SHOCK_REAL` in the test). How good those spots are
(typically 6 to 9 mm off, low hits often too close to the middle) is in `web/README.md`, *Real hits*, and the pages say so. Not on the phone yet: marking the true spot, which the website uses to correct the others.

## The slow-motion camera (iPhone, 2026-12-23)
Runs on an iPhone: the down-the-line swings of 2026-12-31 were filmed with it. What hasn't been measured is at the end of this section.
- **Filming:** *Film swings* on Today opens a viewfinder (phone on its side) with a level line and a ring for the ball. The phone
  films while the club is armed, and when the swing arrives it keeps 1.2 s before the takeaway to 1 s after the hit, as
  its own clip (two swings in one recording: a clip each). A cancelled arming leaves nothing. A swing that never arrives, or
  a clip that can't be cut, is kept as a video anyway. Without the club: start and stop by hand, 2 min at most.
- **The picture:** 1920 x 1080 at 240 a second (at least 120, or it says it can't), the normal (1x) lens, at most 1/1000 s of light
  per picture, no stabilization, focus held while filming: what the Mac's Lab › Shot video expects.
- **Matching:** the club's clock is read against the phone's over Bluetooth (meant to be within about 0.1 s, not measured), then the sharpest sound
  within 0.35 s of that is taken as the hit, less 8 ms for the sound to reach the phone. No clear sound: the club's time stands,
  and the video says so. *This is the hit* on the clip corrects it.
- **Watching:** a swing's page plays its clip at 1/8 speed or picture by picture, with a dot at that moment on the curve.
  *Videos* on Swings lists them all; share, delete, or cut a long one to one moment. Deleting a swing for good deletes its video.
- **On the Mac:** with a paired Mac, a swing's videos follow the swing (`/api/phone/upload`, the switch *Send their videos
  too*). They go without a list of picture times, so the Mac counts them as videos you added. If the Mac's answer gets lost, the
  same video can arrive twice.
- Clips (roughly 25 MB each) are left out of the phone's iCloud backup. Android has no camera here yet.
- **Not checked on its own yet:** that 240 a second is on, the light, rotation, the sound of a real hit, the level
  line's direction, how far the dot on the curve is from the picture, and a clip opened in Lab › Shot video.

## The path from the video (2027-01-02)
Swing Lab on the Mac reads the swing path from a clip filmed down the target line (`web/swinglab/pathvideo.py`); the phone doesn't read it itself, which
needs the Mac's programs (OpenCV, scipy). It asks for the Mac's answer (`MacSync.askPaths`, `POST /api/phone/paths`, by recording) after every send and when a swing's page opens, again every 5 s
while the Mac is reading, and keeps it with the swing (`SwingEntry.videoPath`), so it is there without the Mac too. The path card, the scorecard and the
replay then show the video's path, with the club's own beside it on the card (`SwingPath.withVideo`); face to path stays the club's. A Swing Lab from before this doesn't know the
question, and the club's own path stands. **Not tried with a real iPhone and the Mac mini yet.**

## Ball on a tee (2026-12-31)
*Next balls* on Today, on a Lab test with balls and on the filming screen says what the next balls lie on: a tee and its height (inches
from the mat to the bottom of the ball), the mat, or not set. Every swing made from then on gets it until it is changed (`Clubs.teeAt`);
one that waited on the club at an unknown time gets none.
*The ball* under *The contact* on a swing's page changes one hit, also an old one, and with a tick the day's other hits with nothing
set. `SwingEntry.teeIn` goes to the Mac after the swing itself (`MacSync.sendTees`, `/api/phone/tees`); a Swing Lab from before this
doesn't know it, and the heights wait on the phone. The replay draws the ball on its tee. No number changes with it. A height changed
on the Mac doesn't come back to the phone. `lib/ui/tee.dart`, `web/swinglab/tee.py`.

## The 3D replay (2026-12-31)
"Watch it in 3D" on a swing's page opens Swing Lab's own replay (`web/static/replay`) in a web view, with nothing needed from the
Mac or the internet. The parts:
- `lib/logic/orientation.dart` works out the club's turn and place from the recording, as Swing Lab's `/api/v2orient` does. Change the
  Python first, run `tool/replay_cases.py`, and `test/orientation_test.dart` compares the two.
- `replay/page.html`, `page.css` and `page.js` are the phone's page around the replay. `node replay/build.mjs` (in the app's folder,
  needs Node and the internet once for esbuild) packs them with the website's files into `assets/replay/`. **Run it after any change to
  `web/static/replay`**: `test/replay_test.dart` fails until then. The head is `replay/head.mesh`, a light copy of the v2.2 CAD made by
  `tool/replay_head.py`.
- `lib/ui/pages/replay_page.dart` hands the swing over. After a hit it goes on with Swing Lab's
  estimate (`lib/logic/after.dart`, a port of `web/swinglab/after.py`, with `after_model.json` in `assets/`; `test/after_test.dart` compares them), dashed, and
  with a divot where the club was still going down and the ball's height is known. On 81 recorded swings of 2026-12-30 and 31, 57 of them hits, the phone's club was within 1 mm of Swing Lab's.
- **Shot** flies a real golf ball with this swing over the range, *predicted based on swing data*, with carry, side, launch, spin and
  their ±: Swing Lab's own code (`web/static/flight`, `ui/shotcard.js`), packed along, so the two can't differ. *Watch the ball fly* on
  a swing's page goes straight there. **Impact** has the site's three close-ups. *Compare with another swing* asks the app for one
  (the page says `compare`, the app answers with `replayGhost`).

Tried in a test browser at phone sizes. **To check on a real iPhone:** it opens, plays smoothly, and both looks are right.

## The app's screens
Where only one or two numbers fit, club speed and face at impact come before tempo (the same on the website).
- **Today:** connect to the club (it advertises as *GPP Club*), its battery and state, **Arm /
  Cancel** (like the club's button), the latest swing (club speed and
  face; tempo when it is off the goal or there is no face). **Done** tells the club to go to sleep (its button wakes it); if the app is
  killed, the club sleeps by itself 2 min after the connection ends (sketch 0.5.5).
- **Swings:** a practice calendar, then every practice day, newest first, for every club or one. A day opens its own page: a
  scorecard (a list with large text), the contact, where the face pointed, the goals, *Share these swings…*. A swing's page has
  the speed and the curve, the face, the contact, the path (`logic/swing_path.dart`, a port of `web/swinglab/swingpath.py`: swing path, swing
  plane, angle of descent and low point; change the Python first, `test/swing_path_test.dart` compares the two). The face and the path both count from where the face pointed at address, as the replay draws them. Swings from club software before 0.9.6, which found contact late or lost the top, show their numbers read again from the recording (`logic/reread.dart`, a port of `web/swinglab/reread.py`; the stored swing and what goes to the Mac stay as the club sent them), the tempo, and folded away the three speed estimates, impact (dynamic loft, lie,
  shaft lean, strike) and address. Every number is an *estimate* until the reference sessions check it. The board's dry
  runs are left out. On a swing: *Club and note* corrects the club and keeps a note; *Delete swing* moves it to Settings ›
  *Recently deleted* for 30 days. The note stays on the phone, and a swing already on the Mac stays there as it was sent.
- **Lab (2026-12-30):** the test day that checks the club: First swings, Tempo, Contact with the rubber tee and with
  plastic balls (id `foam`), Down the line (filmed from behind; its kinds of swing in turn, and lengths typed in once), Down the line 2 (the face squared to the tape first; 5 without a ball, 15 plastic balls), Club speed, Loft and lie (`lib/logic/lab_tests.dart` has their swings, steps and goals). *Start this test* and every swing made from
  then on is counted in it, by **when it was made**: one that comes over late, or while the app was in the background, still finds its
  test. A swing whose time was lost goes by its number on the club; if that can't tell either, it waits under *Not in a test*. After each
  swing the page asks for the Rapsodo's speed, the gauge's loft and lie, or a tap on the face where the marker print is, and shows the
  club's own number only after that. Every five swings it asks for a look at the bolts. During a test the club and the screen stay awake
  for half an hour after the last thing that happened, and in *Loft and lie* the club stays armed for 3 min. *Film swings* films the
  whole club; the iPhone's Camera app works too (AirDrop the clips to the Mac, Lab › Import video matches them by filming time).
  *Send everything to the Mac* sends swings, videos and the test sheet, and says when the Mac has all of it; without the Mac, *Share
  with AirDrop*. The test day is saved in `lab/run_<start>.json` after every change (the one before as `.bak`).
  **Needs Swing Lab on the Mac from the same date** for the sheet; an older one takes the swings and videos, and the sheet waits here.
  On a later day the page offers *Start a new test day*, so that retests are counted on their own. The setup angle test isn't here: it
  runs on the Mac over USB.
- **Progress:** club speed, face, tempo or strikes, one large chart at a time: one point per practice day (its average) over 30 days or all, or the
  last 30 swings one by one, for every club or one, against the goals; then the practice days. The rules are the website's
  (`lib/logic/progress.dart`, `web/static/pages/progress.js`). A tap on a point reads it out, with a link to its day or swing.
- **Settings:** the club in use, its length / loft / lie (typical until you enter yours: the same
  table as Swing Lab's Settings › Clubs), hands from the grip end, and how long the club stays armed
  without a swing (10–600 s, default 60). The club gets its name, the hands-to-face length (club
  length − hands, for speed estimate (a)) and the arm timeout when it connects and after each change.
- **Swings are kept on the phone** (`swing_<id>.rec` = the same record bytes the Mac's
  `logger/swing_record.py` reads, plus `index.json`) **before** the club is told it may reuse the
  space, exactly like the Mac's Bluetooth logger. A swing is known by its record's SHA-256: an unacknowledged
  swing is always fetched again and kept unless the phone has that very record (a reused id never overwrites).
  The index before the last save is kept too (`index.bak.json`). A damaged index is replaced from it, and what that misses is
  read back from the records (without their club and note); the app says so.
- **Sending them to Swing Lab on the Mac (2026-11-30):** one pairing does it: pair the Mac's Swing Lab page in the
  app (the 6-digit code from Lab › Record, as before) and the app takes the page's token for sending swings (checked
  with a ping; it fetches the Mac's local CA from `http://<Mac>.local:8766/ca.crt` and trusts only that for the Mac).
  Settings › *Swing Lab on your Mac* can also pair (when the app shows its own screens). The swings the Mac doesn't
  have are sent when the app opens or comes back, when a practice ends (*Done*) and with *Send to Mac* (the switch
  *Send swings by themselves* leaves only the last). By themselves they never go while the club is connected, since each
  send makes new sessions. They become new sessions there, exactly like swings the Mac recorded over Bluetooth (`web/phonesync.py`). Safe to repeat;
  the Swings page says how many of a day are on the Mac. A swing the Mac can't save is marked (*Try … refused
  again*). Without the Mac: *Share swings…* (share sheet: AirDrop, or *Save to Files*: the `.rec` files + a manifest)
  → Swing Lab's Lab › Import.

## Running it without the club (developer)
The iPhone simulator has no Bluetooth, so `tool/sim_club.py` plays the club: the board's own Bluetooth protocol and
swing store (`board_sim`, built by the firmware tests) behind a socket on this Mac only.
```
make -C firmware/swing_lab_v2/test test                     # once
python3 app/swing_lab_app/tool/sim_club.py                  # type swing, drop, away, back or quit
flutter run --dart-define=SWINGLAB_SIM_CLUB=127.0.0.1:8790  # in app/swing_lab_app
```
Arm in the app and a simulated swing follows after 6 s. Without the define, and in every release build, the app
uses the real radio (`lib/ble/sim_club.dart`). With it, swings are never sent to the Mac. First walk through every screen: 2026-12-21.

## Code
| Path | What |
|---|---|
| `lib/protocol/record.dart` | Swing records + chunks (port of `logger/swing_record.py`): parse, CRC-32, Reassembler, summary values, raw CSV |
| `lib/protocol/board.dart` | Bluetooth protocol 1 (port of `logger/ble_logger.py`'s BoardClient): status, settings (incl. `arm_timeout_s`, sketch 0.5.6), list / fetch (resumes after a drop) / ack, clock, arm, cancel, sleep. Transport-independent |
| `lib/ble/ble_transport.dart` | The radio: [universal_ble](https://pub.dev/packages/universal_ble) (BSD-3; flutter_blue_plus was dropped because it needs a paid licence for commercial use) |
| `lib/data/club_link.dart` | Connection loop for the screens: connect / reconnect, clock, settings, fetch + save + ack, follow the state, arm, sleep on Done |
| `lib/data/clubs.dart`, `swing_store.dart` | Club measurements (shared_preferences) and the swings on the phone (hash, Status, where on the Mac) |
| `lib/data/mac_sync.dart` | Swings to Swing Lab on the Mac: pairing (`MacPairing`, `HttpMacApi` with the Mac's CA), clock offset (pings), known → upload → commit, the share bundle |
| `lib/camera/slowmo_camera.dart`, `ios/Runner/SlowMoCamera.swift` | The slow-motion camera: the channel and its iPhone side (AVFoundation) |
| `lib/data/filmer.dart`, `lib/data/clips.dart` | When to film, which part of the film is which swing; the clips on the phone |
| `lib/logic/lab_tests.dart`, `lib/data/lab_store.dart`, `lab_sync.dart` | The Lab: the tests and their scores, which swing is in which test, the sheet for the Mac |
| `lib/logic/` | Practice days, goals and verdicts, progress, the simulated error ranges |
| `lib/logic/strike.dart`, `lib/data/strikes.dart` | Where a hit met the face (port of `web/swinglab/strike.py`), worked out off the screen's thread |
| `lib/ui/` | Screens and the two looks: `tokens.dart` (colors, letters), `widgets.dart`, `instruments.dart` (scorecard, calendar, face, tempo), `face_map.dart` (the contact) |
| `test/` | `protocol_test.dart` (the Dart parser = Python's on the simulated swings; BoardClient against `board_sim`: settings, a dropped link resumed, ack, new swing, sleep), `club_link_test.dart` (the whole connection loop against `board_sim`), `mac_sync_test.dart` (sending to a fake Mac: once only, drops, 409, refusals, batches, the store's safety), `mac_sync_e2e_test.dart` (run by `web/test/test_phone_sync_e2e.py` against the real server), `history_test.dart` (index repair, edit, delete / restore, progress, when swings are sent), `widget_test.dart` (screens), `fits_test.dart` (every screen on a small phone and with large text, in both looks), `strike_test.dart` (the contact = Python's), `lab_test.dart` (which test a swing is in, readings, scores, a restart, a damaged file), `lab_pages_test.dart` (a whole test day through the screens; pictures of it when asked), `film_test.dart` (filming, matching and the clips, with a made-up camera), `screenshots_test.dart` (pictures of every page, when asked) |

`board_sim` is the board's real protocol + swing store in C++ (firmware/swing_lab_v2/test); build it
first: `make -C firmware/swing_lab_v2/test test`. Then:

```
cd app/swing_lab_app
~/development/flutter/bin/flutter test        # (+ the e2e, run from web/test)
~/development/flutter/bin/flutter analyze
```

## Toolchain on this Mac (2026-11-26)
- **Flutter 3.50.1** (stable, Dart 3.14) in `~/development/flutter` (zip from Google, SHA-256
  checked; no Homebrew). Analytics off. Swift Package Manager on (`flutter config
  --enable-swift-package-manager`), so iOS needs no CocoaPods / Ruby. Since 3.47 Material lives in
  the `material_ui` package (`import 'package:material_ui/material_ui.dart'`).
- **Not installed yet (needs the user):**
  - **Xcode** (App Store, Apple ID; the newest version the App Store offers for macOS 14 Sonoma),
    then `sudo xcode-select --switch /Applications/Xcode.app/Contents/Developer` and
    `sudo xcodebuild -runFirstLaunch`. Running on your iPhone: plug it in, trust the Mac, turn on
    Developer Mode on the phone, and sign with your Apple ID in Xcode (a free account works; the app
    then needs re-installing every 7 days).
  - **Android Studio** (developer.android.com/studio): it installs the Android SDK; then
    `flutter doctor --android-licenses`.
  - Then `flutter doctor` should show both, and `flutter run` puts the app on a connected phone.
- **Signing (iPhone):** each Mac's team goes in `ios/Flutter/Signing.xcconfig` (ignored by Git, included by
  `Debug.xcconfig` / `Release.xcconfig`), one line: `DEVELOPMENT_TEAM = <team id>` (Xcode > Settings > Accounts;
  a free Personal Team works). The phone needs Developer Mode on and must show in Xcode's Devices window
  before Apple issues the development profile.
- Built with Xcode and in use on an iPhone 15 with the club since 2026-12-30; never built for Android.

## Next
1. ~~First run on the iPhone with the club~~ (done 2026-12-30). An Android phone hasn't been tried.
2. ~~Send the phone's swings to Swing Lab on the Mac~~ (done 2026-11-30, see above).
3. The slow-motion camera on Android (Camera2 high-speed).
4. Clubhead tracer: waits for v2 videos (user, 2026-11-26).
