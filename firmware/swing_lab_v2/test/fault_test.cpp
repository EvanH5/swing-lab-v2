// Fault injection (hardening before the club build, 2026-11-30): faults the club will meet
// injected into the board's own code paths, with what must hold afterwards. So far: power cuts
// and a full flash (swing store). Coming in the next steps: sensor resets, FIFO overrun, SPI
// garbage, Bluetooth drop-outs, battery reading faults.
//   fault_test [<v2 sim ball.csv> <v2 sim air.csv>]
// Prints PASS/FAIL lines and "RESULT: PASS/FAIL"; run_tests.py section 15.
//
// Flash: a RAM NOR flash that loses power after a chosen number of programmed bytes (the
// byte being programmed is left half-programmed) or during a chosen erase (the sector is
// left half-erased); every operation fails from then on, until reboot().
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "../src/swingcore/link.h"
#include "../src/swingcore/record.h"
#include "../src/swingcore/store.h"
#include "../src/boardcore/mailbox.h"
#include "../src/boardcore/swingsave.h"
#include "fault_sensor.h"
#include "../src/swingcore/report.h"
#include "../src/swingcore/capture.h"
#include "../src/swingcore/power.h"
#include "../src/swingcore/sleep.h"

using namespace sc;

static int fails = 0;
static void check(bool ok, const std::string &m) {
  printf("%s %s\n", ok ? "PASS" : "FAIL", m.c_str());
  if (!ok) fails++;
}

// ---------------------------------------------------------------- fault flash
struct FaultFlash : Flash {
  std::vector<uint8_t> m;
  long prog_budget = -1;     // bytes that can still be programmed before the power goes (-1 = no cut)
  long erase_budget = -1;    // erases that can still start before the power goes during one
  bool dead = false;
  bool torn = true;          // the byte being programmed when the power goes keeps some of its bits
  int erase_mode = 0;        // a cut erase: 0 random bytes erased, 1 nothing changed yet, 2 the first 32 bytes
                             // unchanged and the rest half-erased (the worst case: a header over damaged data)
  uint32_t rng = 12345;
  long programmed = 0, erases = 0, bad = 0;
  long fail_call = -1;       // this program call fails once (a flash error, the power stays on)
  long calls = 0;
  std::vector<uint32_t> prog_addr;   // address of every programmed byte (when record_addr)
  bool record_addr = false;
  explicit FaultFlash(uint32_t n) : m(n, 0xFF) {}
  uint8_t rnd() { rng = rng * 1103515245u + 12345u; return (uint8_t)(rng >> 16); }
  void reboot() { dead = false; prog_budget = erase_budget = -1; }
  uint32_t size() override { return (uint32_t)m.size(); }
  bool read(uint32_t a, uint8_t *p, uint32_t n) override {
    if (dead || a + n > m.size()) return false;
    memcpy(p, &m[a], n);
    return true;
  }
  bool program(uint32_t a, const uint8_t *p, uint32_t n) override {
    if (dead || a + n > m.size()) return false;
    if (calls++ == fail_call) return false;
    for (uint32_t i = 0; i < n; i++) {
      if (prog_budget == 0) {            // the power goes while this byte is programmed: some bits made it
        if (torn) m[a + i] &= (uint8_t)(p[i] | rnd());
        dead = true;
        return false;
      }
      if (prog_budget > 0) prog_budget--;
      if ((m[a + i] & p[i]) != p[i]) bad++;
      m[a + i] &= p[i];
      programmed++;
      if (record_addr) prog_addr.push_back(a + i);
    }
    return true;
  }
  bool eraseSector(uint32_t a) override {
    if (dead || a % SECTOR || a + SECTOR > m.size()) return false;
    if (erase_budget == 0) {             // cut mid-erase: some bytes erased, some bits only
      for (uint32_t i = erase_mode == 2 ? 32 : 0; erase_mode != 1 && i < SECTOR; i++) {
        uint8_t r = rnd();
        m[a + i] = (r & 1) ? 0xFF : (uint8_t)(m[a + i] | rnd());
      }
      dead = true;
      return false;
    }
    if (erase_budget > 0) erase_budget--;
    memset(&m[a], 0xFF, SECTOR);
    erases++;
    return true;
  }
};

// ---------------------------------------------------------------- records
struct Synth { uint32_t seed; };
static V2Row synthRow(void *ctx, uint32_t i) {
  uint32_t s = ((Synth *)ctx)->seed;
  V2Row r;
  r.t_us = i * 521;
  for (int k = 0; k < 3; k++) {
    r.g[k] = (int32_t)((i * 37 + k * 1000 + s * 7) % 50000) - 25000;
    r.a[k] = (int32_t)((i * 11 + k * 300 + s) % 60000) - 30000;
    r.h[k] = (int32_t)((i * 5 + k * 77 + s * 3) % 4000) - 2000;
  }
  return r;
}
static const char *SUMM = "SWING_BEGIN\n# synthetic\nSWING_END\n";
static std::vector<uint8_t> makeRecord(uint32_t rows, uint32_t seed, uint32_t id) {
  RecordInfo in;
  in.swing_id = id;
  Synth s{seed};
  std::vector<uint8_t> v(recordSize(rows, (uint32_t)strlen(SUMM)));
  writeRecord(v.data(), in, SUMM, (uint32_t)strlen(SUMM), synthRow, &s, rows);
  return v;
}

// What the board does with a captured swing: reserve its id at the capture, then (after the
// analysis) write it; a swing that can't be stored is counted lost.
// (the board's own sc::saveSwing, boardcore/swingsave)
static uint32_t saveSwing(SwingStore &st, uint32_t rows, uint32_t seed) {
  st.reserve();
  Synth s{seed};
  uint32_t id = 0;
  bool ok = sc::saveSwing(st, RecordInfo(), SUMM, (uint32_t)strlen(SUMM), synthRow, &s, rows, &id);
  return ok ? id : 0;
}
static bool readBack(SwingStore &st, uint32_t id, uint32_t rows, uint32_t seed) {
  std::vector<uint8_t> want = makeRecord(rows, seed, id);
  int i = st.find(id);
  if (i < 0 || st.entry((uint16_t)i).bytes != want.size()) return false;
  std::vector<uint8_t> got(want.size());
  return st.read(id, 0, got.data(), (uint32_t)got.size()) && got == want;
}

struct Known { uint32_t id, rows, seed; bool acked; };

// A boot as the sketch's flashInit() does it: scan, then count the boot in meta.
static bool boot(SwingStore &st, Flash *f) {
  if (!st.begin(f)) return false;
  st.meta().boots++;
  st.saveMeta();
  return true;
}

// ---------------------------------------------------------------- power cut during a save
// One cut point: restore the flash, save swing `next`, the power goes at the chosen byte or
// erase, reboot twice, then check the invariants. Returns "" or what went wrong.
static std::string cutOnce(FaultFlash &fl, const std::vector<uint8_t> &snap, const std::vector<Known> &known,
                           uint32_t rows, uint32_t seed, long prog_cut, long erase_cut, bool *saved_out,
                           uint32_t dropped0, uint32_t lost0) {
  fl.m = snap;
  fl.reboot();
  SwingStore st;
  if (!boot(st, &fl)) return "begin before the save failed";
  uint32_t want_id = (st.meta().last_id > st.newestId() ? st.meta().last_id : st.newestId()) + 1;
  std::vector<uint8_t> pre = fl.m;
  fl.prog_budget = prog_cut;
  fl.erase_budget = erase_cut;
  uint32_t got = saveSwing(st, rows, seed);
  bool cut = fl.dead;
  bool trace = fl.m != pre;          // false: the power went before a single bit of the swing reached the flash
  fl.reboot();
  SwingStore a;
  if (!boot(a, &fl)) return "begin after the cut failed";
  // earlier swings: whole, or evicted (and then counted if unsent)
  uint32_t missing_unsent = 0;
  for (const Known &k : known) {
    int i = a.find(k.id);
    if (i < 0) { missing_unsent += !k.acked; continue; }
    if (!readBack(a, k.id, k.rows, k.seed)) return "swing " + std::to_string(k.id) + " corrupt";
    if (a.entry((uint16_t)i).acked != k.acked) return "swing " + std::to_string(k.id) + " ack flag changed";
  }
  if (a.meta().dropped < dropped0 + missing_unsent || a.meta().dropped > dropped0 + missing_unsent + 1)
    return "dropped " + std::to_string(a.meta().dropped) + ", expected " + std::to_string(dropped0 + missing_unsent) +
           " (+1 allowed)";
  // the swing being saved: whole or absent, and absent = counted lost exactly once
  bool present = a.find(want_id) >= 0;
  if (present && !readBack(a, want_id, rows, seed)) return "the cut swing came back corrupt";
  if (!cut && (!got || !present)) return "no cut, but not stored";
  if (a.meta().lost != lost0 + (present || !trace ? 0 : 1))
    return std::string("lost ") + std::to_string(a.meta().lost) + " with the swing " + (present ? "present" : "absent");
  for (uint16_t i = 1; i < a.count(); i++)
    if (a.entry(i).id <= a.entry(i - 1).id) return "ids out of order";
  SwingStore b;
  if (!boot(b, &fl) || b.meta().lost != a.meta().lost) return "lost counted again at the next boot";
  uint32_t nid = saveSwing(b, 30, seed + 1000);
  if (nid != want_id + (trace ? 1 : 0)) return "next id " + std::to_string(nid) + ", expected " + std::to_string(want_id + 1) + " (never reused)";
  if (!readBack(b, nid, 30, seed + 1000)) return "the next swing doesn't read back";
  if (fl.bad) return "a write needed a 0 -> 1 bit change";
  *saved_out = present;
  return "";
}

