// Swings kept on the phone: every record the club sends is saved as it came (swing_<id>.rec, the
// same bytes the Mac's swing_record.py reads) plus a small index, BEFORE the club is told it may
// reuse the space (ack). Each swing also keeps its record's SHA-256 (its identity on the Mac: the same
// swing sent twice is the same hash), the club's Status read that dates it (boot count, uptime, when it
// was read on this phone's clock) and, once Swing Lab on the Mac has it, where (session, swing number).
// The player can correct a swing's club, add a note, and delete it: a deleted swing stays under "Recently
// deleted" for 30 days before its file goes. The records are the truth: a damaged index is replaced by the one
// before it, and whatever that misses is read back from the records.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';

import '../logic/swing_path.dart' show pathLean;
import '../protocol/board.dart';
import '../protocol/record.dart';

/// Where Swing Lab on the Mac saved a swing.
class MacPlace {
  final String session;
  final int swing;
  const MacPlace(this.session, this.swing);
  Map<String, dynamic> toJson() => {'session': session, 'swing': swing};
  static MacPlace? fromJson(Object? j) => j is Map && j['session'] is String && j['swing'] is int
      ? MacPlace(j['session'] as String, j['swing'] as int)
      : null;
  @override
  String toString() => '$session #$swing';
}

/// The highest tee that can be set, in.
const teeMost = 4.0;

double? _tee(Object? v) => v is num && v >= 0 && v <= teeMost ? v.toDouble() : null;

/// What Swing Lab on the Mac says about the swing path from a swing's video: [state] is "yes" ([deg], one standard deviation [pm], and without
/// a hit [place]: where the head passed, metres from where it rested), "no" (and [why] the video couldn't be used) or "reading".
typedef VideoPath = ({String state, double? deg, double? pm, String? why, (double, double, double)? place});

VideoPath? videoPathOf(Object? j) {
  if (j is! Map) return null;
  final place = switch (j['place']) {
    [final num x, final num y, final num z] => (x.toDouble(), y.toDouble(), z.toDouble()),
    _ => null,
  };
  final state = j['state'], deg = j['path_deg'], pm = j['error_deg'], why = j['why'];
  return switch (state) {
    'yes' when deg is num && pm is num && deg.isFinite && pm.isFinite => (
      state: 'yes',
      deg: deg.toDouble(),
      pm: pm.toDouble(),
      why: null,
      place: place,
    ),
    'no' when why is String => (state: 'no', deg: null, pm: null, why: why, place: null),
    'reading' => (state: 'reading', deg: null, pm: null, why: null, place: null),
    _ => null,
  };
}

class SwingEntry {
  final int id;
  final DateTime? time;
  final String timeSource; // club clock / club uptime / received
  String club;
  final Map<String, String> said; // the swing's numbers as the club sent them (summary): what is stored
  Map<String, String>? reread; // the same with those at impact read again (data/paths.dart); not stored
  final String file;
  String sha256; // of the record's bytes ('' until worked out on load)
  final int? statusBootId, statusUptimeMs; // the club's Status read before the swing was fetched
  final DateTime? statusReadAt;
  MacPlace? mac; // on the Mac (null: not sent yet)
  String? macError; // the Mac refused it for good (why); not sent again
  String note; // the player's own words (this phone only: the Mac has no field for them)
  DateTime? deletedAt; // in Recently deleted since
  double? teeIn; // in from the mat to the bottom of the ball, as the player says: 0 = on the mat, null = not said
  bool teeDue; // the Mac doesn't have that yet
  VideoPath? videoPath; // the swing path from its video, as the Mac last said (null: no video there, or not asked)

  SwingEntry(
    this.id,
    this.time,
    this.timeSource,
    this.club,
    this.said,
    this.file, {
    this.sha256 = '',
    this.statusBootId,
    this.statusUptimeMs,
    this.statusReadAt,
    this.mac,
    this.macError,
    this.note = '',
    this.deletedAt,
    this.teeIn,
    this.teeDue = false,
    this.videoPath,
  });

