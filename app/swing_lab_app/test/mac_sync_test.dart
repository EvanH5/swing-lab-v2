// MacSync (send the phone's swings to Swing Lab on the Mac) against a fake Mac that keeps the real server's
// rules (web/phonesync.py): records by SHA-256, checked on upload, commit only of uploaded records, a repeat
// answered with where the swing already is. The real server is in web/test/test_phone_sync_e2e.py.
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:swing_lab_app/data/clips.dart';
import 'package:swing_lab_app/data/mac_sync.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/protocol/record.dart';

import 'sim_transport.dart';

class FakeMac implements MacApi {
  final staged = <String, List<int>>{};
  final saved = <String, MacPlace>{};
  final calls = <String>[];
  final commits = <Map<String, dynamic>>[];
  int sessions = 0;
  int clockAheadMs = 5000;
  int? failUploadNumber; // the n-th upload "drops" (the phone leaves Wi-Fi)
  bool loseStagedOnce = false;
  void Function(int n)? uploadHook;
  final refuseUpload = <String>{}; // 422 at upload (the record fails the Mac's checks)
  final refuseSave = <String>{}; // {error} at commit (the logger can't save it)
  int uploads = 0;
  final tees = <String, Object?>{}; // what it was told, by recording
  bool old = false; // a Swing Lab from before the tee heights
  Map<String, Object?> paths = {}; // what it says of the videos, by recording
  final videos = <String, int>{}; // address -> bytes
  int? failVideo; // the n-th video "drops"

  @override
  Future<MacReply> send(String path, File file, {String contentType = 'video/quicktime'}) async {
    final q = Uri.parse('/$path').queryParameters;
    if (videos.length + 1 == failVideo) throw const SocketException('connection lost');
    if (!saved.values.any((p) => p.session == q['session'])) return const MacReply(400, {'error': 'unknown session'});
    videos[path] = await file.length();
    return MacReply(200, {'video': 'data/video/${q['session']}/swing_0${q['swing']}.${q['ext']}', 'frames': 0});
  }

  @override
  Future<MacReply> call(String path, {List<int>? body, String contentType = 'application/json'}) async {
    final u = Uri.parse('/$path');
    calls.add(u.path);
    switch (u.path) {
      case '/api/phone/ping':
        return MacReply(200, {'server_ms': DateTime.now().millisecondsSinceEpoch + clockAheadMs});
      case '/api/phone/swings/known':
        final j = jsonDecode(utf8.decode(body!)) as Map;
        return MacReply(200, {
          'known': {for (final h in j['sha256'] as List) h: saved[h]?.toJson()},
        });
      case '/api/phone/swings/upload':
        uploads++;
        uploadHook?.call(uploads);
        if (uploads == failUploadNumber) {
          throw const SocketException('connection lost');
        }
        final sha = u.queryParameters['sha256']!;
        if (refuseUpload.contains(sha)) {
          return const MacReply(422, {'error': 'not a sound swing record'});
        }
        if (sha256.convert(body!).toString() != sha) {
          return const MacReply(400, {'error': 'hash'});
        }
        SwingRecord.parse(Uint8List.fromList(body));
        final have = staged.containsKey(sha) || saved.containsKey(sha);
        staged[sha] = body;
        return MacReply(200, {'have': have, 'ok': true});
      case '/api/phone/swings/commit':
        final j = jsonDecode(utf8.decode(body!)) as Map<String, dynamic>;
        commits.add(j);
        if (loseStagedOnce) {
          loseStagedOnce = false;
          staged.clear();
        }
        final items = (j['swings'] as List).cast<Map>();
        final missing = [
          for (final s in items)
            if (!saved.containsKey(s['sha256']) && !staged.containsKey(s['sha256'])) s['sha256'],
        ];
        if (missing.isNotEmpty) {
          return MacReply(409, {'error': 'not uploaded', 'missing': missing});
        }
        final out = <String, dynamic>{};
        final newSessions = <String>[];
        var n = 0;
        for (final s in items) {
          final h = s['sha256'] as String;
          if (refuseSave.contains(h)) {
            out[h] = {'error': 'its report can\'t be read'};
            continue;
          }
          if (saved.containsKey(h)) {
            out[h] = {...saved[h]!.toJson(), 'new': false};
            continue;
          }
          if (n == 0) newSessions.add('2026-11-30_7Iron_0${++sessions}');
          saved[h] = MacPlace(newSessions.last, ++n);
          staged.remove(h);
          out[h] = {...saved[h]!.toJson(), 'new': true};
        }
        return MacReply(200, {'ok': true, 'swings': out, 'sessions': newSessions});
      case '/api/phone/tees' when !old:
        final j = (jsonDecode(utf8.decode(body!)) as Map)['tees'] as Map;
        final there = [
          for (final h in j.keys)
            if (saved.containsKey(h)) h,
        ];
        for (final h in there) {
          tees[h] = j[h];
        }
        return MacReply(200, {'ok': true, 'saved': there});
      case '/api/phone/paths' when !old:
        final j = (jsonDecode(utf8.decode(body!)) as Map)['sha256'] as List;
        return MacReply(200, {
          'ok': true,
          'paths': {
            for (final h in j.where(saved.containsKey)) h: paths[h] ?? {'state': 'none'},
          },
        });
    }
    return const MacReply(403, {'error': 'refused'});
  }
}

