// The Lab's test day: every swing into the right test (late, from the background, without a time), nothing lost over a
// restart or a damaged file, readings, scores, and sending it all to the Mac.
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:swing_lab_app/data/clips.dart';
import 'package:swing_lab_app/data/lab_store.dart';
import 'package:swing_lab_app/data/lab_sync.dart';
import 'package:swing_lab_app/data/mac_sync.dart';
import 'package:swing_lab_app/data/strikes.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/logic/lab_tests.dart';
import 'package:swing_lab_app/logic/strike.dart';
import 'package:swing_lab_app/protocol/record.dart';

import 'sim_transport.dart';

final day = DateTime.now().copyWith(
  hour: 9,
  minute: 30,
  second: 0,
  millisecond: 0,
  microsecond: 0,
); // a test ends with its day
DateTime at(int minute, [int second = 0]) => day.add(Duration(minutes: minute, seconds: second));
LabTest get tempo => labTest('tempo')!;
LabTest get speed => labTest('speed')!;
LabTest get foam => labTest('foam')!;

Uint8List withId(File f, int id) {
  final c = Uint8List.fromList(f.readAsBytesSync()), d = ByteData.sublistView(c);
  d.setUint32(8, id, Endian.little);
  d.setUint32(c.length - 4, crc32(c, c.length - 4), Endian.little);
  return c;
}

class Mac implements MacApi {
  int code = 200, missing = 0;
  bool knowsSetup = true;
  int? rev;
  final sheets = <Map<String, dynamic>>[];
  @override
  Future<MacReply> call(String path, {List<int>? body, String contentType = 'application/json'}) async {
    if (code != 200) return MacReply(code, const {'error': 'refused'});
    expect(path, 'api/phone/tests');
    sheets.add(jsonDecode(utf8.decode(body!)) as Map<String, dynamic>);
    return MacReply(200, {'ok': true, 'missing': missing, 'rev': ?rev, if (knowsSetup) 'setup': true});
  }

  @override
  Future<MacReply> send(String path, File file, {String contentType = 'video/quicktime'}) => throw UnimplementedError();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  SharedPreferences.setMockInitialValues({});
  late Directory dir;
  late SwingStore store;
  late LabStore lab;

  Future<SwingEntry> swing(int id, DateTime time, {String source = 'club clock', String rec = 'v2_air_fast'}) async {
    final e = await store.add(
      SwingRecord.parse(withId(simRecord(rec), id)),
      club: '7 Iron',
      time: time,
      timeSource: source,
    );
    await lab.match();
    await lab.saved;
    return e;
  }

  setUp(() async {
    dir = await Directory.systemTemp.createTemp('swinglab_lab_');
    store = SwingStore(dir);
    await store.load();
    lab = LabStore(Directory('${dir.path}/lab'), store);
    await lab.load();
  });
  tearDown(() async {
    await lab.saved;
    lab.dispose();
    await dir.delete(recursive: true);
  });

  List<int> ids(LabTest t) => [for (final x in lab.swingsOf(t)) x.$2.id];

  test("the plan's tests and swing counts", () {
    expect(
      {for (final t in labTests) t.id: t.swings},
      {'first': 6, 'tempo': 12, 'tee': 10, 'foam': 20, 'speed': 15, 'line': 18, 'line2': 20, 'angles': 10},
    );
  });

