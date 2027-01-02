// Filming, with the phone on its side: what the camera sees with a level line and a ring for the ball, where to stand, and
// what the club is doing. With the club connected each armed swing is filmed by itself; the button is for other clubs.
//
// Where to stand and where the ball goes are what the website's Shot video asks for (web/static/lab/shot.js, FILM): sideways,
// knee high, 2.5 to 3 m away; from the front the ball in the left third, so that its first 2 m of flight are in the picture.
import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../../data/club_link.dart';
import '../../data/filmer.dart';
import '../../data/lab_store.dart';
import '../../data/swing_store.dart';
import '../../logic/lab_tests.dart';
import '../shell.dart';
import '../tee.dart';
import '../tokens.dart';
import '../widgets.dart';

void openFilm(BuildContext context, AppModel m) =>
    unawaited(Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => FilmPage(model: m))));

/// Filming for a Lab test: the whole club in the picture rather than the ball, and the test's own count on the screen.
void openTestFilm(BuildContext context, AppModel m, LabTest t, String Function() count) => unawaited(
  Navigator.of(context).push(
    MaterialPageRoute<void>(
      builder: (_) => FilmPage(model: m, test: t, count: count),
    ),
  ),
);

/// Level enough: Shot video expects the phone within about this of level.
const levelWithin = 1.0; // degrees

class FilmPage extends StatefulWidget {
  final AppModel model;

  /// Set for a Lab test: which one, and which swing comes next.
  final LabTest? test;
  final String Function()? count;
  const FilmPage({super.key, required this.model, this.test, this.count});
  @override
  State<FilmPage> createState() => _FilmPageState();
}

class _FilmPageState extends State<FilmPage> with WidgetsBindingObserver {
  AppModel get m => widget.model;
  Filmer get f => m.filmer!;

