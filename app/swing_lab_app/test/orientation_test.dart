// The club's turn through a swing (lib/logic/orientation.dart) against the website's (web/orient.py): the same track for the
// made-up swings of fixtures/replay_cases.json (tool/replay_cases.py). With PATH_REAL=<file> also for recorded swings.
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:flutter_test/flutter_test.dart';
import 'package:swing_lab_app/data/paths.dart';
import 'package:swing_lab_app/logic/after.dart';
import 'package:swing_lab_app/logic/orientation.dart';
import 'package:swing_lab_app/logic/shock.dart' show calibratedMount;
import 'package:swing_lab_app/logic/swing_path.dart';

List<double> nums(Object? r) => [for (final v in r as List) (v as num).toDouble()];
List<List<double>> table(Object? r) => [for (final x in r as List) nums(x)];
Map<String, double?> times(Object? m) => (m as Map).map((k, v) => MapEntry('$k', (v as num?)?.toDouble()));

/// The angle between two turns that are nearly the same, degrees.
double apart(List<double> a, List<double> b) {
  var same = 0.0, other = 0.0;
  for (var i = 0; i < 4; i++) {
    same += (a[i] - b[i]) * (a[i] - b[i]);
    other += (a[i] + b[i]) * (a[i] + b[i]);
  }
  return 2 * math.sqrt(math.min(same, other)) * 180 / math.pi;
}

void near(List<double> got, List<double> want, double by, String why) {
  expect(got.length, want.length, reason: why);
  for (final (i, w) in want.indexed) {
    expect(got[i], closeTo(w, by), reason: '$why [$i]');
  }
}

void sameAxes(Map got, Map want, String name) {
  expect(got['source'], want['source'], reason: name);
  for (final k in ['up', 'shaft', 'face']) {
    near(nums(got[k]), nums(want[k]), 2e-5, '$name $k');
  }
  want['normal'] == null ? expect(got['normal'], isNull) : near(nums(got['normal']), nums(want['normal']), 2e-5, name);
}

