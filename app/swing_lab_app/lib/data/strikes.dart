// The contact of the swings on this phone: worked out from their recordings when a page asks (logic/strike.dart), off the
// screen's own thread, and kept while the app is open. Nothing is stored: the recording stays the one truth.
import 'dart:io';
import 'dart:isolate';

import 'package:flutter/services.dart' show rootBundle;

import '../logic/shock.dart';
import '../logic/strike.dart';
import '../protocol/record.dart';
import 'swing_store.dart';

class Strikes {
  final SwingStore store;
  final Future<String> Function() _model, _shock;
  Strikes(this.store, {Future<String> Function()? model, Future<String> Function()? shock})
    : _model = model ?? (() => rootBundle.loadString('assets/strike_model.json', cache: false)),
      _shock = shock ?? (() => rootBundle.loadString('assets/shock_model.json', cache: false));

  StrikeModel? _m;
  ShockModel? _k;
  final _done = <String, Strike>{}; // by the record's hash: a swing's recording never changes

  String _key(SwingEntry e) => e.sha256.isEmpty ? e.file : e.sha256;

  /// The answer when it is there already (a page that was open before shows it at once).
  Strike? known(SwingEntry e) => _done[_key(e)];

  Future<Strike> of(SwingEntry e) async => (await ofAll([e])).single;

  /// These swings' contacts, in the same order. A recording that can't be read gives a contact that says so.
  Future<List<Strike>> ofAll(List<SwingEntry> swings) async {
    final m = _m ??= StrikeModel.parse(await _model()), k = _k ??= ShockModel.parse(await _shock());
    final ask = <(String, String, Map<String, String>)>[];
    for (final e in swings) {
      if (_done.containsKey(_key(e))) continue;
      final none = noStrike(e.said, m, k);
      if (none != null) {
        _done[_key(e)] = none;
      } else {
        ask.add((_key(e), '${store.dir.path}/${e.file}', e.said));
      }
    }
    if (ask.isNotEmpty) _done.addAll(await _workOut(ask, m, k));
    // a file that couldn't be read isn't kept: the next page tries again
    return [for (final e in swings) _done[_key(e)] ?? const Strike(hit: true, why: "the recording can't be read")];
  }

  static Future<Map<String, Strike>> _workOut(
    List<(String, String, Map<String, String>)> ask,
    StrikeModel m,
    ShockModel k,
  ) => Isolate.run(() {
    final out = <String, Strike>{};
    for (final (key, path, values) in ask) {
      try {
        out[key] = strikeOf(values, unitRows(SwingRecord.parse(File(path).readAsBytesSync())), m, k);
      } catch (_) {
        continue;
      }
    }
    return out;
  });
}

/// A record's samples in units, as web/swinglab/v2swing.py read_raw_v2 gives them (with the scales as raw_NN.csv writes them).
List<List<double>> unitRows(SwingRecord r) {
  double scale(double v, int digits) => double.parse(v.toStringAsFixed(digits)) / 1000;
  final g = scale(r.gyroMdpsPerLsb, 3), a = scale(r.xlMgPerLsb, 4), h = scale(r.hgMgPerLsb, 4);
  return [
    for (final x in r.rows)
      [x[0] / 1000, x[1] * g, x[2] * g, x[3] * g, x[4] * a, x[5] * a, x[6] * a, x[7] * h, x[8] * h, x[9] * h],
  ];
}
