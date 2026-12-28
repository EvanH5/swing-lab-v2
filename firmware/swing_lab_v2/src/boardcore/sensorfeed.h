// The board's sensor handling while arming / armed (moved out of the sketch 2026-11-30 so the
// host tests run the board's own code against a fake sensor; no Arduino headers): start the
// sensor, empty its FIFO into the swing loop, restart it when it resets on a jolt, report a
// silent sensor. The sketch only supplies the clock and the text output.
#pragma once
#include <stdint.h>
#include "../sensor/lsm6dsv320x.h"
#include "../swingcore/clockcheck.h"
#include "../swingcore/swingloop.h"

namespace sc {

struct BoardClock {
  virtual uint32_t millis() = 0;
  virtual uint32_t micros() = 0;
  virtual ~BoardClock() {}
};

class SensorFeed {
 public:
  // buf: 64 FIFO words (448 bytes), shared with the sketch's still test and calibration.
  void begin(lsm::Driver *imu, SwingLoop *loop, BoardClock *clk, Out *out, uint8_t *buf) {
    imu_ = imu; loop_ = loop; clk_ = clk; out_ = out; buf_ = buf;
  }
  static const uint16_t BUF_BYTES = 64 * 7;
  void setTick(uint32_t tick_ps) { tick_ps_ = tick_ps; }

  // One pass of the swing loop: while the sensor runs (not in a dry run) empty the FIFO and
  // check the sensor is alive, then poll the swing loop and do what it asks (start the sensor,
  // stop it). Returns the event; EV_SWING = the board analyses and stores the swing next.
  LoopEvent poll(bool dry_run);
  // At the capture, before the analysis: the clock check's second reading and the temperature
  // (-999 if unreadable), then the sensor off.
  void endCapture(float *temp_c);
  // A dry run: counters from now on, nothing read from the sensor.
  void startDryRun() { bus_err0_ = imu_->busErrors(); overruns_ = 0; }

  bool sensorOk() const { return ok_; }                       // the last start worked
  uint32_t busErrors() const { return imu_->busErrors() - bus_err0_; }   // this arming
  uint32_t overruns() const { return overruns_; }             // FIFO overruns this arming
  const ClockCheck &clockCheck() const { return clock_; }
  const lsm::FifoParser &parser() const { return parser_; }

 private:
  void start();
  void drain();
  void checkAlive();
  void silenceReport();
  void say(const char *fmt, ...);

  lsm::Driver *imu_ = nullptr;
  SwingLoop *loop_ = nullptr;
  BoardClock *clk_ = nullptr;
  Out *out_ = nullptr;
  lsm::FifoParser parser_;
  ClockCheck clock_;
  uint32_t tick_ps_ = lsm::TICK_PS_NOMINAL;
  bool ok_ = false;
  bool started_ = false;      // start() has run for this arming: before it the sensor is powered down, which isn't a reset
  uint32_t bus_err0_ = 0, overruns_ = 0;
  uint32_t empty_reads_ = 0, max_level_ = 0, last_row_ms_ = 0;   // FIFO diagnostics for a silent sensor
  uint32_t last_row_us_ = 0, last_row_t_ = 0, last_check_ms_ = 0; // for restarting a sensor that reset
  // the sensor's counter read with the board's clock at every FIFO read: the rows' time at anchor_us_
  uint32_t anchor_t_ = 0, anchor_us_ = 0;
  bool anchor_ok_ = false;
  uint8_t *buf_ = nullptr;
};

}  // namespace sc