  /// The swing's numbers, as the screens show them: face and path from where the face pointed at address, as the replay and the path
  /// do. The club gives it from square to the shaft, which is off by however far the hands were ahead at address.
  Map<String, String> get values {
    final own = reread ?? said;
    if (!identical(own, _from)) {
      _from = own;
      final face = double.tryParse(own['v2_face_deg'] ?? ''), start = double.tryParse(own['v2_address_face_deg'] ?? '');
      final path = double.tryParse(own['v2_path_deg_experimental'] ?? '');
      _shown = start == null
          ? own
          : {
              ...own,
              if (face != null) 'v2_face_deg': (face - start).toStringAsFixed(2),
              if (path != null) 'v2_path_deg_experimental': (path + start - pathLean).toStringAsFixed(2),
            };
    }
    return _shown;
  }

  Map<String, String>? _from;
  late Map<String, String> _shown;

  /// This swing with the club's own numbers only.
  SwingEntry get asSent => SwingEntry(id, time, timeSource, club, said, file, sha256: sha256);

  /// [said] never changes: written once, not at every save (with years of swings they are most of the index).
  late final String _valuesJson = jsonEncode(said);

  /// This entry in the index: [toJson] with the written-once values.
  String encode() {
    final rest = jsonEncode(toJson()..remove('values'));
    return '${rest.substring(0, rest.length - 1)},"values":$_valuesJson}';
  }

  Map<String, dynamic> toJson() => {
    'id': id,
    'time': time?.toIso8601String(),
    'time_source': timeSource,
    'club': club,
    'values': said,
    'file': file,
    'sha256': sha256,
    if (statusBootId != null)
      'status': {'boot_id': statusBootId, 'uptime_ms': statusUptimeMs, 'read_at': statusReadAt?.toIso8601String()},
    if (mac != null) 'mac': mac!.toJson(),
    if (macError != null) 'mac_error': macError,
    if (note.isNotEmpty) 'note': note,
    if (deletedAt != null) 'deleted_at': deletedAt!.toIso8601String(),
    'tee_in': ?teeIn,
    if (teeDue) 'tee_due': true,
    if (videoPath case final v? when v.state != 'reading')
      'video_path': {
        'state': v.state,
        'path_deg': ?v.deg,
        'error_deg': ?v.pm,
        'why': ?v.why,
        if (v.place case (final x, final y, final z)) 'place': [x, y, z],
      },
  };

  static SwingEntry fromJson(Map<String, dynamic> j) {
    final st = j['status'] is Map ? j['status'] as Map : const {};
    return SwingEntry(
      j['id'] as int,
      j['time'] == null ? null : DateTime.parse(j['time'] as String),
      j['time_source'] as String? ?? 'received',
      j['club'] as String? ?? '',
      Map<String, String>.from(j['values'] as Map),
      j['file'] as String,
      sha256: j['sha256'] as String? ?? '',
      statusBootId: st['boot_id'] as int?,
      statusUptimeMs: st['uptime_ms'] as int?,
      statusReadAt: st['read_at'] == null ? null : DateTime.parse(st['read_at'] as String),
      mac: MacPlace.fromJson(j['mac']),
      macError: j['mac_error'] as String?,
      note: j['note'] as String? ?? '',
      deletedAt: DateTime.tryParse(j['deleted_at'] as String? ?? ''),
      teeIn: _tee(j['tee_in']),
      teeDue: j['tee_due'] == true,
      videoPath: videoPathOf(j['video_path']),
    );
  }

  double? num(String k) => double.tryParse(values[k] ?? '');
  double? get tempoRatio => num('v2_ratio_1ms') ?? num('tempo_ratio');
  double? get backMs => num('v2_backswing_1ms') ?? num('backswing_ms');
  double? get downMs => num('v2_downswing_1ms') ?? num('downswing_ms');
  double? get speedMph {
    final v = num('v2_speed_c_mps');
    return v == null ? null : v * 2.23694;
  }

