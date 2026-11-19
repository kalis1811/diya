import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../theme/diya_tokens.dart';
import 'diya_primitives.dart';
import 'voice_mark.dart';

/// Top-level surfaces the shell can show next to the conversation.
enum AppView { chat, knowledge, sentinel }

/// Navigation rail: a 76px icon rail that expands to labelled tiles on hover
/// or when pinned, and stays fully expanded inside the mobile drawer.
class AppSidebar extends StatefulWidget {
  const AppSidebar({
    required this.conversations,
    required this.activeId,
    required this.mongoReady,
    required this.view,
    required this.onChat,
    required this.onNew,
    required this.onMemories,
    required this.onKnowledge,
    required this.onSentinel,
    required this.onVoice,
    required this.onReminders,
    required this.onConnections,
    required this.onAdmin,
    required this.onOpen,
    required this.onDelete,
    required this.onDisconnect,
    required this.themeModeIcon,
    required this.onToggleTheme,
    this.forceExpanded = false,
    super.key,
  });

  final List<Map<String, dynamic>> conversations;
  final String? activeId;
  final bool mongoReady;
  final AppView view;
  final VoidCallback onChat;
  final VoidCallback onNew;
  final VoidCallback onMemories;
  final VoidCallback onKnowledge;
  final VoidCallback onSentinel;
  final VoidCallback onVoice;
  final VoidCallback onReminders;
  final VoidCallback onConnections;
  final VoidCallback onAdmin;
  final ValueChanged<String> onOpen;
  final ValueChanged<String> onDelete;
  final VoidCallback onDisconnect;
  final IconData themeModeIcon;
  final VoidCallback onToggleTheme;
  final bool forceExpanded;

  @override
  State<AppSidebar> createState() => _AppSidebarState();
}

class _AppSidebarState extends State<AppSidebar> {
  static const double _railWidth = 76;
  static const double _panelWidth = 280;

  Timer? _expandTimer;
  bool _hovered = false;
  // Keep the desktop navigation labels visible by default, like the Stitch
  // workspace. The chevron still lets the user collapse it to an icon rail.
  bool _pinned = true;

  bool get _expanded => widget.forceExpanded || _pinned || _hovered;

  @override
  void dispose() {
    _expandTimer?.cancel();
    super.dispose();
  }

  void _onEnter() {
    if (widget.forceExpanded) return;
    _expandTimer?.cancel();
    _expandTimer = Timer(const Duration(milliseconds: 140), () {
      if (mounted) setState(() => _hovered = true);
    });
  }

