// The Lab: the test day. Every test with how far it is, swings that no test has, and sending it all to the Mac.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../data/club_link.dart';
import '../../data/swing_store.dart';
import '../../logic/days.dart';
import '../../logic/lab_tests.dart';
import '../icons.dart';
import '../share.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';
import 'lab_test_page.dart';

class LabPage extends StatelessWidget {
  final AppModel model;
  final VoidCallback onSettings;
  const LabPage({super.key, required this.model, required this.onSettings});

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: model.changes,
    builder: (context, _) {
      final t = SL.of(context), lab = model.lab, on = lab.active;
      final done = labTests.where(lab.complete).length;
      return PageList(
        children: [
          PageHead(
            'Lab',
            lede: lab.run == null
                ? 'The tests that check the club against video, the Rapsodo, an angle gauge and marker prints.'
                : done == labTests.length
                ? 'All tests done. Send everything to the Mac below.'
                : '$done of ${labTests.length} tests done.',
            child: on == null
                ? null
                : SLButton(
                    'Go on with ${on.title}',
                    primary: true,
                    big: true,
                    onPressed: () => openTest(context, model, on),
                  ),
          ),
          if (lab.problem.isNotEmpty)
            Container(
              width: double.infinity,
              color: t.warnBg,
              padding: const EdgeInsets.fromLTRB(edge, 12, edge, 12),
              child: Text(lab.problem, style: t.text(15, color: t.warn)),
            ),
          if (lab.fromEarlier) NewDay(model: model),
          Band(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const BandTitle('Tests'),
                for (final x in labTests) _TestRow(model: model, test: x),
                const SizedBox(height: 10),
                Text(
                  'The setup angle test runs on the Mac, with the club plugged in: in the project\'s commands folder, open '
                  '“10 Setup angles (USB)”. No swings needed.',
                  style: t.quiet(14),
                ),
              ],
            ),
          ),
          if (lab.loose.isNotEmpty) _Loose(model: model),
          _Send(model: model, onSettings: onSettings),
          if (lab.run != null)
            Band(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'These tests began ${longDay(dayKey(lab.run!.started))} at ${clock(lab.run!.started)}.',
                    style: t.quiet(14),
                  ),
                  SLLink('Start a new test day', onTap: () => _newDay(context, model)),
                ],
              ),
            ),
        ],
      );
    },
  );
}

/// The tests are from an earlier day: offers to begin again.
class NewDay extends StatelessWidget {
  final AppModel model;
  const NewDay({super.key, required this.model});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Band(
      sand: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Testing again today?', style: t.display(24)),
          const SizedBox(height: 6),
          Text(
            'These tests are from ${longDay(dayKey(model.lab.run!.started))}. Start a new test day, so that today\'s swings are counted on their own.',
            style: t.text(16),
          ),
          const SizedBox(height: 14),
          SLButton('Start a new test day', primary: true, onPressed: () => _newDay(context, model)),
        ],
      ),
    );
  }
}

Future<void> _newDay(BuildContext context, AppModel model) async {
  final sent = model.labSync.upToDate;
  final yes = await showDialog<bool>(
    context: context,
    builder: (context) => AlertDialog(
      backgroundColor: SL.of(context).panel,
      title: Text('Start a new test day?', style: SL.of(context).display(23)),
      content: Text(
        sent
            ? 'Every test begins again at zero. The Mac has the old one, and your swings stay on this phone. If the club still holds swings from then, connect it first.'
            : 'Every test begins again at zero. The Mac doesn\'t have the readings of this one yet: send them first. If the club still holds swings from then, connect it before that.',
        style: SL.of(context).text(15.5),
      ),
      actions: [
        SLButton('Keep this one', onPressed: () => Navigator.pop(context, false)),
        SLButton('Start new', danger: true, onPressed: () => Navigator.pop(context, true)),
      ],
    ),
  );
  if (yes == true) await model.lab.begin();
}

