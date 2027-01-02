// Every screen on a small phone and with the phone's text size turned up: an overflow fails the test by
// itself. In both looks, with the app's own letters.
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:swing_lab_app/data/clips.dart';
import 'package:swing_lab_app/data/club_link.dart';
import 'package:swing_lab_app/data/clubs.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/logic/goals.dart';
import 'package:swing_lab_app/logic/lab_tests.dart';
import 'package:swing_lab_app/main.dart';
import 'package:swing_lab_app/protocol/record.dart';
import 'package:swing_lab_app/logic/days.dart';
import 'package:swing_lab_app/ui/pages/day_page.dart';
import 'package:swing_lab_app/ui/pages/film_page.dart';
import 'package:swing_lab_app/ui/pages/lab_test_page.dart';
import 'package:swing_lab_app/ui/pages/swing_page.dart';
import 'package:swing_lab_app/ui/pages/videos_page.dart';
import 'package:swing_lab_app/ui/shell.dart';

import 'package:video_player_platform_interface/video_player_platform_interface.dart';

import 'fake_camera.dart';
import 'fonts.dart';
import 'sim_transport.dart';

AppModel model(SwingStore store) => AppModel(
  ClubLink(store: store, clubs: Clubs(), connector: () async => null),
  Prefs(),
  camera: FakeCamera(),
);

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));
  setUpAll(loadFonts);

  for (final look in ['light', 'dark']) {
    for (final (name, size, scale) in [
      ('a small phone', const Size(320, 568), 1.0),
      ('the largest text', const Size(390, 844), 3.0),
      ('a small phone with large text', const Size(320, 568), 3.0),
    ]) {
      testWidgets('every screen fits on $name, $look', (tester) async {
        // an overflow fails the test by itself
        tester.view.physicalSize = size;
        tester.view.devicePixelRatio = 1;
        tester.platformDispatcher.textScaleFactorTestValue = scale;
        addTearDown(tester.view.reset);
        addTearDown(tester.platformDispatcher.clearAllTestValues);
        final store = SwingStore(Directory.systemTemp.createTempSync('swinglab_w3_'));
        await tester.runAsync(() async {
          await store.load();
          await store.add(
            SwingRecord.parse(File('test/fixtures/printed_head_foam.rec').readAsBytesSync()),
            club: 'Approach Wedge',
            time: DateTime.now(),
          );
          final other = Uint8List.fromList(simRecord('v2_air_fast').readAsBytesSync());
          final gone = await store.add(SwingRecord.parse(other), club: 'Pitching Wedge', time: DateTime.now());
          await store.add(
            SwingRecord.parse(simRecord('v2_ball_tilted').readAsBytesSync()),
            club: 'Pitching Wedge',
            time: DateTime.now().subtract(const Duration(days: 1)),
          ); // two clubs, two days: the filters show
          await store.delete(gone);
        });
        final m = model(store);
        m.prefs.appearance = look;
        VideoPlayerPlatform.instance = FakePlayer();
        await tester.runAsync(() async {
          await m.clips.load();
          for (final k in [clipKey(numbered(store).last.e), null]) {
            final c = Clip(Clip.nameFor(DateTime.now(), 'behind', k), 'behind', DateTime.now(), 9, swing: k, hit: 2);
            File(m.clips.path(c)).writeAsStringSync('clip');
            await m.clips.add(c);
          }
        });
        await tester.runAsync(() async {
          // a test day with a swing in every state: scored, waiting for its reading, in no test
          await m.lab.load();
          await m.lab.begin(now: DateTime.now().subtract(const Duration(days: 2)));
          final all = store.swings.where((e) => e.deletedAt == null).toList();
          await m.lab.put(all[0], labTest('foam')!);
          await m.lab.setReading(m.lab.run!.swings.last, {'toe': 4, 'high': -3});
          await m.lab.start(labTest('foam')!);
        });
        await tester.pumpWidget(SwingLabApp(model: m));
        for (var i = 0; i < 5; i++) {
          await tester.runAsync(
            () => Future<void>.delayed(const Duration(milliseconds: 80)),
          ); // the contact is worked out
          await tester.pump(const Duration(milliseconds: 100));
        }
        Future<void> scroll() async {
          for (var i = 0; i < 8; i++) {
            await tester.drag(find.byType(ListView).last, const Offset(0, -400), warnIfMissed: false);
            await tester.pumpAndSettle();
          }
        }

        await scroll();
        for (final tab in ['Swings', 'Progress', 'Lab', 'Club']) {
          await tester.tap(find.text(tab).last);
          await tester.pumpAndSettle();
          await scroll();
        }
        for (final x in labTests) {
          openTest(tester.element(find.byType(Shell)), m, x);
          await tester.pumpAndSettle();
          await scroll();
          await tester.tap(find.byType(BackButton));
          await tester.pumpAndSettle();
        }
        await tester.tap(find.byTooltip('Settings'));
        await tester.pumpAndSettle();
        await scroll();
        await tester.dragUntilVisible(
          find.text('Recently deleted (1)'),
          find.byType(ListView).last,
          const Offset(0, 200),
        );
        await tester.pumpAndSettle();
        await tester.tap(find.text('Recently deleted (1)'));
        await tester.pumpAndSettle();
        expect(find.text('Restore'), findsOneWidget);
        await tester.tap(find.byType(BackButton));
        await tester.pumpAndSettle();
        await tester.tap(find.byType(BackButton));
        await tester.pumpAndSettle();
        openVideos(tester.element(find.byType(Shell)), m);
        await tester.pumpAndSettle();
        await tester.dragUntilVisible(find.text('Without the club'), find.byType(ListView).last, const Offset(0, -100));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Without the club'));
        await tester.pumpAndSettle();
        await scroll();
        for (var i = 0; i < 2; i++) {
          await tester.tap(find.byType(BackButton));
          await tester.pumpAndSettle();
        }
        tester.view.physicalSize = Size(size.height, size.width); // filming is with the phone on its side
        openFilm(tester.element(find.byType(Shell)), m);
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('film-state')), findsOneWidget);
        await tester.tap(find.text('Close'));
        await tester.pump(); // the screen turns back with the page
        tester.view.physicalSize = size;
        await tester.pumpAndSettle();
        openDay(tester.element(find.byType(Shell)), m, dayKey(DateTime.now()));
        await tester.pumpAndSettle();
        await scroll();
        await tester.tap(find.byType(BackButton));
        await tester.pumpAndSettle();
        openSwing(tester.element(find.byType(Shell)), m, numbered(m.link.store).last);
        await tester.pump();
        for (var i = 0; i < 15; i++) {
          // the record is read from disk, and the club followed through it
          await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 60)));
          await tester.pump(const Duration(milliseconds: 500));
        }
        await scroll();
        await scroll(); // the longest page
        await tester.dragUntilVisible(find.text('Swing details'), find.byType(ListView).last, const Offset(0, 100));
        await tester.tap(find.text('Swing details'));
        await tester.pump(const Duration(milliseconds: 300));
        await scroll();
        await tester.tap(find.text('Club and note'));
        await tester.pumpAndSettle();
        expect(find.text('Cancel'), findsOneWidget);
        await tester.runAsync(m.lab.pause); // ends its half hour of screen time
      }, skip: !simAvailable);
    }
  }
}
