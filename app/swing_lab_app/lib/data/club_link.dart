// The connection to the club, for the screens: finds and connects (and reconnects after a drop),
// sets the club's clock and its settings (club name, hands-to-face length), fetches every swing it
// stored (saved on the phone, then acknowledged), follows its state (armed, swinging), arms /
// cancels, and when the player is done tells it to sleep (user, 2026-11-26: the program closing
// puts the club to sleep; its button wakes it). Same steps as the Mac's logger/ble_logger.py and
// web/blerec.py. The connector is swappable: the real radio (ble_transport.dart) or board_sim (tests).
import 'dart:async';

import 'package:flutter/foundation.dart';

import '../protocol/board.dart';
import '../protocol/record.dart';
import 'clubs.dart';
import 'swing_store.dart';

/// A connection: (transport, the board's info text, close, completes when the link drops), or null
/// when no club is in range.
typedef Connection = (BoardTransport, String, Future<void> Function(), Future<void>);
typedef Connector = Future<Connection?> Function();

/// A swing that just came in, and when the club met the ball on this phone's clock (null: the club can't say).
/// [fresh]: the club hasn't restarted since the swing.
typedef Arrival = ({SwingEntry entry, DateTime? hit, bool fresh});

enum LinkState { off, looking, connected }

class ClubLink extends ChangeNotifier {
  final SwingStore store;
  final Clubs clubs;
  final Connector connector;
  final Duration retry;

  LinkState state = LinkState.off;
  String message = '';
  BoardStatus? status;
  BoardClient? _board;
  SwingEntry? latest;
  String? receiving; // "swing 12" while it comes in
  bool? slept; // after stop(): true asleep, false stays on (USB)
  bool _settingsDue = true;

  /// Until then the club is asked something every few minutes: it goes to sleep after ten without a button press, a
  /// swing or a request (reading its Status doesn't count), and a test has longer waits than that.
  DateTime? awakeUntil;
  final Duration nudge;
  DateTime _nudged = DateTime.now();

  /// How long the club stays armed (s) instead of the player's own setting, while a test needs it.
  int? get armFor => _armFor;
  int? _armFor;
  set armFor(int? s) {
    if (s == _armFor) return;
    _armFor = s;
    _settingsDue = true;
  }

  final _arrivals = StreamController<Arrival>.broadcast();
  Completer<void>? _stop;
  Future<void>? _loop;

  ClubLink({
    required this.store,
    required this.clubs,
    required this.connector,
    this.retry = const Duration(seconds: 3),
    this.nudge = const Duration(minutes: 4),
  });

  /// Every swing as it is saved (filmer.dart finds its video).
  Stream<Arrival> get arrivals => _arrivals.stream;

  bool get running => _loop != null;
  bool get armed => status?.state == 'armed' || status?.state == 'swinging';

  void _say(String m) {
    message = m;
    notifyListeners();
  }

  /// Start looking for the club and keep the connection up until [stop].
  void start() {
    if (_loop != null) return;
    _stop = Completer<void>();
    slept = null;
    _loop = _run().whenComplete(() {
      _loop = null;
      // "Looking…" is over; what Done said stays
      if (state == LinkState.looking || message == 'Connected') message = '';
      state = LinkState.off;
      notifyListeners();
    });
  }

  /// Done: tell the club to sleep (unless [sleep] is false) and disconnect.
  Future<void> stop({bool sleep = true}) async {
    if (_loop == null) return;
    _sleepOnStop = sleep;
    if (!_stop!.isCompleted) _stop!.complete();
    await _loop;
  }

  bool _sleepOnStop = true;

  Future<void> _run() async {
    var first = true;
    while (!_stop!.isCompleted) {
      state = LinkState.looking;
      _say(first ? 'Looking for the club…' : 'Reconnecting to the club…');
      first = false;
      Connection? conn;
      try {
        conn = await connector();
      } catch (e) {
        _say('$e');
      }
      if (conn == null) {
        await Future.any([_stop!.future, Future.delayed(retry)]);
        continue;
      }
      final (t, info, close, lost) = conn;
      try {
        await _session(t, info, lost);
      } on DisconnectedException catch (e) {
        _say('Connection lost ($e). Reconnecting…');
      } on BoardException catch (e) {
        _say('Club: $e');
      } catch (e) {
        _say('Connection lost ($e). Reconnecting…');
      } finally {
        await close();
      }
    }
  }

