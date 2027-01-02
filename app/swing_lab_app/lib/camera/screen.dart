// Keeps the phone's screen on while a test is going: a locked iPhone stops the app, and the club then waits for it.
import 'package:flutter/services.dart';

const _channel = MethodChannel('swinglab/screen');

Future<void> keepScreenOn(bool on) async {
  try {
    await _channel.invokeMethod<void>('keepOn', on);
  } catch (_) {
    // Android and the tests have none: the phone's own setting stands
  }
}
