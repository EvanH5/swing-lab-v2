// How a swing goes on after a hit (lib/logic/after.dart) against the website's (web/swinglab/after.py): made-up swings of
// fixtures/after_cases.json (tool/replay_cases.py). Recorded hits are compared in orientation_test.dart.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:swing_lab_app/logic/after.dart';
import 'package:swing_lab_app/logic/orientation.dart';
import 'package:swing_lab_app/logic/swing_path.dart';

List<double> nums(Object? r) => [for (final v in r as List) (v as num).toDouble()];
List<List<double>> table(Object? r) => [for (final x in r as List) nums(x)];

void main() {
  test("the app's model is the website's", () {
    expect(
      File('assets/after_model.json').readAsStringSync(),
      File('../../web/swinglab/after_model.json').readAsStringSync(),
    );
    expect(AfterModel.fromJson(jsonDecode(File('assets/after_model.json').readAsStringSync()))?.head, 'v2.2');
    expect(AfterModel.fromJson({'head': 'v2.2'}), isNull);
  });

  final swings = {
    for (final c in jsonDecode(File('../../web/test/swingpath_cases.json').readAsStringSync()) as List)
      c['name']: c['in'],
  };
  final cases = jsonDecode(File('test/fixtures/after_cases.json').readAsStringSync()) as List;
  for (final c in cases) {
    test('carried on as Python does: ${c['name']}', () {
      final i = swings[c['name']], says = c['says'] as Map?, rows = table(i['rows']), bias = nums(i['bias']);
      final mount = (shaft: nums(i['shaft']), face: nums(i['face']));
      double? ms(String k) => (i[k] as num?)?.toDouble();
      final path = swingPath(rows, mount, bias, ms('takeaway_ms'), ms('top_ms'), addressMs: ms('address_ms'));
      final o = replayTrack(
        rows,
        {
          'address_start': ms('address_ms'),
          'takeaway': ms('takeaway_ms'),
          'top': ms('top_ms'),
          'impact': path.contactMs,
        },
        bias,
        lieDeg: 62.5,
        mount: mount,
        calibrated: true,
        path: path,
        endMs: path.contactMs,
      )!;
      final shaken = c['shaken'] as Map, by = (shaken['by'] as num).toDouble();
      final hit = [
        for (final (n, r) in rows.indexed)
          if (r[0] > path.contactMs && r[0] < (shaken['until'] as num))
            [r[0], for (var k = 1; k < 4; k++) r[k] + (n.isEven ? by : -by), ...r.skip(4)]
          else
            r,
      ];
      final model = AfterModel.fromJson(c['model']);
      final a = goesOn(o, path, hit, bias, 'made up', model);
      if (a == null || says == null) return expect(a, says); // a left-hander: learnt from a right-handed player
      final t = nums(a['t_ms']), q = table(a['q']), at = table(a['head_at']);
      expect(t, nums(says['t_ms']));
      for (final (n, w) in table(says['q']).indexed) {
        for (var k = 0; k < 4; k++) {
          expect(q[n][k], closeTo(w[k], 2e-4), reason: 'q $n $k');
        }
      }
      for (final (n, w) in table(says['head_at']).indexed) {
        for (var k = 0; k < 3; k++) {
          expect(at[n][k], closeTo(w[k], 0.002), reason: 'head_at $n $k');
        }
      }
      // from another path line (the video's) the drawn club goes the same way
      expect(goesOn(o, path.withVideo(path.pathDeg - 4, 1), hit, bias, 'made up', model)!['head_at'], a['head_at']);
      // nothing to go on with
      expect(goesOn(o, path, hit, bias, 'v2.2', model), isNull);
      expect(goesOn(o, path, hit, bias, 'made up', null), isNull);
      expect(goesOn(o, path, hit, bias, 'made up', model, calmMs: 300), isNull);
      expect(
        goesOn(
          o,
          path,
          [
            for (final r in hit)
              if (r[0] < path.contactMs + 40) r,
          ],
          bias,
          'made up',
          model,
        ),
        isNull,
      );
      expect(
        goesOn(
          o,
          path,
          [
            for (final (n, r) in hit.indexed)
              if (n % 3 == 0) r,
          ],
          bias,
          'made up',
          model,
        ),
        isNull,
      );
    });
  }
}
