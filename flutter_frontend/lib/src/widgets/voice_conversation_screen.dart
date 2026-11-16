import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import '../state/voice_controller.dart';
import '../theme/diya_tokens.dart';

/// Immersive voice surface: a warm lamp orb, live status, and a compact
/// composer. Every color comes from the Diya tokens so both themes work.
class VoiceConversationScreen extends StatefulWidget {
  const VoiceConversationScreen({
    required this.voice,
    required this.chat,
    required this.language,
    required this.supportedLanguages,
    required this.autoDetect,
    required this.defaultLanguage,
    required this.onLanguageChanged,
    required this.onClose,
    super.key,
  });

  final VoiceController voice;
  final ChatController chat;
  final String language;
  final List<String> supportedLanguages;
  final bool autoDetect;
  final String defaultLanguage;
  final ValueChanged<String> onLanguageChanged;
  final VoidCallback onClose;

  @override
  State<VoiceConversationScreen> createState() =>
      _VoiceConversationScreenState();
}

class _VoiceConversationScreenState extends State<VoiceConversationScreen>
    with SingleTickerProviderStateMixin {
  late final AnimationController _motion = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 2400),
  )..repeat(reverse: true);
  final _text = TextEditingController();
  final _textFocus = FocusNode();

  @override
  void initState() {
    super.initState();
    widget.voice.addListener(_refresh);
    widget.chat.addListener(_refresh);
  }

  @override
  void dispose() {
    widget.voice.removeListener(_refresh);
    widget.chat.removeListener(_refresh);
    _motion.dispose();
    _text.dispose();
    _textFocus.dispose();
    super.dispose();
  }

  void _refresh() {
    if (mounted) setState(() {});
  }

  String get _status {
    if (widget.voice.recording) return 'Listening';
    if (widget.voice.speaking) return 'Diya is speaking';
    if (widget.chat.busy) return 'Thinking';
    if (widget.voice.transcribing) return 'Transcribing';
    if (widget.voice.error != null) return widget.voice.error!;
    return 'Ask Diya anything';
  }

  Future<void> _toggleMic() async {
    final transcript = await widget.voice.toggleRecording(
      language: widget.language,
    );
    if (!mounted || transcript == null || transcript.trim().isEmpty) return;
    widget.chat.send(transcript.trim());
  }

  void _sendText() {
    final message = _text.text.trim();
    if (message.isEmpty || widget.chat.busy) return;
    _text.clear();
    widget.chat.send(message);
  }

  Future<void> _showSettings() async {
    final c = DiyaTokens.of(context);
    final selected = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (context) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(
            DiyaSpacing.s5,
            DiyaSpacing.s2,
            DiyaSpacing.s5,
            DiyaSpacing.s5,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Voice language',
                style: TextStyle(color: c.text, fontSize: 20),
              ),
              const SizedBox(height: DiyaSpacing.s3),
              for (final item in <(String, String)>[
                (
                  'auto',
                  widget.autoDetect
                      ? 'Auto detect'
                      : 'Default (${widget.defaultLanguage.toUpperCase()})',
                ),
                ('en', 'English'),
                ('ta', 'தமிழ்'),
              ])
                if (item.$1 == 'auto' ||
                    widget.supportedLanguages.contains(item.$1))
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text(item.$2, style: TextStyle(color: c.text)),
                    trailing: widget.language == item.$1
                        ? Icon(Icons.check_rounded, color: c.accent)
                        : null,
                    onTap: () => Navigator.pop(context, item.$1),
                  ),
            ],
          ),
        ),
      ),
    );
    if (selected != null) widget.onLanguageChanged(selected);
  }

  Future<void> _showVoiceMenu() async {
    final c = DiyaTokens.of(context);
    await showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (context) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(
            DiyaSpacing.s5,
            DiyaSpacing.s2,
            DiyaSpacing.s5,
            DiyaSpacing.s5,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Voice conversation',
                style: TextStyle(color: c.text, fontSize: 20),
              ),
              const SizedBox(height: DiyaSpacing.s2),
              Text(
                'Tap the microphone to record a turn. Diya sends it after you '
                'stop recording and reads the reply aloud.',
                style: TextStyle(color: c.muted, height: 1.4),
              ),
              const SizedBox(height: DiyaSpacing.s3),
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: Icon(Icons.arrow_back_rounded, color: c.text),
                title: Text('Return to chat', style: TextStyle(color: c.text)),
                onTap: () async {
                  Navigator.pop(context);
                  await _close();
                },
              ),
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _close() async {
    if (widget.voice.recording) await widget.voice.cancelRecording();
    await widget.voice.stopSpeaking();
    widget.onClose();
  }

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final media = MediaQuery.of(context);
    final availableHeight = media.size.height - media.viewInsets.bottom;
    final orbSize = math
        .min(media.size.width * .52, availableHeight * .34)
        .clamp(150.0, 280.0)
        .toDouble();
    final reduceMotion = media.disableAnimations;
    final isActive =
        widget.voice.recording ||
        widget.voice.transcribing ||
        widget.voice.speaking ||
        widget.chat.busy;

    return Scaffold(
      backgroundColor: c.canvas,
      body: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(
                DiyaSpacing.s5,
                DiyaSpacing.s4,
                DiyaSpacing.s5,
                DiyaSpacing.s2,
              ),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  _RoundControl(
                    icon: Icons.menu,
                    label: 'Voice options',
                    onPressed: _showVoiceMenu,
                  ),
                  _RoundControl(
                    icon: Icons.tune_rounded,
                    label: 'Voice settings',
                    onPressed: _showSettings,
                  ),
                ],
              ),
            ),
            Expanded(
              child: Column(
                children: [
                  const Spacer(),
                  AnimatedBuilder(
                    animation: _motion,
                    builder: (context, child) {
                      final pulse = isActive && !reduceMotion
                          ? 1 + _motion.value * .025
                          : 1.0;
                      return Transform.scale(scale: pulse, child: child);
                    },
                    child: _VoiceOrb(size: orbSize, active: isActive),
                  ),
                  const SizedBox(height: DiyaSpacing.s6),
                  Semantics(
                    liveRegion: true,
                    child: AnimatedSwitcher(
                      duration: const Duration(milliseconds: 180),
                      child: Text(
                        _status,
                        key: ValueKey(_status),
                        semanticsLabel: _status,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        textAlign: TextAlign.center,
                        style: TextStyle(
                          color: c.text,
                          fontSize: 17,
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                    ),
                  ),
                  const Spacer(),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(
                DiyaSpacing.s5,
                DiyaSpacing.s3,
                DiyaSpacing.s5,
                DiyaSpacing.s4,
              ),
              child: Row(
                children: [
                  Expanded(
                    child: Container(
                      height: 58,
                      decoration: BoxDecoration(
                        color: c.surface,
                        borderRadius: BorderRadius.circular(29),
                        border: Border.all(color: c.border),
                      ),
                      child: Row(
                        children: [
                          IconButton(
                            tooltip: 'Type a message',
                            onPressed: () => _textFocus.requestFocus(),
                            icon: Icon(
                              Icons.add_rounded,
                              color: c.muted,
                              size: 27,
                            ),
                          ),
                          Expanded(
                            child: TextField(
                              controller: _text,
                              focusNode: _textFocus,
                              style: TextStyle(color: c.text),
                              textInputAction: TextInputAction.send,
                              onSubmitted: (_) => _sendText(),
                              decoration: InputDecoration(
                                hintText: 'Message Diya',
                                hintStyle: TextStyle(color: c.faint),
                                border: InputBorder.none,
                                isDense: true,
                              ),
                            ),
                          ),
                          Padding(
                            padding: const EdgeInsets.only(right: 6),
                            child: ValueListenableBuilder<TextEditingValue>(
                              valueListenable: _text,
                              builder: (context, value, child) {
                                final ready =
                                    value.text.trim().isNotEmpty &&
                                    !widget.chat.busy;
                                return Tooltip(
                                  message: widget.chat.busy
                                      ? 'Wait for the current answer'
                                      : ready
                                      ? 'Send message'
                                      : 'Type a message first',
                                  child: SizedBox.square(
                                    dimension: 42,
                                    child: IconButton.filled(
                                      onPressed: ready ? _sendText : null,
                                      style: IconButton.styleFrom(
                                        backgroundColor: ready
                                            ? c.teal
                                            : c.surfaceHigh,
                                        disabledBackgroundColor: c.surfaceHigh,
                                        foregroundColor: ready
                                            ? c.canvas
                                            : c.faint,
                                        disabledForegroundColor: c.faint,
                                      ),
                                      icon: const Icon(
                                        Icons.arrow_upward_rounded,
                                        size: 19,
                                      ),
                                    ),
                                  ),
                                );
                              },
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(width: DiyaSpacing.s2 + 2),
                  _RoundControl(
                    icon: widget.voice.recording ? Icons.mic : Icons.mic_none,
                    label: widget.voice.recording
                        ? 'Stop listening'
                        : 'Start listening',
                    onPressed:
                        widget.chat.busy ||
                            widget.voice.transcribing ||
                            widget.voice.speaking
                        ? null
                        : _toggleMic,
                    diameter: 58,
                    fill: widget.voice.recording ? c.danger : c.surfaceHigh,
                    foreground: widget.voice.recording ? Colors.white : c.text,
                  ),
                  const SizedBox(width: DiyaSpacing.s2 + 2),
                  _RoundControl(
                    icon: Icons.close_rounded,
                    label: 'Close voice conversation',
                    onPressed: _close,
                    diameter: 58,
                    fill: c.accent,
                    foreground: c.onAccent,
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

/// A warm lamp orb: amber core, glowing halo, soft light streak.
class _VoiceOrb extends StatelessWidget {
  const _VoiceOrb({required this.size, required this.active});

  final double size;
  final bool active;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Container(
      width: size,
      height: size,
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: RadialGradient(
          center: const Alignment(-.25, -.4),
          radius: .95,
          colors: [
            c.accentBright,
            c.accent,
            Color.lerp(c.accent, c.navBg, .55)!,
          ],
          stops: const [0, .55, 1],
        ),
        boxShadow: [
          BoxShadow(
            color: c.accent.withValues(alpha: active ? .38 : .22),
            blurRadius: active ? 64 : 42,
            spreadRadius: 3,
          ),
        ],
      ),
      child: Stack(
        children: [
          Positioned(
            left: -size * .18,
            top: size * .37,
            child: ImageFiltered(
              imageFilter: ui.ImageFilter.blur(sigmaX: 18, sigmaY: 18),
              child: Transform.rotate(
                angle: -.35,
                child: Container(
                  width: size * 1.4,
                  height: size * .19,
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(size),
                    gradient: const LinearGradient(
                      colors: [
                        Color(0x00FFFBEF),
                        Color(0xFFFFF6E4),
                        Color(0xAFFFFBEF),
                        Color(0x00FFFBEF),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
          Positioned(
            top: size * .13,
            right: size * .12,
            child: Container(
              width: size * .11,
              height: size * .07,
              decoration: BoxDecoration(
                color: const Color(0x77FFFDF7),
                borderRadius: BorderRadius.circular(size),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _RoundControl extends StatelessWidget {
  const _RoundControl({
    required this.icon,
    required this.label,
    required this.onPressed,
    this.diameter = 64,
    this.fill,
    this.foreground,
  });

  final IconData icon;
  final String label;
  final VoidCallback? onPressed;
  final double diameter;
  final Color? fill;
  final Color? foreground;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final fillColor = fill ?? c.surfaceHigh;
    final foregroundColor = foreground ?? c.text;
    return Semantics(
      button: true,
      label: label,
      child: SizedBox.square(
        dimension: diameter,
        child: IconButton(
          tooltip: label,
          onPressed: onPressed,
          style: IconButton.styleFrom(
            backgroundColor: fillColor,
            foregroundColor: foregroundColor,
            disabledForegroundColor: c.faint,
            disabledBackgroundColor: fillColor.withValues(alpha: .5),
            shape: const CircleBorder(),
          ),
          icon: Icon(
            icon,
            size: diameter > 60 ? 27 : 25,
            color: onPressed == null ? c.faint : foregroundColor,
          ),
        ),
      ),
    );
  }
}
