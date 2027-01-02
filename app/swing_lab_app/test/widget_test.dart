// The screens without a club: Today's empty state, the simplified club settings, a stored swing on
// Today / Swings / its own page (verdict, goal rows, tip, the curve), Progress.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:swing_lab_app/data/club_link.dart';
import 'package:swing_lab_app/data/clubs.dart';
import 'package:swing_lab_app/data/mac_sync.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/logic/days.dart';
import 'package:swing_lab_app/logic/goals.dart';
import 'package:swing_lab_app/logic/strike.dart';
import 'package:swing_lab_app/main.dart';
import 'package:swing_lab_app/protocol/board.dart';
import 'package:swing_lab_app/protocol/record.dart';
import 'package:swing_lab_app/ui/face_map.dart';
import 'package:swing_lab_app/ui/pages/replay_page.dart';
import 'package:swing_lab_app/ui/shell.dart';
import 'package:swing_lab_app/ui/tokens.dart';

import 'sim_transport.dart';

AppModel model(SwingStore store) =>
    AppModel(ClubLink(store: store, clubs: Clubs(), connector: () async => null), Prefs());

/// A simulated hit as a club without the alignment calibration would give it: read from how it twisted the head.
SwingRecord uncalibrated(String name) {
  final c = File('test/fixtures/$name.rec').readAsBytesSync();
  final at = latin1.decode(c).indexOf('v2_aligned: cal') + 'v2_aligned: '.length;
  c.setRange(at, at + 3, ascii.encode('cad'));
  ByteData.sublistView(c).setUint32(c.length - 4, crc32(c, c.length - 4), Endian.little);
  return SwingRecord.parse(c);
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));
  _adoptTests();

  testWidgets('Today with no swings; Settings has only the club, its length and the arm timeout', (tester) async {
    tester.view.physicalSize = const Size(1170, 2532);
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    final m = model(SwingStore(Directory.systemTemp.createTempSync('swinglab_w_')));
    await tester.pumpWidget(SwingLabApp(model: m));
    expect(find.text('Swing Lab'), findsOneWidget);
    expect(find.text('Your first swing goes here'), findsOneWidget);
    expect(find.text('Connect the club'), findsOneWidget);
    for (final tab in ['Today', 'Swings', 'Progress', 'Club']) {
      expect(find.text(tab), findsWidgets);
    }
    await tester.tap(find.byTooltip('Settings'));
    await tester.pumpAndSettle();
    expect(find.text('Settings'), findsOneWidget);
    expect(find.textContaining('Loft'), findsNothing); // standard values, not asked for
    expect(find.textContaining('HANDS'), findsNothing);
    await tester.scrollUntilVisible(
      find.text('Length (only if not standard)'),
      300,
      scrollable: find.byType(Scrollable).first,
    );
    final len = find.descendant(
      of: find.ancestor(of: find.text('Length (only if not standard)'), matching: find.byType(Column)).first,
      matching: find.byType(TextField),
    );
    await tester.enterText(len, '36.5');
    await tester.scrollUntilVisible(find.text('Save').first, 200, scrollable: find.byType(Scrollable).first);
    await tester.tap(find.text('Save').first);
    await tester.pumpAndSettle();
    expect(m.link.clubs.own['7iron']!['length_in'], 36.5);
    expect(m.link.clubs.gripToFaceM('7 Iron'), closeTo((36.5 - 4) * 0.0254, 1e-9));
    expect(find.textContaining('Sent to the club when it connects'), findsOneWidget);
    await tester.dragUntilVisible(find.text('Send swings to the Mac'), find.byType(ListView), const Offset(0, -300));
    expect(find.textContaining('Pair once to send them'), findsOneWidget); // the Mac comes last: optional
    expect(find.text('Send swings by themselves'), findsNothing); // only once paired
  });

  testWidgets('a stored swing: Today, Swings, its page, Progress', (tester) async {
    tester.view.physicalSize = const Size(1170, 7200);
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    final store = SwingStore(Directory.systemTemp.createTempSync('swinglab_w2_'));
    await tester.runAsync(() async {
      await store.load();
      await store.add(
        SwingRecord.parse(simRecord('v2_ball_closed').readAsBytesSync()),
        club: '7 Iron',
        time: DateTime.now(),
      );
    });
    final m = model(store);
    await tester.pumpWidget(SwingLabApp(model: m));
    expect(find.text('Last swing, number 1 at ${_clock(store.swings.first.time!)}'), findsOneWidget);
    expect(find.textContaining(RegExp(r'est ±\d')), findsWidgets); // how far off each number may be (ranges.dart)
    // tempo 3.05 is inside 3 ±8 %, face 3.9° open is outside ±2°: the tips.js rule order
    expect(find.textContaining('Face off your goal at impact.', findRichText: true), findsOneWidget);
    expect(find.text('Face at impact'), findsOneWidget);
    expect(find.textContaining('3.05', findRichText: true), findsNothing); // tempo is on goal: not on this card
    await tester.ensureVisible(find.text('Open this swing'));
    await tester.pump();
    await tester.tap(find.text('Open this swing'));
    await tester.pump();
    await tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 300)),
    ); // the record is read from disk
    await tester.pump(const Duration(milliseconds: 500));
    expect(
      find.text('Swing 1 of 1\n${shortDay(dayKey(DateTime.now()))}, ${_clock(store.swings.first.time!)}, 7 Iron'),
      findsOneWidget,
    );
    expect(find.textContaining('Next: face was 3.9° open at impact', findRichText: true), findsOneWidget);
    expect(find.textContaining('3.05', findRichText: true), findsWidgets); // the swing's page has it
    expect(find.textContaining('the spot can only be found with the printed v2.2 head'), findsOneWidget);
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Progress'));
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel('Club speed chart, 1 point'), findsOneWidget);
    await tester.tap(find.text('Tempo'));
    await tester.pumpAndSettle();
    final tempoLine = find.textContaining('1 of 1 swings (100 %) on goal'); // tempo: after speed and face
    expect(tempoLine, findsOneWidget);
  }, skip: !simAvailable);

  testWidgets('without the Mac: the app\'s own screens, even with a Mac address saved', (tester) async {
    final m = model(SwingStore(Directory.systemTemp.createTempSync('swinglab_w5_')));
    await tester.pumpWidget(SwingLabApp(model: m));
    expect(find.text('Your first swing goes here'), findsOneWidget);
    expect(find.byTooltip('Swing Lab on the Mac'), findsNothing);
    expect(find.textContaining('Mac'), findsNothing);
    m.prefs.macUrl = 'https://mac.local:8767/';
    await tester.runAsync(m.savePrefs);
    await tester.pumpAndSettle();
    expect(find.text('Your first swing goes here'), findsOneWidget);
    expect(find.byTooltip('Swing Lab on the Mac'), findsOneWidget);
  });

  testWidgets('history: club filter, a day, a note, delete, undo, restore; progress opens a day', (tester) async {
    tester.view.physicalSize = const Size(1170, 7200);
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    final store = SwingStore(Directory.systemTemp.createTempSync('swinglab_w6_'));
    final now = DateTime.now(), noon = DateTime(now.year, now.month, now.day, 12);
    await tester.runAsync(() async {
      await store.load();
      for (final (i, (name, club, days)) in [
        ('v2_ball_closed', '7 Iron', 2),
        ('v2_air_fast', '7 Iron', 1),
        ('v2_ball_tilted', 'Driver', 0),
      ].indexed) {
        await store.add(
          SwingRecord.parse(simRecord(name).readAsBytesSync()),
          club: club,
          time: DateTime(noon.year, noon.month, noon.day - days, 12, i),
        );
      }
    });
    // taps that end in a file write: let the write finish, then the page
    Future<void> tapSaving(Finder f, {bool twice = false}) async {
      await tester.ensureVisible(f);
      await tester.tap(f);
      if (twice) await tester.tap(f, warnIfMissed: false); // a double tap must not close two pages
      for (var i = 0; i < 12; i++) {
        await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 30)));
        await tester.pump(const Duration(milliseconds: 400));
      }
    }

    final m = model(store);
    await tester.pumpWidget(SwingLabApp(model: m));
    await tester.tap(find.text('Swings').last);
    await tester.pumpAndSettle();
    expect(find.textContaining('1 swing,'), findsNWidgets(3));
    await tester.tap(find.text('All clubs'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('7 Iron').last);
    await tester.pumpAndSettle();
    expect(find.textContaining('1 swing,'), findsNWidgets(2));
    await tester.tap(find.textContaining('1 swing,').first);
    await tester.pumpAndSettle();
    expect(find.text('The day against your goals'), findsOneWidget);
    await tapSaving(find.bySemanticsLabel(RegExp('^Swing 1: ')));
    // a note and another club
    await tapSaving(find.text('Club and note'));
    await tester.enterText(find.byType(TextField), 'into the wind');
    await tapSaving(find.text('Save'), twice: true);
    expect(find.text('“into the wind”'), findsOneWidget);
    // delete it: back on the day, which is empty now; undo
    await tapSaving(find.text('Delete swing'), twice: true);
    expect(store.list.length, 2);
    expect(find.text('No swings on this day any more.'), findsOneWidget);
    await tapSaving(find.text('Undo'));
    expect(store.list.length, 3);
    expect(find.text('The day against your goals'), findsOneWidget);
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    // restore from Settings
    await tester.runAsync(() => store.delete(store.swings.first));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Settings'));
    await tester.pumpAndSettle();
    await tapSaving(find.text('Recently deleted (1)'));
    expect(find.textContaining('29 days left'), findsOneWidget);
    await tapSaving(find.text('Restore'));
    expect(find.textContaining('Nothing here.'), findsOneWidget);
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    // three practice days: Progress shows days; the last point opens today
    await tester.tap(find.text('Progress').last);
    await tester.pumpAndSettle();
    expect(find.textContaining('3 practice days, 3 swings'), findsOneWidget);
    expect(find.text('Practice days'), findsOneWidget);
    await tester.tap(find.text('Tempo'));
    await tester.pumpAndSettle();
    final chart = tester.getRect(find.bySemanticsLabel(RegExp('^Tempo chart, 3 points')));
    await tester.tapAt(chart.centerLeft + const Offset(44, 0)); // reads out the first day
    await tester.pumpAndSettle();
    expect(
      find.text('${shortDay(dayKey(DateTime(noon.year, noon.month, noon.day - 2)))}, average of 1 swing'),
      findsOneWidget,
    );
    await tester.tapAt(chart.centerRight - const Offset(12, 0));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Open this day'));
    await tester.pumpAndSettle();
    expect(find.text('The day against your goals'), findsOneWidget);
    expect(find.textContaining('Driver'), findsOneWidget);
  }, skip: !simAvailable);

  testWidgets('the look switch: light and dark, kept for next time', (tester) async {
    tester.platformDispatcher.platformBrightnessTestValue = Brightness.light;
    addTearDown(tester.platformDispatcher.clearAllTestValues);
    final m = model(SwingStore(Directory.systemTemp.createTempSync('swinglab_w7_')));
    await tester.pumpWidget(SwingLabApp(model: m));
    bool night() => SL.of(tester.element(find.text('Connect the club'))).night;
    expect(night(), isFalse);
    await tester.tap(find.byTooltip('Switch to Night range (dark)'));
    await tester.pumpAndSettle();
    expect(night(), isTrue);
    expect((await Prefs.load()).appearance, 'dark');
    await tester.tap(find.byTooltip('Settings'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('look-light')));
    await tester.pumpAndSettle();
    expect(m.prefs.appearance, 'light');
    await tester.tap(find.byType(Switch).first); // follow the phone
    await tester.pumpAndSettle();
    expect((await Prefs.load()).appearance, 'device');
  });

  testWidgets('the contact map: on Today, the swing and the day, for a hit with the printed head', (tester) async {
    tester.view.physicalSize = const Size(390, 5000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final store = SwingStore(Directory.systemTemp.createTempSync('swinglab_w8_'));
    await tester.runAsync(() async {
      await store.load();
      await store.add(uncalibrated('printed_head_foam'), club: '7 Iron', time: DateTime.now());
    });
    final m = model(store);
    await tester.pumpWidget(SwingLabApp(model: m));
    Future<void> work() async {
      for (var i = 0; i < 10; i++) {
        await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 100)));
        await tester.pump(const Duration(milliseconds: 100));
      }
    }

    await work();
    // the simulated ball met the face 9.0 mm toward the toe and 7.4 mm low
    final k = m.strikes.known(store.swings.single)!;
    expect(k.what, 'foam');
    expect(k.toe, closeTo(9.0, 3));
    expect(k.high, closeTo(-7.4, 3));
    final map = find.bySemanticsLabel('The clubface. The hit was ${spotWords(k.toe!, k.high!)}.');
    expect(map, findsOneWidget);
    await tester.tap(find.text('Open this swing'));
    await work();
    expect(map, findsOneWidget);
    expect(find.text('from the middle'), findsOneWidget);
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    await tester.tap(find.text('See the whole day'));
    await work();
    expect(find.text('Where you hit it'), findsOneWidget);
    // a tap on the hit opens its swing
    final face = tester.getRect(find.byType(FaceMap)), mm = face.width / 122;
    await tester.tapAt(face.topLeft + Offset((48 - k.toe!) * mm, (46 - k.high!) * mm));
    await work();
    expect(find.text('The contact'), findsOneWidget);
  });

  testWidgets('the contact map: a real hit the calibrated club missed is shown, as an estimate', (tester) async {
    tester.view.physicalSize = const Size(390, 5000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final store = SwingStore(Directory.systemTemp.createTempSync('swinglab_w8b_'));
    await tester.runAsync(() async {
      await store.load();
      final rec = File('test/fixtures/printed_head_plastic_missed.rec').readAsBytesSync(); // 2026-12-30, ball 9
      await store.add(SwingRecord.parse(rec), club: '7 Iron', time: DateTime.now());
    });
    final m = model(store);
    await tester.pumpWidget(SwingLabApp(model: m));
    Future<void> work() async {
      for (var i = 0; i < 10; i++) {
        await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 100)));
        await tester.pump(const Duration(milliseconds: 100));
      }
    }

    await work();
    final k = m.strikes.known(store.swings.single)!;
    expect((store.swings.single.asSent.ball, store.swings.single.ball), (false, true)); // read again: it was a hit
    expect((k.hit, k.missed, k.jolt, k.sure), (true, true, true, true));
    expect(k.toe, closeTo(9.5, 0.06)); // Swing Lab's answer for the same swing
    expect(k.high, closeTo(-12.6, 0.06));
    final map = find.bySemanticsLabel('The clubface. The hit was ${spotWords(k.toe!, k.high!)}.');
    expect(map, findsOneWidget);
    await tester.tap(find.text('Open this swing'));
    await work();
    expect(map, findsOneWidget);
    expect(find.textContaining('The club itself missed this hit'), findsOneWidget);
    expect(find.textContaining('it was typically 6 to 9 mm off'), findsOneWidget);
    // its ball on a tee
    expect(find.text('The ball: not set'), findsOneWidget);
    await tester.tap(find.text('Tee height'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('On a tee'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('tee-height')), '9');
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(find.text('Type a height up to 4 in.'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('tee-height')), '1,4');
    await tester.tap(find.text('Save'));
    await work();
    await tester.pumpAndSettle();
    expect(find.text('The ball: on a tee, 1.4 in high'), findsOneWidget);
    expect((store.swings.single.teeIn, store.swings.single.ball), (1.4, true)); // still read again
    final asked = await tester.runAsync(() => replayAsk(m, store.swings.single));
    expect((asked!['track'] as Map)['tee_in'], 1.4);
    expect((asked['track'] as Map)['rise_m'], closeTo(1.4 * 0.0254, 1e-6)); // the club meets it up there
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    await tester.tap(find.text('See the whole day'));
    await work();
    expect(find.textContaining('from the jolt the 320 g sensor felt'), findsOneWidget);
  });

  testWidgets('with the club: looking, ready, armed, and nothing left of it after stopping', (tester) async {
    tester.view.physicalSize = const Size(390, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final t = (await tester.runAsync(SimTransport.start))!;
    var there = false;
    final link = ClubLink(
      store: SwingStore(Directory.systemTemp.createTempSync('swinglab_w9_')),
      clubs: Clubs(),
      retry: const Duration(milliseconds: 50),
      connector: () async {
        if (!there) return null;
        await t.connect(247);
        return (t as BoardTransport, 'board_sim', () async {}, Completer<void>().future);
      },
    );
    await tester.pumpWidget(SwingLabApp(model: AppModel(link, Prefs(autoSend: false))));
    String? state() => tester.widgetList<Text>(find.byKey(const Key('club-state'))).firstOrNull?.data;
    Future<void> until(bool Function() ok) async {
      for (var i = 0; i < 100 && !ok(); i++) {
        await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 50)));
        await tester.pump(const Duration(milliseconds: 60));
      }
      expect(ok(), isTrue, reason: '${state()}');
    }

    Future<void> press(String label) => tester.runAsync(() async => await tester.tap(find.text(label)));
    await press('Connect the club');
    await until(() => state() == 'Looking for the club');
    await press('Stop looking');
    await until(() => find.text('Connect the club').evaluate().isNotEmpty);
    expect(state(), isNull); // no "Looking…" left behind
    there = true;
    await press('Connect the club');
    await until(() => state() == 'Ready');
    await press('Arm');
    await until(() => state() == 'Armed');
    await press('Cancel arming');
    await until(() => state() == 'Ready');
    await press('Done');
    await until(() => find.text('Connect the club').evaluate().isNotEmpty);
    expect(state(), contains('The club'));
    await tester.runAsync(t.close);
  }, skip: !simAvailable);

  testWidgets('a setting outside its range says what was saved instead', (tester) async {
    tester.view.physicalSize = const Size(390, 3200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final m = model(SwingStore(Directory.systemTemp.createTempSync('swinglab_w4_')));
    await tester.pumpWidget(SwingLabApp(model: m));
    await tester.tap(find.byTooltip('Settings'));
    await tester.pumpAndSettle();
    Finder field(String label) => find.descendant(
      of: find.ancestor(of: find.text(label), matching: find.byType(Column)).first,
      matching: find.byType(TextField),
    );
    await tester.enterText(field('Stay armed without a swing'), '907');
    await tester.tap(find.text('Save').first);
    await tester.pumpAndSettle();
    expect(m.link.clubs.armTimeoutS, 600);
    expect(find.textContaining('Changed to what works: stay armed 600.'), findsOneWidget);
    await tester.enterText(field('Length (only if not standard)'), '36,5');
    await tester.tap(find.text('Save').first);
    await tester.pumpAndSettle();
    expect(m.link.clubs.own['7iron']!['length_in'], 36.5);
    expect(find.textContaining('Changed'), findsNothing);
  });
}

