// "The path" on a swing's page as the Mac's reading of the swing's video comes in (lib/ui/path_view.dart PathOne).
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:swing_lab_app/data/club_link.dart';
import 'package:swing_lab_app/data/clubs.dart';
import 'package:swing_lab_app/data/mac_sync.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/logic/goals.dart';
import 'package:swing_lab_app/protocol/record.dart';
import 'package:swing_lab_app/ui/path_view.dart';
import 'package:swing_lab_app/ui/shell.dart';
import 'package:swing_lab_app/ui/tokens.dart';

class _Mac implements MacApi {
  Map<String, Object?> says = {};
  int asked = 0;
  @override
  Future<MacReply> call(String path, {List<int>? body, String contentType = 'application/json'}) async {
    if (path != 'api/phone/paths') return const MacReply(403, {'error': 'refused'});
    asked++;
    final some = (jsonDecode(utf8.decode(body!)) as Map)['sha256'] as List;
    return MacReply(200, {
      'ok': true,
      'paths': {
        for (final h in some) h: says[h] ?? {'state': 'none'},
      },
    });
  }

  @override
  Future<MacReply> send(String path, File file, {String contentType = ''}) async => const MacReply(403, {});
}

void main() {
  testWidgets('no video there, then it is being read, then its path; and the next swing never shows this one', (
    tester,
  ) async {
    final mac = _Mac();
    final (m, a, b) = (await tester.runAsync(() async {
      final store = SwingStore(Directory.systemTemp.createTempSync('swinglab_path_'));
      await store.load();
      for (final f in ['printed_head_plastic_missed', 'printed_head_foam']) {
        final e = await store.add(
          SwingRecord.parse(File('test/fixtures/$f.rec').readAsBytesSync()),
          club: '7 Iron',
          time: DateTime.now(),
        );
        e.mac = MacPlace('2027-01-02_7Iron_01', store.swings.length);
      }
      final link = ClubLink(store: store, clubs: Clubs(), connector: () async => null);
      return (AppModel(link, Prefs(), api: () => mac), store.swings[0], store.swings[1]);
    }))!;
    Widget page(SwingEntry e) => MaterialApp(
      theme: swingTheme(Brightness.light),
      home: Scaffold(
        body: ListView(
          children: [PathOne(model: m, swing: e)],
        ),
      ),
    );
    Future<void> until(Finder f) async {
      for (var i = 0; i < 80 && f.evaluate().isEmpty; i++) {
        await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 100)));
        await tester.pump();
      }
      expect(f, findsOneWidget);
    }

    await tester.pumpWidget(page(a));
    await until(find.textContaining('Estimates:'));
    expect(find.textContaining('from the video'), findsNothing);
    final once = mac.asked;
    await tester.pump(const Duration(seconds: 30));
    expect(mac.asked, once); // no video there: not asked again

    // its clip gets there with another send, which asks for the paths
    mac.says = {
      a.sha256: {'state': 'reading'},
    };
    await tester.runAsync(() => m.sync.askPaths());
    await until(find.textContaining('is reading the video'));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 100)));
    mac.says = {
      a.sha256: {'state': 'yes', 'path_deg': -4.0, 'error_deg': 1.0},
    };
    // the page asks by itself, 5 s on (by the real clock: it was told outside the test's own)
    await until(find.text('swing path, out to in, from the video'));
    expect(find.textContaining('is reading the video'), findsNothing);

    await tester.pumpWidget(page(b)); // the arrows: another swing in the same place
    expect(find.textContaining('from the video'), findsNothing);
    expect(find.text('Working out the path…'), findsOneWidget);

    // closed while the Mac is reading: nothing goes on
    mac.says = {
      b.sha256: {'state': 'reading'},
    };
    await tester.runAsync(() => m.sync.askPaths());
    await tester.pumpWidget(const SizedBox());
    final last = mac.asked;
    await tester.runAsync(() => Future<void>.delayed(const Duration(seconds: 6)));
    expect(mac.asked, last);
  });
}
