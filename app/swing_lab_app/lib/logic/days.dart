// Practice days, as on the website: swings grouped by the day they were made and numbered 1, 2, 3…
// in time order within that day ("Swing 3" is the third swing hit that day).
import '../data/swing_store.dart';

class DaySwing {
  final SwingEntry e;
  final int n; // number within the day
  final String day; // yyyy-mm-dd (local)
  const DaySwing(this.e, this.n, this.day);
}

String dayKey(DateTime t) => '${t.year}-${t.month.toString().padLeft(2, '0')}-${t.day.toString().padLeft(2, '0')}';

/// Every swing (no dry runs, none deleted) in time order with its day and number.
List<DaySwing> numbered(SwingStore store) {
  final list = store.list..sort((a, b) => (a.time ?? DateTime(0)).compareTo(b.time ?? DateTime(0)));
  final out = <DaySwing>[];
  String? day;
  var n = 0;
  for (final e in list) {
    final d = dayKey(e.time ?? DateTime.now());
    n = d == day ? n + 1 : 1;
    day = d;
    out.add(DaySwing(e, n, d));
  }
  return out;
}

/// Days, newest first: (day, its swings in time order).
List<(String, List<DaySwing>)> byDay(SwingStore store) {
  final m = <String, List<DaySwing>>{};
  for (final s in numbered(store)) {
    (m[s.day] ??= []).add(s);
  }
  final keys = m.keys.toList()..sort((a, b) => b.compareTo(a));
  return [for (final k in keys) (k, m[k]!)];
}

const _wd = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const _mo = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

String dayTitle(String day) {
  final t = DateTime.parse(day);
  final year = t.year == DateTime.now().year ? '' : ', ${t.year}';
  return '${_wd[t.weekday - 1]}, ${_mo[t.month - 1]} ${t.day}$year';
}

const _weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const _months = [
  'January', 'February', 'March', 'April', 'May', 'June', 'July', //
  'August', 'September', 'October', 'November', 'December',
];

/// "Tuesday, December 22"
String longDay(String day) {
  final t = DateTime.parse(day);
  return '${_weekdays[t.weekday - 1]}, ${_months[t.month - 1]} ${t.day}${t.year == DateTime.now().year ? '' : ', ${t.year}'}';
}

String weekday(String day) => _weekdays[DateTime.parse(day).weekday - 1];

/// "December 2026"
String monthOf(String day) {
  final t = DateTime.parse(day);
  return '${_months[t.month - 1]} ${t.year}';
}

const _words = [
  'None',
  'One',
  'Two',
  'Three',
  'Four',
  'Five',
  'Six',
  'Seven',
  'Eight',
  'Nine',
  'Ten',
  'Eleven',
  'Twelve',
];
String inWords(int n) => n < _words.length ? _words[n] : '$n';

String shortDay(String day) {
  final t = DateTime.parse(day);
  return '${_mo[t.month - 1]} ${t.day}';
}

String clock(DateTime? t) {
  if (t == null) return '';
  final h = t.hour % 12 == 0 ? 12 : t.hour % 12;
  return '$h:${t.minute.toString().padLeft(2, '0')} ${t.hour < 12 ? 'AM' : 'PM'}';
}

/// A swing's club for the screens (a swing taken back from its record alone has none).
String clubName(SwingEntry e) => e.club.trim().isEmpty ? 'Club not set' : e.club;

/// The clubs of these swings, in the order they were first used.
List<String> clubsOf(Iterable<DaySwing> swings) => {for (final s in swings) clubName(s.e)}.toList();

/// The rate profile of a swing's report (t_ms,rate_dps rows) and its tempo events, for the curve. It stops at [endMs] of the
/// recording: a hit shakes the gyro, and what it reads then isn't the swing.
(List<(double, double)>, double?, double?, double?) profileOf(String summary, Map<String, String> v, {double? endMs}) {
  final pts = <(double, double)>[];
  var on = false;
  for (final line in summary.split('\n')) {
    final l = line.trim();
    if (l.startsWith('t_ms,')) {
      on = true;
      continue;
    }
    if (!on) continue;
    if (l == 'SWING_END' || l.isEmpty || l.startsWith('#')) break;
    final p = l.split(',');
    if (p.length >= 2) {
      final a = double.tryParse(p[0]), b = double.tryParse(p[1]);
      if (a != null && b != null) pts.add((a, b));
    }
  }
  double? n(String k) => double.tryParse(v[k] ?? '');
  final t0 = n('v2_profile_t0_ms');
  if (endMs != null && t0 != null) pts.removeWhere((p) => p.$1 + t0 > endMs);
  return (pts, n('tempo_start_ms'), n('tempo_top_ms'), impactOnCurve(v) ?? n('tempo_peak_ms'));
}

/// Impact in the curve's own ms; null when the swing has only the 5 ms tempo.
double? impactOnCurve(Map<String, String> v) {
  final at = double.tryParse(v['v2_impact_ms'] ?? ''), t0 = double.tryParse(v['v2_profile_t0_ms'] ?? '');
  return at == null || at < 0 || t0 == null ? null : at - t0;
}
