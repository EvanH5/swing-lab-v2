// The contact map: the printed head's face, seen straight on, with where each hit met it (logic/strike.dart).
// The picture is a render of the head's CAD to scale (assets/README.md), so a millimetre on the face is one on the map.
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../data/swing_store.dart';
import '../logic/strike.dart';
import 'shell.dart';
import 'tokens.dart';
import 'widgets.dart';

// the picture in mm, and the middle of the face in it
const _wide = 122.0, _tall = 75.0, _midX = 48.0, _midY = 46.0;

class FaceHit {
  final double toe, high;
  final bool tee;
  final bool shaky; // the club is less sure of it: drawn faint
  final int? n; // the swing's number, written in the dot
  const FaceHit(this.toe, this.high, {this.tee = false, this.shaky = false, this.n});
}

/// [hits]: small dots, or with [one] a single spot, larger, and round it the area it may really be in ([pm]: mm toward the toe and up). [onTap]: which one was tapped.
class FaceMap extends StatelessWidget {
  final List<FaceHit> hits;
  final bool one;
  final (double, double)? pm;
  final String label;
  final ValueChanged<int>? onTap;
  const FaceMap({super.key, required this.hits, required this.label, this.one = false, this.pm, this.onTap});

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Semantics(
      container: true,
      image: true,
      label: label,
      child: ExcludeSemantics(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 560),
            child: Column(
              children: [
                AspectRatio(
                  aspectRatio: _wide / _tall,
                  child: LayoutBuilder(
                    builder: (context, box) {
                      final mm = box.maxWidth / _wide;
                      return GestureDetector(
                        onTapUp: onTap == null
                            ? null
                            : (d) {
                                int? best;
                                var near = 26.0; // a finger's width
                                for (final (i, p) in hits.indexed) {
                                  final off = (_at(p, mm) - d.localPosition).distance;
                                  if (off < near) (best, near) = (i, off);
                                }
                                if (best != null) onTap!(best);
                              },
                        child: Stack(
                          fit: StackFit.expand,
                          children: [
                            Image.asset(
                              'assets/face/face_${t.night ? 'night' : 'day'}.webp',
                              fit: BoxFit.fill,
                              gaplessPlayback: true,
                              filterQuality: FilterQuality.medium,
                            ),
                            CustomPaint(painter: _Hits(hits, one, pm, t, MediaQuery.textScalerOf(context))),
                          ],
                        ),
                      );
                    },
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(4, 0, 4, 0),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text('Toe', style: t.quiet(13)),
                      Text('Heel', style: t.quiet(13)),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// The face to put a mark on: a tap (or a finger dragged) gives the spot in mm from the middle.
class FacePick extends StatelessWidget {
  final (double, double)? spot; // toe, high
  final void Function(double toe, double high) onPick;
  const FacePick({super.key, required this.spot, required this.onPick});

  static (double, double) _onPicture(double toe, double high) =>
      (toe.clamp(_midX - _wide, _midX).roundToDouble(), high.clamp(_midY - _tall, _midY).roundToDouble());

  /// The spot moved by so many mm: a finger covers what it taps, so the last mm are done with buttons.
  static (double, double) moved((double, double) spot, double toe, double high) =>
      _onPicture(spot.$1 + toe, spot.$2 + high);

  @override
  Widget build(BuildContext context) => Center(
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 560),
      child: LayoutBuilder(
        builder: (context, box) {
          final mm = box.maxWidth / _wide;
          void at(Offset o) {
            final (toe, high) = _onPicture(_midX - o.dx / mm, _midY - o.dy / mm);
            onPick(toe, high);
          }

          return GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTapDown: (d) => at(d.localPosition),
            onHorizontalDragUpdate: (d) => at(d.localPosition),
            child: FaceMap(
              hits: [if (spot != null) FaceHit(spot!.$1, spot!.$2)],
              label: 'The clubface. Tap where the marker print is.',
            ),
          );
        },
      ),
    ),
  );
}

Offset _at(FaceHit p, double mm) => Offset((_midX - p.toe) * mm, (_midY - p.high) * mm);

class _Hits extends CustomPainter {
  final List<FaceHit> hits;
  final bool one;
  final (double, double)? pm;
  final SL t;
  final TextScaler scaler;
  _Hits(this.hits, this.one, this.pm, this.t, this.scaler);

  @override
  void paint(Canvas c, Size s) {
    final mm = s.width / _wide;
    // the middle of the face: a light cross with a dark edge, to show on the steel and in the grooves
    final mid = const FaceHit(0, 0);
    for (final (color, w) in [(const Color(0x99000000), 3.6), (Colors.white, 1.6)]) {
      final p = Paint()
        ..color = color
        ..strokeWidth = w
        ..strokeCap = StrokeCap.round;
      final o = _at(mid, mm);
      c.drawLine(o - Offset(4 * mm, 0), o + Offset(4 * mm, 0), p);
      c.drawLine(o - Offset(0, 4 * mm), o + Offset(0, 4 * mm), p);
    }
    final r = one ? 3.6 * mm : math.max(8.0, 2.7 * mm);
    final edge = Paint()
      ..color = t.night ? const Color(0xFF14110A) : Colors.white
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.6;
    for (final h in hits) {
      final o = _at(h, mm);
      if (pm case (final toe, final high)) {
        final area = Rect.fromCenter(center: o, width: 2 * toe * mm, height: 2 * high * mm);
        c.drawOval(area, Paint()..color = t.pop.withValues(alpha: 0.22));
        c.drawOval(
          area,
          Paint()
            ..color = t.pop.withValues(alpha: 0.7)
            ..style = PaintingStyle.stroke
            ..strokeWidth = 1,
        );
      }
      if (h.tee) {
        // a ring: dark or light edge outside, the color inside
        c.drawCircle(o, r, Paint()..color = t.night ? const Color(0xB314110A) : const Color(0xB3FFFFFF));
        c.drawCircle(
          o,
          r - 1.2,
          Paint()
            ..color = t.pop
            ..style = PaintingStyle.stroke
            ..strokeWidth = 2.4,
        );
      } else {
        // (faint: the paler color all through, so that its number still reads)
        c.drawCircle(o, r, Paint()..color = h.shaky ? Color.lerp(t.pop, t.bg, 0.55)! : t.pop);
        c.drawCircle(o, r, edge);
      }
      if (h.n != null) {
        final tp = TextPainter(
          text: TextSpan(
            text: '${h.n}',
            style: t.text(
              r * (h.n! > 9 ? 1.0 : 1.2),
              color: h.tee
                  ? t.pop
                  : h.shaky
                  ? t.ink
                  : t.popInk,
              weight: FontWeight.w700,
              height: 1,
            ),
          ),
          textDirection: TextDirection.ltr,
        )..layout();
        tp.paint(c, o - Offset(tp.width / 2, tp.height / 2));
      }
    }
  }

  @override
  bool shouldRepaint(covariant _Hits o) => o.hits != hits || o.t != t || o.pm != pm || o.one != one;
}

/// Builds with the contacts of [swings] (in their order), or null while they are being worked out.
class StrikesOf extends StatefulWidget {
  final AppModel model;
  final List<SwingEntry> swings;
  final Widget Function(BuildContext context, List<Strike>? strikes) builder;
  const StrikesOf({super.key, required this.model, required this.swings, required this.builder});
  @override
  State<StrikesOf> createState() => _StrikesOfState();
}

class _StrikesOfState extends State<StrikesOf> {
  List<Strike>? now;
  int asked = 0;

  @override
  void initState() {
    super.initState();
    _ask();
  }

  @override
  void didUpdateWidget(StrikesOf old) {
    super.didUpdateWidget(old);
    final a = old.swings, b = widget.swings;
    var same = a.length == b.length;
    for (var i = 0; same && i < a.length; i++) {
      same = identical(a[i], b[i]);
    }
    if (!same) _ask();
  }

  Future<void> _ask() async {
    final mine = ++asked, all = widget.model.strikes;
    final known = [for (final e in widget.swings) all.known(e)];
    if (!known.contains(null)) {
      now = known.cast<Strike>();
      return;
    }
    now = null;
    List<Strike> got;
    try {
      got = await all.ofAll(widget.swings);
    } catch (_) {
      got = [for (final _ in widget.swings) const Strike(why: "the recording can't be read")];
    }
    if (mounted && mine == asked) setState(() => now = got);
  }

  @override
  Widget build(BuildContext context) => widget.builder(context, now);
}

/// Where one swing met the ball or the tee: the map, how far from the middle, and what the hit did to the face.
class ContactOne extends StatelessWidget {
  final Strike? strike;

  /// Only the map and the words (Today).
  final bool brief;
  const ContactOne(this.strike, {super.key, this.brief = false});

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), s = strike;
    if (s == null) return Text('Reading the hit…', style: t.quiet(15.5));
    if (s.hit == false) return Text('Nothing was hit on this swing.', style: t.quiet(15.5));
    if (!s.placed) {
      return Text(
        s.hit == null ? "Can't tell whether this swing hit anything." : 'Something was hit, but not where: ${s.why}.',
        style: t.quiet(15.5),
      );
    }
    final words = spotWords(s.toe!, s.high!);
    final within = s.sure ? '±${math.max(s.pmToe, s.pmHigh).toStringAsFixed(0)} mm' : 'less sure than usual';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(strikeVerdict(s.offMiddle), style: t.text(18, weight: FontWeight.w600)),
        const SizedBox(height: 12),
        FaceMap(
          hits: [FaceHit(s.toe!, s.high!, tee: s.what == 'tee', shaky: !s.sure)],
          one: true,
          pm: s.sure ? (s.pmToe, s.pmHigh) : null,
          label: 'The clubface. The hit was $words.',
        ),
        const SizedBox(height: 14),
        if (brief)
          Text('${words[0].toUpperCase()}${words.substring(1)} (estimate, $within).', style: t.quiet(15))
        else if (s.jolt) ...[
          Facts(size: 36, [
            (s.offMiddle.toStringAsFixed(0), 'mm', 'from the middle'),
            (s.toe!.abs().toStringAsFixed(0), 'mm', s.toe! < 0 ? 'toward the heel' : 'toward the toe'),
            (s.high!.abs().toStringAsFixed(0), 'mm', s.high! < 0 ? 'low' : 'high'),
          ]),
          const SizedBox(height: 14),
          if (s.missed) ...[
            Text('The club itself missed this hit. The recording shows it.', style: t.text(15.5)),
            const SizedBox(height: 8),
          ],
          Text(
            'An estimate from the jolt the 320 g sensor felt. '
            '${s.sure ? 'The shaded area is how far off it may be: ±${s.pmToe.toStringAsFixed(0)} mm toward toe or heel, '
                      '±${s.pmHigh.toStringAsFixed(0)} mm up or down.' : "This one is less sure: the jolt doesn't look much like the model's."}'
            ' On 40 marked hits it was typically 6 to 9 mm off; low hits often read too close to the middle.',
            style: t.quiet(14),
          ),
        ] else ...[
          Facts(size: 36, [
            (s.offMiddle.toStringAsFixed(0), 'mm', 'from the middle'),
            (
              s.opened!.abs().toStringAsFixed(1),
              openWords(s.opened!).replaceFirst(RegExp(r'^[\d.]+'), ''),
              'the hit turned the face',
            ),
            (
              switch (s.what) {
                'foam' => 'Ball',
                'tee' => 'Tee',
                _ => '–',
              },
              '',
              s.what == null ? 'ball or tee: can\'t tell' : 'by how heavy it felt',
            ),
          ]),
          const SizedBox(height: 14),
          Text(
            '${words[0].toUpperCase()}${words.substring(1)}. The same hit in the middle would have turned the face ${openWords(s.openedMiddle!)}.',
            style: t.text(15.5),
          ),
          const SizedBox(height: 8),
          Text(
            'Worked out from how the hit twisted the head. The pale circle is how far off it may be: '
            '±${strikePm.toStringAsFixed(0)} mm in simulated hits. No real hit has checked it yet.',
            style: t.quiet(14),
          ),
        ],
      ],
    );
  }
}