// The byte categories of a clean save, from where each byte went.
static const char *category(uint32_t addr, uint32_t meta0, uint32_t entry_sector, uint32_t bytes) {
  if (addr >= meta0) return (addr % SECTOR) >= 256 ? "journal" : "meta";
  uint32_t e = entry_sector * SECTOR;
  if (addr >= e && addr < e + 16) return "header";
  if (addr == e + 16) return "commit";
  if (addr == e + 18) return "dead mark";
  if (addr >= e + ENTRY_HEADER + bytes - 4 && addr < e + ENTRY_HEADER + bytes) return "CRC";
  if (addr >= e + ENTRY_HEADER && addr < e + ENTRY_HEADER + bytes) return "data";
  return "header zeroing";
}

static void powerCutTests() {
  const uint32_t FLASH = 2u << 20, META0 = FLASH - 2 * SECTOR;
  // A. every byte and every erase of a small swing's save, three swings already stored (one acked)
  {
    FaultFlash fl(FLASH);
    SwingStore st;
    st.begin(&fl);
    std::vector<Known> known;
    for (uint32_t k = 0; k < 3; k++) {
      uint32_t id = saveSwing(st, 20 + k, 100 + k);
      known.push_back({id, 20 + k, 100 + k, false});
    }
    st.ack(known[1].id);
    known[1].acked = true;
    std::vector<uint8_t> snap = fl.m;
    // the clean save, to count its bytes and erases and name them
    const uint32_t ROWS = 24, SEED = 7;
    fl.record_addr = true;
    fl.prog_addr.clear();
    long p0 = fl.programmed, e0 = fl.erases;
    SwingStore c;
    c.begin(&fl);
    long pb = fl.programmed;
    uint32_t sec = c.headSector();
    saveSwing(c, ROWS, SEED);
    long P = fl.programmed - pb, E = fl.erases - e0;
    std::vector<uint32_t> addrs(fl.prog_addr.end() - P, fl.prog_addr.end());
    fl.record_addr = false;
    (void)p0;
    uint32_t bytes = recordSize(ROWS, (uint32_t)strlen(SUMM));
    std::string first_err;
    int n = 0, n_err = 0, n_saved = 0;
    std::vector<std::pair<std::string, int>> cats;
    for (long kk = 0; kk <= 2 * P + 1; kk++) {
      long k = kk % (P + 1);
      fl.torn = kk <= P;             // first with the byte half-programmed, then with it untouched
      bool saved = false;
      std::string err = cutOnce(fl, snap, known, ROWS, SEED, k, -1, &saved, 0, 0);
      fl.torn = true;
      n++;
      n_saved += saved;
      std::string cat = k < P ? category(addrs[k], META0, sec, bytes) : "after the commit";
      auto it = std::find_if(cats.begin(), cats.end(), [&](const std::pair<std::string, int> &x) { return x.first == cat; });
      if (it == cats.end()) cats.push_back({cat, 1}); else it->second++;
      if (!err.empty()) { n_err++; if (first_err.empty()) first_err = "byte " + std::to_string(k) + " (" + cat + "): " + err; }
      if (kk == P) cats.clear();     // the names are counted once
    }
    for (long k = 0; k < E; k++) {
      bool saved = false;
      std::string err = cutOnce(fl, snap, known, ROWS, SEED, -1, k, &saved, 0, 0);
      n++;
      if (!err.empty()) { n_err++; if (first_err.empty()) first_err = "erase " + std::to_string(k) + ": " + err; }
    }
    std::string where;
    for (auto &x : cats) where += (where.empty() ? "" : ", ") + x.first + " " + std::to_string(x.second);
    check(n_err == 0, "power cut at every byte of a small swing's save (" + where + "; each byte half-programmed, then untouched; erases are cut in the tests below), " +
                          std::to_string(n) + " cuts: after the restart the earlier "
                          "swings read back exactly, the cut swing is whole or absent (whole in " + std::to_string(n_saved) +
                          "), absent = lost counted once (not again at the next boot), the next id is never reused" +
                          (first_err.empty() ? "" : "; first problem: " + first_err));
  }
  // B. a full store of unsent swings (every save evicts one): a typical swing, cut at the start,
  // middle and end of each flash operation (every 16th data block) and during every erase
  {
    FaultFlash fl(FLASH);
    SwingStore st;
    st.begin(&fl);
    std::vector<Known> known;
    const uint32_t TYP = 5950;
    for (uint32_t k = 0; k < 20; k++) {
      uint32_t id = saveSwing(st, TYP + (k % 3) * 300, 200 + k);
      known.push_back({id, TYP + (k % 3) * 300, 200 + k, false});
    }
    // add swings until the next save has to overwrite an unsent one
    for (uint32_t k = 0; k < 10; k++) {
      std::vector<uint8_t> before = fl.m;
      SwingStore t;
      t.begin(&fl);
      uint32_t d = t.meta().dropped;
      uint32_t id = saveSwing(t, TYP, 999);
      if (t.meta().dropped > d) { fl.m = before; break; }
      known.push_back({id, TYP, 999, false});
    }
    std::vector<Known> kept;
    {
      SwingStore t;
      t.begin(&fl);
      for (const Known &k : known)
        if (t.find(k.id) >= 0) kept.push_back(k);
    }
    std::vector<uint8_t> snap = fl.m;
    SwingStore c;
    c.begin(&fl);
    uint32_t d0 = c.meta().dropped, l0 = c.meta().lost;
    // the clean save's program calls, as byte ranges
    struct Call { long start, len; };
    std::vector<Call> calls;
    struct Spy : Flash {
      FaultFlash *f; std::vector<Call> *calls;
      uint32_t size() override { return f->size(); }
      bool read(uint32_t a, uint8_t *p, uint32_t n) override { return f->read(a, p, n); }
      bool program(uint32_t a, const uint8_t *p, uint32_t n) override {
        calls->push_back({f->programmed, (long)n});
        return f->program(a, p, n);
      }
      bool eraseSector(uint32_t a) override { return f->eraseSector(a); }
    } spy;
    spy.f = &fl;
    spy.calls = &calls;
    SwingStore cs;
    cs.begin(&spy);
    long pb = fl.programmed, eb = fl.erases;
    calls.clear();
    saveSwing(cs, TYP, 999);
    long E = fl.erases - eb;
    bool evicted = cs.meta().dropped > d0;
    std::vector<long> cuts;
    for (size_t i = 0; i < calls.size(); i++) {
      if (calls[i].len == 256 && i % 16) continue;
      long s = calls[i].start - pb;
      cuts.push_back(s);
      cuts.push_back(s + calls[i].len / 2);
      cuts.push_back(s + calls[i].len - 1);
    }
    std::sort(cuts.begin(), cuts.end());
    cuts.erase(std::unique(cuts.begin(), cuts.end()), cuts.end());
    std::string first_err;
    int n = 0, n_err = 0;
    for (long k : cuts) {
      bool saved = false;
      std::string err = cutOnce(fl, snap, kept, TYP, 999, k, -1, &saved, d0, l0);
      n++;
      if (!err.empty()) { n_err++; if (first_err.empty()) first_err = "byte " + std::to_string(k) + ": " + err; }
    }
    for (long kk = 0; kk < 3 * E; kk++) {
      long k = kk % E;
      fl.erase_mode = (int)(kk / E);
      bool saved = false;
      std::string err = cutOnce(fl, snap, kept, TYP, 999, -1, k, &saved, d0, l0);
      fl.erase_mode = 0;
      n++;
      if (!err.empty()) {
        n_err++;
        if (first_err.empty()) first_err = "erase " + std::to_string(k) + " (mode " + std::to_string(kk / E) + "): " + err;
      }
    }
    check(n_err == 0 && evicted, "flash full of unsent swings (" + std::to_string(kept.size()) + " kept, the save evicts the "
                                 "oldest): power cut at " + std::to_string(n) + " points of a 119 KB swing's save (each "
                                 "flash operation; every erase cut three ways: random, nothing erased yet, header left over half-erased data): kept swings exact, evicted unsent ones counted in dropped "
                                 "(at most one too many, never too few), the cut swing whole or lost-and-counted" +
                                 (first_err.empty() ? "" : "; first problem: " + first_err));
  }
  // C. power cut during an ack, a settings save and the boot's meta save
  {
    FaultFlash fl(FLASH);
    SwingStore st;
    st.begin(&fl);
    uint32_t id = saveSwing(st, 40, 1);
    Settings s0;
    s0.grip_to_face_m = 0.84f;
    encodeSettings(s0, st.meta().settings);
    st.meta().cal[0] = 0x5A;
    st.saveMeta();
    std::vector<uint8_t> snap = fl.m;
    std::string err;
    for (int k = 0; k < 2 && err.empty(); k++) {     // the ack is one byte: cut before it and mid-byte
      fl.m = snap;
      fl.reboot();
      SwingStore a;
      a.begin(&fl);
      fl.prog_budget = k;
      a.ack(id);
      fl.reboot();
      SwingStore b;
      b.begin(&fl);
      if (!readBack(b, id, 40, 1)) err = "swing corrupt after a cut ack";
      else if (!b.ack(id) || !b.entry(0).acked) err = "the ack can't be repeated";
      SwingStore c;
      c.begin(&fl);
      if (!c.entry(0).acked) err = "repeated ack not kept";
    }
    // meta: cut at every byte and the erase of a settings save
    Settings s1 = s0;
    s1.grip_to_face_m = 0.95f;
    int metaCuts = 0;
    for (long k = -1; k < 240 && err.empty(); k++) {
      for (int er = 0; er < 2 && err.empty(); er++) {
        if (k >= 0 && er) continue;
        fl.m = snap;
        fl.reboot();
        SwingStore a;
        a.begin(&fl);
        encodeSettings(s1, a.meta().settings);
        if (k >= 0) fl.prog_budget = k; else fl.erase_budget = 0;
        a.saveMeta();
        fl.reboot();
        SwingStore b;
        b.begin(&fl);
        Settings r;
        metaCuts++;
        if (decodeSettings(b.meta().settings, 64, r) != SET_OK || (r.grip_to_face_m != 0.84f && r.grip_to_face_m != 0.95f))
          err = "settings lost after a cut meta save at byte " + std::to_string(k);
        else if (b.meta().cal[0] != 0x5A) err = "calibration lost after a cut meta save";
        else if (b.meta().last_id < id || b.find(id) < 0) err = "ids or swings lost after a cut meta save";
      }
    }
    check(err.empty(), "power cut during an ack (swing intact, the ack can be repeated) and at " + std::to_string(metaCuts) +
                           " points of a settings save (old or new settings, calibration and ids kept)" +
                           (err.empty() ? "" : ": " + err));
  }
  // E. a long swing whose save evicts several short unsent ones (a meta save per eviction between
  // its reservation and its commit): cut at every 4th data block and every erase
  {
    FaultFlash fl(FLASH);
    SwingStore st;
    st.begin(&fl);
    std::vector<Known> known;
    for (uint32_t k = 0; k < 60; k++) {
      uint32_t id = saveSwing(st, 1500, 500 + k);
      known.push_back({id, 1500, 500 + k, false});
    }
    std::vector<Known> kept;
    for (const Known &k : known)
      if (st.find(k.id) >= 0) kept.push_back(k);
    std::vector<uint8_t> snap = fl.m;
    SwingStore c;
    c.begin(&fl);
    uint32_t d0 = c.meta().dropped, l0 = c.meta().lost;
    long pb = fl.programmed, eb = fl.erases;
    saveSwing(c, 6700, 77);
    long P = fl.programmed - pb, E = fl.erases - eb;
    uint32_t evicted = c.meta().dropped - d0;
    std::string first_err;
    int n = 0, n_err = 0;
    for (long k = 0; k < P; k += 1024) {
      bool saved = false;
      std::string err = cutOnce(fl, snap, kept, 6700, 77, k, -1, &saved, d0, l0);
      n++;
      if (!err.empty()) { n_err++; if (first_err.empty()) first_err = "byte " + std::to_string(k) + ": " + err; }
    }
    for (long k = 0; k < E; k++) {
      bool saved = false;
      std::string err = cutOnce(fl, snap, kept, 6700, 77, -1, k, &saved, d0, l0);
      n++;
      if (!err.empty()) { n_err++; if (first_err.empty()) first_err = "erase " + std::to_string(k) + ": " + err; }
    }
    check(n_err == 0 && evicted >= 2, "a 6700-row swing that overwrites " + std::to_string(evicted) + " short unsent swings "
          "(a meta save for each, between its reservation and its commit): " + std::to_string(n) + " cuts, the cut swing "
          "is whole or counted lost, evictions counted" + (first_err.empty() ? "" : "; first problem: " + first_err));
  }
  // F. odd corners
  {
    std::string err;
    // a cut meta-sector erase that left one weak byte in the other sector's journal: not a lost swing
    FaultFlash fl(FLASH);
    SwingStore st;
    st.begin(&fl);
    st.saveMeta();
    saveSwing(st, 40, 1);
    st.saveMeta();                                     // the current copy is now in the other sector
    SwingStore a;
    a.begin(&fl);
    uint32_t cur = (fl.m[META0 + 4] > fl.m[META0 + SECTOR + 4]) ? META0 : META0 + SECTOR;
    uint32_t other = cur == META0 ? META0 + SECTOR : META0;
    memset(&fl.m[other], 0xFF, SECTOR);
    fl.m[other + 2000] = 0xFE;
    SwingStore b;
    b.begin(&fl);
    if (b.meta().lost != a.meta().lost || b.lostAtBoot()) err = "a weak bit left by a cut erase counted as a lost swing";
    // begin() again at runtime ('f'): nothing counted twice
    SwingStore c2;
    c2.begin(&fl);
    if (c2.meta().lost != b.meta().lost) err = "begin() again counted a loss again";
    // the journal fills up (240 swings without another meta save): it moves on, a cut swing is still counted
    {
      FaultFlash f2(FLASH);
      SwingStore j;
      j.begin(&f2);
      uint32_t last = 0;
      for (int k = 0; k < 250; k++) { last = saveSwing(j, 2, k); j.ack(last); }
      uint32_t l0 = j.meta().lost;
      f2.prog_budget = 2000;
      saveSwing(j, 1500, 9);
      f2.reboot();
      SwingStore r;
      r.begin(&f2);
      if (last != 250 || r.meta().lost != l0 + 1 || r.newestId() != 250) err = "a cut swing after the journal filled up wasn't counted";
    }
    // the commit byte fails (a flash error, the power stays on): not counted lost, back after a restart
    {
      FaultFlash f3(FLASH);
      SwingStore j;
      j.begin(&f3);
      long c0 = f3.calls;
      saveSwing(j, 40, 3);                     // count the program calls of a save
      long per = f3.calls - c0;
      f3.fail_call = f3.calls + per - 1;        // the last call of the next save: its commit byte
      uint32_t id = saveSwing(j, 40, 4);
      SwingStore r;
      r.begin(&f3);
      if (id || j.meta().lost != 0 || r.find(2) < 0 || !readBack(r, 2, 40, 4) || r.meta().lost != 0)
        err = "a failed commit byte: the complete swing should come back at the restart, not be counted lost";
    }
    // a cut during erase-all: no swing comes back damaged
    {
      FaultFlash f4(FLASH);
      SwingStore j;
      j.begin(&f4);
      for (int k = 0; k < 5; k++) saveSwing(j, 1500, 20 + k);
      std::vector<uint8_t> snap = f4.m;
      for (int ec = 0; ec < 6 && err.empty(); ec++)
        for (int mode = 0; mode < 3 && err.empty(); mode++) {
          f4.m = snap;
          f4.reboot();
          SwingStore e;
          e.begin(&f4);
          f4.erase_budget = ec;
          f4.erase_mode = mode;
          e.eraseAll();
          f4.erase_mode = 0;
          f4.reboot();
          SwingStore r;
          r.begin(&f4);
          for (uint16_t i = 0; i < r.count(); i++)
            if (!readBack(r, r.entry(i).id, 1500, 20 + r.entry(i).id - 1)) err = "a damaged swing came back after a cut erase-all";
          if (r.meta().lost) err = "a cut erase-all counted a lost swing";
        }
    }
    check(err.empty(), "a weak bit from a cut meta erase isn't a lost swing; begin() again counts nothing twice; the journal "
                       "fills up and moves on; a failed commit byte isn't a loss (the swing is back after a restart); a cut "
                       "erase-all leaves no damaged swing" + (err.empty() ? "" : ": " + err));
  }
  // D. a meta copy written by sketch 0.5.x (version 1, 204 bytes) still loads: settings, calibration, ids
  {
    FaultFlash fl(FLASH);
    uint8_t buf[12 + META_LEN_V1 + 4];
    memset(buf, 0, sizeof buf);
    uint32_t v[3] = {41, 2, 17};                  // last_id, dropped, boots
    buf[0] = 'G'; buf[1] = 'P'; buf[2] = 'S'; buf[3] = 'M';
    buf[4] = 9;                                   // seq
    buf[8] = (uint8_t)META_LEN_V1;
    buf[10] = 1;
    memcpy(buf + 12, v, 12);
    Settings s;
    s.grip_to_face_m = 0.87f;
    encodeSettings(s, buf + 24);
    buf[12 + 12 + 64] = 0xC4;                     // first calibration byte
    uint32_t crc = crc32(buf, 12 + META_LEN_V1);
    memcpy(buf + 12 + META_LEN_V1, &crc, 4);
    memcpy(&fl.m[META0], buf, sizeof buf);
    // an aborted 0.5.x swing: header written, data cut, never committed
    std::vector<uint8_t> rec = makeRecord(30, 8, 40);
    uint8_t h[16] = {'G', 'P', 'S', 'L'};
    uint32_t id40 = 40, nb = (uint32_t)rec.size();
    memcpy(h + 4, &id40, 4);
    memcpy(h + 8, &nb, 4);
    uint32_t hc = crc32(h, 12);
    memcpy(h + 12, &hc, 4);
    memcpy(&fl.m[0], h, 16);
    memcpy(&fl.m[32], rec.data(), rec.size() / 2);
    SwingStore a;
    a.begin(&fl);
    Settings r;
    bool ok = a.meta().last_id == 41 && a.meta().dropped == 2 && a.meta().boots == 17 && a.meta().cal[0] == 0xC4 &&
              decodeSettings(a.meta().settings, 64, r) == SET_OK && r.grip_to_face_m == 0.87f && a.meta().lost == 0;
    uint32_t id = saveSwing(a, 30, 5);
    a.meta().boots++;
    a.saveMeta();
    SwingStore b;
    b.begin(&fl);
    ok &= id == 42 && b.meta().boots == 18 && b.meta().cal[0] == 0xC4 && b.find(42) >= 0 && b.meta().lost == 0;
    // what 0.5.x would read if it were flashed back: the newest copy is 204 bytes with a good CRC
    uint32_t cur = (fl.m[META0 + 4] > fl.m[META0 + SECTOR + 4]) ? META0 : META0 + SECTOR;
    uint16_t len = (uint16_t)(fl.m[cur + 8] | (fl.m[cur + 9] << 8));
    uint32_t c2;
    memcpy(&c2, &fl.m[cur + 12 + len], 4);
    ok &= len == META_LEN_V1 && c2 == crc32(&fl.m[cur], 12 + len);
    check(ok, "a meta copy from sketch 0.5.x (version 1, 204 bytes) loads (an aborted 0.5.x swing "
              "on flash is ignored, not counted lost): settings, calibration, ids and counts kept; the copy it saves can "
              "still be read by 0.5.x (204 bytes, the new counts in a separate block)");
  }
}

