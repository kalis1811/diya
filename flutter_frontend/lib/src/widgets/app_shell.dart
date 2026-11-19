import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../state/chat_controller.dart';
import '../state/voice_controller.dart';
import '../theme/diya_tokens.dart';
import 'app_sidebar.dart';
import 'chat_page.dart';
import 'knowledge_page.dart';
import 'sentinel_page.dart';
import 'voice_mark.dart';
import 'voice_conversation_screen.dart';

/// Connected shell: brand sidebar (fixed on desktop, drawer on mobile)
/// next to the active workspace surface.
class AppShell extends StatefulWidget {
  const AppShell({
    required this.chat,
    required this.voice,
    required this.themeModeIcon,
    required this.onToggleTheme,
    required this.onShowMemories,
    required this.onShowKnowledge,
    required this.onShowReminders,
    required this.onShowConnections,
    required this.onShowAdmin,
    super.key,
  });

  final ChatController chat;
  final VoiceController voice;
  final IconData themeModeIcon;
  final VoidCallback onToggleTheme;
  final VoidCallback onShowMemories;
  final VoidCallback onShowKnowledge;
  final VoidCallback onShowReminders;
  final VoidCallback onShowConnections;
  final VoidCallback onShowAdmin;

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  AppView _view = AppView.chat;

  ChatController get chat => widget.chat;
  VoiceController get voice => widget.voice;

  void _newChat() {
    setState(() => _view = AppView.chat);
    chat.newConversation();
  }

  void _openChat() {
    if (_view != AppView.chat) setState(() => _view = AppView.chat);
  }

  AppSidebar _sidebar({
    required bool forceExpanded,
    required bool desktop,
    required VoidCallback onOpenVoice,
    required VoidCallback onOpenSentinel,
  }) => AppSidebar(
    conversations: chat.conversations,
    activeId: chat.conversationId,
    mongoReady: chat.mongoReady,
    view: _view,
    onChat: _openChat,
    onNew: _newChat,
    onMemories: widget.onShowMemories,
    onKnowledge: desktop
        ? () => setState(() => _view = AppView.knowledge)
        : widget.onShowKnowledge,
    onSentinel: onOpenSentinel,
    onVoice: onOpenVoice,
    onReminders: widget.onShowReminders,
    onConnections: widget.onShowConnections,
    onAdmin: widget.onShowAdmin,
    onOpen: (id) {
      _openChat();
      chat.openConversation(id);
    },
    onDelete: chat.deleteConversation,
    onDisconnect: chat.disconnect,
    themeModeIcon: widget.themeModeIcon,
    onToggleTheme: widget.onToggleTheme,
    forceExpanded: forceExpanded,
  );

  @override
  Widget build(BuildContext context) {
    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.keyK, control: true): _newChat,
        const SingleActivator(LogicalKeyboardKey.keyK, meta: true): _newChat,
      },
      child: Focus(
        autofocus: true,
        child: LayoutBuilder(
          builder: (context, constraints) {
            final desktop = constraints.maxWidth >= DiyaSpacing.navBreakpoint;
            final chatPage = ChatPage(
              chat: chat,
              voice: voice,
              compact: !desktop,
              themeModeIcon: widget.themeModeIcon,
              onToggleTheme: widget.onToggleTheme,
              onShowAdmin: widget.onShowAdmin,
              onShowMemories: widget.onShowMemories,
              onShowConnections: widget.onShowConnections,
            );
            if (desktop) {
              final api = chat.api;
              return Scaffold(
                body: Row(
                  children: [
                    _sidebar(
                      forceExpanded: false,
                      desktop: true,
                      onOpenVoice: () => _openVoice(context),
                      onOpenSentinel: () =>
                          setState(() => _view = AppView.sentinel),
                    ),
                    Expanded(
                      child: api != null && _view == AppView.sentinel
                          ? SentinelPage(api: api, onBack: _openChat)
                          : api != null && _view == AppView.knowledge
                          ? KnowledgePage(
                              api: api,
                              onChanged: chat.refreshHealth,
                              onBack: _openChat,
                            )
                          : chatPage,
                    ),
                  ],
                ),
              );
            }
            return Scaffold(
              drawer: Drawer(
                width: 280,
                backgroundColor: DiyaTokens.of(context).navBg,
                child: _sidebar(
                  forceExpanded: true,
                  desktop: false,
                  onOpenVoice: () {
                    Navigator.pop(context);
                    _openVoice(context);
                  },
                  onOpenSentinel: () {
                    Navigator.pop(context);
                    _openSentinel(context);
                  },
                ),
              ),
              appBar: AppBar(
                titleSpacing: 0,
                title: const Row(
                  children: [
                    VoiceMark(size: 28),
                    SizedBox(width: DiyaSpacing.s2 + 2),
                    Text('Diya', style: TextStyle(fontWeight: FontWeight.w700)),
                  ],
                ),
              ),
              body: chatPage,
            );
          },
        ),
      ),
    );
  }

  void _openSentinel(BuildContext context) {
    final api = chat.api;
    if (api == null) return;
    Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (routeContext) => Scaffold(
          body: SentinelPage(
            api: api,
            onBack: () => Navigator.of(routeContext).pop(),
          ),
        ),
      ),
    );
  }

  Future<void> _openVoice(BuildContext context) async {
    if (!chat.sttReady || !chat.ttsReady) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Voice mode needs both voice input and output ready.'),
        ),
      );
      return;
    }
    var language = chat.sttAutoDetect ? 'auto' : chat.sttDefaultLanguage;
    await Navigator.of(context).push<void>(
      PageRouteBuilder<void>(
        opaque: true,
        pageBuilder: (context, animation, secondaryAnimation) =>
            StatefulBuilder(
              builder: (context, setRouteState) => VoiceConversationScreen(
                voice: voice,
                chat: chat,
                language: language,
                supportedLanguages: chat.sttLanguages,
                autoDetect: chat.sttAutoDetect,
                defaultLanguage: chat.sttDefaultLanguage,
                onLanguageChanged: (value) =>
                    setRouteState(() => language = value),
                onClose: () => Navigator.of(context).pop(),
              ),
            ),
        transitionsBuilder: (context, animation, secondaryAnimation, child) =>
            FadeTransition(opacity: animation, child: child),
      ),
    );
  }
}
