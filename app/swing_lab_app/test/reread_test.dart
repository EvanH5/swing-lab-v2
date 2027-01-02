// Swings from the club's older software, read again (lib/logic/reread.dart) as web/swinglab/reread.py does it. With
// PATH_REAL=<file> also for recorded swings against Swing Lab's own answers: [{values, rows, again, end}].
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:swing_lab_app/data/paths.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/logic/days.dart';
import 'package:swing_lab_app/logic/lab_tests.dart';
import 'package:swing_lab_app/logic/reread.dart';
import 'package:swing_lab_app/logic/swing_path.dart';
import 'package:swing_lab_app/protocol/record.dart';

List<List<double>> table(Object? r) => [
  for (final x in r as List) [for (final v in x as List) (v as num).toDouble()],
];

void main() {
  final cases = jsonDecode(File('../../web/test/swingpath_cases.json').readAsStringSync()) as List;

  /// A case as a swing from the club's older software.
  (Map<String, String>, List<List<double>>, Map<String, dynamic>) swing(int i, Map<String, String> more) {
    final c = cases[i]['in'] as Map<String, dynamic>;
    return (
      {
        'fw': 'swing_lab_v2 0.9.5',
        'v2_aligned': 'cal',
        for (final (k, name) in [('shaft', 'v2_align_shaft'), ('face', 'v2_align_face'), ('bias', 'gyro_bias_dps')])
          for (final (n, a) in ['x', 'y', 'z'].indexed) '${name}_$a': '${(c[k] as List)[n]}',
        'v2_takeaway_ms': '${c['takeaway_ms']}',
        'v2_top_ms': '${c['top_ms']}',
        'v2_backswing_1ms': '900',
        'v2_downswing_1ms': '300',
        'v2_face_deg': '20',
        ...more,
      },
      table(c['rows']),
      cases[i]['out'] as Map<String, dynamic>,
    );
  }

  test('a swing marked 12 ms late shows its numbers at the ball', () {
    final (v, rows, out) = swing(0, {'v2_ball': 'no', 'v2_impact_ms': '2000.0'});
    final f = follow(v, rows), r = f.reread!;
    expect(r['reread_ms'], '12.0');
    expect(r['v2_impact_ms'], '1988.00');
    expect(r['v2_ball'], 'no');
    expect(double.parse(r['v2_face_deg']!), closeTo(out['club']['face_deg'] as num, 0.02));
    expect(double.parse(r['v2_speed_c_mps']!) * 2.2369363, closeTo(out['speed_mph'] as num, 0.02));
    expect((r['v2_downswing_1ms'], r['v2_ratio_1ms']), ('288.0', '3.125'));
    expect(f.endMs, isNull);
    expect(v['v2_face_deg'], '20');
  });

  test('a hit the club missed: its fastest turn and tempo leave the shaking out', () {
    final (v, rows, out) = swing(2, {
      'v2_ball': 'no', 'v2_impact_ms': '2090', 'v2_impact_shock_g': '0', 'v2_peak_dps': '9999', //
      'v2_profile_t0_ms': '100', 'tempo_top_ms': '1600', 'backswing_ms': '900', 'tempo_ratio': '2',
    });
    final f = follow(v, rows), r = f.reread!;
    expect(r['v2_ball'], 'yes');
    expect(r['v2_impact_shock_g'], '');
    expect(r['v2_peak_dps'], '${out['peak_dps']}');
    expect((r['tempo_peak_ms'], r['downswing_ms'], r['tempo_ratio']), ('1888', '288', '3.13'));
    expect(f.endMs, 1988);
    expect(endOf({...v, 'v2_aligned': ''}, pathOf({}, rows), rows), 1988, reason: 'known without a calibration too');
  });

  test('a hit whose top the club did not find gets its numbers', () {
    final (v, rows, out) = swing(2, {});
    for (final k in ['v2_takeaway_ms', 'v2_top_ms', 'v2_backswing_1ms', 'v2_downswing_1ms', 'v2_face_deg']) {
      v[k] = '';
    }
    v.addAll({'v2_status': 'top of swing not found', 'v2_profile_t0_ms': '100'});
    // a real top is slow: this made-up one turns round at full speed
    for (final r in rows) {
      final k = ((r[0] - 1700).abs() / 60).clamp(0.0, 1.0);
      for (final (i, a) in ['x', 'y', 'z'].indexed) {
        final bias = double.parse(v['gyro_bias_dps_$a']!);
        r[1 + i] = bias + (r[1 + i] - bias) * k;
      }
    }
    final f = follow(v, rows), r = f.reread!;
    expect(r['v2_ball'], 'yes');
    expect(double.parse(r['v2_impact_ms']!), closeTo(out['contact_ms'] as num, 1));
    expect(double.parse(r['v2_top_ms']!), closeTo(1700, 25));
    expect(double.parse(r['v2_takeaway_ms']!), closeTo(800, 60));
    expect(double.parse(r['tempo_peak_ms']!), closeTo(1888, 1.6));
    expect(follow({...v, 'fw': 'swing_lab_v2 0.9.6'}, rows).reread, isNull);
    expect(follow({...v, 'v2_status': 'no backswing found'}, rows).reread, isNull);
  });

  test("the club's own numbers stand", () {
    for (final change in [
      {'fw': 'swing_lab_v2 0.9.6'},
      {'v2_impact_ms': '1988.5'},
      {'v2_aligned': 'cad'},
      {'v2_top_ms': '-1'},
    ]) {
      final (v, rows, _) = swing(0, {'v2_ball': 'no', 'v2_impact_ms': '2000.0', ...change});
      expect(follow(v, rows).reread, isNull, reason: '$change');
    }
  });

  test('a real hit of 2026-12-30 the club missed: corrected on the screens, stored as the club sent it', () async {
    final dir = Directory.systemTemp.createTempSync('reread');
    addTearDown(() => dir.deleteSync(recursive: true));
    final store = SwingStore(dir), paths = Paths(store);
    final e = await store.add(
      SwingRecord.parse(File('test/fixtures/printed_head_plastic_missed.rec').readAsBytesSync()),
      club: '7 Iron',
    );
    expect(e.ball, false);
    final own = {...e.said}, seen = <bool?>[];
    store.addListener(() => seen.add(e.ball));
    await paths.rereadAll();
    expect(e.ball, true);
    expect(seen, [true]);
    expect(e.num('v2_impact_ms'), closeTo(e.asSent.num('v2_impact_ms')! - 82.3, 0.1));
    final end = (await paths.of(e)).endMs!, t0 = end - 100;
    final curve = profileOf('t_ms,rate_dps\n50,1700\n100,1800\n101,4000\nSWING_END', {
      'v2_profile_t0_ms': '$t0',
    }, endMs: end);
    expect(curve.$1, [(50.0, 1700.0), (100.0, 1800.0)], reason: 'the shaking after the hit is left out');
    // the face counts from where it pointed at address, as the replay draws it: the club said closed, and it was open
    final start = double.parse(e.said['v2_address_face_deg']!), face = double.parse(e.reread!['v2_face_deg']!);
    expect(e.faceDeg, closeTo(face - start, 0.006));
    final path = double.parse(e.reread!['v2_path_deg_experimental']!);
    expect(double.parse(e.values['v2_path_deg_experimental']!), closeTo(path + start - pathLean, 0.006));
    expect((faceWord(face), faceWord(e.faceDeg!)), ('closed', 'open'));
    final way = (await paths.of(e)).path;
    expect(
      faceToPath(e.faceDeg, way),
      closeTo(way.club!.face + way.club!.path - pathLean, 1),
      reason: 'whichever line both are from',
    );
    expect(
      impactOnCurve(e.said)! - impactOnCurve(e.values)!,
      closeTo(82.3, 0.1),
      reason: 'the line at impact moves too',
    );
    // the Lab checks the club: a hit it missed counts as missed
    final score = scoreOf(labTest('tee')!, [
      (swing: e, read: (mph: null, loft: null, lie: null, toe: null, high: null), strike: null),
    ]);
    expect(score.singleWhere((x) => x.name == 'Noticed the hit').value, '0');
    // the club sends it again after the app lost its club: a new entry, read again as well
    e.club = '';
    final twin = await store.add(await store.record(e), club: '7 Iron');
    await paths.rereadAll();
    expect((identical(twin, e), twin.ball), (false, true));
    await store.edit(twin, note: 'x');
    expect(twin.said, own);
    final again = SwingStore(dir);
    await again.load();
    expect(again.swings.single.said, own);
  });

  final real = Platform.environment['PATH_REAL'];
  test("recorded swings: Swing Lab's answers", skip: real == null, () {
    final swings = jsonDecode(File(real!).readAsStringSync()) as List;
    var changed = 0;
    for (final c in swings) {
      final v = {for (final MapEntry(:key, :value) in (c['values'] as Map).entries) '$key': '$value'};
      final f = follow(v, table(c['rows'])), got = f.reread ?? v, want = c['again'] as Map;
      if (f.reread != null) changed++;
      expect(f.endMs, c['end'] == null ? isNull : closeTo(c['end'] as num, 0.01), reason: '${c['name']} end');
      for (final k in {...got.keys, ...want.keys}) {
        final a = got[k] ?? '', b = '${want[k] ?? ''}', x = double.tryParse(a), y = double.tryParse(b);
        if (x == null || y == null) {
          expect(a, b, reason: '${c['name']} $k');
        } else {
          final near = k.endsWith('_dps') || k.endsWith('_ms')
              ? 1.01
              : k.contains('experimental')
              ? 0.101
              : 0.0101;
          expect(x, closeTo(y, near), reason: '${c['name']} $k');
        }
      }
    }
    expect(
      changed,
      swings.where((c) => (c['again'] as Map).keys.any(const {'reread_ms', 'reread_from'}.contains)).length,
    );
    expect(changed, greaterThan(0));
  });
}
