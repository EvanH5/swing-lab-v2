// The test day: which test each swing belongs to and what the player read off the other instruments. Kept on the phone as
// lab/run_<when it began>.json (whole and swapped in, the one before it as .bak), apart from the swings themselves.
//
// A swing finds its test by when it was made, not by when it arrived: the club keeps swings while the phone is away or in
// another app, and they can come over after the next test has begun. A swing whose time was lost (the club slept before it
// was connected again) is placed by its number on the club instead. Where neither says, it waits under "not in a test".
// Swings are matched to the store again at every start and every change, so nothing depends on the app having been awake.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';

import '../logic/days.dart';
import '../logic/lab_tests.dart';
import 'swing_store.dart';

/// A test was going from [from] to [to] (null: still is). [newest]: the club's newest swing when it began, if it was connected.
class LabSpan {
  final String test;
  final DateTime from;
  DateTime? to;
  int? newest;

  /// [newest] was learned only after the test began: a swing up to it can be this test's as well as the one's before.
  bool late;
  LabSpan(this.test, this.from, {this.to, this.newest, this.late = false});
  Map<String, dynamic> toJson() => {
    'test': test,
    'from': from.toIso8601String(),
    if (to != null) 'to': to!.toIso8601String(),
    if (newest != null) 'newest': newest,
    if (late) 'late': true,
  };
  static LabSpan fromJson(Map<String, dynamic> j) => LabSpan(
    j['test'] as String,
    DateTime.parse(j['from'] as String),
    to: DateTime.tryParse(j['to'] as String? ?? ''),
    newest: j['newest'] as int?,
    late: j['late'] as bool? ?? false,
  );
}

/// One swing in a test. Its number stays its own: one that doesn't count leaves a gap, so clips and photos keep matching.
class LabSwing {
  final String sha;
  String test, kind;
  int n;
  bool counts;
  bool noReading; // the other instrument missed it
  String note;
  final Map<String, double> read; // mph, loft, lie, toe, high
  LabSwing(
    this.sha,
    this.test,
    this.kind,
    this.n, {
    this.counts = true,
    this.noReading = false,
    this.note = '',
    Map<String, double>? read,
  }) : read = read ?? {};

  Read get reading => (mph: read['mph'], loft: read['loft'], lie: read['lie'], toe: read['toe'], high: read['high']);

  Map<String, dynamic> toJson() => {
    'sha256': sha,
    'test': test,
    'kind': kind,
    'n': n,
    'counts': counts,
    if (noReading) 'no_reading': true,
    if (note.isNotEmpty) 'note': note,
    'read': read,
  };
  static LabSwing fromJson(Map<String, dynamic> j) => LabSwing(
    j['sha256'] as String,
    j['test'] as String,
    j['kind'] as String,
    j['n'] as int,
    counts: j['counts'] as bool? ?? true,
    noReading: j['no_reading'] as bool? ?? false,
    note: j['note'] as String? ?? '',
    read: {
      for (final MapEntry(:key, :value) in (j['read'] as Map? ?? {}).entries) key as String: (value as num).toDouble(),
    },
  );
}

class LabRun {
  final String id;
  final DateTime started;
  final List<LabSpan> spans;
  final List<LabSwing> swings; // in the order they were placed
  final Set<String> ignored; // swings the player said belong to no test
  int checkedAt; // how many swings had been made at the last look at the bolts
  bool stopped; // something on the club moved
  int rev; // goes up with every change
  int sentRev; // the one the Mac has
  final Map<String, Map<String, double>> setup; // test -> what was measured once for it (SetupField ids)
  Set<String> sentSwings; // the swings on it (one can be deleted and brought back without a change here)
  LabRun(
    this.id,
    this.started, {
    List<LabSpan>? spans,
    List<LabSwing>? swings,
    Set<String>? ignored,
    Map<String, Map<String, double>>? setup,
    this.checkedAt = 0,
    this.stopped = false,
    this.rev = 0,
    this.sentRev = -1,
    this.sentSwings = const {},
  }) : spans = spans ?? [],
       swings = swings ?? [],
       ignored = ignored ?? {},
       setup = setup ?? {};

  static LabRun begin(DateTime now) => LabRun(
    now.toIso8601String().replaceAll(RegExp(r'[^0-9T]'), '').substring(0, 15), // 20261230T093000
    now,
  );

