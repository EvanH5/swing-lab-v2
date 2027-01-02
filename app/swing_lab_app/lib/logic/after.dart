// How a swing probably went on after a hit, for the 3D replay's picture only: a Dart port of web/swinglab/after.py (read its header
// for how it works and how far off it is). The same numbers and the same model (assets/after_model.json); test/after_test.dart holds the
// two together. No number may come from it.
import 'dart:math' as math;

import 'orientation.dart' show qStep, qTurn;
import 'swing_path.dart' show SwingPath, faceFromSensor, highG;

// --- copied from after.py: change them there first ---
const _from = -40.0, _step = 5.0, _n = 65; // ms from contact: the grid of the model
const _until = 250.0; // ms after contact: no further than this
const _turn = 400.0, _force = 12.0, _place = 0.5; // deg/s, g and m that count as 1 in the model
const _hands = 0.88; // m up the shaft from the middle of the face
const _calm = 60.0; // deg/s between two readings: the gyro still shakes
const _spread = 1.0; // how tightly the shapes are held to the swings they came from
const _own = (60.0, 140.0); // ms after the hit: the head's own way until here, the usual one from here
const _odd = 9.0; // a shape this many times its usual size: not a swing like those
// -----------------------------------------------------

const _g = 9.80665, _mph = 2.2369363;

typedef _V = List<double>;

/// The swings that the estimate is learnt from: web/swinglab/after_model.json.
class AfterModel {
  final String head;
  final double rest;
  final List<double> mean;
  final List<List<double>> shapes;
  const AfterModel(this.head, this.rest, this.mean, this.shapes);

  /// Null: not a model this code knows.
  static AfterModel? fromJson(Object? j) {
    if (j is! Map || j['head'] is! String || j['rest'] is! num || j['mean'] is! List || j['shapes'] is! List) {
      return null;
    }
    _V row(Object? r) => [for (final v in r as List) (v as num).toDouble()];
    final m = AfterModel(j['head'] as String, (j['rest'] as num).toDouble(), row(j['mean']), [
      for (final s in j['shapes'] as List) row(s),
    ]);
    return m.rest > 0 && m.shapes.isNotEmpty && [m.mean, ...m.shapes].every((s) => s.length == 9 * _n) ? m : null;
  }
}

