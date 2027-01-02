// Club: the Bluetooth connection to the club (the website's Lab › Record, phone-sized): its state, battery, swings stored
// on it, problems it reports, and the arm / done buttons.
import 'package:material_ui/material_ui.dart';

import '../../data/club_link.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';

class ClubPage extends StatelessWidget {
  final AppModel model;
  const ClubPage({super.key, required this.model});

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([model.link, model.link.store]),
    builder: (context, _) {
      final t = SL.of(context);
      final l = model.link, st = l.status, on = l.state == LinkState.connected;
      Widget kv(String k, String v, {Color? color, bool first = false}) => MergeSemantics(
        child: Container(
          padding: const EdgeInsets.symmetric(vertical: 12),
          decoration: BoxDecoration(
            border: first ? null : Border(top: BorderSide(color: t.line)),
          ),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(child: Text(k, style: t.quiet(15.5))),
              const SizedBox(width: 16),
              Expanded(
                child: Text(
                  v,
                  textAlign: TextAlign.right,
                  style: t.text(15.5, color: color ?? t.ink, weight: FontWeight.w600),
                ),
              ),
            ],
          ),
        ),
      );
      final state = switch (l.state) {
        LinkState.off => 'Not connected',
        LinkState.looking => 'Looking for it',
        LinkState.connected => switch (st?.state) {
          'armed' => 'Armed',
          'swinging' => 'Swinging',
          'saving' => 'Saving a swing',
          'error' => 'Problem',
          _ => 'Connected',
        },
      };
      final problems = [
        if (st?.sensorError ?? false) 'a fault in its sensor',
        if (st?.flashError ?? false) 'a fault in its memory',
        if (st?.storeFull ?? false) 'its memory is full, so unsent swings may be overwritten',
        if ((st?.dropped ?? 0) > 0) st!.dropped == 1 ? '1 unsent swing was overwritten' : '${st.dropped} unsent swings were overwritten',
        if ((st?.lost ?? 0) > 0) st!.lost == 1 ? '1 swing was lost to a power cut' : '${st.lost} swings were lost to a power cut',
        if (st?.batteryFault ?? false) 'its battery reading is wrong (check the battery wiring)',
      ];
      return PageList(
        children: [
          PageHead(
            l.clubs.current,
            child: Builder(
              builder: (context) {
                final t = SL.of(context);
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      state,
                      style: t.text(
                        20,
                        color: on && st?.state == 'error'
                            ? t.bad
                            : on && l.armed
                            ? t.pop
                            : on
                            ? t.good
                            : t.muted,
                        weight: FontWeight.w600,
                      ),
                    ),
                    if (st?.batteryPct != null) ...[
                      const SizedBox(height: 18),
                      Facts(size: 58, [
                        (
                          '${st!.batteryPct}',
                          '%',
                          'battery${st.charging
                              ? ', charging'
                              : st.lowBattery
                              ? ', low'
                              : ''}',
                        ),
                        ('${st.stored}', '', 'swings on the club'),
                      ]),
                    ],
                    const SizedBox(height: 22),
                    Wrap(
                      spacing: 10,
                      runSpacing: 10,
                      children: [
                        if (!l.running)
                          SLButton('Connect the club', primary: true, big: true, dot: true, onPressed: l.start),
                        if (on)
                          SLButton(
                            l.armed ? 'Cancel arming' : 'Arm',
                            primary: true,
                            big: true,
                            onPressed: () => l.armOrCancel(),
                          ),
                        if (l.running)
                          SLButton(on ? 'Done (club sleeps)' : 'Stop looking', big: true, onPressed: () => l.stop()),
                      ],
                    ),
                  ],
                );
              },
            ),
          ),
          Band(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (problems.isNotEmpty)
                  Container(
                    width: double.infinity,
                    color: t.warnBg,
                    margin: const EdgeInsets.only(bottom: 18),
                    padding: const EdgeInsets.all(14),
                    child: Text(
                      'The club reports: ${problems.join('; ')}.',
                      style: t.text(15.5, color: t.warn, weight: FontWeight.w600),
                    ),
                  ),
                kv('Swings on this phone', '${l.store.list.length}', first: true),
                if (st != null)
                  kv(
                    'Swings on the club',
                    '${st.stored}${st.stored == 0
                        ? ''
                        : st.unsent == 0
                        ? ', all on the phone'
                        : ', ${st.unsent} not on the phone yet'}',
                  ),
                if (st?.tempC != null) kv('Temperature', '${st!.tempC!.toStringAsFixed(1)} °C'),
                if (l.message.isNotEmpty && !on) kv('Last message', l.message),
                const SizedBox(height: 14),
                Text(
                  'The club sends every swing it stores over Bluetooth. Once the phone has it, the club may reuse the space. '
                  'Done puts the club to sleep; its button wakes it.\n\n'
                  'Which club it is, and its length, are in Settings (the gear, top right).',
                  style: t.quiet(15),
                ),
              ],
            ),
          ),
        ],
      );
    },
  );
}
