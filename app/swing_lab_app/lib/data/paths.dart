// The clubhead's path of the swings on this phone, and what follows from it: where the club can be followed to, and for swings
// from the club's older software the numbers at impact (logic/reread.dart). Worked out from the recordings off the screen's own
// thread and kept while the app is open. Nothing is stored: the recording and what the club said stay the one truth.
import 'dart:convert';
import 'dart:io';
import 'dart:isolate';

import 'package:flutter/services.dart' show rootBundle;

import '../logic/after.dart';
import '../logic/orientation.dart';
import '../logic/reread.dart';
import '../logic/shock.dart' show Mount, calibratedMount;
import '../logic/swing_path.dart';
import '../protocol/record.dart';
import 'strikes.dart' show unitRows;
import 'swing_store.dart';

typedef Followed = ({SwingPath path, double? endMs, Map<String, String>? reread});
typedef _Ask = (String, String, Map<String, String>, double?);

class Paths {
  final SwingStore store;
  final Future<String> Function() _after;
  Paths(this.store, {Future<String> Function()? after})
    : _after = after ?? (() => rootBundle.loadString('assets/after_model.json', cache: false));
  AfterModel? _model; // how a swing goes on after a hit, read when the replay first asks
  final _done = <String, Followed>{}; // by the record's hash (a swing's recording never changes) and the tee height

  String _key(SwingEntry e) => '${e.sha256.isEmpty ? e.file : e.sha256} ${e.teeIn ?? ''}';
  _Ask _ask(SwingEntry e) => (_key(e), '${store.dir.path}/${e.file}', e.said, e.teeIn);

  final _running = <String, Future<void>>{};

  /// Works out these swings, each once, however many ask for it.
  Future<void> _need(List<SwingEntry> swings) async {
    final ask = [
      for (final e in swings)
        if (!_done.containsKey(_key(e)) && !_running.containsKey(_key(e))) _ask(e),
    ];
    final others = {for (final e in swings) ?_running[_key(e)]};
    if (ask.isNotEmpty) {
      final work = _workOut(ask).then(_done.addAll);
      for (final (key, _, _, _) in ask) {
        _running[key] = work;
      }
      try {
        await work;
      } finally {
        for (final (key, _, _, _) in ask) {
          _running.remove(key);
        }
      }
    }
    await Future.wait(others);
  }

  /// These swings' paths, in the same order.
  Future<List<SwingPath>> ofAll(List<SwingEntry> swings) async {
    try {
      await _need(swings);
    } catch (_) {
      // each says so itself
    }
    _show();
    return [for (final e in swings) (await of(e)).path];
  }

  Future<Followed> of(SwingEntry e) async {
    try {
      await _need([e]); // (never at once: the screens may be told below, and not while they are being built)
    } catch (_) {
      // said below
    }
    _show();
    // a file that couldn't be read isn't kept: the next page tries again
    final f = _done[_key(e)], v = e.videoPath;
    if (f == null) return (path: const SwingPath.no("The recording can't be read."), endMs: null, reread: null);
    final at = switch (v?.place) {
      (final x, final y, final z) => [x, y, z],
      _ => null,
    };
    return (path: f.path.withVideo(v?.deg, v?.pm, at), endMs: f.endMs, reread: f.reread);
  }

  /// The club's turn and place through this swing for the 3D replay ([trackOf]); null: its recording can't give it.
  Future<Map<String, Object?>?> trackFor(SwingEntry e, {required double lieDeg}) async {
    final path = '${store.dir.path}/${e.file}', said = e.said, f = await of(e);
    try {
      _model ??= AfterModel.fromJson(jsonDecode(await _after()));
    } catch (_) {
      // the replay ends at the hit, then
    }
    return _track(path, said, f, lieDeg, _model);
  }

  static Future<Map<String, Object?>?> _track(
    String path,
    Map<String, String> said,
    Followed f,
    double lieDeg,
    AfterModel? after,
  ) => Isolate.run(() {
    final r = SwingRecord.parse(File(path).readAsBytesSync());
    return trackOf(said, f, unitRows(r), lieDeg: lieDeg, odrHz: r.odrHz, after: after);
  });

  /// Every swing that has been read again shows it, one the club sent a second time too (its entry is a new one).
  void _show() {
    var changed = false;
    for (final e in store.swings) {
      final again = e.reread == null ? _done[_key(e)]?.reread : null;
      if (again == null) continue;
      e.reread = again;
      changed = true;
    }
    if (changed) store.shownAgain();
  }

