// The app's protocol code against the board's real protocol (board_sim) and the Mac's Python
// (logger/swing_record.py, logger/session_logger.py). Needs `make -C firmware/swing_lab_v2/test test`
// first (builds board_sim and the simulated swing records); skipped otherwise.
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:swing_lab_app/protocol/board.dart';
import 'package:swing_lab_app/protocol/record.dart';

import 'sim_transport.dart';

/// The board stores a swing under its own id and header: compare what the swing holds.
void sameSwing(SwingRecord got, String name, int id) {
  final want = SwingRecord.parse(simRecord(name).readAsBytesSync());
  expect(got.swingId, id);
  expect(got.summary, want.summary);
  expect(got.rows.length, want.rows.length);
  expect(got.rows.last, want.rows.last);
}

const names = ['v2_ball_closed', 'v2_air_fast', 'v2_ball_tilted'];
final skip = simAvailable ? false : 'run `make -C firmware/swing_lab_v2/test test` first';

Future<Map<String, dynamic>> pythonParse(File rec) async {
  const py = '''
import json, sys
sys.path.insert(0, sys.argv[1] + "/logger")
import swing_record as sr, session_logger as sl
r = sr.parse_record(open(sys.argv[2], "rb").read())
vals = {}
for line in r["summary"].splitlines():
    if line.startswith("#"):
        sl.parse_summary_line(line, vals)
print(json.dumps({"swing_id": r["swing_id"], "unix_time": r["unix_time"], "uptime_ms": r["uptime_ms"],
                  "rows": len(r["rows"]), "first": list(r["rows"][0]), "last": list(r["rows"][-1]),
                  "summary": r["summary"], "ball": r["ball"], "raw_csv": sr.raw_csv(r), "values": vals}))
''';
  final p = await Process.run('python3', ['-c', py, repo.path, rec.path],
      environment: {'GPP_PROJECT': Directory.systemTemp.path});
  if (p.exitCode != 0) throw StateError(p.stderr as String);
  return jsonDecode(p.stdout as String) as Map<String, dynamic>;
}

