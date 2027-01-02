// The drawings that explain the numbers, after the website's ui/gauges.js, calendar.js and scorecard.js: the face from
// above, the tempo as two bars, a day's swings as a fan of face directions, the practice calendar, the scorecard.
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../data/swing_store.dart';
import '../logic/days.dart';
import '../logic/goals.dart';
import '../logic/progress.dart';
import '../logic/strike.dart';
import '../logic/swing_path.dart';
import 'tokens.dart';
import 'widgets.dart';

/// Angles of the face are drawn this many times larger than they were, or they wouldn't show.
const _times = 6.0;

/// The angle as drawn: it stops at [most], but never inside a goal of ±[tol] that it missed.
double _shown(double face, double most, double tol) {
  final m = math.max(most, tol + 1);
  return face.clamp(-m, m);
}

/// A point on a circle: degrees, 0 = up, clockwise.
Offset _on(Offset c, double r, double deg) =>
    c + Offset(r * math.sin(deg * math.pi / 180), -r * math.cos(deg * math.pi / 180));

void _dashed(Canvas c, Offset a, Offset b, Paint p) {
  final d = b - a, n = d.distance / 9;
  for (var i = 0.0; i < n; i++) {
    c.drawLine(a + d * (i / n), a + d * (math.min(n, i + 0.45) / n), p);
  }
}

void _word(Canvas c, String s, Offset at, TextStyle style, {double align = 0.5}) {
  final p = TextPainter(
    text: TextSpan(text: s, style: style),
    textDirection: TextDirection.ltr,
  )..layout();
  p.paint(c, at - Offset(p.width * align, p.height / 2));
}

class _Paint extends CustomPainter {
  final void Function(Canvas c, Size s) draw;
  final List<Object?> on;
  const _Paint(this.on, this.draw);
  @override
  void paint(Canvas c, Size s) => draw(c, s);
  @override
  bool shouldRepaint(_Paint o) {
    for (var i = 0; i < on.length; i++) {
      if (o.on[i] != on[i]) return true;
    }
    return false;
  }
}

/// The clubhead from above with the target straight up: closed (+) turns it left. The colored slice is how far it is turned,
/// drawn 4 times larger; the side it turned to is named in bold; the green ticks are the goal.
class FaceFromAbove extends StatelessWidget {
  final double face, tol;
  const FaceFromAbove(this.face, this.tol, {super.key});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), word = faceWord(face);
    return Semantics(
      label:
          'The clubhead from above, ${word == 'square' ? 'square' : '${face.abs().toStringAsFixed(1)} degrees $word'}',
      child: SizedBox(
        height: 220,
        width: double.infinity,
        child: CustomPaint(
          painter: _Paint([face, tol, t], (c, s) {
            const times = 4.0;
            final foot = Offset(s.width / 2, s.height - 36), r = s.height - 62;
            final turn = -face.clamp(-15.0, 15.0) * times;
            c.drawPath(
              Path()
                ..moveTo(foot.dx, foot.dy)
                ..arcTo(
                  Rect.fromCircle(center: foot, radius: r - 16),
                  (math.min(0, turn) - 90) * math.pi / 180,
                  turn.abs() * math.pi / 180,
                  false,
                )
                ..close(),
              Paint()..color = t.pop.withValues(alpha: 0.3),
            );
            _dashed(
              c,
              foot,
              foot - Offset(0, r + 4),
              Paint()
                ..color = t.muted
                ..strokeWidth = 1.4,
            );
            _word(c, 'target', foot - Offset(0, r + 15), t.quiet(13));
            for (final a in [-tol * times, tol * times]) {
              c.drawLine(
                _on(foot, r - 8, a),
                _on(foot, r + 5, a),
                Paint()
                  ..color = t.good
                  ..strokeWidth = 3,
              );
            }
            for (final (w, x, text) in [('closed', -1, '‹ closed'), ('open', 1, 'open ›')]) {
              final it = w == word;
              _word(
                c,
                text,
                Offset(foot.dx + x * math.min(s.width / 2 - 4, r + 6), foot.dy - r * 0.36),
                it ? t.text(19, weight: FontWeight.w800) : t.quiet(15),
                align: x < 0 ? 0 : 1,
              );
            }
            c.save();
            c.translate(foot.dx, foot.dy);
            c.rotate(turn * math.pi / 180);
            final aim = Paint()
              ..color = t.pop
              ..strokeWidth = 3.4
              ..strokeCap = StrokeCap.round;
            c.drawLine(const Offset(0, -16), Offset(0, -r + 16), aim);
            c.drawPath(
              Path()
                ..moveTo(-9, -r + 17)
                ..lineTo(0, -r)
                ..lineTo(9, -r + 17)
                ..close(),
              Paint()..color = t.pop,
            );
            // the head from above: the face in color, thicker toward the toe, the hosel at the heel: the right-handed player stands on the left
            final head = Path()
              ..moveTo(68, -11)
              ..lineTo(-52, -11)
              ..quadraticBezierTo(-66, -11, -66, 0)
              ..quadraticBezierTo(-66, 9, -52, 10)
              ..lineTo(46, 18)
              ..quadraticBezierTo(76, 19, 76, 3)
              ..quadraticBezierTo(76, -11, 68, -11)
              ..close();
            c.drawPath(head, Paint()..color = t.ink);
            c.drawLine(const Offset(69, -11), const Offset(-52, -11), aim);
            c.drawCircle(const Offset(-57, 0), 10, Paint()..color = t.muted);
            c.drawCircle(const Offset(-57, 0), 6, Paint()..color = t.ink);
            c.restore();
          }),
        ),
      ),
    );
  }
}

