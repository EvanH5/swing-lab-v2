// The videos on this phone, and the page of one filmed without the club. A swing's own video is on the swing's page
// (SwingVideo).
import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

import '../../data/clips.dart';
import '../../logic/days.dart';
import '../clip_player.dart';
import '../icons.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';
import 'film_page.dart';
import 'swing_page.dart';

String sizeOf(int bytes) => bytes < 1e9 ? '${(bytes / 1e6).round()} MB' : '${(bytes / 1e9).toStringAsFixed(1)} GB';

/// AirDrop, the Photos app, Files. The clip keeps the moment it was filmed, which is how Swing Lab's import files it.
Future<void> shareClip(BuildContext context, AppModel m, Clip c) async {
  final box = context.findRenderObject() as RenderBox?, says = ScaffoldMessenger.of(context);
  try {
    await SharePlus.instance.share(
      ShareParams(
        files: [XFile(m.clips.path(c), mimeType: 'video/quicktime')],
        sharePositionOrigin: box == null ? null : box.localToGlobal(Offset.zero) & box.size,
      ),
    );
  } catch (e) {
    says.showSnackBar(SnackBar(content: Text('Not shared: $e')));
  }
}

/// Deletes after a second look: there is no way back. True when it is gone.
Future<bool> deleteClip(BuildContext context, AppModel m, Clip c) async {
  final says = ScaffoldMessenger.of(context);
  final yes = await showDialog<bool>(
    context: context,
    builder: (context) => AlertDialog(
      backgroundColor: SL.of(context).panel,
      title: Text('Delete this video?', style: SL.of(context).display(23)),
      content: Text(
        c.mac == null ? 'It is only on this phone.' : 'The Mac keeps its copy.',
        style: SL.of(context).text(15.5),
      ),
      actions: [
        SLButton('Keep it', onPressed: () => Navigator.pop(context, false)),
        SLButton('Delete video', danger: true, onPressed: () => Navigator.pop(context, true)),
      ],
    ),
  );
  if (yes != true) return false;
  try {
    await m.clips.remove(c);
    return true;
  } catch (e) {
    says.showSnackBar(SnackBar(content: Text('Not deleted: $e')));
    return false;
  }
}

/// A clip with its player and what can be done with it.
class ClipCard extends StatefulWidget {
  final AppModel model;
  final Clip clip;
  final ValueChanged<double>? onTime;
  final VoidCallback? onGone;
  final ValueChanged<Clip>? onTrimmed;
  const ClipCard({super.key, required this.model, required this.clip, this.onTime, this.onGone, this.onTrimmed});
  @override
  State<ClipCard> createState() => _ClipCardState();
}

class _ClipCardState extends State<ClipCard> {
  final now = ValueNotifier(0.0);
  bool busy = false;

  @override
  void dispose() {
    now.dispose();
    super.dispose();
  }

  Future<void> _do(Future<void> Function() work) async {
    final says = ScaffoldMessenger.of(context);
    setState(() => busy = true);
    try {
      await work();
    } catch (e) {
      says.showSnackBar(SnackBar(content: Text('That didn\'t work: $e')));
    }
    if (mounted) setState(() => busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), m = widget.model, c = widget.clip, f = m.filmer;
    final by = switch (c.hitBy) {
      'sound' => 'The mark is where the hit was heard.',
      'picture' => 'The mark is where the video shows the club at the ball.',
      'clock' => 'The mark comes from the club\'s clock, and can be a few hundredths of a second off.',
      'player' => 'The mark is where you put it.',
      _ => 'Where the hit is isn\'t known yet.',
    };
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        ClipPlayer(
          key: ValueKey((c.file, c.hitBy == 'picture')),
          path: m.clips.path(c),
          clip: c,
          onTime: widget.onTime,
          now: now,
        ),
        const SizedBox(height: 4),
        Text(
          '${views[c.view]}, at 240 pictures a second. $by'
          '${c.mac != null
              ? ' On the Mac.'
              : c.macError != null
              ? ' The Mac can\'t save it: ${c.macError}.'
              : ''}',
          style: t.quiet(14),
        ),
        const SizedBox(height: 14),
        Wrap(
          spacing: 10,
          runSpacing: 10,
          children: [
            SLButton('This is the hit', onPressed: busy ? null : () => _do(() => m.clips.setHit(c, now.value))),
            if (c.seconds > 6 && f != null)
              SLButton(
                'Keep only this moment',
                onPressed: busy
                    ? null
                    : () => _do(() async {
                        final n = await f.trim(c, now.value);
                        widget.onTrimmed?.call(n);
                      }),
              ),
            Builder(builder: (context) => SLButton('Share', onPressed: busy ? null : () => shareClip(context, m, c))),
            SLButton(
              'Delete video',
              danger: true,
              onPressed: busy
                  ? null
                  : () => _do(() async {
                      if (await deleteClip(context, m, c)) widget.onGone?.call();
                    }),
            ),
          ],
        ),
        if (c.seconds > 6 && f != null)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Text(
              'Move to the hit, then keep only that moment: two seconds before it and one after. The rest is deleted.',
              style: t.quiet(14),
            ),
          ),
      ],
    );
  }
}

