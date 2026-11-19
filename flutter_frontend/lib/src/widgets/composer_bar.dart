import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme/diya_tokens.dart';
import 'diya_primitives.dart';

/// The message composer: a floating omnibar with nested actions.
class ComposerBar extends StatefulWidget {
  const ComposerBar({
    required this.controller,
    required this.focusNode,
    required this.busy,
    required this.recording,
    required this.recordingSeconds,
    required this.deepThink,
    required this.deepThinkAvailable,
    required this.savage,
    required this.hacking,
    required this.sttReady,
    required this.ttsReady,
    required this.voiceConversation,
    required this.voiceLanguage,
    required this.supportedVoiceLanguages,
    required this.voiceAutoDetect,
    required this.defaultVoiceLanguage,
    required this.onSend,
    required this.onStop,
    required this.onAttach,
    required this.onMicPressed,
    required this.onVoiceConversationChanged,
    required this.onVoiceLanguageChanged,
    required this.onDeepThinkChanged,
    required this.onSavageChanged,
    required this.onHackingChanged,
    super.key,
  });

  final TextEditingController controller;
  final FocusNode focusNode;
  final bool busy;
  final bool recording;
  final int recordingSeconds;
  final bool deepThink;
  final bool deepThinkAvailable;
  final bool savage;
  final bool hacking;
  final bool sttReady;
  final bool ttsReady;
  final bool voiceConversation;
  final String voiceLanguage;
  final List<String> supportedVoiceLanguages;
  final bool voiceAutoDetect;
  final String defaultVoiceLanguage;
  final VoidCallback onSend;
  final VoidCallback onStop;
  final VoidCallback onAttach;
  final Future<String?> Function(String language) onMicPressed;
  final ValueChanged<bool> onVoiceConversationChanged;
  final ValueChanged<String> onVoiceLanguageChanged;
  final ValueChanged<bool> onDeepThinkChanged;
  final ValueChanged<bool> onSavageChanged;
  final ValueChanged<bool> onHackingChanged;

  @override
  State<ComposerBar> createState() => _ComposerBarState();
}

class _ComposerBarState extends State<ComposerBar> {
  KeyEventResult _onKey(FocusNode node, KeyEvent event) {
    if (event is! KeyDownEvent ||
        event.logicalKey != LogicalKeyboardKey.enter) {
      return KeyEventResult.ignored;
    }
    final mobile =
        defaultTargetPlatform == TargetPlatform.android ||
        defaultTargetPlatform == TargetPlatform.iOS;
    if (mobile || HardwareKeyboard.instance.isShiftPressed) {
      return KeyEventResult.ignored;
    }
    widget.onSend();
    return KeyEventResult.handled;
  }