  Future<void> _session(BoardTransport t, String info, Future<void> lost) async {
    final b = _board == null ? BoardClient(t) : (_board!..attach(t));
    _board = b;
    status = null; // the last connection's says nothing about the club now
    state = LinkState.connected;
    _say('Connected');
    await b.syncTime();
    await _sendSettings();
    _zero = null; // the two clocks drift: measured anew with every connection
    status = await b.refreshStatus();
    notifyListeners();
    // what the club tells by itself, also while a swing is being fetched (it can be armed again then)
    final told = b.changes.listen((_) {
      final st = b.status;
      if (st == null || identical(status, st)) return;
      status = st;
      _zero = zeroOf(st); // sent as it was made
      notifyListeners();
    });
    try {
      await _follow(b, t, lost);
    } finally {
      await told.cancel();
    }
  }

  /// This phone's time when the club's uptime was 0, once it is known well.
  DateTime? _zero;

  /// A Status that is read can be a second old (the club renews it once a second): the moment its uptime moves on, it isn't.
  Future<void> _measureClock(BoardClient b) async {
    var before = (await b.refreshStatus()).uptimeMs;
    for (var i = 0; i < 12 && before != null; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 100));
      final st = await b.refreshStatus();
      if (st.uptimeMs != before) {
        _zero = zeroOf(st);
        return;
      }
    }
  }

  Future<void> _follow(BoardClient b, BoardTransport t, Future<void> lost) async {
    await _sync();
    var dropped = false;
    unawaited(lost.then((_) => dropped = true));
    while (!_stop!.isCompleted && t.connected && !dropped) {
      if (b.newSwings.isNotEmpty) {
        b.newSwings.clear();
        await _sync();
        continue;
      }
      // 0.6.0: the club refuses settings while its sensor runs (busy): they go once it's idle again
      if (_settingsDue && b.status?.busy != true) await _sendSettings();
      if (awakeUntil?.isAfter(DateTime.now()) == true &&
          b.status?.busy != true &&
          DateTime.now().difference(_nudged) >= nudge) {
        _nudged = DateTime.now();
        try {
          await b.getSettings();
        } on BoardException {
          // busy after all: then it's awake
        }
      }
      if (!identical(status, b.status)) {
        status = b.status;
        notifyListeners();
      }
      await Future.any([b.changes.first, _stop!.future, lost, Future.delayed(const Duration(seconds: 1))]);
    }
    if (_stop!.isCompleted && t.connected && !dropped) {
      if (_sleepOnStop) {
        try {
          slept = await b.sleep();
          _say(
            slept!
                ? 'The club is going to sleep (press its button to wake it).'
                : 'The club stays on (it\'s on USB power).',
          );
        } catch (_) {
          _say('The club sleeps by itself 2 min after the connection ends.');
        }
      }
    }
  }

  /// What the balls from now on lie on ([Clubs.teeIn]).
  Future<void> setTee(double? inches) async {
    final before = clubs.tees, all = [...before, (since: DateTime.now(), inches: inches)];
    clubs.tees = all.length > 20 ? all.sublist(all.length - 20) : all;
    try {
      await clubs.save();
    } catch (_) {
      clubs.tees = before;
      rethrow;
    }
    notifyListeners();
  }

  /// The club in use changed (or its specs, or the arm timeout): send the settings now or at the
  /// next connection.

  Future<void> setClub(String club) async {
    clubs.current = club;
    await clubs.save();
    _settingsDue = true;
    notifyListeners();
  }

  Future<void> _sendSettings() async {
    final b = _board;
    if (b == null) return;
    _settingsDue = false;
    try {
      final s = await b.getSettings();
      s
        ..club = clubs.current.length > 15 ? clubs.current.substring(0, 15) : clubs.current
        ..gripToFaceM = clubs.gripToFaceM(clubs.current)
        ..armTimeoutS = (_armFor ?? clubs.armTimeoutS).clamp(10, 600);
      await b.setSettings(s);
    } on BoardException catch (e) {
      if (e.code == errBusy) {
        _settingsDue = true; // armed: sent when its Status says idle (the loop above)
        return;
      }
      _say('The club refused its settings: $e');
    }
  }

  Future<void> _sync() async {
    final b = _board!;
    final st = await b.refreshStatus();
    status = st;
    try {
      for (final s in await b.listSwings()) {
        if (s.acked) continue;
        // fetched every time, even an id the phone has: a lost ack, or a NEW swing with a reused id (two clubs,
        // an erased club). The store keeps it unless it's the very same record; only then is the ack sent.
        receiving = 'swing ${s.id}';
        notifyListeners();
        if (_zero == null && _arrivals.hasListener) await _measureClock(b); // only a video needs it
        final SwingRecord rec;
        try {
          rec = await b.fetch(s.id);
        } on BoardException catch (e) {
          if (e.code != errUnknownSwing) rethrow;
          continue; // overwritten on the club (flash full) before it was sent: in its Status 'dropped'
        }
        final (time, source) = swingTime(rec, st);
        final e = latest = await store.add(
          rec,
          club: clubs.current,
          time: time,
          timeSource: source,
          status: st,
          teeIn: clubs.teeAt(source == 'received' ? null : time),
        );
        _arrivals.add((entry: e, hit: hitTime(rec, st, _zero), fresh: rec.bootId == st.bootId));
        await b.ack(s.id);
      }
    } finally {
      receiving = null; // also when the connection is lost: nothing is on its way then
      notifyListeners();
    }
  }

  /// Arm (like the club's button), or cancel when armed.
  Future<String> armOrCancel() async {
    final b = _board;
    if (b == null || state != LinkState.connected) return 'The club isn\'t connected.';
    try {
      final st = await b.refreshStatus();
      status = st;
      notifyListeners();
      if (st.state == 'armed' || st.state == 'swinging') return await b.cancel() ? 'Cancelled.' : 'Nothing to cancel.';
      return await b.arm() ? 'Hold still…' : 'The club can\'t arm now.';
    } catch (e) {
      return 'No answer from the club ($e).';
    }
  }
}

