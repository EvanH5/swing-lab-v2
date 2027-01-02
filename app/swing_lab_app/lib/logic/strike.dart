// Where on the face a swing met the ball or the tee, from what the hit did to the head: a Dart port of
// web/swinglab/strike.py (read its header for how it works and how well), so the phone has the contact without the Mac.
// The same numbers and the same model (assets/strike_model.json); test/strike_test.dart holds the two together.
// SIMULATED so far. REAL hits upset the gyro, so a club with an alignment calibration is read by shock.dart instead: from the
// 320 g sensor alone, also when the club missed the hit. How good those spots are stands there. The marks a player makes
// on the website stay there: this is the spot as felt.
import 'dart:convert';
import 'dart:math' as math;

import 'shock.dart';

const _before = 20, _after = 8; // samples: the run-up that is carried on, and what is matched
const _gyroMax = 3990.0, _highMax = 318.0; // deg/s, g: at its end the reading says nothing
const _noise = (10.0, 4.0), _share = 0.04, _grows = 0.35; // deg/s and g, of the largest change, per sample
const _swing = (15.0, 20.0); // the swing's own change after the hit: deg/s per ms, g
const _fitMax = 2.5;
const _teeKg = 0.0075, _foamKg = 0.0105; // the weight behind the hit: less was a tee, more a ball

/// mm: over 95 % of the simulated hits were found within this.
const strikePm = 9.0;

/// mm from the middle that counts as solid: a choice, about as fine as the spot is known (web ui/strikemap.js).
const solidMm = 10.0;

class StrikeModel {
  final List<String> heads;
  final List<List<double>> axes; // the head's axes from the sensor's
  final double stepMs;
  final List<double> contactMs;
  final List<List<List<List<double>>>> loads; // [contact time][hit in the middle, per mm toe, per mm up][step][channel]
  final List<List<double>> turns; // [contact time][the same three]: deg the face opens
  const StrikeModel(this.heads, this.axes, this.stepMs, this.contactMs, this.loads, this.turns);

  static StrikeModel parse(String json) {
    final j = jsonDecode(json) as Map<String, dynamic>;
    List<double> row(Object? r) => [for (final v in r as List) (v as num).toDouble()];
    return StrikeModel(
      [for (final h in j['heads'] as List) '$h'],
      [for (final r in j['axes_from_sensor'] as List) row(r)],
      (j['step_ms'] as num).toDouble(),
      row(j['contact_ms']),
      [
        for (final c in j['loads'] as List)
          [
            for (final load in c as List) [for (final r in load as List) row(r)],
          ],
      ],
      [
        for (final c in j['turns'] as List) [for (final t in c as List) ((t as List).first as num).toDouble()],
      ],
    );
  }
}

/// What the readings around the hit say, before anything is asked about the face. [why]: nothing, and why not.
class Located {
  final double toe, high, ns, contactMs, opened, openedMiddle, fit;
  final String? why;
  const Located(this.toe, this.high, this.ns, this.contactMs, this.opened, this.openedMiddle, this.fit) : why = null;
  const Located.no(String this.why) : toe = 0, high = 0, ns = 0, contactMs = 0, opened = 0, openedMiddle = 0, fit = 0;

  bool get onFace => onSpot(toe, high);
}

/// mm from the middle: beyond this it wasn't met on the face.
bool onSpot(double toe, double high) => toe >= -34 && toe <= 38 && high >= -24 && high <= 26;

/// shock.dart's answer; one just past the edge, by no more than it is usually off, was met at the edge.
Shock toEdge(Shock r) {
  if (r.why != null || !r.sure) return r;
  final toe = r.toe.clamp(-34.0, 38.0), high = r.high.clamp(-24.0, 26.0);
  if ((toe - r.toe).abs() > r.toePm || (high - r.high).abs() > r.highPm) return r;
  return Shock(toe, high, r.toePm, r.highPm, r.ns, r.contactMs, r.misfit, r.sure);
}

/// x of A x = y (small, symmetric), by elimination with pivots; null when it has no single answer.
List<double>? solve(List<List<double>> a, List<double> y) {
  final n = y.length;
  final m = [
    for (var i = 0; i < n; i++) [...a[i], y[i]],
  ];
  for (var i = 0; i < n; i++) {
    var p = i;
    for (var r = i + 1; r < n; r++) {
      if (m[r][i].abs() > m[p][i].abs()) p = r;
    }
    if (m[p][i].abs() < 1e-12) return null;
    final swap = m[i];
    m[i] = m[p];
    m[p] = swap;
    for (var r = i + 1; r < n; r++) {
      final f = m[r][i] / m[i][i];
      if (f == 0) continue;
      for (var c = i; c <= n; c++) {
        m[r][c] -= f * m[i][c];
      }
    }
  }
  final x = List.filled(n, 0.0);
  for (var i = n - 1; i >= 0; i--) {
    var s = m[i][n];
    for (var c = i + 1; c < n; c++) {
      s -= m[i][c] * x[c];
    }
    x[i] = s / m[i][i];
  }
  return x;
}

