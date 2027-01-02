// Today: the club on the grass with the latest practice day in one line, the last swing (what to take from it, its speed,
// where it met the ball, its face), the day against the goals and the day's swings. While the phone is with the club,
// the top is the club's state and its buttons instead.
import 'package:material_ui/material_ui.dart';

import '../../data/club_link.dart';
import '../../data/swing_store.dart';
import '../../logic/days.dart';
import '../../logic/goals.dart';
import '../../logic/progress.dart';
import '../face_map.dart';
import '../icons.dart';
import '../shell.dart';
import '../tee.dart';
import '../tokens.dart';
import '../widgets.dart';
import 'day_page.dart';
import 'film_page.dart';
import 'swing_page.dart';

class TodayPage extends StatelessWidget {
  final AppModel model;
  final ValueChanged<int> goTab;
  const TodayPage({super.key, required this.model, required this.goTab});

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: model.changes,
    builder: (context, _) {
      final link = model.link, g = model.prefs.goals;
      final days = byDay(link.store);
      final today = dayKey(DateTime.now());
      final (day, swings) = days.isEmpty ? (today, <DaySwing>[]) : days.first;
      final entries = [for (final s in swings) s.e];
      return PageList(
        children: [
          if (link.running)
            _Live(model: model)
          else
            _Hero(model: model, day: day, isToday: day == today, swings: swings),
          if (swings.isNotEmpty) ...[
            _LastSwing(model: model, s: swings.last, day: entries),
            VsGoals(
              g: g,
              day: entries,
              title: day == today ? 'Today against your goals' : 'That day against your goals',
            ),
            Band(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const BandTitle('Swings'),
                  for (final s in swings.reversed.take(12)) SwingListRow(model: model, s: s),
                  const SizedBox(height: 6),
                  Wrap(
                    spacing: 24,
                    children: [
                      SLLink('See the whole day', onTap: () => openDay(context, model, day)),
                      SLLink('All swings', onTap: () => goTab(1)),
                    ],
                  ),
                ],
              ),
            ),
          ],
        ],
      );
    },
  );
}

/// The picture of the club with the day in words. Light: above the words, one corner rounded like a bunker's edge.
/// Dark: behind them, fading into the page.
class _Hero extends StatelessWidget {
  final AppModel model;
  final String day;
  final bool isToday;
  final List<DaySwing> swings;
  const _Hero({required this.model, required this.day, required this.isToday, required this.swings});

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), g = model.prefs.goals, wide = MediaQuery.sizeOf(context).width;
    final n = swings.length, on = swings.where((s) => onGoal(s.e, g)).length;
    final speed = meanOf(swings.map((s) => s.e.speedMph));
    final faces = swings.where((s) => s.e.faceDeg != null).length;
    final faceOn = swings.where((s) => metric('face', s.e, g, const []).status == 'good').length;
    final sub = n == 0
        ? 'Connect the club, press its button at address, hold still, then swing.'
        : [
            if (speed != null) 'Average club speed ${f1(speed)} mph.',
            if (faces > 0) 'Face within ${goalText(g.faceTolDeg)}° on $faceOn of $faces.',
            'All estimates.',
          ].join(' ');
    final tall = (wide * (t.night ? 0.86 : 0.6)).clamp(170.0, 420.0);
    final picture = Image.asset(
      'assets/scenery/club-${t.night ? 'night' : 'day'}.jpg',
      height: tall,
      width: double.infinity,
      fit: BoxFit.cover,
      alignment: const Alignment(0.12, 0.2),
      excludeFromSemantics: true,
      gaplessPlayback: true,
    );
    final words = OnGreen(
      look: t.onGreen,
      child: Builder(
        builder: (context) {
          final t = SL.of(context);
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                [
                  isToday ? 'Today' : 'Last practice, ${dayTitle(day)}',
                  if (n > 0) clubsOf(swings).join(', '),
                ].join(' · '),
                style: t.quiet(15.5, weight: FontWeight.w600),
              ),
              const SizedBox(height: 8),
              Semantics(
                header: true,
                child: Text(
                  n == 0
                      ? 'Your first swing goes here'
                      : '${inWords(n)} swing${n == 1 ? '' : 's'}, ${on == 0 ? 'none' : inWords(on).toLowerCase()} on goal',
                  style: t.display(42, height: 1.05),
                ),
              ),
              const SizedBox(height: 12),
              Text(sub, style: t.text(16.5)),
              const SizedBox(height: 20),
              Wrap(
                spacing: 10,
                runSpacing: 10,
                children: [
                  SLButton('Connect the club', primary: true, big: true, dot: true, onPressed: model.link.start),
                  if (model.filmer != null) FilmButton(model),
                ],
              ),
              if (model.link.message.isNotEmpty && !model.link.running) ...[
                const SizedBox(height: 12),
                Text(model.link.message, key: const Key('club-state'), style: t.quiet(14)),
              ],
            ],
          );
        },
      ),
    );
    if (!t.night) {
      return Container(
        color: t.brand,
        child: Column(
          children: [
            ClipRRect(
              borderRadius: BorderRadius.only(bottomLeft: Radius.circular(tall * 0.42)),
              child: picture,
            ),
            Padding(padding: const EdgeInsets.fromLTRB(edge, 24, edge, 34), child: words),
          ],
        ),
      );
    }
    return Container(
      color: t.bg,
      child: Stack(
        children: [
          picture,
          // out of the top bar and into the page
          Container(
            height: tall + 1,
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topCenter,
                end: Alignment.bottomCenter,
                stops: const [0, 0.2, 0.55, 1],
                colors: [t.bg.withValues(alpha: 0.75), t.bg.withValues(alpha: 0), t.bg.withValues(alpha: 0.12), t.bg],
              ),
            ),
          ),
          Padding(padding: EdgeInsets.fromLTRB(edge, tall * 0.82, edge, 30), child: words),
        ],
      ),
    );
  }
}