void main() {
  group('record (same as logger/swing_record.py)', () {
    for (final n in names) {
      test(n, () async {
        final f = simRecord(n);
        final rec = SwingRecord.parse(f.readAsBytesSync());
        final py = await pythonParse(f);
        expect(rec.swingId, py['swing_id']);
        expect(rec.unixTime, py['unix_time']);
        expect(rec.uptimeMs, py['uptime_ms']);
        expect(rec.rows.length, py['rows']);
        expect(rec.rows.first, py['first']);
        expect(rec.rows.last, py['last']);
        expect(rec.summary, py['summary']);
        expect(rec.ball, py['ball']);
        expect(rec.rawCsv(), py['raw_csv']);
        expect(rec.values, Map<String, String>.from(py['values'] as Map));
      }, skip: skip);
    }
    test('format 2 (a sensor restart at impact): times past a 65.5 ms step, flag, same as Python', () async {
      final f = simRecord('fault_gap');
      final rec = SwingRecord.parse(f.readAsBytesSync());
      final py = await pythonParse(f);
      final want = File('${simBuild.path}/fault_gap_times.txt').readAsLinesSync().where((l) => l.isNotEmpty).map(int.parse).toList();
      expect(rec.format, 2);
      expect(rec.gapAtEvent, isTrue);
      expect(rec.rows.map((r) => r[0]).toList(), want);
      expect(rec.rows.length, py['rows']);
      expect(rec.rows.last, py['last']);
      expect(rec.rawCsv(), py['raw_csv']);
      expect(rec.values['v2_ball'], 'unknown');
    }, skip: simAvailable && simRecord('fault_gap').existsSync() ? false : 'run `make -C firmware/swing_lab_v2/test test` first');
    test('Status: 32 bytes (lost count, battery reading fault) and an older 28-byte one', () {
      final b = ByteData(32)
        ..setUint8(0, 1)
        ..setUint8(2, 255)
        ..setUint8(3, 64)
        ..setInt16(18, 0x7FFF, Endian.little)
        ..setUint32(28, 3, Endian.little);
      final s32 = BoardStatus.parse(b.buffer.asUint8List());
      final s28 = BoardStatus.parse(b.buffer.asUint8List(0, 28));
      expect(s32.lost, 3);
      expect(s32.batteryFault, isTrue);
      expect(s32.batteryPct, isNull);
      expect(s28.lost, isNull);
    });
    test('a flipped byte fails the CRC', () {
      final b = Uint8List.fromList(simRecord(names[0]).readAsBytesSync());
      b[200] ^= 0x40;
      expect(() => SwingRecord.parse(b), throwsA(isA<RecordException>()));
    }, skip: skip);
  });

  test('reassembler: out of order, twice, and a stale chunk of another size (ignored)', () {
    final rec = simRecord(names[1]).readAsBytesSync();
    const pay = 87;
    final cnt = (rec.length + pay - 1) ~/ pay;
    Uint8List chunk(int seq, int total, int p) {
      final end = (seq + 1) * p > rec.length ? rec.length : (seq + 1) * p;
      final h = ByteData(chunkHeader)
        ..setUint8(0, 1)
        ..setUint8(1, 1)
        ..setUint32(2, 9, Endian.little)
        ..setUint16(6, seq, Endian.little)
        ..setUint16(8, total, Endian.little);
      return Uint8List.fromList([...h.buffer.asUint8List(), ...rec.sublist(seq * p, end)]);
    }
    final r = Reassembler();
    final order = [for (var i = cnt - 1; i >= 0; i--) i, for (var i = 0; i < cnt; i += 7) i];
    r.feed(chunk(order.first, cnt, pay));
    r.feed(chunk(3, (rec.length + 233) ~/ 234, 234)); // left from a transfer at another MTU
    for (final i in order.skip(1)) {
      r.feed(chunk(i, cnt, pay));
    }
    expect(r.complete, isTrue);
    expect(r.ignored, 1);
    expect(r.data(), rec);
    // the stale chunk first: wrong size until the board's 82 count corrects it
    final r2 = Reassembler(9);
    r2.feed(chunk(3, (rec.length + 233) ~/ 234, 234));
    for (var i = 0; i < 5; i++) {
      r2.feed(chunk(i, cnt, pay));
    }
    r2.adoptTotal(cnt);
    for (var i = 0; i < cnt; i++) {
      r2.feed(chunk(i, cnt, pay));
    }
    expect(r2.complete, isTrue);
    expect(r2.data(), rec);
  }, skip: skip);

  test('BoardClient: the board arms mid-transfer - it stops, fetch waits for idle, then gets the rest', () async {
    final t = await SimTransport.start();
    try {
      await t.cmd('store ${simRecord(names[0]).path}');
      await t.connect(247);
      final b = BoardClient(t);
      await t.cmd('arm_after 120');
      final f = b.fetch(1);
      await Future<void>.delayed(const Duration(milliseconds: 2500));
      expect(b.partialChunks(1), 120); // stopped where the board armed, waiting
      await t.cmd('state 0');
      final rec = await f.timeout(const Duration(seconds: 30));
      sameSwing(rec, names[0], rec.swingId);
    } finally {
      await t.close();
    }
  }, skip: skip);

  test('BoardClient: the board armed (busy, error 6) - fetch waits for idle, then the swing arrives', () async {
    final t = await SimTransport.start();
    try {
      await t.cmd('store ${simRecord(names[0]).path}');
      await t.connect(247);
      final b = BoardClient(t);
      await t.cmd('state 1');
      final f = b.fetch(1);
      await Future<void>.delayed(const Duration(milliseconds: 1500));
      await t.cmd('state 0');
      final rec = await f.timeout(const Duration(seconds: 20));
      sameSwing(rec, names[0], rec.swingId);
    } finally {
      await t.close();
    }
  }, skip: skip);

  test('BoardClient against board_sim: status, clock, settings, fetch with a dropped link, ack, new swing, sleep',
      () async {
    final t = await SimTransport.start();
    try {
      await t.cmd('store ${simRecord(names[0]).path}');
      await t.cmd('store ${simRecord(names[1]).path}');   // two swings stored while no phone was connected
      await t.connect(247);
      final b = BoardClient(t);
      var st = await b.refreshStatus();
      expect((st.stored, st.unsent, st.clockSynced), (2, 2, false));
      await b.syncTime(DateTime.fromMillisecondsSinceEpoch(1795000000 * 1000));
      final s = await b.getSettings();
      expect(s.gripToFaceM, closeTo(0.89, 1e-4));
      expect(s.triggerDps, 600);
      final s2 = await b.setSettings(s
        ..gripToFaceM = 0.84
        ..sensorToFaceM = [0.031, 0, -0.012]
        ..club = '7iron');
      expect((s2.gripToFaceM, s2.club, s2.sensorToFaceM[0]), (0.84, '7iron', 0.031));
      await expectLater(b.setSettings(s2..triggerDps = 5000), throwsA(predicate((e) => '$e'.contains('trigger'))));
      expect((await b.getSettings()).triggerDps, 600);           // refused: unchanged
      expect((await b.getSettings()).armTimeoutS, 60);
      final s3 = await b.setSettings((await b.getSettings())..armTimeoutS = 120);
      expect(s3.armTimeoutS, 120);
      await expectLater(b.setSettings(s3..armTimeoutS = 5), throwsA(predicate((e) => '$e'.contains('arm_timeout_s'))));
      // the link drops 150 chunks into the first swing; after reconnecting only the missing chunks are asked for
      final list = await b.listSwings();
      expect(list.map((x) => x.id), [1, 2]);
      await t.cmd('cut 150');
      await expectLater(b.fetch(1), throwsA(isA<DisconnectedException>()));
      expect(b.partialChunks(1), 150);
      await t.connect(247);
      b.attach(t);
      final r1 = await b.fetch(1);
      sameSwing(r1, names[0], 1);
      final resend = t.writes.where((w) => w.startsWith('03')).length;
      expect(resend, greaterThan(0));
      await b.ack(1);
      final r2 = await b.fetch(2);
      sameSwing(r2, names[1], 2);
      await b.ack(2);
      st = await b.refreshStatus();
      expect((st.unsent, st.clockSynced), (0, true));
      expect((await b.listSwings()).every((x) => x.acked), true);
      // a new swing while connected is announced
      await t.cmd('ms 5000');
      await t.cmd('store ${simRecord(names[2]).path}');
      await t.cmd('pump');
      expect(b.newSwings, [3]);
      sameSwing(await b.fetch(3), names[2], 3);
      await b.ack(3);
      // the app closes: the board goes to sleep (board_sim isn't on USB power)
      expect(await b.sleep(), true);
    } finally {
      await t.close();
    }
  }, skip: skip);
}
