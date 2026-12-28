// Sensor faults for fault_test.cpp: the board's own sensor code (boardcore/sensorfeed: FIFO
// draining, reset detection and restart) and swing loop run against FakeLsm on a fake clock,
// playing a simulated swing (swing_sim.py) in real time; then the analysis from the ring.
#pragma once
#include <functional>
#include <string>
#include <vector>
#include "../src/boardcore/sensorfeed.h"
#include "../src/swingcore/v2swing.h"
#include "fake_lsm.h"

namespace fs {
using namespace sc;

static bool loadSim(const char *path, std::vector<V2Row> &rows) {
  FILE *f = fopen(path, "r");
  if (!f) return false;
  char line[512];
  while (fgets(line, sizeof line, f)) {
    long v[11];
    if (line[0] == '#' || sscanf(line, "%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld", &v[0], &v[1], &v[2], &v[3], &v[4],
                                 &v[5], &v[6], &v[7], &v[8], &v[9], &v[10]) != 11)
      continue;
    V2Row r;
    r.t_us = (uint32_t)v[0];
    for (int i = 0; i < 3; i++) { r.g[i] = (int16_t)v[1 + i]; r.a[i] = (int16_t)v[4 + i]; r.h[i] = (int16_t)v[7 + i]; }
    rows.push_back(r);
  }
  fclose(f);
  return !rows.empty();
}

struct StrOut : Out {
  std::string s;
  void write(const char *t) override { s += t; }
};

struct Stall { uint64_t at_us; uint32_t ms; bool done; };   // loop() blocked (e.g. a Bluetooth send) for ms

struct Run {
  bool swing = false, stopped = false;
  V2Result R;
  uint32_t resets = 0, fifo_overruns = 0, cap_rows = 0;
  bool cut_short = false;
  std::string usb;
  double t0_us = 0;                    // the capture's first row on the true clock
  double impact_true_us = -1, top_true_us = -1, takeaway_true_us = -1, peak_true_us = -1;
  uint32_t row_mismatch = 0, time_backwards = 0;
  double worst_time_err_us = 0;
  uint32_t max_dt_us = 0;
  std::vector<V2Row> rows;             // the capture, as the analysis read it
  real odr_hz = 0;
};

// The source row at true time t (within tol), or -1.
static long findRow(const std::vector<V2Row> &src, double t, double tol) {
  size_t lo = 0, hi = src.size();
  while (lo < hi) {
    size_t m = (lo + hi) / 2;
    if (src[m].t_us < t) lo = m + 1; else hi = m;
  }
  long best = -1;
  double bd = tol;
  for (long i = (long)lo - 1; i <= (long)lo; i++)
    if (i >= 0 && i < (long)src.size() && std::fabs(src[(size_t)i].t_us - t) <= bd) { bd = std::fabs(src[(size_t)i].t_us - t); best = i; }
  return best;
}

static const real ODR_BOARD = 1920.0f * (1.0f + 0.0013f * 5);   // the sketch's loopConfig() for freq_fine 5

// Plays src through the board's sensor code: a button press at t = 0, loop() every loop_us.
static Run run(const std::vector<V2Row> &src, const std::function<void(FakeLsm &)> &faults,
               std::vector<Stall> stalls = {}, uint32_t loop_us = 1000, uint64_t cancel_at_us = 0) {
  Run out;
  FakeLsm s;
  s.src = src;
  s.tick_ps = lsm::tickPsFromFreqFine(5);           // the parser's count length is right (no clock residual here)
  faults(s);
  lsm::Driver imu(s);
  static std::vector<PackedRow> ring((size_t)(3.5 * 1934));
  static std::vector<real> rate(ring.size());
  LoopConfig cfg;
  cfg.cap.odr_hz = ODR_BOARD;
  StrOut usb;
  SwingLoop L;
  L.begin(ring.data(), (uint32_t)ring.size(), cfg, &usb);
  SensorFeed F;
  static uint8_t fbuf[SensorFeed::BUF_BYTES];
  F.begin(&imu, &L, &s, &usb, fbuf);
  F.setTick(lsm::tickPsFromFreqFine(5));
  L.press(s.millis());
  uint64_t end = src.back().t_us;
  uint64_t ts0 = 0;
  while (s.now_us < end) {
    s.advanceUs(loop_us);
    for (Stall &st : stalls)
      if (!st.done && s.now_us >= st.at_us) { st.done = true; s.advanceUs((uint64_t)st.ms * 1000); }
    if (cancel_at_us && s.now_us >= cancel_at_us) { L.press(s.millis()); cancel_at_us = 0; }   // button: cancel
    LoopEvent e = F.poll(false);
    if (e == EV_SWING) { out.swing = true; break; }
    if (e == EV_STOP_SENSOR) { out.stopped = true; break; }
  }
  out.usb = usb.s;
  out.resets = L.resets();
  out.cut_short = L.cutShort();
  out.fifo_overruns = F.overruns();
  if (!out.swing) return out;
  ts0 = (uint64_t)s.first_row_us;                   // the parser's time 0 = its first row
  float temp;
  F.endCapture(&temp);
  SwingCapture &cap = L.capture();
  out.cap_rows = cap.size();
  for (uint32_t i = 0; i < cap.size(); i++) out.rows.push_back(cap.row(i));
  out.odr_hz = cfg.cap.odr_hz;
  // every captured row must be the source row at its time (true time = parser time + ts0)
  uint32_t prev = 0;
  for (uint32_t i = 0; i < cap.size(); i++) {
    V2Row r = cap.row(i);
    if (i && r.t_us <= prev) out.time_backwards++;
    if (i && r.t_us - prev > out.max_dt_us) out.max_dt_us = r.t_us - prev;
    prev = r.t_us;
    double t = (double)r.t_us + (double)ts0;
    // the source row with these values nearest its time (within 1.5 ms: a restart leaves the timeline off by
    // up to about a sample; the error is measured, not matched away)
    long k0 = findRow(src, t, 1500), k = -1;
    if (k0 >= 0)
      for (long j = std::max(0L, k0 - 4); j <= std::min((long)src.size() - 1, k0 + 4); j++) {
        const V2Row &w = src[(size_t)j];
        bool same = true;
        for (int a = 0; a < 3; a++) same &= w.g[a] == r.g[a] && w.a[a] == r.a[a] && w.h[a] == r.h[a];
        if (same && (k < 0 || std::fabs(w.t_us - t) < std::fabs(src[(size_t)k].t_us - t))) k = j;
      }
    if (k < 0) { out.row_mismatch++; continue; }
    const V2Row &w = src[(size_t)k];
    double err = std::fabs((double)w.t_us - t);
    if (err > out.worst_time_err_us) out.worst_time_err_us = err;
  }
  V2Scales sc_;
  sc_.odr_hz = cfg.cap.odr_hz;
  out.R = analyzeV2(cap, sc_, ClubAxes(), ClubSettings(), rate.data());
  out.t0_us = (double)cap.row(0).t_us + (double)ts0;
  if (out.R.ok) {
    if (out.R.impact >= 0) out.impact_true_us = out.t0_us + out.R.impact_ms * 1000.0;
    if (out.R.top_ms >= 0) out.top_true_us = out.t0_us + out.R.top_ms * 1000.0;
    if (out.R.takeaway_ms >= 0) out.takeaway_true_us = out.t0_us + out.R.takeaway_ms * 1000.0;
  }
  return out;
}

// The same source rows straight into a FIFO parser and the swing loop, as board_test's pipeline
// does (no FIFO, no driver, no fake clock): the reference for the board's own sensor code.
static Run runDirect(const std::vector<V2Row> &src) {
  Run out;
  static std::vector<PackedRow> ring((size_t)(3.5 * 1934));
  static std::vector<real> rate(ring.size());
  LoopConfig cfg;
  cfg.cap.odr_hz = ODR_BOARD;
  StrOut usb;
  SwingLoop L;
  L.begin(ring.data(), (uint32_t)ring.size(), cfg, &usb);
  lsm::FifoParser p;
  p.setTick(lsm::tickPsFromFreqFine(5));
  L.press(0);
  L.poll(0);
  uint8_t enc[28];
  uint32_t t_origin = 0;
  bool first = true;
  for (size_t k = 0; k < src.size() && !out.swing; k++) {
    if (src[k].t_us < 30000) continue;            // the sensor starts after begin()'s 30 ms reset wait
    if (first) { t_origin = src[k].t_us; first = false; }
    lsm::Row sr = {};
    sr.t_us = src[k].t_us - t_origin;
    for (int i = 0; i < 3; i++) { sr.g[i] = src[k].g[i]; sr.a[i] = src[k].a[i]; sr.h[i] = src[k].h[i]; }
    uint32_t n = lsm::encodeRow(sr, (uint8_t)(k & 3), true, enc, lsm::tickPsFromFreqFine(5));
    for (uint32_t o = 0; o < n && !out.swing; o += 7) {
      if (!p.feed(enc + o)) continue;
      V2Row v;
      v.t_us = p.row().t_us;
      for (int i = 0; i < 3; i++) { v.g[i] = p.row().g[i]; v.a[i] = p.row().a[i]; v.h[i] = p.row().h[i]; }
      uint32_t now = (v.t_us + t_origin) / 1000;
      L.row(v, now);
      out.swing = L.poll(now) == EV_SWING;
    }
  }
  if (!out.swing) return out;
  V2Scales sc_;
  sc_.odr_hz = cfg.cap.odr_hz;
  out.cap_rows = L.capture().size();
  out.R = analyzeV2(L.capture(), sc_, ClubAxes(), ClubSettings(), rate.data());
  out.t0_us = (double)L.capture().row(0).t_us + t_origin;
  if (out.R.ok && out.R.impact >= 0) out.impact_true_us = out.t0_us + out.R.impact_ms * 1000.0;
  return out;
}

}  // namespace fs