  void _onExit() {
    _expandTimer?.cancel();
    if (_hovered) setState(() => _hovered = false);
  }

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final expanded = _expanded;
    return MouseRegion(
      onEnter: (_) => _onEnter(),
      onExit: (_) => _onExit(),
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 170),
        curve: Curves.easeOutCubic,
        width: widget.forceExpanded
            ? double.infinity
            : expanded
            ? _panelWidth
            : _railWidth,
        decoration: BoxDecoration(
          color: c.navBg,
          border: Border(right: BorderSide(color: c.hairline)),
        ),
        child: SafeArea(
          child: ClipRect(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _Header(
                  expanded: expanded,
                  pinned: _pinned,
                  showPin: !widget.forceExpanded,
                  onTogglePin: () => setState(() => _pinned = !_pinned),
                  onExpand: () => setState(() => _pinned = true),
                ),
                _NewConversationTile(expanded: expanded, onTap: widget.onNew),
                const SizedBox(height: DiyaSpacing.s3),
                if (expanded)
                  const Padding(
                    padding: EdgeInsets.fromLTRB(
                      DiyaSpacing.s5,
                      DiyaSpacing.s1,
                      DiyaSpacing.s4,
                      DiyaSpacing.s1,
                    ),
                    child: MonoLabel('Workspace', letterSpacing: 1.6),
                  ),
                _RailItem(
                  icon: Icons.chat_bubble_outline_rounded,
                  label: 'Chat workspace',
                  expanded: expanded,
                  active: widget.view == AppView.chat,
                  onTap: widget.onChat,
                ),
                _RailItem(
                  icon: Icons.library_books_outlined,
                  label: 'Saved knowledge',
                  expanded: expanded,
                  active: widget.view == AppView.knowledge,
                  onTap: widget.onKnowledge,
                ),
                _RailItem(
                  icon: Icons.shield_outlined,
                  label: 'Sentinel security',
                  expanded: expanded,
                  active: widget.view == AppView.sentinel,
                  onTap: widget.onSentinel,
                ),
                _RailItem(
                  icon: Icons.person_outline_rounded,
                  label: 'Personal memories',
                  expanded: expanded,
                  onTap: widget.onMemories,
                ),
                _RailItem(
                  icon: Icons.graphic_eq_rounded,
                  label: 'Voice mode',
                  expanded: expanded,
                  onTap: widget.onVoice,
                ),
                _RailItem(
                  icon: Icons.notifications_none_rounded,
                  label: 'Reminders',
                  expanded: expanded,
                  onTap: widget.onReminders,
                ),
                _RailItem(
                  icon: Icons.share_outlined,
                  label: 'Connections',
                  expanded: expanded,
                  onTap: widget.onConnections,
                ),
                _RailItem(
                  icon: Icons.tune_rounded,
                  label: 'Owner status',
                  expanded: expanded,
                  onTap: widget.onAdmin,
                ),
                Padding(
                  padding: EdgeInsets.symmetric(
                    horizontal: expanded ? DiyaSpacing.s4 : DiyaSpacing.s5,
                    vertical: DiyaSpacing.s3,
                  ),
                  child: Hairline(color: c.navText.withValues(alpha: .08)),
                ),
                if (expanded) const _SectionLabel('Recent chats'),
                if (expanded && !widget.mongoReady)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(
                      DiyaSpacing.s5,
                      DiyaSpacing.s1,
                      DiyaSpacing.s4,
                      DiyaSpacing.s2,
                    ),
                    child: Text(
                      'Start MongoDB to save chats here.',
                      style: TextStyle(
                        color: c.navTextMuted,
                        fontSize: 12,
                        height: 1.45,
                      ),
                    ),
                  ),
                Expanded(
                  child: expanded
                      ? _ConversationList(
                          conversations: widget.conversations,
                          activeId: widget.activeId,
                          onOpen: widget.onOpen,
                          onDelete: widget.onDelete,
                        )
                      : _RailItem(
                          icon: Icons.forum_outlined,
                          label: 'Recent chats',
                          expanded: false,
                          onTap: () => setState(() => _pinned = true),
                        ),
                ),
                _Footer(
                  expanded: expanded,
                  mongoReady: widget.mongoReady,
                  themeModeIcon: widget.themeModeIcon,
                  onToggleTheme: widget.onToggleTheme,
                  onShowAdmin: widget.onAdmin,
                  onDisconnect: widget.onDisconnect,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _Header extends StatelessWidget {
  const _Header({
    required this.expanded,
    required this.pinned,
    required this.showPin,
    required this.onTogglePin,
    required this.onExpand,
  });

  final bool expanded;
  final bool pinned;
  final bool showPin;
  final VoidCallback onTogglePin;
  final VoidCallback onExpand;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    if (!expanded) {
      return Padding(
        padding: const EdgeInsets.fromLTRB(
          0,
          DiyaSpacing.s5,
          0,
          DiyaSpacing.s4,
        ),
        child: Center(
          child: Tooltip(
            message: 'Expand navigation',
            child: InkWell(
              borderRadius: BorderRadius.circular(DiyaSpacing.rSm),
              onTap: onExpand,
              child: const Padding(
                padding: EdgeInsets.all(4),
                child: VoiceMark(size: 34),
              ),
            ),
          ),
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        DiyaSpacing.s4,
        DiyaSpacing.s4,
        DiyaSpacing.s2,
        DiyaSpacing.s3,
      ),
      child: Row(
        children: [
          const VoiceMark(size: 30),
          const SizedBox(width: DiyaSpacing.s2 + 2),
          Expanded(
            child: Row(
              children: [
                Flexible(
                  child: Text(
                    'Diya',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      color: c.navText,
                      fontSize: 21,
                      height: 1,
                      fontWeight: FontWeight.w800,
                      letterSpacing: -.8,
                    ),
                  ),
                ),
                const SizedBox(width: 6),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 3),
                  decoration: BoxDecoration(
                    color: c.navText.withValues(alpha: .07),
                    borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
                    border: Border.all(
                      color: c.navText.withValues(alpha: .08),
                    ),
                  ),
                  child: MonoLabel(
                    DiyaType.version,
                    size: 9,
                    letterSpacing: .8,
                    color: c.navTextMuted,
                  ),
                ),
              ],
            ),
          ),
          if (showPin)
            SoftIconButton(
              icon: pinned
                  ? Icons.keyboard_double_arrow_left_rounded
                  : Icons.keyboard_double_arrow_right_rounded,
              tooltip: pinned ? 'Collapse navigation' : 'Keep navigation open',
              onPressed: onTogglePin,
              diameter: 32,
              color: c.navTextMuted,
            ),
        ],
      ),
    );
  }
}

