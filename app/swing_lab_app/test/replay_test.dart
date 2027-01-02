// The 3D replay: the packed page is the website's replay of today, and a swing is handed to it whole.
import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:swing_lab_app/data/club_link.dart';
import 'package:swing_lab_app/data/clubs.dart';
import 'package:swing_lab_app/data/paths.dart';
import 'package:swing_lab_app/data/swing_store.dart';
import 'package:swing_lab_app/logic/days.dart';
import 'package:swing_lab_app/logic/goals.dart';
import 'package:swing_lab_app/protocol/record.dart';
import 'package:swing_lab_app/ui/pages/replay_page.dart';
import 'package:swing_lab_app/ui/shell.dart';
import 'package:swing_lab_app/ui/tokens.dart';
import 'package:webview_flutter_platform_interface/webview_flutter_platform_interface.dart';

import 'sim_transport.dart';

void main() {
  test('assets/replay is made from the files as they are now (else: node replay/build.mjs)', () {
    final made = jsonDecode(File('replay/made_from.json').readAsStringSync()) as Map;
    for (final (part, at) in [('from', '../../'), ('made', 'assets/replay/')]) {
      expect(made[part], isNotEmpty);
      for (final MapEntry(:key, :value) in (made[part] as Map).entries) {
        expect(sha256.convert(File('$at$key').readAsBytesSync()).toString(), value, reason: '$key has changed');
      }
    }
    expect((made['from'] as Map).keys, contains('web/static/replay/replay3d.js'));
  });

  test("the head's directions from its CAD", () {
    final m = (jsonDecode(File('replay/head.json').readAsStringSync()) as Map), mount = m['mount'] as Map;
    final ours = cadMounts[(m['sensor'] as Map)['head']]!;
    expect(ours.shaft, mount['shaft']);
    expect([for (final v in ours.face) v.toDouble()], mount['face']);
  });

  Future<AppModel> one(String name) async {
    final store = SwingStore(Directory.systemTemp.createTempSync('swinglab_3d_'));
    await store.load();
    await store.add(SwingRecord.parse(simRecord(name).readAsBytesSync()), club: '7 Iron', time: DateTime.now());
    return AppModel(ClubLink(store: store, clubs: Clubs(), connector: () async => null), Prefs());
  }

  TestWidgetsFlutterBinding.ensureInitialized();

  test('what the page is given: a hit and a swing without one', () async {
    for (final (name, ball) in [('v2_ball_closed', true), ('v2_air_fast', false)]) {
      final m = await one(name), x = (await replayAsk(m, m.link.store.swings.single))!;
      final track = jsonDecode(jsonEncode(x['track'])) as Map; // it goes over as JSON
      expect(x['ball'], ball);
      expect((track['q'] as List).length, (track['t_ms'] as List).length);
      expect(
        (track['axes'] as Map)['source'],
        'nominal',
      ); // these records carry no calibration (orientation_test.dart has those)
      expect((track['club'] as Map)['length_m'], closeTo((37 - 4) * 0.0254, 1e-9));
      expect((track['events'] as Map)['impact'], isNotNull);
      if (track.containsKey('head_at')) expect((track['head_at'] as List).length, (track['t_ms'] as List).length);
      final fly = jsonDecode(jsonEncode(x['swing'])) as Map,
          e = m.link.store.swings.single; // what the ball flight takes
      expect(canFly(e), true);
      expect((fly['v2_speed_c_mps'], fly['v2_face_deg']), (e.num('v2_speed_c_mps'), e.faceDeg));
      expect((fly['club'], fly['v2_ball']), ('7 Iron', ball ? 'yes' : 'no'));
      expect(x['note'], allOf(contains('estimates'), contains('no alignment calibration')));
    }
  });

  test("a calibrated club's hit goes on as Swing Lab estimates it, and says so", () async {
    final store = SwingStore(Directory.systemTemp.createTempSync('swinglab_3d_'));
    await store.load();
    final rec = SwingRecord.parse(File('test/fixtures/printed_head_plastic_missed.rec').readAsBytesSync());
    await store.add(rec, club: '7 Iron', time: DateTime.now());
    final m = AppModel(ClubLink(store: store, clubs: Clubs(), connector: () async => null), Prefs());
    final x = (await replayAsk(m, store.swings.single))!, track = jsonDecode(jsonEncode(x['track'])) as Map;
    final end = (track['t_ms'] as List).last as num, after = (track['after'] as Map)['t_ms'] as List;
    expect(after.first, greaterThan(end));
    expect(after.last, closeTo(end + 250, 3));
    expect((track['hit'], track['path_from']), (true, 'club'));
    expect(track.keys, containsAll(['descent_deg', 'low_point_in', 'rise_m'])); // what the divot goes by
    expect(x['note'], contains('The dashed part after the hit is estimated'));
  });

  // REPLAY_RECS=<folder of .rec files> REPLAY_OUT=<folder>: what the page would be given, for looking at it in a browser
  final recs = Platform.environment['REPLAY_RECS'], out = Platform.environment['REPLAY_OUT'];
  test('recorded swings, written out', skip: recs == null || out == null ? 'only when asked' : false, () async {
    for (final f in Directory(recs!).listSync().whereType<File>().where((f) => f.path.endsWith('.rec'))) {
      final store = SwingStore(Directory.systemTemp.createTempSync('swinglab_3d_'));
      await store.load();
      await store.add(SwingRecord.parse(f.readAsBytesSync()), club: '7 Iron', time: DateTime.now());
      final m = AppModel(ClubLink(store: store, clubs: Clubs(), connector: () async => null), Prefs());
      final x = await replayAsk(m, store.swings.single);
      File('$out/${f.uri.pathSegments.last}.json').writeAsStringSync(jsonEncode({...?x, 'look': 'light'}));
    }
  });

  testWidgets('without a web view it says so, and the way back works', (tester) async {
    final m = (await tester.runAsync(() => one('v2_ball_closed')))!, s = numbered(m.link.store).single;
    await tester.pumpWidget(
      MaterialApp(
        theme: swingTheme(Brightness.light),
        home: Builder(
          builder: (context) => TextButton(onPressed: () => openReplay(context, m, s), child: const Text('go')),
        ),
      ),
    );
    await tester.tap(find.text('go'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.text('Setting up swing 1 in 3D…'), findsOneWidget);
    for (var i = 0; i < 20 && find.textContaining("can't show").evaluate().isEmpty; i++) {
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 200)));
      await tester.pump();
    }
    expect(find.text("This device can't show the 3D replay."), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.text('go'), findsOneWidget);
  });

  testWidgets('with one: opens the swing, follows the look, and comes back when the phone closes the page', (
    tester,
  ) async {
    WebViewPlatform.instance = _Web(); // it can't be taken away again, so this test stays the last
    final m = (await tester.runAsync(() => one('v2_ball_closed')))!, s = numbered(m.link.store).single;
    Widget app(Brightness b) => MaterialApp(
      theme: swingTheme(b),
      home: ReplayPage(model: m, swing: s, view: 'shot'),
    );
    await tester.pumpWidget(app(Brightness.light));
    for (var i = 0; i < 20 && _Web.js.isEmpty; i++) {
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 200)));
      await tester.pump();
      if (i == 0) _Web.finished!('');
    }
    expect(
      _Web.js.single,
      allOf(startsWith('replayOpen({'), contains('"look":"light","view":"shot"'), endsWith('; 0')),
    );

    await tester.pumpWidget(app(Brightness.dark)); // changed while it is being set up
    await tester.pump(const Duration(seconds: 1));
    expect(_Web.js, hasLength(1));
    _Web.say!(const JavaScriptMessage(message: 'ready'));
    await tester.pump();
    expect(_Web.js.last, 'replayLook("dark"); 0');
    expect(find.textContaining('Setting up'), findsNothing);

    // another swing beside it: picked here, drawn by the page
    await tester.runAsync(() async {
      final rec = SwingRecord.parse(simRecord('v2_air_fast').readAsBytesSync());
      await m.link.store.add(rec, club: 'Driver', time: DateTime.now().subtract(const Duration(days: 2)));
    });
    _Web.say!(const JavaScriptMessage(message: 'compare'));
    _Web.say!(const JavaScriptMessage(message: 'compare')); // tapped twice: one list
    await tester.pumpAndSettle();
    await tester.tap(find.text('Swing 1, Driver'));
    for (var i = 0; i < 20 && !_Web.js.last.startsWith('replayGhost'); i++) {
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 200)));
      await tester.pump(const Duration(milliseconds: 300));
    }
    expect(_Web.js.last, allOf(startsWith('replayGhost({"track":{"available":true'), contains('"name":"swing 1, ')));

    void closed() => _Web.error!(
      const WebResourceError(
        errorCode: 2,
        description: '',
        errorType: WebResourceErrorType.webContentProcessTerminated,
      ),
    );
    closed();
    await tester.pump();
    expect(find.textContaining('Setting up'), findsOneWidget);
    expect(_Web.loads, 2);
    _Web.finished!('');
    expect(_Web.js.last, allOf(startsWith('replayOpen({'), contains('"look":"dark"')));
    closed();
    closed();
    await tester.pump();
    expect(_Web.loads, 3);
    expect(find.textContaining('The phone closed the 3D replay'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });
}