/// A video filmed without the club.
class ClipPage extends StatefulWidget {
  final AppModel model;
  final Clip clip;
  const ClipPage({super.key, required this.model, required this.clip});
  @override
  State<ClipPage> createState() => _ClipPageState();
}

class _ClipPageState extends State<ClipPage> {
  late Clip c = widget.clip;
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: topBar(context, back: true),
    body: ListenableBuilder(
      listenable: widget.model.clips,
      builder: (context, _) => PageList(
        children: [
          PageHead('Video', lede: '${dayTitle(dayKey(c.began))}, ${clock(c.began)}. Filmed without the club.'),
          Band(
            child: ClipCard(
              model: widget.model,
              clip: c,
              onGone: () => Navigator.of(context).pop(),
              onTrimmed: (n) => mounted ? setState(() => c = n) : null,
            ),
          ),
          Band(
            sand: true,
            child: Text(
              'For ball speed, launch or the strike spot: share it to your Mac with AirDrop, then open it in Swing Lab under '
              'Lab › Shot video.',
              style: SL.of(context).text(15.5),
            ),
          ),
        ],
      ),
    ),
  );
}

void openVideos(BuildContext context, AppModel m) =>
    unawaited(Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => VideosPage(model: m))));

/// Every video, newest first.
class VideosPage extends StatelessWidget {
  final AppModel model;
  const VideosPage({super.key, required this.model});

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: topBar(context, back: true),
    body: ListenableBuilder(
      listenable: model.changes,
      builder: (context, _) {
        final t = SL.of(context), all = model.clips.all;
        final swings = {
          for (final s in numbered(model.link.store))
            if (clipKey(s.e) != null) clipKey(s.e)!: s,
        };
        // a video whose swing is under Recently deleted comes back with it
        final hidden = {
          for (final e in model.link.store.swings)
            if (!swings.containsKey(clipKey(e))) clipKey(e),
        };
        final shown = all.where((c) => c.swing == null || !hidden.contains(c.swing)).toList();
        void open(Clip c) {
          final s = swings[c.swing];
          if (s != null) return openSwing(context, model, s);
          unawaited(
            Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => ClipPage(model: model, clip: c),
              ),
            ),
          );
        }

        return PageList(
          children: [
            PageHead(
              'Videos',
              lede: shown.isEmpty ? 'None on this phone yet.' : 'In slow motion, 240 pictures a second. They stay on this phone until you delete them, and aren\'t in its backup.',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (all.isNotEmpty)
                    FutureBuilder<int>(
                      future: model.clips.sizeOnDisk(),
                      builder: (context, s) => Padding(
                        padding: const EdgeInsets.only(bottom: 18),
                        child: Text(
                          '${count(shown.length, 'video')}${s.data == null ? '' : ', ${sizeOf(s.data!)}'}',
                          style: SL.of(context).text(16.5, weight: FontWeight.w600),
                        ),
                      ),
                    ),
                  if (model.filmer != null)
                    SLButton('Film swings', primary: true, big: true, onPressed: () => openFilm(context, model)),
                ],
              ),
            ),
            if (shown.isNotEmpty)
              Band(
                padding: const EdgeInsets.fromLTRB(edge, 12, edge, 24),
                child: Column(
                  children: [
                    for (final (i, c) in shown.indexed)
                      Tappable(
                        onTap: () => open(c),
                        child: Container(
                          padding: const EdgeInsets.symmetric(vertical: 14),
                          decoration: BoxDecoration(
                            border: i == 0 ? null : Border(top: BorderSide(color: t.line)),
                          ),
                          child: Row(
                            children: [
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(switch (swings[c.swing]) {
                                      final s? => 'Swing ${s.n}, ${clubName(s.e)}',
                                      _ => 'Without the club',
                                    }, style: t.text(16, weight: FontWeight.w600)),
                                    Text(
                                      '${dayTitle(dayKey(c.began))}, ${clock(c.began)}. ${views[c.view]}'
                                      '${c.mac == null ? '' : ', on the Mac'}',
                                      style: t.quiet(14),
                                    ),
                                  ],
                                ),
                              ),
                              const SizedBox(width: 10),
                              SLIconView(SLIcon.chevron, color: t.muted, size: 16),
                            ],
                          ),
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
