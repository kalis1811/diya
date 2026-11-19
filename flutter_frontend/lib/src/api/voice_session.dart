import 'dart:convert';
import 'dart:typed_data';

import 'package:web_socket_channel/web_socket_channel.dart';

import 'voice_sse.dart';

/// One live voice conversation over the `/voice/session` WebSocket.
///
/// Audio is sent as raw 16 kHz mono PCM16 little-endian frames; everything
/// else travels as JSON messages. Server events surface as [VoiceEvent]s.
class DiyaVoiceSession {
  DiyaVoiceSession(this._channel)
    : events = _channel.stream
          .map(voiceEventFromMessage)
          .where((event) => event != null)
          .cast<VoiceEvent>();

  final WebSocketChannel _channel;
  final Stream<VoiceEvent> events;

  void sendAudio(Uint8List pcm) => _channel.sink.add(pcm);

  void send(Map<String, dynamic> message) =>
      _channel.sink.add(jsonEncode(message));

  Future<void> close() async {
    try {
      await _channel.sink.close();
    } catch (_) {
      // The socket may already be gone; closing is best-effort.
    }
  }
}

/// Decodes one WebSocket text message; non-JSON and binary frames yield null.
VoiceEvent? voiceEventFromMessage(dynamic raw) {
  if (raw is! String) return null;
  try {
    final decoded = jsonDecode(raw);
    if (decoded is Map<String, dynamic>) return voiceEventFromJson(decoded);
  } on FormatException {
    return null;
  }
  return null;
}
