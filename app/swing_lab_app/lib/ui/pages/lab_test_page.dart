// One of the Lab's tests, as it is used at the swing spot: which swing comes next and what the club is doing, the reading to
// type in, the steps, the swings so far and how they score. The club's own number shows only after the reading is in, so
// that it can't lead the eye.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../data/club_link.dart';
import '../../data/filmer.dart';
import '../../data/lab_store.dart';
import '../../data/swing_store.dart';
import '../../logic/days.dart';
import '../../logic/goals.dart';
import '../../logic/lab_tests.dart';
import '../../logic/strike.dart';
import '../face_map.dart';
import '../icons.dart';
import '../shell.dart';
import '../tee.dart';
import '../tokens.dart';
import '../widgets.dart';
import 'film_page.dart';
import 'lab_page.dart';
import 'swing_page.dart';

void openTest(BuildContext context, AppModel m, LabTest t) => unawaited(
  Navigator.of(context).push(
    MaterialPageRoute<void>(
      builder: (_) => LabTestPage(model: m, test: t),
    ),
  ),
);

class LabTestPage extends StatelessWidget {
  final AppModel model;
  final LabTest test;
  const LabTestPage({super.key, required this.model, required this.test});

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: topBar(context, back: true),
    body: ListenableBuilder(
      listenable: model.changes,
      builder: (context, _) {
        final lab = model.lab, on = lab.active == test, all = lab.swingsOf(test);
        final waiting = lab.waiting(test);
        // tests that may do without a reading ask only for the last swing's
        final ask = test.optional
            ? (all.isNotEmpty && waiting.any((x) => x.$1 == all.last.$1) && all.last.$1.kind != 'slow'
                  ? all.last
                  : null)
            : waiting.firstOrNull;
        return PageList(
          keyboard: ScrollViewKeyboardDismissBehavior.onDrag,
          children: [
            _Head(model: model, test: test, on: on),
            if (lab.fromEarlier) NewDay(model: model),
            // (always something in this place, so that a half-typed reading below keeps its own)
            if (lab.run?.stopped ?? false)
              _Stopped(model: model)
            else if (on && lab.checkDue)
              _Check(model: model)
            else
              const SizedBox.shrink(),
            if (ask != null)
              Band(
                sand: true,
                child: _ReadingForm(
                  key: ValueKey(ask.$1.sha),
                  model: model,
                  test: test,
                  swing: ask.$1,
                  entry: ask.$2,
                  left: test.optional ? 0 : waiting.length - 1,
                ),
              ),
            if (test.setup.isNotEmpty) _Setup(model: model, test: test),
            _Steps(test),
            if (all.isNotEmpty) _Results(model: model, test: test, all: all),
          ],
        );
      },
    ),
  );
}

/// What comes next and what the club is doing.
class _Head extends StatelessWidget {
  final AppModel model;
  final LabTest test;
  final bool on;
  const _Head({required this.model, required this.test, required this.on});

  /// (large, small)
  (String, String) _words() {
    final l = model.link, st = l.status;
    if (model.lab.run?.stopped ?? false) return ('Stop swinging', 'Something on the club moved. See below.');
    if (model.lab.checkDue && !l.armed) return ('Check the club', 'Then answer below, before the next swing.');
    if (!l.running) return ('Club not connected', 'Press the button on the club to wake it, then connect.');
    if (l.state != LinkState.connected) {
      return (
        'Looking for the club',
        l.message.startsWith('Looking') ||
                l.message.startsWith('Reconnecting') ||
                l.message.startsWith('Connection lost')
            ? 'Press its button to wake it. Swings the club has saved come over when it connects.'
            : l.message,
      );
    }
    if (l.receiving != null) return ('Receiving the swing', 'It shows up below in a moment.');
    return switch (st?.state) {
      'armed' => ('Armed', 'Hold still, then swing.'),
      'swinging' => ('Swing!', ''),
      'saving' => ('Saving the swing', ''),
      'error' => ('Problem', 'The club reports a problem: see the Club page.'),
      _ => ('Ready', "Press the club's button at address, or tap Arm."),
    };
  }

