// Swing Lab's building blocks for the phone, after web/static/style.css and stage.css: full-width bands instead of cards,
// big numbers in the look's own letters, plain "estimate" words, buttons, the text switch, the swing curve.
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../logic/goals.dart';
import 'icons.dart';
import 'tokens.dart';

/// Space from the screen's edge to the words.
const edge = 20.0;

/// Large text on the phone: rows stack instead of squeezing.
bool largeText(BuildContext context) => MediaQuery.textScalerOf(context).scale(10) > 12.5;

String count(int n, String word) => '$n $word${n == 1 ? '' : 's'}';

/// A full-width strip of the page. [green]: on the clubhouse green in light, on the page itself in dark, with colors to match.
class Band extends StatelessWidget {
  final Widget child;
  final bool green, sand;
  final EdgeInsets padding;
  const Band({
    super.key,
    required this.child,
    this.green = false,
    this.sand = false,
    this.padding = const EdgeInsets.fromLTRB(edge, 30, edge, 30),
  });
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), look = green ? t.onGreen : t;
    final box = Container(
      width: double.infinity,
      color: green
          ? t.brand
          : sand
          ? t.sand
          : t.bg,
      padding: padding,
      child: child,
    );
    return green ? OnGreen(look: look, child: box) : box;
  }
}

/// A page of bands. Pulled down past its top, the green goes on; the last band clears the phone's home bar.
class PageList extends StatefulWidget {
  final List<Widget> children;
  final ScrollViewKeyboardDismissBehavior keyboard;
  const PageList({super.key, required this.children, this.keyboard = ScrollViewKeyboardDismissBehavior.manual});
  @override
  State<PageList> createState() => _PageListState();
}

class _PageListState extends State<PageList> {
  final _pulled = ValueNotifier(0.0);
  @override
  void dispose() {
    _pulled.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => NotificationListener<ScrollNotification>(
    onNotification: (n) {
      if (n.depth == 0 && n.metrics.axis == Axis.vertical) _pulled.value = n.metrics.pixels < 0 ? -n.metrics.pixels : 0;
      return false;
    },
    child: Stack(
      children: [
        Positioned(
          top: 0,
          left: 0,
          right: 0,
          child: ValueListenableBuilder(
            valueListenable: _pulled,
            builder: (context, h, _) => Container(height: h, color: SL.of(context).brand),
          ),
        ),
        Positioned.fill(
          child: ListView(
            keyboardDismissBehavior: widget.keyboard,
            padding: EdgeInsets.only(bottom: MediaQuery.paddingOf(context).bottom + 16),
            children: widget.children,
          ),
        ),
      ],
    ),
  );
}

/// Everything inside reads on the clubhouse green.
class OnGreen extends StatelessWidget {
  final SL look;
  final Widget child;
  const OnGreen({super.key, required this.look, required this.child});
  @override
  Widget build(BuildContext context) => Theme(
    data: Theme.of(context).copyWith(extensions: [look]),
    child: DefaultTextStyle.merge(
      style: TextStyle(color: look.ink),
      child: child,
    ),
  );
}

/// The top of a page: its name on the green, with whatever belongs beside it.
class PageHead extends StatelessWidget {
  final String title;
  final String? lede;
  final Widget? child;
  const PageHead(this.title, {super.key, this.lede, this.child});
  @override
  Widget build(BuildContext context) => Band(
    green: true,
    padding: const EdgeInsets.fromLTRB(edge, 18, edge, 26),
    child: Builder(
      builder: (context) {
        final t = SL.of(context);
        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Semantics(header: true, child: Text(title, style: t.display(40))),
            if (lede != null)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(lede!, style: t.quiet(15.5)),
              ),
            if (child != null) Padding(padding: const EdgeInsets.only(top: 18), child: child),
          ],
        );
      },
    ),
  );
}

