// The frame around every page, as on the website at phone width: the top bar (flag and "Swing Lab", the look switch,
// settings) and the bottom tab bar (Today, Swings, Progress, Lab, Club).
import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../camera/screen.dart';
import '../camera/slowmo_camera.dart';
import '../data/clips.dart';
import '../data/club_link.dart';
import '../data/filmer.dart';
import '../data/lab_store.dart';
import '../data/lab_sync.dart';
import '../data/mac_sync.dart';
import '../data/paths.dart';
import '../data/strikes.dart';
import '../logic/days.dart';
import '../logic/goals.dart';
import '../logic/lab_tests.dart';
import 'icons.dart';
import 'pages/club_page.dart';
import 'pages/lab_page.dart';
import 'pages/progress_page.dart';
import 'pages/settings_page.dart';
import 'pages/swing_page.dart';
import 'pages/swings_page.dart';
import 'pages/today_page.dart';
import 'share.dart';
import 'tokens.dart';
import 'widgets.dart';

/// What every page needs: the club link (swings, clubs), the phone's preferences, and sending the swings to
/// Swing Lab on the Mac (the pairing and MacSync).
class AppModel extends ChangeNotifier {
  final ClubLink link;
  final Prefs prefs;
  MacPairing? pairing;
  late final MacSync sync;
  late final ClipSync clipSync;

  /// The videos on this phone, and the camera that makes them (null: this phone has none the app can use).
  final ClipStore clips;
  late final Filmer? filmer;

  /// Where each swing met the ball (worked out from its recording when a page asks).
  late final strikes = Strikes(link.store);
  late final paths = Paths(link.store);

  /// The Lab's test day, and sending its sheet to the Mac.
  final LabStore lab;
  late final LabSync labSync;
  AppModel(
    this.link,
    this.prefs, {
    this.pairing,
    MacApi? Function()? api,
    ClipStore? clips,
    SlowMoCamera? camera,
    LabStore? lab,
  }) : clips = clips ?? ClipStore(Directory('${link.store.dir.path}/clips')),
       lab = lab ?? LabStore(Directory('${link.store.dir.path}/lab'), link.store) {
    filmer = camera == null ? null : Filmer(camera: camera, link: link, clips: this.clips);
    final to = api ?? () => pairing == null ? null : HttpMacApi.forPairing(pairing!);
    sync = MacSync(
      store: link.store,
      api: to,
      clips: this.clips,
      groupOf: (e) => labTest(this.lab.run?.swings.where((s) => s.sha == e.sha256).firstOrNull?.test)?.title,
    );
    clipSync = ClipSync(store: link.store, clips: this.clips, api: to);
    labSync = LabSync(
      lab: this.lab,
      strikes: strikes,
      clips: this.clips,
      api: to,
      phone: () => pairing?.name ?? phoneName(),
    );
    this.lab.addListener(_labChanged);
    link.addListener(_linkChanged);
    link.arrivals.listen((_) => stayAwake());
    link.store.addListener(paths.rereadAll);
    unawaited(paths.rereadAll());
    _labChanged();
  }

  LabTest? _was;

  void _labChanged() {
    final t = lab.active;
    if (t == _was) return;
    _was = t;
    link.armFor = t?.armFor;
    t == null ? _letSleep() : stayAwake();
  }

  bool _armedWas = false;

  void _linkChanged() {
    final st = link.status;
    if (link.state == LinkState.connected && st != null && link.receiving == null && lab.active != null) {
      unawaited(lab.clubSeen(st.newestId, st.unsent));
    }
    if (link.armed && !_armedWas) stayAwake();
    _armedWas = link.armed;
  }

  Timer? _awake;

  /// While a test is going, the phone's screen and the club stay on: for half an hour from the last thing that happened.
  void stayAwake() {
    if (lab.active == null) return;
    const long = Duration(minutes: 30);
    link.awakeUntil = DateTime.now().add(long);
    if (_awake == null) unawaited(keepScreenOn(true));
    _awake?.cancel();
    _awake = Timer(long, _letSleep);
  }

  void _letSleep() {
    link.awakeUntil = null;
    if (_awake != null) unawaited(keepScreenOn(false));
    _awake?.cancel();
    _awake = null;
  }

