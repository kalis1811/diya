import 'dart:async';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../../api_client.dart';
import '../api/voice_sse.dart';

/// One turn in the chat surface. Mutable so a streaming answer can grow
/// token-by-token without rebuilding the whole list.
class ChatMessage {
  ChatMessage({
    required this.role,
    required this.content,
    List<Map<String, dynamic>>? sources,
    this.streaming = false,
    this.timing = const {},
    this.correctionSaved = false,
    this.helpfulFeedbackSaved = false,
  }) : sources = sources ?? [];

  final String role;
  String content;
  List<Map<String, dynamic>> sources;
  bool streaming;
  Map<String, dynamic> timing;
  bool correctionSaved;
  bool helpfulFeedbackSaved;

  bool get isUser => role == 'user';
}

/// Session state for one Diya connection: health, conversations, messages,
/// streaming query lifecycle.
class ChatController extends ChangeNotifier {
  DiyaApiClient? _api;
  StreamSubscription<QueryEvent>? _querySub;
  StreamSubscription<VoiceEvent>? _voiceSub;
  final StreamController<Uint8List> _voiceAudio =
      StreamController<Uint8List>.broadcast();
  DateTime _lastFlush = DateTime.fromMillisecondsSinceEpoch(0);
  DateTime? _lastQuestionSubmittedAt;
  String? _lastQuestionSubmitted;
  final StringBuffer _pendingDeltas = StringBuffer();
  ChatMessage? _streamingMessage;

  List<ChatMessage> messages = [];
  List<Map<String, dynamic>> conversations = [];
  Map<String, dynamic>? health;
  String? conversationId;
  String? error;
  bool connecting = false;
  bool busy = false;
  String activityStatus = 'Thinking through your question';
  bool deepThink = false;
  bool savageActive = false;
  bool? _savageOverride;
  bool hackingActive = false;
  bool? _hackingOverride;
  bool _claimingWebTrainingPrompt = false;

  /// Bumped whenever the message list should scroll down (new content).
  int scrollTick = 0;

  static const _flushInterval = Duration(milliseconds: 80);

  DiyaApiClient? get api => _api;

  /// Sentence-sized WAV segments for the current voice answer.
  Stream<Uint8List> get voiceAudio => _voiceAudio.stream;
  bool get connected => _api != null;
  bool get mongoReady =>
      (health?['storage']?.toString() ?? '').startsWith('MongoDB connected');
  bool get ttsReady => health?['voice']?['tts'] == 'ready';
  bool get sttReady => health?['voice']?['stt'] == 'ready';
  List<String> get sttLanguages =>
      (health?['voice']?['languages'] as List? ?? const ['en'])
          .map((language) => language.toString())
          .toList();
  bool get sttAutoDetect =>
      health?['voice']?['auto_language_detection'] == true;
  String get sttDefaultLanguage =>
      health?['voice']?['default_language']?.toString() ?? 'en';
  bool get deepThinkReady => health?['thinking']?['available'] == true;
  String get model => health?['model']?.toString() ?? '';
  String get provider => health?['provider']?.toString() ?? '';
  int get indexedChunks => health?['indexed_chunks'] as int? ?? 0;

  Future<void> connect(
    String baseUrl,
    String username,
    String password, {
    http.Client? httpClient,
  }) async {
    final normalized = baseUrl.trim().replaceFirst(RegExp(r'/+$'), '');
    final uri = Uri.tryParse(normalized);
    const localHosts = {'localhost', '127.0.0.1', '::1', '10.0.2.2'};
    if (uri == null ||
        !uri.hasAuthority ||
        uri.host.isEmpty ||
        !{'http', 'https'}.contains(uri.scheme) ||
        uri.userInfo.isNotEmpty) {
      error = 'Enter a valid Diya server address using HTTP or HTTPS.';
      notifyListeners();
      return;
    }
    if (uri.scheme == 'http' && !localHosts.contains(uri.host.toLowerCase())) {
      error =
          'Use HTTPS for a remote Diya server to protect your login password.';
      notifyListeners();
      return;
    }
    connecting = true;
    error = null;
    notifyListeners();
    final client = DiyaApiClient(
      baseUrl: normalized,
      username: username.trim(),
      password: password,
      client: httpClient,
    );
    try {
      await client.get('/about');
      health = await client.get('/health');
      _api = client;
      connecting = false;
      notifyListeners();
      await refreshConversations();
      await refreshHealth();
    } catch (e) {
      client.close();
      connecting = false;
      error = e is DiyaApiException
          ? e.message
          : 'Could not reach Diya. Check the server address and try again.';
      notifyListeners();
    }
  }

