# What is in here

| File | What it is |
|---|---|
| `fonts/` | The website's fonts (`web/static/fonts`, SIL Open Font License), unpacked from woff2 to ttf: Gloock and Figtree for light, Archivo for dark |
| `scenery/club-day.jpg`, `club-night.jpg` | The club on Today, the same pictures as `web/static/scenery` |
| `face/face_day.webp`, `face_night.webp` | The face of head v2.2 B seen straight on, rendered from its CAD with the real groove layout. 122 x 75 mm: the middle of the face is 48 mm from the left edge and 46 mm from the top, so 1 mm on the face is width / 122. `lib/ui/face_map.dart` draws the hits on it with those numbers |
| `strike_model.json` | A copy of `web/swinglab/strike_model.json`. Copy it again when that one changes (`test/strike_test.dart` fails until then) |
| `shock_model.json` | A copy of `web/swinglab/shock_model.json`, for real hits with a calibrated club. The same goes for it (`test/shock_test.dart`) |
| `replay/` | The 3D replay page, packed by `node replay/build.mjs` (in the app's folder) from `web/static/replay` and `replay/page.*`. Don't edit it by hand: build it again when those change (`test/replay_test.dart` fails until then) |
