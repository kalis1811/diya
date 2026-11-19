import 'dart:typed_data';

/// A started microphone recording; [stop] finishes and returns WAV bytes.
abstract class MicRecording {
  Future<Uint8List?> stop();
}

/// An open microphone delivering 16 kHz mono PCM16 little-endian frames.
abstract class MicStream {
  Stream<Uint8List> get frames;
  Future<void> stop();
}

typedef MicStreamStarter = Future<MicStream?> Function();

/// Starts a microphone recording where the platform supports it.
/// Returns null where dart:io (and the mic plugin) is unavailable.
Future<MicRecording?> startMicRecording() async => null;

/// Opens a live PCM microphone stream where the platform supports it.
Future<MicStream?> startMicStream() async => null;
