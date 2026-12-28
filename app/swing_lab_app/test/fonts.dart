// The app's own fonts (assets/fonts) for tests that look at widths or take pictures: the test font's square letters fit
// nothing.
import 'dart:io';

import 'package:flutter/services.dart';

Future<void> loadFonts() async {
  final root = Platform.environment['FLUTTER_ROOT'] ?? '${Platform.environment['HOME']}/development/flutter';
  for (final (family, path) in [
    ('Figtree', 'assets/fonts/figtree.ttf'),
    ('Archivo', 'assets/fonts/archivo.ttf'),
    ('Gloock', 'assets/fonts/gloock.ttf'),
    ('MaterialIcons', '$root/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf'),
  ]) {
    final f = File(path);
    if (!f.existsSync()) continue;
    await (FontLoader(family)..addFont(Future.value(ByteData.sublistView(f.readAsBytesSync())))).load();
  }
}
