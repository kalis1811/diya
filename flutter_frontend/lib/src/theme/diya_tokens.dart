import 'package:flutter/material.dart';

/// Design tokens for Diya. Every color a widget needs comes from here via
/// `DiyaTokens.of(context)` — never an inline color literal.
@immutable
class DiyaColors {
  const DiyaColors._({
    required this.canvas,
    required this.surface,
    required this.surfaceHigh,
    required this.surfaceHighest,
    required this.border,
    required this.text,
    required this.muted,
    required this.faint,
    required this.accent,
    required this.accentBright,
    required this.onAccent,
    required this.onGold,
    required this.accentSoft,
    required this.teal,
    required this.tealSoft,
    required this.bubbleUser,
    required this.codeBg,
    required this.success,
    required this.warning,
    required this.danger,
    required this.dangerBg,
    required this.navBg,
    required this.navText,
    required this.navTextMuted,
    required this.navTeal,
    required this.mesh,
    required this.shadow,
  });

  final Color canvas;
  final Color surface;
  final Color surfaceHigh;

  /// One tonal step above [surfaceHigh]: hover states and active pills.
  final Color surfaceHighest;

  final Color border;
  final Color text;
  final Color muted;
  final Color faint;

  /// Muted plum — the primary intentional action color.
  final Color accent;

  /// Warm gold — reserved for highlights, saved states and spark moments.
  final Color accentBright;

  final Color onAccent;
  final Color onGold;
  final Color accentSoft;
  final Color teal;
  final Color tealSoft;
  final Color bubbleUser;
  final Color codeBg;
  final Color success;
  final Color warning;
  final Color danger;
  final Color dangerBg;
  final Color navBg;

  /// Text on the always-dark navigation panel and connect hero.
  final Color navText;
  final Color navTextMuted;

  /// Accent that stays legible on the always-dark navigation panel.
  final Color navTeal;

  /// Hairline color for the decorative constellation backdrop.
  final Color mesh;

  /// Tinted ambient occlusion under floating surfaces.
  final Color shadow;

  /// Whisper-thin structural stroke used on elevated surfaces.
  Color get hairline => text.withValues(alpha: .08);

  /// Slightly stronger hairline for hover and selected outlines.
  Color get hairlineStrong => text.withValues(alpha: .14);

  /// Sanctuary night: deep charcoal, muted plum, calm sage and warm gold.
  static const DiyaColors dark = DiyaColors._(
    canvas: Color(0xFF111319),
    surface: Color(0xFF191B21),
    surfaceHigh: Color(0xFF242731),
    surfaceHighest: Color(0xFF2E323E),
    border: Color(0xFF30333D),
    text: Color(0xFFF4F4F6),
    muted: Color(0xFFC7C9D3),
    faint: Color(0xFF8C90A0),
    accent: Color(0xFFDEBBE4),
    accentBright: Color(0xFFE5C378),
    onAccent: Color(0xFF402747),
    onGold: Color(0xFF3F2E00),
    accentSoft: Color(0xFF342B37),
    teal: Color(0xFFAECEBC),
    tealSoft: Color(0xFF22302A),
    bubbleUser: Color(0xFF242731),
    codeBg: Color(0xFF15171D),
    success: Color(0xFFAECEBC),
    warning: Color(0xFFE5C378),
    danger: Color(0xFFFFB4AB),
    dangerBg: Color(0xFF382421),
    navBg: Color(0xFF0D0F14),
    navText: Color(0xFFF4F4F6),
    navTextMuted: Color(0xFFAAA5B3),
    navTeal: Color(0xFFAAC8B7),
    mesh: Color(0xFF9AA7BC),
    shadow: Color(0xFF000000),
  );

  /// Daylight companion of the Sanctuary palette.
  static const DiyaColors light = DiyaColors._(
    canvas: Color(0xFFF6F4F7),
    surface: Color(0xFFFFFDFF),
    surfaceHigh: Color(0xFFF0ECF2),
    surfaceHighest: Color(0xFFE8E2EC),
    border: Color(0xFFE1DAE4),
    text: Color(0xFF251E29),
    muted: Color(0xFF574F5C),
    faint: Color(0xFF6F6777),
    accent: Color(0xFF795D80),
    accentBright: Color(0xFFA9822F),
    onAccent: Color(0xFFFFFFFF),
    onGold: Color(0xFFFFFFFF),
    accentSoft: Color(0xFFEEE6F0),
    teal: Color(0xFF3E6350),
    tealSoft: Color(0xFFE4EEE7),
    bubbleUser: Color(0xFFE8E0EC),
    codeBg: Color(0xFFF2EFF4),
    success: Color(0xFF3E6350),
    warning: Color(0xFF8D6A25),
    danger: Color(0xFFA85049),
    dangerBg: Color(0xFFF8EAE8),
    navBg: Color(0xFF25202A),
    navText: Color(0xFFF4F1F7),
    navTextMuted: Color(0xFFBDB6C3),
    navTeal: Color(0xFFAAC8B7),
    mesh: Color(0xFF788398),
    shadow: Color(0xFF3A2C42),
  );
}

/// Font families and reusable text styles from the Sanctuary type scale.
abstract final class DiyaType {
  static const String sans = 'Manrope';
  static const String mono = 'JetBrainsMono';
  static const String version = 'v0.1';

  static TextStyle labelMono(Color color, {double size = 11}) => TextStyle(
    fontFamily: mono,
    color: color,
    fontSize: size,
    height: 14 / 11,
    fontWeight: FontWeight.w500,
    letterSpacing: .6,
  );

  static TextStyle code(Color color, {double size = 13}) => TextStyle(
    fontFamily: mono,
    color: color,
    fontSize: size,
    height: 20 / 13,
    fontWeight: FontWeight.w400,
  );
}

/// Spacing scale (multiples of 4) and corner radii used across the app.
abstract final class DiyaSpacing {
  static const double s1 = 4;
  static const double s2 = 8;
  static const double s3 = 12;
  static const double s4 = 16;
  static const double s5 = 24;
  static const double s6 = 32;
  static const double s7 = 48;

  /// Inner controls: chips, nested cards, small previews.
  static const double rSm = 8;

  /// Standard control and card enclosure.
  static const double rMd = 16;

  /// Primary conversational containers and floating panels.
  static const double rLg = 24;

  /// Large modal enclosures.
  static const double rXl = 32;

  /// Full pill geometry for actions, filters and the prompt omnibar.
  static const double rPill = 999;

  /// Below this width the app switches to a mobile drawer + compact chat.
  static const double navBreakpoint = 920;

  /// Max content width for the reading column on wide screens.
  static const double contentMax = 840;
}

/// Inherited access point so widgets read `DiyaTokens.of(context).<token>`
/// without threading palette objects through every constructor.
class DiyaTokens extends InheritedWidget {
  const DiyaTokens({required this.brightness, required super.child, super.key});

  final Brightness brightness;

  DiyaColors get colors =>
      brightness == Brightness.dark ? DiyaColors.dark : DiyaColors.light;

  static DiyaColors of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<DiyaTokens>()!.colors;

  @override
  bool updateShouldNotify(DiyaTokens oldWidget) =>
      brightness != oldWidget.brightness;
}