/// A section's heading inside a band.
class BandTitle extends StatelessWidget {
  final String text;
  final Widget? trailing;
  const BandTitle(this.text, {super.key, this.trailing});
  @override
  Widget build(BuildContext context) {
    final title = Semantics(header: true, child: Text(text, style: SL.of(context).display(27)));
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: trailing == null
          ? title
          : Row(
              children: [
                Expanded(child: title),
                const SizedBox(width: 16),
                trailing!,
              ],
            ),
    );
  }
}

/// A big number with its unit, shrunk to fit rather than cut.
class BigNumber extends StatelessWidget {
  final String value, unit;
  final double size;
  final Color? color;
  const BigNumber(this.value, {super.key, this.unit = '', this.size = 44, this.color});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return FittedBox(
      fit: BoxFit.scaleDown,
      alignment: Alignment.centerLeft,
      child: Text.rich(
        TextSpan(
          children: [
            TextSpan(
              text: value,
              style: t.display(size, color: color, height: 1),
            ),
            if (unit.isNotEmpty)
              TextSpan(
                text: unit.startsWith('°') ? unit : ' $unit',
                style: t.text(size > 60 ? 19 : 15.5, color: t.muted, weight: FontWeight.w600),
              ),
          ],
        ),
      ),
    );
  }
}

/// Numbers in a row, each over its name: (value, unit, name).
class Facts extends StatelessWidget {
  final List<(String, String, String)> items;
  final double size;
  const Facts(this.items, {super.key, this.size = 38});
  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 28,
    runSpacing: 14,
    children: [
      for (final (v, unit, name) in items)
        MergeSemantics(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              BigNumber(v, unit: unit, size: size),
              const SizedBox(height: 3),
              Text(name, style: SL.of(context).quiet(14)),
            ],
          ),
        ),
    ],
  );
}

/// One number against its goal: status, name and goal, then the value.
class GoalRow extends StatelessWidget {
  final String? status;
  final String name, under, value, unit;
  final bool first;
  const GoalRow({
    super.key,
    required this.status,
    required this.name,
    required this.under,
    required this.value,
    this.unit = '',
    this.first = false,
  });

  /// A swing's metric (goals.dart).
  GoalRow.of(Metric m, {super.key, this.first = false})
    : status = m.has ? m.status : null,
      name = m.name,
      under = [if (m.has) m.est, ...m.context].join(', '),
      value = m.text,
      unit = !m.has
          ? ''
          : m.unit == ': 1'
          ? 'to 1'
          : '${m.unit}${m.suffix}';

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context), stack = largeText(context);
    final words = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(name, style: t.text(16, weight: FontWeight.w600)),
        if (under.isNotEmpty) Text(under, style: t.quiet(13.5)),
      ],
    );
    final number = BigNumber(value, unit: unit, size: 30);
    return MergeSemantics(
      child: Container(
        padding: const EdgeInsets.symmetric(vertical: 13),
        decoration: BoxDecoration(
          border: first ? null : Border(top: BorderSide(color: t.line)),
        ),
        child: Row(
          children: [
            SizedBox(width: 22, child: StatusIcon(status)),
            const SizedBox(width: 12),
            Expanded(
              child: stack
                  ? Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [words, const SizedBox(height: 4), number],
                    )
                  : words,
            ),
            if (!stack) ...[const SizedBox(width: 10), number],
          ],
        ),
      ),
    );
  }
}

/// Something to tap, announced as a button of its own (VoiceOver / TalkBack).
class Tappable extends StatelessWidget {
  final VoidCallback? onTap;
  final BorderRadius? borderRadius;
  final bool? selected;
  final String? label;
  final Widget child;
  const Tappable({super.key, this.onTap, this.borderRadius, this.selected, this.label, required this.child});
  @override
  Widget build(BuildContext context) => Semantics(
    container: true,
    button: true,
    enabled: onTap != null,
    selected: selected,
    label: label,
    child: InkWell(onTap: onTap, borderRadius: borderRadius, child: child),
  );
}

