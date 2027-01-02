// The clubhead's path on a swing's page: the way it went, seen from the front, and swing path, swing plane, angle of
// descent and low point.
import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/foundation.dart' show listEquals;
import 'package:material_ui/material_ui.dart';

import '../data/swing_store.dart';
import '../logic/swing_path.dart';
import 'shell.dart';
import 'tokens.dart';
import 'widgets.dart';

/// "in to out", "out to in" or "straight", as [deg] is shown (whole degrees).
String pathWords(double deg) => deg.round() == 0
    ? 'straight'
    : deg > 0
    ? 'in to out'
    : 'out to in';

class PathOne extends StatefulWidget {
  final AppModel model;
  final SwingEntry swing;
  const PathOne({super.key, required this.model, required this.swing});
  @override
  State<PathOne> createState() => _PathOneState();
}

class _PathOneState extends State<PathOne> {
  SwingPath? now;
  VideoPath? seen; // what the Mac had said of its video when [now] was asked for
  Timer? again;
  DateTime? asking; // since when the Mac has been asked and is still reading
  bool waiting = false; // for its answer

  @override
  void initState() {
    super.initState();
    widget.model.link.store.addListener(_changed);
    _ask();
    _askMac();
  }

  @override
  void didUpdateWidget(PathOne old) {
    super.didUpdateWidget(old);
    if (old.swing.file == widget.swing.file) return;
    now = null;
    asking = null;
    _ask();
    _askMac();
  }

  @override
  void dispose() {
    widget.model.link.store.removeListener(_changed);
    again?.cancel();
    super.dispose();
  }

  void _changed() {
    if (widget.swing.videoPath == seen) return;
    _ask();
    // the clip has only now got there, and another send asked about it
    if (widget.swing.videoPath?.state == 'reading' && !waiting && !(again?.isActive ?? false)) {
      asking = null;
      _askMac();
    }
  }

  /// Has the Mac read this swing's video? Asked again while it is reading, for ten minutes at most.
  Future<void> _askMac() async {
    again?.cancel();
    waiting = true;
    final e = widget.swing, reading = await widget.model.sync.askPaths([e]);
    if (!mounted || widget.swing.file != e.file) return;
    waiting = false;
    if (!reading) return;
    asking ??= DateTime.now();
    if (DateTime.now().difference(asking!) < const Duration(minutes: 10)) {
      again = Timer(const Duration(seconds: 5), _askMac);
    } else {
      e.videoPath = null; // the Mac is gone, or stuck: not "is reading" for ever
      _ask();
    }
  }

  Future<void> _ask() async {
    final e = widget.swing;
    seen = e.videoPath;
    final got = await widget.model.paths.of(e);
    if (mounted && widget.swing.file == e.file) setState(() => now = got.path);
  }

  @override
  Widget build(BuildContext context) {
    final p = now;
    return p == null
        ? Text('Working out the path…', style: SL.of(context).quiet(15.5))
        : PathFacts(p, face: widget.swing.faceDeg, video: widget.swing.videoPath);
  }
}

/// These swings' paths for [builder]: null while they are being worked out.
class PathsOf extends StatefulWidget {
  final AppModel model;
  final List<SwingEntry> swings;
  final Widget Function(BuildContext context, List<SwingPath>? paths) builder;
  const PathsOf({super.key, required this.model, required this.swings, required this.builder});
  @override
  State<PathsOf> createState() => _PathsOfState();
}

class _PathsOfState extends State<PathsOf> {
  List<SwingPath>? now;
  int asked = 0;
  List<Object?> of = const []; // the swings [now] is for, and what the Mac had said of their videos
  List<Object?> get _of => [for (final e in widget.swings) (e.file, e.videoPath)];

  @override
  void initState() {
    super.initState();
    _ask();
  }

  @override
  void didUpdateWidget(PathsOf old) {
    super.didUpdateWidget(old);
    if (!listEquals(of, _of)) _ask();
  }

  Future<void> _ask() async {
    final mine = ++asked;
    now = null;
    of = _of;
    final got = await widget.model.paths.ofAll(widget.swings);
    if (mounted && mine == asked) setState(() => now = got);
  }

  @override
  Widget build(BuildContext context) => widget.builder(context, now);
}

