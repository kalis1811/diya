import 'package:flutter/material.dart';

import 'diya_tokens.dart';

/// Builds the full ThemeData for one brightness from the Diya tokens.
ThemeData buildDiyaTheme(Brightness brightness) {
  final c = brightness == Brightness.dark ? DiyaColors.dark : DiyaColors.light;

  final textTheme = TextTheme(
    displayLarge: TextStyle(
      color: c.text,
      fontSize: 48,
      height: 56 / 48,
      fontWeight: FontWeight.w600,
      letterSpacing: -1.4,
    ),
    displayMedium: TextStyle(
      color: c.text,
      fontSize: 40,
      height: 48 / 40,
      fontWeight: FontWeight.w600,
      letterSpacing: -1,
    ),
    displaySmall: TextStyle(
      color: c.text,
      fontSize: 32,
      height: 40 / 32,
      fontWeight: FontWeight.w600,
      letterSpacing: -.64,
    ),
    headlineMedium: TextStyle(
      color: c.text,
      fontSize: 32,
      height: 40 / 32,
      fontWeight: FontWeight.w600,
      letterSpacing: -.64,
    ),
    headlineSmall: TextStyle(
      color: c.text,
      fontSize: 24,
      height: 32 / 24,
      fontWeight: FontWeight.w500,
      letterSpacing: -.24,
    ),
    titleLarge: TextStyle(
      color: c.text,
      fontSize: 20,
      height: 28 / 20,
      fontWeight: FontWeight.w600,
    ),
    titleMedium: TextStyle(
      color: c.text,
      fontSize: 18,
      height: 26 / 18,
      fontWeight: FontWeight.w600,
    ),
    titleSmall: TextStyle(
      color: c.text,
      fontSize: 16,
      height: 24 / 16,
      fontWeight: FontWeight.w600,
    ),
    bodyLarge: TextStyle(
      color: c.text,
      fontSize: 16,
      height: 28 / 16,
      fontWeight: FontWeight.w400,
      letterSpacing: .16,
    ),
    bodyMedium: TextStyle(
      color: c.text,
      fontSize: 14,
      height: 22 / 14,
      fontWeight: FontWeight.w400,
      letterSpacing: .14,
    ),
    bodySmall: TextStyle(
      color: c.muted,
      fontSize: 12,
      height: 18 / 12,
      fontWeight: FontWeight.w400,
      letterSpacing: .24,
    ),
    labelLarge: TextStyle(
      color: c.text,
      fontSize: 14,
      height: 18 / 14,
      fontWeight: FontWeight.w600,
      letterSpacing: .2,
    ),
    labelMedium: TextStyle(
      color: c.muted,
      fontSize: 13,
      height: 16 / 13,
      fontWeight: FontWeight.w500,
      letterSpacing: .26,
    ),
    labelSmall: TextStyle(
      fontFamily: DiyaType.mono,
      color: c.faint,
      fontSize: 11,
      height: 14 / 11,
      fontWeight: FontWeight.w500,
      letterSpacing: .66,
    ),
  );

  final border = OutlineInputBorder(
    borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
    borderSide: BorderSide(color: c.border),
  );

  return ThemeData(
    useMaterial3: true,
    fontFamily: DiyaType.sans,
    fontFamilyFallback: const ['Segoe UI', 'Noto Sans', 'Arial'],
    brightness: brightness,
    scaffoldBackgroundColor: c.canvas,
    splashFactory: InkSparkle.splashFactory,
    colorScheme: ColorScheme(
      brightness: brightness,
      primary: c.accent,
      onPrimary: c.onAccent,
      primaryContainer: c.accentSoft,
      onPrimaryContainer: c.accent,
      secondary: c.teal,
      onSecondary: brightness == Brightness.dark
          ? const Color(0xFF0E1F17)
          : Colors.white,
      tertiary: c.accentBright,
      onTertiary: c.onGold,
      onSurfaceVariant: c.muted,
      surface: c.surface,
      onSurface: c.text,
      surfaceDim: c.canvas,
      surfaceBright: c.surfaceHigh,
      surfaceContainerLowest: c.canvas,
      surfaceContainerLow: c.surface,
      surfaceContainer: c.surfaceHigh,
      surfaceContainerHigh: c.surfaceHigh,
      surfaceContainerHighest: c.surfaceHighest,
      outline: c.border,
      outlineVariant: c.hairline,
      error: c.danger,
      onError: brightness == Brightness.dark
          ? const Color(0xFF2A120C)
          : Colors.white,
    ),
    textTheme: textTheme,
    dividerTheme: DividerThemeData(color: c.hairline, thickness: 1, space: 1),
    appBarTheme: AppBarTheme(
      backgroundColor: c.surface,
      foregroundColor: c.text,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      titleTextStyle: textTheme.titleMedium,
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        foregroundColor: c.accent,
        textStyle: textTheme.labelLarge,
        shape: const StadiumBorder(),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: c.surface,
      hintStyle: TextStyle(color: c.faint),
      contentPadding: const EdgeInsets.symmetric(
        horizontal: DiyaSpacing.s4,
        vertical: DiyaSpacing.s3,
      ),
      border: border,
      enabledBorder: border,
      focusedBorder: border.copyWith(
        borderSide: BorderSide(color: c.accent, width: 1.4),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        // A full-width minimum breaks buttons placed beside text in a Row.
        minimumSize: const Size(64, 46),
        backgroundColor: c.accent,
        foregroundColor: c.onAccent,
        shape: const StadiumBorder(),
        textStyle: textTheme.labelLarge,
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(64, 46),
        foregroundColor: c.text,
        side: BorderSide(color: c.hairlineStrong),
        shape: const StadiumBorder(),
        textStyle: textTheme.labelLarge,
      ),
    ),
    iconButtonTheme: IconButtonThemeData(
      style: IconButton.styleFrom(foregroundColor: c.muted),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: c.surface,
      surfaceTintColor: Colors.transparent,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(DiyaSpacing.rLg),
      ),
    ),
    progressIndicatorTheme: ProgressIndicatorThemeData(
      color: c.accent,
      linearTrackColor: c.surfaceHigh,
      circularTrackColor: c.surfaceHigh,
    ),
    snackBarTheme: SnackBarThemeData(
      backgroundColor: c.surfaceHighest,
      contentTextStyle: textTheme.bodyMedium,
      behavior: SnackBarBehavior.floating,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
      ),
    ),
    tooltipTheme: TooltipThemeData(
      decoration: BoxDecoration(
        color: c.surfaceHighest,
        borderRadius: BorderRadius.circular(DiyaSpacing.rSm),
        border: Border.all(color: c.hairline),
      ),
      textStyle: textTheme.bodySmall,
    ),
    popupMenuTheme: PopupMenuThemeData(
      color: c.surfaceHigh,
      surfaceTintColor: Colors.transparent,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
      ),
    ),
    bottomSheetTheme: BottomSheetThemeData(
      backgroundColor: c.surface,
      surfaceTintColor: Colors.transparent,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(
          top: Radius.circular(DiyaSpacing.rLg),
        ),
      ),
    ),
  );
}
