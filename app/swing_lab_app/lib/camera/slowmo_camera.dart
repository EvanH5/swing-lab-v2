// The phone's own slow-motion camera (iPhone: ios/Runner/SlowMoCamera.swift). Behind an interface, so the rest of the app
// is tested without one. Android has none yet: the app then shows no filming at all.
import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

class CameraException implements Exception {
  final String message;
  CameraException(this.message);
  @override
  String toString() => message;
}

sealed class CameraEvent {
  const CameraEvent();
}

/// How the phone stands: degrees from level (null: lying flat), and whether the picture is too dark for a sharp ball.
class CameraLevel extends CameraEvent {
  final double? roll;
  final bool dark;
  const CameraLevel(this.roll, this.dark);
}

/// A recording ended by itself (a phone call, a full disk). Its length (s) when the file is whole.
class CameraEnded extends CameraEvent {
  final String why;
  final double? seconds;
  const CameraEnded(this.why, this.seconds);
}

/// Another app took the camera ([on] false), or gave it back.
class CameraRunning extends CameraEvent {
  final bool on;
  const CameraRunning(this.on);
}

abstract class SlowMoCamera {
  Stream<CameraEvent> get events;

  /// Asks for the camera the first time. -> pictures a second, and whether there is sound.
  Future<({double fps, bool sound})> open();
  Future<void> close();

  /// Films into [path]. -> when the first picture was taken, on this phone's clock.
  Future<DateTime> start(String path);

  /// -> the recording's length, s.
  Future<double> stop();

  /// [from] to [to] seconds of a recording into a clip of its own; [began]: when that clip begins.
  Future<void> cut(String path, String clip, double from, double to, DateTime began);

  /// The sharpest sound between two moments (s) and how many times louder than the rest it is.
  Future<({double at, double over})?> loudest(String path, double from, double to);

  /// What the camera sees.
  Widget preview();
}

class IPhoneCamera implements SlowMoCamera {
  static const _ch = MethodChannel('swinglab/camera'), _ev = EventChannel('swinglab/camera/events');

  /// This phone's camera, or null where the app has none.
  static SlowMoCamera? here() => Platform.isIOS ? IPhoneCamera() : null;

  Future<T?> _ask<T>(String what, [Map<String, Object?>? with_]) async {
    try {
      return await _ch.invokeMethod<T>(what, with_);
    } on PlatformException catch (e) {
      throw CameraException(e.message ?? e.code);
    }
  }

  @override
  late final Stream<CameraEvent> events = _ev
      .receiveBroadcastStream()
      .map((e) => eventOf(e as Map))
      .where((e) => e != null)
      .cast<CameraEvent>();

  @visibleForTesting
  static CameraEvent? eventOf(Map<dynamic, dynamic> e) => switch (e['kind']) {
    'level' => CameraLevel((e['roll'] as num?)?.toDouble(), e['dark'] == true),
    'ended' => CameraEnded('${e['why']}', (e['seconds'] as num?)?.toDouble()),
    'interrupted' => const CameraRunning(false),
    'resumed' => const CameraRunning(true),
    _ => null,
  };

  @override
  Future<({double fps, bool sound})> open() async {
    final r = (await _ask<Map<dynamic, dynamic>>('open'))!;
    return (fps: (r['fps'] as num).toDouble(), sound: r['sound'] == true);
  }

  @override
  Future<void> close() => _ask<void>('close');

  @override
  Future<DateTime> start(String path) async =>
      DateTime.fromMicrosecondsSinceEpoch(((await _ask<num>('start', {'path': path}))! * 1000).round());

  @override
  Future<double> stop() async => (await _ask<num>('stop'))!.toDouble();

  @override
  Future<void> cut(String path, String clip, double from, double to, DateTime began) => _ask<void>('cut', {
    'from': path,
    'to': clip,
    'start': from,
    'end': to,
    'began_ms': began.microsecondsSinceEpoch / 1000,
  });

  @override
  Future<({double at, double over})?> loudest(String path, double from, double to) async {
    final r = await _ask<Map<dynamic, dynamic>>('loudest', {'path': path, 'start': from, 'end': to});
    return r == null ? null : (at: (r['at'] as num).toDouble(), over: (r['over'] as num).toDouble());
  }

  @override
  Widget preview() => UiKitView(
    viewType: 'swinglab/camera/preview',
    gestureRecognizers: {Factory<OneSequenceGestureRecognizer>(EagerGestureRecognizer.new)}, // a tap focuses
  );
}