  void disconnect() {
    _querySub?.cancel();
    _api?.close();
    _api = null;
    messages = [];
    conversations = [];
    health = null;
    conversationId = null;
    error = null;
    busy = false;
    activityStatus = '';
    savageActive = false;
    _savageOverride = null;
    hackingActive = false;
    _hackingOverride = null;
    notifyListeners();
  }

  Future<void> refreshHealth() async {
    final client = _api;
    if (client == null) return;
    try {
      health = await client.get('/health');
      notifyListeners();
      await _claimWebTrainingPrompt(client);
    } on Exception {
      // A transient health failure must not tear down the chat surface.
    }
  }

  Future<void> _claimWebTrainingPrompt(DiyaApiClient client) async {
    final learning = health?['web_learning'] as Map?;
    if (_claimingWebTrainingPrompt ||
        learning?['threshold_reached'] != true ||
        learning?['training_prompted'] == true) {
      return;
    }
    _claimingWebTrainingPrompt = true;
    try {
      final result = await client.post('/web-learning/training-prompt', {});
      final prompt = result['prompt']?.toString();
      if (prompt != null && prompt.isNotEmpty) {
        messages.add(ChatMessage(role: 'assistant', content: prompt));
        scrollTick++;
        health = await client.get('/health');
        notifyListeners();
      }
    } on Exception {
      // A threshold reminder can be retried on the next health refresh.
    } finally {
      _claimingWebTrainingPrompt = false;
    }
  }

  Future<void> refreshConversations() async {
    final client = _api;
    if (client == null || !mongoReady) {
      conversations = [];
      notifyListeners();
      return;
    }
    try {
      final result = await client.get('/conversations');
      conversations = (result['conversations'] as List? ?? [])
          .cast<Map<String, dynamic>>();
      notifyListeners();
    } on Exception {
      // Keep the last known list; the next refresh will retry.
    }
  }

  Future<void> newConversation() async {
    if (busy) return;
    error = null;
    _querySub?.cancel();
    conversationId = null;
    savageActive = false;
    _savageOverride = null;
    hackingActive = false;
    _hackingOverride = null;
    if (mongoReady && _api != null) {
      try {
        final result = await _api!.post('/conversations', {});
        conversationId = result['id']?.toString();
      } on DiyaApiException catch (e) {
        error = e.message;
      } on Exception {
        error = 'Could not save this conversation. Check the connection and try again.';
      }
    }
    messages = [];
    notifyListeners();
    await refreshConversations();
  }

  Future<void> openConversation(String id) async {
    if (busy || _api == null) return;
    try {
      final result = await _api!.get(
        '/conversations/${Uri.encodeComponent(id)}',
      );
      conversationId = id;
      savageActive = result['savage'] == true;
      _savageOverride = null;
      hackingActive = result['hacking'] == true;
      _hackingOverride = null;
      messages = (result['messages'] as List? ?? [])
          .whereType<Map>()
          .map(
            (m) => ChatMessage(
              role: m['role']?.toString() ?? 'assistant',
              content: m['content']?.toString() ?? '',
              sources: (m['sources'] as List? ?? [])
                  .whereType<Map>()
                  .map((s) => Map<String, dynamic>.from(s))
                  .toList(),
            ),
          )
          .toList();
      error = null;
      notifyListeners();
      scrollTick++;
    } on DiyaApiException catch (e) {
      error = e.message;
      notifyListeners();
    }
  }

  Future<void> deleteConversation(String id) async {
    try {
      await _api?.delete('/conversations/${Uri.encodeComponent(id)}');
      if (conversationId == id) {
        conversationId = null;
        messages = [];
      }
      await refreshConversations();
    } on DiyaApiException catch (e) {
      error = e.message;
      notifyListeners();
    }
  }

  Future<bool> saveCorrection({
    required ChatMessage message,
    required String question,
    required String correction,
    String scope = 'auto',
  }) async {
    final client = _api;
    if (client == null || correction.trim().isEmpty) return false;
    try {
      await client.submitFeedback(
        question: question,
        correction: correction.trim(),
        scope: scope,
      );
      message.correctionSaved = true;
      notifyListeners();
      return true;
    } on DiyaApiException catch (e) {
      error = e.message;
      notifyListeners();
      return false;
    } catch (_) {
      error = 'Could not save that correction. Please try again.';
      notifyListeners();
      return false;
    }
  }

  Future<bool> saveHelpfulFeedback({
    required ChatMessage message,
    required String question,
  }) async {
    final client = _api;
    if (client == null || message.content.trim().isEmpty) return false;
    try {
      await client.submitHelpfulFeedback(
        question: question,
        answer: message.content.length > 1000
            ? message.content.substring(0, 1000)
            : message.content,
      );
      message.helpfulFeedbackSaved = true;
      notifyListeners();
      return true;
    } on DiyaApiException catch (e) {
      error = e.message;
      notifyListeners();
      return false;
    } catch (_) {
      error = 'Could not save that feedback. Please try again.';
      notifyListeners();
      return false;
    }
  }

