// The phone's swings into Swing Lab on the Mac, over the phone link Swing Lab already has
// (https://<Mac>.local:8767/, web/server.py PhoneHandler; the Mac side is web/phonesync.py).
//
//   pair     once, with the 6-digit code from Lab › Record (the same pairing as the camera page). The app
//            fetches the Mac's local CA (http://<Mac>.local:8766/ca.crt) and trusts only that CA for the Mac,
//            in its own SecurityContext (Android's Dart doesn't see user-installed certificates).
//   send     20 pings -> this phone's clock against the Mac's (fastest third, as the camera page does);
//            which swings the Mac already has (known); each other record uploaded as it came from the club
//            (the Mac checks length, SHA-256 and CRC before keeping it); then one commit, and every swing is
//            marked with where the Mac saved it. Safe to repeat at any point: the Mac knows a swing by its hash.
// The HTTP layer is MacApi: HttpMacApi in the app, a fake in test/mac_sync_test.dart, the real Python
// server in the end-to-end test (web/test/test_phone_sync_e2e.py).
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'clips.dart';
import 'swing_store.dart';

class MacReply {
  final int code;
  final Map<String, dynamic> json;
  const MacReply(this.code, this.json);
  bool get ok => code == 200;
  String get error => (json['error'] as String?) ?? 'HTTP $code';
}

abstract class MacApi {
  /// GET or (with [body]) POST a path of the phone link, with this phone's token.
  Future<MacReply> call(String path, {List<int>? body, String contentType = 'application/json'});

  /// POST a file, read as it goes out (a video doesn't fit in memory twice).
  Future<MacReply> send(String path, File file, {String contentType = 'video/quicktime'});
}

/// The pairing with one Mac: its address, the token, and the Mac's local CA (PEM).
class MacPairing {
  final String url; // https://<Mac>.local:8767/
  final String token;
  final String caPem;
  final String name; // what the Mac calls this phone
  const MacPairing(this.url, this.token, this.caPem, this.name);

  static const _key = 'mac_pairing_v1';

  static Future<MacPairing?> load() async {
    final s = (await SharedPreferences.getInstance()).getString(_key);
    if (s == null) return null;
    final j = jsonDecode(s) as Map<String, dynamic>;
    return MacPairing(j['url'] as String, j['token'] as String, j['ca_pem'] as String, j['name'] as String? ?? 'Phone');
  }

  Future<void> save() async => (await SharedPreferences.getInstance()).setString(
    _key,
    jsonEncode({'url': url, 'token': token, 'ca_pem': caPem, 'name': name}),
  );

  static Future<void> forget() async => (await SharedPreferences.getInstance()).remove(_key);

  /// Same Mac as Settings' address (scheme, host and port)?
  bool isFor(String macUrl) {
    final a = Uri.tryParse(url), b = Uri.tryParse(macUrl.trim());
    return a != null &&
        b != null &&
        a.scheme == b.scheme &&
        a.host.toLowerCase() == b.host.toLowerCase() &&
        a.port == b.port;
  }
}

class HttpMacApi implements MacApi {
  final Uri base;
  final String? token;
  final HttpClient _http;

  HttpMacApi(String url, String caPem, {this.token, Duration timeout = const Duration(seconds: 20)})
    : base = Uri.parse(url.endsWith('/') ? url : '$url/'),
      _http =
          HttpClient(context: SecurityContext(withTrustedRoots: false)..setTrustedCertificatesBytes(utf8.encode(caPem)))
            ..connectionTimeout = timeout
            ..idleTimeout = const Duration(seconds: 5);

  HttpMacApi.forPairing(MacPairing p) : this(p.url, p.caPem, token: p.token);

  /// The Mac's local CA, from the plain-HTTP listener next to the phone link (port 8766 by default).
  static Future<String> fetchCa(String macUrl, {int? caPort}) async {
    final u = Uri.parse(macUrl);
    final caUri = Uri(scheme: 'http', host: u.host, port: caPort ?? (u.hasPort ? u.port - 1 : 8766), path: '/ca.crt');
    final c = HttpClient()..connectionTimeout = const Duration(seconds: 10);
    try {
      final req = await c.getUrl(caUri);
      final res = await req.close().timeout(const Duration(seconds: 15));
      final pem = await res.transform(utf8.decoder).join();
      if (res.statusCode != 200 || !pem.contains('BEGIN CERTIFICATE')) {
        throw HttpException('no certificate at $caUri (HTTP ${res.statusCode})');
      }
      return pem;
    } finally {
      c.close(force: true);
    }
  }

