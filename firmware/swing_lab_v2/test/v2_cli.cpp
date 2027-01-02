// v2 swing analysis on a v2 raw swing file (swing_sim.py now, the board later).
//   v2_cli --cal <cal.csv> [--xl-offset x,y,z] [--xl-scale x,y,z] [--grip-to-face m]
//          [--grip-speed mps] [--sensor-to-face x,y,z] [--trigger dps] [--no-align]
//          [--report] [--capture] <swing.csv>...
// --report: print what the board sends over USB (boot lines, SWING block, RAW block)
// instead of JSON.
// --chunks FILE: also write the stored swing record as BLE chunks to FILE
// (each chunk prefixed with its u16 length), and the record itself to FILE.rec.
// --capture: first pass the rows through the board's 3.5 s RAM ring (SwingCapture) and
// analyse/report/store only the trimmed capture, reading it straight from the ring as the
// board does (JSON: ring_same_as_array = the whole report is identical when the trimmed
// rows are copied to an array first).
// --head NAME: the sensor is in that printed head (headpose.h, e.g. v2.2): --cal is checked against
// its CAD, and without --cal the CAD directions stand in.
// --board-align: --cal goes through the board's own steps (aligncal: face down, two rolls, the stored
// 64 bytes) instead of alignFromCal; needs --head.
// --cad: as the board does it: the head is found from --sensor-to-face, its CAD directions stand in.
// --axes sx,sy,sz,fx,fy,fz: the club's stored alignment, as a report gives it (v2_align_shaft / _face): replays a real swing.
// --contact-lean deg: the shaft's lean at contact on swings without a strike (the board: 4.4; default 0, the simulator's).
// --no-align: no club alignment (the bench before G2), even with --cal.
// Prints one JSON object per swing. Built with SC_REAL=float (what the board runs).
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "../src/swingcore/aligncal.h"
#include "../src/swingcore/capture.h"
#include "../src/swingcore/record.h"
#include "../src/swingcore/report.h"
#include "../src/swingcore/v2swing.h"

using namespace sc;

static bool loadV2(const char *path, std::vector<V2Row> &rows, V2Scales &s) {
  FILE *f = fopen(path, "r");
  if (!f) return false;
  char line[512];
  while (fgets(line, sizeof line, f)) {
    if (line[0] == '#') {
      for (char *p = strtok(line + 1, " \n"); p; p = strtok(nullptr, " \n")) {
        double v;
        if (sscanf(p, "odr_hz=%lf", &v) == 1) s.odr_hz = (real)v;
        else if (sscanf(p, "gyro_mdps_per_lsb=%lf", &v) == 1) s.gyro_dps_per_lsb = (real)(v / 1000);
        else if (sscanf(p, "xl_mg_per_lsb=%lf", &v) == 1) s.xl_g_per_lsb = (real)(v / 1000);
        else if (sscanf(p, "hg_mg_per_lsb=%lf", &v) == 1) s.hg_g_per_lsb = (real)(v / 1000);
      }
      continue;
    }
    long v[11];
    if (sscanf(line, "%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld,%ld", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5], &v[6],
               &v[7], &v[8], &v[9], &v[10]) != 11) continue;
    V2Row r;
    r.t_us = (uint32_t)v[0];
    for (int i = 0; i < 3; i++) { r.g[i] = (int16_t)v[1 + i]; r.a[i] = (int16_t)v[4 + i]; r.h[i] = (int16_t)v[7 + i]; }
    rows.push_back(r);
  }
  fclose(f);
  return !rows.empty();
}

struct StdOut : Out {
  void write(const char *s) override { fputs(s, stdout); }
};
struct StrOut : Out {
  std::string s;
  void write(const char *t) override { s += t; }
};
static V2Row rowFromReader(void *ctx, uint32_t i) { return static_cast<const RowReader *>(ctx)->row(i); }

