/// Kredo's colours, type and theme, the same values as the website (frontend/src/styles/index.css).
library;

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:shared_preferences/shared_preferences.dart';

class KColors extends ThemeExtension<KColors> {
  final Color page, surface, surface2, line, lineStrong, fg, muted, subtle, accent, accentSoft, onPrimary, primary, primaryDark;
  final Color dangerFg, dangerSoft, warningFg, warningSoft, successFg, successSoft, goldFg, goldSoft;
  final bool dark;
  const KColors({
    required this.page, required this.surface, required this.surface2, required this.line, required this.lineStrong, required this.fg,
    required this.muted, required this.subtle, required this.accent, required this.accentSoft, required this.onPrimary, required this.primary,
    required this.primaryDark, required this.dangerFg, required this.dangerSoft, required this.warningFg, required this.warningSoft,
    required this.successFg, required this.successSoft, required this.goldFg, required this.goldSoft, required this.dark,
  });

  static const danger = Color(0xFFEF4444), warning = Color(0xFFF59E0B), ink = Color(0xFF0A0F0D);
  static const mint400 = Color(0xFF1FF7C0), mint500 = Color(0xFF00F5B8), gold300 = Color(0xFFD9BE7A), cream = Color(0xFFF0ECE1);

  static const light = KColors(
    // Warm off-white page, white surfaces, warm hairlines and a near-black forest ink (same values as the website).
    page: Color(0xFFF5F4EF), surface: Color(0xFFFFFFFF), surface2: Color(0xFFF2F1EB), line: Color(0xFFE7E5DD), lineStrong: Color(0xFFD3D0C5),
    fg: Color(0xFF0F1A16), muted: Color(0xFF5C6863), subtle: Color(0xFF8C958F), accent: Color(0xFF00614B), accentSoft: Color(0xFFEAFFF9),
    onPrimary: Color(0xFF0A0F0D), primary: Color(0xFF00C594), primaryDark: Color(0xFF009170), dangerFg: Color(0xFFB91C1C), dangerSoft: Color(0xFFFEF2F2),
    warningFg: Color(0xFF92400E), warningSoft: Color(0xFFFFFBEB), successFg: Color(0xFF00614B), successSoft: Color(0xFFEAFFF9),
    goldFg: Color(0xFF9C8650), goldSoft: Color(0xFFF6E7B4), dark: false,
  );
  static const night = KColors(
    page: Color(0xFF060D0A), surface: Color(0xFF101B16), surface2: Color(0xFF18261F), line: Color(0xFF24362D), lineStrong: Color(0xFF3A5246),
    fg: Color(0xFFEEF3EE), muted: Color(0xFF9DB0A5), subtle: Color(0xFF7F9489), accent: Color(0xFF00D9A3), accentSoft: Color(0xFF10291F),
    onPrimary: Color(0xFF04120C), primary: Color(0xFF00D9A3), primaryDark: Color(0xFF00B889), dangerFg: Color(0xFFFCA5A5), dangerSoft: Color(0xFF2A1414),
    warningFg: Color(0xFFFCD34D), warningSoft: Color(0xFF2A2110), successFg: Color(0xFF00D9A3), successSoft: Color(0xFF10291F),
    goldFg: Color(0xFFE9D9A6), goldSoft: Color(0xFF2A2416), dark: true,
  );

  @override
  KColors copyWith() => this;
  @override
  KColors lerp(KColors? other, double t) => other == null || t < 0.5 ? this : other;
}

extension KTheme on BuildContext {
  KColors get c => Theme.of(this).extension<KColors>()!;
  bool get calm => MediaQuery.disableAnimationsOf(this); // "remove animations" is on
}

/// Text in Kredo's typeface. The fonts are variable, so the weight is set on the font's own axis too.
TextStyle kText({double size = 14, int w = 400, Color? color, double? height, double? spacing, bool mono = false, TextDecoration? deco}) => TextStyle(
      fontFamily: mono ? 'JetBrainsMono' : 'SchibstedGrotesk',
      fontFamilyFallback: const ['Roboto', 'Noto Color Emoji'],
      fontSize: size,
      fontWeight: FontWeight.values[(w ~/ 100) - 1],
      fontVariations: [FontVariation('wght', w.toDouble())],
      color: color,
      height: height,
      letterSpacing: spacing,
      decoration: deco,
      decorationColor: color,
    );

ThemeData kTheme(KColors c) {
  final base = ThemeData(
    useMaterial3: true,
    brightness: c.dark ? Brightness.dark : Brightness.light,
    fontFamily: 'SchibstedGrotesk',
    colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF00C594), brightness: c.dark ? Brightness.dark : Brightness.light)
        .copyWith(primary: c.primary, onPrimary: c.onPrimary, surface: c.surface, onSurface: c.fg, error: KColors.danger),
  );
  return base.copyWith(
    scaffoldBackgroundColor: c.page,
    extensions: [c],
    splashFactory: InkSparkle.splashFactory,
    dividerColor: c.line,
    textSelectionTheme: TextSelectionThemeData(cursorColor: c.primary, selectionColor: c.primary.withValues(alpha: 0.3), selectionHandleColor: c.primary),
    checkboxTheme: CheckboxThemeData(
      fillColor: WidgetStateProperty.resolveWith((s) => s.contains(WidgetState.selected) ? c.primary : Colors.transparent),
      checkColor: WidgetStatePropertyAll(c.onPrimary),
      side: BorderSide(color: c.lineStrong, width: 1.5),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(5)),
    ),
    appBarTheme: AppBarTheme(systemOverlayStyle: barsFor(c)),
  );
}

SystemUiOverlayStyle barsFor(KColors c) => (c.dark ? SystemUiOverlayStyle.light : SystemUiOverlayStyle.dark)
    .copyWith(statusBarColor: Colors.transparent, systemNavigationBarColor: Colors.transparent, systemNavigationBarContrastEnforced: false);

class ThemeChoice extends ValueNotifier<ThemeMode> {
  ThemeChoice() : super(ThemeMode.dark);
  static const _key = 'le_theme';

  Future<void> load() async {
    final v = (await SharedPreferences.getInstance()).getString(_key);
    value = ThemeMode.values.asNameMap()[v] ?? ThemeMode.dark;
  }

  void choose(ThemeMode m) {
    value = m;
    SharedPreferences.getInstance().then((p) => p.setString(_key, m.name));
  }
}

final themeChoice = ThemeChoice();