  final _tried = <String>{};
  bool _busy = false;

  /// Reads the older swings again and shows them so ([SwingEntry.reread]).
  Future<void> rereadAll() async {
    if (_busy) return; // the running one looks again when it's done
    _busy = true;
    try {
      while (true) {
        _show();
        final need = [
          for (final e in store.swings)
            if (e.reread == null && mayReread(e.said) && !_tried.contains(_key(e))) e,
        ];
        if (need.isEmpty) break;
        final some = need.length > 20 ? need.sublist(need.length - 20) : need; // the newest first
        _tried.addAll(some.map(_key));
        await _need(some);
      }
    } catch (_) {
      // the club's own numbers stay
    } finally {
      _busy = false;
    }
  }

  static Future<Map<String, Followed>> _workOut(List<_Ask> ask) => Isolate.run(() {
    final out = <String, Followed>{};
    for (final (key, file, values, tee) in ask) {
      try {
        out[key] = follow(values, unitRows(SwingRecord.parse(File(file).readAsBytesSync())), teeIn: tee);
      } catch (_) {
        continue;
      }
    }
    return out;
  });
}

/// [v]: the swing's numbers as the club sent them.
Followed follow(Map<String, String> v, List<List<double>> rows, {double? teeIn}) {
  final f = found(v, rows), p = pathOf(f, rows, teeIn: teeIn);
  return (path: p, endMs: endOf(v, p, rows), reread: reread(v, f, p));
}

/// A swing's path from its report and its samples (web/swinglab/swingpath.py api_swingpath).
SwingPath pathOf(Map<String, String> v, List<List<double>> rows, {double? teeIn}) {
  final mount = calibratedMount(v);
  if (mount == null) return const SwingPath.no("The path needs the club's alignment calibration.");
  double? n(String k) => double.tryParse(v[k] ?? '');
  return swingPath(
    rows,
    mount,
    [
      for (final a in ['x', 'y', 'z']) n('gyro_bias_dps_$a') ?? 0,
    ],
    n('v2_takeaway_ms'),
    n('v2_top_ms'),
    boardHitMs: v['v2_ball'] == 'yes' ? n('v2_impact_ms') : null,
    addressMs: n('v2_address_start_ms'),
    teeIn: teeIn,
  );
}

/// Where the shaft and the face point in the sensor's axes for a club without its alignment calibration, from the head's CAD
/// (hardware/cad/v2.2 mockup/sensor_pose_v2.2.json; replay/head.json has the same, and test/replay_test.dart compares them).
const cadMounts = <String, Mount>{
  'v2.2': (shaft: [-0.763742, -0.45399, -0.458903], face: [0, 0, -1]),
};

/// The club's turn and place through a swing for the 3D replay (web/swinglab/v2pages.py api_v2orient), or null: too short a
/// recording. [v]: the numbers as the club sent them; [f]: what [follow] gave for them.
Map<String, Object?>? trackOf(
  Map<String, String> v,
  Followed f,
  List<List<double>> rows, {
  required double lieDeg,
  double? odrHz,
  AfterModel? after,
}) {
  final own = f.reread ?? v, cal = calibratedMount(v);
  double? n(String k) => double.tryParse(own[k] ?? '');
  double? ms(String k) {
    final x = n('v2_${k}_ms');
    return x == null || x < 0 ? null : x;
  }

  final bias = [
        for (final a in ['x', 'y', 'z']) n('gyro_bias_dps_$a') ?? 0.0,
      ],
      o = replayTrack(
        rows,
        {
          for (final k in ['address_start', 'takeaway', 'top', 'impact', 'finish']) k: ms(k),
        },
        bias,
        lieDeg: lieDeg,
        mount: cal ?? cadMounts[v['v2_head']],
        calibrated: cal != null,
        path: f.path,
        endMs: f.endMs,
        odrHz: odrHz,
      );
  if (o == null || !f.path.hit || !o.containsKey('head_at')) return o;
  Map<String, Object?>? on;
  try {
    on = goesOn(o, f.path, rows, bias, v['v2_head'], after);
  } catch (_) {
    // only a picture: the replay ends at the hit, then
  }
  return {...o, 'after': on};
}
