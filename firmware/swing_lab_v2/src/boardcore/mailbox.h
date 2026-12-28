// The Bluetooth request mailbox between the radio's callbacks (Bluefruit runs them in its own
// task) and loop() (moved out of src/hw/ble_link.h 2026-11-30 so the host tests cover it; no
// Arduino headers). The callbacks only fill it; loop() hands it to the Link. Each connection
// gets a number: a request written just before a disconnect is dropped, never handed to the
// next connection (it would get chunks it never asked for).
#pragma once
#include <string.h>
#include "../swingcore/link.h"

namespace sc {

class Mailbox {
 public:
  // radio task
  void connected(uint16_t mtu) { gen_++; mtu_ = mtu; conn_ = true; changed_ = true; }
  void disconnected() { gen_++; conn_ = false; changed_ = true; mtu_ = 23; }
  void setMtu(uint16_t mtu) { mtu_ = mtu; }   // the exchange finished (read in the radio task)
  // A Control write. false = one is already waiting (the Mac sends one request at a time).
  bool put(const uint8_t *d, uint16_t n) {
    if (ready_) return false;
    if (n > sizeof(mail_)) n = sizeof(mail_);
    memcpy(mail_, d, n);
    len_ = n;
    mail_gen_ = gen_;
    __asm__ volatile("" ::: "memory");   // the request is complete before it's marked ready
    ready_ = true;
    return true;
  }
  bool connectedNow() const { return conn_; }
  uint16_t mtu() const { return mtu_; }

  // loop(): the connection change first, then the request if it belongs to this connection.
  void service(Link &link) {
    if (changed_) {
      changed_ = false;
      if (conn_) link.connected();
      else link.disconnected();
    }
    if (ready_) {
      __asm__ volatile("" ::: "memory");
      if (mail_gen_ == gen_ && conn_) link.controlWrite(mail_, len_);
      else dropped_++;
      ready_ = false;
    }
  }
  uint32_t dropped() const { return dropped_; }   // stale requests thrown away

 private:
  volatile bool conn_ = false, changed_ = false, ready_ = false;
  volatile uint32_t gen_ = 0, mail_gen_ = 0;
  volatile uint16_t mtu_ = 23;
  uint8_t mail_[LINK_MAX_NOTIFY];
  volatile uint16_t len_ = 0;
  uint32_t dropped_ = 0;
};

}  // namespace sc
