import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:http/http.dart' as http;
import 'package:web_socket_channel/web_socket_channel.dart';

import 'src/api/voice_session.dart';
import 'src/api/voice_sse.dart';

class DiyaApiException implements Exception {
  const DiyaApiException(this.message, {this.statusCode});
  final String message;
  final int? statusCode;

  @override
  String toString() => message;
}

/// One server-sent event from POST /query/stream.
class QueryEvent {
  const QueryEvent._(
    this.type, {
    this.text = '',
    this.sources = const [],
    this.detail = '',
    this.status = '',
    this.timing = const {},
    this.savage = false,
    this.hacking = false,
  });

  final String type;
  final String text;
  final List<Map<String, dynamic>> sources;
  final String detail;
  final String status;
  final Map<String, dynamic> timing;
  final bool savage;
  final bool hacking;

  bool get isDelta => type == 'delta';
  bool get isFinal => type == 'final';
  bool get isError => type == 'error';
  bool get isStatus => type == 'status';
  bool get isMode => type == 'mode';

  factory QueryEvent.fromJson(Map<String, dynamic> json) => QueryEvent._(
    json['type']?.toString() ?? 'error',
    text: json['text']?.toString() ?? '',
    sources: (json['sources'] as List? ?? [])
        .whereType<Map>()
        .map((e) => Map<String, dynamic>.from(e))
        .toList(),
    detail: json['detail']?.toString() ?? '',
    status: json['text']?.toString() ?? '',
    timing: Map<String, dynamic>.from(json['timing'] as Map? ?? {}),
    savage: json['savage'] == true,
    hacking: json['hacking'] == true,
  );
}

class DiyaApiClient {
  DiyaApiClient({
    required this.baseUrl,
    required this.username,
    required this.password,
    http.Client? client,
  }) : _client = client ?? http.Client();

  final String baseUrl;
  final String username;
  final String password;
  final http.Client _client;

  Uri _uri(String path) => Uri.parse(baseUrl).resolve(path);

  Map<String, String> get _headers => {
    'Authorization':
        'Basic ${base64Encode(utf8.encode('$username:$password'))}',
    'Accept': 'application/json',
  };

  Future<Map<String, dynamic>> get(String path) async {
    final response = await _client.get(_uri(path), headers: _headers);
    return _decode(response);
  }

  Future<Map<String, dynamic>> post(
    String path,
    Map<String, dynamic> body,
  ) async {
    final response = await _client.post(
      _uri(path),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode(body),
    );
    return _decode(response);
  }

  Future<Map<String, dynamic>> put(
    String path,
    Map<String, dynamic> body,
  ) async {
    final response = await _client.put(
      _uri(path),
      headers: {..._headers, 'Content-Type': 'application/json'},
      body: jsonEncode(body),
    );
    return _decode(response);
  }

  Future<Map<String, dynamic>> setConversationMode(
    String conversationId, {
    bool? savage,
    bool? hacking,
  }) => post(
    '/conversations/${Uri.encodeComponent(conversationId)}/mode',
    {'savage': ?savage, 'hacking': ?hacking},
  );

  Future<Map<String, dynamic>> submitFeedback({
    required String question,
    required String correction,
    String scope = 'auto',
  }) => post('/feedback', {
    'question': question,
    'correction': correction,
    'scope': scope,
  });

  Future<Map<String, dynamic>> submitHelpfulFeedback({
    required String question,
    required String answer,
  }) => post('/feedback', {
    'question': question,
    'answer': answer,
    'rating': 'helpful',
  });

  Future<Map<String, dynamic>> delete(String path) async {
    final response = await _client.delete(_uri(path), headers: _headers);
    return _decode(response);
  }

  Future<Map<String, dynamic>> upload(
    PlatformFile file, {
    String? conversationId,
  }) async {
    final bytes = await file.readAsBytes();
    final request = http.MultipartRequest('POST', _uri('/read-file'))
      ..headers.addAll(_headers)
      ..files.add(
        http.MultipartFile.fromBytes('file', bytes, filename: file.name),
      );
    if (conversationId != null) {
      request.fields['conversation_id'] = conversationId;
    }
    final response = await http.Response.fromStream(await request.send());
    return _decode(response);
  }

