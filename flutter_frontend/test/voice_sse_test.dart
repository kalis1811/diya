import 'dart:convert';
import 'dart:typed_data';

import 'package:diya_frontend/src/api/voice_session.dart';
import 'package:diya_frontend/src/api/voice_sse.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('parser ignores comments and malformed payloads', () {
    expect(parseSseDataLine(': keep-alive'), isNull);
    expect(parseSseDataLine('data: {broken'), isNull);
    expect(parseSseDataLine('event: audio'), isNull);
  });

  test('transcript event carries text, language, confidence and timing', () {
    final event = voiceEventFromJson({
      'type': 'transcript',
      'text': 'What is next?',
      'language': 'en',
      'confidence': 0.91,
      'transcribe_ms': 640,
    });
    expect(event.type, VoiceEventType.transcript);
    expect(event.text, 'What is next?');
    expect(event.language, 'en');
    expect(event.confidence, 0.91);
  });

  test('audio event decodes base64 bytes and final carries timing', () {
    final audio = voiceEventFromJson({
      'type': 'audio',
      'format': 'wav',
      'audio_base64': base64Encode(Uint8List.fromList([1, 2, 3])),
    });
    expect(audio.isAudio, isTrue);
    expect(audio.audio, Uint8List.fromList([1, 2, 3]));

    final finalEvent = voiceEventFromJson({
      'type': 'final',
      'sources': [
        {'name': 'notes.md', 'snippet': 'next is review'},
      ],
      'timing': {'time_to_first_audio_ms': 900, 'voice_total_ms': 2100},
    });
    expect(finalEvent.isFinal, isTrue);
    expect(finalEvent.sources.single['name'], 'notes.md');
    expect(finalEvent.timing['voice_total_ms'], 2100);
  });

  test('speech_error and error map to distinct types', () {
    expect(voiceEventFromJson({'type': 'speech_error', 'detail': 'x'}).isSpeechError,
        isTrue);
    expect(voiceEventFromJson({'type': 'error', 'detail': 'y'}).isError, isTrue);
    expect(voiceEventFromJson({'type': 'unknown'}).type, VoiceEventType.unknown);
  });

  test('ready carries wake and hands-free flags', () {
    final ready = voiceEventFromJson({
      'type': 'ready',
      'wake': true,
      'hands_free': true,
    });
    expect(ready.isReady, isTrue);
    expect(ready.wake, isTrue);
    expect(ready.handsFree, isTrue);
    expect(voiceEventFromJson({'type': 'wake'}).isWake, isTrue);
    expect(
      voiceEventFromJson({'type': 'partial', 'text': 'hel'}).isPartial,
      isTrue,
    );
  });

  test('websocket frames decode only JSON objects', () {
    final event = voiceEventFromMessage(
      '{"type":"status","text":"listening"}',
    );
    expect(event?.isStatus, isTrue);
    expect(event?.text, 'listening');
    expect(voiceEventFromMessage('not json'), isNull);
    expect(voiceEventFromMessage('[1,2]'), isNull);
    expect(voiceEventFromMessage(Uint8List.fromList([1, 2])), isNull);
  });
}