  void _start() {
    final l = model.link, st = l.status;
    unawaited(model.lab.start(test, newest: l.state == LinkState.connected ? st?.newestId : null));
    if (!l.running) l.start();
  }

  @override
  Widget build(BuildContext context) {
    final lab = model.lab, l = model.link, st = l.status, next = lab.nextKind(test);
    final linked = l.state == LinkState.connected, made = lab.done(test);
    final (big, small) = _words();
    final last = lab.swingsOf(test).lastOrNull;
    final blocked = lab.checkDue || (lab.run?.stopped ?? false);
    return Band(
      green: true,
      padding: const EdgeInsets.fromLTRB(edge, 14, edge, 26),
      child: Builder(
        builder: (context) {
          final t = SL.of(context);
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Semantics(header: true, child: Text(test.title, style: t.display(34))),
              const SizedBox(height: 6),
              if (!on)
                Text(test.what, style: t.text(16.5))
              else
                Text(
                  [l.clubs.current, if (linked && st?.batteryPct != null) 'battery ${st!.batteryPct} %'].join(' · '),
                  style: t.text(15, color: (st?.lowBattery ?? false) ? t.bad : t.muted, weight: FontWeight.w600),
                ),
              const SizedBox(height: 18),
              if (next == null)
                Text(
                  lab.complete(test)
                      ? 'All ${test.swings} swings done.'
                      : 'All swings made. Type in the readings below.',
                  style: t.display(26),
                )
              else ...[
                Text('${made + 1} of ${test.swings}: ${next.word}', key: const Key('lab-next'), style: t.display(28)),
                const SizedBox(height: 4),
                Text('${next.how} This is swing number ${lab.nextNumber(test)}.', style: t.text(16)),
                if (!linked && test.inTurn > 0) ...[
                  const SizedBox(height: 4),
                  Text(
                    'Without the club connected this page stands still. Go on in turn: '
                    '${test.kinds.take(test.inTurn).map((k) => k.word).join(', ')}. '
                    'The swings are sorted in that order when the club connects.',
                    style: t.text(15),
                  ),
                ],
              ],
              if (on) ...[
                const SizedBox(height: 18),
                Semantics(
                  liveRegion: true,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        big,
                        key: const Key('club-state'),
                        style: t.display(linked && l.armed ? 50 : 32, color: linked && l.armed ? t.pop : null),
                      ),
                      if (small.isNotEmpty) ...[const SizedBox(height: 6), Text(small, style: t.text(16))],
                      if (last != null)
                        Padding(
                          padding: const EdgeInsets.only(top: 10),
                          child: Text(
                            'Swing ${last.$1.n} is saved on the phone (${clock(last.$2.time)}).',
                            style: t.text(16, color: t.good, weight: FontWeight.w600),
                          ),
                        ),
                      if (last != null && last.$1.counts && test.film && model.filmer != null)
                        switch (model.filmer!.videoOf(last.$2)) {
                          (VideoState.saved, _) => Text(
                            'Its video is saved too.',
                            style: t.text(16, color: t.good, weight: FontWeight.w600),
                          ),
                          (VideoState.saving, _) => Text('Its video is being saved.', style: t.text(16)),
                          (VideoState.none, final why) => Text(
                            [
                              'It has no video.',
                              if (why.isNotEmpty) why,
                              'Tap it below to leave it out, then make that swing again.',
                            ].join(' '),
                            style: t.text(16, color: t.bad, weight: FontWeight.w600),
                          ),
                        },
                    ],
                  ),
                ),
              ],
              const SizedBox(height: 18),
              Wrap(
                spacing: 10,
                runSpacing: 10,
                children: [
                  if (!on)
                    SLButton(
                      lab.swingsOf(test).isEmpty ? 'Start this test' : 'Go on with this test',
                      primary: true,
                      big: true,
                      onPressed: _start,
                    )
                  else ...[
                    if (!l.running)
                      SLButton('Connect the club', primary: true, big: true, dot: true, onPressed: l.start)
                    else if (linked)
                      SLButton(
                        l.armed ? 'Cancel arming' : 'Arm',
                        primary: !test.film,
                        big: true,
                        onPressed: blocked && !l.armed ? null : () => l.armOrCancel(),
                      ),
                    if (test.film && model.filmer != null)
                      SLButton(
                        'Film swings',
                        primary: linked,
                        big: true,
                        onPressed: () => openTestFilm(context, model, test, () {
                          final k = lab.nextKind(test);
                          if (k == null) return '${test.title}: all done';
                          final at = lab.done(test) + 1, n = lab.nextNumber(test);
                          return '${test.title}: $at of ${test.swings}${test.kinds.length > 1 ? ', ${k.word}' : ''}'
                              '${n == at ? '' : '. This is swing number $n'}';
                        }),
                      ),
                    SLButton(lab.complete(test) ? 'Finish test' : 'Pause test', big: true, onPressed: lab.pause),
                  ],
                ],
              ),
              if (test.hasBall) TeeNext(model),
              if (l.clubs.current != '7 Iron')
                Padding(
                  padding: const EdgeInsets.only(top: 12),
                  child: Text(
                    'The club is set to ${l.clubs.current}. Change it to 7 Iron in Settings before you swing.',
                    style: t.text(15, color: t.warn),
                  ),
                ),
            ],
          );
        },
      ),
    );
  }
}

