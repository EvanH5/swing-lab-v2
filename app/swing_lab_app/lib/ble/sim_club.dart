// Developer runs only (`--dart-define=SWINGLAB_SIM_CLUB=127.0.0.1:8790`): the simulated club of
// tool/sim_club.py instead of Bluetooth, which the iPhone simulator doesn't have. It is the board's own
// protocol and swing store (firmware board_sim) over a local connection, so every screen and the whole
// connection loop run as with the real club. Empty (every normal build) = the real radio.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/foundation.dart' show kReleaseMode;

import '../protocol/board.dart';

/// Never in a release build, whatever defines a last build left behind.
const simClub = kReleaseMode ? '' : String.fromEnvironment('SWINGLAB_SIM_CLUB');

class SimClubTransport implements BoardTransport {
  final Socket _s;
  final _lost = Completer<void>();
  Completer<List<String>>? _answer;
  List<String> _lines = [];
  Future<void> _lock = Future.value();
  @override
  int mtu = 247;
  @override
  bool connected = true;
  @override
  void Function(Channel, Uint8List)? onNotify;

  SimClubTransport._(this._s) {
    _s.cast<List<int>>().transform(utf8.decoder).transform(const LineSplitter()).listen(_line, onDone: _drop, onError: (_) => _drop());
  }

  Future<void> get lost => _lost.future;

  /// The simulated club, or null when it isn't running (like a club out of range).
  static Future<SimClubTransport?> connect() async {
    final at = simClub.split(':');
    try {
      return SimClubTransport._(await Socket.connect(at[0], int.parse(at[1]), timeout: const Duration(seconds: 3)));
    } on SocketException {
      return null;
    }
  }

  void _drop() {
    connected = false;
    if (!_lost.isCompleted) _lost.complete();
    final a = _answer;
    _answer = null;
    a?.completeError(DisconnectedException('the simulated club went away'));
  }

  void _line(String l) {
    if (l.startsWith('N ')) {
      final p = l.split(' ');
      final ch = {'1': Channel.status, '2': Channel.control, '3': Channel.data}[p[1]];
      if (ch != null) onNotify?.call(ch, _hex(p[2]));
    } else if (l == 'OK') {
      final a = _answer;
      _answer = null;
      a?.complete(_lines);
    } else {
      _lines.add(l);
    }
  }

  Future<List<String>> _cmd(String line) {
    final run = _lock.then((_) {
      if (!connected) throw DisconnectedException('not connected');
      _lines = [];
      final a = _answer = Completer<List<String>>();
      _s.writeln(line);
      return a.future;
    });
    _lock = run.then((_) {}, onError: (_) {});
    return run;
  }

  @override
  Future<void> writeControl(Uint8List bytes) =>
      _cmd('write ${bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join()}');

  @override
  Future<Uint8List> readStatus() async =>
      _hex((await _cmd('read_status')).firstWhere((l) => l.startsWith('R ')).substring(2));

  Future<void> close() async => _s.destroy();

  static Uint8List _hex(String s) =>
      Uint8List.fromList([for (var i = 0; i + 1 < s.length; i += 2) int.parse(s.substring(i, i + 2), radix: 16)]);
}
