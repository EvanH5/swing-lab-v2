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