  /// Pairs with the code from Lab › Record. Returns the pairing (not saved yet).
  static Future<MacPairing> pair(String macUrl, String code, String name, {String? caPem, int? caPort}) async {
    final pem = caPem ?? await fetchCa(macUrl, caPort: caPort);
    final api = HttpMacApi(macUrl, pem);
    try {
      final r = await api.call('api/phone/pair', body: utf8.encode(jsonEncode({'code': code.trim(), 'name': name})));
      if (!r.ok || r.json['token'] is! String) throw MacSyncException(r.error);
      return MacPairing(api.base.toString(), r.json['token'] as String, pem, name);
    } finally {
      api.close();
    }
  }

  @override
  Future<MacReply> call(String path, {List<int>? body, String contentType = 'application/json'}) async {
    final uri = base.resolve(path);
    final req = body == null ? await _http.getUrl(uri) : await _http.postUrl(uri);
    if (token != null) req.headers.set('X-Phone-Token', token!);
    if (body != null) {
      req.headers.contentType = ContentType.parse(contentType);
      req.contentLength = body.length;
      req.add(body);
    }
    return _reply(req);
  }

  @override
  Future<MacReply> send(String path, File file, {String contentType = 'video/quicktime'}) async {
    final req = await _http.postUrl(base.resolve(path));
    if (token != null) req.headers.set('X-Phone-Token', token!);
    req.headers.contentType = ContentType.parse(contentType);
    req.contentLength = await file.length();
    try {
      // a Mac that went to sleep takes nothing more: give up below 100 kB a second
      await req.addStream(file.openRead()).timeout(Duration(seconds: 30 + req.contentLength ~/ 100000));
    } catch (e) {
      req.abort();
      rethrow;
    }
    return _reply(req);
  }

  Future<MacReply> _reply(HttpClientRequest req) async {
    final res = await req.close().timeout(const Duration(seconds: 60));
    final text = await res.transform(utf8.decoder).join().timeout(const Duration(seconds: 60));
    Map<String, dynamic> j;
    try {
      final d = text.isEmpty ? <String, dynamic>{} : jsonDecode(text);
      j = d is Map<String, dynamic> ? d : {'value': d};
    } on FormatException {
      j = {'error': 'not JSON (HTTP ${res.statusCode})'};
    }
    return MacReply(res.statusCode, j);
  }

  void close() => _http.close(force: true);
}

class MacSyncException implements Exception {
  final String message;
  MacSyncException(this.message);
  @override
  String toString() => message;
}

/// What one send did.
class SyncResult {
  final int sent, already, refused;
  final List<String> sessions;
  const SyncResult(this.sent, this.already, this.sessions, {this.refused = 0});
  String describe() {
    if (sent == 0 && already == 0 && refused == 0) {
      return 'Nothing to send: the Mac has every swing.';
    }
    final parts = [
      if (sent > 0) '$sent swing${sent == 1 ? '' : 's'} sent${sessions.isEmpty ? '' : ': ${sessions.join(', ')}'}',
      if (already > 0) '$already already on the Mac',
      if (refused > 0) '$refused the Mac can\'t save (see the swing)',
    ];
    return '${parts.join('; ')}.';
  }
}