// ---------------------------------------------------------------- flash full with unsent swings
struct NullHost : LinkHost {
  uint32_t ms = 0;
  std::vector<std::vector<uint8_t>> sent[4];
  int budget = -1;
  bool notify(LinkChannel ch, const uint8_t *p, uint16_t n) override {
    if (budget == 0) return false;
    if (budget > 0) budget--;
    sent[ch].push_back(std::vector<uint8_t>(p, p + n));
    return true;
  }
  uint32_t millis() override { return ms; }
  DeviceState state() override { return DEV_IDLE; }
};

static void flashFullTests() {
  const uint32_t FLASH = 2u << 20, TYP = 5950;
  FaultFlash fl(FLASH);
  SwingStore st;
  st.begin(&fl);
  NullHost host;
  Link link;
  link.begin(&st, &host);
  // 1. the "next swing overwrites an unsent one" flag is set exactly before the swing that does
  int mism = 0, evictions = 0;
  for (uint32_t k = 0; k < 24; k++) {
    uint8_t s[STATUS_BYTES];
    link.status(s);
    bool warned = (s[3] & ST_STORE_FULL) != 0;
    uint32_t d0 = st.meta().dropped;
    saveSwing(st, TYP, 300 + k);
    bool dropped = st.meta().dropped > d0;
    evictions += dropped;
    mism += warned != dropped;
  }
  check(mism == 0 && evictions > 0 && st.meta().dropped == (uint32_t)evictions,
        "24 unsent swings into the 2 MB store: the oldest unsent ones are overwritten and counted (" +
            std::to_string(evictions) + "), and Status warned 'next swing overwrites an unsent one' before each of "
            "them and never otherwise (" + std::to_string(mism) + " mismatches)");
  // 2. the Mac is fetching the oldest swing when a new swing overwrites it
  uint32_t old = st.entry(0).id, bytes = st.entry(0).bytes;
  std::vector<uint8_t> want(bytes);
  st.read(old, 0, want.data(), bytes);
  link.connected();
  host.budget = -1;
  link.pump();
  for (auto &v : host.sent) v.clear();
  uint8_t get[9] = {0x02};
  memcpy(get + 1, &old, 4);
  uint16_t pay = 234, from = 0;
  memcpy(get + 5, &pay, 2);
  memcpy(get + 7, &from, 2);
  link.controlWrite(get, 9);
  host.budget = 40;                          // 40 chunks get out, then the queue is full
  link.pump();
  saveSwing(st, TYP, 400);                    // overwrites the swing being sent
  bool gone = st.find(old) < 0;
  host.budget = -1;
  link.pump();
  bool chunksOk = true;
  uint16_t total = chunkCount(bytes, pay), got = 0;
  for (auto &c : host.sent[CH_DATA]) {
    uint32_t cid;
    uint16_t seq;
    memcpy(&cid, &c[2], 4);
    memcpy(&seq, &c[6], 2);
    got++;
    uint32_t off = (uint32_t)seq * pay;
    chunksOk &= cid == old && off + (c.size() - CHUNK_HEADER) <= bytes &&
                memcmp(&c[CHUNK_HEADER], &want[off], c.size() - CHUNK_HEADER) == 0;
  }
  bool done = false;
  for (auto &r : host.sent[CH_CONTROL])
    if (r[0] == 0x82 && r.size() >= 9) { uint16_t sent; memcpy(&sent, &r[7], 2); done = sent == got && sent < total; }
  for (auto &v : host.sent) v.clear();
  uint8_t rs[10] = {0x03};
  memcpy(rs + 1, &old, 4);
  memcpy(rs + 5, &pay, 2);
  rs[7] = 1;
  rs[8] = 50; rs[9] = 0;
  link.controlWrite(rs, 10);
  link.pump();
  bool unknown = !host.sent[CH_CONTROL].empty() && host.sent[CH_CONTROL][0][0] == 0xFF && host.sent[CH_CONTROL][0][2] == 3;
  check(gone && chunksOk && done && unknown && host.sent[CH_DATA].empty(),
        "the swing being sent is overwritten by a new one mid-transfer: every chunk that went out is the old swing's "
        "own bytes (" + std::to_string(got) + " of " + std::to_string(total) + "), the transfer ends with 'sent " +
        std::to_string(got) + "', and a RESEND gets 'unknown swing' (no data from the new swing)");
}

