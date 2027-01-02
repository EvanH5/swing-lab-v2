// swing_lab_v2.ino - prototype v2.0 firmware
// Seeed XIAO nRF52840 + ST LSM6DSV320X (STEVAL-MKI251A, SPI) + 200 mAh LiPo
//
// Stage: bench (G1, 2026-11-26). Sensor, flash, Bluetooth, battery, LED, self-test, still
// test and accel calibration checked on the bench board. 0.4.0 adds the swing loop: button
// (or Bluetooth ARM, or 'a' over USB) -> "hold still" (1.5 s + 0.5 s still check) -> armed
// -> FIFO -> 3.5 s capture ring -> analysis read straight from the ring -> USB report + raw
// block -> stored record in flash -> Bluetooth. Every piece of it except the pins is in
// src/swingcore/ and tested on the Mac (test/run_tests.py, section 13 runs the whole
// pipeline on simulated swings and replays it through the loggers).
//
// Build: arduino-cli compile --fqbn Seeeduino:nrf52:xiaonRF52840 firmware/swing_lab_v2

#include <malloc.h>
#include <Adafruit_TinyUSB.h>   // Serial on the Seeed nRF52 core needs this
#include "src/swingcore/detector.h"
#include "src/swingcore/tempo.h"
#include "src/swingcore/record.h"
#include "src/swingcore/link.h"
#include "src/swingcore/store.h"
#include "src/swingcore/power.h"
#include "src/swingcore/stilltest.h"
#include "src/swingcore/accelcal.h"
#include "src/swingcore/aligncal.h"
#include "src/swingcore/swingloop.h"
#include "src/swingcore/clockcheck.h"
#include "src/swingcore/sleep.h"
#include "src/swingcore/synthswing.h"
#include "src/sensor/fifo.h"
#include "src/boardcore/sensorfeed.h"
#include "src/boardcore/swingsave.h"
#include "src/hw/spi_bus.h"
#include "src/hw/power_hw.h"
#include "src/hw/qspi_flash.h"
#include "src/hw/ble_link.h"
#include "src/hw/hang_hw.h"

#define FW_NAME "swing_lab_v2 0.9.7"
static const char *FW_VERSION = FW_NAME " (swing loop on the board; deep sleep with button wake; idle CPU sleeps between loops; "
                                        "fault-hardened: power cuts, sensor resets, Bluetooth drop-outs; knows the v2.2 head, alignment calibration; "
                                        "bridges or withholds what a sensor gap hides; restarts itself if it hangs)";

static SpiBus imuBus;
static lsm::Driver imu(imuBus);
static QspiFlash qspi;
static sc::SwingStore store;
static sc::Link link;
static BleLink ble;
static sc::BatteryMonitor battery;
static bool sensorOk = false, flashOk = false;
static sc::LedCode ledCode = sc::LED_BOOT;

// ---- swing loop (G1). RAM: the 3.5 s ring (135 KB) and the analysis's rate array (27 KB,
// then the report text) are the only big buffers; the analysis reads the rows in place.
static const uint32_t RING_ROWS = 6770;          // 3.5 s at 1934 Hz (the bench board's real rate)
static sc::PackedRow ring[RING_ROWS];
static float rateBuf[RING_ROWS];
static sc::SwingLoop swingLoop;
static sc::Button button(30);
static int8_t freqFine = 0;                      // INTERNAL_FREQ_FINE (bench board: 5)
static uint32_t tickPs = lsm::TICK_PS_NOMINAL;   // timestamp count length from it
static uint32_t swingNo = 0;
// The sensor while arming / armed: FIFO draining, restart after a reset, silence report
// (src/boardcore/sensorfeed, host-tested against a fake sensor in test/fault_test).
struct ArduinoClock : sc::BoardClock {
  uint32_t millis() override { return ::millis(); }
  uint32_t micros() override { return ::micros(); }
};
static ArduinoClock boardClock;
static sc::SensorFeed feed;
static bool dryRun = false;                      // 'S': a synthetic swing, the sensor isn't used

// ---- sleep (no power switch: deep sleep, the button wakes it = a restart)
static sc::SleepPolicy sleepPolicy;
static uint32_t linkRequests = 0;

struct SerialOut : sc::Out {
  void write(const char *s) override { Serial.print(s); hangWatch.feed(millis()); }
};
static SerialOut usbOut;

// What the protocol needs from the board.
class Host : public sc::LinkHost {
 public:
  bool notify(sc::LinkChannel ch, const uint8_t *p, uint16_t n) override {
    bool ok = ble.notify(ch, p, n);
    if (ok) hangWatch.feed(::millis());   // a whole swing goes out in one pump(): slow over a weak link, but alive
    return ok;
  }
  uint32_t millis() override { return ::millis(); }
  uint16_t maxNotify() override { return ble.maxNotify(); }
  sc::DeviceState state() override {
    if (!sensorOk || !flashOk) return sc::DEV_ERROR;
    switch (swingLoop.state()) {
      case sc::LOOP_SETTLE: case sc::LOOP_STILL: return sc::DEV_ARMED;
      case sc::LOOP_ARMED: return swingLoop.swinging() ? sc::DEV_SWINGING : sc::DEV_ARMED;
      case sc::LOOP_BUSY: return sc::DEV_SAVING;
      default: return sc::DEV_IDLE;
    }
  }
  uint8_t batteryPct() override { return battery.pct(); }
  uint16_t batteryMv() override { return battery.mv(); }
  uint8_t flags() override {
    return (battery.charging() ? sc::ST_CHARGING : 0) | (battery.low() ? sc::ST_LOW_BATTERY : 0) |
           (sensorOk ? 0 : sc::ST_SENSOR_ERR) | (flashOk ? 0 : sc::ST_FLASH_ERR) | (battery.fault() ? sc::ST_BATT_FAULT : 0);
  }
  bool arm() override;      // Bluetooth ARM / CANCEL (called from link.pump(), not the radio callback)
  // no record chunks while the sensor runs: a blocked send (up to 100 ms) would overflow its 28 ms FIFO
  bool busy() override { return swingLoop.sensorOn(); }
  bool cancel() override;
  // Bluetooth SLEEP: the Mac or phone program is closing (user, 2026-11-26). Refused on USB power.
  bool sleepRequest() override {
    if (usbPowered()) return false;
    sleepPolicy.programClosed(::millis());
    return true;
  }
};
static Host host;

static void sensorInit() {
  lsm::Config cfg;
  lsm::Status st = imu.begin(cfg);
  sensorOk = st == lsm::OK;
  Serial.print(F("# WHO_AM_I=0x")); Serial.println(imu.whoAmI(), HEX);   // 0x73 expected
  Serial.print(F("# sensor: ")); Serial.println(lsm::statusText(st));
  if (sensorOk && imu.readFreqFine(&freqFine)) tickPs = lsm::tickPsFromFreqFine(freqFine);
  feed.setTick(tickPs);
  if (sensorOk) imu.powerDown();     // runs only while arming / armed / testing
}

// 'x': the sensor's built-in self-test of all three sensors (datasheet limits), then the
// swing configuration again. The board must lie still (~1 s).
static void printSelfTestPart(const __FlashStringHelper *name, const lsm::SelfTestPart &p, const char *unit) {
  Serial.print(F("# ")); Serial.print(name); Serial.print(F(": "));
  if (!p.ran) { Serial.println(F("FAIL (no data from the sensor)")); return; }
  Serial.print(p.pass ? F("PASS") : F("FAIL"));
  Serial.print(F("  x ")); Serial.print(p.change[0], 0);
  Serial.print(F("  y ")); Serial.print(p.change[1], 0);
  Serial.print(F("  z ")); Serial.print(p.change[2], 0);
  Serial.print(F(" ")); Serial.print(unit);
  Serial.print(F("  (pass ")); Serial.print(p.lo, 0); Serial.print(F("-")); Serial.print(p.hi, 0);
  Serial.println(F(")"));
}