/// The backswing and the downswing to scale, and where they would meet at the goal.
class TempoBars extends StatelessWidget {
  final double back, down;
  final Goals goals;
  const TempoBars(this.back, this.down, this.goals, {super.key});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), style = t.quiet(13);
    return ExcludeSemantics(
      child: Column(
        children: [
          SizedBox(
            height: 64,
            width: double.infinity,
            child: CustomPaint(
              painter: _Paint([back, down, goals.tempoRatio, goals.tempoTolPct, t], (c, s) {
                final b = back / (back + down) * s.width;
                double at(double r) => r / (r + 1) * s.width;
                final lo = at(goals.tempoRatio * (1 - goals.tempoTolPct / 100)),
                    hi = at(goals.tempoRatio * (1 + goals.tempoTolPct / 100));
                RRect bar(double x0, double x1) => RRect.fromLTRBR(x0, 0, x1, 30, const Radius.circular(4));
                c.drawRRect(bar(0, b - 1.5), Paint()..color = t.backSolid);
                c.drawRRect(bar(b + 1.5, s.width), Paint()..color = t.downSolid);
                c.drawPath(
                  Path()
                    ..moveTo(lo, 35)
                    ..lineTo(lo, 41)
                    ..lineTo(hi, 41)
                    ..lineTo(hi, 35),
                  Paint()
                    ..color = t.ink
                    ..style = PaintingStyle.stroke
                    ..strokeWidth = 1.8,
                );
                _word(c, 'goal', Offset((lo + hi) / 2, 51), style);
              }),
            ),
          ),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text('back ${f0(back)} ms', style: style),
              Text('down ${f0(down)} ms', style: style),
            ],
          ),
        ],
      ),
    );
  }
}

/// The day from above: a line per swing, pointing where the face pointed (6 times the real angle), longer when faster.
class FaceFan extends StatelessWidget {
  final List<DaySwing> swings;
  final Goals goals;
  final ValueChanged<DaySwing> onOpen;
  const FaceFan({super.key, required this.swings, required this.goals, required this.onOpen});

  /// Some swing's face was too far off to draw in full.
  static bool cuts(List<DaySwing> swings, double tol) =>
      swings.any((s) => (s.e.faceDeg ?? 0).abs() > math.max(10, tol + 1));