// ---------------------------------------------------------------- the board's own code paths (boardcore)
static void boardcoreTests(int argc, char **argv) {
  check(argc >= 3, "fault_test got the simulated ball and air swings (run_tests.py section 13 writes them)");
  // 1. SensorFeed (the sketch's FIFO draining since 2026-11-30) on the fake sensor = the direct path
  for (int a = 1; a < argc; a++) {
    std::vector<V2Row> src;
    if (!fs::loadSim(argv[a], src)) { check(false, std::string("read ") + argv[a]); continue; }
    fs::Run b = fs::run(src, [](FakeLsm &) {});
    fs::Run d = fs::runDirect(src);
    char m[400];
    snprintf(m, sizeof m, "%s: the board's sensor code (SensorFeed) on a fake sensor, no faults: swing captured, every "
             "captured row is the sensor's row at its time (worst %.1f us, %u wrong, %u backwards), the same analysis as "
             "the direct path (impact %.3f vs %.3f ms on the true clock, 1 ms ratio %.4f vs %.4f, ball %d vs %d)",
             argv[a], b.worst_time_err_us, b.row_mismatch, b.time_backwards, b.impact_true_us / 1000, d.impact_true_us / 1000,
             (double)b.R.ph.ratio_rev, (double)d.R.ph.ratio_rev, b.R.ball, d.R.ball);
    bool ball_sim = strstr(argv[a], "ball") != nullptr;
    check((!ball_sim || (b.R.ball && b.impact_true_us >= 0)) && b.swing && d.swing && b.R.ok && b.row_mismatch == 0 && b.time_backwards == 0 && b.worst_time_err_us < 15 &&
              std::fabs(b.impact_true_us - d.impact_true_us) < 15 && std::fabs(b.R.ph.ratio_rev - d.R.ph.ratio_rev) < 1e-3 &&
              b.R.ball == d.R.ball && b.fifo_overruns == 0 && b.resets == 0,
          m);
  }
  // 2. the sensor's restart, silence report and cancel lines, through the board's own code
  if (argc >= 2) {
    std::vector<V2Row> src;
    fs::loadSim(argv[1], src);
    // a 3 ms power dip during the still check: restarted, the still check starts again, the swing is clean
    fs::Run a = fs::run(src, [](FakeLsm &s) { s.resets.push_back({1800000, 3, false}); });
    bool okA = a.swing && a.resets == 1 && a.row_mismatch == 0 && a.time_backwards == 0 && a.worst_time_err_us < 450 &&
               a.usb.find("# sensor restarted: it reset (CTRL1 0x0, WHO_AM_I 0x") != std::string::npos &&
               a.usb.find(" ms without data; restarts this arming: 1\r\n") != std::string::npos &&
               a.usb.find("# ARMED - swing when ready.") != std::string::npos;
    // the sensor gone for 3 s while armed: 'Timed out - no data', then what it looks like
    fs::Run b = fs::run(src, [](FakeLsm &s) { s.resets.push_back({2600000, 3000, false}); });
    bool okB = b.stopped && !b.swing &&
               b.usb.find("# Timed out - no data from the sensor (check wiring).") != std::string::npos &&
               b.usb.find("# sensor after the silence: WHO_AM_I 0x0, CTRL1 0x0 (0xA = still set up), FIFO level 0 status2 0x0\r\n") != std::string::npos &&
               b.usb.find("# fifo reads: rows ") != std::string::npos;
    // a cancel while armed: v1's health counters
    fs::Run c = fs::run(src, [](FakeLsm &) {}, {}, 1000, 2500000);
    bool okC = c.stopped && c.usb.find("# Cancelled.\n# bus_read_failures: 0\r\n# timing_overruns: 0\r\n") != std::string::npos;
    check(okA && okB && okC, "the board's sensor code: a 3 ms power dip during the still check is restarted ('# sensor "
          "restarted: ...', resets 1, still check again, clean swing, timeline across the restart within " +
          std::to_string((int)a.worst_time_err_us) + " us); the sensor gone for 3 s while armed ends the "
          "arming with the silence report; a cancel prints v1's health counters (lines end in \\r\\n as Serial.println "
          "did)" + std::string(okA ? "" : "; dip: swing " + std::to_string(a.swing) + " resets " + std::to_string(a.resets) + " wrong rows " + std::to_string(a.row_mismatch) + " backwards " + std::to_string(a.time_backwards) + " max dt " + std::to_string(a.max_dt_us) + " worst time error " + std::to_string((int)a.worst_time_err_us) + " us") + (okB ? "" : "; gone: " + b.usb.substr(b.usb.size() > 400 ? b.usb.size() - 400 : 0)) +
          (okC ? "" : "; cancel: " + c.usb));
  }
  // 3. arming a board that has been idle: the sensor is powered down until the swing loop starts it, and that isn't
  // a reset (0.9.2 logged one false 'sensor restarted' at every arming, so v2_sensor_resets was 1 too high)
  {
    std::vector<V2Row> src;
    fs::loadSim(argv[1], src);
    FakeLsm s;
    s.src = src;
    s.tick_ps = lsm::tickPsFromFreqFine(5);
    lsm::Driver imu(s);
    static std::vector<PackedRow> ring((size_t)(3.5 * 1934));
    LoopConfig cfg;
    cfg.cap.odr_hz = fs::ODR_BOARD;
    fs::StrOut usb;
    SwingLoop L;
    L.begin(ring.data(), (uint32_t)ring.size(), cfg, &usb);
    SensorFeed F;
    static uint8_t fbuf[SensorFeed::BUF_BYTES];
    F.begin(&imu, &L, &s, &usb, fbuf);
    F.setTick(lsm::tickPsFromFreqFine(5));
    uint32_t resets = 0, starts = 0;
    for (int arming = 0; arming < 3; arming++) {
      for (int i = 0; i < 200; i++) { s.advanceUs(1000); F.poll(false); }    // idle
      L.press(s.millis());
      for (int i = 0; i < 100; i++) { s.advanceUs(1000); starts += F.poll(false) == EV_START_SENSOR; }
      resets += L.resets();
      L.press(s.millis());                                                   // cancel
      for (int i = 0; i < 5; i++) { s.advanceUs(1000); F.poll(false); }
    }
    check(starts == 3 && resets == 0 && usb.s.find("sensor restarted") == std::string::npos,
          "arming an idle board three times: the sensor is started once each time and no false 'sensor restarted' is "
          "logged (starts " + std::to_string(starts) + ", resets " + std::to_string(resets) + ")");
  }
  // 4. the Bluetooth mailbox: a request written just before a disconnect isn't answered on the next connection
  {
    FaultFlash fl(2u << 20);
    SwingStore st;
    st.begin(&fl);
    NullHost host;
    Link link;
    link.begin(&st, &host);
    Mailbox box;
    box.connected(247);
    box.service(link);
    link.pump();
    for (auto &v : host.sent) v.clear();
    uint8_t list[1] = {0x01};
    box.put(list, 1);                  // the Mac asks for the list...
    box.disconnected();                // ...and the connection drops before loop() comes round
    box.connected(247);                // a new connection (maybe another program)
    box.service(link);
    link.pump();
    bool stale = false;
    for (auto &r : host.sent[CH_CONTROL]) stale |= r[0] == 0x81;
    for (auto &v : host.sent) v.clear();
    box.put(list, 1);
    bool second = !box.put(list, 1);   // one at a time
    box.service(link);
    link.pump();
    bool fresh = false;
    for (auto &r : host.sent[CH_CONTROL]) fresh |= r[0] == 0x81;
    check(!stale && fresh && second && box.dropped() == 1,
          "Bluetooth mailbox: a request written just before a disconnect is dropped, not answered on the next connection; "
          "a request on the new connection is answered; a second one while one waits is refused");
  }
  // 4. the MTU: kept by the radio task (connect, each Control write), back to 23 on a disconnect; a LIST
  // keeps the page size it started with even if the MTU changes while its parts go out
  {
    Mailbox box;
    box.connected(23);
    bool m1 = box.mtu() == 23;
    box.setMtu(185);
    bool m2 = box.mtu() == 185;
    box.disconnected();
    bool m3 = box.mtu() == 23;
    FaultFlash fl(2u << 20);
    SwingStore st;
    st.begin(&fl);
    for (int k = 0; k < 12; k++) saveSwing(st, 30, k);
    struct MtuHost : NullHost {
      uint16_t mn = 20;
      uint16_t maxNotify() override { return mn; }
    } host;
    host.budget = -1;
    Link link;
    link.begin(&st, &host);
    link.connected();
    link.pump();
    for (auto &v : host.sent) v.clear();
    host.mn = 29;                        // 2 entries per part
    uint8_t list[1] = {0x01};
    link.controlWrite(list, 1);
    host.budget = 2;                     // two parts get out...
    link.pump();
    host.mn = 244;                       // ...then the MTU exchange finishes
    host.budget = -1;
    link.pump();
    std::vector<uint32_t> ids;
    for (auto &r : host.sent[CH_CONTROL])
      if (r[0] == 0x81)
        for (uint8_t j = 0; j < r[3]; j++) { uint32_t id; memcpy(&id, &r[4 + 9 * j], 4); ids.push_back(id); }
    bool listOk = ids.size() == 12;
    for (size_t i = 0; listOk && i < ids.size(); i++) listOk = ids[i] == st.entry((uint16_t)i).id;
    // Status on a 23-byte MTU: 20 bytes in one piece, then all 32 once the MTU is bigger
    host.mn = 20;
    for (auto &v : host.sent) v.clear();
    link.statusChanged();
    link.pump();
    bool st20 = host.sent[CH_STATUS].size() == 1 && host.sent[CH_STATUS][0].size() == 20;
    host.mn = 244;
    link.statusChanged();
    link.pump();
    bool st32 = host.sent[CH_STATUS].size() == 2 && host.sent[CH_STATUS][1].size() == STATUS_BYTES;
    listOk &= st20 && st32;
    check(m1 && m2 && m3 && listOk, "Bluetooth MTU: kept from the radio task (23 at the connect, the exchanged value "
          "after, 23 again after a disconnect); a LIST whose MTU grows while its parts go out sends every swing once; Status is 20 bytes in one piece on a "
          "23-byte MTU, all 32 after (" +
          std::to_string(ids.size()) + " of 12)");
  }
}