static void sensorSelfTest() {
  Serial.println(F("# sensor self-test: keep the board still..."));
  lsm::SelfTestResult r;
  imu.selfTest(&r);
  printSelfTestPart(F("low-g accel"), r.xl, "mg");
  printSelfTestPart(F("gyro       "), r.gyro, "dps");
  printSelfTestPart(F("high-g accel"), r.hg, "mg");
  Serial.println(r.pass() ? F("# sensor self-test: PASS") : F("# sensor self-test: FAIL (repeat with the board still)"));
  sensorInit();                  // back to the swing configuration
}

// 'n' (20 s, like v1) and 'N' (5 min): still test (bench test 4). The sensor runs in the
// swing configuration (1.92 kHz, +/-4000 dps, +/-16 g, +/-320 g) and is read through the
// FIFO like the swing loop will be, so the test also checks timing: FIFO overruns and gaps
// between sample timestamps. Prints a STATIC block that logger/session_logger.py saves:
// 2 s windows (means + temperature), then the whole-test mean and noise per axis.
// Any key stops it early.
static uint8_t fifoBuf[sc::SensorFeed::BUF_BYTES];   // FIFO reads: still test, calibration, swing loop (feed)

static void stillTest(uint32_t seconds) {
  const uint32_t SETTLE_MS = 500, WIN_MS = 2000;
  const float G_DPS = lsm::GYRO_MDPS_PER_LSB_4000 / 1000.0f;
  const float XL_G = lsm::XL_MG_PER_LSB_16 / 1000.0f, HG_G = lsm::HG_MG_PER_LSB_320 / 1000.0f;
  Serial.println(F("STATIC_BEGIN"));
  Serial.println(F("# fw: " FW_NAME));             // statics.csv gets the firmware; the Swing Lab knows the board
  Serial.print(F("# Keep the board completely still for ")); Serial.print(seconds); Serial.println(F(" s (any key stops)."));
  lsm::Status st = imu.begin(lsm::Config());      // reset: empties the FIFO, swing configuration
  if (st != lsm::OK) {
    Serial.print(F("# sensor: ")); Serial.println(lsm::statusText(st));
    Serial.println(F("STATIC_END"));
    sensorOk = false;
    return;
  }
  Serial.println(F("window,gx_dps,gy_dps,gz_dps,ax_g,ay_g,az_g,hx_g,hy_g,hz_g,temp_c,samples"));
  while (Serial.available()) Serial.read();
  lsm::FifoParser parser;
  parser.setTick(tickPs);                        // the sensor's clock, corrected with freq_fine
  sc::StillStats total, win;
  uint32_t overruns = 0, busErr0 = imu.busErrors(), window = 0;
  float temp0 = 0, temp = 0, firstWin[3] = {0, 0, 0}, lastWin[3] = {0, 0, 0};
  bool haveTemp = false;                         // (isnan() is unreliable with this core's fast-math flags)
  uint32_t us0 = 0, us1 = 0;                     // board clock at the first and last sample taken
  uint32_t t0 = millis(), tStart = t0 + SETTLE_MS, tEnd = tStart + seconds * 1000UL, tWin = tStart + WIN_MS;
  bool stopped = false;
  auto take = [&]() {
    const lsm::Row &r = parser.row();
    if ((int32_t)(millis() - tStart) < 0) return;  // filters settling after the reset
    us1 = micros();
    if (total.count() == 0) us0 = us1;
    total.add(r.t_us, r.g, r.a, r.h);
    win.add(r.t_us, r.g, r.a, r.h);
  };
  while ((int32_t)(millis() - tEnd) < 0) {
    hangWatch.feed(millis());
    uint16_t level = 0; bool ovr = false;
    if (imu.fifoLevel(&level, &ovr)) {
      if (ovr) overruns++;
      while (level > 0) {
        uint16_t n = level > 64 ? 64 : level;
        if (!imu.readFifo(fifoBuf, n)) break;
        for (uint16_t i = 0; i < n; i++)
          if (parser.feed(fifoBuf + 7u * i)) take();
        level -= n;
      }
    }
    if ((int32_t)(millis() - tWin) >= 0) {        // close a 2 s window
      tWin += WIN_MS;
      if (imu.readTemperature(&temp) && !haveTemp) { temp0 = temp; haveTemp = true; }
      if (win.count() > 0) {
        window++;
        for (int a = 0; a < 3; a++) {
          lastWin[a] = win.mean(sc::StillStats::GYRO, a) * G_DPS;
          if (window == 1) firstWin[a] = lastWin[a];
        }
        Serial.print(window);
        for (int a = 0; a < 3; a++) { Serial.print(','); Serial.print(lastWin[a], 3); }
        for (int a = 0; a < 3; a++) { Serial.print(','); Serial.print(win.mean(sc::StillStats::XL, a) * XL_G, 4); }
        for (int a = 0; a < 3; a++) { Serial.print(','); Serial.print(win.mean(sc::StillStats::HG, a) * HG_G, 3); }
        Serial.print(','); Serial.print(temp, 2);
        Serial.print(','); Serial.println(win.count());
      }
      win.reset();
    }
    if (Serial.available()) {                       // a key stops it; line endings don't
      int k = Serial.read();
      if (k != '\n' && k != '\r') { stopped = true; break; }
    }
  }
  while (Serial.available()) Serial.read();
  uint32_t n = total.count();
  if (n < 2) {
    Serial.println(F("# no data - the FIFO stayed empty"));
    Serial.println(F("STATIC_END"));
    return;
  }
  auto print3 = [&](const __FlashStringHelper *key, sc::StillStats::Ch c, bool sd, float scale, int dec) {
    Serial.print(F("# ")); Serial.print(key); Serial.print(F(": "));
    for (int a = 0; a < 3; a++) {
      if (a) Serial.print(F(", "));
      Serial.print((sd ? total.sd(c, a) : total.mean(c, a)) * scale, dec);
    }
    Serial.println();
  };
  if (stopped) Serial.println(F("# stopped early by a key"));
  Serial.print(F("# samples: ")); Serial.println(n);
  print3(F("gyro_mean_dps"), sc::StillStats::GYRO, false, G_DPS, 3);
  print3(F("gyro_noise_std_dps"), sc::StillStats::GYRO, true, G_DPS, 3);
  print3(F("accel_mean_g"), sc::StillStats::XL, false, XL_G, 4);
  print3(F("accel_noise_std_mg"), sc::StillStats::XL, true, XL_G * 1000.0f, 2);
  print3(F("hg_mean_g"), sc::StillStats::HG, false, HG_G, 3);
  print3(F("hg_noise_std_mg"), sc::StillStats::HG, true, HG_G * 1000.0f, 1);
  Serial.print(F("# gyro_drift_dps: "));
  for (int a = 0; a < 3; a++) { if (a) Serial.print(F(", ")); Serial.print(lastWin[a] - firstWin[a], 3); }
  Serial.println(F("  (last 2 s window - first)"));
  Serial.print(F("# temp_start_c: ")); Serial.println(temp0, 2);
  Serial.print(F("# temp_end_c: ")); Serial.println(temp, 2);
  // The sample rate by the board's crystal (the truth, +/-20 ppm) and by the sensor's own clock
  // at the nominal 21.7 us per timestamp count; INTERNAL_FREQ_FINE is the chip's own estimate
  // of its clock error (0.13 % per step), which tsUsPerTick() applies.
  int8_t ff = 0;
  imu.readFreqFine(&ff);
  Serial.print(F("# rate_hz: ")); Serial.println(us1 > us0 ? (double)(n - 1) * 1e6 / (double)(us1 - us0) : 0.0, 1);
  Serial.print(F("# rate_sensor_clock_hz: ")); Serial.print(total.rateHz(), 1);
  Serial.println(F("  (timestamps corrected with freq_fine)"));
  Serial.print(F("# freq_fine: ")); Serial.print(ff);
  Serial.print(F("  (timestamp count ")); Serial.print(lsm::tsUsPerTick(ff), 3); Serial.println(F(" us)"));
  Serial.print(F("# fifo_overruns: ")); Serial.println(overruns);
  Serial.print(F("# timestamp_gaps: ")); Serial.println(total.gaps());
  Serial.print(F("# max_step_us: ")); Serial.println(total.maxStepUs());
  Serial.print(F("# incomplete_rows: ")); Serial.println(parser.stats().incomplete_rows);
  Serial.print(F("# missing_timestamps: ")); Serial.println(parser.stats().missing_ts);
  Serial.print(F("# bus_errors: ")); Serial.println(imu.busErrors() - busErr0);
  Serial.println(F("STATIC_END"));
  imu.powerDown();
}

