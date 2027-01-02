// Films every swing: the camera runs while the club is armed, and when the swing arrives over Bluetooth its video is cut to
// a second before the takeaway until a second after the hit. Without the club, the player starts and stops.
//
// Which moment of the video is the hit: the club says when, from its own uptime (hitTime in club_link.dart), good to some
// hundredths of a second once its steady lateness is off ([clockLate]). A ball makes a sound, so the sharpest sound near that moment is the hit, if there is a clear one.
// The Mac then looks for it in the video itself (ClipStore.seen), and the player can still correct it.
import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';

import '../camera/slowmo_camera.dart';
import 'clips.dart';
import 'club_link.dart';
import 'swing_store.dart';

enum FilmState { closed, opening, ready, filming, problem }

/// Whether a swing's video is on the phone, still being made, or won't come.
enum VideoState { saved, saving, none }

/// One recording: from the club being armed until it isn't, or from the player's start to their stop.
class _Take {
  final String path, view;
  final bool byHand;
  final DateTime began;
  double? seconds; // once it has ended
  DateTime? endedAt;
  int? newest; // the club's newest swing when it began: a newer one was made while filming
  bool armed = false, swung = false;
  bool unsure = false; // it ended without the club: nobody knows whether there was a swing
  DateTime? lastSwing; // when the last of its swings arrived
  final got = <SwingEntry>[]; // its swings: one, or more in a video by hand
  final failed = <Arrival?>[]; // cuts that didn't work: once more before the recording goes (null: the whole of it)
  int cutting = 0;
  _Take(this.path, this.view, this.byHand, this.began);
  bool has(DateTime t) => !t.isBefore(began) && (seconds == null || at(t) <= seconds! + 0.2);
  double at(DateTime t) => t.difference(began).inMicroseconds / 1e6;
}

class Filmer extends ChangeNotifier {
  final SlowMoCamera camera;
  final ClubLink link;
  final ClipStore clips;

  /// How long filming goes on after the club is done with a swing.
  final Duration tail;

  /// How long a recording is kept for another swing in it, and how long one without any waits for its first: the club can be
  /// late with it, or lose the connection just then.
  final Duration patience, longPatience;

  /// An arming can last 10 minutes (Settings), a recording not: 1 GB for 2 minutes.
  final Duration longest;

  Filmer({
    required this.camera,
    required this.link,
    required this.clips,
    this.tail = const Duration(milliseconds: 1000),
    this.patience = const Duration(seconds: 20),
    this.longPatience = const Duration(minutes: 3),
    this.longest = const Duration(minutes: 2),
  });

  static const before = 1.2, after = 1.0; // s around the swing: the still address, the ball's first flight
  static const loose = 6.0; // s kept of a swing that never arrived
  static const _clear = 6.0; // a sound this many times over the rest is a hit
  static const _heardLate = 0.008; // s sound takes from the ball to a phone 2.75 m away

  FilmState state = FilmState.closed;
  String problem = ''; // why it can't film, or what went wrong last
  double fps = 0;
  bool sound = false;
  String view = 'front';
  Clip? latest; // the last video made since the camera was opened
  int saving = 0; // recordings being cut
  final level = ValueNotifier<CameraLevel>(const CameraLevel(null, false));

  _Take? _now;
  bool _wanted = false, _tired = false; // armed too long: not again until the club is armed anew
  Timer? _tail, _limit, _sweep;
  final _waiting = <_Take>[];
  final _arrived = <Arrival>[];
  final _finishing = <_Take>{}; // a cut that failed gets its second try
  final _alone = <_Take>[]; // by hand, saved before the club said whose swing it was
  final _missed = <String, String>{}; // swings that came without a video (their hash), and why
  final _ready = <(DateTime, DateTime?)>[],
      _away = <(DateTime, DateTime?)>[]; // the camera ready; the club not connected
  StreamSubscription<CameraEvent>? _events;
  StreamSubscription<Arrival>? _swings;
  Future<void> _turn = Future.value(); // the camera does one thing at a time
  Future<void> _cuts = Future.value(); // and so does the cutting
  int _visit = 0; // opened and closed so many times: a late answer to an earlier one counts for nothing

