// Swing store (D16): every swing record is written to the 2 MB QSPI flash first and
// sent over Bluetooth afterwards; it stays until the Mac acknowledges it, and space is
// then reused oldest first. Hardware-independent: the flash is an abstract NOR device
// (erase a 4 KB sector to 0xFF, programming can only clear bits). The host tests use a
// RAM fake with exactly those rules; the board uses the XIAO's P25Q16H (src/hw/).
//
// Layout: a circular log of entries in sectors [0, logSectors), then 2 meta sectors.
// Entry (starts on a sector boundary):
//   0  "GPSL"   4  u32 swing id   8  u32 record bytes   12  u32 CRC-32 of bytes 0..11
//   16 u8 committed (0xFF while writing, 0x00 when the record is complete)
//   17 u8 acked     (0xFF, 0x00 once the Mac has the swing)
//   18..31 0xFF     32.. the record (swingcore/record.h)
//   18 u8 dead      (0x00 = uncommitted and its record CRC failed: skip it at boot)
// Records never straddle the end of the log: a record that doesn't fit before the end
// starts again at sector 0.
//
// Power cuts (fault-injection hardening, 2026-11-30): before a record's header is written,
// a 16-byte journal entry with its id is appended in the tail of the current meta sector
// (offset 256 on; a program, no erase). At boot an entry with a valid header but no clean
// commit byte is kept if its record CRC checks out (the cut came after the last byte: the
// commit is finished), else marked dead. If the newest journal id isn't in the store and is
// newer than every stored swing, that swing was lost: meta().lost counts it once
// (meta().checked_id). Ids are never given out twice (journal + headers + meta.last_id).
// Journal entries are written only to the current meta sector (the one with the newest copy);
// saveMeta() moves to the other sector and copies the pending entry across, so a meta save
// between reserve() and commit() (evicting unsent swings) can't lose it. A single half-written
// entry at the end of the current sector's journal counts as lost too.
// Before an evicted entry's first sector is erased its header is zeroed, so a cut erase
// can't bring a half-erased swing back. A cut between counting an unsent swing as dropped
// and zeroing its header can count it once too often; never too few.
//
// Writing evicts the oldest entries ahead of the write position; an evicted entry that
// was never acknowledged is counted in meta().dropped (and reported in Status), never
// dropped silently. maintain() erases ahead of the write position while the board is
// idle, so writing a swing only has to program it (~0.3 s instead of ~1.5 s, estimate).
#pragma once
#include <stdint.h>

namespace sc {

class Flash {
 public:
  virtual ~Flash() {}
  virtual uint32_t size() = 0;                                        // bytes
  virtual bool read(uint32_t addr, uint8_t *p, uint32_t n) = 0;
  virtual bool program(uint32_t addr, const uint8_t *p, uint32_t n) = 0;  // any length
  virtual bool eraseSector(uint32_t addr) = 0;                         // 4 KB, addr aligned
};

const uint32_t SECTOR = 4096;
const uint32_t ENTRY_HEADER = 32;
const uint32_t SUMMARY_MAX = 16384;                                    // report text limit
const uint32_t RECORD_MAX = 64 + SUMMARY_MAX + 20u * 6720u + 4;          // 3.5 s ring + summary
const uint16_t MAX_ENTRIES = 64;
const uint32_t META_MAGIC = 0x4D535047;                                // "GPSM"

// Kept in the two meta sectors (written alternately with a sequence number and CRC).
struct DeviceMeta {
  uint32_t last_id = 0;        // highest swing id ever used (ids are never reused)
  uint32_t dropped = 0;        // un-acknowledged swings overwritten because the flash was full
  uint32_t boots = 0;          // restarts (the sketch counts them; dates unsynced swings)
  uint8_t settings[64] = {0};  // encoded Settings (settings.h); all 0 = defaults
  uint8_t cal[128] = {0};      // calibration blob (accel offset/scale, club axes), owner: the sketch
  // 2026-11-30: kept in a separate CRC'd block after the 204-byte copy (offset 220), so sketch
  // 0.5.x can still read the copy (settings, calibration, ids) if it is ever flashed back.
  uint32_t lost = 0;           // swings lost to a power cut or a flash write error
  uint32_t checked_id = 0;     // newest journal id already checked for a power cut
};
const uint16_t META_LEN_V1 = 204;   // the copy 0.5.x writes and reads: everything up to `lost`

struct StoreEntry {
  uint32_t id, bytes;
  uint16_t sector;
  bool acked;
};

class SwingStore {
 public:
  // Scans the flash. Returns false if the flash is unusable (too small / read fails).
  bool begin(Flash *f);