// ---------------------------------------------------------------- accel calibration (bench test 6)
// K: guided 6-position calibration. For each position the board waits for m, lets the
// desk settle, then averages 4 s and refuses the position if it moved. f fits offset + scale
// per axis (swingcore/accelcal, same model as analysis/accel_calibration.py) and saves it in
// the flash meta sector; q quits without saving. k shows what is stored.
static const uint8_t CAL_MAX_POS = 12;

static void printCal(const sc::StoredCal &c) {
  Serial.print(F("# xl_offset_g: "));
  for (int a = 0; a < 3; a++) { if (a) Serial.print(F(", ")); Serial.print(c.xl_offset_g[a], 4); }
  Serial.print(F("\n# xl_scale: "));
  for (int a = 0; a < 3; a++) { if (a) Serial.print(F(", ")); Serial.print(c.xl_scale[a], 4); }
  Serial.print(F("\n# hg_offset_g: "));
  for (int a = 0; a < 3; a++) { if (a) Serial.print(F(", ")); Serial.print(c.hg_offset_g[a], 3); }
  Serial.print(F("  (high-g minus low-g)\n# fit: ")); Serial.print(c.positions);
  Serial.print(F(" positions, |g| error rms ")); Serial.print(c.rms_g * 1000.0f, 2);
  Serial.print(F(" mg, max ")); Serial.print(c.max_g * 1000.0f, 2);
  Serial.print(F(" mg; ")); Serial.print(c.temp_c, 1); Serial.print(F(" C; saved at boot ")); Serial.println(c.boot);
}

static void showCal() {
  sc::StoredCal c;
  if (!flashOk) { Serial.println(F("# accel cal: flash not available")); return; }
  if (!sc::decodeCal(store.meta().cal, sizeof(store.meta().cal), c)) {
    Serial.println(F("# accel cal: none stored (K to calibrate)"));
    return;
  }
  Serial.println(F("# accel cal (stored): corrected = (raw - offset) / scale"));
  printCal(c);
}

// Waits for one key and returns it. Line endings are skipped: the serial monitor may send the
// Enter after a command a moment later, and it must not start a measurement. The cable pulled out, or
// 10 min without a key, counts as q: the club has no power switch, and loop() (button, sleep) waits for us.
static const uint32_t KEY_TIMEOUT_MS = 600000;
static int waitKey() {
  uint32_t t0 = millis();
  for (;;) {
    while (!Serial.available()) {
      if (!usbPowered() || millis() - t0 > KEY_TIMEOUT_MS) return 'q';
      hangWatch.feed(millis());
      ble.service();
      delay(5);
    }
    int k = Serial.read();
    if (k != '\r' && k != '\n' && k != ' ') return k;
  }
}

// Starts the sensor and hands every row of measure_ms (after settle_ms) to take. False: no sensor.
// (In a struct: the Arduino builder writes broken prototypes for free function templates.)
struct SensorRows {
template <typename Take>
static bool read(uint32_t settle_ms, uint32_t measure_ms, uint32_t *overruns, Take take, bool until_key = false) {
  if (imu.begin(lsm::Config()) != lsm::OK) { Serial.println(F("# sensor error")); sensorOk = false; return false; }
  lsm::FifoParser parser;
  parser.setTick(tickPs);
  uint32_t tStart = millis() + settle_ms, tEnd = tStart + measure_ms;
  while ((int32_t)(millis() - tEnd) < 0) {
    hangWatch.feed(millis());
    if (until_key && (!usbPowered() || Serial.available())) break;
    uint16_t level = 0; bool ovr = false;
    if (!imu.fifoLevel(&level, &ovr)) continue;
    if (ovr) (*overruns)++;
    while (level > 0) {
      uint16_t n = level > 64 ? 64 : level;
      if (!imu.readFifo(fifoBuf, n)) break;
      for (uint16_t i = 0; i < n; i++)
        if (parser.feed(fifoBuf + 7u * i) && (int32_t)(millis() - tStart) >= 0) take(parser.row());
      level -= n;
    }
  }
  return true;
}
};

// Averages one still position (gyro: its mean too, dps). Returns false (and says why) if it moved or
// the sensor failed.
static bool measurePosition(float xl[3], float hg[3], float *temp, float *gyro = nullptr) {
  const uint32_t SETTLE_MS = 2000, MEASURE_MS = 4000;   // settle: the key press shakes the desk
  const float G_DPS = lsm::GYRO_MDPS_PER_LSB_4000 / 1000.0f;
  const float XL_G = lsm::XL_MG_PER_LSB_16 / 1000.0f, HG_G = lsm::HG_MG_PER_LSB_320 / 1000.0f;
  sc::StillStats st;
  uint32_t overruns = 0;
  if (!SensorRows::read(SETTLE_MS, MEASURE_MS, &overruns, [&](const lsm::Row &r) { st.add(r.t_us, r.g, r.a, r.h); })) return false;
  if (!imu.readTemperature(temp)) *temp = 0;
  if (st.count() < 1000 || overruns) { Serial.println(F("# too few samples - try again")); return false; }
  float gsd = 0, xsd = 0;
  for (int a = 0; a < 3; a++) {
    xl[a] = st.mean(sc::StillStats::XL, a) * XL_G;
    hg[a] = st.mean(sc::StillStats::HG, a) * HG_G;
    if (gyro) gyro[a] = st.mean(sc::StillStats::GYRO, a) * G_DPS;
    float g = st.sd(sc::StillStats::GYRO, a) * G_DPS, x = st.sd(sc::StillStats::XL, a) * XL_G * 1000.0f;
    if (g > gsd) gsd = g;
    if (x > xsd) xsd = x;
  }
  // Still noise is 0.10 dps and 1.4-1.7 mg (bench_04); anything well above that moved.
  if (gsd > 0.3f || xsd > 4.0f) {
    Serial.print(F("# it moved (gyro sd ")); Serial.print(gsd, 2); Serial.print(F(" dps, accel sd "));
    Serial.print(xsd, 1); Serial.println(F(" mg) - steady it, hands off, and measure again"));
    return false;
  }
  return true;
}

// One part of the calibration blob into flash. If the write fails the old part stays in use.
static void saveCalPart(uint16_t off, const uint8_t *blob, uint16_t n) {
  uint8_t old[64];                                 // both parts are 64 bytes
  if (n > sizeof(old)) return;
  memcpy(old, store.meta().cal + off, n);
  memcpy(store.meta().cal + off, blob, n);
  if (store.saveMeta()) { Serial.println(F("# saved to flash")); return; }
  memcpy(store.meta().cal + off, old, n);
  Serial.println(F("# flash write FAILED - the old calibration stays"));
}

