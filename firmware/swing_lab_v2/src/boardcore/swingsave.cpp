#include "swingsave.h"

namespace sc {

static bool storeSink(void *ctx, const uint8_t *p, uint32_t n) { return static_cast<SwingStore *>(ctx)->append(p, n); }

bool saveSwing(SwingStore &st, RecordInfo info, const char *summary, uint32_t slen, RowSource src, void *ctx,
               uint32_t rows, uint32_t *id_out) {
  uint32_t id = st.beginRecord(recordSize(rows, slen, recordGaps(src, ctx, rows)));   // format 2 if long gaps
  info.swing_id = id;
  bool ok = id && streamRecord(storeSink, &st, info, summary, slen, src, ctx, rows) && st.commit();
  if (!ok) st.markLost(id);
  *id_out = id;
  return ok;
}

}  // namespace sc
