// Progress: club speed, face, tempo or strikes over the practice days (or the last 30 swings one by one) against the goal,
// one large chart at a time, for every club or one, then the practice days. A tap on the chart reads a point; from there
// its day or swing opens. The rules are in logic/progress.dart.
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../../logic/days.dart';
import '../../logic/goals.dart';
import '../../logic/progress.dart';
import '../icons.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';
import 'day_page.dart';
import 'swing_page.dart';

class ProgressPage extends StatefulWidget {
  final AppModel model;
  const ProgressPage({super.key, required this.model});
  @override
  State<ProgressPage> createState() => _ProgressPageState();
}

class _ProgressPageState extends State<ProgressPage> {
  String? range; // null until picked: practice days once there are a few, single swings before that
  String club = '', metricKey = 'speed';
  String? point; // the one read out (its swing or day, see _id); null: the latest

  /// Another chart: read out its latest point.
  void _pick(VoidCallback change) => setState(() {
    change();
    point = null;
  });

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.model.changes,
    builder: (context, _) {
      final m = widget.model, g = m.prefs.goals;
      final all = numbered(m.link.store), clubs = clubsOf(all);
      if (all.isEmpty) return const PageList(children: [PageHead('Progress', lede: 'No swings on this phone yet.')]);
      final picked = clubs.contains(club) ? club : '';
      final r = range ?? (all.map((s) => s.day).toSet().length < 3 ? 'swings' : 'all');
      final swings = inRange(all, club: picked, range: r), days = daySummaries(swings, g), perDay = r != 'swings';
      final charts = progressCharts(swings, g, perDay: perDay);
      final c = charts.where((c) => c.key == metricKey).firstOrNull ?? charts.firstOrNull;
      return PageList(
        children: [
          PageHead(
            'Progress',
            lede: '${count(days.length, 'practice day')}, ${count(swings.length, 'swing')}',
            child: Builder(
              builder: (context) => Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (charts.isNotEmpty)
                    Seg(
                      items: [for (final c in charts) (c.key, _short[c.key] ?? c.title)],
                      value: c!.key,
                      onChanged: (v) => _pick(() => metricKey = v),
                    ),
                  if (c == null)
                    Text('No swings in this range. Pick All or another club.', style: SL.of(context).text(16))
                  else
                    _BigChart(
                      c,
                      point: point,
                      onPoint: (i) => setState(() => point = _id(c.points[i])),
                      onOpen: (p) =>
                          p.swing != null ? openSwing(context, m, p.swing!) : openDay(context, m, p.day, club: picked),
                    ),
                ],
              ),
            ),
          ),
          Band(
            sand: true,
            padding: const EdgeInsets.fromLTRB(edge, 14, edge, 18),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Seg(items: progressRanges, value: r, onChanged: (v) => _pick(() => range = v)),
                if (clubs.length > 1) ...[
                  const SizedBox(height: 10),
                  ClubFilter(clubs: clubs, value: picked, onChanged: (c) => _pick(() => club = c)),
                ],
              ],
            ),
          ),
          if (days.isNotEmpty)
            _Days(
              days: days,
              onOpen: (d) => openDay(context, m, d, club: picked),
            ),
        ],
      );
    },
  );
}

String _id(ProgressPoint p) => p.swing?.e.file ?? p.day;

const _short = {'speed': 'Speed', 'face': 'Face', 'tempo': 'Tempo', 'strike': 'Strikes'};

String _value(ProgressChart c, double v) => switch (c.key) {
  'face' =>
    '${f1(v.abs())}°${v.abs() < 0.05
        ? ' square'
        : v > 0
        ? ' closed'
        : ' open'}',
  'tempo' => '${f2(v)} to 1',
  'strike' => '${f0(v)} %',
  _ => '${f1(v)} mph',
};

