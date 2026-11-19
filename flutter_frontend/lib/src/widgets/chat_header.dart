import 'package:flutter/material.dart';

import '../theme/diya_tokens.dart';
import 'diya_primitives.dart';

/// Workspace header: model and connection state on the left, live controls
/// and the owner entry point on the right.
class ChatHeader extends StatelessWidget {
  const ChatHeader({
    required this.model,
    required this.provider,
    required this.mongoReady,
    required this.ttsReady,
    required this.sttReady,
    required this.thinkMode,
    required this.thinkModeAvailable,
    required this.onThinkModeChanged,
    required this.themeModeIcon,
    required this.onToggleTheme,
    required this.onShowAdmin,
    this.onShowConnections,
    this.onVoice,
    this.onRefresh,
    this.compact = false,
    super.key,
  });

  final String model;
  final String provider;
  final bool mongoReady;
  final bool ttsReady;
  final bool sttReady;
  final bool thinkMode;
  final bool thinkModeAvailable;
  final ValueChanged<bool> onThinkModeChanged;
  final IconData themeModeIcon;
  final VoidCallback onToggleTheme;
  final VoidCallback onShowAdmin;
  final VoidCallback? onShowConnections;
  final VoidCallback? onVoice;
  final VoidCallback? onRefresh;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Container(
      height: compact ? 58 : 64,
      padding: EdgeInsets.symmetric(
        horizontal: compact ? DiyaSpacing.s4 : DiyaSpacing.s5,
      ),
      decoration: BoxDecoration(
        color: c.canvas,
        border: Border(bottom: BorderSide(color: c.hairline)),
      ),
      child: LayoutBuilder(
        builder: (context, constraints) {
          final width = constraints.maxWidth;
          final showStatus = width >= 520;
          final showThink = width >= 400;
          final showVoiceTools = width >= 620;
          return Row(
            children: [
              Expanded(
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Flexible(
                      flex: 3,
                      child: _ModelPill(
                        model: model,
                        showLabel: width >= 760,
                        onTap: onShowAdmin,
                      ),
                    ),
                    if (showStatus) ...[
                      const SizedBox(width: DiyaSpacing.s2),
                      Flexible(
                        flex: 2,
                        child: _ConnectionPill(
                          model: model,
                          provider: provider,
                          ttsReady: ttsReady,
                          sttReady: sttReady,
                          compact: width < 860,
                        ),
                      ),
                    ],
                  ],
                ),
              ),
              if (showThink) ...[
                _ThinkModePill(
                  active: thinkMode,
                  available: thinkModeAvailable,
                  onChanged: onThinkModeChanged,
                ),
                const SizedBox(width: DiyaSpacing.s2),
              ],
              if (showVoiceTools)
                Container(
                  width: 1,
                  height: 22,
                  color: c.hairline,
                  margin: const EdgeInsets.symmetric(
                    horizontal: DiyaSpacing.s2,
                  ),
                ),
              if (showVoiceTools) ...[
                SoftIconButton(
                  icon: Icons.graphic_eq_rounded,
                  tooltip: ttsReady && sttReady
                      ? 'Open voice mode'
                      : 'Voice input or output unavailable',
                  onPressed: ttsReady && sttReady ? onVoice : null,
                  active: false,
                ),
                SoftIconButton(
                  icon: Icons.share_outlined,
                  tooltip: 'Connections',
                  onPressed: onShowConnections,
                ),
                SoftIconButton(
                  icon: Icons.refresh_rounded,
                  tooltip: 'Refresh connection status',
                  onPressed: onRefresh,
                ),
              ],
              if (compact) ...[
                SoftIconButton(
                  icon: themeModeIcon,
                  tooltip: 'Toggle light / dark',
                  onPressed: onToggleTheme,
                ),
              ],
              const SizedBox(width: DiyaSpacing.s2),
              _OwnerAvatar(
                ready: model.isNotEmpty,
                saved: mongoReady,
                onTap: onShowAdmin,
              ),
            ],
          );
        },
      ),
    );
  }
}

class _ModelPill extends StatelessWidget {
  const _ModelPill({
    required this.model,
    required this.showLabel,
    required this.onTap,
  });

  final String model;
  final bool showLabel;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return DiyaPill(
      onTap: onTap,
      tooltip: model.isEmpty ? 'No model reported yet' : 'Model: $model',
      background: c.surface,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.memory_rounded, size: 14, color: c.faint),
          const SizedBox(width: 6),
          if (showLabel) ...[
            MonoLabel(
              'Current model',
              color: c.faint,
              size: 10,
              letterSpacing: .9,
            ),
            const SizedBox(width: 7),
          ],
          Flexible(
            child: Text(
              model.isEmpty ? 'Loading…' : _friendlyModel(model),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                color: c.text,
                fontSize: 12.5,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
          const SizedBox(width: 3),
          Icon(Icons.expand_more_rounded, size: 15, color: c.faint),
        ],
      ),
    );
  }
}

