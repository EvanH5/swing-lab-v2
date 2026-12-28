#include "sensorfeed.h"
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

namespace sc {

// Lines end in \r\n, as Serial.println() ended them when this code was in the sketch.
void SensorFeed::say(const char *fmt, ...) {
  if (!out_) return;
  char line[200];
  va_list ap;
  va_start(ap, fmt);
  vsnprintf(line, sizeof line - 2, fmt, ap);
  va_end(ap);
  char *p = line;
  for (char *nl; (nl = strchr(p, '\n')) != nullptr; p = nl + 1) {
    *nl = 0;
    out_->write(p);
    out_->write("\r\n");
  }
  if (*p) out_->write(p);
}

LoopEvent SensorFeed::poll(bool dry_run) {
  if (started_ && loop_->sensorOn() && !dry_run) { drain(); checkAlive(); }
  LoopEvent e = loop_->poll(clk_->millis());
  switch (e) {
    case EV_START_SENSOR:
      start();
      started_ = true;                                 // also if it failed: checkAlive() tries again
      break;
    case EV_STOP_SENSOR:
      started_ = false;
      if (loop_->stopReason() == STOP_NO_DATA) silenceReport();
      imu_->powerDown();
      if (loop_->stopReason() == STOP_CANCELLED)       // v1 printed its health counters here
        say("# bus_read_failures: %lu\n# timing_overruns: %lu\n", (unsigned long)busErrors(), (unsigned long)overruns_);
      break;
    default: break;
  }
  return e;
}

void SensorFeed::start() {
  lsm::Status st = imu_->begin(lsm::Config());      // reset: empty FIFO, swing configuration
  ok_ = st == lsm::OK;
  if (!ok_) { say("# sensor: %s\n", lsm::statusText(st)); return; }   // the loop times out
  parser_.reset();
  parser_.setTick(tick_ps_);
  parser_.setStrict(true);
  anchor_ok_ = false;
  uint32_t ticks;
  if (imu_->readTimestamp(&ticks)) clock_.start(ticks, clk_->micros());
  bus_err0_ = imu_->busErrors();
  overruns_ = 0;
  empty_reads_ = max_level_ = 0;
  last_row_ms_ = last_check_ms_ = clk_->millis();
  last_row_us_ = clk_->micros();
  last_row_t_ = 0;
}

// Sensor reset recovery (user, 2026-11-26). A jolt can drop the sensor's power for an instant on the
// breadboard (bench test 9: every hit reset it; CTRL1 read 0x00 afterwards). A row comes every
// 0.52 ms, so 15 ms without one is checked: still configured = just a pause; reset (CTRL1 not the
// swing setting) or not answering = start it again at once (~35 ms) and carry the rows' timeline on
// across the gap. If it can't be restarted, the swing loop's 1 s rule ends the arming (or keeps a
// swing in progress up to that moment).
void SensorFeed::checkAlive() {
  uint32_t now = clk_->millis();
  if (now - last_row_ms_ < 15 || now - last_check_ms_ < 20) return;
  last_check_ms_ = now;
  uint8_t who = 0, c1 = 0;
  imu_->readRegister(lsm::WHO_AM_I, &who);
  imu_->readRegister(lsm::CTRL1, &c1);
  if (who == lsm::WHO_AM_I_VALUE && c1 == (uint8_t)lsm::Config().odr) return;   // configured: just quiet
  uint32_t silent_ms = now - last_row_ms_;
  if (imu_->begin(lsm::Config()) != lsm::OK) return;          // still down: try again in 20 ms
  // carry the rows' timeline on across the gap: the sensor's restarted counter is anchored to the
  // board's clock with one TIMESTAMP read (the rows after it get their true times)
  // the rows' time now: from the last counter/clock pair (exact), else from the last row read
  uint32_t ticks = 0;
  bool got = imu_->readTimestamp(&ticks);
  uint32_t now_us = clk_->micros();
  uint32_t at = anchor_ok_ ? anchor_t_ + (now_us - anchor_us_) : last_row_t_ + (now_us - last_row_us_);
  // a freshly restarted counter reads small: anything else is a bad read, and the parser then takes
  // the first timestamp as it comes (rebase)
  if (got && (uint64_t)ticks * tick_ps_ < 100000000000ull) parser_.rebaseAt(at, ticks);
  else parser_.rebase(at);
  last_row_t_ = at;                                    // the timeline's "now", for the step limit and a next restart
  last_row_us_ = now_us;
  anchor_ok_ = false;
  loop_->sensorRestarted(clk_->millis());
  last_row_ms_ = clk_->millis();
  say("# sensor restarted: it reset (CTRL1 0x%X, WHO_AM_I 0x%X) after %lu ms without data; restarts this arming: %lu\n",
      c1, who, (unsigned long)silent_ms, (unsigned long)loop_->resets());
}

// The sensor went silent while arming or armed ("Timed out - no data from the sensor"): what it
// looks like now, before it's powered down. Bench test 9 (2026-11-26) hit this twice while the
// breadboard was being twisted. Reading it: WHO_AM_I 0x00/0xFF = the SPI read line is open (a data
// wire); CTRL1 0x00 = the sensor reset (power or ground dropped); CTRL1 0x0A with a full FIFO = the
// board stopped reading it (firmware); CTRL1 0x0A with an empty FIFO = it stopped measuring.
void SensorFeed::silenceReport() {
  uint8_t who = 0, c1 = 0, f1 = 0, f2 = 0;
  imu_->readRegister(lsm::WHO_AM_I, &who);
  imu_->readRegister(lsm::CTRL1, &c1);
  imu_->readRegister(lsm::FIFO_STATUS1, &f1);
  imu_->readRegister(lsm::FIFO_STATUS2, &f2);
  const lsm::FifoStats &ps = parser_.stats();
  say("# sensor after the silence: WHO_AM_I 0x%X, CTRL1 0x%X (0xA = still set up), FIFO level %u status2 0x%X\n", who, c1,
      (unsigned)(uint16_t)(f1 | ((f2 & 1) << 8)), f2);
  say("# fifo reads: rows %lu, words %lu, unknown tags %lu, empty reads %lu, largest level %lu, overruns %lu, last row %lu ms ago\n",
      (unsigned long)ps.rows, (unsigned long)ps.words, (unsigned long)ps.unknown_tags, (unsigned long)empty_reads_,
      (unsigned long)max_level_, (unsigned long)overruns_, (unsigned long)(clk_->millis() - last_row_ms_));
}

// Empties the FIFO into the swing loop. At 1.92 kHz the 1.5 KB FIFO lasts ~28 ms; loop()
// comes round much faster than that (nothing in it blocks while armed).
void SensorFeed::drain() {
  uint16_t level = 0;
  bool ovr = false;
  if (!imu_->fifoLevel(&level, &ovr)) return;
  // the oldest words were overwritten: the next row may be partial, and the timestamps jump
  if (ovr) { overruns_++; parser_.resync(); }
  // after an overrun or a restart a timestamp may step no further than the board's own clock moved since
  // the last row it took (+ 5 ms)
  parser_.setMaxStep((uint32_t)((uint64_t)(clk_->micros() - last_row_us_ + 5000) * 1000000u / tick_ps_) + 48);
  if (level == 0) empty_reads_++;
  if (level > max_level_) max_level_ = level;
  bool got_rows = false;
  while (level > 0 && loop_->sensorOn()) {
    uint16_t n = level > 64 ? 64 : level;
    if (!imu_->readFifo(buf_, n)) break;
    uint32_t now = clk_->millis();
    for (uint16_t i = 0; i < n; i++) {
      if (!parser_.feed(buf_ + 7u * i)) continue;
      got_rows = true;
      last_row_ms_ = now;
      last_row_us_ = clk_->micros();
      last_row_t_ = parser_.row().t_us;
      const lsm::Row &pr = parser_.row();
      V2Row r;
      r.t_us = pr.t_us;
      for (int a = 0; a < 3; a++) { r.g[a] = pr.g[a]; r.a[a] = pr.a[a]; r.h[a] = pr.h[a]; }
      loop_->row(r, now);
    }
    level -= n;
  }
  // the sensor's counter and the board's clock together: where the rows' timeline is now. Only after a
  // read that brought rows, and only if the counter sits just after the last row (a sensor that has just
  // reset reads 0 or junk)
  uint32_t ticks;
  if (got_rows && loop_->sensorOn() && imu_->readTimestamp(&ticks)) {
    uint32_t us = clk_->micros(), t;
    if (parser_.timeOf(ticks, &t) && (int32_t)(t - last_row_t_) >= 0 && t - last_row_t_ < 100000) {
      anchor_t_ = t;
      anchor_us_ = us;
      anchor_ok_ = true;
    }
  }
}

void SensorFeed::endCapture(float *temp_c) {
  started_ = false;
  uint32_t ticks;
  if (imu_->readTimestamp(&ticks)) clock_.sample(ticks, clk_->micros());
  if (!imu_->readTemperature(temp_c)) *temp_c = -999;
  imu_->powerDown();
}

}  // namespace sc
