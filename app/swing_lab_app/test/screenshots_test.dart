// Pictures of every page at iPhone size in both looks, for checking them against the Swing Lab website. Only when asked:
//   SWINGLAB_SHOTS=<folder> flutter test test/screenshots_test.dart
// SWINGLAB_RECS=<folder of .rec files> uses those swings (over several days and clubs) instead of the three simulated ones;
// SWINGLAB_SHOT_HEIGHT=2400 shows more of each page than a phone does.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';
import 'package:flutter/rendering.dart' show OffsetLayer;
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:swing_lab_app/data/club_link.dart';
import 'package:swing_lab_app/data/clubs.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/logic/days.dart';
import 'package:swing_lab_app/logic/goals.dart';
import 'package:swing_lab_app/main.dart';
import 'package:swing_lab_app/protocol/record.dart';
import 'package:swing_lab_app/ui/pages/day_page.dart';
import 'package:swing_lab_app/ui/pages/settings_page.dart';
import 'package:swing_lab_app/ui/pages/swing_page.dart';
import 'package:swing_lab_app/ui/shell.dart';

import 'fonts.dart';
import 'sim_transport.dart';

final _env = Platform.environment;
final out = _env['SWINGLAB_SHOTS'], recs = _env['SWINGLAB_RECS'];
final height = double.parse(_env['SWINGLAB_SHOT_HEIGHT'] ?? '844');

/// The simulated records all carry the same swing id: give each its own (as a real club does).
Uint8List withId(Uint8List b, int id) {
  final c = Uint8List.fromList(b), d = ByteData.sublistView(c);
  d.setUint32(8, id, Endian.little);
  d.setUint32(c.length - 4, crc32(c, c.length - 4), Endian.little);
  return c;
}

/// How many days ago each swing was: the last twelve today, the others in practices of eight, about twice a week.
int _daysAgo(int fromLast) => fromLast < 12 ? 0 : const [3, 8, 15, 24, 31, 45][((fromLast - 12) ~/ 8).clamp(0, 5)];

void main() {
  setUpAll(loadFonts);

  for (final dark in [false, true]) {
    testWidgets('screenshots ${dark ? 'dark' : 'light'}', (tester) async {
      debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
      SharedPreferences.setMockInitialValues({});
      final size = Size(1170, height * 3);
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 3;
      tester.view.padding = const FakeViewPadding(top: 47 * 3, bottom: 34 * 3); // the notch and the home bar
      tester.platformDispatcher.platformBrightnessTestValue = dark ? Brightness.dark : Brightness.light;
      final store = SwingStore(Directory.systemTemp.createTempSync('swinglab_shots_'));
      await tester.runAsync(() async {
        await store.load();
        final files = recs == null
            ? [
                for (final n in ['v2_ball_closed', 'v2_air_fast', 'v2_ball_tilted']) simRecord(n),
              ]
            : (Directory(recs!).listSync().whereType<File>().where((f) => f.path.endsWith('.rec')).toList()
                ..sort((a, b) => a.path.compareTo(b.path)));
        final now = DateTime.now();
        for (final (i, f) in files.indexed) {
          final left = files.length - 1 - i, days = _daysAgo(left);
          await store.add(
            SwingRecord.parse(withId(f.readAsBytesSync(), 11 + i)),
            club: days == 8 ? 'Pitching Wedge' : '7 Iron',
            time: DateTime(now.year, now.month, now.day - days, now.hour, now.minute - 2 * left),
          );
        }
      });
      final m = AppModel(ClubLink(store: store, clubs: Clubs(), connector: () async => null), Prefs());

      /// Pictures decode, recordings are read and the contacts worked out on real time, not the test's.
      Future<void> settle() async {
        for (var i = 0; i < 6; i++) {
          await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 150)));
          await tester.pump(const Duration(milliseconds: 200));
        }
      }

      Future<void> shot(String name) async {
        await settle();
        await tester.runAsync(() async {
          final layer = tester.binding.renderViews.first.debugLayer! as OffsetLayer; // the root: DPR already applied
          final img = await layer.toImage(Offset.zero & size);
          final png = await img.toByteData(format: ui.ImageByteFormat.png);
          File('$out/${dark ? 'dark' : 'light'}_$name.png').writeAsBytesSync(png!.buffer.asUint8List());
        });
      }

      await tester.pumpWidget(SwingLabApp(model: m));
      final ctx = tester.element(find.byType(Shell)), nav = Navigator.of(ctx);
      Future<void> page(String name, VoidCallback open) async {
        open();
        await tester.pump();
        await shot(name);
        nav.pop();
        await settle();
      }

      await shot('1_today');
      for (final (i, tab) in ['Swings', 'Progress', 'Club'].indexed) {
        await tester.tap(find.text(tab).last);
        await shot('${i + 2}_${tab.toLowerCase()}');
      }
      await page('5_day', () => openDay(ctx, m, dayKey(DateTime.now())));
      await page('6_swing', () => openSwing(ctx, m, numbered(store).last));
      await page('7_settings', () => nav.push(MaterialPageRoute(builder: (_) => SettingsPage(model: m))));
      debugDefaultTargetPlatformOverride = null;
      tester.view.reset();
    }, skip: out == null || (recs == null && !simAvailable));
  }
}
