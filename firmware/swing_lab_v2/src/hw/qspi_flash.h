// The XIAO nRF52840's on-board 2 MB QSPI flash (Puya P25Q16H) as an sc::Flash for the
// swing store. Adafruit_SPIFlash ships with the Seeed core but doesn't list the P25Q16H,
// so its description is given here (values as Seeed's examples use them).
// VERIFY at G1: getJEDECID() must read 0x856015 (manufacturer 0x85, type 0x60, 2 MB).
#pragma once
#include <Arduino.h>
#include <Adafruit_SPIFlash.h>
#include "../swingcore/store.h"

static const SPIFlash_Device_t P25Q16H_DEVICE = {
    /*total_size*/ (1UL << 21),
    /*start_up_time_us*/ 10000,
    /*manufacturer_id*/ 0x85,
    /*memory_type*/ 0x60,
    /*capacity*/ 0x15,
    /*max_clock_speed_mhz*/ 55,
    /*quad_enable_bit_mask*/ 0x02,
    /*has_sector_protection*/ false,
    /*supports_fast_read*/ true,
    /*supports_qspi*/ true,
    /*supports_qspi_writes*/ true,
    /*write_status_register_split*/ false,
    /*single_status_byte*/ false,
    /*is_fram*/ false,
};

class QspiFlash : public sc::Flash {
 public:
  QspiFlash() : flash_(&transport_) {}
  // A flash in deep power-down (put there before the board slept, and kept there while the battery or USB
  // feeds it) ignores every command but "release" (0xAB). The QSPI peripheral can't be trusted to send it:
  // starting it waits for the flash's status to read "not busy", and a sleeping flash never does, so the
  // release most likely never went out (2026-12-26: the store failed after a low-battery sleep, fast red LED).
  // So the release is clocked out by hand first, every time; on an awake flash it's harmless.
  bool begin() {
    if (began_) flash_.end();                    // 'f' again: pins back to GPIO, the old chip ID forgotten
    began_ = true;
    releaseByHand();
    return ok_ = flash_.begin(&P25Q16H_DEVICE, 1);
  }
  bool ok() const { return ok_; }
  uint32_t jedec() { return flash_.getJEDECID(); }

  uint32_t size() override { return ok_ ? flash_.size() : 0; }
  bool read(uint32_t a, uint8_t *p, uint32_t n) override { return flash_.readBuffer(a, p, n) == n; }
  bool program(uint32_t a, const uint8_t *p, uint32_t n) override { return flash_.writeBuffer(a, p, n) == n; }
  bool eraseSector(uint32_t a) override { return flash_.eraseSector(a / sc::SECTOR); }

  // Deep power-down before the board sleeps (~1 uA instead of ~15 uA standby, datasheet: VERIFY).
  void sleep() { if (began_) transport_.runCommand(0xB9); }

 private:
  // 0xAB in SPI mode 0, MSB first, on plain GPIOs (slow, far below the flash's limit). IO2 (WP) and
  // IO3 (HOLD) stay high. The wait covers tRES1 (about 30 us, datasheet: VERIFY) with room to spare.
  static void releaseByHand() {
    digitalWrite(PIN_QSPI_CS, HIGH);
    digitalWrite(PIN_QSPI_SCK, LOW);
    digitalWrite(PIN_QSPI_IO2, HIGH);
    digitalWrite(PIN_QSPI_IO3, HIGH);
    pinMode(PIN_QSPI_CS, OUTPUT);
    pinMode(PIN_QSPI_SCK, OUTPUT);
    pinMode(PIN_QSPI_IO0, OUTPUT);
    pinMode(PIN_QSPI_IO2, OUTPUT);
    pinMode(PIN_QSPI_IO3, OUTPUT);
    delayMicroseconds(10);
    digitalWrite(PIN_QSPI_CS, LOW);
    delayMicroseconds(1);
    for (uint8_t bit = 0x80; bit; bit >>= 1) {
      digitalWrite(PIN_QSPI_IO0, (0xAB & bit) ? HIGH : LOW);
      delayMicroseconds(1);
      digitalWrite(PIN_QSPI_SCK, HIGH);
      delayMicroseconds(1);
      digitalWrite(PIN_QSPI_SCK, LOW);
    }
    delayMicroseconds(1);
    digitalWrite(PIN_QSPI_CS, HIGH);
    delayMicroseconds(100);
  }

  Adafruit_FlashTransport_QSPI transport_;   // pins from the XIAO variant (PIN_QSPI_*)
  Adafruit_SPIFlash flash_;
  bool ok_ = false, began_ = false;
};
