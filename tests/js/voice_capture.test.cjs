const assert = require('node:assert/strict');
const test = require('node:test');
const {SpeechVad, encodePcmWav, float32ToPcm16} = require('../../brain/static/voice_capture.js');

const frame = (amplitude, length = 2048) => new Float32Array(length).fill(amplitude);

test('short noise does not interrupt playback and is discarded', () => {
  const vad = new SpeechVad(16000, {threshold: 0.025, silenceMs: 700,
    minSpeechMs: 350, maxUtteranceSeconds: 5});
  let result = vad.push(frame(0.1), 0);
  assert.equal(result.interrupt, false);
  for (const time of [128, 256, 384, 512, 640]) result = vad.push(frame(0), time);
  assert.equal(result.type, 'candidate');
  result = vad.push(frame(0), 768);
  assert.equal(result.type, 'noise');
  assert.equal(result.interrupt, false);
});

test('sustained speech interrupts once, then ends after configured silence', () => {
  const vad = new SpeechVad(16000, {threshold: 0.025, silenceMs: 700,
    minSpeechMs: 350, maxUtteranceSeconds: 5});
  assert.equal(vad.push(frame(0.1), 0).interrupt, false);
  assert.equal(vad.push(frame(0.1), 128).interrupt, false);
  assert.equal(vad.push(frame(0.1), 256).interrupt, true);
  assert.equal(vad.push(frame(0.1), 384).interrupt, false);
  let result;
  for (const time of [512, 640, 768, 896, 1024, 1152]) result = vad.push(frame(0), time);
  assert.equal(result.type, 'utterance');
  assert.ok(result.samples.reduce((sum, part) => sum + part.length, 0) >= 4 * 2048);
  assert.equal(vad.recording, false);
});

test('utterance PCM buffers remain capped at the configured maximum length', () => {
  const vad = new SpeechVad(16000, {threshold: 0.025, silenceMs: 700,
    minSpeechMs: 100, maxUtteranceSeconds: 1});
  let result;
  for (let frameIndex = 0; frameIndex <= 8; frameIndex++) {
    result = vad.push(frame(0.1), frameIndex * 128);
  }
  assert.equal(result.type, 'utterance');
  assert.ok(result.samples.reduce((sum, part) => sum + part.length, 0) <= 16000);
});

test('WAV encoder resamples mono float input to 16-bit 16 kHz PCM', () => {
  const wav = encodePcmWav([frame(0.5, 4800)], 48000);
  const view = new DataView(wav);
  assert.equal(String.fromCharCode(...new Uint8Array(wav, 0, 4)), 'RIFF');
  assert.equal(view.getUint32(24, true), 16000);
  assert.equal(view.getUint16(22, true), 1);
  assert.equal(view.getUint16(34, true), 16);
  assert.equal(view.getUint32(40, true), 3200);
  assert.equal(wav.byteLength, 3244);
});

test('PCM conversion clamps to the 16-bit range for the live socket', () => {
  const pcm = float32ToPcm16(new Float32Array([0, 1, -1, 2, -2, 0.5]));
  assert.deepEqual([...pcm], [0, 32767, -32768, 32767, -32768, 16383]);
});
