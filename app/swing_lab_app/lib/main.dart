// Swing Lab for the phone (iPhone and Android): connect to the club over Bluetooth, arm it, receive
// every swing (kept on the phone), and read it the way the Swing Lab website shows it. See app/README.md.
import 'dart:async';
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:path_provider/path_provider.dart';

import 'ble/ble_transport.dart';
import 'ble/sim_club.dart';
import 'data/club_link.dart';
import 'camera/slowmo_camera.dart';
import 'data/clips.dart';
import 'data/mac_sync.dart';
import 'data/clubs.dart';
import 'data/lab_store.dart';
import 'data/swing_store.dart';
import 'logic/goals.dart';
import 'protocol/record.dart';
import 'ui/shell.dart';
import 'ui/tokens.dart';
import 'web/mac_swing_lab.dart';

/// The real radio: find the club, connect, report its info.
Future<Connection?> bleConnector() async {
  final problem = await BleTransport.ready();
  if (problem != null) throw problem;
  final d = await BleTransport.findClub();
  if (d == null) return null;
  final t = await BleTransport.connect(d);
  final info = await t.readInfo();
  return (t, info, t.close, t.lost);
}

/// Developer screenshots only (`--dart-define=SWINGLAB_DEMO_DIR=<folder of .rec files>`, e.g. the
/// firmware tests' simulated swings): fills an empty phone with those swings, spread over the last hour.
const _demoDir = String.fromEnvironment('SWINGLAB_DEMO_DIR');

Future<void> _demo(SwingStore store) async {
  if (_demoDir.isEmpty || store.swings.isNotEmpty) return;
  final files = Directory(_demoDir).listSync().whereType<File>().where((f) => f.path.endsWith('.rec')).toList()
    ..sort((a, b) => a.path.compareTo(b.path));
  final now = DateTime.now();
  for (var i = 0; i < files.length; i++) {
    final rec = SwingRecord.parse(await files[i].readAsBytes());
    await store.add(
      rec,
      club: '7 Iron',
      time: now.subtract(Duration(minutes: (files.length - i) * 4)),
      timeSource: 'demo',
    );
  }
}

/// The simulated club instead (developer runs in the iPhone simulator, see ble/sim_club.dart).
Future<Connection?> simConnector() async {
  final t = await SimClubTransport.connect();
  return t == null ? null : (t, 'simulated club', t.close, t.lost);
}

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final docs = await getApplicationDocumentsDirectory();
  final store = SwingStore(Directory('${docs.path}/swings'));
  await store.load();
  await _demo(store);
  final clips = ClipStore(Directory('${docs.path}/clips'));
  try {
    await clips.load(purged: store.purged);
  } catch (_) {} // the swings open without their videos
  final lab = LabStore(Directory('${docs.path}/lab'), store);
  await lab.load();
  final link = ClubLink(
    store: store,
    clubs: await Clubs.load(),
    connector: simClub.isEmpty ? bleConnector : simConnector,
  );
  // swings from the simulated club never go to the Mac: they would become real sessions there
  runApp(
    SwingLabApp(
      model: AppModel(
        link,
        await Prefs.load(),
        pairing: await MacPairing.load(),
        api: simClub.isEmpty ? null : () => null,
        clips: clips,
        camera: IPhoneCamera.here(),
        lab: lab,
      ),
    ),
  );
}

class SwingLabApp extends StatefulWidget {
  final AppModel model;
  const SwingLabApp({super.key, required this.model});
  @override
  State<SwingLabApp> createState() => _SwingLabAppState();
}

class _SwingLabAppState extends State<SwingLabApp> with WidgetsBindingObserver {
  AppModel get m => widget.model;
  bool _clubWasOn = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    m.link.addListener(_linkChanged);
    m.sendIfWanted();
  }

  /// The practice is over (Done): its swings can go to the Mac together.
  void _linkChanged() {
    final on = m.link.running;
    if (_clubWasOn && !on) m.sendIfWanted();
    _clubWasOn = on;
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    // the app shutting down puts the club to sleep (user, 2026-11-26). If the phone kills the app
    // without warning, the club sleeps by itself 2 min after the connection ends.
    if (s == AppLifecycleState.detached) m.link.stop();
    if (s == AppLifecycleState.resumed) {
      unawaited(m.lab.closeOld());
      m.sendIfWanted();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    m.link.removeListener(_linkChanged);
    m.link.stop();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.model,
    builder: (context, _) => MaterialApp(
      title: 'Swing Lab',
      debugShowCheckedModeBanner: false,
      theme: swingTheme(Brightness.light),
      darkTheme: swingTheme(Brightness.dark),
      themeMode: switch (widget.model.prefs.appearance) {
        'light' => ThemeMode.light,
        'dark' => ThemeMode.dark,
        _ => ThemeMode.system,
      },
      // the phone's text size, up to a size the rows still fit in
      builder: (context, child) => MediaQuery.withClampedTextScaling(maxScaleFactor: 1.6, child: child!),
      home: _Home(model: widget.model),
    ),
  );
}

/// The app's own screens. Swing Lab on the Mac is an extra: the laptop button opens it (when Settings has its
/// address), and a Mac that can't be reached leaves a note here saying why.
class _Home extends StatefulWidget {
  final AppModel model;
  const _Home({required this.model});
  @override
  State<_Home> createState() => _HomeState();
}

class _HomeState extends State<_Home> {
  String? why; // the last try to open the Mac's Swing Lab failed
  AppModel get m => widget.model;

  void _openMac() {
    final url = m.prefs.macUrl.trim();
    setState(() => why = null);
    if (m.pairedWith(url)) m.sendIfWanted();
    late final Route<void> route;
    route = MaterialPageRoute(
      builder: (_) => MacSwingLab(
        url: url,
        onToken: (tok) => _tokenFromPage(url, tok),
        onUnreachable: (w) {
          if (route.isActive) Navigator.of(context).removeRoute(route);
          if (mounted) setState(() => why = w.replaceFirst(RegExp(r'\.$'), ''));
        },
      ),
    );
    Navigator.of(context).push(route);
  }

  /// The page is paired: take its token for sending swings (once per token), then send.
  Future<void> _tokenFromPage(String url, String token) async {
    try {
      if (await m.adoptToken(url, token)) await m.sendIfWanted();
    } catch (_) {
      // the Mac's CA couldn't be fetched: next time the page loads
    }
  }

  @override
  Widget build(BuildContext context) => Shell(
    model: m,
    onOpenMac: m.prefs.macUrl.trim().isEmpty ? null : _openMac,
    notice: why != null
        ? 'Swing Lab on your Mac isn\'t reachable ($why). '
              'On the Mac: Swing Lab running, Settings › Phone access on, same Wi-Fi.'
        : m.link.store.repaired.isEmpty
        ? null
        : m.link.store.repaired,
    onRetry: why == null ? null : _openMac,
    onDismiss: () => setState(() => why != null ? why = null : m.link.store.repaired = ''),
  );
}