static void accelCalibrate() {
  static float xl[CAL_MAX_POS][3], hg[CAL_MAX_POS][3];
  float tempSum = 0;
  uint8_t n = 0;
  Serial.println(F("CAL_BEGIN"));
  Serial.println(F("# Accel calibration, 6 positions: flat, upside down, each long edge, each short edge"));
  Serial.println(F("# (any order; a few odd angles after that help). For each: place it, type m, hands off"));
  Serial.println(F("# for 6 s. f = fit and save (after 6+), q = quit without saving."));
  for (;;) {
    if (n == CAL_MAX_POS) break;
    Serial.print(F("# position ")); Serial.print(n + 1);
    Serial.println(n >= 6 ? F(": m = measure, f = fit and save, q = quit") : F(": m = measure, q = quit"));
    int k = waitKey();
    if (k == 'q') { Serial.println(F("# quit, nothing saved")); Serial.println(F("CAL_END")); sensorInit(); return; }
    if (k == 'f') {
      if (n >= 6) break;
      Serial.println(F("# need 6 positions first"));
      continue;
    }
    if (k != 'm') continue;
    Serial.println(F("# measuring, hands off..."));
    float t = 0;
    bool ok = measurePosition(xl[n], hg[n], &t);
    while (Serial.available()) Serial.read();     // keys pressed while measuring don't count
    if (!ok) continue;
    float mag = sqrtf(xl[n][0] * xl[n][0] + xl[n][1] * xl[n][1] + xl[n][2] * xl[n][2]);
    Serial.print(F("pos,")); Serial.print(n + 1);
    for (int a = 0; a < 3; a++) { Serial.print(','); Serial.print(xl[n][a], 4); }
    Serial.print(','); Serial.print(mag, 4);
    for (int a = 0; a < 3; a++) { Serial.print(','); Serial.print(hg[n][a], 3); }
    Serial.print(','); Serial.println(t, 2);
    tempSum += t;
    n++;
  }
  sensorInit();
  sc::AccelCal c = sc::fitAccelCal(xl, n);
  bool covers = sc::calCoversAxes(xl, n);
  sc::StoredCal s;
  for (int a = 0; a < 3; a++) {
    s.xl_offset_g[a] = c.offset[a];
    s.xl_scale[a] = c.scale[a];
    float d = 0;                                   // high-g minus corrected low-g, mean
    for (uint8_t i = 0; i < n; i++) d += hg[i][a] - (xl[i][a] - c.offset[a]) / c.scale[a];
    s.hg_offset_g[a] = d / n;
  }
  s.rms_g = c.rms_g; s.max_g = c.max_g; s.positions = n; s.temp_c = tempSum / n;
  s.boot = flashOk ? store.meta().boots : 0;
  Serial.println(F("# corrected |g| per position:"));
  for (uint8_t i = 0; i < n; i++) {
    float m2 = 0;
    for (int a = 0; a < 3; a++) { float u = (xl[i][a] - c.offset[a]) / c.scale[a]; m2 += u * u; }
    Serial.print(F("#   ")); Serial.print(i + 1); Serial.print(F(": ")); Serial.println(sqrtf(m2), 4);
  }
  printCal(s);
  uint8_t blob[sc::CAL_BYTES];
  sc::encodeCal(s, blob);
  sc::StoredCal chk;
  if (!c.ok) Serial.println(F("# fit FAILED - nothing saved"));
  else if (!covers) Serial.println(F("# each axis must point up and down once - nothing saved"));
  else if (c.max_g > 0.005f) Serial.println(F("# a position is off by > 5 mg (moved?) - nothing saved, run K again"));
  else if (!sc::decodeCal(blob, sizeof(blob), chk)) Serial.println(F("# values out of range - nothing saved"));
  else if (!flashOk) Serial.println(F("# flash not available - nothing saved"));
  else {
    saveCalPart(0, blob, sizeof(blob));
    sc::StoredAlign al;
    if (sc::decodeAlign(store.meta().cal + sc::ALIGN_OFF, al))
      Serial.println(F("# the alignment calibration (D) is older than this: run D again if the sensor card was out of its recess"));
  }
  Serial.println(F("CAL_END"));
}

// ---------------------------------------------------------------- alignment calibration (G2)
// D: guided, on the built club: face flat down, the same turned half round, then two slow rolls about
// the shaft (src/swingcore/aligncal). The result is shown first and saved only on s, in the flash
// meta sector after the accel calibration. d shows what is stored. Until there is one, the head's CAD
// stands in.
static const sc::HeadPose *currentHead() {
  const sc::Settings &st = link.settings();
  return sc::headFor(sc::v3(st.sensor_to_face_m[0], st.sensor_to_face_m[1], st.sensor_to_face_m[2]));
}
static bool storedAlignment(sc::StoredAlign &a) { return flashOk && sc::decodeAlign(store.meta().cal + sc::ALIGN_OFF, a); }

static void printAlign(const sc::StoredAlign &a, const sc::HeadPose *head) {
  Serial.print(F("# shaft: "));
  for (int i = 0; i < 3; i++) { if (i) Serial.print(F(", ")); Serial.print(a.shaft[i], 4); }
  Serial.print(F("\n# face: "));
  for (int i = 0; i < 3; i++) { if (i) Serial.print(F(", ")); Serial.print(a.face[i], 4); }
  Serial.print(F("  (sensor axes)\n# head: ")); Serial.println(a.head);
  if (head) {
    sc::ClubAxes ax = sc::clubAxes(head, &a);
    Serial.print(F("# from the CAD: ")); Serial.print(ax.cad_deg, 2); Serial.println(F(" deg (the card's tilt and the hosel's angle together)"));
  }
  Serial.print(F("# shaft-to-face angle: ")); Serial.print(a.shape_deg, 2); Serial.println(F(" deg from the CAD (the card's tilt isn't in this one)"));
  Serial.print(F("# table slope ")); Serial.print(a.table_deg, 2);
  Serial.print(F(" deg (taken out), rolls agree to ")); Serial.print(a.rolls_deg, 2);
  Serial.print(F(" deg, roll wobble ")); Serial.print(a.roll_spread_deg, 1); Serial.println(F(" deg"));
}

static void showAlign() {
  sc::StoredAlign a;
  const sc::HeadPose *head = currentHead();
  Serial.print(F("# head setting: ")); Serial.println(head ? head->name : "none (on the bench: no club angles)");
  if (!storedAlignment(a)) { Serial.println(F("# alignment: none stored, the head's CAD stands in (D to calibrate)")); return; }
  bool used = head && strcmp(a.head, head->name) == 0;
  Serial.println(used ? F("# alignment (stored, used for every swing)") : F("# alignment (stored, NOT used: it was made in another head)"));
  printAlign(a, used ? head : nullptr);
  Serial.println(F("# (run D again after the sensor card, the hosel or the head is changed: the board can't tell)"));
}

// g: loft and lie of the club held still, no swing needed (the setup angle test, logger/setup_angles.py).
// The same calibration, directions and formula as the address angles of a swing.
static void setupAngles() {
  float xl[3], hg[3], temp = 0;
  sc::StoredAlign al;
  sc::ClubAxes axes = sc::clubAxes(currentHead(), storedAlignment(al) ? &al : nullptr);
  Serial.println(F("ANGLES_BEGIN"));
  if (axes.source == sc::ALIGN_NONE) Serial.println(F("# no head set: no club angles on the bench"));
  else if (measurePosition(xl, hg, &temp)) {
    sc::StoredCal c;
    bool cal = flashOk && sc::decodeCal(store.meta().cal, sizeof(store.meta().cal), c);
    if (cal) for (int a = 0; a < 3; a++) xl[a] = (xl[a] - c.xl_offset_g[a]) / c.xl_scale[a];
    sc::AddressAngles A = sc::addressAngles(sc::v3(xl[0], xl[1], xl[2]), axes);
    Serial.print(F("# loft_deg: ")); Serial.println(A.loft_deg, 2);
    Serial.print(F("# lie_deg: ")); Serial.println(A.lie_deg, 2);
    Serial.print(F("# calibrated: ")); Serial.println(cal && axes.source == sc::ALIGN_CAL ? F("yes") : F("no"));
  }
  Serial.println(F("ANGLES_END"));
  sensorInit();
}

static bool measureRoll(const float bias[3], sc::RollAxis &roll) {
  const float G_DPS = lsm::GYRO_MDPS_PER_LSB_4000 / 1000.0f;
  uint32_t overruns = 0, last = 0;
  bool first = true;
  roll.reset();
  bool ok = SensorRows::read(1000, 10000, &overruns, [&](const lsm::Row &r) {
    float dt = first ? 0 : (r.t_us - last) / 1e6f;
    first = false;
    last = r.t_us;
    roll.add(sc::v3(r.g[0] * G_DPS - bias[0], r.g[1] * G_DPS - bias[1], r.g[2] * G_DPS - bias[2]), dt);
  });
  if (!ok) return false;
  if (overruns) { Serial.println(F("# samples lost - try again")); return false; }
  Serial.print(F("# turned ")); Serial.print(roll.turnedDeg(), 0); Serial.print(F(" deg in all, wobble "));
  Serial.print(roll.spreadDeg(), 1); Serial.println(F(" deg"));
  if (roll.turnedDeg() < sc::ROLL_MIN_DEG) { Serial.print(F("# ")); Serial.println(sc::alignFailText(sc::ALIGN_ROLL_SHORT)); return false; }
  if (roll.spreadDeg() > sc::ROLL_SPREAD_MAX_DEG) { Serial.print(F("# ")); Serial.println(sc::alignFailText(sc::ALIGN_ROLL_LOOSE)); return false; }
  if (roll.spreadDeg() > sc::ROLL_SPREAD_HINT_DEG) Serial.println(F("# usable, but shaky: q and start again for a better one, with the shaft turning in its supports"));
  return true;
}

