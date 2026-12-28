// Has the main loop stopped? (overhaul F3, 2026-12-21) Hardware-free: the sketch feeds it from loop() and from
// every wait that is allowed to take long, and a timer task asks hung() every few seconds (src/hw/hang_hw.h),
// which restarts the board. Without it a frozen club stays dead until its battery is unplugged: there is no switch.
#pragma once
#include <stdint.h>

namespace sc {

const uint32_t HANG_LIMIT_MS = 30000;        // the longest honest pause is a few seconds (a dry run, saving a swing)
const uint32_t HANG_USB_LIMIT_MS = 300000;   // while text goes to a Mac that may have stopped reading for a while

class HangWatch {
 public:
  void begin(uint32_t now) { last_ = now; limit_ = HANG_LIMIT_MS; on_ = true; }
  void feed(uint32_t now) { last_ = now; }
  void setLimit(uint32_t ms, uint32_t now) { last_ = now; limit_ = ms; }
  // Written by the loop task, read by the timer task: `now` may be read just before a feed, so a time
  // "before" the last feed is not a wrap-around but a loop that is alive.
  bool hung(uint32_t now) const { int32_t d = (int32_t)(now - last_); return on_ && d > 0 && (uint32_t)d > limit_; }

 private:
  volatile uint32_t last_ = 0, limit_ = HANG_LIMIT_MS;
  volatile bool on_ = false;
};

}  // namespace sc