  static bool shows(List<DaySwing> swings) =>
      swings.where((s) => s.e.speedMph != null && s.e.faceDeg != null).length > 1;

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), tol = goals.faceTolDeg;
    final list = swings.where((s) => s.e.speedMph != null && s.e.faceDeg != null).toList();
    final sp = [for (final s in list) s.e.speedMph!], lowest = sp.reduce(math.min), highest = sp.reduce(math.max);
    final step = highest - lowest > 12 ? 5.0 : 2.0;
    final lo = ((lowest - step * 0.6) / step).floor() * step,
        hi = math.max(lo + 3 * step, ((highest + 0.1) / step).ceil() * step);
    final many = list.length > 14;
    return Semantics(
      label: 'Face direction and club speed of ${count(list.length, 'swing')}, seen from above',
      child: LayoutBuilder(
        builder: (context, box) {
          final w = math.min(box.maxWidth, 520.0), size = Size(box.maxWidth, w * 0.86);
          final foot = Offset(size.width / 2, size.height - 14), full = size.height - 26;
          double r(double v) => full * (0.34 + 0.62 * (v - lo) / (hi - lo));
          final tips = [for (final s in list) _on(foot, r(s.e.speedMph!), -_shown(s.e.faceDeg!, 10, tol) * _times)];
          return GestureDetector(
            onTapUp: (d) {
              var best = 0;
              for (var i = 1; i < tips.length; i++) {
                if ((tips[i] - d.localPosition).distance < (tips[best] - d.localPosition).distance) best = i;
              }
              if ((tips[best] - d.localPosition).distance < 30) onOpen(list[best]);
            },
            child: CustomPaint(
              size: size,
              painter: _Paint([swings, tol, t, size], (c, s) {
                Path wedge(double rr, double a) => Path()
                  ..moveTo(foot.dx, foot.dy)
                  ..lineTo(_on(foot, rr, -a).dx, _on(foot, rr, -a).dy)
                  ..arcToPoint(_on(foot, rr, a), radius: Radius.circular(rr))
                  ..close();
                c.drawPath(wedge(full, tol * _times), Paint()..color = t.good.withValues(alpha: 0.2));
                final ring = Paint()
                  ..color = t.night ? t.line : t.muted.withValues(alpha: 0.3)
                  ..style = PaintingStyle.stroke
                  ..strokeWidth = 1.1;
                for (var v = lo; v <= hi; v += step) {
                  c.drawArc(
                    Rect.fromCircle(center: foot, radius: r(v)),
                    -126 * math.pi / 180,
                    72 * math.pi / 180,
                    false,
                    ring,
                  );
                  _word(
                    c,
                    v == lo ? '${f0(v)} mph' : f0(v),
                    _on(foot, r(v), 37) + const Offset(3, 3),
                    t.quiet(12),
                    align: 0,
                  );
                }
                _dashed(
                  c,
                  foot,
                  foot - Offset(0, full + 8),
                  Paint()
                    ..color = t.muted
                    ..strokeWidth = 1.4,
                );
                _word(c, 'closed', Offset(foot.dx - size.width * 0.36, foot.dy - 4), t.quiet(13));
                _word(c, 'open', Offset(foot.dx + size.width * 0.36, foot.dy - 4), t.quiet(13));
                Color color(int i) => list[i].e.faceDeg!.abs() <= tol ? t.backSolid : t.warn;
                for (var i = 0; i < list.length; i++) {
                  c.drawLine(
                    foot,
                    tips[i],
                    Paint()
                      ..color = color(i)
                      ..strokeWidth = many ? 2 : 3
                      ..strokeCap = StrokeCap.round,
                  );
                }
                for (var i = 0; i < list.length; i++) {
                  c.drawCircle(tips[i], many ? 5 : 11.5, Paint()..color = t.night ? t.bg : t.panel);
                  c.drawCircle(tips[i], many ? 4 : 10, Paint()..color = color(i));
                  if (!many) {
                    _word(
                      c,
                      '${list[i].n}',
                      tips[i],
                      t.text(12, color: t.night ? t.bg : Colors.white, weight: FontWeight.w700, height: 1),
                    );
                  }
                }
                c.drawCircle(foot, 6, Paint()..color = t.ink);
              }),
            ),
          );
        },
      ),
    );
  }
}

