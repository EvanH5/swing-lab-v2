// board_sim (firmware/swing_lab_v2/test/build/board_sim: the board's real Bluetooth protocol and
// swing store in C++, no radio) behind BoardTransport, for the protocol tests. Same idea as
// SimTransport in firmware/swing_lab_v2/test/run_tests.py and web/test/blesim.py.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:swing_lab_app/protocol/board.dart';

final repo = Directory.current.parent.parent;                     // app/swing_lab_app -> repo
final simBuild = Directory('${repo.path}/firmware/swing_lab_v2/test/build');
File simRecord(String name) => File('${simBuild.path}/ble_$name.bin.rec');
bool get simAvailable => File('${simBuild.path}/board_sim').existsSync() && simRecord('v2_ball_closed').existsSync();

class SimTransport implements BoardTransport {
  late Process _p;
  late StreamIterator<String> _out;
  @override
  int mtu = 247;
  @override
  bool connected = false;
  @override
  void Function(Channel, Uint8List)? onNotify;
  final List<String> writes = [];

  static Future<SimTransport> start() async {
    final t = SimTransport();
    t._p = await Process.start('${simBuild.path}/board_sim', []);
    t._out = StreamIterator(t._p.stdout.transform(utf8.decoder).transform(const LineSplitter()));
    return t;
  }

  Future<void> _lock = Future.value();

  /// One command at a time (the test and ClubLink's loop share this board).
  Future<List<String>> cmd(String line) {
    final run = _lock.then((_) => _cmd(line));
    _lock = run.then((_) {}, onError: (_) {});
    return run;
  }

  Future<List<String>> _cmd(String line) async {
    _p.stdin.writeln(line);
    await _p.stdin.flush();
    final out = <String>[];
    while (await _out.moveNext()) {
      final l = _out.current;
      if (l == 'OK') return out;
      out.add(l);
      if (l.startsWith('N ')) {
        final p = l.split(' ');
        final ch = {'1': Channel.status, '2': Channel.control, '3': Channel.data}[p[1]]!;
        onNotify?.call(ch, _hex(p[2]));
      } else if (l == 'DISCONNECTED') {
        connected = false;
      }
    }
    return out;
  }

  Future<void> connect([int m = 247]) async {
    mtu = m;
    await cmd('mtu $m');
    connected = true;
    await cmd('connect');
  }

  @override
  Future<void> writeControl(Uint8List bytes) async {
    if (!connected) throw DisconnectedException('not connected');
    final hx = bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
    writes.add(hx);
    var out = await cmd('write $hx');
    while (out.any((l) => l.startsWith('N ')) && connected) {
      out = await cmd('pump');                                    // the board's loop keeps pumping
    }
  }

  @override
  Future<Uint8List> readStatus() async {
    final r = (await cmd('read_status')).firstWhere((l) => l.startsWith('R '));
    return _hex(r.substring(2));
  }

  Future<void> close() async {
    await _p.stdin.close();
    await _p.exitCode;
  }

  static Uint8List _hex(String s) =>
      Uint8List.fromList([for (var i = 0; i < s.length; i += 2) int.parse(s.substring(i, i + 2), radix: 16)]);
}