  group('which test', () {
    test('by when it was made, also when it arrives after the next test has begun', () async {
      await lab.start(tempo, now: at(0));
      await lab.start(speed, now: at(30));
      await swing(2, at(31));
      await swing(1, at(10)); // the phone was in another app: it comes late
      expect(ids(tempo), [1]);
      expect(ids(speed), [2]);
      expect(lab.loose, isEmpty);
    });

    test("a swing in the second its test began still counts (the club's clock has whole seconds)", () async {
      await lab.start(tempo, now: at(0).add(const Duration(milliseconds: 700)));
      await swing(1, at(0));
      expect(ids(tempo), [1]);
    });

    test('between tests: not in a test, then put into one or left out', () async {
      await lab.start(tempo, now: at(0));
      await lab.pause(now: at(5));
      final a = await swing(1, at(8)), b = await swing(2, at(9));
      expect(lab.loose, [a, b]);
      await lab.put(a, speed);
      await lab.ignore(b);
      expect(lab.loose, isEmpty);
      expect(ids(speed), [1]);
      await lab.match();
      expect(lab.done(tempo) + lab.done(speed), 1);
    });

    test('without a time: by its number on the club', () async {
      await lab.start(tempo, newest: 4, now: at(0));
      await lab.start(speed, newest: 6, now: at(30));
      await swing(6, at(40), source: 'received'); // made in the tempo test, read out late
      await swing(7, at(40), source: 'received');
      expect(ids(tempo), [6]);
      expect(ids(speed), [7]);
    });

    test("without a time and without the club's number: the player is asked", () async {
      await lab.start(tempo, newest: 4, now: at(0));
      await lab.start(speed, now: at(30)); // the club was not connected
      final e = await swing(7, at(40), source: 'received');
      expect(lab.loose, [e]);
      await lab.clubSeen(7, 0); // the club is empty now, but this swing can still be either test's
      await lab.match();
      expect(lab.loose, [e]);
      expect(ids(tempo) + ids(speed), isEmpty);
      await swing(8, at(41), source: 'received');
      expect(ids(speed), [8]);
    });

    test("the club's number is only taken over while it can't be wrong", () async {
      await lab.start(speed, now: at(0));
      await lab.clubSeen(9, 2); // two are still on it
      expect(lab.run!.spans.last.newest, isNull);
      await lab.clubSeen(9, 0);
      expect(lab.run!.spans.last.newest, 9);
      await lab.start(tempo, now: at(10));
      await swing(10, at(11));
      await lab.clubSeen(10, 0);
      expect(lab.run!.spans.last.newest, isNull);
    });

    test('going on with it the next day, the app never closed: today\'s swings count', () async {
      await lab.start(tempo, now: at(0));
      await lab.start(tempo, now: at(24 * 60));
      await swing(1, at(24 * 60 + 1));
      expect(ids(tempo), [1]);
    });

    test('a test nobody paused ends with its day', () async {
      await lab.start(tempo, now: at(0));
      await swing(1, at(24 * 60));
      expect(ids(tempo), isEmpty);
      expect(lab.loose, isEmpty); // the next day's practice isn't asked about either
    });

    test('swings from before the test day are left alone', () async {
      await swing(1, at(-60));
      await lab.start(tempo, now: at(0));
      expect(ids(tempo), isEmpty);
      expect(lab.loose, isEmpty);
    });
  }, skip: !simAvailable);

  group('counting', () {
    test('sorts in turn; a swing left out is asked for again and keeps its number', () async {
      await lab.start(speed, now: at(0));
      for (var i = 1; i <= 5; i++) {
        await swing(i, at(i));
      }
      expect(lab.nextKind(speed)!.id, 'normal');
      expect(lab.nextNumber(speed), 6);
      await lab.edit(lab.swingsOf(speed)[1].$1, counts: false);
      expect(lab.nextKind(speed)!.id, 'easy');
      await swing(6, at(6));
      expect(lab.swingsOf(speed).last.$1.n, 6);
      expect(lab.swingsOf(speed).last.$1.kind, 'easy');
      expect(lab.done(speed), 5);
    });

    test('kinds in turn, then the last one; one left out is asked for again', () async {
      final line = labTest('line')!;
      await lab.start(line, now: at(0));
      final asked = <String>[];
      for (var i = 1; i <= 18; i++) {
        asked.add(lab.nextKind(line)!.id);
        await swing(i, at(i));
      }
      expect(asked, [
        for (var i = 0; i < 4; i++) ...['normal', 'inout', 'outin'],
        for (var i = 0; i < 6; i++) 'ball',
      ]);
      expect(lab.nextKind(line), isNull);
      await lab.edit(lab.swingsOf(line)[4].$1, counts: false);
      expect(lab.nextKind(line)!.id, 'inout');
    });

    test('what is measured once is kept and goes on the sheet', () async {
      final line = labTest('line')!;
      await lab.setSetup(line, {'phone_ft': 15, 'club_length_in': 37.25}, now: at(0));
      await lab.saved;
      final again = LabStore(lab.dir, store);
      await again.load();
      expect(again.setupOf(line), {'phone_ft': 15, 'club_length_in': 37.25});
      final clips = ClipStore(Directory('${dir.path}/clips'));
      final sheet = await labSheet(again, Strikes(store), clips, 'iPhone');
      expect(sheet['setup'], {
        'line': {'phone_ft': 15, 'club_length_in': 37.25},
      });
      again.dispose();
    });

    test('round 2 down the line: prints only for the balls, and the net distance reaches any Mac', () async {
      final line = labTest('line')!, round2 = labTest('line2')!;
      await lab.start(line, now: at(0));
      await swing(1, at(1));
      await lab.start(round2, now: at(30));
      final asked = <String>[];
      for (var i = 1; i <= 20; i++) {
        asked.add(lab.nextKind(round2)!.id);
        await swing(100 + i, at(30 + i));
      }
      expect(asked, [for (var i = 0; i < 5; i++) 'normal', for (var i = 0; i < 15; i++) 'ball']);
      expect([lab.done(line), lab.swingsOf(round2).first.$1.n, lab.nextKind(round2)], [1, 1, null]);
      expect([for (final x in lab.waiting(round2)) x.$1.n], [for (var n = 6; n <= 20; n++) n]);
      expect(lab.complete(round2), false);
      for (final x in lab.waiting(round2)) {
        await lab.setReading(x.$1, {'toe': 4, 'high': -2});
      }
      expect(lab.complete(round2), true);
      final all = lab.swingsOf(round2);
      await lab.edit(all[2].$1, counts: false); // its video is missing: another one of the same sort
      expect([lab.nextKind(round2)!.id, lab.nextNumber(round2)], ['normal', 21]);

      await lab.setSetup(round2, {'net_in': 96.5, 'phone_ft': 15});
      await lab.edit(all.first.$1, note: 'x' * 300);
      final sheet = await labSheet(lab, Strikes(store), ClipStore(Directory('${dir.path}/clips')), 'iPhone');
      final rows = [
        for (final s in sheet['swings'] as List)
          if ((s as Map)['test'] == 'line2') s,
      ];
      expect(sheet['setup'], {
        'line2': {'net_in': 96.5, 'phone_ft': 15.0},
      });
      expect(rows.first['note'], allOf(startsWith('Ball spot to net: 96.5 in. xxx'), hasLength(300)));
      expect([rows[1]['note'], all.first.$1.note.length], [isNull, 300]);
    });

    test('yesterday\'s tests: a new day is offered', () async {
      expect(lab.fromEarlier, false);
      await lab.start(tempo, now: DateTime.now().subtract(const Duration(days: 1)));
      await lab.pause(now: DateTime.now().subtract(const Duration(hours: 23)));
      expect(lab.fromEarlier, false); // nothing in them yet
      final e = await swing(1, DateTime.now());
      await lab.put(e, tempo);
      expect(lab.fromEarlier, true);
      await lab.begin();
      expect(lab.fromEarlier, false);
    });

    test('readings: asked oldest first, may be missing, go with a move to another sort of test', () async {
      await lab.start(speed, now: at(0));
      await swing(1, at(1));
      await swing(2, at(2));
      expect([for (final x in lab.waiting(speed)) x.$2.id], [1, 2]);
      final a = lab.swingsOf(speed)[0].$1, b = lab.swingsOf(speed)[1].$1;
      await lab.setReading(a, {'mph': 61});
      await lab.missed(b);
      expect(lab.waiting(speed), isEmpty);
      await lab.move(a, foam);
      expect(a.read, isEmpty);
      expect(lab.needsReading(foam, a), true);
    });

    test('the bolts after every five swings; something loose stops the day until it is fixed', () async {
      await lab.start(tempo, now: at(0));
      for (var i = 1; i <= 5; i++) {
        expect(lab.checkDue, false);
        await swing(i, at(i));
      }
      expect(lab.checkDue, true);
      await lab.checked(tight: false);
      expect(lab.run!.stopped, true);
      await lab.checked(tight: true);
      expect(lab.run!.stopped, false);
      expect(lab.checkDue, false);
    });
  }, skip: !simAvailable);