/// With the club: its state in large words, its battery, arm and done.
class _Live extends StatelessWidget {
  final AppModel model;
  const _Live({required this.model});
  ClubLink get link => model.link;
  @override
  Widget build(BuildContext context) {
    final st = link.status, on = link.state == LinkState.connected;
    final (big, small) = !on
        ? ('Looking for the club', link.message.startsWith('Looking') ? 'Press its button to wake it.' : link.message)
        : link.receiving != null
        ? ('Receiving ${link.receiving}', 'It shows up below in a moment.')
        : switch (st?.state) {
            'armed' => ('Armed', 'Swing when ready.'),
            'swinging' => ('Swing!', ''),
            'saving' => ('Saving the swing', ''),
            'error' => ('Problem', 'The club reports a problem: see the Club page.'),
            _ => ('Ready', "Press the club's button at address, or Arm here."),
          };
    return Band(
      green: true,
      padding: const EdgeInsets.fromLTRB(edge, 26, edge, 32),
      child: Builder(
        builder: (context) {
          final t = SL.of(context);
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                [link.clubs.current, if (st?.batteryPct != null) 'battery ${st!.batteryPct} %'].join(' · '),
                style: t.text(15.5, color: (st?.lowBattery ?? false) ? t.bad : t.muted, weight: FontWeight.w600),
              ),
              const SizedBox(height: 8),
              Semantics(
                liveRegion: true,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      big,
                      key: const Key('club-state'),
                      style: t.display(on && link.armed ? 62 : 44, color: on && link.armed ? t.pop : null),
                    ),
                    if (small.isNotEmpty) ...[const SizedBox(height: 8), Text(small, style: t.text(16.5))],
                  ],
                ),
              ),
              const SizedBox(height: 22),
              Wrap(
                spacing: 10,
                runSpacing: 10,
                children: [
                  if (on)
                    SLButton(
                      link.armed ? 'Cancel arming' : 'Arm',
                      primary: true,
                      big: true,
                      onPressed: () => link.armOrCancel(),
                    ),
                  if (model.filmer != null) FilmButton(model),
                  SLButton(on ? 'Done' : 'Stop looking', big: true, onPressed: () => link.stop()),
                ],
              ),
              TeeNext(model),
            ],
          );
        },
      ),
    );
  }
}

class _LastSwing extends StatelessWidget {
  final AppModel model;
  final DaySwing s;
  final List<SwingEntry> day;
  const _LastSwing({required this.model, required this.s, required this.day});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), g = model.prefs.goals;
    final v = verdict(s.e, g, day);
    final speed = metric('speed', s.e, g, day),
        face = metric('face', s.e, g, day),
        tempo = metric('tempo', s.e, g, day);
    return Band(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Last swing, number ${s.n} at ${clock(s.e.time)}', style: t.quiet(15, weight: FontWeight.w600)),
          const SizedBox(height: 6),
          VerdictText(v, size: 31),
          const SizedBox(height: 16),
          SpeedNumber(speed),
          StrikesOf(
            model: model,
            swings: [s.e],
            // the picture only for a hit there is a spot for; an air swing says so in a line
            builder: (context, k) =>
                Padding(padding: const EdgeInsets.only(top: 22, bottom: 12), child: ContactOne(k?.first, brief: true)),
          ),
          if (face.has) GoalRow.of(face),
          // tempo only when the verdict may be about it, or there is no face
          if (tempo.status == 'warn' || !face.has) GoalRow.of(tempo),
          const SizedBox(height: 14),
          SLButton('Open this swing', onPressed: () => openSwing(context, model, s)),
        ],
      ),
    );
  }
}