/// The page's one main action is filled in the look's loud color; the others are outlined.
class SLButton extends StatelessWidget {
  final String label;
  final VoidCallback? onPressed;
  final bool primary, danger, dot, big;
  const SLButton(
    this.label, {
    super.key,
    this.onPressed,
    this.primary = false,
    this.danger = false,
    this.dot = false,
    this.big = false,
  });
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    final fg = primary
        ? t.popInk
        : danger
        ? t.bad
        : t.ink;
    final shape = StadiumBorder(
      side: primary ? BorderSide.none : BorderSide(color: fg.withValues(alpha: 0.4), width: 1.5),
    );
    return Opacity(
      opacity: onPressed == null ? 0.45 : 1,
      child: Material(
        color: primary ? t.pop : Colors.transparent,
        shape: shape,
        clipBehavior: Clip.antiAlias,
        child: Tappable(
          onTap: onPressed,
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: big ? 54 : 46),
            child: Padding(
              padding: EdgeInsets.symmetric(horizontal: big ? 24 : 18, vertical: 10),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (dot)
                    Container(
                      width: 9,
                      height: 9,
                      margin: const EdgeInsets.only(right: 9),
                      decoration: BoxDecoration(color: fg, shape: BoxShape.circle),
                    ),
                  Flexible(
                    child: Text(
                      label,
                      textAlign: TextAlign.center,
                      style: t.text(big ? 16.5 : 15, color: fg, weight: FontWeight.w700, height: 1.2),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class SLLink extends StatelessWidget {
  final String label;
  final VoidCallback onTap;
  const SLLink(this.label, {super.key, required this.onTap});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Tappable(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 11),
        child: Text(
          label,
          style: t
              .text(15, color: t.link, weight: FontWeight.w600)
              .copyWith(decoration: TextDecoration.underline, decorationColor: t.link.withValues(alpha: 0.5)),
        ),
      ),
    );
  }
}

/// A round arrow button (previous / next).
class ArrowButton extends StatelessWidget {
  final bool forward;
  final String label;
  final VoidCallback? onTap;
  const ArrowButton({super.key, required this.forward, required this.label, this.onTap});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Opacity(
      opacity: onTap == null ? 0.35 : 1,
      child: Material(
        color: Colors.transparent,
        shape: CircleBorder(side: BorderSide(color: t.ink.withValues(alpha: 0.4), width: 1.5)),
        clipBehavior: Clip.antiAlias,
        child: Tappable(
          label: label,
          onTap: onTap,
          child: SizedBox.square(
            dimension: 44,
            child: Center(
              child: RotatedBox(
                quarterTurns: forward ? 0 : 2,
                child: SLIconView(SLIcon.chevron, color: t.ink, size: 22),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// A choice as words side by side, the chosen one underlined.
class Seg extends StatelessWidget {
  final List<(String, String)> items;
  final String value;
  final ValueChanged<String> onChanged;
  const Seg({super.key, required this.items, required this.value, required this.onChanged});
  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return Wrap(
      spacing: 22,
      children: [
        for (final (k, label) in items)
          Tappable(
            selected: k == value,
            onTap: () => onChanged(k),
            child: Container(
              constraints: const BoxConstraints(minHeight: 44, minWidth: 44),
              padding: const EdgeInsets.only(top: 9, bottom: 5),
              child: Align(
                alignment: Alignment.topLeft,
                widthFactor: 1,
                heightFactor: 1,
                child: Container(
                  padding: const EdgeInsets.only(bottom: 4),
                  decoration: BoxDecoration(
                    border: Border(bottom: BorderSide(color: k == value ? t.pop : Colors.transparent, width: 2.5)),
                  ),
                  child: Text(
                    label,
                    style: t.text(15.5, color: k == value ? t.ink : t.muted, weight: FontWeight.w600),
                  ),
                ),
              ),
            ),
          ),
      ],
    );
  }
}

/// Which club's swings to show ('' = every club).
class ClubFilter extends StatelessWidget {
  final List<String> clubs;
  final String value;
  final ValueChanged<String> onChanged;
  const ClubFilter({super.key, required this.clubs, required this.value, required this.onChanged});
  @override
  Widget build(BuildContext context) => Semantics(
    container: true, // its own button for VoiceOver, not one with the page's heading
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 260),
      child: DropdownButtonFormField<String>(
        key: ValueKey(value),
        initialValue: value,
        isExpanded: true,
        dropdownColor: SL.of(context).panel,
        style: SL.of(context).text(15.5, weight: FontWeight.w600),
        decoration: InputDecoration(fillColor: SL.of(context).panel),
        items: [
          const DropdownMenuItem(value: '', child: Text('All clubs')),
          for (final c in clubs) DropdownMenuItem(value: c, child: Text(c)),
        ],
        onChanged: (v) => onChanged(v ?? ''),
      ),
    ),
  );
}

/// How fast the club turned through the swing, with the backswing and the downswing shaded and a line at impact.
class SwingCurve extends StatelessWidget {
  final List<(double, double)> pts;
  final double? takeaway, top, impact;
  final double height;

  /// A moment to point at (the video's), in the curve's own ms.
  final double? at;
  const SwingCurve({super.key, required this.pts, this.takeaway, this.top, this.impact, this.height = 90, this.at});
  @override
  Widget build(BuildContext context) => Semantics(
    label: 'How fast the club turned, from the takeaway to after impact',
    child: SizedBox(
      height: height,
      width: double.infinity,
      child: CustomPaint(painter: _CurvePainter(pts, takeaway, top, impact, at, SL.of(context))),
    ),
  );
}

class _CurvePainter extends CustomPainter {
  final List<(double, double)> pts;
  final double? tk, top, imp, at;
  final SL t;
  // the curve can stop just before impact (a hit shakes the gyro): the line stays in the picture
  _CurvePainter(this.pts, this.tk, this.top, double? imp, this.at, this.t)
    : imp = imp == null || pts.isEmpty ? imp : math.min(imp, pts.last.$1);
  @override
  void paint(Canvas c, Size s) {
    if (pts.length < 2) return;
    final t0 = pts.first.$1, t1 = pts.last.$1;
    final ymax = pts.map((p) => p.$2).reduce((a, b) => a > b ? a : b).clamp(1, double.infinity);
    double x(double v) => (v - t0) / (t1 - t0) * s.width;
    if (tk != null && top != null) {
      c.drawRect(Rect.fromLTRB(x(tk!), 0, x(top!), s.height), Paint()..color = t.phaseBack);
    }
    if (top != null && imp != null) {
      c.drawRect(Rect.fromLTRB(x(top!), 0, x(imp!), s.height), Paint()..color = t.phaseDown);
    }
    final path = Path();
    for (var i = 0; i < pts.length; i++) {
      final px = x(pts[i].$1), py = s.height - 2 - pts[i].$2 / ymax * (s.height - 6);
      i == 0 ? path.moveTo(px, py) : path.lineTo(px, py);
    }
    c.drawPath(
      path,
      Paint()
        ..color = t.curve
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.8
        ..strokeJoin = StrokeJoin.round,
    );
    if (imp != null) {
      c.drawRect(Rect.fromLTWH(x(imp!) - 1, 0, 2, s.height), Paint()..color = t.pop);
    }
    if (at != null && at! >= t0 && at! <= t1) {
      final i = pts.indexWhere((p) => p.$1 >= at!), b = pts[i], a = pts[i == 0 ? 0 : i - 1];
      final f = b.$1 == a.$1 ? 0.0 : (at! - a.$1) / (b.$1 - a.$1), y = a.$2 + (b.$2 - a.$2) * f;
      c.drawRect(Rect.fromLTWH(x(at!) - 0.75, 0, 1.5, s.height), Paint()..color = t.ink);
      c.drawCircle(Offset(x(at!), s.height - 2 - y / ymax * (s.height - 6)), 5, Paint()..color = t.ink);
    }
  }

  @override
  bool shouldRepaint(covariant _CurvePainter o) => o.pts != pts || o.t != t || o.at != at;
}