  bool get byHand => _now?.byHand ?? false;
  DateTime? get since => _now?.began;

  /// Recordings the club's swing is awaited for.
  bool get waiting => saving > 0 || _waiting.any((t) => t.swung && t.got.isEmpty);

  /// How a swing's video stands, and why there is none as far as that is known.
  (VideoState, String) videoOf(SwingEntry e) {
    if (clips.of(e).isNotEmpty) return (VideoState.saved, '');
    final why = _missed[e.sha256];
    if (why != null) return (VideoState.none, why);
    final coming =
        link.receiving == 'swing ${e.id}' ||
        _arrived.any((a) => a.entry.sha256 == e.sha256) ||
        [..._waiting, ..._finishing].any((t) => t.got.any((x) => x.sha256 == e.sha256));
    return (coming ? VideoState.saving : VideoState.none, '');
  }

  String _why(DateTime? hit) {
    bool within(List<(DateTime, DateTime?)> spans) =>
        spans.any((s) => !hit!.isBefore(s.$1) && (s.$2 == null || !hit.isAfter(s.$2!)));
    if (hit == null) return '';
    if (_alone.any((t) => t.has(hit))) return 'It was filmed by hand: look under Videos.';
    if (!within(_ready)) return 'The filming screen was closed, or the camera was not running.';
    if (within(_away)) return "The club wasn't connected, so the phone didn't know you were swinging.";
    return 'Filming had not started yet.';
  }

  static void _mark(List<(DateTime, DateTime?)> spans, bool on) {
    final now = DateTime.now(), last = spans.lastOrNull, going = last != null && last.$2 == null;
    if (on == going) return;
    on ? spans.add((now, null)) : spans.last = (last!.$1, now);
  }

  /// The club is armed, but the recording was stopped (by hand, or too long): only the next arming is filmed.
  bool get missing => _tired && _armed && _now == null;

  bool get _armed => link.state == LinkState.connected && link.armed;

  Future<void> _next(Future<void> Function() work) => _turn = _turn.then((_) => work()).catchError((Object e) {
    problem = '$e';
    notifyListeners();
  });

  Future<void> open() async {
    if (state != FilmState.closed && state != FilmState.problem) return;
    final visit = ++_visit;
    state = FilmState.opening;
    problem = '';
    notifyListeners();
    _events ??= camera.events.listen(_onEvent);
    _swings ??= link.arrivals.listen((a) {
      _arrived.add(a);
      _match();
    });
    link.removeListener(_onLink);
    link.addListener(_onLink);
    await _next(() => _open(visit)); // after a close that is still under way
  }

  Future<void> _open(int visit) async {
    if (visit != _visit) return;
    try {
      await clips.takes.create(recursive: true);
      final r = await camera.open();
      if (visit != _visit) return; // closed again meanwhile
      fps = r.fps;
      sound = r.sound;
      state = FilmState.ready;
      _mark(_ready, true);
    } catch (e) {
      if (visit != _visit) return;
      state = FilmState.problem;
      problem = '$e';
    }
    notifyListeners();
    _onLink();
  }

  /// Puts the camera away. A swing filmed just now is still saved when it arrives, for as long as the app is open.
  Future<void> close() async {
    if (state == FilmState.closed) return;
    link.removeListener(_onLink);
    _tail?.cancel();
    _tail = null;
    _wanted = false;
    _visit++;
    state = FilmState.closed;
    _mark(_ready, false);
    notifyListeners();
    // both in line at once, so that an open right after comes after them. The recording waits for its swing: the club may
    // not have said yet that there was one.
    unawaited(_next(_end));
    await _next(camera.close);
  }

