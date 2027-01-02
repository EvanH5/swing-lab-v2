// Raw swing capture in RAM (B7): every row (gyro, low-g, high-g, time) goes into a
// ring; the v1 detector runs on the same rows. When the swing is done (300 ms after
// the peak) the ring freezes, and the capture is trimmed to 1 s before the takeaway
// .. 300 ms after the peak. Rows are packed to 20 bytes (time as a 16-bit delta), so
// 3.5 s at 1.92 kHz = 6720 rows = 134 KB. The buffer belongs to the caller.
#pragma once
#include "config.h"
#include "detector.h"
#include "tempo.h"
#include "v2swing.h"

namespace sc {

struct PackedRow {
  uint16_t dt_us;          // time since the previous row; 65535 = longer: the true step is in the gap table
  int16_t g[3], a[3], h[3];
};

struct CaptureConfig {
  real odr_hz = 1920;
  real gyro_dps_per_lsb = V2_GYRO_MDPS_PER_LSB / 1000;
  real trigger_dps = TRIGGER_DPS;
  uint32_t pre_takeaway_ms = 1000;
  uint32_t post_peak_ms = 300;
};

enum CaptureState : uint8_t { CAP_ARMED = 0, CAP_SWINGING, CAP_DONE };

// After CAP_DONE the capture is also the analysis's row source (analyzeV2 reads the
// ring directly). Times are rebuilt from the 16-bit deltas: in order that's one add per
// row; for a jump, from a time kept every TIDX_STEP rows (at most TIDX_STEP - 1 adds).
class SwingCapture : public RowReader {
 public:
  static const uint32_t TIDX_STEP = 64, TIDX_MAX = 192;   // up to 12288 rows (6.4 s at 1.92 kHz)
  // buf: capacity PackedRows owned by the caller; bias in counts (from arming).
  void begin(PackedRow *buf, uint32_t capacity, const CaptureConfig &cfg, const real bias_counts[3]);
  CaptureState push(const V2Row &r);
  // The sensor stopped mid-swing and couldn't be restarted: end the capture with the rows so far.
  void forceFinish() { if (state_ != CAP_DONE) finish(); }
  CaptureState state() const { return state_; }

  // After CAP_DONE: the trimmed capture as rows (oldest first).
  uint32_t size() const override { return n_out_; }
  V2Row row(uint32_t i) const override;   // i in [0, size())
  bool preShort() const { return pre_short_; }   // takeaway - 1 s was already overwritten
  const Tempo &tempo() const { return tempo_; }
  uint32_t takeawayUs() const { return take_us_; }   // same clock as the rows
  uint32_t peakUs() const { return peak_us_; }
  uint32_t overwritten() const { return dropped_; }
  // Steps longer than 65.535 ms (a sensor restart after a jolt is ~70-110 ms): kept in a small table so
  // the rows after them keep their true times (fault-injection hardening, 2026-11-30). More than
  // GAPS_MAX at once in the ring: the extra ones count 65.535 ms (gapsLost()).
  static const uint8_t GAPS_MAX = 16;
  uint32_t gapsLost() const { return gaps_lost_; }
  uint32_t backwards() const { return backwards_; }   // rows dropped: time not after the previous row

 private:
  void finish();
  uint32_t dtAt(uint32_t abs, uint16_t packed) const;   // a row's true step from the previous one
  struct LongGap { uint32_t abs, dt_us; };
  LongGap gaps_[GAPS_MAX];
  uint8_t gap_n_;
  uint32_t gaps_lost_, backwards_;
  uint32_t pushed_;                     // rows pushed so far = the next row's absolute index
  uint32_t oldest_abs_;                 // absolute index of the oldest row in the ring
  PackedRow *buf_;
  uint32_t cap_, head_, count_, dropped_;
  uint32_t t_first_, t_last_;           // absolute time of the oldest stored row / the last row
  CaptureConfig cfg_;
  Detector det_;
  // The jolts of a strike (STRIKE_STEP_G, v2swing.h): after a real one the gyro reads false turns, so finish() looks for
  // the swing in the profile up to the jolt. The first few are kept: one may be a knock on the way back.
  static const uint8_t JOLTS_MAX = 4;
  void lookForJolt(const V2Row &r, bool whole);
  int16_t h_prev_[3];
  real step_[3];
  uint32_t jolt_bins_[JOLTS_MAX], step_bins_;
  uint8_t jolt_n_, step_left_;
  CaptureState state_;
  Tempo tempo_;
  uint32_t first_out_, n_out_, t_out0_, first_abs_;
  bool pre_short_;
  uint32_t take_us_, peak_us_;
  uint32_t t0_;                         // time of the first row pushed (detector clock = t - t0)
  mutable uint32_t last_i_, last_t_;    // read cursor for row()
  uint32_t tidx_[TIDX_MAX];             // time of row k * TIDX_STEP of the trimmed capture
};

}  // namespace sc
