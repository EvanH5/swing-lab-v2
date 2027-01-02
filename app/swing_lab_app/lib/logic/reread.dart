// Swings of a calibrated club whose own software found contact late (before 0.9.6), with their numbers at impact read again from
// the recording: a Dart port of web/swinglab/reread.py (read its header for why). test/reread_test.dart holds the two together.
import 'swing_path.dart';

const _rightFrom = 9006; // 0.9.6: the club finds contact itself from this software on
const _moved = 1.0; // ms: closer to the club's own moment than this, its numbers stand

double? _n(Map<String, String> v, String k) => double.tryParse(v[k] ?? '');

const _noTop =
    'top of swing not found'; // what the club says of a swing whose shaking after the hit it took for the swing
const _jolt = 3.0, _latest = 1000.0; // g between two readings; ms: a recording ends 300 to 500 ms after the ball

bool _older(Map<String, String> v) {
  final fw = RegExp(r'swing_lab_v2 (\d+)\.(\d+)\.(\d+)').firstMatch(v['fw'] ?? '');
  return fw != null &&
      v['v2_aligned'] == 'cal' &&
      int.parse(fw[1]!) * 1000000 + int.parse(fw[2]!) * 1000 + int.parse(fw[3]!) < _rightFrom;
}

bool _lost(Map<String, String> v) =>
    v['v2_status'] == _noTop && ['takeaway', 'top', 'impact'].every((k) => _n(v, 'v2_${k}_ms') == null);

/// Could this swing need it? Told from its numbers alone, without the recording.
bool mayReread(Map<String, String> v) => _older(v) && (_n(v, 'v2_impact_ms') != null || _lost(v));

/// [v] with the start and the top of the swing, if older club software found no top in a swing with a hit; else [v] itself.
Map<String, String> found(Map<String, String> v, List<List<double>> rows) {
  if (!_older(v) || !_lost(v)) return v;
  final f = findSwing(rows, [
    for (final a in ['x', 'y', 'z']) _n(v, 'gyro_bias_dps_$a') ?? 0,
  ]);
  if (f == null) return v;
  return {
    ...v,
    'v2_address_start_ms': f.addressMs.toStringAsFixed(2),
    'v2_takeaway_ms': f.takeawayMs.toStringAsFixed(2),
    'v2_top_ms': f.topMs.toStringAsFixed(2),
    'v2_top_valley_ms': f.valleyMs.toStringAsFixed(2),
  };
}

/// The numbers that a path gives.
Map<String, String> _numbers(SwingPath p) {
  final c = p.club!;
  String mps(double mph) => (mph / 2.2369363).toStringAsFixed(2);
  return {
    'v2_impact_ms': p.contactMs.toStringAsFixed(2),
    'v2_ball': p.hit ? 'yes' : 'no',
    'v2_face_deg': c.face.toStringAsFixed(2),
    'v2_shaft_lean_deg': c.lean.toStringAsFixed(2),
    'v2_dyn_loft_deg': c.loft.toStringAsFixed(2),
    'v2_dyn_lie_deg': c.lie.toStringAsFixed(2),
    'v2_face_rate_dps': c.faceRate.toStringAsFixed(0),
    'v2_path_deg_experimental': c.path.toStringAsFixed(1),
    'v2_attack_deg_experimental': c.attack.toStringAsFixed(1),
    'v2_speed_c_mps': mps(p.speedMph),
    'v2_speed_c_peak_mps': mps(p.topSpeedMph),
    'v2_speed_c_peak_ms': '',
    'v2_speed_a_mps': '', // these two aren't worked out here
    'v2_speed_b_mps': '',
  };
}