  /// Everything of the test day to the Mac, one kind after the other: swings, videos, then the sheet that names them.
  /// Each says in its own message how it went. True when the Mac has it all.
  Future<bool> sendTests() async {
    try {
      await sync.retryRefused();
      await clipSync.retryRefused();
      await sync.send();
    } catch (_) {
      return false; // sync.message says why
    }
    await sync.sendTees();
    await clipSync.send();
    final sheet = await labSync.send();
    unawaited(sync.askPaths());
    return sheet && link.store.unsent.isEmpty && clipSync.unsent.isEmpty;
  }

  /// Anything a page shows changed: the preferences, the club, the swings, the sending.
  late final Listenable changes = Listenable.merge([
    this,
    link,
    link.store,
    sync,
    clips,
    ?filmer,
    clipSync,
    lab,
    labSync,
  ]);

  /// Sends the swings the Mac doesn't have, quietly, unless the player turned that off. Not while the club is in
  /// use: every send makes a new session on the Mac, so a practice goes when it's over.
  Future<void> sendIfWanted() async {
    bool wanted() => prefs.autoSend && !link.running;
    if (!wanted()) return;
    await sync.sendQuietly(wanted: wanted);
    if (wanted()) await sync.sendTees();
    await clipSync.send(wanted: () => wanted() && prefs.sendVideos);
    if (wanted() && !labSync.upToDate && sync.api() != null) await labSync.send();
    await sync.askPaths();
  }

  /// Paired with a Mac (or [p] null: forgotten). Pairing again also gives refused swings another try.
  Future<void> setPairing(MacPairing? p) async {
    pairing = p;
    if (p == null) {
      await MacPairing.forget();
    } else {
      await p.save();
      await sync.retryRefused();
      await clipSync.retryRefused();
    }
    notifyListeners();
  }

  /// Paired with this Mac (for sending swings)?
  bool pairedWith(String macUrl) => pairing != null && pairing!.isFor(macUrl);

  /// The Mac's Swing Lab page in the app was paired (its own 6-digit code; the page keeps the token): the
  /// app takes the same token for sending swings, so there is one pairing. Checked with a ping first; the
  /// Mac's CA comes from its plain-HTTP listener, as when pairing in Settings. Returns true when adopted.
  Future<bool> adoptToken(
    String macUrl,
    String token, {
    Future<String> Function(String url)? fetchCa,
    MacApi Function(MacPairing p)? apiFor,
  }) async {
    if (token.isEmpty || (pairedWith(macUrl) && pairing!.token == token)) return false;
    final pem = await (fetchCa ?? HttpMacApi.fetchCa)(macUrl);
    final p = MacPairing(Uri.parse(macUrl).replace(path: '/').toString(), token, pem, 'Swing Lab page');
    final api = (apiFor ?? HttpMacApi.forPairing)(p);
    try {
      final r = await api.call('api/phone/ping?t0=0');
      if (!r.ok) return false;
    } finally {
      if (api is HttpMacApi) api.close();
    }
    await setPairing(p);
    return true;
  }

  Future<void> savePrefs() async {
    await prefs.save();
    notifyListeners();
  }

  /// device, light or dark; shown at once, then saved.
  Future<void> setLook(String appearance) async {
    prefs.appearance = appearance;
    notifyListeners();
    await prefs.save();
  }
}

PreferredSizeWidget topBar(
  BuildContext context, {
  bool back = false,
  VoidCallback? onGear,
  VoidCallback? onMac,
  AppModel? model,
}) {
  final t = SL.of(context);
  return AppBar(
    backgroundColor: t.brand,
    foregroundColor: t.onBrand,
    systemOverlayStyle: SystemUiOverlayStyle.light,
    elevation: 0,
    scrolledUnderElevation: 0,
    automaticallyImplyLeading: back,
    titleSpacing: back ? 0 : edge,
    title: MediaQuery.withClampedTextScaling(
      maxScaleFactor: 1.2,
      child: Row(
        children: [
          SLIconView(SLIcon.flag, color: t.popOnBrand, size: 22, filledFlag: true),
          const SizedBox(width: 8),
          Flexible(
            child: Text(
              'Swing Lab',
              maxLines: 1,
              overflow: TextOverflow.fade,
              softWrap: false,
              style: t.display(21, color: t.onBrand),
            ),
          ),
        ],
      ),
    ),
    actions: [
      if (onMac != null)
        IconButton(
          tooltip: 'Swing Lab on the Mac',
          onPressed: onMac,
          icon: Icon(Icons.laptop_mac_outlined, color: t.onBrand, size: 22),
        ),
      if (model != null)
        IconButton(
          tooltip: t.night ? 'Switch to Modern clubhouse (light)' : 'Switch to Night range (dark)',
          onPressed: () => model.setLook(t.night ? 'light' : 'dark'),
          icon: Icon(t.night ? Icons.wb_sunny_outlined : Icons.nightlight_outlined, color: t.onBrand, size: 22),
        ),
      if (onGear != null)
        IconButton(
          tooltip: 'Settings',
          onPressed: onGear,
          icon: SLIconView(SLIcon.gear, color: t.onBrand, size: 22),
        ),
      const SizedBox(width: 6),
    ],
  );
}