class _NewConversationTile extends StatelessWidget {
  const _NewConversationTile({required this.expanded, required this.onTap});

  final bool expanded;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final apple = defaultTargetPlatform == TargetPlatform.macOS;
    final button = Material(
      color: c.navText.withValues(alpha: .06),
      shape: StadiumBorder(
        side: BorderSide(color: c.navText.withValues(alpha: .09)),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        hoverColor: c.navText.withValues(alpha: .08),
        child: SizedBox(
          height: 44,
          child: Row(
            mainAxisAlignment: expanded
                ? MainAxisAlignment.start
                : MainAxisAlignment.center,
            children: [
              SizedBox(
                width: expanded ? 44 : null,
                child: Icon(Icons.add_rounded, size: 19, color: c.navText),
              ),
              if (expanded)
                Expanded(
                  child: Text(
                    'New chat',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      color: c.navText,
                      fontSize: 13.5,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              if (expanded)
                Container(
                  margin: const EdgeInsets.only(right: 10),
                  padding: const EdgeInsets.symmetric(
                    horizontal: 7,
                    vertical: 3,
                  ),
                  decoration: BoxDecoration(
                    color: c.navText.withValues(alpha: .06),
                    borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
                  ),
                  child: MonoLabel(
                    apple ? '⌘K' : 'Ctrl K',
                    size: 9.5,
                    letterSpacing: .4,
                    color: c.navTextMuted,
                  ),
                ),
            ],
          ),
        ),
      ),
    );
    return Padding(
      padding: EdgeInsets.symmetric(
        horizontal: expanded ? DiyaSpacing.s3 : DiyaSpacing.s4,
        vertical: DiyaSpacing.s1,
      ),
      child: expanded
          ? button
          : Tooltip(message: 'New chat', child: button),
    );
  }
}

class _SectionLabel extends StatelessWidget {
  const _SectionLabel(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(
      DiyaSpacing.s5,
      DiyaSpacing.s1,
      DiyaSpacing.s4,
      DiyaSpacing.s1,
    ),
    child: MonoLabel(
      text,
      letterSpacing: 1.6,
      color: DiyaTokens.of(context).navTextMuted,
    ),
  );
}

class _RailItem extends StatelessWidget {
  const _RailItem({
    required this.icon,
    required this.label,
    required this.expanded,
    required this.onTap,
    this.active = false,
    this.trailing,
  });

  final IconData icon;
  final String label;
  final bool expanded;
  final VoidCallback onTap;
  final bool active;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final color = active ? c.navText : c.navTextMuted;
    final tile = Padding(
      padding: EdgeInsets.symmetric(
        horizontal: expanded ? DiyaSpacing.s2 : DiyaSpacing.s3,
        vertical: 1,
      ),
      child: Material(
        color: active ? c.navText.withValues(alpha: .07) : Colors.transparent,
        borderRadius: BorderRadius.circular(DiyaSpacing.rSm),
        child: InkWell(
          borderRadius: BorderRadius.circular(DiyaSpacing.rSm),
          onTap: onTap,
          hoverColor: c.navText.withValues(alpha: .05),
          child: SizedBox(
            height: 40,
            child: Row(
              mainAxisAlignment: expanded
                  ? MainAxisAlignment.start
                  : MainAxisAlignment.center,
              children: [
                SizedBox(
                  width: expanded ? 40 : null,
                  child: Icon(
                    icon,
                    size: 18,
                    color: active ? c.navTeal : color,
                  ),
                ),
                if (expanded) ...[
                  Expanded(
                    child: Text(
                      label,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        color: color,
                        fontSize: 13.5,
                        fontWeight: active ? FontWeight.w600 : FontWeight.w500,
                      ),
                    ),
                  ),
                  ?trailing,
                ],
              ],
            ),
          ),
        ),
      ),
    );
    return expanded ? tile : Tooltip(message: label, child: tile);
  }
}

class _ConversationList extends StatelessWidget {
  const _ConversationList({
    required this.conversations,
    required this.activeId,
    required this.onOpen,
    required this.onDelete,
  });

