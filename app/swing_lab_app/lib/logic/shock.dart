// Where on the face a REAL hit was, from the 320 g sensor alone: a Dart port of web/swinglab/shock.py (read its header for how
// it works). The same numbers and the same model (assets/shock_model.json); test/shock_test.dart holds the two together.
// How good it is stands there too.
import 'dart:convert';
import 'dart:math' as math;

import 'strike.dart' show solve;

const _stepG = 8.0; // between two readings: a hit
const _moving = 500.0; // deg/s just before it: slower is a tap or the club being put down
const _boardMs = 3.0; // a hit the board felt is this close to the time it gave
const _highMax = 318.0; // g: at its end the sensor says only "at least"
const _before = 30, _match = 9; // samples: the run-up that is carried on, and what is matched
const _noise = 2.0, _share = 0.05; // g, and a share of the largest reading
// mm: how far from the middle hits may well be; wide, so hits near the edge aren't pulled in
const _face = (25.0, 20.0);
const _drag = (0.05, 0.10); // how much the drag up and across the face varies
const _swing = 1.5; // g per ms: the swing's own change
const _others = 2.0; // mm: what equally good models differ by
const _summed = 6; // readings after the hit that what the marks taught goes by
const _unsure = 7.0; // misfit over this: the reading doesn't look like the model
const _lightest = 10.0; // g, summed into the face: less is no hit that can be read

/// What the player's marked hits taught (web/tools/shock_marks.py).
typedef Taught = ({double share, List<double> base, List<List<double>> perG, List<double> push, List<double> pm});

class ShockModel {
  final List<String> heads;
  final double friction, stepMs;
  final List<double> contactMs;
  final List<List<List<List<double>>>> loads; // [contact time][step][toe, up, out][load]
  final Taught? marks;
  const ShockModel(this.heads, this.friction, this.stepMs, this.contactMs, this.loads, [this.marks]);

  static ShockModel parse(String json) {
    final j = jsonDecode(json) as Map<String, dynamic>;
    List<double> row(Object? r) => [for (final v in r as List) (v as num).toDouble()];
    return ShockModel(
      [for (final h in j['heads'] as List) '$h'],
      (j['friction'] as num).toDouble(),
      (j['step_ms'] as num).toDouble(),
      row(j['contact_ms']),
      [
        for (final c in j['loads'] as List)
          [
            for (final step in c as List) [for (final r in step as List) row(r)],
          ],
      ],
      switch (j['marks']) {
        final Map<String, dynamic> m => (
          share: (m['share'] as num).toDouble(),
          base: row(m['base']),
          perG: [for (final r in m['per_g'] as List) row(r)],
          push: row(m['push']),
          pm: row(m['pm']),
        ),
        _ => null,
      },
    );
  }
}

/// The club's shaft and face in the sensor's axes, from its alignment calibration.
typedef Mount = ({List<double> shaft, List<double> face});

/// The swing's own calibration (web/swinglab/v2swing.py calibrated_mount); null: none, or not unit vectors.
Mount? calibratedMount(Map<String, String> v) {
  if (v['v2_aligned'] != 'cal') return null;
  List<double>? of(String k) {
    final d = [
      for (final a in ['x', 'y', 'z']) double.tryParse(v['v2_align_${k}_$a'] ?? ''),
    ];
    if (d.contains(null)) return null;
    final u = d.cast<double>();
    return (_dot(u, u) - 1).abs() > 0.01 ? null : u;
  }

  final shaft = of('shaft'), face = of('face');
  return shaft == null || face == null ? null : (shaft: shaft, face: face);
}

double _dot(List<double> a, List<double> b) {
  var s = 0.0;
  for (var i = 0; i < a.length; i++) {
    s += a[i] * b[i];
  }
  return s;
}

/// Index of the last reading before the hit in [rows] (as [place] wants them), or null. [boardMs]: when the board felt it, if it did.
int? firstShock(List<List<double>> rows, [double? boardMs]) {
  int? first;
  for (var i = 0; i + 1 < rows.length; i++) {
    final a = rows[i], b = rows[i + 1];
    final x = a[7] - b[7], y = a[8] - b[8], z = a[9] - b[9];
    if (math.sqrt(x * x + y * y + z * z) <= _stepG) continue;
    if (math.sqrt(a[1] * a[1] + a[2] * a[2] + a[3] * a[3]) <= _moving) continue;
    first ??= i;
    if (boardMs == null) return i;
    if ((a[0] - boardMs).abs() <= _boardMs) return i;
  }
  return first;
}

