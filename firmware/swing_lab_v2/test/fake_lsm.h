// A fake LSM6DSV320X on a fake clock, for running the board's own sensor code (src/boardcore/
// sensorfeed) in the host tests with faults injected (2026-11-30). It plays a list of sensor rows
// (true time + counts) in real time: while it is configured (CTRL1 = the swing rate and the FIFO in
// continuous mode) every row whose time has come goes into a 219-word FIFO as 4 words (timestamp,
// gyro, low-g, high-g), the oldest overwritten when it's full (overrun flags set). Its timestamp
// counter runs at its own clock (tick_ps) from 0 at the configuration.
//
// Faults: reset(at, down_ms) = a power dip: registers back to their reset values, the FIFO
// emptied, no answer (reads 0x00) for down_ms; after the board's restart the first row repeats
// the last one before the reset and the gyro rings for ~15 ms (as seen on the bench, test 9).
// garbage(kind, nth, pattern) = the nth read of one kind returns junk once (0xFF, 0x00, random).
#pragma once
#include <array>
#include <cmath>
#include <cstring>
#include <deque>
#include <vector>
#include "../src/boardcore/sensorfeed.h"
#include "../src/sensor/lsm6dsv320x.h"

struct FakeLsm : lsm::Bus, sc::BoardClock {
  // ---- time
  uint64_t now_us = 0;
  uint32_t millis() override { return (uint32_t)(now_us / 1000); }
  uint32_t micros() override { return (uint32_t)now_us; }
  void delayMs(uint32_t ms) override { now_us += (uint64_t)ms * 1000; }
  void advanceUs(uint64_t us) { now_us += us; }

  // ---- what it measures: rows at true times (us since the fake clock's 0)
  std::vector<sc::V2Row> src;
  size_t next = 0;                     // next source row to batch
  uint32_t tick_ps = lsm::TICK_PS_NOMINAL;
  uint8_t freq_fine = 5;
  static const size_t FIFO_WORDS = 219;

  // ---- registers and FIFO
  uint8_t reg[256];
  std::deque<std::array<uint8_t, 7>> fifo;
  bool ovr_now = false, ovr_latched = false;
  bool running = false;                // configured and batching
  uint64_t ts0_us = 0;                 // time the timestamp counter was 0
  uint8_t slot = 0;
  uint32_t overruns = 0, rows_batched = 0, rows_lost = 0;
  int64_t first_row_us = -1;          // true time of the first row batched (the parser's time 0)

  // ---- faults
  struct Reset { uint64_t at_us; uint32_t down_ms; bool done; };
  std::vector<Reset> resets;
  uint64_t down_until = 0;             // no answer until then
  int transient = -1;                  // rows since a restart (-1 = none): stale repeat, then ringing
  bool with_transient = true;
  bool dipped = false;                 // a power dip since the last configuration
  sc::V2Row before_reset = {};
  enum Kind { G_NONE, G_LEVEL, G_DATA, G_WHO, G_CTRL1, G_TS };
  // pattern 0 = 0xFF, 1 = 0x00, 2 = random; 3 / 4 / 5 = one bit flipped in the next timestamp word from the
  // nth data read on (counter bit 11 = ~44 ms / bit 31 / bit 7 = ~2.8 ms); 6 = bit 4 (16 counts, ~0.35 ms)
  struct Garbage { Kind kind; uint32_t nth; int pattern; bool done; };
  std::vector<Garbage> garbage;
  uint32_t reads[6] = {0, 0, 0, 0, 0, 0};
  uint32_t rng = 777;
  uint32_t resets_done = 0;

  FakeLsm() { resetRegs(); }
  uint8_t rnd() { rng = rng * 1103515245u + 12345u; return (uint8_t)(rng >> 16); }

  void resetRegs() {
    uint8_t pin = reg[lsm::PIN_CTRL], ifc = reg[lsm::IF_CFG];
    bool keep = resets_done > 0 || reg[lsm::WHO_AM_I] == lsm::WHO_AM_I_VALUE;
    memset(reg, 0, sizeof reg);
    reg[lsm::WHO_AM_I] = lsm::WHO_AM_I_VALUE;
    reg[lsm::CTRL3] = 0x44;
    reg[lsm::CTRL6] = 0x08;
    reg[lsm::PIN_CTRL] = keep ? pin : 0x23;
    reg[lsm::IF_CFG] = keep ? ifc : 0x00;
    reg[lsm::INTERNAL_FREQ_FINE] = freq_fine;
    fifo.clear();
    ovr_now = ovr_latched = false;
    running = false;
  }