// ---------------------------------------------------------------- sensor faults (step 6)
// Event windows around which a gap makes a measurement uncertain (must match v2swing's rule).
static bool overlaps(double g0, double g1, double c, double before, double after) { return g0 <= c + after && g1 >= c - before; }

static void sensorFaultTests(int argc, char **argv) {
  for (int a = 1; a < argc; a++) {
    std::vector<V2Row> src;
    if (!fs::loadSim(argv[a], src)) continue;
    std::string name = strstr(argv[a], "ball") ? "ball swing" : "air swing";
    fs::Run c = fs::run(src, [](FakeLsm &) {});
    double ta = c.takeaway_true_us, tt = c.top_true_us, ti = c.impact_true_us;
    struct P { const char *n; double t; } ph[] = {{"address (armed)", ta - 300e3}, {"backswing", (ta + tt) / 2}, {"top", tt - 20e3},
        {"downswing", (tt + ti) / 2 - 40e3}, {"impact", ti - 10e3}, {"after impact", ti + 60e3}};
    std::string bad;
    int n = 0;
    auto judge = [&](const fs::Run &r, const std::string &what, uint32_t want_resets) {
      n++;
      std::string w;
      if (!r.swing) w = "no swing";
      else if (r.resets != want_resets) w = "resets " + std::to_string(r.resets);
      else if (r.time_backwards) w = "time went backwards";
      else if (r.row_mismatch) w = std::to_string(r.row_mismatch) + " rows with the wrong time or values";
      else if (r.worst_time_err_us > 450) w = "timeline off by " + std::to_string((int)r.worst_time_err_us) + " us";
      else {
        // each gap: where it is; events near a gap must be flagged, the others must match the clean run
        bool impact_gap = false, tempo_gap = false;
        for (uint8_t g = 0; g < r.R.gap_n; g++) {
          double g0 = r.t0_us + r.R.gaps[g].at_ms * 1000, g1 = g0 + r.R.gaps[g].len_ms * 1000;
          impact_gap |= overlaps(g0, g1, ti, 15e3, 5e3);
          tempo_gap |= overlaps(g0, g1, tt, 40e3, 40e3) || overlaps(g0, g1, ta, 40e3, 40e3) || overlaps(g0, g1, ti, 15e3, 5e3);
        }
        if (r.R.gap_n == 0) w = "no gap reported";
        else if (impact_gap != r.R.impact_uncertain) w = std::string("impact_uncertain ") + (r.R.impact_uncertain ? "set" : "not set");
        else if (tempo_gap != r.R.tempo_uncertain) w = std::string("tempo_uncertain ") + (r.R.tempo_uncertain ? "set" : "not set");
        else if (!impact_gap && (r.R.ball != c.R.ball || std::fabs(r.impact_true_us - ti) > 1000))
          w = "impact moved " + std::to_string((r.impact_true_us - ti) / 1000) + " ms without a gap at it";
        else if (impact_gap && c.R.ball && !r.R.ball && !r.R.ball_unknown) w = "a ball strike lost in the gap reported as an air swing";
        else if (!tempo_gap && std::fabs(r.R.ph.ratio_rev - c.R.ph.ratio_rev) > 0.03 * c.R.ph.ratio_rev)
          w = "tempo " + std::to_string(r.R.ph.ratio_rev) + " vs " + std::to_string(c.R.ph.ratio_rev) + " without a gap at an event";
      }
      if (!w.empty() && bad.size() < 600) bad += "; " + what + ": " + w;
    };
    for (uint32_t down : {10u, 45u})
      for (auto &p : ph) {
        fs::Run r = fs::run(src, [&](FakeLsm &s) { s.resets.push_back({(uint64_t)p.t, down, false}); });
        judge(r, std::string(p.n) + " " + std::to_string(down) + " ms", 1);
      }
    fs::Run two = fs::run(src, [&](FakeLsm &s) {
      s.resets.push_back({(uint64_t)((ta + tt) / 2), 10, false});
      s.resets.push_back({(uint64_t)((tt + ti) / 2 - 40e3), 10, false});
    });
    judge(two, "two resets (backswing + downswing)", 2);
    check(bad.empty(), name + ": a sensor reset (power dip 10 / 45 ms, restarted by the board) at address, backswing, top, "
          "downswing, impact and after impact, and two in one swing (" + std::to_string(n) + " runs): swing captured and "
          "stored, every row at its true time (timeline across each gap within 0.45 ms), the gap reported; tempo / impact "
          "near a gap flagged uncertain (a lost ball strike = 'unknown', not 'air'), the rest as without the reset" + bad);
    // FIFO overrun: loop() blocked 40 ms while armed and 60 ms in the downswing
    std::string ob;
    for (auto st : {std::pair<double, uint32_t>{ta - 500e3, 40}, {(tt + ti) / 2, 60}}) {
      fs::Run r = fs::run(src, [](FakeLsm &) {}, {{(uint64_t)st.first, st.second, false}});
      if (!r.swing || r.time_backwards || r.row_mismatch || r.fifo_overruns == 0 || r.R.gap_n == 0)
        ob += "; stall " + std::to_string(st.second) + " ms: swing " + std::to_string(r.swing) + ", backwards " +
              std::to_string(r.time_backwards) + ", wrong rows " + std::to_string(r.row_mismatch) + ", overruns " +
              std::to_string(r.fifo_overruns) + ", gaps " + std::to_string(r.R.gap_n);
    }
    check(ob.empty(), name + ": FIFO overrun (loop() blocked 40 ms while armed, 60 ms in the downswing): counted, no row "
          "at a guessed time, the lost stretch reported as a gap" + ob);
    // one bad SPI read
    std::string gb;
    const char *pat[] = {"0xFF", "0x00", "random"};
    for (int kind : {FakeLsm::G_DATA, FakeLsm::G_LEVEL})
      for (int pt = 0; pt < 3; pt++) {
        fs::Run r = fs::run(src, [&](FakeLsm &s) {
          s.garbage.push_back({(FakeLsm::Kind)kind, kind == FakeLsm::G_DATA ? 40000u : 3000u, pt, false});
        });
        bool ok = r.swing && !r.time_backwards && r.row_mismatch <= 1 && r.max_dt_us < 2000 &&
                  std::fabs(r.impact_true_us - ti) < 1000 && r.R.ball == c.R.ball &&
                  std::fabs(r.R.ph.ratio_rev - c.R.ph.ratio_rev) < 0.03 * c.R.ph.ratio_rev;
        if (!ok)
          gb += std::string("; ") + (kind == FakeLsm::G_DATA ? "FIFO word " : "FIFO level ") + pat[pt] + ": swing " +
                std::to_string(r.swing) + ", backwards " + std::to_string(r.time_backwards) + ", wrong rows " +
                std::to_string(r.row_mismatch) + ", largest step " + std::to_string(r.max_dt_us) + " us, impact " +
                std::to_string((r.impact_true_us - ti) / 1000) + " ms";
      }
    // a junk counter read right after a restart (the anchor), and one bit flipped in a FIFO timestamp
    for (int which = 0; which < 6; which++) {
      fs::Run r = fs::run(src, [&](FakeLsm &s) {
        if (which == 0) {
          s.resets.push_back({(uint64_t)((ta + tt) / 2), 10, false});
          s.garbage.push_back({FakeLsm::G_TS, 0, 2, false});
        } else if (which < 4 || which == 5) {
          s.garbage.push_back({FakeLsm::G_DATA, 40000u, which == 1 ? 3 : which == 2 ? 4 : which == 3 ? 5 : 6, false});
        } else {
          for (uint32_t k = 0; k < 60; k++) s.garbage.push_back({FakeLsm::G_DATA, 40000u + k, 1, false});   // ~8 ms of 0x00
        }
      });
      if (which == 0) {   // every counter read is junk once: find the one after the restart
        r = fs::run(src, [&](FakeLsm &s) {
          s.resets.push_back({(uint64_t)((ta + tt) / 2), 10, false});
          for (uint32_t k = 1; k < 4000; k++) s.garbage.push_back({FakeLsm::G_TS, k, 2, false});
        });
      }
      const char *nm[] = {"every sensor counter read junk (incl. the anchor after a restart)", "a timestamp bit flipped (+44 ms)",
                          "a timestamp's top bit flipped", "a timestamp bit flipped (+2.8 ms)", "60 FIFO words read as 0x00 (~8 ms)",
                          "a timestamp bit flipped (16 counts)"};
      // the small flip must not invent a gap; the 0x00 burst loses its own ~15 rows and no more
      uint32_t lost = c.cap_rows > r.cap_rows ? c.cap_rows - r.cap_rows : 0;
      bool ok = r.swing && !r.time_backwards && r.row_mismatch <= 1 &&
                (which == 0 ? r.cap_rows > c.cap_rows - 300 : which == 4 ? lost <= 17 : lost <= 2) &&
                ((which != 3 && which != 5) || r.R.gap_n == 0) &&
                std::fabs(r.R.ph.ratio_rev - c.R.ph.ratio_rev) < 0.03 * c.R.ph.ratio_rev;
      if (!ok)
        gb += std::string("; ") + nm[which] + ": swing " + std::to_string(r.swing) + ", backwards " +
              std::to_string(r.time_backwards) + ", wrong rows " + std::to_string(r.row_mismatch) + ", rows " +
              std::to_string(r.cap_rows) + " vs " + std::to_string(c.cap_rows) + ", gaps " + std::to_string(r.R.gap_n);
    }
    // loop() blocked 1.5 s while armed (a step over 1 s): the stream must carry on, not lock out
    {
      fs::Run r = fs::run(src, [](FakeLsm &) {}, {{(uint64_t)(ta - 2000e3), 1500, false}});
      if (!r.swing || r.time_backwards || r.row_mismatch)
        gb += "; loop blocked 1.5 s while armed: swing " + std::to_string(r.swing) + ", wrong rows " + std::to_string(r.row_mismatch);
    }
    check(gb.empty(), name + ": one SPI read returning junk (0xFF, 0x00, random) as a FIFO word mid-swing or as the FIFO "
          "level, junk from the sensor's counter (also the anchor read after a restart), one timestamp bit flipped "
          "(16 counts and 2.8 ms: at most 2 rows lost, no gap invented; +44 ms; top bit), 60 words read as 0x00 (only their own rows lost), loop() blocked 1.5 s while armed: no time step backwards or jump, at most the one row it "
          "hit is wrong, nearly all rows kept, same tempo and impact; the stream never locks out" + gb);
  }
}

