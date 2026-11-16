import 'dart:async';

import 'package:flutter/material.dart';

import '../theme/diya_tokens.dart';
import 'voice_mark.dart';

/// Navigation rail: a 76px icon rail that expands to labelled tiles on hover
/// or when pinned, and stays fully expanded inside the mobile drawer.
class AppSidebar extends StatefulWidget {
  const AppSidebar({
    required this.conversations,
    required this.activeId,
    required this.mongoReady,
    required this.onNew,
    required this.onMemories,
    required this.onKnowledge,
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
  final VoidCallback onNew;
  final VoidCallback onMemories;
  final VoidCallback onKnowledge;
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
  static const double _panelWidth = 252;

  Timer? _expandTimer;
  bool _hovered = false;
  bool _pinned = false;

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
          border: Border(
            right: BorderSide(color: c.navText.withValues(alpha: .07)),
          ),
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
                const SizedBox(height: DiyaSpacing.s2),
                if (expanded) const _SectionLabel('Your space'),
                _RailItem(
                  icon: Icons.bookmark_border_rounded,
                  label: 'Things Diya remembers',
                  expanded: expanded,
                  onTap: widget.onMemories,
                ),
                _RailItem(
                  icon: Icons.library_books_outlined,
                  label: 'Knowledge base',
                  expanded: expanded,
                  onTap: widget.onKnowledge,
                ),
                _RailItem(
                  icon: Icons.notifications_outlined,
                  label: 'Reminders',
                  expanded: expanded,
                  onTap: widget.onReminders,
                ),
                _RailItem(
                  icon: Icons.link_rounded,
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
                Divider(
                  height: DiyaSpacing.s5,
                  indent: expanded ? DiyaSpacing.s3 : DiyaSpacing.s5,
                  endIndent: expanded ? DiyaSpacing.s3 : DiyaSpacing.s5,
                  color: c.navText.withValues(alpha: .08),
                ),
                if (expanded) const _SectionLabel('Recent conversations'),
                if (expanded && !widget.mongoReady)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(
                      DiyaSpacing.s4,
                      DiyaSpacing.s1,
                      DiyaSpacing.s4,
                      DiyaSpacing.s2,
                    ),
                    child: Text(
                      'Start MongoDB to save chats here.',
                      style: TextStyle(
                        color: c.navTextMuted,
                        fontSize: 12,
                        height: 1.4,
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
                          label: 'Recent conversations',
                          expanded: false,
                          onTap: () => setState(() => _pinned = true),
                        ),
                ),
                _Footer(
                  expanded: expanded,
                  mongoReady: widget.mongoReady,
                  themeModeIcon: widget.themeModeIcon,
                  onToggleTheme: widget.onToggleTheme,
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
        padding: const EdgeInsets.fromLTRB(0, DiyaSpacing.s5, 0, DiyaSpacing.s4),
        child: Center(
          child: Tooltip(
            message: 'Expand navigation',
            child: InkWell(
              borderRadius: BorderRadius.circular(12),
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
          const VoiceMark(size: 32),
          const SizedBox(width: DiyaSpacing.s3),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'diya',
                  style: TextStyle(
                    color: c.navText,
                    fontSize: 22,
                    height: 1,
                    fontWeight: FontWeight.w800,
                    letterSpacing: -1,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  'your AI assistant',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(color: c.navTextMuted, fontSize: 11.5),
                ),
              ],
            ),
          ),
          if (showPin)
            IconButton(
              tooltip: pinned ? 'Collapse navigation' : 'Keep navigation open',
              visualDensity: VisualDensity.compact,
              onPressed: onTogglePin,
              icon: Icon(
                pinned
                    ? Icons.keyboard_double_arrow_left_rounded
                    : Icons.keyboard_double_arrow_right_rounded,
                size: 18,
                color: c.navTextMuted,
              ),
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
    final button = Material(
      color: c.accent,
      borderRadius: BorderRadius.circular(11),
      child: InkWell(
        borderRadius: BorderRadius.circular(11),
        onTap: onTap,
        hoverColor: c.accentBright.withValues(alpha: .18),
        child: SizedBox(
          height: 42,
          child: Row(
            mainAxisAlignment: expanded
                ? MainAxisAlignment.start
                : MainAxisAlignment.center,
            children: [
              SizedBox(
                width: expanded ? 38 : null,
                child: Icon(Icons.add_rounded, size: 20, color: c.onAccent),
              ),
              if (expanded)
                Expanded(
                  child: Text(
                    'New conversation',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      color: c.onAccent,
                      fontSize: 13.5,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              if (expanded) const SizedBox(width: DiyaSpacing.s3),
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
          : Tooltip(message: 'New conversation', child: button),
    );
  }
}

class _SectionLabel extends StatelessWidget {
  const _SectionLabel(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(
      DiyaSpacing.s4,
      DiyaSpacing.s4,
      DiyaSpacing.s4,
      DiyaSpacing.s1,
    ),
    child: Text(
      text,
      maxLines: 1,
      overflow: TextOverflow.ellipsis,
      style: TextStyle(
        color: DiyaTokens.of(context).navTextMuted,
        fontSize: 11,
        fontWeight: FontWeight.w700,
        letterSpacing: .8,
      ),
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
        color: active ? c.navText.withValues(alpha: .10) : Colors.transparent,
        borderRadius: BorderRadius.circular(10),
        child: InkWell(
          borderRadius: BorderRadius.circular(10),
          onTap: onTap,
          hoverColor: c.navText.withValues(alpha: .06),
          child: SizedBox(
            height: 42,
            child: Row(
              mainAxisAlignment: expanded
                  ? MainAxisAlignment.start
                  : MainAxisAlignment.center,
              children: [
                SizedBox(
                  width: expanded ? 36 : null,
                  child: Icon(
                    icon,
                    size: 19,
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
          DiyaSpacing.s4,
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
          label: title?.isNotEmpty == true ? title! : 'New conversation',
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
    required this.onDisconnect,
  });

  final bool expanded;
  final bool mongoReady;
  final IconData themeModeIcon;
  final VoidCallback onToggleTheme;
  final VoidCallback onDisconnect;

  @override
  Widget build(BuildContext context) {
    final c = DiyaTokens.of(context);
    return Container(
      decoration: BoxDecoration(
        border: Border(
          top: BorderSide(color: c.navText.withValues(alpha: .08)),
        ),
      ),
      padding: const EdgeInsets.symmetric(
        horizontal: DiyaSpacing.s2,
        vertical: DiyaSpacing.s2,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _RailItem(
            icon: themeModeIcon,
            label: 'Toggle light / dark',
            expanded: expanded,
            onTap: onToggleTheme,
          ),
          _RailItem(
            icon: Icons.settings_outlined,
            label: 'Connection settings',
            expanded: expanded,
            onTap: onDisconnect,
          ),
          if (expanded)
            Padding(
              padding: const EdgeInsets.fromLTRB(
                DiyaSpacing.s3,
                DiyaSpacing.s2,
                DiyaSpacing.s3,
                DiyaSpacing.s1,
              ),
              child: Row(
                children: [
                  Container(
                    width: 7,
                    height: 7,
                    decoration: BoxDecoration(
                      color: mongoReady ? c.success : c.warning,
                      shape: BoxShape.circle,
                    ),
                  ),
                  const SizedBox(width: DiyaSpacing.s2),
                  Expanded(
                    child: Text(
                      mongoReady ? 'Chats saved' : 'History not saved',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        color: c.navTextMuted,
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                ],
              ),
            )
          else
            Padding(
              padding: const EdgeInsets.symmetric(vertical: DiyaSpacing.s2),
              child: Tooltip(
                message: mongoReady ? 'Chats saved' : 'History not saved',
                child: Center(
                  child: Container(
                    width: 7,
                    height: 7,
                    decoration: BoxDecoration(
                      color: mongoReady ? c.success : c.warning,
                      shape: BoxShape.circle,
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}
