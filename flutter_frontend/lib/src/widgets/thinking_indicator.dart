import 'package:flutter/material.dart';

import '../theme/diya_tokens.dart';
import 'diya_primitives.dart';

/// Live activity card shown while Diya works on an answer. Stage progress
/// follows the status stream from the backend; a stage that never reported
/// in is labelled skipped instead of invented.
class ThinkingIndicator extends StatefulWidget {
  const ThinkingIndicator({this.status = 'Diya is thinking', super.key});

  final String status;

  @override
  State<ThinkingIndicator> createState() => _ThinkingIndicatorState();
}

class _ThinkingIndicatorState extends State<ThinkingIndicator>
    with SingleTickerProviderStateMixin {
  static const _titles = [
    'Understand',
    'Saved knowledge',
    'Web research',
    'Compose',
  ];

  final Set<int> _seen = {};
  int _current = 0;

  late final AnimationController _pulse = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 1300),
  )..repeat(reverse: true);

  @override
  void initState() {
    super.initState();
    _sync();
  }

  @override
  void didUpdateWidget(ThinkingIndicator oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.status != widget.status) _sync();
  }

  @override
  void dispose() {
    _pulse.dispose();
    super.dispose();
  }

  void _sync() {
    final index = _stageFor(widget.status);
    _seen.add(index);
    if (index > _current) _current = index;
  }

  static int _stageFor(String status) {
    final text = status.toLowerCase();
    if (text.contains('preparing') || text.contains('compos')) return 3;
    if (text.contains('web') || text.contains('search')) return 2;
    if (text.contains('saved') || text.contains('knowledge')) return 1;
    return 0;
  }

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: DiyaSpacing.s5 + 4),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: DiyaSpacing.contentMax),
        child: Container(
          padding: const EdgeInsets.fromLTRB(18, 14, 18, 16),
          decoration: BoxDecoration(
            color: c.surface,
            borderRadius: BorderRadius.circular(DiyaSpacing.rLg),
            border: Border.all(color: c.hairline),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  MonoLabel('Activity pipeline', color: c.muted),
                  const Spacer(),
                  FadeTransition(
                    opacity: Tween(
                      begin: .45,
                      end: 1.0,
                    ).animate(_pulse),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        StatusDot(color: c.accentBright, glow: true),
                        const SizedBox(width: 6),
                        MonoLabel('Working', color: c.accentBright),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: DiyaSpacing.s3),
              LayoutBuilder(
                builder: (context, constraints) {
                  final wide = constraints.maxWidth >= 620;
                  final stages = [
                    for (var i = 0; i < _titles.length; i++) _stage(i),
                  ];
                  if (wide) {
                    return Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        for (var i = 0; i < stages.length; i++) ...[
                          if (i > 0) const SizedBox(width: DiyaSpacing.s3),
                          Expanded(child: stages[i]),
                        ],
                      ],
                    );
                  }
                  return Column(
                    children: [
                      for (var i = 0; i < stages.length; i++) ...[
                        if (i > 0) const SizedBox(height: DiyaSpacing.s2),
                        stages[i],
                      ],
                    ],
                  );
                },
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _stage(int index) {
    final c = DiyaTokens.of(context);
    final active = index == _current;
    final done = index < _current && _seen.contains(index);
    final skipped = index < _current && !_seen.contains(index);
    final color = active
        ? c.accentBright
        : done
        ? c.teal
        : c.faint.withValues(alpha: .55);
    final status = active
        ? widget.status
        : done
        ? 'Done'
        : skipped
        ? 'Skipped'
        : 'Waiting';

    Widget icon;
    if (active) {
      icon = FadeTransition(
        opacity: Tween(begin: .5, end: 1.0).animate(_pulse),
        child: StatusDot(color: color, size: 8, glow: true),
      );
    } else if (done) {
      icon = Icon(Icons.check_rounded, size: 14, color: color);
    } else {
      icon = Container(
        width: 8,
        height: 8,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          border: Border.all(color: color, width: 1.4),
        ),
      );
    }

    return Row(
      children: [
        SizedBox.square(dimension: 16, child: Center(child: icon)),
        const SizedBox(width: DiyaSpacing.s2),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                _titles[index],
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: 12.5,
                  fontWeight: FontWeight.w600,
                  color: active ? c.text : c.muted,
                ),
              ),
              Text(
                status,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontFamily: DiyaType.mono,
                  fontSize: 10,
                  color: active ? c.muted : c.faint,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}
