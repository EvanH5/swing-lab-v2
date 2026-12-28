// Progress over practice days: the same rules as the website (web/static/pages/progress.js): one point per
// practice day, the average of that day's swings, against the goals, with a sentence under each chart. The
// phone adds the last 30 swings one by one.
import 'days.dart';
import 'goals.dart';

/// 'swings' = the last 30 swings one by one; a number = that many days back; 'all' = every practice day.
const progressRanges = [('swings', 'Last 30 swings'), ('30', '30 days'), ('all', 'All')];

/// A point of a chart: a practice day (the average of its [n] swings), or one swing.
class ProgressPoint {
  final String day, label;
  final double value;
  final int n;
  final DaySwing? swing;

  /// A day's swings one by one, for the faint dots behind its average.
  final List<double> each;
  const ProgressPoint(this.day, this.label, this.value, this.n, {this.swing, this.each = const []});
}

class ProgressChart {
  final String key, title, unit, summary;
  final List<ProgressPoint> points;

  /// The goal: from, to (null: open at the top); null when there is no goal.
  final (double, double?)? band;

  /// A share: always the whole 0 to 100.
  final bool percent;
  const ProgressChart(this.key, this.title, this.unit, this.points, this.summary, {this.band, this.percent = false});
}

double? meanOf(Iterable<double?> xs) {
  final v = xs.whereType<double>().toList();
  return v.isEmpty ? null : v.reduce((a, b) => a + b) / v.length;
}

/// A practice day's numbers, for the table of days.
class DaySummary {
  final String day;
  final List<DaySwing> swings;
  final int onGoalN;
  final double? tempo, speed;
  DaySummary(this.day, this.swings, Goals g)
    : onGoalN = swings.where((s) => onGoal(s.e, g)).length,
      tempo = meanOf(swings.map((s) => s.e.tempoRatio)),
      speed = meanOf(swings.map((s) => s.e.speedMph));
}

/// The swings of one club ('' = every club) in a range, in time order.
List<DaySwing> inRange(List<DaySwing> all, {String club = '', String range = 'all', DateTime? now}) {
  final mine = all.where((s) => club.isEmpty || clubName(s.e) == club).toList();
  if (range == 'swings') return mine.length <= 30 ? mine : mine.sublist(mine.length - 30);
  if (range == 'all') return mine;
  // whole calendar days, today included (DateTime's own day arithmetic: right across a clock change)
  final t = now ?? DateTime.now();
  final from = dayKey(DateTime(t.year, t.month, t.day - int.parse(range) + 1));
  return mine.where((s) => s.day.compareTo(from) >= 0).toList();
}

/// These swings by practice day, newest first.
List<DaySummary> daySummaries(List<DaySwing> swings, Goals g) {
  final m = <String, List<DaySwing>>{};
  for (final s in swings) {
    (m[s.day] ??= []).add(s);
  }
  final keys = m.keys.toList()..sort((a, b) => b.compareTo(a));
  return [for (final k in keys) DaySummary(k, m[k]!, g)];
}

String _pct(int n, int of) => '$n of $of swings (${of == 0 ? 0 : (n / of * 100).round()} %)';
String _goal(double v) => v == v.roundToDouble() ? v.toStringAsFixed(0) : '$v';

/// The charts for these swings: only numbers that were measured at least once.
List<ProgressChart> progressCharts(List<DaySwing> swings, Goals g, {required bool perDay}) {
  List<ProgressPoint> points(double? Function(DaySwing) get) {
    if (!perDay) {
      return [
        for (final s in swings)
          if (get(s) != null) ProgressPoint(s.day, '${shortDay(s.day)}, swing ${s.n}', get(s)!, 1, swing: s),
      ];
    }
    final out = <ProgressPoint>[];
    for (final d in daySummaries(swings, g).reversed) {
      final v = d.swings.map(get).whereType<double>().toList();
      if (v.isNotEmpty) out.add(ProgressPoint(d.day, shortDay(d.day), meanOf(v)!, v.length, each: v));
    }
    return out;
  }

  int good(String k) => swings.where((s) => metric(k, s.e, g, const []).status == 'good').length;
  List<double> all(double? Function(DaySwing) get) => swings.map(get).whereType<double>().toList();

  final out = <ProgressChart>[];
  final speed = all((s) => s.e.speedMph);
  if (speed.isNotEmpty) {
    // an average over a driver and a wedge says nothing about either
    final mixed = clubsOf(swings).length > 1 ? ' Several clubs together: pick one to compare speeds.' : '';
    out.add(
      ProgressChart(
        'speed',
        'Club speed',
        'mph',
        points((s) => s.e.speedMph),
        'Average ${f1(meanOf(speed))} mph, best ${f1(speed.reduce((a, b) => a > b ? a : b))} mph.$mixed',
        band: g.speedTargetMph == null ? null : (g.speedTargetMph!, null),
      ),
    );
  }
  final face = all((s) => s.e.faceDeg);
  if (face.isNotEmpty) {
    out.add(
      ProgressChart(
        'face',
        'Face at impact',
        '°  (+ closed)',
        points((s) => s.e.faceDeg),
        '${_pct(good('face'), face.length)} within ±${_goal(g.faceTolDeg)}°.',
        band: (-g.faceTolDeg, g.faceTolDeg),
      ),
    );
  }
  final tempo = all((s) => s.e.tempoRatio);
  if (tempo.isNotEmpty) {
    final tol = g.tempoRatio * g.tempoTolPct / 100;
    out.add(
      ProgressChart(
        'tempo',
        'Tempo',
        ': 1',
        points((s) => s.e.tempoRatio),
        'Average ${f2(meanOf(tempo))} : 1 against your ${_goal(g.tempoRatio)} : 1 goal. ${_pct(good('tempo'), tempo.length)} on goal.',
        band: (g.tempoRatio - tol, g.tempoRatio + tol),
      ),
    );
  }
  final ball = all((s) => s.e.ball == null ? null : (s.e.ball! ? 100.0 : 0.0));
  if (ball.isNotEmpty && perDay) {
    out.add(
      ProgressChart(
        'strike',
        'Ball strikes',
        '%',
        points((s) => s.e.ball == null ? null : (s.e.ball! ? 100.0 : 0.0)),
        '${ball.where((b) => b > 0).length} of ${ball.length} swings hit something (a ball or a tee); the rest were air swings.',
        percent: true,
      ),
    );
  }
  return out;
}