// The capture ring's long-gap table on its own (finding: the gap at the new oldest row while overwriting)
static void captureGapTests() {
  std::vector<PackedRow> buf(1000);
  CaptureConfig cfg;
  cfg.odr_hz = 1000;
  real bias[3] = {0, 0, 0};
  std::string err;
  // rows 1 ms apart with long gaps (100 + k ms) every 70 rows (14 in the 1000-row ring at once, under its
  // 16); the ring wraps several times
  auto truth = [](uint32_t i) {
    uint64_t t = (uint64_t)i * 1000;
    for (uint32_t k = 1; k <= i / 70; k++) t += 100000 + k * 1000;
    return (uint32_t)t;
  };
  SwingCapture cap;
  cap.begin(buf.data(), (uint32_t)buf.size(), cfg, bias);
  uint32_t n = 3000;
  for (uint32_t i = 0; i < n; i++) {
    V2Row r = {};
    r.t_us = truth(i);
    cap.push(r);
  }
  cap.forceFinish();
  // the kept rows are the last ones pushed; times exact in order and in random access
  uint32_t first = n - cap.size();
  for (uint32_t i = 0; i < cap.size() && err.empty(); i++)
    if (cap.row(i).t_us != truth(first + i)) err = "row " + std::to_string(i) + " in order";
  for (uint32_t i = cap.size(); i-- > 0 && err.empty();)
    if (cap.row(i).t_us != truth(first + i)) err = "row " + std::to_string(i) + " backwards";
  for (uint32_t k = 0; k < 200 && err.empty(); k++) {
    uint32_t i = (k * 7919u) % cap.size();
    if (cap.row(i).t_us != truth(first + i)) err = "row " + std::to_string(i) + " at random";
  }
  // a long gap exactly at the row that becomes the oldest when the ring is full
  SwingCapture c2;
  std::vector<PackedRow> b2(100);
  c2.begin(b2.data(), 100, cfg, bias);
  uint32_t t = 0;
  std::vector<uint32_t> tt;
  for (uint32_t i = 0; i < 300; i++) {
    t += (i % 99 == 1) ? 150000 : 1000;
    V2Row r = {};
    r.t_us = t;
    tt.push_back(t);
    c2.push(r);
  }
  c2.forceFinish();
  for (uint32_t i = 0; i < c2.size() && err.empty(); i++)
    if (c2.row(i).t_us != tt[300 - c2.size() + i]) err = "gap at the new oldest row: row " + std::to_string(i);
  bool lost_ok = cap.gapsLost() == 0;
  // more long gaps in the ring than its table holds: the extra ones count 65.535 ms, and are counted
  SwingCapture c3;
  c3.begin(buf.data(), (uint32_t)buf.size(), cfg, bias);
  for (uint32_t i = 0; i < 1000; i++) {
    V2Row r = {};
    r.t_us = i * 1000 + (i / 50) * 100000;
    c3.push(r);
  }
  lost_ok &= c3.gapsLost() == 3;
  check(err.empty() && lost_ok, "capture ring: steps over 65.5 ms keep their true length through wrap-arounds (42 long "
                                "gaps, 14 in the ring at once; 19 at once: the 3 the table can't hold counted), a long gap at the row that becomes the oldest, rows "
                                "read in order, backwards and at random" + (err.empty() ? "" : ": " + err));
}