class _TestRow extends StatelessWidget {
  final AppModel model;
  final LabTest test;
  const _TestRow({required this.model, required this.test});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), lab = model.lab, n = lab.done(test);
    final waiting = test.optional ? 0 : lab.waiting(test).length;
    final under = lab.active == test
        ? 'Going on now'
        : waiting > 0
        ? '${count(waiting, 'reading')} to type in'
        : 'About ${test.minutes}';
    return Tappable(
      onTap: () => openTest(context, model, test),
      child: Container(
        padding: const EdgeInsets.symmetric(vertical: 13),
        decoration: BoxDecoration(
          border: Border(top: BorderSide(color: t.line)),
        ),
        child: Row(
          children: [
            SizedBox(
              width: 22,
              child: lab.complete(test)
                  ? Semantics(
                      label: 'done',
                      child: const ExcludeSemantics(child: StatusIcon('good')),
                    )
                  : const SizedBox.shrink(),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Text.rich(
                TextSpan(
                  children: [
                    TextSpan(
                      text: test.title,
                      style: t.text(16.5, weight: FontWeight.w600),
                    ),
                    TextSpan(
                      text: '\n$under',
                      style: t.quiet(14).copyWith(color: lab.active == test || waiting > 0 ? t.warn : null),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(width: 8),
            BigNumber('$n', unit: 'of ${test.swings}', size: 26),
            const SizedBox(width: 6),
            SLIconView(SLIcon.chevron, color: t.muted, size: 16),
          ],
        ),
      ),
    );
  }
}

/// Swings made today outside any test, or whose time was lost.
class _Loose extends StatelessWidget {
  final AppModel model;
  const _Loose({required this.model});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), all = model.lab.loose;
    return Band(
      sand: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const BandTitle('Not in a test'),
          Text(
            'Made before a test was started or after it was paused. Put each one where it belongs.',
            style: t.quiet(14),
          ),
          const SizedBox(height: 6),
          for (final e in all) LooseRow(model: model, e: e),
        ],
      ),
    );
  }
}

class LooseRow extends StatelessWidget {
  final AppModel model;
  final SwingEntry e;
  const LooseRow({super.key, required this.model, required this.e});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(
        children: [
          Expanded(
            child: Text(
              e.timeSource == 'received' ? 'Arrived ${clock(e.time)}, time lost' : 'Swing at ${clock(e.time)}',
              style: t.text(15.5, weight: FontWeight.w600),
            ),
          ),
          const SizedBox(width: 10),
          SLButton('Choose test', onPressed: () => _choose(context)),
        ],
      ),
    );
  }

  Future<void> _choose(BuildContext context) async {
    final t = await chooseTest(context, 'Which test was this swing in?', none: 'None of them');
    if (t == null) return;
    t.$1 == null ? await model.lab.ignore(e) : await model.lab.put(e, t.$1!);
  }
}

/// Which test; (null,) for [none], null when closed without a choice.
Future<(LabTest?,)?> chooseTest(BuildContext context, String title, {String? none}) =>
    showModalBottomSheet<(LabTest?,)>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      backgroundColor: SL.of(context).bg,
      builder: (context) => SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(edge, 0, edge, 24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(title, style: SL.of(context).display(24)),
            const SizedBox(height: 12),
            for (final x in labTests)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: SLButton(x.title, onPressed: () => Navigator.pop(context, (x,))),
              ),
            if (none != null) SLButton(none, onPressed: () => Navigator.pop(context, (null,))),
          ],
        ),
      ),
    );

/// Everything to the Mac in one tap, with what is there and what isn't.
class _Send extends StatefulWidget {
  final AppModel model;
  final VoidCallback onSettings;
  const _Send({required this.model, required this.onSettings});
  @override
  State<_Send> createState() => _SendState();
}

class _SendState extends State<_Send> {
  AppModel get m => widget.model;
  bool sending = false, tried = false;