/// (offset ms = Mac clock - this phone's clock, round trip ms) from pings, fastest third (phone.js).
Future<(double, double)> measureOffset(MacApi api, {int pings = 20, int Function()? nowMs}) async {
  final now = nowMs ?? () => DateTime.now().millisecondsSinceEpoch;
  final samples = <(double, double)>[];
  for (var i = 0; i < pings; i++) {
    final t0 = now();
    final r = await api.call('api/phone/ping?t0=$t0');
    final t1 = now();
    final s = r.json['server_ms'];
    if (!r.ok || s is! num) {
      throw MacSyncException(r.ok ? 'no clock in the ping answer' : r.error);
    }
    samples.add(((t1 - t0).toDouble(), s.toDouble() - (t0 + t1) / 2));
  }
  samples.sort((a, b) => a.$1.compareTo(b.$1));
  final best = samples.take((samples.length / 3).ceil()).toList();
  final off = best.map((e) => e.$2).reduce((a, b) => a + b) / best.length;
  final rtt = best.map((e) => e.$1).reduce((a, b) => a + b) / best.length;
  return (off, rtt);
}

/// One swing for the commit (web/phonesync.py PhoneSync.commit).
Map<String, dynamic> commitItem(SwingEntry e) => {
  'sha256': e.sha256,
  'club': e.club,
  'time_ms': e.time?.millisecondsSinceEpoch,
  'time_source': e.timeSource,
  'tee_in': ?e.teeIn, // (for swings shared as files; the Mac link has [MacSync.sendTees])
  'status': e.statusBootId == null || e.statusUptimeMs == null || e.statusReadAt == null
      ? null
      : {
          'boot_id': e.statusBootId,
          'uptime_ms': e.statusUptimeMs,
          'read_at_ms': e.statusReadAt!.millisecondsSinceEpoch,
        },
};

class MacSync extends ChangeNotifier {
  final SwingStore store;
  final MacApi? Function() api; // null: not paired with a Mac

  bool busy = false;
  String message = '';
  SyncResult? last;

  /// Swings per commit (the Mac takes up to 2000; a day of practice is ~100).
  final int batchSize;

  /// What a swing belongs to (a Lab test's name): each has a session of its own on the Mac, with this in its notes.
  final String? Function(SwingEntry e)? groupOf;

  /// The videos: where the Mac saw the hit in one, its mark goes there.
  final ClipStore? clips;

  MacSync({required this.store, required this.api, this.batchSize = 500, this.groupOf, this.clips});

  Future<void>? _running;

  /// Sends every swing the Mac doesn't have. One at a time: a second call while one runs waits for it.
  /// [wanted] is asked when it is this send's turn: false = nothing is sent after all.
  Future<SyncResult> send({bool Function()? wanted}) async {
    while (_running != null) {
      await _running;
    }
    if (wanted != null && !wanted()) return const SyncResult(0, 0, []);
    final done = Completer<void>();
    _running = done.future;
    busy = true;
    message = 'Sending swings to the Mac…';
    notifyListeners();
    try {
      final r = await _send();
      last = r;
      message = r.describe();
      return r;
    } catch (e) {
      message = 'Not sent: $e';
      rethrow;
    } finally {
      busy = false;
      _running = null;
      done.complete();
      notifyListeners();
    }
  }

  /// [send] when paired and there is something to send; errors only change [message] (automatic sends).
  Future<SyncResult?> sendQuietly({bool Function()? wanted}) async {
    if (api() == null || store.unsent.isEmpty) return null;
    try {
      return await send(wanted: wanted);
    } catch (_) {
      return null;
    }
  }

  /// Swings the Mac refused (marked so they aren't sent again) become unsent again: after Swing Lab on the
  /// Mac was updated, or when pairing again. Returns how many.
  Future<int> retryRefused() async {
    final n = store.swings.where((s) => s.macError != null).length;
    for (final s in store.swings) {
      s.macError = null;
    }
    if (n > 0) await store.save();
    notifyListeners();
    return n;
  }

  Future<SyncResult> _send() async {
    final a = api();
    if (a == null) {
      throw MacSyncException('pair with Swing Lab on the Mac first (Settings)');
    }
    try {
      return await _sendWith(a);
    } finally {
      if (a is HttpMacApi) a.close(); // the app makes one per send
    }
  }