  void setDeepThink(bool value) {
    deepThink = value;
    notifyListeners();
  }

  Future<void> setSavage(bool value) async {
    final client = _api;
    final id = conversationId;
    savageActive = value;
    notifyListeners();
    if (client == null || id == null || !mongoReady) {
      _savageOverride = value;
      return;
    }
    try {
      final result = await client.setConversationMode(id, savage: value);
      savageActive = result['savage'] == true;
      _savageOverride = null;
    } on DiyaApiException catch (e) {
      savageActive = !value;
      error = e.message;
    }
    notifyListeners();
  }

  Future<void> setHacking(bool value) async {
    final client = _api;
    final id = conversationId;
    hackingActive = value;
    notifyListeners();
    if (client == null || id == null || !mongoReady) {
      _hackingOverride = value;
      return;
    }
    try {
      final result = await client.setConversationMode(id, hacking: value);
      hackingActive = result['hacking'] == true;
      _hackingOverride = null;
    } on DiyaApiException catch (e) {
      hackingActive = !value;
      error = e.message;
    }
    notifyListeners();
  }

  List<Map<String, String>> _historyPayload() {
    final priorMessages = messages
        .where(
          (message) =>
              !message.streaming &&
              (message.role == 'user' || message.role == 'assistant') &&
              message.content.trim().isNotEmpty,
        )
        .toList();
    final historyStart = priorMessages.length > 8
        ? priorMessages.length - 8
        : 0;
    return priorMessages.skip(historyStart).map((message) {
      final codePoints = message.content.runes.toList();
      final content = codePoints.length > 2000
          ? String.fromCharCodes(codePoints.skip(codePoints.length - 2000))
          : message.content;
      return <String, String>{'role': message.role, 'content': content};
    }).toList();
  }

  /// Sends [question] and streams Diya's reply into a new assistant message.
  Future<void> send(String question) async {
    final client = _api;
    final text = question.trim();
    if (text.isEmpty || busy || client == null) return;
    final now = DateTime.now();
    if (text == _lastQuestionSubmitted &&
        _lastQuestionSubmittedAt != null &&
        now.difference(_lastQuestionSubmittedAt!) <
            const Duration(milliseconds: 900)) {
      return;
    }
    _lastQuestionSubmitted = text;
    _lastQuestionSubmittedAt = now;
    final history = _historyPayload();
    messages.add(ChatMessage(role: 'user', content: text));
    busy = true;
    activityStatus = 'Understanding your question';
    error = null;
    _streamingMessage = ChatMessage(
      role: 'assistant',
      content: '',
      streaming: true,
    );
    messages.add(_streamingMessage!);
    _lastFlush = DateTime.now();
    scrollTick++;
    notifyListeners();

    final stream = client.queryStream(
      question: text,
      deepThink: deepThink,
      conversationId: mongoReady ? conversationId : null,
      history: history,
      savage: conversationId == null ? _savageOverride : null,
      hacking: conversationId == null ? _hackingOverride : null,
    );
    _querySub = stream.listen(
      _onEvent,
      onError: _onStreamError,
      onDone: _onStreamDone,
    );
  }

  /// Sends one recorded utterance; transcript and audio arrive as events.
  Future<void> sendVoice(Uint8List wav, {required String language}) async {
    final client = _api;
    if (wav.isEmpty || busy || client == null) return;
    busy = true;
    activityStatus = 'Understanding your speech';
    error = null;
    _streamingMessage = null;
    _lastFlush = DateTime.now();
    notifyListeners();
    _voiceSub = client
        .voiceAskStream(
          wav,
          language: language,
          deepThink: deepThink,
          conversationId: mongoReady ? conversationId : null,
          history: _historyPayload(),
        )
        .listen(
          handleVoiceEvent,
          onError: _onStreamError,
          onDone: _onStreamDone,
        );
  }

  void handleVoiceEvent(VoiceEvent event) {
    if (event.isTranscript) {
      final text = event.text.trim();
      if (text.isNotEmpty) {
        messages.add(ChatMessage(role: 'user', content: text));
      }
      _streamingMessage = ChatMessage(
        role: 'assistant',
        content: '',
        streaming: true,
      );
      messages.add(_streamingMessage!);
      busy = true;
      activityStatus = 'Thinking through your question';
      scrollTick++;
      notifyListeners();
    } else if (event.isDelta) {
      _pendingDeltas.write(event.text);
      _flushDeltas();
    } else if (event.isAudio) {
      final audio = event.audio;
      if (audio != null && audio.isNotEmpty) _voiceAudio.add(audio);
    } else if (event.isSpeechError) {
      error = 'Voice playback is unavailable: ${event.detail}';
      notifyListeners();
    } else if (event.isFinal) {
      _flushDeltas(force: true);
      final message = _streamingMessage;
      if (message != null) {
        if (message.content.trim().isEmpty) {
          messages.remove(message);
          error = 'Diya returned an empty answer. Please try again.';
        }
        message.streaming = false;
        message.sources = event.sources;
        message.timing = event.timing;
      }
      _streamingMessage = null;
      _voiceSub = null;
      busy = false;
      activityStatus = '';
      unawaited(refreshConversations());
      unawaited(refreshHealth());
      scrollTick++;
      notifyListeners();
    } else if (event.isError) {
      _finishWithError(
        event.detail.isEmpty ? 'Diya could not answer that.' : event.detail,
      );
    }
  }

