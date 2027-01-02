// Filming: which recordings are kept, cut where, and matched to which swing (filmer.dart), the clips on the phone
// (clips.dart), when the club met the ball (hitTime), sending the videos to the Mac, and the screens. The camera itself is
// native (ios/Runner/SlowMoCamera.swift) and can only be tried on an iPhone.
import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:swing_lab_app/camera/slowmo_camera.dart';
import 'package:swing_lab_app/data/clips.dart';
import 'package:swing_lab_app/data/club_link.dart';
import 'package:swing_lab_app/data/clubs.dart';
import 'package:swing_lab_app/data/filmer.dart';
import 'package:swing_lab_app/data/mac_sync.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/logic/days.dart';
import 'package:swing_lab_app/logic/goals.dart';
import 'package:swing_lab_app/main.dart';
import 'package:swing_lab_app/protocol/board.dart';
import 'package:swing_lab_app/protocol/record.dart';
import 'package:swing_lab_app/ui/pages/swing_page.dart';
import 'package:swing_lab_app/ui/shell.dart';
import 'package:swing_lab_app/ui/widgets.dart';
import 'package:video_player_platform_interface/video_player_platform_interface.dart';

import 'fake_camera.dart';

final foam = File('test/fixtures/printed_head_foam.rec').readAsBytesSync();

/// A club that is in whatever state the test puts it in.
class Club extends ClubLink {
  final _in = StreamController<Arrival>.broadcast(sync: true);
  Club(SwingStore store) : super(store: store, clubs: Clubs(), connector: () async => null) {
    state = LinkState.connected;
    say('idle');
  }
  @override
  Stream<Arrival> get arrivals => _in.stream;

  bool on = true;
  @override
  bool get running => on;

  /// The board: often only armed, then idle with a newer swing.
  void say(String s, {int uptime = 60000, int boot = 1, int newest = 0}) {
    final d = ByteData(32)
      ..setUint8(0, 1)
      ..setUint8(1, ['idle', 'armed', 'swinging', 'saving'].indexOf(s))
      ..setUint32(10, newest, Endian.little)
      ..setUint32(20, uptime, Endian.little)
      ..setUint32(24, boot, Endian.little);
    status = BoardStatus.parse(d.buffer.asUint8List());
    notifyListeners();
  }

  void bring(SwingEntry e, DateTime? hit, {bool fresh = true}) => _in.add((entry: e, hit: hit, fresh: fresh));
}

SwingEntry swing({String sha = 'a', String ball = 'yes', int id = 1}) => SwingEntry(
  id,
  DateTime(2026),
  'club clock',
  '7 Iron',
  {'v2_backswing_1ms': '900', 'v2_downswing_1ms': '300', 'v2_ball': ball},
  'swing_1.rec',
  sha256: sha * 64,
);