  double? get faceDeg => num('v2_face_deg'); // + closed (right-hander), from where it pointed at address
  // 'unknown' (a sensor gap at impact, 2026-11-30) is neither a ball strike nor an air swing
  bool? get ball => switch (values['v2_ball']) {
    'yes' => true,
    'no' => false,
    _ => null,
  };

  /// Not a golf swing: synthetic, or made with the board on the bench (as web/server.py's "test").
  bool get dryRun => (values['fw'] ?? '').contains('dry run') || club.trim().toLowerCase() == 'bench';
}

String recordHash(List<int> bytes) => sha256.convert(bytes).toString();

/// How long a deleted swing can still be restored.
const keepDeleted = Duration(days: 30);

class SwingStore extends ChangeNotifier {
  final Directory dir;

  /// Every swing with a place in the index, the recently deleted ones too: the screens use [list].
  final List<SwingEntry> swings = [];

  /// Hashes of the swings [load] removed for good (deleted more than 30 days ago): their videos go too.
  final List<String> purged = [];

  /// What [load] had to repair, for the player ('' = nothing).
  String repaired = '';

  SwingStore(this.dir);

  File get _index => File('${dir.path}/index.json');

  File get _backup => File('${dir.path}/index.bak.json');

  /// The entries of an index file, or null when it is missing or not an index. An entry that can't be read is
  /// left out (its record is taken back in by [load]) and [damaged] is called.
  Future<List<SwingEntry>?> _read(File f, void Function() damaged) async {
    if (!await f.exists()) return null;
    final List<dynamic> j;
    try {
      j = jsonDecode(await f.readAsString()) as List<dynamic>;
    } catch (_) {
      damaged();
      return null;
    }
    final out = <SwingEntry>[];
    for (final e in j) {
      try {
        out.add(SwingEntry.fromJson(e as Map<String, dynamic>));
      } catch (_) {
        damaged();
      }
    }
    return out;
  }

  Future<void> load({DateTime? now}) async {
    await dir.create(recursive: true);
    swings.clear();
    repaired = '';
    purged.clear();
    var damaged = false;
    var main = await _read(_index, () => damaged = true);
    if (damaged) {
      // moved aside for a look later, so the next save can't put it in the good backup's place
      try {
        await _index.rename('${dir.path}/index.damaged.json');
      } catch (_) {}
    }
    final backup = main == null || damaged ? await _read(_backup, () => damaged = true) : null;
    main ??= const [];
    swings.addAll(main);
    if (backup != null) {
      final have = main.map((s) => s.file).toSet();
      swings.addAll(backup.where((s) => !have.contains(s.file)));
    }
    var changed = false;
    for (final s in swings.where((s) => s.sha256.isEmpty)) {
      // swings saved before the hash was kept
      final f = File('${dir.path}/${s.file}');
      if (await f.exists()) {
        s.sha256 = recordHash(await f.readAsBytes());
        changed = true;
      }
    }
    // deleted more than 30 days ago: the file first, then its entry (killed in between: the entry goes next time)
    final old = (now ?? DateTime.now()).subtract(keepDeleted);
    // (not with the backup in use: it is one save old, and the swing may have been restored in that save)
    final gone = backup != null ? const <SwingEntry>[] : swings.where((s) => s.deletedAt?.isBefore(old) ?? false);
    for (final s in gone.toList()) {
      try {
        final f = File('${dir.path}/${s.file}');
        if (await f.exists()) await f.delete();
        swings.remove(s);
        purged.add(s.sha256);
        changed = true;
      } catch (_) {
        // tried again at the next start
      }
    }
    // a record whose index entry never got written (the app was killed in between): take it back in
    final listed = swings.map((s) => s.file).toSet();
    var found = 0;
    await for (final f in dir.list()) {
      final name = f.uri.pathSegments.last;
      if (f is! File || !name.startsWith('swing_') || !name.endsWith('.rec') || listed.contains(name)) {
        continue;
      }
      try {
        final bytes = await f.readAsBytes();
        final rec = SwingRecord.parse(bytes);
        if (hasRecord(recordHash(bytes))) continue;
        final clock = rec.unixTime != 0;
        swings.add(
          SwingEntry(
            rec.swingId,
            clock ? DateTime.fromMillisecondsSinceEpoch(rec.unixTime * 1000) : await f.lastModified(),
            clock ? 'club clock' : 'received',
            '',
            rec.values,
            name,
            sha256: recordHash(bytes),
          ),
        );
        changed = true;
        found++;
      } catch (_) {
        // not a sound record: leave the file alone
      }
    }
    if (damaged) {
      repaired =
          'The list of swings on this phone was damaged and has been repaired.'
          '${found > 0 ? ' $found swing${found == 1 ? '' : 's'} came back without a club: open them to set it.' : ''}';
    }
    if (changed || damaged || backup != null) {
      try {
        await save();
      } catch (e) {
        // a full phone: the app opens all the same, with every swing
        repaired = '$repaired The list of swings could not be saved ($e). Is the phone full?'.trim();
      }
    }
  }