  Future<void> _send() async {
    setState(() => sending = tried = true);
    await m.sendTests();
    if (mounted) setState(() => sending = false);
  }

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), lab = m.lab;
    final mine = <SwingEntry>[
      for (final x in labTests)
        for (final s in lab.swingsOf(x)) s.$2,
    ];
    final there = mine.where((e) => e.mac != null).length;
    final clips = [for (final e in mine) ...m.clips.of(e)], clipsThere = clips.where((c) => c.mac != null).length;
    final sheet = lab.run != null && m.labSync.upToDate;
    final cutting = m.filmer?.waiting ?? false;
    final busy = sending || m.sync.busy || m.clipSync.busy || m.labSync.busy;
    final onClub = m.link.state == LinkState.connected ? m.link.status?.unsent ?? 0 : 0;
    final all =
        mine.isNotEmpty &&
        there == mine.length &&
        clipsThere == clips.length &&
        sheet &&
        !cutting &&
        onClub == 0 &&
        lab.loose.isEmpty;
    Widget row(String name, bool ok, String value) => GoalRow(
      first: name == 'Swings',
      status: ok ? 'good' : null,
      name: name,
      under: ok
          ? 'on the Mac'
          : name == 'Test sheet'
          ? 'the readings and which test each swing is in'
          : 'not all on the Mac yet',
      value: value,
    );
    return Band(
      sand: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const BandTitle('Send it to the Mac'),
          if (mine.isEmpty)
            Text('Your test swings, videos and readings go to Swing Lab on the Mac from here.', style: t.text(15.5))
          else ...[
            if (all)
              Text(
                'The Mac has everything on this phone.',
                style: t.text(18, color: t.good, weight: FontWeight.w600),
              ),
            row('Swings', there == mine.length, '$there of ${mine.length}'),
            if (clips.isNotEmpty) row('Videos', clipsThere == clips.length, '$clipsThere of ${clips.length}'),
            row('Test sheet', sheet, sheet ? 'Sent' : 'Not sent'),
            if (cutting) Text('A video is still being saved.', style: t.text(15, color: t.warn)),
            if (lab.loose.isNotEmpty)
              Text('Some swings are not in a test yet: see above.', style: t.text(15, color: t.warn)),
            for (final e in mine)
              if (e.mac == null && (e.macError != null || e.club.isEmpty))
                Text(
                  'Swing at ${clock(e.time)}: '
                  '${e.macError == null ? 'choose its club on its page, then send again' : 'the Mac could not save it (${e.macError})'}.',
                  style: t.text(15, color: t.warn),
                ),
            if (onClub > 0)
              Text(
                '${count(onClub, 'swing')} still on the club. Wait until ${onClub == 1 ? 'it is' : 'they are'} on the phone.',
                style: t.text(15, color: t.warn),
              ),
          ],
          const SizedBox(height: 14),
          if (m.pairing == null) ...[
            Text('First pair this phone with the Mac, in Settings under Swing Lab on your Mac.', style: t.text(15.5)),
            const SizedBox(height: 10),
          ],
          Wrap(
            spacing: 10,
            runSpacing: 10,
            children: [
              if (m.pairing == null)
                SLButton('Open Settings', primary: true, big: true, onPressed: widget.onSettings)
              else
                SLButton(
                  busy ? 'Sending…' : 'Send everything to the Mac',
                  primary: true,
                  big: true,
                  onPressed: busy || mine.isEmpty ? null : _send,
                ),
              Builder(
                builder: (context) => SLButton(
                  'Share with AirDrop',
                  big: true,
                  onPressed: busy || mine.isEmpty ? null : () => unawaited(shareTests(context, m)),
                ),
              ),
            ],
          ),
          if (tried || busy)
            for (final s in [m.sync.message, m.clipSync.message, m.labSync.message])
              if (s.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(s, style: t.quiet(14.5)),
                ),
          const SizedBox(height: 8),
          Text('Sending again is safe: nothing arrives twice. Everything stays on this phone too.', style: t.quiet(14)),
        ],
      ),
    );
  }
}
