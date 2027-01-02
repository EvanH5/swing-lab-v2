// A camera and a video player for the tests: recordings are small text files, and time is what the test says.
import 'dart:async';
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:swing_lab_app/camera/slowmo_camera.dart';
import 'package:video_player_platform_interface/video_player_platform_interface.dart';

class FakeCamera implements SlowMoCamera {
  final said = StreamController<CameraEvent>.broadcast();
  final log = <String>[];
  final cuts = <({String from, String to, double start, double end, DateTime began})>[];
  String? refuse; // open() fails with this
  bool failCut = false;
  DateTime began = DateTime(2026, 12, 23, 10);
  double length = 10;
  ({double at, double over})? sound;
  (double, double)? listened;

  @override
  Stream<CameraEvent> get events => said.stream;
  @override
  Future<({double fps, bool sound})> open() async {
    log.add('open');
    if (refuse != null) throw CameraException(refuse!);
    return (fps: 240.0, sound: true);
  }

  @override
  Future<void> close() async => log.add('close');
  @override
  Future<DateTime> start(String path) async {
    log.add('start');
    File(path).writeAsStringSync('recording');
    return began;
  }

  @override
  Future<double> stop() async {
    log.add('stop');
    return length;
  }

  @override
  Future<void> cut(String path, String clip, double from, double to, DateTime began) async {
    if (failCut) throw CameraException('no room');
    if (!File(path).existsSync()) throw CameraException('no recording');
    cuts.add((from: path, to: clip, start: from, end: to, began: began));
    File(clip).writeAsStringSync('clip');
  }

  @override
  Future<({double at, double over})?> loudest(String path, double from, double to) async {
    listened = (from, to);
    return sound;
  }

  @override
  Widget preview() => const ColoredBox(color: Color(0xFF47603F));
}

/// Plays anything: 3 s long, sideways, always where it was last sent.
class FakePlayer extends VideoPlayerPlatform {
  final seeks = <Duration>[];
  double speed = 1;
  Duration at = Duration.zero;
  @override
  Future<void> init() async {}
  @override
  Future<int?> createWithOptions(VideoCreationOptions options) async => 1;
  @override
  Future<int?> create(DataSource dataSource) async => 1;
  @override
  Stream<VideoEvent> videoEventsFor(int playerId) => Stream.value(
    VideoEvent(
      eventType: VideoEventType.initialized,
      duration: const Duration(seconds: 3),
      size: const Size(1920, 1080),
    ),
  );
  @override
  Future<void> dispose(int playerId) async {}
  @override
  Future<void> setLooping(int playerId, bool looping) async {}
  @override
  Future<void> play(int playerId) async {}
  @override
  Future<void> pause(int playerId) async {}
  @override
  Future<void> setVolume(int playerId, double volume) async {}
  @override
  Future<void> setPlaybackSpeed(int playerId, double s) async => speed = s;
  @override
  Future<void> setMixWithOthers(bool mixWithOthers) async {}
  @override
  Future<void> seekTo(int playerId, Duration position) async => seeks.add(at = position);
  @override
  Future<Duration> getPosition(int playerId) async => at;
  @override
  Widget buildViewWithOptions(VideoViewOptions options) => const ColoredBox(color: Color(0xFF47603F));
}
