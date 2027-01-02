// The test day to the Mac: one sheet with every swing's test, sort, number and reading, beside what the club said
// (POST /api/phone/tests, web/swinglab/labtests.py). The swings and videos go their usual way first (mac_sync.dart); the
// sheet names each swing by its recording's hash, so it can be sent again at any time and the Mac just keeps the newest.
import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../logic/lab_tests.dart';
import '../logic/strike.dart';
import 'clips.dart';
import 'lab_store.dart';
import 'mac_sync.dart';
import 'strikes.dart';

const sheetKind = 'swing_lab_phone_tests';

/// The Mac keeps this much of a note.
String _first300(String s) => (s.length > 300 ? s.substring(0, 300) : s).trim();

/// The sheet as it goes to the Mac, or into the files shared by AirDrop.
Future<Map<String, dynamic>> labSheet(LabStore lab, Strikes strikes, ClipStore clips, String phone) async {
  final r = lab.run!, rows = <Map<String, dynamic>>[];
  for (final t in labTests) {
    final all = lab.swingsOf(t);
    List<Strike>? spots;
    if (t.spots && all.isNotEmpty) {
      try {
        spots = await strikes.ofAll([for (final x in all) x.$2]);
      } catch (_) {} // the readings go without the club's spots rather than not at all
    }
    // a Swing Lab from before 2026-12-31 drops this length without a word, so it also goes as a note on the first swing
    final net = r.setup[t.id]?['net_in'];
    for (final (i, (s, e)) in all.indexed) {
      final spot = spots?[i], own = e.asSent;
      rows.add({
        ...s.toJson(),
        if (net != null && i == 0) 'note': _first300('Ball spot to net: $net in. ${s.note}'),
        'made_ms': e.time?.millisecondsSinceEpoch,
        'time_source': e.timeSource,
        'board_swing_id': e.id,
        'videos': clips.of(e).length,
        // what the club said, for a sheet that has to do without its swings
        'club': {
          'speed_mph': own.speedMph,
          'loft': own.num('v2_address_loft_deg'),
          'lie': own.num('v2_address_lie_deg'),
          'tempo': own.tempoRatio,
          'back_ms': own.backMs,
          'down_ms': own.downMs,
          'hit': own.ball,
          'toe': spot?.toe,
          'high': spot?.high,
          'what': spot?.what,
        },
      });
    }
  }
  return {
    'kind': sheetKind,
    'version': 1,
    'id': r.id,
    'started_ms': r.started.millisecondsSinceEpoch,
    'rev': r.rev,
    'phone': phone,
    'tests': [
      for (final t in labTests) {'id': t.id, 'title': t.title, 'planned': t.swings},
    ],
    if (r.setup.isNotEmpty) 'setup': r.setup,
    'swings': rows,
  };
}

class LabSync extends ChangeNotifier {
  final LabStore lab;
  final Strikes strikes;
  final ClipStore clips;
  final MacApi? Function() api;
  final String Function() phone;
  LabSync({required this.lab, required this.strikes, required this.clips, required this.api, required this.phone});

  bool busy = false;
  String message = '';

  /// The Mac has the sheet as it is now.
  bool get upToDate => lab.run == null || lab.run!.sentRev == lab.run!.rev && setEquals(lab.run!.sentSwings, lab.shas);

  /// Sends the sheet. True when the Mac has it; [message] says what went wrong otherwise.
  Future<bool> send() async {
    final r = lab.run;
    if (busy || r == null) return false;
    final a = api();
    if (a == null) {
      message = 'Pair with the Mac first (Settings).';
      notifyListeners();
      return false;
    }
    busy = true;
    message = 'Sending the test sheet…';
    notifyListeners();
    try {
      final rev = r.rev, sheet = await labSheet(lab, strikes, clips, phone());
      final answer = await a.call('api/phone/tests', body: utf8.encode(jsonEncode(sheet)));
      if (answer.code == 401) throw MacSyncException('the Mac no longer knows this phone: pair again');
      if (answer.code == 403 || answer.code == 404) {
        throw MacSyncException(
          'the Mac runs an older Swing Lab that has no place for it. It stays on this phone until the Mac is updated',
        );
      }
      if (!answer.ok) throw MacSyncException(answer.error);
      final there = (answer.json['rev'] as num?)?.toInt() ?? rev;
      if (there > rev) {
        // this phone went back to its last good copy after a damaged file; the next send replaces the Mac's
        r.rev = there;
        await lab.touch();
        message = 'The Mac has a later copy of the test sheet. Check your last readings here, then send again.';
        return false;
      }
      if (sheet.containsKey('setup') && answer.json['setup'] != true) {
        message =
            'The Mac runs an older Swing Lab: it has the readings, but not what you measured for the test. '
            'Send again once it is updated.';
        return false;
      }
      final missing = (answer.json['missing'] as num?)?.toInt() ?? 0;
      if (missing > 0) {
        // kept there, but it goes again once the swings have arrived
        message = 'The Mac has the test sheet, but not $missing of its swings yet.';
        return false;
      }
      await lab.sent(r, rev, {for (final s in sheet['swings'] as List) (s as Map)['sha256'] as String});
      message = 'The Mac has the test sheet.';
      return true;
    } catch (e) {
      message = 'Test sheet not sent: $e';
      return false;
    } finally {
      if (a is HttpMacApi) a.close();
      busy = false;
      notifyListeners();
    }
  }
}
