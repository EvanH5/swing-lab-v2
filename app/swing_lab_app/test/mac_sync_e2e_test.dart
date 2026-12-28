// End-to-end, phone half: board_sim -> ClubLink (fetch, save on the "phone", ack) -> MacSync -> the real Swing
// Lab server over HTTPS (pairing code, its local CA). Run by web/test/test_phone_sync_e2e.py, which starts the
// server and then compares what it saved with what logger/ble_logger.py saves for the same swings.
// Skipped unless that script sets SWINGLAB_E2E_URL / _CODE / _CA / _OUT.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:swing_lab_app/data/club_link.dart';
import 'package:swing_lab_app/data/clubs.dart';
import 'package:swing_lab_app/data/mac_sync.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/protocol/board.dart';

import 'club_link_test.dart' show until;
import 'sim_transport.dart';

final env = Platform.environment;
final ready = env['SWINGLAB_E2E_URL'] != null && simAvailable;

void main() {
  // no TestWidgetsFlutterBinding: it swaps every HttpClient for a fake that answers 400; this test needs the
  // real network (the local Swing Lab server)

  test(
    'board_sim -> phone -> Swing Lab on the Mac, twice',
    () async {
      final dir = await Directory.systemTemp.createTemp('swinglab_e2e_');
      final t = await SimTransport.start();
      try {
        for (final n in ['v2_ball_closed', 'v2_air_fast', 'v2_ball_tilted']) {
          await t.cmd('store ${simRecord(n).path}');
        }
        final store = SwingStore(dir);
        await store.load();
        final link = ClubLink(
          store: store,
          clubs: Clubs(current: '7 Iron'),
          retry: const Duration(milliseconds: 100),
          connector: () async {
            await t.connect(247);
            return (t as BoardTransport, 'board_sim', () async {}, Future<void>.delayed(const Duration(days: 1)));
          },
        );
        link.start();
        await until(() => store.swings.length == 3 && link.receiving == null, what: 'three swings on the phone');
        await link.stop(sleep: false);

        final pairing = await HttpMacApi.pair(
          env['SWINGLAB_E2E_URL']!,
          env['SWINGLAB_E2E_CODE']!,
          'E2E phone app',
          caPem: File(env['SWINGLAB_E2E_CA']!).readAsStringSync(),
        );
        final sync = MacSync(store: store, api: () => HttpMacApi.forPairing(pairing));
        final r1 = await sync.send();
        expect((r1.sent, r1.already, r1.refused), (3, 0, 0));
        expect(r1.sessions.length, 1);
        expect(store.unsent, isEmpty);
        final r2 = await sync.send(); // nothing left to send
        expect((r2.sent, r2.already), (0, 0));
        for (final s in store.swings) {
          s.mac = null; // the answer "got lost": the Mac knows them anyway
        }
        final r3 = await sync.send();
        expect((r3.sent, r3.already), (0, 3));
        expect(store.swings.map((s) => s.mac!.session).toSet(), {r1.sessions.single});

        File(env['SWINGLAB_E2E_OUT']!).writeAsStringSync(
          jsonEncode({
            'session': r1.sessions.single,
            'swings': [
              for (final s in store.swings)
                {
                  'rec_b64': base64Encode(File('${dir.path}/${s.file}').readAsBytesSync()),
                  'swing': s.mac!.swing,
                  ...commitItem(s),
                },
            ],
          }),
        );
      } finally {
        await t.close();
        await dir.delete(recursive: true);
      }
    },
    skip: ready ? false : 'run by web/test/test_phone_sync_e2e.py',
    timeout: const Timeout(Duration(minutes: 3)),
  );
}
