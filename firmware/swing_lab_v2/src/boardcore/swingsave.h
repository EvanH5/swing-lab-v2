// Storing a captured swing (moved out of the sketch 2026-11-30 so the host tests run the board's
// own code against a flash that loses power; no Arduino headers). The record is streamed from
// the RAM ring straight to flash (the 130 KB record never exists in RAM). The swing's id was
// reserved when it was captured (SwingStore::reserve); a swing that can't be stored is counted
// in meta().lost.
#pragma once
#include "../swingcore/record.h"
#include "../swingcore/store.h"

namespace sc {

// Returns true when stored; *id = the swing id (0 if none could be given).
bool saveSwing(SwingStore &st, RecordInfo info, const char *summary, uint32_t summary_len, RowSource src, void *ctx,
               uint32_t rows, uint32_t *id);

}  // namespace sc
