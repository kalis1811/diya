import 'dart:convert';
import 'dart:typed_data';

import 'package:diya_frontend/api_client.dart';
import 'package:diya_frontend/src/api/voice_sse.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('posts multipart audio and yields typed events', () async {
    late String seenBody;
    final client = DiyaApiClient(
      baseUrl: 'http://example.test',
      username: 'owner',
      password: 'secret',
      client: MockClient((request) async {
        expect(request.method, 'POST');
        expect(request.url.path, '/voice/ask/stream');
        seenBody = utf8.decode(request.bodyBytes, allowMalformed: true);
        return http.Response(
          'data: {"type":"transcript","text":"hello","language":"en"}\n\n'
          'data: {"type":"delta","text":"Hi "}\n\n'
          'data: {"type":"final","sources":[],"timing":{"voice_total_ms":12}}\n\n',
          200,
          headers: {'content-type': 'text/event-stream'},
        );
      }),
    );

    final events = await client
        .voiceAskStream(Uint8List.fromList([1, 2, 3]),
            language: 'auto', history: const [
          {'role': 'user', 'content': 'prior'}
        ])
        .toList();

    expect(seenBody, contains('name="language"'));
    expect(seenBody, contains('prior'));
    expect(events.map((event) => event.type), [
      VoiceEventType.transcript,
      VoiceEventType.delta,
      VoiceEventType.finalEvent,
    ]);
    expect(events.first.text, 'hello');
    expect(events.last.timing['voice_total_ms'], 12);
  });

  test('surfaces an HTTP error as DiyaApiException', () async {
    final client = DiyaApiClient(
      baseUrl: 'http://example.test',
      username: 'owner',
      password: 'secret',
      client: MockClient((_) async =>
          http.Response('{"detail":"Voice input unavailable"}', 503)),
    );
    expect(
      client.voiceAskStream(Uint8List.fromList([1]), language: 'auto'),
      emitsError(isA<DiyaApiException>()),
    );
  });
}
