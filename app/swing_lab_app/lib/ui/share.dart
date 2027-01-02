// The share sheet (AirDrop, Files, a message) for swings: the records as the club sent them, plus the list
// Swing Lab's Lab › Import reads.
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

import '../data/lab_sync.dart';
import '../data/mac_sync.dart';
import '../data/swing_store.dart';
import 'shell.dart';

/// What the Mac calls this phone (iOS often reports "localhost" as the host name).
String phoneName() {
  final h = Platform.localHostname.split('.').first;
  return h.isEmpty || h == 'localhost' ? 'Phone app' : '$h app';
}

/// Shares [swings] (default: the ones the Mac doesn't have).
Future<void> shareSwings(BuildContext context, AppModel m, {List<SwingEntry>? swings}) async {
  final box = context.findRenderObject() as RenderBox?;
  final from = box == null ? null : box.localToGlobal(Offset.zero) & box.size;
  final says = ScaffoldMessenger.of(context);
  try {
    final files = await shareBundle(m.link.store, m.pairing?.name ?? phoneName(), swings: swings);
    if (files.isEmpty) return;
    await SharePlus.instance.share(
      ShareParams(files: [for (final f in files) XFile(f)], subject: 'Swing Lab swings', sharePositionOrigin: from),
    );
  } catch (e) {
    says.showSnackBar(SnackBar(content: Text('Not shared: $e')));
  }
}

/// The whole test day by AirDrop, for when the Mac can't be reached: its swings, their videos and the test sheet. The Mac
/// reads them from its inbox (Lab › Import video, then Lab › Phone tests).
Future<void> shareTests(BuildContext context, AppModel m) async {
  final box = context.findRenderObject() as RenderBox?;
  final from = box == null ? null : box.localToGlobal(Offset.zero) & box.size;
  final says = ScaffoldMessenger.of(context);
  try {
    final phone = m.pairing?.name ?? phoneName(), mine = m.lab.run!.swings.map((s) => s.sha).toSet();
    final swings = m.link.store.swings.where((e) => mine.contains(e.sha256) && e.deletedAt == null).toList();
    final files = await shareBundle(
      m.link.store,
      phone,
      swings: swings,
      sheet: await labSheet(m.lab, m.strikes, m.clips, phone),
    );
    files.addAll([
      for (final e in swings)
        for (final c in m.clips.of(e)) m.clips.path(c),
    ]);
    await SharePlus.instance.share(
      ShareParams(files: [for (final f in files) XFile(f)], subject: 'Swing Lab tests', sharePositionOrigin: from),
    );
  } catch (e) {
    says.showSnackBar(SnackBar(content: Text('Not shared: $e')));
  }
}
