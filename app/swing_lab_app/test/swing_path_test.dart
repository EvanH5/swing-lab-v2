// The clubhead's path on the phone (lib/logic/swing_path.dart) against the website's (web/swinglab/swingpath.py): the same
// answers for web/test/swingpath_cases.json. With PATH_REAL=<file> also for recorded swings: [{name, values, rows, says}].
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:swing_lab_app/data/paths.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/logic/swing_path.dart';
import 'package:swing_lab_app/ui/path_view.dart';
import 'package:swing_lab_app/ui/tokens.dart';

List<double> nums(Object? r) => [for (final v in r as List) (v as num).toDouble()];
List<List<double>> table(Object? r) => [for (final x in r as List) nums(x)];

void same(SwingPath p, Map<String, dynamic> says, String name) {
  expect(p.why == null, says['available'], reason: '$name: ${p.why} / ${says['why']}');
  if (p.why != null) return expect(p.why, says['why'], reason: name);
  final pm = says['plus_minus'] as Map<String, dynamic>;
  expect(p.hit, says['hit'], reason: name);
  for (final (key, got, want) in [
    ('contact_ms', p.contactMs, says['contact_ms']),
    ('path_deg', p.pathDeg, says['path_deg']),
    ('descent_deg', p.descentDeg, says['descent_deg']),
    ('plane_deg', p.planeDeg, says['plane_deg']),
    ('plane_way_deg', p.planeWayDeg, says['plane_way_deg']),
    ('low_point_in', p.lowPointIn, says['low_point_in']),
    ('speed_mph', p.speedMph, says['speed_mph']),
    ('top_speed_mph', p.topSpeedMph, says['top_speed_mph']),
    ('end_ms', p.endMs, says['end_ms']),
    ('rise_m x 100', p.riseM * 100, (says['rise_m'] as num) * 100),
    for (var k = 0; k < 3; k++) ('place $k x 100', p.place[k] * 100, ((says['place'] as List)[k] as num) * 100),
    ('place from', p.placeFrom == says['place_from'] ? 0 : 1, 0),
    ('face', p.club!.face, says['club']['face_deg']),
    ('lean', p.club!.lean, says['club']['lean_deg']),
    ('loft', p.club!.loft, says['club']['loft_deg']),
    ('lie', p.club!.lie, says['club']['lie_deg']),
    ('± path', p.pathPm, pm['path_deg']),
    ('± descent', p.descentPm, pm['descent_deg']),
    ('± plane', p.planePm, pm['plane_deg']),
    ('± low point', p.lowPm, pm['low_point_in']),
  ]) {
    expect(got, want == null ? isNull : closeTo(want as num, 0.02), reason: '$name $key');
  }
  for (final (key, got, want, near) in [
    ('peak', p.peakDps, says['peak_dps'], 0.6),
    ('face rate', p.club!.faceRate, says['club']['face_rate_dps'], 0.6),
    ('club path', p.club!.path, says['club']['path_deg'], 0.06),
    ('attack', p.club!.attack, says['club']['attack_deg'], 0.06),
  ]) {
    expect(got, closeTo(want as num, near), reason: '$name $key');
  }
  final points = table(says['points']);
  expect(p.points.length, points.length, reason: name);
  for (final (i, x) in points.indexed) {
    final o = p.points[i];
    for (final (k, v) in [o.x, o.y, o.z].indexed) {
      expect(v, closeTo(x[k + 1], 0.002), reason: '$name point $i');
    }
  }
}

