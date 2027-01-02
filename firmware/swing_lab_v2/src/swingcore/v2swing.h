// v2 swing analysis (LSM6DSV320X data): alignment to club axes, address angles,
// impact from the high-g accel, orientation from address to impact, club speed
// three ways, per-swing health. Hardware-independent; inputs are raw counts.
//
// ALL OUTPUTS ARE ESTIMATES until checked against a reference (radar, angle gauge,
// 240 fps video, launch monitor) and scored against Measurable performance goals.
#pragma once
#include "config.h"
#include "headpose.h"
#include "orient.h"
#include "phases.h"
#include "tempo.h"

namespace sc {

struct V2Row {
  uint32_t t_us;
  int16_t g[3], a[3], h[3];
};

// Read access to a swing's rows. On the board the analysis reads straight from the
// capture ring (SwingCapture): 131 KB of rows can't be copied into the RAM that's left.
// Rows are mostly read in order; a reader should make that the fast case.
class RowReader {
 public:
  virtual ~RowReader() {}
  virtual uint32_t size() const = 0;
  virtual V2Row row(uint32_t i) const = 0;
};

// Rows in an array (host tests, replays).
class ArrayRows : public RowReader {
 public:
  ArrayRows(const V2Row *rows, uint32_t n) : p_(rows), n_(n) {}
  uint32_t size() const override { return n_; }
  V2Row row(uint32_t i) const override { return p_[i]; }
 private:
  const V2Row *p_;
  uint32_t n_;
};

struct V2Scales {
  real odr_hz = 1920;
  real gyro_dps_per_lsb = V2_GYRO_MDPS_PER_LSB / 1000;
  real xl_g_per_lsb = V2_XL_MG_PER_LSB / 1000;
  real hg_g_per_lsb = V2_HG_MG_PER_LSB / 1000;
  real gyro_fs_dps = 4000, xl_fs_g = 16, hg_fs_g = 320;
  // low-g accel calibration (6-position fit, stored in flash):
  //   g = (counts * lsb - offset) / scale
  real xl_offset_g[3] = {0, 0, 0};
  real xl_scale[3] = {1, 1, 1};
  // detector trigger (the club setting; v1: 600 dps)
  real trigger_dps = TRIGGER_DPS;
};

// Low-g acceleration of a row in g, calibration applied: (counts * lsb - offset) / scale.
// (What the analysis uses for address gravity and the integrated speed.)
Vec3 lowG(const V2Row &r, const V2Scales &s);

// The stored accel calibration (accelcal.h, flash) into the analysis scales.
struct StoredCal;
void applyCal(const StoredCal &c, V2Scales &s);

// Where the club directions come from.
enum AlignSource : uint8_t { ALIGN_NONE = 0, ALIGN_CAL, ALIGN_CAD };
const real ALIGN_CAD_MAX_DEG = 5;   // a calibration further than this from the CAD: mount or recess problem

// Club directions in sensor axes (from the alignment calibration, else the head's CAD).
struct ClubAxes {
  bool ok = false;
  AlignSource source = ALIGN_NONE;
  const char *head = "";      // the CAD head they come from or were checked against ("" = none)
  real cad_deg = -1;          // ALIGN_CAL: how far the axes are from that head's CAD (-1 = not checked)
  bool cadFar() const { return cad_deg > ALIGN_CAD_MAX_DEG; }
  Vec3 shaft = {0, 0, 0};     // toward the grip
  Vec3 face = {0, 0, 0};      // face normal, out of the face
  Vec3 toe = {0, 0, 0};       // face x shaft (heel -> toe, roughly)
  real roll_spread_deg = 0;   // how far the roll axis wandered (quality)
};

// Settings the user can change (assumed until measured).
struct ClubSettings {
  real grip_to_face_m = (real)0.89;   // hands (grip centre) to face centre
  real grip_speed_mps = (real)6.2;    // step 9 video: 5.7-6.8 m/s at impact (assumed)
  // No strike: how much further the shaft leans toward the target than at address when it would meet the ball. 0: the simulator's
  // player; the board uses CONTACT_LEAN_DEG.
  real contact_lean_deg = 0;
  Vec3 sensor_to_face_m = {0, 0, 0};  // face centre minus sensor position, sensor axes
};

struct AddressAngles {
  real loft_deg = 0;   // face normal elevation (presented loft)
  real lie_deg = 0;    // shaft elevation
  real face_deg = 0;   // face turned vs square to the shaft (+ = closed, right-hander)
};

// A strike: high-g jumps by more than this above the 4 ms before (g). Simulated (web/tools/strike_check.py, 2026-12-23):
// none of 120 air swings gets there (4 g at most in an earlier 90), 238 of 240 rubber tee hits do, and foam balls start at
// 160 g. It was 40 until then, which missed one tee hit in five, and a missed hit puts "impact" in the ringing after it (face
// up to 20 deg off).
const real STRIKE_JUMP_G = 10;
const real STRIKE_JUMP_GAP_G = 40;         // where samples are missing in those 4 ms: the swing itself gains 10 g in that time

// A strike's jolt: the high-g vector changes by more than STRIKE_STEP_G from one sample to the next, and back again within
// STRIKE_BACK_ROWS samples, while the club comes down. After a real strike the gyro reads thousands of deg/s that aren't
// there, for up to 0.2 s, so the swing's peak is looked for before the jolt only. Real swings (2026-12-30, 7 iron): all 30
// ball and tee hits step by 40 g or more within the first ms or two, 41 swings that hit nothing by 1.3 g at the most.
// Where rows are missing STRIKE_JUMP_GAP_G counts instead.
const real STRIKE_STEP_G = 8;
const uint32_t STRIKE_BACK_ROWS = 6;       // ~3 ms
const uint32_t STRIKE_PEAK_MS = 60;        // the swing is at most this long past its fastest when it strikes
const real STRIKE_SHAFT_MAX_DEG = 30;      // and the shaft this close to its address direction (real hits: within 10)
// The shaft's extra lean at the 30 real strikes of 2026-12-30: 4.4 deg on average, 1.3 deg standard deviation (one player, one
// club). That is 2.8 +/- 0.8 ms before the shaft is back at its address direction.
const real CONTACT_LEAN_DEG = (real)4.4;
// No strike: at impact the shaft is at most this far off its address direction and this long after the fastest moment.
const real SHAFT_BACK_MAX_DEG = 20, SHAFT_BACK_MS = 40;

// Takeaway and top as a camera facing the player sees them, from the clubhead's own movement (the accelerometer added up from the still address):
// it leaves its address spot by HEAD_START_M (what moves 2 pixels in the 240 fps videos), and it stops moving toward the target over the player's head. The club's turning,
// which the phases use, changes direction up to 30 ms later than the head does. The head is back at its spot at impact: what the
// sum is off by there is spread over the swing as a steady acceleration. Without the club's directions, a known moment at the ball or a sharp turn,
// or where the turning says something quite different, the turning's times stand.
const real HEAD_START_M = (real)0.005;
const real HEAD_TOP_MAX_MS = 60, HEAD_START_MAX_MS = 100;
const real HEAD_MISS_MAX_M = (real)1.2;
const real HEAD_TURN_MIN_MPS2 = 8;   // a head that turns back softer than this (short swings) has no sharp moment: 1 to 5 there, 14 to 45 in 49 real full swings

// Limits for bridging a sensor gap before impact (test/run_tests.py section 17 measures what they let through).
const real GAP_BRIDGE_MAX_MS = 60;
const real GAP_GUESS_MAX_DEG = 2;

struct V2Result {
  bool ok = false;
  const char *why = "";
  // false: no club alignment yet (bench, before G2). Tempo, phases, impact, address
  // gravity, speed c at the sensor and health are still found; the club angles, path /
  // attack and speeds a and b need the club axes and are left at 0.
  bool aligned = false;
  AlignSource align_source = ALIGN_NONE;
  const char *align_head = "";
  real align_cad_deg = -1;      // see ClubAxes
  Vec3 align_shaft = {0, 0, 0}, align_face = {0, 0, 0};  // the directions used, sensor axes (aligned only)
  // tempo (v1 method on the 5 ms profile) and phases at sample resolution
  Tempo tempo;
  uint32_t v1_start_ms = 0, v1_top_ms = 0, v1_peak_ms = 0;
  uint32_t profile_t0_ms = 0;   // time of profile bin 0 on the rows' clock (ms from the first row)
  // phase events at sample resolution, ms from the first row (-1 = not found)
  real address_start_ms = -1, takeaway_ms = -1, top_ms = -1, top_valley_ms = -1, finish_ms = -1;
  Phases ph;
  bool head_times = false;      // takeaway and top are the head's (HEAD_START_M), else the turning's
  real head_turning = 0;        // m/s^2: how sharply it turned back there
  real head_miss_m = -1;        // how far from its spot the added-up head was at impact, before the correction
  // address
  Vec3 up_address = {0, 0, 0};            // gravity direction at address, sensor axes
  AddressAngles address;
  // impact
  bool ball = false;          // high-g shock found
  int32_t impact = -1;        // sample index used as impact
  bool impact_at_address = false;   // no strike: impact is where the shaft has a set lean (contact_lean_deg), so that lean is no measurement
  real impact_ms = 0, impact_shock_g = 0;
  real face_deg = 0, dyn_loft_deg = 0, dyn_lie_deg = 0, shaft_lean_deg = 0;
  real face_rate_dps = 0;     // rotation about the shaft at impact (+ = closing)
  // EXPERIMENTAL (C12): direction of the face-centre velocity at impact
  real path_deg = 0;          // + = in-to-out (right of the target for a right-hander)
  real attack_deg = 0;        // + = upward
  // speed, m/s: a = gyro model, b = centripetal a/w, c = integrated accel
  real speed_a_impact = 0, speed_b_impact = 0, speed_c_impact = 0;
  real speed_b_peak = 0, speed_c_peak = 0;
  real speed_b_peak_ms = 0, speed_c_peak_ms = 0;
  real w_perp_impact_dps = 0;
  // health
  uint32_t gyro_clip = 0, xl_clip = 0, hg_clip = 0, sample_gaps = 0;
  // Stretches with no rows (> 5 ms: a sensor restart after a jolt, a FIFO overrun), ms from the first row
  // (fault-injection hardening, 2026-11-30). A gap near an event makes that measurement uncertain: within
  // 40 ms of the takeaway or the top, or from 15 ms before to 5 ms after impact = tempo; the impact window =
  // impact (and a ball strike may have been lost in it: ball_unknown, not "air swing").
  struct Gap { real at_ms, len_ms; };
  static const uint8_t GAPS_MAX = 8;
  Gap gaps[GAPS_MAX];
  uint8_t gap_n = 0;            // gaps kept (at most GAPS_MAX)
  bool tempo_uncertain = false, impact_uncertain = false, ball_unknown = false;
  // Gaps between the address and impact, bridged with a smooth curve (2026-12-21): total and longest, ms, and how
  // much of the turn in them is a guess (cubic against straight line, deg). motion_withheld: too much is missing
  // to give the impact angles, path / attack and speeds (they are then left out of the report).
  bool back_uncertain = false;  // a gap too long to bridge between takeaway and top: no backswing turn or roll
  real gap_bridged_ms = 0, gap_longest_ms = 0, gap_guess_deg = 0;
  bool motion_withheld = false;
  real hg_offset_g[3] = {0, 0, 0};   // high-g minus low-g at address (re-zeroed each swing)
  // The high-g sensor's scale against the low-g one's, from the part of this downswing both can measure
  // (high-g readings are multiplied by it, per axis; 1 = no correction). hg_scale_rows: samples compared.
  // hg_scale_off_g: rms difference left after the correction.
  real hg_scale[3] = {1, 1, 1};
  int32_t hg_scale_rows = 0;
  real hg_scale_off_g = 0;
  real gyro_bias_dps[3] = {0, 0, 0};
  // The swing's own fastest rotation from the takeaway on: 3-point median per axis, magnitude. With a strike it
  // stops where the hit starts to show in the high-g sensor, since the hit itself spikes the gyro (bench 2026-12-25: taps read
  // 1.6 to 5.4 times the swing's rate in peak_filtered_dps, which stays as v1 has it: the tempo uses it).
  real peak_dps = 0, peak_ms = -1;
  // v1-compatible summary values
  real peak_filtered_dps = 0;
  real max_abs_gyro_dps[3] = {0, 0, 0};
  real xl_peak_g = 0, hg_peak_g = 0;
  int32_t xl_first_clip_ms_before_peak = -1;   // -1 = none
  const uint16_t *profile = nullptr;           // 200 Hz rate profile (detector), valid until the next call
  uint16_t profile_n = 0;
};

// Which part of the swing a gap falls in: the event it covers ("impact", "top", "takeaway"), else where its
// middle is ("address", "backswing", "downswing", "after impact"); only meaningful when R.ok.
const char *gapPhase(const V2Result &R, uint8_t i);

// Alignment from a calibration recording: a still stretch with the face flat on a
// level table (face down), then a slow roll about the shaft. head: the CAD pose of the head
// the sensor is in. It says which way the face roughly points in sensor axes (without it, +Z
// out of the face is assumed: v1 and the simulator's default mount; in the v2.2 head +Z points
// into the head, so it must be given) and the result is checked against it (cad_deg).
ClubAxes alignFromCal(const V2Row *rows, uint32_t n, const V2Scales &sc, const HeadPose *head = nullptr);

// No calibration yet: the head's CAD directions stand in (source ALIGN_CAD). nullptr = none.
ClubAxes axesFromCad(const HeadPose *head);

// Largest angle between the calibrated shaft / face directions and the head's CAD, degrees.
real cadAngleDeg(const ClubAxes &ax, const HeadPose &head);

// Address angles from the gravity direction ("up", sensor axes).
AddressAngles addressAngles(Vec3 up, const ClubAxes &ax);

// Whole swing. rate_scratch: rows.size() values, caller-owned (the only copy the
// analysis makes: 27 KB for a 3.5 s capture). Gyro and times are read from the rows
// as needed. Without club axes (ax.ok false) see V2Result::aligned.
V2Result analyzeV2(const RowReader &rows, const V2Scales &sc, const ClubAxes &ax,
                   const ClubSettings &set, real *rate_scratch);

}  // namespace sc
