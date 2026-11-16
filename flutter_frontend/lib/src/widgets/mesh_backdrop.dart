import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../theme/diya_tokens.dart';

/// Decorative constellation backdrop: a pale node web weighted to the right,
/// two soft glows, and faint contour rings. Purely ornamental — never
/// interactive, and scrimmed on the left so body text keeps its contrast.
class MeshBackdrop extends StatelessWidget {
  const MeshBackdrop({this.intensity = 1, super.key});

  final double intensity;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final night = Theme.of(context).brightness == Brightness.dark;
    return IgnorePointer(
      child: RepaintBoundary(
        child: CustomPaint(
          painter: _MeshPainter(
            base: c.canvas,
            mesh: c.mesh,
            warm: c.accentBright,
            cool: c.teal,
            night: night,
            intensity: intensity,
          ),
          child: const SizedBox.expand(),
        ),
      ),
    );
  }
}

class _MeshPainter extends CustomPainter {
  _MeshPainter({
    required this.base,
    required this.mesh,
    required this.warm,
    required this.cool,
    required this.night,
    required this.intensity,
  });

  static const _seed = 20261115;

  final Color base;
  final Color mesh;
  final Color warm;
  final Color cool;
  final bool night;
  final double intensity;

  @override
  void paint(Canvas canvas, Size size) {
    if (size.width < 2 || size.height < 2) return;
    final w = size.width;
    final h = size.height;
    final strength = (night ? 1.0 : .6) * intensity;
    final full = Offset.zero & size;

    canvas.drawRect(
      full,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.centerLeft,
          end: Alignment.centerRight,
          colors: night
              ? [
                  base,
                  Color.lerp(base, const Color(0xFF0A0D12), .65)!,
                  Color.lerp(base, const Color(0xFF07090D), .85)!,
                ]
              : [
                  base,
                  Color.lerp(base, const Color(0xFFEFE9DE), .5)!,
                  Color.lerp(base, const Color(0xFFE9E2D4), .65)!,
                ],
          stops: const [0, .52, 1],
        ).createShader(full),
    );

    final focus = Offset(w * .89, h * .40);
    _glow(
      canvas,
      focus,
      w * .22,
      night ? Color.lerp(warm, Colors.white, .25)! : warm,
      .30 * strength,
    );
    _glow(
      canvas,
      Offset(w * .69, h * .15),
      w * .15,
      Color.lerp(cool, Colors.white, .35)!,
      .12 * strength,
    );

    final ringPaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1
      ..color = mesh.withValues(alpha: .035 * strength);
    for (var i = 0; i < 5; i++) {
      final rx = w * (.10 + i * .055);
      final ry = h * (.09 + i * .05);
      final path = Path();
      for (var s = 0; s <= 80; s++) {
        final a = s / 80 * math.pi * 2;
        final wobble =
            1 + .05 * math.sin(a * 3 + i * 1.7) + .03 * math.cos(a * 5 - i);
        final p =
            focus +
            Offset(math.cos(a) * rx * wobble, math.sin(a) * ry * wobble);
        if (s == 0) {
          path.moveTo(p.dx, p.dy);
        } else {
          path.lineTo(p.dx, p.dy);
        }
      }
      canvas.drawPath(path, ringPaint);
    }

    _spark(canvas, focus, w * .004, warm, strength);
    _spark(canvas, Offset(w * .975, h * .30), w * .0028, cool, strength * .9);

    final rnd = math.Random(_seed);
    final nodes = <Offset>[
      for (var i = 0; i < 84; i++)
        Offset(
          w * (.30 + .72 * math.pow(rnd.nextDouble(), .55).toDouble()),
          h * (rnd.nextDouble() * 1.06 - .03),
        ),
    ];

    final maxLink = w * .16;
    final linkPaint = Paint()..strokeWidth = 1;
    final dotPaint = Paint();
    for (var i = 0; i < nodes.length; i++) {
      final a = nodes[i];
      for (var j = i + 1; j < nodes.length; j++) {
        final b = nodes[j];
        final d = (a - b).distance;
        if (d > maxLink) continue;
        final fade = (1 - d / maxLink) * (.55 + _nearness(a, focus, w) * .45);
        linkPaint.color = mesh.withValues(
          alpha: (.055 + .14 * fade) * strength,
        );
        canvas.drawLine(a, b, linkPaint);
      }
      final near = _nearness(a, focus, w);
      if (near > .55) {
        dotPaint.color = Color.lerp(
          mesh,
          warm,
          near * .5,
        )!.withValues(alpha: (.20 + .30 * near) * strength);
        canvas.drawCircle(a, .9 + near * 1.1, dotPaint);
      }
    }

    final scrim = Rect.fromLTWH(0, 0, w * .58, h);
    canvas.drawRect(
      scrim,
      Paint()
        ..shader = LinearGradient(
          colors: [
            base.withValues(alpha: .96),
            base.withValues(alpha: .55),
            base.withValues(alpha: 0),
          ],
          stops: const [0, .55, 1],
        ).createShader(scrim),
    );
  }

  void _spark(
    Canvas canvas,
    Offset center,
    double r,
    Color color,
    double strength,
  ) {
    final flare = Paint()
      ..color = color.withValues(alpha: .14 * strength)
      ..strokeWidth = 1;
    canvas.drawLine(
      center - Offset(r * 9, 0),
      center + Offset(r * 9, 0),
      flare,
    );
    canvas.drawLine(
      center - Offset(0, r * 6),
      center + Offset(0, r * 6),
      flare,
    );
    canvas.drawCircle(
      center,
      r * 3,
      Paint()
        ..color = color.withValues(alpha: .30 * strength)
        ..maskFilter = MaskFilter.blur(BlurStyle.normal, r * 2.2),
    );
    canvas.drawCircle(
      center,
      r,
      Paint()..color = Colors.white.withValues(alpha: .85 * strength),
    );
  }

  double _nearness(Offset p, Offset focus, double w) =>
      (1 - (p - focus).distance / (w * .62)).clamp(0.0, 1.0);

  void _glow(
    Canvas canvas,
    Offset center,
    double radius,
    Color color,
    double alpha,
  ) {
    canvas.drawCircle(
      center,
      radius,
      Paint()
        ..shader = RadialGradient(
          colors: [
            color.withValues(alpha: alpha),
            color.withValues(alpha: alpha * .35),
            color.withValues(alpha: 0),
          ],
          stops: const [0, .45, 1],
        ).createShader(Rect.fromCircle(center: center, radius: radius)),
    );
  }

  @override
  bool shouldRepaint(_MeshPainter old) =>
      old.base != base ||
      old.mesh != mesh ||
      old.warm != warm ||
      old.cool != cool ||
      old.night != night ||
      old.intensity != intensity;
}