// Waits for m or q while following how the club is turned (its gyro), from the end of step 1.
static int waitTurning(const float bias[3], sc::TurnTracker &turn) {
  const float G_DPS = lsm::GYRO_MDPS_PER_LSB_4000 / 1000.0f;
  uint32_t overruns = 0, last = 0, t0 = millis();
  bool first = true;
  for (;;) {
    uint32_t gone = millis() - t0;
    if (gone >= KEY_TIMEOUT_MS || !usbPowered()) return 'q';
    if (!SensorRows::read(0, KEY_TIMEOUT_MS - gone, &overruns, [&](const lsm::Row &r) {
          float dt = first ? 0 : (r.t_us - last) / 1e6f;
          first = false;
          last = r.t_us;
          turn.add(sc::v3(r.g[0] * G_DPS - bias[0], r.g[1] * G_DPS - bias[1], r.g[2] * G_DPS - bias[2]), dt);
        }, true)) return 'q';
    first = true;
    while (Serial.available()) {
      int k = Serial.read();
      if (k == 'm' || k == 'q') return k;
    }
  }
}

static void alignCalibrate() {
  const sc::HeadPose *head = currentHead();
  sc::StoredCal cal;
  Serial.println(F("ALIGN_BEGIN"));
  const __FlashStringHelper *no = nullptr;
  if (!flashOk) no = F("# flash not available");
  else if (!head) no = F("# no head set: choose it in Swing Lab > Settings > Clubs and connect once over Bluetooth");
  else if (!sc::decodeCal(store.meta().cal, sizeof(store.meta().cal), cal)) no = F("# run the accel calibration (K) first");
  if (no) { Serial.println(no); Serial.println(F("ALIGN_END")); return; }
  Serial.print(F("# Alignment calibration, head ")); Serial.print(head->name);
  Serial.println(F(": 4 steps, type m for each (q = quit, nothing saved). Leave slack in the cable."));
  static const char *const steps[4] = {
      "1: lay the face flat on a level table, hosel over the edge, the grip end on a support so the face stays flat; then hands off for 6 s",
      "2: the same at the opposite edge of the table, the club turned half round (leave the cable in: the gyro follows the turn); then hands off for 6 s",
      "3: rest the shaft in two supports; after m, slowly turn the club back and forth about its shaft for 10 s",
      "4: lift the shaft out of the supports, lay it back and roll it once more"};
  sc::Vec3 up[2];
  float bias1[3] = {0, 0, 0}, bias[3] = {0, 0, 0};
  sc::TurnTracker turn;
  sc::RollAxis roll[2];
  for (uint8_t i = 0; i < 4;) {
    Serial.print(F("# step ")); Serial.println(steps[i]);
    int k;
    while ((k = i == 1 ? waitTurning(bias1, turn) : waitKey()) != 'm') if (k == 'q') { Serial.println(F("# quit, nothing saved")); Serial.println(F("ALIGN_END")); sensorInit(); return; }
    Serial.println(i < 2 ? F("# measuring, hands off...") : F("# rolling: 10 s..."));
    bool ok;
    if (i < 2) {
      float xl[3], hg[3], g[3], t = 0;
      ok = measurePosition(xl, hg, &t, g);
      if (ok) {
        up[i] = sc::v3((xl[0] - cal.xl_offset_g[0]) / cal.xl_scale[0], (xl[1] - cal.xl_offset_g[1]) / cal.xl_scale[1],
                       (xl[2] - cal.xl_offset_g[2]) / cal.xl_scale[2]);
        ok = sc::isFaceDown(up[i], *head);
        if (!ok) { Serial.print(F("# ")); Serial.println(sc::alignFailText(sc::ALIGN_NOT_FACE_DOWN)); }
        else if (i == 0) { for (int a = 0; a < 3; a++) bias1[a] = g[a]; turn = sc::TurnTracker(); }
        else {
          for (int a = 0; a < 3; a++) bias[a] = (bias1[a] + g[a]) / 2;
          Serial.print(F("# turned ")); Serial.print(turn.turnedDeg(), 0); Serial.println(F(" deg since step 1"));
          if (turn.turnedDeg() < sc::HALF_TURN_MIN_DEG) {
            Serial.println(F("# that isn't half round: without it the table's slope ends up in the face angle - turn it further"));
            ok = false;
          } else if (sc::tableSlopeDeg(up[0], up[1]) > sc::TABLE_MAX_DEG) {
            Serial.print(F("# ")); Serial.println(sc::alignFailText(sc::ALIGN_TABLE));
            i = 0;                                 // one of the two was wrong: both again
            ok = false;
          }
        }
      }
    } else {
      ok = measureRoll(bias, roll[i - 2]);
    }
    while (Serial.available()) Serial.read();     // keys pressed while measuring don't count
    if (ok) { Serial.println(F("# ok")); i++; }
  }
  sensorInit();
  sc::AlignResult r = sc::alignFromParts(up[0], up[1], roll[0], roll[1], *head);
  if (r.fail != sc::ALIGN_OK) {
    Serial.print(F("# FAILED, nothing saved: ")); Serial.println(sc::alignFailText(r.fail));
    if (r.fail == sc::ALIGN_TABLE) { Serial.print(F("# half the difference: ")); Serial.print(r.table_deg, 1); Serial.println(F(" deg")); }
    if (r.fail == sc::ALIGN_ROLLS_DIFFER) { Serial.print(F("# difference: ")); Serial.print(r.rolls_deg, 1); Serial.println(F(" deg")); }
    Serial.println(F("ALIGN_END"));
    return;
  }
  sc::StoredAlign a = sc::storedAlign(r, store.meta().boots, link.unixNow());
  printAlign(a, head);
  if (r.axes.cadFar()) Serial.println(F("# WARNING: over 5 deg from the CAD - check the sensor card in its recess; every swing will carry this warning"));
  if (fabsf(r.shape_deg) > sc::HEAD_SHAPE_WARN_DEG)
    Serial.println(F("# WARNING: the shaft-to-face angle is off - the face wasn't flat on the table, the rolls weren't about the shaft, or the hosel is glued at an angle"));
  Serial.println(F("# s = save and use it, q = don't"));
  int k;
  do k = waitKey(); while (k != 's' && k != 'q');
  if (k == 'q') Serial.println(F("# nothing saved"));
  else {
    uint8_t blob[sc::ALIGN_BYTES];
    sc::StoredAlign chk;
    sc::encodeAlign(a, blob);
    if (!sc::decodeAlign(blob, chk)) Serial.println(F("# values out of range - nothing saved"));
    else {
      saveCalPart(sc::ALIGN_OFF, blob, sizeof(blob));
    }
  }
  Serial.print(F("# loop_stack_free_bytes: ")); Serial.println(uxTaskGetStackHighWaterMark(nullptr) * 4);
  Serial.println(F("ALIGN_END"));
}

static void flashInit() {
  flashOk = qspi.begin() && store.begin(&qspi);
  Serial.print(F("# flash: JEDEC 0x")); Serial.print(qspi.jedec(), HEX);   // 0x856015 expected
  Serial.print(F(", ")); Serial.print(qspi.size() / 1024); Serial.print(F(" KB, "));
  Serial.println(flashOk ? F("store ok") : F("FAILED"));
  if (!flashOk) return;
  store.meta().boots++;          // with the uptime, dates swings recorded before the clock is set
  store.saveMeta();
  Serial.print(F("# store: ")); Serial.print(store.count()); Serial.print(F(" swing(s), "));
  Serial.print(store.unsent()); Serial.print(F(" unsent, newest id ")); Serial.print(store.newestId());
  Serial.print(F(", dropped ")); Serial.print(store.meta().dropped);
  Serial.print(F(", lost to a power cut or flash error ")); Serial.print(store.meta().lost);
  Serial.print(F(", boot ")); Serial.println(store.meta().boots);
  if (store.lostAtBoot()) Serial.println(F("# the power went while a swing was being saved: that swing is lost (counted)"));
  showCal();
}