/// After every five swings.
class _Check extends StatelessWidget {
  final AppModel model;
  const _Check({required this.model});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Container(
      width: double.infinity,
      color: t.warnBg,
      padding: const EdgeInsets.fromLTRB(edge, 20, edge, 20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Check the club before the next swing', style: t.display(24)),
          const SizedBox(height: 6),
          Text('Hosel, cover and the four bolts. Nothing should move, click or show a crack.', style: t.text(16)),
          const SizedBox(height: 14),
          Wrap(
            spacing: 10,
            runSpacing: 10,
            children: [
              SLButton('All tight', primary: true, onPressed: () => model.lab.checked(tight: true)),
              SLButton('Something moved', danger: true, onPressed: () => model.lab.checked(tight: false)),
            ],
          ),
        ],
      ),
    );
  }
}

class _Stopped extends StatelessWidget {
  final AppModel model;
  const _Stopped({required this.model});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Container(
      width: double.infinity,
      color: t.warnBg,
      padding: const EdgeInsets.fromLTRB(edge, 20, edge, 20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Stop swinging', style: t.display(26, color: t.bad)),
          const SizedBox(height: 6),
          Text(
            'A loose head can fly off. Your swings and readings are safe: send them to the Mac from the Lab page.',
            style: t.text(16),
          ),
          const SizedBox(height: 14),
          SLButton('It is fixed, go on', onPressed: () => model.lab.checked(tight: true)),
        ],
      ),
    );
  }
}

class _Steps extends StatelessWidget {
  final LabTest test;
  const _Steps(this.test);
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Band(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const BandTitle('Steps'),
          for (final (i, s) in test.steps.indexed)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  SizedBox(
                    width: 32,
                    child: Text('${i + 1}', style: t.display(19, color: t.pop, height: 1.25)),
                  ),
                  Expanded(child: Text(s, style: t.text(16))),
                ],
              ),
            ),
          Text(
            'Hit only air, the rubber tee or light plastic balls. Keep people out of the area in front of you and behind you.',
            style: t.quiet(14),
          ),
        ],
      ),
    );
  }
}

/// What is measured once for the whole test.
class _Setup extends StatefulWidget {
  final AppModel model;
  final LabTest test;
  const _Setup({required this.model, required this.test});
  @override
  State<_Setup> createState() => _SetupState();
}

class _SetupState extends State<_Setup> with AutomaticKeepAliveClientMixin {
  @override
  bool get wantKeepAlive => true; // a half-typed number stays when it is scrolled away

  late final fields = {
    for (final f in widget.test.setup)
      f.id: TextEditingController(text: _text(widget.model.lab.setupOf(widget.test)[f.id])),
  };
  late String? runId = widget.model.lab.run?.id;
  String wrong = '';

