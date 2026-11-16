const assert = require('node:assert/strict');
const test = require('node:test');
const {runLocalAudioCheck} = require('../../brain/static/audio_diagnostics.js');

function audioMocks({signal = 0.1, denied = false} = {}) {
  const events = {stopped: false, closed: false, tone: false};
  const stream = {getTracks: () => [{stop: () => { events.stopped = true; }}]};
  const mediaDevices = {getUserMedia: async () => {
    if (denied) { const error = new Error('blocked'); error.name = 'NotAllowedError'; throw error; }
    return stream;
  }};
  class AudioContext {
    state = 'suspended'; currentTime = 0; destination = {};
    async resume() { this.state = 'running'; }
    async close() { this.state = 'closed'; events.closed = true; }
    createMediaStreamSource() { return {connect() {}, disconnect() {}}; }
    createAnalyser() { return {
      fftSize: 0, connect() {}, disconnect() {},
      getFloatTimeDomainData(buffer) { buffer.fill(signal); },
    }; }
    createOscillator() { return {frequency: {}, connect() {}, start() { events.tone = true; }, stop() {}}; }
    createGain() { return {gain: {}, connect() {}}; }
  }
  return {events, stream, mediaDevices, AudioContext};
}

test('local audio check detects mic signal, plays tone, and releases resources', async () => {
  const mocks = audioMocks();
  const result = await runLocalAudioCheck({mediaDevices: mocks.mediaDevices,
    AudioContextClass: mocks.AudioContext, sampleMs: 0, toneMs: 0});
  assert.match(result.microphone, /signal detected/);
  assert.match(result.speaker, /confirm that you heard it/);
  assert.equal(mocks.events.tone, true);
  assert.equal(mocks.events.stopped, true);
  assert.equal(mocks.events.closed, true);
});

test('silent mic is reported, and denied mic still allows an output tone', async () => {
  const silent = audioMocks({signal: 0});
  const silentResult = await runLocalAudioCheck({mediaDevices: silent.mediaDevices,
    AudioContextClass: silent.AudioContext, sampleMs: 0, toneMs: 0});
  assert.match(silentResult.microphone, /no clear microphone signal/);
  assert.equal(silent.events.stopped, true);

  const denied = audioMocks({denied: true});
  const deniedResult = await runLocalAudioCheck({mediaDevices: denied.mediaDevices,
    AudioContextClass: denied.AudioContext, sampleMs: 0, toneMs: 0});
  assert.match(deniedResult.microphone, /NotAllowedError/);
  assert.equal(denied.events.tone, true);
  assert.equal(denied.events.closed, true);
});
