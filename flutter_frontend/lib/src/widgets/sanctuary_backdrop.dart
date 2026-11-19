import 'package:flutter/material.dart';

import '../theme/diya_tokens.dart';

/// Ambient plum and gold glows over the canvas, shared by the pre-workspace
/// screens.
class SanctuaryBackdrop extends StatelessWidget {
  const SanctuaryBackdrop({super.key});

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return IgnorePointer(
      child: Stack(
        children: [
          Positioned.fill(child: ColoredBox(color: c.canvas)),
          Positioned(
            left: -140,
            top: -180,
            child: Container(
              width: 620,
              height: 620,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                gradient: RadialGradient(
                  colors: [
                    c.accent.withValues(alpha: .16),
                    c.canvas.withValues(alpha: 0),
                  ],
                ),
              ),
            ),
          ),
          Positioned(
            right: -160,
            bottom: -220,
            child: Container(
              width: 680,
              height: 680,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                gradient: RadialGradient(
                  colors: [
                    c.accentBright.withValues(alpha: .12),
                    c.canvas.withValues(alpha: 0),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
