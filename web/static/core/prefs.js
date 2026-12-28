// Per-device view preferences (this browser only): theme override, 3D / Simple replay.
// Goals and everything shared between devices live on the Mac (/api/settings).
const lsGet = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
const lsSet = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (_) { /* private window */ } };

const THEME_KEY = "swinglab_theme";
const deviceDark = matchMedia("(prefers-color-scheme: dark)");
/** "device" (follow prefers-color-scheme), "light" or "dark". */
function getTheme() { const t = lsGet(THEME_KEY); return t === "light" || t === "dark" ? t : "device"; }
function setTheme(t) {
  lsSet(THEME_KEY, t === "light" || t === "dark" ? t : null);
  applyTheme();
}
/** Puts the look in use on <html data-theme>, always "light" or "dark" (index.html does the same before the first
 *  paint). When it changes, window gets a "themechange" event: canvases and 3D views redraw on it. */
function applyTheme() {
  const t = getTheme(), look = t === "device" ? (deviceDark.matches ? "dark" : "light") : t;
  const root = document.documentElement, was = root.dataset.theme;
  root.dataset.theme = look;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = look === "dark" ? "#07140f" : "#0f3a28";
  const btn = document.querySelector("[data-look-switch]");
  if (btn) {
    btn.setAttribute("aria-checked", look === "dark");
    btn.title = look === "dark" ? "Switch to the light look" : "Switch to the dark look";
  }
  if (was !== look) window.dispatchEvent(new CustomEvent("themechange", { detail: look }));
}
/** The switch in the top bar: the other look, remembered on this device. */
const flipTheme = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
deviceDark.addEventListener?.("change", applyTheme);

/** Show bench and synthetic swings in the Swings list and Compare (off by default; never in goals or progress). */
const TESTS_KEY = "swinglab_show_tests";
const showTests = () => lsGet(TESTS_KEY) === "1";
const setShowTests = (on) => lsSet(TESTS_KEY, on ? "1" : null);

/** Changes the look with the new one opening from where the pointer pressed; at once for a key press, or where that
 *  isn't supported or motion is unwanted. */
function withReveal(e, change) {
  if (!e.detail || !document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return change();
  const root = document.documentElement, x = e.clientX, y = e.clientY;
  root.style.setProperty("--rx", x + "px"); root.style.setProperty("--ry", y + "px");
  root.style.setProperty("--rr", Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y)) + "px");
  root.classList.add("revealing");
  document.startViewTransition(change).finished.finally(() => root.classList.remove("revealing"));
}

export { applyTheme, flipTheme, getTheme, lsGet, lsSet, setShowTests, setTheme, showTests, withReveal };
