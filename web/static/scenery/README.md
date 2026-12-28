# Surroundings of the 3D views

Used by `replay/range.js`. The mats, balls, greens, signs, net and floodlights of the replay's driving range are not photographs: `replay/drivingrange.js` models them. Everything here is free to use and works offline.

| File | What it is | From |
|---|---|---|
| `day.jpg`, `day.rgbe` | a mown field in daylight | Poly Haven, "Rooitou Park" HDRI (CC0), from the npm package `@pmndrs/assets` |
| `night.jpg`, `night.rgbe` | a golf course at night | Poly Haven, "Moonless Golf" HDRI (CC0), from the npm package `aframe-enviropacks` |
| `turf.jpg` | 1 m of mown grass, seamless | rendered for this project from modelled blades |
| `club-day.jpg`, `club-night.jpg` | the club on Today, shown until the 3D one is ready (or instead of it) | screenshots of `replay/clubhero.js` |

- The `.jpg` panoramas are equirectangular (3072 x 1536) and already look the way the screen should show them. They are shown out of focus, because the originals are small.
- The `.rgbe` files are the same places as light: 256 x 128 pixels of 4 bytes (Radiance RGBE, top row first, no header). The sun and lamps are capped, and `range.js` adds soft lamps of its own.