  group('on the phone', () {
    Future<LabStore> again() async {
      final s = SwingStore(dir);
      await s.load();
      final l = LabStore(Directory('${dir.path}/lab'), s);
      await l.load();
      return l;
    }

    test('all there after a restart, with a swing that came in while the test list was not saved', () async {
      await lab.start(speed, now: at(0));
      await swing(1, at(1));
      await lab.setReading(lab.swingsOf(speed)[0].$1, {'mph': 58.5});
      // the app is stopped right after the club's swing is saved: its test was never written
      final other = SwingStore(dir);
      await other.load();
      await other.add(
        SwingRecord.parse(withId(simRecord('v2_air_fast'), 2)),
        club: '7 Iron',
        time: at(2),
        timeSource: 'club clock',
      );
      final l = await again();
      expect(l.active, speed);
      expect([for (final x in l.swingsOf(speed)) x.$2.id], [1, 2]);
      expect(l.swingsOf(speed)[0].$1.read, {'mph': 58.5});
      l.dispose();
    });

    test('a damaged list: the copy before it is used, and it says so', () async {
      await lab.start(speed, now: at(0));
      await swing(1, at(1));
      await swing(2, at(2));
      final f = File('${dir.path}/lab/run_${lab.run!.id}.json');
      f.writeAsStringSync('{"id": "2026');
      final l = await again();
      expect([for (final x in l.swingsOf(speed)) x.$2.id], [1, 2]); // the second is matched again
      expect(l.problem, contains('damaged'));
      l.dispose();
    });

    test('a new test day starts at zero and keeps the old file', () async {
      await lab.start(speed, now: at(0));
      await swing(1, at(1));
      await lab.begin(now: at(60));
      expect(lab.done(speed), 0);
      expect(lab.active, isNull);
      expect(lab.loose, isEmpty);
      expect(Directory('${dir.path}/lab').listSync().where((f) => f.path.endsWith('.json')).length, 2);
    });
  }, skip: !simAvailable);