/// The practice calendar: a column per week, a dot per day, bigger with more swings, brighter with more of them on goal.
class PracticeCalendar extends StatelessWidget {
  final List<DaySummary> days;
  final ValueChanged<String> onOpen;
  final DateTime? now;
  const PracticeCalendar({super.key, required this.days, required this.onOpen, this.now});

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), today = now ?? DateTime.now();
    final by = {for (final d in days) d.day: d};
    final end = DateTime(today.year, today.month, today.day + 7 - today.weekday); // this week's Sunday
    final first = days.isEmpty ? today : DateTime.parse(days.last.day);
    final weeks = ((end.difference(first).inHours / 168).ceil() + 1).clamp(12, 16);
    final most = days.fold(1, (a, d) => math.max(a, d.swings.length));
    return LayoutBuilder(
      builder: (context, box) {
        const names = 34.0, head = 20.0;
        final cell = math.min(30.0, (box.maxWidth - names) / weeks), size = Size(names + cell * weeks, head + cell * 7);
        DateTime at(int w, int k) => DateTime(end.year, end.month, end.day - (weeks - 1 - w) * 7 - 6 + k);
        return Semantics(
          label:
              'Practice days in the last $weeks weeks: ${days.where((d) => d.day.compareTo(dayKey(at(0, 0))) >= 0).length}',
          child: GestureDetector(
            onTapUp: (d) {
              // the closest practice day under the finger
              String? best;
              var near = 24.0;
              for (var w = 0; w < weeks; w++) {
                for (var k = 0; k < 7; k++) {
                  final key = dayKey(at(w, k)),
                      off = (Offset(names + (w + 0.5) * cell, head + (k + 0.5) * cell) - d.localPosition).distance;
                  if (by.containsKey(key) && off < near) (best, near) = (key, off);
                }
              }
              if (best != null) onOpen(best);
            },
            child: CustomPaint(
              size: size,
              painter: _Paint([days, t, size, dayKey(today)], (c, s) {
                final small = t.quiet(12);
                for (final (k, name) in const [(0, 'Mon'), (2, 'Wed'), (4, 'Fri'), (6, 'Sun')]) {
                  _word(c, name, Offset(0, head + (k + 0.5) * cell), small, align: 0);
                }
                var month = 0;
                for (var w = 0; w < weeks; w++) {
                  final monday = at(w, 0);
                  if (monday.month != month && w < weeks - 1) {
                    month = monday.month;
                    _word(
                      c,
                      shortDay(dayKey(monday)).split(' ').first,
                      Offset(names + (w + 0.2) * cell, 7),
                      small,
                      align: 0,
                    );
                  }
                  for (var k = 0; k < 7; k++) {
                    final date = at(w, k),
                        o = Offset(names + (w + 0.5) * cell, head + (k + 0.5) * cell),
                        d = by[dayKey(date)];
                    if (d != null) {
                      final r = cell * 0.48 * (0.42 + 0.58 * math.sqrt(d.swings.length / most));
                      c.drawCircle(
                        o,
                        r,
                        Paint()..color = Color.lerp(t.brand2, t.good, 0.35 + 0.65 * d.onGoalN / d.swings.length)!,
                      );
                    } else if (!date.isAfter(today)) {
                      c.drawCircle(o, 1.6, Paint()..color = t.muted.withValues(alpha: 0.6));
                    }
                    if (dayKey(date) == dayKey(today)) {
                      c.drawCircle(
                        o,
                        cell * 0.5,
                        Paint()
                          ..color = t.ink
                          ..style = PaintingStyle.stroke
                          ..strokeWidth = 1.3,
                      );
                    }
                  }
                }
              }),
            ),
          ),
        );
      },
    );
  }
}

/// A day's swings as small bars: taller is faster, solid is on goal.
class SwingBars extends StatelessWidget {
  final List<SwingEntry> swings;
  final Goals goals;
  const SwingBars(this.swings, this.goals, {super.key});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    final v = [for (final e in swings) e.speedMph], all = v.whereType<double>().toList();
    if (all.isEmpty) return const SizedBox.shrink();
    final lo = all.reduce(math.min), hi = all.reduce(math.max);
    return ExcludeSemantics(
      child: CustomPaint(
        size: const Size(double.infinity, 26),
        painter: _Paint([swings, goals, t], (c, s) {
          final step = math.min(8.0, s.width / swings.length), w = math.max(1.2, step * 0.66);
          for (final (i, x) in v.indexed) {
            final h = s.height * (x == null ? 0.2 : 0.42 + 0.58 * (hi - lo < 1e-6 ? 0.5 : (x - lo) / (hi - lo)));
            c.drawRRect(
              RRect.fromLTRBR(i * step, s.height - h, i * step + w, s.height, Radius.circular(math.min(2, w / 3))),
              Paint()..color = onGoal(swings[i], goals) ? t.backSolid : t.muted.withValues(alpha: 0.38),
            );
          }
        }),
      ),
    );
  }
}