class _Ping implements MacApi {
  final int code;
  @override
  Future<MacReply> send(String path, File file, {String contentType = 'video/quicktime'}) => throw UnimplementedError();
  _Ping(this.code);
  @override
  Future<MacReply> call(String path, {List<int>? body, String contentType = 'application/json'}) async =>
      MacReply(code, {'server_ms': 1});
}

void _adoptTests() {
  test('an error range only where the simulated swings speak for the number', () {
    String est(String k, double v, Map<String, String> more) => estText(
      k,
      SwingEntry(1, null, 'received', '7 Iron', {'v2_ratio_1ms': '3', 'v2_aligned': 'cal', ...more}, 'f'),
      v,
    );
    double size(String s) => double.parse(s.split('±')[1]);
    expect(size(est('face', 3, {'v2_aligned': 'cad'})), greaterThan(size(est('face', 3, {}))));
    expect(est('tempo', 3, {}), startsWith('est ±0.0'));
    expect(est('tempo', 3, {'v2_uncertain': 'tempo'}), 'est');
    expect(est('tempo', 3, {'v2_ratio_1ms': ''}), 'est');
    expect(est('face', 3, {'v2_uncertain': 'impact'}), 'est');
    expect(est('speed', 60, {'v2_gap_bridged_ms': '3.0'}), 'est');
    expect(est('face', 3, {'fw': 'swing_lab_v2 0.9.0'}), 'est');
    expect(est('face', 3, {'fw': 'swing_lab_v2 0.10.0'}), startsWith('est ±'));
  });

  test('the Mac page\'s pairing token is taken for sending swings (checked first, once)', () async {
    SharedPreferences.setMockInitialValues({});
    final m = model(SwingStore(Directory.systemTemp.createTempSync('swinglab_t_')));
    const url = 'https://mac.local:8767/';
    Future<String> ca(String _) async => 'PEM';
    expect(await m.adoptToken(url, 'bad', fetchCa: ca, apiFor: (_) => _Ping(401)), isFalse);
    expect(m.pairing, isNull);
    expect(await m.adoptToken(url, 'tok', fetchCa: ca, apiFor: (_) => _Ping(200)), isTrue);
    expect((m.pairing!.token, m.pairing!.caPem, m.pairedWith(url)), ('tok', 'PEM', true));
    expect(m.pairedWith('https://other.local:8767/'), isFalse);
    expect(await m.adoptToken(url, 'tok', fetchCa: ca, apiFor: (_) => _Ping(200)), isFalse); // already
    expect((await MacPairing.load())!.token, 'tok');
  });
}

String _clock(DateTime t) =>
    '${t.hour % 12 == 0 ? 12 : t.hour % 12}:${t.minute.toString().padLeft(2, '0')} ${t.hour < 12 ? 'AM' : 'PM'}';