/// Rows that turn a reading into toe, up and out of the face.
List<List<double>> turned(Mount m) {
  // the shaft's lean toward the heel, seen on the face of the v2.2 7 iron
  const lie = 63 * math.pi / 180, loft = 31 * math.pi / 180;
  final up = math.sin(lie) * math.cos(loft), heel = math.cos(lie), h = math.sqrt(up * up + heel * heel);
  final c = up / h, s = heel / h;
  final f = math.sqrt(_dot(m.face, m.face)), out = [for (final v in m.face) v / f];
  final along = _dot(m.shaft, out);
  var flat = [for (var i = 0; i < 3; i++) m.shaft[i] - along * out[i]]; // the shaft as it lies in the face
  final n = math.sqrt(_dot(flat, flat));
  flat = [for (final v in flat) v / n];
  final side = [
    flat[1] * out[2] - flat[2] * out[1],
    flat[2] * out[0] - flat[0] * out[2],
    flat[0] * out[1] - flat[1] * out[0],
  ]; // toward the heel
  return [
    [for (var i = 0; i < 3; i++) -s * flat[i] - c * side[i]],
    [for (var i = 0; i < 3; i++) c * flat[i] - s * side[i]],
    out,
  ];
}

/// What the jolt says. [toePm], [highPm]: one standard deviation (mm). [why]: nothing, and why not.
class Shock {
  final double toe, high, toePm, highPm, ns, contactMs, misfit;
  final bool sure;
  final String? why;
  const Shock(this.toe, this.high, this.toePm, this.highPm, this.ns, this.contactMs, this.misfit, this.sure)
    : why = null;
  const Shock.no(String this.why)
    : toe = 0,
      high = 0,
      toePm = 0,
      highPm = 0,
      ns = 0,
      contactMs = 0,
      misfit = 0,
      sure = false;
}

/// [_matched] weighed with what the marked hits taught; the pm: what was left on hits kept out of the fitting.
Shock place(List<List<double>> rows, Mount mount, ShockModel m, {int? at}) {
  final (r, summed) = _matched(rows, mount, m, at: at);
  final k = m.marks;
  if (r.why != null || k == null) return r;
  final into = -summed[2], low = k.push[0], top = k.push[1];
  if (into < _lightest) return const Shock.no("the readings don't look like a hit on the face");
  // a push the marked hits didn't have is read as the nearest one they had, and far from theirs nothing says how good the spot is
  final size = math.min(math.max(into, low), top) / into, felt = [for (final v in summed) v * size];
  final sure = r.sure && low / 2 <= into && into <= top * 1.5;
  double mix(int i, double v) => k.share * v + k.base[i] + _dot(k.perG[i], felt);
  return Shock(mix(0, r.toe), mix(1, r.high), k.pm[0], k.pm[1], r.ns, r.contactMs, r.misfit, sure);
}

typedef _Try = ({double q, List<double> x, double tc, double miss, List<double> inv});

