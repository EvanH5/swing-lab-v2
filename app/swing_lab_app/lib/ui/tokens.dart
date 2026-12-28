// Swing Lab's design tokens, the same values as web/static/style.css: two looks the player picks between.
// Light is the modern clubhouse (green, cream, Gloock), dark is the night range (near black, amber, Archivo).
import 'package:material_ui/material_ui.dart';

@immutable
class SL extends ThemeExtension<SL> {
  final bool night;
  final Color brand, brand2, onBrand, onBrandMuted, bg, panel, panel2, sand, line, grid, ink, inkStrong, muted;
  final Color pop, popInk, popOnBrand, good, warn, warnBg, bad, link, sel, selInk;
  final Color phaseBack, phaseDown, backSolid, downSolid, curve;

  const SL({
    required this.night,
    required this.brand,
    required this.brand2,
    required this.onBrand,
    required this.onBrandMuted,
    required this.bg,
    required this.panel,
    required this.panel2,
    required this.sand,
    required this.line,
    required this.grid,
    required this.ink,
    required this.inkStrong,
    required this.muted,
    required this.pop,
    required this.popInk,
    required this.popOnBrand,
    required this.good,
    required this.warn,
    required this.warnBg,
    required this.bad,
    required this.link,
    required this.sel,
    required this.selInk,
    required this.phaseBack,
    required this.phaseDown,
    required this.backSolid,
    required this.downSolid,
    required this.curve,
  });

  static const light = SL(
    night: false,
    brand: Color(0xFF0F3A28),
    brand2: Color(0xFF1B4D37),
    onBrand: Color(0xFFF8F3E4),
    onBrandMuted: Color(0xFFBFD0C2),
    bg: Color(0xFFF8F3E4),
    panel: Color(0xFFFFFDF6),
    panel2: Color(0xFFF0E9D3),
    sand: Color(0xFFEBE2C6),
    line: Color(0xFFD6CDAF),
    grid: Color(0xFFE8E1CB),
    ink: Color(0xFF12291D),
    inkStrong: Color(0xFF0F3A28),
    muted: Color(0xFF4C5E52),
    pop: Color(0xFFC8311F),
    popInk: Color(0xFFFFFFFF),
    popOnBrand: Color(0xFFFF7A62),
    good: Color(0xFF1D6B41),
    warn: Color(0xFFA8420F),
    warnBg: Color(0xFFF7E2CF),
    bad: Color(0xFFA0302A),
    link: Color(0xFF1D6B41),
    sel: Color(0xFF0F3A28),
    selInk: Color(0xFFF8F3E4),
    phaseBack: Color(0xFFD5E5CD),
    phaseDown: Color(0xFFF3DCA0),
    backSolid: Color(0xFF1C5A3C),
    downSolid: Color(0xFFE0A32A),
    curve: Color(0xFF0F3A28),
  );

  static const dark = SL(
    night: true,
    brand: Color(0xFF07140F),
    brand2: Color(0xFF16382A),
    onBrand: Color(0xFFF2F3E6),
    onBrandMuted: Color(0xFFA9BDB0),
    bg: Color(0xFF07140F),
    panel: Color(0xFF0C2018),
    panel2: Color(0xFF143024),
    sand: Color(0xFF0B1E16),
    line: Color(0xFF1F3A2D),
    grid: Color(0xFF183024),
    ink: Color(0xFFF2F3E6),
    inkStrong: Color(0xFFF7F8EC),
    muted: Color(0xFFA9BDB0),
    pop: Color(0xFFF0B93A),
    popInk: Color(0xFF14110A),
    popOnBrand: Color(0xFFF0B93A),
    good: Color(0xFF7FE0A2),
    warn: Color(0xFFFF9D6B),
    warnBg: Color(0xFF3B2114),
    bad: Color(0xFFFF8F80),
    link: Color(0xFF93DCAE),
    sel: Color(0xFFF0B93A),
    selInk: Color(0xFF14110A),
    phaseBack: Color(0x267FE0A2),
    phaseDown: Color(0x33F0B93A),
    backSolid: Color(0xFF3F8F63),
    downSolid: Color(0xFFF0B93A),
    curve: Color(0xFFF2F3E6),
  );

  static SL of(BuildContext c) => Theme.of(c).extension<SL>()!;