/// The parabola through [ys] (least squares), read at the times [at].
List<double> _carryOn(List<double> ts, List<double> ys, List<double> at) {
  final s = [for (var k = 0; k < 5; k++) ts.fold(0.0, (a, t) => a + math.pow(t, k))];
  final b = [
    for (var i = 0; i < 3; i++)
      [for (var k = 0; k < ts.length; k++) ys[k] * math.pow(ts[k], i)].reduce((a, v) => a + v),
  ];
  final c = solve([
    for (var i = 0; i < 3; i++) [for (var j = 0; j < 3; j++) s[i + j]],
  ], b)!;
  return [for (final t in at) c[0] + c[1] * t + c[2] * t * t];
}

/// [rows]: t (ms), gyro (deg/s) x 3, low-g (g) x 3, high-g (g) x 3; [impactMs]: the board's impact, the first sample of the contact.
Located locate(List<List<double>> rows, double impactMs, StrikeModel m) {
  final first = rows.indexWhere((r) => r[0] >= impactMs - 0.05);
  if (first <= _before || first + _after > rows.length) {
    return const Located.no('the recording has no samples around the hit');
  }
  final near = rows.sublist(first - 1 - _before, first + _after);
  final usual = (near[_before][0] - near[0][0]) / _before;
  var gap = usual > 0.8;
  for (var i = 1; i < near.length; i++) {
    if (near[i][0] - near[i - 1][0] > 1.6 * math.max(usual, 0.4)) gap = true;
  }
  if (gap) return const Located.no('samples are missing around the hit');

  final t0 = near[_before][0];
  List<double> turn(List<double> r, int at) => [
    for (final row in m.axes) row[0] * r[at] + row[1] * r[at + 1] + row[2] * r[at + 2],
  ];
  final y = [
    for (final r in near) [...turn(r, 1), ...turn(r, 7)],
  ];
  final t = [for (final r in near) r[0] - t0];
  final later = t.sublist(_before + 1);
  final base = [
    for (var c = 0; c < 6; c++)
      _carryOn(t.sublist(0, _before + 1), [for (final r in y.sublist(0, _before + 1)) r[c]], later),
  ];
  // the sensor's axis behind each of the head's
  final axis = [
    for (final row in m.axes) [0, 1, 2].reduce((a, b) => row[b].abs() > row[a].abs() ? b : a),
  ];
  final seen = <(int, int, double, double)>[], full = <(int, int, double, double)>[]; // full: at the sensor's end
  for (var k = 0; k < later.length; k++) {
    final i = _before + 1 + k;
    for (var c = 0; c < 6; c++) {
      final gyro = c < 3, raw = near[i][(gyro ? 1 : 7) + axis[c % 3]];
      (raw.abs() > (gyro ? _gyroMax : _highMax) ? full : seen).add((c, k, t[i], y[i][c] - base[c][k]));
    }
  }
  if (seen.where((s) => s.$1 < 3).length < 12) {
    return const Located.no('the hit turned the head faster than the sensor can read');
  }
  double largest(bool gyro) =>
      [...seen, ...full].where((s) => (s.$1 < 3) == gyro).fold(0.0, (a, s) => math.max(a, s.$4.abs()));
  final topGyro = largest(true), topHigh = largest(false);
  double off(int c, int k) {
    final a = c < 3 ? _noise.$1 : _noise.$2, b = _share * (c < 3 ? topGyro : topHigh);
    return math.sqrt(a * a + b * b) * (1 + _grows * k) * (c < 3 ? 1 : 2); // the plastic rings: trust the push less
  }

  final use = [
    for (final (c, k, ti, d) in seen)
      (c, ti, d / off(c, k), 1 / off(c, k), (c < 3 ? ti * _swing.$1 : _swing.$2) / off(c, k)),
  ];
  double? best;
  late List<double> found;
  var at = 0;
  final v = List.filled(3, 0.0);
  for (var n = 0; n < m.contactMs.length; n++) {
    final load = m.loads[n], last = load[0].length - 1;
    for (var step = 0; step < 11; step++) {
      final start = -0.1 + 0.1 * step;
      final a = [for (var i = 0; i < 9; i++) List.filled(9, 0.0)], b = List.filled(9, 0.0);
      for (var i = 3; i < 9; i++) {
        a[i][i] = 1; // the swing's own change stays near _swing
      }
      var yy = 0.0;
      for (final (c, ti, d, w, own) in use) {
        final u = (ti - start) / m.stepMs, inside = u >= 0 && u < last;
        final j = inside ? u.floor() : 0, f = u - j;
        for (var p = 0; p < 3; p++) {
          v[p] = inside ? (load[p][j][c] * (1 - f) + load[p][j + 1][c] * f) * w : 0;
        }
        for (var p = 0; p < 3; p++) {
          b[p] += v[p] * d;
          a[p][3 + c] += v[p] * own;
          for (var q = 0; q < 3; q++) {
            a[p][q] += v[p] * v[q];
          }
        }
        a[3 + c][3 + c] += own * own;
        b[3 + c] += own * d;
        yy += d * d;
      }
      for (var p = 0; p < 3; p++) {
        for (var q = 3; q < 9; q++) {
          a[q][p] = a[p][q];
        }
      }
      final x = solve(a, b);
      if (x == null || x[0] <= 0) continue;
      var miss = yy;
      for (var i = 0; i < 9; i++) {
        miss -= x[i] * b[i];
      }
      for (final (c, k, ti, d) in full) {
        // it was at least this much
        final u = (ti - start) / m.stepMs;
        var got = 0.0;
        if (u >= 0) {
          final j = math.min(last, u.round());
          for (var p = 0; p < 3; p++) {
            got += x[p] * load[p][j][c];
          }
        }
        miss += math.pow(math.max(0, (d.abs() - (d > 0 ? got : -got)) / off(c, k)), 2);
      }
      if (best == null || miss < best) {
        best = miss;
        found = x;
        at = n;
      }
    }
  }
  const unlike = Located.no("the readings don't look like a hit on the face");
  if (best == null) return unlike;
  final fit = best / math.max(1, use.length - 5);
  if (fit > _fitMax) return unlike;
  final turns = m.turns[at];
  return Located(
    found[1] / found[0],
    found[2] / found[0],
    found[0],
    m.contactMs[at],
    found[0] * turns[0] + found[1] * turns[1] + found[2] * turns[2],
    found[0] * turns[0],
    fit,
  );
}

