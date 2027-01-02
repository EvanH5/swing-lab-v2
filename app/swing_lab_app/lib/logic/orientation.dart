// The club's turn through a swing, for the 3D replay: a Dart port of web/orient.py and of what web/swinglab/v2pages.py
// (api_v2orient) adds to it, in the form the replay page reads (web/static/replay). test/orientation_test.dart holds it to
// the website's answers (test/fixtures/replay_cases.json, written by tool/replay_cases.py).
import 'dart:math' as math;

import 'shock.dart' show Mount;
import 'swing_path.dart' show PathPoint, SwingPath;

typedef _V = List<double>;

double _dot(_V a, _V b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
_V _cross(_V a, _V b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
_V _unit(_V a) {
  final n = math.sqrt(_dot(a, a));
  return n > 0 ? [a[0] / n, a[1] / n, a[2] / n] : a;
}

/// [a] less its part along the unit vector [u].
_V _square(_V a, _V u) {
  final d = _dot(a, u);
  return [a[0] - u[0] * d, a[1] - u[1] * d, a[2] - u[2] * d];
}

_V _norm(_V q) {
  final n = math.sqrt(q.fold(0.0, (s, x) => s + x * x));
  return [for (final x in q) x / n];
}

const _rad = math.pi / 180;

/// [q] followed by one step of the gyro: [w] deg/s in the club's own axes for [dt] s.
List<double> qStep(List<double> q, List<double> w, double dt) {
  final r = [for (final x in w) x * _rad * dt], th = math.sqrt(_dot(r, r));
  final s = th < 1e-12 ? 0.5 : math.sin(th / 2) / th, c = math.cos(th / 2);
  final i = r[0] * s, j = r[1] * s, k = r[2] * s;
  return _norm([
    q[0] * c - q[1] * i - q[2] * j - q[3] * k,
    q[0] * i + q[1] * c + q[2] * k - q[3] * j,
    q[0] * j - q[1] * k + q[2] * c + q[3] * i,
    q[0] * k + q[1] * j - q[2] * i + q[3] * c,
  ]);
}

/// The rotation whose matrix has the rows [a], [b], [c].
_V _basis(_V a, _V b, _V c) {
  final tr = a[0] + b[1] + c[2];
  if (tr > 0) {
    final s = math.sqrt(tr + 1) * 2;
    return _norm([s / 4, (c[1] - b[2]) / s, (a[2] - c[0]) / s, (b[0] - a[1]) / s]);
  }
  if (a[0] > b[1] && a[0] > c[2]) {
    final s = math.sqrt(1 + a[0] - b[1] - c[2]) * 2;
    return _norm([(c[1] - b[2]) / s, s / 4, (a[1] + b[0]) / s, (a[2] + c[0]) / s]);
  }
  if (b[1] > c[2]) {
    final s = math.sqrt(1 + b[1] - a[0] - c[2]) * 2;
    return _norm([(a[2] - c[0]) / s, (a[1] + b[0]) / s, s / 4, (b[2] + c[1]) / s]);
  }
  final s = math.sqrt(1 + c[2] - a[0] - b[1]) * 2;
  return _norm([(b[0] - a[1]) / s, (a[2] + c[0]) / s, (b[2] + c[1]) / s, s / 4]);
}

/// [v] turned by [q].
List<double> qTurn(List<double> q, List<double> v) {
  final u = [q[1], q[2], q[3]], a = _cross(u, v), b = _cross(u, a);
  return [for (var k = 0; k < 3; k++) v[k] + 2 * (q[0] * a[k] + b[k])];
}

double _at(double v, int digits) => double.parse(v.toStringAsFixed(digits));
List<double> _at5(Iterable<double> v) => [for (final x in v) _at(x, 5)];

/// The track: the sensor's turn every 2 ms from the address on (world: z up, x where the face pointed at address, y to the
/// golfer), the club's axes in the sensor's, and with a [path] the head's place. Null: too few samples. [mount]: the club's
/// directions, measured ([calibrated]) or from its head's CAD; null: the sensor flat on the back of the face, as the first
/// clubs had it. [endMs]: from there on the gyro is upset.
Map<String, Object?>? replayTrack(
  List<List<double>> all,
  Map<String, double?> events,
  List<double> bias, {
  required double lieDeg,
  Mount? mount,
  bool calibrated = false,
  double? odrHz,
  SwingPath? path,
  double? endMs,
}) {
  final rows = endMs == null
          ? all
          : [
              for (final r in all)
                if (r[0] <= endMs + 0.01) r,
            ],
      n = rows.length;
  if (n < 50) return null;
  final dts = [for (var i = 1; i < n; i++) rows[i][0] - rows[i - 1][0]]..sort();
  final dt0 = dts[dts.length ~/ 2] == 0 ? 0.52 : dts[dts.length ~/ 2], odr = odrHz ?? 1000 / dt0;
  int index(double ms) {
    final i = rows.indexWhere((r) => r[0] >= ms);
    return i < 0 ? n : i;
  }

  // the still stretch before the takeaway, where the accelerometer shows which way is up
  final take = events['takeaway'], began = events['address_start'];
  final tk = take != null ? index(take) : math.min(n - 1, (odr * 0.6).toInt());
  final least = math.max(1, odr ~/ 10);
  var a1 = tk - (odr * 0.15).toInt();
  if (a1 < least) a1 = tk > least ? tk - least : tk;
  var a0 = began != null ? index(began) : 0;
  if (a0 < a1 - odr ~/ 2) a0 = a1 - odr ~/ 2;
  if (a1 - a0 < least) a0 = a1 > least * 2 ? a1 - least * 2 : 0;
  a1 = math.max(a1, a0 + 1);
  if (a1 >= n) return null;
  final up = _unit([for (var j = 0; j < 3; j++) rows.sublist(a0, a1).fold(0.0, (s, r) => s + r[4 + j]) / (a1 - a0)]);

  final _V shaft, out;
  if (mount != null) {
    shaft = _unit(mount.shaft);
    out = mount.face;
  } else {
    final level = _unit(_square([1, 0, 0], up)), c = math.cos(lieDeg * _rad), s = math.sin(lieDeg * _rad);
    shaft = _unit([for (var k = 0; k < 3; k++) level[k] * c + up[k] * s]);
    out = const [0, 0, 1];
  }
  final face = _unit(_square(out, shaft));
  var ex = _square(mount != null ? out : face, up);
  if (_dot(ex, ex) < 1e-9) ex = _cross(up, up[1].abs() < 0.9 ? const [0, 1, 0] : const [1, 0, 0]);
  ex = _unit(ex);
  var q = _basis(ex, _cross(up, ex), up);

  final times = <double>[], turns = <List<double>>[];
  void keep(double t) {
    times.add(_at(t, 2));
    turns.add(_at5(q));
  }

  _V rate(int i) => [for (var j = 0; j < 3; j++) rows[i][1 + j] - bias[j]];
  var before = rate(a1), next = rows[a1][0] + 2;
  keep(rows[a1][0]);
  for (var i = a1 + 1; i < n; i++) {
    final w = rate(i), dt = rows[i][0] - rows[i - 1][0];
    q = qStep(q, [for (var j = 0; j < 3; j++) (w[j] + before[j]) / 2], (dt <= 0 ? dt0 : dt) / 1000);
    before = w;
    if (rows[i][0] >= next) {
      keep(rows[i][0]);
      next += 2;
    }
  }
  if (times.last < _at(rows.last[0], 2)) keep(rows.last[0]);
  return {
    'available': true,
    't_ms': times,
    'q': turns,
    'address_ms': [_at(rows[a0][0], 1), _at(rows[a1][0], 1)],
    'axes': {
      'up': _at5(up),
      'shaft': _at5(shaft),
      'face': _at5(face),
      'normal': mount == null ? null : _at5(_unit(mount.face)),
      'source': mount == null
          ? 'nominal'
          : calibrated
          ? 'cal'
          : 'cad',
    },
    'events': events,
    'end_ms': ?endMs,
    if (path != null && path.why == null) ...{
      'head_at': _places(path.points, times),
      'contact_ms': path.contactMs,
      'path_deg': path.pathDeg,
      'path_from': path.video == null ? 'club' : 'video',
      'lean_off_deg': path.leanOffDeg,
      'plane_deg': path.planeDeg,
      'plane_way_deg': path.planeWayDeg,
      'rise_m': path.riseM,
      'place': path.place,
      'place_from': path.placeFrom,
      'hit': path.hit,
      'descent_deg': path.descentDeg,
      'low_point_in': path.lowPointIn,
    },
  };
}

/// Where the head is at each time, metres from its place at address.
List<List<double>> _places(List<PathPoint> p, List<double> times) {
  var k = 0;
  return [
    for (final t in times)
      () {
        while (k < p.length - 2 && p[k + 1].t < t) {
          k++;
        }
        final a = p[k], b = p[k + 1], u = ((t - a.t) / (b.t - a.t)).clamp(0.0, 1.0);
        return [_at(a.x + (b.x - a.x) * u, 4), _at(a.y + (b.y - a.y) * u, 4), _at(a.z + (b.z - a.z) * u, 4)];
      }(),
  ];
}
