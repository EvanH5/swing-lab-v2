// A slow-motion clip: played at an eighth of its speed, moved through picture by picture, with a mark where the club meets
// the ball. [onTime] follows the picture (s from the hit), so the swing's curve can show the same moment.
import 'dart:async';
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:video_player/video_player.dart';

import '../data/clips.dart';
import 'tokens.dart';
import 'widgets.dart';

class ClipPlayer extends StatefulWidget {
  final String path;
  final Clip clip;
  final ValueChanged<double>? onTime;

  /// The picture the player looks at now, s: for "this is the hit".
  final ValueNotifier<double>? now;
  const ClipPlayer({super.key, required this.path, required this.clip, this.onTime, this.now});
  @override
  State<ClipPlayer> createState() => _ClipPlayerState();
}

const _picture = 1 / 240; // s

class _ClipPlayerState extends State<ClipPlayer> {
  late final v = VideoPlayerController.file(
    File(widget.path),
    videoPlayerOptions: VideoPlayerOptions(mixWithOthers: true), // music goes on
  );
  double at = 0, _want = 0;
  bool playing = false, broken = false, _seeking = false;
  Timer? _follow;

  double get _end => v.value.isInitialized ? v.value.duration.inMicroseconds / 1e6 : widget.clip.seconds;

  @override
  void initState() {
    super.initState();
    unawaited(_open());
  }

  Future<void> _open() async {
    try {
      await v.initialize();
      await v.setVolume(0);
      if (!mounted) return;
      final hit = widget.clip.hit;
      await _go(hit ?? 0);
    } catch (_) {
      if (mounted) setState(() => broken = true);
    }
  }

  @override
  void dispose() {
    _follow?.cancel();
    unawaited(v.dispose());
    super.dispose();
  }

  void _show(double t) {
    if (!mounted) return;
    setState(() => at = t.clamp(0.0, _end));
    widget.now?.value = at;
    if (widget.clip.hit != null) widget.onTime?.call(at - widget.clip.hit!);
  }

  /// To a moment; while one is being looked up only the newest wish counts.
  Future<void> _go(double t) async {
    _want = t.clamp(0.0, _end);
    _show(_want);
    if (_seeking) return;
    _seeking = true;
    try {
      double to;
      do {
        to = _want;
        await v.seekTo(Duration(microseconds: (to * 1e6).round()));
      } while (mounted && to != _want);
    } finally {
      _seeking = false;
    }
  }

  Future<void> _pause() async {
    _follow?.cancel();
    if (!playing) return;
    setState(() => playing = false);
    await v.pause();
  }

  Future<void> _play() async {
    if (playing) return _pause();
    if (at >= _end - 0.02) await _go(0);
    setState(() => playing = true);
    await v.play();
    await v.setPlaybackSpeed(1 / 8); // after play(): iOS starts at full speed otherwise
    _follow = Timer.periodic(const Duration(milliseconds: 50), (_) async {
      final p = await v.position;
      if (!mounted || !playing || p == null) return;
      _show(p.inMicroseconds / 1e6);
      if (at >= _end - 0.01) await _pause();
    });
  }

  /// The middle of the picture n further on: the times in the file are not exactly on 1/240 s.
  Future<void> _step(int n) async {
    await _pause();
    await _go(((at / _picture).floor() + n + 0.5) * _picture);
  }

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), hit = widget.clip.hit, end = _end;
    if (broken) return Text("This video can't be played.", style: t.quiet(15));
    final ready = v.value.isInitialized;
    final from = hit == null ? null : ((at - hit) * 1000).round();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        ConstrainedBox(
          constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.6),
          child: AspectRatio(
            aspectRatio: ready ? v.value.aspectRatio : 16 / 9,
            child: Semantics(
              label: 'Video of the swing',
              child: ColoredBox(color: Colors.black, child: ready ? VideoPlayer(v) : null),
            ),
          ),
        ),
        LayoutBuilder(
          builder: (context, box) => Stack(
            children: [
              if (hit != null && end > 0)
                Positioned(
                  // where the iPhone's slider has the middle of its knob: 22 in from either end
                  left: 22 + (box.maxWidth - 44) * (hit / end).clamp(0.0, 1.0) - 1.5,
                  top: 8,
                  bottom: 8,
                  child: Container(width: 3, color: t.pop),
                ),
              Slider.adaptive(
                value: end <= 0 ? 0 : (at / end).clamp(0.0, 1.0),
                activeColor: t.link,
                semanticFormatterCallback: (x) => '${(x * end).toStringAsFixed(2)} seconds',
                onChanged: !ready
                    ? null
                    : (x) {
                        unawaited(_pause());
                        unawaited(_go(x * end));
                      },
              ),
            ],
          ),
        ),
        Row(
          children: [
            SLButton(playing ? 'Pause' : 'Play slowly', onPressed: ready ? _play : null),
            const SizedBox(width: 10),
            ArrowButton(forward: false, label: 'One picture back', onTap: ready ? () => _step(-1) : null),
            const SizedBox(width: 8),
            ArrowButton(forward: true, label: 'One picture on', onTap: ready ? () => _step(1) : null),
          ],
        ),
        const SizedBox(height: 8),
        Text(
          from == null
              ? '${at.toStringAsFixed(2)} s of ${end.toStringAsFixed(1)} s'
              : from == 0
              ? 'At the hit'
              : '${from.abs()} ms ${from < 0 ? 'before' : 'after'} the hit',
          style: t.quiet(14.5),
        ),
      ],
    );
  }
}
