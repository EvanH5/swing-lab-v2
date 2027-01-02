// Going through the Lab on the phone as on the test day: start a test, a swing comes in, type the reading, mark a foam
// ball, stop for a loose bolt, send it all. With SWINGLAB_SHOTS=<folder> each step is also saved as a picture (light, at
// iPhone size); SWINGLAB_RECS as in screenshots_test.dart.
import 'dart:async';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';
import 'package:flutter/rendering.dart' show OffsetLayer;
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:swing_lab_app/camera/slowmo_camera.dart';
import 'package:swing_lab_app/data/clips.dart';
import 'package:swing_lab_app/data/club_link.dart';
import 'package:swing_lab_app/data/clubs.dart';
import 'package:swing_lab_app/data/mac_sync.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/logic/goals.dart';
import 'package:swing_lab_app/logic/lab_tests.dart';
import 'package:swing_lab_app/main.dart';
import 'package:swing_lab_app/protocol/board.dart';
import 'package:swing_lab_app/protocol/record.dart';
import 'package:swing_lab_app/ui/face_map.dart';
import 'package:swing_lab_app/ui/shell.dart';
import 'package:swing_lab_app/ui/widgets.dart';
import 'package:video_player_platform_interface/video_player_platform_interface.dart';

import 'fake_camera.dart';
import 'fonts.dart';
import 'lab_test.dart' show withId;
import 'mac_sync_test.dart' show FakeMac;
import 'sim_transport.dart';

final out = Platform.environment['SWINGLAB_SHOTS'], recs = Platform.environment['SWINGLAB_RECS'];

/// A Mac that takes the test sheet as well.
class LabMac extends FakeMac {
  int sheets = 0;
  @override
  Future<MacReply> call(String path, {List<int>? body, String contentType = 'application/json'}) async {
    if (path != 'api/phone/tests') return super.call(path, body: body, contentType: contentType);
    sheets++;
    return const MacReply(200, {'ok': true, 'missing': 0, 'setup': true});
  }
}

BoardStatus status(int state, {int newest = 0, int unsent = 0}) {
  final d = ByteData(32)
    ..setUint8(0, 1)
    ..setUint8(1, state)
    ..setUint8(2, 86)
    ..setUint8(3, 4)
    ..setUint16(4, 4050, Endian.little)
    ..setUint16(8, unsent, Endian.little)
    ..setUint32(10, newest, Endian.little)
    ..setInt16(18, 215, Endian.little);
  return BoardStatus.parse(d.buffer.asUint8List());
}

