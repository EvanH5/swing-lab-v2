// One practice day: its scorecard, where the hits met the face, where the face pointed, and the day against the goals.
import 'package:material_ui/material_ui.dart';

import '../../logic/days.dart';
import '../../logic/goals.dart';
import '../../logic/progress.dart';
import '../face_map.dart';
import '../instruments.dart';
import '../path_view.dart';
import '../share.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';
import 'swing_page.dart';
import 'today_page.dart';

/// [club]: only that club's swings ('' = every club), as filtered on the page it was opened from.
void openDay(BuildContext context, AppModel model, String day, {String club = ''}) => Navigator.of(context).push(
  MaterialPageRoute(
    builder: (_) => DayPage(model: model, day: day, club: club),
  ),
);

class DayPage extends StatefulWidget {
  final AppModel model;
  final String day, club;
  const DayPage({super.key, required this.model, required this.day, this.club = ''});
  @override
  State<DayPage> createState() => _DayPageState();
}

class _DayPageState extends State<DayPage> {
  late String day = widget.day;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: topBar(context, back: true),
    body: ListenableBuilder(
      listenable: widget.model.changes,
      builder: (context, _) {
        final model = widget.model, club = widget.club, g = model.prefs.goals, t = SL.of(context);
        final all = numbered(model.link.store);
        final whole = all.where((s) => s.day == day).toList(), swings = inRange(whole, club: club);
        final entries = [for (final s in swings) s.e];
        final days = {for (final s in inRange(all, club: club)) s.day};
        final before = days.where((d) => d.compareTo(day) < 0).lastOrNull;
        final after = days.where((d) => d.compareTo(day) > 0).firstOrNull;
        final speeds = entries.map((e) => e.speedMph).whereType<double>();
        void open(DaySwing s) => openSwing(context, model, s);
        return PageList(
          key: ValueKey(day), // another day starts at its top
          children: [
            PageHead(
              longDay(day),
              lede: swings.isEmpty
                  ? 'No swings on this day any more.'
                  : '${clubsOf(swings).join(', ')}'
                        '${whole.length > swings.length ? ' (${count(whole.length, 'swing')} with every club)' : ''}',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (swings.isNotEmpty) ...[
                    Facts([
                      (f1(meanOf(speeds)), speeds.isEmpty ? '' : 'mph', 'average speed'),
                      ('${swings.length}', '', swings.length == 1 ? 'swing' : 'swings'),
                      ('${entries.where((e) => onGoal(e, g)).length}', '', 'on goal'),
                    ]),
                    const SizedBox(height: 20),
                  ],
                  Row(
                    children: [
                      ArrowButton(
                        forward: false,
                        label: 'The practice day before',
                        onTap: before == null ? null : () => setState(() => day = before),
                      ),
                      const SizedBox(width: 10),
                      ArrowButton(
                        forward: true,
                        label: 'The practice day after',
                        onTap: after == null ? null : () => setState(() => day = after),
                      ),
                    ],
                  ),
                ],
              ),
            ),
            if (swings.isNotEmpty)
              StrikesOf(
                model: model,
                swings: entries,
                builder: (context, strikes) => Column(
                  children: [
                    Band(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          BandTitle(largeText(context) ? 'Swings' : 'Scorecard'),
                          if (largeText(context)) // the card's columns would be too narrow to read
                            for (final s in swings) SwingListRow(model: model, s: s)
                          else
                            PathsOf(
                              model: model,
                              swings: entries,
                              builder: (context, paths) =>
                                  Scorecard(swings: swings, strikes: strikes, paths: paths, goals: g, onOpen: open),
                            ),
                        ],
                      ),
                    ),
                    ContactDay(
                      strikes: strikes,
                      numbers: [for (final s in swings) s.n],
                      onOpen: (i) => open(swings[i]),
                    ),
                  ],
                ),
              ),
            if (FaceFan.shows(swings))
              Band(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const BandTitle('Where the face pointed'),
                    FaceFan(swings: swings, goals: g, onOpen: open),
                    const SizedBox(height: 12),
                    Text(
                      'Seen from above, the target straight ahead. The green wedge is your ±${goalText(g.faceTolDeg)}° goal and '
                      'longer lines are faster swings. Angles are drawn six times larger than they were${FaceFan.cuts(swings, g.faceTolDeg) ? ', and stop at the edge' : ''}. Tap a swing to open it.',
                      style: t.quiet(14),
                    ),
                  ],
                ),
              ),
            if (swings.isNotEmpty) ...[
              VsGoals(g: g, day: entries),
              Band(
                child: Builder(
                  builder: (context) => Align(
                    alignment: Alignment.centerLeft,
                    child: SLButton(
                      'Share these swings…',
                      onPressed: () => shareSwings(context, model, swings: entries),
                    ),
                  ),
                ),
              ),
            ],
          ],
        );
      },
    ),
  );
}
