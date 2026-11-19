import 'dart:async';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../state/chat_controller.dart';
import '../state/voice_controller.dart';
import '../theme/diya_tokens.dart';
import 'chat_header.dart';
import 'composer_bar.dart';
import 'error_note.dart';
import 'mesh_backdrop.dart';
import 'message_bubble.dart';
import 'thinking_indicator.dart';
import 'voice_conversation_screen.dart';
import 'welcome_view.dart';

/// The chat surface: header, message list or welcome hero, composer.
class ChatPage extends StatefulWidget {
  const ChatPage({
    required this.chat,
    required this.voice,
    required this.compact,
    required this.themeModeIcon,
    required this.onToggleTheme,
    required this.onShowAdmin,
    required this.onShowMemories,
    required this.onShowConnections,
    super.key,
  });

  final ChatController chat;
  final VoiceController voice;
  final bool compact;
  final IconData themeModeIcon;
  final VoidCallback onToggleTheme;
  final VoidCallback onShowAdmin;
  final VoidCallback onShowMemories;
  final VoidCallback onShowConnections;

  @override
  State<ChatPage> createState() => _ChatPageState();
}

class _ChatPageState extends State<ChatPage> {
  final _composer = TextEditingController();
  final _composerFocus = FocusNode();
  final _scroll = ScrollController();
  int _seenTick = 0;
  bool _voiceConversation = false;
  String _voiceLanguage = 'auto';

  ChatController get chat => widget.chat;
  VoiceController get voice => widget.voice;
  String get _speechOutputLanguage => _voiceLanguage == 'auto'
      ? (voice.transcriptionLanguage ?? chat.sttDefaultLanguage)
      : _voiceLanguage;

  @override
  void initState() {
    super.initState();
    chat.addListener(_onChatChanged);
    voice.addListener(_onVoiceChanged);
  }

