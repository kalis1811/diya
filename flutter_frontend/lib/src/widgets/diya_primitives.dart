import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../theme/diya_tokens.dart';
import 'voice_mark.dart';

/// Uppercase mono caps used for section labels, status text and timestamps.
class MonoLabel extends StatelessWidget {
  const MonoLabel(
    this.text, {
    this.color,
    this.size = 11,
    this.letterSpacing = 1.1,
    this.weight = FontWeight.w500,
    this.uppercase = true,
    this.maxLines,
    super.key,
  });

  final String text;
  final Color? color;
  final double size;
  final double letterSpacing;
  final FontWeight weight;
  final bool uppercase;
  final int? maxLines;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Text(
      uppercase ? text.toUpperCase() : text,
      maxLines: maxLines,
      overflow: maxLines == null ? null : TextOverflow.ellipsis,
      style: TextStyle(
        fontFamily: DiyaType.mono,
        color: color ?? c.faint,
        fontSize: size,
        height: 1.35,
        fontWeight: weight,
        letterSpacing: letterSpacing,
      ),
    );
  }
}

/// Small filled dot used in status pills and live indicators.
class StatusDot extends StatelessWidget {
  const StatusDot({required this.color, this.size = 6, this.glow = false, super.key});

  final Color color;
  final double size;
  final bool glow;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: color,
        shape: BoxShape.circle,
        boxShadow: glow
            ? [
                BoxShadow(
                  color: color.withValues(alpha: .55),
                  blurRadius: size * 1.6,
                  spreadRadius: 1,
                ),
              ]
            : null,
      ),
    );
  }
}

/// A whisper-thin structural stroke.
class Hairline extends StatelessWidget {
  const Hairline({this.indent = 0, this.endIndent = 0, this.color, super.key});

  final double indent;
  final double endIndent;
  final Color? color;

  @override
  Widget build(BuildContext context) => Padding(
    padding: EdgeInsets.only(left: indent, right: endIndent),
    child: Container(height: 1, color: color ?? DiyaTokens.of(context).hairline),
  );
}

/// Rounded capsule surface with optional tap handling.
class DiyaPill extends StatelessWidget {
  const DiyaPill({
    required this.child,
    this.background,
    this.borderColor,
    this.padding = const EdgeInsets.symmetric(
      horizontal: DiyaSpacing.s3,
      vertical: 7,
    ),
    this.onTap,
    this.tooltip,
    this.radius = DiyaSpacing.rPill,
    super.key,
  });

  final Widget child;
  final Color? background;
  final Color? borderColor;
  final EdgeInsetsGeometry padding;
  final VoidCallback? onTap;
  final String? tooltip;
  final double radius;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final shape = RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(radius),
      side: BorderSide(color: borderColor ?? c.hairline),
    );
    Widget surface = Material(
      color: background ?? c.surfaceHigh,
      shape: shape,
      clipBehavior: Clip.antiAlias,
      child: onTap == null
          ? Padding(padding: padding, child: child)
          : InkWell(
              onTap: onTap,
              hoverColor: c.surfaceHighest.withValues(alpha: .6),
              child: Padding(padding: padding, child: child),
            ),
    );
    if (tooltip != null) {
      surface = Tooltip(message: tooltip!, child: surface);
    }
    return surface;
  }
}

/// Circular toolbar button that stays quiet until hovered or active.
class SoftIconButton extends StatelessWidget {
  const SoftIconButton({
    required this.icon,
    required this.tooltip,
    this.onPressed,
    this.size = 18,
    this.diameter = 36,
    this.active = false,
    this.color,
    super.key,
  });

  final IconData icon;
  final String tooltip;
  final VoidCallback? onPressed;
  final double size;
  final double diameter;
  final bool active;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final enabled = onPressed != null;
    return Tooltip(
      message: tooltip,
      child: Material(
        color: active ? c.accentSoft : Colors.transparent,
        shape: const CircleBorder(),
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: onPressed,
          hoverColor: c.surfaceHigh,
          child: SizedBox.square(
            dimension: diameter,
            child: Icon(
              icon,
              size: size,
              color: !enabled
                  ? c.faint.withValues(alpha: .55)
                  : active
                  ? c.accent
                  : color ?? c.muted,
            ),
          ),
        ),
      ),
    );
  }
}

/// The Diya lamp floating in a dashed halo, used on empty and thinking states.
class LampOrb extends StatelessWidget {
  const LampOrb({
    this.size = 120,
    this.active = false,
    this.showRing = true,
    super.key,
  });

  final double size;
  final bool active;
  final bool showRing;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final core = size * .56;
    return SizedBox.square(
      dimension: size,
      child: Stack(
        alignment: Alignment.center,
        children: [
          if (showRing)
            Positioned.fill(
              child: CustomPaint(
                painter: _DashedRingPainter(
                  color: c.faint.withValues(alpha: .32),
                  dash: 3,
                  gap: 6,
                ),
              ),
            ),
          Container(
            width: core,
            height: core,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              gradient: RadialGradient(
                center: const Alignment(-.1, -.2),
                radius: .9,
                colors: [c.surfaceHighest, c.surface],
              ),
              border: Border.all(color: c.hairline),
              boxShadow: [
                BoxShadow(
                  color: c.accentBright.withValues(alpha: active ? .3 : .16),
                  blurRadius: size * .5,
                  spreadRadius: 2,
                ),
              ],
            ),
            child: Center(
              child: VoiceMark(size: core * .46, bare: true),
            ),
          ),
        ],
      ),
    );
  }
}

class _DashedRingPainter extends CustomPainter {
  const _DashedRingPainter({
    required this.color,
    required this.dash,
    required this.gap,
  });

  final Color color;
  final double dash;
  final double gap;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1;
    final radius = size.width / 2 - .5;
    final rect = Rect.fromCircle(center: size.center(Offset.zero), radius: radius);
    final dashAngle = dash / radius;
    final stepAngle = (dash + gap) / radius;
    final count = (2 * math.pi / stepAngle).floor();
    for (var i = 0; i < count; i++) {
      canvas.drawArc(rect, i * stepAngle, dashAngle, false, paint);
    }
  }

  @override
  bool shouldRepaint(_DashedRingPainter oldDelegate) =>
      color != oldDelegate.color || dash != oldDelegate.dash || gap != oldDelegate.gap;
}