Future<SwingStore> storeWith(Directory dir, List<String> names) async {
  final store = SwingStore(dir);
  await store.load();
  final now = DateTime.now();
  for (var i = 0; i < names.length; i++) {
    final b = simRecord(names[i]).readAsBytesSync();
    final d = ByteData.sublistView(b); // a distinct board id per swing, as the club gives them
    final copy = Uint8List.fromList(b);
    ByteData.sublistView(copy).setUint32(8, 21 + i, Endian.little);
    final need = copy.length - 4;
    ByteData.sublistView(copy).setUint32(need, crc32(copy.sublist(0, need)), Endian.little);
    expect(d.getUint32(8, Endian.little), isNonZero);
    await store.add(
      SwingRecord.parse(copy),
      club: '7 Iron',
      time: now.subtract(Duration(minutes: names.length - i)),
      timeSource: 'club clock',
    );
  }
  return store;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  SharedPreferences.setMockInitialValues({});
  const names = ['v2_ball_closed', 'v2_air_fast', 'v2_ball_tilted'];

  test("the videos' paths come from the Mac, stay on the phone and go when the video does", () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
    try {
      final store = await storeWith(dir, names), mac = FakeMac()..old = true;
      final sync = MacSync(store: store, api: () => mac), s = store.swings;
      expect(await sync.askPaths(), isFalse); // no swing there yet: nothing to ask
      expect(mac.calls, isEmpty);
      await sync.send();
      expect(await sync.askPaths(), isFalse); // an older Swing Lab
      mac.old = false;
      mac.paths = {
        s[0].sha256: {
          'state': 'yes',
          'path_deg': -3,
          'error_deg': 1.1,
          'place': [0.1, 0, 0.2],
        },
        s[1].sha256: {'state': 'reading'},
        s[2].sha256: {'state': 'no', 'why': 'no turf mat in the picture'},
      };
      expect(await sync.askPaths(), isTrue);
      expect(s[0].videoPath, (state: 'yes', deg: -3.0, pm: 1.1, why: null, place: (0.1, 0.0, 0.2)));
      expect(s[1].videoPath?.state, 'reading');
      final again = SwingStore(dir);
      await again.load(); // kept through a restart, but not that it was being read
      expect(again.swings.map((e) => e.videoPath), [s[0].videoPath, null, s[2].videoPath]);
      mac.old = true; // it doesn't answer for a while
      expect(await sync.askPaths([s[1]]), isTrue);
      mac.old = false;
      mac.paths = {
        s[1].sha256: {'state': 'yes', 'path_deg': 'x', 'error_deg': 1},
      };
      expect(await sync.askPaths(), isFalse);
      expect(s.map((e) => e.videoPath), [null, null, null]);
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test('where the Mac saw the hit in a video, its mark goes, and it is kept', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
    try {
      final store = await storeWith(dir, names), mac = FakeMac(), clips = ClipStore(Directory('${dir.path}/clips'));
      await clips.load();
      final e = store.swings[1], at = DateTime(2026, 12, 31), name = Clip.nameFor(at, 'front', clipKey(e));
      await File('${clips.dir.path}/$name').writeAsString('clip');
      await clips.add(Clip(name, 'front', at, 3.4, swing: clipKey(e), hit: 2.31, hitBy: 'clock'));
      final sync = MacSync(store: store, api: () => mac, clips: clips);
      await sync.send();
      mac.paths = {
        e.sha256: {'state': 'no', 'why': 'no turf mat in the picture', 'front_ms': 2298.5},
      };
      expect(await sync.askPaths(), isFalse);
      final again = ClipStore(clips.dir);
      await again.load();
      expect([again.all.single.hit, again.all.single.hitBy], [2.2985, 'picture']);
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test(
    'tee heights go to the Mac once their swing is there, again when changed, and wait for a Mac that knows them',
    () async {
      final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
      try {
        final store = await storeWith(dir, names), mac = FakeMac()..old = true;
        final sync = MacSync(store: store, api: () => mac), s = store.swings;
        await store.setTee([s[0], s[2]], 1.5);
        await sync.sendTees(); // no swing there yet: nothing to say
        expect(mac.calls, isEmpty);
        await sync.send();
        await sync.sendTees();
        expect(store.teesDue, [s[0], s[2]]); // an older Swing Lab
        final again = SwingStore(dir);
        await again.load(); // kept through a restart
        expect(again.swings.map((e) => (e.teeIn, e.teeDue)), [(1.5, true), (null, false), (1.5, true)]);
        mac.old = false;
        await sync.sendTees();
        expect(store.teesDue, isEmpty);
        expect(mac.tees, {s[0].sha256: 1.5, s[2].sha256: 1.5});
        await store.setTee([s[0]], null);
        await store.setTee([s[1], s[2]], 0);
        mac.calls.clear();
        await sync.sendTees();
        expect(mac.tees, {s[0].sha256: null, s[1].sha256: 0, s[2].sha256: 0});
        await sync.sendTees();
        expect(mac.calls, ['/api/phone/tees']); // nothing left
      } finally {
        await dir.delete(recursive: true);
      }
    },
  );

  test('sends every unsent swing once, marks where the Mac saved it, and a repeat sends nothing', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
    try {
      final store = await storeWith(dir, names);
      final mac = FakeMac();
      final sync = MacSync(store: store, api: () => mac);
      final r = await sync.send();
      expect((r.sent, r.already), (3, 0));
      expect(r.sessions, ['2026-11-30_7Iron_01']);
      expect(store.unsent, isEmpty);
      expect(store.swings.map((s) => s.mac.toString()), [
        '2026-11-30_7Iron_01 #1',
        '2026-11-30_7Iron_01 #2',
        '2026-11-30_7Iron_01 #3',
      ]);
      final c = mac.commits.single;
      expect((c['offset_ms'] as num).toDouble(), closeTo(5000, 50)); // the Mac's clock is 5 s ahead
      expect((c['swings'] as List).first['time_source'], 'club clock');
      expect((c['swings'] as List).first['club'], '7 Iron');
      // marks survive a restart of the app
      final again = SwingStore(dir);
      await again.load();
      expect(again.unsent, isEmpty);
      expect(again.swings.first.mac.toString(), '2026-11-30_7Iron_01 #1');
      // nothing left: no upload, no commit
      mac.calls.clear();
      final r2 = await MacSync(store: again, api: () => mac).send();
      expect((r2.sent, r2.already), (0, 0));
      expect(mac.calls, isEmpty);
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test(
    'record format 2 (0.6.0: a sensor restart at impact) is sent byte for byte like any swing',
    () async {
      final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
      try {
        final store = await storeWith(dir, ['v2_ball_closed', 'fault_gap']);
        final gap = store.swings.last;
        expect((await store.record(gap)).format, 2);
        expect(gap.ball, isNull); // 'unknown': neither a ball strike nor an air swing
        final mac = FakeMac();
        final r = await MacSync(store: store, api: () => mac).send();
        expect((r.sent, r.already), (2, 0));
        expect(store.unsent, isEmpty);
        expect(mac.saved[gap.sha256]?.toString(), '2026-11-30_7Iron_01 #2');
        final uploaded = mac.commits.single['swings'] as List;
        expect(uploaded.map((s) => s['sha256']), store.swings.map((s) => s.sha256));
        expect(recordHash(await store.bytes(gap)), gap.sha256);
      } finally {
        await dir.delete(recursive: true);
      }
    },
    skip: simAvailable && simRecord('fault_gap').existsSync()
        ? false
        : 'run `make -C firmware/swing_lab_v2/test test` first',
  );

  test('a dropped connection mid-upload: nothing marked; the next send finishes; the Mac\'s copy is known', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
    try {
      final store = await storeWith(dir, names);
      final mac = FakeMac()..failUploadNumber = 2;
      final sync = MacSync(store: store, api: () => mac);
      await expectLater(sync.send(), throwsA(isA<SocketException>()));
      expect(store.unsent.length, 3);
      expect(mac.saved, isEmpty);
      expect(sync.message, startsWith('Not sent'));
      final r = await sync.send();
      expect((r.sent, r.already), (3, 0));
      expect(mac.saved.length, 3);
      // the answer to a commit got lost: the Mac has them, the phone doesn't know -> "known", no second session
      for (final s in store.swings) {
        s.mac = null;
      }
      mac.calls.clear();
      final r3 = await sync.send();
      expect((r3.sent, r3.already), (0, 3));
      expect(mac.calls, isNot(contains('/api/phone/swings/upload')));
      expect(mac.sessions, 1);
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test('the Mac lost a staged record (409): those are sent again and the commit goes through', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
    try {
      final store = await storeWith(dir, names.take(2).toList());
      final mac = FakeMac()..loseStagedOnce = true;
      final r = await MacSync(store: store, api: () => mac).send();
      expect(r.sent, 2);
      expect(mac.commits.length, 2);
      expect(mac.uploads, 4);
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test('not paired: says so; a changed file on the phone is marked, not sent', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
    try {
      final store = await storeWith(dir, names.take(1).toList());
      await expectLater(MacSync(store: store, api: () => null).send(), throwsA(isA<MacSyncException>()));
      expect(await MacSync(store: store, api: () => null).sendQuietly(), isNull);
      File('${dir.path}/${store.swings.first.file}').writeAsBytesSync([1, 2, 3]);
      final r = await MacSync(store: store, api: () => FakeMac()).send(); // marked, not a blocker
      expect(r.refused, 1);
      expect(store.swings.first.macError, contains('changed'));
      expect(store.unsent, isEmpty);
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test('swings saved before hashes were kept get theirs on load', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
    try {
      final store = await storeWith(dir, names.take(1).toList());
      final h = store.swings.first.sha256;
      final idx = File('${dir.path}/index.json');
      final j = (jsonDecode(idx.readAsStringSync()) as List).cast<Map<String, dynamic>>();
      j.first.remove('sha256');
      idx.writeAsStringSync(jsonEncode(j));
      final again = SwingStore(dir);
      await again.load();
      expect(again.swings.first.sha256, h);
      expect(jsonDecode(idx.readAsStringSync()).first['sha256'], h);
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test('swings the Mac refuses are marked and not sent again; the rest go through', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
    try {
      final store = await storeWith(dir, names);
      final mac = FakeMac()
        ..refuseUpload.add(store.swings[0].sha256)
        ..refuseSave.add(store.swings[1].sha256);
      final r = await MacSync(store: store, api: () => mac).send();
      expect((r.sent, r.already, r.refused), (1, 0, 2));
      expect(r.describe(), contains('2 the Mac can'));
      expect(store.swings[0].macError, 'not a sound swing record');
      expect(store.swings[1].macError, contains('can\'t be read'));
      expect(store.swings[2].mac, isNotNull);
      expect(store.unsent, isEmpty);
      final again = SwingStore(dir);
      await again.load();
      expect(again.swings[0].macError, 'not a sound swing record');
      expect(again.unsent, isEmpty);
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test('deleted while sending: not saved on the Mac; a queued send asks again when its turn comes', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
    try {
      final store = await storeWith(dir, names);
      final mac = FakeMac();
      mac.uploadHook = (n) {
        if (n == 1) store.swings[1].deletedAt = DateTime.now(); // before its own upload
        if (n == 2) store.swings[0].deletedAt = DateTime.now(); // after its own upload
      };
      final sync = MacSync(store: store, api: () => mac);
      final first = sync.send();
      var wanted = true;
      final second = sync.send(wanted: () => wanted);
      wanted = false;
      expect((await first).sent, 1);
      expect(mac.saved.keys, [store.swings[2].sha256]);
      final calls = mac.calls.length;
      expect((await second).sent, 0);
      expect(mac.calls.length, calls);
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test('many unsent swings go in batches', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
    try {
      final store = await storeWith(dir, names);
      final mac = FakeMac();
      final r = await MacSync(store: store, api: () => mac, batchSize: 2).send();
      expect((r.sent, mac.commits.length), (3, 2));
      expect(r.sessions, ['2026-11-30_7Iron_01', '2026-11-30_7Iron_02']);
      expect(mac.calls.where((c) => c == '/api/phone/ping').length, 20); // one clock measurement
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test('store: same record kept once, a new record with a reused id kept too, a lost index entry recovered', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
    try {
      final store = await storeWith(dir, names.take(1).toList());
      final first = store.swings.single;
      first.mac = const MacPlace('2026-11-30_7Iron_01', 1);
      await store.save();
      final again = await store.add(await store.record(first), club: '7 Iron');
      expect(identical(again, first), isTrue);
      expect(store.swings.length, 1);
      // a different swing with the same club id (an erased club)
      final other = Uint8List.fromList(simRecord('v2_air_fast').readAsBytesSync());
      ByteData.sublistView(other).setUint32(8, first.id, Endian.little);
      ByteData.sublistView(other).setUint32(other.length - 4, crc32(other.sublist(0, other.length - 4)), Endian.little);
      final e2 = await store.add(SwingRecord.parse(other), club: '7 Iron');
      expect(store.swings.length, 2);
      expect(e2.file, isNot(first.file));
      expect(File('${dir.path}/${first.file}').readAsBytesSync(), await store.bytes(first));
      expect(recordHash(await store.bytes(first)), first.sha256);
      // the app killed between the record file and the index: taken back in on load
      final idx = File('${dir.path}/index.json');
      final j = (jsonDecode(idx.readAsStringSync()) as List)..removeLast();
      idx.writeAsStringSync(jsonEncode(j));
      final reloaded = SwingStore(dir);
      await reloaded.load();
      expect(reloaded.swings.length, 2);
      expect(reloaded.hasRecord(e2.sha256), isTrue);
      expect(reloaded.swings.first.mac.toString(), '2026-11-30_7Iron_01 #1');
      // saves at the same moment don't trip over each other
      await Future.wait([for (var i = 0; i < 10; i++) reloaded.save()]);
      final last = SwingStore(dir);
      await last.load();
      expect(last.swings.length, 2);
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test('a missing file on the phone is marked and the rest still go; refused swings can be retried', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
    try {
      final store = await storeWith(dir, names);
      File('${dir.path}/${store.swings[0].file}').deleteSync();
      final mac = FakeMac();
      final sync = MacSync(store: store, api: () => mac);
      final r = await sync.send();
      expect((r.sent, r.refused), (2, 1));
      expect(store.swings[0].macError, contains('missing'));
      expect(await sync.retryRefused(), 1);
      expect(store.unsent.length, 1);
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test('a record refused during the 409 re-upload is dropped from the commit', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_sync_');
    try {
      final store = await storeWith(dir, names.take(2).toList());
      final mac = FakeMac()..loseStagedOnce = true;
      final sync = MacSync(store: store, api: () => mac);
      final orig = mac.refuseUpload;
      mac.uploadHook = (n) {
        // refused only on the second try
        if (n == 3) {
          orig.add(store.swings[0].sha256);
        }
      };
      final r = await sync.send();
      expect((r.sent, r.refused), (1, 1));
      expect(store.swings[0].macError, isNotNull);
      expect(store.swings[1].mac, isNotNull);
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test('measureOffset takes the fastest third', () async {
    var t = 1000;
    final api = _Pings();
    final (off, rtt) = await measureOffset(api, pings: 6, nowMs: () => t += api.step);
    expect(rtt, lessThan(30));
    expect(off, closeTo(200, 20));
  });
}

/// Pings whose round trip alternates fast / slow; the Mac's clock is 200 ms ahead.
class _Pings implements MacApi {
  @override
  Future<MacReply> send(String path, File file, {String contentType = 'video/quicktime'}) => throw UnimplementedError();
  int step = 5, i = 0, last = 0;
  @override
  Future<MacReply> call(String path, {List<int>? body, String contentType = 'application/json'}) async {
    final t0 = int.parse(Uri.parse('/$path').queryParameters['t0']!);
    step = (i++).isEven ? 5 : 80;
    return MacReply(200, {'server_ms': t0 + step + 200});
  }
}