  @override
  void dispose() {
    chat.removeListener(_onChatChanged);
    voice.removeListener(_onVoiceChanged);
    _composer.dispose();
    _composerFocus.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _onChatChanged() {
    if (chat.scrollTick == _seenTick) return;
    _seenTick = chat.scrollTick;
    WidgetsBinding.instance.addPostFrameCallback((_) => _scrollToEnd());
  }

  void _onVoiceChanged() {
    if (voice.error != null) {
      final message = voice.error!;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        ScaffoldMessenger.of(context)
          ..hideCurrentSnackBar()
          ..showSnackBar(SnackBar(content: Text(message)));
        voice.clearError();
      });
    }
  }

  void _scrollToEnd() {
    if (!_scroll.hasClients) return;
    final nearBottom =
        _scroll.position.pixels > _scroll.position.maxScrollExtent - 260;
    if (!nearBottom) return;
    _scroll.animateTo(
      _scroll.position.maxScrollExtent,
      duration: const Duration(milliseconds: 220),
      curve: Curves.easeOut,
    );
  }

  void _send() {
    final text = _composer.text.trim();
    if (text.isEmpty) return;
    _composer.clear();
    chat.send(text);
    _composerFocus.requestFocus();
  }

  Future<void> _openVoiceConversation() async {
    if (!chat.sttReady || !chat.ttsReady) return;
    setState(() => _voiceConversation = true);
    await Navigator.of(context).push<void>(
      PageRouteBuilder<void>(
        opaque: true,
        pageBuilder: (context, animation, secondaryAnimation) =>
            VoiceConversationScreen(
              voice: voice,
              chat: chat,
              language: _voiceLanguage,
              supportedLanguages: chat.sttLanguages,
              autoDetect: chat.sttAutoDetect,
              defaultLanguage: chat.sttDefaultLanguage,
              onLanguageChanged: (language) => setState(() {
                _voiceLanguage = language;
              }),
              onClose: () => Navigator.of(context).pop(),
            ),
        transitionsBuilder: (context, animation, secondaryAnimation, child) =>
            FadeTransition(opacity: animation, child: child),
      ),
    );
    if (mounted) setState(() => _voiceConversation = false);
  }

  void _usePrompt(String prompt) {
    _composer.value = TextEditingValue(
      text: prompt,
      selection: TextSelection.collapsed(offset: prompt.length),
    );
    _composerFocus.requestFocus();
  }

  Future<void> _attach() async {
    if (chat.busy) return;
    final picked = await FilePicker.pickFiles(
      type: FileType.custom,
      allowedExtensions: [
        'pdf',
        'png',
        'jpg',
        'jpeg',
        'tif',
        'tiff',
        'bmp',
        'webp',
        'txt',
        'md',
        'csv',
        'docx',
        'html',
        'htm',
      ],
    );
    if (picked.isEmpty) return;
    await chat.uploadFile(picked.single);
  }

  String? _questionForAnswer(int answerIndex) {
    for (var i = answerIndex - 1; i >= 0; i--) {
      if (chat.messages[i].isUser) return chat.messages[i].content;
    }
    return null;
  }

  Future<void> _teachDiya(String question, ChatMessage message) async {
    final correction = TextEditingController();
    var selectedScope = 'auto';
    final value = await showDialog<Map<String, String>>(
      context: context,
      builder: (dialogContext) => StatefulBuilder(
        builder: (context, setDialogState) => AlertDialog(
          title: const Text('Help Diya improve'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('What should Diya do differently?'),
              const SizedBox(height: DiyaSpacing.s3),
              TextField(
                controller: correction,
                autofocus: true,
                minLines: 2,
                maxLines: 5,
                maxLength: 1000,
                decoration: const InputDecoration(
                  hintText:
                      'Example: For science answers, use two short sentences.',
                ),
              ),
              const SizedBox(height: DiyaSpacing.s2),
              DropdownButtonFormField<String>(
                initialValue: selectedScope,
                decoration: const InputDecoration(labelText: 'Apply this to'),
                items: const [
                  DropdownMenuItem(value: 'auto', child: Text('Auto-detect')),
                  DropdownMenuItem(
                    value: 'question',
                    child: Text('This question only'),
                  ),
                  DropdownMenuItem(value: 'topic', child: Text('This topic')),
                  DropdownMenuItem(value: 'global', child: Text('All answers')),
                ],
                onChanged: (value) =>
                    setDialogState(() => selectedScope = value ?? 'auto'),
              ),
              const SizedBox(height: DiyaSpacing.s1),
              Text(
                '“I prefer…” applies broadly. “For science answers…” can be auto-detected as topic-specific. You can review or remove saved items in Things Diya remembers.',
                style: Theme.of(dialogContext).textTheme.bodySmall,
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(dialogContext, {
                'correction': correction.text.trim(),
                'scope': selectedScope,
              }),
              child: const Text('Save feedback'),
            ),
          ],
        ),
      ),
    );
    correction.dispose();
    final correctionText = value?['correction'] ?? '';
    if (correctionText.isEmpty) return;
    final scope = value?['scope'] ?? 'auto';
    final saved = await chat.saveCorrection(
      message: message,
      question: question,
      correction: correctionText,
      scope: scope,
    );
    if (saved && mounted) {
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(
          const SnackBar(
            content: Text(
              'Saved with that scope. Review or remove it in Things Diya remembers.',
            ),
          ),
        );
    }
  }

  Future<void> _markHelpful(String question, ChatMessage message) async {
    final saved = await chat.saveHelpfulFeedback(
      message: message,
      question: question,
    );
    if (saved && mounted) {
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(
          const SnackBar(
            content: Text('Thanks. Diya will learn from this answer style.'),
          ),
        );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        ChatHeader(
          model: chat.model,
          provider: chat.provider,
          mongoReady: chat.mongoReady,
          ttsReady: chat.ttsReady,
          sttReady: chat.sttReady,
          thinkMode: chat.deepThink,
          thinkModeAvailable: chat.deepThinkReady,
          onThinkModeChanged: chat.setDeepThink,
          themeModeIcon: widget.themeModeIcon,
          onToggleTheme: widget.onToggleTheme,
          onShowAdmin: widget.onShowAdmin,
          onShowConnections: widget.onShowConnections,
          onVoice: _openVoiceConversation,
          onRefresh: chat.refreshHealth,
          compact: widget.compact,
        ),
        Expanded(
          child: Stack(
            children: [
              // Keep the branded glow, but let chat and the empty state lead.
              // The stronger constellation treatment made the screen visually
              // busy and didn't match the calmer Stitch workspace.
              const Positioned.fill(child: MeshBackdrop(intensity: .12)),
              chat.messages.isEmpty
                  ? WelcomeView(
                      onPrompt: _usePrompt,
                      voiceReady: chat.sttReady || chat.ttsReady,
                      indexedChunks: chat.indexedChunks,
                      onAttach: _attach,
                    )
                  : _messageList(),
            ],
          ),
        ),
        if (chat.error != null)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: DiyaSpacing.s4),
            child: ErrorNote(message: chat.error!, onDismiss: chat.clearError),
          ),
        Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 1000),
            child: ComposerBar(
              controller: _composer,
              focusNode: _composerFocus,
              busy: chat.busy,
              recording: voice.recording,
              recordingSeconds: voice.recordingSeconds,
              deepThink: chat.deepThink,
              deepThinkAvailable: chat.deepThinkReady,
              savage: chat.savageActive,
              hacking: chat.hackingActive,
              sttReady: chat.sttReady,
              ttsReady: chat.ttsReady,
              voiceConversation: _voiceConversation,
              voiceLanguage: _voiceLanguage,
              supportedVoiceLanguages: chat.sttLanguages,
              voiceAutoDetect: chat.sttAutoDetect,
              defaultVoiceLanguage: chat.sttDefaultLanguage,
              onSend: _send,
              onStop: chat.stop,
              onAttach: _attach,
              onMicPressed: (language) =>
                  voice.toggleRecording(language: language),
              onVoiceLanguageChanged: (language) => setState(() {
                _voiceLanguage = language;
              }),
              onVoiceConversationChanged: (value) {
                if (value) {
                  _openVoiceConversation();
                } else {
                  setState(() => _voiceConversation = false);
                }
              },
              onDeepThinkChanged: chat.setDeepThink,
              onSavageChanged: chat.setSavage,
              onHackingChanged: chat.setHacking,
            ),
          ),
        ),
      ],
    );
  }

  Widget _messageList() {
    final showThinking =
        chat.busy &&
        chat.messages.isNotEmpty &&
        (chat.messages.last.isUser ||
            (chat.messages.last.streaming &&
                chat.messages.last.content.isEmpty));
    final itemCount = chat.messages.length + (showThinking ? 1 : 0);
    return LayoutBuilder(
      builder: (context, constraints) {
        final side = ((constraints.maxWidth - DiyaSpacing.contentMax) / 2)
            .clamp(DiyaSpacing.s5, double.infinity)
            .toDouble();
        return ListView.builder(
          controller: _scroll,
          padding: EdgeInsets.fromLTRB(side, DiyaSpacing.s5, side, DiyaSpacing.s5),
          itemCount: itemCount,
          itemBuilder: (context, index) {
            if (index == chat.messages.length) {
              return ThinkingIndicator(status: chat.activityStatus);
            }
            final message = chat.messages[index];
            final speakId = 'm$index';
            final question = message.isUser ? null : _questionForAnswer(index);
            return MessageBubble(
              message: message,
              speakId: speakId,
              modelLabel: message.isUser ? null : chat.model,
              ttsReady: chat.ttsReady,
              speaking: voice.speaking && voice.playingId == speakId,
              onSpeak: () => voice.toggleSpeak(
                speakId,
                message.content,
                language: _speechOutputLanguage,
              ),
              onImprove: question == null
                  ? null
                  : () => _teachDiya(question, message),
              onHelpful: question == null
                  ? null
                  : () => _markHelpful(question, message),
            );
          },
        );
      },
    );
  }
}
