// The videos on this phone: clips/clip_<when it begins, ms>_<front|behind>_<swing's hash|free>.mov and a small index
// (index.json) with what a name can't hold: the length, where the hit is, where the Mac has it. A damaged index is made
// again from the names. A clip belongs to a swing by the hash of its recording, so a corrected club or a restored swing
// changes nothing. takes/ holds what is being filmed and is emptied at every start.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';

import 'swing_store.dart';

/// Where the phone stood (as the website's Shot video: front = its "face-on").
const views = {'front': 'From the front', 'behind': 'From behind the ball'};

/// The club's clock reaches this phone late over Bluetooth, s: on 65 filmed swings without a ball the mark came 90 ms late on average (16 to
/// 175), so this much is taken off. What is left is usually within a few hundredths of a second.
const clockLate = 0.09;

class Clip {
  final String file, view;
  final String? swing; // the first 16 letters of its swing's hash; null: filmed without the club
  final DateTime began;
  double seconds;

  /// Where in the clip the club meets the ball, s. [hitBy]: "clock" (the club's, less [clockLate]), "sound",
  /// "picture" (the Mac saw it in the video: [ClipStore.seen]) or "player".
  double? hit;
  String hitBy;
  String? mac; // the Mac's name for it, once it is there
  String? macError; // the Mac refused it (why): not sent again

  Clip(
    this.file,
    this.view,
    this.began,
    this.seconds, {
    this.swing,
    this.hit,
    this.hitBy = '',
    this.mac,
    this.macError,
  });

  static String nameFor(DateTime began, String view, String? swing) =>
      'clip_${began.millisecondsSinceEpoch}_${view}_${swing ?? 'free'}.mov';

  static final _name = RegExp(r'^clip_(\d+)_(front|behind)_([0-9a-f]{16}|free)(?:_\d+)?\.mov$');

  static Clip? fromName(String file) {
    final m = _name.firstMatch(file);
    return m == null
        ? null
        : Clip(
            file,
            m[2]!,
            DateTime.fromMillisecondsSinceEpoch(int.parse(m[1]!)),
            0,
            swing: m[3] == 'free' ? null : m[3],
          );
  }

  Map<String, dynamic> toJson() => {
    'file': file,
    'seconds': seconds,
    if (hit != null) 'hit': hit,
    if (hitBy.isNotEmpty) 'hit_by': hitBy,
    if (mac != null) 'mac': mac,
    if (macError != null) 'mac_error': macError,
  };

  /// The name says what it is; the index only adds to it.
  void _fill(Map<dynamic, dynamic> j) {
    seconds = (j['seconds'] as num?)?.toDouble() ?? 0;
    hit = (j['hit'] as num?)?.toDouble();
    hitBy = j['hit_by'] as String? ?? '';
    if (hitBy == 'club') {
      // marked before [clockLate] was known
      hitBy = 'clock';
      if (hit != null) hit = math.max(0, hit! - clockLate);
    }
    mac = j['mac'] as String?;
    macError = j['mac_error'] as String?;
  }
}

String? clipKey(SwingEntry e) => e.sha256.length < 16 ? null : e.sha256.substring(0, 16);

class ClipStore extends ChangeNotifier {
  final Directory dir;
  ClipStore(this.dir);

  final List<Clip> _clips = []; // oldest first
  File get _index => File('${dir.path}/index.json');
  Directory get takes => Directory('${dir.path}/takes');
  String path(Clip c) => '${dir.path}/${c.file}';

  /// Newest first.
  List<Clip> get all => _clips.reversed.toList();
  List<Clip> get free => all.where((c) => c.swing == null).toList();
  List<Clip> of(SwingEntry e) {
    final k = clipKey(e);
    return k == null ? const [] : all.where((c) => c.swing == k).toList();
  }

  /// [purged]: hashes of the swings whose 30 days under Recently deleted are over. Their videos go too.
  Future<void> load({Iterable<String> purged = const []}) async {
    await dir.create(recursive: true);
    try {
      if (await takes.exists()) await takes.delete(recursive: true);
    } catch (_) {} // the next start tries again
    var known = const <String, Map<dynamic, dynamic>>{};
    try {
      known = {for (final j in jsonDecode(await _index.readAsString()) as List) (j as Map)['file'] as String: j};
    } catch (_) {} // none yet, or damaged: the names say enough
    final gone = {
      for (final s in purged)
        if (s.length >= 16) s.substring(0, 16),
    };
    _clips.clear();
    await for (final f in dir.list()) {
      final c = f is File ? Clip.fromName(f.uri.pathSegments.last) : null;
      if (c == null) continue;
      try {
        if (gone.contains(c.swing)) {
          await f.delete();
          continue;
        }
        if (known[c.file] != null) c._fill(known[c.file]!);
      } catch (_) {}
      _clips.add(c);
    }
    _clips.sort((a, b) => a.began.compareTo(b.began));
    notifyListeners();
  }

  /// A place for a clip that isn't there yet.
  Future<String> freeName(DateTime began, String view, String? swing) async {
    final base = Clip.nameFor(began, view, swing);
    var name = base;
    for (var n = 2; await File('${dir.path}/$name').exists(); n++) {
      name = base.replaceFirst('.mov', '_$n.mov');
    }
    return name;
  }

  /// A clip whose file is in its place already.
  Future<void> add(Clip c) async {
    _clips
      ..add(c)
      ..sort((a, b) => a.began.compareTo(b.began));
    await save();
  }

  /// [now] takes the place of [old], whose file goes.
  Future<void> replace(Clip old, Clip now) async {
    await add(now);
    await remove(old);
  }

  Future<void> remove(Clip c) async {
    final f = File(path(c));
    if (await f.exists()) await f.delete();
    _clips.remove(c);
    await save();
  }

  Future<void> setHit(Clip c, double at) async {
    c.hit = at;
    c.hitBy = 'player';
    await save();
  }

  /// What the Mac saw in the video of the swing [sha256] (web/swinglab/pathvideo.py): when the club met the ball or passed its place, ms into the
  /// clip. It takes the place of the clock's mark, never of a sound's or the player's. True: a mark moved.
  bool seen(String sha256, Map<dynamic, dynamic> said) {
    final its = sha256.length < 16 ? const <Clip>[] : _clips.where((c) => c.swing == sha256.substring(0, 16)).toList();
    if (its.length != 1) return false; // it doesn't say of which one
    final c = its.single, ms = said[c.view == 'front' ? 'front_ms' : 'contact_ms'], was = c.hit;
    if (ms is! num || was == null || !const {'clock', 'picture'}.contains(c.hitBy)) return false;
    final at = ms / 1000;
    if (!((at - was).abs() < 0.25) || (c.hitBy == 'picture' && at == was))
      return false; // further off than the clock ever was
    c
      ..hit = at
      ..hitBy = 'picture';
    return true;
  }

  Future<int> sizeOnDisk() async {
    var n = 0;
    for (final c in _clips.toList()) {
      try {
        n += await File(path(c)).length();
      } catch (_) {}
    }
    return n;
  }

  Future<void>? _saving; // the save running now (as SwingStore's: made only while one runs)

  /// One at a time, each written whole and swapped in.
  Future<void> save() async {
    while (_saving != null) {
      await _saving;
    }
    final done = Completer<void>();
    _saving = done.future;
    try {
      final tmp = File('${_index.path}.part');
      await tmp.writeAsString(jsonEncode([for (final c in _clips) c.toJson()]), flush: true);
      await tmp.rename(_index.path);
    } finally {
      _saving = null;
      done.complete();
    }
    notifyListeners();
  }
}
