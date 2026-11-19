import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../state/chat_controller.dart';
import '../state/voice_controller.dart';
import '../theme/diya_tokens.dart';
import 'diya_primitives.dart';

/// Immersive voice surface: a ringed lamp orb, live activity strip, the
/// current transcript, and a compact composer. Every color comes from the
/// Diya tokens so both themes work.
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
    duration: const Duration(milliseconds: 3200),
  )..repeat();
  final _text = TextEditingController();
  final _textFocus = FocusNode();
  final _screenFocus = FocusNode(debugLabel: 'voice-screen');
  bool _composerFocused = false;

  @override
  void initState() {
    super.initState();
    widget.voice.addListener(_refresh);
    widget.chat.addListener(_refresh);
    _textFocus.addListener(_onComposerFocusChanged);
  }

  @override
  void dispose() {
    widget.voice.removeListener(_refresh);
    widget.chat.removeListener(_refresh);
    _textFocus.removeListener(_onComposerFocusChanged);
    if (widget.voice.liveActive) unawaited(widget.voice.stopLiveSession());
    if (widget.voice.recording) unawaited(widget.voice.cancelRecording());
    _motion.dispose();
    _text.dispose();
    _textFocus.dispose();
    _screenFocus.dispose();
    super.dispose();
  }

  void _refresh() {
    if (mounted) setState(() {});
  }

  void _onComposerFocusChanged() {
    final focused = _textFocus.hasFocus;
    if (focused == _composerFocused) return;
    setState(() => _composerFocused = focused);
    // Keep keyboard shortcuts alive: an unfocused composer leaves the primary
    // focus on the route scope, where the space binding would never fire.
    if (!focused) _screenFocus.requestFocus();
  }

  Future<void> _startSession() {
    return widget.voice.startLiveSession(
      language: widget.language,
      conversationId: widget.chat.mongoReady
          ? widget.chat.conversationId
          : null,
      savage: widget.chat.savageActive ? true : null,
      hacking: widget.chat.hackingActive ? true : null,
    );
  }

  Future<void> _setHandsFree(bool enabled) async {
    await widget.voice.setHandsFree(enabled);
    if (enabled && !widget.voice.liveActive && !widget.voice.liveConnecting) {
      await _startSession();
    }
  }

  bool get _isActive =>
      widget.voice.liveActive ||
      widget.voice.liveConnecting ||
      widget.voice.speaking ||
      widget.chat.busy;

  String get _stateWord {
    if (!widget.voice.liveActive) {
      if (widget.voice.liveConnecting) return 'Connecting';
      return widget.voice.error != null ? 'Needs attention' : 'Voice ready';
    }
    switch (widget.voice.liveState) {
      case 'wake_listening':
        return 'Say “Hey Diya”';
      case 'listening':
        return 'Listening';
      case 'thinking':
        return 'Thinking';
      case 'speaking':
        return 'Speaking';
      case 'idle':
        return widget.voice.handsFree ? 'Listening' : 'Tap to speak';
      default:
        return 'Voice';
    }
  }

  String get _hint {
    if (widget.voice.partial.isNotEmpty) return widget.voice.partial;
    if (widget.voice.liveConnecting) return 'Opening a private voice session';
    if (!widget.voice.liveActive) {
      if (widget.voice.error != null) return widget.voice.error!;
      return 'Tap the orb to start a voice session';
    }
    if (_composerFocused) {
      return 'Type a message · Enter sends · Esc returns to chat';
    }
    switch (widget.voice.liveState) {
      case 'wake_listening':
        return 'Say “Hey Diya” or tap the orb to talk';
      case 'listening':
        return 'Speak now · pause to finish your turn';
      case 'thinking':
        return 'Diya is working on your answer';
      case 'speaking':
        return 'Talk over Diya or tap to interrupt';
      default:
        return widget.voice.handsFree
            ? 'Keep talking; Diya stays hands-free'
            : 'Tap the orb to speak again';
    }
  }

  Future<void> _toggleSession() async {
    if (!widget.voice.liveActive) {
      await _startSession();
      return;
    }
    await widget.voice.stopLiveSession();
  }

  Future<void> _interrupt() async {
    await widget.voice.interruptLive();
    widget.chat.stop();
  }

  Future<void> _onOrbTap() async {
    if (!widget.voice.liveActive) {
      await _startSession();
      return;
    }
    switch (widget.voice.liveState) {
      case 'speaking':
      case 'thinking':
        await _interrupt();
      case 'listening':
        widget.voice.sendStop();
      default:
        widget.voice.sendListen();
    }
  }

  void _sendText() {
    final message = _text.text.trim();
    if (message.isEmpty || widget.chat.busy) return;
    _text.clear();
    if (widget.voice.recording) unawaited(widget.voice.cancelRecording());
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
                style: Theme.of(context).textTheme.headlineSmall,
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

  Future<void> _close() async {
    if (widget.voice.recording) await widget.voice.cancelRecording();
    await widget.voice.stopLiveSession();
    widget.onClose();
  }

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final media = MediaQuery.of(context);
    final availableHeight = media.size.height - media.viewInsets.bottom;
    final orbSize = math
        .min(media.size.width * .4, availableHeight * .30)
        .clamp(148.0, 236.0)
        .toDouble();
    final reduceMotion = media.disableAnimations;
    final transcript = widget.chat.messages
        .where((m) => m.content.trim().isNotEmpty)
        .toList();

    return CallbackShortcuts(
      bindings: {
        // Space must reach the composer while it is focused, otherwise the
        // shortcut consumes it and no space can be typed.
        if (!_composerFocused)
          const SingleActivator(LogicalKeyboardKey.space): () {
            if (widget.voice.speaking ||
                widget.voice.liveState == 'thinking') {
              unawaited(_interrupt());
            }
          },
        const SingleActivator(LogicalKeyboardKey.escape): () {
          unawaited(_close());
        },
      },
      child: Focus(
        focusNode: _screenFocus,
        autofocus: true,
        child: Scaffold(
          backgroundColor: c.canvas,
          body: Stack(
            children: [
              Positioned.fill(child: _VoiceBackdrop(active: _isActive)),
              SafeArea(
                child: Column(
                  children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(
                        DiyaSpacing.s3,
                        DiyaSpacing.s2,
                        DiyaSpacing.s4,
                        DiyaSpacing.s1,
                      ),
                      child: Row(
                        children: [
                          _RoundControl(
                            icon: Icons.arrow_back_rounded,
                            label: 'Return to chat (Esc)',
                            onPressed: _close,
                          ),
                          const SizedBox(width: DiyaSpacing.s3),
                          MonoLabel('Voice mode', color: c.muted),
                          const SizedBox(width: DiyaSpacing.s2),
                          Expanded(
                            child: Wrap(
                              alignment: WrapAlignment.end,
                              spacing: DiyaSpacing.s2,
                              runSpacing: 6,
                              children: [
                                if (widget.voice.wakeAvailable)
                                  _WakeToggle(
                                    enabled: widget.voice.wakeEnabled,
                                    onChanged: (value) => unawaited(
                                      widget.voice.setWake(value),
                                    ),
                                  ),
                                _HandsFreeToggle(
                                  enabled: widget.voice.handsFree,
                                  onChanged: (value) =>
                                      unawaited(_setHandsFree(value)),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(width: DiyaSpacing.s2),
                          _RoundControl(
                            icon: Icons.translate_rounded,
                            label: 'Voice language',
                            onPressed: _showSettings,
                            diameter: 40,
                          ),
                        ],
                      ),
                    ),
                    Expanded(
                      child: Column(
                        children: [
                          const Spacer(),
                          GestureDetector(
                            onTap: _onOrbTap,
                            child: AnimatedBuilder(
                              animation: _motion,
                              builder: (context, child) => Transform.scale(
                                scale: _isActive && !reduceMotion
                                    ? 1 + _motion.value * .012
                                    : 1,
                                child: child,
                              ),
                              child: _RingOrb(
                                size: orbSize,
                                active: _isActive,
                                speaking: widget.voice.speaking,
                                label: _stateWord,
                                motion: _motion,
                                reduceMotion: reduceMotion,
                              ),
                            ),
                          ),
                          const SizedBox(height: DiyaSpacing.s5),
                          AnimatedSwitcher(
                            duration: const Duration(milliseconds: 180),
                            child: DiyaPill(
                              key: ValueKey(_stateWord),
                              padding: const EdgeInsets.symmetric(
                                horizontal: 14,
                                vertical: 8,
                              ),
                              child: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  StatusDot(
                                    color: _isActive ? c.accentBright : c.teal,
                                    glow: _isActive,
                                  ),
                                  const SizedBox(width: 8),
                                  Text(
                                    _stateWord,
                                    semanticsLabel: _stateWord,
                                    style: TextStyle(
                                      color: c.text,
                                      fontSize: 14,
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                  if (widget.voice.recording) ...[
                                    const SizedBox(width: 8),
                                    MonoLabel(
                                      '${widget.voice.recordingSeconds}s',
                                      color: c.accentBright,
                                    ),
                                  ],
                                ],
                              ),
                            ),
                          ),
                          const SizedBox(height: DiyaSpacing.s2),
                          Padding(
                            padding: const EdgeInsets.symmetric(
                              horizontal: DiyaSpacing.s5,
                            ),
                            child: Text(
                              _hint,
                              maxLines: 3,
                              overflow: TextOverflow.ellipsis,
                              textAlign: TextAlign.center,
                              style: TextStyle(
                                fontFamily: DiyaType.mono,
                                color: c.faint,
                                fontSize: 11,
                                height: 1.4,
                                letterSpacing: .2,
                              ),
                            ),
                          ),
                          if (transcript.isNotEmpty) ...[
                            const SizedBox(height: DiyaSpacing.s4),
                            Flexible(
                              flex: 4,
                              child: Padding(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: DiyaSpacing.s5,
                                ),
                                child: _VoiceTranscript(
                                  messages: transcript,
                                  maxWidth: DiyaSpacing.contentMax,
                                ),
                              ),
                            ),
                          ],
                          const Spacer(),
                        ],
                      ),
                    ),
                    _ActivityStrip(
                      active: _isActive,
                      motion: _motion,
                      reduceMotion: reduceMotion,
                      label: _stateWord,
                    ),
                    Padding(
                      padding: const EdgeInsets.fromLTRB(
                        DiyaSpacing.s4,
                        DiyaSpacing.s2,
                        DiyaSpacing.s4,
                        DiyaSpacing.s4,
                      ),
                      child: Row(
                        children: [
                          Expanded(
                            child: Container(
                              height: 56,
                              decoration: BoxDecoration(
                                color: c.surface,
                                borderRadius: BorderRadius.circular(28),
                                border: Border.all(color: c.hairlineStrong),
                              ),
                              child: Row(
                                children: [
                                  const SizedBox(width: DiyaSpacing.s3),
                                  Expanded(
                                    child: TextField(
                                      controller: _text,
                                      focusNode: _textFocus,
                                      style: TextStyle(
                                        color: c.text,
                                        fontSize: 15,
                                      ),
                                      textInputAction: TextInputAction.send,
                                      onSubmitted: (_) => _sendText(),
                                      decoration: InputDecoration(
                                        hintText: 'Message Diya…',
                                        hintStyle: TextStyle(color: c.faint),
                                        border: InputBorder.none,
                                        enabledBorder: InputBorder.none,
                                        focusedBorder: InputBorder.none,
                                        filled: false,
                                        isDense: true,
                                        contentPadding:
                                            const EdgeInsets.symmetric(
                                              vertical: 8,
                                            ),
                                      ),
                                    ),
                                  ),
                                  ValueListenableBuilder<TextEditingValue>(
                                    valueListenable: _text,
                                    builder: (context, value, child) {
                                      final ready =
                                          value.text.trim().isNotEmpty &&
                                          !widget.chat.busy;
                                      return Padding(
                                        padding: const EdgeInsets.only(
                                          right: 6,
                                        ),
                                        child: Tooltip(
                                          message: widget.chat.busy
                                              ? 'Wait for the current answer'
                                              : ready
                                              ? 'Send message'
                                              : 'Type a message first',
                                          child: SizedBox.square(
                                            dimension: 42,
                                            child: IconButton.filled(
                                              onPressed: ready
                                                  ? _sendText
                                                  : null,
                                              style: IconButton.styleFrom(
                                                backgroundColor: ready
                                                    ? c.accent
                                                    : c.surfaceHigh,
                                                disabledBackgroundColor:
                                                    c.surfaceHigh,
                                                foregroundColor: c.onAccent,
                                                disabledForegroundColor:
                                                    c.faint,
                                                shape: const CircleBorder(),
                                              ),
                                              icon: const Icon(
                                                Icons.arrow_upward_rounded,
                                                size: 19,
                                              ),
                                            ),
                                          ),
                                        ),
                                      );
                                    },
                                  ),
                                ],
                              ),
                            ),
                          ),
                          const SizedBox(width: DiyaSpacing.s3),
                          _RoundControl(
                            icon: widget.voice.liveActive
                                ? Icons.close_rounded
                                : Icons.mic_none_rounded,
                            label: widget.voice.liveActive
                                ? 'End voice session'
                                : 'Start voice session',
                            onPressed: widget.voice.liveConnecting
                                ? null
                                : _toggleSession,
                            diameter: 56,
                            fill: widget.voice.liveActive
                                ? c.accent
                                : c.surfaceHigh,
                            foreground: widget.voice.liveActive
                                ? c.onAccent
                                : c.text,
                          ),
                          if (widget.voice.speaking) ...[
                            const SizedBox(width: DiyaSpacing.s2),
                            _InterruptPill(onPressed: _interrupt),
                          ],
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Warm central glow behind the orb, dimmed toward the edges.
class _VoiceBackdrop extends StatelessWidget {
  const _VoiceBackdrop({required this.active});

  final bool active;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return IgnorePointer(
      child: Stack(
        children: [
          Positioned.fill(child: ColoredBox(color: c.canvas)),
          Center(
            child: Container(
              width: 760,
              height: 760,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                gradient: RadialGradient(
                  colors: [
                    c.accentBright.withValues(alpha: active ? .14 : .08),
                    c.accent.withValues(alpha: .05),
                    c.canvas.withValues(alpha: 0),
                  ],
                  stops: const [0, .45, 1],
                ),
              ),
            ),
          ),
          Positioned(
            left: 40,
            bottom: 60,
            child: Container(
              width: 340,
              height: 340,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                gradient: RadialGradient(
                  colors: [
                    c.teal.withValues(alpha: .06),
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

/// Dark sphere with orbiting sage arcs, a plum rim, and a warm core.
class _RingOrb extends StatelessWidget {
  const _RingOrb({
    required this.size,
    required this.active,
    required this.speaking,
    required this.label,
    required this.motion,
    required this.reduceMotion,
  });

  final double size;
  final bool active;
  final bool speaking;
  final String label;
  final AnimationController motion;
  final bool reduceMotion;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Semantics(
      button: true,
      label: label,
      child: SizedBox.square(
        dimension: size,
        child: AnimatedBuilder(
          animation: motion,
          builder: (context, child) => CustomPaint(
            painter: _RingOrbPainter(
              colors: c,
              active: active,
              speaking: speaking,
              rotation: reduceMotion ? 0 : motion.value * math.pi * 2,
            ),
            child: child,
          ),
          child: Align(
            alignment: const Alignment(0, .58),
            child: MonoLabel(
              label,
              color: c.text.withValues(alpha: .82),
              size: size * .038,
              letterSpacing: 2.2,
            ),
          ),
        ),
      ),
    );
  }
}

class _RingOrbPainter extends CustomPainter {
  const _RingOrbPainter({
    required this.colors,
    required this.active,
    required this.speaking,
    required this.rotation,
  });

  final DiyaColors colors;
  final bool active;
  final bool speaking;
  final double rotation;

  @override
  void paint(Canvas canvas, Size size) {
    final c = colors;
    final center = size.center(Offset.zero);
    final radius = size.width / 2;
    final coreRadius = radius - math.max(2.0, size.width * .012);

    canvas.drawCircle(
      center,
      coreRadius,
      Paint()
        ..shader = RadialGradient(
          center: const Alignment(-.15, -.3),
          radius: .95,
          colors: [c.surfaceHighest, c.surface, c.canvas],
          stops: const [0, .62, 1],
        ).createShader(Rect.fromCircle(center: center, radius: coreRadius)),
    );

    canvas.drawCircle(
      center,
      coreRadius - 1.2,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2
        ..color = c.accent.withValues(alpha: .42),
    );

    canvas.save();
    canvas.translate(center.dx, center.dy);
    canvas.rotate(rotation);

    void arcRing(
      double r,
      double sweep,
      int segments,
      Color color,
      double width,
    ) {
      final paint = Paint()
        ..style = PaintingStyle.stroke
        ..strokeCap = StrokeCap.round
        ..strokeWidth = width
        ..color = color;
      final rect = Rect.fromCircle(center: Offset.zero, radius: r);
      for (var i = 0; i < segments; i++) {
        final start = i * 2 * math.pi / segments;
        canvas.drawArc(rect, start, sweep, false, paint);
      }
    }

    arcRing(
      radius * .40,
      .46,
      3,
      c.teal.withValues(alpha: active ? .9 : .6),
      2,
    );
    arcRing(
      radius * .62,
      .30,
      4,
      c.accentBright.withValues(alpha: active ? .85 : .55),
      2.4,
    );
    arcRing(
      radius * .84,
      .10,
      12,
      c.accent.withValues(alpha: active ? .55 : .62),
      1.6,
    );

    final dashPaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1
      ..color = c.faint.withValues(alpha: .28);
    final dashRect = Rect.fromCircle(center: Offset.zero, radius: radius * .94);
    for (var i = 0; i < 48; i++) {
      canvas.drawArc(dashRect, i * 2 * math.pi / 48, .02, false, dashPaint);
    }

    canvas.restore();

    final pulse = active ? .85 : .55;
    final glow = Paint()
      ..color = c.accentBright.withValues(alpha: .28 * pulse)
      ..maskFilter = MaskFilter.blur(
        BlurStyle.normal,
        radius * (speaking ? .09 : .06),
      );
    canvas.drawCircle(center, radius * .13, glow);
    canvas.drawCircle(center, radius * .035, Paint()..color = c.accentBright);
    canvas.drawCircle(
      center,
      radius * .012,
      Paint()..color = Colors.white.withValues(alpha: .9),
    );
  }

  @override
  bool shouldRepaint(_RingOrbPainter old) =>
      old.colors != colors ||
      old.active != active ||
      old.speaking != speaking ||
      old.rotation != rotation;
}

/// Compact amber-and-sage bar strip that only animates while voice is live.
class _ActivityStrip extends StatelessWidget {
  const _ActivityStrip({
    required this.active,
    required this.motion,
    required this.reduceMotion,
    required this.label,
  });

  final bool active;
  final AnimationController motion;
  final bool reduceMotion;
  final String label;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: DiyaSpacing.s4),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 560),
          child: Container(
            padding: const EdgeInsets.symmetric(
              horizontal: DiyaSpacing.s4,
              vertical: 8,
            ),
            decoration: BoxDecoration(
              color: c.surface.withValues(alpha: .8),
              borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
              border: Border.all(color: c.hairline),
            ),
            child: Row(
              children: [
                MonoLabel('Voice activity', color: c.faint, size: 10),
                const SizedBox(width: DiyaSpacing.s4),
                Expanded(
                  child: SizedBox(
                    height: 18,
                    child: AnimatedBuilder(
                      animation: motion,
                      builder: (context, child) => CustomPaint(
                        painter: _BarsPainter(
                          colorA: c.accentBright,
                          colorB: c.teal,
                          phase: active && !reduceMotion
                              ? motion.value * 2 * math.pi
                              : null,
                        ),
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: DiyaSpacing.s4),
                MonoLabel(
                  label,
                  color: active ? c.accentBright : c.faint,
                  size: 10,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _BarsPainter extends CustomPainter {
  const _BarsPainter({
    required this.colorA,
    required this.colorB,
    required this.phase,
  });

  final Color colorA;
  final Color colorB;
  final double? phase;

  @override
  void paint(Canvas canvas, Size size) {
    const count = 30;
    final gap = size.width / count;
    final width = math.max(2.0, gap * .38);
    for (var i = 0; i < count; i++) {
      final wave = phase == null
          ? .35 + .25 * math.sin(i * 1.7)
          : .28 + .64 * (0.5 + 0.5 * math.sin(phase! + i * .62));
      final height = size.height * wave;
      final x = i * gap + (gap - width) / 2;
      final paint = Paint()
        ..color = (i.isEven ? colorA : colorB).withValues(
          alpha: phase == null ? .4 : .85,
        )
        ..strokeCap = StrokeCap.round
        ..strokeWidth = width;
      canvas.drawLine(
        Offset(x + width / 2, (size.height - height) / 2),
        Offset(x + width / 2, (size.height + height) / 2),
        paint,
      );
    }
  }

  @override
  bool shouldRepaint(_BarsPainter old) =>
      old.colorA != colorA || old.colorB != colorB || old.phase != phase;
}

/// Answers are spoken, so show the first substantive sentence rather than
/// markdown headings and inline syntax.
String _voicePreview(String raw) {
  final lines = raw
      .split('\n')
      .map((line) => line.trim())
      .where((line) => line.isNotEmpty)
      .toList();
  if (lines.isEmpty) return raw.trim();
  final body = lines.firstWhere(
    (line) => !line.startsWith('#'),
    orElse: () => lines.first,
  );
  return body
      .replaceAll(RegExp(r'^[>\-*+]\s*'), '')
      .replaceAllMapped(
        RegExp(r'!?\[([^\]]*)\]\([^)]*\)'),
        (match) => match[1] ?? '',
      )
      .replaceAll(RegExp(r'[`*_#]'), '')
      .trim();
}

/// The last few turns, styled as small transcript cards.
class _VoiceTranscript extends StatelessWidget {
  const _VoiceTranscript({required this.messages, required this.maxWidth});

  final List<ChatMessage> messages;
  final double maxWidth;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final recent = messages.length > 3
        ? messages.sublist(messages.length - 3)
        : messages;
    return ConstrainedBox(
      constraints: const BoxConstraints(maxHeight: 168),
      child: ListView.builder(
        reverse: true,
        shrinkWrap: true,
        itemCount: recent.length,
        itemBuilder: (context, index) {
          final message = recent[recent.length - 1 - index];
          final text = _voicePreview(message.content);
          return Padding(
            padding: const EdgeInsets.only(bottom: DiyaSpacing.s2),
            child: Align(
              alignment: message.isUser
                  ? Alignment.centerRight
                  : Alignment.centerLeft,
              child: Container(
                constraints: BoxConstraints(maxWidth: maxWidth * .78),
                padding: const EdgeInsets.fromLTRB(14, 8, 14, 10),
                decoration: BoxDecoration(
                  color: message.isUser ? c.bubbleUser : c.surface,
                  borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
                  border: Border.all(
                    color: message.isUser ? c.hairlineStrong : c.hairline,
                  ),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    MonoLabel(
                      message.isUser ? 'You' : 'Diya · voice',
                      color: c.faint,
                      size: 9.5,
                    ),
                    const SizedBox(height: 4),
                    Text(
                      text,
                      maxLines: 3,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        color: c.text,
                        fontSize: 13,
                        height: 1.5,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}

class _HandsFreeToggle extends StatelessWidget {
  const _HandsFreeToggle({required this.enabled, required this.onChanged});

  final bool enabled;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) => _TogglePill(
    enabled: enabled,
    onChanged: onChanged,
    icon: Icons.headset_mic_outlined,
    activeIcon: Icons.headset_mic_rounded,
    label: 'Hands-free',
    onTooltip: 'Turn off hands-free listening',
    offTooltip: 'Turn on hands-free listening',
    activeColor: DiyaTokens.of(context).teal,
  );
}

class _WakeToggle extends StatelessWidget {
  const _WakeToggle({required this.enabled, required this.onChanged});

  final bool enabled;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) => _TogglePill(
    enabled: enabled,
    onChanged: onChanged,
    icon: Icons.record_voice_over_outlined,
    activeIcon: Icons.record_voice_over_rounded,
    label: 'Hey Diya',
    onTooltip: 'Stop listening for the wake word',
    offTooltip: 'Listen for “Hey Diya”',
    activeColor: DiyaTokens.of(context).accent,
  );
}

class _TogglePill extends StatelessWidget {
  const _TogglePill({
    required this.enabled,
    required this.onChanged,
    required this.icon,
    required this.activeIcon,
    required this.label,
    required this.onTooltip,
    required this.offTooltip,
    required this.activeColor,
  });

  final bool enabled;
  final ValueChanged<bool> onChanged;
  final IconData icon;
  final IconData activeIcon;
  final String label;
  final String onTooltip;
  final String offTooltip;
  final Color activeColor;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return DiyaPill(
      background: c.surface,
      padding: const EdgeInsets.fromLTRB(12, 5, 6, 5),
      onTap: () => onChanged(!enabled),
      tooltip: enabled ? onTooltip : offTooltip,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(
            enabled ? activeIcon : icon,
            size: 16,
            color: enabled ? activeColor : c.muted,
          ),
          const SizedBox(width: 7),
          MonoLabel(
            label,
            color: enabled ? c.text : c.muted,
            size: 10,
            letterSpacing: .6,
            uppercase: false,
          ),
          const SizedBox(width: 8),
          AnimatedContainer(
            duration: const Duration(milliseconds: 160),
            width: 30,
            height: 17,
            padding: const EdgeInsets.all(2),
            decoration: BoxDecoration(
              color: enabled ? activeColor : c.surfaceHighest,
              borderRadius: BorderRadius.circular(999),
            ),
            child: AnimatedAlign(
              duration: const Duration(milliseconds: 160),
              alignment: enabled ? Alignment.centerRight : Alignment.centerLeft,
              child: Container(
                width: 13,
                height: 13,
                decoration: BoxDecoration(
                  color: enabled ? c.canvas : c.faint,
                  shape: BoxShape.circle,
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _InterruptPill extends StatelessWidget {
  const _InterruptPill({required this.onPressed});

  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return DiyaPill(
      background: c.accent,
      borderColor: Colors.transparent,
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      onTap: onPressed,
      tooltip: 'Stop speaking (Space)',
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.stop_rounded, size: 17, color: c.onAccent),
          const SizedBox(width: 7),
          Text(
            'Interrupt',
            style: TextStyle(
              color: c.onAccent,
              fontSize: 13,
              fontWeight: FontWeight.w600,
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
    this.diameter = 44,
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
    final fillColor = fill ?? c.surface;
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
            side: BorderSide(color: c.hairline),
            shape: const CircleBorder(),
          ),
          icon: Icon(
            icon,
            size: diameter > 50 ? 24 : 21,
            color: onPressed == null ? c.faint : foregroundColor,
          ),
        ),
      ),
    );
  }
}
