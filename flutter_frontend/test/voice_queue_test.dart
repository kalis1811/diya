import 'dart:async';
import 'dart:typed_data';

import 'package:diya_frontend/src/state/voice_controller.dart';
import 'package:flutter_test/flutter_test.dart';

class FakePlayback implements SpeechPlayback {
  FakePlayback() : _completed = StreamController<void>.broadcast();

  final StreamController<void> _completed;
  final List<Uint8List> played = [];
  int stops = 0;

  @override
  Stream<void> get completed => _completed.stream;

  @override
  Future<void> play(Uint8List bytes) async {
    played.add(bytes);
  }

  void finishCurrent() => _completed.add(null);

  @override
  Future<void> stop() async {
    stops++;
  }

  @override
  Future<void> dispose() async {
    await _completed.close();
  }
}

void main() {
  test('segments play in arrival order', () async {
    final playback = FakePlayback();
    final voice = VoiceController(() => null, playback: playback);
    voice.enqueueSegment(Uint8List.fromList([1]));
    voice.enqueueSegment(Uint8List.fromList([2]));
    await Future<void>.delayed(Duration.zero);
    expect(playback.played.map((bytes) => bytes.first), [1]);
    playback.finishCurrent();
    await Future<void>.delayed(Duration.zero);
    expect(playback.played.map((bytes) => bytes.first), [1, 2]);
    playback.finishCurrent();
    await Future<void>.delayed(Duration.zero);
    expect(voice.stage, VoiceStage.idle);
    expect(voice.spokenSegments, 2);
    voice.dispose();
  });

  test('stopping clears queued segments and interrupts playback', () async {
    final playback = FakePlayback();
    final voice = VoiceController(() => null, playback: playback);
    voice.enqueueSegment(Uint8List.fromList([1]));
    voice.enqueueSegment(Uint8List.fromList([2]));
    await Future<void>.delayed(Duration.zero);
    await voice.stopSpeaking();
    playback.finishCurrent();
    await Future<void>.delayed(Duration.zero);
    expect(playback.stops, 1);
    expect(playback.played.length, 1);
    expect(voice.stage, VoiceStage.idle);
    voice.dispose();
  });
}