  late final String before; // the player's own choice, back after a test

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    unawaited(
      SystemChrome.setPreferredOrientations([DeviceOrientation.landscapeRight, DeviceOrientation.landscapeLeft]),
    );
    before = f.view;
    if (widget.test != null) f.view = widget.test!.view;
    // after this frame: the pages below listen to it as well, and can't be drawn anew in the middle of one
    scheduleMicrotask(() => unawaited(f.open()));
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    // allowed in the phone's settings meanwhile: try again
    if (s == AppLifecycleState.resumed && f.state == FilmState.problem) unawaited(f.open());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    unawaited(SystemChrome.setPreferredOrientations([]));
    final filmer = f; // (after this frame, as in initState)
    scheduleMicrotask(() => unawaited(filmer.close()));
    if (widget.test != null) f.view = before;
    super.dispose();
  }

  /// The test's last swing.
  (LabSwing, SwingEntry)? get _last => widget.test == null ? null : m.lab.swingsOf(widget.test!).lastOrNull;

  /// In a test nothing is filmed until the club is there.
  bool get _wait =>
      widget.test != null && f.state == FilmState.ready && m.link.state != LinkState.connected && !f.byHand;

  /// (large, small): what is going on.
  (String, String) _words() {
    final l = m.link, on = l.state == LinkState.connected;
    if (f.state == FilmState.problem) return ('No camera', f.problem);
    if (f.state == FilmState.opening || f.state == FilmState.closed) return ('Opening', '');
    if (f.state == FilmState.filming) {
      return (
        'Filming',
        f.byHand
            ? 'Swing, then press Stop.'
            : l.status?.state == 'swinging'
            ? 'Swing!'
            : 'Swing when ready.',
      );
    }
    if (l.receiving != null || f.waiting) return ('Saving', 'The swing and its video.');
    final last = f.latest == null
        ? ''
        : f.latest!.swing == null
        ? 'The video is saved.'
        : 'Swing and video saved.';
    final small = f.problem.isNotEmpty ? f.problem : last;
    if (_wait) {
      return (
        'Not yet',
        "Press the club's button to wake it. ${l.running ? 'The phone is looking for it.' : 'Then connect it below.'}",
      );
    }
    if (on) return ('Ready', small.isNotEmpty ? small : "Press the club's button at address.");
    if (l.running) return ('Ready', small.isNotEmpty ? small : 'Looking for the club.');
    return ('Ready', small.isNotEmpty ? small : 'Any club: press Film, then swing.');
  }

  @override
  Widget build(BuildContext context) => Theme(
    data: swingTheme(Brightness.dark), // a viewfinder is dark in both looks
    child: Builder(
      builder: (context) => AnnotatedRegion<SystemUiOverlayStyle>(
        value: SystemUiOverlayStyle.light,
        child: Scaffold(
          backgroundColor: Colors.black,
          body: SafeArea(
            minimum: const EdgeInsets.all(8),
            child: ListenableBuilder(
              listenable: Listenable.merge([f, m.link, m.lab, m.clips]),
              builder: (context, _) => LayoutBuilder(
                builder: (context, box) {
                  final wide = box.maxWidth > box.maxHeight;
                  final picture = AspectRatio(aspectRatio: 16 / 9, child: _picture(context));
                  return wide
                      ? Row(
                          children: [
                            Expanded(child: Center(child: picture)),
                            const SizedBox(width: 12),
                            SizedBox(width: math.max(168, box.maxWidth * 0.22), child: _panel(context)),
                          ],
                        )
                      : Column(
                          // the moment before the screen has turned
                          children: [
                            picture,
                            const SizedBox(height: 12),
                            Expanded(child: _panel(context)),
                          ],
                        );
                },
              ),
            ),
          ),
        ),
      ),
    ),
  );

  Widget _picture(BuildContext context) => ClipRect(
    child: Stack(
      fit: StackFit.expand,
      children: [
        const ColoredBox(color: Color(0xFF000000)),
        if (f.state != FilmState.problem) f.camera.preview(),
        IgnorePointer(
          child: ValueListenableBuilder(
            valueListenable: f.level,
            builder: (context, l, _) => CustomPaint(
              painter: _Guides(
                widget.count == null ? f.view : null,
                l.roll,
                SL.of(context),
                filming: f.state == FilmState.filming,
              ),
            ),
          ),
        ),
        // to be read from the ball, 15 ft away
        if (_wait)
          _Sign(
            'Club not connected',
            "Don't swing yet: nothing would be filmed.",
            SL
                .of(context)
                .warnBg
                .withValues(alpha: 0.7), // the ball spot shows through: this is when the phone is set up
            SL.of(context).warn,
          )
        else if (widget.test != null && (f.state == FilmState.problem || f.missing))
          _Sign('NOT FILMING', f.problem.isEmpty ? 'Arm the club again.' : f.problem, SL.of(context).bad, Colors.black)
        else if (f.state != FilmState.filming)
          if (_last case (final s, final e)) _videoSign(context, s, e),
      ],
    ),
  );

  Widget _videoSign(BuildContext context, LabSwing s, SwingEntry e) {
    final t = SL.of(context);
    final (state, why) = f.videoOf(e);
    // the next one is on its way: nothing green (or red) from the one before it
    if (state != VideoState.saving && (m.link.receiving != null || f.waiting)) {
      return _Sign('Saving the swing', 'Wait a moment.', t.warnBg, t.warn);
    }
    return switch (state) {
      VideoState.saved => _Sign('Swing ${s.n}: video saved', '', t.good, Colors.black),
      VideoState.saving => _Sign('Swing ${s.n}: saving its video', 'Wait a moment.', t.warnBg, t.warn),
      VideoState.none =>
        s.counts
            ? _Sign('Swing ${s.n}: NO VIDEO', why, t.bad, Colors.black)
            : _Sign('Swing ${s.n} is left out', 'Make that swing again.', t.warnBg, t.warn),
    };
  }

  Widget _panel(BuildContext context) {
    final t = SL.of(context);
    final (big, small) = _words();
    final filming = f.state == FilmState.filming, l = m.link;
    return SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SLButton('Close', onPressed: () => Navigator.of(context).maybePop()),
          const SizedBox(height: 14),
          if (widget.count != null) Text(widget.count!(), style: t.text(14.5, weight: FontWeight.w600)),
          if (widget.count != null && m.lab.checkDue && !(m.lab.run?.stopped ?? false)) ...[
            const SizedBox(height: 8),
            Text('Check the hosel, cover and bolts before the next swing.', style: t.text(14.5, color: t.warn)),
            const SizedBox(height: 6),
            SLButton('All tight', onPressed: () => m.lab.checked(tight: true)),
            const SizedBox(height: 8),
          ],
          if (_last case (final s, final e) when s.counts && f.videoOf(e).$1 == VideoState.none) ...[
            const SizedBox(height: 8),
            Text(
              'Swing ${s.n} has no video.',
              style: t.text(14.5, color: t.bad, weight: FontWeight.w600),
            ),
            const SizedBox(height: 6),
            SLButton('Leave it out', onPressed: () => unawaited(m.lab.edit(s, counts: false))),
            const SizedBox(height: 8),
          ],
          Semantics(
            liveRegion: true,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  big,
                  key: const Key('film-state'),
                  style: t.display(28, color: filming ? t.pop : null),
                ),
                if (small.isNotEmpty) Text(small, style: t.text(14.5)),
              ],
            ),
          ),
          const SizedBox(height: 12),
          if (f.state == FilmState.problem)
            SLButton('Try again', onPressed: f.open)
          else if (filming || f.state == FilmState.ready)
            SLButton(filming ? 'Stop' : 'Film', primary: true, dot: true, onPressed: f.press),
          if (!l.running) ...[const SizedBox(height: 10), SLButton('Connect the club', onPressed: l.start)],
          const SizedBox(height: 12),
          if (!filming && widget.count == null)
            Seg(
              items: const [('front', 'Front'), ('behind', 'Behind')],
              value: f.view,
              onChanged: (v) => setState(() => f.view = v),
            ),
          ValueListenableBuilder(
            valueListenable: f.level,
            builder: (context, l, _) => Text(
              [
                if (l.dark) 'Too dark for a sharp ball: more light.',
                if (l.roll != null && l.roll!.abs() > levelWithin) 'Tilted ${l.roll!.abs().toStringAsFixed(0)}°.',
                widget.test != null
                    ? widget.test!.place
                    : f.view == 'front'
                    ? 'Across from the ball, 2.5 to 3 m away, knee high. The ball in the ring.'
                    : 'On the target line behind the ball. For the swing path: 15 ft back, 4 ft high, both tape lines on the mat in the picture. For the ball: 2.5 to 3 m back, knee high.',
                if (f.fps > 0 && f.fps < 200) 'This phone films ${f.fps.round()} pictures a second, not 240.',
              ].join(' '),
              style: t.quiet(13.5),
            ),
          ),
          TeeNext(m),
        ],
      ),
    );
  }
}