  Future<SyncResult> _sendWith(MacApi a) async {
    final todo = store.unsent;
    if (todo.isEmpty) return const SyncResult(0, 0, []);
    final (offset, rtt) = await measureOffset(a);
    var sent = 0, already = 0, refused = 0;
    final sessions = <String>[];
    final groups = <String?, List<SwingEntry>>{};
    for (final e in todo) {
      (groups[groupOf?.call(e)] ??= []).add(e);
    }
    for (final MapEntry(key: group, value: some) in groups.entries) {
      for (var i = 0; i < some.length; i += batchSize) {
        final r = await _batch(
          a,
          some.sublist(i, i + batchSize > some.length ? some.length : i + batchSize),
          offset,
          rtt,
          group,
        );
        sent += r.sent;
        already += r.already;
        refused += r.refused;
        sessions.addAll(r.sessions.where((s) => !sessions.contains(s)));
      }
    }
    return SyncResult(sent, already, sessions, refused: refused);
  }

  Future<SyncResult> _batch(MacApi a, List<SwingEntry> todo, double offset, double rtt, String? group) async {
    // what the Mac already has (a swing sent before whose answer never arrived, or fetched by the Mac itself)
    var already = 0, refused = 0;
    final k = await _post(a, 'api/phone/swings/known', {
      'sha256': [for (final e in todo) e.sha256],
    });
    final known = (k.json['known'] as Map?) ?? const {};
    for (final e in todo) {
      final p = MacPlace.fromJson(known[e.sha256]);
      if (p != null) {
        e.mac = p;
        already++;
      }
    }
    if (already > 0) await store.save();
    var rest = todo.where((e) => e.mac == null).toList();
    if (rest.isEmpty) return SyncResult(0, already, const []);

    for (final e in rest) {
      if (e.deletedAt == null && !await _upload(a, e)) refused++;
    }
    rest = rest.where((e) => e.deletedAt == null).toList(); // deleted while the others were on their way
    if (rest.isEmpty) return SyncResult(0, already, const [], refused: refused);
    if (refused > 0) {
      await store.save();
      rest = rest.where((e) => e.macError == null).toList();
      if (rest.isEmpty) {
        return SyncResult(0, already, const [], refused: refused);
      }
    }
    final body = <String, Object>{
      'offset_ms': offset,
      'rtt_ms': rtt,
      'test': ?group,
      'swings': [for (final e in rest) commitItem(e)],
    };
    var r = await a.call('api/phone/swings/commit', body: utf8.encode(jsonEncode(body)));
    if (r.code == 409 && r.json['missing'] is List) {
      // the Mac lost a staged record: send those again, once
      final missing = Set<String>.from(r.json['missing'] as List);
      for (final e in rest.where((e) => missing.contains(e.sha256))) {
        if (!await _upload(a, e)) refused++;
      }
      if (rest.any((e) => e.macError != null)) {
        await store.save();
        rest = rest.where((e) => e.macError == null).toList();
        body['swings'] = [for (final e in rest) commitItem(e)];
      }
      r = await a.call('api/phone/swings/commit', body: utf8.encode(jsonEncode(body)));
    }
    if (!r.ok) throw MacSyncException(r.error);
    final placed = (r.json['swings'] as Map?) ?? const {};
    var sent = 0;
    for (final e in rest) {
      final v = placed[e.sha256];
      if (v is Map && v['error'] is String) {
        e.macError = v['error'] as String; // the Mac can't save this one: not sent again
        refused++;
        continue;
      }
      final p = MacPlace.fromJson(v);
      if (p == null) continue;
      e.mac = p;
      if ((placed[e.sha256] as Map)['new'] == true) {
        sent++;
      } else {
        already++;
      }
    }
    await store.save();
    return SyncResult(sent, already, List<String>.from((r.json['sessions'] as List?) ?? const []), refused: refused);
  }

  bool _tees = false;

  /// The tee heights set or changed since the Mac last got them, of the swings it has. Quietly: what doesn't get through stays
  /// due (a Mac with an older Swing Lab has no place for them).
  Future<void> sendTees() async {
    final due = store.teesDue, a = due.isEmpty || _tees ? null : api();
    if (a == null) return;
    _tees = true;
    try {
      final sent = {for (final e in due) e.sha256: e.teeIn};
      final r = await a.call('api/phone/tees', body: utf8.encode(jsonEncode({'tees': sent})));
      if (!r.ok || r.json['saved'] is! List) return;
      final there = Set<String>.from(r.json['saved'] as List);
      for (final e in due) {
        if (there.contains(e.sha256) && e.teeIn == sent[e.sha256]) e.teeDue = false; // not one changed in the meantime
      }
      await store.save();
    } catch (_) {
      // next time
    } finally {
      _tees = false;
      if (a is HttpMacApi) a.close();
    }
  }

