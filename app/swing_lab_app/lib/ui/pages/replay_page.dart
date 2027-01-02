// A swing in 3D: Swing Lab's own replay (web/static/replay), packed into the app (replay/build.mjs) and shown in a web view, so
// it needs neither the Mac nor the internet. The app works out the club's turn and place from the recording and hands them over.
import 'dart:async';
import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../../data/swing_store.dart';
import '../../logic/days.dart';
import '../../logic/strike.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';

/// [view]: the camera to start with (replay/page.js), as "shot".
void openReplay(BuildContext context, AppModel model, DaySwing s, {String? view}) => Navigator.of(context).push(
  MaterialPageRoute(
    builder: (_) => ReplayPage(model: model, swing: s, view: view),
  ),
);

/// The numbers Swing Lab's ball flight takes (web/static/flight/shot.js, and core/rangeof.js for the ±), as its pages have them.
const _flightNumbers = [
  'v2_speed_c_mps',
  'v2_dyn_loft_deg',
  'v2_face_deg',
  'v2_attack_deg_experimental',
  'v2_path_deg_experimental',
];

/// Does this swing have every number the ball flight takes? (The page may still find that they can't be right.)
bool canFly(SwingEntry e) =>
    _flightNumbers.every((k) => e.num(k) != null) &&
    e.club != 'Putter' &&
    e.num('v2_impact_ms') != null &&
    (e.values['v2_motion'] ?? '').isEmpty;

/// What replay/page.js replayOpen() takes for this swing, or null when its recording can't show one.
@visibleForTesting
Future<Map<String, Object?>?> replayAsk(AppModel m, SwingEntry e) async {
  final clubs = m.link.clubs, club = clubs.spec(e.club);
  final track = await m.paths.trackFor(e, lieDeg: club.lieDeg);
  if (track == null) return null;
  Strike? k;
  try {
    k = await m.strikes.of(e);
  } catch (_) {
    // the ball is met in the middle, then
  }
  final ball = e.ball == true || track['place_from'] == 'ball', axes = track['axes'] as Map;
  return {
    'track': {
      ...track,
      'tee_in': ?(ball ? e.teeIn : null),
      'club': {
        'name': club.name,
        'length_in': club.lengthIn,
        'loft_deg': club.loftDeg,
        'lie_deg': club.lieDeg,
        'length_m': (club.lengthIn - clubs.hands) * 0.0254,
      },
      'align': {'source': axes['source'], 'head': e.said['v2_head']},
    },
    'ball': ball,
    if (k?.toe != null && k?.high != null)
      'spot': {
        'toe': k!.toe,
        'high': k.high,
        'pm': {'toe': k.pmToe, 'high': k.pmHigh},
      },
    'swing': {
      'club': e.club,
      for (final k in [..._flightNumbers, 'v2_gap_bridged_ms']) k: ?e.num(k),
      for (final k in ['fw', 'v2_ball', 'v2_head', 'v2_aligned', 'v2_uncertain', 'v2_motion']) k: ?e.values[k],
    },
    'note': [
      track.containsKey('head_at')
          ? ball
                ? "Worked out from the club's sensor and brought back to the ball at impact. The numbers are estimates."
                : "Worked out from the club's sensor. The numbers are estimates. With no ball hit it isn't brought back to the start: ${track['place_from'] == 'video'
                      ? 'where it passes at the bottom is read from the video.'
                      : track['place_from'] == 'hands'
                      ? 'the spot it passes at the bottom is usually within about 3 inches.'
                      : "this wasn't a full swing like the ones it was checked on, so the spot it passes at the bottom can be 10 inches off."}"
          : "The club's turn is measured. The hands are a model, and the numbers are estimates.",
      if (track['after'] != null)
        'The dashed part after the hit is estimated: the hit shakes the sensor. It carries on from the speed and direction measured at the hit, '
            'and goes over into your usual follow-through. No number comes from it.'
      else if (track['end_ms'] != null)
        ball
            ? "It ends at the hit, which shakes the sensor too much to follow the club any further."
            : 'It ends where something shook the sensor or samples are missing.',
      if ((e.said['v2_motion'] ?? '').isNotEmpty)
        'Too many sensor samples are missing before impact: from there on the drawn club is a guess.',
      if ((e.said['v2_align_warning'] ?? '').isNotEmpty) 'About the alignment: ${e.said['v2_align_warning']}.',
      if (axes['source'] == 'nominal' && (e.said['v2_head'] ?? '').isNotEmpty)
        "The app doesn't know head ${e.said['v2_head']}, so the club may be drawn turned the wrong way."
      else if (axes['source'] != 'cal')
        'The club has no alignment calibration, so its angles can be a few degrees off.',
      'Drag to look from another side.',
    ].join(' '),
  };
}

class ReplayPage extends StatefulWidget {
  final AppModel model;
  final DaySwing swing;
  final String? view;
  const ReplayPage({super.key, required this.model, required this.swing, this.view});
  @override
  State<ReplayPage> createState() => _ReplayPageState();
}

class _ReplayPageState extends State<ReplayPage> {
  WebViewController? web;
  Map<String, Object?>? ask;
  bool loaded = false, shown = false;
  String? why, look, sent;
  Timer? late;
  int again = 0;
  bool picking = false;
  String? beside; // another swing for the page, picked while it was being opened again

  @override
  void initState() {
    super.initState();
    _prepare();
  }

  @override
  void dispose() {
    late?.cancel();
    super.dispose();
  }

  void _no(String x) {
    if (mounted && !shown) setState(() => why = x);
  }

  void _wait() {
    late?.cancel();
    late = Timer(const Duration(seconds: 40), () => _no("The 3D replay didn't start on this phone."));
  }

