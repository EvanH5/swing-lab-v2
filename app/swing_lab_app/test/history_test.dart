// The swings kept on the phone (repair, edit, delete / restore), progress over practice days, and when swings go
// to the Mac by themselves.
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:swing_lab_app/data/club_link.dart';
import 'package:swing_lab_app/data/clubs.dart';
import 'package:swing_lab_app/data/mac_sync.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/logic/days.dart';
import 'package:swing_lab_app/logic/goals.dart';
import 'package:swing_lab_app/logic/progress.dart';
import 'package:swing_lab_app/protocol/record.dart';
import 'package:swing_lab_app/ui/pages/progress_page.dart' show nearestPoint;
import 'package:swing_lab_app/ui/shell.dart';

import 'sim_transport.dart';

SwingEntry entry(int id, DateTime time, {String club = '7 Iron', double? tempo = 3, double? mph, double? face}) =>
    SwingEntry(
      id,
      time,
      'club clock',
      club,
      {
        if (tempo != null) 'v2_ratio_1ms': '$tempo',
        if (mph != null) 'v2_speed_c_mps': '${mph / 2.23694}',
        if (face != null) 'v2_face_deg': '$face',
      },
      'swing_$id.rec',
      sha256: 'sha$id',
    );

/// A store with real records on disk: ids 1.., a day apart, the newest today.
Future<SwingStore> realStore(Directory dir, int n) async {
  final store = SwingStore(dir);
  await store.load();
  for (var i = 1; i <= n; i++) {
    final c = Uint8List.fromList(simRecord('v2_ball_closed').readAsBytesSync());
    final d = ByteData.sublistView(c)..setUint32(8, i, Endian.little);
    d.setUint32(c.length - 4, crc32(c, c.length - 4), Endian.little);
    await store.add(SwingRecord.parse(c), club: '7 Iron', time: DateTime.now().subtract(Duration(days: n - i)));
  }
  return store;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late Directory dir;
  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    dir = await Directory.systemTemp.createTemp('swinglab_h_');
  });
  tearDown(() => dir.delete(recursive: true));
  final skip = simAvailable ? false : 'run `make -C firmware/swing_lab_v2/test test` first';
  File index() => File('${dir.path}/index.json');
  Future<SwingStore> reload({DateTime? now}) async {
    final s = SwingStore(dir);
    await s.load(now: now);
    return s;
  }

  test('a damaged index: the app still starts, with the clubs and notes of the save before', () async {
    final store = await realStore(dir, 3);
    await store.edit(store.swings[0], club: 'Driver', note: ' first ');
    await store.edit(store.swings[1], note: 'second'); // the backup is the index before this one
    index().writeAsStringSync('[{"id": 1, "ti');
    final again = await reload();
    expect(again.list.length, 3);
    expect(again.repaired, contains('has been repaired'));
    final one = again.swings.firstWhere((s) => s.id == 1);
    expect((one.club, one.note), ('Driver', 'first'));
    expect(File('${dir.path}/index.damaged.json').existsSync(), isTrue);
    expect((await reload()).repaired, '');
  }, skip: skip);

  test('index and backup both gone or damaged: every swing comes back from its record', () async {
    await realStore(dir, 3);
    index().writeAsStringSync('');
    File('${dir.path}/index.bak.json').writeAsStringSync('{}');
    final again = await reload();
    expect(again.list.map((s) => s.id).toSet(), {1, 2, 3});
    expect(again.repaired, contains('3 swings came back without a club'));
    expect(clubName(again.list.first), 'Club not set');
    expect(again.list.first.tempoRatio, closeTo(3.05, 0.01));
  }, skip: skip);

  test('one unreadable entry costs only that entry\'s club', () async {
    final store = await realStore(dir, 2);
    await store.save();
    for (final f in [index(), File('${dir.path}/index.bak.json')]) {
      final j = (jsonDecode(f.readAsStringSync()) as List)..[0] = {'id': 'x'};
      f.writeAsStringSync(jsonEncode(j));
    }
    final again = await reload();
    expect(again.list.length, 2);
    expect(again.swings.firstWhere((s) => s.id == 2).club, '7 Iron');
    expect(again.swings.firstWhere((s) => s.id == 1).club, '');
  }, skip: skip);

  test('killed between the two renames of a save: nothing lost, nothing to tell', () async {
    final store = await realStore(dir, 2);
    await store.edit(store.swings[0], note: 'kept');
    index().renameSync('${dir.path}/index.bak.json');
    final again = await reload();
    expect((again.swings.length, again.swings.first.note, again.repaired), (2, 'kept', ''));
    expect(index().existsSync(), isTrue);
  }, skip: skip);

  test('delete: hidden, not sent, survives a restart, restored; after 30 days the file goes for good', () async {
    final store = await realStore(dir, 3);
    final e = store.swings[1], rec = await store.record(e);
    var told = 0;
    store.addListener(() => told++);
    await store.delete(e);
    expect(told, 1);
    expect(store.list.map((s) => s.id), [3, 1]);
    expect(numbered(store).length, 2);
    expect(store.unsent.map((s) => s.id), [1, 3]);
    expect(await store.add(rec, club: 'Driver'), same(e)); // the club sends it again: it stays deleted
    expect(store.list.length, 2);
    var again = await reload(now: DateTime.now().add(const Duration(days: 29)));
    expect(again.deleted.single.id, 2);
    await again.restore(again.deleted.single);
    expect((await reload()).list.length, 3);
    await again.delete(again.swings.firstWhere((s) => s.id == 2));
    again = await reload(now: DateTime.now().add(const Duration(days: 31)));
    expect(again.swings.length, 2);
    expect(File('${dir.path}/${e.file}').existsSync(), isFalse);
    expect((await reload()).swings.length, 2); // not taken back from anywhere
  }, skip: skip);

  test('a change that can\'t be saved is not made', () async {
    final store = await realStore(dir, 1);
    final e = store.swings.single;
    index().deleteSync();
    Directory('${dir.path}/index.json').createSync(); // the index can't be written
    await expectLater(store.delete(e), throwsA(isA<FileSystemException>()));
    await expectLater(store.edit(e, club: 'Driver'), throwsA(isA<FileSystemException>()));
    expect((e.deletedAt, e.club), (null, '7 Iron'));
    Directory('${dir.path}/index.json').deleteSync();
  }, skip: skip);

  test('a corrected club goes to the Mac', () async {
    final store = await realStore(dir, 1);
    await store.edit(store.swings.single, club: 'Driver', note: 'mine');
    final item = commitItem(store.swings.single);
    expect(item['club'], 'Driver');
    expect(item.containsKey('note'), isFalse);
  }, skip: skip);

  test('repair: the good backup is never replaced by the damaged index', () async {
    final store = await realStore(dir, 2);
    await store.edit(store.swings[0], club: 'Driver');
    await store.edit(store.swings[1], note: 'x');
    index().writeAsStringSync('garbage');
    await reload(); // repairs and saves
    index().deleteSync(); // killed between the renames of a save right after
    final again = await reload();
    expect(again.swings.length, 2);
    expect(again.swings.every((s) => s.club.isNotEmpty), isTrue);
  }, skip: skip);

  test('a damaged index on a phone that can\'t save: the app still gets every swing', () async {
    await realStore(dir, 2);
    index().deleteSync();
    Directory('${dir.path}/index.json/x').createSync(recursive: true); // unreadable and not replaceable
    final backup = File('${dir.path}/index.bak.json');
    if (backup.existsSync()) backup.deleteSync();
    Directory('${dir.path}/index.bak.json/x').createSync(recursive: true);
    final again = await reload();
    expect(again.list.length, 2);
    expect(again.repaired, contains('could not be saved'));
  }, skip: skip);

  test('restored on day 29, then the index is damaged: the older backup doesn\'t delete it for good', () async {
    final store = await realStore(dir, 2);
    final e = store.swings.first;
    await store.delete(e, now: DateTime.now().subtract(const Duration(days: 31)));
    await store.restore(e);
    index().writeAsStringSync('garbage');
    await reload();
    expect(File('${dir.path}/${e.file}').existsSync(), isTrue);
  }, skip: skip);

  test('a swing that couldn\'t be saved leaves no second copy behind', () async {
    final store = await realStore(dir, 1);
    final rec = SwingRecord.parse(simRecord('v2_air_fast').readAsBytesSync());
    index().deleteSync();
    Directory('${dir.path}/index.json/x').createSync(recursive: true);
    final backup = File('${dir.path}/index.bak.json');
    if (backup.existsSync()) backup.deleteSync();
    Directory('${dir.path}/index.bak.json/x').createSync(recursive: true);
    int records() => dir.listSync().where((f) => f.path.endsWith('.rec')).length;
    await expectLater(store.add(rec, club: 'Driver'), throwsA(isA<FileSystemException>()));
    expect((records(), store.swings.length), (1, 1));
    Directory('${dir.path}/index.json').deleteSync(recursive: true);
    Directory('${dir.path}/index.bak.json').deleteSync(recursive: true);
    await store.add(rec, club: 'Driver');
    expect(records(), 2);
  }, skip: skip);

  test('a swing back without its club isn\'t sent until it has one; the club sending it again brings it', () async {
    final store = await realStore(dir, 2);
    final rec = await store.record(store.swings.first);
    index().writeAsStringSync('');
    File('${dir.path}/index.bak.json').deleteSync();
    final again = await reload();
    expect((again.unsent.length, again.clubless.length), (0, 2));
    await again.edit(again.swings.firstWhere((s) => s.id == 2), club: '7 Iron');
    expect(again.unsent.map((s) => s.id), [2]);
    final back = await again.add(rec, club: 'Driver', time: DateTime(2026, 12, 1), timeSource: 'club uptime');
    expect((back.club, back.timeSource, again.swings.length), ('Driver', 'club uptime', 2));
    expect((await reload()).swings.firstWhere((s) => s.id == 1).club, 'Driver');
  }, skip: skip);

  test('sharing one day: its swings, sent before or not', () async {
    final store = await realStore(dir, 2);
    store.swings[0].mac = const MacPlace('s', 1);
    expect((await shareBundle(store, 'P', swings: [store.swings[0]])).length, 2); // the record + the list
    expect((await shareBundle(store, 'P', swings: const [])), isEmpty);
  }, skip: skip);

  test('two years of practice: saving and loading stay quick', () async {
    final v = SwingRecord.parse(simRecord('v2_ball_closed').readAsBytesSync()).values;
    final store = SwingStore(dir);
    await store.load();
    final now = DateTime.now();
    store.swings.addAll([
      for (var i = 0; i < 5000; i++)
        SwingEntry(i, now.subtract(Duration(hours: 3 * i)), 'club clock', '7 Iron', v, 'swing_$i.rec', sha256: 'h$i'),
    ]);
    final t = Stopwatch()..start();
    await store.save();
    final first = t.elapsedMilliseconds;
    t.reset();
    await store.save(); // as after every later swing
    final saved = t.elapsedMilliseconds;
    t.reset();
    await SwingStore(dir).load();
    final loaded = t.elapsedMilliseconds;
    t.reset();
    final days = daySummaries(numbered(store), Goals());
    // ignore: avoid_print
    print('5000 swings: first save $first ms, then $saved ms, load $loaded ms, days ${t.elapsedMilliseconds} ms, '
        '${(index().lengthSync() / 1e6).toStringAsFixed(1)} MB index');
    expect(days.length, greaterThan(600));
    expect(saved, lessThan(1500));
  }, skip: skip);

  test('face, then club speed, then tempo: the verdict is about the one that matters most', () {
    final g = Goals(), t = DateTime(2026, 12, 21, 9);
    SwingEntry e({double? tempo = 3, double? mph = 80, double? face = 1}) => entry(1, t, tempo: tempo, mph: mph, face: face);
    final day = [e(), e(), e(mph: 82)];
    String rule(SwingEntry x) => verdict(x, g, day).rule;
    expect(rule(e(tempo: 4, face: 5, mph: 60)), 'face');
    expect(rule(e(tempo: 4, mph: 60)), 'speed-drop');
    expect(rule(e(tempo: 4)), 'tempo');
    expect(verdict(e(), g, day).verdict, 'Face and tempo inside your goals.');
    expect(verdict(e(tempo: null), g, day).verdict, 'Face inside your goal.');
    expect(rule(e(tempo: null, face: 5)), 'face');
    expect(rule(e(tempo: null, face: null)), 'no-tempo');
    expect(defaultRows, ['speed', 'face', 'tempo', 'strike']);
  });

  group('progress', () {
    final now = DateTime(2026, 12, 21, 18);
    SwingStore of(List<SwingEntry> e) => SwingStore(Directory('unused'))..swings.addAll(e); // nothing on disk
    final store = of([
      entry(1, DateTime(2026, 11, 1, 9), tempo: 2, mph: 70, face: 5),
      entry(2, DateTime(2026, 11, 22, 9), tempo: 3, mph: 80, face: -1),
      entry(3, DateTime(2026, 12, 21, 9), tempo: 3.1, mph: 90, face: 1),
      entry(4, DateTime(2026, 12, 21, 10), tempo: 4.1, mph: 100, face: 3, club: 'Driver'),
    ]);

    test('on goal as on the website: tempo and face, both measured', () {
      final day = numbered(of([entry(1, now, face: 1), entry(2, now), entry(3, now, face: 5)]));
      expect(daySummaries(day, Goals()).single.onGoalN, 1);
    });

    test('ranges are whole calendar days, today included; clubs filter', () {
      final all = numbered(store);
      expect(inRange(all, range: '30', now: now).map((s) => s.e.id), [2, 3, 4]); // Nov 22 is the 30th day
      expect(inRange(all, range: '30', now: now.add(const Duration(days: 1))).map((s) => s.e.id), [3, 4]);
      expect(inRange(all, club: 'Driver').single.n, 2); // numbered in the whole day
      expect(clubsOf(all), ['7 Iron', 'Driver']);
      final many = numbered(of([for (var i = 0; i < 40; i++) entry(i, now.add(Duration(minutes: i)))]));
      expect(inRange(many, range: 'swings').map((s) => s.e.id), [for (var i = 10; i < 40; i++) i]);
    });

    test('a point per day is that day\'s average; summaries count swings', () {
      final charts = progressCharts(numbered(store), Goals(speedTargetMph: 85), perDay: true);
      final tempo = charts.firstWhere((c) => c.key == 'tempo');
      expect(tempo.points.map((p) => (p.day, p.n)), [('2026-11-01', 1), ('2026-11-22', 1), ('2026-12-21', 2)]);
      expect(tempo.points.last.value, closeTo(3.6, 1e-9));
      expect(tempo.band!.$1, closeTo(2.76, 1e-9));
      expect(tempo.summary, 'Average 3.05 : 1 against your 3 : 1 goal. 2 of 4 swings (50 %) on goal.');
      final speed = charts.firstWhere((c) => c.key == 'speed');
      expect(speed.summary, startsWith('Average 85.0 mph, best 100.0 mph. Several clubs'));
      expect(speed.band, (85.0, null));
      expect(charts.firstWhere((c) => c.key == 'face').summary, '2 of 4 swings (50 %) within ±2°.');
      expect(charts.any((c) => c.key == 'strike'), isFalse); // never measured here
      final single = progressCharts(numbered(store), Goals(), perDay: false).first;
      expect(single.points.map((p) => p.swing!.e.id), [1, 2, 3, 4]);
      expect(progressCharts(const [], Goals(), perDay: true), isEmpty);
    });

    test('a tap opens the closest point, not one far away', () {
      expect(nearestPoint(2, 340, 45), 0);
      expect(nearestPoint(2, 340, 320), 1);
      expect(nearestPoint(2, 340, 180), isNull);
    });
  });

  test('swings go to the Mac by themselves only when wanted and only when the club isn\'t in use', () async {
    final store = await realStore(dir, 1);
    var asked = 0;
    MacApi? api() {
      asked++;
      return null;
    }

    final link = ClubLink(
      store: store,
      clubs: Clubs(),
      connector: () async => null,
      retry: const Duration(milliseconds: 20),
    );
    final m = AppModel(link, Prefs(), api: api);
    await m.sendIfWanted();
    expect(asked, 1);
    link.start();
    await m.sendIfWanted();
    expect(asked, 1);
    await link.stop();
    m.prefs.autoSend = false;
    await m.sendIfWanted();
    expect(asked, 1);
    await m.prefs.save();
    expect((await Prefs.load()).autoSend, isFalse);
  }, skip: skip);
}