Future<void> soon([int ms = 60]) => Future<void>.delayed(Duration(milliseconds: ms));

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  late Directory dir;
  late FakeCamera cam;
  late Club club;
  late ClipStore clips;
  late Filmer f;

  Future<void> make({Duration patience = const Duration(milliseconds: 100)}) async {
    dir = Directory.systemTemp.createTempSync('swinglab_film_');
    addTearDown(() => dir.deleteSync(recursive: true));
    cam = FakeCamera();
    club = Club(SwingStore(dir));
    clips = ClipStore(Directory('${dir.path}/clips'));
    await clips.load();
    f = Filmer(
      camera: cam,
      link: club,
      clips: clips,
      tail: const Duration(milliseconds: 20),
      patience: patience,
      longPatience: const Duration(milliseconds: 1200),
    );
    await f.open();
  }

  List<String> takes() => clips.takes.listSync().map((x) => x.path).toList();
  DateTime inTake(double s) => cam.began.add(Duration(microseconds: (s * 1e6).round()));

  group('the club', () {
    test('an armed swing is filmed, cut round the hit, and the heard hit wins over the felt one', () async {
      await make();
      expect(f.state, FilmState.ready);
      club.say('armed');
      await soon();
      expect((f.state, f.byHand), (FilmState.filming, false));
      club.say('swinging');
      club.say('saving');
      await soon();
      expect(cam.log, ['open', 'start', 'stop']);
      expect(f.waiting, true);
      cam.sound = (at: 7.108, over: 40);
      club.bring(swing(), inTake(7));
      await soon();
      final c = cam.cuts.single;
      expect(cam.listened!.$1, closeTo(6.65 - clockLate, 1e-6));
      expect(cam.listened!.$2, closeTo(7.35 - clockLate, 1e-6));
      expect(c.start, closeTo(7.1 - 1.2 - Filmer.before, 1e-6)); // a still second before the takeaway
      expect(c.end, closeTo(7.1 + Filmer.after, 1e-6));
      expect(c.began, inTake(c.start)); // what the Mac files it by
      final v = clips.of(swing()).single;
      expect(v.hit, closeTo(1.2 + Filmer.before, 1e-6));
      expect((v.hitBy, v.view), ('sound', 'front'));
      expect(f.latest, v);
      expect([f.waiting, f.state], [false, FilmState.ready]);
      await soon(2300);
      expect(takes(), isEmpty); // once no other swing in it can come
    });

    test('an air swing, or no clear sound: the hit is the club\'s', () async {
      await make();
      for (final (s, sound) in [
        (swing(sha: 'b', ball: 'no'), (at: 7.1, over: 40.0)),
        (swing(sha: 'c'), (at: 7.1, over: 2.0)),
      ]) {
        cam.sound = sound;
        club.say('armed');
        await soon();
        club.say('saving');
        await soon();
        club.bring(s, inTake(7));
        await soon();
        final v = clips.of(s).single;
        expect([v.hitBy, v.hit], ['clock', closeTo(2.4, 1e-6)]);
        expect(cam.cuts.last.start + v.hit!, closeTo(7 - clockLate, 1e-6)); // less what the club's clock is late by
      }
    });

    test('a cancelled arming leaves nothing; a swing that never arrives keeps its last seconds', () async {
      await make();
      club.say('armed');
      await soon();
      club.say('idle');
      await soon();
      expect(takes(), hasLength(1));
      await soon(2300);
      expect([takes(), clips.all], [isEmpty, isEmpty]);
      club.say('armed');
      await soon();
      club.say('swinging');
      club.say('idle');
      await soon(2600);
      expect(clips.free.single.seconds, Filmer.loose);
      expect((cam.cuts.single.start, cam.cuts.single.end), (4.0, 10.0));
    });

    test('a lost connection keeps filming; two swings in a row each get their own', () async {
      await make();
      club.say('armed');
      await soon();
      club.state = LinkState.looking;
      club.say('idle');
      await soon();
      expect(f.state, FilmState.filming);
      club.state = LinkState.connected;
      club.say('saving');
      club.say('armed'); // again before the first recording has ended
      cam.began = inTake(30);
      await soon();
      expect(cam.log, ['open', 'start', 'stop', 'start']);
      final first = inTake(-30 + 6), second = inTake(5);
      club.say('saving');
      await soon();
      club.bring(swing(sha: 'd'), first);
      club.bring(swing(sha: 'e'), second);
      await soon();
      expect(clips.of(swing(sha: 'd')).single.began.isBefore(clips.of(swing(sha: 'e')).single.began), true);
      expect(clips.all, hasLength(2));
    });

    test('a swing from before isn\'t given to a recording it isn\'t in', () async {
      await make(patience: const Duration(minutes: 1));
      club.say('armed');
      await soon();
      club.bring(swing(sha: 'f'), inTake(-20));
      club.say('idle');
      await soon();
      expect([clips.all, takes().length], [isEmpty, 1]);
    });

    test('the camera closed at once: the swing just filmed is still saved when it comes', () async {
      await make();
      club.say('armed');
      await soon();
      club.say('saving');
      await f.close();
      expect(cam.log, ['open', 'start', 'stop', 'close']);
      club.bring(swing(), inTake(7));
      await soon();
      expect(clips.of(swing()), hasLength(1));
      club.say('armed'); // no camera, no filming
      await soon();
      expect(cam.log.last, 'close');
    });
  });

  group('whether a swing has its video', () {
    test('being made, saved, and none because the club was away or the screen closed', () async {
      await make();
      final a = swing();
      cam.began = DateTime.now().subtract(const Duration(seconds: 20)); // over before the times below
      club.say('armed');
      await soon();
      club.bring(a, inTake(1)); // before its recording has ended
      club.say('idle');
      expect(f.videoOf(a).$1, VideoState.saving);
      await soon();
      expect(f.videoOf(a).$1, VideoState.saved);

      club
        ..state = LinkState.looking
        ..say('idle');
      await soon(20);
      final away = DateTime.now();
      await soon(20);
      club
        ..state = LinkState.connected
        ..say('idle');
      club.bring(swing(sha: 'b'), away);
      expect(f.videoOf(swing(sha: 'b')).$1, VideoState.none);
      expect(f.videoOf(swing(sha: 'b')).$2, contains("wasn't connected"));

      club.bring(swing(sha: 'c'), DateTime.now());
      expect(f.videoOf(swing(sha: 'c')), (VideoState.none, 'Filming had not started yet.'));

      await f.close();
      await soon(20);
      final shut = DateTime.now();
      await soon(20);
      await f.open();
      club.bring(swing(sha: 'd'), shut);
      expect(f.videoOf(swing(sha: 'd')), (
        VideoState.none,
        'The filming screen was closed, or the camera was not running.',
      ));
    });

    test('a swing the club sends late still finds its recording', () async {
      await make();
      club.say('armed');
      await soon();
      club.say('idle'); // not a word about a swing
      await soon(1100); // long past the short patience
      club.bring(swing(), inTake(7));
      await soon();
      expect(f.videoOf(swing()).$1, VideoState.saved);
    });

    test('by hand with the club away; armed but stopped', () async {
      await make();
      await f.press();
      await f.press();
      club.bring(swing(), inTake(4));
      expect(f.videoOf(swing()), (VideoState.none, 'It was filmed by hand: look under Videos.'));
      club.say('armed');
      await soon();
      expect(f.missing, false);
      await f.press();
      expect(f.missing, true);
      club.say('idle');
      expect(f.missing, false);
    });

    test('a recording that is lost: the swing in it isn\'t waited for', () async {
      await make();
      club.say('armed');
      await soon();
      club.bring(swing(), inTake(3));
      expect(f.videoOf(swing()).$1, VideoState.saving);
      cam.said.add(const CameraEnded('a call', null));
      await soon();
      expect(f.videoOf(swing()).$1, VideoState.none);
    });
  });

  group('found in review', () {
    test('armed, then idle with a newer swing (the club says nothing while it swings): waits the long time', () async {
      await make();
      club.say('armed', newest: 4);
      await soon();
      club.say('idle', newest: 5);
      await soon(1100); // past the short patience
      expect([f.waiting, takes().length], [true, 1]);
      club.bring(swing(id: 5), null); // it can't say when: the only recording it swung in
      await soon();
      expect(clips.of(swing()), hasLength(1));
    });

    test('an older swing, or one from before a restart, doesn\'t take the new one\'s video', () async {
      await make();
      club.say('armed', newest: 4);
      await soon();
      club.say('idle', newest: 5);
      await soon();
      club.bring(swing(sha: 'b', id: 3), null);
      club.bring(swing(sha: 'c', id: 9), null, fresh: false);
      club.bring(swing(id: 5), inTake(7));
      await soon();
      expect(clips.all.single.swing, clipKey(swing()));
    });

    test('closed before the club has said that it swung', () async {
      await make();
      club.say('armed');
      await soon();
      await f.close();
      club.bring(swing(), inTake(7));
      await soon();
      expect(clips.of(swing()), hasLength(1));
    });

    test('two swings in one video by hand: each gets its own; one sent twice counts once', () async {
      await make();
      await f.press();
      cam.length = 40;
      club.say('armed');
      club.say('idle', newest: 1);
      club.bring(swing(), inTake(8));
      club.say('armed', newest: 1);
      await f.press();
      club.bring(swing(sha: 'b', id: 2), inTake(30));
      club.bring(swing(sha: 'b', id: 2), inTake(30));
      await soon();
      expect([for (final c in cam.cuts) c.end], [closeTo(9 - clockLate, 1e-6), closeTo(31 - clockLate, 1e-6)]);
      expect([clips.of(swing()).length, clips.of(swing(sha: 'b')).length, clips.free.length], [1, 1, 0]);
    });

    test('opened again at once: the camera runs and is heard', () async {
      await make();
      final closing = f.close();
      await f.open();
      await closing;
      expect(
        [cam.log, f.state],
        [
          ['open', 'close', 'open'],
          FilmState.ready,
        ],
      );
      cam.said.add(const CameraLevel(3, false));
      await soon();
      expect(f.level.value.roll, 3);
    });

    test('Done ends the filming; a full disk by hand doesn\'t stop the next arming', () async {
      await make();
      club.say('armed');
      await soon();
      club
        ..on = false
        ..state = LinkState.off
        ..say('armed');
      await soon();
      expect((cam.log.last, f.state), ('stop', FilmState.ready));
      club
        ..on = true
        ..state = LinkState.connected
        ..say('idle');
      await f.press();
      cam.said.add(const CameraEnded('the phone is full', 2));
      await soon();
      club.say('armed');
      await soon();
      expect(f.state, FilmState.filming);
    });

    test('lost while armed and never back: the whole recording is kept', () async {
      await make();
      club.say('armed');
      await soon();
      club.state = LinkState.looking;
      cam.said.add(const CameraEnded('the time is up', 40));
      await soon(2600);
      expect(clips.free.single.seconds, 40);
    });

    test('a cut that fails: once more, then the whole recording is the swing\'s video', () async {
      await make();
      cam.failCut = true;
      var none = false, came = false;
      f.addListener(() => none |= came && f.videoOf(swing()).$1 == VideoState.none);
      club.say('armed');
      await soon();
      club.say('saving');
      await soon();
      came = true;
      club.bring(swing(), inTake(7));
      await soon(2400);
      final v = clips.of(swing()).single;
      expect([v.seconds, v.hit, takes()], [10.0, closeTo(7 - clockLate, 1e-6), isEmpty]);
      expect(none, isFalse); // never called missing while it gets its second try
    });
  });

  test('by hand: start, stop, the whole of it, then only the moment', () async {
    await make();
    await f.press();
    expect((f.state, f.byHand), (FilmState.filming, true));
    cam.length = 20;
    cam.sound = (at: 12.008, over: 30);
    await f.press();
    await soon();
    final v = clips.free.single;
    expect([v.seconds, v.hit, v.hitBy], [20.0, closeTo(12, 1e-6), 'sound']);
    final n = await f.trim(v, 12.5);
    expect((n.seconds, n.hit, n.hitBy), (3.0, 2.0, 'player'));
    expect(clips.all, [n]);
    expect(File(clips.path(v)).existsSync(), false);
  });

  test('trouble: no permission, a phone call, no room for the clip', () async {
    await make();
    await f.close();
    cam.refuse = 'Swing Lab may not use the camera.';
    await f.open();
    expect((f.state, f.problem), (FilmState.problem, 'Swing Lab may not use the camera.'));
    cam.refuse = null;
    await f.open();
    expect((f.state, f.problem), (FilmState.ready, ''));
    await f.press();
    cam.said
      ..add(const CameraEnded('a call', null))
      ..add(const CameraRunning(false));
    await soon();
    expect([f.state, takes()], [FilmState.problem, isEmpty]);
    cam.said.add(const CameraRunning(true));
    await soon();
    expect(f.state, FilmState.ready);
    cam.failCut = true;
    await f.press();
    await f.press();
    await soon();
    expect(f.problem, contains('all of it was kept'));
    expect([clips.free.single.seconds, f.saving], [10.0, 0]);
  });

  test("a clip's mark: the clock's moves to where the Mac sees it, the player's and a sound's stay", () async {
    await make();
    Future<Clip> clip(String sha, String view, String by) async {
      final e = swing(sha: sha), at = DateTime(2026, 12, 31, 12, 0, sha.codeUnitAt(0));
      final c = Clip(Clip.nameFor(at, view, clipKey(e)), view, at, 3.4, swing: clipKey(e), hit: 2.4, hitBy: by);
      File(clips.path(c)).writeAsStringSync('clip');
      await clips.add(c);
      return c;
    }

    final old = await clip('a', 'behind', 'club'), heard = await clip('b', 'behind', 'sound');
    final own = await clip('c', 'behind', 'player');
    await clips.load();
    Clip now(Clip c) => clips.all.singleWhere((x) => x.file == c.file);
    expect([now(old).hitBy, now(old).hit], ['clock', closeTo(2.4 - clockLate, 1e-9)]); // marked by an older app
    await clips.save();
    await clips.load();
    expect(now(old).hit, closeTo(2.4 - clockLate, 1e-9)); // once only
    bool says(String sha, Map<String, Object?> j) => clips.seen(swing(sha: sha).sha256, j);
    expect(says('a', {'state': 'no', 'front_ms': 2301.5}), isFalse); // filmed from behind: that reading isn't for it
    expect(says('a', {'state': 'yes', 'contact_ms': 1100}), isFalse); // far off
    expect(says('a', {'state': 'yes', 'contact_ms': 2301.5}), isTrue);
    expect([now(old).hitBy, now(old).hit], ['picture', 2.3015]);
    expect(says('a', {'state': 'yes', 'contact_ms': 2301.5}), isFalse); // nothing new
    for (final c in [(heard, 'b'), (own, 'c')]) {
      expect(says(c.$2, {'state': 'yes', 'contact_ms': 2301.5}), isFalse);
      expect(now(c.$1).hit, 2.4);
    }
    final front = await clip('d', 'front', 'clock');
    expect(says('d', {'state': 'no', 'why': 'x', 'front_ms': 2298}), isTrue);
    expect(front.hit, 2.298);
  });

  test('clips: kept over a restart, found again without the index, gone with their swing', () async {
    await make();
    final e = swing();
    final c = Clip(
      Clip.nameFor(DateTime(2026, 12, 20), 'behind', clipKey(e)),
      'behind',
      DateTime(2026, 12, 20),
      3.4,
      swing: clipKey(e),
      hit: 2.4,
      hitBy: 'clock',
    );
    final d = Clip(Clip.nameFor(DateTime(2026, 12, 21), 'front', null), 'front', DateTime(2026, 12, 21), 9);
    for (final x in [c, d]) {
      File(clips.path(x)).writeAsStringSync('clip');
      await clips.add(x);
    }
    await Future.wait([clips.setHit(d, 4.5), clips.setHit(c, 2.5)]); // two saves at once
    File('${clips.takes.path}/left over.mov').writeAsStringSync('x');
    var again = ClipStore(clips.dir);
    await again.load();
    expect(again.takes.existsSync(), false);
    expect(
      [for (final x in again.all) (x.view, x.hit, x.hitBy, x.seconds)],
      [('front', 4.5, 'player', 9.0), ('behind', 2.5, 'player', 3.4)],
    );
    expect(again.of(e).single.began, DateTime(2026, 12, 20));
    File('${clips.dir.path}/index.json').writeAsStringSync('{broken');
    again = ClipStore(clips.dir);
    await again.load();
    expect((again.all.length, again.of(e).length, again.free.length), (2, 1, 1));
    again = ClipStore(clips.dir);
    await again.load(purged: [e.sha256]);
    expect(again.all.single.swing, null);
    expect(clips.dir.listSync().whereType<File>().where((x) => x.path.endsWith('.mov')), hasLength(1));
  });

  test('when the club met the ball, on this phone\'s clock', () async {
    final rec = SwingRecord.parse(foam), c = Club(SwingStore(Directory.systemTemp));
    c.say('idle', uptime: rec.uptimeMs + 5000, boot: rec.bootId);
    final hit = hitTime(rec, c.status!)!;
    final toEnd = rec.rows.last[0] / 1000 - double.parse(rec.values['v2_impact_ms']!);
    expect(toEnd, inInclusiveRange(100, 1500));
    expect(c.status!.readAt.difference(hit).inMicroseconds / 1000, closeTo(5000 + toEnd, 0.01));
    c.say('idle', uptime: rec.uptimeMs + 5000, boot: rec.bootId + 1); // it has restarted since
    expect(hitTime(rec, c.status!), null);
    c.say('idle', uptime: rec.uptimeMs + 5000, boot: rec.bootId);
    final zero = DateTime(2026, 12, 23); // a better pairing of the clocks than this Status
    expect(hitTime(rec, c.status!, zero)!.difference(zero).inMicroseconds / 1000, closeTo(rec.uptimeMs - toEnd, 0.01));
  });

  test('videos go to the Mac once their swing is there; a lost one again, a refused one not', () async {
    await make();
    final store = club.store, e = swing(), away = swing(sha: 'b');
    store.swings.addAll([e, away]);
    for (final (i, k) in [clipKey(e), clipKey(e), clipKey(away), null].indexed) {
      final c = Clip(
        Clip.nameFor(DateTime(2026, 12, 20, i), 'front', k),
        'front',
        DateTime(2026, 12, 20, i),
        3,
        swing: k,
      );
      File(clips.path(c)).writeAsStringSync('clip');
      await clips.add(c);
    }
    final mac = _Mac(), s = ClipSync(store: store, clips: clips, api: () => mac);
    expect(await s.send(), 0);
    e.mac = const MacPlace('2026-12-20_7Iron_01', 3);
    mac.failAt = 2;
    expect(await s.send(), 1);
    expect(s.message, contains('Videos not sent'));
    mac.failAt = null;
    mac.hangUp = clips.path(s.unsent.single.$1); // on one video: the next still goes
    final extra = Clip(
      'clip_1766300000000_front_${clipKey(e)}.mov',
      'front',
      DateTime(2026, 12, 22),
      3,
      swing: clipKey(e),
    );
    File(clips.path(extra)).writeAsStringSync('clip');
    await clips.add(extra);
    expect((await s.send(), extra.mac != null, s.unsent.length), (1, true, 1));
    mac.hangUp = null;
    expect(await s.send(), 1);
    expect(mac.got, hasLength(3));
    expect(Uri.parse(mac.got.first).queryParameters, containsPair('swing', '3'));
    expect(clips.of(e).map((c) => c.mac), everyElement('data/video/x/swing_03.mov'));
    away.mac = const MacPlace('gone', 1);
    mac.refuse = true;
    expect(await s.send(), 0);
    expect([clips.of(away).single.macError, s.unsent], ['unknown session', isEmpty]);
    expect(await s.retryRefused(), 1);
    expect(await s.send(wanted: () => false), 0);
    expect(s.unsent, hasLength(1));
  });

  test('what the iPhone says', () {
    final l = IPhoneCamera.eventOf({'kind': 'level', 'roll': 2, 'dark': true}) as CameraLevel;
    expect((l.roll, l.dark), (2.0, true));
    expect((IPhoneCamera.eventOf({'kind': 'ended', 'why': 'full', 'seconds': 3.5}) as CameraEnded).seconds, 3.5);
    expect(IPhoneCamera.eventOf({'kind': 'new'}), null);
  });

  testWidgets('no camera: no filming anywhere', (tester) async {
    final store = SwingStore(Directory.systemTemp.createTempSync('swinglab_film0_'));
    await tester.pumpWidget(
      SwingLabApp(
        model: AppModel(ClubLink(store: store, clubs: Clubs(), connector: () async => null), Prefs()),
      ),
    );
    expect(find.text('Film swings'), findsNothing);
    await tester.tap(find.text('Swings').last);
    await tester.pump();
    expect(find.text('Videos'), findsNothing);
  });

  testWidgets('the screens: filming, the videos, a swing\'s video with its curve', (tester) async {
    final player = VideoPlayerPlatform.instance = FakePlayer();
    tester.view.physicalSize = const Size(2532, 1170);
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    final turned = <Object?>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (c) async {
      if (c.method == 'SystemChrome.setPreferredOrientations') turned.add(c.arguments);
      return null;
    });
    await tester.runAsync(() async {
      await make();
      await f.close();
      await club.store.load();
      final e = await club.store.add(SwingRecord.parse(foam), club: '7 Iron', time: DateTime.now());
      final c = Clip(
        Clip.nameFor(DateTime.now(), 'front', clipKey(e)),
        'front',
        DateTime.now(),
        3,
        swing: clipKey(e),
        hit: 2,
        hitBy: 'clock',
      );
      File(clips.path(c)).writeAsStringSync('clip');
      await clips.add(c);
    });
    cam.log.clear();
    final m = AppModel(club, Prefs(), clips: clips, camera: cam);
    await tester.pumpWidget(SwingLabApp(model: m));

    /// Files are read and written on real time.
    Future<void> settle() async {
      for (var i = 0; i < 14; i++) {
        await tester.runAsync(() => soon(15));
        await tester.pump(const Duration(milliseconds: 60));
      }
    }

    await tester.ensureVisible(find.text('Film swings'));
    await tester.pump();
    await tester.tap(find.text('Film swings'));
    await settle();
    expect(turned.last, ['DeviceOrientation.landscapeRight', 'DeviceOrientation.landscapeLeft']);
    expect(find.text('Ready'), findsOneWidget);
    cam.said.add(const CameraLevel(4, true));
    await settle();
    expect(find.textContaining('Too dark for a sharp ball: more light. Tilted 4°.'), findsOneWidget);
    await tester.tap(find.text('Behind'));
    await tester.pump();
    expect(find.textContaining('On the target line behind the ball'), findsOneWidget);
    await tester.tap(find.text('Film'));
    await settle();
    expect(find.text('Filming'), findsOneWidget);
    await tester.tap(find.text('Stop'));
    await settle();
    expect(find.text('The video is saved.'), findsOneWidget);
    expect(clips.free.single.view, 'behind');
    await tester.tap(find.text('Close'));
    await settle();
    expect(turned.last, isEmpty);
    expect(cam.log, ['open', 'start', 'stop', 'close']);

    tester.view.physicalSize = const Size(1170, 7200);
    await tester.tap(find.text('Swings').last);
    await settle();
    await tester.tap(find.text('Videos'));
    await settle();
    expect(find.text('Without the club'), findsOneWidget);
    expect(find.text('Swing 1, 7 Iron'), findsOneWidget);
    await tester.tap(find.text('Without the club'));
    await settle();
    await tester.tap(find.text('Keep only this moment')); // 10 s long
    await settle();
    expect(clips.free.single.seconds, lessThan(4));
    await tester.tap(find.text('Delete video'));
    await settle();
    await tester.tap(find.text('Delete video').last);
    await settle();
    expect(clips.free, isEmpty);

    openSwing(tester.element(find.byType(Shell, skipOffstage: false)), m, numbered(club.store).last);
    await settle();
    expect(find.text('The video'), findsOneWidget);
    expect(find.text('At the hit'), findsOneWidget);
    expect(player.seeks.last, const Duration(seconds: 2));
    final curve = find.byWidgetPredicate((w) => w is SwingCurve && w.at != null);
    final before = tester.widget<SwingCurve>(curve);
    expect(before.at, before.impact);
    await tester.tap(find.bySemanticsLabel('One picture on'));
    await settle();
    expect(find.text('6 ms after the hit'), findsOneWidget); // the middle of the next picture
    expect(tester.widget<SwingCurve>(curve).at, closeTo(before.impact! + 6.25, 0.01));
    await tester.tap(find.text('This is the hit'));
    await settle();
    expect(find.text('At the hit'), findsOneWidget);
    expect(find.textContaining('The mark is where you put it.'), findsOneWidget);
    expect(clips.of(club.store.swings.single).single.hitBy, 'player');
    await tester.tap(find.text('Play slowly'));
    await settle();
    expect(player.speed, 1 / 8);
    await tester.tap(find.text('Pause'));
    await settle();
    await tester.pumpWidget(const SizedBox());
  });
}

class _Mac implements MacApi {
  final got = <String>[];
  int? failAt;
  bool refuse = false;
  String? hangUp;
  @override
  Future<MacReply> call(String path, {List<int>? body, String contentType = 'application/json'}) =>
      throw UnimplementedError();
  @override
  Future<MacReply> send(String path, File file, {String contentType = 'video/quicktime'}) async {
    if (got.length + 1 == failAt) throw const SocketException('gone');
    if (file.path == hangUp) throw const SocketException('reset');
    if (refuse) return const MacReply(400, {'error': 'unknown session'});
    got.add('/$path');
    return const MacReply(200, {'video': 'data/video/x/swing_03.mov', 'frames': 700});
  }
}