/// The contact of one swing, ready for the screens (strike.py api_strike, without the player's marks).
class Strike {
  /// Was something hit? null: the club couldn't tell.
  final bool? hit;

  /// The spot, mm from the middle of the face: + toward the toe, + up. null: it couldn't be placed ([why]).
  final double? toe, high;

  /// Degrees the hit turned the face while the ball was on it (+ open), and what the same hit in the middle would do.
  final double? opened, openedMiddle;

  /// 'foam', 'tee', or null when it could be either.
  final String? what;
  final String why;

  /// From the jolt the 320 g sensor felt (shock.dart), not from how the head twisted.
  final bool jolt;

  /// The recording shows a hit the club itself didn't report.
  final bool missed;

  /// False: the readings don't look much like the model's, so [pmToe] and [pmHigh] promise too much.
  final bool sure;

  /// mm: how far off the spot may be.
  final double pmToe, pmHigh;
  const Strike({
    this.hit,
    this.toe,
    this.high,
    this.opened,
    this.openedMiddle,
    this.what,
    this.why = '',
    this.jolt = false,
    this.missed = false,
    this.sure = true,
    this.pmToe = strikePm,
    this.pmHigh = strikePm,
  });

  bool get placed => toe != null;
  double get offMiddle => math.sqrt(toe! * toe! + high! * high!);
  bool get solid => placed && offMiddle <= solidMm;
}

/// The calibration to read this swing's jolt with, or null when shock.dart can't: not calibrated, or another head.
Mount? _joltMount(Map<String, String> v, ShockModel k) => k.heads.contains(v['v2_head']) ? calibratedMount(v) : null;

/// Why the numbers alone (without the recording) say there is no spot to look for; null when there may be one.
Strike? noStrike(Map<String, String> v, StrikeModel m, ShockModel k) =>
    _joltMount(v, k) != null ? null : _noTwist(v, m); // a hit the club missed shows only in the recording

Strike? _noTwist(Map<String, String> v, StrikeModel m) {
  final ball = v['v2_ball'];
  final hit = ball == 'yes'
      ? true
      : ball == 'no'
      ? false
      : null;
  if (hit == false) return const Strike(hit: false, why: 'nothing was hit');
  final ms = double.tryParse(v['v2_impact_ms'] ?? '');
  if (hit == null || ms == null || ms < 0 || (v['v2_motion'] ?? '').isNotEmpty) {
    return Strike(
      hit: hit,
      why: hit == true
          ? 'the recording around the hit is not good enough'
          : 'this swing has no clear hit in its recording',
    );
  }
  if (!m.heads.contains(v['v2_head'])) {
    return const Strike(hit: true, why: 'the spot can only be found with the printed v2.2 head');
  }
  return null;
}

