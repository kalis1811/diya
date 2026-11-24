import 'dart:async';
import 'dart:collection';

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart';

import '../../api_client.dart';
import '../api/voice_session.dart';
import '../api/voice_sse.dart';
import '../voice/mic_capture.dart';

enum VoiceStage { idle, listening, transcribing, thinking, speaking, error }

/// Piper playback + Vosk capture state for the chat surface.
///
/// [api] is late-bound through a getter because the controller outlives
/// individual connections.
class VoiceController extends ChangeNotifier {
  VoiceController(
    this._api, {
    SpeechPlayback? playback,
    MicRecordingStarter? micRecordingStarter,
    MicStreamStarter? micStreamStarter,
    VoiceSessionOpener? voiceSessionOpener,
    this.onLiveEvent,
  }) : _playback = playback ?? AudioPlayerSpeechPlayback(),
       _micRecordingStarter = micRecordingStarter ?? startMicRecording,
       _micStreamStarter = micStreamStarter ?? startMicStream,
       _openLive =
           voiceSessionOpener ?? ((client) => client.openVoiceSession()) {
    _playbackCompletion = _playback.completed.listen(_onPlaybackCompleted);
  }

  final DiyaApiClient? Function() _api;
  final SpeechPlayback _playback;
  final MicRecordingStarter _micRecordingStarter;
  final MicStreamStarter _micStreamStarter;
  final VoiceSessionOpener _openLive;
  final void Function(VoiceEvent event)? onLiveEvent;
  late final StreamSubscription<void> _playbackCompletion;

  bool speaking = false;
  bool transcribing = false;
  String? playingId;
  bool recording = false;
  int recordingSeconds = 0;
  String? error;
  String? transcriptionLanguage;
  int speechCompletionCount = 0;
  VoiceStage stage = VoiceStage.idle;
  int spokenSegments = 0;

  // Live WebSocket session state.
  bool liveActive = false;
  bool liveConnecting = false;
  bool wakeAvailable = false;
  bool wakeEnabled = false;
  bool handsFree = false;
  String liveState = 'idle';
  String partial = '';
  Map<String, dynamic> lastTiming = const {};

  MicRecording? _activeRecording;
  String _recordingLanguage = 'auto';
  Timer? _recordingTicker;
  int _speechGeneration = 0;
  final Queue<Uint8List> _speechQueue = Queue<Uint8List>();
  bool _queueRunning = false;
  int _queueGeneration = 0;
  Completer<void>? _segmentCompletion;

  DiyaVoiceSession? _live;
  StreamSubscription<VoiceEvent>? _liveSub;
  MicStream? _mic;
  StreamSubscription<Uint8List>? _micSub;
  Completer<void>? _liveReady;

  bool get hasAudio => _api() != null;

  Future<void> toggleSpeak(
    String id,
    String text, {
    String language = 'en',
  }) async {
    if (speaking && playingId == id) {
      await stopSpeaking();
      return;
    }
    final client = _api();
    if (client == null || text.trim().isEmpty) return;
    await stopSpeaking();
    final generation = ++_speechGeneration;
    try {
      final bytes = await client.speak(text, language: language);
      if (generation != _speechGeneration) return;
      speaking = true;
      playingId = id;
      error = null;
      _notify();
      await _playback.play(bytes);
    } on DiyaApiException catch (e) {
      if (generation != _speechGeneration) return;
      speaking = false;
      playingId = null;
      error = e.message;
      _notify();
    } catch (_) {
      if (generation != _speechGeneration) return;
      speaking = false;
      playingId = null;
      error = 'Diya could not play this voice reply.';
      _notify();
    }
  }

  Future<void> stopSpeaking() async {
    _speechGeneration++;
    _queueGeneration++;
    _speechQueue.clear();
    final completion = _segmentCompletion;
    if (completion != null && !completion.isCompleted) completion.complete();
    _segmentCompletion = null;
    final wasSpeaking = speaking;
    speaking = false;
    playingId = null;
    if (stage == VoiceStage.speaking) stage = VoiceStage.idle;
    if (wasSpeaking) {
      await _playback.stop();
      _notify();
    }
  }

  void _onPlaybackCompleted(void _) {
    final completion = _segmentCompletion;
    if (completion != null && !completion.isCompleted) {
      completion.complete();
      return;
    }
    if (!speaking) return;
    speaking = false;
    playingId = null;
    stage = VoiceStage.idle;
    speechCompletionCount++;
    _notify();
  }

