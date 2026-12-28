// Recently deleted: swings the player deleted, for 30 days (swing_store.dart keepDeleted). Restore puts one back.
import 'package:material_ui/material_ui.dart';

import '../../data/swing_store.dart';
import '../../logic/days.dart';
import '../../logic/goals.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';

class DeletedPage extends StatelessWidget {
  final SwingStore store;
  const DeletedPage({super.key, required this.store});

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: topBar(context, back: true),
    body: ListenableBuilder(
      listenable: store,
      builder: (context, _) {
        final t = SL.of(context);
        final gone = store.deleted;
        String left(SwingEntry e) {
          final d = e.deletedAt!.add(keepDeleted).difference(DateTime.now()).inDays;
          return d < 1 ? 'goes today' : '$d day${d == 1 ? '' : 's'} left';
        }

        return PageList(
          children: [
            PageHead(
              'Recently deleted',
              lede:
                  '${gone.isEmpty ? 'Nothing here. ' : ''}Deleted swings stay for 30 days, then they are gone from this phone. '
                  'A swing that was sent to the Mac stays on the Mac.',
            ),
            if (gone.isNotEmpty)
              Band(
                child: Column(
                  children: [
                    for (final (i, e) in gone.indexed)
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.symmetric(vertical: 14),
                        decoration: BoxDecoration(
                          border: i == 0 ? null : Border(top: BorderSide(color: t.line)),
                        ),
                        child: Wrap(
                          alignment: WrapAlignment.spaceBetween,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          spacing: 12,
                          runSpacing: 10,
                          children: [
                            Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  '${e.time == null ? 'No date' : '${shortDay(dayKey(e.time!))}, ${clock(e.time)}'}, ${clubName(e)}',
                                  style: t.text(16, weight: FontWeight.w600),
                                ),
                                Text('${f1(e.speedMph)} mph, ${left(e)}', style: t.quiet(14)),
                              ],
                            ),
                            SLButton('Restore', onPressed: () => store.restore(e)),
                          ],
                        ),
                      ),
                  ],
                ),
              ),
          ],
        );
      },
    ),
  );
}