  Future<void> _mic() async {
    final text = await widget.onMicPressed(widget.voiceLanguage);
    if (text == null || text.isEmpty) return;
    final field = widget.controller;
    final base = field.text;
    final insert = base.trim().isEmpty ? text : '$base $text';
    field.value = TextEditingValue(
      text: insert,
      selection: TextSelection.collapsed(offset: insert.length),
    );
    if (widget.voiceConversation) {
      widget.onSend();
      return;
    }
    widget.focusNode.requestFocus();
  }

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Padding(
      padding: EdgeInsets.fromLTRB(
        DiyaSpacing.s4,
        DiyaSpacing.s2,
        DiyaSpacing.s4,
        DiyaSpacing.s2 + MediaQuery.paddingOf(context).bottom,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          ListenableBuilder(
            listenable: widget.focusNode,
            builder: (context, child) {
              final focused = widget.focusNode.hasFocus;
              return AnimatedContainer(
                duration: const Duration(milliseconds: 160),
                curve: Curves.easeOut,
                decoration: BoxDecoration(
                  color: c.surface,
                  border: Border.all(
                    color: focused
                        ? c.accent.withValues(alpha: .55)
                        : c.hairline,
                  ),
                  borderRadius: BorderRadius.circular(DiyaSpacing.rLg + 4),
                  boxShadow: [
                    BoxShadow(
                      color: c.shadow.withValues(alpha: .38),
                      blurRadius: 36,
                      offset: const Offset(0, 12),
                      spreadRadius: -4,
                    ),
                  ],
                ),
                child: child,
              );
            },
            child: Padding(
              padding: const EdgeInsets.fromLTRB(10, 8, 10, 8),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  LayoutBuilder(
                    builder: (context, constraints) {
                      // Measured against both mode switches: labels need
                      // ~500px and adding the Think pill needs ~600px.
                      final showModeLabels = constraints.maxWidth >= 500;
                      final showThink = constraints.maxWidth >= 600;
                      final tools = <Widget>[
                        _AttachCircle(
                          enabled: !widget.busy,
                          onPressed: widget.onAttach,
                        ),
                        const SizedBox(width: DiyaSpacing.s1),
                        if (widget.sttReady)
                          _SpeechLanguageMenu(
                            value: widget.voiceLanguage,
                            supportedLanguages: widget.supportedVoiceLanguages,
                            autoDetect: widget.voiceAutoDetect,
                            defaultLanguage: widget.defaultVoiceLanguage,
                            onChanged: widget.onVoiceLanguageChanged,
                          )
                        else
                          const _SpeechLanguageMenu.unavailable(),
                        _ComposerIcon(
                          icon: widget.voiceConversation
                              ? Icons.record_voice_over_rounded
                              : Icons.voice_chat_outlined,
                          tooltip: widget.voiceConversation
                              ? 'Turn off voice conversation'
                              : widget.ttsReady
                              ? 'Turn on voice conversation'
                              : 'Voice replies are unavailable',
                          active: widget.voiceConversation,
                          onPressed: widget.busy || !widget.ttsReady
                              ? null
                              : () => widget.onVoiceConversationChanged(
                                  !widget.voiceConversation,
                                ),
                        ),
                        const SizedBox(width: DiyaSpacing.s1),
                        _ModeSwitch(
                          active: widget.savage,
                          showLabel: showModeLabels,
                          icon: Icons.local_fire_department_rounded,
                          label: 'Savage',
                          activeColor: c.warning,
                          semanticsOn: 'Savage mode on',
                          semanticsOff: 'Savage mode off',
                          semanticsHint:
                              'Profanity turns it on until you apologize',
                          tooltipOn: 'Savage mode on. Profanity stays playful '
                              'until you say sorry.',
                          tooltipOff: 'Savage mode off. Swear at Diya to turn '
                              'it on; say sorry to stop.',
                          onChanged: widget.onSavageChanged,
                        ),
                        const SizedBox(width: DiyaSpacing.s1),
                        _ModeSwitch(
                          active: widget.hacking,
                          showLabel: showModeLabels,
                          icon: Icons.bug_report_rounded,
                          label: 'Hacking',
                          activeColor: c.accent,
                          semanticsOn: 'Hacking mode on',
                          semanticsOff: 'Hacking mode off',
                          semanticsHint: 'Hands-on security help for labs and '
                              'systems you own',
                          tooltipOn: 'Hacking mode on. Labs, CTFs, and systems '
                              'you own; permission comes first.',
                          tooltipOff: 'Hacking mode off. Turn on for hands-on '
                              'security tutoring with lab boundaries.',
                          onChanged: widget.onHackingChanged,
                        ),
                        if (showThink) ...[
                          const Spacer(),
                          _ThinkPill(
                            active: widget.deepThink,
                            available: widget.deepThinkAvailable,
                            onChanged: widget.busy || !widget.deepThinkAvailable
                                ? null
                                : widget.onDeepThinkChanged,
                          ),
                        ],
                      ];
                      return Row(children: tools);
                    },
                  ),
                  Padding(
                    padding: const EdgeInsets.fromLTRB(6, 2, 2, 0),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: [
                        Expanded(
                          child: Focus(
                            onKeyEvent: _onKey,
                            child: TextField(
                              controller: widget.controller,
                              focusNode: widget.focusNode,
                              minLines: 1,
                              maxLines: 6,
                              maxLength: 8000,
                              textInputAction: TextInputAction.newline,
                              style: TextStyle(
                                color: c.text,
                                fontSize: 15.5,
                                height: 1.5,
                              ),
                              decoration: InputDecoration(
                                hintText: 'Message Diya…',
                                hintStyle: TextStyle(
                                  color: c.faint,
                                  fontSize: 15,
                                ),
                                counterText: '',
                                filled: false,
                                border: InputBorder.none,
                                enabledBorder: InputBorder.none,
                                focusedBorder: InputBorder.none,
                                isDense: true,
                                contentPadding: const EdgeInsets.symmetric(
                                  horizontal: 8,
                                  vertical: 10,
                                ),
                              ),
                            ),
                          ),
                        ),
                        const SizedBox(width: DiyaSpacing.s1),
                        _MicButton(
                          recording: widget.recording,
                          seconds: widget.recordingSeconds,
                          enabled: widget.sttReady,
                          onPressed: widget.busy || !widget.sttReady
                              ? null
                              : _mic,
                        ),
                        const SizedBox(width: DiyaSpacing.s1),
                        _SendButton(
                          busy: widget.busy,
                          field: widget.controller,
                          onSend: widget.onSend,
                          onStop: widget.onStop,
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: DiyaSpacing.s2),
          LayoutBuilder(
            builder: (context, constraints) => Row(
              children: [
                Icon(Icons.lock_outline_rounded, size: 12, color: c.faint),
                const SizedBox(width: 5),
                Expanded(
                  child: MonoLabel(
                    'Local model and saved data are used first',
                    size: 9.5,
                    letterSpacing: .4,
                    color: c.faint,
                    maxLines: 1,
                  ),
                ),
                if (constraints.maxWidth >= 460)
                  MonoLabel(
                    'Enter to submit',
                    size: 9.5,
                    letterSpacing: .4,
                    color: c.faint,
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _AttachCircle extends StatelessWidget {
  const _AttachCircle({required this.enabled, required this.onPressed});

  final bool enabled;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Tooltip(
      message: 'Attach a file',
      child: Material(
        color: c.surfaceHigh,
        shape: CircleBorder(side: BorderSide(color: c.hairline)),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: enabled ? onPressed : null,
          child: SizedBox.square(
            dimension: 34,
            child: Icon(
              Icons.add_rounded,
              size: 20,
              color: enabled ? c.muted : c.faint.withValues(alpha: .5),
            ),
          ),
        ),
      ),
    );
  }
}

class _ComposerIcon extends StatelessWidget {
  const _ComposerIcon({
    required this.icon,
    required this.tooltip,
    required this.onPressed,
    this.active = false,
  });

  final IconData icon;
  final String tooltip;
  final VoidCallback? onPressed;
  final bool active;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Tooltip(
      message: tooltip,
      child: InkWell(
        borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
        onTap: onPressed,
        child: SizedBox.square(
          dimension: 34,
          child: Icon(
            icon,
            size: 18,
            color: onPressed == null
                ? c.faint.withValues(alpha: .5)
                : active
                ? c.accent
                : c.muted,
          ),
        ),
      ),
    );
  }
}

class _SpeechLanguageMenu extends StatelessWidget {
  const _SpeechLanguageMenu({
    required this.value,
    required this.supportedLanguages,
    required this.autoDetect,
    required this.defaultLanguage,
    required this.onChanged,
  }) : enabled = true;

  const _SpeechLanguageMenu.unavailable()
    : value = 'auto',
      supportedLanguages = const [],
      autoDetect = true,
      defaultLanguage = 'en',
      onChanged = _noop,
      enabled = false;

  static void _noop(String _) {}

  final String value;
  final List<String> supportedLanguages;
  final bool autoDetect;
  final String defaultLanguage;
  final ValueChanged<String> onChanged;
  final bool enabled;

  Widget _pill(BuildContext context, String label) {
    final c = DiyaTokens.of(context);
    return DiyaPill(
      background: c.surfaceHigh,
      padding: const EdgeInsets.fromLTRB(10, 6, 7, 6),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(
            Icons.translate_rounded,
            size: 12,
            color: enabled ? c.faint : c.faint.withValues(alpha: .6),
          ),
          const SizedBox(width: 5),
          Text(
            label,
            style: TextStyle(
              color: enabled ? c.muted : c.faint,
              fontSize: 12,
              fontWeight: FontWeight.w500,
            ),
          ),
          Icon(Icons.expand_more_rounded, size: 13, color: c.faint),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final autoLabel = autoDetect
        ? 'Auto'
        : 'Auto · ${defaultLanguage.toUpperCase()}';
    final label = value == 'auto'
        ? autoLabel
        : value == 'ta'
        ? 'தமிழ்'
        : 'English';
    if (!enabled) {
      return Tooltip(
        message: 'Voice input is unavailable',
        child: Padding(
          padding: const EdgeInsets.only(left: DiyaSpacing.s1),
          child: _pill(context, 'Auto'),
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.only(left: DiyaSpacing.s1),
      child: Semantics(
        label: 'Speech recognition language: $label',
        child: PopupMenuButton<String>(
          tooltip: 'Speech recognition language',
          initialValue: value,
          onSelected: onChanged,
          color: c.surfaceHigh,
          position: PopupMenuPosition.over,
          itemBuilder: (context) => [
            PopupMenuItem(
              value: 'auto',
              child: Text(
                autoDetect
                    ? 'Detect language automatically'
                    : 'Default (${defaultLanguage.toUpperCase()})',
              ),
            ),
            PopupMenuItem(
              value: 'en',
              enabled: supportedLanguages.contains('en'),
              child: const Text('English'),
            ),
            PopupMenuItem(
              value: 'ta',
              enabled: supportedLanguages.contains('ta'),
              child: const Text('தமிழ்'),
            ),
          ],
          child: _pill(context, label),
        ),
      ),
    );
  }
}

class _MicButton extends StatelessWidget {
  const _MicButton({
    required this.recording,
    required this.seconds,
    required this.onPressed,
    this.enabled = true,
  });

  final bool recording;
  final int seconds;
  final VoidCallback? onPressed;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    if (!recording) {
      return Tooltip(
        message: enabled ? 'Speak your question' : 'Voice input is unavailable',
        child: InkWell(
          borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
          onTap: onPressed,
          child: SizedBox.square(
            dimension: 40,
            child: Icon(
              Icons.mic_none_rounded,
              size: 20,
              color: enabled ? c.muted : c.faint.withValues(alpha: .5),
            ),
          ),
        ),
      );
    }
    return TextButton.icon(
      onPressed: onPressed,
      style: TextButton.styleFrom(
        padding: const EdgeInsets.symmetric(horizontal: 10),
        minimumSize: const Size(0, 40),
      ),
      icon: TweenAnimationBuilder(
        tween: Tween(begin: 0.6, end: 1.0),
        duration: const Duration(milliseconds: 700),
        builder: (context, double t, child) => Icon(
          Icons.fiber_manual_record_rounded,
          size: 13,
          color: c.danger.withValues(alpha: t),
        ),
      ),
      label: Text(
        '${seconds}s',
        style: TextStyle(color: c.danger, fontSize: 12),
      ),
    );
  }
}

class _ThinkPill extends StatelessWidget {
  const _ThinkPill({
    required this.active,
    required this.available,
    required this.onChanged,
  });

  final bool active;
  final bool available;
  final ValueChanged<bool>? onChanged;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Semantics(
      button: true,
      toggled: active,
      label: available
          ? 'Think mode, optional and not guaranteed to be correct'
          : 'Extra thinking is not supported by the configured model',
      child: Tooltip(
        message: available
            ? 'Optional extra thinking; this does not guarantee a correct answer.'
            : 'Extra thinking is not supported by the configured model.',
        child: DiyaPill(
          onTap: onChanged == null ? null : () => onChanged!(!active),
          background: active
              ? c.accentBright.withValues(alpha: .1)
              : c.surfaceHigh,
          borderColor: active
              ? c.accentBright.withValues(alpha: .35)
              : c.hairline,
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(
                Icons.auto_awesome_outlined,
                size: 12,
                color: active
                    ? c.accentBright
                    : available
                    ? c.faint
                    : c.faint.withValues(alpha: .5),
              ),
              const SizedBox(width: 5),
              Text(
                'Think',
                style: TextStyle(
                  color: active
                      ? c.accentBright
                      : available
                      ? c.muted
                      : c.faint.withValues(alpha: .6),
                  fontSize: 12,
                  fontWeight: FontWeight.w500,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _ModeSwitch extends StatelessWidget {
  const _ModeSwitch({
    required this.active,
    required this.showLabel,
    required this.icon,
    required this.label,
    required this.activeColor,
    required this.semanticsOn,
    required this.semanticsOff,
    required this.semanticsHint,
    required this.tooltipOn,
    required this.tooltipOff,
    required this.onChanged,
  });

  final bool active;
  final bool showLabel;
  final IconData icon;
  final String label;
  final Color activeColor;
  final String semanticsOn;
  final String semanticsOff;
  final String semanticsHint;
  final String tooltipOn;
  final String tooltipOff;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Semantics(
      toggled: active,
      label: active ? semanticsOn : semanticsOff,
      hint: semanticsHint,
      child: Tooltip(
        message: active ? tooltipOn : tooltipOff,
        child: InkWell(
          borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
          onTap: () => onChanged(!active),
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 160),
            padding: EdgeInsets.fromLTRB(9, 5, showLabel ? 8 : 5, 5),
            decoration: BoxDecoration(
              color: active
                  ? activeColor.withValues(alpha: .1)
                  : c.surfaceHigh,
              borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
              border: Border.all(
                color: active
                    ? activeColor.withValues(alpha: .38)
                    : c.hairline,
              ),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(
                  icon,
                  size: 13,
                  color: active ? activeColor : c.faint,
                ),
                if (showLabel) ...[
                  const SizedBox(width: 5),
                  Text(
                    label,
                    style: TextStyle(
                      color: active ? activeColor : c.muted,
                      fontSize: 12,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ],
                const SizedBox(width: 6),
                AnimatedContainer(
                  duration: const Duration(milliseconds: 160),
                  width: 28,
                  height: 16,
                  decoration: BoxDecoration(
                    color: active
                        ? activeColor.withValues(alpha: .45)
                        : c.border,
                    borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
                  ),
                  child: AnimatedAlign(
                    duration: const Duration(milliseconds: 160),
                    curve: Curves.easeOut,
                    alignment: active
                        ? Alignment.centerRight
                        : Alignment.centerLeft,
                    child: Container(
                      width: 12,
                      height: 12,
                      margin: const EdgeInsets.symmetric(horizontal: 2),
                      decoration: BoxDecoration(
                        color: active ? activeColor : c.faint,
                        shape: BoxShape.circle,
                      ),
                    ),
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

class _SendButton extends StatelessWidget {
  const _SendButton({
    required this.busy,
    required this.field,
    required this.onSend,
    required this.onStop,
  });

  final bool busy;
  final TextEditingController field;
  final VoidCallback onSend;
  final VoidCallback onStop;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    if (busy) {
      return Tooltip(
        message: 'Stop answering',
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: onStop,
          child: Container(
            width: 40,
            height: 40,
            decoration: BoxDecoration(
              color: c.dangerBg,
              shape: BoxShape.circle,
              border: Border.all(color: c.danger.withValues(alpha: .4)),
            ),
            child: Icon(Icons.stop_rounded, size: 18, color: c.danger),
          ),
        ),
      );
    }
    return ValueListenableBuilder(
      valueListenable: field,
      builder: (context, value, child) {
        final hasText = value.text.trim().isNotEmpty;
        return Tooltip(
          message: 'Send',
          child: InkWell(
            customBorder: const CircleBorder(),
            onTap: hasText ? onSend : null,
            child: AnimatedContainer(
              duration: const Duration(milliseconds: 160),
              width: 40,
              height: 40,
              decoration: BoxDecoration(
                color: hasText ? c.accent : c.surfaceHigh,
                shape: BoxShape.circle,
                border: Border.all(color: hasText ? c.accent : c.hairline),
                boxShadow: hasText
                    ? [
                        BoxShadow(
                          color: c.accent.withValues(alpha: .28),
                          blurRadius: 14,
                          spreadRadius: 1,
                        ),
                      ]
                    : null,
              ),
              child: Icon(
                Icons.arrow_upward_rounded,
                size: 18,
                color: hasText ? c.onAccent : c.faint,
              ),
            ),
          ),
        );
      },
    );
  }
}