  /// Asks the Mac what the videos say of these swings' paths (null: the newest [_most] it has), and keeps it with them. Quietly: an
  /// older Swing Lab doesn't know the question. True: it is still reading one, so ask again.
  Future<bool> askPaths([List<SwingEntry>? some]) async {
    final there = (some ?? store.swings)
        .where((e) => e.mac != null && e.deletedAt == null && e.sha256.isNotEmpty)
        .toList();
    final ask = there.length > _most ? there.sublist(there.length - _most) : there;
    final a = ask.isEmpty ? null : api();
    if (a == null) return false;
    bool reading() => ask.any((e) => e.videoPath?.state == 'reading');
    try {
      final r = await a.call(
        'api/phone/paths',
        body: utf8.encode(
          jsonEncode({
            'sha256': [for (final e in ask) e.sha256],
          }),
        ),
      );
      final got = r.json['paths'];
      if (!r.ok || got is! Map) return reading();
      var changed = false, moved = false;
      for (final e in ask) {
        final said = got[e.sha256];
        if (said is! Map) continue; // the Mac no longer has this swing: what it said stands
        if (clips?.seen(e.sha256, said) ?? false) moved = true;
        final v = videoPathOf(said);
        if (v == e.videoPath) continue;
        e.videoPath = v;
        changed = true;
      }
      if (changed) await store.save();
      if (moved) await clips!.save();
      return reading();
    } catch (_) {
      return reading(); // next time
    } finally {
      if (a is HttpMacApi) a.close();
    }
  }

  static const _most = 200; // the Mac takes no more at once (web/swinglab/pathvideo.py MOST)

  /// Uploads one record. False: it can't be sent, for good: the Mac refused it (422: its own checks failed),
  /// or its file on this phone is missing or changed; the entry is marked and the others go on. Anything else
  /// that isn't OK throws (try again later).
  Future<bool> _upload(MacApi a, SwingEntry e) async {
    List<int> bytes;
    try {
      bytes = await store.bytes(e);
    } on FileSystemException {
      e.macError = 'its file on this phone is missing';
      return false;
    }
    if (recordHash(bytes) != e.sha256) {
      e.macError = 'its file on this phone has changed';
      return false;
    }
    final r = await a.call(
      'api/phone/swings/upload?sha256=${e.sha256}',
      body: bytes,
      contentType: 'application/octet-stream',
    );
    if (r.code == 422) {
      e.macError = r.error;
      return false;
    }
    if (!r.ok) {
      throw MacSyncException(
        r.code == 401 ? 'the Mac no longer knows this phone: pair again' : 'swing ${e.id}: ${r.error}',
      );
    }
    return true;
  }

  Future<MacReply> _post(MacApi a, String path, Object body) async {
    final r = await a.call(path, body: utf8.encode(jsonEncode(body)));
    if (!r.ok) {
      throw MacSyncException(r.code == 401 ? 'the Mac no longer knows this phone: pair again' : r.error);
    }
    return r;
  }
}

/// The videos of swings the Mac has, to where it keeps a swing's videos (POST /api/phone/upload, the phone camera page's way;
/// without a frame log the Mac takes it as a dropped slow-motion clip). One at a time, each marked when it is there.
class ClipSync extends ChangeNotifier {
  final SwingStore store;
  final ClipStore clips;
  final MacApi? Function() api;
  ClipSync({required this.store, required this.clips, required this.api});

  bool busy = false;
  String message = '';
  final _failed = <Clip>{}; // didn't get through: the others first

  /// Videos that can go: their swing is on the Mac, they aren't.
  List<(Clip, MacPlace)> get unsent {
    final where = {
      for (final e in store.swings)
        if (e.mac != null && e.deletedAt == null && clipKey(e) != null) clipKey(e)!: e.mac!,
    };
    return [
      for (final c in clips.all.reversed)
        if (c.mac == null && c.macError == null && where[c.swing] != null) (c, where[c.swing]!),
    ];
  }

