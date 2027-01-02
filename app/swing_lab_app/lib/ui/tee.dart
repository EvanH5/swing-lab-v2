// Was the ball on a tee, and how high? Set once for the next balls (every swing that comes in gets it) and changed on a single
// swing afterwards, if wanted on the day's other hits too. Inches from the mat to the bottom of the ball: 0 is on the mat,
// null not said.
import 'package:material_ui/material_ui.dart';

import '../data/swing_store.dart';
import 'shell.dart';
import 'tokens.dart';
import 'widgets.dart';

String _inches(double v) => v.toStringAsFixed(2).replaceFirst(RegExp(r'\.?0+$'), '');
String teeWords(double? v) => v == null
    ? 'not set'
    : v > 0
    ? 'on a tee, ${_inches(v)} in high'
    : 'on the mat';

/// What the next balls lie on, with a button to change it.
class TeeNext extends StatelessWidget {
  final AppModel model;
  const TeeNext(this.model, {super.key});
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 14),
    child: _Line(
      'Next balls: ${teeWords(model.link.clubs.teeIn)}',
      () => _sheet(context, model, 'The next balls', model.link.clubs.teeIn, const [], (v, _) => model.link.setTee(v)),
    ),
  );
}

/// What this hit's ball lay on. [day]: the day's swings, for the others that have nothing set.
class TeeOf extends StatelessWidget {
  final AppModel model;
  final SwingEntry swing;
  final List<SwingEntry> day;
  final VoidCallback onChanged;
  const TeeOf({super.key, required this.model, required this.swing, required this.day, required this.onChanged});
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 14),
    child: _Line(
      'The ball: ${teeWords(swing.teeIn)}',
      () => _sheet(
        context,
        model,
        'The ball of this swing',
        swing.teeIn,
        [
          for (final e in day)
            if (e.file != swing.file && e.ball == true && e.teeIn == null) e,
        ],
        (v, others) async {
          await model.link.store.setTee([swing, ...others], v);
          onChanged();
          model.sendIfWanted();
        },
      ),
    ),
  );
}

class _Line extends StatelessWidget {
  final String text;
  final VoidCallback onChange;
  const _Line(this.text, this.onChange);
  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 12,
    runSpacing: 6,
    crossAxisAlignment: WrapCrossAlignment.center,
    children: [
      Text(text, style: SL.of(context).text(15.5)),
      SLButton('Tee height', onPressed: onChange),
    ],
  );
}

Future<void> _sheet(
  BuildContext context,
  AppModel model,
  String title,
  double? now,
  List<SwingEntry> others,
  Future<void> Function(double? v, List<SwingEntry> others) save,
) => showModalBottomSheet<void>(
  context: context,
  isScrollControlled: true, // above the keyboard
  useSafeArea: true,
  showDragHandle: true,
  backgroundColor: SL.of(context).bg,
  builder: (_) => _TeeSheet(title: title, now: now, others: others, save: save),
);

class _TeeSheet extends StatefulWidget {
  final String title;
  final double? now;
  final List<SwingEntry> others;
  final Future<void> Function(double? v, List<SwingEntry> others) save;
  const _TeeSheet({required this.title, required this.now, required this.others, required this.save});
  @override
  State<_TeeSheet> createState() => _TeeSheetState();
}

class _TeeSheetState extends State<_TeeSheet> {
  late String kind = switch (widget.now) {
    null => '',
    0 => 'mat',
    _ => 'tee',
  };
  late final high = TextEditingController(text: (widget.now ?? 0) > 0 ? _inches(widget.now!) : '');
  bool all = false, saving = false;
  String problem = '';

  @override
  void dispose() {
    high.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (saving) return;
    final typed = double.tryParse(high.text.trim().replaceFirst(',', '.'));
    if (kind == 'tee' && (typed == null || !(typed >= 0.05 && typed <= teeMost))) {
      return setState(() => problem = 'Type a height up to ${_inches(teeMost)} in.');
    }
    setState(() => saving = true);
    try {
      await widget.save(switch (kind) {
        'tee' => typed,
        'mat' => 0,
        _ => null,
      }, all ? widget.others : const []);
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
    final t = SL.of(context), n = widget.others.length;
    return SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(edge, 0, edge, 24 + MediaQuery.viewInsetsOf(context).bottom),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(widget.title, style: t.display(26)),
          const SizedBox(height: 10),
          Seg(
            items: const [('tee', 'On a tee'), ('mat', 'On the mat'), ('', 'Not set')],
            value: kind,
            onChanged: (v) => setState(() => kind = v),
          ),
          if (kind == 'tee') ...[
            const SizedBox(height: 10),
            TextField(
              key: const Key('tee-height'),
              controller: high,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: const InputDecoration(hintText: 'Height, for example 1.5', suffixText: 'in'),
            ),
            const SizedBox(height: 6),
            Text('From the mat to the bottom of the ball.', style: t.quiet(14)),
          ],
          if (n > 0) ...[
            const SizedBox(height: 6),
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              value: all,
              onChanged: (v) => setState(() => all = v ?? false),
              title: Text("Also the day's $n other hit${n == 1 ? '' : 's'} with nothing set", style: t.text(15.5)),
            ),
          ],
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
              child: Text(problem, style: t.quiet(14).copyWith(color: t.bad)),
            ),
        ],
      ),
    );
  }
}