  group('scores', () {
    SwingEntry e(Map<String, String> v) => SwingEntry(1, day, 'club clock', '7 Iron', v, 'x.rec');
    SwingEntry fast(double mph) => e({'v2_speed_c_mps': '${mph / 2.23694}'});
    const none = (mph: null, loft: null, lie: null, toe: null, high: null);

    test('speed against the Rapsodo: percent, judged only from ten pairs on', () {
      Scored s(double club, double real) =>
          (swing: fast(club), read: (mph: real, loft: null, lie: null, toe: null, high: null), strike: null);
      expect(fast(50).speedMph, closeTo(50, 1e-6));
      final few = scoreOf(speed, [for (var i = 0; i < 9; i++) s(51, 50)]);
      expect(few[0].value, '2.0');
      expect(few[0].status, isNull);
      expect(scoreOf(speed, [for (var i = 0; i < 10; i++) s(50.5, 50)])[0].status, 'good');
      final bad = scoreOf(speed, [for (var i = 0; i < 9; i++) s(50, 50), s(54, 50)]);
      expect(bad[0].status, 'good'); // 0.8 % on average
      expect(bad[1].status, 'warn'); // 8 % on one
      expect(bad[2].under, 'the club reads high');
    });

    test('foam balls: 19 of 20 within 9 mm; one the club has no spot for counts as a miss', () {
      Scored s(double toe, {bool placed = true}) => (
        swing: e({}),
        read: (mph: null, loft: null, lie: null, toe: 0, high: 0),
        strike: placed ? Strike(toe: toe, high: 0) : Strike(),
      );
      expect(spotApart(Strike(toe: 6, high: 8), (mph: null, loft: null, lie: null, toe: 0, high: 0)), 10);
      final ok = scoreOf(foam, [for (var i = 0; i < 19; i++) s(5), s(30)])[0];
      expect((ok.value, ok.unit, ok.status), ('19', 'of 20', 'good'));
      final not = scoreOf(foam, [for (var i = 0; i < 18; i++) s(5), s(0, placed: false), s(30)])[0];
      expect((not.value, not.status), ('18', 'warn'));
      expect(scoreOf(foam, [(swing: e({}), read: none, strike: null)])[0].unit, 'of 0');
    });
  });

  group('to the Mac', () {
    late Mac mac;
    late LabSync sync;
    setUp(() async {
      final clips = ClipStore(Directory('${dir.path}/clips'));
      await clips.load();
      mac = Mac();
      sync = LabSync(lab: lab, strikes: Strikes(store), clips: clips, api: () => mac, phone: () => 'iPhone');
      await lab.start(speed, now: at(0));
      await swing(1, at(1));
      await lab.setReading(lab.swingsOf(speed)[0].$1, {'mph': 61});
    });

    test('the sheet, once per change', () async {
      expect(sync.upToDate, false);
      expect(await sync.send(), true);
      expect(sync.upToDate, true);
      final s = (mac.sheets.single['swings'] as List).single as Map;
      expect((s['test'], s['kind'], s['n'], (s['read'] as Map)['mph']), ('speed', 'easy', 1, 61));
      expect(s['sha256'], store.swings.single.sha256);
      await lab.edit(lab.swingsOf(speed)[0].$1, note: 'wind');
      expect(sync.upToDate, false);
    });

    test('a swing deleted, and brought back after the sheet went: it goes again', () async {
      await swing(2, at(2));
      await store.delete(store.swings.last);
      expect(await sync.send(), true);
      expect(mac.sheets.last['swings'], hasLength(1));
      expect(sync.upToDate, true);
      await store.restore(store.swings.last);
      expect(sync.upToDate, false);
    });

    test('a later copy on the Mac: asked to look first, then replaced', () async {
      mac.rev = 40;
      expect(await sync.send(), false);
      expect(sync.message, contains('later copy'));
      mac.rev = null;
      expect(await sync.send(), true);
      expect(mac.sheets.last['rev'], greaterThan(40));
    });

    test('an older Swing Lab, or swings not there yet: it stays unsent and says why', () async {
      mac.code = 403;
      expect(await sync.send(), false);
      expect(sync.message, contains('older Swing Lab'));
      mac
        ..code = 200
        ..missing = 1;
      expect(await sync.send(), false);
      expect(sync.upToDate, false);
      mac.missing = 0;
      // measured lengths: an older Mac would drop them without a word
      await lab.setSetup(labTest('line')!, {'phone_ft': 15});
      mac.knowsSetup = false;
      expect(await sync.send(), false);
      expect(sync.message, contains('older Swing Lab'));
      expect(sync.upToDate, false);
      mac.knowsSetup = true;
      expect(await sync.send(), true);
    });
  }, skip: !simAvailable);
}