void main() {
  setUpAll(loadFonts);
  testWidgets('the test day, from the first test to the Mac', (tester) async {
    debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
    SharedPreferences.setMockInitialValues({});
    VideoPlayerPlatform.instance = FakePlayer();
    void upright() {
      tester.view.physicalSize = const Size(1179, 2556);
      tester.view.devicePixelRatio = 3;
      tester.view.padding = const FakeViewPadding(top: 47 * 3, bottom: 34 * 3);
    }

    upright();
    addTearDown(tester.view.reset);
    final store = SwingStore(Directory.systemTemp.createTempSync('swinglab_day_'));
    final clips = ClipStore(Directory('${store.dir.path}/clips')), cam = FakeCamera(), mac = LabMac();
    await tester.runAsync(() async {
      await store.load();
      await clips.load();
    });
    final link = ClubLink(store: store, clubs: Clubs(), connector: () => Completer<Never>().future);
    final m = AppModel(
      link,
      Prefs(),
      pairing: const MacPairing('https://mac.local:8767/', 'x', '', 'iPhone'),
      api: () => mac,
      clips: clips,
      camera: cam,
    );
    await tester.runAsync(m.lab.load);

    Future<void> settle([int n = 8]) async {
      for (var i = 0; i < n; i++) {
        await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 25)));
        await tester.pump(const Duration(milliseconds: 250));
      }
    }

    Future<void> shot(String name) async {
      await settle();
      if (out == null) return;
      await tester.runAsync(() async {
        final layer = tester.binding.renderViews.first.debugLayer! as OffsetLayer;
        final img = await layer.toImage(Offset.zero & tester.view.physicalSize);
        final png = await img.toByteData(format: ui.ImageByteFormat.png);
        File('$out/$name.png').writeAsBytesSync(png!.buffer.asUint8List());
      });
    }

    var id = 0;
    final files = recs == null
        ? [
            for (final n in ['v2_ball_closed', 'v2_ball_tilted']) simRecord(n),
          ]
        : (Directory(recs!).listSync().whereType<File>().where((f) => f.path.endsWith('.rec')).toList()
            ..sort((a, b) => a.path.compareTo(b.path)));
    Future<void> swing(File f, {int later = 0}) async {
      id++;
      await tester.runAsync(
        () => store.add(
          SwingRecord.parse(withId(f, id)),
          club: '7 Iron',
          time: DateTime.now().add(Duration(seconds: later)),
          timeSource: 'club clock',
        ),
      );
      link.status = status(0, newest: id);
      link.notifyListeners(); // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
      await settle();
    }

    void club(int state) {
      link.state = LinkState.connected;
      link.status = status(state, newest: id);
      link.notifyListeners(); // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
    }

    // (a text field scrolls too: the page's own list)
    final list = find.descendant(of: find.byType(ListView).last, matching: find.byType(Scrollable)).first;

    Future<void> top() async {
      await tester.drag(find.byType(ListView).last, const Offset(0, 5000));
      await settle(2);
    }

    Future<void> tap(String text) async {
      if (find.text(text).evaluate().isEmpty) await top(); // the list only keeps what is near
      if (find.text(text).evaluate().isEmpty) {
        await tester.scrollUntilVisible(find.text(text), 250, scrollable: list);
      }
      final f = find.text(text).last;
      unawaited(Scrollable.ensureVisible(tester.element(f), alignment: 0.5));
      await settle(2);
      await tester.tap(f);
      await settle();
    }

    Future<void> go(String test) async {
      await top();
      final f = find.textContaining('$test\n').last;
      unawaited(Scrollable.ensureVisible(tester.element(f), alignment: 0.5));
      await settle(2);
      await tester.tap(f);
      await settle();
    }

    final air = recs == null ? simRecord('v2_air_fast') : files.first;
    await tester.pumpWidget(SwingLabApp(model: m));
    await tap('Lab');
    await shot('01_lab');

    // --- first swings
    await go('First swings');
    await shot('02_first_before');
    await tap('Start this test');
    expect(m.lab.active!.id, 'first');
    expect(link.running, true);
    await shot('03_first_looking');
    club(0);
    await shot('04_first_ready');
    club(1);
    await shot('05_first_armed');
    expect(find.text('Cancel arming'), findsOneWidget);
    for (var i = 0; i < 3; i++) {
      await swing(air);
    }
    await shot('06_first_3_done');
    expect(find.textContaining('4 of 6: half-speed swing'), findsOneWidget);
    await swing(air);
    await swing(air);
    expect(find.text('All tight'), findsOneWidget);
    await shot('07_first_check');
    club(0);
    await settle();
    expect(tester.widget<SLButton>(find.widgetWithText(SLButton, 'Arm')).onPressed, isNull); // not before the bolts
    await tester.scrollUntilVisible(find.byKey(const Key('reading-Speed')), 200, scrollable: list);
    await tester.enterText(find.byKey(const Key('reading-Speed')), '48');
    await settle();
    await tap('All tight');
    expect(find.text('All tight'), findsNothing);
    expect(find.text('48'), findsOneWidget); // a half-typed reading is still there
    await tap('Pause test');

    // --- club speed: the club's number stays hidden until the Rapsodo's is in
    await tester.tap(find.byType(BackButton));
    await settle();
    await go('Club speed');
    await tap('Start this test');
    club(1);
    await swing(air);
    club(0);
    await shot('10_speed_reading');
    expect(find.text('What did the Rapsodo say?'), findsOneWidget);
    await tester.scrollUntilVisible(find.textContaining('reading to type in'), 250, scrollable: list);
    await top();
    await tester.enterText(find.byKey(const Key('reading-Speed')), '6');
    await tap('Save');
    expect(find.textContaining('between 10 and 150'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('reading-Speed')), '61,5'); // some keyboards have a comma
    await tap('Save');
    expect(m.lab.swingsOf(labTest('speed')!).single.$1.read, {'mph': 61.5});
    for (var i = 0; i < 2; i++) {
      await swing(air);
    }
    await tap('No reading');
    await tester.enterText(find.byKey(const Key('reading-Speed')), '63');
    await tap('Save');
    await top();
    await shot('11_speed_after');
    await tester.scrollUntilVisible(find.textContaining('Tap a swing to change'), 200, scrollable: list);
    await shot('12_speed_list');
    await tester.tap(find.textContaining('Swing 3, easy swing').last);
    await settle();
    await shot('13_speed_edit');
    await tap('Leave this swing out');
    expect(m.lab.done(labTest('speed')!), 2);
    await top();
    await tap('Pause test');
    await tester.tap(find.byType(BackButton));
    await settle();

    // --- tempo, filmed
    await go('Tempo');
    await tap('Start this test');
    await shot('20_tempo');
    tester.view.physicalSize = const Size(2556, 1179);
    tester.view.padding = const FakeViewPadding(left: 47 * 3, right: 47 * 3, bottom: 21 * 3);
    await tester.tap(find.widgetWithText(SLButton, 'Film swings'));
    await settle();
    cam.said.add(const CameraLevel(0.4, false));
    await shot('21_tempo_film');
    expect(find.text('Tempo: 1 of 12'), findsOneWidget);
    await tester.tap(find.text('Close'));
    await tester.pump();
    upright();
    await settle();
    await tap('Pause test');
    await tester.tap(find.byType(BackButton));
    await settle();

    // --- down the line: what is measured once, the kinds in turn, the camera behind the ball
    await go('Down the line');
    await shot('25_line');
    final phone = find.byKey(const Key('setup-phone_ft'));
    await tester.scrollUntilVisible(phone, 250, scrollable: list);
    await tester.enterText(phone, '150');
    await settle();
    expect(find.textContaining('between 3 and 60 ft'), findsOneWidget);
    await tester.enterText(phone, '15');
    await settle();
    expect(m.lab.setupOf(labTest('line')!), {'phone_ft': 15});
    await shot('26_line_setup');
    await top();
    await tap('Start this test');
    expect(m.lab.setupOf(labTest('line')!), {'phone_ft': 15});
    await swing(air);
    await top();
    expect(find.text('2 of 18: inside-out swing'), findsOneWidget);
    await tap('Film swings');
    tester.view.physicalSize = const Size(2556, 1179);
    tester.view.padding = const FakeViewPadding(left: 47 * 3, right: 47 * 3, bottom: 21 * 3);
    await settle();
    await shot('27_line_film');
    expect(find.text('Down the line: 2 of 18, inside-out swing'), findsOneWidget);
    expect(m.filmer!.view, 'behind');
    await tester.tap(find.text('Close'));
    await tester.pump();
    upright();
    await settle();
    expect(m.filmer!.view, 'front');
    await tap('Pause test');
    await tester.tap(find.byType(BackButton));
    await settle();

    // --- round 2: a swing without a video can't be missed
    await go('Down the line 2');
    await shot('28_line2');
    await tester.scrollUntilVisible(find.byKey(const Key('setup-net_in')), 250, scrollable: list);
    await tester.enterText(find.byKey(const Key('setup-net_in')), '96');
    await shot('28_line2_setup');
    await top();
    await tap('Start this test');
    await tap('Film swings');
    tester.view.physicalSize = const Size(2556, 1179);
    tester.view.padding = const FakeViewPadding(left: 47 * 3, right: 47 * 3, bottom: 21 * 3);
    link.state = LinkState.looking;
    link.notifyListeners(); // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
    await settle();
    expect(find.text('Club not connected'), findsOneWidget);
    await shot('29_line2_away');
    club(0);
    await swing(air);
    expect(find.text('Swing 1: NO VIDEO'), findsOneWidget);
    await shot('29_line2_no_video');
    await tester.tap(find.text('Leave it out'));
    await settle();
    expect(find.text('Swing 1 is left out'), findsOneWidget);
    expect(find.textContaining('1 of 20, normal swing, no ball. This is swing number 2'), findsOneWidget);
    await swing(air);
    final filmed = store.swings.last;
    await tester.runAsync(() async {
      final now = DateTime.now(),
          c = Clip(Clip.nameFor(now, 'behind', clipKey(filmed)), 'behind', now, 3, swing: clipKey(filmed));
      File(clips.path(c)).writeAsStringSync('clip');
      await clips.add(c);
    });
    await settle();
    expect(find.text('Swing 2: video saved'), findsOneWidget);
    await shot('29_line2_saved');
    link.receiving = 'swing ${id + 1}'; // the next one is coming: nothing green from the one before
    club(0);
    await settle();
    expect(
      [find.text('Saving the swing').evaluate().length, find.text('Swing 2: video saved').evaluate().length],
      [1, 0],
    );
    link.receiving = null;
    cam.said.add(const CameraRunning(false));
    await settle();
    expect(find.text('NOT FILMING'), findsOneWidget);
    await shot('29_line2_not_filming');
    cam.said.add(const CameraRunning(true));
    await settle();
    await tester.tap(find.text('Close'));
    await tester.pump();
    upright();
    await settle();
    expect(find.text('Its video is saved too.'), findsOneWidget);
    await shot('29_line2_page');
    await tap('Pause test');
    await tester.tap(find.byType(BackButton));
    await settle();

    // --- loft and lie
    await go('Loft and lie');
    await tap('Start this test');
    expect(link.armFor, 180);
    await swing(air);
    await shot('30_angles_reading');
    await tester.enterText(find.byKey(const Key('reading-Loft')), '31');
    await tester.enterText(find.byKey(const Key('reading-Lie')), '62.5');
    await tap('Save');
    expect(m.lab.swingsOf(labTest('angles')!).single.$1.read, {'loft': 31, 'lie': 62.5});
    await tap('Pause test');
    expect(link.armFor, isNull);
    await tester.tap(find.byType(BackButton));
    await settle();

    // --- the tee: a loose bolt ends the day until it is fixed
    await go('Contact: rubber tee');
    await tap('Start this test');
    await swing(files.last);
    await shot('40_tee_check');
    await tap('Something moved');
    await shot('41_stopped');
    expect(find.text('Stop swinging'), findsWidgets);
    await tap('It is fixed, go on');
    await tap('Pause test');
    await tester.tap(find.byType(BackButton));
    await settle();

    // --- plastic balls: the spot by a tap on the face
    await go('Contact: plastic balls');
    await tap('Start this test');
    await swing(files.first);
    unawaited(Scrollable.ensureVisible(tester.element(find.byType(FacePick)), alignment: 0.4));
    await settle();
    final box = tester.getRect(find.descendant(of: find.byType(FacePick), matching: find.byType(AspectRatio)));
    await tester.tapAt(box.topLeft + Offset(box.width * (48 - 9) / 122, box.height * (46 + 7) / 75)); // 9 toe, 7 low
    await settle();
    for (final k in ['Toe', 'Toe', 'Toe', 'Heel', 'Up', 'Up', 'Down', 'Up']) {
      await tester.tap(find.byKey(Key('move-$k')));
      await tester.pump();
    }
    await settle();
    await shot('50_foam_spot');
    await tap('Save');
    final spot = m.lab.swingsOf(labTest('foam')!).single.$1.read;
    expect(spot, {'toe': 11, 'high': -5}); // the tap, then 2 mm to the toe and 2 up with the buttons
    await shot('51_foam_after');
    await top();
    await tap('Pause test');
    await swing(air, later: 10); // made between tests
    await tester.tap(find.byType(BackButton));
    await settle();

    // --- the Lab page again, and everything to the Mac
    await top();
    await shot('60_lab_going');
    await tester.scrollUntilVisible(find.text('Not in a test'), 250, scrollable: list);
    await tap('Choose test');
    await shot('61_choose');
    await tap('None of them');
    expect(find.text('Not in a test'), findsNothing);
    await tester.scrollUntilVisible(find.text('Send everything to the Mac'), 250, scrollable: list);
    await shot('62_send_before');
    await tap('Send everything to the Mac');
    for (var i = 0; i < 20 && find.text('The Mac has everything on this phone.').evaluate().isEmpty; i++) {
      await settle();
    }
    await tester.ensureVisible(find.text('Send it to the Mac'));
    await shot('63_send_done');
    expect(find.text('The Mac has everything on this phone.'), findsOneWidget);
    expect(mac.sheets, greaterThan(0));
    expect(mac.saved.length, store.swings.length);
    // the tests don't share a session on the Mac
    expect({
      for (final c in mac.commits) c['test'],
    }, containsAll(['First swings', 'Club speed', 'Contact: plastic balls']));
    await tester.runAsync(m.lab.pause);
    debugDefaultTargetPlatformOverride = null;
  }, skip: !simAvailable);
}
