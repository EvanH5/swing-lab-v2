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

## The contact (2026-12-23)
Where a foam ball or a tee met the face, on a picture of the printed head, to scale: the last swing on Today, *The contact*
on a swing, and *Where you hit it* with every hit on a day. It is the website's strike finder (`web/swinglab/strike.py`)
in Dart (`lib/logic/strike.dart`), worked out from the recording on the phone when a page asks, and never stored. Only for
swings recorded with the printed v2.2 head. `test/strike_test.dart` holds it to the Python's answers; after a change to
`strike.py`, run `tool/strike_cases.py`, and copy a new `strike_model.json` to `assets/`. No distances: foam and tees only
measure contact. Not on the phone yet: marking the true spot, which the website uses to correct the others.

## The app's screens
Where only one or two numbers fit, club speed and face at impact come before tempo (the same on the website).
- **Today:** connect to the club (it advertises as *GPP Club*), its battery and state, **Arm /
  Cancel** (like the club's button), the latest swing (club speed and
  face; tempo when it is off the goal or there is no face). **Done** tells the club to go to sleep (its button wakes it); if the app is
  killed, the club sleeps by itself 2 min after the connection ends (sketch 0.5.5).
- **Swings:** a practice calendar, then every practice day, newest first, for every club or one. A day opens its own page: a
  scorecard (a list with large text), the contact, where the face pointed, the goals, *Share these swings…*. A swing's page has
  the speed and the curve, the face, the contact, the tempo, and folded away the three speed estimates, impact (dynamic loft, lie,
  shaft lean, strike) and address. Every number is an *estimate* until the reference sessions check it. The board's dry
  runs are left out. On a swing: *Club and note* corrects the club and keeps a note; *Delete swing* moves it to Settings ›
  *Recently deleted* for 30 days. The note stays on the phone, and a swing already on the Mac stays there as it was sent.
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
| `lib/logic/` | Practice days, goals and verdicts, progress, the simulated error ranges |
| `lib/logic/strike.dart`, `lib/data/strikes.dart` | Where a hit met the face (port of `web/swinglab/strike.py`), worked out off the screen's thread |
| `lib/ui/` | Screens and the two looks: `tokens.dart` (colors, letters), `widgets.dart`, `instruments.dart` (scorecard, calendar, face, tempo), `face_map.dart` (the contact) |
| `test/` | `protocol_test.dart` (the Dart parser = Python's on the simulated swings; BoardClient against `board_sim`: settings, a dropped link resumed, ack, new swing, sleep), `club_link_test.dart` (the whole connection loop against `board_sim`), `mac_sync_test.dart` (sending to a fake Mac: once only, drops, 409, refusals, batches, the store's safety), `mac_sync_e2e_test.dart` (run by `web/test/test_phone_sync_e2e.py` against the real server), `history_test.dart` (index repair, edit, delete / restore, progress, when swings are sent), `widget_test.dart` (screens), `fits_test.dart` (every screen on a small phone and with large text, in both looks), `strike_test.dart` (the contact = Python's), `screenshots_test.dart` (pictures of every page, when asked) |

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
- Not yet built for a phone: everything above `ble_transport.dart` is tested on the Mac; the radio
  layer is checked by the analyzer only until it runs on a phone with the club.

## Next
1. First run on the iPhone and an Android phone with the club (Bluetooth permission prompt, scan,
   MTU, a swing end to end), then fix what the real radios show.
2. ~~Send the phone's swings to Swing Lab on the Mac~~ (done 2026-11-30, see above; the HTTPS client and the share
   sheet are checked on a real phone at item 1).
3. Native 240 fps slow-motion camera (AVFoundation on iOS, Camera2 high-speed on Android), synced to
   the club like Swing Lab's live clips.
4. Clubhead tracer: waits for v2 videos (user, 2026-11-26).