  /// Swings show other numbers than before (nothing to save).
  void shownAgain() => notifyListeners();

  bool has(int id) => swings.any((s) => s.id == id);

  /// Is this exact record (by its SHA-256) on the phone?
  bool hasRecord(String sha) => swings.any((s) => s.sha256 == sha);

  /// Saves a record (file first, then the index) and returns its entry. The same record again returns the
  /// entry it already has (with its "on the Mac" mark). A different record with the same club id (two clubs,
  /// or a club whose store was erased) gets a file of its own: nothing on the phone is written over.
  Future<SwingEntry> add(
    SwingRecord rec, {
    required String club,
    DateTime? time,
    String timeSource = 'received',
    BoardStatus? status,
    double? teeIn,
  }) async {
    final sha = recordHash(rec.bytes);
    final i = swings.indexWhere((s) => s.sha256 == sha);
    if (i >= 0) {
      final s = swings[i]; // (a deleted one stays deleted)
      if (s.club.isNotEmpty || club.isEmpty) return s;
      // taken back from its record alone, and now the club sent it again: its club and times are known after all
      final full = _entry(rec, sha, s.file, club, time, timeSource, status)
        ..note = s.note
        ..mac = s.mac
        ..macError = s.macError
        ..teeIn = s.teeIn
        ..teeDue = s.teeDue
        ..videoPath = s.videoPath
        ..deletedAt = s.deletedAt;
      swings[i] = full;
      await save();
      return full;
    }
    var name = 'swing_${rec.swingId}.rec';
    if (swings.any((s) => s.file == name) || await File('${dir.path}/$name').exists()) {
      name = 'swing_${rec.swingId}_${sha.substring(0, 12)}.rec';
    }
    await File('${dir.path}/$name').writeAsBytes(rec.bytes, flush: true);
    final e = _entry(rec, sha, name, club, time, timeSource, status)
      ..teeIn = teeIn
      ..teeDue = teeIn != null;
    swings.add(e);
    try {
      await save();
    } catch (_) {
      swings.remove(e); // not in the index: the club must not be told it may delete it
      try {
        await File('${dir.path}/$name').delete(); // the club still has it and sends it again
      } catch (_) {}
      rethrow;
    }
    return e;
  }

  static SwingEntry _entry(
    SwingRecord rec,
    String sha,
    String file,
    String club,
    DateTime? time,
    String timeSource,
    BoardStatus? status,
  ) => SwingEntry(
    rec.swingId,
    time,
    timeSource,
    club,
    rec.values,
    file,
    sha256: sha,
    statusBootId: status?.bootId,
    statusUptimeMs: status?.uptimeMs,
    statusReadAt: status?.bootId == null ? null : status!.readAt,
  );

  /// Corrects a swing's club or note (null: as it is).
  Future<void> edit(SwingEntry e, {String? club, String? note}) => _change(e, () {
    e.club = club ?? e.club;
    e.note = note?.trim() ?? e.note;
  });