/// A practice day's hits on one face; nothing at all when none could be placed.
class ContactDay extends StatelessWidget {
  final List<Strike>? strikes;

  /// The swings' numbers, in the strikes' order.
  final List<int> numbers;
  final ValueChanged<int> onOpen;
  const ContactDay({super.key, required this.strikes, required this.numbers, required this.onOpen});

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), all = strikes, p = all == null ? null : StrikePattern.of(all);
    if (p == null) return const SizedBox.shrink();
    final at = [
      for (final (i, s) in all!.indexed)
        if (s.placed) i,
    ];
    final mean = spotWords(p.toe, p.high);
    final felt = [
      if (p.balls > 0) '${count(p.balls, 'ball')} (filled)',
      if (p.tees > 0) '${count(p.tees, 'tee')} (rings)',
      if (p.either > 0) '${p.either} that could be either',
    ].join(', ');
    return Band(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const BandTitle('Where you hit it'),
          Text(
            p.hits > 2
                ? 'On average $mean, and two of three within ${p.within.toStringAsFixed(0)} mm of that.'
                : '${count(p.hits, 'hit')} so far. Three or more show a pattern.',
            style: t.text(18, weight: FontWeight.w500),
          ),
          const SizedBox(height: 14),
          FaceMap(
            hits: [
              for (final i in at)
                FaceHit(
                  all[i].toe!,
                  all[i].high!,
                  tee: all[i].what == 'tee',
                  shaky: !all[i].sure,
                  n: at.length > 16 ? null : numbers[i],
                ),
            ],
            label: 'The clubface with ${count(p.hits, 'hit')}, on average $mean',
            onTap: (k) => onOpen(at[k]),
          ),
          const SizedBox(height: 14),
          Text(
            '${p.solid} of ${p.hits} solid, within ${solidMm.toStringAsFixed(0)} mm of the middle.'
            '${p.opened == null ? '' : ' The ball turned the face ${openWords(p.opened!)} on average; hits in the middle would give ${openWords(p.openedMiddle!)}.'}',
            style: t.text(15.5, weight: FontWeight.w600),
          ),
          const SizedBox(height: 8),
          Text(
            '${felt.isEmpty ? '' : 'By how heavy each hit felt: $felt. '}'
            '${p.jolts == 0 ? '' : '${p.jolts == p.hits
                          ? 'These spots are estimates'
                          : p.jolts == 1
                          ? 'One spot is an estimate'
                          : '${p.jolts} spots are estimates'} from the jolt the 320 g sensor felt. '
                      '${p.shaky == 0 ? '' : 'The club is less sure of the ${p.shaky} faint ${p.shaky == 1 ? 'one' : 'ones'}. '}'
                      'On 40 marked hits they were typically 6 to 9 mm off; low hits often read too close to the middle.'}'
            '${p.lost > 0 ? ' ${count(p.lost, 'more hit')} couldn\'t be placed.' : ''}'
            ' Tap a hit to open its swing.'
            '${p.jolts == p.hits ? '' : ' ${p.jolts == 0 ? 'Good' : 'The other spots are good'} to about ${strikePm.toStringAsFixed(0)} mm in simulated hits; no real hit has checked it yet.'}',
            style: t.quiet(14),
          ),
        ],
      ),
    );
  }
}