void main() {
  final swings = {
    for (final c in jsonDecode(File('../../web/test/swingpath_cases.json').readAsStringSync()) as List)
      c['name']: c['in'],
  };
  for (final c in jsonDecode(File('test/fixtures/replay_cases.json').readAsStringSync()) as List) {
    test('the same track as Python: ${c['name']}, ${c['how']}', () {
      final i = swings[c['name']], says = c['says'] as Map, rows = table(i['rows']), name = '${c['name']} ${c['how']}';
      final mount = (shaft: nums(i['shaft']), face: nums(i['face'])), cal = c['how'] == 'cal';
      final path = swingPath(
        rows,
        mount,
        nums(i['bias']),
        (i['takeaway_ms'] as num).toDouble(),
        (i['top_ms'] as num).toDouble(),
        boardHitMs: (i['board_hit_ms'] as num?)?.toDouble(),
        addressMs: (i['address_ms'] as num?)?.toDouble(),
        teeIn: (i['tee_in'] as num?)?.toDouble(),
      );
      final o = replayTrack(
        rows,
        times(c['events']),
        nums(i['bias']),
        lieDeg: 62.5,
        mount: cal ? mount : null,
        calibrated: cal,
        path: cal ? path : null,
        endMs: (c['end_ms'] as num?)?.toDouble(),
      )!;
      final t = nums(o['t_ms']), q = table(o['q']);
      expect(t.length, says['n']);
      expect(q.length, t.length);
      sameAxes(o['axes'] as Map, says['axes'], name);
      for (final [k as int, ms as num, turn, place] in says['at'] as List) {
        expect(t[k], closeTo(ms, 0.011), reason: '$name $k');
        expect(apart(q[k], nums(turn)), lessThan(0.02), reason: '$name $k');
        if (place != null) near(table(o['head_at'])[k], nums(place), 0.002, '$name $k');
      }
      expect(o.containsKey('head_at'), cal);
    });
  }

  test('too little of a swing: no track', () {
    final rows = table(swings['steep']['rows']);
    expect(replayTrack(rows.sublist(0, 40), const {}, const [0, 0, 0], lieDeg: 62), isNull);
  });

  final real = Platform.environment['PATH_REAL'];
  test('the same as Python for recorded swings', skip: real == null ? 'PATH_REAL is not set' : false, () {
    var worst = 0.0, off = 0.0, n = 0, on = 0, onWorst = 0.0, onOff = 0.0;
    final after = AfterModel.fromJson(jsonDecode(File('assets/after_model.json').readAsStringSync()));
    for (final s in jsonDecode(File(real!).readAsStringSync()) as List) {
      final v = (s['values'] as Map).map((k, x) => MapEntry('$k', '$x')),
          rows = table(s['rows']),
          says = s['orient'] as Map,
          own = follow(v, rows);
      final o = trackOf(
        v,
        says['path_from'] ==
                'video' // the Mac has read its clip, and tells the phone
            ? (
                path: own.path.withVideo((says['path_deg'] as num).toDouble(), 1, nums(says['place'])),
                endMs: own.endMs,
                reread: own.reread,
              )
            : own,
        rows,
        lieDeg: (says['club']['lie_deg'] as num).toDouble(),
        odrHz: (s['odr'] as num?)?.toDouble(),
        after: after,
      )!;
      final t = nums(o['t_ms']), q = table(o['q']), want = table(says['q']), name = s['name'] as String;
      expect(calibratedMount(v), isNotNull);
      expect(t.length, want.length, reason: name);
      near(t, nums(says['t_ms']), 0.011, name);
      sameAxes(o['axes'] as Map, says['axes'], name);
      expect(o.containsKey('head_at'), says.containsKey('head_at'), reason: name);
      for (final (i, w) in want.indexed) {
        worst = math.max(worst, apart(q[i], w));
      }
      if (o.containsKey('head_at')) {
        final at = table(o['head_at']);
        for (final (i, w) in table(says['head_at']).indexed) {
          for (var k = 0; k < 3; k++) {
            off = math.max(off, (at[i][k] - w[k]).abs());
          }
        }
        expect(o['path_deg'], closeTo(says['path_deg'] as num, 0.02), reason: name);
        for (final k in ['plane_deg', 'plane_way_deg', 'lean_off_deg', 'rise_m']) {
          expect(o[k], says[k] == null ? isNull : closeTo(says[k] as num, 0.02), reason: '$name $k');
        }
      }
      if (o.containsKey('head_at')) expect(o['place_from'], says['place_from'], reason: name);
      final going = o['after'] as Map?, goes = says['after'] as Map?;
      expect(going == null, goes == null, reason: '$name after the hit');
      if (going != null) {
        on++;
        near(nums(going['t_ms']), nums(goes!['t_ms']), 0.011, '$name after');
        final turn = table(going['q']), at = table(going['head_at']), there = table(goes['head_at']);
        for (final (i, w) in table(goes['q']).indexed) {
          onWorst = math.max(onWorst, apart(turn[i], w));
          for (var k = 0; k < 3; k++) {
            onOff = math.max(onOff, (at[i][k] - there[i][k]).abs());
          }
        }
      }
      final ev = o['events'] as Map;
      for (final MapEntry(:key, :value) in (says['events'] as Map).entries) {
        if (key == 'top_valley') continue; // the replay has no use for it
        expect(ev[key], value == null ? isNull : closeTo(value as num, 0.02), reason: '$name $key');
      }
      n++;
    }
    // ignore: avoid_print
    print(
      '$n swings: at most ${worst.toStringAsFixed(3)}° and ${(off * 1000).toStringAsFixed(1)} mm apart; $on carried on after the hit, ${onWorst.toStringAsFixed(3)}° and ${(onOff * 1000).toStringAsFixed(1)} mm',
    );
    expect(worst, lessThan(0.05));
    expect(off, lessThan(0.003));
    expect(onWorst, lessThan(0.1));
    expect(onOff, lessThan(0.01));
  });
}
