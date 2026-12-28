#include "fifo.h"

namespace lsm {

static inline int16_t le16(const uint8_t *p) { return (int16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8)); }

void FifoParser::reset() {
  for (int i = 0; i < 3; i++) { cur_.g[i] = cur_.a[i] = cur_.h[i] = 0; hg_peak_[i] = 0; }
  cur_.t_us = 0;
  cur_.fresh = 0;
  out_ = cur_;
  cnt_ = -1;
  have_ts_ = false;
  ts0_ = 0;
  ts0_set_ = false;
  last_t_ = 0;
  base_us_ = 0;
  any_row_ = false;
  hg_peak_t_ = 0;
  st_ = FifoStats();
  ts_bad_ = have_last_ticks_ = false;
  cand_n_ = 0;
  max_step_ = 0;
  relaxed_ = true;
}

bool FifoParser::timeOf(uint32_t ticks, uint32_t *t_us) const {
  if (!ts0_set_) return false;
  int64_t ps = (int64_t)(int32_t)(ticks - (uint32_t)ts0_) * (int64_t)tick_ps_;
  *t_us = (uint32_t)((int64_t)base_us_ + (ps >= 0 ? ps + 500000 : ps - 500000) / 1000000);
  return true;
}

bool FifoParser::close() {
  if (cnt_ < 0) return false;
  if (strict_ && ((cur_.fresh & 0x0F) != 0x0F || ts_bad_)) {   // incomplete or a bad timestamp: drop it
    st_.dropped_rows++;
    relaxed_ = true;                                         // rows were lost: the next timestamp may jump
    cur_.fresh = 0;
    have_ts_ = ts_bad_ = false;
    cnt_ = -1;
    return false;
  }
  if (!have_ts_) {
    cur_.t_us = any_row_ ? last_t_ + (uint32_t)(period_us_ + 0.5f) : 0;
    st_.missing_ts++;
  }
  if ((cur_.fresh & 0x07) != 0x07) st_.incomplete_rows++;
  out_ = cur_;
  last_t_ = cur_.t_us;
  any_row_ = true;
  st_.rows++;
  cur_.fresh = 0;          // values carry over, fresh bits don't
  have_ts_ = false;
  cnt_ = -1;
  return true;
}

bool FifoParser::feed(const uint8_t *w) {
  st_.words++;
  uint8_t tag = (uint8_t)(w[0] >> 3);
  int8_t cnt = (int8_t)((w[0] >> 1) & 0x03);
  if (tag == TAG_EMPTY) { if (strict_ && cnt_ >= 0) relaxed_ = true; return false; }   // mid-row: a word was lost
  bool known = tag == TAG_GY || tag == TAG_XL || tag == TAG_XL_HG || tag == TAG_TS || tag == TAG_HG_PEAK;
  if (strict_ && !known) { st_.unknown_tags++; relaxed_ = true; return false; }   // junk (e.g. 0xFF): not a row boundary
  bool done = false;
  if (cnt_ >= 0 && cnt != cnt_) done = close();
  if (cnt_ < 0) cnt_ = cnt;
  const uint8_t *d = w + 1;
  switch (tag) {
    case TAG_GY: for (int i = 0; i < 3; i++) cur_.g[i] = le16(d + 2 * i); cur_.fresh |= 1; break;
    case TAG_XL: for (int i = 0; i < 3; i++) cur_.a[i] = le16(d + 2 * i); cur_.fresh |= 2; break;
    case TAG_XL_HG: for (int i = 0; i < 3; i++) cur_.h[i] = le16(d + 2 * i); cur_.fresh |= 4; break;
    case TAG_TS: {
      uint32_t ticks = (uint32_t)d[0] | ((uint32_t)d[1] << 8) | ((uint32_t)d[2] << 16) | ((uint32_t)d[3] << 24);
      if (strict_ && have_last_ticks_) {
        int32_t step = (int32_t)(ticks - last_ticks_);
        // one sample = 24 counts; a bigger step only after an overrun or a restart (relaxed_)
        if (!two_) two_ = 2u * (uint32_t)((double)period_us_ * 1e6 / tick_ps_ + 0.5);   // 2 samples (48 at 1.92 kHz)
        uint32_t limit = !relaxed_ ? two_ : max_step_ ? max_step_ : (uint32_t)(1000000000000LL / tick_ps_);
        bool bad = step <= 0 || (uint32_t)step > limit;
        if (bad) {
          // rejected; but if the rejected ones agree with each other (steps of a few samples), the stream
          // really is there: after four, take it
          int32_t cs = (int32_t)(ticks - cand_ticks_);
          cand_n_ = (cand_n_ && cs > 0 && cs <= 200) ? (uint8_t)(cand_n_ + 1) : 1;
          cand_ticks_ = ticks;
          if (cand_n_ < 4) {
            st_.bad_ts++;
            ts_bad_ = true;
            break;
          }
        }
        cand_n_ = 0;
      }
      relaxed_ = false;
      last_ticks_ = ticks;
      have_last_ticks_ = true;
      if (!ts0_set_) { ts0_ = ticks; ts0_set_ = true; }
      // signed: a timestamp a little before ts0_ (after rebaseAt) gives a slightly earlier time, not ~2^32
      // counts later (strict mode drops such rows anyway); the difference wraps cleanly within 12 h
      int32_t dt = (int32_t)(ticks - (uint32_t)ts0_);
      int64_t ps = (int64_t)dt * (int64_t)tick_ps_;
      cur_.t_us = (uint32_t)((int64_t)base_us_ + (ps >= 0 ? ps + 500000 : ps - 500000) / 1000000);
      cur_.fresh |= 8;
      have_ts_ = true;
      break;
    }
    case TAG_HG_PEAK:
      for (int i = 0; i < 3; i++) hg_peak_[i] = le16(d + 2 * i);
      hg_peak_t_ = have_ts_ ? cur_.t_us : last_t_;
      st_.hg_peaks++;
      break;
    default: st_.unknown_tags++; break;
  }
  return done;
}

bool FifoParser::flush() { return close(); }

static void putWord(uint8_t *o, uint8_t tag, uint8_t slot, const int16_t *v) {
  o[0] = (uint8_t)((tag << 3) | ((slot & 3) << 1));
  for (int i = 0; i < 3; i++) { o[1 + 2 * i] = (uint8_t)(v[i] & 0xFF); o[2 + 2 * i] = (uint8_t)((uint16_t)v[i] >> 8); }
}

uint32_t tickPsFromFreqFine(int8_t f) {
  return (uint32_t)(1e12 / (46080.0 * (1.0 + 0.0013 * (double)f)) + 0.5);
}

uint32_t encodeRow(const Row &r, uint8_t slot, bool with_ts, uint8_t *o, uint32_t tick_ps) {
  uint32_t n = 0;
  if (with_ts) {
    uint32_t ticks = (uint32_t)(((uint64_t)r.t_us * 1000000u + tick_ps / 2) / tick_ps);   // nearest count
    o[0] = (uint8_t)((TAG_TS << 3) | ((slot & 3) << 1));
    o[1] = (uint8_t)ticks; o[2] = (uint8_t)(ticks >> 8); o[3] = (uint8_t)(ticks >> 16); o[4] = (uint8_t)(ticks >> 24);
    o[5] = o[6] = 0;
    n += 7;
  }
  putWord(o + n, TAG_GY, slot, r.g); n += 7;
  putWord(o + n, TAG_XL, slot, r.a); n += 7;
  putWord(o + n, TAG_XL_HG, slot, r.h); n += 7;
  return n;
}

}  // namespace lsm
