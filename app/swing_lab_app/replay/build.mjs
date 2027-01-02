// Packs Swing Lab's own 3D replay (web/static/replay, unchanged) with replay/page.js into assets/replay/, so that the app can
// show it with no Mac and no internet. Run it after a change to any of those files (test/replay_test.dart fails until then):
//     node app/swing_lab_app/replay/build.mjs          (needs Node; the first time npx fetches esbuild)
// The pictures and fonts go in as text inside .js files: a page opened from the app's own files may not read others.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url)), APP = dirname(HERE), REPO = join(APP, "..", ".."), OUT = join(APP, "assets", "replay");
const from = new Set(), made = [];
const read = (path) => { from.add(relative(REPO, path)); return readFileSync(path); };
const write = (name, text) => { writeFileSync(join(OUT, name), text); made.push(name); };
const files = (list) => `Object.assign(window.FILES ??= {}, ${JSON.stringify(Object.fromEntries(list.map(([url, type, path]) => [url, `data:${type};base64,${read(path).toString("base64")}`])))});\n`;
const scenery = (f) => join(REPO, "web", "static", "scenery", f), font = (f) => join(APP, "assets", "fonts", f);

mkdirSync(OUT, { recursive: true });
const meta = join(OUT, "meta.tmp");
execFileSync("npx", ["--yes", "esbuild@0.28.2", join(HERE, "page.js"), "--bundle", "--minify", "--format=iife", "--target=safari16", "--legal-comments=eof", "--log-level=warning",
  `--metafile=${meta}`, `--outfile=${join(OUT, "replay.js")}`], { stdio: "inherit", cwd: REPO });
made.push("replay.js");
for (const path of Object.keys(JSON.parse(readFileSync(meta)).inputs)) read(join(REPO, path));
execFileSync("rm", [meta]);
write("index.html", read(join(HERE, "page.html")).toString().replace("/* page.css */", () => read(join(HERE, "page.css")).toString()));
write("both.js", files([["/scenery/turf.jpg", "image/jpeg", scenery("turf.jpg")], ["/head", "application/octet-stream", join(HERE, "head.mesh")]]) + `window.HEAD = ${JSON.stringify(JSON.parse(read(join(HERE, "head.json"))))};\n`);
write("light.js", files([["/scenery/day.jpg", "image/jpeg", scenery("day.jpg")], ["/scenery/day.rgbe", "application/octet-stream", scenery("day.rgbe")], ["font", "font/ttf", font("figtree.ttf")]]));
write("dark.js", files([["/scenery/night.jpg", "image/jpeg", scenery("night.jpg")], ["/scenery/night.rgbe", "application/octet-stream", scenery("night.rgbe")], ["font", "font/ttf", font("archivo.ttf")]]));

const sha = (path) => createHash("sha256").update(readFileSync(path)).digest("hex");
writeFileSync(join(HERE, "made_from.json"), JSON.stringify({ from: Object.fromEntries([...from].sort().map((f) => [f, sha(join(REPO, f))])), made: Object.fromEntries(made.sort().map((f) => [f, sha(join(OUT, f))])) }, null, 1) + "\n");
console.log(made.map((f) => `${f} ${Math.round(readFileSync(join(OUT, f)).length / 1024)} KB`).join(", "));