  Map<String, dynamic> toJson() => {
    'id': id,
    'started': started.toIso8601String(),
    'spans': [for (final s in spans) s.toJson()],
    'swings': [for (final s in swings) s.toJson()],
    'ignored': ignored.toList(),
    if (setup.isNotEmpty) 'setup': setup,
    'checked_at': checkedAt,
    'stopped': stopped,
    'rev': rev,
    'sent_rev': sentRev,
    'sent_swings': sentSwings.toList(),
  };
  static LabRun fromJson(Map<String, dynamic> j) => LabRun(
    j['id'] as String,
    DateTime.parse(j['started'] as String),
    spans: [for (final s in j['spans'] as List) LabSpan.fromJson(s as Map<String, dynamic>)],
    swings: [for (final s in j['swings'] as List) LabSwing.fromJson(s as Map<String, dynamic>)],
    ignored: {for (final s in j['ignored'] as List? ?? []) s as String},
    setup: {
      for (final MapEntry(:key, :value) in (j['setup'] as Map? ?? {}).entries)
        key as String: {for (final m in (value as Map).entries) m.key as String: (m.value as num).toDouble()},
    },
    checkedAt: j['checked_at'] as int? ?? 0,
    stopped: j['stopped'] as bool? ?? false,
    rev: j['rev'] as int? ?? 0,
    sentRev: j['sent_rev'] as int? ?? -1,
    sentSwings: {for (final s in j['sent_swings'] as List? ?? []) s as String},
  );
}

class LabStore extends ChangeNotifier {
  final Directory dir;
  final SwingStore store;
  LabStore(this.dir, this.store) {
    store.addListener(_swingsChanged);
  }

  LabRun? run;

  /// Why the test day couldn't be read or saved, for the player ('' = nothing).
  String problem = '';
  bool _loaded = false;

  /// Swings between looks at the hosel, cover and bolts.
  static const checkEvery = 5;

  @override
  void dispose() {
    store.removeListener(_swingsChanged);
    super.dispose();
  }

  // ------------------------------------------------------------------ on disk

  File _file(String id) => File('${dir.path}/run_$id.json');

  Future<void> load() async {
    try {
      await dir.create(recursive: true);
      final names = [
        await for (final f in dir.list())
          if (f is File) ?RegExp(r'^run_(\d{8}T\d{6})\.json(?:\.bak)?$').firstMatch(f.uri.pathSegments.last)?[1],
      ]..sort();
      if (names.isNotEmpty) run = await _read(names.last);
    } catch (e) {
      problem = "The test day on this phone can't be read ($e). Your swings are safe.";
    }
    _loaded = true;
    await closeOld();
    await match();
    notifyListeners();
  }

  /// A test nobody paused ends with its day (at a start, when the app comes back, and before another begins).
  Future<void> closeOld({DateTime? now}) async {
    final s = _open;
    if (s == null || dayKey(s.from) == dayKey(now ?? DateTime.now())) return;
    s.to = DateTime(s.from.year, s.from.month, s.from.day, 23, 59, 59);
    await _changed();
  }

  Future<LabRun?> _read(String id) async {
    for (final f in [_file(id), File('${_file(id).path}.bak')]) {
      if (!await f.exists()) continue;
      try {
        return LabRun.fromJson(jsonDecode(await f.readAsString()) as Map<String, dynamic>);
      } catch (_) {
        problem = 'The list of tests on this phone was damaged. Check the last swing and reading.';
        try {
          await f.copy('${f.path}.damaged'); // for a look later
        } catch (_) {}
      }
    }
    return null;
  }

  Future<void>? _saving;

  /// Done when everything so far is on disk.
  Future<void> get saved async => _saving;

  /// One at a time, each written whole and swapped in.
  Future<void> _save() => _saving = _write(_saving);

  Future<void> _write(Future<void>? before) async {
    await before;
    final r = run;
    if (r == null) return;
    try {
      final f = _file(r.id), tmp = File('${f.path}.part');
      await dir.create(recursive: true);
      await tmp.writeAsString(jsonEncode(r.toJson()), flush: true);
      if (await f.exists()) await f.rename('${f.path}.bak');
      await tmp.rename(f.path);
      if (problem.startsWith('Not saved')) problem = '';
    } catch (e) {
      problem = 'Not saved: $e. Is the phone full?';
    }
    notifyListeners();
  }

  Future<void> _changed() {
    run!.rev++;
    notifyListeners();
    return _save();
  }

  /// The Mac has the sheet: as of change [rev], with [swings] on it.
  Future<void> sent(LabRun r, int rev, Set<String> swings) async {
    r
      ..sentRev = rev
      ..sentSwings = swings;
    if (identical(r, run)) await _save();
  }