  @override
  void didUpdateWidget(_Setup old) {
    super.didUpdateWidget(old);
    final now = widget.model.lab.run?.id;
    if (now == runId) return;
    // a new test day begins empty; the very first one begins with what is being typed
    if (runId != null) {
      final v = widget.model.lab.setupOf(widget.test);
      for (final MapEntry(:key, :value) in fields.entries) {
        value.text = _text(v[key]);
      }
      wrong = '';
    }
    runId = now;
  }

  static String _text(double? v) => v == null ? '' : (v == v.roundToDouble() ? v.toStringAsFixed(0) : '$v');

  @override
  void dispose() {
    for (final c in fields.values) {
      c.dispose();
    }
    super.dispose();
  }

  /// Kept with every change; a number that can't be right isn't.
  void _changed() {
    final out = <String, double>{};
    var bad = '';
    for (final f in widget.test.setup) {
      final text = fields[f.id]!.text.trim().replaceAll(',', '.');
      if (text.isEmpty) continue;
      final v = double.tryParse(text);
      if (v == null || v < f.least || v > f.most) {
        bad = 'Not saved yet. ${f.name}: between ${_text(f.least)} and ${_text(f.most)} ${f.unit}.';
      } else {
        out[f.id] = v;
      }
    }
    setState(() => wrong = bad);
    unawaited(widget.model.lab.setSetup(widget.test, out));
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final t = SL.of(context);
    return Band(
      sand: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const BandTitle('Measure once'),
          for (final f in widget.test.setup)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Row(
                children: [
                  Expanded(child: Text(f.name, style: t.text(16))),
                  const SizedBox(width: 10),
                  SizedBox(
                    width: 88,
                    child: TextField(
                      key: Key('setup-${f.id}'),
                      controller: fields[f.id],
                      keyboardType: const TextInputType.numberWithOptions(decimal: true),
                      style: t.text(18, weight: FontWeight.w600),
                      onChanged: (_) => _changed(),
                    ),
                  ),
                  const SizedBox(width: 6),
                  SizedBox(width: 22, child: Text(f.unit, style: t.quiet(15))),
                ],
              ),
            ),
          const SizedBox(height: 4),
          Text(
            wrong.isNotEmpty
                ? wrong
                : widget.model.lab.setupOf(widget.test).isEmpty
                ? "Leave out what you can't measure."
                : 'Saved. It goes to the Mac with the test sheet.',
            style: wrong.isEmpty ? t.quiet(14) : t.text(15, color: t.bad),
          ),
        ],
      ),
    );
  }
}

/// Typing in what the other instrument said about one swing.
class _ReadingForm extends StatefulWidget {
  final AppModel model;
  final LabTest test;
  final LabSwing swing;
  final SwingEntry entry;
  final int left; // others that still wait for theirs
  final VoidCallback? onDone;
  const _ReadingForm({
    super.key,
    required this.model,
    required this.test,
    required this.swing,
    required this.entry,
    this.left = 0,
    this.onDone,
  });
  @override
  State<_ReadingForm> createState() => _ReadingFormState();
}

class _ReadingFormState extends State<_ReadingForm> with AutomaticKeepAliveClientMixin {
  @override
  bool get wantKeepAlive => true; // also when it is scrolled away

  late final a = TextEditingController(text: _text(widget.test.reading == Reading.speed ? 'mph' : 'loft'));
  late final b = TextEditingController(text: _text('lie'));
  late (double, double)? spot = widget.swing.read['toe'] == null
      ? null
      : (widget.swing.read['toe']!, widget.swing.read['high']!);
  String problem = '';

  String _text(String k) {
    final v = widget.swing.read[k];
    return v == null ? '' : (v == v.roundToDouble() ? v.toStringAsFixed(0) : '$v');
  }

  @override
  void dispose() {
    a.dispose();
    b.dispose();
    super.dispose();
  }

  static double? _d(TextEditingController c) => double.tryParse(c.text.trim().replaceAll(',', '.'));