  /// The iPhone closes a web page when memory runs short, and leaves it blank: open it again, twice at most.
  void _restart() {
    if (!mounted) return;
    setState(() => shown = loaded = false);
    if (++again > 2) {
      return _no('The phone closed the 3D replay, probably for want of memory. Go back and open it again.');
    }
    _wait();
    web?.loadFlutterAsset('assets/replay/index.html').catchError((Object e) => _no("The 3D replay didn't load ($e)."));
  }

  Future<void> _prepare() async {
    if (WebViewPlatform.instance != null) {
      final w = web = WebViewController();
      _wait();
      unawaited(() async {
        try {
          await w.setJavaScriptMode(JavaScriptMode.unrestricted);
          await w.addJavaScriptChannel('App', onMessageReceived: (m) => _said(m.message));
          await w.setNavigationDelegate(
            NavigationDelegate(
              onPageFinished: (_) {
                loaded = true;
                _open();
              },
              onWebResourceError: (e) => e.errorType == WebResourceErrorType.webContentProcessTerminated
                  ? _restart()
                  : _no("The 3D replay didn't load (${e.description})."),
            ),
          );
          await w.loadFlutterAsset('assets/replay/index.html');
        } catch (e) {
          _no("The 3D replay didn't load ($e).");
        }
      }());
    }
    Map<String, Object?>? got;
    try {
      got = await replayAsk(widget.model, widget.swing.e);
    } catch (_) {
      // said below
    }
    if (!mounted) return;
    if (got == null) return _no("This swing's recording can't be shown in 3D.");
    if (web == null) return _no("This device can't show the 3D replay.");
    ask = got;
    _open();
  }

  void _said(String x) {
    if (!mounted) return;
    if (x == 'compare') return unawaited(_compare());
    late?.cancel();
    if (x == 'ready') {
      setState(() {
        shown = true;
        why = null;
      });
      if (sent != look) _look();
      if (beside case final js?) {
        beside = null;
        _run(js);
      }
    } else {
      _no("The 3D replay can't be shown (${x.replaceFirst('no: ', '')}).");
    }
  }

  /// Another swing beside this one: picked from a list, the same day's first, and lined up at impact by the page.
  Future<void> _compare() async {
    if (picking) return; // tapped twice
    picking = true;
    try {
      await _pick();
    } finally {
      picking = false;
    }
  }

  Future<void> _pick() async {
    final s = widget.swing, all = numbered(widget.model.link.store).reversed.where((x) => x.e.file != s.e.file);
    final list = [...all.where((x) => x.day == s.day), ...all.where((x) => x.day != s.day)].take(40).toList();
    final t = SL.of(context);
    final other = await showModalBottomSheet<DaySwing>(
      context: context,
      useSafeArea: true,
      showDragHandle: true,
      backgroundColor: t.bg,
      builder: (context) => list.isEmpty
          ? Padding(
              padding: const EdgeInsets.fromLTRB(edge, 0, edge, 40),
              child: Text('There is no other swing on this phone.', style: t.text(16)),
            )
          : ListView(
              children: [
                for (final x in list)
                  ListTile(
                    title: Text('Swing ${x.n}, ${x.e.club}', style: t.text(16, weight: FontWeight.w600)),
                    subtitle: Text(x.day == s.day ? 'The same day' : dayTitle(x.day), style: t.quiet(14)),
                    onTap: () => Navigator.of(context).pop(x),
                  ),
              ],
            ),
    );
    if (other == null || !mounted) return;
    Map<String, Object?>? got;
    try {
      got = await replayAsk(widget.model, other.e);
    } catch (_) {
      // said below
    }
    if (!mounted) return;
    if (got == null) {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text("Swing ${other.n}'s recording can't be shown in 3D.")));
      return;
    }
    final name = other.day == s.day ? 'swing ${other.n}' : 'swing ${other.n}, ${dayTitle(other.day)}';
    final js = 'replayGhost(${jsonEncode({'track': got['track'], 'name': name})})';
    if (shown) {
      await _run(js);
    } else {
      beside = js;
    }
  }

  /// Once both the page and the swing are there.
  void _open() {
    final a = ask, l = look;
    if (!loaded || a == null || l == null) return;
    sent = l;
    _run('replayOpen(${jsonEncode({...a, 'look': l, 'view': ?widget.view})})');
  }

  void _look() {
    sent = look;
    _run('replayLook(${jsonEncode(look)})');
  }

  /// The page's functions answer later, and a web view can't hand a promise back: so the 0.
  Future<void> _run(String js) async {
    try {
      await web?.runJavaScript('$js; 0');
    } catch (e) {
      _no("The 3D replay didn't start ($e).");
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final now = SL.of(context).night ? 'dark' : 'light', was = look;
    look = now;
    if (was != null && was != now && shown) {
      _look();
    } else if (was == null) {
      _open();
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), w = web;
    return Scaffold(
      appBar: topBar(context, back: true),
      backgroundColor: t.bg,
      body: Stack(
        fit: StackFit.expand,
        children: [
          if (w != null) WebViewWidget(controller: w),
          if (!shown)
            Container(
              color: t.bg,
              alignment: Alignment.center,
              padding: const EdgeInsets.all(28),
              child: why != null
                  ? Text(why!, textAlign: TextAlign.center, style: t.text(16))
                  : Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const CircularProgressIndicator.adaptive(),
                        const SizedBox(height: 14),
                        Text('Setting up swing ${widget.swing.n} in 3D…', style: t.quiet(15.5)),
                      ],
                    ),
            ),
        ],
      ),
    );
  }
}