// Self-test: a synthetic v1-style swing (counts at 16.4 LSB/dps) through the
// detector and tempo search; prints the events (expected: a tempo is found).
static float synthDps(uint32_t t) {
  float dps;
  if (t < 600) dps = 2;
  else if (t < 1800) dps = 300.0f * sinf(3.14159f * (t - 600) / 1200.0f);
  else if (t < 1900) dps = 5;
  else if (t < 2300) dps = 1500.0f * (t - 1900) / 400.0f;
  else dps = 1500.0f - 4.0f * (t - 2300);
  return dps < 0 ? 0 : dps;
}

static void selfTest() {
  sc::Detector d;
  sc::DetectorConfig cfg;
  const sc::real bias[3] = {0, 0, 0};
  d.begin(cfg, bias);
  bool done = false;
  // 0.6 s still, 1.2 s backswing up to 300 dps, 0.1 s transition, 0.4 s downswing to 1500 dps
  for (uint32_t t = 0; t < 4000 && !done; t++) {
    int32_t g[3] = {(int32_t)(synthDps(t) * 16.4f), 0, 0};
    done = d.step(g, t * 1000UL);
  }
  static uint16_t prof[sc::RING_LEN];
  d.copyProfile(prof);
  sc::Tempo tp = sc::analyzeTempo(prof, d.size());
  Serial.print(F("# selftest: peak ")); Serial.print((float)d.peak(), 0);
  Serial.print(F(" dps, tempo "));
  if (tp.status == sc::TEMPO_OK) Serial.print((tp.top - tp.start) / (float)(tp.peak - tp.top), 2);
  else Serial.print(sc::tempoReason(tp.status));
  Serial.println();
}

// 's': a synthetic 3 s test swing (gyro x only, at 1.92 kHz) streamed into flash as a
// record, so the Bluetooth logger can fetch it before the real swing loop exists.
static sc::V2Row testRow(void *, uint32_t i) {
  sc::V2Row r = {};
  r.t_us = i * 521;
  r.g[0] = (int16_t)(synthDps(i * 521 / 1000) * 1000 / sc::V2_GYRO_MDPS_PER_LSB);
  r.a[2] = (int16_t)(1000.0f / sc::V2_XL_MG_PER_LSB);
  return r;
}
static bool flashSink(void *, const uint8_t *p, uint32_t n) { return store.append(p, n); }

static void storeTestSwing() {
  if (!flashOk) { Serial.println(F("# flash not available")); return; }
  static const char summ[] = "SWING_BEGIN\n# fw: " FW_NAME "\n# test_record: synthetic (not a swing)\nSWING_END\n";
  const uint32_t rows = 5760, slen = sizeof(summ) - 1;
  uint32_t t0 = millis();
  uint32_t id = store.beginRecord(sc::recordSize(rows, slen));
  sc::RecordInfo in;
  in.swing_id = id;
  in.unix_time = link.unixNow();
  in.uptime_ms = millis();
  in.boot_id = store.meta().boots;
  bool ok = id && sc::streamRecord(flashSink, nullptr, in, summ, slen, testRow, nullptr, rows) && store.commit();
  if (!ok) store.markLost(id);
  Serial.print(F("# test swing ")); Serial.print(id); Serial.print(ok ? F(" stored in ") : F(" FAILED after "));
  Serial.print(millis() - t0); Serial.println(F(" ms"));
  if (ok) link.swingStored(id);
}

static void listStore() {
  Serial.print(F("# store: ")); Serial.print(store.count()); Serial.print(F(" swing(s), dropped "));
  Serial.print(store.meta().dropped); Serial.print(F(", lost ")); Serial.println(store.meta().lost);
  for (uint16_t i = 0; i < store.count(); i++) {
    const sc::StoreEntry &e = store.entry(i);
    Serial.print(F("#   id ")); Serial.print(e.id); Serial.print(F(", ")); Serial.print(e.bytes);
    Serial.print(F(" bytes, sector ")); Serial.print(e.sector); Serial.println(e.acked ? F(", acked") : F(", unsent"));
  }
}

// 'c': red, green, blue, white for 1 s each (wiring, colour order and brightness through the hole).
static void ledColourTest() {
  static const uint8_t seq[] = {sc::LED_R, sc::LED_G, sc::LED_B, sc::LED_R | sc::LED_G | sc::LED_B};
  static const char *names[] = {"red", "green", "blue", "white"};
  for (int i = 0; i < 4; i++) {
    Serial.print(F("# LED ")); Serial.println(names[i]);
    ledWrite(seq[i]);
    delay(1000);
  }
  ledWrite(0);
}

static void printBattery() {
  Serial.print(F("# battery: ")); Serial.print(battery.mv()); Serial.print(F(" mV, "));
  if (battery.pct() == 255) Serial.print(F("? %")); else { Serial.print(battery.pct()); Serial.print(F(" % (estimate)")); }
  if (battery.fault()) Serial.print(F(", READING FAULT (not a battery voltage: check the divider)"));
  Serial.print(battery.charging() ? F(", charging") : F(""));
  Serial.print(battery.low() ? F(", LOW") : F(""));
  Serial.println(usbPowered() ? F(", USB power (no sleep)") : F(", on battery (sleeps after 10 min idle)"));
}

// ---------------------------------------------------------------- swing loop (G1)
// The state machine (src/swingcore/swingloop) decides; this part does the hardware: the
// sensor on/off, emptying the FIFO into it, then analysis, USB report, raw block and the
// stored record. It prints v1's arming lines; the Swing Lab's live video starts and stops on them.
static sc::LoopConfig loopConfig() {
  sc::LoopConfig c;
  c.cap.odr_hz = 1920.0f * (1.0f + 0.0013f * freqFine);   // the sensor's own rate, corrected
  c.cap.trigger_dps = link.settings().trigger_dps;
  c.armed_timeout_ms = (uint32_t)link.settings().arm_timeout_s * 1000UL;   // club setting, default 60 s
  return c;
}

static bool armRequest(bool bluetooth) {
  if (swingLoop.state() == sc::LOOP_IDLE) swingLoop.setConfig(loopConfig());
  uint32_t now = millis();
  bool ok = bluetooth ? swingLoop.arm(now) : swingLoop.press(now);
  if (ok) link.statusChanged();
  return ok;
}
bool Host::arm() { return armRequest(true); }
bool Host::cancel() {
  bool ok = swingLoop.cancel(millis());
  if (ok) link.statusChanged();
  return ok;
}

// Report text goes into the rate array once the analysis is done with it.
struct BufOut : sc::Out {
  char *p; uint32_t cap, n = 0; bool full = false;
  BufOut(void *buf, uint32_t bytes) : p((char *)buf), cap(bytes) { p[0] = 0; }
  void write(const char *s) override {
    uint32_t k = strlen(s);
    if (n + k + 1 > cap) { full = true; return; }
    memcpy(p + n, s, k + 1);
    n += k;
  }
};
static sc::V2Row capRow(void *ctx, uint32_t i) { return static_cast<sc::SwingCapture *>(ctx)->row(i); }