  Future<void> _save() async {
    final read = <String, double>{};
    String? wrong;
    switch (widget.test.reading) {
      case Reading.speed:
        final v = _d(a);
        v == null || v < 10 || v > 150 ? wrong = 'Type a speed between 10 and 150 mph.' : read['mph'] = v;
      case Reading.angles:
        final loft = _d(a), lie = _d(b);
        if (loft == null || loft < 0 || loft > 80 || lie == null || lie < 20 || lie > 90) {
          wrong = 'Type both angles in degrees, for example 31 and 63.';
        } else {
          read.addAll({'loft': loft, 'lie': lie});
        }
      case Reading.spot:
        spot == null ? wrong = 'Tap the face where the print is.' : read.addAll({'toe': spot!.$1, 'high': spot!.$2});
      case Reading.none:
        return;
    }
    if (wrong != null) return setState(() => problem = wrong!);
    FocusScope.of(context).unfocus();
    await widget.model.lab.setReading(widget.swing, read);
    widget.onDone?.call();
  }

  Widget _field(String label, TextEditingController c, String unit) {
    final t = SL.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(label, style: t.text(15, weight: FontWeight.w600)),
        const SizedBox(height: 5),
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            SizedBox(
              width: 104,
              child: TextField(
                key: Key('reading-$label'),
                controller: c,
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
                style: t.text(20, weight: FontWeight.w600),
              ),
            ),
            const SizedBox(width: 6),
            Text(unit, style: t.quiet(15)),
          ],
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final t = SL.of(context), s = widget.swing;
    final (title, none) = switch (widget.test.reading) {
      Reading.speed => ('What did the Rapsodo say?', 'No reading'),
      Reading.angles => ('What did the angle gauge say?', 'No reading'),
      _ => ('Where is the marker print?', 'No print'),
    };
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          'Swing ${s.n}, ${widget.test.kind(s.kind).word}, ${clock(widget.entry.time)}',
          style: t.quiet(15, weight: FontWeight.w600),
        ),
        const SizedBox(height: 4),
        Text(title, style: t.display(25)),
        const SizedBox(height: 14),
        switch (widget.test.reading) {
          Reading.speed => _field('Speed', a, 'mph'),
          Reading.angles => Wrap(
            spacing: 22,
            runSpacing: 12,
            children: [_field('Loft', a, '°'), _field('Lie', b, '°')],
          ),
          _ => Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              FacePick(spot: spot, onPick: (toe, high) => setState(() => spot = (toe, high))),
              const SizedBox(height: 6),
              Text(
                spot == null
                    ? 'Tap the same place on the face. The cross is the middle.'
                    : '${spotWords(spot!.$1, spot!.$2)}. Move it 1 mm at a time:',
                style: t.text(15.5),
              ),
              if (spot != null) ...[
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final (word, toe, high) in const [
                      ('Toe', 1.0, 0.0),
                      ('Heel', -1.0, 0.0),
                      ('Up', 0.0, 1.0),
                      ('Down', 0.0, -1.0),
                    ])
                      SLButton(
                        word,
                        key: Key('move-$word'),
                        onPressed: () => setState(() => spot = FacePick.moved(spot!, toe, high)),
                      ),
                  ],
                ),
              ],
            ],
          ),
        },
        if (problem.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(problem, style: t.text(15, color: t.bad)),
          ),
        const SizedBox(height: 14),
        Wrap(
          spacing: 10,
          runSpacing: 10,
          children: [
            SLButton('Save', primary: true, big: true, onPressed: _save),
            SLButton(
              none,
              big: true,
              onPressed: () async {
                await widget.model.lab.missed(s);
                widget.onDone?.call();
              },
            ),
          ],
        ),
        const SizedBox(height: 10),
        Text(
          'The club\'s own ${widget.test.reading == Reading.spot
              ? 'spot shows'
              : widget.test.reading == Reading.angles
              ? 'angles show'
              : 'speed shows'} after you save.'
          '${widget.left > 0 ? ' ${count(widget.left, 'more swing')} to type in after this one.' : ''}',
          style: t.quiet(14),
        ),
      ],
    );
  }
}

