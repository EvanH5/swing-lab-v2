// Alignment calibration on the board (swingcore/aligncal): the guided steps on a made-up club with a
// known mount. Prints one "PASS ..." / "FAIL ..." line per check.
#include <cmath>
#include <cstdio>
#include <cstring>
#include <random>
#include <vector>
#include "../src/swingcore/accelcal.h"
#include "../src/swingcore/aligncal.h"
#include "../src/swingcore/store.h"

using namespace sc;
static int fails = 0;
static void check(const char *what, bool ok) { printf("%s %s\n", ok ? "PASS" : "FAIL", what); fails += !ok; }
static std::mt19937 rng(7);
static real noise(real sd) { return std::normal_distribution<real>(0, sd)(rng); }
static Vec3 turn(Vec3 v, Vec3 axis, real deg) { return qRotate(qFromRotVec(unit(axis) * (deg / DEG)), v); }

const HeadPose &HEAD = HEADS[0];

struct Club {                              // how the real club differs from the CAD
  real tx = 0, ty = 0, tz = 0;             // card tilt about the sensor axes, deg
  real hosel = 0;                          // shaft glued off by this, about the sensor's Y, deg
  Vec3 mount(Vec3 v) const { return turn(turn(turn(v, v3(1, 0, 0), tx), v3(0, 1, 0), ty), v3(0, 0, 1), tz); }
  Vec3 shaft() const { return mount(turn(HEAD.shaft, v3(0, 1, 0), hosel)); }
  Vec3 face() const { return mount(HEAD.face); }
};
// up while the face lies on a table with this slope; half round = the slope the other way in club axes
static Vec3 lying(const Club &c, real slope, bool turned) {
  Vec3 s = c.shaft(), f = c.face(), along = unit(s - f * dot(s, f)), across = cross(f, along);
  Vec3 u = turn(f * (real)-1, unit(along + across * (real)0.5), turned ? -slope : slope);
  return u + v3(noise((real)2e-4), noise((real)2e-4), noise((real)2e-4));
}
// 10 s back and forth, peak 120 dps, with the hands moving the shaft about (wobble, dps), 0.1 dps noise
static RollAxis rolling(Vec3 axis, real wobble, real peak = 120, real secs = 10) {
  RollAxis r;
  Vec3 a = unit(cross(axis, v3(1, 0, 0))), b = cross(axis, a);
  for (int k = 0; k < (int)(secs * 1920); k++) {
    real t = k / (real)1920;
    Vec3 w = axis * (peak * std::sin((real)2.1 * t)) + a * (wobble * std::sin((real)7.3 * t + 1)) + b * (wobble * std::cos((real)5.1 * t));
    r.add(w + v3(noise((real)0.1), noise((real)0.1), noise((real)0.1)), 1 / (real)1920);
  }
  return r;
}
static AlignResult run(const Club &c, real slope = 0, real wobble = 0) {
  return alignFromParts(lying(c, slope, false), lying(c, slope, true), rolling(c.shaft(), wobble), rolling(c.shaft(), wobble), HEAD);
}
static real off(const ClubAxes &ax, const Club &c) { return std::max(angleDeg(ax.shaft, c.shaft()), angleDeg(ax.face, c.face())); }

struct RamFlash : Flash {
  std::vector<uint8_t> m = std::vector<uint8_t>(2u << 20, 0xFF);
  uint32_t size() override { return (uint32_t)m.size(); }
  bool read(uint32_t a, uint8_t *p, uint32_t n) override { memcpy(p, &m[a], n); return true; }
  bool program(uint32_t a, const uint8_t *p, uint32_t n) override { for (uint32_t i = 0; i < n; i++) m[a + i] &= p[i]; return true; }
  bool eraseSector(uint32_t a) override { memset(&m[a], 0xFF, SECTOR); return true; }
};