  void enqueueSegment(Uint8List bytes) {
    if (bytes.isEmpty) return;
    _speechQueue.add(bytes);
    if (!_queueRunning) unawaited(_drainSpeechQueue());
  }

  void markThinking() {
    stage = VoiceStage.thinking;
    _notify();
  }

  Future<void> _drainSpeechQueue() async {
    if (_queueRunning) return;
    _queueRunning = true;
    final generation = ++_queueGeneration;
    try {
      while (_speechQueue.isNotEmpty && generation == _queueGeneration) {
        final bytes = _speechQueue.removeFirst();
        final finished = Completer<void>();
        _segmentCompletion = finished;
        speaking = true;
        playingId = 'voice';
        stage = VoiceStage.speaking;
        _notify();
        await _playback.play(bytes);
        await finished.future;
        spokenSegments++;
      }
    } on Object {
      stage = VoiceStage.error;
      error = 'Diya could not play this voice reply.';
    } finally {
      _queueRunning = false;
      _segmentCompletion = null;
      if (generation == _queueGeneration) {
        speaking = false;
        playingId = null;
        if (stage == VoiceStage.speaking) stage = VoiceStage.idle;
        if (spokenSegments > 0) speechCompletionCount++;
        _notify();
      }
    }
  }

  /// Toggles the mic. Returns transcript text when a recording finishes,
  /// null otherwise (start/cancel paths).
  Future<String?> toggleRecording({String language = 'auto'}) async {
    if (recording) {
      return _finishRecording();
    }
    final client = _api();
    if (client == null) return null;
    MicRecording? session;
    try {
      session = await _micRecordingStarter();
    } on Exception {
      error = 'Could not start the microphone. Check microphone permission and try again.';
      stage = VoiceStage.error;
      _notify();
      return null;
    }
    if (session == null) {
      error = 'The microphone is not available on this device.';
      _notify();
      return null;
    }
    _activeRecording = session;
    _recordingLanguage = language;
    transcriptionLanguage = null;
    recording = true;
    recordingSeconds = 0;
    error = null;
    stage = VoiceStage.listening;
    _recordingTicker = Timer.periodic(const Duration(seconds: 1), (timer) {
      recordingSeconds = timer.tick;
      _notify();
    });
    _notify();
    return null;
  }

  /// Starts a recording, or finishes it and returns the WAV bytes.
  /// Returns null when a recording was started (or nothing was captured).
  Future<Uint8List?> toggleRecordingForTurn({String language = 'auto'}) async {
    if (!recording) {
      await toggleRecording(language: language);
      return null;
    }
    final session = _activeRecording;
    _activeRecording = null;
    _recordingTicker?.cancel();
    _recordingTicker = null;
    recording = false;
    _notify();
    Uint8List? bytes;
    try {
      bytes = await session?.stop();
    } on Exception {
      error = 'Could not finish the recording. Try again.';
      stage = VoiceStage.error;
      _notify();
      return null;
    }
    stage = bytes == null ? VoiceStage.error : VoiceStage.thinking;
    _notify();
    return bytes;
  }

  Future<String?> _finishRecording() async {
    final session = _activeRecording;
    _activeRecording = null;
    _recordingTicker?.cancel();
    _recordingTicker = null;
    recording = false;
    _notify();
    if (session == null) return null;
    Uint8List? bytes;
    try {
      bytes = await session.stop();
    } on Exception {
      error = 'Could not finish the recording. Try again.';
      stage = VoiceStage.error;
      _notify();
      return null;
    }
    if (bytes == null) return null;
    transcribing = true;
    stage = VoiceStage.transcribing;
    _notify();
    try {
      final result = await _api()!.transcribe(
        bytes,
        language: _recordingLanguage,
      );
      transcriptionLanguage = result['language']?.toString();
      return result['text']?.toString();
    } on DiyaApiException catch (e) {
      error = e.message;
      _notify();
      return null;
    } on Exception {
      error = 'Could not reach Diya to transcribe this recording. Check the connection and try again.';
      _notify();
      return null;
    } finally {
      transcribing = false;
      stage = VoiceStage.idle;
      _notify();
    }
  }

