import 'package:flutter/material.dart';

import '../theme/diya_tokens.dart';

/// Shared chrome for bottom sheets: drag handle, title block, and trailing
/// actions above a body that fills the remaining height.
class SheetScaffold extends StatelessWidget {
  const SheetScaffold({
    required this.title,
    required this.subtitle,
    required this.child,
    this.actions = const [],
    super.key,
  });

  final String title;
  final String subtitle;
  final Widget child;
  final List<Widget> actions;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return SafeArea(
      child: Column(
        children: [
          const SizedBox(height: DiyaSpacing.s2),
          Container(
            width: 38,
            height: 4,
            decoration: BoxDecoration(
              color: c.border,
              borderRadius: BorderRadius.circular(5),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(
              DiyaSpacing.s5,
              DiyaSpacing.s4,
              DiyaSpacing.s3,
              DiyaSpacing.s3,
            ),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        title,
                        style: Theme.of(context).textTheme.headlineMedium,
                      ),
                      const SizedBox(height: DiyaSpacing.s1),
                      Text(
                        subtitle,
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    ],
                  ),
                ),
                ...actions,
              ],
            ),
          ),
          Expanded(child: child),
        ],
      ),
    );
  }
}