_V _cross(_V a, _V b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
double _far(_V a, _V b) =>
    math.sqrt([for (var k = 0; k < 3; k++) (a[k] - b[k]) * (a[k] - b[k])].reduce((x, y) => x + y));
double _rad(double deg) => deg * math.pi / 180;
double _at(double v, int digits) => double.parse(v.toStringAsFixed(digits));

/// Python's round(): a half goes to the even number.
int _round(double v) {
  final down = v.floor(), part = v - down;
  return part < 0.5 || (part == 0.5 && down.isEven) ? down : down + 1;
}

/// The turning (3) and the force (3) per grid step, means of 5 ms; null where there are no readings.
List<_V?> _grid(List<_V> rows, _V bias, double contact) {
  final count = List.filled(_n, 0), sums = [for (var i = 0; i < _n; i++) List.filled(6, 0.0)];
  for (final r in rows) {
    final i = _round((r[0] - contact - _from) / _step);
    if (i < 0 || i >= _n) continue;
    count[i]++;
    for (var k = 0; k < 3; k++) {
      sums[i][k] += r[1 + k] - bias[k];
      sums[i][3 + k] += r[7 + k];
    }
  }
  return [
    for (var i = 0; i < _n; i++)
      count[i] < 2 ? null : [for (var k = 0; k < 6; k++) sums[i][k] / count[i] / (k < 3 ? _turn : _force)],
  ];
}

/// A x = y, A symmetric and positive.
_V _solve(List<_V> a, _V y) {
  final n = y.length,
      m = [
        for (var i = 0; i < n; i++) [...a[i], y[i]],
      ];
  for (var i = 0; i < n; i++) {
    for (var j = i + 1; j < n; j++) {
      final f = m[j][i] / m[i][i];
      for (var k = i; k <= n; k++) {
        m[j][k] -= f * m[i][k];
      }
    }
  }
  final x = List.filled(n, 0.0);
  for (var i = n - 1; i >= 0; i--) {
    var s = m[i][n];
    for (var k = i + 1; k < n; k++) {
      s -= m[i][k] * x[k];
    }
    x[i] = s / m[i][i];
  }
  return x;
}

/// The most likely grid from what is known of it ([seen]: row, column, value, how far to trust it); null: a swing unlike the model's.
List<_V>? _fill(AfterModel model, List<(int, int, double, double)> seen) {
  final n = model.shapes.length;
  final a = [
        for (var i = 0; i < n; i++) [for (var j = 0; j < n; j++) i == j ? _spread : 0.0],
      ],
      y = List.filled(n, 0.0);
  for (final (i, k, v, sd) in seen) {
    final c = i * 9 + k, w = 1 / (sd * sd + model.rest);
    for (var m = 0; m < n; m++) {
      final b = model.shapes[m][c] * w;
      y[m] += b * (v - model.mean[c]);
      for (var l = 0; l < n; l++) {
        a[m][l] += b * model.shapes[l][c];
      }
    }
  }
  final z = _solve(a, y);
  if (z.any((v) => v.abs() > _odd)) return null;
  double cell(int c) {
    var s = model.mean[c];
    for (var m = 0; m < n; m++) {
      s += z[m] * model.shapes[m][c];
    }
    return s;
  }

  return [
    for (var i = 0; i < _n; i++) [for (var k = 0; k < 9; k++) cell(i * 9 + k)],
  ];
}

double _cell(List<_V> f, double t, int k) {
  final u = ((t - _from) / _step).clamp(0.0, _n - 1.001), i = u.toInt();
  return f[i][k] + (f[i + 1][k] - f[i][k]) * (u - i);
}

/// [o] (logic/orientation.dart's track, with head_at and ending at a hit) carried on: {t_ms, q, head_at} like its own, or null.
/// [rows]: the whole recording. [calmMs]: when the gyro is right again, if known.
Map<String, Object?>? goesOn(
  Map<String, Object?> o,
  SwingPath path,
  List<List<double>> rows,
  List<double> bias,
  String? head,
  AfterModel? model, {
  double? calmMs,
}) {
  final at = o['head_at'] as List<_V>?, times = o['t_ms'] as List<double>, turns = o['q'] as List<_V>;
  final shaft = (o['axes'] as Map)['shaft'] as _V;
  if (model == null || head != model.head || at == null || at.isEmpty || rows.isEmpty) return null;
  if (qTurn(turns.first, shaft)[1] <= 0) return null; // a left-hander
  final contact = times.last, rest = o['address_ms'] as List<double>;

  // at address: the g that the 16 g sensor reads, and what the 320 g sensor reads more than it
  final still = [
    for (final r in rows)
      if (rest[0] <= r[0] && r[0] < rest[1]) r,
  ];
  if (still.isEmpty) return null;
  final m = [for (var k = 4; k < 10; k++) still.fold(0.0, (s, r) => s + r[k]) / still.length];
  final g = math.sqrt(m[0] * m[0] + m[1] * m[1] + m[2] * m[2]), more = [for (var k = 0; k < 3; k++) m[3 + k] - m[k]];

  final late = [
    for (final r in rows)
      if (contact - 45 <= r[0] && r[0] <= contact + _until + 35) r,
  ];
  if (late.isEmpty || late.last[0] < contact + 60) return null; // too short
  var calm = 0.0;
  for (var i = 1; i < late.length; i++) {
    final a = late[i - 1], b = late[i];
    if (b[0] - a[0] > 3) return null; // samples are missing
    if (b[0] > contact && _far(a.sublist(1, 4), b.sublist(1, 4)) > _calm) calm = b[0] - contact + 4;
  }
  calm = calmMs ?? calm;
  if (calm > math.min(_until, late.last[0] - contact) - 10) {
    return null; // it never calms down: nothing to tie the end to
  }

  _V handsOf(int i) {
    final s = qTurn(turns[i], shaft);
    return [for (var k = 0; k < 3; k++) at[i][k] + _hands * s[k]];
  }

  // what may be believed of it
  final seen = <(int, int, double, double)>[], grid = _grid(late, bias, contact);
  for (var i = 0, j = 0; i < _n; i++) {
    final t = _from + i * _step, v = grid[i], ms = contact + t;
    if (v != null && !(-2 < t && t < calm + 3)) {
      for (var k = 0; k < 3; k++) {
        seen.add((i, k, v[k], t < 0 ? 0.15 : 0)); // the ball changed the swing: what came before says less
      }
    }
    if (v != null && !(-3 < t && t < 8)) {
      for (var k = 3; k < 6; k++) {
        seen.add((i, k, v[k], -2 < t && t < calm + 3 ? 0.05 : 0));
      }
    }
    if (t > 0 || ms < times.first || ms > times.last + 0.01) continue;
    while (j < times.length - 2 && times[j + 1] < ms) {
      j++;
    }
    final u = ((ms - times[j]) / (times[j + 1] - times[j])).clamp(0.0, 1.0), a = handsOf(j), b = handsOf(j + 1);
    for (var k = 0; k < 3; k++) {
      seen.add((i, 6 + k, (a[k] + (b[k] - a[k]) * u) / _place, 0.02));
    }
  }
  final f = _fill(model, seen);
  if (f == null) return null;

  final turn = [
    for (final r in late)
      (
        t: r[0] - contact,
        w: [for (var k = 0; k < 3; k++) r[1 + k] - bias[k]],
        f: [
          for (final v in highG([for (var k = 0; k < 3; k++) r[7 + k] - more[k]])) v / g,
        ],
      ),
  ];
  _V? mean(double a, double b) {
    final w = [
      for (final r in turn)
        if (a <= r.t && r.t < b) r.w,
    ];
    return w.isEmpty ? null : [for (var k = 0; k < 3; k++) w.fold(0.0, (s, v) => s + v[k]) / w.length];
  }

  // where the filled turning doesn't meet the gyro's at either end, the difference fades into the gap
  final into = mean(-4, 0.01), out = mean(calm, calm + 4);
  if (into == null || out == null) return null;
  final before = [for (var k = 0; k < 3; k++) into[k] - _cell(f, -2, k) * _turn];
  final then = [for (var k = 0; k < 3; k++) out[k] - _cell(f, calm + 2, k) * _turn];
  final ends = handsOf(times.length - 1), start = [for (var k = 0; k < 3; k++) ends[k] - _cell(f, 0, 6 + k) * _place];
  final way = _rad(path.pathDeg + path.leanOffDeg), down = _rad(path.descentDeg), fast = path.speedMph / _mph;
  var v = [
    fast * math.cos(down) * math.cos(way),
    -fast * math.cos(down) * math.sin(way),
    -fast * math.sin(down),
  ]; // of the middle of the face
  var q = turns.last, p = at.last, due = 2.0;
  _V? pull, was, lastW;
  var lastT = 0.0;
  final ts = <double>[], qs = <_V>[], places = <_V>[];
  for (final r in turn) {
    final t = r.t;
    if (t < -0.01) continue; // contact is rounded to 0.01 ms
    if (t > _until) break;
    var w = r.w;
    if (t < calm) {
      final u = t / calm;
      w = [
        for (var k = 0; k < 3; k++)
          _cell(f, t, k) * _turn + before[k] * math.exp(-t / 8) + then[k] * u * u * (3 - 2 * u),
      ];
    }
    final dt = (t - lastT) / 1000;
    if (lastW != null) q = qStep(q, [for (var k = 0; k < 3; k++) (w[k] + lastW[k]) / 2], dt);
    // the sensor's own speed from its forces, and round it the face
    final a = qTurn(q, r.f), force = [a[0] * _g, a[1] * _g, (a[2] - 1) * _g];
    final lever = qTurn(q, _cross([for (final x in w) _rad(x)], faceFromSensor));
    if (pull == null) {
      v = [for (var k = 0; k < 3; k++) v[k] - lever[k]];
    } else {
      v = [for (var k = 0; k < 3; k++) v[k] + (force[k] + pull[k]) / 2 * dt];
    }
    final face = [for (var k = 0; k < 3; k++) v[k] + lever[k]];
    if (was != null) p = [for (var k = 0; k < 3; k++) p[k] + (face[k] + was[k]) / 2 * dt];
    pull = force;
    was = face;
    lastT = t;
    lastW = w;
    if (t < due) continue;
    due += 2;
    final s = qTurn(q, shaft), e = math.exp(-t / 60);
    var u = ((t - _own.$1) / (_own.$2 - _own.$1)).clamp(0.0, 1.0);
    u = u * u * (3 - 2 * u);
    ts.add(_at(contact + t, 2));
    qs.add([for (final x in q) _at(x, 5)]);
    places.add([
      for (var k = 0; k < 3; k++)
        _at(p[k] * (1 - u) + (_cell(f, t, 6 + k) * _place + start[k] * e - _hands * s[k]) * u, 4),
    ]);
  }
  return ts.length > 10 ? {'t_ms': ts, 'q': qs, 'head_at': places} : null;
}
