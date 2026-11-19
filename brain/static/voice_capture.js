(function exposeVoiceCapture(root) {
  class SpeechVad {
    constructor(sampleRate, {threshold = 0.025, silenceMs = 700,
      minSpeechMs = 350, maxUtteranceSeconds = 30, preRollMs = 200} = {}) {
      if (!(sampleRate > 0) || !(threshold > 0 && threshold <= 1)
          || silenceMs < 200 || minSpeechMs < 100 || maxUtteranceSeconds < 1) {
        throw new RangeError('Invalid voice activity settings.');
      }
      this.sampleRate = sampleRate;
      this.threshold = threshold;
      this.silenceMs = silenceMs;
      this.minSpeechMs = minSpeechMs;
      this.maxSamples = Math.floor(sampleRate * maxUtteranceSeconds);
      this.preRollFrames = Math.max(1, Math.ceil(preRollMs / 1000 * sampleRate / 2048));
      this.frameMs = 2048 / sampleRate * 1000;
      this.reset();
    }

    reset() {
      this.preRoll = [];
      this.samples = [];
      this.recording = false;
      this.confirmed = false;
      this.startedAt = 0;
      this.lastVoiceAt = 0;
      this.voicedMs = 0;
      this.sampleCount = 0;
    }

    push(frame, timestampMs) {
      const copy = new Float32Array(frame);
      let energy = 0;
      for (const sample of copy) energy += sample * sample;
      const rms = Math.sqrt(energy / Math.max(1, copy.length));
      if (!this.recording) {
        this.preRoll.push(copy);
        if (this.preRoll.length > this.preRollFrames) this.preRoll.shift();
        if (rms < this.threshold) return {type: 'listening', interrupt: false};
        this.recording = true;
        this.startedAt = timestampMs;
        this.lastVoiceAt = timestampMs;
        this.voicedMs = this.frameMs;
        this.samples = this.preRoll;
        this.preRoll = [];
        this.sampleCount = this.samples.reduce((n, part) => n + part.length, 0);
      } else {
        this.lastVoiceAt = rms >= this.threshold ? timestampMs : this.lastVoiceAt;
        if (rms >= this.threshold) this.voicedMs += this.frameMs;
        const allowed = this.maxSamples - this.sampleCount;
        if (allowed > 0) {
          const bounded = copy.length <= allowed ? copy : copy.slice(0, allowed);
          this.samples.push(bounded);
          this.sampleCount += bounded.length;
        }
      }

      const interrupt = !this.confirmed && this.voicedMs >= this.minSpeechMs;
      if (interrupt) this.confirmed = true;
      if (timestampMs - this.startedAt >= this.maxSamples / this.sampleRate * 1000
          || timestampMs - this.lastVoiceAt >= this.silenceMs) {
        const hasSpeech = this.voicedMs >= this.minSpeechMs;
        const samples = hasSpeech ? this.samples : [];
        this.reset();
        return {type: hasSpeech ? 'utterance' : 'noise', samples, interrupt};
      }
      return {type: this.confirmed ? 'recording' : 'candidate', interrupt};
    }

    finish() {
      const hasSpeech = this.recording && this.voicedMs >= this.minSpeechMs;
      const samples = hasSpeech ? this.samples : [];
      this.reset();
      return {type: hasSpeech ? 'utterance' : 'noise', samples, interrupt: false};
    }
  }

  function encodePcmWav(chunks, sourceRate, sampleRate = 16000) {
    const sampleCount = chunks.reduce((count, chunk) => count + chunk.length, 0);
    const input = new Float32Array(sampleCount);
    let inputOffset = 0;
    for (const chunk of chunks) { input.set(chunk, inputOffset); inputOffset += chunk.length; }
    const outputCount = Math.floor(sampleCount * sampleRate / sourceRate);
    const bytes = new ArrayBuffer(44 + outputCount * 2);
    const view = new DataView(bytes);
    const writeText = (offset, value) => [...value].forEach((char, index) => view.setUint8(offset + index, char.charCodeAt(0)));
    writeText(0, 'RIFF'); view.setUint32(4, 36 + outputCount * 2, true); writeText(8, 'WAVE');
    writeText(12, 'fmt '); view.setUint32(16, 16, true); view.setUint16(20, 1, true);
    view.setUint16(22, 1, true); view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true); view.setUint16(32, 2, true);
    view.setUint16(34, 16, true); writeText(36, 'data'); view.setUint32(40, outputCount * 2, true);
    let offset = 44;
    for (let index = 0; index < outputCount; index++) {
      const sourceIndex = index * sourceRate / sampleRate;
      const low = Math.floor(sourceIndex); const fraction = sourceIndex - low;
      const sample = input[low] * (1 - fraction)
        + (input[Math.min(low + 1, sampleCount - 1)] || 0) * fraction;
      const value = Math.max(-1, Math.min(1, sample));
      view.setInt16(offset, value < 0 ? value * 0x8000 : value * 0x7fff, true);
      offset += 2;
    }
    return bytes;
  }

  function float32ToPcm16(samples) {
    const pcm = new Int16Array(samples.length);
    for (let index = 0; index < samples.length; index++) {
      const value = Math.max(-1, Math.min(1, samples[index]));
      pcm[index] = value < 0 ? value * 0x8000 : value * 0x7fff;
    }
    return pcm;
  }

  const api = {SpeechVad, encodePcmWav, float32ToPcm16};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.DiyaVoiceCapture = api;
})(globalThis);
