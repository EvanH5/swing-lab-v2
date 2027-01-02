// Swings: the practice calendar, then every practice day, newest first, for every club or one. A day opens its own page.
import 'package:material_ui/material_ui.dart';

import '../../logic/days.dart';
import '../../logic/goals.dart';
import '../../logic/progress.dart';
import '../icons.dart';
import '../instruments.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';
import 'day_page.dart';
import 'videos_page.dart';

class SwingsPage extends StatefulWidget {
  final AppModel model;
  const SwingsPage({super.key, required this.model});
  @override
  State<SwingsPage> createState() => _SwingsPageState();
}

class _SwingsPageState extends State<SwingsPage> {
  String club = '';

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.model.changes,
    builder: (context, _) {
      final t = SL.of(context), g = widget.model.prefs.goals;
      final all = numbered(widget.model.link.store), clubs = clubsOf(all);
      final picked = clubs.contains(club) ? club : ''; // its last swing may have been deleted
      final mine = inRange(all, club: picked), days = daySummaries(mine, g);
      void open(String day) => openDay(context, widget.model, day, club: picked);
      String? month;
      return PageList(
        children: [
          if (all.isEmpty)
            PageHead(
              'Swings',
              lede: 'No swings on this phone yet. Connect the club on Today, then swing.',
              child: widget.model.filmer == null && widget.model.clips.all.isEmpty
                  ? null
                  : SLButton('Videos', onPressed: () => openVideos(context, widget.model)),
            )
          else
            PageHead(
              'Swings',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Facts([
                    ('${mine.length}', '', mine.length == 1 ? 'swing' : 'swings'),
                    ('${days.length}', '', days.length == 1 ? 'practice day' : 'practice days'),
                    ('${mine.where((s) => onGoal(s.e, g)).length}', '', 'on goal'),
                  ]),
                  const SizedBox(height: 24),
                  PracticeCalendar(days: days, onOpen: open),
                  const SizedBox(height: 10),
                  Text('A bigger dot is more swings, a brighter one more of them on goal.', style: t.onGreen.quiet(14)),
                  if (widget.model.filmer != null || widget.model.clips.all.isNotEmpty) ...[
                    const SizedBox(height: 14),
                    SLButton('Videos', onPressed: () => openVideos(context, widget.model)),
                  ],
                ],
              ),
            ),
          if (days.isNotEmpty)
            Band(
              padding: const EdgeInsets.fromLTRB(edge, 24, edge, 24),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (clubs.length > 1)
                    ClubFilter(clubs: clubs, value: picked, onChanged: (c) => setState(() => club = c)),
                  for (final d in days) ...[
                    if (monthOf(d.day) != month)
                      Padding(
                        padding: EdgeInsets.only(top: month == null && clubs.length < 2 ? 0 : 24, bottom: 10),
                        child: Semantics(header: true, child: Text(month = monthOf(d.day), style: t.display(25))),
                      ),
                    _DayRow(d, g, onTap: () => open(d.day)),
                  ],
                ],
              ),
            ),
        ],
      );
    },
  );
}

class _DayRow extends StatelessWidget {
  final DaySummary d;
  final Goals g;
  final VoidCallback onTap;
  const _DayRow(this.d, this.g, {required this.onTap});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), n = d.swings.length, big = largeText(context);
    final speed = BigNumber(f1(d.speed), unit: d.speed == null ? '' : 'mph', size: 27);
    return Tappable(
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.symmetric(vertical: 14),
        decoration: BoxDecoration(
          border: Border(top: BorderSide(color: t.line)),
        ),
        child: Row(
          children: [
            SizedBox(
              width: 58,
              child: FittedBox(
                fit: BoxFit.scaleDown,
                alignment: Alignment.centerLeft,
                child: Text('${DateTime.parse(d.day).day}', style: t.display(42, height: 1)),
              ),
            ),
            const SizedBox(width: 6),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '${weekday(d.day)}, ${clubsOf(d.swings).join(', ')}',
                    style: t.text(16, weight: FontWeight.w600),
                  ),
                  Text(
                    '${count(n, 'swing')}, ${d.onGoalN} on goal${_onMac(d.swings.map((s) => s.e.mac != null))}',
                    style: t.quiet(14),
                  ),
                  const SizedBox(height: 8),
                  SwingBars([for (final s in d.swings) s.e], g),
                  if (big) ...[const SizedBox(height: 6), speed],
                ],
              ),
            ),
            if (!big) ...[const SizedBox(width: 12), speed],
            const SizedBox(width: 6),
            SLIconView(SLIcon.chevron, color: t.muted, size: 16),
          ],
        ),
      ),
    );
  }
}

/// ", all on the Mac" / ", 3 on the Mac" / "" (none sent yet).
String _onMac(Iterable<bool> sent) {
  final n = sent.where((s) => s).length;
  return n == 0
      ? ''
      : n == sent.length
      ? ', all on the Mac'
      : ', $n on the Mac';
}