  /// Counts as a change, so that the sheet goes again.
  Future<void> touch() => _changed();

  // ------------------------------------------------------------------ the tests

  LabSpan? get _open {
    final s = run?.spans.lastOrNull;
    return s?.to == null ? s : null;
  }

  /// The test going on now.
  LabTest? get active => labTest(_open?.test);

  /// Starts (or goes on with) a test; the one before it ends. [newest]: the club's newest swing, when it is connected.
  Future<void> start(LabTest t, {int? newest, DateTime? now}) async {
    final at = now ?? DateTime.now();
    await closeOld(now: at);
    run ??= LabRun.begin(at);
    if (_open?.test == t.id) return;
    _open?.to = at;
    run!.spans.add(LabSpan(t.id, at, newest: newest));
    await _changed();
    await match();
  }

  Future<void> pause({DateTime? now}) async {
    if (_open == null) return;
    _open!.to = now ?? DateTime.now();
    await _changed();
  }

  /// The club was connected only after the test began: from now on its swings can be told by their number too. Only when
  /// nothing is waiting on it, or an older swing would count as one of this test's.
  Future<void> clubSeen(int newest, int unsent) async {
    final s = _open;
    if (s == null || s.newest != null || unsent > 0) return;
    if (run!.swings.any((x) => x.test == s.test)) return;
    s
      ..newest = newest
      ..late = true;
    await _changed();
  }

  /// A new test day; the one before stays on the phone (and on the Mac, if it was sent).
  Future<void> begin({DateTime? now}) async {
    await _saving;
    run = LabRun.begin(now ?? DateTime.now());
    await _changed();
  }

  // ------------------------------------------------------------------ swings to tests

  void _swingsChanged() {
    if (_loaded) unawaited(match());
  }

  static const _slack = Duration(seconds: 2); // the club's clock counts whole seconds

  /// The test a swing was made in; null when that can't be told.
  String? testOf(SwingEntry e) {
    final spans = run?.spans ?? const <LabSpan>[];
    final t = e.time;
    if (t != null && e.timeSource != 'received') {
      for (final slack in [Duration.zero, _slack]) {
        for (final s in spans.reversed) {
          if (dayKey(t) != dayKey(s.from)) continue; // a test nobody paused ends with its day
          if (t.isBefore(s.from.subtract(slack))) continue;
          if (s.to != null && t.isAfter(s.to!.add(slack))) continue;
          return s.test;
        }
      }
      return null;
    }
    // no time of its own: the last test that began before the club had made it
    for (final s in spans.reversed) {
      if (s.newest == null) return null;
      if (e.id > s.newest!) return s.test;
      if (s.late) return null;
    }
    return null;
  }

  /// Puts swings that aren't in a test yet where they belong. Safe to repeat.
  Future<void> match() async {
    final r = run;
    if (r == null || !_loaded) return;
    final have = {for (final s in r.swings) s.sha};
    var added = false;
    for (final e in store.swings) {
      // (oldest first, the order the club made them in)
      if (e.sha256.isEmpty || e.dryRun || e.deletedAt != null) continue;
      if (have.contains(e.sha256) || r.ignored.contains(e.sha256)) continue;
      final t = labTest(testOf(e));
      if (t == null) continue;
      _add(r, e, t);
      added = true;
    }
    if (added) await _changed();
  }

  void _add(LabRun r, SwingEntry e, LabTest t) {
    r.swings.add(LabSwing(e.sha256, t.id, nextKind(t)?.id ?? t.kinds.last.id, _nextNumber(r, t.id)));
  }

  int _nextNumber(LabRun r, String test) =>
      r.swings.where((s) => s.test == test).fold(0, (m, s) => s.n > m ? s.n : m) + 1;

  int nextNumber(LabTest t) => run == null ? 1 : _nextNumber(run!, t.id);

  /// The tests have swings, all of them from before today, and none is going on.
  bool get fromEarlier {
    final r = run, today = dayKey(DateTime.now());
    if (r == null || r.swings.isEmpty || active != null) return false;
    return dayKey(r.started) != today && r.spans.every((s) => dayKey(s.from) != today);
  }