// A swing with a sensor restart at impact, stored as the board stores it (record format 2), for the
// Python and Dart readers: build/ble_fault_gap.bin.rec + build/fault_gap_times.txt (the capture's times).
static V2Row vecRow(void *ctx, uint32_t i) { return (*static_cast<std::vector<V2Row> *>(ctx))[i]; }
static void gapRecord(int argc, char **argv) {
  if (argc < 2) return;
  std::vector<V2Row> src;
  fs::loadSim(argv[1], src);
  fs::Run c = fs::run(src, [](FakeLsm &) {});
  fs::Run r = fs::run(src, [&](FakeLsm &s) { s.resets.push_back({(uint64_t)(c.impact_true_us - 10e3), 45, false}); });
  if (!r.swing) { check(false, "gap record: no swing"); return; }
  fs::StrOut rep;
  ReportInfo info;
  info.sensor_resets = r.resets;
  V2Scales sc_;
  sc_.odr_hz = r.odr_hz;
  writeSwingReport(rep, r.R, sc_, info);
  RecordInfo ri;
  ri.swing_id = 7;
  ri.odr_hz = r.odr_hz;
  ri.flags = (uint16_t)((r.R.ball ? 1 : 0) | (r.R.tempo_uncertain || r.R.impact_uncertain ? 8 : 0));
  uint16_t ng = recordGaps(vecRow, &r.rows, (uint32_t)r.rows.size());
  std::vector<uint8_t> rec(recordSize((uint32_t)r.rows.size(), (uint32_t)rep.s.size(), ng));
  uint32_t nb = writeRecord(rec.data(), ri, rep.s.c_str(), (uint32_t)rep.s.size(), vecRow, &r.rows, (uint32_t)r.rows.size());
  std::string dir = argv[0];
  dir = dir.substr(0, dir.rfind('/') + 1);
  FILE *f = fopen((dir + "ble_fault_gap.bin.rec").c_str(), "wb");
  if (f) { fwrite(rec.data(), 1, nb, f); fclose(f); }
  f = fopen((dir + "fault_gap_times.txt").c_str(), "w");
  if (f) { for (auto &w : r.rows) fprintf(f, "%u\n", w.t_us - r.rows[0].t_us); fclose(f); }
  uint16_t fmt = (uint16_t)(rec[4] | (rec[5] << 8));
  check(f && nb == rec.size() && ng >= 1 && fmt == 2 && (ri.flags & 8) && rep.s.find("# v2_sensor_gaps: ") != std::string::npos &&
            rep.s.find("# v2_ball: unknown") != std::string::npos && rep.s.find("# v2_uncertain: tempo impact") != std::string::npos,
        "a ball swing with a 45 ms power dip at impact: report says v2_ball 'unknown', v2_uncertain 'tempo impact', "
        "v2_sensor_gap_list '" + rep.s.substr(rep.s.find("v2_sensor_gap_list: ") + 20, 60).substr(0, rep.s.substr(rep.s.find("v2_sensor_gap_list: ") + 20).find('\n')) +
        "'; stored as record format 2 with " + std::to_string(ng) + " long step(s) and flag bit 3 (for the Python and Dart readers)");
}

