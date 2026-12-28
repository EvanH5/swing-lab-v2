// Restarts the board when the program hangs (HangWatch) or crashes (hard fault), and says so at the next boot.
//
// A software timer, not the nRF52's own watchdog (WDT): the WDT can't be stopped once started and keeps
// running into the bootloader, and whether this board's bootloader feeds it isn't documented. If it doesn't,
// an upload longer than the timeout would be cut off half-written. What this does not catch: a hang with
// interrupts off, or in a task above the timer's priority.
#pragma once
#include <Arduino.h>
#include "../swingcore/hangwatch.h"

static sc::HangWatch hangWatch;
const uint8_t RESTART_HUNG = 0xA5;           // kept in GPREGRET2 through a software reset (GPREGRET is the bootloader's)
static uint8_t bootMark = 0;

inline void hangMark(uint8_t v) {
  uint8_t sd = 0;
  sd_softdevice_is_enabled(&sd);
  if (sd) { sd_power_gpregret_clr(1, 0xFF); sd_power_gpregret_set(1, v); }
  else NRF_POWER->GPREGRET2 = v;
}

static void hangTimer(TimerHandle_t) {
  if (!hangWatch.hung(millis())) return;
  hangMark(RESTART_HUNG);
  NVIC_SystemReset();
}

// First thing in setup(): read what the last run left, then watch this one.
inline void hangBegin() {
  bootMark = NRF_POWER->GPREGRET2;
  NRF_POWER->GPREGRET2 = 0;
  hangWatch.begin(millis());
  static StaticTimer_t buf;
  TimerHandle_t t = xTimerCreateStatic("hang", pdMS_TO_TICKS(5000), pdTRUE, nullptr, hangTimer, &buf);
  if (t) xTimerStart(t, 0);
}
inline bool restartedAfterHang() { return bootMark == RESTART_HUNG; }
inline bool restartedBySoftware() { return (readResetReason() & POWER_RESETREAS_SREQ_Msk) != 0; }

// The core's handler loops forever.
extern "C" void HardFault_Handler(void) { NVIC_SystemReset(); }
