import 'dart:async';
import 'dart:convert';

import 'package:diya_frontend/api_client.dart';
import 'package:diya_frontend/src/api/voice_session.dart';
import 'package:diya_frontend/src/api/voice_sse.dart';
import 'package:diya_frontend/src/state/chat_controller.dart';
import 'package:diya_frontend/src/state/voice_controller.dart';
import 'package:diya_frontend/src/theme/diya_tokens.dart';
import 'package:diya_frontend/src/voice/mic_capture.dart';
import 'package:diya_frontend/src/widgets/voice_conversation_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('playback completion resets speaking state exactly once', () async {
    final playback = _FakeSpeechPlayback();
    final api = _api(
      MockClient(
        (_) async => http.Response.bytes(Uint8List.fromList([1, 2, 3]), 200),
      ),
    );
    final voice = VoiceController(() => api, playback: playback);
    addTearDown(() {
      voice.dispose();
      api.close();
    });

    await voice.toggleSpeak('reply-1', 'Hello there.');
    expect(voice.speaking, isTrue);
    expect(voice.playingId, 'reply-1');

    playback.finish();
    await Future<void>.delayed(Duration.zero);

    expect(voice.speaking, isFalse);
    expect(voice.playingId, isNull);
    expect(voice.speechCompletionCount, 1);
  });

  test('stopping while audio is loading prevents stale playback', () async {
    final response = Completer<http.Response>();
    final playback = _FakeSpeechPlayback();
    final api = _api(MockClient((_) => response.future));
    final voice = VoiceController(() => api, playback: playback);
    addTearDown(() {
      voice.dispose();
      api.close();
    });

    final request = voice.toggleSpeak('reply-1', 'Hello there.');
    await Future<void>.delayed(Duration.zero);
    await voice.stopSpeaking();
    response.complete(http.Response.bytes(Uint8List.fromList([1, 2, 3]), 200));
    await request;

    expect(playback.lastAudio, isNull);
    expect(voice.speaking, isFalse);
  });

  test('live session streams events, handles modes and interrupts', () async {
    final playback = _FakeSpeechPlayback();
    final session = _FakeVoiceSession();
    final mic = _FakeMicStream();
    final api = _api(MockClient((_) async => http.Response('{}', 200)));
    final forwarded = <VoiceEventType>[];
    final voice = VoiceController(
      () => api,
      playback: playback,
      micStreamStarter: () async => mic,
      voiceSessionOpener: (_) async => session,
      onLiveEvent: (event) => forwarded.add(event.type),
    );
    addTearDown(() {
      voice.dispose();
      api.close();
    });

    final starting = voice.startLiveSession(language: 'en', hacking: true);
    await Future<void>.delayed(Duration.zero);
    final hello = session.sent.single;
    expect(hello['type'], 'hello');
    expect(hello['language'], 'en');
    expect(hello['hacking'], isTrue);
    session.emit(const VoiceEvent(type: VoiceEventType.ready, wake: true));
    await starting;

    expect(voice.liveActive, isTrue);
    expect(voice.wakeAvailable, isTrue);
    expect(voice.wakeEnabled, isFalse);
    expect(voice.liveState, 'listening');

    session.emit(const VoiceEvent(type: VoiceEventType.partial, text: 'hello'));
    await Future<void>.delayed(Duration.zero);
    expect(voice.partial, 'hello');

    session.emit(
      const VoiceEvent(
        type: VoiceEventType.transcript,
        text: 'Hello Diya',
        language: 'en',
      ),
    );
    await Future<void>.delayed(Duration.zero);
    expect(voice.partial, isEmpty);
    expect(voice.liveState, 'thinking');

    session.emit(
      VoiceEvent(type: VoiceEventType.audio, audio: Uint8List(0)),
    );
    await Future<void>.delayed(Duration.zero);
    expect(voice.liveState, 'speaking');
    expect(voice.speaking, isTrue);

    await voice.interruptLive();
    expect(playback.stopped, isTrue);
    expect(session.sent.any((m) => m['type'] == 'interrupt'), isTrue);

    session.emit(
      const VoiceEvent(
        type: VoiceEventType.delta,
        text: 'Hello back.',
      ),
    );
    session.emit(
      const VoiceEvent(
        type: VoiceEventType.finalEvent,
        timing: {'time_to_first_audio_ms': 640},
      ),
    );
    await Future<void>.delayed(Duration.zero);
    expect(voice.lastTiming['time_to_first_audio_ms'], 640);
    expect(voice.liveState, 'idle');
    expect(forwarded, containsAllInOrder([
      VoiceEventType.transcript,
      VoiceEventType.audio,
      VoiceEventType.delta,
      VoiceEventType.finalEvent,
    ]));

    await voice.setHandsFree(true);
    expect(
      session.sent.any((m) => m['type'] == 'mode' && m['hands_free'] == true),
      isTrue,
    );
    expect(session.sent.last['type'], 'listen');

    session.emit(
      const VoiceEvent(type: VoiceEventType.finalEvent),
    );
    await Future<void>.delayed(Duration.zero);
    expect(voice.liveState, 'listening');

    await voice.stopLiveSession();
    expect(voice.liveActive, isFalse);
    expect(session.closed, isTrue);
    expect(mic.stopped, isTrue);
  });

  testWidgets('voice mode controls drive the live session', (tester) async {
    final playback = _FakeSpeechPlayback();
    final session = _FakeVoiceSession();
    final chat = ChatController();
    await chat.connect(
      'http://127.0.0.1:8400',
      'owner',
      'test-password',
      httpClient: MockClient((_) async => http.Response('{}', 200)),
    );
    final voice = VoiceController(
      () => chat.api,
      playback: playback,
      micStreamStarter: () async => _FakeMicStream(),
      voiceSessionOpener: (_) async => session,
    );
    addTearDown(() {
      voice.dispose();
      chat.disconnect();
    });

    await tester.pumpWidget(
      MaterialApp(
        home: DiyaTokens(
          brightness: Brightness.dark,
          child: VoiceConversationScreen(
            voice: voice,
            chat: chat,
            language: 'en',
            supportedLanguages: const ['en'],
            autoDetect: true,
            defaultLanguage: 'en',
            onLanguageChanged: (_) {},
            onClose: () {},
          ),
        ),
      ),
    );

    expect(find.text('Hey Diya'), findsNothing);
    await tester.tap(find.byTooltip('Start voice session'));
    await tester.pump();
    expect(session.sent.first['type'], 'hello');

    session.emit(const VoiceEvent(type: VoiceEventType.ready, wake: true));
    await tester.pump();
    expect(voice.liveActive, isTrue);
    expect(find.text('Hey Diya'), findsOneWidget);

    await tester.tap(find.byTooltip('Listen for “Hey Diya”'));
    await tester.pump();
    expect(voice.wakeEnabled, isTrue);
    expect(
      session.sent.any((m) => m['type'] == 'mode' && m['wake'] == true),
      isTrue,
    );

    await tester.tap(find.byTooltip('Turn on hands-free listening'));
    await tester.pump();
    expect(voice.handsFree, isTrue);

    await tester.tap(find.byTooltip('End voice session'));
    for (var i = 0; i < 5; i++) {
      await tester.pump();
    }
    expect(voice.liveActive, isFalse);
    expect(session.closed, isTrue);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('space leaves the voice composer alone and still interrupts', (
    tester,
  ) async {
    final playback = _FakeSpeechPlayback();
    final chat = ChatController();
    final mock = MockClient((request) async {
      if (request.url.path == '/health') {
        return http.Response(
          jsonEncode({
            'storage': 'Local storage',
            'voice': {
              'tts': 'ready',
              'stt': 'ready',
              'languages': ['en'],
              'auto_language_detection': true,
              'default_language': 'en',
            },
            'thinking': {'available': false},
            'web_learning': {'threshold_reached': false},
          }),
          200,
        );
      }
      return http.Response('{}', 200);
    });
    await chat.connect(
      'http://127.0.0.1:8400',
      'owner',
      'test-password',
      httpClient: mock,
    );
    final voice = VoiceController(() => chat.api, playback: playback);
    addTearDown(() {
      voice.dispose();
      chat.disconnect();
    });

    await tester.pumpWidget(
      MaterialApp(
        home: DiyaTokens(
          brightness: Brightness.dark,
          child: VoiceConversationScreen(
            voice: voice,
            chat: chat,
            language: 'auto',
            supportedLanguages: const ['en'],
            autoDetect: true,
            defaultLanguage: 'en',
            onLanguageChanged: (_) {},
            onClose: () {},
          ),
        ),
      ),
    );

    await voice.toggleSpeak('reply-1', 'Hello back.');
    await tester.pump();
    await tester.tap(find.byType(TextField));
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await tester.pump();
    expect(playback.stopped, isFalse);

    FocusManager.instance.primaryFocus?.unfocus();
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await tester.pump();
    expect(playback.stopped, isTrue);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('escape returns to text chat from voice mode', (tester) async {
    final playback = _FakeSpeechPlayback();
    final chat = ChatController();
    final voice = VoiceController(() => chat.api, playback: playback);
    var closed = false;
    addTearDown(() {
      voice.dispose();
      chat.disconnect();
    });

    await tester.pumpWidget(
      MaterialApp(
        home: DiyaTokens(
          brightness: Brightness.dark,
          child: VoiceConversationScreen(
            voice: voice,
            chat: chat,
            language: 'auto',
            supportedLanguages: const ['en'],
            autoDetect: true,
            defaultLanguage: 'en',
            onLanguageChanged: (_) {},
            onClose: () => closed = true,
          ),
        ),
      ),
    );

    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pump();
    expect(closed, isTrue);

    closed = false;
    await tester.tap(find.byType(TextField));
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pump();
    expect(closed, isTrue);

    await tester.pumpWidget(const SizedBox.shrink());
  });
}

DiyaApiClient _api(http.Client client) => DiyaApiClient(
  baseUrl: 'http://127.0.0.1:8400',
  username: 'owner',
  password: 'test-password',
  client: client,
);

class _FakeSpeechPlayback implements SpeechPlayback {
  final _completed = StreamController<void>.broadcast();
  Uint8List? lastAudio;
  bool stopped = false;

  @override
  Stream<void> get completed => _completed.stream;

  @override
  Future<void> play(Uint8List bytes) async {
    lastAudio = bytes;
    stopped = false;
  }

  @override
  Future<void> stop() async {
    stopped = true;
  }

  void finish() => _completed.add(null);

  @override
  Future<void> dispose() => _completed.close();
}

class _FakeVoiceSession implements DiyaVoiceSession {
  final _events = StreamController<VoiceEvent>.broadcast();
  final List<Map<String, dynamic>> sent = [];
  bool closed = false;

  @override
  Stream<VoiceEvent> get events => _events.stream;

  @override
  void sendAudio(Uint8List pcm) {}

  @override
  void send(Map<String, dynamic> message) => sent.add(message);

  @override
  Future<void> close() async {
    closed = true;
    unawaited(_events.close());
  }

  void emit(VoiceEvent event) => _events.add(event);
}

class _FakeMicStream implements MicStream {
  final _frames = StreamController<Uint8List>.broadcast();
  bool stopped = false;

  @override
  Stream<Uint8List> get frames => _frames.stream;

  @override
  Future<void> stop() async {
    stopped = true;
    unawaited(_frames.close());
  }
}