  /// The same look for things that sit on the green (light) or the page (dark): text, lines and phases that read there.
  SL get onGreen => night
      ? this
      : const SL(
          night: false,
          brand: Color(0xFF0F3A28),
          brand2: Color(0xFF1B4D37),
          onBrand: Color(0xFFF8F3E4),
          onBrandMuted: Color(0xFFBFD0C2),
          bg: Color(0xFF0F3A28),
          panel: Color(0xFF17452F),
          panel2: Color(0xFF17452F),
          sand: Color(0xFF17452F),
          line: Color(0xFF2D5A44),
          grid: Color(0xFF24523B),
          ink: Color(0xFFF8F3E4),
          inkStrong: Color(0xFFF8F3E4),
          muted: Color(0xFFBFD0C2),
          pop: Color(0xFFFF7A62),
          popInk: Color(0xFF2A0903),
          popOnBrand: Color(0xFFFF7A62),
          good: Color(0xFF8FCF9C),
          warn: Color(0xFFFFB27A),
          warnBg: Color(0xFF17452F),
          bad: Color(0xFFFFA79C),
          link: Color(0xFFF8F3E4),
          sel: Color(0xFFF8F3E4),
          selInk: Color(0xFF0F3A28),
          phaseBack: Color(0x428FCF9C),
          phaseDown: Color(0x52F4C04C),
          backSolid: Color(0xFF8FCF9C),
          downSolid: Color(0xFFF4C04C),
          curve: Color(0xFFF8F3E4),
        );

  String get sans => night ? 'Archivo' : 'Figtree';

  /// Headings and big numbers: Gloock in light (one weight), Archivo set wide and heavy in dark.
  TextStyle display(double size, {Color? color, double height = 1.08}) => TextStyle(
    fontFamily: night ? 'Archivo' : 'Gloock',
    fontFamilyFallback: const ['Georgia', 'serif'],
    fontSize: night ? size * 0.92 : size, // Archivo is the wider letter: the same words fit the same lines
    fontWeight: night ? FontWeight.w800 : FontWeight.w400,
    fontVariations: night ? const [FontVariation('wght', 800), FontVariation('wdth', 112)] : null,
    letterSpacing: night ? -0.015 * size : 0,
    wordSpacing: night ? 0 : 0.07 * size, // Gloock's own space is thin after an f
    color: color ?? inkStrong,
    height: height,
    fontFeatures: const [FontFeature.tabularFigures(), FontFeature.liningFigures()],
  );

  /// Running text.
  TextStyle text(double size, {Color? color, FontWeight weight = FontWeight.w400, double height = 1.4}) => TextStyle(
    fontFamily: sans,
    fontSize: size,
    fontWeight: weight,
    fontVariations: [FontVariation('wght', weight.value.toDouble())],
    color: color ?? ink,
    height: height,
  );

  /// A quiet line of text.
  TextStyle quiet(double size, {FontWeight weight = FontWeight.w400}) => text(size, color: muted, weight: weight);

  @override
  SL copyWith() => this;
  @override
  SL lerp(SL? other, double t) => t < 0.5 || other == null ? this : other;
}

ThemeData swingTheme(Brightness b) {
  final t = b == Brightness.dark ? SL.dark : SL.light;
  final scheme = ColorScheme.fromSeed(seedColor: SL.light.brand, brightness: b).copyWith(
    primary: t.sel,
    onPrimary: t.selInk,
    secondary: t.pop,
    onSecondary: t.popInk,
    surface: t.bg,
    onSurface: t.ink,
    onSurfaceVariant: t.muted,
    outline: t.line,
    outlineVariant: t.line,
  );
  final body = t.text(15.5, height: 1.45);
  OutlineInputBorder edge(Color c, [double w = 1.4]) => OutlineInputBorder(
    borderRadius: BorderRadius.circular(8),
    borderSide: BorderSide(color: c, width: w),
  );
  return ThemeData(
    colorScheme: scheme,
    useMaterial3: true,
    fontFamily: t.sans,
    scaffoldBackgroundColor: t.bg,
    extensions: [t],
    dividerColor: t.line,
    textTheme: TextTheme(
      bodyLarge: body,
      bodyMedium: body,
      bodySmall: t.text(13, color: t.muted),
      titleMedium: t.text(16, weight: FontWeight.w500), // the words in a dropdown
      labelLarge: t.text(15, weight: FontWeight.w600),
    ),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: t.night ? t.panel2 : t.brand,
      contentTextStyle: t.text(14.5, color: t.onBrand),
      actionTextColor: t.popOnBrand,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
    ),
    inputDecorationTheme: InputDecorationTheme(
      isDense: true,
      filled: true,
      fillColor: t.panel,
      contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 13),
      border: edge(t.line),
      enabledBorder: edge(t.line),
      focusedBorder: edge(t.link, 2),
      hintStyle: t.text(15.5, color: t.muted.withValues(alpha: 0.7)),
    ),
  );
}