/// The verdict in the look's letters, with "estimate" beside it when it rests on one.
class VerdictText extends StatelessWidget {
  final Verdict v;
  final double size;
  const VerdictText(this.v, {super.key, required this.size});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Semantics(
      header: true,
      child: Text.rich(
        TextSpan(
          children: [
            TextSpan(text: v.verdict, style: t.display(size)),
            if (v.estimate) TextSpan(text: '  estimate', style: t.quiet(15)),
          ],
        ),
      ),
    );
  }
}

/// A swing's club speed, as large as the page allows.
class SpeedNumber extends StatelessWidget {
  final Metric speed;
  const SpeedNumber(this.speed, {super.key});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), goal = speed.status;
    return MergeSemantics(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          BigNumber(speed.text, unit: speed.has ? 'mph' : '', size: 92),
          const SizedBox(height: 4),
          Text(
            [
              'Club speed',
              if (speed.has) speed.est,
              ...speed.context,
              if (goal != null) goal == 'good' ? 'reached' : 'not reached',
            ].join(', '),
            style: t.quiet(15),
          ),
        ],
      ),
    );
  }
}

String goalText(double v) => v == v.roundToDouble() ? v.toStringAsFixed(0) : '$v';

/// A practice day against the goals (Today and the day's own page).
class VsGoals extends StatelessWidget {
  final Goals g;
  final List<SwingEntry> day;
  final String title;
  const VsGoals({super.key, required this.g, required this.day, this.title = 'The day against your goals'});
  @override
  Widget build(BuildContext context) {
    int good(String k) => day.where((e) => metric(k, e, g, const []).status == 'good').length;
    final t = SL.of(context), n = day.length, tempoOn = good('tempo'), faceOn = good('face');
    final faceN = day.where((e) => e.faceDeg != null).length;
    final speeds = day.map((e) => e.speedMph).whereType<double>().toList(), avg = meanOf(speeds);
    return Band(
      sand: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          BandTitle(title),
          GoalRow(
            first: true,
            status: g.speedTargetMph == null || avg == null
                ? null
                : avg >= g.speedTargetMph!
                ? 'good'
                : 'warn',
            name: 'Average speed',
            under: speeds.isEmpty
                ? 'no speeds yet'
                : [
                    if (g.speedTargetMph != null) 'goal ${goalText(g.speedTargetMph!)} mph',
                    'best ${f1(speeds.reduce((a, b) => a > b ? a : b))}',
                  ].join(', '),
            value: f1(avg),
            unit: avg == null ? '' : 'mph',
          ),
          if (faceN > 0)
            GoalRow(
              status: faceOn == faceN ? 'good' : 'warn',
              name: 'Face on goal',
              under: 'within ${goalText(g.faceTolDeg)}° at impact',
              value: '$faceOn',
              unit: 'of $faceN',
            ),
          GoalRow(
            status: tempoOn == n ? 'good' : 'warn',
            name: 'Tempo on goal',
            under: '${goalText(g.tempoRatio)} to 1, ±${goalText(g.tempoTolPct)} %',
            value: '$tempoOn',
            unit: 'of $n',
          ),
          const SizedBox(height: 8),
          Text('These are estimates until a reference session checks them.', style: t.quiet(14)),
        ],
      ),
    );
  }
}

/// One swing in a list: on goal or not, "Swing N", face, time, and club speed as its one big number.
class SwingListRow extends StatelessWidget {
  final AppModel model;
  final DaySwing s;
  const SwingListRow({super.key, required this.model, required this.s});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), e = s.e, g = model.prefs.goals;
    final face = metric('face', e, g, const []);
    final under = [
      if (face.has) 'face ${face.text}°${face.suffix}',
      clock(e.time),
    ].where((x) => x.isNotEmpty).join(', ');
    return Tappable(
      onTap: () => openSwing(context, model, s),
      child: Container(
        padding: const EdgeInsets.symmetric(vertical: 11),
        decoration: BoxDecoration(
          border: Border(top: BorderSide(color: t.line)),
        ),
        child: Row(
          children: [
            SizedBox(width: 22, child: StatusIcon(onGoal(e, g) ? 'good' : 'warn')),
            const SizedBox(width: 12),
            Expanded(
              child: Text.rich(
                TextSpan(
                  children: [
                    TextSpan(
                      text: 'Swing ${s.n}',
                      style: t.text(16, weight: FontWeight.w600),
                    ),
                    TextSpan(text: '\n$under', style: t.quiet(14)),
                  ],
                ),
              ),
            ),
            const SizedBox(width: 8),
            BigNumber(f1(e.speedMph), unit: e.speedMph == null ? '' : 'mph', size: 26),
            const SizedBox(width: 6),
            SLIconView(SLIcon.chevron, color: t.muted, size: 16),
          ],
        ),
      ),
    );
  }
}
