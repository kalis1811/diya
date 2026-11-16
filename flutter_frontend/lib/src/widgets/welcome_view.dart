import 'package:flutter/material.dart';

import '../theme/diya_tokens.dart';
import 'thinking_indicator.dart';

/// Empty-chat hero: glowing lamp, headline, and suggestion cards.
class WelcomeView extends StatelessWidget {
  const WelcomeView({
    required this.onPrompt,
    required this.onAttach,
    required this.voiceReady,
    super.key,
  });

  final ValueChanged<String> onPrompt;
  final VoidCallback onAttach;
  final bool voiceReady;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return LayoutBuilder(
      builder: (context, bounds) {
        return SingleChildScrollView(
          padding: const EdgeInsets.symmetric(
            horizontal: DiyaSpacing.s6,
            vertical: DiyaSpacing.s3,
          ),
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: bounds.maxHeight - 24),
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 700),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const VoiceMarkGlow(size: 54),
                        const SizedBox(width: DiyaSpacing.s3),
                        Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: DiyaSpacing.s3,
                            vertical: DiyaSpacing.s2,
                          ),
                          decoration: BoxDecoration(
                            color: DiyaTokens.of(context).tealSoft,
                            borderRadius: BorderRadius.circular(999),
                          ),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(
                                Icons.lock_outline_rounded,
                                size: 14,
                                color: DiyaTokens.of(context).teal,
                              ),
                              const SizedBox(width: DiyaSpacing.s1),
                              Text(
                                'Private and on this device',
                                style: theme.textTheme.labelSmall?.copyWith(
                                  color: DiyaTokens.of(context).teal,
                                  letterSpacing: 0,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: DiyaSpacing.s4),
                    Text(
                      "Welcome, Kamalesh.\nI'm here to help.",
                      style: theme.textTheme.displaySmall,
                    ),
                    const SizedBox(height: DiyaSpacing.s2 + 2),
                    Text(
                      "I'm Diya, your personal assistant. Talk to me naturally; "
                      'I can help you understand information, plan next steps, '
                      'and work through problems with you.',
                      style: theme.textTheme.bodyMedium?.copyWith(
                        color: DiyaTokens.of(context).muted,
                      ),
                    ),
                    const SizedBox(height: DiyaSpacing.s3),
                    Text(
                      "What I'm here to do for you",
                      style: theme.textTheme.titleMedium,
                    ),
                    const SizedBox(height: DiyaSpacing.s1),
                    LayoutBuilder(
                      builder: (context, responsibilityBounds) {
                        final wide = responsibilityBounds.maxWidth >= 620;
                        const items = <(IconData, String)>[
                          (
                            Icons.search_rounded,
                            'Find and explain information from your indexed files and saved memories.',
                          ),
                          (
                            Icons.lightbulb_outline_rounded,
                            'Answer questions, explain ideas, and help plan or think through decisions.',
                          ),
                          (
                            Icons.notifications_none_rounded,
                            'Help with reminders and voice features when they are available.',
                          ),
                          (
                            Icons.code_rounded,
                            "Search and read Diya's project code when you ask; I cannot edit or delete it.",
                          ),
                        ];
                        if (!wide) {
                          return Column(
                            children: [
                              for (final item in items)
                                _Responsibility(icon: item.$1, text: item.$2),
                            ],
                          );
                        }
                        final width =
                            (responsibilityBounds.maxWidth - DiyaSpacing.s5) /
                            2;
                        return Wrap(
                          spacing: DiyaSpacing.s5,
                          children: [
                            for (final item in items)
                              SizedBox(
                                width: width,
                                child: _Responsibility(
                                  icon: item.$1,
                                  text: item.$2,
                                ),
                              ),
                          ],
                        );
                      },
                    ),
                    const SizedBox(height: DiyaSpacing.s3),
                    Text(
                      'A few ways to begin',
                      style: theme.textTheme.titleMedium,
                    ),
                    const SizedBox(height: DiyaSpacing.s2),
                    LayoutBuilder(
                      builder: (context, suggestionsBounds) {
                        final wide = suggestionsBounds.maxWidth >= 620;
                        final width = wide
                            ? (suggestionsBounds.maxWidth -
                                      DiyaSpacing.s2 * 2) /
                                  3
                            : suggestionsBounds.maxWidth;
                        return Wrap(
                          spacing: DiyaSpacing.s2,
                          runSpacing: DiyaSpacing.s2,
                          children: [
                            SizedBox(
                              width: width,
                              child: _Suggestion(
                                icon: Icons.calendar_month_outlined,
                                title: 'Plan my study time',
                                subtitle: 'A plan that fits my day',
                                onTap: () => onPrompt(
                                  'Help me make a simple study plan.',
                                ),
                              ),
                            ),
                            SizedBox(
                              width: width,
                              child: _Suggestion(
                                icon: Icons.auto_awesome_outlined,
                                title: 'Explain a topic',
                                subtitle: 'Make a tricky idea feel simple',
                                onTap: () => onPrompt(
                                  'Explain photosynthesis in simple words.',
                                ),
                              ),
                            ),
                            SizedBox(
                              width: width,
                              child: _Suggestion(
                                icon: Icons.description_outlined,
                                title: 'Read a document',
                                subtitle: 'Ask about a PDF or image',
                                onTap: onAttach,
                              ),
                            ),
                          ],
                        );
                      },
                    ),
                    if (voiceReady) ...[
                      const SizedBox(height: DiyaSpacing.s4),
                      Row(
                        children: [
                          Icon(
                            Icons.mic_none_rounded,
                            size: 14,
                            color: DiyaTokens.of(context).faint,
                          ),
                          const SizedBox(width: DiyaSpacing.s2),
                          Text(
                            'Voice is ready — tap the mic in the composer to talk to Diya.',
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: DiyaTokens.of(context).faint,
                            ),
                          ),
                        ],
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}

class _Responsibility extends StatelessWidget {
  const _Responsibility({required this.icon, required this.text});

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    final tokens = DiyaTokens.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, size: 16, color: tokens.teal),
          const SizedBox(width: DiyaSpacing.s2),
          Expanded(
            child: Text(
              text,
              style: Theme.of(context).textTheme.bodySmall
                  ?.copyWith(color: tokens.muted, height: 1.4),
            ),
          ),
        ],
      ),
    );
  }
}

class _Suggestion extends StatelessWidget {
  const _Suggestion({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Material(
      color: c.surface,
      borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
        child: Container(
          constraints: const BoxConstraints(minHeight: 64),
          padding: const EdgeInsets.symmetric(
            horizontal: DiyaSpacing.s3,
            vertical: DiyaSpacing.s2 + 2,
          ),
          decoration: BoxDecoration(
            border: Border.all(color: c.border),
            borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
          ),
          child: Row(
            children: [
              Container(
                width: 36,
                height: 36,
                decoration: BoxDecoration(
                  color: c.tealSoft,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Icon(icon, color: c.teal, size: 18),
              ),
              const SizedBox(width: DiyaSpacing.s3),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Text(
                      title,
                      style: TextStyle(
                        color: c.text,
                        fontSize: 14,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      subtitle,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(color: c.muted, fontSize: 12),
                    ),
                  ],
                ),
              ),
              Icon(Icons.arrow_outward_rounded, color: c.faint, size: 14),
            ],
          ),
        ),
      ),
    );
  }
}
