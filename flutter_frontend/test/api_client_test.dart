import 'dart:convert';

import 'package:diya_frontend/api_client.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('query stream sends bounded conversation context to the API', () async {
    Map<String, dynamic>? requestBody;
    final mock = MockClient((request) async {
      requestBody = jsonDecode(request.body) as Map<String, dynamic>;
      return http.Response(
        'data: {"type":"delta","text":"Using the previous result."}\n\n'
        'data: {"type":"final","sources":[],"timing":{}}\n\n',
        200,
        headers: {'content-type': 'text/event-stream'},
      );
    });
    final client = DiyaApiClient(
      baseUrl: 'http://127.0.0.1:8400',
      username: 'owner',
      password: 'test-password',
      client: mock,
    );

    final events = await client
        .queryStream(
          question: 'What did you learn from that search?',
          history: const [
            {
              'role': 'assistant',
              'content': 'The search found an official release note.',
            },
          ],
        )
        .toList();

    expect(requestBody?['history'], const [
      {
        'role': 'assistant',
        'content': 'The search found an official release note.',
      },
    ]);
    expect(events.map((event) => event.text).join(), 'Using the previous result.');
  });

  test('query stream forwards hacking and parses the mode event', () async {
    Map<String, dynamic>? requestBody;
    final mock = MockClient((request) async {
      requestBody = jsonDecode(request.body) as Map<String, dynamic>;
      return http.Response(
        'data: {"type":"mode","savage":false,"hacking":true}\n\n'
        'data: {"type":"final","sources":[],"timing":{}}\n\n',
        200,
        headers: {'content-type': 'text/event-stream'},
      );
    });
    final client = DiyaApiClient(
      baseUrl: 'http://127.0.0.1:8400',
      username: 'owner',
      password: 'test-password',
      client: mock,
    );

    final events = await client
        .queryStream(question: 'Teach me hacking labs.', hacking: true)
        .toList();

    expect(requestBody?['hacking'], isTrue);
    expect(events.first.type, 'mode');
    expect(events.first.hacking, isTrue);
  });

  group('sentinel', () {
    late List<http.Request> requests;
    late DiyaApiClient client;

    setUp(() {
      requests = [];
      final mock = MockClient((request) async {
        requests.add(request);
        return http.Response('{"ok":true}', 200,
            headers: {'content-type': 'application/json'});
      });
      client = DiyaApiClient(
        baseUrl: 'http://127.0.0.1:8400',
        username: 'owner',
        password: 'test-password',
        client: mock,
      );
    });

    test('reads status, findings and incidents as read-only GETs', () async {
      await client.sentinelStatus();
      await client.sentinelFindings(limit: 5, minSeverity: 'HIGH');
      await client.sentinelIncidents(limit: 7);

      expect(requests[0].method, 'GET');
      expect(requests[0].url.path, '/sentinel/status');
      expect(requests[1].url.path, '/sentinel/events');
      expect(requests[1].url.queryParameters,
          {'limit': '5', 'min_severity': 'HIGH'});
      expect(requests[2].url.path, '/sentinel/incidents');
      expect(requests[2].url.queryParameters, {'limit': '7'});
    });

    test('sends owner decisions as explicit POSTs', () async {
      await client.sentinelSetProtectionLevel('active_defense');
      await client.approveSentinelAction('act/1');
      await client.denySentinelAction('act/1');
      await client.executeSentinelAction('act/1');
      await client.sentinelEmergencyStop();
      await client.sentinelMarkNotificationsRead(['n1']);

      expect(requests[0].url.path, '/sentinel/protection-level');
      expect(jsonDecode(requests[0].body), {'level': 'active_defense'});
      expect(requests[1].url.path, '/sentinel/actions/act%2F1/approve');
      expect(requests[2].url.path, '/sentinel/actions/act%2F1/deny');
      expect(requests[3].url.path, '/sentinel/actions/act%2F1/execute');
      expect(requests[4].url.path, '/sentinel/emergency-stop');
      expect(jsonDecode(requests[5].body), {
        'ids': ['n1'],
      });
    });

    test('requests reports by day and authorized assessments', () async {
      await client.sentinelReport(day: '2026-11-19');
      await client.runSentinelAssessment(
        tool: 'nmap',
        target: '127.0.0.1',
        authorized: true,
      );

      expect(requests[0].url.path, '/sentinel/report');
      expect(requests[0].url.queryParameters, {'day': '2026-11-19'});
      expect(requests[1].url.path, '/sentinel/assessments');
      expect(jsonDecode(requests[1].body), {
        'tool': 'nmap',
        'target': '127.0.0.1',
        'authorized': true,
      });
    });
  });
}