/// [reread] for a swing the club gave no numbers for. [f]: with its start and top.
Map<String, String>? _fromNothing(Map<String, String> v, Map<String, String> f, SwingPath p) {
  if (identical(f, v) || p.why != null || !p.hit) return null;
  final start = _n(f, 'v2_takeaway_ms')!, top = _n(f, 'v2_top_ms')!, back = top - start, down = p.contactMs - top;
  final a = p.address!, t0 = _n(v, 'v2_profile_t0_ms'), peak = p.peakDps.toStringAsFixed(0);
  return {
    ...f,
    ..._numbers(p),
    'reread_from': _noTop,
    'v2_status': 'ok, read again from the recording',
    'tempo_note': '',
    'v2_backswing_1ms': back.toStringAsFixed(1),
    'v2_downswing_1ms': down.toStringAsFixed(1),
    'v2_ratio_1ms': (back / down).toStringAsFixed(3),
    'v2_peak_dps': peak,
    'peak_rate_dps': peak,
    'v2_address_face_deg': a.face.toStringAsFixed(2),
    'v2_address_loft_deg': a.loft.toStringAsFixed(2),
    'v2_address_lie_deg': a.lie.toStringAsFixed(2),
    'backswing_ms': back.toStringAsFixed(0),
    'downswing_ms': down.toStringAsFixed(0),
    'tempo_ratio': (back / down).toStringAsFixed(2),
    if (t0 != null) 'tempo_start_ms': (start - t0).toStringAsFixed(0),
    if (t0 != null) 'tempo_top_ms': (top - t0).toStringAsFixed(0),
    if (t0 != null) 'tempo_peak_ms': (p.contactMs - t0).toStringAsFixed(0),
  };
}

/// The swing's numbers with those at impact read again, or null when the club's own stand. [v]: as the club sent them; [f]: [found];
/// [p]: its path. reread_ms says how much later than contact the club had put it (- = earlier); reread_from what it said where it gave
/// no numbers.
Map<String, String>? reread(Map<String, String> v, Map<String, String> f, SwingPath p) {
  if (!mayReread(v) || p.why != null) return null;
  final was = _n(v, 'v2_impact_ms');
  if (was == null) return _fromNothing(v, f, p);
  final late = was - p.contactMs;
  if (late.abs() <= _moved) return null;
  final out = {...v, 'reread_ms': late.toStringAsFixed(1), ..._numbers(p)};
  final back = _n(v, 'v2_backswing_1ms') ?? 0, down = _n(v, 'v2_downswing_1ms') ?? 0;
  if (back != 0 && down != 0 && down > late) {
    out['v2_downswing_1ms'] = (down - late).toStringAsFixed(1);
    out['v2_ratio_1ms'] = (back / (down - late)).toStringAsFixed(3);
  }
  if (p.hit && v['v2_ball'] != 'yes') {
    // the club took the shaking for the swing: its fastest turn and 5 ms tempo too
    final peak = p.peakDps.toStringAsFixed(0);
    out.addAll({'v2_impact_shock_g': '', 'v2_peak_dps': peak, 'peak_rate_dps': peak, 'v2_peak_ms': ''});
    final t0 = _n(v, 'v2_profile_t0_ms'), top = _n(v, 'tempo_top_ms'), back = _n(v, 'backswing_ms');
    if (t0 != null && top != null && back != null && p.contactMs - t0 > top) {
      final down = p.contactMs - t0 - top;
      out['tempo_peak_ms'] = (top + down).toStringAsFixed(0);
      out['downswing_ms'] = down.toStringAsFixed(0);
      out['tempo_ratio'] = (back / down).toStringAsFixed(2);
    }
  }
  return out;
}

/// The last reading the club can be followed to (ms), or null: the end of the recording. A hit, or a knock on the mat, shakes the
/// gyro for up to 0.2 s: it then reads turns the club never made. Without a path, the first jolt after the top counts, also one too
/// soft to be a hit; without a top, the first in the recording's last second.
double? endOf(Map<String, String> v, SwingPath p, List<List<double>> rows) {
  if (p.why == null) return p.endMs;
  if (rows.isEmpty) return null;
  final top = _n(v, 'v2_top_ms'), since = top != null && top >= 0 ? top : rows.last[0] - _latest;
  for (var i = 0; i + 1 < rows.length; i++) {
    final a = rows[i], b = rows[i + 1];
    if (a[0] <= since) continue;
    final x = a[7] - b[7], y = a[8] - b[8], z = a[9] - b[9];
    if (x * x + y * y + z * z > _jolt * _jolt) return a[0];
  }
  return null;
}
