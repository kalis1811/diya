import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme/diya_tokens.dart';

/// The message composer: autogrow input, attach, mic, deep-think, send/stop.
class ComposerBar extends StatefulWidget {
  const ComposerBar({
    required this.controller,
    required this.focusNode,
    required this.busy,
    required this.recording,
    required this.recordingSeconds,
    required this.deepThink,
    required this.deepThinkAvailable,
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
    super.key,
  });

  final TextEditingController controller;
  final FocusNode focusNode;
  final bool busy;
  final bool recording;
  final int recordingSeconds;
  final bool deepThink;
  final bool deepThinkAvailable;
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
        DiyaSpacing.s3 + MediaQuery.paddingOf(context).bottom,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            decoration: BoxDecoration(
              color: c.surface,
              border: Border.all(color: c.border),
              borderRadius: BorderRadius.circular(DiyaSpacing.rLg),
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(
                    DiyaSpacing.s4,
                    DiyaSpacing.s2,
                    DiyaSpacing.s4,
                    0,
                  ),
                  child: Focus(
                    onKeyEvent: _onKey,
                    child: TextField(
                      controller: widget.controller,
                      focusNode: widget.focusNode,
                      minLines: 1,
                      maxLines: 6,
                      maxLength: 8000,
                      textInputAction: TextInputAction.newline,
                      decoration: const InputDecoration(
                        hintText: 'Ask Diya anything…',
                        counterText: '',
                        border: InputBorder.none,
                        enabledBorder: InputBorder.none,
                        focusedBorder: InputBorder.none,
                        filled: false,
                        contentPadding: EdgeInsets.symmetric(
                          vertical: DiyaSpacing.s2 + 2,
                        ),
                      ),
                    ),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(
                    DiyaSpacing.s2,
                    0,
                    DiyaSpacing.s2,
                    DiyaSpacing.s2,
                  ),
                  child: LayoutBuilder(
                    builder: (context, constraints) {
                      final tools = <Widget>[
                        IconButton(
                          tooltip: 'Read a file',
                          onPressed: widget.busy ? null : widget.onAttach,
                          icon: Icon(
                            Icons.add_circle_outline_rounded,
                            size: 20,
                            color: widget.busy ? c.faint : c.muted,
                          ),
                        ),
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
                        IconButton(
                          tooltip: widget.voiceConversation
                              ? 'Turn off voice conversation'
                              : widget.ttsReady
                              ? 'Turn on voice conversation'
                              : 'Voice replies are unavailable',
                          onPressed: widget.busy || !widget.ttsReady
                              ? null
                              : () => widget.onVoiceConversationChanged(
                                  !widget.voiceConversation,
                                ),
                          icon: Icon(
                            widget.voiceConversation
                                ? Icons.record_voice_over_rounded
                                : Icons.voice_chat_outlined,
                            size: 20,
                            color: !widget.ttsReady
                                ? c.faint
                                : widget.voiceConversation
                                ? c.accent
                                : c.muted,
                          ),
                        ),
                        _MicButton(
                          recording: widget.recording,
                          seconds: widget.recordingSeconds,
                          enabled: widget.sttReady,
                          onPressed: widget.busy || !widget.sttReady
                              ? null
                              : _mic,
                        ),
                      ];
                      final send = Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Tooltip(
                            message: widget.deepThinkAvailable
                                ? 'Optional extra thinking; this does not guarantee a correct answer.'
                                : 'Extra thinking is not supported by this configured model.',
                            child: _ThinkToggle(
                              active: widget.deepThink,
                              available: widget.deepThinkAvailable,
                              onChanged:
                                  widget.busy || !widget.deepThinkAvailable
                                  ? null
                                  : widget.onDeepThinkChanged,
                            ),
                          ),
                          const SizedBox(width: DiyaSpacing.s2),
                          _SendButton(
                            busy: widget.busy,
                            field: widget.controller,
                            onSend: widget.onSend,
                            onStop: widget.onStop,
                          ),
                        ],
                      );
                      if (constraints.maxWidth < 460) {
                        return Row(
                          children: [
                            Expanded(
                              child: SingleChildScrollView(
                                scrollDirection: Axis.horizontal,
                                child: Row(children: tools),
                              ),
                            ),
                            send,
                          ],
                        );
                      }
                      return Row(children: [...tools, const Spacer(), send]);
                    },
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: DiyaSpacing.s2),
          Text(
            'Diya can make mistakes. Check important details.',
            style: TextStyle(color: c.faint, fontSize: 12),
          ),
        ],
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
    return Container(
      padding: const EdgeInsets.symmetric(
        horizontal: DiyaSpacing.s3,
        vertical: 6,
      ),
      decoration: ShapeDecoration(
        color: c.surfaceHigh,
        shape: StadiumBorder(side: BorderSide(color: c.border)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(
            Icons.translate_rounded,
            size: 13,
            color: enabled ? c.faint : c.faint.withValues(alpha: .6),
          ),
          const SizedBox(width: 5),
          Text(
            label,
            style: TextStyle(
              color: enabled ? c.muted : c.faint,
              fontSize: 13,
              fontWeight: FontWeight.w600,
            ),
          ),
          Icon(Icons.expand_more_rounded, size: 14, color: c.faint),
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
        child: _pill(context, 'Auto'),
      );
    }
    return Semantics(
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
      return IconButton(
        tooltip: enabled ? 'Speak your question' : 'Voice input is unavailable',
        onPressed: onPressed,
        icon: Icon(
          Icons.mic_none_rounded,
          size: 20,
          color: enabled ? c.muted : c.faint,
        ),
      );
    }
    return TextButton.icon(
      onPressed: onPressed,
      icon: TweenAnimationBuilder(
        tween: Tween(begin: 0.6, end: 1.0),
        duration: const Duration(milliseconds: 700),
        builder: (context, double t, child) => Icon(
          Icons.fiber_manual_record_rounded,
          size: 14,
          color: c.danger.withValues(alpha: t),
        ),
      ),
      label: Text(
        '${seconds}s · tap to stop',
        style: TextStyle(color: c.danger, fontSize: 13),
      ),
    );
  }
}