class _Days extends StatelessWidget {
  final List<DaySummary> days;
  final ValueChanged<String> onOpen;
  const _Days({required this.days, required this.onOpen});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Band(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const BandTitle('Practice days'),
          for (final d in days)
            Tappable(
              onTap: () => onOpen(d.day),
              child: Container(
                padding: const EdgeInsets.symmetric(vertical: 12),
                decoration: BoxDecoration(
                  border: Border(top: BorderSide(color: t.line)),
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(dayTitle(d.day), style: t.text(16, weight: FontWeight.w600)),
                          Text('${d.onGoalN} of ${d.swings.length} on goal, tempo ${f2(d.tempo)}', style: t.quiet(14)),
                        ],
                      ),
                    ),
                    const SizedBox(width: 8),
                    BigNumber(f1(d.speed), unit: d.speed == null ? '' : 'mph', size: 26),
                    const SizedBox(width: 6),
                    SLIconView(SLIcon.chevron, color: t.muted, size: 16),
                  ],
                ),
              ),
            ),
          const SizedBox(height: 12),
          Text('All numbers are estimates until a reference session checks them.', style: t.quiet(14)),
        ],
      ),
    );
  }
}

class _BigChart extends StatelessWidget {
  final ProgressChart c;
  final String? point;
  final ValueChanged<int> onPoint;
  final ValueChanged<ProgressPoint> onOpen;
  const _BigChart(this.c, {required this.point, required this.onPoint, required this.onOpen});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), n = c.points.length;
    final found = c.points.indexWhere((p) => _id(p) == point), at = found < 0 ? n - 1 : found, p = c.points[at];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SizedBox(height: 14),
        MergeSemantics(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              BigNumber(_value(c, p.value).split(RegExp(r'(?<=\d)(?=[ °])')).first, unit: _unit(p.value), size: 76),
              const SizedBox(height: 4),
              Text(p.swing != null ? p.label : '${p.label}, average of ${count(p.n, 'swing')}', style: t.quiet(15.5)),
            ],
          ),
        ),
        SLLink(p.swing != null ? 'Open this swing' : 'Open this day', onTap: () => onOpen(p)),
        const SizedBox(height: 4),
        Semantics(
          container: true,
          label: '${c.title} chart, ${count(n, 'point')}',
          child: LayoutBuilder(
            builder: (context, box) {
              void pick(Offset o) {
                final i = nearestPoint(n, box.maxWidth, o.dx);
                if (i != null && i != at) onPoint(i);
              }

              return GestureDetector(
                behavior: HitTestBehavior.opaque,
                onTapUp: (d) => pick(d.localPosition),
                onHorizontalDragUpdate: (d) => pick(d.localPosition),
                child: CustomPaint(size: Size(box.maxWidth, 230), painter: _Chart(c, t, at)),
              );
            },
          ),
        ),
        const SizedBox(height: 10),
        Text(
          '${c.summary}${c.band == null ? '' : ' The shaded band is your goal.'}'
          '${c.points.any((p) => p.each.length > 1) && !c.percent ? ' Faint dots are single swings.' : ''}',
          style: t.quiet(14.5),
        ),
      ],
    );
  }

  String _unit(double v) => _value(c, v).replaceFirst(RegExp(r'^[\d.]+ ?'), '');
}

const _left = 34.0, _right = 12.0, _top = 10.0, _bottom = 24.0;

double _x(int i, int n, double width) =>
    n == 1 ? (_left + width - _right) / 2 : _left + 10 + i / (n - 1) * (width - _left - _right - 10);

/// The point a tap at [dx] means: the closest one, within a finger's width.
int? nearestPoint(int n, double width, double dx) {
  int? best;
  for (var i = 0; i < n; i++) {
    final d = (_x(i, n, width) - dx).abs();
    if (d <= 24 && (best == null || d < (_x(best, n, width) - dx).abs())) best = i;
  }
  return best;
}

class _Chart extends CustomPainter {
  final ProgressChart c;
  final SL t;
  final int at;
  _Chart(this.c, this.t, this.at);

