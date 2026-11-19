import 'dart:convert';

import 'package:diya_frontend/api_client.dart';
import 'package:diya_frontend/src/theme/diya_theme.dart';
import 'package:diya_frontend/src/theme/diya_tokens.dart';
import 'package:diya_frontend/src/widgets/sentinel_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

Widget _host(Widget child) => DiyaTokens(
  brightness: Brightness.dark,
  child: MaterialApp(
    theme: buildDiyaTheme(Brightness.dark),
    home: Scaffold(body: child),
  ),
);

http.Response _json(Object body) => http.Response(
  jsonEncode(body),
  200,
  headers: {'content-type': 'application/json'},
);

class _FakeSentinel {
  bool enabled = true;
  bool stopped = false;
  bool scanRunning = false;
  String level = 'guardian';
  String eventStatus = 'new';
  String eventSubject = '4242/tcp';
  Object? lastScan = '2026-11-19T10:00:00+00:00';
  final List<String> calls = [];
  final List<http.Request> requests = [];
  List<Map<String, dynamic>> suggestions = [];
  List<Map<String, dynamic>> allowlist = [];
  List<Map<String, dynamic>> actions = [
    {
      'id': 'a1',
      'kind': 'terminate_process',
      'target': '4242',
      'reason': 'Office client spawned a shell',
      'status': 'proposed',
      'created_at': '2026-11-19T10:00:00+00:00',
    },
  ];

  Map<String, dynamic> get status => {
    'enabled': enabled,
    'protection_level': level,
    'automation': stopped ? 'stopped' : 'active',
    'retention_days': 30,
    'threat_count': 3,
    'events_by_severity': {'HIGH': 1, 'MEDIUM': 2},
    'critical_alerts': 0,
    'open_incidents': 1,
    'unread_notifications': 1,
    'last_scan': lastScan,
    'scan_running': scanRunning,
  };

  DiyaApiClient client() => DiyaApiClient(
    baseUrl: 'http://127.0.0.1:8400',
    username: 'owner',
    password: 'test-password',
    client: MockClient((request) async {
      calls.add('${request.method} ${request.url.path}');
      requests.add(request);
      final path = request.url.path;
      if (path == '/sentinel/status') return _json(status);
      if (path == '/sentinel/notifications') {
        return _json({
          'notifications': [
            {
              'id': 'n1',
              'severity': 'HIGH',
              'title': 'Unusual startup change',
              'message': 'A new autorun entry appeared.',
              'read': false,
              'created_at': '2026-11-19T10:00:00+00:00',
            },
          ],
          'count': 1,
        });
      }
      if (path == '/sentinel/incidents') {
        return _json({
          'incidents': [
            {
              'id': 'inc1',
              'severity': 'HIGH',
              'title': 'Persistence entry added',
              'status': 'open',
              'summary': 'Startup folder changed outside the allowlist.',
              'created_at': '2026-11-19T10:00:00+00:00',
            },
          ],
          'count': 1,
        });
      }
      if (path == '/sentinel/events') {
        return _json({
          'events': [
            {
              'id': 'f1',
              'severity': 'MEDIUM',
              'category': 'network',
              'rule_id': 'network.public_listener',
              'title': 'New public listener',
              'subject': eventSubject,
              'confidence': 0.62,
              'verified': false,
              'status': eventStatus,
              'created_at': '2026-11-19T10:00:00+00:00',
            },
          ],
          'count': 1,
        });
      }
      if (path == '/sentinel/events/f1/status') {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        eventStatus = body['status'].toString();
        return _json({
          'event': {'id': 'f1', 'status': eventStatus},
          'pattern': {'dedupe_key': 'network.public_listener:4242/tcp'},
        });
      }
      if (path == '/sentinel/learning') {
        return _json({
          'suggestions': suggestions,
          'threshold': 3,
          'snooze_days': 30,
        });
      }
      if (path == '/sentinel/learning/accept') {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        final key = body['dedupe_key'].toString();
        suggestions = suggestions
            .where((row) => row['dedupe_key'] != key)
            .toList();
        allowlist = [
          {'kind': 'finding', 'value': key, 'reason': 'Learned'},
        ];
        return _json({
          'entry': {'kind': 'finding', 'value': key},
        });
      }
      if (path == '/sentinel/learning/ignore') {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        suggestions = [];
        return _json({
          'dedupe_key': body['dedupe_key'],
          'ignored_until': '2026-12-19T10:00:00+00:00',
        });
      }
      if (path == '/sentinel/allowlist') {
        if (request.method == 'DELETE') {
          allowlist = [];
          return _json({'removed': true});
        }
        return _json({'entries': allowlist});
      }
      if (path == '/sentinel/actions') {
        return _json({'actions': actions, 'count': actions.length});
      }
      if (path == '/sentinel/assessments') {
        return _json({'assessments': [], 'count': 0});
      }
      if (path == '/sentinel/protection-level') {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        level = body['level'].toString();
        return _json({'level': level});
      }
      if (path == '/sentinel/emergency-stop') {
        stopped = true;
        return _json({'automation': 'stopped'});
      }
      if (path == '/sentinel/emergency-stop/release') {
        stopped = false;
        return _json({'automation': 'active'});
      }
      if (path == '/sentinel/scan') {
        return _json({'status': 'ok', 'findings': [], 'incidents': []});
      }
      if (path == '/sentinel/report') {
        return _json({'report': {}, 'markdown': '# Daily report'});
      }
      if (path.startsWith('/sentinel/actions/')) {
        return _json({
          'action': {
            'id': 'a1',
            'kind': 'terminate_process',
            'target': '4242',
            'reason': 'Office client spawned a shell',
            'status': path.endsWith('/approve') ? 'approved' : 'denied',
            'created_at': '2026-11-19T10:00:00+00:00',
          },
        });
      }
      return _json({'ok': true});
    }),
  );
}

