import 'package:flutter/material.dart';

import '../theme/diya_tokens.dart';
import 'diya_primitives.dart';

/// Empty-chat hero: lamp halo, headline, prompt cards and knowledge mounts.
class WelcomeView extends StatelessWidget {
  const WelcomeView({
    required this.onPrompt,
    required this.voiceReady,
    required this.indexedChunks,
    required this.onAttach,
    super.key,
  });

  final ValueChanged<String> onPrompt;
  final bool voiceReady;
  final int indexedChunks;
  final VoidCallback onAttach;

  static const _prompts = <_PromptSpec>[
    _PromptSpec(
      icon: Icons.menu_book_outlined,
      title: 'Summarize notes',
      subtitle:
          'Condense existing notes, meetings, or reading excerpts into key takeaways.',
      prompt: 'Summarize the notes I provide and organize the key takeaways.',
    ),
    _PromptSpec(
      icon: Icons.account_tree_outlined,
      title: 'Draft an outline',
      subtitle:
          'Organize concepts, documents, or planned projects into structured sections.',
      prompt: 'Help me draft a clear outline for a project or piece of writing.',
    ),
    _PromptSpec(
      icon: Icons.lightbulb_outline_rounded,
      title: 'Explore a question',
      subtitle:
          'Delve into specific topics, research inquiries, or complex problem spaces.',
      prompt:
          'Help me explore this topic in depth and find reliable sources if current information is needed.',
    ),
    _PromptSpec(
      icon: Icons.chat_bubble_outline_rounded,
      title: 'General inquiry',
      subtitle:
          'Start an open conversation, ask any query, or begin collaborative drafting.',
      prompt: 'I have a question. Help me think it through.',
    ),
  ];

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final theme = Theme.of(context);
    return LayoutBuilder(
      builder: (context, bounds) {
        final wide = bounds.maxWidth >= 700;
        return SingleChildScrollView(
          padding: EdgeInsets.symmetric(
            horizontal: wide ? DiyaSpacing.s6 : DiyaSpacing.s4,
            vertical: DiyaSpacing.s5,
          ),
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: bounds.maxHeight - 48),
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 880),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.center,
                  children: [
                    const LampOrb(size: 124, active: true),
                    const SizedBox(height: DiyaSpacing.s3),
                    DiyaPill(
                      background: c.accentBright.withValues(alpha: .08),
                      borderColor: c.accentBright.withValues(alpha: .3),
                      padding: const EdgeInsets.symmetric(
                        horizontal: 14,
                        vertical: 7,
                      ),
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          StatusDot(color: c.accentBright, size: 5, glow: true),
                          const SizedBox(width: 7),
                          MonoLabel(
                            'Local model · ready',
                            color: c.accentBright,
                            size: 10,
                            letterSpacing: 1.4,
                          ),
                        ],
                      ),
                    ),
                    SizedBox(height: wide ? DiyaSpacing.s5 : DiyaSpacing.s4),
                    Text(
                      'Where would you like to begin?',
                      textAlign: TextAlign.center,
                      style: (wide
                              ? theme.textTheme.displayLarge
                              : theme.textTheme.displaySmall)
                          ?.copyWith(
                            fontSize: wide ? 48 : 30,
                            height: wide ? 1.15 : 1.25,
                            letterSpacing: wide ? -1.5 : -.8,
                          ),
                    ),
                    const SizedBox(height: DiyaSpacing.s3),
                    ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 620),
                      child: Text(
                        'Local model and saved data are used first; web research '
                        'can access the internet when requested or needed.',
                        textAlign: TextAlign.center,
                        style: TextStyle(
                          color: c.muted,
                          fontSize: wide ? 15 : 13.5,
                          height: 1.6,
                        ),
                      ),
                    ),
                    SizedBox(height: wide ? DiyaSpacing.s6 : DiyaSpacing.s5),
                    _PromptGrid(prompts: _prompts, onPrompt: onPrompt),
                    const SizedBox(height: DiyaSpacing.s5),
                    _MountRow(
                      indexedChunks: indexedChunks,
                      onAttach: onAttach,
                    ),
                    if (voiceReady) ...[
                      const SizedBox(height: DiyaSpacing.s4),
                      Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Icon(
                            Icons.mic_none_rounded,
                            size: 14,
                            color: c.faint,
                          ),
                          const SizedBox(width: DiyaSpacing.s2),
                          Flexible(
                            child: Text(
                              'Voice is ready — tap the mic to talk to Diya.',
                              textAlign: TextAlign.center,
                              style: TextStyle(
                                color: c.faint,
                                fontSize: 12,
                              ),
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

class _PromptGrid extends StatelessWidget {
  const _PromptGrid({required this.prompts, required this.onPrompt});

  final List<_PromptSpec> prompts;
  final ValueChanged<String> onPrompt;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final columns = constraints.maxWidth >= 620 ? 2 : 1;
        final width = columns == 2
            ? (constraints.maxWidth - DiyaSpacing.s3) / 2
            : constraints.maxWidth;
        return Wrap(
          spacing: DiyaSpacing.s3,
          runSpacing: DiyaSpacing.s3,
          alignment: WrapAlignment.center,
          children: [
            for (final prompt in prompts)
              SizedBox(
                width: width,
                child: _PromptCard(
                  spec: prompt,
                  onTap: () => onPrompt(prompt.prompt),
                ),
              ),
          ],
        );
      },
    );
  }
}