  // The sensor's state at now_us: power dips, and rows batched into the FIFO.
  void update() {
    for (Reset &r : resets)
      if (!r.done && now_us >= r.at_us) {
        r.done = true;
        resets_done++;
        if (next) before_reset = src[next - 1];
        resetRegs();
        down_until = now_us + (uint64_t)r.down_ms * 1000;
        transient = -1;
        dipped = true;
      }
    if (now_us < down_until) { running = false; return; }
    if (!running) {
      // rows that came while it wasn't measuring are lost
      while (next < src.size() && src[next].t_us <= now_us) { next++; rows_lost++; }
      return;
    }
    while (next < src.size() && src[next].t_us <= now_us) {
      sc::V2Row r = src[next++];
      if (transient >= 0 && transient < 32 && with_transient) {   // after a restart (bench test 9, 2026-11-27)
        static const double dir[3] = {0.45, 0.33, 0.83};
        for (int i = 0; i < 3; i++) {
          double ring = 21400.0 * std::exp(-(transient - 2) / 8.0) * std::sin(2 * M_PI * (transient - 2) / 5.0) * dir[i];
          double g = transient == 0 ? before_reset.g[i] : transient < 3 ? 0 : r.g[i] * (transient / 32.0) + ring;
          r.g[i] = (int16_t)std::max(-32768.0, std::min(32767.0, g));
        }
        if (transient == 0)
          for (int i = 0; i < 3; i++) { r.a[i] = before_reset.a[i]; r.h[i] = before_reset.h[i]; }
      }
      if (transient >= 0) transient++;
      lsm::Row sr = {};
      sr.t_us = (uint32_t)(r.t_us - ts0_us);          // the sensor's own counter, from 0 at the configuration
      for (int i = 0; i < 3; i++) { sr.g[i] = r.g[i]; sr.a[i] = r.a[i]; sr.h[i] = r.h[i]; }
      uint8_t enc[28];
      uint32_t n = lsm::encodeRow(sr, slot, true, enc, tick_ps);
      slot = (uint8_t)((slot + 1) & 3);
      for (uint32_t o = 0; o < n; o += 7) {
        if (fifo.size() == FIFO_WORDS) { fifo.pop_front(); ovr_now = ovr_latched = true; overruns++; }
        std::array<uint8_t, 7> w;
        memcpy(w.data(), enc + o, 7);
        fifo.push_back(w);
      }
      if (first_row_us < 0) first_row_us = r.t_us;
      rows_batched++;
    }
  }

  bool junk(Kind k, uint8_t *b, uint16_t n) {
    reads[k]++;
    for (Garbage &g : garbage)
      if (!g.done && g.kind == k && g.pattern >= 3 && reads[k] >= g.nth && (b[0] >> 3) == lsm::TAG_TS) {
        g.done = true;
        if (g.pattern == 3) b[2] ^= 0x08; else if (g.pattern == 5) b[1] ^= 0x80; else if (g.pattern == 6) b[1] ^= 0x10;
        else b[4] ^= 0x80;
        return true;
      }
    for (Garbage &g : garbage)
      if (!g.done && g.kind == k && g.pattern < 3 && reads[k] == g.nth) {
        g.done = true;
        for (uint16_t i = 0; i < n; i++) b[i] = g.pattern == 0 ? 0xFF : g.pattern == 1 ? 0x00 : rnd();
        return true;
      }
    return false;
  }

  bool read(uint8_t r, uint8_t *b, uint16_t n) override {
    update();
    if (now_us < down_until) { memset(b, 0, n); return true; }    // no answer: MISO reads 0
    if (r == lsm::FIFO_DATA_OUT_TAG && n == 7) {
      if (fifo.empty()) memset(b, 0, 7);
      else { memcpy(b, fifo.front().data(), 7); fifo.pop_front(); ovr_now = false; }
      junk(G_DATA, b, n);
      return true;
    }
    if (r == lsm::FIFO_STATUS1) {
      uint16_t c = (uint16_t)fifo.size();
      b[0] = (uint8_t)c;
      if (n > 1) b[1] = (uint8_t)(((c >> 8) & 1) | (ovr_now ? 0x40 : 0) | (ovr_latched ? 0x08 : 0));
      if (n > 1) ovr_latched = false;
      junk(G_LEVEL, b, n);
      return true;
    }
    if (r == lsm::TIMESTAMP0 && n == 4) {
      uint32_t t = running ? (uint32_t)((now_us - ts0_us) * 1000000ull / tick_ps) : 0;
      memcpy(b, &t, 4);
      junk(G_TS, b, n);
      return true;
    }
    if (r == lsm::OUT_TEMP_L && n == 2) { b[0] = 0; b[1] = 0; return true; }   // 25 C
    for (uint16_t i = 0; i < n; i++) b[i] = reg[(uint8_t)(r + i)];
    if (r == lsm::WHO_AM_I) junk(G_WHO, b, n);
    if (r == lsm::CTRL1) junk(G_CTRL1, b, n);
    return true;
  }

  bool write(uint8_t r, uint8_t v) override {
    update();
    if (now_us < down_until) return true;                          // nobody listening
    if (r == lsm::CTRL3 && (v & 0x01)) { resetRegs(); return true; }   // software reset
    reg[r] = v;
    bool cfg = reg[lsm::CTRL1] == (uint8_t)lsm::Config().odr && (reg[lsm::FIFO_CTRL4] & 0x07) == lsm::FIFO_MODE_CONTINUOUS;
    if (cfg && !running) {
      running = true;
      ts0_us = now_us;
      fifo.clear();
      if (dipped) { transient = 0; dipped = false; }                // restarted after a power dip
      while (next < src.size() && src[next].t_us <= now_us) { next++; rows_lost++; }
    }
    if (!cfg && running) running = false;
    return true;
  }
};