  /// How high these swings' balls were teed up (null: not said). All of them or, when it can't be saved, none.
  Future<void> setTee(List<SwingEntry> some, double? inches) async {
    final before = [for (final e in some) (e, e.teeIn, e.teeDue, e.reread)];
    for (final e in some) {
      if (e.teeIn == inches) continue;
      e
        ..teeIn = inches
        ..teeDue = true
        ..reread = null; // the path is worked out again with it
    }
    try {
      await save();
    } catch (_) {
      for (final (e, tee, due, reread) in before) {
        e
          ..teeIn = tee
          ..teeDue = due
          ..reread = reread;
      }
      rethrow;
    }
  }

  /// Heights that can go to the Mac: their swing is there.
  List<SwingEntry> get teesDue => swings.where((s) => s.teeDue && s.mac != null && s.deletedAt == null).toList();

  /// Into Recently deleted. Swing Lab on the Mac keeps its copy.
  Future<void> delete(SwingEntry e, {DateTime? now}) => _change(e, () => e.deletedAt = now ?? DateTime.now());

  Future<void> restore(SwingEntry e) => _change(e, () => e.deletedAt = null);

  /// A change by the player, saved; not saved (phone full) = not changed.
  Future<void> _change(SwingEntry e, void Function() change) async {
    final before = (e.club, e.note, e.deletedAt);
    change();
    try {
      await save();
    } catch (_) {
      e.club = before.$1;
      e.note = before.$2;
      e.deletedAt = before.$3;
      rethrow;
    }
  }

  /// Newest deletion first.
  List<SwingEntry> get deleted =>
      swings.where((s) => s.deletedAt != null).toList()..sort((a, b) => b.deletedAt!.compareTo(a.deletedAt!));

  /// Bytes of swing records on this phone (the recently deleted ones too).
  Future<int> sizeOnDisk() async {
    var n = 0;
    await for (final f in dir.list()) {
      if (f is File && f.path.endsWith('.rec')) n += await f.length();
    }
    return n;
  }

  Future<void>? _saving; // the save running now (made only while one runs: no future left from another zone)

  /// The index, written whole and swapped in (a crash leaves the old one). One save at a time (the club
  /// link and the Mac sync both save), each from its own temporary file.
  Future<void> save() async {
    while (_saving != null) {
      await _saving;
    }
    final done = Completer<void>();
    _saving = done.future;
    try {
      await _save();
    } finally {
      _saving = null;
      done.complete();
    }
    notifyListeners();
  }

  int _tmpN = 0;

  Future<void> _save() async {
    final tmp = File('${_index.path}.${pid}_${_tmpN++}.part');
    await tmp.writeAsString('[${swings.map((s) => s.encode()).join(',')}]', flush: true);
    // the index before this one stays as the backup; killed between the two renames, load() reads the backup
    if (await _index.exists()) await _index.rename(_backup.path);
    await tmp.rename(_index.path);
  }

  /// Newest first, without the board's dry runs and the deleted ones.
  List<SwingEntry> get list => swings.where((s) => !s.dryRun && s.deletedAt == null).toList().reversed.toList();

  /// Swings Swing Lab on the Mac doesn't have yet (oldest first; dry runs too, as the Mac's own Bluetooth
  /// logger keeps them).
  /// Not the ones that need a club first ([clubless]): the Mac keeps the club a swing was sent with.
  List<SwingEntry> get unsent => _unsent.where((s) => s.club.isNotEmpty).toList();
  List<SwingEntry> get clubless => _unsent.where((s) => s.club.isEmpty && !s.dryRun).toList();
  List<SwingEntry> get _unsent =>
      swings.where((s) => s.mac == null && s.macError == null && s.deletedAt == null && s.sha256.isNotEmpty).toList();

  Future<List<int>> bytes(SwingEntry e) => File('${dir.path}/${e.file}').readAsBytes();

  Future<SwingRecord> record(SwingEntry e) async =>
      SwingRecord.parse(await File('${dir.path}/${e.file}').readAsBytes());
}