/// A practice day as a golf scorecard: a column per swing, six to a card, then the averages. As on a real card a circle
/// marks a good one (inside the goal) and a square a poor one (outside it). A column opens its swing.
class Scorecard extends StatelessWidget {
  final List<DaySwing> swings;
  final List<Strike>? strikes; // null: still being worked out
  final List<SwingPath>? paths; // the same
  final Goals goals;
  final ValueChanged<DaySwing> onOpen;
  const Scorecard({
    super.key,
    required this.swings,
    required this.strikes,
    this.paths,
    required this.goals,
    required this.onOpen,
  });

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    const per = 6;
    final edge = t.night ? t.line : t.brand;
    String mean(Iterable<double?> v, String Function(double?) f) => f(meanOf(v));
    final all = swings.map((s) => s.e);
    final placed = (strikes ?? const <Strike>[]).where((s) => s.placed).map((s) => s.offMiddle);
    SwingPath? pathAt(int i) => paths == null || paths![i].why != null ? null : paths![i];
    double? toPath(int i) => faceToPath(swings[i].e.faceDeg, pathAt(i));
    // a number without its sign, and the word that says which way
    (String, String) face(double? v) => v == null ? ('–', '') : (f1(v.abs()), faceWord(v));
    (String, String) path(double? v) => v == null ? ('–', '') : (f0(v.abs()), _inOut(v));
    (String, String) facePath(double? v) => v == null ? ('–', '') : (f0(v.abs()), faceWord(v, 0));
    final each = [for (var i = 0; i < swings.length; i++) i];
    final averages = [
      (mean(all.map((e) => e.speedMph), f1), ''),
      (mean(all.map((e) => e.tempoRatio), f2), ''),
      face(meanOf(all.map((e) => e.faceDeg))),
      path(meanOf(each.map((i) => pathAt(i)?.pathDeg))),
      facePath(meanOf(each.map(toPath))),
      (mean(placed, f0), ''),
    ];
    Widget cell(Widget child, {double height = 46, bool line = true, Color? color, bool left = false}) => Container(
      height: height,
      alignment: left ? Alignment.centerLeft : Alignment.center,
      padding: EdgeInsets.only(left: left ? 8 : 1.5, right: 1.5),
      decoration: BoxDecoration(
        color: color,
        border: line ? Border(top: BorderSide(color: t.line)) : null,
      ),
      child: FittedBox(fit: BoxFit.scaleDown, child: child),
    );
    Widget mark(String v, String? status) => Container(
      constraints: const BoxConstraints(minWidth: 36, minHeight: 28),
      padding: const EdgeInsets.symmetric(horizontal: 5),
      alignment: Alignment.center,
      decoration: status == null
          ? null
          : BoxDecoration(
              borderRadius: BorderRadius.circular(status == 'good' ? 99 : 0),
              border: Border.all(color: status == 'good' ? t.good : t.warn, width: 1.6),
            ),
      child: Text(v, style: t.text(14.5, weight: FontWeight.w600, height: 1.1)),
    );
    Widget said((String, String) v, String? status) => v.$2.isEmpty
        ? mark(v.$1, status)
        : Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              mark(v.$1, status),
              Text(v.$2, style: t.text(11.5, color: t.muted, height: 1.15)),
            ],
          );
    Widget headCell(String v) => cell(
      Text(
        v,
        style: t.text(15, color: t.onBrand, weight: FontWeight.w700),
      ),
      height: 36,
      line: false,
      color: t.night ? t.brand2 : t.brand,
    );
    Widget label(String a, String b) => Text.rich(
      TextSpan(
        children: [
          TextSpan(
            text: a,
            style: t.text(13.5, weight: FontWeight.w600, height: 1.15),
          ),
          TextSpan(
            text: '\n$b',
            style: t.text(11.5, color: t.muted, height: 1.15),
          ),
        ],
      ),
    );
    Widget column(DaySwing s, int i) {
      final e = s.e, k = strikes?[i];
      String st(String m) => metric(m, e, goals, const []).status ?? '';
      String? only(String m) => st(m).isEmpty ? null : st(m);
      final way = pathAt(i), fp = toPath(i);
      return Tappable(
        label:
            'Swing ${s.n}: ${e.speedMph == null ? 'no speed' : '${f1(e.speedMph)} miles per hour'}'
            ', tempo ${f2(e.tempoRatio)} to 1'
            '${e.faceDeg == null ? '' : ', face ${f1(e.faceDeg!.abs())}° ${faceWord(e.faceDeg!)}'}'
            '${way == null ? '' : ', path ${f0(way.pathDeg.abs())}° ${_inOut(way.pathDeg)}'}'
            '${fp == null ? '' : ', face to path ${f0(fp.abs())}° ${faceWord(fp, 0)}'}'
            '${k != null && k.placed ? ', hit ${spotWords(k.toe!, k.high!)}' : ''}, ${onGoal(e, goals) ? 'on goal' : 'off goal'}',
        onTap: () => onOpen(s),
        child: ExcludeSemantics(
          child: Column(
            children: [
              headCell('${s.n}'),
              cell(mark(f0(e.speedMph), only('speed'))),
              cell(mark(f1(e.tempoRatio), only('tempo'))),
              cell(said(face(e.faceDeg), only('face'))),
              cell(paths == null ? mark('', null) : said(path(pathAt(i)?.pathDeg), null)),
              cell(paths == null ? mark('', null) : said(facePath(toPath(i)), null)),
              cell(
                k == null
                    ? mark('', null)
                    : k.placed
                    ? mark(k.offMiddle.toStringAsFixed(0), k.solid ? 'good' : null)
                    : Text(
                        k.hit == false
                            ? 'air'
                            : k.hit == true
                            ? 'hit'
                            : '–',
                        style: t.quiet(13),
                      ),
              ),
            ],
          ),
        ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (var from = 0; from < swings.length; from += per)
          Container(
            margin: const EdgeInsets.only(bottom: 14),
            clipBehavior: Clip.antiAlias,
            foregroundDecoration: BoxDecoration(
              border: Border.all(color: edge, width: 1.6),
              borderRadius: BorderRadius.circular(8),
            ),
            decoration: BoxDecoration(color: t.panel, borderRadius: BorderRadius.circular(8)),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(
                  width: 64,
                  child: ExcludeSemantics(
                    child: Column(
                      children: [
                        cell(
                          Text(
                            'Swing',
                            style: t.text(14, color: t.onBrand, weight: FontWeight.w700),
                          ),
                          height: 36,
                          line: false,
                          left: true,
                          color: t.night ? t.brand2 : t.brand,
                        ),
                        for (final (a, b) in const [
                          ('Speed', 'mph'),
                          ('Tempo', 'to 1'),
                          ('Face', '° at impact'),
                          ('Path', '° of swing'),
                          ('Face', '° to path'),
                          ('Contact', 'mm off'),
                        ])
                          cell(label(a, b), left: true),
                      ],
                    ),
                  ),
                ),
                for (var i = from; i < from + per; i++)
                  Expanded(
                    child: i < swings.length
                        ? column(swings[i], i)
                        : Column(
                            children: [
                              headCell(''),
                              for (var k = 0; k < 6; k++)
                                cell(const SizedBox(), color: t.panel2.withValues(alpha: 0.6)),
                            ],
                          ),
                  ),
                SizedBox(
                  width: 46,
                  child: from + per < swings.length
                      ? Column(
                          children: [
                            headCell(''),
                            for (var k = 0; k < 6; k++) cell(const SizedBox(), color: t.panel2),
                          ],
                        )
                      : Semantics(
                          label:
                              'Averages: ${averages[0]} miles per hour, face ${averages[1]}°, tempo ${averages[2]} to 1',
                          child: ExcludeSemantics(
                            child: Column(
                              children: [
                                headCell('Avg'),
                                for (final a in averages)
                                  cell(
                                    Column(
                                      mainAxisSize: MainAxisSize.min,
                                      children: [
                                        Text(a.$1, style: t.text(14.5, weight: FontWeight.w700, height: 1.1)),
                                        if (a.$2.isNotEmpty)
                                          Text(a.$2, style: t.text(11.5, color: t.muted, height: 1.15)),
                                      ],
                                    ),
                                    color: t.panel2,
                                  ),
                              ],
                            ),
                          ),
                        ),
                ),
              ],
            ),
          ),
        Text(
          'A circle is inside your goal and a square is outside it. Contact is how far from the middle of the face you hit it, '
          'circled when solid (within ${solidMm.toStringAsFixed(0)} mm). All of it is estimated: path only to about ±4°, from 36 swings on video${(paths ?? const []).any((p) => p.video != null) ? ' (closer where the Mac read it from the swing\'s own video)' : ''}, '
          'and face to path to about ±$facePathPm°. Tap a column to open its swing.',
          style: t.quiet(14),
        ),
      ],
    );
  }
}

/// The way the club went, short enough for the scorecard.
String _inOut(double v) => v.round() == 0
    ? 'straight'
    : v > 0
    ? 'in-out'
    : 'out-in';