/// The path and its numbers. ± is where 95 of 100 should be: twice the model's standard deviation, as everywhere in the app.
class PathFacts extends StatelessWidget {
  final SwingPath path;
  final double? face;
  final VideoPath? video;
  const PathFacts(this.path, {super.key, this.face, this.video});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), p = path, low = p.lowPointIn, fp = faceToPath(face, p);
    if (p.why != null) return Text(p.why!, style: t.quiet(15.5));
    final seen = p.video != null;
    String pm(double sd) => '±${(2 * sd).toStringAsFixed(0)}';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        PathDrawing(p),
        const SizedBox(height: 14),
        Facts(size: 36, [
          (
            p.pathDeg.abs().toStringAsFixed(0),
            '°',
            'swing path, ${pathWords(p.pathDeg)}${seen ? ', from the video' : ''}',
          ),
          if (seen)
            (p.clubPathDeg.abs().toStringAsFixed(0), '°', 'path from the club alone, ${pathWords(p.clubPathDeg)}'),
          if (fp != null) (fp.abs().toStringAsFixed(0), '°', 'face to path, ${faceWord(fp, 0)}'),
          p.planeDeg == null
              ? ('–', '', 'swing plane not found')
              : (p.planeDeg!.toStringAsFixed(0), '°', 'swing plane'),
          (
            p.descentDeg.abs().toStringAsFixed(1),
            '°',
            p.descentDeg < -0.05 ? 'coming up at the ball' : 'angle of descent',
          ),
          low == null
              ? ('–', '', 'low point not found')
              : (low.abs().toStringAsFixed(0), 'in', 'low point ${low < 0 ? 'before' : 'past'} the ball'),
        ]),
        const SizedBox(height: 14),
        if (video?.state == 'reading') _note(t, 'The Mac is reading the video for a closer swing path…'),
        if (video?.why case final why?)
          _note(t, "The swing path is the club's alone. The Mac couldn't use the video: $why."),
        Text(
          'Estimates: ${pm(p.pathPm)}° for the path${seen ? ' (${pm(p.clubPathPm)}° from the club alone)' : ''}, ±$facePathPm° for face to path, ${pm(p.planePm)}° for the swing plane, ${pm(p.descentPm)}° for the angle of '
          'descent and ${pm(p.lowPm)} in for the low point. ${seen ? 'The swing path is measured against the tape on the mat, with the video and the club together. The club alone, the face and face to path' : 'The path and the face'} are measured from where the face pointed at '
          'address, so an open or closed setup changes them, but not face to path. The swing plane is how far the club\'s way down to the ball is tilted up from the ground: 90° would be straight up and down. '
          '${p.hit ? 'The drawing is adjusted so that the club comes back to the ball.' : "With no ball hit, the drawing isn't brought back to where the club started."} On 36 swings filmed on one day, the club\'s own swing path was about 1.5° off on average and 4° at most, the swing plane 1° on average. At hits the club '
          'came down up to 4° steeper than shown here.',
          style: t.quiet(14),
        ),
      ],
    );
  }
}

Widget _note(SL t, String words) => Padding(
  padding: const EdgeInsets.only(bottom: 10),
  child: Text(words, style: t.text(15)),
);

/// The clubhead's way as seen from in front of a right-handed player, the target to the right: back pale, down in color.
class PathDrawing extends StatelessWidget {
  final SwingPath path;
  const PathDrawing(this.path, {super.key});
  @override
  Widget build(BuildContext context) => Semantics(
    label: "The clubhead's path, seen from the front.",
    child: SizedBox(
      height: 230,
      width: double.infinity,
      child: CustomPaint(painter: _Way(path.points, path.topMs, path.contactMs, SL.of(context))),
    ),
  );
}

class _Way extends CustomPainter {
  final List<PathPoint> pts;
  final double top, contact;
  final SL t;
  const _Way(this.pts, this.top, this.contact, this.t);

  @override
  void paint(Canvas c, Size s) {
    if (pts.length < 2) return;
    final xs = [0.0, for (final p in pts) p.x], zs = [0.0, for (final p in pts) p.z];
    final x0 = xs.reduce(math.min), x1 = xs.reduce(math.max), z0 = zs.reduce(math.min), z1 = zs.reduce(math.max);
    const pad = 12.0, foot = 26.0;
    final k = math.min((s.width - 2 * pad) / math.max(0.1, x1 - x0), (s.height - pad - foot) / math.max(0.1, z1 - z0));
    final left = (s.width - k * (x1 - x0)) / 2;
    Offset at(double x, double z) => Offset(left + k * (x - x0), s.height - foot - k * (z - z0));
    final ground = at(0, 0).dy;
    c.drawLine(
      Offset(0, ground),
      Offset(s.width, ground),
      Paint()
        ..color = t.muted.withValues(alpha: 0.5)
        ..strokeWidth = 1,
    );
    void line(bool Function(PathPoint) of, Color color, double w) {
      final way = Path();
      var on = false;
      for (final p in pts) {
        if (!of(p)) continue;
        final o = at(p.x, p.z);
        on ? way.lineTo(o.dx, o.dy) : way.moveTo(o.dx, o.dy);
        on = true;
      }
      c.drawPath(
        way,
        Paint()
          ..color = color
          ..style = PaintingStyle.stroke
          ..strokeWidth = w
          ..strokeCap = StrokeCap.round
          ..strokeJoin = StrokeJoin.round,
      );
    }

    // each part takes one point of the next, so that they join
    line((p) => p.t <= top + 4, t.muted.withValues(alpha: 0.7), 1.8);
    line((p) => p.t >= contact, t.muted.withValues(alpha: 0.4), 1.8);
    line((p) => p.t >= top && p.t <= contact, t.pop, 3);
    final ball = pts.lastWhere((p) => p.t <= contact, orElse: () => pts.last), o = at(ball.x, ball.z);
    c.drawCircle(o, 5, Paint()..color = t.pop);
    final words = TextPainter(
      text: TextSpan(text: 'Seen from the front, target to the right', style: t.quiet(13)),
      textDirection: TextDirection.ltr,
    )..layout(maxWidth: s.width);
    words.paint(c, Offset(0, s.height - words.height));
  }

  @override
  bool shouldRepaint(_Way o) => o.pts != pts || o.t != t;
}