/// The swings so far, each with its reading beside the club's number, and how they score.
class _Results extends StatelessWidget {
  final AppModel model;
  final LabTest test;
  final List<(LabSwing, SwingEntry)> all;
  const _Results({required this.model, required this.test, required this.all});

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    Widget page(List<Strike>? k) {
      final scored = <Scored>[
        for (final (i, (s, e)) in all.indexed)
          if (s.counts) (swing: e, read: s.reading, strike: k?[i]),
      ];
      final lines = scoreOf(test, scored);
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (lines.isNotEmpty)
            Band(
              sand: true,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const BandTitle('Results so far'),
                  for (final (i, l) in lines.indexed)
                    GoalRow(
                      first: i == 0,
                      status: l.status,
                      name: l.name,
                      under: l.under,
                      value: l.value,
                      unit: l.unit.trim(),
                    ),
                  if (test.id == 'tempo') ...[
                    const SizedBox(height: 8),
                    Text('The video check is done on the Mac, after you send everything.', style: t.quiet(14)),
                  ],
                ],
              ),
            ),
          Band(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const BandTitle('Swings'),
                for (final (i, x) in all.indexed.toList().reversed) _row(context, x.$1, x.$2, k?[i]),
                const SizedBox(height: 8),
                Text('Tap a swing to change it or leave it out.', style: t.quiet(14)),
              ],
            ),
          ),
        ],
      );
    }

    return !test.spots
        ? page(null)
        : StrikesOf(model: model, swings: [for (final x in all) x.$2], builder: (context, k) => page(k));
  }

  /// (large number, its unit, the line under the swing's name)
  (String, String, String) _says(LabSwing s, SwingEntry entry, Strike? k) {
    final e = entry.asSent; // the club's own word is what is tested
    final at = clock(e.time), r = s.reading;
    if (!s.counts) return ('–', '', '$at, left out');
    final film = test.film ? (model.clips.of(e).isEmpty ? ', no video' : ', video saved') : '';
    switch (test.kind(s.kind).reads ? test.reading : Reading.none) {
      case Reading.speed:
        if (s.read.isEmpty && !s.noReading && !test.optional) return ('?', '', '$at, reading to type in');
        return (f1(e.speedMph), 'mph', r.mph == null ? '$at$film' : '$at, Rapsodo ${f1(r.mph)}$film');
      case Reading.angles:
        if (s.read.isEmpty && !s.noReading) return ('?', '', '$at, reading to type in');
        final loft = e.num('v2_address_loft_deg'), lie = e.num('v2_address_lie_deg');
        return ('${f1(loft)} / ${f1(lie)}', '°', r.loft == null ? at : '$at, gauge ${f1(r.loft)} / ${f1(r.lie)}');
      case Reading.spot:
        if (s.read.isEmpty && !s.noReading) return ('?', '', '$at, print to mark$film');
        if (k == null) return ('…', '', '$at$film');
        if (k.hit == false) return ('–', '', '$at, the club felt no hit$film');
        if (!k.placed) return ('–', '', '$at, the club found no spot$film');
        final d = spotApart(k, r);
        return d == null ? ('–', '', '$at, no print$film') : (f1(d), 'mm off', '$at$film');
      case Reading.none:
        if (test.hits == true) {
          final what = e.ball == true
              ? (k?.what == 'tee'
                    ? 'Tee'
                    : k?.what == 'foam'
                    ? 'Ball'
                    : 'Hit')
              : (k?.missed ?? false)
              ? 'Missed'
              : 'Air';
          return (what, '', (k?.missed ?? false) ? '$at, the recording shows a hit the club missed' : at);
        }
        return (f2(e.tempoRatio), 'to 1', '$at$film');
    }
  }

  Widget _row(BuildContext context, LabSwing s, SwingEntry e, Strike? k) {
    final t = SL.of(context);
    final (big, unit, under) = _says(s, e, k);
    final name = 'Swing ${s.n}${test.kinds.length > 1 ? ', ${test.kind(s.kind).word}' : ''}';
    return Tappable(
      onTap: () => _edit(context, s, e),
      child: Container(
        padding: const EdgeInsets.symmetric(vertical: 11),
        decoration: BoxDecoration(
          border: Border(top: BorderSide(color: t.line)),
        ),
        child: Row(
          children: [
            Expanded(
              flex: 3,
              child: Text.rich(
                TextSpan(
                  children: [
                    TextSpan(
                      text: name,
                      style: t.text(16, weight: FontWeight.w600, color: s.counts ? null : t.muted),
                    ),
                    TextSpan(text: '\n$under${s.note.isEmpty ? '' : '\n“${s.note}”'}', style: t.quiet(14)),
                  ],
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              flex: 2,
              child: Align(
                alignment: Alignment.centerRight,
                child: BigNumber(big, unit: unit, size: 24),
              ),
            ),
            const SizedBox(width: 6),
            SLIconView(SLIcon.chevron, color: t.muted, size: 16),
          ],
        ),
      ),
    );
  }

  void _edit(BuildContext context, LabSwing s, SwingEntry e) => unawaited(
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true, // above the keyboard
      useSafeArea: true,
      showDragHandle: true,
      backgroundColor: SL.of(context).bg,
      builder: (_) => _EditTestSwing(model: model, test: test, s: s, e: e),
    ),
  );
}