class _ConnectionPill extends StatelessWidget {
  const _ConnectionPill({
    required this.model,
    required this.provider,
    required this.ttsReady,
    required this.sttReady,
    required this.compact,
  });

  final String model;
  final String provider;
  final bool ttsReady;
  final bool sttReady;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final ready = model.isNotEmpty;
    final local = provider.toLowerCase() == 'ollama';
    final label = ready
        ? 'Connected · ${local
              ? 'Local'
              : provider.isEmpty
              ? 'Ready'
              : provider}'
        : 'Checking connection…';
    return DiyaPill(
      tooltip: ready
          ? 'Voice in: ${sttReady ? 'ready' : 'off'} · Voice out: ${ttsReady ? 'ready' : 'off'}'
          : 'Waiting for the server to report its model',
      background: c.surface,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          StatusDot(
            color: ready ? c.teal : c.accentBright,
            size: 6,
            glow: ready,
          ),
          const SizedBox(width: 6),
          Flexible(
            child: Text(
              compact && ready ? 'Ready' : label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                color: ready ? c.muted : c.accentBright,
                fontSize: 12,
                fontWeight: FontWeight.w500,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _ThinkModePill extends StatelessWidget {
  const _ThinkModePill({
    required this.active,
    required this.available,
    required this.onChanged,
  });

  final bool active;
  final bool available;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Tooltip(
      message: available
          ? 'Optional extra thinking; this does not guarantee a correct answer.'
          : 'Extra thinking is not supported by the configured model.',
      child: Semantics(
        button: true,
        toggled: active,
        label: 'Think mode',
        child: DiyaPill(
          onTap: available ? () => onChanged(!active) : null,
          background: c.surface,
          borderColor: active
              ? c.accentBright.withValues(alpha: .4)
              : c.hairline,
          padding: const EdgeInsets.fromLTRB(12, 6, 8, 6),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(
                Icons.auto_awesome_outlined,
                size: 13,
                color: active
                    ? c.accentBright
                    : available
                    ? c.faint
                    : c.faint.withValues(alpha: .5),
              ),
              const SizedBox(width: 6),
              Text(
                'Think mode',
                style: TextStyle(
                  color: active
                      ? c.text
                      : available
                      ? c.muted
                      : c.faint.withValues(alpha: .6),
                  fontSize: 12,
                  fontWeight: FontWeight.w500,
                ),
              ),
              const SizedBox(width: 8),
              _MiniSwitch(active: active, enabled: available),
            ],
          ),
        ),
      ),
    );
  }
}

class _MiniSwitch extends StatelessWidget {
  const _MiniSwitch({required this.active, required this.enabled});

  final bool active;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return AnimatedContainer(
      duration: const Duration(milliseconds: 160),
      curve: Curves.easeOut,
      width: 28,
      height: 16,
      padding: const EdgeInsets.all(2),
      decoration: BoxDecoration(
        color: active
            ? c.accentBright
            : c.surfaceHighest.withValues(alpha: enabled ? 1 : .6),
        borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
        border: Border.all(color: active ? c.accentBright : c.hairlineStrong),
      ),
      child: AnimatedAlign(
        duration: const Duration(milliseconds: 160),
        curve: Curves.easeOut,
        alignment: active ? Alignment.centerRight : Alignment.centerLeft,
        child: Container(
          width: 12,
          height: 12,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: active
                ? c.onGold
                : enabled
                ? c.faint
                : c.faint.withValues(alpha: .5),
          ),
        ),
      ),
    );
  }
}

class _OwnerAvatar extends StatelessWidget {
  const _OwnerAvatar({
    required this.ready,
    required this.saved,
    required this.onTap,
  });

  final bool ready;
  final bool saved;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Tooltip(
      message: saved ? 'Owner status · chats saved' : 'Owner status',
      child: Material(
        color: c.surfaceHigh,
        shape: CircleBorder(side: BorderSide(color: c.hairline)),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: SizedBox.square(
            dimension: 34,
            child: Stack(
              alignment: Alignment.center,
              children: [
                Icon(Icons.person_outline_rounded, size: 18, color: c.muted),
                Positioned(
                  right: 7,
                  bottom: 7,
                  child: StatusDot(
                    color: ready ? c.teal : c.accentBright,
                    size: 5,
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

/// Turns registry-style names (hf.co/org/model-GGUF:latest) into a short label.
String _friendlyModel(String model) {
  if (model.isEmpty) return 'Local assistant';
  var name = model;
  final slash = name.lastIndexOf('/');
  if (slash >= 0 && slash < name.length - 1) name = name.substring(slash + 1);
  final colon = name.lastIndexOf(':');
  if (colon > 0) name = name.substring(0, colon);
  for (final suffix in ['.gguf', '-GGUF', '-gguf']) {
    if (name.toLowerCase().endsWith(suffix.toLowerCase())) {
      name = name.substring(0, name.length - suffix.length);
    }
  }
  name = name.replaceAll('_', ' ').trim();
  return name.isEmpty ? model : name;
}