  @override
  void dispose() {
    unawaited(close());
    _events?.cancel();
    _swings?.cancel();
    _sweep?.cancel();
    _limit?.cancel();
    super.dispose();
  }

  void _onEvent(CameraEvent e) {
    switch (e) {
      case CameraLevel():
        level.value = e;
      case CameraEnded(:final why, :final seconds):
        final t = _now;
        if (t == null) return;
        _now = null;
        _limit?.cancel();
        state = state == FilmState.filming ? FilmState.ready : state;
        problem = 'Filming stopped: $why';
        _wanted = false;
        _tired = _armed;
        seconds == null ? _drop(t) : _ended(t, seconds);
        _match(); // a swing in a recording that is lost waits for nothing
        notifyListeners();
      case CameraRunning(:final on):
        if (on && state == FilmState.problem) {
          state = FilmState.ready;
          _mark(_ready, true);
          problem = '';
          _onLink();
        } else if (!on && state != FilmState.closed) {
          state = FilmState.problem;
          _mark(_ready, false);
          problem = 'Another app is using the camera.';
        }
        notifyListeners();
    }
  }

  /// The club was armed, swung, or is done.
  void _onLink() {
    _mark(_away, link.state != LinkState.connected);
    if (link.state != LinkState.connected) {
      // a lost connection says nothing: it comes back in a moment. Done does: the club goes to sleep.
      if (!link.running && _wanted && _tail == null) {
        _wanted = false;
        unawaited(_next(_end));
      }
      return;
    }
    final armed = _armed;
    _look();
    if (!armed) _tired = false;
    if (armed && _tail != null) {
      // armed again at once: this recording ends now, and a new one begins
      _tail!.cancel();
      _tail = null;
      _wanted = false;
      unawaited(_next(_end));
    }
    if (armed && !_wanted && !_tired && !byHand && (state == FilmState.ready || _now != null)) {
      _wanted = true;
      unawaited(_next(() => _begin(byHand: false)));
    } else if (!armed && _wanted && _tail == null) {
      _tail = Timer(tail, () {
        _tail = null;
        _wanted = false;
        unawaited(_next(_end));
        _onLink();
      });
    }
  }

  /// What the club's Status says about the recordings: often only its newest swing, as it sends nothing while it swings.
  void _look() {
    final st = link.status, now = _now;
    if (st == null || link.state != LinkState.connected) return;
    if (now != null) {
      now.newest ??= st.newestId;
      now.armed |= _armed;
      now.swung |= st.state == 'swinging' || st.state == 'saving';
    }
    for (final t in [
      ?now,
      ..._waiting.where((t) => DateTime.now().difference(t.endedAt!) < const Duration(seconds: 5)), // still being saved
    ]) {
      if (t.newest != null && st.newestId != t.newest) t.swung = true;
    }
  }

  /// The button: film without the club, or stop.
  Future<void> press() async {
    if (_now != null) {
      _tired = !byHand && _armed;
      _tail?.cancel();
      _tail = null;
      _wanted = false;
      await _next(_end);
      _onLink();
    } else if (state == FilmState.ready) {
      await _next(() => _begin(byHand: true));
    }
  }

  Future<void> _begin({required bool byHand}) async {
    if (_now != null || state != FilmState.ready || (!byHand && !_wanted)) return;
    problem = '';
    final path = '${clips.takes.path}/take_${DateTime.now().microsecondsSinceEpoch}.mov';
    final v = view;
    try {
      final t = _now = _Take(path, v, byHand, await camera.start(path));
      if (state != FilmState.ready) return; // closed meanwhile: _end is next in line
      state = FilmState.filming;
      _look();
      _limit = Timer(longest, () {
        if (_now != t) return;
        _tired = _armed;
        problem = 'Stopped after ${longest.inMinutes} minutes. Arm the club again to go on.';
        unawaited(press());
      });
    } catch (e) {
      _wanted = false;
      _tired = _armed; // not over and over: with the next arming
      problem = '$e';
    }
    notifyListeners();
  }