  @override
  void paint(Canvas cv, Size s) {
    final pts = c.points, band = c.band;
    if (pts.isEmpty) return;
    final dots = !c.percent;
    final xs = [
      for (final p in pts) ...[p.value, if (dots) ...p.each],
      if (band != null) band.$1,
      if (band?.$2 != null) band!.$2!,
    ];
    var lo = xs.reduce(math.min), hi = xs.reduce(math.max);
    final pad = (hi - lo) < 1e-6 ? (hi.abs() * 0.1).clamp(0.5, double.infinity) : (hi - lo) * 0.08;
    lo -= pad;
    hi += pad;
    if (c.percent) (lo, hi) = (0, 100);
    final plot = Rect.fromLTRB(_left, _top, s.width - _right, s.height - _bottom);
    double y(double v) => plot.bottom - (v - lo) / (hi - lo) * plot.height;
    double x(int i) => _x(i, pts.length, s.width);
    final tp = TextPainter(textDirection: TextDirection.ltr);
    void text(String v, Offset Function(Size) at) {
      tp.text = TextSpan(text: v, style: t.quiet(12));
      tp.layout();
      tp.paint(cv, at(tp.size));
    }

    if (band != null) {
      final top = band.$2 == null ? plot.top : y(band.$2!);
      cv.drawRect(Rect.fromLTRB(plot.left, top, plot.right, y(band.$1)), Paint()..color = t.phaseBack);
    }
    // round numbers up the side
    final step = _step((hi - lo) / 4);
    for (var v = (lo / step).ceil() * step; v <= hi + 1e-9; v += step) {
      cv.drawLine(Offset(plot.left, y(v)), Offset(plot.right, y(v)), Paint()..color = t.grid);
      text(
        v.abs() < 1e-9
            ? '0'
            : v.toStringAsFixed(
                step >= 1
                    ? 0
                    : step >= 0.1
                    ? 1
                    : 2,
              ),
        (z) => Offset(plot.left - 6 - z.width, y(v) - z.height / 2),
      );
    }
    cv.drawLine(
      Offset(x(at), plot.top),
      Offset(x(at), plot.bottom),
      Paint()
        ..color = t.muted.withValues(alpha: 0.7)
        ..strokeWidth = 1.2,
    );
    if (dots) {
      for (final (i, p) in pts.indexed) {
        if (p.each.length < 2) continue;
        for (final v in p.each) {
          cv.drawCircle(Offset(x(i), y(v)), 2.6, Paint()..color = t.muted.withValues(alpha: 0.5));
        }
      }
    }
    final path = Path();
    for (final (i, p) in pts.indexed) {
      i == 0 ? path.moveTo(x(i), y(p.value)) : path.lineTo(x(i), y(p.value));
    }
    cv.drawPath(
      path,
      Paint()
        ..color = t.curve
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.2
        ..strokeJoin = StrokeJoin.round,
    );
    for (final (i, p) in pts.indexed) {
      final o = Offset(x(i), y(p.value)), r = i == at ? 7.0 : (pts.length > 20 ? 3.4 : 4.6);
      cv.drawCircle(o, r + 2, Paint()..color = t.bg);
      cv.drawCircle(o, r, Paint()..color = i == at ? t.pop : t.curve);
    }
    // the days underneath: first, middle, last (each day once)
    final marks = {0, if (pts.length > 4) pts.length ~/ 2, pts.length - 1};
    String? said;
    for (final i in marks) {
      final d = shortDay(pts[i].day);
      if (d == said) continue;
      said = d;
      text(d, (z) => Offset((x(i) - z.width / 2).clamp(0, s.width - z.width), plot.bottom + 7));
    }
  }

  /// 1, 2 or 5 times a power of ten, at least [v].
  static double _step(double v) {
    final p = math.pow(10, (math.log(v) / math.ln10).floor()).toDouble();
    return [1, 2, 5, 10].map((k) => k * p).firstWhere((s) => s >= v * 0.999);
  }

  @override
  bool shouldRepaint(covariant _Chart o) => o.c != c || o.t != t || o.at != at;
}
