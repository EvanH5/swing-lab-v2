// Settings (the gear), as on the website: which of the two looks, goals, and the club: which club the sensor is
// in, its length if it isn't standard, and how long it stays armed. Loft, lie and where the hands
// hold the grip aren't asked for: the standard values for the club are used (user, 2026-11-26), and
// the assembled club's own measurements go in once it's measured. All saved on the phone; the club's
// settings go to the club when it's connected.
import 'package:material_ui/material_ui.dart';

import '../../data/club_link.dart';
import '../../data/clubs.dart';
import '../../data/mac_sync.dart';
import '../share.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';
import 'deleted_page.dart';

class SettingsPage extends StatefulWidget {
  final AppModel model;
  const SettingsPage({super.key, required this.model});
  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<SettingsPage> {
  final tempo = TextEditingController(),
      tempoTol = TextEditingController(),
      faceTol = TextEditingController(),
      speed = TextEditingController();
  final len = TextEditingController(), arm = TextEditingController(), mac = TextEditingController();
  String macMsg = '', pairMsg = '';
  final code = TextEditingController();
  bool pairing = false;
  bool confirmed = false;
  String goalsMsg = '', clubsMsg = '';

  AppModel get m => widget.model;
  Clubs get clubs => m.link.clubs;

  @override
  void initState() {
    super.initState();
    _fillGoals();
    confirmed = m.prefs.goals.tempoConfirmed;
    mac.text = m.prefs.macUrl;
    _fillClub();
  }

  void _fillGoals() {
    final g = m.prefs.goals;
    tempo.text = _t(g.tempoRatio);
    tempoTol.text = _t(g.tempoTolPct);
    faceTol.text = _t(g.faceTolDeg);
    speed.text = g.speedTargetMph == null ? '' : _t(g.speedTargetMph!);
  }

  String _t(double v) => v == v.roundToDouble() ? v.toStringAsFixed(0) : '$v';

  void _fillClub() {
    final o = clubs.own[clubKey(clubs.current)] ?? {};
    String t(double? x) => x == null ? '' : _t(x);
    len.text = t(o['length_in']);
    arm.text = clubs.armTimeoutS == 60 ? '' : '${clubs.armTimeoutS}';
  }

  double? _d(TextEditingController c) => double.tryParse(c.text.trim().replaceAll(',', '.'));

  /// " Changed to what works: …" when a typed value was outside its range (or not a number), else "".
  String _changed(Map<String, (TextEditingController, double?)> f) {
    final c = [
      for (final MapEntry(:key, value: (box, saved)) in f.entries)
        if (box.text.trim().isNotEmpty && _d(box) != saved)
          '$key ${saved == null ? 'not a number, left out' : _t(saved)}',
    ];
    return c.isEmpty ? '' : ' Changed to what works: ${c.join(', ')}.';
  }

  Future<void> _saveGoals() async {
    final g = m.prefs.goals;
    g.tempoRatio = (_d(tempo) ?? g.tempoRatio).clamp(1, 6);
    g.tempoTolPct = (_d(tempoTol) ?? g.tempoTolPct).clamp(1, 30);
    g.faceTolDeg = (_d(faceTol) ?? g.faceTolDeg).clamp(0.5, 15);
    g.speedTargetMph = _d(speed)?.clamp(10, 150);
    g.tempoConfirmed = confirmed;
    await m.savePrefs();
    if (!mounted) return;
    FocusScope.of(context).unfocus();
    setState(() {
      goalsMsg =
          'Saved.${_changed({'tempo': (tempo, g.tempoRatio), 'tempo ±': (tempoTol, g.tempoTolPct), 'face ±': (faceTol, g.faceTolDeg), 'speed': (speed, g.speedTargetMph)})}';
      _fillGoals();
    });
  }

  Future<void> _setLook(String v) async {
    await m.setLook(v);
    if (mounted) setState(() {});
  }

  Future<void> _saveClub() async {
    final own = Map<String, double>.of(clubs.own[clubKey(clubs.current)] ?? {})..remove('length_in');
    if (_d(len) != null) own['length_in'] = _d(len)!.clamp(25, 50);
    own.isEmpty ? clubs.own.remove(clubKey(clubs.current)) : clubs.own[clubKey(clubs.current)] = own;
    clubs.armTimeoutS = (_d(arm) ?? 60).round().clamp(10, 600);
    await m.link.setClub(clubs.current);
    if (!mounted) return;
    FocusScope.of(context).unfocus();
    setState(() {
      clubsMsg =
          '${m.link.state == LinkState.connected ? 'Saved and sent to the club.' : 'Saved. Sent to the club when it connects.'}'
          '${_changed({'length': (len, own['length_in']), 'stay armed': (arm, clubs.armTimeoutS.toDouble())})}';
      _fillClub();
    });
  }

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    var strip = false;
    Widget section(String title, List<Widget> body) => Band(
      sand: strip = !strip,
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [BandTitle(title), ...body]),
    );
    Widget says(String s) => Expanded(child: Text(s, style: t.quiet(14)));
    Widget note(String s) => Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Text(s, style: t.quiet(14)),
    );
    Widget field(String label, TextEditingController c, String hint, String unit) => Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(label, style: t.text(15, weight: FontWeight.w600)),
          const SizedBox(height: 5),
          Row(
            children: [
              SizedBox(
                width: 110,
                child: TextField(
                  controller: c,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(hintText: hint),
                ),
              ),
              const SizedBox(width: 6),
              Text(unit, style: t.quiet(14)),
            ],
          ),
        ],
      ),
    );
    final typ = typicalClubs.firstWhere(
      (c) => clubKey(c.name) == clubKey(clubs.current),
      orElse: () => typicalClubs[12],
    );
    final names = [
      ...typicalClubs.map((c) => c.name),
      if (!typicalClubs.any((c) => c.name == clubs.current)) clubs.current,
    ];

    return Scaffold(
      appBar: topBar(context, back: true),
      body: PageList(
        // the number keyboard has no Done key: scrolling puts it away
        keyboard: ScrollViewKeyboardDismissBehavior.onDrag,
        children: [
          const PageHead(
            'Settings',
            lede: 'Saved on this phone. The club\'s settings go to the club when it\'s connected.',
          ),
          section('Looks', [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final (key, name, under) in const [
                  ('light', 'Modern clubhouse', 'light'),
                  ('dark', 'Night range', 'dark'),
                ]) ...[
                  if (key == 'dark') const SizedBox(width: 14),
                  Expanded(
                    child: _Look(
                      key: Key('look-$key'),
                      name: name,
                      under: under,
                      night: key == 'dark',
                      on: m.prefs.appearance == key,
                      onTap: () => _setLook(key),
                    ),
                  ),
                ],
              ],
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                Expanded(child: Text('Follow the phone\'s own light or dark setting', style: t.text(15.5))),
                Switch.adaptive(
                  value: m.prefs.appearance == 'device',
                  onChanged: (v) => _setLook(
                    v
                        ? 'device'
                        : t.night
                        ? 'dark'
                        : 'light',
                  ),
                ),
              ],
            ),
          ]),
          section('Goals', [
            Text(
              'Your targets: the goal rows, the verdicts and the tips check each swing against these.',
              style: t.quiet(14),
            ),
            const SizedBox(height: 12),
            field('Tempo target', tempo, '3', ': 1'),
            field('Tempo within ±', tempoTol, '8', '%'),
            field('Face at impact within ±', faceTol, '2', '°'),
            field('Club speed target', speed, 'none', 'mph'),
            Row(
              children: [
                Checkbox.adaptive(value: confirmed, onChanged: (v) => setState(() => confirmed = v ?? false)),
                Expanded(child: Text('I\'ve confirmed the tempo target', style: t.text(15.5))),
              ],
            ),
            const SizedBox(height: 6),
            Row(
              children: [
                SLButton('Save goals', primary: true, onPressed: _saveGoals),
                const SizedBox(width: 12),
                says(goalsMsg),
              ],
            ),
          ]),
          section('Club', [
            Text('Club in use', style: t.text(15, weight: FontWeight.w600)),
            const SizedBox(height: 5),
            DropdownButtonFormField<String>(
              initialValue: clubs.current,
              isExpanded: true,
              dropdownColor: t.panel,
              style: t.text(15.5, weight: FontWeight.w600),
              items: [for (final n in names) DropdownMenuItem(value: n, child: Text(n))],
              onChanged: (v) async {
                if (v == null) return;
                await m.link.setClub(v);
                setState(_fillClub);
              },
            ),
            const SizedBox(height: 14),
            field('Length (only if not standard)', len, _t(typ.lengthIn), 'in'),
            field('Stay armed without a swing', arm, '60', 's'),
            note(
              'Empty boxes use the standard ${clubs.current} (${_t(typ.lengthIn)} in) and 60 s. Loft and lie are the club\'s standard values.',
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                SLButton('Save', primary: true, onPressed: _saveClub),
                const SizedBox(width: 12),
                says(clubsMsg),
              ],
            ),
          ]),
          section('Swings', [_swings(context)]),
          section('Swing Lab on your Mac', [
            Text(
              'The app works without it. With the Mac\'s address, the laptop button at the top opens Swing Lab from the Mac '
              '(the Lab tools, videos and replay), and your swings can go there. '
              'On the Mac: Swing Lab › Settings › Phone access on. First time: trust Swing Lab\'s certificate on this phone and pair with the code from Lab › Record.',
              style: t.quiet(14),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: mac,
              keyboardType: TextInputType.url,
              autocorrect: false,
              decoration: const InputDecoration(hintText: 'https://your-mac.local:8767/'),
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                SLButton(
                  'Save',
                  primary: true,
                  onPressed: () async {
                    m.prefs.macUrl = mac.text.trim();
                    await m.savePrefs();
                    setState(
                      () => macMsg = m.prefs.macUrl.isEmpty
                          ? 'Saved: no Mac.'
                          : 'Saved. The laptop button on the main pages opens it.',
                    );
                  },
                ),
                const SizedBox(width: 12),
                says(macMsg),
              ],
            ),
            const SizedBox(height: 18),
            _sendSwings(context),
          ]),
        ],
      ),
    );
  }

  /// Pair with the Mac for sending swings (same 6-digit code as the camera page), send them, or share them
  /// (AirDrop / Files) when the Mac can't be reached.
  Widget _sendSwings(BuildContext context) {
    final t = SL.of(context);
    final small = t.quiet(14);
    return ListenableBuilder(
      listenable: m.changes,
      builder: (context, _) {
        final p = m.pairing;
        final unsent = m.link.store.unsent.length;
        final refused =
            m.link.store.swings.where((s) => s.macError != null && s.deletedAt == null).length +
            m.clips.all.where((c) => c.macError != null).length;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Send swings to the Mac', style: t.display(21)),
            const SizedBox(height: 5),
            Text(
              p == null
                  ? 'Swings from the club are kept on this phone. Pair once to send them to Swing Lab on the Mac '
                        '(they then appear there like swings recorded on the Mac). Pairing the Mac\'s Swing Lab page '
                        'in the app does it too. Code: Lab › Record on the Mac.'
                  : 'Paired with ${Uri.parse(p.url).host} as "${p.name}". $unsent swing${unsent == 1 ? '' : 's'} not on the Mac yet; '
                        '${m.prefs.autoSend ? 'they go by themselves when a practice is over and when you open the app, if the Mac can be reached.' : 'they go when you press Send to Mac.'}',
              style: small,
            ),
            if (p != null)
              Row(
                children: [
                  Expanded(child: Text('Send swings by themselves', style: t.text(15.5))),
                  Switch.adaptive(
                    value: m.prefs.autoSend,
                    onChanged: (v) async {
                      m.prefs.autoSend = v;
                      await m.savePrefs();
                      await m.sendIfWanted();
                    },
                  ),
                ],
              ),
            if (p != null && (m.filmer != null || m.clips.all.isNotEmpty))
              Row(
                children: [
                  Expanded(child: Text('Send their videos too (about 25 MB each)', style: t.text(15.5))),
                  Switch.adaptive(
                    value: m.prefs.sendVideos,
                    onChanged: (v) async {
                      m.prefs.sendVideos = v;
                      await m.savePrefs();
                      await m.sendIfWanted();
                    },
                  ),
                ],
              ),
            const SizedBox(height: 10),
            Row(
              children: [
                SizedBox(
                  width: 150,
                  child: TextField(
                    controller: code,
                    keyboardType: TextInputType.number,
                    maxLength: 6,
                    decoration: const InputDecoration(hintText: '6-digit code', counterText: ''),
                  ),
                ),
                const SizedBox(width: 10),
                SLButton(p == null ? 'Pair' : 'Pair again', primary: p == null, onPressed: pairing ? null : _pair),
              ],
            ),
            if (pairMsg.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(pairMsg, style: small),
              ),
            const SizedBox(height: 10),
            Wrap(
              spacing: 10,
              runSpacing: 8,
              children: [
                SLButton(
                  'Send to Mac',
                  primary: p != null,
                  onPressed: p == null || m.sync.busy || m.clipSync.busy ? null : _send,
                ),
                SLButton('Share swings…', onPressed: unsent == 0 ? null : () => shareSwings(context, m)),
                if (refused > 0)
                  SLButton(
                    'Try $refused refused again',
                    onPressed: () async {
                      await m.sync.retryRefused();
                      await m.clipSync.retryRefused();
                    },
                  ),
              ],
            ),
            if (m.link.store.clubless.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text('${m.link.store.clubless.length} not sent: set the club on the swing first.', style: small),
              ),
            if (m.sync.message.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(m.sync.message, style: small),
              ),
            if (m.clipSync.message.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(m.clipSync.message, style: small),
              ),
          ],
        );
      },
    );
  }

  Future<void> _pair() async {
    final url = m.prefs.macUrl.trim();
    if (url.isEmpty) return setState(() => pairMsg = 'Save the Mac\'s address above first.');
    setState(() {
      pairing = true;
      pairMsg = 'Pairing…';
    });
    try {
      final p = await HttpMacApi.pair(url, code.text, phoneName());
      await m.setPairing(p);
      code.clear();
      pairMsg = 'Paired.';
      await m.sendIfWanted();
    } catch (e) {
      pairMsg = 'Not paired: $e';
    } finally {
      if (mounted) setState(() => pairing = false);
    }
  }

  Future<void> _send() async {
    try {
      await m.sync.send();
      await m.sync.sendTees();
      if (m.prefs.sendVideos) await m.clipSync.send();
      await m.sync.askPaths();
    } catch (_) {
      // the message says why
    }
  }

  /// The swings kept here: how many, how much room, and the recently deleted ones.
  Widget _swings(BuildContext context) {
    final t = SL.of(context);
    final store = m.link.store;
    return ListenableBuilder(
      listenable: store,
      builder: (context, _) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          FutureBuilder<int>(
            future: store.sizeOnDisk(),
            builder: (context, size) => Text(
              '${store.list.length} swing${store.list.length == 1 ? '' : 's'} on this phone'
              '${size.data == null ? '' : ', ${(size.data! / 1e6).toStringAsFixed(1)} MB'}. '
              'They stay when the app is updated, but go if you delete the app. Your phone\'s own backup includes them.',
              style: t.quiet(14),
            ),
          ),
          const SizedBox(height: 10),
          SLButton(
            'Recently deleted (${store.deleted.length})',
            onPressed: store.deleted.isEmpty
                ? null
                : () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => DeletedPage(store: store))),
          ),
        ],
      ),
    );
  }
}