void main() {
  final cases = jsonDecode(File('../../web/test/swingpath_cases.json').readAsStringSync()) as List;
  SwingPath of(Map<String, dynamic> c, {double? takeaway, List<List<double>>? rows}) => swingPath(
    rows ?? table(c['rows']),
    (shaft: nums(c['shaft']), face: nums(c['face'])),
    nums(c['bias']),
    takeaway ?? (c['takeaway_ms'] as num?)?.toDouble(),
    (c['top_ms'] as num?)?.toDouble(),
    boardHitMs: (c['board_hit_ms'] as num?)?.toDouble(),
    addressMs: (c['address_ms'] as num?)?.toDouble(),
    teeIn: (c['tee_in'] as num?)?.toDouble(),
  );

  for (final c in cases) {
    test('the same answer as Python: ${c['name']}', () => same(of(c['in']), c['out'], c['name']));
  }

  test('no path: it says why', () {
    final c = cases.first['in'] as Map<String, dynamic>, rows = table(c['rows']);
    expect(of(c, takeaway: 100).why, contains('too briefly'));
    expect(of(c, takeaway: 1800).why, contains("wasn't found"));
    expect(of(c, rows: [...rows.take(500), ...rows.skip(510)]).why, contains('missing'));
    expect(of(c, rows: rows.sublist(0, 700)).why, contains('stops before'));
    expect(pathOf({'v2_aligned': 'cad'}, rows).why, contains('calibration'));
  });

  test("a path from the video turns the target line, and face to path stays the club's", () {
    final p = of(cases.first['in'] as Map<String, dynamic>), v = p.withVideo(p.pathDeg - 3, 0.9);
    expect((v.pathDeg, v.pathPm, v.clubPathDeg, v.clubPathPm), (p.pathDeg - 3, 0.9, p.pathDeg, p.pathPm));
    expect(v.pathDeg + v.leanOffDeg, closeTo(p.pathDeg + p.leanOffDeg, 1e-9)); // the drawn club goes the same way
    expect(v.planeWayDeg! + v.leanOffDeg, closeTo(p.planeWayDeg! + p.leanOffDeg, 1e-9));
    expect(faceToPath(2, v), faceToPath(2, p));
    expect(identical(p.withVideo(null, null), p), isTrue);
    // without a hit the club passes where the video saw it, and sets off where it did; at a hit it stays at the ball
    final seen = p.withVideo(1, 1, [0.03, -0.12, 0.14]), at = seen.points.firstWhere((s) => s.t == seen.contactMs);
    expect((p.hit, seen.placeFrom), (false, 'video'));
    for (final (got, want) in [(at.x, 0.03), (at.y, -0.12), (at.z, 0.14)]) {
      expect(got, closeTo(want, 1e-9));
    }
    expect(seen.points.first, p.points.first);
    final hit = of(cases.firstWhere((c) => c['out']['hit'] == true)['in'] as Map<String, dynamic>);
    expect(hit.withVideo(1, 1, [1, 1, 1]).points, hit.points);
    expect(const SwingPath.no('x').withVideo(1, 1).why, 'x');
  });

  testWidgets("the path from the video stands beside the club's own, and says when it can't be had", (tester) async {
    final p = of(cases.first['in'] as Map<String, dynamic>);
    Future<void> show(SwingPath p, VideoPath v) => tester.pumpWidget(
      MaterialApp(
        theme: swingTheme(Brightness.light),
        home: Scaffold(
          body: ListView(children: [PathFacts(p, video: v)]),
        ),
      ),
    );
    await show(p.withVideo(-4, 1.1), (state: 'yes', deg: -4, pm: 1.1, why: null, place: null));
    expect(find.text('swing path, out to in, from the video'), findsOneWidget);
    expect(find.textContaining('path from the club alone'), findsOneWidget);
    expect(find.textContaining('±2° for the path (±4° from the club alone)'), findsOneWidget);
    await show(p, (state: 'no', deg: null, pm: null, why: 'no turf mat in the picture', place: null));
    expect(find.textContaining("couldn't use the video: no turf mat in the picture."), findsOneWidget);
    await show(p, (state: 'reading', deg: null, pm: null, why: null, place: null));
    expect(find.textContaining('is reading the video'), findsOneWidget);
  });

  testWidgets('the page says it is an estimate and what it is measured from', (tester) async {
    final p = of(cases.first['in'] as Map<String, dynamic>);
    for (final look in [swingTheme(Brightness.light), swingTheme(Brightness.dark)]) {
      await tester.pumpWidget(
        MaterialApp(
          theme: look,
          home: Scaffold(body: ListView(children: [PathFacts(p)])),
        ),
      );
      expect(find.textContaining('in to out'), findsOneWidget);
      expect(
        find.textContaining('Estimates: ±4° for the path, ±6° for face to path, ±3° for the swing plane'),
        findsOneWidget,
      );
      expect(find.text('swing plane'), findsOneWidget);
      expect(find.textContaining('where the face pointed at address'), findsOneWidget);
      expect(tester.takeException(), isNull);
    }
    await tester.pumpWidget(
      MaterialApp(
        theme: swingTheme(Brightness.light),
        home: const Scaffold(body: PathFacts(SwingPath.no('Nothing.'))),
      ),
    );
    expect(find.text('Nothing.'), findsOneWidget);
  });

  final real = Platform.environment['PATH_REAL'];
  test("recorded swings: Swing Lab's answers", skip: real == null, () {
    final swings = jsonDecode(File(real!).readAsStringSync()) as List;
    for (final c in swings) {
      final v = {for (final MapEntry(:key, :value) in (c['values'] as Map).entries) '$key': '$value'};
      same(follow(v, table(c['rows'])).path, c['says'], c['name']);
    }
    expect(swings, isNotEmpty);
  });
}