  Future<void> _end() async {
    final t = _now;
    if (t == null) return;
    _limit?.cancel();
    try {
      final s = await camera.stop();
      if (_now != t) return; // it had ended by itself, and was dealt with
      _ended(t, s);
    } catch (e) {
      if (_now != t) return;
      _drop(t);
      problem = '$e';
    } finally {
      if (_now == t) _now = null;
      if (state == FilmState.filming) state = FilmState.ready;
      _match();
      notifyListeners();
    }
  }

  void _drop(_Take t) => unawaited(File(t.path).delete().then((_) {}, onError: (_) {}));

  void _ended(_Take t, double seconds) {
    t.seconds = seconds;
    t.endedAt = DateTime.now();
    t.unsure = !t.byHand && link.running && link.state != LinkState.connected;
    _waiting.add(t);
    _match();
    if (t.byHand && t.got.isEmpty && !t.swung && !t.armed) {
      _waiting.remove(t);
      _alone.add(t);
      unawaited(_save(t, null).then((_) => _finish(t)));
    }
    if (_waiting.isNotEmpty) _sweep ??= Timer.periodic(const Duration(seconds: 1), (_) => _tidy());
  }

  /// Swings that arrived, to the recordings they were filmed in. A recording can have several.
  void _match() {
    for (final a in _arrived.toList()) {
      final hit = a.hit;
      final _Take? t;
      if (hit != null) {
        t = _waiting.where((t) => t.has(hit)).firstOrNull;
      } else {
        // no time from the club: the only recording it swung in, if the swing is newer than that
        final swung = _waiting.where((t) => t.swung && !t.byHand && t.got.isEmpty).toList();
        final only = swung.length == 1 ? swung.single : null;
        t = a.fresh && only?.newest != null && a.entry.id > only!.newest! ? only : null;
      }
      if (t == null) {
        if (_now == null || (hit != null && !_now!.has(hit))) {
          _arrived.remove(a); // not one of ours
          if (clips.of(a.entry).isEmpty) _missed[a.entry.sha256] = _why(hit);
          notifyListeners();
        }
        continue;
      }
      _arrived.remove(a);
      if (t.got.any((e) => e.sha256 == a.entry.sha256)) continue; // the club sent it again
      t.got.add(a.entry);
      t.lastSwing = DateTime.now();
      unawaited(_save(t, a));
    }
  }

  /// Recordings that have waited long enough: a cancelled arming goes, a swing that never came is kept without its numbers.
  void _tidy() {
    if (_waiting.isEmpty) {
      _sweep?.cancel();
      _sweep = null;
      return;
    }
    _look();
    final now = DateTime.now();
    for (final t in _waiting.toList()) {
      final last = t.lastSwing, since = last != null && last.isAfter(t.endedAt!) ? last : t.endedAt!;
      final age = now.difference(since);
      if (t.cutting > 0 || (link.receiving != null && age < receivingLimit)) continue; // one is on its way
      final none = t.got.isEmpty;
      if (age < (none && !(t.byHand && !t.swung) ? longPatience : patience)) continue;
      _waiting.remove(t);
      if (!none) {
        unawaited(_finish(t));
      } else if (t.swung || t.unsure || t.byHand) {
        unawaited(_save(t, null).then((_) => _finish(t)));
      } else {
        _drop(t);
      }
      notifyListeners();
    }
  }

  static const receivingLimit = Duration(minutes: 10);

  /// The recording goes once its videos are made. One that couldn't be cut gets another try, and then the recording
  /// itself becomes the video: that needs no room.
  Future<void> _finish(_Take t) async {
    _finishing.add(t);
    try {
      await _finishNow(t);
    } finally {
      _finishing.remove(t);
      notifyListeners();
    }
  }