int main() {
  char line[300];
  real worst = 0, shape = 0;
  bool ok = true;
  const Club clubs[] = {{}, {2, 0, 0, 0}, {0, 2, 0, 0}, {0, 0, 2, 0}, {-1.5, 2, -1, 0}, {-4, 1, 2, 0}};
  for (const Club &c : clubs) {
    AlignResult r = run(c, 1, 15);
    ok &= r.fail == ALIGN_OK && r.axes.source == ALIGN_CAL && std::fabs(r.axes.cad_deg - cadAngleDeg(r.axes, HEAD)) < 1e-3 &&
          std::fabs(r.table_deg - 1) < 0.05;
    worst = std::max(worst, off(r.axes, c));
    shape = std::max(shape, std::fabs(r.shape_deg));
  }
  snprintf(line, sizeof line, "cards up to 4 deg off, a table 1 deg off level, 15 dps of hand wobble: shaft and face within %.2f deg (<= 0.3)", (double)worst);
  check(line, ok && worst <= (real)0.3);
  snprintf(line, sizeof line, "a tilted card doesn't change the shaft-to-face angle (%.2f deg from the CAD, <= 0.4)", (double)shape);
  check(line, shape <= (real)0.4);
  Club h; h.hosel = 3;
  AlignResult r = run(h);
  snprintf(line, sizeof line, "a hosel glued 3 deg off: found (within %.2f deg), shaft-to-face angle %.1f deg off, past the warning", (double)off(r.axes, h), (double)r.shape_deg);
  check(line, r.fail == ALIGN_OK && off(r.axes, h) < (real)0.1 && std::fabs(r.shape_deg) > HEAD_SHAPE_WARN_DEG);
  Club w; w.tz = 180;
  r = run(w);
  snprintf(line, sizeof line, "card upside down in its recess: gravity gives the grip end, %.0f deg from the CAD is flagged", (double)r.axes.cad_deg);
  check(line, r.fail == ALIGN_OK && off(r.axes, w) < (real)0.1 && r.axes.cadFar());

  // what must be refused
  Club c, flip; flip.ty = 180;
  Vec3 up = lying(c, 0, false), s = c.shaft();
  RollAxis good = rolling(s, 0);
  check("card in back to front: refused", run(flip).fail == ALIGN_NOT_FACE_DOWN);
  check("not face down (soled at address, either position): refused",
        alignFromParts(v3((real)-0.857, 0, (real)-0.515), up, good, good, HEAD).fail == ALIGN_NOT_FACE_DOWN &&
        alignFromParts(up, v3((real)-0.857, 0, (real)-0.515), good, good, HEAD).fail == ALIGN_NOT_FACE_DOWN);
  check("the two face-down positions 8 deg apart: refused", run(c, 4).fail == ALIGN_TABLE);
  check("a roll of under 180 deg in all, or none: refused",
        alignFromParts(up, up, rolling(s, 0, 120, 1), good, HEAD).fail == ALIGN_ROLL_SHORT &&
        alignFromParts(up, up, good, RollAxis(), HEAD).fail == ALIGN_ROLL_SHORT);
  check("the club waved about (90 dps across the shaft): refused", alignFromParts(up, up, rolling(s, 90), good, HEAD).fail == ALIGN_ROLL_LOOSE);
  check("two rolls 2 deg apart: refused", alignFromParts(up, up, good, rolling(turn(s, v3(1, 0, 0), 2), 0), HEAD).fail == ALIGN_ROLLS_DIFFER);
  Vec3 flat = unit(v3(1, 1, 0));
  check("turned about an axis level with the table (not the shaft): refused", alignFromParts(up, up, rolling(flat, 0), rolling(flat, 0), HEAD).fail == ALIGN_SHAFT_SIDE);

  // the half turn between the two face-down positions, followed by the gyro (lifted, turned, laid down again)
  auto turned = [&](real deg) {
    TurnTracker t;
    Vec3 down = HEAD.face, lift = v3(0, 1, 0);
    for (int k = 0; k < 3 * 5760; k++) {
      Vec3 w = k < 5760 ? lift * (real)30 : k < 2 * 5760 ? turn(down, lift, -90) * (deg / 3) : lift * (real)-30;
      t.add(w + v3(noise((real)0.1), noise((real)0.1), noise((real)0.1)), 1 / (real)1920);
    }
    return t.turnedDeg();
  };
  real t180 = turned(180), t90 = turned(90), t0 = turned(0);
  snprintf(line, sizeof line, "lifted, turned and laid down again: 180, 90 and 0 deg read as %.1f, %.1f, %.1f; only the half turn passes", (double)t180, (double)t90, (double)t0);
  check(line, t180 > 178 && std::fabs(t90 - 90) < 2 && t0 < 2 && t180 >= HALF_TURN_MIN_DEG && t90 < HALF_TURN_MIN_DEG);
  AlignResult same = alignFromParts(lying(c, (real)1.5, false), lying(c, (real)1.5, false), good, good, HEAD);
  check("why it matters: without the half turn a 1.5 deg slope goes into the face unseen", same.fail == ALIGN_OK && same.table_deg < (real)0.1 && off(same.axes, c) > (real)1.4);

  // storage: next to the accel calibration, through a restart
  Club k; k.tx = 1; k.ty = -2;
  r = run(k);
  RamFlash fl;
  SwingStore st;
  st.begin(&fl);
  StoredCal cal, cal2;
  cal.positions = 6; cal.xl_offset_g[1] = 0.004f;
  encodeCal(cal, st.meta().cal);
  st.saveMeta();
  StoredAlign a;
  SwingStore st2;
  st2.begin(&fl);
  check("a board that only has an accel calibration: no alignment stored, the CAD stands in",
        !decodeAlign(st2.meta().cal + ALIGN_OFF, a) && clubAxes(&HEAD, nullptr).source == ALIGN_CAD);
  encodeAlign(storedAlign(r, 9, 1797000000u), st2.meta().cal + ALIGN_OFF);
  st2.saveMeta();
  SwingStore st3;
  st3.begin(&fl);
  bool got = decodeAlign(st3.meta().cal + ALIGN_OFF, a) && decodeCal(st3.meta().cal, sizeof(st3.meta().cal), cal2);
  ClubAxes ax = clubAxes(&HEAD, &a);
  check("saved, restarted, read back: the same directions, the accel calibration untouched",
        got && a.boot == 9 && a.unix_time == 1797000000u && cal2.xl_offset_g[1] == 0.004f && ax.source == ALIGN_CAL && ax.ok &&
        angleDeg(ax.shaft, r.axes.shaft) < (real)0.05 && angleDeg(ax.face, r.axes.face) < (real)0.05 && std::fabs(ax.cad_deg - r.axes.cad_deg) < (real)0.05);
  encodeCal(cal, st3.meta().cal);
  check("a new accel calibration leaves the alignment alone", decodeAlign(st3.meta().cal + ALIGN_OFF, a));
  HeadPose other = HEAD; other.name = "v9";
  check("made in another head: not used (that head's CAD); no head set (the bench): none",
        clubAxes(&other, &a).source == ALIGN_CAD && !clubAxes(nullptr, &a).ok);
  uint8_t b[ALIGN_BYTES];
  bool bad = true;
  struct { int at; float v; } fs[] = {{4, 2.0f}, {20, 0.5f}, {28, NAN}, {16, INFINITY}, {24, 1.0f}};
  for (auto &x : fs) { encodeAlign(a, b); memcpy(b + x.at, &x.v, 4); StoredAlign t; bad &= !decodeAlign(b, t); }
  int bytes[] = {0, 2, 52};
  for (int x : bytes) { encodeAlign(a, b); b[x] = x == 52 ? 0 : 9; StoredAlign t; bad &= !decodeAlign(b, t); }
  memset(b, 0xFF, sizeof b); { StoredAlign t; bad &= !decodeAlign(b, t); }
  check("damaged, erased or newer data: not used", bad);
  return fails ? 1 : 0;
}