// The board's capture: arming bias from the first 0.5 s, 3.5 s ring, trimmed window.
struct Captured {
  std::vector<PackedRow> buf;
  SwingCapture c;
};
static bool captureRows(const std::vector<V2Row> &rows, const V2Scales &s, Captured &cap) {
  real bias[3] = {0, 0, 0};
  uint32_t nb = (uint32_t)(s.odr_hz / 2);
  if (rows.size() < nb) return false;
  for (uint32_t k = 0; k < nb; k++) for (int i = 0; i < 3; i++) bias[i] += rows[k].g[i];
  for (int i = 0; i < 3; i++) bias[i] /= nb;
  uint32_t n = (uint32_t)(3.5 * s.odr_hz);
  cap.buf.assign(n, PackedRow());
  CaptureConfig cfg;
  cfg.odr_hz = s.odr_hz;
  cfg.gyro_dps_per_lsb = s.gyro_dps_per_lsb;
  cfg.trigger_dps = s.trigger_dps;
  cap.c.begin(cap.buf.data(), n, cfg, bias);
  size_t k = 0;
  while (k < rows.size() && cap.c.push(rows[k]) != CAP_DONE) k++;
  return cap.c.state() == CAP_DONE;
}

static void vec(const char *k, Vec3 v) { printf(",\"%s\":[%.5f,%.5f,%.5f]", k, (double)v.x, (double)v.y, (double)v.z); }
static void num(const char *k, double v) { printf(",\"%s\":%.4f", k, v); }

static std::string reportText(const RowReader &rd, const V2Scales &s, const ClubAxes &ax, const ClubSettings &set,
                              uint32_t swing_no, V2Result *out) {
  std::vector<real> rate(rd.size());
  V2Result r = analyzeV2(rd, s, ax, set, rate.data());
  ReportInfo info;
  info.fw = "swing_lab_v2 (host replay)";
  info.swing_no = swing_no;
  info.temp_c = 28;
  StrOut so;
  writeSwingReport(so, r, s, info);
  if (out) *out = r;
  return so.s;
}

// The board's alignment steps on the simulator's calibration recording (2 s face down, 1 s at address, 4 s of
// roll: each half is one roll), then through the stored bytes as a swing reads them.
static ClubAxes boardAlign(const std::vector<V2Row> &c, const V2Scales &s, const HeadPose &head) {
  auto w = [&](size_t k) { return v3(c[k].g[0], c[k].g[1], c[k].g[2]) * s.gyro_dps_per_lsb; };
  size_t down = (size_t)(1.9 * s.odr_hz), r0 = (size_t)(3 * s.odr_hz), mid = (r0 + c.size()) / 2;
  Vec3 up = v3(0, 0, 0), bias = v3(0, 0, 0);
  if (c.size() <= r0) return ClubAxes();
  for (size_t k = 0; k < down; k++) { up = up + lowG(c[k], s); bias = bias + w(k); }
  bias = bias * ((real)1 / down);
  RollAxis r[2];
  for (size_t k = r0; k < c.size(); k++) r[k >= mid].add(w(k) - bias, 1 / s.odr_hz);
  AlignResult R = alignFromParts(up * ((real)1 / down), up * ((real)1 / down), r[0], r[1], head);
  if (R.fail != ALIGN_OK) { fprintf(stderr, "board align: %s\n", alignFailText(R.fail)); return ClubAxes(); }
  uint8_t blob[ALIGN_BYTES];
  StoredAlign a;
  encodeAlign(storedAlign(R, 1, 0), blob);
  return decodeAlign(blob, a) ? clubAxes(&head, &a) : ClubAxes();
}

