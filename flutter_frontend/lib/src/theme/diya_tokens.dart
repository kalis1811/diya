import 'package:flutter/material.dart';

/// Design tokens for Diya. Every color a widget needs comes from here via
/// `DiyaTokens.of(context)` — never an inline color literal.
@immutable
class DiyaColors {
  const DiyaColors._({
    required this.canvas,
    required this.surface,
    required this.surfaceHigh,
    required this.border,
    required this.text,
    required this.muted,
    required this.faint,
    required this.accent,
    required this.accentBright,
    required this.onAccent,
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
  });

  final Color canvas;
  final Color surface;
  final Color surfaceHigh;
  final Color border;
  final Color text;
  final Color muted;
  final Color faint;
  final Color accent;
  final Color accentBright;
  final Color onAccent;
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

  /// Ember night: espresso canvas, cream type, one amber accent, sage support.
  static const DiyaColors dark = DiyaColors._(
    canvas: Color(0xFF14110C),
    surface: Color(0xFF1D1913),
    surfaceHigh: Color(0xFF292319),
    border: Color(0xFF3A3225),
    text: Color(0xFFF4EFE3),
    muted: Color(0xFFBDB4A2),
    faint: Color(0xFF97907D),
    accent: Color(0xFFF0A94E),
    accentBright: Color(0xFFFFC97E),
    onAccent: Color(0xFF2A1B04),
    accentSoft: Color(0xFF3A2C18),
    teal: Color(0xFF8FBF9F),
    tealSoft: Color(0xFF24301F),
    bubbleUser: Color(0xFF332C20),
    codeBg: Color(0xFF171410),
    success: Color(0xFF8FBF9F),
    warning: Color(0xFFE8C168),
    danger: Color(0xFFE89078),
    dangerBg: Color(0xFF3A241C),
    navBg: Color(0xFF100E0A),
    navText: Color(0xFFF4EFE3),
    navTextMuted: Color(0xFFA79E8C),
    navTeal: Color(0xFFA8D3B4),
    mesh: Color(0xFF9DB3CE),
  );

  /// Daylight companion of the same ember identity.
  static const DiyaColors light = DiyaColors._(
    canvas: Color(0xFFF7F3EA),
    surface: Color(0xFFFFFDF7),
    surfaceHigh: Color(0xFFF0EBDF),
    border: Color(0xFFE4DCCC),
    text: Color(0xFF241F18),
    muted: Color(0xFF6B6355),
    faint: Color(0xFF8C8474),
    accent: Color(0xFFB0641F),
    accentBright: Color(0xFFD08A3C),
    onAccent: Color(0xFFFFFFFF),
    accentSoft: Color(0xFFF7E9D5),
    teal: Color(0xFF3C6B50),
    tealSoft: Color(0xFFE3EDE2),
    bubbleUser: Color(0xFFECE6D8),
    codeBg: Color(0xFFF3EEE3),
    success: Color(0xFF3C6B50),
    warning: Color(0xFF9A6E1C),
    danger: Color(0xFFA8503A),
    dangerBg: Color(0xFFFBEDE8),
    navBg: Color(0xFF221E16),
    navText: Color(0xFFF4EFE3),
    navTextMuted: Color(0xFFB9AF9B),
    navTeal: Color(0xFFA8D3B4),
    mesh: Color(0xFF5F7284),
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

  static const double rSm = 9;
  static const double rMd = 14;
  static const double rLg = 20;

  /// Below this width the app switches to a mobile drawer + compact chat.
  static const double navBreakpoint = 920;

  /// Max content width for chat columns on wide screens.
  static const double contentMax = 780;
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