/// One test swing: its reading again, whether it counts, its sort, a note, or another test.
class _EditTestSwing extends StatefulWidget {
  final AppModel model;
  final LabTest test;
  final LabSwing s;
  final SwingEntry e;
  const _EditTestSwing({required this.model, required this.test, required this.s, required this.e});
  @override
  State<_EditTestSwing> createState() => _EditTestSwingState();
}

class _EditTestSwingState extends State<_EditTestSwing> {
  late final note = TextEditingController(text: widget.s.note);
  LabStore get lab => widget.model.lab;

  @override
  void dispose() {
    note.dispose();
    super.dispose();
  }

  Future<void> _then(Future<void> work) async {
    final nav = Navigator.of(context);
    if (note.text.trim() != widget.s.note) await lab.edit(widget.s, note: note.text);
    await work;
    if (mounted) nav.pop();
  }

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), s = widget.s, test = widget.test;
    return SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(edge, 0, edge, 24 + MediaQuery.viewInsetsOf(context).bottom),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text('Swing ${s.n}', style: t.display(28)),
          const SizedBox(height: 12),
          if (test.reading != Reading.none && test.kind(s.kind).reads && s.counts) ...[
            _ReadingForm(
              model: widget.model,
              test: test,
              swing: s,
              entry: widget.e,
              onDone: () => unawaited(_then(Future.value())),
            ),
            const SizedBox(height: 18),
          ],
          if (test.kinds.length > 1) ...[
            Text('Sort of swing', style: t.text(15, weight: FontWeight.w600)),
            Seg(
              items: [for (final k in test.kinds) (k.id, k.word)],
              value: s.kind,
              onChanged: (v) async {
                await lab.edit(s, kind: v);
                if (mounted) setState(() {});
              },
            ),
            const SizedBox(height: 12),
          ],
          TextField(
            controller: note,
            minLines: 1,
            maxLines: null,
            maxLength: 300,
            textCapitalization: TextCapitalization.sentences,
            decoration: const InputDecoration(hintText: 'Note, for example: stopped halfway', counterText: ''),
          ),
          const SizedBox(height: 14),
          Wrap(
            spacing: 10,
            runSpacing: 10,
            children: [
              SLButton('Save note', onPressed: () => _then(Future.value())),
              SLButton(
                s.counts ? 'Leave this swing out' : 'Count this swing',
                danger: s.counts,
                onPressed: () => _then(lab.edit(s, counts: !s.counts)),
              ),
              SLButton(
                'Move to another test',
                onPressed: () async {
                  final to = await chooseTest(context, 'Which test does it belong to?');
                  if (to?.$1 != null) await _then(lab.move(s, to!.$1!));
                },
              ),
              SLButton(
                'Open the swing',
                onPressed: () {
                  final all = numbered(widget.model.link.store), nav = Navigator.of(context);
                  final d = all.where((x) => x.e.sha256 == s.sha).firstOrNull;
                  if (d == null) return;
                  nav.pop();
                  nav.push(
                    MaterialPageRoute<void>(
                      builder: (_) => SwingPage(model: widget.model, start: d),
                    ),
                  );
                },
              ),
            ],
          ),
          if (s.counts)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Text('A swing you leave out stays saved, and the test asks for another.', style: t.quiet(14)),
            ),
        ],
      ),
    );
  }
}