  // Entries oldest first.
  uint16_t count() const { return n_; }
  const StoreEntry &entry(uint16_t i) const { return e_[i]; }
  int find(uint32_t id) const;                // index or -1
  uint16_t unsent() const;
  uint32_t newestId() const { return n_ ? e_[n_ - 1].id : 0; }

  // A swing was captured: its id is written to the journal now (16 bytes, no erase), so a
  // power cut anywhere until its commit counts it in meta().lost at the next boot.
  // Returns the id (0 = flash error). beginRecord uses it; calling it again returns the same id.
  uint32_t reserve();
  // Writing a record: begin (reserves an id if reserve() wasn't called, erases space),
  // append in order, commit. Returns the new swing id from beginRecord (0 = failed).
  uint32_t beginRecord(uint32_t bytes);
  bool append(const uint8_t *p, uint32_t n);
  bool commit();
  void abort() { writing_ = false; }
  // A swing couldn't be stored (flash error, or no space reserved): counted in meta().lost.
  // id = what beginRecord returned (0 if it failed). Saves meta.
  void markLost(uint32_t id);
  // Boot found that the swing being written when the power went was lost (for the boot line).
  bool lostAtBoot() const { return lost_at_boot_; }

  bool read(uint32_t id, uint32_t offset, uint8_t *p, uint32_t n);
  bool ack(uint32_t id);
  bool eraseAll();                             // keeps meta (ids keep counting up)

  // Idle work: makes sure the space for the next record is erased, one sector per call.
  // Returns true while there's more to do.
  bool maintain();

  // Settings, calibration and counters.
  DeviceMeta &meta() { return meta_; }
  bool saveMeta();

  // Free space before the oldest un-acked swing would be overwritten (bytes, estimate of
  // how many more swings fit = this / typical record size).
  uint32_t logBytes() const { return log_sectors_ * SECTOR; }

  // For the tests.
  uint16_t headSector() const { return head_; }
  uint32_t erases() const { return erases_; }

 private:
  bool loadMeta();
  bool journal(uint32_t id);                   // appends "writing id" to the current meta sector
  uint32_t journalMax(bool *torn);             // newest valid journal id (0 = none); torn = half-written entry
  bool recordIntact(uint16_t s, uint32_t id, uint32_t bytes);
  bool zeroHeader(uint16_t s);
  uint16_t sectorsFor(uint32_t bytes) const { return (uint16_t)((ENTRY_HEADER + bytes + SECTOR - 1) / SECTOR); }
  bool sectorErased(uint16_t s);
  bool clearSector(uint16_t s);               // evicts whatever lives there, then erases
  void evictCovering(uint16_t s);
  void removeAt(uint16_t i);

  Flash *f_ = nullptr;
  uint16_t log_sectors_ = 0, meta_sector_ = 0;
  StoreEntry e_[MAX_ENTRIES];
  uint16_t n_ = 0;
  uint16_t head_ = 0;                          // next record starts here
  uint16_t ready_ = 0;                         // sectors from head_ known to be erased
  DeviceMeta meta_;
  uint32_t meta_seq_ = 0;
  uint8_t meta_slot_ = 0;
  // write in progress
  bool writing_ = false;
  uint32_t w_id_ = 0, w_bytes_ = 0, w_off_ = 0;
  uint16_t w_sector_ = 0;
  uint32_t erases_ = 0;
  bool lost_at_boot_ = false;
  bool meta_found_ = false;                    // a valid meta copy exists (the current sector is known)
  uint32_t journaled_ = 0;                     // last id written to the journal
  uint32_t reserved_ = 0;                      // reserved for the next record (0 = none)
};

}  // namespace sc