/// [v]: the swing's numbers; [rows]: its recording, as [locate] wants it.
Strike strikeOf(Map<String, String> v, List<List<double>> rows, StrikeModel m, ShockModel k) {
  final mount = _joltMount(v, k), felt = v['v2_ball'] == 'yes';
  if (mount != null) {
    final at = firstShock(rows, felt ? double.tryParse(v['v2_impact_ms'] ?? '') : null);
    if (at != null) {
      final r = toEdge(place(rows, mount, k, at: at));
      final why = r.why ?? (onSpot(r.toe, r.high) ? null : "the hit doesn't fit anywhere on the face");
      if (why != null) return Strike(hit: true, jolt: true, missed: !felt, why: why);
      return Strike(
        hit: true,
        toe: r.toe,
        high: r.high,
        jolt: true,
        missed: !felt,
        sure: r.sure,
        pmToe: 2 * r.toePm,
        pmHigh: 2 * r.highPm,
      );
    }
  }
  final none = _noTwist(v, m);
  if (none != null) return none;
  final r = locate(rows, double.parse(v['v2_impact_ms']!), m);
  if (r.why != null) return Strike(hit: true, why: r.why!);
  double? n(String k) => double.tryParse(v[k] ?? '');
  final speed = n('v2_speed_c_mps'), loft = n('v2_dyn_loft_deg'), attack = n('v2_attack_deg_experimental');
  String? what;
  if (speed != null && loft != null && attack != null) {
    // the weight that, simply pushed along, would take this hit
    final into = speed * math.cos((loft - attack) * math.pi / 180), kg = into > 1 ? r.ns / into : null;
    what = kg == null || (kg >= _teeKg && kg <= _foamKg)
        ? null
        : kg < _teeKg
        ? 'tee'
        : 'foam';
  }
  if (!r.onFace) return Strike(hit: true, what: what, why: "the hit doesn't fit anywhere on the face");
  return Strike(hit: true, toe: r.toe, high: r.high, opened: r.opened, openedMiddle: r.openedMiddle, what: what);
}

/// A spot in words: "6 mm toward the toe, 4 mm low".
String spotWords(double toe, double high) {
  final a = toe.round(), b = high.round();
  if (a == 0 && b == 0) return 'right in the middle';
  return [
    if (a != 0) '${a.abs()} mm toward the ${a > 0 ? 'toe' : 'heel'}',
    if (b != 0) '${b.abs()} mm ${b > 0 ? 'high' : 'low'}',
  ].join(', ');
}

/// How good a hit this far (mm) from the middle is.
String strikeVerdict(double mm) => mm <= solidMm
    ? 'Solid: close to the middle'
    : mm <= 2 * solidMm
    ? 'A little off the middle'
    : 'Well off the middle';

String openWords(double deg) {
  final v = deg.abs().toStringAsFixed(1);
  return v == '0.0' ? '0.0°' : '$v° ${deg > 0 ? 'open' : 'closed'}';
}

/// A day's hits together (web ui/strikemap.js strikeMap); null when none could be placed.
class StrikePattern {
  final int hits, lost, solid, balls, tees;

  /// Spots from the jolt alone, and those of them the club is less sure of.
  final int jolts, shaky;
  final double toe, high; // their average

  /// mm: two of three hits are this close to the average.
  final double within;

  /// How far the ball turned the face on average, and hits in the middle would (three balls or more).
  final double? opened, openedMiddle;
  const StrikePattern._(
    this.hits,
    this.lost,
    this.solid,
    this.balls,
    this.tees,
    this.toe,
    this.high,
    this.within,
    this.opened,
    this.openedMiddle,
    this.jolts,
    this.shaky,
  );

  static StrikePattern? of(Iterable<Strike> day) {
    final all = day.where((s) => s.hit == true).toList(), at = all.where((s) => s.placed).toList();
    if (at.isEmpty) return null;
    double mean(Iterable<double> v) => v.reduce((a, b) => a + b) / v.length;
    final toe = mean(at.map((s) => s.toe!)), high = mean(at.map((s) => s.high!));
    final off = [for (final s in at) math.sqrt(math.pow(s.toe! - toe, 2) + math.pow(s.high! - high, 2))]..sort();
    final balls = at.where((s) => s.what == 'foam').toList();
    return StrikePattern._(
      at.length,
      all.length - at.length,
      at.where((s) => s.solid).length,
      balls.length,
      at.where((s) => s.what == 'tee').length,
      toe,
      high,
      off[(off.length * 2 / 3).ceil() - 1],
      balls.length > 2 ? mean(balls.map((s) => s.opened!)) : null,
      balls.length > 2 ? mean(balls.map((s) => s.openedMiddle!)) : null,
      at.where((s) => s.jolt).length,
      at.where((s) => s.jolt && !s.sure).length,
    );
  }

  int get either => hits - balls - tees - jolts;
}
