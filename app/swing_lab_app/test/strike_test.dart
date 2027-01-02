// The strike spot on the phone (lib/logic/strike.dart) against the website's (web/swinglab/strike.py): the same answers for
// the same recordings (tool/strike_cases.py writes them), the same model, and the words and sums the pages show.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:swing_lab_app/logic/shock.dart';
import 'package:swing_lab_app/logic/strike.dart';

const _hit = {'v2_ball': 'yes', 'v2_impact_ms': '100.0', 'v2_head': 'v2.2'};

void main() {
  final json = File('assets/strike_model.json').readAsStringSync();
  final model = StrikeModel.parse(json);
  final shock = ShockModel.parse(File('assets/shock_model.json').readAsStringSync());

  test('the app\'s copy of the model is the website\'s', () {
    expect(json, File('../../web/swinglab/strike_model.json').readAsStringSync(), reason: 'copy it to assets/ again');
  });

  for (final c in jsonDecode(File('test/fixtures/strike_cases.json').readAsStringSync()) as List) {
    test('the same answer as Python: ${c['name']}', () {
      final rows = [
        for (final r in c['rows'] as List) [for (final v in r as List) (v as num).toDouble()],
      ];
      final says = c['says'] as Map<String, dynamic>, r = locate(rows, (c['impact_ms'] as num).toDouble(), model);
      expect(r.why, says['why']);
      if (r.why != null) return;
      for (final (name, got) in [
        ('toe', r.toe),
        ('high', r.high),
        ('ns', r.ns),
        ('contact_ms', r.contactMs),
        ('opened', r.opened),
        ('opened_middle', r.openedMiddle),
        ('fit', r.fit),
      ]) {
        expect(got, closeTo((says[name] as num).toDouble(), 1e-6), reason: name);
      }
      expect(r.onFace, says['on_face']);
    });
  }

  test('no spot is looked for without a clear hit on the printed head', () {
    expect(noStrike(_hit, model, shock), isNull);
    expect(noStrike({..._hit, 'v2_ball': 'no'}, model, shock)!.hit, isFalse);
    expect(noStrike({..._hit, 'v2_ball': 'unknown'}, model, shock)!.hit, isNull);
    expect(noStrike({..._hit, 'v2_motion': 'withheld'}, model, shock)!.placed, isFalse);
    expect(noStrike({..._hit, 'v2_head': ''}, model, shock)!.why, contains('printed v2.2 head'));
    expect(noStrike({..._hit, 'v2_impact_ms': '-1'}, model, shock)!.placed, isFalse);
  });

  test('the spot in words, and a day\'s hits together', () {
    expect(spotWords(6.2, -3.8), '6 mm toward the toe, 4 mm low');
    expect(spotWords(-1, 0.3), '1 mm toward the heel');
    expect(spotWords(0.2, -0.4), 'right in the middle');
    expect(openWords(1.62), '1.6° open');
    expect(openWords(-0.02), '0.0°');
    const ball = Strike(hit: true, toe: 6, high: 0, opened: 2, openedMiddle: 1.5, what: 'foam');
    const far = Strike(hit: true, toe: 18, high: 0, opened: 3.5, openedMiddle: 1.5, what: 'foam');
    const tee = Strike(hit: true, toe: 0, high: -12, opened: 0.2, openedMiddle: 0.4, what: 'tee');
    const lost = Strike(hit: true, why: 'x'), air = Strike(hit: false);
    expect(StrikePattern.of([lost, air]), isNull);
    final p = StrikePattern.of([ball, far, tee, lost, air])!;
    expect((p.hits, p.lost, p.solid, p.balls, p.tees, p.either), (3, 1, 1, 2, 1, 0));
    expect((p.toe, p.high), (8, -4));
    expect(p.opened, isNull); // two balls are not a pattern yet
    expect(StrikePattern.of([ball, far, ball, tee])!.opened, closeTo(2.5, 1e-9));
  });
}
