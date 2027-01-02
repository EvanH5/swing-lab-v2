// The spot of a real hit on the phone (lib/logic/shock.dart) against the website's (web/swinglab/shock.py): the same answers
// for the same recordings (tool/strike_cases.py writes them), the same model, and which swings are read this way.
// With SHOCK_REAL=<file> it is also held against Swing Lab's answers for recorded swings:
// [{name, values, rows (read_raw_v2), says (api_strike)}].
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:swing_lab_app/logic/shock.dart';
import 'package:swing_lab_app/logic/strike.dart';

List<List<double>> rowsOf(Object? r) => [
  for (final x in r as List) [for (final v in x as List) (v as num).toDouble()],
];

void main() {
  final json = File('assets/shock_model.json').readAsStringSync();
  final model = ShockModel.parse(json), twist = StrikeModel.parse(File('assets/strike_model.json').readAsStringSync());
  final all = jsonDecode(File('test/fixtures/shock_cases.json').readAsStringSync()) as Map<String, dynamic>;
  List<double> dir(String k) => [for (final v in all[k] as List) (v as num).toDouble()];
  final Mount mount = (shaft: dir('shaft'), face: dir('face'));
  final cal = {
    'v2_head': 'v2.2',
    'v2_aligned': 'cal',
    for (final (i, a) in ['x', 'y', 'z'].indexed) ...{
      'v2_align_shaft_$a': '${mount.shaft[i]}',
      'v2_align_face_$a': '${mount.face[i]}',
    },
  };
  final byName = {for (final c in all['cases'] as List) (c as Map)['name']: rowsOf(c['rows'])};

  test("the app's copy of the model is the website's", () {
    expect(json, File('../../web/swinglab/shock_model.json').readAsStringSync(), reason: 'copy it to assets/ again');
  });

  for (final c in all['cases'] as List) {
    test('the same answer as Python: ${c['name']}', () {
      final rows = rowsOf(c['rows']), says = c['says'] as Map<String, dynamic>;
      final at = firstShock(rows, (c['board_ms'] as num?)?.toDouble());
      expect(at, c['at']);
      final r = place(rows, mount, model, at: at);
      expect(r.why, says['why']);
      if (r.why != null) return;
      for (final (name, got) in [
        ('toe', r.toe),
        ('high', r.high),
        ('toe_pm', r.toePm),
        ('high_pm', r.highPm),
        ('ns', r.ns),
        ('contact_ms', r.contactMs),
        ('misfit', r.misfit),
      ]) {
        expect(got, closeTo((says[name] as num).toDouble(), 1e-6), reason: name);
      }
      expect(r.sure, says['sure']);
    });
  }

  test('just past the edge is shown at the edge; far past it, or unlike a hit, is not', () {
    (double, double) edge(double toe, double high, [bool sure = true]) {
      final r = toEdge(Shock(toe, high, 9, 7, .2, 1, 1, sure));
      return (r.toe, r.high);
    }

    expect([edge(3, -28), edge(44, 0), edge(3, -10)], [(3, -24), (38, 0), (3, -10)]);
    expect([edge(3, -40), edge(40, 0, false)], [(3, -40), (40, 0)]);
  });

  group('which swings', () {
    final hit = byName['12 toe, 8 high']!, still = byName['no hit']!;
    test('a calibrated club: also a hit it missed or gave no report on', () {
      for (final (ball, missed) in [('yes', false), ('no', true), ('', true)]) {
        final v = {...cal, 'v2_ball': ball, 'v2_impact_ms': '120.7'};
        expect(noStrike(v, twist, model), isNull);
        final s = strikeOf(v, hit, twist, model);
        expect((s.hit, s.placed, s.jolt, s.missed, s.what, s.opened), (true, true, true, missed, null, null));
        expect(s.pmToe, greaterThan(4));
      }
    });
    test('one that hit nothing stays one', () {
      final s = strikeOf({...cal, 'v2_ball': 'no'}, still, twist, model);
      expect((s.hit, s.placed, s.jolt), (false, false, false));
    });
    test('without the calibration, or with another head, as before', () {
      for (final v in [
        {...cal, 'v2_aligned': 'cad'},
        {...cal, 'v2_head': 'v3'},
        {...cal, 'v2_align_face_x': '0.9'},
        {...cal}..remove('v2_align_shaft_y'),
      ]) {
        expect(noStrike({...v, 'v2_ball': 'no'}, twist, model)!.hit, isFalse);
      }
    });
    test("a hit that can't be read still counts as one", () {
      final s = strikeOf({...cal, 'v2_ball': 'yes'}, byName['stops at the hit']!, twist, model);
      expect((s.hit, s.placed, s.jolt), (true, false, true));
    });
    test('a day of them: estimates, not balls or tees', () {
      const a = Strike(hit: true, toe: 4, high: 0, jolt: true),
          b = Strike(hit: true, toe: 8, high: 0, jolt: true, sure: false);
      final p = StrikePattern.of([a, b])!;
      expect((p.jolts, p.shaky, p.balls, p.tees, p.either, p.opened), (2, 1, 0, 0, 0, null));
    });
  });

  final real = Platform.environment['SHOCK_REAL'];
  test("recorded swings: Swing Lab's answers", skip: real == null, () {
    final swings = jsonDecode(File(real!).readAsStringSync()) as List;
    for (final c in swings) {
      final v = {for (final MapEntry(:key, :value) in (c['values'] as Map).entries) '$key': '$value'};
      final s = strikeOf(v, rowsOf(c['rows']), twist, model), says = c['says'] as Map;
      expect(s.hit, says['hit'] == 'yes', reason: '${c['name']}');
      expect(s.placed, says['available'], reason: '${c['name']}');
      expect(s.missed, says['missed'], reason: '${c['name']}');
      if (!s.placed) continue;
      expect(s.toe, closeTo(says['toe'] as num, 0.051), reason: '${c['name']}');
      expect(s.high, closeTo(says['high'] as num, 0.051), reason: '${c['name']}');
      expect(s.pmToe, closeTo((says['pm'] as Map)['toe'] as num, 0.051), reason: '${c['name']}');
      expect(s.sure, says['sure'], reason: '${c['name']}');
    }
    expect(swings, isNotEmpty);
  });
}