  /// Stops an in-progress capture without transcribing or sending it.
  Future<void> cancelRecording() async {
    final session = _activeRecording;
    _activeRecording = null;
    _recordingTicker?.cancel();
    _recordingTicker = null;
    recording = false;
    stage = VoiceStage.idle;
    _notify();
    await session?.stop();
  }

  /// Opens the live voice session: mints a token, connects the WebSocket,
  /// sends hello, then streams PCM frames from the microphone.
  Future<void> startLiveSession({
    String language = 'auto',
    String? conversationId,
    bool? savage,
    bool? hacking,
  }) async {
    if (liveActive || liveConnecting) return;
    final client = _api();
    if (client == null) return;
    liveConnecting = true;
    error = null;
    partial = '';
    liveState = 'idle';
    _notify();
    try {
      final session = await _openLive(client);
      _live = session;
      final ready = Completer<void>();
      _liveReady = ready;
      _liveSub = session.events.listen(
        _onLiveEvent,
        onError: _onLiveError,
        onDone: _onLiveDone,
        cancelOnError: true,
      );
      final hello = <String, dynamic>{
        'type': 'hello',
        'language': language,
        'wake': wakeEnabled,
        'hands_free': handsFree,
      };
      if (conversationId != null) hello['conversation_id'] = conversationId;
      if (savage != null) hello['savage'] = savage;
      if (hacking != null) hello['hacking'] = hacking;
      session.send(hello);
      await ready.future.timeout(const Duration(seconds: 12));
      final mic = await _micStreamStarter();
      if (mic == null) {
        error = 'The microphone is not available on this device.';
        await stopLiveSession(keepError: true);
        return;
      }
      _mic = mic;
      _micSub = mic.frames.listen((frame) => _live?.sendAudio(frame));
      liveActive = true;
      liveConnecting = false;
      _applyServerState(wakeEnabled ? 'wake_listening' : 'listening');
      _notify();
    } on TimeoutException {
      error =
          'The voice session did not become ready. Check that Diya is running.';
      await stopLiveSession(keepError: true);
    } on DiyaApiException catch (e) {
      error = e.message;
      await stopLiveSession(keepError: true);
    } catch (e) {
      error = 'Could not start the voice session: $e';
      await stopLiveSession(keepError: true);
    }
  }

  Future<void> stopLiveSession({bool keepError = false}) async {
    await _teardownLive();
    liveActive = false;
    liveConnecting = false;
    liveState = 'idle';
    partial = '';
    speaking = false;
    playingId = null;
    if (stage != VoiceStage.error) stage = VoiceStage.idle;
    if (!keepError) error = null;
    _notify();
  }

  /// Releases the socket and microphone without touching controller state,
  /// so [dispose] can shut down without notifying after disposal.
  Future<void> _teardownLive() async {
    _liveReady = null;
    await _releaseMic();
    final subscription = _liveSub;
    _liveSub = null;
    // Listener removal is synchronous; the returned future can lag in some
    // zones, so do not block teardown on it.
    final cancelled = subscription?.cancel();
    if (cancelled != null) unawaited(cancelled);
    final session = _live;
    _live = null;
    if (session != null) {
      session.send({'type': 'close'});
      await session.close();
    }
  }

  Future<void> setHandsFree(bool value) async {
    handsFree = value;
    _live?.send({'type': 'mode', 'hands_free': value});
    if (value && liveActive && liveState == 'idle') {
      _live?.send({'type': 'listen'});
    }
    _notify();
  }

  Future<void> setWake(bool value) async {
    if (value && !wakeAvailable) return;
    wakeEnabled = value;
    _live?.send({'type': 'mode', 'wake': value});
    _notify();
  }

  void sendListen() => _live?.send({'type': 'listen'});

  void sendStop() => _live?.send({'type': 'stop'});

  /// Cancels the spoken answer and any queued playback immediately.
  Future<void> interruptLive() async {
    _live?.send({'type': 'interrupt'});
    await stopSpeaking();
  }

  Future<void> _releaseMic() async {
    final sub = _micSub;
    _micSub = null;
    final cancelled = sub?.cancel();
    if (cancelled != null) unawaited(cancelled);
    final mic = _mic;
    _mic = null;
    await mic?.stop();
  }