int main(int argc, char **argv) {
  const char *cal = nullptr;
  double axes[6] = {0, 0, 0, 0, 0, 0};
  bool have_axes = false;
  ClubSettings set;
  double xoff[3] = {0, 0, 0}, xsc[3] = {1, 1, 1}, trigger = TRIGGER_DPS;
  bool report = false, capture = false, noalign = false, cad = false, board_align = false;
  const HeadPose *head = nullptr;
  const char *chunks = nullptr;
  uint32_t swing_no = 0;
  std::vector<const char *> files;
  for (int i = 1; i < argc; i++) {
    if (!strcmp(argv[i], "--cal") && i + 1 < argc) cal = argv[++i];
    else if (!strcmp(argv[i], "--report")) report = true;
    else if (!strcmp(argv[i], "--capture")) capture = true;
    else if (!strcmp(argv[i], "--no-align")) noalign = true;
    else if (!strcmp(argv[i], "--cad")) cad = true;
    else if (!strcmp(argv[i], "--board-align")) board_align = true;
    else if (!strcmp(argv[i], "--head") && i + 1 < argc) {
      i++;
      for (uint8_t k = 0; k < HEAD_COUNT; k++) if (!strcmp(argv[i], HEADS[k].name)) head = &HEADS[k];
      if (!head) { fprintf(stderr, "unknown head %s\n", argv[i]); return 2; }
    }
    else if (!strcmp(argv[i], "--axes") && i + 1 < argc)
      have_axes = sscanf(argv[++i], "%lf,%lf,%lf,%lf,%lf,%lf", axes, axes + 1, axes + 2, axes + 3, axes + 4, axes + 5) == 6;
    else if (!strcmp(argv[i], "--chunks") && i + 1 < argc) chunks = argv[++i];
    else if (!strcmp(argv[i], "--xl-offset") && i + 1 < argc) sscanf(argv[++i], "%lf,%lf,%lf", xoff, xoff + 1, xoff + 2);
    else if (!strcmp(argv[i], "--xl-scale") && i + 1 < argc) sscanf(argv[++i], "%lf,%lf,%lf", xsc, xsc + 1, xsc + 2);
    else if (!strcmp(argv[i], "--trigger") && i + 1 < argc) trigger = atof(argv[++i]);
    else if (!strcmp(argv[i], "--grip-to-face") && i + 1 < argc) set.grip_to_face_m = (real)atof(argv[++i]);
    else if (!strcmp(argv[i], "--contact-lean") && i + 1 < argc) set.contact_lean_deg = (real)atof(argv[++i]);
    else if (!strcmp(argv[i], "--grip-speed") && i + 1 < argc) set.grip_speed_mps = (real)atof(argv[++i]);
    else if (!strcmp(argv[i], "--sensor-to-face") && i + 1 < argc) {
      double x, y, z;
      if (sscanf(argv[++i], "%lf,%lf,%lf", &x, &y, &z) == 3) set.sensor_to_face_m = v3((real)x, (real)y, (real)z);
    } else files.push_back(argv[i]);
  }
  auto scales = [&]() {
    V2Scales s;
    for (int k = 0; k < 3; k++) { s.xl_offset_g[k] = (real)xoff[k]; s.xl_scale[k] = (real)xsc[k]; }
    s.trigger_dps = (real)trigger;
    return s;
  };
  ClubAxes ax;
  if (cad) head = headFor(set.sensor_to_face_m);
  if (!cal && !noalign) ax = axesFromCad(head);
  if (cal && !noalign) {
    std::vector<V2Row> c;
    V2Scales cs = scales();
    if (!loadV2(cal, c, cs)) { fprintf(stderr, "cannot read %s\n", cal); return 2; }
    ax = board_align && head ? boardAlign(c, cs, *head) : alignFromCal(c.data(), (uint32_t)c.size(), cs, head);
  }
  if (have_axes && !noalign) {
    ax = axesFromCad(head);
    ax.shaft = unit(v3((real)axes[0], (real)axes[1], (real)axes[2]));
    ax.face = unit(v3((real)axes[3], (real)axes[4], (real)axes[5]));
    ax.toe = unit(cross(ax.face, ax.shaft));
    ax.source = ALIGN_CAL;
    ax.ok = true;
    if (head) ax.cad_deg = cadAngleDeg(ax, *head);
  }
  if (report) {
    printf("# swing_lab_v2 (host replay of the USB report)\n# WHO_AM_I=0x73\n# sensor: ok\n");
  }
  for (const char *path : files) {
    std::vector<V2Row> rows;
    V2Scales s = scales();
    Captured cap;
    if (!loadV2(path, rows, s)) {
      if (!report) printf("{\"file\":\"%s\",\"error\":\"cannot read\"}\n", path);
      continue;
    }
    if (capture && !captureRows(rows, s, cap)) {
      if (report) printf("# capture: no swing found\n");
      else printf("{\"file\":\"%s\",\"error\":\"capture: no swing found\"}\n", path);
      continue;
    }
    // the trimmed capture copied to an array (to check the ring reader against it)
    std::vector<V2Row> trimmed;
    if (capture) {
      trimmed.resize(cap.c.size());
      for (uint32_t i = 0; i < cap.c.size(); i++) trimmed[i] = cap.c.row(i);
    }
    ArrayRows arr(capture ? trimmed.data() : rows.data(), (uint32_t)(capture ? trimmed.size() : rows.size()));
    const RowReader &rd = capture ? static_cast<const RowReader &>(cap.c) : static_cast<const RowReader &>(arr);
    if (report) {
      V2Result r;
      std::string text = reportText(rd, s, ax, set, ++swing_no, &r);
      fputs(text.c_str(), stdout);
      if (chunks) {
        RecordInfo ri;
        ri.swing_id = 1000 + swing_no;
        ri.unix_time = 1795000000u;
        ri.odr_hz = s.odr_hz;
        ri.temp_raw = 3 * 256;
        ri.flags = (uint16_t)((r.ball ? 1 : 0) | (r.tempo.status == TEMPO_OK ? 4 : 0));
        std::vector<uint8_t> rec(recordSize(rd.size(), (uint32_t)text.size()));
        uint32_t nb = writeRecord(rec.data(), ri, text.data(), (uint32_t)text.size(), rowFromReader,
                                  const_cast<RowReader *>(&rd), rd.size());
        std::string rp = std::string(chunks) + ".rec";
        FILE *fr = fopen(rp.c_str(), "wb"); fwrite(rec.data(), 1, nb, fr); fclose(fr);
        FILE *fc = fopen(chunks, "wb");
        uint8_t ch[CHUNK_HEADER + CHUNK_PAYLOAD];
        for (uint16_t q = 0; q < chunkCount(nb); q++) {
          uint16_t len = makeChunk(rec.data(), nb, ri.swing_id, q, ch);
          uint8_t l2[2] = {(uint8_t)len, (uint8_t)(len >> 8)};
          fwrite(l2, 1, 2, fc); fwrite(ch, 1, len, fc);
        }
        fclose(fc);
      }
      StdOut o;
      writeRawBlock(o, rd, s, swing_no, (int16_t)(3 * 256));
      printf("# Press the button to arm again.\n");
      continue;
    }
    printf("{\"file\":\"%s\"", path);
    if (capture) {
      printf(",\"capture_rows\":%u", rd.size());
      std::string a = reportText(rd, s, ax, set, 1, nullptr), b = reportText(arr, s, ax, set, 1, nullptr);
      printf(",\"ring_same_as_array\":%s", a == b ? "true" : "false");
    }
    printf(",\"align_ok\":%s", ax.ok ? "true" : "false");
    vec("shaft", ax.shaft); vec("face", ax.face);
    num("roll_spread_deg", ax.roll_spread_deg);
    printf(",\"align_source\":\"%s\",\"align_head\":\"%s\"", ax.source == ALIGN_CAL ? "cal" : ax.source == ALIGN_CAD ? "cad" : "none", ax.head);
    num("align_cad_deg", ax.cad_deg);
    printf(",\"align_cad_far\":%s", ax.cadFar() ? "true" : "false");
    std::vector<real> rate(rd.size());
    V2Result r = analyzeV2(rd, s, ax, set, rate.data());
    printf(",\"ok\":%s,\"aligned\":%s,\"why\":\"%s\"", r.ok ? "true" : "false", r.aligned ? "true" : "false", r.why);
    printf(",\"clip\":{\"gyro\":%u,\"xl\":%u,\"hg\":%u},\"sample_gaps\":%u", r.gyro_clip, r.xl_clip, r.hg_clip,
           r.sample_gaps);
    if (r.ok) {
      const Phases &p = r.ph;
      uint32_t t0 = rd.row(0).t_us;
      auto T = [&](int32_t i) { return i < 0 ? -1.0 : (rd.row((uint32_t)i).t_us - t0) / 1000.0; };
      printf(",\"v1\":[%u,%u,%u]", r.v1_start_ms, r.v1_top_ms, r.v1_peak_ms);
      printf(",\"tempo_uncertain\":%s", r.tempo_uncertain ? "true" : "false");
      printf(",\"head_times\":%s,\"head_turning\":%.1f,\"head_miss_m\":%.2f", r.head_times ? "true" : "false", (double)r.head_turning, (double)r.head_miss_m);
      printf(",\"t\":{\"takeaway\":%.2f,\"top_valley\":%.2f,\"top_reversal\":%.2f,\"rate_peak\":%.2f,\"impact\":%.2f,\"finish\":%.2f}",
             T(p.takeaway), T(p.top_valley), T(p.top_reversal), T(p.impact), (double)r.impact_ms, T(p.finish));
      num("ratio_rev", p.ratio_rev);
      num("back_rev_ms", p.back_rev_ms);
      num("down_rev_ms", p.down_rev_ms);
      vec("up_address", r.up_address);
      num("address_loft_deg", r.address.loft_deg);
      num("address_lie_deg", r.address.lie_deg);
      num("address_face_deg", r.address.face_deg);
      printf(",\"ball\":%s", r.ball ? "true" : "false");
      num("impact_shock_g", r.impact_shock_g);
      num("face_deg", r.face_deg);
      num("dyn_loft_deg", r.dyn_loft_deg);
      num("dyn_lie_deg", r.dyn_lie_deg);
      num("shaft_lean_deg", r.shaft_lean_deg);
      num("face_rate_dps", r.face_rate_dps);
      num("path_deg", r.path_deg);
      num("attack_deg", r.attack_deg);
      num("speed_a_impact", r.speed_a_impact);
      num("speed_b_impact", r.speed_b_impact);
      num("speed_c_impact", r.speed_c_impact);
      num("speed_b_peak", r.speed_b_peak);
      num("speed_c_peak", r.speed_c_peak);
      num("speed_b_peak_ms", r.speed_b_peak_ms);
      num("speed_c_peak_ms", r.speed_c_peak_ms);
      num("w_perp_impact_dps", r.w_perp_impact_dps);
      num("gap_bridged_ms", r.gap_bridged_ms);
      num("gap_guess_deg", r.gap_guess_deg);
      num("hg_scale_x", r.hg_scale[0]); num("hg_scale_y", r.hg_scale[1]); num("hg_scale_z", r.hg_scale[2]);
      num("hg_scale_rows", r.hg_scale_rows); num("hg_scale_off_g", r.hg_scale_off_g);
      printf(",\"motion_withheld\":%s", r.motion_withheld ? "true" : "false");
      printf(",\"hg_offset_g\":[%.4f,%.4f,%.4f]", (double)r.hg_offset_g[0], (double)r.hg_offset_g[1],
             (double)r.hg_offset_g[2]);
    }
    printf("}\n");
  }
  return 0;
}