/// [rows]: t (ms), gyro (deg/s) x 3, low-g (g) x 3, high-g (g) x 3; [at]: [firstShock]'s answer.
(Shock, List<double>) _matched(List<List<double>> rows, Mount mount, ShockModel m, {int? at}) {
  final hit = at ?? firstShock(rows);
  if (hit == null) return (const Shock.no('nothing was hit'), const []);
  if (hit < _before || hit + _match > rows.length) {
    return (const Shock.no('the recording has no samples around the hit'), const []);
  }
  final near = rows.sublist(hit - _before, hit + _match);
  final gaps = [for (var i = 1; i < near.length; i++) near[i][0] - near[i - 1][0]], sorted = [...gaps]..sort();
  if (sorted.last > 1.6 * sorted[sorted.length ~/ 2]) {
    return (const Shock.no('samples are missing around the hit'), const []);
  }

  final r = turned(mount), t0 = rows[hit][0];
  final y = [
    for (final x in near) [for (final axis in r) axis[0] * x[7] + axis[1] * x[8] + axis[2] * x[9]],
  ];
  final all = [for (final x in near) x[0] - t0], tb = all.sublist(0, _before + 1), t = all.sublist(_before);
  double mean(List<double> v) => v.reduce((a, b) => a + b) / v.length;
  final mt = mean(tb);
  final seen = <List<double>>[]; // what the hit added: beyond the straight line through the run-up
  for (var c = 0; c < 3; c++) {
    final yb = [for (final v in y.sublist(0, _before + 1)) v[c]], my = mean(yb);
    var over = 0.0, under = 0.0;
    for (var i = 0; i < tb.length; i++) {
      over += (tb[i] - mt) * (yb[i] - my);
      under += (tb[i] - mt) * (tb[i] - mt);
    }
    final slope = over / under;
    seen.add([for (var k = 0; k < _match; k++) y[_before + k][c] - my - slope * (t[k] - mt)]);
  }
  final top = seen.expand((v) => v).fold(0.0, (a, v) => math.max(a, v.abs()));
  final off = math.sqrt(_noise * _noise + _share * top * _share * top);
  // N s, roughly: sizes what is likely below
  final push = math.max(0.01, -seen[2].take(5).reduce((a, b) => a + b) * 0.52e-3);
  final likely = [4 * push, push * _face.$1, push * _face.$2, push * _drag.$1, push * _drag.$2, _swing, _swing, _swing];
  final want = [
    for (var k = 0; k < _match; k++)
      for (var c = 0; c < 3; c++) seen[c][k] / off,
  ];
  final yy = _dot(want, want);
  final tries = <_Try>[];
  for (final (n, load) in m.loads.indexed) {
    final last = load.length - 2;
    for (var step = 0; step < 12; step++) {
      final start = -0.4 + 0.08 * step;
      final a = <List<double>>[];
      for (var k = 0; k < _match; k++) {
        final u = (t[k] - start) / m.stepMs, j = u.truncate().clamp(0, last), f = u - j;
        for (var c = 0; c < 3; c++) {
          final v = [for (var p = 0; p < 5; p++) u >= 0 ? load[j][c][p] * (1 - f) + load[j + 1][c][p] * f : 0.0];
          v[0] += m.friction * v[3];
          a.add([for (final x in v) x / off, for (var d = 0; d < 3; d++) c == d ? t[k] / off : 0.0]);
        }
      }
      final nn = [
        for (var p = 0; p < 8; p++)
          [
            for (var q = 0; q < 8; q++)
              a.fold(0.0, (s, row) => s + row[p] * row[q]) + (p == q ? 1 / (likely[p] * likely[p]) : 0.0),
          ],
      ];
      final ay = [
        for (var p = 0; p < 8; p++) [for (var i = 0; i < a.length; i++) a[i][p] * want[i]].fold(0.0, (s, v) => s + v),
      ];
      final x = solve(nn, ay);
      if (x == null || x[0] <= 0) continue;
      final inv = <double>[]; // the inverse's diagonal
      for (var p = 0; p < 8; p++) {
        inv.add(solve(nn, [for (var q = 0; q < 8; q++) p == q ? 1.0 : 0.0])![p]);
      }
      final miss = math.max(0.0, yy - _dot(ay, x));
      // how well this start and contact time fit; exact fits don't count for more just by being narrow
      tries.add((q: -15.5 * math.log(4 + miss) - 0.5 * _logdet(nn), x: x, tc: m.contactMs[n], miss: miss, inv: inv));
    }
  }
  if (tries.isEmpty) return (const Shock.no("the readings don't look like a hit on the face"), const []);
  final best = tries.fold(double.negativeInfinity, (a, q) => math.max(a, q.q));
  final weigh = [for (final q in tries) math.exp(q.q - best)], total = weigh.reduce((a, b) => a + b);
  double over(double Function(_Try) f) {
    var s = 0.0;
    for (final (i, q) in tries.indexed) {
      s += weigh[i] * f(q);
    }
    return s / total;
  }

  final toe = over((q) => q.x[1] / q.x[0]), high = over((q) => q.x[2] / q.x[0]), misfit = over((q) => q.miss) / 22;
  double pm(int i, double v) => math.sqrt(
    over((q) {
          final d = q.x[i] / q.x[0] - v;
          return math.max(1.0, (q.miss + 4) / 31) * q.inv[i] / (q.x[0] * q.x[0]) + d * d;
        }) +
        _others * _others,
  );
  final most = near.skip(_before).fold(0.0, (a, x) => [x[7], x[8], x[9]].fold(a, (b, v) => math.max(b, v.abs())));
  final summed = [for (final v in seen) v.take(_summed).fold(0.0, (a, b) => a + b)];
  final spot = Shock(
    toe,
    high,
    pm(1, toe),
    pm(2, high),
    over((q) => q.x[0]),
    over((q) => q.tc),
    misfit,
    misfit <= _unsure && most < _highMax,
  );
  return (spot, summed);
}

double _logdet(List<List<double>> a) {
  final m = [
    for (final r in a) [...r],
  ];
  var s = 0.0;
  for (var i = 0; i < m.length; i++) {
    // symmetric and positive: no pivots needed
    s += math.log(m[i][i]);
    for (var r = i + 1; r < m.length; r++) {
      final f = m[r][i] / m[i][i];
      for (var c = i; c < m.length; c++) {
        m[r][c] -= f * m[i][c];
      }
    }
  }
  return s;
}