  /// Sends them; [wanted] is asked before each. Errors only change [message]. Returns how many went.
  Future<int> send({bool Function()? wanted}) async {
    if (busy) return 0;
    final a = unsent.isEmpty ? null : api();
    if (a == null) return 0;
    busy = true;
    var sent = 0, refused = 0, inARow = 0;
    Object? trouble;
    try {
      final all = unsent;
      final todo = [...all.where((x) => !_failed.contains(x.$1)), ...all.where((x) => _failed.contains(x.$1))];
      for (final (i, (c, p)) in todo.indexed) {
        if (wanted != null && !wanted()) break;
        message = 'Sending video ${i + 1} of ${todo.length} to the Mac…';
        notifyListeners();
        final f = File(clips.path(c));
        if (!await f.exists()) continue;
        final q = Uri(
          queryParameters: {
            'session': p.session,
            'swing': '${p.swing}',
            'ext': 'mov',
            'camera': 'Swing Lab app',
            'fps': '240',
          },
        ).query;
        final MacReply r;
        try {
          r = await a.send('api/phone/upload?$q', f);
        } catch (e) {
          // a Mac that won't have one video hangs up on it: the next may go. Twice in a row is the connection.
          trouble = e;
          _failed.add(c);
          if (++inARow == 2) break;
          continue;
        }
        inARow = 0;
        if (r.code == 400) {
          c.macError = r.error;
          refused++;
        } else if (!r.ok || r.json['video'] is! String) {
          throw MacSyncException(r.code == 401 ? 'the Mac no longer knows this phone: pair again' : r.error);
        } else {
          c.mac = r.json['video'] as String;
          sent++;
        }
        await clips.save();
      }
      message = [
        if (sent > 0) '$sent video${sent == 1 ? '' : 's'} sent.',
        if (refused > 0) '$refused the Mac can\'t save.',
        if (trouble != null) 'Videos not sent: $trouble',
      ].join(' ');
    } catch (e) {
      message = 'Videos not sent: $e';
    } finally {
      if (a is HttpMacApi) a.close();
      busy = false;
      notifyListeners();
    }
    return sent;
  }

  /// Videos the Mac refused get another try. Returns how many.
  Future<int> retryRefused() async {
    final again = clips.all.where((c) => c.macError != null).toList();
    for (final c in again) {
      c.macError = null;
    }
    if (again.isNotEmpty) await clips.save();
    return again.length;
  }
}

/// The AirDrop / Files fallback: the unsent records plus a manifest with what the phone link's commit would
/// carry (club, times, the club's Status), for Swing Lab's Lab › Import (web/phonesync.py MANIFEST_KIND).
/// [swings]: these instead of the unsent ones (one practice day). [sheet]: a test day (lab_sync.dart). Returns the file paths to share (empty: none).
Future<List<String>> shareBundle(
  SwingStore store,
  String phone, {
  DateTime? now,
  List<SwingEntry>? swings,
  Map<String, dynamic>? sheet,
}) async {
  final todo = swings ?? store.unsent;
  if (todo.isEmpty && sheet == null) return const [];
  final dir = Directory('${store.dir.path}/share');
  if (await dir.exists()) await dir.delete(recursive: true);
  await dir.create(recursive: true);
  final stamp = (now ?? DateTime.now()).toIso8601String().replaceAll(RegExp(r'[^0-9T]'), '').substring(0, 15);
  final manifest = File('${dir.path}/swing_lab_swings_$stamp.json');
  await manifest.writeAsString(
    jsonEncode({
      'kind': 'swing_lab_phone_swings',
      'phone': phone,
      'swings': [
        for (final e in todo) {...commitItem(e), 'file': e.file},
      ],
    }),
    flush: true,
  );
  final tests = sheet == null ? null : File('${dir.path}/swing_lab_tests_$stamp.json');
  await tests?.writeAsString(jsonEncode(sheet), flush: true);
  return [for (final e in todo) '${store.dir.path}/${e.file}', manifest.path, ?tests?.path];
}
