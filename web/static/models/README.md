# Club on the Today page

`club_v2.2B.bin` is the v2.2 head B with its electronics, packed from the CAD (`hardware/cad/v2.2 mockup` in the project folder). `replay/clubhero.js` reads it. The replay on the Swing page doesn't use it: that one draws the head picked in Settings, straight from the CAD folder.

Format: `GPC1`, the length of the JSON that follows (uint32, little endian), the JSON `[{name, at, nv, ni}]`, then for each part `nv` x 3 int16 positions (0.01 mm; x heel to toe, y target, z up) and `ni` uint16 corner numbers. `at` counts from the end of the JSON.

It shows how the head looks, so it doesn't have to follow small CAD changes such as pocket fits. Pack it again when a new head replaces v2.2 B.
