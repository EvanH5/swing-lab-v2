// Alignment calibration on the board ('D'): which way the club's shaft and face point in the
// sensor's axes, measured on the built club, so a card that sits tilted in its recess or a hosel
// glued at a slight angle no longer shows up in the club angles.
//
// Steps (about a minute, nothing has to be recorded: the sums are kept as the samples come in):
//   1. face flat down on a table, still              gravity = the face normal + the table's slope
//   2. the same with the club turned half round      the slope is now the other way: the mean has none
//   3. two slow rolls about the shaft                the rotation axis = the shaft; they must agree
// The grip end is the one that points down in 1 and 2 (the shaft of a lofted club lying on its face runs
// down past the table's edge, 27 deg in v2.2), so gravity, not the CAD, decides the shaft's sign.
#pragma once
#include "v2swing.h"

namespace sc {

// Rotation axis of a roll: the principal axis of the rotation rate while it turns faster than 30 dps.
class RollAxis {
 public:
  RollAxis() { reset(); }
  void reset();
  void add(Vec3 w_dps, real dt_s);       // gyro bias removed
  uint32_t used() const { return used_; }
  real turnedDeg() const { return (real)turned_; }   // total angle turned, both ways added up
  Vec3 axis() const;                                 // unit, sign arbitrary
  real spreadDeg() const;                            // rms angle between the rotation and the axis
 private:
  double m_[3][3], turned_;              // double: 20,000 samples of up to 10^5 each
  uint32_t used_;
};

// How far the club was turned between the two face-down positions (both face down, so the turn left over is
// about the vertical). Without the half turn the table's slope would be saved as a face error, and look perfect.
class TurnTracker {
 public:
  void add(Vec3 w_dps, real dt_s) {      // gyro bias removed; 8 samples per step (~240 Hz) to save time
    r_ = r_ + w_dps * (dt_s / DEG);
    if (++n_ == 8) flush();
  }
  real turnedDeg() { flush(); return qAngleDeg(q_); }      // 0-180
 private:
  void flush() { if (n_) q_ = qNormalize(qMul(q_, qFromRotVec(r_))); r_ = v3(0, 0, 0); n_ = 0; }
  Quat q_ = qIdentity();
  Vec3 r_ = v3(0, 0, 0);
  uint8_t n_ = 0;
};

const real HALF_TURN_MIN_DEG = 150;      // a slope is taken out to within a quarter of itself even then
const real ROLL_MIN_DPS = 30;
const real ROLL_MIN_DEG = 180;           // turned in each roll
const real ROLL_SPREAD_MAX_DEG = 15;     // more: the club was swung about, not rolled
const real ROLL_SPREAD_HINT_DEG = 5;     // more: worth rolling again
const real ROLL_AGREE_DEG = 1;           // the two rolls' axes
const real TABLE_MAX_DEG = 3;            // half the angle between the two face-down positions
const real HEAD_SHAPE_WARN_DEG = 2;      // shaft-to-face angle against the CAD (doesn't depend on the card)

enum AlignFail : uint8_t { ALIGN_OK = 0, ALIGN_NOT_FACE_DOWN, ALIGN_TABLE, ALIGN_ROLL_SHORT, ALIGN_ROLL_LOOSE,
                           ALIGN_ROLLS_DIFFER, ALIGN_SHAFT_SIDE };
const char *alignFailText(AlignFail f);

// Slope of the table from the two face-down positions: half the angle between them.
real tableSlopeDeg(Vec3 up1, Vec3 up2);

// True when up (accel at rest, sensor axes) is what a face lying down in this head gives.
bool isFaceDown(Vec3 up, const HeadPose &head);

struct AlignResult {
  AlignFail fail = ALIGN_NOT_FACE_DOWN;
  ClubAxes axes;               // ok only when fail == ALIGN_OK; cad_deg says how far from the CAD
  real table_deg = 0;          // slope of the table along the measured directions
  real rolls_deg = 0;          // angle between the two rolls' axes
  real shape_deg = 0;          // measured shaft-to-face angle minus the CAD's
};
// up1, up2: mean low-g accel (calibrated) in the two face-down positions.
AlignResult alignFromParts(Vec3 up1, Vec3 up2, const RollAxis &r1, const RollAxis &r2, const HeadPose &head);

// Stored in DeviceMeta::cal after the accel calibration (accelcal.h: bytes 64-127, zero until now, so a
// board without one reads as "none"; sketches before 0.8.0 ignore it). Little-endian, 64 bytes, version 1:
//   0  u16 version (1)     2  u16 length (64)
//   4  f32 shaft[3]        16 f32 face[3]           unit vectors, sensor axes
//   28 f32 roll_spread_deg 32 f32 table_deg  36 f32 rolls_deg  40 f32 shape_deg
//   44 u32 boot (restart count when saved)   48 u32 unix time (0 = clock not set)
//   52 char[8] head name   60 u32 reserved (0)
const uint16_t ALIGN_VERSION = 1;
const uint16_t ALIGN_BYTES = 64;
const uint16_t ALIGN_OFF = 64;           // in DeviceMeta::cal

struct StoredAlign {
  float shaft[3] = {0, 0, 0}, face[3] = {0, 0, 0};
  float roll_spread_deg = 0, table_deg = 0, rolls_deg = 0, shape_deg = 0;
  uint32_t boot = 0, unix_time = 0;
  char head[8] = {0};
};
StoredAlign storedAlign(const AlignResult &r, uint32_t boot, uint32_t unix_time);
void encodeAlign(const StoredAlign &a, uint8_t *out);       // writes ALIGN_BYTES
// False (a unchanged) for an empty blob, another version, or values that can't be a club.
bool decodeAlign(const uint8_t *p, StoredAlign &a);

// The club directions for a swing: the stored calibration if it was made in this head, else the
// head's CAD; none without a head (the bench).
ClubAxes clubAxes(const HeadPose *head, const StoredAlign *cal);

}  // namespace sc