  /// Stops the in-flight answer early; the partial text stays visible.
  void stop() {
    if (!busy) return;
    _querySub?.cancel();
    _querySub = null;
    _voiceSub?.cancel();
    _voiceSub = null;
    busy = false;
    activityStatus = '';
    _flushDeltas(force: true);
    _streamingMessage?.streaming = false;
    _streamingMessage = null;
    notifyListeners();
  }

  Future<void> uploadFile(PlatformFile file) async {
    final client = _api;
    if (client == null || busy) return;
    messages.add(
      ChatMessage(role: 'user', content: 'Please read this file: ${file.name}'),
    );
    busy = true;
    error = null;
    scrollTick++;
    notifyListeners();
    try {
      final result = await client.upload(
        file,
        conversationId: mongoReady ? conversationId : null,
      );
      messages.add(
        ChatMessage(
          role: 'assistant',
          content:
              result['summary']?.toString() ??
              'The file was read, but no summary was returned.',
          sources: (result['sources'] as List? ?? [])
              .whereType<Map>()
              .map((s) => Map<String, dynamic>.from(s))
              .toList(),
        ),
      );
      await refreshConversations();
      unawaited(refreshHealth());
    } on DiyaApiException catch (e) {
      error = e.message;
    } catch (_) {
      error = 'Could not read the file. Try another file.';
    } finally {
      busy = false;
      scrollTick++;
      notifyListeners();
    }
  }

  void clearError() {
    error = null;
    notifyListeners();
  }

  void _onEvent(QueryEvent event) {
    if (event.isMode) {
      savageActive = event.savage;
      if (!mongoReady) _savageOverride = event.savage;
      hackingActive = event.hacking;
      if (!mongoReady) _hackingOverride = event.hacking;
      notifyListeners();
    } else if (event.isStatus) {
      activityStatus = event.status;
      notifyListeners();
    } else if (event.isDelta) {
      _pendingDeltas.write(event.text);
      _flushDeltas();
    } else if (event.isFinal) {
      _flushDeltas(force: true);
      final message = _streamingMessage;
      if (message != null) {
        if (message.content.trim().isEmpty) {
          messages.remove(message);
          error = 'Diya returned an empty answer. Please try again.';
        }
        message.streaming = false;
        message.sources = event.sources;
        message.timing = event.timing;
      }
      _streamingMessage = null;
      busy = false;
      activityStatus = '';
      _querySub = null;
      unawaited(refreshConversations());
      unawaited(refreshHealth());
      scrollTick++;
      notifyListeners();
    } else if (event.isError) {
      _finishWithError(event.detail);
    }
  }

  void _onStreamError(Object e) {
    _finishWithError(
      e is DiyaApiException ? e.message : 'The stream failed: $e',
    );
  }

  void _onStreamDone() {
    if (!busy) return;
    busy = false;
    activityStatus = '';
    _flushDeltas(force: true);
    if (_streamingMessage?.content.trim().isEmpty ?? false) {
      messages.remove(_streamingMessage);
      error = 'Diya returned an empty answer. Please try again.';
    }
    _streamingMessage?.streaming = false;
    _streamingMessage = null;
    notifyListeners();
  }

  void _finishWithError(String message) {
    busy = false;
    activityStatus = '';
    _flushDeltas(force: true);
    if (_streamingMessage?.content.trim().isEmpty ?? false) {
      messages.remove(_streamingMessage);
    }
    _streamingMessage?.streaming = false;
    _streamingMessage = null;
    _querySub = null;
    _voiceSub = null;
    error = message;
    notifyListeners();
  }

  void _flushDeltas({bool force = false}) {
    final now = DateTime.now();
    if (!force && now.difference(_lastFlush) < _flushInterval) return;
    if (_pendingDeltas.isEmpty) return;
    _streamingMessage?.content += _pendingDeltas.toString();
    _pendingDeltas.clear();
    _lastFlush = now;
    scrollTick++;
    notifyListeners();
  }

  @override
  void dispose() {
    _querySub?.cancel();
    _voiceSub?.cancel();
    _voiceAudio.close();
    _api?.close();
    super.dispose();
  }
}