// ---------------------------------------------------------------- battery reading faults, Status (steps 5, 8)
static void batteryStatusTests() {
  // 1. noise: +-30 mV on every reading, a -150 mV radio-load dip on every 4th and a -300 mV one now and then,
  // around 3.80 V (40 %, the steepest part of the curve), one reading every 10 s for an hour
  BatteryMonitor bm;
  uint32_t rng = 99;
  auto noise = [&]() { rng = rng * 1103515245u + 12345u; return (int)((rng >> 16) % 61) - 30; };
  int lo = 255, hi = -1;
  bool flags = false;
  for (int i = 0; i < 360; i++) {
    bm.update((uint16_t)(3800 + noise() - (i % 4 == 1 ? 150 : 0) - (i % 37 == 7 ? 300 : 0)), false);
    if (i >= 10) { lo = std::min(lo, (int)bm.pct()); hi = std::max(hi, (int)bm.pct()); }
    flags |= bm.low() || bm.critical() || bm.fault();
  }
  // 2. single 0 readings (and one full-scale) among good ones: no effect
  BatteryMonitor b2;
  bool calm = true;
  for (int i = 0; i < 100; i++) {
    uint16_t mv = (i % 7 == 3) ? 0 : (i % 31 == 5) ? 10660 : 3800;
    b2.update(mv, false);
    if (i >= 10) calm &= b2.mv() == 3800 && !b2.low() && !b2.critical() && !b2.fault();
  }
  // 3. stuck at 0 (a broken divider) on battery: a fault, never critical, so no sleep; also at boot
  BatteryMonitor b3;
  SleepPolicy sp;
  sp.begin(SleepConfig(), 0);
  SleepReason why = SLEEP_NONE;
  bool faultSeen = false;
  for (uint32_t t = 0; t < 300000 && why == SLEEP_NONE; t += 10000) {
    b3.update(0, false);
    faultSeen |= b3.fault();
    why = sp.update(t, false, false, b3.critical());    // 5 min: under the 10 min idle rule
  }
  bool stuck0 = faultSeen && why == SLEEP_NONE && b3.pct() == 255 && !b3.low() && !tooLowToRun(b3.mv(), false, BATT_CRITICAL_MV);
  BatteryMonitor b4;
  for (int i = 0; i < 10; i++) b4.update(10660, false);   // stuck at full scale
  bool stuckHi = b4.fault() && !b4.critical() && b4.pct() == 255;
  for (int i = 0; i < 10; i++) b4.update(3900, false);    // the reading comes back
  bool back = !b4.fault() && b4.pct() != 255 && b4.mv() == 3900;
  bool boot = !tooLowToRun(0, false, BATT_CRITICAL_MV) && !tooLowToRun(9000, false, BATT_CRITICAL_MV) &&
              tooLowToRun(3400, false, BATT_CRITICAL_MV) && !tooLowToRun(3400, true, BATT_CRITICAL_MV) &&
              tooLowToRun(2300, false, BATT_CRITICAL_MV);   // a deeply discharged cell is empty, not a fault
  // a cell run down to 2.3 V during sleep: the boot readings say empty -> straight back to sleep
  BatteryMonitor b6;
  for (int i = 0; i < 5; i++) b6.update(2300, false);
  boot &= !b6.fault() && tooLowToRun(b6.mv(), false, BATT_CRITICAL_MV);
  // good readings, then the divider breaks: fault, mV unknown (0), not critical; then a reboot reads 0: runs
  BatteryMonitor b7;
  for (int i = 0; i < 10; i++) b7.update(3900, false);
  for (int i = 0; i < 6; i++) b7.update(0, false);
  bool broke = b7.fault() && b7.mv() == 0 && !b7.critical() && b7.pct() == 255;
  // the charger is unplugged during a single bad reading: the next good reading starts afresh (no stale 4.15 V)
  BatteryMonitor b8;
  for (int i = 0; i < 10; i++) b8.update(4150, true);
  b8.update(0, false);
  b8.update(3420, false);
  bool unplug = !b8.charging() && b8.mv() == 3420;
  // a lasting divider fault: the charge pin still works, so charging follows it
  BatteryMonitor b9;
  for (int i = 0; i < 6; i++) b9.update(0, false);
  b9.update(0, true);
  unplug &= b9.fault() && b9.charging();
  // a real empty battery still sleeps
  BatteryMonitor b5;
  SleepPolicy sp5;
  sp5.begin(SleepConfig(), 0);
  SleepReason w5 = SLEEP_NONE;
  for (uint32_t t = 0; t < 120000 && w5 == SLEEP_NONE; t += 1000) { b5.update(3400, false); w5 = sp5.update(t, false, false, b5.critical()); }
  check(!flags && lo > (int)BATT_LOW_OFF_PCT && calm && broke && unplug && stuck0 && stuckHi && back && boot && w5 == SLEEP_BATTERY,
        "battery: +-30 mV noise, a -150 mV load dip on every 4th reading and -300 mV ones, for an hour at 40 %: never low or critical (% between " +
            std::to_string(lo) + " and " + std::to_string(hi) + ": load dips pull the median down on the steep part of the "
            "curve - an estimate until bench test 12's discharge log); "
        "single 0 V and full-scale readings change nothing; stuck at 0 or full scale = a reading fault (% unknown, "
        "never low/critical, no sleep, not 'too low to run' at boot), cleared when readings come back; a real 3.40 V still "
        "sleeps, and so does a cell run down to 2.3 V at boot; the divider breaking after good readings = a fault with "
        "mV unknown; the charger unplugged during a bad reading is still seen" + std::string(!flags && lo > (int)BATT_LOW_OFF_PCT && calm && stuck0 && stuckHi && back && boot &&
 (broke && unplug) && w5 == SLEEP_BATTERY ? "" : "; broke " + std::to_string(broke) + " unplug " + std::to_string(unplug) + " flags " + std::to_string(flags) + " calm " + std::to_string(calm) +
                               " stuck0 " + std::to_string(stuck0) + " stuckHi " + std::to_string(stuckHi) + " back " +
                               std::to_string(back) + " boot " + std::to_string(boot) + " sleep " + std::to_string(w5)));
  // 4. Status: 32 bytes, the lost count at 28, the battery-fault flag
  FaultFlash fl(2u << 20);
  SwingStore st;
  st.begin(&fl);
  st.meta().lost = 3;
  struct FHost : NullHost { uint8_t flags() override { return ST_BATT_FAULT; } } host;
  Link link;
  link.begin(&st, &host);
  uint8_t s[STATUS_BYTES];
  uint16_t n = link.status(s);
  uint32_t lost;
  memcpy(&lost, s + 28, 4);
  check(n == 32 && lost == 3 && (s[3] & ST_BATT_FAULT),
        "Status is 32 bytes: the lost-swing count at bytes 28-31, flag bit 6 = battery reading fault");
}

// ---------------------------------------------------------------- Bluetooth while the sensor runs (step 7)
static void busyLinkTests(char **argv) {
  struct BusyHost : NullHost {
    bool b = false;
    bool busy() override { return b; }
  } host;
  FaultFlash fl(2u << 20);
  SwingStore st;
  st.begin(&fl);
  uint32_t id = saveSwing(st, 1500, 5);
  uint32_t bytes = st.entry(0).bytes;
  std::vector<uint8_t> want(bytes);
  st.read(id, 0, want.data(), bytes);
  Link link;
  link.begin(&st, &host);
  link.connected();
  link.pump();
  for (auto &v : host.sent) v.clear();
  uint16_t pay = 234;
  auto get = [&](uint8_t op, std::vector<uint16_t> seqs) {
    std::vector<uint8_t> q = {op};
    for (int k = 0; k < 4; k++) q.push_back((uint8_t)(id >> (8 * k)));
    q.push_back((uint8_t)pay);
    q.push_back((uint8_t)(pay >> 8));
    if (op == 0x02) { q.push_back(0); q.push_back(0); }
    else { q.push_back((uint8_t)seqs.size()); for (uint16_t x : seqs) { q.push_back((uint8_t)x); q.push_back((uint8_t)(x >> 8)); } }
    link.controlWrite(q.data(), (uint16_t)q.size());
  };
  // 1. armed: GET gets 'busy' at once, no data
  host.b = true;
  get(0x02, {});
  link.pump();
  bool busyErr = host.sent[CH_DATA].empty() && !host.sent[CH_CONTROL].empty() && host.sent[CH_CONTROL][0][0] == 0xFF &&
                 host.sent[CH_CONTROL][0][2] == 6;
  // settings and erase-all (both erase flash) are refused too; nothing changes on the flash
  long e0 = fl.erases;
  for (auto &v : host.sent) v.clear();
  uint8_t setq[1 + SETTINGS_BYTES] = {0x06};
  encodeSettings(Settings(), setq + 1);
  link.controlWrite(setq, sizeof setq);
  link.pump();
  uint8_t era[5] = {0x0A, 'E', 'R', 'A', 'S'};
  link.controlWrite(era, 5);
  link.pump();
  int busy6 = 0;
  for (auto &r : host.sent[CH_CONTROL]) busy6 += r[0] == 0xFF && r[2] == 6;
  busyErr &= busy6 == 2 && fl.erases == e0 && st.count() == 1;
  // 2. idle: a GET starts; 30 chunks out, then the arming starts: the transfer ends with 'sent 30', nothing more
  for (auto &v : host.sent) v.clear();
  host.b = false;
  get(0x02, {});
  host.budget = 30;
  link.pump();
  host.b = true;
  host.budget = -1;
  link.pump();
  link.pump();
  size_t during = host.sent[CH_DATA].size();
  uint16_t sent = 0xFFFF;
  for (auto &r : host.sent[CH_CONTROL])
    if (r[0] == 0x82) memcpy(&sent, &r[7], 2);
  // 3. idle again: the rest by RESEND, the record complete and exact
  host.b = false;
  std::vector<std::vector<uint8_t>> parts(chunkCount(bytes, pay));
  for (auto &c : host.sent[CH_DATA]) { uint16_t q; memcpy(&q, &c[6], 2); parts[q] = std::vector<uint8_t>(c.begin() + CHUNK_HEADER, c.end()); }
  std::vector<uint16_t> miss;
  for (uint16_t q = 0; q < parts.size(); q++) if (parts[q].empty()) miss.push_back(q);
  for (size_t i = 0; i < miss.size(); i += 100) {
    for (auto &v : host.sent) v.clear();
    get(0x03, std::vector<uint16_t>(miss.begin() + i, miss.begin() + std::min(miss.size(), i + 100)));
    link.pump();
    for (auto &c : host.sent[CH_DATA]) { uint16_t q; memcpy(&q, &c[6], 2); parts[q] = std::vector<uint8_t>(c.begin() + CHUNK_HEADER, c.end()); }
  }
  std::vector<uint8_t> got;
  for (auto &p : parts) got.insert(got.end(), p.begin(), p.end());
  check(busyErr && during == 30 && sent == 30 && got == want,
        "Bluetooth while the sensor runs: GET, SET_SETTINGS and ERASE_ALL get 'busy' (error 6) at once, no data, no "
        "flash erase; a transfer running when the "
        "arming starts stops at once (" + std::to_string(during) + " chunks out, its 82 says " + std::to_string(sent) +
        "); after the swing the rest comes by RESEND and the record is exact");
  // a small record for the Mac-side Bluetooth fault tests (run_tests.py): build/ble_small.bin.rec
  std::vector<uint8_t> small = makeRecord(30, 9, 1);
  std::string dir = argv[0];
  dir = dir.substr(0, dir.rfind('/') + 1);
  FILE *f = fopen((dir + "ble_small.bin.rec").c_str(), "wb");
  if (f) { fwrite(small.data(), 1, small.size(), f); fclose(f); }
}

int main(int argc, char **argv) {
  powerCutTests();
  flashFullTests();
  boardcoreTests(argc, argv);
  sensorFaultTests(argc, argv);
  gapRecord(argc, argv);
  captureGapTests();
  batteryStatusTests();
  busyLinkTests(argv);
  printf("RESULT: %s\n", fails ? "FAIL" : "PASS");
  return fails ? 1 : 0;
}