  Future<Map<String, dynamic>> listKnowledge() => get('/knowledge');

  Future<Map<String, dynamic>> uploadKnowledge(PlatformFile file) async {
    final bytes = await file.readAsBytes();
    final request = http.MultipartRequest('POST', _uri('/knowledge'))
      ..headers.addAll(_headers)
      ..files.add(
        http.MultipartFile.fromBytes('file', bytes, filename: file.name),
      );
    final response = await http.Response.fromStream(await request.send());
    return _decode(response);
  }

  Future<Map<String, dynamic>> removeKnowledge(String filename) =>
      delete('/knowledge/${Uri.encodeComponent(filename)}');

  Future<Map<String, dynamic>> sentinelStatus() => get('/sentinel/status');

  Future<Map<String, dynamic>> sentinelEnable() => post('/sentinel/enable', {});

  Future<Map<String, dynamic>> sentinelDisable() =>
      post('/sentinel/disable', {});

  Future<Map<String, dynamic>> sentinelSetProtectionLevel(String level) =>
      post('/sentinel/protection-level', {'level': level});

  Future<Map<String, dynamic>> sentinelEmergencyStop() =>
      post('/sentinel/emergency-stop', {});

  Future<Map<String, dynamic>> sentinelReleaseEmergencyStop() =>
      post('/sentinel/emergency-stop/release', {});

  Future<Map<String, dynamic>> sentinelRunScan() => post('/sentinel/scan', {});

  Future<Map<String, dynamic>> sentinelConnections() =>
      get('/sentinel/connections');

  Future<Map<String, dynamic>> sentinelFindings({
    int limit = 20,
    String? minSeverity,
  }) => get(
    '/sentinel/events?limit=$limit'
    '${minSeverity == null ? '' : '&min_severity=${Uri.encodeQueryComponent(minSeverity)}'}',
  );

  Future<Map<String, dynamic>> sentinelIncidents({int limit = 20}) =>
      get('/sentinel/incidents?limit=$limit');

  Future<Map<String, dynamic>> sentinelSetFindingStatus(
    String id,
    String status,
  ) => post(
    '/sentinel/events/${Uri.encodeComponent(id)}/status',
    {'status': status},
  );

  Future<Map<String, dynamic>> sentinelLearning() => get('/sentinel/learning');

  Future<Map<String, dynamic>> sentinelAcceptSuggestion(String dedupeKey) =>
      post('/sentinel/learning/accept', {'dedupe_key': dedupeKey});

  Future<Map<String, dynamic>> sentinelIgnoreSuggestion(String dedupeKey) =>
      post('/sentinel/learning/ignore', {'dedupe_key': dedupeKey});

  Future<Map<String, dynamic>> sentinelAllowlist() =>
      get('/sentinel/allowlist');

  Future<Map<String, dynamic>> sentinelRemoveAllowlist(
    String kind,
    String value,
  ) => delete(
    '/sentinel/allowlist?kind=${Uri.encodeQueryComponent(kind)}'
    '&value=${Uri.encodeQueryComponent(value)}',
  );

  Future<Map<String, dynamic>> sentinelNotifications({
    int limit = 50,
    bool unreadOnly = false,
  }) => get('/sentinel/notifications?limit=$limit&unread_only=$unreadOnly');

  Future<Map<String, dynamic>> sentinelMarkNotificationsRead([
    List<String>? ids,
  ]) => post('/sentinel/notifications/read', {'ids': ?ids});

  Future<Map<String, dynamic>> sentinelReport({String? day}) =>
      get('/sentinel/report${day == null ? '' : '?day=$day'}');

  Future<Map<String, dynamic>> sentinelActions({
    int limit = 50,
    String? status,
  }) => get(
    '/sentinel/actions?limit=$limit'
    '${status == null ? '' : '&status=${Uri.encodeQueryComponent(status)}'}',
  );

  Future<Map<String, dynamic>> approveSentinelAction(String id) => post(
    '/sentinel/actions/${Uri.encodeComponent(id)}/approve',
    {},
  );

  Future<Map<String, dynamic>> denySentinelAction(String id) =>
      post('/sentinel/actions/${Uri.encodeComponent(id)}/deny', {});

  Future<Map<String, dynamic>> executeSentinelAction(String id) =>
      post('/sentinel/actions/${Uri.encodeComponent(id)}/execute', {});