void _wideView(WidgetTester tester) {
  tester.view.physicalSize = const Size(1400, 2600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

void main() {
  testWidgets('shows status, notifications, incidents and actions', (
    tester,
  ) async {
    _wideView(tester);
    final fake = _FakeSentinel();
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();

    expect(find.text('Sentinel'), findsWidgets);
    expect(find.text('Monitoring on'), findsOneWidget);
    expect(find.text('Guardian'), findsOneWidget);
    expect(find.text('Active defense'), findsOneWidget);
    expect(find.text('Unusual startup change'), findsOneWidget);
    expect(find.text('Persistence entry added'), findsOneWidget);
    expect(find.text('Office client spawned a shell'), findsOneWidget);
    expect(find.text('New public listener'), findsOneWidget);
  });

  testWidgets('owner buttons send explicit POST requests', (tester) async {
    _wideView(tester);
    final fake = _FakeSentinel();
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Run scan'));
    await tester.pumpAndSettle();
    expect(fake.calls, contains('POST /sentinel/scan'));

    await tester.tap(find.text('Approve'));
    await tester.pumpAndSettle();
    expect(fake.calls, contains('POST /sentinel/actions/a1/approve'));

    await tester.tap(find.text('Deny'));
    await tester.pumpAndSettle();
    expect(fake.calls, contains('POST /sentinel/actions/a1/deny'));
  });

  testWidgets('emergency stop disables automation until released', (
    tester,
  ) async {
    _wideView(tester);
    final fake = _FakeSentinel();
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Emergency stop'));
    await tester.pumpAndSettle();
    expect(fake.calls, isNot(contains('POST /sentinel/emergency-stop')));
    await tester.tap(find.text('Stop automation'));
    await tester.pumpAndSettle();
    expect(fake.calls, contains('POST /sentinel/emergency-stop'));
    expect(find.text('Automated responses stopped'), findsOneWidget);

    await tester.tap(find.text('Release stop'));
    await tester.pumpAndSettle();
    expect(fake.calls, contains('POST /sentinel/emergency-stop/release'));
  });

  testWidgets('execute is disabled while automation is stopped', (
    tester,
  ) async {
    _wideView(tester);
    final fake = _FakeSentinel()
      ..stopped = true
      ..actions = [
        {
          'id': 'a2',
          'kind': 'quarantine_file',
          'target': r'C:\Users\owner\startup.lnk',
          'reason': 'Startup location changed outside the allowlist',
          'status': 'approved',
          'created_at': '2026-11-19T10:00:00+00:00',
        },
      ];
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();

    final execute = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, 'Execute'),
    );
    expect(execute.onPressed, isNull);
  });

  testWidgets('history stays out of response actions', (tester) async {
    _wideView(tester);
    final fake = _FakeSentinel()
      ..actions = [
        {
          'id': 'd1',
          'kind': 'terminate_process',
          'target': '99',
          'reason': 'Old denied action',
          'status': 'denied',
          'created_at': '2026-11-19T09:00:00+00:00',
        },
        {
          'id': 'q1',
          'kind': 'quarantine_file',
          'target': r'C:\Users\owner\startup.lnk',
          'reason': 'Quarantine startup file',
          'status': 'executed',
          'created_at': '2026-11-19T09:30:00+00:00',
        },
        {
          'id': 't1',
          'kind': 'terminate_process',
          'target': '77',
          'reason': 'Old terminated process',
          'status': 'executed',
          'created_at': '2026-11-19T09:40:00+00:00',
        },
      ];
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();

    expect(find.text('Old denied action'), findsNothing);
    expect(find.text('Old terminated process'), findsNothing);
    expect(find.text('Quarantine startup file'), findsOneWidget);
    expect(find.widgetWithText(OutlinedButton, 'Restore'), findsOneWidget);
  });

  testWidgets('assessment stays gated and posts the rules path', (
    tester,
  ) async {
    _wideView(tester);
    final fake = _FakeSentinel();
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();

    final runButton = find.widgetWithText(FilledButton, 'Run assessment');
    expect(tester.widget<FilledButton>(runButton).onPressed, isNull);

    await tester.tap(find.text('nmap'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('semgrep').last);
    await tester.pumpAndSettle();
    await tester.enterText(
      find.widgetWithText(TextField, 'Rules path (required)'),
      r'C:\rules',
    );
    await tester.tap(find.text('I confirm I am authorized to test this target'));
    await tester.pumpAndSettle();
    expect(tester.widget<FilledButton>(runButton).onPressed, isNotNull);

    await tester.tap(runButton);
    await tester.pumpAndSettle();
    final posted = fake.requests.firstWhere(
      (request) =>
          request.method == 'POST' &&
          request.url.path == '/sentinel/assessments',
    );
    final body = jsonDecode(posted.body) as Map<String, dynamic>;
    expect(body['tool'], 'semgrep');
    expect(body['target'], '127.0.0.1');
    expect(body['config'], r'C:\rules');
    expect(body['authorized'], true);
  });

  testWidgets('narrow window renders without overflow', (tester) async {
    tester.view.physicalSize = const Size(380, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final fake = _FakeSentinel();
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(find.text('Sentinel'), findsWidgets);
  });

  testWidgets('protection level changes only after the owner selects it', (
    tester,
  ) async {
    _wideView(tester);
    final fake = _FakeSentinel();
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Active defense'));
    await tester.pumpAndSettle();

    expect(fake.calls, contains('POST /sentinel/protection-level'));
    expect(fake.level, 'active_defense');
  });

  testWidgets('finding status menu posts the chosen status', (tester) async {
    _wideView(tester);
    final fake = _FakeSentinel();
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();

    await tester.tap(find.byTooltip('Finding status'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Dismiss'));
    await tester.pumpAndSettle();

    final posted = fake.requests.firstWhere(
      (request) =>
          request.method == 'POST' &&
          request.url.path == '/sentinel/events/f1/status',
    );
    expect((jsonDecode(posted.body) as Map)['status'], 'dismissed');
    expect(fake.eventStatus, 'dismissed');
    expect(find.text('Dismissed'), findsOneWidget);
  });

  testWidgets('suggestion needs confirmation before it is allowlisted', (
    tester,
  ) async {
    _wideView(tester);
    final fake = _FakeSentinel()
      ..suggestions = [
        {
          'dedupe_key': r'process.temp_executable:C:\Temp\invoice.exe',
          'rule_id': 'process.temp_executable',
          'subject': r'C:\Temp\invoice.exe',
          'status': 'dismissed',
          'dismissal_count': 3,
          'last_dismissed_at': '2026-11-19T10:00:00+00:00',
        },
      ];
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();

    expect(find.text('process.temp_executable · dismissed 3×'), findsOneWidget);
    await tester.tap(find.text('Allowlist exact match'));
    await tester.pumpAndSettle();
    expect(find.text('Add exact exception?'), findsOneWidget);
    expect(fake.calls, isNot(contains('POST /sentinel/learning/accept')));

    await tester.tap(find.text('Add exception'));
    await tester.pumpAndSettle();
    expect(fake.calls, contains('POST /sentinel/learning/accept'));
    expect(
      fake.allowlist.single['value'],
      r'process.temp_executable:C:\Temp\invoice.exe',
    );
    expect(find.text('EXACT EXCEPTIONS'), findsOneWidget);
    expect(find.text('No suggestions yet.'), findsOneWidget);
  });

  testWidgets('ignoring a suggestion posts the snooze', (tester) async {
    _wideView(tester);
    final fake = _FakeSentinel()
      ..suggestions = [
        {
          'dedupe_key': r'process.temp_executable:C:\Temp\invoice.exe',
          'rule_id': 'process.temp_executable',
          'subject': r'C:\Temp\invoice.exe',
          'status': 'dismissed',
          'dismissal_count': 3,
          'last_dismissed_at': '2026-11-19T10:00:00+00:00',
        },
      ];
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Ignore 30 days'));
    await tester.pumpAndSettle();

    expect(fake.calls, contains('POST /sentinel/learning/ignore'));
    expect(find.text('Suggestion ignored for 30 days.'), findsOneWidget);
    expect(find.text('No suggestions yet.'), findsOneWidget);
  });

  testWidgets('last scan card formats the scan summary timestamp', (
    tester,
  ) async {
    _wideView(tester);
    final fake = _FakeSentinel()
      ..lastScan = {
        'scanned_at': '2026-11-18T09:15:00',
        'baseline': false,
        'suppressed': 0,
        'sources': {
          'process': {'status': 'ok'},
        },
      };
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();

    expect(find.text('2026-11-18 09:15'), findsOneWidget);
    expect(find.textContaining('scanned_at'), findsNothing);
  });

  testWidgets('long finding subjects stay bounded in a narrow window', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(380, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final fake = _FakeSentinel()
      ..eventSubject =
          r'\Microsoft\Windows\WindowsAI\Recall\PolicyConfiguration';
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
  });

  testWidgets('learned exceptions can be removed', (tester) async {
    _wideView(tester);
    final fake = _FakeSentinel()
      ..allowlist = [
        {
          'kind': 'finding',
          'value': 'network.public_listener:4242/tcp',
          'reason': 'Learned',
        },
      ];
    await tester.pumpWidget(_host(SentinelPage(api: fake.client())));
    await tester.pumpAndSettle();

    expect(find.text('EXACT EXCEPTIONS'), findsOneWidget);
    await tester.tap(find.text('Remove'));
    await tester.pumpAndSettle();

    expect(fake.calls, contains('DELETE /sentinel/allowlist'));
    expect(fake.allowlist, isEmpty);
    expect(find.text('EXACT EXCEPTIONS'), findsNothing);
  });
}