static void finishSwing() {
  uint32_t t0 = millis();
  // sensor clock against the crystal, and the temperature, before the sensor goes off
  float tempC = -999;
  if (!dryRun) {
    feed.endCapture(&tempC);
  }
  ledWrite(sc::ledOutput(sc::LED_SAVING, false, t0));
  sc::SwingCapture &cap = swingLoop.capture();
  sc::V2Scales s;
  s.odr_hz = swingLoop.config().cap.odr_hz;
  s.trigger_dps = swingLoop.config().cap.trigger_dps;
  sc::StoredCal cal;
  bool haveCal = flashOk && sc::decodeCal(store.meta().cal, sizeof(store.meta().cal), cal);
  if (haveCal && !dryRun) sc::applyCal(cal, s);   // dry run: exact synthetic rows, as the host test
  sc::ClubSettings set;
  const sc::Settings &st = link.settings();
  set.grip_to_face_m = st.grip_to_face_m;
  set.grip_speed_mps = st.grip_speed_mps;
  set.contact_lean_deg = sc::CONTACT_LEAN_DEG;
  set.sensor_to_face_m = sc::v3(st.sensor_to_face_m[0], st.sensor_to_face_m[1], st.sensor_to_face_m[2]);
  // the stored alignment calibration (D) if it was made in this head, else the CAD of the head the Mac
  // says it's in. On the bench (sensor_to_face_m 0,0,0) there's no head, so no club angles.
  sc::ClubAxes axes;                                // dry run: none, as the host test
  sc::StoredAlign al;
  if (!dryRun) axes = sc::clubAxes(currentHead(), storedAlignment(al) ? &al : nullptr);
  sc::V2Result R = sc::analyzeV2(cap, s, axes, set, rateBuf);
  sc::ReportInfo info;
  // no parentheses: the loggers drop a trailing "(...)" from a value, and the label must survive
  info.fw = dryRun ? FW_NAME " dry run - synthetic swing, not the sensor" : FW_NAME;
  info.swing_no = ++swingNo;
  info.bus_read_failures = feed.busErrors();
  info.fifo_overruns = feed.overruns();
  info.temp_c = tempC;
  info.battery_v = battery.mv() > 0 ? battery.mv() / 1000.0f : -1;
  info.pre_short = cap.preShort();
  info.ts_us_per_tick = tickPs / 1e6f;
  info.clock_checked = !dryRun && feed.clockCheck().ok() && swingLoop.resets() == 0;   // a restart restarts its counter
  info.sensor_resets = swingLoop.resets();
  info.cut_short = swingLoop.cutShort();
  info.after_hang = restartedAfterHang();
  info.clock_check_ppm = feed.clockCheck().ppm(tickPs);
  info.analysis_ms = (int32_t)(millis() - t0);
  BufOut text(rateBuf, sizeof(rateBuf));
  sc::writeSwingReport(text, R, s, info);
  if (text.full) Serial.println(F("# report text too long for its buffer"));
  int16_t tempRaw = tempC > -100 ? (int16_t)((tempC - 25.0f) * 256.0f) : 0;
  // store first: a Mac that stopped reading can block the prints below until the hang watch restarts the board
  bool storable = flashOk && !text.full, stored = false;
  uint32_t id = 0, tw = millis();                  // a swing that can't be stored is counted in 'lost'
  if (storable) {
    sc::RecordInfo ri;
    ri.unix_time = link.unixNow();
    ri.uptime_ms = t0;
    ri.boot_id = store.meta().boots;
    ri.odr_hz = s.odr_hz;
    ri.temp_raw = tempRaw;
    ri.flags = (uint16_t)((R.ball ? 1 : 0) | (cap.preShort() ? 2 : 0) | (R.tempo.status == sc::TEMPO_OK ? 4 : 0) |
                          (R.tempo_uncertain || R.impact_uncertain ? 8 : 0));   // 8: a sensor gap at a key moment
    stored = sc::saveSwing(store, ri, text.p, text.n, capRow, &cap, cap.size(), &id);
  }
  tw = millis() - tw;
  hangWatch.setLimit(sc::HANG_USB_LIMIT_MS, millis());
  Serial.print(text.p);
  if (Serial) sc::writeRawBlock(usbOut, cap, s, info.swing_no, tempRaw);   // ~270 KB: only with a Mac listening
  if (!haveCal && !dryRun) Serial.println(F("# accel cal: none stored - the address gravity is uncorrected (K to calibrate)"));
  if (!storable) {
    Serial.println(text.full ? F("# not stored: report text too long") : F("# not stored: flash not available"));
    if (flashOk) store.markLost(0);                // its id was reserved at the capture
  } else {
    Serial.print(F("# stored as swing id ")); Serial.print(id);
    Serial.print(stored ? F(" (") : F(" FAILED (")); Serial.print(tw); Serial.println(F(" ms)"));
    if (stored) link.swingStored(id);
  }
  // the loop task's stack is 4 KB (Seeed core); the analysis and report run on it
  Serial.print(F("# loop_stack_free_bytes: ")); Serial.println(uxTaskGetStackHighWaterMark(nullptr) * 4);
  hangWatch.setLimit(sc::HANG_LIMIT_MS, millis());
  swingLoop.done();                                // "# Press the button to arm again."
  link.statusChanged();
}

// 'S': dry run. The synthetic swing of swingcore/synthswing.h goes through the real swing loop
// (arming, still check, capture ring), the analysis, the USB report + raw block and the flash
// store, as fast as the board can, without the sensor. For checking the board's RAM, stack,
// timing and storage with nobody at the desk; host test 13 prints what it should give.
static void dryRunSwing() {
  if (swingLoop.state() != sc::LOOP_IDLE) return;
  Serial.println(F("# Dry run: a synthetic swing through the swing loop, analysis, report and store (the sensor isn't used)"));
  swingLoop.setConfig(loopConfig());
  dryRun = true;
  feed.startDryRun();
  uint32_t t0 = millis(), tw = micros();
  swingLoop.press(t0);
  swingLoop.poll(t0);                              // EV_START_SENSOR: no sensor in a dry run
  float odr = swingLoop.config().cap.odr_hz;
  uint32_t n = (uint32_t)(sc::SYNTH_SWING_MS * odr / 1000), k = 0;
  sc::LoopEvent e = sc::EV_NONE;
  for (; k < n && e == sc::EV_NONE; k++) {
    sc::V2Row r = sc::synthSwingRow(k, odr);
    uint32_t now = t0 + r.t_us / 1000;
    swingLoop.row(r, now);
    e = swingLoop.poll(now);
  }
  Serial.print(F("# dry run: ")); Serial.print(k); Serial.print(F(" rows through the swing loop in "));
  Serial.print((micros() - tw) / 1000); Serial.println(F(" ms"));
  if (e == sc::EV_SWING) { if (flashOk) store.reserve(); finishSwing(); }
  else Serial.println(F("# dry run: no swing captured"));
  dryRun = false;
  link.statusChanged();
}

static void pollSwingLoop() {
  sc::LoopEvent e = feed.poll(dryRun);             // drains the FIFO, restarts a reset sensor, starts / stops it
  if (e == sc::EV_START_SENSOR) sensorOk = feed.sensorOk();
  if (e != sc::EV_NONE) link.statusChanged();
  if (e == sc::EV_SWING) {
    if (flashOk) store.reserve();                  // journal its id now: a power cut before it's stored counts it lost
    finishSwing();
  }
}

// ---------------------------------------------------------------- sleep (bench test 13)
// nRF52840 System OFF: everything stops (RAM too) until the button pulls D7 LOW, which
// restarts the board. Before it: a clean Bluetooth disconnect, the LED code, the sensor and
// the flash into power-down. P0.14 stays LOW (the battery divider, ~3 uA).
static void showCode(sc::LedCode code, uint32_t ms) {
  uint32_t t0 = millis();
  while (millis() - t0 < ms) { ledWrite(sc::ledOutput(code, false, millis() - t0)); delay(10); }
  ledWrite(0);
}

static void goToSleep(sc::SleepReason why) {
  Serial.print(F("# Going to sleep (")); Serial.print(sc::sleepReasonText(why));
  Serial.println(F(") - press the button to wake."));
  Serial.flush();
  ble.disconnect();
  showCode(why == sc::SLEEP_BATTERY ? sc::LED_BATTERY_EMPTY : sc::LED_SLEEP, 1500);
  imu.powerDown();
  qspi.sleep();
  uint32_t t0 = millis();                          // a held button would wake it straight away
  while (digitalRead(PIN_BUTTON) == LOW && millis() - t0 < 5000) delay(10);
  delay(50);
  systemOff(PIN_BUTTON, LOW);
}

// 'm': memory left. Heap: what the ring and the analysis buffers leave for Bluetooth and the tasks. Stack: the
// loop task's 4 KB, least ever free since the start (arm and swing, or run D, before reading it).
extern "C" { extern char __HeapLimit; void *sbrk(ptrdiff_t); }
static void printMemory() {
  Serial.print(F("# heap_free_bytes: ")); Serial.println((unsigned long)(&__HeapLimit - (char *)sbrk(0)) + mallinfo().fordblks);
  Serial.print(F("# loop_stack_free_bytes: ")); Serial.println(uxTaskGetStackHighWaterMark(nullptr) * 4);
  Serial.print(F("# up_s: ")); Serial.println(millis() / 1000);
  Serial.print(F("# button pin D7: ")); Serial.println(digitalRead(PIN_BUTTON) == LOW ? F("grounded (pressed or shorted)") : F("open"));
}