class _PromptCard extends StatelessWidget {
  const _PromptCard({required this.spec, required this.onTap});

  final _PromptSpec spec;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Material(
      color: c.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(DiyaSpacing.rLg),
        side: BorderSide(color: c.hairline),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        hoverColor: c.surfaceHigh.withValues(alpha: .6),
        child: Container(
          constraints: const BoxConstraints(minHeight: 150),
          padding: const EdgeInsets.all(DiyaSpacing.s5 - 4),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Container(
                    width: 36,
                    height: 36,
                    decoration: BoxDecoration(
                      color: c.surfaceHigh,
                      borderRadius: BorderRadius.circular(DiyaSpacing.rSm + 2),
                      border: Border.all(color: c.hairline),
                    ),
                    child: Icon(spec.icon, color: c.teal, size: 18),
                  ),
                  const Spacer(),
                  Icon(
                    Icons.arrow_outward_rounded,
                    color: c.faint,
                    size: 16,
                  ),
                ],
              ),
              const SizedBox(height: DiyaSpacing.s4),
              Text(
                spec.title,
                style: TextStyle(
                  color: c.text,
                  fontSize: 17,
                  height: 1.25,
                  fontWeight: FontWeight.w600,
                  letterSpacing: -.2,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                spec.subtitle,
                style: TextStyle(
                  color: c.muted,
                  fontSize: 13,
                  height: 1.45,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _MountRow extends StatelessWidget {
  const _MountRow({required this.indexedChunks, required this.onAttach});

  final int indexedChunks;
  final VoidCallback onAttach;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Wrap(
      spacing: DiyaSpacing.s2,
      runSpacing: DiyaSpacing.s2,
      alignment: WrapAlignment.center,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        MonoLabel('RAG mounts', color: c.faint, size: 10, letterSpacing: 1.6),
        DiyaPill(
          background: c.surface,
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.folder_outlined, size: 13, color: c.faint),
              const SizedBox(width: 6),
              Text(
                indexedChunks == 0
                    ? 'No local chunks indexed'
                    : '$indexedChunks indexed chunks',
                style: TextStyle(color: c.muted, fontSize: 11.5),
              ),
              const SizedBox(width: 6),
              StatusDot(
                color: indexedChunks > 0 ? c.teal : c.faint,
                size: 5,
              ),
            ],
          ),
        ),
        DiyaPill(
          onTap: onAttach,
          background: c.surface,
          borderColor: c.hairlineStrong,
          tooltip: 'Attach a document to this chat',
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.add_rounded, size: 13, color: c.muted),
              const SizedBox(width: 4),
              Text(
                'Mount files',
                style: TextStyle(color: c.muted, fontSize: 11.5),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _PromptSpec {
  const _PromptSpec({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.prompt,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final String prompt;
}
