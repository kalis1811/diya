import 'dart:convert';

import 'package:diya_frontend/src/state/chat_controller.dart';
import 'package:diya_frontend/api_client.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('query events expose safe user-facing activity updates', () {
    final event = QueryEvent.fromJson({
      'type': 'status',
      'text': 'Searching reliable web sources',
    });

    expect(event.isStatus, isTrue);
    expect(event.status, 'Searching reliable web sources');
  });

  test('chat follow-up sends recent messages when MongoDB is unavailable',
      () async {
    Map<String, dynamic>? queryBody;
    final observedStatuses = <String>[];
    final mock = MockClient((request) async {
      if (request.method == 'GET' && request.url.path == '/about') {
        return http.Response('{"name":"Diya"}', 200);
      }
      if (request.method == 'GET' && request.url.path == '/health') {
        return http.Response(
          '{"status":"ok","storage":"Local memory fallback",'
          '"web_learning":{"threshold_reached":false}}',
          200,
        );
      }
      if (request.method == 'POST' && request.url.path == '/query/stream') {
        queryBody = jsonDecode(request.body) as Map<String, dynamic>;
        return http.Response(
          'data: {"type":"status","text":"Checking your saved knowledge"}\n\n'
          'data: {"type":"delta","text":"The search found a dated release."}\n\n'
          'data: {"type":"final","sources":[],"timing":{}}\n\n',
          200,
          headers: {'content-type': 'text/event-stream'},
        );
      }
      throw StateError('Unexpected request: ${request.method} ${request.url}');
    });
    final controller = ChatController();
    controller.addListener(() {
      if (controller.busy) observedStatuses.add(controller.activityStatus);
    });
    await controller.connect(
      'http://127.0.0.1:8400',
      'owner',
      'test-password',
      httpClient: mock,
    );
    controller.messages = [
      ChatMessage(role: 'user', content: 'Find recent coding tool updates.'),
      ChatMessage(
        role: 'assistant',
        content: 'A release note reported a new coding feature.',
      ),
    ];

    await controller.send('What did you learn from that search?');
    for (var attempt = 0; attempt < 30 && controller.busy; attempt++) {
      await Future<void>.delayed(const Duration(milliseconds: 5));
    }

    expect(controller.mongoReady, isFalse);
    expect(queryBody?['history'], [
      {'role': 'user', 'content': 'Find recent coding tool updates.'},
      {
        'role': 'assistant',
        'content': 'A release note reported a new coding feature.',
      },
    ]);
    expect(controller.messages.last.content,
        'The search found a dated release.');
    expect(controller.busy, isFalse);
    expect(observedStatuses, contains('Checking your saved knowledge'));
    expect(controller.activityStatus, isEmpty);
    controller.disconnect();
  });

  test('hacking toggle rides along as an override without MongoDB', () async {
    Map<String, dynamic>? queryBody;
    final mock = MockClient((request) async {
      if (request.method == 'GET' && request.url.path == '/about') {
        return http.Response('{"name":"Diya"}', 200);
      }
      if (request.method == 'GET' && request.url.path == '/health') {
        return http.Response(
          '{"status":"ok","storage":"Local memory fallback",'
          '"web_learning":{"threshold_reached":false}}',
          200,
        );
      }
      if (request.method == 'POST' && request.url.path == '/query/stream') {
        queryBody = jsonDecode(request.body) as Map<String, dynamic>;
        return http.Response(
          'data: {"type":"mode","savage":false,"hacking":true}\n\n'
          'data: {"type":"delta","text":"Start with PortSwigger."}\n\n'
          'data: {"type":"final","sources":[],"timing":{}}\n\n',
          200,
          headers: {'content-type': 'text/event-stream'},
        );
      }
      throw StateError('Unexpected request: ${request.method} ${request.url}');
    });
    final controller = ChatController();
    await controller.connect(
      'http://127.0.0.1:8400',
      'owner',
      'test-password',
      httpClient: mock,
    );

    await controller.setHacking(true);
    expect(controller.hackingActive, isTrue);

    await controller.send('Where can I learn hacking online?');
    for (var attempt = 0; attempt < 30 && controller.busy; attempt++) {
      await Future<void>.delayed(const Duration(milliseconds: 5));
    }

    expect(queryBody?['hacking'], isTrue);
    expect(controller.hackingActive, isTrue);
    controller.disconnect();
  });
}
