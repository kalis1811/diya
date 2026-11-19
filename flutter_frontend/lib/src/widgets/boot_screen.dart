import 'dart:ui';

import 'package:flutter/material.dart';

import '../theme/diya_tokens.dart';
import 'diya_primitives.dart';
import 'sanctuary_backdrop.dart';

/// Branded start-up surface. It reports that the workspace is opening without
/// exposing internal boot stages or invented progress.
class BootScreen extends StatefulWidget {
  const BootScreen({super.key});

  @override
  State<BootScreen> createState() => _BootScreenState();
}

class _BootScreenState extends State<BootScreen>
    with SingleTickerProviderStateMixin {
  late final AnimationController _sweep = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 1800),
  )..repeat();

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final reduceMotion = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    if (reduceMotion) {
      _sweep.stop();
    } else if (!_sweep.isAnimating) {
      _sweep.repeat();
    }
  }

  @override
  void dispose() {
    _sweep.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final reduceMotion = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    return Scaffold(
      body: Stack(
        children: [
          const Positioned.fill(child: SanctuaryBackdrop()),
          SafeArea(
            child: LayoutBuilder(
              builder: (context, constraints) {
                final compact = constraints.maxWidth < 700;
                return Column(
                  children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(
                        DiyaSpacing.s5,
                        DiyaSpacing.s4,
                        DiyaSpacing.s5,
                        0,
                      ),
                      child: Row(
                        children: [
                          StatusDot(color: c.teal, size: 5),
                          const SizedBox(width: 8),
                          const MonoLabel('Diya // local workspace'),
                          const Spacer(),
                          if (!compact) ...[
                            MonoLabel('Private by design', color: c.muted),
                            const SizedBox(width: 6),
                            Icon(
                              Icons.shield_outlined,
                              size: 14,
                              color: c.muted,
                            ),
                          ],
                        ],
                      ),
                    ),
                    Expanded(
                      child: Center(
                        child: SingleChildScrollView(
                          padding: const EdgeInsets.symmetric(
                            horizontal: DiyaSpacing.s5,
                            vertical: DiyaSpacing.s5,
                          ),
                          child: _GlassCard(
                            child: _content(
                              context,
                              c,
                              compact: compact,
                              animate: !reduceMotion,
                            ),
                          ),
                        ),
                      ),
                    ),
                  ],
                );
              },
            ),
          ),
        ],
      ),
    );
  }

  Widget _content(
    BuildContext context,
    DiyaColors c, {
    required bool compact,
    required bool animate,
  }) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Center(child: LampOrb(size: 96, active: true)),
        const SizedBox(height: DiyaSpacing.s4),
        Row(
          mainAxisAlignment: MainAxisAlignment.center,
          crossAxisAlignment: CrossAxisAlignment.baseline,
          textBaseline: TextBaseline.alphabetic,
          children: [
            Text('Diya', style: Theme.of(context).textTheme.displaySmall),
            const SizedBox(width: DiyaSpacing.s2),
            Flexible(
              child: MonoLabel(
                compact
                    ? DiyaType.version
                    : '${DiyaType.version} · Desktop edition',
                color: c.faint,
                size: 10,
                uppercase: false,
                maxLines: 1,
              ),
            ),
          ],
        ),
        const SizedBox(height: DiyaSpacing.s2),
        Text(
          'Sanctuary of Thought · Local Intelligence Workspace',
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.bodySmall,
        ),
        const SizedBox(height: DiyaSpacing.s6),
        Row(
          children: [
            SizedBox(
              width: 15,
              height: 15,
              child: CircularProgressIndicator(
                strokeWidth: 1.6,
                color: c.muted,
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                'Opening your workspace',
                style: TextStyle(
                  color: c.muted,
                  fontSize: 13.5,
                  fontWeight: FontWeight.w500,
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: DiyaSpacing.s3),
        _LoadingLine(
          animation: animate ? _sweep : null,
          track: c.surfaceHighest,
          accent: c.accent,
          highlight: c.accentBright,
          tail: c.teal,
        ),
        const SizedBox(height: DiyaSpacing.s5),
        Container(
          padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
          decoration: BoxDecoration(
            color: c.surfaceHigh.withValues(alpha: .6),
            borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
            border: Border.all(color: c.hairline),
          ),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(Icons.shield_outlined, size: 15, color: c.teal),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  'Local model and saved data are used first. Web research '
                  'can reach the internet only when you ask.',
                  style: TextStyle(
                    color: c.muted,
                    fontSize: 12.5,
                    height: 1.45,
                  ),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _GlassCard extends StatelessWidget {
  const _GlassCard({required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 520),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(DiyaSpacing.rXl),
        child: BackdropFilter(
          filter: ImageFilter.blur(sigmaX: 22, sigmaY: 22),
          child: Container(
            width: double.infinity,
            padding: const EdgeInsets.fromLTRB(32, 34, 32, 28),
            decoration: BoxDecoration(
              color: c.surface.withValues(alpha: .74),
              borderRadius: BorderRadius.circular(DiyaSpacing.rXl),
              border: Border.all(color: c.hairlineStrong),
              boxShadow: [
                BoxShadow(
                  color: c.shadow.withValues(alpha: .32),
                  blurRadius: 60,
                  offset: const Offset(0, 26),
                ),
              ],
            ),
            child: child,
          ),
        ),
      ),
    );
  }
}

/// Indeterminate sweep: a gradient band travelling along a hairline track.
class _LoadingLine extends StatelessWidget {
  const _LoadingLine({
    required this.animation,
    required this.track,
    required this.accent,
    required this.highlight,
    required this.tail,
  });

  final Animation<double>? animation;
  final Color track;
  final Color accent;
  final Color highlight;
  final Color tail;

  @override
  Widget build(BuildContext context) {
    final gradient = LinearGradient(
      colors: [accent, highlight, tail],
      stops: const [0, .55, 1],
    );
    return ClipRRect(
      borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
      child: SizedBox(
        height: 3,
        child: LayoutBuilder(
          builder: (context, constraints) {
            final width = constraints.maxWidth;
            final bandWidth = width * .36;
            final animation = this.animation;
            if (animation == null) {
              return Stack(
                children: [
                  Positioned.fill(child: ColoredBox(color: track)),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: Container(
                      width: bandWidth,
                      decoration: BoxDecoration(gradient: gradient),
                    ),
                  ),
                ],
              );
            }
            return AnimatedBuilder(
              animation: animation,
              builder: (context, _) {
                final value = animation.value;
                final t = value < .5 ? value * 2 : 2 - value * 2;
                final left = (width + bandWidth) * t - bandWidth;
                return Stack(
                  children: [
                    Positioned.fill(child: ColoredBox(color: track)),
                    Positioned(
                      left: left,
                      top: 0,
                      bottom: 0,
                      width: bandWidth,
                      child: DecoratedBox(
                        decoration: BoxDecoration(gradient: gradient),
                      ),
                    ),
                  ],
                );
              },
            );
          },
        ),
      ),
    );
  }
}