  /// Swings made on a day with tests that no test has.
  List<SwingEntry> get loose {
    final r = run;
    if (r == null) return const [];
    final have = {for (final s in r.swings) s.sha};
    final days = {dayKey(r.started), for (final s in r.spans) dayKey(s.from)};
    return [
      for (final e in store.swings)
        if (e.sha256.isNotEmpty && !e.dryRun && e.deletedAt == null)
          if (!have.contains(e.sha256) && !r.ignored.contains(e.sha256))
            if (e.time != null && !e.time!.isBefore(r.started) && days.contains(dayKey(e.time!))) e,
    ];
  }

  Future<void> put(SwingEntry e, LabTest t) async {
    final r = run;
    if (r == null || r.swings.any((s) => s.sha == e.sha256)) return;
    r.ignored.remove(e.sha256);
    _add(r, e, t);
    await _changed();
  }

  Future<void> ignore(SwingEntry e) async {
    run?.ignored.add(e.sha256);
    await _changed();
  }

  Future<void> move(LabSwing s, LabTest t) async {
    if (s.test == t.id) return;
    if (labTest(s.test)?.reading != t.reading) {
      s.read.clear(); // a speed says nothing in a test that wants a spot
      s.noReading = false;
    }
    s
      ..n = nextNumber(t)
      ..kind = nextKind(t)?.id ?? t.kinds.last.id
      ..test = t.id;
    await _changed();
  }

  // ------------------------------------------------------------------ a test's swings

  SwingEntry? entry(LabSwing s) => store.swings.where((e) => e.sha256 == s.sha && e.deletedAt == null).firstOrNull;

  /// Every swing in a test that is still on the phone.
  Set<String> get shas => {
    for (final s in run?.swings ?? const <LabSwing>[])
      if (entry(s) != null) s.sha,
  };

  /// Every swing of a test that is still on the phone, by number.
  List<(LabSwing, SwingEntry)> swingsOf(LabTest t) => [
    for (final s in run?.swings ?? const <LabSwing>[])
      if (s.test == t.id)
        if (entry(s) case final e?) (s, e),
  ]..sort((a, b) => a.$1.n.compareTo(b.$1.n));

  List<(LabSwing, SwingEntry)> counted(LabTest t) => [
    for (final x in swingsOf(t))
      if (x.$1.counts) x,
  ];

  int done(LabTest t, [SwingKind? k]) => counted(t).where((x) => k == null || x.$1.kind == k.id).length;

  /// The next sort of swing the test wants; null once it has them all.
  SwingKind? nextKind(LabTest t) {
    SwingKind? next;
    var least = 1 << 30;
    for (final (i, k) in t.kinds.indexed) {
      final n = done(t, k);
      if (n >= k.count) continue;
      if (i >= t.inTurn) return next ?? k;
      if (n < least) (next, least) = (k, n); // in turn: the one made least often so far
    }
    return next;
  }

  bool needsReading(LabTest t, LabSwing s) =>
      t.reading != Reading.none && t.kind(s.kind).reads && s.counts && !s.noReading && s.read.isEmpty;

  /// Readings still to type in, oldest first.
  List<(LabSwing, SwingEntry)> waiting(LabTest t) => [
    for (final x in counted(t))
      if (needsReading(t, x.$1)) x,
  ];

  /// All swings made, and every reading in (a test whose readings may stay empty doesn't wait for them).
  bool complete(LabTest t) => nextKind(t) == null && (t.optional || waiting(t).isEmpty);

  Future<void> setReading(LabSwing s, Map<String, double> read) async {
    s
      ..noReading = false
      ..read.clear()
      ..read.addAll(read);
    await _changed();
  }

  Map<String, double> setupOf(LabTest t) => run?.setup[t.id] ?? const {};

  Future<void> setSetup(LabTest t, Map<String, double> v, {DateTime? now}) async {
    run ??= LabRun.begin(now ?? DateTime.now());
    v.isEmpty ? run!.setup.remove(t.id) : run!.setup[t.id] = {...v};
    await _changed();
  }

  Future<void> missed(LabSwing s) async {
    s
      ..noReading = true
      ..read.clear();
    await _changed();
  }

  Future<void> edit(LabSwing s, {bool? counts, String? kind, String? note}) async {
    s
      ..counts = counts ?? s.counts
      ..kind = kind ?? s.kind
      ..note = note?.trim() ?? s.note;
    await _changed();
  }

  // ------------------------------------------------------------------ the bolts

  int get _made => run?.swings.length ?? 0;
  bool get checkDue => run != null && !run!.stopped && _made - run!.checkedAt >= checkEvery;

  Future<void> checked({required bool tight}) async {
    run!
      ..checkedAt = _made
      ..stopped = !tight;
    await _changed();
  }
}