/// Large words along the bottom of the picture.
class _Sign extends StatelessWidget {
  final String big, small;
  final Color back, ink;
  const _Sign(this.big, this.small, this.back, this.ink);
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return IgnorePointer(
      child: Align(
        alignment: Alignment.bottomCenter,
        child: Container(
          key: const Key('film-sign'),
          width: double.infinity,
          color: back,
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              FittedBox(
                child: Text(big, style: t.display(44, color: ink)),
              ),
              if (small.isNotEmpty)
                Text(
                  small,
                  textAlign: TextAlign.center,
                  style: t.text(16, color: ink),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// A ring where the ball belongs and a line that shows how level the phone stands.
class _Guides extends CustomPainter {
  final String? view; // null: no ring, there is no ball
  final double? roll;
  final SL t;
  final bool filming;
  _Guides(this.view, this.roll, this.t, {required this.filming});

  @override
  void paint(Canvas c, Size s) {
    final line = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2
      ..color = Colors.white.withValues(alpha: 0.85);
    // a ball 2.75 m away is about 1/90 of the picture wide: the ring leaves room round it
    if (view != null) {
      c.drawCircle(Offset(s.width * (view == 'front' ? 0.27 : 0.5), s.height * 0.72), s.width * 0.035, line);
    }
    if (roll != null) {
      final ok = roll!.abs() <= levelWithin, mid = Offset(s.width / 2, s.height * 0.2), half = s.width * 0.09;
      c.drawLine(mid - Offset(half * 1.5, 0), mid - Offset(half * 1.15, 0), line);
      c.drawLine(mid + Offset(half * 1.15, 0), mid + Offset(half * 1.5, 0), line);
      // the line stays level with the world while the phone turns (clockwise: roll > 0)
      final a = -roll! * math.pi / 180, d = Offset(math.cos(a), math.sin(a)) * half;
      c.drawLine(mid - d, mid + d, line..color = ok ? t.good : t.warn);
    }
    if (filming) {
      final edge = line
        ..color = t.pop
        ..strokeWidth = 4;
      c.drawRect((Offset.zero & s).deflate(2), edge);
    }
  }

  @override
  bool shouldRepaint(covariant _Guides o) => o.view != view || o.roll != roll || o.filming != filming;
}

/// The way in: a button where there is a camera.
class FilmButton extends StatelessWidget {
  final AppModel model;
  const FilmButton(this.model, {super.key});
  @override
  Widget build(BuildContext context) => model.filmer == null
      ? const SizedBox.shrink()
      : SLButton('Film swings', big: true, onPressed: () => openFilm(context, model));
}
