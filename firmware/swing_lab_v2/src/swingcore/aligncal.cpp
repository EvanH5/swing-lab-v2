#include "aligncal.h"
#include <string.h>

namespace sc {

// ---------------------------------------------------------------- the roll
void RollAxis::reset() {
  for (int i = 0; i < 3; i++) for (int j = 0; j < 3; j++) m_[i][j] = 0;
  turned_ = 0;
  used_ = 0;
}

void RollAxis::add(Vec3 w, real dt_s) {
  real r = norm(w);
  if (r < ROLL_MIN_DPS) return;
  const real v[3] = {w.x, w.y, w.z};
  for (int i = 0; i < 3; i++) for (int j = i; j < 3; j++) m_[i][j] += (double)(v[i] * v[j]);
  turned_ += (double)(r * dt_s);
  used_++;
}

static Vec3 times(const double m[3][3], Vec3 s) {         // m: upper triangle of a symmetric matrix
  return v3((real)(m[0][0] * s.x + m[0][1] * s.y + m[0][2] * s.z), (real)(m[0][1] * s.x + m[1][1] * s.y + m[1][2] * s.z),
            (real)(m[0][2] * s.x + m[1][2] * s.y + m[2][2] * s.z));
}

Vec3 RollAxis::axis() const {
  int b = 0;                             // start from the axis that turned most: never square to the answer
  for (int i = 1; i < 3; i++) if (m_[i][i] > m_[b][b]) b = i;
  Vec3 s = v3(b == 0, b == 1, b == 2);
  for (int it = 0; it < 60; it++) s = unit(times(m_, s));
  return s;
}

real RollAxis::spreadDeg() const {
  double tr = m_[0][0] + m_[1][1] + m_[2][2];
  if (!(tr > 0)) return 0;
  Vec3 s = axis();
  double off = 1 - (double)dot(s, times(m_, s)) / tr;     // share of |w|^2 square to the axis
  return (real)asin(sqrt(off > 0 ? off : 0)) * DEG;
}

// ---------------------------------------------------------------- putting it together
const char *alignFailText(AlignFail f) {
  switch (f) {
    case ALIGN_OK: return "ok";
    case ALIGN_NOT_FACE_DOWN: return "the face wasn't flat down (or the sensor card is in the wrong way round)";
    case ALIGN_TABLE: return "the two face-down positions are too far apart - lay the face flat both times, on a level table";
    case ALIGN_ROLL_SHORT: return "not enough roll - turn the club at least a quarter turn each way, twice";
    case ALIGN_ROLL_LOOSE: return "the club moved about while rolling - keep the shaft in one place and only turn it";
    case ALIGN_ROLLS_DIFFER: return "the two rolls don't agree - keep the shaft in one place and only turn it";
    case ALIGN_SHAFT_SIDE: return "the shaft didn't run down past the table's edge while the face was down";
  }
  return "?";
}

real tableSlopeDeg(Vec3 up1, Vec3 up2) { return angleDeg(up1, up2) / 2; }

bool isFaceDown(Vec3 up, const HeadPose &head) {
  return dot(unit(up), head.face) < (real)-0.8;            // as alignFromCal: a card in back to front gives +1
}

AlignResult alignFromParts(Vec3 up1, Vec3 up2, const RollAxis &r1, const RollAxis &r2, const HeadPose &head) {
  AlignResult R;
  if (!isFaceDown(up1, head) || !isFaceDown(up2, head)) return R;
  R.table_deg = tableSlopeDeg(up1, up2);
  if (R.table_deg > TABLE_MAX_DEG) { R.fail = ALIGN_TABLE; return R; }
  if (r1.turnedDeg() < ROLL_MIN_DEG || r2.turnedDeg() < ROLL_MIN_DEG) { R.fail = ALIGN_ROLL_SHORT; return R; }
  real sp1 = r1.spreadDeg(), sp2 = r2.spreadDeg();
  R.axes.roll_spread_deg = sp1 > sp2 ? sp1 : sp2;
  if (R.axes.roll_spread_deg > ROLL_SPREAD_MAX_DEG) { R.fail = ALIGN_ROLL_LOOSE; return R; }
  Vec3 a = r1.axis(), b = r2.axis();
  if (dot(a, b) < 0) b = b * (real)-1;
  R.rolls_deg = angleDeg(a, b);
  if (R.rolls_deg > ROLL_AGREE_DEG) { R.fail = ALIGN_ROLLS_DIFFER; return R; }
  Vec3 up = unit(unit(up1) + unit(up2)), shaft = unit(a + b);
  real drop = -dot(shaft, up);                              // sin of the shaft's slope: 0.46 in v2.2
  if (drop < 0) { shaft = shaft * (real)-1; drop = -drop; }
  if (drop < (real)0.2) { R.fail = ALIGN_SHAFT_SIDE; return R; }
  R.axes.shaft = shaft;
  R.axes.face = up * (real)-1;
  R.axes.toe = unit(cross(R.axes.face, R.axes.shaft));
  R.axes.source = ALIGN_CAL;
  R.axes.head = head.name;
  R.axes.cad_deg = cadAngleDeg(R.axes, head);
  R.axes.ok = true;
  R.shape_deg = angleDeg(R.axes.shaft, R.axes.face) - angleDeg(head.shaft, head.face);
  R.fail = ALIGN_OK;
  return R;
}

// ---------------------------------------------------------------- storage
static void putf(uint8_t *p, float f) { memcpy(p, &f, 4); }   // both ends little-endian IEEE
static float getf(const uint8_t *p) { float f; memcpy(&f, p, 4); return f; }
static bool in(float v, float lo, float hi) { return v >= lo && v <= hi; }
// NaN and infinity by their bits: the board's compiler flags (-Ofast) may drop float checks for them
static bool finite32(const uint8_t *p) { uint32_t u; memcpy(&u, p, 4); return (u & 0x7F800000u) != 0x7F800000u; }

StoredAlign storedAlign(const AlignResult &r, uint32_t boot, uint32_t unix_time) {
  StoredAlign a;
  const Vec3 s = r.axes.shaft, f = r.axes.face;
  a.shaft[0] = (float)s.x; a.shaft[1] = (float)s.y; a.shaft[2] = (float)s.z;
  a.face[0] = (float)f.x; a.face[1] = (float)f.y; a.face[2] = (float)f.z;
  a.roll_spread_deg = (float)r.axes.roll_spread_deg;
  a.table_deg = (float)r.table_deg;
  a.rolls_deg = (float)r.rolls_deg;
  a.shape_deg = (float)r.shape_deg;
  a.boot = boot;
  a.unix_time = unix_time;
  strncpy(a.head, r.axes.head, sizeof(a.head) - 1);
  return a;
}

void encodeAlign(const StoredAlign &a, uint8_t *o) {
  memset(o, 0, ALIGN_BYTES);
  o[0] = (uint8_t)ALIGN_VERSION;
  o[2] = (uint8_t)ALIGN_BYTES;
  for (int i = 0; i < 3; i++) { putf(o + 4 + 4 * i, a.shaft[i]); putf(o + 16 + 4 * i, a.face[i]); }
  putf(o + 28, a.roll_spread_deg);
  putf(o + 32, a.table_deg);
  putf(o + 36, a.rolls_deg);
  putf(o + 40, a.shape_deg);
  memcpy(o + 44, &a.boot, 4);
  memcpy(o + 48, &a.unix_time, 4);
  memcpy(o + 52, a.head, sizeof(a.head) - 1);
}

bool decodeAlign(const uint8_t *p, StoredAlign &a) {
  if ((p[0] | (p[1] << 8)) != ALIGN_VERSION || (p[2] | (p[3] << 8)) != ALIGN_BYTES) return false;
  for (int i = 4; i < 44; i += 4) if (!finite32(p + i)) return false;
  StoredAlign t;
  for (int i = 0; i < 3; i++) { t.shaft[i] = getf(p + 4 + 4 * i); t.face[i] = getf(p + 16 + 4 * i); }
  t.roll_spread_deg = getf(p + 28);
  t.table_deg = getf(p + 32);
  t.rolls_deg = getf(p + 36);
  t.shape_deg = getf(p + 40);
  memcpy(&t.boot, p + 44, 4);
  memcpy(&t.unix_time, p + 48, 4);
  memcpy(t.head, p + 52, sizeof(t.head));
  if (t.head[0] == 0 || t.head[sizeof(t.head) - 1] != 0) return false;
  Vec3 s = v3(t.shaft[0], t.shaft[1], t.shaft[2]), f = v3(t.face[0], t.face[1], t.face[2]);
  if (!in((float)norm(s), 0.999f, 1.001f) || !in((float)norm(f), 0.999f, 1.001f) || !in((float)dot(s, f), 0.19f, 0.98f)) return false;
  a = t;
  return true;
}

ClubAxes clubAxes(const HeadPose *head, const StoredAlign *cal) {
  if (!head || !cal || strcmp(cal->head, head->name) != 0) return axesFromCad(head);
  ClubAxes ax;
  ax.shaft = unit(v3(cal->shaft[0], cal->shaft[1], cal->shaft[2]));
  ax.face = unit(v3(cal->face[0], cal->face[1], cal->face[2]));
  ax.toe = unit(cross(ax.face, ax.shaft));
  ax.roll_spread_deg = cal->roll_spread_deg;
  ax.source = ALIGN_CAL;
  ax.head = head->name;
  ax.cad_deg = cadAngleDeg(ax, *head);
  ax.ok = true;
  return ax;
}

}  // namespace sc
