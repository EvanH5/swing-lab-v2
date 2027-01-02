// One swing: what to take from it, its speed and how the club turned, then the face, the contact and the tempo, each with
// its drawing, the details (folded), and previous / next swing. The club and a note can be changed, and the swing deleted
// (30 days to restore it).
import 'package:material_ui/material_ui.dart';

import '../../data/clips.dart';
import '../../logic/days.dart';
import '../../logic/goals.dart';
import '../face_map.dart';
import '../instruments.dart';
import '../path_view.dart';
import '../shell.dart';
import '../tee.dart';
import '../tokens.dart';
import '../widgets.dart';
import 'edit_swing.dart';
import 'replay_page.dart';
import 'today_page.dart';
import 'videos_page.dart';

void openSwing(BuildContext context, AppModel model, DaySwing s) => Navigator.of(context).push(
  MaterialPageRoute(
    builder: (_) => SwingPage(model: model, start: s),
  ),
);

class SwingPage extends StatefulWidget {
  final AppModel model;
  final DaySwing start;
  const SwingPage({super.key, required this.model, required this.start});
  @override
  State<SwingPage> createState() => _SwingPageState();
}

class _SwingPageState extends State<SwingPage> {
  late DaySwing s = widget.start;
  bool details = false;
  (List<(double, double)>, double?, double?, double?)? curve;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final e = s.e;
    (List<(double, double)>, double?, double?, double?) got = (const [], null, null, null);
    try {
      final summary = (await widget.model.link.store.record(e)).summary;
      final end = (await widget.model.paths.of(e)).endMs;
      got = profileOf(summary, e.values, endMs: end);
    } catch (_) {
      // no curve: the page says so
    }
    if (mounted && identical(e, s.e)) setState(() => curve = got); // not over the swing it has moved on to
  }

  bool deleting = false; // a second tap would close the page behind this one too

  Future<void> _delete() async {
    if (deleting) return;
    setState(() => deleting = true);
    final store = widget.model.link.store, e = s.e, name = 'Swing ${s.n}';
    final says = ScaffoldMessenger.of(context), nav = Navigator.of(context);
    try {
      await store.delete(e);
    } catch (err) {
      says.showSnackBar(SnackBar(content: Text('Not deleted: $err')));
      if (mounted) setState(() => deleting = false);
      return;
    }
    if (mounted) nav.pop();
    says.showSnackBar(
      SnackBar(
        duration: const Duration(seconds: 6),
        persist: false,
        content: Text('$name deleted. It stays in Settings › Recently deleted for 30 days.'),
        action: SnackBarAction(label: 'Undo', onPressed: () => store.restore(e)),
      ),
    );
  }

  void _go(DaySwing x) {
    setState(() {
      s = x;
      curve = null;
    });
    _load();
  }

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    final g = widget.model.prefs.goals;
    final day = numbered(widget.model.link.store).where((x) => x.day == s.day).toList();
    final dayE = day.map((x) => x.e).toList();
    final i = day.indexWhere((x) => x.e.file == s.e.file);
    final prev = i > 0 ? day[i - 1] : null, next = i >= 0 && i < day.length - 1 ? day[i + 1] : null;
    final v = verdict(s.e, g, dayE);
    final e = s.e;
    String pm(String k, double? v, String u) {
      final s = estText(k, e, v).replaceFirst(RegExp('^est ?'), '');
      return s.isEmpty ? '' : ' $s$u';
    }

    String val(String k, [int d = 1, String unit = '']) {
      final x = e.num(k);
      return x == null ? '–' : '${x.toStringAsFixed(d)}$unit';
    }

    Widget dl(String k, String v) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        children: [
          Expanded(child: Text(k, style: t.quiet(15))),
          const SizedBox(width: 10),
          Text(v, style: t.text(15, weight: FontWeight.w600)),
        ],
      ),
    );
    Widget sub(String title) => Padding(
      padding: const EdgeInsets.only(top: 18, bottom: 4),
      child: Text(title, style: t.display(20)),
    );
    final speed = metric('speed', e, g, dayE), face = metric('face', e, g, dayE), tempo = metric('tempo', e, g, dayE);

    return Scaffold(
      appBar: topBar(context, back: true),
      body: PageList(
        key: ValueKey(e.file), // another swing starts at its top
        children: [
          Band(
            green: true,
            padding: const EdgeInsets.fromLTRB(edge, 14, edge, 24),
            child: Builder(
              builder: (context) {
                final t = SL.of(context), c = curve;
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            'Swing ${s.n} of ${day.length}\n'
                            '${[shortDay(s.day), clock(e.time), clubName(e)].where((x) => x.isNotEmpty).join(', ')}',
                            style: t.quiet(15, weight: FontWeight.w600),
                          ),
                        ),
                        const SizedBox(width: 10),
                        ArrowButton(
                          forward: false,
                          label: 'Previous swing',
                          onTap: prev == null ? null : () => _go(prev),
                        ),
                        const SizedBox(width: 8),
                        ArrowButton(forward: true, label: 'Next swing', onTap: next == null ? null : () => _go(next)),
                      ],
                    ),
                    const SizedBox(height: 14),
                    VerdictText(v, size: 32),
                    if (e.note.isNotEmpty)
                      Padding(
                        padding: const EdgeInsets.only(top: 10),
                        child: Text('“${e.note}”', style: t.text(16.5)),
                      ),
                    const SizedBox(height: 18),
                    SpeedNumber(speed),
                    const SizedBox(height: 18),
                    if (c == null)
                      const SizedBox(height: 130, child: Center(child: CircularProgressIndicator.adaptive()))
                    else if (c.$1.length < 2)
                      Text('No curve saved for this swing.', style: t.quiet(15))
                    else ...[
                      SwingCurve(pts: c.$1, takeaway: c.$2, top: c.$3, impact: c.$4, height: 130),
                      const SizedBox(height: 8),
                      Text(
                        'How fast the club turned: ${f0(e.backMs)} ms back, ${f0(e.downMs)} ms down, the line at impact.',
                        style: t.quiet(14),
                      ),
                    ],
                    const SizedBox(height: 16),
                    Wrap(
                      spacing: 10,
                      runSpacing: 8,
                      children: [
                        SLButton('Watch it in 3D', onPressed: () => openReplay(context, widget.model, s)),
                        if (canFly(e))
                          SLButton(
                            'Watch the ball fly',
                            onPressed: () => openReplay(context, widget.model, s, view: 'shot'),
                          ),
                      ],
                    ),
                  ],
                );
              },
            ),
          ),
          SwingVideo(model: widget.model, swing: s, curve: curve),
          Band(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const BandTitle('The face'),
                if (e.faceDeg != null) ...[
                  FaceFromAbove(e.faceDeg!, g.faceTolDeg),
                  const SizedBox(height: 8),
                  GoalRow.of(face, first: true),
                  Text(
                    'From above, the target straight up, for a right-handed player. The green ticks are your goal, and the '
                    'angle is drawn four times larger than it was. It is measured from where the face pointed at address.',
                    style: t.quiet(14),
                  ),
                ] else
                  Text("The face angle wasn't found on this swing.", style: t.quiet(15.5)),
              ],
            ),
          ),
          Band(
            sand: true,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const BandTitle('The contact'),
                StrikesOf(
                  model: widget.model,
                  swings: [e],
                  builder: (context, k) => Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      ContactOne(k?.first),
                      if (e.ball == true || k?.first.hit == true)
                        TeeOf(
                          model: widget.model,
                          swing: e,
                          day: dayE,
                          onChanged: () {
                            if (mounted) setState(() {});
                            _load();
                          },
                        ),
                    ],
                  ),
                ),
              ],
            ),
          ),
          Band(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const BandTitle('The path'),
                PathOne(model: widget.model, swing: e),
              ],
            ),
          ),
          Band(
            sand: true,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const BandTitle('The tempo'),
                if (e.backMs != null && e.downMs != null) ...[
                  TempoBars(e.backMs!, e.downMs!, g),
                  const SizedBox(height: 6),
                ],
                GoalRow.of(tempo, first: true),
              ],
            ),
          ),
          Band(
            green: true,
            child: Builder(
              builder: (context) => Text.rich(
                TextSpan(
                  children: [
                    TextSpan(text: v.tip, style: SL.of(context).display(25, height: 1.2)),
                    if (v.estimate) TextSpan(text: '  estimate', style: SL.of(context).quiet(15)),
                  ],
                ),
              ),
            ),
          ),
          Band(
            padding: const EdgeInsets.fromLTRB(edge, 16, edge, 24),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Tappable(
                  onTap: () => setState(() => details = !details),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 10),
                    child: Row(
                      children: [
                        Expanded(child: Text('Swing details', style: t.display(22))),
                        Icon(details ? Icons.expand_less : Icons.expand_more, color: t.ink, size: 24),
                      ],
                    ),
                  ),
                ),
                if (details) ...[
                  sub('Tempo'),
                  dl('Ratio (1 ms)', '${val('v2_ratio_1ms', 2)} : 1${pm('tempo', e.num('v2_ratio_1ms'), '')}'),
                  dl(
                    'Backswing',
                    val('v2_backswing_1ms', 0, ' ms') + pm('backswing', e.num('v2_backswing_1ms'), ' ms'),
                  ),
                  dl(
                    'Downswing',
                    val('v2_downswing_1ms', 0, ' ms') + pm('downswing', e.num('v2_downswing_1ms'), ' ms'),
                  ),
                  dl('Pause at the top', val('v2_pause_ms', 0, ' ms')),
                  sub('Club speed at impact'),
                  dl('(c) integrated acceleration', '${f1(e.speedMph)} mph${pm('speed', e.speedMph, '')}'),
                  dl(
                    '(a) rotation × hands-to-face',
                    e.num('v2_speed_a_mps') == null
                        ? '–'
                        : '${(e.num('v2_speed_a_mps')! * 2.23694).toStringAsFixed(1)} mph',
                  ),
                  dl(
                    '(b) centripetal',
                    e.num('v2_speed_b_mps') == null
                        ? '–'
                        : '${(e.num('v2_speed_b_mps')! * 2.23694).toStringAsFixed(1)} mph',
                  ),
                  sub('Impact'),
                  dl('Dynamic loft', val('v2_dyn_loft_deg', 1, '°') + pm('dyn_loft', e.num('v2_dyn_loft_deg'), '°')),
                  dl('Lie', val('v2_dyn_lie_deg', 1, '°') + pm('dyn_lie', e.num('v2_dyn_lie_deg'), '°')),
                  dl(
                    'Shaft lean',
                    e.num('v2_shaft_lean_deg') == null
                        ? '–'
                        : '${sg1(e.num('v2_shaft_lean_deg'))}°${pm('shaft_lean', e.num('v2_shaft_lean_deg'), '°')}',
                  ),
                  if (e.num('reread_ms') case final late?)
                    dl('Impact read again', "${f0(late.abs())} ms ${late > 0 ? 'earlier' : 'later'} than the club's"),
                  if (e.values['reread_from'] != null) dl('Read again', 'the club gave no numbers'),
                  dl(
                    'Ball strike',
                    e.ball == null
                        ? '–'
                        : e.ball!
                        ? (e.num('reread_ms') != null && e.num('v2_impact_shock_g') == null
                              ? 'yes, missed by the club'
                              : 'yes (${val('v2_impact_shock_g', 0, ' g')})')
                        : 'none felt by the club',
                  ),
                  sub('Address'),
                  dl('Loft', val('v2_address_loft_deg', 1, '°') + pm('loft', e.num('v2_address_loft_deg'), '°')),
                  dl('Lie', val('v2_address_lie_deg', 1, '°') + pm('lie', e.num('v2_address_lie_deg'), '°')),
                  const SizedBox(height: 8),
                  Text(
                    'All estimates until a reference session checks them. ± is where 95 of 100 simulated swings landed. Time from the ${e.timeSource}.',
                    style: t.quiet(14),
                  ),
                  const SizedBox(height: 8),
                ],
                const SizedBox(height: 16),
                Wrap(
                  spacing: 10,
                  runSpacing: 10,
                  children: [
                    SLButton(
                      'Club and note',
                      onPressed: deleting
                          ? null
                          : () async {
                              await editSwing(context, widget.model, e);
                              if (mounted) setState(() {});
                            },
                    ),
                    SLButton('Delete swing', danger: true, onPressed: deleting ? null : _delete),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// The swing's video with its curve under it: both show the same moment. Nothing without a video.
class SwingVideo extends StatefulWidget {
  final AppModel model;
  final DaySwing swing;
  final (List<(double, double)>, double?, double?, double?)? curve;
  const SwingVideo({super.key, required this.model, required this.swing, required this.curve});
  @override
  State<SwingVideo> createState() => _SwingVideoState();
}

class _SwingVideoState extends State<SwingVideo> {
  int which = 0; // a swing can have more than one
  final at = ValueNotifier<double?>(null); // s from the hit

  @override
  void dispose() {
    at.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.model.clips,
    builder: (context, _) {
      final t = SL.of(context), clips = widget.model.clips.of(widget.swing.e), c = widget.curve;
      if (clips.isEmpty) return const SizedBox.shrink();
      final Clip clip = clips[which.clamp(0, clips.length - 1)];
      final hit = c?.$4;
      // a clip marked by the club's clock counts from the club's own moment of impact, the others from the real one
      final filmed = clip.hitBy == 'clock' ? impactOnCurve(widget.swing.e.said) : hit;
      return Band(
        sand: true,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const BandTitle('The video'),
            if (clips.length > 1)
              Seg(
                items: [for (final (i, x) in clips.indexed) ('$i', '${i + 1}. ${views[x.view]}')],
                value: '${clips.indexOf(clip)}',
                onChanged: (v) => setState(() => which = int.parse(v)),
              ),
            if (c != null && c.$1.length > 1 && hit != null && clip.hit != null) ...[
              ValueListenableBuilder(
                valueListenable: at,
                builder: (context, s, _) => SwingCurve(
                  pts: c.$1,
                  takeaway: c.$2,
                  top: c.$3,
                  impact: hit,
                  height: 80,
                  at: s == null ? null : (filmed ?? hit) + s * 1000,
                ),
              ),
              const SizedBox(height: 4),
              Text('The dot on the curve is the moment in the video.', style: t.quiet(14)),
              const SizedBox(height: 10),
            ],
            ClipCard(model: widget.model, clip: clip, onTime: (s) => at.value = s),
          ],
        ),
      );
    },
  );
}