void setup() {
  hangBegin();
  powerPinsInit();               // first: P0.14 LOW (the core's initVariant drove it HIGH)
  ledWrite(sc::ledOutput(sc::LED_BOOT, false, 0));
  pinMode(PIN_BUTTON, INPUT_PULLUP);
  button.begin(digitalRead(PIN_BUTTON) == LOW, millis());   // the press that woke it doesn't arm
  bool usb = usbPowered();
  for (int i = 0; i < 5; i++) battery.update(readBatteryMv(), chargingNow());
  if (sc::tooLowToRun(battery.mv(), usb, sc::BATT_CRITICAL_MV)) {   // battery empty: straight back to sleep
    showCode(sc::LED_BATTERY_EMPTY, 1500);
    qspi.sleep();
    systemOff(PIN_BUTTON, LOW);
  }
  Serial.begin(115200);
  uint32_t t0 = millis();
  while (usb && !Serial && millis() - t0 < 3000) {}   // a Mac on USB gets the boot lines; on battery no wait
  Serial.print(F("# ")); Serial.println(FW_VERSION);
  if (readResetReason() & POWER_RESETREAS_OFF_Msk) Serial.println(F("# woke from sleep (button)"));
  if (restartedAfterHang()) Serial.println(F("# WARNING: the program had stopped for 30 s and the board restarted itself"));
  else if (restartedBySoftware()) Serial.println(F("# software restart (a new upload, or a crash)"));
  pinMode(PIN_IMU_INT1, INPUT);
  pinMode(PIN_IMU_INT2, INPUT);
  imuBus.begin();
  sensorInit();
  flashInit();
  printBattery();
  link.begin(&store, &host);
  showAlign();                   // after the settings (which head) are loaded
  ble.begin(&link, "GPP Club", "fw=" FW_NAME ";proto=1;sensor=LSM6DSV320X;board=XIAO nRF52840", FW_NAME);
  ledCode = sc::LED_ADVERTISING;
  selfTest();
  swingLoop.begin(ring, RING_ROWS, loopConfig(), &usbOut);
  feed.begin(&imu, &swingLoop, &boardClock, &usbOut, fifoBuf);
  feed.setTick(tickPs);
  Serial.print(F("# sensor clock: freq_fine ")); Serial.print(freqFine);
  Serial.print(F(", ")); Serial.print(tickPs / 1e6f, 4); Serial.println(F(" us per timestamp count"));
  Serial.println(F("# Swing mode: press the button (or type a), hold still while the LED blinks green, then swing."));
  Serial.print(F("# armed waits ")); Serial.print(link.settings().arm_timeout_s);
  Serial.println(F(" s for a swing (club setting arm_timeout_s, 10-600; the swing is kept from 1 s before its takeaway)"));
  sleepPolicy.begin(sc::SleepConfig(), millis());
  Serial.print(F("# sleeps after ")); Serial.print(sleepPolicy.config().idle_ms / 60000);
  Serial.println(F(" min idle on battery, when the Mac/phone program closes, or 2 min after its connection is lost"));
  Serial.println(F("# (never on USB power); z = sleep now; the button wakes it"));
}

void loop() {
  static uint32_t lastBatt = 0, lastStatus = 0;
  uint32_t now = millis();
  hangWatch.feed(now);
  bool idle = swingLoop.state() == sc::LOOP_IDLE;
  if (button.update(digitalRead(PIN_BUTTON) == LOW, now)) { sleepPolicy.buttonPressed(now); armRequest(false); }
  if (Serial.available()) {
    char c = Serial.read();
    if (c != '\n' && c != '\r') sleepPolicy.activity(now);
    if (c == 'a') armRequest(false);       // same as the button: arm, or cancel while arming/armed
    else if (!idle) {}                     // other commands wait until the swing loop is idle
    else if (c == 't') selfTest();
    else if (c == 'i') sensorInit();
    else if (c == 's') storeTestSwing();
    else if (c == 'l') listStore();
    else if (c == 'b') printBattery();
    else if (c == 'f') flashInit();
    else if (c == 'c') ledColourTest();
    else if (c == 'x') sensorSelfTest();
    else if (c == 'n') stillTest(20);
    else if (c == 'N') stillTest(300);
    else if (c == 'k') showCal();
    else if (c == 'K') accelCalibrate();
    else if (c == 'd') showAlign();
    else if (c == 'g') setupAngles();
    else if (c == 'D') alignCalibrate();
    else if (c == 'z') goToSleep(sc::SLEEP_COMMAND);
    else if (c == 'S') dryRunSwing();
    else if (c == 'm') printMemory();
    else if (c == 'h')
      Serial.println(F("# " FW_NAME " commands: h=help  a=arm / cancel (like the button)  i=sensor init  t=self-test  s=store a test swing  "
                       "l=list stored swings  b=battery  f=flash init  c=LED colour test  x=sensor self-test  "
                       "n/N=still test 20 s / 5 min  k/K=accel calibration show / run  d/D=alignment calibration show / run  g=loft and lie now  z=sleep now (the button wakes it)  S=dry run (a synthetic swing through the whole pipeline)  m=memory left"));
  }
  pollSwingLoop();
  ble.service();
  link.pump();
  if (link.requests() != linkRequests) { linkRequests = link.requests(); sleepPolicy.activity(now); }
  static bool wasConnected = false;      // a program connected / its connection ended (sleep after 2 min)
  if (ble.connected() != wasConnected) {
    wasConnected = ble.connected();
    if (wasConnected) sleepPolicy.linkConnected(now); else sleepPolicy.linkDisconnected(now);
  }
  if (now - lastBatt > 10000) {          // battery every 10 s
    lastBatt = now;
    uint8_t before = battery.pct();
    bool low = battery.low(), chg = battery.charging(), flt = battery.fault();
    battery.update(readBatteryMv(), chargingNow());
    if (battery.pct() != before || battery.low() != low || battery.charging() != chg || battery.fault() != flt) {
      link.statusChanged();
      ble.setBattery(battery.pct());
    }
  }
  if (now - lastStatus > 1000) {         // keep the readable Status value current
    lastStatus = now;
    uint8_t s[sc::STATUS_BYTES];
    link.status(s);
    ble.setStatusValue(s, sizeof(s));
  }
  // Erase ahead for the next swing only while idle: a sector erase blocks ~45 ms, and once
  // armed the sensor's FIFO (1.5 KB, ~28 ms at our rates) must be emptied every ~8 ms.
  if (swingLoop.state() == sc::LOOP_IDLE && !link.sending()) store.maintain();
  // LED: the swing loop's code while it runs, else the idle codes
  sc::LedCode loopLed = swingLoop.led();
  if (loopLed != sc::LED_OFF) ledCode = loopLed;
  else if (!sensorOk || !flashOk) ledCode = sc::LED_ERROR;
  else if (link.sending()) ledCode = sc::LED_SENDING;
  else if (battery.charging()) ledCode = battery.mv() > 4150 ? sc::LED_CHARGED : sc::LED_CHARGING;
  else ledCode = ble.connected() ? sc::LED_CONNECTED : sc::LED_ADVERTISING;
  ledWrite(sc::ledOutput(ledCode, battery.low(), now));
  // sleep: idle on battery, or the battery empty (never mid-swing or while sending)
  bool busy = swingLoop.state() != sc::LOOP_IDLE || link.sending();
  sc::SleepReason why = sleepPolicy.update(millis(), busy, usbPowered(), battery.critical());
  if (why != sc::SLEEP_NONE) goToSleep(why);
  // Idle: give the CPU back for 2 ms (FreeRTOS tickless idle sleeps it until the next tick or event)
  // instead of spinning loop() flat out between swings. Never while arming / armed / capturing (the
  // FIFO must be drained every ~8 ms) or while sending swings. Button, LED codes and Bluetooth
  // requests are unaffected at a 2 ms step.
  if (!busy && !Serial.available()) delay(2);
}