/// A web view that only notes what it is told.
class _Web extends WebViewPlatform {
  static final js = <String>[];
  static int loads = 0;
  static void Function(String)? finished;
  static void Function(WebResourceError)? error;
  static void Function(JavaScriptMessage)? say;
  @override
  PlatformWebViewController createPlatformWebViewController(PlatformWebViewControllerCreationParams params) =>
      _Controller(params);
  @override
  PlatformNavigationDelegate createPlatformNavigationDelegate(PlatformNavigationDelegateCreationParams params) =>
      _Delegate(params);
  @override
  PlatformWebViewWidget createPlatformWebViewWidget(PlatformWebViewWidgetCreationParams params) => _Widget(params);
}

class _Controller extends PlatformWebViewController {
  _Controller(super.params) : super.implementation();
  @override
  Future<void> setJavaScriptMode(JavaScriptMode mode) async {}
  @override
  Future<void> addJavaScriptChannel(JavaScriptChannelParams p) async => _Web.say = p.onMessageReceived;
  @override
  Future<void> setPlatformNavigationDelegate(PlatformNavigationDelegate handler) async {}
  @override
  Future<void> loadFlutterAsset(String key) async {
    expect(File(key).existsSync(), isTrue);
    _Web.loads++;
  }

  @override
  Future<void> runJavaScript(String x) async => _Web.js.add(x);
}

class _Delegate extends PlatformNavigationDelegate {
  _Delegate(super.params) : super.implementation();
  @override
  Future<void> setOnPageFinished(PageEventCallback f) async => _Web.finished = f;
  @override
  Future<void> setOnWebResourceError(WebResourceErrorCallback f) async => _Web.error = f;
}

class _Widget extends PlatformWebViewWidget {
  _Widget(super.params) : super.implementation();
  @override
  Widget build(BuildContext context) => const SizedBox();
}
