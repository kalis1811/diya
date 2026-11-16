(function exposeAudioDiagnostics(root) {
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

  async function runLocalAudioCheck({mediaDevices = globalThis.navigator?.mediaDevices,
    AudioContextClass = globalThis.AudioContext, sampleMs = 400,
    toneMs = 250, signalThreshold = 0.01} = {}) {
    let stream = null;
    let context = null;
    let source = null;
    let analyser = null;
    let microphone = 'unavailable';
    let speaker = 'unavailable';
    try {
      if (mediaDevices?.getUserMedia) {
        try {
          stream = await mediaDevices.getUserMedia({audio: {
            channelCount: 1, echoCancellation: true,
            noiseSuppression: true, autoGainControl: true,
          }});
          microphone = 'permission granted';
        } catch (error) {
          microphone = `unavailable (${error.name || 'access error'})`;
        }
      }

      if (AudioContextClass) {
        try {
          context = new AudioContextClass({latencyHint: 'interactive'});
          await context.resume();
          if (context.state !== 'running') throw new Error('audio context did not start');
          speaker = 'test tone started; confirm that you heard it';
        } catch (error) {
          speaker = `unavailable (${error.name || 'playback error'})`;
        }
      }

      if (stream && context?.state === 'running') {
        try {
          source = context.createMediaStreamSource(stream);
          analyser = context.createAnalyser();
          analyser.fftSize = 1024;
          source.connect(analyser);
          await sleep(sampleMs);
          const samples = new Float32Array(analyser.fftSize);
          analyser.getFloatTimeDomainData(samples);
          const rms = Math.sqrt(samples.reduce((sum, value) => sum + value * value, 0)
            / Math.max(1, samples.length));
          microphone = rms >= signalThreshold
            ? 'permission granted; microphone signal detected'
            : 'permission granted; no clear microphone signal detected';
        } catch (error) {
          microphone = `measurement failed (${error.name || 'audio error'})`;
        }
      }

      if (context?.state === 'running') {
        try {
          const oscillator = context.createOscillator();
          const gain = context.createGain();
          gain.gain.value = 0.04;
          oscillator.frequency.value = 440;
          oscillator.connect(gain);
          gain.connect(context.destination);
          oscillator.start();
          oscillator.stop(context.currentTime + toneMs / 1000);
          await sleep(toneMs);
        } catch (error) {
          speaker = `test tone failed (${error.name || 'audio error'})`;
        }
      }
      return {microphone, speaker};
    } finally {
      try { source?.disconnect(); } catch { /* Device may already be closed. */ }
      try { analyser?.disconnect(); } catch { /* Device may already be closed. */ }
      stream?.getTracks().forEach(track => track.stop());
      if (context && context.state !== 'closed') await context.close().catch(() => {});
    }
  }

  const api = {runLocalAudioCheck};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.DiyaAudioDiagnostics = api;
})(globalThis);
