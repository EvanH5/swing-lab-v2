// ClubLink (connect, clock, club settings, fetch + save + ack, new swings, arm, sleep) against board_sim.
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:swing_lab_app/data/club_link.dart';
import 'package:swing_lab_app/data/clubs.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/protocol/board.dart';

import 'sim_transport.dart';

Future<void> until(bool Function() ok, {Duration timeout = const Duration(seconds: 20), String what = ''}) async {
  final end = DateTime.now().add(timeout);
  while (!ok()) {
    if (DateTime.now().isAfter(end)) throw StateError('timed out: $what');
    await Future<void>.delayed(const Duration(milliseconds: 50));
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  SharedPreferences.setMockInitialValues({});

  test('a new connection starts without the last one\'s Status (the Lab goes by the club\'s newest swing)', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_app_');
    final t = await SimTransport.start();
    try {
      final store = SwingStore(dir);
      await store.load();
      final link = ClubLink(
        store: store,
        clubs: Clubs(),
        connector: () async {
          await t.connect(247);
          return (t as BoardTransport, 'board_sim', () async {}, Future<void>.delayed(const Duration(days: 1)));
        },
      );
      link.start();
      await until(() => link.status != null, what: 'the first Status');
      final old = link.status;
      await link.stop(sleep: false);
      var stale = false;
      link.addListener(() => stale |= link.state == LinkState.connected && identical(link.status, old));
      link.start();
      await until(() => link.status != null && !identical(link.status, old), what: 'a new Status');
      expect(stale, false);
      await link.stop(sleep: false);
    } finally {
      await t.close();
      await dir.delete(recursive: true);
    }
  }, skip: !simAvailable);

  test(
    'ClubLink in a Lab test: armed for as long as the test wants, and asked something so that it stays awake',
    () async {
      final dir = await Directory.systemTemp.createTemp('swinglab_app_');
      final t = await SimTransport.start();
      try {
        final store = SwingStore(dir);
        await store.load();
        final link = ClubLink(
          store: store,
          clubs: Clubs(armTimeoutS: 60),
          nudge: const Duration(milliseconds: 200),
          connector: () async {
            await t.connect(247);
            return (t as BoardTransport, 'board_sim', () async {}, Future<void>.delayed(const Duration(days: 1)));
          },
        );
        int? armedFor() {
          final set = t.writes.where((w) => w.startsWith('06')).lastOrNull;
          if (set == null) return null;
          final b = Uint8List.fromList([
            for (var i = 2; i < set.length; i += 2) int.parse(set.substring(i, i + 2), radix: 16),
          ]);
          return ByteData.sublistView(b).getUint16(44, Endian.little);
        }

        int asked() => t.writes.where((w) => w.startsWith('07')).length;
        link.start();
        await until(() => armedFor() == 60, what: 'the player\'s own setting');
        link.armFor = 180;
        await until(() => armedFor() == 180, what: 'the test\'s');
        link.armFor = null;
        await until(() => armedFor() == 60, what: 'the player\'s own again');
        final before = asked();
        await Future<void>.delayed(const Duration(milliseconds: 1500));
        expect(asked(), before); // not in a test: the club may sleep
        link.awakeUntil = DateTime.now().add(const Duration(minutes: 1));
        await until(() => asked() >= before + 2, what: 'asked again and again');
        await link.stop();
      } finally {
        await t.close();
        await dir.delete(recursive: true);
      }
    },
    skip: !simAvailable,
  );

  test('the tee height a swing gets is the one set when it was made', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_app_');
    final link = ClubLink(store: SwingStore(dir), clubs: Clubs(), connector: () async => null);
    final early = DateTime.now().subtract(const Duration(hours: 1));
    await link.setTee(1.5);
    await Future<void>.delayed(const Duration(milliseconds: 20));
    final between = DateTime.now();
    await Future<void>.delayed(const Duration(milliseconds: 20));
    await link.setTee(0);
    final c = await Clubs.load(), later = DateTime.now().add(const Duration(days: 3)); // kept until it is changed
    expect(
      [
        for (final t in [early, between, later, null]) c.teeAt(t),
      ],
      [null, 1.5, 0, null],
    );
    expect(c.teeIn, 0);
    await expectLater(link.setTee(double.nan), throwsA(anything)); // can't be saved: not kept either
    expect(link.clubs.teeIn, 0);
    for (var i = 0; i < 30; i++) {
      await link.setTee(1);
    }
    expect(link.clubs.tees.length, 20);
    SharedPreferences.setMockInitialValues({});
    await dir.delete(recursive: true);
  });

  test('ClubLink: two stored swings fetched and saved on the phone, settings sent, a new swing, arm, sleep', () async {
    final dir = await Directory.systemTemp.createTemp('swinglab_app_');
    final t = await SimTransport.start();
    try {
      await t.cmd('store ${simRecord('v2_ball_closed').path}');
      await t.cmd('store ${simRecord('v2_air_fast').path}');
      final store = SwingStore(dir)..load();
      await store.load();
      final clubs = Clubs(
        current: '7 Iron',
        own: {
          '7iron': {'length_in': 36.0},
        },
        handsIn: 4,
        armTimeoutS: 90,
        tees: [(since: DateTime.now().subtract(const Duration(days: 3650)), inches: 1.4)],
      );
      var connects = 0;
      final link = ClubLink(
        store: store,
        clubs: clubs,
        retry: const Duration(milliseconds: 100),
        connector: () async {
          connects++;
          await t.connect(247);
          return (t as BoardTransport, 'board_sim', () async {}, Future<void>.delayed(const Duration(days: 1)));
        },
      );
      link.start();
      await until(() => store.swings.length == 2 && link.receiving == null, what: 'two stored swings');
      expect(link.state, LinkState.connected);
      expect(store.swings.map((s) => s.id), [1, 2]);
      expect(store.swings.map((s) => s.teeIn), [1.4, 1.4]);
      expect(File('${dir.path}/swing_1.rec').existsSync(), true);
      expect(store.swings.first.tempoRatio, isNotNull);
      // the settings the club got: hands to face (36 - 4) in, the club's name, the arm timeout
      final set = t.writes.firstWhere((w) => w.startsWith('06'));
      final b = ByteData.sublistView(
        Uint8List.fromList([for (var i = 2; i < set.length; i += 2) int.parse(set.substring(i, i + 2), radix: 16)]),
      );
      expect(b.getFloat32(4, Endian.little), closeTo(32 * 0.0254, 1e-5));
      expect(b.getUint16(44, Endian.little), 90);
      expect(String.fromCharCodes(Uint8List.sublistView(b, 28, 34)), '7 Iron');
      // both acknowledged on the club
      final st = BoardStatus.parse(await t.readStatus()); // (a second BoardClient would take the notifications)
      expect(st.unsent, 0);
      // a new swing while connected arrives and is saved
      await t.cmd('ms 4000');
      await t.cmd('store ${simRecord('v2_ball_tilted').path}');
      await t.cmd('pump');
      await until(() => store.swings.length == 3, what: 'the new swing');
      expect(link.latest!.id, 3);
      expect(link.latest!.teeIn, 1.4);
      // a new club: its settings are sent again (Pitching Wedge typical 35.75 in)
      final before = t.writes.where((w) => w.startsWith('06')).length;
      await link.setClub('Pitching Wedge');
      await until(() => t.writes.where((w) => w.startsWith('06')).length > before, what: 'settings for the new club');
      // 0.6.0: a club change while armed (busy) isn't lost: the settings go once the club is idle again
      await t.cmd('state 1');
      await t.cmd('pump');
      await until(() => link.status?.busy == true, what: 'busy while armed');
      await link.setClub('Driver');
      await Future<void>.delayed(const Duration(milliseconds: 1500));
      final armedWrites = t.writes.length;
      await t.cmd('state 0');
      await t.cmd('pump');
      await until(
        () => t.writes.skip(armedWrites).any((w) => w.startsWith('06') && w.contains('447269766572')),
        what: 'Driver settings after the arming',
      ); // 'Driver' in hex
      // Done: the club is told to sleep
      await link.stop();
      expect(link.slept, true);
      expect(t.writes.last, '0c');
      expect(connects, 1);
      // the phone keeps the swings across restarts
      final again = SwingStore(dir);
      await again.load();
      expect(again.list.map((s) => s.id), [3, 2, 1]);
      expect((await again.record(again.list.last)).swingId, 1);
    } finally {
      await t.close();
      await dir.delete(recursive: true);
    }
  }, skip: simAvailable ? false : 'run `make -C firmware/swing_lab_v2/test test` first');
}