/// One of the two looks, shown by its own picture and letters.
class _Look extends StatelessWidget {
  final String name, under;
  final bool night, on;
  final VoidCallback onTap;
  const _Look({
    super.key,
    required this.name,
    required this.under,
    required this.night,
    required this.on,
    required this.onTap,
  });
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), look = night ? SL.dark : SL.light;
    return Tappable(
      selected: on,
      label: '$name, $under',
      onTap: onTap,
      child: ExcludeSemantics(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Container(
              foregroundDecoration: BoxDecoration(
                border: Border.all(color: on ? t.pop : Colors.transparent, width: 3),
                borderRadius: BorderRadius.circular(10),
              ),
              clipBehavior: Clip.antiAlias,
              decoration: BoxDecoration(borderRadius: BorderRadius.circular(10), color: look.brand),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Image.asset(
                    'assets/scenery/club-${night ? 'night' : 'day'}.jpg',
                    height: 96,
                    width: double.infinity,
                    fit: BoxFit.cover,
                    cacheHeight: 400,
                  ),
                  Padding(
                    padding: const EdgeInsets.fromLTRB(12, 10, 12, 12),
                    child: MediaQuery.withNoTextScaling(
                      child: Text('64.2', style: look.display(30, color: look.onBrand, height: 1)),
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 8),
            Text(name, style: t.text(15.5, weight: FontWeight.w600, height: 1.2)),
            Text(on ? '$under, in use' : under, style: t.quiet(14)),
          ],
        ),
      ),
    );
  }
}