/// The app's own screens: the club over Bluetooth and the swings on this phone. [notice] is a line above every
/// page (with [onRetry] when there is something to try again); [onOpenMac] opens Swing Lab on the Mac.
class Shell extends StatefulWidget {
  final AppModel model;
  final String? notice;
  final VoidCallback? onOpenMac, onRetry, onDismiss;
  const Shell({super.key, required this.model, this.notice, this.onOpenMac, this.onRetry, this.onDismiss});
  @override
  State<Shell> createState() => _ShellState();
}

/// Developer screenshots only (`--dart-define=SWINGLAB_DEMO_PAGE=today|swings|progress|lab|club|swing|settings`).
const _demoPage = String.fromEnvironment('SWINGLAB_DEMO_PAGE');

class _ShellState extends State<Shell> {
  int tab = const {'swings': 1, 'progress': 2, 'lab': 3, 'club': 4}[_demoPage] ?? 0;

  @override
  void initState() {
    super.initState();
    if (_demoPage == 'settings') WidgetsBinding.instance.addPostFrameCallback((_) => openSettings());
    if (_demoPage == 'swing') {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        final all = numbered(widget.model.link.store);
        if (all.isNotEmpty) openSwing(context, widget.model, all.last);
      });
    }
  }

  void openSettings() =>
      Navigator.of(context).push(MaterialPageRoute(builder: (_) => SettingsPage(model: widget.model)));

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    final m = widget.model;
    final pages = [
      TodayPage(model: m, goTab: (i) => setState(() => tab = i)),
      SwingsPage(model: m),
      ProgressPage(model: m),
      LabPage(model: m, onSettings: openSettings),
      ClubPage(model: m),
    ];
    const tabs = [
      (SLIcon.flag, 'Today'),
      (SLIcon.list, 'Swings'),
      (SLIcon.chart, 'Progress'),
      (SLIcon.lab, 'Lab'),
      (SLIcon.club, 'Club'),
    ];
    return Scaffold(
      appBar: topBar(context, model: m, onGear: openSettings, onMac: widget.onOpenMac),
      body: Column(
        children: [
          if (widget.notice != null)
            Container(
              width: double.infinity,
              color: t.warnBg,
              padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
              child: Row(
                children: [
                  Expanded(
                    child: Text(widget.notice!, style: t.text(13.5, color: t.warn)),
                  ),
                  if (widget.onRetry != null)
                    TextButton(
                      onPressed: widget.onRetry,
                      child: Text(
                        'Try again',
                        style: t.text(14, color: t.link, weight: FontWeight.w600),
                      ),
                    ),
                  if (widget.onDismiss != null)
                    IconButton(
                      tooltip: 'Close this note',
                      onPressed: widget.onDismiss,
                      icon: Icon(Icons.close, size: 18, color: t.warn),
                    ),
                ],
              ),
            ),
          Expanded(child: pages[tab]),
        ],
      ),
      bottomNavigationBar: Container(
        decoration: BoxDecoration(
          color: t.panel,
          border: Border(top: BorderSide(color: t.line)),
        ),
        child: SafeArea(
          top: false,
          child: MediaQuery.withClampedTextScaling(
            maxScaleFactor: 1.2,
            child: SizedBox(
              height: 58,
              child: Row(
                children: [
                  for (var i = 0; i < tabs.length; i++)
                    Expanded(
                      child: InkWell(
                        onTap: () => setState(() => tab = i),
                        child: Semantics(
                          selected: tab == i,
                          button: true,
                          child: Column(
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: [
                              SLIconView(tabs[i].$1, color: tab == i ? t.pop : t.muted, size: 24),
                              const SizedBox(height: 3),
                              Text(
                                tabs[i].$2,
                                style: t.text(
                                  11.5,
                                  weight: FontWeight.w600,
                                  height: 1.2,
                                  color: tab == i ? t.inkStrong : t.muted,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
