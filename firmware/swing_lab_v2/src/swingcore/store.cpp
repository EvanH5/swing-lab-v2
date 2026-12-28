#include "store.h"
#include "record.h"
#include <string.h>

namespace sc {

static uint32_t get32(const uint8_t *p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }
static void put32(uint8_t *p, uint32_t v) { for (int i = 0; i < 4; i++) p[i] = (uint8_t)(v >> (8 * i)); }

static const uint16_t META_HEADER = 12;   // magic, seq, len, version
static const uint32_t JOURNAL_OFF = 256;  // journal entries in the meta sector after the meta copy
static const uint32_t JOURNAL_ENTRY = 16; // "GPJ1", u32 id, u32 CRC-32 of the first 8 bytes, 4 x 0x00
static const uint32_t JOURNAL_N = (SECTOR - JOURNAL_OFF) / JOURNAL_ENTRY;
static const uint32_t JOURNAL_MAGIC = 0x314A5047;   // "GPJ1"
static const uint32_t EXT_OFF = 220;              // extension block: "GPX1", u32 seq, lost, checked_id, CRC
static const uint32_t EXT_MAGIC = 0x31585047;      // "GPX1"
static const uint32_t EXT_BYTES = 20;
static_assert(sizeof(DeviceMeta) == META_LEN_V1 + 8, "meta layout: the 0.5.x copy + lost, checked_id");
static_assert(META_HEADER + META_LEN_V1 + 4 <= EXT_OFF && EXT_OFF + EXT_BYTES <= JOURNAL_OFF, "meta sector layout");

bool SwingStore::begin(Flash *f) {
  f_ = f;
  n_ = 0;
  writing_ = false;
  ready_ = 0;
  lost_at_boot_ = false;
  journaled_ = reserved_ = 0;
  uint32_t total = f->size() / SECTOR;
  uint16_t need = sectorsFor(RECORD_MAX);
  if (total < (uint32_t)need * 2 + 2 || total > 65535) return false;
  log_sectors_ = (uint16_t)(total - 2);
  meta_sector_ = log_sectors_;
  loadMeta();
  uint8_t h[ENTRY_HEADER];
  uint32_t max_hdr = 0;   // newest id in any valid header, committed or not (ids are never reused)
  for (uint32_t s = 0; s < log_sectors_;) {
    if (!f_->read(s * SECTOR, h, sizeof(h))) return false;
    uint32_t bytes = get32(h + 8);
    if (memcmp(h, "GPSL", 4) == 0 && crc32(h, 12) == get32(h + 12) && bytes <= RECORD_MAX &&
        s + sectorsFor(bytes) <= log_sectors_) {
      uint32_t hid = get32(h + 4);
      if (hid > max_hdr) max_hdr = hid;
      bool committed = h[16] == 0x00;
      if (!committed && h[18] != 0x00) {
        // Power cut while writing: complete (cut after the last byte, or mid commit byte) = keep it
        // and finish the commit; otherwise mark it dead so the CRC isn't checked again at every boot.
        uint8_t z = 0;
        if (recordIntact((uint16_t)s, hid, bytes)) {
          f_->program(s * SECTOR + 16, &z, 1);
          committed = true;
        } else {
          f_->program(s * SECTOR + 18, &z, 1);
        }
      }
      if (committed) {
        StoreEntry e = {get32(h + 4), bytes, (uint16_t)s, h[17] == 0x00};
        // insert sorted by id (oldest first); keep the newest MAX_ENTRIES
        uint16_t i = n_;
        if (n_ == MAX_ENTRIES) {
          if (e.id < e_[0].id) { s += sectorsFor(bytes); continue; }
          removeAt(0);
          i = n_;
        }
        while (i > 0 && e_[i - 1].id > e.id) { e_[i] = e_[i - 1]; i--; }
        e_[i] = e;
        n_++;
      }
      s += sectorsFor(bytes);
    } else {
      s++;
    }
  }
  if (n_) {
    const StoreEntry &e = e_[n_ - 1];
    head_ = (uint16_t)(e.sector + sectorsFor(e.bytes));
    if (e.id > meta_.last_id) meta_.last_id = e.id;
  } else {
    head_ = 0;
  }
  if (head_ + sectorsFor(RECORD_MAX) > log_sectors_) head_ = 0;
  if (max_hdr > meta_.last_id) meta_.last_id = max_hdr;
  // The swing being written when the power went: its journal id is newer than every stored
  // swing and it isn't in the store. Counted once (checked_id).
  bool torn = false;
  uint32_t j = journalMax(&torn);
  if (j > meta_.last_id) meta_.last_id = j;
  if (torn) {
    // cut while the journal entry was written: the swing was captured and never stored. The id it
    // would have had is skipped. saveMeta() below moves to the other sector, so the half-written
    // entry is no longer in the current sector's journal and isn't counted again.
    j = (meta_.last_id > newestId() ? meta_.last_id : newestId()) + 1;
    meta_.last_id = j;
  }
  if (j && j > meta_.checked_id && j > newestId() && find(j) < 0) {
    meta_.lost++;
    meta_.checked_id = j;
    lost_at_boot_ = true;
    saveMeta();
  }
  return true;
}

bool SwingStore::recordIntact(uint16_t s, uint32_t id, uint32_t bytes) {
  if (bytes < 68) return false;
  uint8_t b[256];
  uint32_t base = s * SECTOR + ENTRY_HEADER, crc = 0;
  for (uint32_t off = 0; off < bytes - 4;) {
    uint32_t n = bytes - 4 - off < sizeof(b) ? bytes - 4 - off : sizeof(b);
    if (!f_->read(base + off, b, n)) return false;
    if (off == 0 && (n < 12 || memcmp(b, "GPS2", 4) != 0 || get32(b + 8) != id)) return false;
    crc = crc32(b, n, crc);
    off += n;
  }
  if (!f_->read(base + bytes - 4, b, 4)) return false;
  return get32(b) == crc;
}

bool SwingStore::zeroHeader(uint16_t s) {
  uint8_t h[4];
  if (!f_->read(s * SECTOR, h, 4) || memcmp(h, "GPSL", 4) != 0) return true;
  uint8_t z[16];
  memset(z, 0, sizeof z);
  return f_->program(s * SECTOR, z, sizeof z);
}

bool SwingStore::journal(uint32_t id) {
  uint8_t e[JOURNAL_ENTRY], b[256];
  put32(e, JOURNAL_MAGIC);
  put32(e + 4, id);
  put32(e + 8, crc32(e, 8));
  memset(e + 12, 0, 4);
  for (int attempt = 0; attempt < 2; attempt++) {
    uint32_t base = (meta_sector_ + meta_slot_) * SECTOR + JOURNAL_OFF;
    for (uint32_t off = 0; off < JOURNAL_N * JOURNAL_ENTRY; off += sizeof(b)) {
      if (!f_->read(base + off, b, sizeof(b))) return false;
      for (uint32_t k = 0; k < sizeof(b); k += JOURNAL_ENTRY) {
        bool erased = true;
        for (uint32_t i = 0; i < JOURNAL_ENTRY; i++) erased &= b[k + i] == 0xFF;
        if (erased) return f_->program(base + off + k, e, JOURNAL_ENTRY);
      }
    }
    if (!saveMeta()) return false;   // the tail is full: the meta copy moves to the other (fresh) sector
  }
  return false;
}

// Newest valid journal id in either meta sector (ids are never reused). *torn = the current
// sector's journal ends in one half-written entry: the power went while a swing was being reserved.
// Only the current sector counts: its erase finished before its meta copy was written, so a bad
// entry there can only be a cut write (the other sector may be left half-erased by a cut).
uint32_t SwingStore::journalMax(bool *torn) {
  uint8_t b[256];
  uint32_t best = 0;
  *torn = false;
  for (uint8_t slot = 0; slot < 2; slot++) {
    uint32_t base = (meta_sector_ + slot) * SECTOR + JOURNAL_OFF;
    uint32_t bad = 0;
    bool after_bad = false;           // a used entry after the bad one
    for (uint32_t off = 0; off < JOURNAL_N * JOURNAL_ENTRY; off += sizeof(b)) {
      if (!f_->read(base + off, b, sizeof(b))) { bad = 2; break; }
      for (uint32_t k = 0; k < sizeof(b); k += JOURNAL_ENTRY) {
        const uint8_t *e = b + k;
        bool erased = true;
        for (uint32_t i = 0; i < JOURNAL_ENTRY; i++) erased &= e[i] == 0xFF;
        if (erased) continue;
        if (bad) after_bad = true;
        if (get32(e) == JOURNAL_MAGIC && crc32(e, 8) == get32(e + 8)) {
          if (get32(e + 4) > best) best = get32(e + 4);
        } else {
          bad++;
          after_bad = false;
        }
      }
    }
    if (slot == meta_slot_ && meta_found_ && bad == 1 && !after_bad) *torn = true;
  }
  return best;
}

void SwingStore::markLost(uint32_t id) {
  // every byte written and only the commit byte failed: the next boot finds the record intact and
  // keeps it, so it isn't lost
  bool complete = writing_ && w_off_ == w_bytes_;
  writing_ = false;
  reserved_ = 0;
  if (!complete) meta_.lost++;
  uint32_t c = id > journaled_ ? id : journaled_;
  if (c > meta_.checked_id) meta_.checked_id = c;
  saveMeta();
}

int SwingStore::find(uint32_t id) const {
  for (uint16_t i = 0; i < n_; i++)
    if (e_[i].id == id) return i;
  return -1;
}

uint16_t SwingStore::unsent() const {
  uint16_t k = 0;
  for (uint16_t i = 0; i < n_; i++) k += !e_[i].acked;
  return k;
}

void SwingStore::removeAt(uint16_t i) {
  for (; i + 1 < n_; i++) e_[i] = e_[i + 1];
  n_--;
}

void SwingStore::evictCovering(uint16_t s) {
  bool lost = false;
  for (uint16_t i = 0; i < n_;) {
    const StoreEntry &e = e_[i];
    if (s >= e.sector && s < e.sector + sectorsFor(e.bytes)) {
      if (!e.acked) { meta_.dropped++; lost = true; }
      removeAt(i);
    } else {
      i++;
    }
  }
  if (lost) saveMeta();   // counted before the header goes: a power cut can over-count, never under-count
}

bool SwingStore::sectorErased(uint16_t s) {
  uint8_t b[256];
  for (uint32_t off = 0; off < SECTOR; off += sizeof(b)) {
    if (!f_->read(s * SECTOR + off, b, sizeof(b))) return false;
    for (uint32_t i = 0; i < sizeof(b); i++)
      if (b[i] != 0xFF) return false;
  }
  return true;
}

bool SwingStore::clearSector(uint16_t s) {
  evictCovering(s);
  if (sectorErased(s)) return true;
  if (!zeroHeader(s)) return false;   // a cut erase must not leave a valid header on half-erased data
  erases_++;
  return f_->eraseSector(s * SECTOR);
}

bool SwingStore::maintain() {
  if (!f_ || writing_) return false;
  uint16_t need = sectorsFor(RECORD_MAX);
  if (ready_ >= need) return false;
  if (!clearSector((uint16_t)(head_ + ready_))) return false;
  ready_++;
  return ready_ < need;
}

uint32_t SwingStore::reserve() {
  if (!f_ || writing_) return 0;
  if (reserved_) return reserved_;
  uint32_t id = (meta_.last_id > newestId() ? meta_.last_id : newestId()) + 1;
  if (!journal(id)) return 0;
  journaled_ = reserved_ = id;
  meta_.last_id = id;
  return id;
}

uint32_t SwingStore::beginRecord(uint32_t bytes) {
  if (!f_ || writing_ || bytes > RECORD_MAX || bytes < 68) return 0;
  uint16_t need = sectorsFor(bytes);
  for (uint16_t k = ready_; k < need; k++)
    if (!clearSector((uint16_t)(head_ + k))) return 0;
  uint32_t id = reserve();
  if (!id) return 0;
  reserved_ = 0;
  uint8_t h[16];
  memcpy(h, "GPSL", 4);
  put32(h + 4, id);
  put32(h + 8, bytes);
  put32(h + 12, crc32(h, 12));
  if (!f_->program(head_ * SECTOR, h, sizeof(h))) return 0;
  meta_.last_id = id;
  writing_ = true;
  w_id_ = id;
  w_bytes_ = bytes;
  w_off_ = 0;
  w_sector_ = head_;
  ready_ = 0;
  head_ = (uint16_t)(head_ + need);
  if (head_ + sectorsFor(RECORD_MAX) > log_sectors_) head_ = 0;
  return id;
}

bool SwingStore::append(const uint8_t *p, uint32_t n) {
  if (!writing_ || w_off_ + n > w_bytes_) return false;
  if (!f_->program(w_sector_ * SECTOR + ENTRY_HEADER + w_off_, p, n)) return false;
  w_off_ += n;
  return true;
}

bool SwingStore::commit() {
  if (!writing_ || w_off_ != w_bytes_) return false;
  uint8_t z = 0;
  if (!f_->program(w_sector_ * SECTOR + 16, &z, 1)) return false;
  writing_ = false;
  if (n_ == MAX_ENTRIES) {
    bool lost = !e_[0].acked;
    removeAt(0);
    if (lost) { meta_.dropped++; saveMeta(); }
  }
  e_[n_++] = {w_id_, w_bytes_, w_sector_, false};
  return true;
}

bool SwingStore::read(uint32_t id, uint32_t off, uint8_t *p, uint32_t n) {
  int i = find(id);
  if (i < 0 || off + n > e_[i].bytes) return false;
  return f_->read(e_[i].sector * SECTOR + ENTRY_HEADER + off, p, n);
}

bool SwingStore::ack(uint32_t id) {
  int i = find(id);
  if (i < 0) return false;
  if (e_[i].acked) return true;
  uint8_t z = 0;
  if (!f_->program(e_[i].sector * SECTOR + 17, &z, 1)) return false;
  e_[i].acked = true;
  return true;
}

bool SwingStore::eraseAll() {
  if (writing_) return false;
  if (newestId() > meta_.last_id) meta_.last_id = newestId();
  if (meta_.last_id > meta_.checked_id) meta_.checked_id = meta_.last_id;   // no "lost" swing after this
  reserved_ = 0;
  if (!saveMeta()) return false;
  // Erasing each entry's first sector removes its header (zeroed first, in case the erase is
  // cut); the rest is erased when the log comes round to it.
  for (uint16_t i = 0; i < n_; i++) {
    if (!zeroHeader(e_[i].sector)) return false;
    erases_++;
    if (!f_->eraseSector(e_[i].sector * SECTOR)) return false;
  }
  n_ = 0;
  head_ = 0;
  ready_ = 0;
  return true;
}

bool SwingStore::loadMeta() {
  uint8_t buf[META_HEADER + META_LEN_V1 + 4];
  bool found = false;
  for (uint8_t slot = 0; slot < 2; slot++) {
    if (!f_->read((meta_sector_ + slot) * SECTOR, buf, sizeof(buf))) continue;
    uint32_t seq = get32(buf + 4);
    uint16_t len = (uint16_t)(buf[8] | (buf[9] << 8));
    if (get32(buf) != META_MAGIC || len != META_LEN_V1) continue;
    if (crc32(buf, META_HEADER + len) != get32(buf + META_HEADER + len)) continue;
    if (found && seq <= meta_seq_) continue;
    meta_ = DeviceMeta();
    memcpy(&meta_, buf + META_HEADER, META_LEN_V1);
    // the extension (lost, checked_id): written before the copy in the same save; a copy written by
    // 0.5.x has none, which leaves both at 0
    uint8_t x[EXT_BYTES];
    if (f_->read((meta_sector_ + slot) * SECTOR + EXT_OFF, x, sizeof x) && get32(x) == EXT_MAGIC &&
        get32(x + 4) == seq && crc32(x, 16) == get32(x + 16)) {
      meta_.lost = get32(x + 8);
      meta_.checked_id = get32(x + 12);
    }
    meta_seq_ = seq;
    meta_slot_ = slot;
    found = true;
  }
  meta_found_ = found;
  if (!found) {
    meta_ = DeviceMeta();
    meta_seq_ = 0;
    meta_slot_ = 1;   // first save goes to slot 0
  }
  return found;
}

bool SwingStore::saveMeta() {
  uint8_t buf[META_HEADER + META_LEN_V1 + 4];
  uint8_t slot = meta_slot_ ^ 1;
  uint32_t seq = meta_seq_ + 1;
  put32(buf, META_MAGIC);
  put32(buf + 4, seq);
  buf[8] = (uint8_t)META_LEN_V1;
  buf[9] = (uint8_t)(META_LEN_V1 >> 8);
  buf[10] = 2;   // meta version (2: + the extension block); 0.5.x doesn't check it
  buf[11] = 0;
  memcpy(buf + META_HEADER, &meta_, META_LEN_V1);
  put32(buf + META_HEADER + META_LEN_V1, crc32(buf, META_HEADER + META_LEN_V1));
  uint8_t x[EXT_BYTES];
  put32(x, EXT_MAGIC);
  put32(x + 4, seq);
  put32(x + 8, meta_.lost);
  put32(x + 12, meta_.checked_id);
  put32(x + 16, crc32(x, 16));
  uint32_t base = (meta_sector_ + slot) * SECTOR;
  erases_++;
  if (!f_->eraseSector(base)) return false;
  // The copy goes last: a valid copy means its extension and the pending journal entry are complete.
  if (!f_->program(base + EXT_OFF, x, sizeof x)) return false;
  uint32_t pending = writing_ ? w_id_ : reserved_;   // a swing reserved or being written: its journal
  if (pending) {                                      // entry moves to the new current sector
    uint8_t e[JOURNAL_ENTRY];
    put32(e, JOURNAL_MAGIC);
    put32(e + 4, pending);
    put32(e + 8, crc32(e, 8));
    memset(e + 12, 0, 4);
    if (!f_->program(base + JOURNAL_OFF, e, JOURNAL_ENTRY)) return false;
  }
  if (!f_->program(base, buf, sizeof(buf))) return false;
  meta_seq_ = seq;
  meta_slot_ = slot;
  meta_found_ = true;
  return true;
}

}  // namespace sc
