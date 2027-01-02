#include "v2swing.h"
#include "accelcal.h"
#include "aligncal.h"
#include "detector.h"
#include "health.h"

namespace sc {

static const real G0 = (real)9.80665;
static const real RAD = (real)0.017453292519943295;

static Vec3 rowW(const V2Row &r, const V2Scales &s) {
  return v3(r.g[0] * s.gyro_dps_per_lsb, r.g[1] * s.gyro_dps_per_lsb, r.g[2] * s.gyro_dps_per_lsb);
}
Vec3 lowG(const V2Row &r, const V2Scales &s) {
  return v3((r.a[0] * s.xl_g_per_lsb - s.xl_offset_g[0]) / s.xl_scale[0],
            (r.a[1] * s.xl_g_per_lsb - s.xl_offset_g[1]) / s.xl_scale[1],
            (r.a[2] * s.xl_g_per_lsb - s.xl_offset_g[2]) / s.xl_scale[2]);
}

static Vec3 rowA(const V2Row &r, const V2Scales &s) { return lowG(r, s); }

void applyCal(const StoredCal &c, V2Scales &s) {
  for (int i = 0; i < 3; i++) {
    s.xl_offset_g[i] = (real)c.xl_offset_g[i];
    s.xl_scale[i] = (real)c.xl_scale[i];
  }
}
static const real HG_NOISE_G = (real)0.1;        // sample noise and small timing differences between the two
static const real HG_SCALE_SD = (real)0.02;      // how far off the high-g scale usually is (assumed)
static const real HG_SCALE_MAX = (real)0.10;     // a bigger correction isn't a scale error: leave high-g as it is
static const real SOFT_HIT_STEP_G = (real)1.5, SOFT_HIT_MAX_MS = 8;   // see peak_dps: palm taps built up over 2 to 7 ms
static const real HG_SCALE_OFF_MAX_G = (real)0.5;
static const int32_t HG_SCALE_MIN_ROWS = 40;     // ~20 ms
static Vec3 rowH(const V2Row &r, const V2Scales &s) {
  return v3(r.h[0] * s.hg_g_per_lsb, r.h[1] * s.hg_g_per_lsb, r.h[2] * s.hg_g_per_lsb);
}

// ------------------------------------------------------------------ alignment
real cadAngleDeg(const ClubAxes &ax, const HeadPose &head) {
  real s = angleDeg(ax.shaft, head.shaft), f = angleDeg(ax.face, head.face);
  return s > f ? s : f;
}

ClubAxes axesFromCad(const HeadPose *head) {
  ClubAxes ax;
  if (!head) return ax;
  ax.shaft = unit(head->shaft);
  ax.face = unit(head->face);
  ax.toe = unit(cross(ax.face, ax.shaft));
  ax.head = head->name;
  ax.source = ALIGN_CAD;
  ax.ok = true;
  return ax;
}

ClubAxes alignFromCal(const V2Row *rows, uint32_t n, const V2Scales &sc, const HeadPose *head) {
  ClubAxes ax;
  // roughly where the face points in sensor axes: tells the face-down stretch (up = -face) from
  // the address one (up is sin(loft) along the face)
  const Vec3 face0 = head ? head->face : v3(0, 0, 1);
  if (head) ax.head = head->name;      // also when it fails: the report then warns
  // with the head known, face down must read nearly straight down the face. A card mounted chip to
  // face would otherwise pass its address (-0.52 in v2.2) off as face down.
  const real down_max = head ? (real)-0.8 : (real)-0.5;
  uint32_t W = (uint32_t)(sc.odr_hz / 2), step = (uint32_t)(sc.odr_hz / 10);
  if (n < 2 * W) return ax;
  // still windows: gyro wobble < 3 dps on every axis and |a| within 5 % of 1 g
  int32_t down = -1, addr = -1;
  real down_f = 2, addr_f = -2;
  Vec3 down_a = v3(0, 0, 0), addr_a = v3(0, 0, 0), bias = v3(0, 0, 0);
  for (uint32_t s = 0; s + W <= n; s += step) {
    Vec3 mn = v3(1e9, 1e9, 1e9), mx = v3(-1e9, -1e9, -1e9), sa = v3(0, 0, 0), sg = v3(0, 0, 0);
    for (uint32_t k = s; k < s + W; k++) {
      Vec3 w = rowW(rows[k], sc);
      if (w.x < mn.x) mn.x = w.x; if (w.y < mn.y) mn.y = w.y; if (w.z < mn.z) mn.z = w.z;
      if (w.x > mx.x) mx.x = w.x; if (w.y > mx.y) mx.y = w.y; if (w.z > mx.z) mx.z = w.z;
      sa = sa + rowA(rows[k], sc);
      sg = sg + w;
    }
    Vec3 a = sa * ((real)1 / W);
    real wob = mx.x - mn.x;
    if (mx.y - mn.y > wob) wob = mx.y - mn.y;
    if (mx.z - mn.z > wob) wob = mx.z - mn.z;
    real g = norm(a);
    if (wob > 3 || g < (real)0.95 || g > (real)1.05) continue;
    Vec3 u = unit(a);
    real uf = dot(u, face0);
    if (uf < down_f) { down_f = uf; down = (int32_t)s; down_a = u; bias = sg * ((real)1 / W); }
    if (uf > addr_f) { addr_f = uf; addr = (int32_t)s; addr_a = u; }
  }
  if (down < 0 || down_f > down_max) return ax;          // no face-down still stretch
  ax.face = down_a * (real)-1;                              // face down: the face normal points down

  // roll axis: principal axis of the (bias-removed) rotation rate while |w| > 30 dps
  RollAxis roll;
  for (uint32_t k = 0; k < n; k++) roll.add(rowW(rows[k], sc) - bias, 1 / sc.odr_hz);
  if (roll.used() < (uint32_t)(sc.odr_hz / 2)) return ax;   // need at least 0.5 s of roll
  Vec3 s = roll.axis();
  // the shaft points up toward the grip at address (gravity decides, not the CAD: a card put in the
  // wrong way round must show up in cad_deg, not be hidden by it)
  Vec3 ref = (addr >= 0 && addr_f > (real)0.3) ? addr_a : head ? head->shaft : v3(0, 1, 0);
  if (dot(s, ref) < 0) s = s * (real)-1;
  // how well the roll stayed on one axis
  real sum = 0;
  uint32_t m = 0;
  for (uint32_t k = 0; k < n; k++) {
    Vec3 w = rowW(rows[k], sc) - bias;
    if (norm(w) < ROLL_MIN_DPS) continue;
    real d = angleDeg(w, s);
    if (d > 90) d = 180 - d;
    sum += d;
    m++;
  }
  ax.shaft = s;
  ax.toe = unit(cross(ax.face, ax.shaft));
  ax.roll_spread_deg = m ? sum / m : 0;
  ax.source = ALIGN_CAL;
  if (head) ax.cad_deg = cadAngleDeg(ax, *head);
  ax.ok = true;
  return ax;
}

// ------------------------------------------------------------------ address
static Vec3 squareDir(Vec3 up, Vec3 shaft, Vec3 face) {
  Vec3 sh = shaft - up * dot(shaft, up);         // shaft, level part
  Vec3 t = unit(cross(up, sh));
  Vec3 fh = face - up * dot(face, up);
  if (dot(t, fh) < 0) t = t * (real)-1;
  return t;
}

static real signedAngleAbout(Vec3 axis, Vec3 from, Vec3 to) {
  return (real)atan2(dot(axis, cross(from, to)), dot(from, to)) * DEG;
}

AddressAngles addressAngles(Vec3 up, const ClubAxes &ax) {
  AddressAngles r;
  up = unit(up);
  r.loft_deg = (real)asin(dot(ax.face, up)) * DEG;
  r.lie_deg = (real)asin(dot(ax.shaft, up)) * DEG;
  // face vs the direction square to the shaft: the shaft's level part is taken as
  // square to the target line (no heading without a magnetometer)
  Vec3 sh = ax.shaft - up * dot(ax.shaft, up);
  Vec3 t = unit(cross(up, sh));
  Vec3 fh = ax.face - up * dot(ax.face, up);
  if (dot(t, fh) < 0) t = t * (real)-1;
  // + = closed for a right-hander: the face turns toward the golfer's side, which is
  // the side the shaft's level part points to
  real a = signedAngleAbout(up, t, fh);
  if (dot(cross(t, sh), up) < 0) a = -a;
  r.face_deg = a;
  return r;
}

// ------------------------------------------------------------------ swing
// Gyro (dps, bias removed) and times (us from the first row), read from the rows on
// demand instead of copied (the board has no RAM for a copy).
namespace {
class SwingGyro : public GyroSamples {
 public:
  SwingGyro(const RowReader &r, real lsb, Vec3 bias, uint32_t t0) : r_(r), lsb_(lsb), b_(bias), t0_(t0) {}
  uint32_t tUs(uint32_t i) const override { return r_.row(i).t_us - t0_; }
  Vec3 w(uint32_t i) const override { return of(r_.row(i)); }
  Vec3 of(const V2Row &x) const { return v3(x.g[0] * lsb_ - b_.x, x.g[1] * lsb_ - b_.y, x.g[2] * lsb_ - b_.z); }
 private:
  const RowReader &r_;
  real lsb_;
  Vec3 b_;
  uint32_t t0_;
};
}  // namespace

// How far the shaft has turned away from its direction at from_ms by row `to`, degrees.
static real shaftTurn(const SwingGyro &G, Vec3 shaft, uint32_t from_ms, uint32_t to) {
  Quat q = qIdentity();
  uint32_t k = to;
  while (k > 0 && G.tUs(k) > from_ms * 1000) k--;
  uint32_t tp = G.tUs(k);
  Vec3 wp = G.w(k);
  for (k++; k < to; k++) {
    uint32_t t = G.tUs(k);
    Vec3 w = G.w(k);
    q = qIntegrate(q, (w + wp) * (real)0.5, ((real)t - (real)tp) * (real)1e-6);
    tp = t;
    wp = w;
  }
  return angleDeg(shaft, qRotate(q, shaft));
}

// The sample of the downswing (up to `to`) where the shaft leans lean_deg further toward the target than at the takeaway (0 =
// back at its address direction); -1 = it doesn't get there, or passes more than SHAFT_BACK_MAX_DEG away from the address direction.
// up: at address, sensor axes.
static int32_t shaftBack(const SwingGyro &G, const ClubAxes &ax, Vec3 up, real lean_deg, const Phases &P, int32_t to) {
  const Vec3 tgt = squareDir(up, ax.shaft, ax.face);
  const real want = (real)asin(dot(ax.shaft, tgt)) + lean_deg * RAD, far = (real)cos(SHAFT_BACK_MAX_DEG * RAD);
  Quat q = qIdentity();
  uint32_t tp = G.tUs((uint32_t)P.takeaway);
  Vec3 wp = G.w((uint32_t)P.takeaway);
  real before = -1;                                      // how far it still has to go, radians
  for (int32_t k = P.takeaway + 1; k <= to; k++) {
    uint32_t t = G.tUs((uint32_t)k);
    Vec3 w = G.w((uint32_t)k);
    q = qIntegrate(q, (w + wp) * (real)0.5, ((real)t - (real)tp) * (real)1e-6);
    tp = t;
    wp = w;
    if (k <= P.top_valley) continue;
    Vec3 s = qRotate(q, ax.shaft);
    real c = dot(s, tgt);
    real left = (real)asin(c > 1 ? 1 : c < -1 ? -1 : c) - want;
    if (left <= 0 && before > 0 && dot(s, ax.shaft) > far) return before < -left ? k - 1 : k;
    before = left;
  }
  return -1;
}

const char *gapPhase(const V2Result &R, uint8_t i) {
  // an event the gap covers names it (same windows as the uncertainty flags), else where its middle is
  real g0 = R.gaps[i].at_ms, g1 = g0 + R.gaps[i].len_ms;
  auto near = [&](real t, real before, real after) { return t >= 0 && g0 <= t + after && g1 >= t - before; };
  if (near(R.impact_ms, 15, 5)) return "impact";
  if (near(R.top_ms, 40, 40)) return "top";
  if (near(R.takeaway_ms, 40, 40)) return "takeaway";
  real m = R.gaps[i].at_ms + R.gaps[i].len_ms / 2;
  if (R.takeaway_ms < 0 || m < R.takeaway_ms) return "address";
  if (m < R.top_ms - 40) return "backswing";
  if (m <= R.top_ms + 40) return "top";
  if (m < R.impact_ms - 15) return "downswing";
  if (m <= R.impact_ms + 5) return "impact";
  return "after impact";
}

V2Result analyzeV2(const RowReader &rows, const V2Scales &sc, const ClubAxes &ax,
                   const ClubSettings &set, real *rate) {
  V2Result R;
  const uint32_t n = rows.size();
  R.aligned = ax.ok;
  R.align_source = ax.ok ? ax.source : ALIGN_NONE;
  R.align_head = ax.head;
  R.align_cad_deg = ax.cad_deg;
  R.align_shaft = ax.shaft;
  R.align_face = ax.face;
  if (n < (uint32_t)sc.odr_hz) { R.why = "too few samples"; return R; }
  const real dt0 = 1 / sc.odr_hz;
  const uint32_t t0 = rows.row(0).t_us;

  // gyro bias from the stillest half second (as at arming)
  uint32_t W = (uint32_t)(sc.odr_hz / 2), step = (uint32_t)(sc.odr_hz / 20);
  real best = 1e9;
  Vec3 bias = v3(0, 0, 0);
  for (uint32_t s = 0; s + W < n; s += step) {
    Vec3 m = v3(0, 0, 0);
    for (uint32_t k = s; k < s + W; k++) m = m + rowW(rows.row(k), sc);
    m = m * ((real)1 / W);
    real spread = 0;
    for (uint32_t k = s; k < s + W; k++) {
      Vec3 v = rowW(rows.row(k), sc);
      real d0 = v.x - m.x, d1 = v.y - m.y, d2 = v.z - m.z;
      if (d0 < 0) d0 = -d0; if (d1 < 0) d1 = -d1; if (d2 < 0) d2 = -d2;
      if (d0 > spread) spread = d0; if (d1 > spread) spread = d1; if (d2 > spread) spread = d2;
    }
    if (spread < best) { best = spread; bias = m; }
  }
  R.gyro_bias_dps[0] = bias.x; R.gyro_bias_dps[1] = bias.y; R.gyro_bias_dps[2] = bias.z;
  const SwingGyro G(rows, sc.gyro_dps_per_lsb, bias, t0);

  // v1 detector + tempo on the 5 ms profile (time bins), as the board runs it. Static: the
  // board's loop task has a 4 KB stack and the detector's ring alone is 1 KB.
  static Detector det;
  DetectorConfig dc;
  dc.lsb_per_dps = 1 / sc.gyro_dps_per_lsb;
  dc.trigger_dps = sc.trigger_dps;
  dc.ema_alpha = 1 - (real)pow((real)0.5, (real)1000 / sc.odr_hz);   // same time constant as v1 at 1 kHz
  dc.bin_us = 5000;
  dc.post_peak_ms = 300;
  real bc[3] = {bias.x / sc.gyro_dps_per_lsb, bias.y / sc.gyro_dps_per_lsb, bias.z / sc.gyro_dps_per_lsb};
  det.begin(dc, bc);
  static uint16_t prof[RING_LEN];
  // The strike: the biggest jolt that a whole swing leads up to, with the shaft near its address direction. In the real hits
  // the first jolt was at least twice as big as anything from 3 ms after it on; a smaller one before it is a knock or the turf.
  uint32_t hit = 0, hit_off = 0;                             // the first sample of the strike (0 = none); its profile's start, ms
  real hit_g2 = 0;
  Tempo hit_tempo = {TEMPO_BUFFER_SHORT, 0, 0, 0};
  {
    V2Row p = rows.row(0);
    for (uint32_t k = 0; k < n; k++) {
      V2Row r = rows.row(k);
      if (det.swinging() && (r.t_us - t0) / 1000 - det.peakMs() <= STRIKE_PEAK_MS) {
        Vec3 d = rowH(r, sc) - rowH(p, sc);
        real lim = (real)(r.t_us - p.t_us) < (real)1.5e6 / sc.odr_hz ? STRIKE_STEP_G : STRIKE_JUMP_GAP_G, g2 = dot(d, d);
        if (g2 > lim * lim) {
          bool jolt = false;                                 // there and back: a push that stays is no strike
          for (uint32_t j = k; j < k + STRIKE_BACK_ROWS && j + 1 < n; j++) {
            Vec3 e = rowH(rows.row(j + 1), sc) - rowH(rows.row(j), sc);
            real e2 = dot(e, e);
            if (e2 > STRIKE_STEP_G * STRIKE_STEP_G && dot(e, d) < 0) jolt = true;
            if (e2 > g2) g2 = e2;
          }
          if (jolt && g2 > hit_g2 && (!hit || k >= hit + STRIKE_BACK_ROWS)) {
            det.copyProfile(prof);
            Tempo t = analyzeTempo(prof, det.size(), true);
            uint32_t o = (det.binsTotal() - det.size()) * BIN_MS;
            if (t.status == TEMPO_OK && (!ax.ok || shaftTurn(G, ax.shaft, o + BIN_MS * (uint32_t)t.start, k) < STRIKE_SHAFT_MAX_DEG)) {
              hit = k;
              hit_g2 = g2;
              hit_tempo = t;
              hit_off = o;
            }
          }
        }
      }
      // the profile runs on to post_peak_ms after the strike, as after the peak of any swing, unless that would push the
      // takeaway out of it
      if (hit && ((r.t_us - rows.row(hit).t_us) / 1000 >= dc.post_peak_ms ||
                  (det.size() == RING_LEN && (det.binsTotal() - RING_LEN + 1) * BIN_MS > hit_off + BIN_MS * (uint32_t)hit_tempo.start))) break;
      int32_t g[3] = {r.g[0], r.g[1], r.g[2]};
      if (det.step(g, r.t_us - t0)) break;
      p = r;
    }
  }
  det.copyProfile(prof);
  R.profile = prof;
  R.profile_n = det.size();
  R.peak_filtered_dps = det.peak();
  uint32_t off = (det.binsTotal() - det.size()) * BIN_MS;
  R.profile_t0_ms = off;

  // health (also when no tempo is found: the report still shows clipping and gaps)
  ChannelStats cg, ca, ch;
  cg.begin(clipFromFullScale(sc.gyro_fs_dps, sc.gyro_dps_per_lsb));
  ca.begin(clipFromFullScale(sc.xl_fs_g, sc.xl_g_per_lsb));
  ch.begin(clipFromFullScale((real)341, sc.hg_g_per_lsb));
  {
    uint32_t tprev = t0;
    for (uint32_t k = 0; k < n; k++) {
      V2Row r = rows.row(k);
      int32_t g[3] = {r.g[0], r.g[1], r.g[2]};
      int32_t a[3] = {r.a[0], r.a[1], r.a[2]};
      int32_t h[3] = {r.h[0], r.h[1], r.h[2]};
      uint32_t tms = (r.t_us - t0) / 1000;
      cg.add(g, tms); ca.add(a, tms); ch.add(h, tms);
      if (k && (real)(r.t_us - tprev) > (real)1.5e6 / sc.odr_hz) R.sample_gaps++;
      if (k && r.t_us - tprev > 5000 && R.gap_n < V2Result::GAPS_MAX)
        R.gaps[R.gap_n++] = {(real)(tprev - t0) / 1000, (real)(r.t_us - tprev) / 1000};
      tprev = r.t_us;
    }
  }
  for (int i = 0; i < 3; i++) R.max_abs_gyro_dps[i] = cg.max_abs[i] * sc.gyro_dps_per_lsb;
  R.xl_peak_g = (real)sqrt(ca.peak_sq) * sc.xl_g_per_lsb;
  R.hg_peak_g = (real)sqrt(ch.peak_sq) * sc.hg_g_per_lsb;
  R.gyro_clip = cg.clip_samples;
  R.xl_clip = ca.clip_samples;
  R.hg_clip = ch.clip_samples;
  uint32_t first_clip_ms = ca.first_clip_ms;
  auto setFirstClip = [&](uint32_t peak_ms) {
    if (first_clip_ms != ChannelStats::NONE)
      R.xl_first_clip_ms_before_peak = (int32_t)peak_ms - (int32_t)first_clip_ms;
  };

  R.tempo = hit ? hit_tempo : analyzeTempo(prof, det.size(), true);
  if (hit) off = hit_off;                                    // its bins count from there
  if (R.tempo.status != TEMPO_OK) {
    setFirstClip(det.peakMs());
    R.why = tempoReason(R.tempo.status);
    return R;
  }
  R.v1_start_ms = off + BIN_MS * R.tempo.start;
  R.v1_top_ms = off + BIN_MS * R.tempo.top;
  R.v1_peak_ms = off + BIN_MS * R.tempo.peak;

  // phases at sample resolution (times relative to the first row)
  PhaseInput in;
  in.n = n;
  in.s = &G;
  in.v1_start_ms = R.v1_start_ms;
  in.v1_top_ms = R.v1_top_ms;
  in.v1_peak_ms = R.v1_peak_ms;
  in.hit = hit;
  in.shaft = ax.ok ? ax.shaft : v3(0, 0, 0);
  PhaseConfig pc;
  pc.ema_alpha = dc.ema_alpha;
  pc.smooth_half = (uint32_t)(7 * sc.odr_hz / 1000);
  R.ph = findPhases(in, pc, rate);
  if (!R.ph.ok) { setFirstClip(det.peakMs()); R.why = R.ph.why; return R; }
  const Phases &P = R.ph;
  {
    auto ms = [&](int32_t i) { return i < 0 ? (real)-1 : (real)G.tUs((uint32_t)i) / 1000; };
    R.address_start_ms = ms(P.address_start);
    R.takeaway_ms = ms(P.takeaway);
    R.top_ms = ms(P.top_reversal);
    R.top_valley_ms = ms(P.top_valley);
    R.finish_ms = ms(P.finish);
  }
  setFirstClip(G.tUs((uint32_t)P.impact) / 1000);

  // address: gravity + high-g offset over the still stretch before the takeaway. The
  // window ends 150 ms before the takeaway: in the last tens of ms below 20 dps the
  // head already accelerates (~1 g along its path), which tilts "up" by ~2 degrees.
  int32_t gap = (int32_t)(sc.odr_hz * 0.15f), minw = (int32_t)(sc.odr_hz / 10);
  int32_t a1 = P.takeaway - gap;
  if (a1 < minw) a1 = P.takeaway > minw ? P.takeaway - minw : P.takeaway;   // short address: best effort
  int32_t a0 = P.address_start;
  if (a0 < a1 - (int32_t)(sc.odr_hz / 2)) a0 = a1 - (int32_t)(sc.odr_hz / 2);   // last 0.5 s of it
  if (a1 - a0 < minw) a0 = a1 > minw * 2 ? a1 - minw * 2 : 0;
  Vec3 sa = v3(0, 0, 0), shg = v3(0, 0, 0);
  for (int32_t k = a0; k < a1; k++) { V2Row r = rows.row((uint32_t)k); sa = sa + rowA(r, sc); shg = shg + rowH(r, sc); }
  real inv = (real)1 / (real)(a1 - a0 > 0 ? a1 - a0 : 1);
  Vec3 up = unit(sa * inv);
  Vec3 hoff = shg * inv - sa * inv;
  R.hg_offset_g[0] = hoff.x; R.hg_offset_g[1] = hoff.y; R.hg_offset_g[2] = hoff.z;
  R.up_address = up;
  if (ax.ok) R.address = addressAngles(up, ax);

  // impact: a sudden jump of the high-g magnitude near the rate peak = a strike. A jolt (hit) is one already; without
  // it a softer one may still build up over some samples.
  int32_t win = (int32_t)(sc.odr_hz * 0.04f), lo_from = P.impact - win;
  if (hit) lo_from = (int32_t)hit;
  int32_t lo = lo_from < 8 ? 8 : lo_from, hi = P.impact + win >= (int32_t)n ? (int32_t)n - 1 : P.impact + win;
  real best_jump = 0;
  int32_t ib = -1;
  for (int32_t k = lo; k <= hi; k++) {
    real base = 0;
    for (int32_t j = k - 8; j <= k - 2; j++) base += norm(rowH(rows.row((uint32_t)j), sc) - hoff);
    base /= 7;
    real jump = norm(rowH(rows.row((uint32_t)k), sc) - hoff) - base;
    // with rows missing in between, the swing's own rise looks like a jump: only a big one counts then
    bool whole = (real)(rows.row((uint32_t)k).t_us - rows.row((uint32_t)(k - 8)).t_us) < (real)8.5e6 / sc.odr_hz;
    if (jump > (whole ? STRIKE_JUMP_G : STRIKE_JUMP_GAP_G) && jump > best_jump) { best_jump = jump; ib = k; }
  }
  if (hit) {
    ib = (int32_t)hit;
    if (best_jump <= STRIKE_JUMP_G) {                        // the vector turned with hardly a change in its length
      Vec3 h0 = rowH(rows.row(hit - 1), sc);
      for (uint32_t k = hit; k < hit + 3 && k < n; k++) {
        real d = norm(rowH(rows.row(k), sc) - h0);
        if (d > best_jump) best_jump = d;
      }
    }
  }
  R.ball = ib >= 0;
  // A short shock can straddle a sample boundary: the sample before the biggest jump may
  // already hold part of it, and its magnitude can hide that (the vector turns). Before
  // contact the high-g vector changes by well under 1 g per sample, so contact starts at
  // the first sample that differs from the one before it by more than 5 g; "at impact" is
  // the sample before that.
  if (R.ball) {
    if (hit) lo = P.top_valley;
    while (ib - 2 > lo && norm(rowH(rows.row((uint32_t)(ib - 1)), sc) - rowH(rows.row((uint32_t)(ib - 2)), sc)) > (real)5) ib--;
  }
  // air swing: the peak of the unfiltered rate (3-point median per axis), which has
  // no EMA lag (the filtered peak trails it by ~2 ms at 1.92 kHz)
  int32_t iraw = P.impact;
  {
    int32_t l = P.impact - (int32_t)(sc.odr_hz * 0.01f), h2 = P.impact + 2;
    if (l < 1) l = 1;
    if (h2 > (int32_t)n - 2) h2 = (int32_t)n - 2;
    real bestm = -1;
    Vec3 wm = G.w((uint32_t)(l - 1)), w0 = G.w((uint32_t)l);
    for (int32_t k = l; k <= h2; k++) {
      Vec3 wp = G.w((uint32_t)(k + 1));
      const real A[3] = {wm.x, wm.y, wm.z}, B[3] = {w0.x, w0.y, w0.z}, C[3] = {wp.x, wp.y, wp.z};
      real m2 = 0;
      for (int a3 = 0; a3 < 3; a3++) {
        real c = median3(A[a3], B[a3], C[a3]);
        m2 += c * c;
      }
      if (m2 > bestm) { bestm = m2; iraw = k; }
      wm = w0;
      w0 = wp;
    }
  }
  // Without a strike "impact" is where the ball would have been: the shaft leans as far ahead of its address direction as
  // it does at real strikes. The club is fastest some ms after that. Needs the club axes; else the fastest moment stands in.
  if (!R.ball && ax.ok) {
    int32_t to = P.impact + (int32_t)(sc.odr_hz * SHAFT_BACK_MS / 1000);
    int32_t back = shaftBack(G, ax, up, set.contact_lean_deg, P, to < (int32_t)n ? to : (int32_t)n - 1);
    if (back > 0) {
      iraw = back;
      R.impact_at_address = true;
    }
  }
  R.impact = R.ball ? ib : iraw;
  R.impact_shock_g = R.ball ? best_jump : 0;
  R.impact_ms = (real)G.tUs((uint32_t)R.impact) / 1000;
  {
    int32_t l = P.takeaway < 1 ? 1 : P.takeaway, h2 = P.impact;
    if (R.ball) {
      // A soft hit (a palm, a mat) builds up over some ms before the 5 g step that marks the contact: go back to its
      // start, at most SOFT_HIT_MAX_MS. A fast swing's own load also changes by > 1.5 g per sample near the ball,
      // so a step must stand out from the swing's steps just before that stretch too.
      h2 = R.impact;
      const int32_t back = (int32_t)(sc.odr_hz * SOFT_HIT_MAX_MS / 1000);
      auto stepG = [&](int32_t k) { return norm(rowH(rows.row((uint32_t)k), sc) - rowH(rows.row((uint32_t)(k - 1)), sc)); };
      int32_t e = R.impact - back, s0 = e - back < 1 ? 1 : e - back;
      real own = 0;
      for (int32_t k = s0; k < e; k++) own += stepG(k);
      if (e > s0) own /= (real)(e - s0);
      const real lim = 3 * own > SOFT_HIT_STEP_G ? 3 * own : SOFT_HIT_STEP_G;
      int32_t stop = e > 2 ? e : 2;
      while (h2 > stop && (stepG(h2) > lim || stepG(h2 - 1) > lim)) h2--;
      h2 -= 2;                                             // the median looks one sample ahead
    }
    if (h2 > (int32_t)n - 2) h2 = (int32_t)n - 2;
    real best2 = -1;
    if (l <= h2) {
      Vec3 a = G.w((uint32_t)(l - 1)), b = G.w((uint32_t)l);
      for (int32_t k = l; k <= h2; k++) {
        Vec3 c = G.w((uint32_t)(k + 1));
        Vec3 m = v3(median3(a.x, b.x, c.x), median3(a.y, b.y, c.y), median3(a.z, b.z, c.z));
        real m2 = dot(m, m);
        if (m2 > best2) { best2 = m2; R.peak_ms = (real)G.tUs((uint32_t)k) / 1000; }
        a = b;
        b = c;
      }
    }
    if (best2 > 0) R.peak_dps = (real)sqrt(best2);
  }
  // the phases end at the fastest rotation; the downswing ends at the impact
  if (R.ball || R.impact != P.impact) {
    real late = ((real)G.tUs((uint32_t)P.impact) - (real)G.tUs((uint32_t)R.impact)) / 1000;
    Phases &F = R.ph;
    if (F.down_ms > late) { F.down_ms -= late; F.ratio = F.back_ms / F.down_ms; }
    if (F.top_reversal >= 0 && F.down_rev_ms > late) { F.down_rev_ms -= late; F.ratio_rev = F.back_rev_ms / F.down_rev_ms; }
    if (F.finish >= 0) F.follow_ms += late;
  }

  // High-g scale: the low-g sensor is far more accurate but stops at 16 g, so in the downswing (up to the
  // contact) every sample both can measure compares the two. Per axis: the factor that brings high-g onto
  // low-g, held near 1 where the axis had little to compare (prior: HG_SCALE_SD, noise HG_NOISE_G).
  Vec3 hk = v3(1, 1, 1);
  {
    real num[3] = {0, 0, 0}, den[3] = {0, 0, 0}, sq = 0;
    int32_t from = P.top_reversal >= 0 ? P.top_reversal : P.top_valley, to = R.ball ? R.impact - 2 : R.impact, cnt = 0;
    const real lam = (HG_NOISE_G / HG_SCALE_SD) * (HG_NOISE_G / HG_SCALE_SD), top = (real)0.95 * sc.xl_fs_g;
    auto both = [&](int32_t k, Vec3 &al, Vec3 &ah) {
      V2Row r = rows.row((uint32_t)k);
      al = rowA(r, sc);
      ah = rowH(r, sc) - hoff;
      real m = norm(al);
      return m > 3 && al.x < top && al.x > -top && al.y < top && al.y > -top && al.z < top && al.z > -top;
    };
    Vec3 al, ah;
    for (int32_t k = from < 0 ? 0 : from; k < to; k++) {
      if (!both(k, al, ah)) continue;
      const real L[3] = {al.x, al.y, al.z}, H[3] = {ah.x, ah.y, ah.z};
      for (int a = 0; a < 3; a++) { num[a] += L[a] * H[a]; den[a] += H[a] * H[a]; }
      cnt++;
    }
    real s3[3];
    bool sane = cnt >= HG_SCALE_MIN_ROWS;
    for (int a = 0; a < 3; a++) {
      s3[a] = (num[a] + lam) / (den[a] + lam);
      if (!(s3[a] > 1 - HG_SCALE_MAX && s3[a] < 1 + HG_SCALE_MAX)) sane = false;
    }
    if (sane) {
      for (int32_t k = from < 0 ? 0 : from; k < to; k++) {
        if (!both(k, al, ah)) continue;
        Vec3 d = v3(ah.x * s3[0], ah.y * s3[1], ah.z * s3[2]) - al;
        sq += dot(d, d);
      }
      R.hg_scale_off_g = (real)sqrt(sq / cnt);
      if (R.hg_scale_off_g < HG_SCALE_OFF_MAX_G) hk = v3(s3[0], s3[1], s3[2]);
    }
    R.hg_scale_rows = cnt;
    R.hg_scale[0] = hk.x; R.hg_scale[1] = hk.y; R.hg_scale[2] = hk.z;
  }

  // orientation + speed: integrate from the end of the address window (club still:
  // v = 0, orientation = the address gravity's) to impact
  struct Motion { Quat q; Vec3 v, pos, w, alin; uint32_t t; };   // v, pos (way from the address, m): in the address sensor axes; w, alin: sensor axes now
  const Motion still = {qIdentity(), v3(0, 0, 0), v3(0, 0, 0), G.w((uint32_t)a1), v3(0, 0, 0), G.tUs((uint32_t)a1)};
  Motion M = still;
  int32_t i_end = R.ball ? R.impact - 1 : R.impact;      // the sample before the shock
  int32_t i_peak0 = P.top_reversal >= 0 ? P.top_reversal : P.top_valley;
  real xl_lim = (real)0.95 * sc.xl_fs_g;
  auto force = [&](const V2Row &r) {                         // specific force, g, sensor axes
    Vec3 al = rowA(r, sc);
    bool lowok = (al.x < xl_lim && al.x > -xl_lim && al.y < xl_lim && al.y > -xl_lim && al.z < xl_lim && al.z > -xl_lim);
    if (lowok) return al;
    Vec3 ah = rowH(r, sc) - hoff;
    return v3(ah.x * hk.x, ah.y * hk.y, ah.z * hk.z);
  };
  auto advance = [&](Motion &m0, int32_t k, bool count) __attribute__((always_inline)) {       // on to row k; count: note the gaps
    V2Row rk = rows.row((uint32_t)k);
    uint32_t tk = rk.t_us - t0;
    real dt = ((real)tk - (real)m0.t) * (real)1e-6;
    Vec3 wprev = m0.w;
    m0.t = tk;
    if (dt <= 0) dt = dt0;
    Vec3 wk = G.of(rk);
    Vec3 f = force(rk);
    if (dt > 10 * dt0) {
      // Rows are missing: the club kept turning. Follow a smooth curve through the gap (cubic, from the
      // value and slope on each side) in sample-sized steps. How far that curve is from a straight line
      // says how much of the turn is a guess; past the limits the angles are withheld (below).
      const int32_t N = 6;                                   // slope over ~3 ms on each side
      auto slope = [&](int32_t i0, int32_t i1, Vec3 &dw, Vec3 &df) {
        real h = 0;
        if (i0 >= 0 && i1 <= i_end) h = ((real)G.tUs((uint32_t)i1) - (real)G.tUs((uint32_t)i0)) * (real)1e-6;
        if (h <= 0 || h > 2 * N * dt0) return false;         // off the end, or another gap in it
        V2Row r0 = rows.row((uint32_t)i0), r1 = rows.row((uint32_t)i1);
        dw = (G.of(r1) - G.of(r0)) * (1 / h);
        df = (force(r1) - force(r0)) * (1 / h);
        return true;
      };
      Vec3 fp = force(rows.row((uint32_t)(k - 1)));
      Vec3 dw0 = (wk - wprev) * (1 / dt), df0 = (f - fp) * (1 / dt), dw1 = dw0, df1 = df0;
      bool s0 = slope(k - 1 - N, k - 1, dw0, df0), s1 = slope(k, k + N, dw1, df1);
      if (count) {
        R.gap_bridged_ms += dt * 1000;
        if (dt * 1000 > R.gap_longest_ms) R.gap_longest_ms = dt * 1000;
        R.gap_guess_deg += norm(dw0 - dw1) * dt * dt / 12;
        if (!s0 || !s1) R.gap_guess_deg += 2 * GAP_GUESS_MAX_DEG;  // no slope to go by: don't trust it
      }
      const int32_t m = (int32_t)(dt / dt0 + (real)0.5);
      const real h = dt / m;
      Vec3 wa = wprev;
      for (int32_t j = 1; j < m; j++) {
        real u = (real)j / m, u2 = u * u, u3 = u2 * u;
        real h00 = 2 * u3 - 3 * u2 + 1, h10 = (u3 - 2 * u2 + u) * dt, h01 = 3 * u2 - 2 * u3, h11 = (u3 - u2) * dt;
        Vec3 wj = wprev * h00 + dw0 * h10 + wk * h01 + dw1 * h11;
        Vec3 fj = fp * h00 + df0 * h10 + f * h01 + df1 * h11;
        m0.q = qIntegrate(m0.q, (wj + wa) * (real)0.5, h);
        wa = wj;
        Vec3 vj = m0.v + qRotate(m0.q, (fj - qRotate(qConj(m0.q), up)) * G0) * h;
        m0.pos = m0.pos + (m0.v + vj) * ((real)0.5 * h);
        m0.v = vj;
      }
      wprev = wa;
      dt = h;                                                // the last step, onto the real row
    }
    m0.w = wk;
    m0.q = qIntegrate(m0.q, (wk + wprev) * (real)0.5, dt);    // trapezoid
    Vec3 up_s = qRotate(qConj(m0.q), up);                     // world up in sensor axes now
    m0.alin = (f - up_s) * G0;                                // m/s^2, sensor axes
    Vec3 v1 = m0.v + qRotate(m0.q, m0.alin) * dt;             // world (address sensor axes)
    m0.pos = m0.pos + (m0.v + v1) * ((real)0.5 * dt);
    m0.v = v1;
  };
  for (int32_t k = a1 + 1; k <= i_end; k++) {
    advance(M, k, true);
    const Quat &q = M.q;
    const Vec3 &v = M.v, &wk = M.w, &alin = M.alin;
    Vec3 wr = wk * RAD;
    Vec3 vface = v + qRotate(q, cross(wr, set.sensor_to_face_m));
    real vc = norm(vface);
    // (b) centripetal: acceleration toward the grip over the rotation across the shaft
    Vec3 wperp = v3(0, 0, 0);
    real wp = 0, vb = 0;
    if (ax.ok) {
      wperp = wr - ax.shaft * dot(wr, ax.shaft);
      wp = norm(wperp);
      vb = wp > 3 ? dot(alin, ax.shaft) / wp : 0;
    }
    if (k >= i_peak0) {
      if (vc > R.speed_c_peak) { R.speed_c_peak = vc; R.speed_c_peak_ms = (real)M.t / 1000; }
      if (vb > R.speed_b_peak) { R.speed_b_peak = vb; R.speed_b_peak_ms = (real)M.t / 1000; }
    }
    if (k == i_end) {
      R.speed_c_impact = vc;
      if (ax.ok) {
        // EXPERIMENTAL path / attack: the face-centre velocity at impact, in the address frame
        Vec3 tgt = squareDir(up, ax.shaft, ax.face);
        Vec3 right = cross(tgt, up);
        Vec3 shl = ax.shaft - up * dot(ax.shaft, up);
        if (dot(right, shl) > 0) right = right * (real)-1;   // "right" is away from the golfer (the shaft's side)
        R.path_deg = (real)atan2(dot(vface, right), dot(vface, tgt)) * DEG;
        R.attack_deg = vc > 0 ? (real)asin(dot(vface, up) / vc) * DEG : 0;
        R.speed_b_impact = vb;
        R.w_perp_impact_dps = wp * DEG;
        R.speed_a_impact = wp * set.grip_to_face_m + set.grip_speed_mps;
        R.face_rate_dps = dot(wk, ax.shaft);
      }
    }
  }

  // takeaway and top by the head's movement (v2swing.h, HEAD_START_M)
  R.head_miss_m = norm(M.pos);
  const bool bridged = R.gap_longest_ms <= GAP_BRIDGE_MAX_MS && R.gap_guess_deg <= GAP_GUESS_MAX_DEG;
  const int32_t turn = P.top_reversal;
  if (ax.ok && bridged && turn >= 0 && turn < i_end && (R.ball || R.impact_at_address) && R.head_miss_m < HEAD_MISS_MAX_M) {
    auto at = [&](int32_t i) { return (real)G.tUs((uint32_t)i) / 1000; };
    const Vec3 tgt = squareDir(up, ax.shaft, ax.face), depth = cross(up, tgt);   // depth: a camera facing the player doesn't see it
    const real T = (at(i_end) - at(a1)) / 1000;
    const real pull = dot(M.pos, tgt) * (-2 / (T * T));     // the steady acceleration that brings the head back to its spot at impact
    int32_t start = -1, top = -1, to = turn + (int32_t)(sc.odr_hz * HEAD_TOP_MAX_MS / 1000);
    real before = 0, turning = 0, top_turning = 0;          // turning: acceleration toward the target, mean of the last ~20 ms
    Motion H = still;
    for (int32_t k = a1 + 1; k <= to && k <= i_end; k++) {
      real t = at(k), h = (t - at(k - 1)) / 1000;
      advance(H, k, false);
      if (k < turn && norm(H.pos - depth * dot(H.pos, depth)) < HEAD_START_M) start = k;   // too early to need the pull
      real x = dot(H.v, tgt) + pull * (t - at(a1)) / 1000;
      turning += (dot(qRotate(H.q, H.alin), tgt) + pull - turning) * (h < (real)0.02 ? h / (real)0.02 : 1);
      if (before > 0 && x <= 0 && (top < 0 || abs(k - turn) < abs(top - turn))) { top = k; top_turning = -turning; }
      before = x;
    }
    R.head_turning = top_turning;
    if (start >= 0 && top >= 0 && top_turning > HEAD_TURN_MIN_MPS2 && (real)fabs((double)(at(top) - R.top_ms)) < HEAD_TOP_MAX_MS &&
        (real)fabs((double)(at(start) - R.takeaway_ms)) < HEAD_START_MAX_MS) {
      Phases &F = R.ph;
      if (F.trans_end >= 0) F.transition_ms = at(F.trans_end) - at(top);
      F.takeaway = start;
      F.top_reversal = top;
      R.takeaway_ms = at(start);
      R.top_ms = at(top);
      F.back_rev_ms = R.top_ms - R.takeaway_ms;
      F.down_rev_ms = R.impact_ms - R.top_ms;
      F.ratio_rev = F.back_rev_ms / F.down_rev_ms;
      R.head_times = true;
    }
  }
  // too much guessed to follow the head: the turning's times, which can be some % off the head's
  if (ax.ok && !bridged) R.tempo_uncertain = true;

  // impact geometry in the address frame
  if (ax.ok) {
    Vec3 s_w = qRotate(M.q, ax.shaft), f_w = qRotate(M.q, ax.face);
    Vec3 t = squareDir(up, ax.shaft, ax.face);
    Vec3 fh = f_w - up * dot(f_w, up);
    real fa = signedAngleAbout(up, t, fh);
    Vec3 sh0 = ax.shaft - up * dot(ax.shaft, up);
    if (dot(cross(t, sh0), up) < 0) fa = -fa;
    R.face_deg = fa;
    R.dyn_loft_deg = (real)asin(dot(f_w, up)) * DEG;
    R.dyn_lie_deg = (real)asin(dot(s_w, up)) * DEG;
    real st = dot(s_w, t);
    R.shaft_lean_deg = (real)atan2(st, (real)sqrt(1 - st * st)) * DEG;
  }
  R.ok = true;
  // gaps near an event: that measurement is uncertain (see V2Result::gaps)
  bool imp_lost = false;
  // every gap in the rows, not R.gaps: that list keeps only the first few
  for (uint32_t k = 1; k < n; k++) {
    if (G.tUs(k) - G.tUs(k - 1) <= 5000) continue;
    real g0 = (real)G.tUs(k - 1) / 1000, g1 = (real)G.tUs(k) / 1000;
    if (g1 - g0 > GAP_BRIDGE_MAX_MS && g1 > R.takeaway_ms && g0 < R.top_ms) R.back_uncertain = true;
    auto near = [&](real t, real before, real after) { return t >= 0 && g0 <= t + after && g1 >= t - before; };
    bool imp = near(R.impact_ms, 15, 5);
    R.impact_uncertain |= imp;
    imp_lost |= imp && !(R.ball && g0 >= R.impact_ms);       // a strike seen before the gap is known
    R.tempo_uncertain |= imp || near(R.top_ms, 40, 40) || near(R.takeaway_ms, 40, 40);
  }
  R.ball_unknown = R.impact_uncertain && !R.ball;
  // the angles, path and speeds at impact come from adding up every row since the address: too much of it
  // guessed, or the moment of impact itself not known (the face turns ~2 deg per ms there) = not reported
  R.motion_withheld = imp_lost || R.gap_longest_ms > GAP_BRIDGE_MAX_MS || R.gap_guess_deg > GAP_GUESS_MAX_DEG;
  return R;
}

}  // namespace sc