  Future<Map<String, dynamic>> restoreSentinelAction(String id) =>
      post('/sentinel/actions/${Uri.encodeComponent(id)}/restore', {});

  Future<Map<String, dynamic>> sentinelAssessments({int limit = 20}) =>
      get('/sentinel/assessments?limit=$limit');

  Future<Map<String, dynamic>> runSentinelAssessment({
    required String tool,
    required String target,
    String? config,
    bool authorized = false,
  }) => post('/sentinel/assessments', {
    'tool': tool,
    'target': target,
    'config': ?config,
    'authorized': authorized,
  });

  /// Speaks [text] through Piper. Returns WAV audio bytes.
  Future<Uint8List> speak(String text, {String language = 'en'}) async {
    final response = await _client.post(
      _uri('/voice/tts'),
      headers: {
        ..._headers,
        'Content-Type': 'application/json',
        'Accept': 'audio/wav',
      },
      body: jsonEncode({'text': text, 'language': language}),
    );
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw _decodeException(response);
    }
    return response.bodyBytes;
  }

  /// Transcribes a locally recorded 16-bit PCM WAV with the selected language.
  Future<Map<String, dynamic>> transcribe(
    Uint8List wavBytes, {
    String language = 'auto',
  }) async {
    final request = http.MultipartRequest('POST', _uri('/voice/transcribe'))
      ..headers.addAll(_headers)
      ..fields['language'] = language
      ..files.add(
        http.MultipartFile.fromBytes('file', wavBytes, filename: 'voice.wav'),
      );
    final response = await http.Response.fromStream(await request.send());
    return _decode(response);
  }

  /// Streams Diya's answer token-by-token over SSE. The caller may cancel
  /// the returned subscription to stop generation early.
  Stream<QueryEvent> queryStream({
    required String question,
    bool deepThink = false,
    String? conversationId,
    List<Map<String, String>> history = const [],
    bool? savage,
    bool? hacking,
  }) {
    final payload = <String, dynamic>{
      'question': question,
      'deep_think': deepThink,
      'conversation_id': ?conversationId,
      if (history.isNotEmpty) 'history': history,
      'savage': ?savage,
      'hacking': ?hacking,
    };
    late StreamController<QueryEvent> controller;
    http.StreamedResponse? response;
    StreamIterator<String>? lineIterator;

    controller = StreamController<QueryEvent>(
      onListen: () async {
        final request = http.Request('POST', _uri('/query/stream'))
          ..headers.addAll({
            ..._headers,
            'Content-Type': 'application/json',
            'Accept': 'text/event-stream',
          })
          ..body = jsonEncode(payload);
        try {
          response = await _client.send(request);
          if (response!.statusCode != 200) {
            final body = await response!.stream.bytesToString();
            controller.addError(_exceptionFromBody(response!.statusCode, body));
            await controller.close();
            return;
          }
          final lines = utf8.decoder
              .bind(response!.stream)
              .transform(const LineSplitter());
          lineIterator = StreamIterator<String>(lines);
          while (await lineIterator!.moveNext()) {
            final line = lineIterator!.current;
            if (!line.startsWith('data:')) continue;
            final json = jsonDecode(line.substring(5).trim());
            controller.add(QueryEvent.fromJson(json));
          }
          await controller.close();
        } catch (e, stack) {
          if (!controller.isClosed) {
            controller.addError(
              e is DiyaApiException
                  ? e
                  : DiyaApiException('The stream failed: $e'),
              stack,
            );
            await controller.close();
          }
        }
      },
      onCancel: () async {
        // Dropping the connection tells the backend to stop generating.
        await lineIterator?.cancel();
        if (!controller.isClosed) await controller.close();
      },
    );
    return controller.stream;
  }

  /// Streams transcript, answer deltas and sentence-sized WAV audio for one
  /// recorded utterance. Cancelling the subscription aborts generation.
  Stream<VoiceEvent> voiceAskStream(
    Uint8List wavBytes, {
    required String language,
    bool deepThink = false,
    String? conversationId,
    List<Map<String, String>> history = const [],
  }) {
    late StreamController<VoiceEvent> controller;
    StreamIterator<String>? lineIterator;

    controller = StreamController<VoiceEvent>(
      onListen: () async {
        final request = http.MultipartRequest('POST', _uri('/voice/ask/stream'))
          ..headers.addAll({..._headers, 'Accept': 'text/event-stream'})
          ..fields['language'] = language
          ..fields['deep_think'] = deepThink.toString()
          ..fields['history'] = jsonEncode(history)
          ..files.add(
            http.MultipartFile.fromBytes('file', wavBytes,
                filename: 'utterance.wav'),
          );
        if (conversationId != null) {
          request.fields['conversation_id'] = conversationId;
        }
        try {
          final response = await _client.send(request);
          if (response.statusCode != 200) {
            final body = await response.stream.bytesToString();
            controller.addError(
              _exceptionFromBody(response.statusCode, body),
            );
            await controller.close();
            return;
          }
          final lines = utf8.decoder
              .bind(response.stream)
              .transform(const LineSplitter());
          lineIterator = StreamIterator<String>(lines);
          while (await lineIterator!.moveNext()) {
            final json = parseSseDataLine(lineIterator!.current);
            if (json != null) controller.add(voiceEventFromJson(json));
          }
          await controller.close();
        } catch (e, stack) {
          if (!controller.isClosed) {
            controller.addError(
              e is DiyaApiException
                  ? e
                  : DiyaApiException('The voice stream failed: $e'),
              stack,
            );
            await controller.close();
          }
        }
      },
      onCancel: () async {
        await lineIterator?.cancel();
        if (!controller.isClosed) await controller.close();
      },
    );
    return controller.stream;
  }

  /// Mints a single-use token and opens the live voice session WebSocket.
  Future<DiyaVoiceSession> openVoiceSession() async {
    final result = await post('/voice/session/token', {});
    final token = result['token']?.toString();
    if (token == null || token.isEmpty) {
      throw const DiyaApiException(
        'Diya did not issue a voice session token.',
      );
    }
    final base = Uri.parse(baseUrl);
    final uri = base.replace(
      scheme: base.scheme == 'https' ? 'wss' : 'ws',
      path: '/voice/session',
      queryParameters: {'token': token},
    );
    final channel = WebSocketChannel.connect(uri);
    try {
      await channel.ready.timeout(const Duration(seconds: 15));
    } catch (e) {
      unawaited(channel.sink.close());
      throw DiyaApiException('Could not open the voice session: $e');
    }
    return DiyaVoiceSession(channel);
  }

  DiyaApiException _decodeException(http.Response response) {
    dynamic decoded;
    try {
      decoded = jsonDecode(utf8.decode(response.bodyBytes));
    } on FormatException {
      decoded = null;
    }
    final detail = decoded is Map ? decoded['detail'] : null;
    return DiyaApiException(
      detail?.toString() ??
          switch (response.statusCode) {
            401 => 'Username or password is incorrect.',
            _ => 'Diya returned an error (${response.statusCode}).',
          },
      statusCode: response.statusCode,
    );
  }

  DiyaApiException _exceptionFromBody(int statusCode, String body) {
    dynamic decoded;
    try {
      decoded = jsonDecode(body);
    } on FormatException {
      decoded = null;
    }
    final detail = decoded is Map ? decoded['detail'] : null;
    return DiyaApiException(
      detail?.toString() ??
          (statusCode == 401
              ? 'Username or password is incorrect.'
              : 'Diya returned an error ($statusCode).'),
      statusCode: statusCode,
    );
  }

  Map<String, dynamic> _decode(http.Response response) {
    dynamic decoded;
    try {
      decoded = jsonDecode(utf8.decode(response.bodyBytes));
    } on FormatException {
      decoded = null;
    }
    if (response.statusCode < 200 || response.statusCode >= 300) {
      final detail = decoded is Map ? decoded['detail'] : null;
      final message =
          detail?.toString() ??
          switch (response.statusCode) {
            401 => 'Username or password is incorrect.',
            503 => utf8.decode(response.bodyBytes),
            _ => 'Diya returned an error (${response.statusCode}).',
          };
      throw DiyaApiException(message, statusCode: response.statusCode);
    }
    if (decoded is Map<String, dynamic>) return decoded;
    return <String, dynamic>{};
  }

  void close() => _client.close();
}
