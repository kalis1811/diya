import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';

import '../state/chat_controller.dart';
import '../theme/diya_tokens.dart';
import 'diya_primitives.dart';
import 'source_sheet.dart';

/// One chat turn: user card or Diya's answer panel with actions.
class MessageBubble extends StatefulWidget {
  const MessageBubble({
    required this.message,
    required this.speakId,
    this.modelLabel,
    this.ttsReady = false,
    this.speaking = false,
    this.onSpeak,
    this.onImprove,
    this.onHelpful,
    super.key,
  });

  final ChatMessage message;
  final String speakId;
  final String? modelLabel;
  final bool ttsReady;
  final bool speaking;
  final VoidCallback? onSpeak;
  final VoidCallback? onImprove;
  final VoidCallback? onHelpful;

  @override
  State<MessageBubble> createState() => _MessageBubbleState();
}

class _MessageBubbleState extends State<MessageBubble>
    with SingleTickerProviderStateMixin {
  late final AnimationController _cursor = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 900),
  )..repeat(reverse: true);
  bool _copied = false;

  @override
  void dispose() {
    _cursor.dispose();
    super.dispose();
  }

  Future<void> _copy() async {
    await Clipboard.setData(ClipboardData(text: widget.message.content));
    setState(() => _copied = true);
    await Future<void>.delayed(const Duration(milliseconds: 1600));
    if (mounted) setState(() => _copied = false);
  }

  @override
  Widget build(BuildContext context) {
    final message = widget.message;
    if (message.isUser) return _UserCard(message: message);
    final c = DiyaTokens.of(context);

    return Padding(
      padding: const EdgeInsets.only(bottom: DiyaSpacing.s5 + 4),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: DiyaSpacing.contentMax),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const LampOrb(size: 34, showRing: false),
                const SizedBox(width: DiyaSpacing.s2 + 2),
                MonoLabel('Diya', color: c.muted, size: 10.5),
                if (widget.modelLabel != null) ...[
                  const SizedBox(width: DiyaSpacing.s2),
                  DiyaPill(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 9,
                      vertical: 3,
                    ),
                    background: Colors.transparent,
                    child: MonoLabel(
                      widget.modelLabel!,
                      size: 9.5,
                      letterSpacing: .4,
                      uppercase: false,
                      maxLines: 1,
                    ),
                  ),
                ],
              ],
            ),
            const SizedBox(height: DiyaSpacing.s2 + 2),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.fromLTRB(20, 18, 14, 8),
              decoration: BoxDecoration(
                color: c.surface,
                borderRadius: BorderRadius.circular(DiyaSpacing.rLg),
                border: Border.all(color: c.hairline),
                boxShadow: [
                  BoxShadow(
                    color: c.shadow.withValues(alpha: .18),
                    blurRadius: 30,
                    offset: const Offset(0, 12),
                  ),
                ],
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  _MarkdownAnswer(message: message, cursor: _cursor),
                  if (message.sources.isNotEmpty) ...[
                    const SizedBox(height: DiyaSpacing.s3),
                    MonoLabel('Referenced context'),
                    const SizedBox(height: DiyaSpacing.s2),
                    SourceChips(sources: message.sources),
                  ],
                  const SizedBox(height: DiyaSpacing.s2),
                  const Hairline(),
                  _ActionRow(
                    copied: _copied,
                    speaking: widget.speaking,
                    canSpeak: widget.ttsReady,
                    timing: message.timing,
                    streaming: message.streaming,
                    correctionSaved: message.correctionSaved,
                    helpfulFeedbackSaved: message.helpfulFeedbackSaved,
                    onCopy: _copy,
                    onSpeak: widget.onSpeak,
                    onImprove: widget.onImprove,
                    onHelpful: widget.onHelpful,
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _UserCard extends StatelessWidget {
  const _UserCard({required this.message});

  final ChatMessage message;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: DiyaSpacing.s5 + 4),
      child: Align(
        alignment: Alignment.centerRight,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 620),
          child: Container(
            padding: const EdgeInsets.fromLTRB(18, 12, 18, 14),
            decoration: BoxDecoration(
              color: c.bubbleUser,
              borderRadius: BorderRadius.circular(DiyaSpacing.rMd + 4),
              border: Border.all(color: c.hairlineStrong),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                MonoLabel('You', color: c.faint, size: 10),
                const SizedBox(height: DiyaSpacing.s1 + 2),
                SelectableText(
                  message.content,
                  style: TextStyle(color: c.text, fontSize: 16, height: 1.6),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _MarkdownAnswer extends StatelessWidget {
  const _MarkdownAnswer({required this.message, required this.cursor});

  final ChatMessage message;
  final AnimationController cursor;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final style = MarkdownStyleSheet(
      p: TextStyle(color: c.text, fontSize: 15.5, height: 1.75),
      h1: TextStyle(
        color: c.text,
        fontSize: 22,
        fontWeight: FontWeight.w700,
        letterSpacing: -.3,
      ),
      h2: TextStyle(
        color: c.text,
        fontSize: 18,
        fontWeight: FontWeight.w700,
        letterSpacing: -.2,
      ),
      h3: TextStyle(color: c.text, fontSize: 16, fontWeight: FontWeight.w700),
      h4: TextStyle(color: c.text, fontSize: 15, fontWeight: FontWeight.w600),
      h5: TextStyle(color: c.text, fontSize: 14, fontWeight: FontWeight.w600),
      h6: TextStyle(color: c.muted, fontSize: 13, fontWeight: FontWeight.w600),
      listBullet: TextStyle(color: c.teal, fontSize: 15.5),
      listIndent: 20,
      blockSpacing: 10,
      a: TextStyle(color: c.teal, decoration: TextDecoration.none),
      code: DiyaType.code(c.accent)
          .copyWith(backgroundColor: c.codeBg, fontSize: 12.5),
      codeblockDecoration: BoxDecoration(
        color: c.codeBg,
        borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
        border: Border.all(color: c.hairline),
      ),
      codeblockPadding: const EdgeInsets.all(DiyaSpacing.s4),
      blockquoteDecoration: BoxDecoration(
        color: c.surfaceHigh,
        borderRadius: BorderRadius.circular(DiyaSpacing.rSm),
        border: Border(left: BorderSide(color: c.teal, width: 3)),
      ),
      blockquotePadding: const EdgeInsets.fromLTRB(
        DiyaSpacing.s3,
        DiyaSpacing.s2,
        DiyaSpacing.s3,
        DiyaSpacing.s2,
      ),
      blockquote: TextStyle(color: c.muted, fontSize: 15.5, height: 1.65),
      horizontalRuleDecoration: BoxDecoration(
        border: Border(top: BorderSide(color: c.hairline)),
      ),
      tableBorder: TableBorder.all(color: c.hairline),
      tableHead: TextStyle(
        color: c.text,
        fontSize: 13.5,
        fontWeight: FontWeight.w700,
      ),
      tableHeadAlign: TextAlign.left,
      tableCellsPadding: const EdgeInsets.fromLTRB(
        DiyaSpacing.s3,
        6,
        DiyaSpacing.s3,
        6,
      ),
      tableHeadCellsDecoration: BoxDecoration(color: c.surfaceHigh),
      tableBody: TextStyle(color: c.text, fontSize: 14),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        MarkdownBody(
          data: message.content,
          selectable: true,
          styleSheet: style,
        ),
        if (message.streaming)
          AnimatedBuilder(
            animation: cursor,
            builder: (context, child) => Container(
              margin: const EdgeInsets.only(top: 4),
              width: 8,
              height: 15,
              color: c.teal.withValues(alpha: .35 + .55 * cursor.value),
            ),
          ),
      ],
    );
  }
}

class _ActionRow extends StatelessWidget {
  const _ActionRow({
    required this.copied,
    required this.speaking,
    required this.canSpeak,
    required this.streaming,
    required this.correctionSaved,
    required this.helpfulFeedbackSaved,
    required this.timing,
    required this.onCopy,
    required this.onSpeak,
    required this.onImprove,
    required this.onHelpful,
  });

  final bool copied;
  final bool speaking;
  final bool canSpeak;
  final bool streaming;
  final bool correctionSaved;
  final bool helpfulFeedbackSaved;
  final Map<String, dynamic> timing;
  final VoidCallback onCopy;
  final VoidCallback? onSpeak;
  final VoidCallback? onImprove;
  final VoidCallback? onHelpful;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final tokens = timing['tokens'] as num?;
    final seconds = timing['generate_ms'] != null
        ? ((timing['generate_ms'] as num) / 1000).toStringAsFixed(1)
        : null;
    final meta = [
      if (seconds != null && !streaming) '${seconds}s',
      if (tokens != null && !streaming) '$tokens tokens',
    ].join(' · ');
    final speakingEnabled = canSpeak && !streaming;
    final helpfulEnabled =
        onHelpful != null && !streaming && !helpfulFeedbackSaved;
    final improveEnabled = onImprove != null && !streaming && !correctionSaved;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        children: [
          Flexible(
            child: Wrap(
              spacing: 2,
              runSpacing: 2,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                _ActionChip(
                  label: copied ? 'Copied' : 'Copy',
                  icon: copied ? Icons.check_rounded : Icons.copy_rounded,
                  color: copied ? c.success : c.muted,
                  tooltip: copied ? 'Copied' : 'Copy answer',
                  onTap: onCopy,
                ),
                _ActionChip(
                  label: speaking ? 'Stop' : 'Read aloud',
                  icon: speaking ? Icons.stop_rounded : Icons.volume_up_rounded,
                  color: speaking
                      ? c.accent
                      : speakingEnabled
                      ? c.muted
                      : c.faint.withValues(alpha: .55),
                  tooltip: canSpeak
                      ? streaming
                            ? 'Available when the answer finishes'
                            : speaking
                            ? 'Stop speaking'
                            : 'Speak aloud'
                      : 'Voice output unavailable',
                  onTap: speakingEnabled ? onSpeak : null,
                ),
                _ActionChip(
                  label: 'Helpful',
                  icon: helpfulFeedbackSaved
                      ? Icons.thumb_up_alt_rounded
                      : Icons.thumb_up_outlined,
                  color: helpfulFeedbackSaved
                      ? c.success
                      : helpfulEnabled
                      ? c.muted
                      : c.faint.withValues(alpha: .55),
                  tooltip: helpfulFeedbackSaved
                      ? 'Thanks for the feedback'
                      : onHelpful == null
                      ? 'Feedback is unavailable right now'
                      : streaming
                      ? 'Available when the answer finishes'
                      : 'This answer was helpful',
                  onTap: helpfulEnabled ? onHelpful : null,
                ),
                _ActionChip(
                  label: correctionSaved ? 'Taught' : 'Teach',
                  icon: correctionSaved
                      ? Icons.check_circle_outline_rounded
                      : Icons.tune_rounded,
                  color: correctionSaved
                      ? c.success
                      : improveEnabled
                      ? c.muted
                      : c.faint.withValues(alpha: .55),
                  tooltip: correctionSaved
                      ? 'Correction saved'
                      : onImprove == null
                      ? 'Corrections are unavailable right now'
                      : streaming
                      ? 'Available when the answer finishes'
                      : 'Teach Diya to improve future answers',
                  onTap: improveEnabled ? onImprove : null,
                ),
              ],
            ),
          ),
          if (meta.isNotEmpty) ...[
            const SizedBox(width: DiyaSpacing.s2),
            MonoLabel(meta, size: 9.5, letterSpacing: .4, uppercase: false),
          ],
        ],
      ),
    );
  }
}

class _ActionChip extends StatelessWidget {
  const _ActionChip({
    required this.label,
    required this.icon,
    required this.color,
    required this.tooltip,
    required this.onTap,
  });

  final String label;
  final IconData icon;
  final Color color;
  final String tooltip;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Tooltip(
      message: tooltip,
      child: Material(
        color: Colors.transparent,
        shape: const StadiumBorder(),
        child: InkWell(
          customBorder: const StadiumBorder(),
          onTap: onTap,
          hoverColor: c.surfaceHigh,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 7),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(icon, size: 15, color: color),
                const SizedBox(width: 6),
                Text(
                  label,
                  style: TextStyle(
                    color: color,
                    fontSize: 12,
                    fontWeight: FontWeight.w500,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
