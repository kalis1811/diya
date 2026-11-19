import 'dart:convert';
import 'dart:typed_data';

enum VoiceEventType {
  ready,
  status,
  wake,
  partial,
  transcript,
  delta,
  audio,
  speechError,
  finalEvent,
  error,
  unknown,
}

class VoiceEvent {
  const VoiceEvent({
    required this.type,
    this.text = '',
    this.language = '',
    this.confidence,
    this.audio,
    this.detail = '',
    this.sources = const [],
    this.timing = const {},
    this.wake = false,
    this.handsFree = false,
  });

  final VoiceEventType type;
  final String text;
  final String language;
  final double? confidence;
  final Uint8List? audio;
  final String detail;
  final List<Map<String, dynamic>> sources;
  final Map<String, dynamic> timing;
  final bool wake;
  final bool handsFree;

  bool get isReady => type == VoiceEventType.ready;
  bool get isStatus => type == VoiceEventType.status;
  bool get isWake => type == VoiceEventType.wake;
  bool get isPartial => type == VoiceEventType.partial;
  bool get isTranscript => type == VoiceEventType.transcript;
  bool get isDelta => type == VoiceEventType.delta;
  bool get isAudio => type == VoiceEventType.audio;
  bool get isSpeechError => type == VoiceEventType.speechError;
  bool get isFinal => type == VoiceEventType.finalEvent;
  bool get isError => type == VoiceEventType.error;
}

Map<String, dynamic>? parseSseDataLine(String line) {
  if (!line.startsWith('data:')) return null;
  final payload = line.substring(5).trim();
  if (payload.isEmpty) return null;
  try {
    final value = jsonDecode(payload);
    return value is Map<String, dynamic> ? value : null;
  } on FormatException {
    return null;
  }
}

VoiceEvent voiceEventFromJson(Map<String, dynamic> json) {
  final type = switch (json['type']?.toString()) {
    'ready' => VoiceEventType.ready,
    'status' => VoiceEventType.status,
    'wake' => VoiceEventType.wake,
    'partial' => VoiceEventType.partial,
    'transcript' => VoiceEventType.transcript,
    'delta' => VoiceEventType.delta,
    'audio' => VoiceEventType.audio,
    'speech_error' => VoiceEventType.speechError,
    'final' => VoiceEventType.finalEvent,
    'error' => VoiceEventType.error,
    _ => VoiceEventType.unknown,
  };
  Uint8List? audio;
  final encoded = json['audio_base64']?.toString();
  if (encoded != null && encoded.isNotEmpty) {
    try {
      audio = base64Decode(encoded);
    } on FormatException {
      audio = null;
    }
  }
  return VoiceEvent(
    type: type,
    text: json['text']?.toString() ?? '',
    language: json['language']?.toString() ?? '',
    confidence: (json['confidence'] as num?)?.toDouble(),
    audio: audio,
    detail: json['detail']?.toString() ?? '',
    sources: (json['sources'] as List? ?? [])
        .whereType<Map>()
        .map((item) => Map<String, dynamic>.from(item))
        .toList(),
    timing: Map<String, dynamic>.from(json['timing'] as Map? ?? {}),
    wake: json['wake'] == true,
    handsFree: json['hands_free'] == true,
  );
}