/// This phone's time when the club's uptime was 0, by this Status (late by as much as the Status is old).
DateTime? zeroOf(BoardStatus st) =>
    st.uptimeMs == null ? null : st.readAt.subtract(Duration(milliseconds: st.uptimeMs!));

/// When the club met the ball, on this phone's clock: the record has the club's uptime when its capture ended, and [zero]
/// (else the Status) pairs uptime with this clock, some hundredths of a second late. As web/blerec.py's impact_wall_ms.
DateTime? hitTime(SwingRecord rec, BoardStatus st, [DateTime? zero]) {
  final hit = double.tryParse(rec.values['v2_impact_ms'] ?? '');
  if (st.uptimeMs == null || st.bootId != rec.bootId || st.uptimeMs! < rec.uptimeMs) return null;
  if (hit == null || hit < 0 || rec.rows.isEmpty) return null;
  final up = rec.uptimeMs - rec.rows.last[0] / 1000 + hit;
  return (zero ?? zeroOf(st)!).add(Duration(microseconds: (up * 1000).round()));
}

/// When the swing was made: the club's clock once set, else from its uptime when it hasn't restarted
/// since (ble_logger.swing_time).
(DateTime?, String) swingTime(SwingRecord rec, BoardStatus? st) {
  if (rec.unixTime != 0) return (DateTime.fromMillisecondsSinceEpoch(rec.unixTime * 1000), 'club clock');
  if (st != null && st.bootId == rec.bootId && st.uptimeMs != null && st.uptimeMs! >= rec.uptimeMs) {
    return (st.readAt.subtract(Duration(milliseconds: st.uptimeMs! - rec.uptimeMs)), 'club uptime');
  }
  return (DateTime.now(), 'received');
}
