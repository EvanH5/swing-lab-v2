// Stored swing record (D16) and its Bluetooth chunks (D15), protocol version 1.
//
// Record (little-endian), written to flash first and sent afterwards:
//   0   char[4]  "GPS2"
//   4   u16      format (1)
//   6   u16      header size (64)
//   8   u32      swing id (counts up on the board, never reused)
//   12  u32      unix time of the swing (s; 0 = clock not synced yet)
//   16  u32      rows
//   20  u32      summary text length (bytes)
//   24  f32      odr_hz
//   28  f32      gyro mdps/LSB, f32 low-g mg/LSB, f32 high-g mg/LSB
//   40  i16      temperature raw (/256 + 25 C)
//   42  u16      flags (bit 0 ball, bit 1 capture short, bit 2 tempo ok, bit 3 a sensor gap at a key
//                moment: tempo or impact uncertain, 2026-11-30)
//   44  u32      board uptime at the swing (ms)
//   48  u32      boot count (with the uptime, the Mac dates a swing recorded before the
//                clock was synced, as long as the board hasn't restarted since)
//   52  u16      format 2 only: number of long steps in the gap table (format 1: 0)
//   54  u8[10]   reserved (0)
//   64  summary  the SWING_BEGIN..SWING_END text of the USB report (UTF-8)
//   ..  rows     20 bytes each: u16 dt_us, i16 g[3], i16 a[3], i16 h[3]
//   ..  gaps     format 2 only: {u32 row index, u32 dt_us} per row whose step from the previous row is
//                65.535 ms or more (its dt_us field holds 65535): a sensor restart after a jolt
//   end u32      CRC-32 (IEEE) of everything before it
// Format 2 (2026-11-30) is written only when a swing has such a step; every other swing stays
// format 1, byte for byte. Readers take both (logger/swing_record.py, the app's record.dart).
//
// Chunk (one BLE notification): u8 type (1 = record data), u8 proto (1), u32 swing id,
//   u16 seq, u16 total, payload. Chunk seq holds record bytes [seq * payload, +payload).
//   The payload size is the Mac's choice per transfer (its ATT MTU - 3 - 10; 234 with a
//   247-byte MTU), because Bluefruit splits a notification longer than the MTU allows.
#pragma once
#include "config.h"
#include "capture.h"

namespace sc {

const uint16_t RECORD_FORMAT = 1;
const uint16_t RECORD_FORMAT_GAPS = 2;
const uint16_t RECORD_GAPS_MAX = 16;   // more long steps than this: the rest count 65.535 ms
const uint16_t RECORD_HEADER = 64;
const uint8_t PROTO_VERSION = 1;
const uint16_t CHUNK_HEADER = 10;
const uint16_t CHUNK_PAYLOAD = 234;    // default: 10 + 234 = 244 bytes (ATT MTU 247)

struct RecordInfo {
  uint32_t swing_id = 0, unix_time = 0, uptime_ms = 0, boot_id = 0;
  real odr_hz = 1920, gyro_mdps = V2_GYRO_MDPS_PER_LSB, xl_mg = V2_XL_MG_PER_LSB, hg_mg = V2_HG_MG_PER_LSB;
  int16_t temp_raw = 0;
  uint16_t flags = 0;
};

uint32_t crc32(const uint8_t *p, uint32_t n, uint32_t crc = 0);

// Bytes needed for a record (gaps = recordGaps() of its rows).
uint32_t recordSize(uint32_t rows, uint32_t summary_len, uint16_t gaps = 0);

// Writes the record into out (recordSize bytes). Rows come from a capture (or any
// V2Row source via the callback). Returns the bytes written.
typedef V2Row (*RowSource)(void *ctx, uint32_t i);
// Steps of 65.535 ms or more between rows (at most RECORD_GAPS_MAX): the record's gap table.
uint16_t recordGaps(RowSource src, void *ctx, uint32_t rows);
uint32_t writeRecord(uint8_t *out, const RecordInfo &info, const char *summary, uint32_t summary_len,
                     RowSource src, void *ctx, uint32_t rows);

// The same record as a byte stream (the board writes it straight from the RAM ring to
// flash: the 130 KB record never exists in RAM). sink gets the bytes in order, in pieces
// of up to 256 bytes, and returns false to stop (then streamRecord returns 0).
typedef bool (*ByteSink)(void *ctx, const uint8_t *p, uint32_t n);
uint32_t streamRecord(ByteSink sink, void *sink_ctx, const RecordInfo &info, const char *summary,
                      uint32_t summary_len, RowSource src, void *ctx, uint32_t rows);

// Chunk seq with the payload read through a callback (from flash on the board).
typedef bool (*ByteReader)(void *ctx, uint32_t offset, uint8_t *p, uint32_t n);
uint16_t makeChunkFrom(ByteReader rd, void *rd_ctx, uint32_t record_bytes, uint32_t swing_id, uint16_t seq,
                       uint16_t payload, uint8_t *out);

// Number of chunks for a record, and chunk seq (header + payload). Returns its size.
uint16_t chunkCount(uint32_t record_bytes, uint16_t payload = CHUNK_PAYLOAD);
uint16_t makeChunk(const uint8_t *record, uint32_t record_bytes, uint32_t swing_id, uint16_t seq, uint8_t *out);

}  // namespace sc