  void _applyServerState(String state) {
    liveState = state;
    switch (state) {
      case 'wake_listening':
      case 'listening':
        stage = VoiceStage.listening;
        speaking = false;
      case 'thinking':
        stage = VoiceStage.thinking;
        speaking = false;
      case 'speaking':
        stage = VoiceStage.speaking;
        speaking = true;
      case 'idle':
        stage = VoiceStage.idle;
        speaking = false;
    }
  }

  void _onLiveEvent(VoiceEvent event) {
    switch (event.type) {
      case VoiceEventType.ready:
        wakeAvailable = event.wake;
        if (!event.wake) wakeEnabled = false;
        handsFree = event.handsFree;
        final ready = _liveReady;
        if (ready != null && !ready.isCompleted) ready.complete();
        _notify();
        return;
      case VoiceEventType.status:
        _applyServerState(event.text);
        _notify();
        return;
      case VoiceEventType.wake:
        partial = '';
        _applyServerState('listening');
        _notify();
        return;
      case VoiceEventType.partial:
        partial = event.text;
        if (event.text.isNotEmpty && liveState == 'idle') {
          _applyServerState('listening');
        }
        _notify();
        return;
      case VoiceEventType.transcript:
        partial = '';
        _applyServerState('thinking');
        _notify();
      case VoiceEventType.delta:
        if (liveState != 'speaking') _applyServerState('thinking');
        _notify();
      case VoiceEventType.audio:
        _applyServerState('speaking');
        _notify();
      case VoiceEventType.finalEvent:
        lastTiming = event.timing;
        _applyServerState(handsFree ? 'listening' : 'idle');
        // The server sends final once the last WAV is queued, not played.
        speaking = _queueRunning || _speechQueue.isNotEmpty;
        _notify();
      case VoiceEventType.speechError:
        error = 'Voice playback is unavailable: ${event.detail}';
        _notify();
        return;
      case VoiceEventType.error:
        if (liveState == 'thinking' || liveState == 'speaking') {
          error = event.detail.isEmpty
              ? 'Diya could not answer that.'
              : event.detail;
          onLiveEvent?.call(event);
        } else if (event.detail.isNotEmpty) {
          error = event.detail;
        }
        _notify();
        return;
      case VoiceEventType.unknown:
        return;
    }
    onLiveEvent?.call(event);
  }

  void _onLiveDone() {
    final wasActive = liveActive;
    _liveSub = null;
    _live = null;
    liveActive = false;
    liveConnecting = false;
    _applyServerState('idle');
    stage = VoiceStage.idle;
    final ready = _liveReady;
    if (ready != null && !ready.isCompleted) {
      ready.completeError(
        const DiyaApiException('The voice session closed before it was ready.'),
      );
    }
    if (wasActive && error == null) error = 'The voice session ended.';
    _notify();
    unawaited(_releaseMic());
  }

  void _onLiveError(Object failure) {
    final message = failure is DiyaApiException
        ? failure.message
        : 'The voice session failed: $failure';
    error = message;
    liveActive = false;
    liveConnecting = false;
    _applyServerState('idle');
    stage = VoiceStage.error;
    final ready = _liveReady;
    if (ready != null && !ready.isCompleted) ready.completeError(failure);
    _notify();
    unawaited(_releaseMic());
  }

  void clearError() {
    error = null;
    _notify();
  }

  /// Async teardown can outlive the widget that owns this controller.
  bool _disposed = false;

  void _notify() {
    if (_disposed) return;
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    unawaited(_teardownLive());
    unawaited(_playbackCompletion.cancel());
    unawaited(_playback.dispose());
    _recordingTicker?.cancel();
    super.dispose();
  }
}

abstract interface class SpeechPlayback {
  Stream<void> get completed;
  Future<void> play(Uint8List bytes);
  Future<void> stop();
  Future<void> dispose();
}

typedef MicRecordingStarter = Future<MicRecording?> Function();
typedef VoiceSessionOpener = Future<DiyaVoiceSession> Function(
  DiyaApiClient client,
);

class AudioPlayerSpeechPlayback implements SpeechPlayback {
  AudioPlayerSpeechPlayback() : _player = AudioPlayer();

  final AudioPlayer _player;

  @override
  Stream<void> get completed => _player.onPlayerComplete;

  @override
  Future<void> play(Uint8List bytes) => _player.play(BytesSource(bytes));

  @override
  Future<void> stop() => _player.stop();

  @override
  Future<void> dispose() => _player.dispose();
}