  Future<void> _finishNow(_Take t) async {
    for (final a in t.failed.toList()) {
      t.failed.remove(a);
      await _save(t, a);
    }
    if (t.failed.isNotEmpty) {
      final a = t.failed.first, swing = a == null ? null : clipKey(a.entry);
      try {
        final name = await clips.freeName(t.began, t.view, swing);
        await File(t.path).rename('${clips.dir.path}/$name');
        final hit = a?.hit == null ? null : (t.at(a!.hit!) - clockLate).clamp(0.0, t.seconds!);
        final c = Clip(name, t.view, t.began, t.seconds!, swing: swing, hit: hit, hitBy: hit == null ? '' : 'clock');
        await clips.add(c);
        latest = c;
        problem = 'The video couldn\'t be cut, so all of it was kept.';
      } catch (e) {
        problem = 'The video wasn\'t saved: $e';
        if (a != null) _missed[a.entry.sha256] = problem;
      }
      notifyListeners();
    }
    _drop(t);
  }

  Future<void> _save(_Take t, Arrival? a) {
    t.cutting++;
    saving++;
    notifyListeners();
    return _cuts = _cuts.then((_) => _cut(t, a));
  }

  Future<void> _cut(_Take t, Arrival? a) async {
    try {
      final all = t.seconds!;
      var from = 0.0, to = all;
      double? hit;
      var by = '';
      if (a?.hit != null) {
        final club = (t.at(a!.hit!) - clockLate).clamp(0.0, all);
        final swing = ((a.entry.backMs ?? 1000) + (a.entry.downMs ?? 300)) / 1000;
        hit = club;
        by = 'clock';
        if (a.entry.asSent.ball != false) {
          final s = await _hear(t.path, club - 0.35, club + 0.35, all);
          if (s != null) (hit, by) = (s, 'sound');
        }
        from = (hit - swing.clamp(0.5, 3.0) - before).clamp(0.0, all);
        to = (hit + after).clamp(0.0, all);
      } else if (a != null || !(t.byHand || t.unsure)) {
        from = (all - loose).clamp(0.0, all); // the swing is just before the end
      }
      hit ??= await _hear(t.path, from, to, all);
      if (hit != null && by.isEmpty) by = 'sound';
      final began = t.began.add(Duration(microseconds: (from * 1e6).round()));
      final swing = a == null ? null : clipKey(a.entry);
      final name = await clips.freeName(began, t.view, swing);
      await camera.cut(t.path, '${clips.dir.path}/$name', from, to, began);
      final c = Clip(name, t.view, began, to - from, swing: swing, hit: hit == null ? null : hit - from, hitBy: by);
      await clips.add(c);
      latest = c;
    } catch (e) {
      problem = 'The video wasn\'t saved: $e';
      t.failed.add(a);
    } finally {
      t.cutting--;
      saving--;
      notifyListeners();
    }
  }

  Future<double?> _hear(String path, double from, double to, double all) async {
    final s = await camera
        .loudest(path, from.clamp(0.0, all), to.clamp(0.0, all))
        .then((v) => v, onError: (_) => null); // no sound is no reason to lose the video
    return s == null || s.over < _clear ? null : (s.at - _heardLate).clamp(0.0, all);
  }

  /// Keeps only what is around [at] (s): a long video by hand becomes one the Mac's Shot video can work with.
  Future<Clip> trim(Clip c, double at) => cutAround(camera, clips, c, at);

  static Future<Clip> cutAround(SlowMoCamera camera, ClipStore clips, Clip c, double at) async {
    final from = (at - 2.0).clamp(0.0, c.seconds), to = (at + after).clamp(0.0, c.seconds);
    final began = c.began.add(Duration(microseconds: (from * 1e6).round()));
    final name = await clips.freeName(began, c.view, c.swing);
    await camera.cut(clips.path(c), '${clips.dir.path}/$name', from, to, began);
    final n = Clip(name, c.view, began, to - from, swing: c.swing, hit: at - from, hitBy: 'player');
    await clips.replace(c, n);
    return n;
  }
}