class _ThinkToggle extends StatelessWidget {
  const _ThinkToggle({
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
      child: Material(
        color: active ? c.accentSoft : Colors.transparent,
        shape: StadiumBorder(
          side: BorderSide(color: active ? c.accent : c.border),
        ),
        child: InkWell(
          customBorder: const StadiumBorder(),
          onTap: onChanged == null ? null : () => onChanged!(!active),
          child: Padding(
            padding: const EdgeInsets.symmetric(
              horizontal: DiyaSpacing.s3,
              vertical: 6,
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(
                  Icons.auto_awesome_outlined,
                  size: 13,
                  color: active ? c.accent : c.faint,
                ),
                const SizedBox(width: 5),
                Text(
                  'Think',
                  style: TextStyle(
                    color: active ? c.accent : c.muted,
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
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
      return IconButton.filled(
        tooltip: 'Stop answering',
        onPressed: onStop,
        style: IconButton.styleFrom(backgroundColor: c.danger),
        icon: const Icon(Icons.stop_rounded, size: 18),
      );
    }
    return ValueListenableBuilder(
      valueListenable: field,
      builder: (context, value, child) {
        final hasText = value.text.trim().isNotEmpty;
        return IconButton.filled(
          tooltip: 'Send',
          onPressed: hasText ? onSend : null,
          style: IconButton.styleFrom(
            backgroundColor: c.teal,
            disabledBackgroundColor: c.border.withValues(alpha: .4),
          ),
          icon: Icon(
            Icons.arrow_upward_rounded,
            size: 18,
            color: hasText ? c.canvas : c.faint,
          ),
        );
      },
    );
  }
}