  final List<Map<String, dynamic>> conversations;
  final String? activeId;
  final ValueChanged<String> onOpen;
  final ValueChanged<String> onDelete;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    if (conversations.isEmpty) {
      return Padding(
        padding: const EdgeInsets.fromLTRB(
          DiyaSpacing.s5,
          DiyaSpacing.s1,
          DiyaSpacing.s4,
          DiyaSpacing.s3,
        ),
        child: Text(
          'Conversations appear here as you chat.',
          style: TextStyle(color: c.navTextMuted, fontSize: 12, height: 1.45),
        ),
      );
    }
    return ListView.builder(
      padding: const EdgeInsets.only(bottom: DiyaSpacing.s2),
      itemCount: conversations.length,
      itemBuilder: (context, index) {
        final item = conversations[index];
        final id = item['id']?.toString() ?? '';
        final title = item['title']?.toString().trim();
        return _RailItem(
          icon: Icons.chat_bubble_outline_rounded,
          label: title?.isNotEmpty == true ? title! : 'New chat',
          expanded: true,
          active: id == activeId,
          onTap: () => onOpen(id),
          trailing: PopupMenuButton<String>(
            tooltip: 'Conversation actions',
            padding: EdgeInsets.zero,
            icon: Icon(
              Icons.more_horiz_rounded,
              size: 17,
              color: c.navTextMuted,
            ),
            onSelected: (value) {
              if (value == 'delete') onDelete(id);
            },
            itemBuilder: (context) => const [
              PopupMenuItem(
                value: 'delete',
                child: Text('Delete conversation'),
              ),
            ],
          ),
        );
      },
    );
  }
}

class _Footer extends StatelessWidget {
  const _Footer({
    required this.expanded,
    required this.mongoReady,
    required this.themeModeIcon,
    required this.onToggleTheme,
    required this.onShowAdmin,
    required this.onDisconnect,
  });

  final bool expanded;
  final bool mongoReady;
  final IconData themeModeIcon;
  final VoidCallback onToggleTheme;
  final VoidCallback onShowAdmin;
  final VoidCallback onDisconnect;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    final saveColor = mongoReady ? c.navTeal : c.accentBright;
    if (!expanded) {
      return Padding(
        padding: const EdgeInsets.fromLTRB(
          DiyaSpacing.s3,
          DiyaSpacing.s2,
          DiyaSpacing.s3,
          DiyaSpacing.s4,
        ),
        child: Tooltip(
          message: mongoReady ? 'Local user · saved' : 'Local user · not saved',
          child: InkWell(
            borderRadius: BorderRadius.circular(DiyaSpacing.rPill),
            onTap: onShowAdmin,
            child: Container(
              width: 44,
              height: 44,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: c.navText.withValues(alpha: .08),
                border: Border.all(color: c.navText.withValues(alpha: .1)),
              ),
              child: Icon(Icons.person_outline_rounded, size: 20, color: c.navText),
            ),
          ),
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        DiyaSpacing.s3,
        DiyaSpacing.s2,
        DiyaSpacing.s3,
        DiyaSpacing.s4,
      ),
      child: Container(
        padding: const EdgeInsets.fromLTRB(10, 8, 4, 8),
        decoration: BoxDecoration(
          color: c.navText.withValues(alpha: .04),
          borderRadius: BorderRadius.circular(DiyaSpacing.rMd),
          border: Border.all(color: c.navText.withValues(alpha: .07)),
        ),
        child: Row(
          children: [
            Container(
              width: 34,
              height: 34,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: c.navText.withValues(alpha: .1),
              ),
              child: Icon(
                Icons.person_outline_rounded,
                size: 18,
                color: c.navText,
              ),
            ),
            const SizedBox(width: DiyaSpacing.s2 + 2),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Local user',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      color: c.navText,
                      fontSize: 13,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Row(
                    children: [
                      StatusDot(color: saveColor, size: 5),
                      const SizedBox(width: 5),
                      Expanded(
                        child: Text(
                          mongoReady
                              ? 'Local sanctuary · saved'
                              : 'Local sanctuary · not saved',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            color: c.navTextMuted,
                            fontSize: 11,
                          ),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
            PopupMenuButton<String>(
              tooltip: 'Workspace options',
              padding: EdgeInsets.zero,
              icon: Icon(
                Icons.more_horiz_rounded,
                size: 18,
                color: c.navTextMuted,
              ),
              onSelected: (value) {
                switch (value) {
                  case 'theme':
                    onToggleTheme();
                  case 'owner':
                    onShowAdmin();
                  case 'disconnect':
                    onDisconnect();
                }
              },
              itemBuilder: (context) => [
                PopupMenuItem(
                  value: 'theme',
                  child: Row(
                    children: [
                      Icon(themeModeIcon, size: 16, color: c.accent),
                      const SizedBox(width: 8),
                      const Text('Toggle light / dark'),
                    ],
                  ),
                ),
                const PopupMenuItem(
                  value: 'owner',
                  child: Text('Owner status'),
                ),
                const PopupMenuItem(
                  value: 'disconnect',
                  child: Text('Connection settings'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
