// Changing a stored swing: which club it was hit with, and a note. Its numbers are the club's own and stay.
import 'package:material_ui/material_ui.dart';

import '../../data/clubs.dart';
import '../../data/swing_store.dart';
import '../shell.dart';
import '../tokens.dart';
import '../widgets.dart';

Future<void> editSwing(BuildContext context, AppModel model, SwingEntry e) => showModalBottomSheet<void>(
  context: context,
  isScrollControlled: true, // above the keyboard
  useSafeArea: true,
  showDragHandle: true,
  backgroundColor: SL.of(context).bg,
  builder: (_) => _EditSwing(model: model, e: e),
);

class _EditSwing extends StatefulWidget {
  final AppModel model;
  final SwingEntry e;
  const _EditSwing({required this.model, required this.e});
  @override
  State<_EditSwing> createState() => _EditSwingState();
}

class _EditSwingState extends State<_EditSwing> {
  late final note = TextEditingController(text: widget.e.note);
  late String club = widget.e.club;
  String problem = '';

  @override
  void dispose() {
    note.dispose();
    super.dispose();
  }

  bool saving = false; // a second tap would close the swing's page too

  Future<void> _save() async {
    if (saving) return;
    setState(() => saving = true);
    try {
      await widget.model.link.store.edit(widget.e, club: club, note: note.text);
      if (mounted) Navigator.of(context).pop();
    } catch (err) {
      if (!mounted) return;
      setState(() {
        problem = 'Not saved: $err';
        saving = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    final small = t.quiet(14);
    final names = {...typicalClubs.map((c) => c.name), if (club.isNotEmpty) club};
    return SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(edge, 0, edge, 24 + MediaQuery.viewInsetsOf(context).bottom),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text('Club and note', style: t.display(26)),
          const SizedBox(height: 14),
          DropdownButtonFormField<String>(
            initialValue: club.isEmpty ? null : club,
            hint: const Text('Club not set'),
            isExpanded: true,
            dropdownColor: t.panel,
            style: t.text(15.5, weight: FontWeight.w600),
            items: [for (final n in names) DropdownMenuItem(value: n, child: Text(n))],
            onChanged: (v) => setState(() => club = v ?? club),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: note,
            maxLines: null,
            minLines: 2,
            maxLength: 300,
            textCapitalization: TextCapitalization.sentences,
            decoration: const InputDecoration(hintText: 'Note, for example: into the wind'),
          ),
          Text(
            widget.model.sync.busy
                ? 'Swings are being sent to the Mac now: a new club may not reach it. The note stays on this phone.'
                : widget.e.mac == null
                ? 'The note stays on this phone.'
                : 'This swing is already on the Mac, which keeps the club it was sent with. The note stays on this phone.',
            style: small,
          ),
          const SizedBox(height: 14),
          Wrap(
            spacing: 10,
            runSpacing: 8,
            children: [
              SLButton('Save', primary: true, onPressed: saving ? null : _save),
              SLButton('Cancel', onPressed: saving ? null : () => Navigator.of(context).pop()),
            ],
          ),
          if (problem.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(problem, style: small.copyWith(color: t.bad)),
            ),
        ],
      ),
    );
  }
}
