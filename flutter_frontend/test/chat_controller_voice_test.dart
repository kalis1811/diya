import 'dart:typed_data';

import 'package:diya_frontend/src/api/voice_sse.dart';
import 'package:diya_frontend/src/state/chat_controller.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('transcript, deltas and final shape one answer', () {
    final chat = ChatController();
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.transcript,
      text: 'What is next?',
      language: 'en',
    ));
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.delta,
      text: 'Your review. ',
    ));
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.delta,
      text: 'At 3 PM.',
    ));
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.finalEvent,
      timing: {'voice_total_ms': 1200},
    ));

    expect(chat.messages.first.content, 'What is next?');
    expect(chat.messages.last.content, 'Your review. At 3 PM.');
    expect(chat.messages.last.streaming, isFalse);
    expect(chat.messages.last.timing['voice_total_ms'], 1200);
    expect(chat.busy, isFalse);
  });

  test('audio segments are emitted for playback and errors keep the text', () async {
    final chat = ChatController();
    final audio = <int>[];
    final sub = chat.voiceAudio.listen((bytes) => audio.addAll(bytes));
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.transcript,
      text: 'Read this.',
    ));
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.delta,
      text: 'Here is the answer.',
    ));
    chat.handleVoiceEvent(VoiceEvent(
      type: VoiceEventType.audio,
      audio: Uint8List.fromList([7, 8]),
    ));
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.speechError,
      detail: 'piper missing',
    ));
    await Future<void>.delayed(Duration.zero);

    expect(audio, [7, 8]);
    expect(chat.error, contains('piper missing'));
    expect(chat.messages.last.content, isNotEmpty);
    await sub.cancel();
    chat.dispose();
  });

  test('voice error event finishes the turn without a phantom answer', () {
    final chat = ChatController();
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.error,
      detail: 'Could not transcribe',
    ));
    expect(chat.error, 'Could not transcribe');
    expect(chat.messages, isEmpty);
    expect(chat.busy, isFalse);
  });
}
