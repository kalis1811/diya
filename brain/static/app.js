const $ = (selector) => document.querySelector(selector);
const conversationBox = $('#messages');
const welcome = $('#welcome');
const questionBox = $('#question');
const form = $('#chat-form');
const fileInput = $('#file-input');
const STORE_KEY = 'diya.local.conversation';
let health = null;
let activeConversation = null;
let messages = [];
let pickedFile = null;
let oldAudioUrl = null;
const requestGuard = new DiyaRequestGuard.RequestGuard();
let activeAudios = new Set();
let voiceCapture = null;
let liveVoice = null;

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (ch) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
}

function readableMarkdown(text) {
  const lines = escapeHtml(text).split(/\r?\n/);
  let html = '', listOpen = false;
  const inline = (line) => line
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*([^*]+)\*/g, '<em>$1</em>');
  for (const raw of lines) {
    const line = raw.trim();
    if (/^[-*]\s+/.test(line)) {
      if (!listOpen) { html += '<ul>'; listOpen = true; }
      html += `<li>${inline(line.replace(/^[-*]\s+/, ''))}</li>`;
      continue;
    }
    if (listOpen) { html += '</ul>'; listOpen = false; }
    if (!line) { html += '<div class="text-gap"></div>'; continue; }
    if (/^#{1,3}\s/.test(line)) html += `<h3>${inline(line.replace(/^#{1,3}\s+/, ''))}</h3>`;
    else html += `<p>${inline(line)}</p>`;
  }
  if (listOpen) html += '</ul>';
  return html;
}

function storeLocal() {
  if (!health?.mongo_ready) {
    try { localStorage.setItem(STORE_KEY, JSON.stringify({id: activeConversation, messages})); }
    catch { /* Browser storage may be disabled; the current chat still works. */ }
  }
}

function recentHistoryPayload() {
  return messages.slice(-8)
    .filter(item => ['user', 'assistant'].includes(item.role))
    .map(item => ({role: item.role, content: String(item.content || '').slice(-2000)}))
    .filter(item => item.content.trim());
}

function cancelActiveReply() {
  requestGuard.cancel();
  for (const audio of activeAudios) {
    audio.pause();
    audio.removeAttribute('src');
    audio.load();
  }
  activeAudios.clear();
  // Keep the visible partial answer if localStorage is the active chat store.
  storeLocal();
}

function setMicStatus(text, error = false) {
  const status = $('#mic-status');
  status.textContent = text;
  status.classList.toggle('error', error);
}

function setMicButton(active) {
  const button = $('#mic-button');
  button.setAttribute('aria-pressed', String(active));
  button.setAttribute('aria-label', active ? 'Stop local listening' : 'Start local listening');
  button.title = active ? 'Stop local listening' : 'Start local listening';
  $('#mic-label').textContent = active ? 'Listening' : 'Speak';
}

async function startVoiceCapture() {
  if (health?.voice?.session === 'ready') return startLiveVoice();
  const button = $('#mic-button');
  button.disabled = true; setMicStatus('Requesting microphone access…');
  let stream;
  let context;
  try {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('Microphone access is unavailable in this browser.');
    stream = await navigator.mediaDevices.getUserMedia({audio: {
      channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true,
    }});
    context = new AudioContext({latencyHint: 'interactive'});
    await context.resume();
    const source = context.createMediaStreamSource(stream);
    const processor = context.createScriptProcessor(2048, 1, 1);
    const muted = context.createGain(); muted.gain.value = 0;
    source.connect(processor); processor.connect(muted); muted.connect(context.destination);
    const vad = health?.voice?.vad || {};
    const vadCapture = new DiyaVoiceCapture.SpeechVad(context.sampleRate, {
      threshold: vad.threshold ?? 0.025,
      silenceMs: vad.silence_ms ?? 700,
      minSpeechMs: vad.min_speech_ms ?? 350,
      maxUtteranceSeconds: vad.max_utterance_seconds ?? 30,
    });
    const state = {stream, context, source, processor, muted, vadCapture, stopped: false};
    state.submit = result => {
      if (result.type !== 'utterance') {
        setMicStatus('Listening locally. Speak naturally; pause to send.');
        $('#mic-label').textContent = 'Listening'; return false;
      }
      setMicStatus('Transcribing locally…'); $('#mic-label').textContent = 'Thinking';
      const wav = DiyaVoiceCapture.encodePcmWav(result.samples, context.sampleRate);
      void sendVoiceAudio(new Blob([wav], {type: 'audio/wav'}));
      return true;
    };
    processor.onaudioprocess = event => {
      if (state.stopped) return;
      const result = vadCapture.push(event.inputBuffer.getChannelData(0), performance.now());
      if (result.interrupt) {
        cancelActiveReply(); setMicStatus('I heard you. Listening for the end of your utterance…');
        $('#mic-label').textContent = 'Recording';
      }
      if (result.type === 'recording' && voiceCapture) {
        setMicStatus('Listening for the end of your utterance…');
      }
      if (result.type === 'utterance' || result.type === 'noise') state.submit(result);
    };
    voiceCapture = state;
    setMicButton(true); button.disabled = false;
    setMicStatus('Listening locally. Speak naturally; pause to send.');
  } catch (error) {
    stream?.getTracks().forEach(track => track.stop());
    await context?.close().catch(() => {});
    button.disabled = false; setMicButton(false); setMicStatus(error.message, true);
  }
}

function stopVoiceCapture() {
  if (liveVoice) { closeLiveVoice(); return; }
  const state = voiceCapture;
  if (!state) return;
  const submitted = state.submit(state.vadCapture.finish());
  state.stopped = true; state.processor.onaudioprocess = null;
  state.source.disconnect(); state.processor.disconnect(); state.muted.disconnect();
  state.stream.getTracks().forEach(track => track.stop());
  void state.context.close();
  voiceCapture = null; setMicButton(false);
  if (!submitted) setMicStatus('');
}

function sendLiveMode() {
  const state = liveVoice;
  if (!state || state.socket.readyState !== WebSocket.OPEN) return;
  state.handsFree = $('#hands-free-toggle').checked;
  state.socket.send(JSON.stringify({
    type: 'mode', hands_free: state.handsFree, wake: $('#wake-toggle').checked,
  }));
  if (state.handsFree) state.socket.send(JSON.stringify({type: 'listen'}));
  setMicStatus(state.handsFree
    ? 'Hands-free on. Diya listens again after every reply.'
    : 'Hands-free off. Tap Speak for each turn.');
}

async function startLiveVoice() {
  const button = $('#mic-button');
  button.disabled = true;
  setMicStatus('Opening the live voice session…');
  let socket;
  let context;
  let stream;
  try {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('Microphone access is unavailable in this browser.');
    const tokenResponse = await fetch('/voice/session/token', {method: 'POST'});
    const tokenBody = await tokenResponse.json().catch(() => ({}));
    if (!tokenResponse.ok) throw new Error(tokenBody.detail || 'Diya could not start a voice session.');
    stream = await navigator.mediaDevices.getUserMedia({audio: {
      channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true,
    }});
    context = new AudioContext({latencyHint: 'interactive'});
    await context.resume();
    const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
    socket = new WebSocket(`${scheme}://${location.host}/voice/session?token=${encodeURIComponent(tokenBody.token)}`);
    socket.binaryType = 'arraybuffer';
    await new Promise((resolve, reject) => {
      socket.addEventListener('open', resolve, {once: true});
      socket.addEventListener('error', () => reject(new Error('The live voice session could not connect.')), {once: true});
    });
    const state = {
      socket, context, stream, abort: new AbortController(),
      handsFree: $('#hands-free-toggle').checked,
      item: null, row: null, playback: Promise.resolve(), stopped: false,
    };
    state.source = context.createMediaStreamSource(stream);
    state.processor = context.createScriptProcessor(2048, 1, 1);
    state.muted = context.createGain();
    state.muted.gain.value = 0;
    state.source.connect(state.processor);
    state.processor.connect(state.muted);
    state.muted.connect(context.destination);
    state.processor.onaudioprocess = event => {
      if (state.stopped || socket.readyState !== WebSocket.OPEN) return;
      socket.send(DiyaVoiceCapture.float32ToPcm16(
        event.inputBuffer.getChannelData(0)).buffer);
    };
    socket.addEventListener('message', message => {
      if (typeof message.data !== 'string') return;
      let event;
      try { event = JSON.parse(message.data); } catch { return; }
      handleLiveVoiceEvent(event);
    });
    socket.addEventListener('close', () => {
      if (liveVoice === state) liveSessionEnded('The voice session ended. Tap Speak to start again.');
    });
    liveVoice = state;
    const hello = {
      type: 'hello',
      language: $('#voice-language').value,
      wake: $('#wake-toggle').checked,
      hands_free: state.handsFree,
    };
    if (health?.mongo_ready && activeConversation) hello.conversation_id = activeConversation;
    socket.send(JSON.stringify(hello));
    setMicButton(true);
    button.disabled = false;
    setMicStatus(state.handsFree
      ? 'Hands-free on. Speak whenever you like.'
      : 'Listening. Speak, and pause when you finish.');
  } catch (error) {
    try { socket?.close(); } catch { /* The socket may never have opened. */ }
    stream?.getTracks().forEach(track => track.stop());
    await context?.close().catch(() => {});
    button.disabled = false;
    setMicButton(false);
    setMicStatus(error.message, true);
  }
}

function handleLiveVoiceEvent(event) {
  const state = liveVoice;
  if (!state) return;
  if (event.type === 'ready') {
    setMicStatus(state.handsFree
      ? 'Hands-free on. Speak whenever you like.'
      : 'Listening. Speak, and pause when you finish.');
  } else if (event.type === 'status') {
    const speaking = event.text === 'speaking';
    $('#mic-label').textContent = ({
      wake_listening: 'Listening', listening: 'Listening',
      thinking: 'Thinking', speaking: 'Speaking', idle: 'Speak',
    })[event.text] || 'Speak';
    if (event.text === 'thinking') { showTyping(); setMicStatus('Diya is thinking…'); }
    else if (speaking) setMicStatus('Speaking. Talk over Diya to interrupt.');
    else if (event.text === 'wake_listening') setMicStatus('Say “Hey Diya”, or tap Speak.');
    else if (event.text === 'listening') setMicStatus(state.handsFree
      ? 'Listening. Speak whenever you like.'
      : 'Listening. Speak, and pause when you finish.');
    else if (event.text === 'idle') setMicStatus(state.handsFree
      ? 'Hands-free ready.'
      : 'Tap Speak to talk again.');
  } else if (event.type === 'wake') {
    $('#typing-row')?.remove();
    setMicStatus('Wake word heard — go ahead.');
  } else if (event.type === 'partial') {
    setMicStatus(event.text ? `“${event.text}”` : 'Listening…');
  } else if (event.type === 'transcript') {
    $('#typing-row')?.remove();
    pushMessage('user', event.text);
    state.item = {role: 'assistant', content: '', sources: [], created_at: new Date().toISOString()};
    messages.push(state.item);
    renderMessage(state.item);
    state.row = conversationBox.lastElementChild;
    showTyping();
  } else if (event.type === 'delta') {
    if (!state.item || !state.row) return;
    $('#typing-row')?.remove();
    state.item.content += event.text || '';
    const text = state.row.querySelector('.message-text');
    if (text) text.innerHTML = readableMarkdown(state.item.content);
    scrollBottom();
  } else if (event.type === 'audio') {
    if (!state.row) return;
    const body = state.row.querySelector('.message-body');
    state.playback = state.playback
      .then(() => playVoiceSegment(event.audio_base64, state.abort.signal, body))
      .catch(error => {
        if (state.abort.signal.aborted) return;
        const warning = document.createElement('div');
        warning.className = 'error-banner';
        warning.textContent = `Voice playback failed: ${error.message}`;
        body.append(warning);
      });
  } else if (event.type === 'interrupted') {
    cancelActiveReply();
    setMicStatus('Go ahead — Diya stopped talking.');
  } else if (event.type === 'final') {
    if (state.item && state.row) {
      state.item.sources = event.sources || [];
      appendSources(state.row.querySelector('.message-body'), state.item.sources);
      storeLocal();
    }
    state.item = null;
    state.row = null;
    $('#typing-row')?.remove();
    setMicStatus(state.handsFree ? 'Hands-free ready. Speak whenever you like.' : 'Tap Speak to talk again.');
    if (health?.mongo_ready) void refreshConversations();
  } else if (event.type === 'speech_error') {
    const warning = document.createElement('div');
    warning.className = 'error-banner';
    warning.textContent = `Diya could not synthesize speech: ${event.detail}`;
    conversationBox.append(warning);
    scrollBottom();
  } else if (event.type === 'error') {
    $('#typing-row')?.remove();
    const row = document.createElement('div');
    row.className = 'error-banner';
    row.textContent = event.detail || 'Diya could not answer that.';
    conversationBox.append(row);
    scrollBottom();
    setMicStatus(event.detail || 'Diya could not answer that.', true);
  }
}

function liveSessionEnded(message) {
  const state = liveVoice;
  liveVoice = null;
  if (state) {
    state.stopped = true;
    state.abort.abort();
    tearDownLiveMedia(state);
  }
  setMicButton(false);
  setMicStatus(message || '');
}

function tearDownLiveMedia(state) {
  state.processor.onaudioprocess = null;
  try {
    state.source.disconnect();
    state.processor.disconnect();
    state.muted.disconnect();
  } catch { /* Tracks may already be gone. */ }
  state.stream.getTracks().forEach(track => track.stop());
  void state.context.close().catch(() => {});
}

function closeLiveVoice() {
  const state = liveVoice;
  if (!state) return;
  liveVoice = null;
  state.stopped = true;
  state.abort.abort();
  try {
    if (state.socket.readyState === WebSocket.OPEN) {
      state.socket.send(JSON.stringify({type: 'close'}));
    }
    state.socket.close();
  } catch { /* The socket may already be closed. */ }
  tearDownLiveMedia(state);
  setMicButton(false);
  setMicStatus('');
}

async function sendVoiceAudio(wav) {
  const controller = new AbortController();
  const requestId = requestGuard.start(controller);
  try {
    await ensureActiveConversation();
    showTyping();
    const formData = new FormData(); formData.append('file', wav, 'utterance.wav');
    formData.append('language', $('#voice-language').value);
    formData.append('deep_think', String($('#thinking-toggle').checked));
    formData.append('history', JSON.stringify(recentHistoryPayload()));
    if (health?.mongo_ready && activeConversation) formData.append('conversation_id', activeConversation);
    const requestStartedAt = performance.now();
    const response = await fetch('/voice/ask/stream', {method: 'POST', body: formData, signal: controller.signal});
    $('#typing-row')?.remove();
    if (!response.ok) {
      const result = await response.json(); throw new Error(result.detail || 'Diya could not understand that recording.');
    }
    await consumeVoiceStream(response, null, null, controller.signal, requestStartedAt);
    if (health?.mongo_ready) await refreshConversations();
  } catch (error) {
    $('#typing-row')?.remove();
    if (error.name !== 'AbortError' && requestGuard.isCurrent(requestId)) {
      controller.abort(); const row = document.createElement('div'); row.className = 'error-banner';
      row.textContent = error.message; conversationBox.append(row); scrollBottom();
    }
  } finally {
    if (requestGuard.finish(requestId)) {
      if (voiceCapture) { setMicStatus('Listening locally. Speak naturally; pause to send.'); $('#mic-label').textContent = 'Listening'; }
      else setMicStatus('');
    }
  }
}

function playVoiceSegment(base64, signal, container, onPlaybackStart = null) {
  const bytes = Uint8Array.from(atob(base64), c => c.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], {type: 'audio/wav'}));
  const audio = new Audio(url);
  activeAudios.add(audio);
  audio.addEventListener('play', () => {
    for (const other of activeAudios) if (other !== audio) other.pause();
  });
  audio.addEventListener('playing', () => onPlaybackStart?.(), {once: true});
  return new Promise((resolve, reject) => {
    let settled = false;
    let controlsFallback = false;
    const cleanup = () => {
      signal.removeEventListener('abort', onAbort);
      URL.revokeObjectURL(url);
      activeAudios.delete(audio);
    };
    const finish = (error = null) => {
      if (settled) return;
      settled = true;
      cleanup();
      if (error) reject(error); else resolve();
    };
    const onAbort = () => {
      audio.pause();
      if (controlsFallback) cleanup(); else finish();
    };
    audio.addEventListener('ended', () => controlsFallback ? cleanup() : finish(), {once: true});
    audio.addEventListener('error', () => controlsFallback ? cleanup() : finish(new Error('Voice playback failed.')), {once: true});
    signal.addEventListener('abort', onAbort, {once: true});
    if (signal.aborted) onAbort();
    else audio.play().catch(error => {
      if (error.name === 'NotAllowedError' && !signal.aborted) {
        controlsFallback = true; settled = true; audio.controls = true;
        audio.className = 'message-audio'; container.append(audio); resolve();
      } else finish(error);
    });
  });
}

async function consumeVoiceStream(response, item, row, signal, requestStartedAt = performance.now()) {
  if (!response.body) throw new Error('This browser does not support streamed voice replies.');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let firstPlaybackRecorded = false;
  const updateText = () => { if (item && row) row.querySelector('.message-text').innerHTML = readableMarkdown(item.content); scrollBottom(); };
  const handleFrame = async (frame) => {
    const line = frame.split(/\r?\n/).find(value => value.startsWith('data: '));
    if (!line) return;
    const event = JSON.parse(line.slice(6));
    if (event.type === 'status') {
      showTyping(); setTypingStatus(event.text);
    } else if (event.type === 'transcript') {
      $('#typing-row')?.remove();
      if (!item) {
        pushMessage('user', event.text);
        item = {role: 'assistant', content: '', sources: [], created_at: new Date().toISOString()};
        messages.push(item); renderMessage(item); row = conversationBox.lastElementChild;
      }
    } else if (event.type === 'delta') {
      $('#typing-row')?.remove();
      item.content += event.text || '';
      updateText();
    } else if (event.type === 'audio') {
      try {
        await playVoiceSegment(event.audio_base64, signal, row.querySelector('.message-body'), () => {
          if (firstPlaybackRecorded) return;
          firstPlaybackRecorded = true;
          try {
            performance.measure('diya.voice.time-to-first-playback', {
              start: requestStartedAt, end: performance.now(),
            });
          } catch { /* Browser timing support must not interrupt playback. */ }
        });
      }
      catch (error) {
        if (signal.aborted) throw error;
        const warning = document.createElement('div'); warning.className = 'error-banner';
        warning.textContent = `Voice playback failed: ${error.message}`;
        row.querySelector('.message-body').append(warning);
      }
    } else if (event.type === 'final') {
      item.sources = event.sources || [];
      appendSources(row.querySelector('.message-body'), item.sources);
    } else if (event.type === 'error') {
      throw new Error(event.detail || 'Diya could not finish the response.');
    } else if (event.type === 'speech_error') {
      const warning = document.createElement('div'); warning.className = 'error-banner';
      warning.textContent = `Diya could not synthesize speech: ${event.detail}`;
      row.querySelector('.message-body').append(warning);
    }
  };
  while (true) {
    const {value, done} = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), {stream: !done});
    let boundary;
    while ((boundary = buffer.indexOf('\n\n')) >= 0) {
      const frame = buffer.slice(0, boundary); buffer = buffer.slice(boundary + 2);
      await handleFrame(frame);
    }
    if (done) break;
  }
  if (buffer.trim()) await handleFrame(buffer);
  storeLocal();
}

function scrollBottom() {
  requestAnimationFrame(() => $('.conversation').scrollTo({top: $('.conversation').scrollHeight, behavior: 'smooth'}));
}

function renderMessage(message, {playVoice = false, audioBase64 = null} = {}) {
  welcome.hidden = true;
  const row = document.createElement('article');
  row.className = `message-row ${message.role}`;
  if (message.role === 'assistant') {
    const avatar = document.createElement('div'); avatar.className = 'message-avatar'; avatar.textContent = 'd';
    const body = document.createElement('div'); body.className = 'message-body';
    const name = document.createElement('div'); name.className = 'message-name'; name.textContent = 'Diya';
    const text = document.createElement('div'); text.className = 'message-text'; text.innerHTML = readableMarkdown(message.content);
    body.append(name, text);
    if (message.sources?.length) {
      const sources = document.createElement('div'); sources.className = 'source-list';
      for (const item of message.sources) { const pill = document.createElement('span'); pill.className = 'source-pill'; pill.textContent = item.file || item; sources.append(pill); }
      body.append(sources);
    }
    row.append(avatar, body);
    if (audioBase64) {
      const audio = document.createElement('audio'); audio.className = 'message-audio'; audio.controls = true;
      const bytes = Uint8Array.from(atob(audioBase64), c => c.charCodeAt(0));
      if (oldAudioUrl) URL.revokeObjectURL(oldAudioUrl);
      oldAudioUrl = URL.createObjectURL(new Blob([bytes], {type: 'audio/wav'})); audio.src = oldAudioUrl;
      body.append(audio);
      if (playVoice) audio.play().catch(() => { audio.focus(); });
    }
  } else {
    const body = document.createElement('div'); body.className = 'message-body';
    const text = document.createElement('div'); text.className = 'message-text'; text.textContent = message.content;
    body.append(text); row.append(body);
  }
  conversationBox.append(row); scrollBottom();
}

function showTyping() {
  if ($('#typing-row')) return;
  const row = document.createElement('div'); row.className = 'message-row assistant'; row.id = 'typing-row';
  row.innerHTML = '<div class="message-avatar">d</div><div class="message-body"><div class="message-name">Diya</div><div class="typing">Thinking</div></div>';
  welcome.hidden = true; conversationBox.append(row); scrollBottom();
}

function setTypingStatus(label) {
  const typing = $('#typing-row .typing');
  if (typing && label) typing.textContent = label;
}

function appendSources(body, sources) {
  if (!sources?.length) return;
  const list = document.createElement('div'); list.className = 'source-list';
  for (const source of sources) {
    const pill = document.createElement('span'); pill.className = 'source-pill';
    pill.textContent = source.file || source.title || source.url || source;
    list.append(pill);
  }
  body.append(list);
}

async function consumeTextStream(response, item, row, signal) {
  if (!response.body) throw new Error('This browser does not support streamed replies.');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  const handleFrame = (frame) => {
    const line = frame.split(/\r?\n/).find(value => value.startsWith('data:'));
    if (!line) return;
    const event = JSON.parse(line.slice(5).trim());
    if (event.type === 'status') setTypingStatus(event.text);
    else if (event.type === 'delta') {
      $('#typing-row')?.remove();
      item.content += event.text || '';
      row.querySelector('.message-text').innerHTML = readableMarkdown(item.content);
      scrollBottom();
    } else if (event.type === 'final') {
      item.sources = event.sources || [];
      appendSources(row.querySelector('.message-body'), item.sources);
    } else if (event.type === 'error') {
      throw new Error(event.detail || 'Diya could not finish the response.');
    }
  };
  while (true) {
    if (signal.aborted) throw new DOMException('Aborted', 'AbortError');
    const {value, done} = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), {stream: !done});
    let boundary;
    while ((boundary = buffer.indexOf('\n\n')) >= 0) {
      const frame = buffer.slice(0, boundary); buffer = buffer.slice(boundary + 2);
      handleFrame(frame);
    }
    if (done) break;
  }
  if (buffer.trim()) handleFrame(buffer);
  $('#typing-row')?.remove();
  storeLocal();
}

function clearChat() {
  conversationBox.replaceChildren(); messages = []; welcome.hidden = false;
  questionBox.value = ''; pickedFile = null; updatePickedFile(); storeLocal();
}

function pushMessage(role, content, sources = []) {
  const item = {role, content, sources, created_at: new Date().toISOString()};
  messages.push(item); renderMessage(item); storeLocal(); return item;
}

function setStatus(label, detail, kind = '') {
  $('#connection-label').textContent = label;
  $('#connection-detail').textContent = detail;
  $('#connection-dot').className = `connection-dot ${kind}`;
  $('#mobile-connection-label').textContent = label;
  $('#mobile-connection-dot').className = `connection-dot ${kind}`;
}

function setMobileNav(open) {
  const nav = $('#mobile-nav');
  const trigger = $('#mobile-menu-button');
  nav.classList.toggle('open', open);
  nav.inert = !open;
  nav.setAttribute('aria-hidden', String(!open));
  trigger.setAttribute('aria-expanded', String(open));
  $('#mobile-nav-backdrop').hidden = !open;
  document.body.classList.toggle('mobile-nav-open', open);
  if (open) $('#mobile-nav-close').focus();
  else trigger.focus();
}

$('#mobile-menu-button').addEventListener('click', () => setMobileNav(true));
$('#mobile-nav-close').addEventListener('click', () => setMobileNav(false));
$('#mobile-nav-backdrop').addEventListener('click', () => setMobileNav(false));
$('#new-chat-mobile').addEventListener('click', () => {
  setMobileNav(false);
  $('#new-chat').click();
});
document.querySelectorAll('[data-mobile-action]').forEach(button => {
  button.addEventListener('click', () => {
    const target = document.getElementById(button.dataset.mobileAction);
    setMobileNav(false);
    target?.click();
  });
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && $('#mobile-nav').classList.contains('open')) setMobileNav(false);
});

async function loadHealth() {
  try {
    const response = await fetch('/health'); health = await response.json();
    const supportedSpeechLanguages = health.voice?.languages || [];
    for (const option of $('#voice-language').options) {
      option.disabled = option.value !== 'auto'
        && !supportedSpeechLanguages.includes(option.value);
    }
    $('#voice-language').title = health.voice?.auto_language_detection
      ? 'Speech recognition automatically detects English or Tamil.'
      : `Speech recognition uses the configured ${health.voice?.default_language || 'English'} model.`;
    $('#model-name').textContent = health.model || 'Local assistant';
    $('#index-status').textContent = health.indexed_chunks ? `${health.indexed_chunks} knowledge pieces` : 'General help is ready';
    const mongoReady = health.storage?.startsWith('MongoDB connected');
    health.mongo_ready = Boolean(mongoReady);
    if (health.status === 'ok' || health.status === 'needs_ingest') {
      setStatus(mongoReady ? 'Assistant ready' : 'Assistant ready · local storage',
        mongoReady ? 'Chats and memories saved in MongoDB' : 'MongoDB is offline; this browser keeps the current chat',
        mongoReady ? 'ready' : '');
    } else setStatus('Assistant needs attention', health.status, 'error');
    $('#voice-toggle').disabled = health.voice?.tts !== 'ready';
    if ($('#voice-toggle').disabled) $('#voice-toggle').checked = false;
    const microphoneApiAvailable = Boolean(navigator.mediaDevices?.getUserMedia);
    const localVoiceReady = health.voice?.stt === 'ready' && health.voice?.tts === 'ready';
    $('#mic-button').disabled = !microphoneApiAvailable || !localVoiceReady;
    $('#mic-button').title = !microphoneApiAvailable
      ? 'Microphone access is unavailable in this browser.'
      : !localVoiceReady
        ? 'Local speech recognition and voice output are both needed for voice conversation.'
        : 'Start local listening';
    const liveSessionReady = health.voice?.session === 'ready';
    for (const [id, available] of [
      ['hands-free-toggle', liveSessionReady],
      ['wake-toggle', liveSessionReady && health.voice?.wake_model === true],
    ]) {
      const input = $(`#${id}`);
      input.closest('label').style.display = available ? '' : 'none';
      if (!available) input.checked = false;
    }
    const thinkingToggle = $('#thinking-toggle');
    thinkingToggle.disabled = health.thinking?.available !== true;
    const thinkingLabel = thinkingToggle.closest('label');
    const thinkingTitle = thinkingToggle.disabled
      ? 'Extra thinking is not supported by this configured model.'
      : 'Optional extra thinking; this does not guarantee a correct answer.';
    thinkingToggle.title = thinkingTitle;
    thinkingLabel.title = thinkingTitle;
    thinkingLabel.style.opacity = thinkingToggle.disabled ? '.55' : '';
    thinkingLabel.style.cursor = thinkingToggle.disabled ? 'not-allowed' : '';
    if (thinkingToggle.disabled) thinkingToggle.checked = false;
  } catch {
    setStatus('Assistant offline', 'Start Diya, then refresh this page', 'error');
    $('#model-name').textContent = 'Not connected';
    $('#voice-toggle').disabled = true; $('#voice-toggle').checked = false;
    $('#mic-button').disabled = true;
    $('#mic-button').title = 'Start Diya to check local voice readiness.';
    for (const id of ['hands-free-toggle', 'wake-toggle']) {
      $(`#${id}`).closest('label').style.display = 'none';
    }
  }
}

function displayTime(value) {
  if (!value) return 'No time set';
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : date.toLocaleString();
}

async function loadReminders() {
  const list = $('#reminder-list'); const status = $('#reminder-status');
  list.replaceChildren(); status.textContent = 'Loading reminders…';
  try {
    const response = await fetch('/tasks'); const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not load reminders.');
    const reminders = (data.tasks || []).filter(task => task.remind_at && !['completed', 'failed', 'cancelled'].includes(task.status));
    if (!reminders.length) {
      status.textContent = 'No reminders yet. Add one above and Diya will check it while the app is open.';
      return;
    }
    status.textContent = `${reminders.length} active reminder${reminders.length === 1 ? '' : 's'}.`;
    for (const item of reminders) {
      const row = document.createElement('div'); row.className = 'memory-item';
      const reminderState = item.last_nudged_at ? `Reminded ${displayTime(item.last_nudged_at)}` : item.status;
      const detail = document.createElement('span'); detail.textContent = `${item.objective} · ${displayTime(item.remind_at)} · ${reminderState}`;
      const remove = document.createElement('button'); remove.type = 'button'; remove.className = 'reminder-remove';
      remove.textContent = 'Remove'; remove.setAttribute('aria-label', `Remove reminder: ${item.objective}`);
      remove.addEventListener('click', async () => {
        remove.disabled = true;
        try {
          const result = await fetch(`/tasks/${encodeURIComponent(item.task_id)}`, {method: 'DELETE'});
          if (!result.ok) throw new Error('Could not remove this reminder.');
          await loadReminders();
        } catch (error) { status.textContent = error.message; remove.disabled = false; }
      });
      row.append(detail, remove); list.append(row);
    }
  } catch (error) { status.textContent = error.message; }
}

async function loadAgentTasks() {
  const list = $('#agent-list'); const status = $('#agent-status');
  list.replaceChildren(); status.textContent = 'Loading agent tasks…';
  try {
    const response = await fetch('/tasks'); const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not load agent tasks.');
    const tasks = (data.tasks || []).filter(task => Array.isArray(task.execution_plan) && task.execution_plan.length);
    status.textContent = tasks.length ? `${tasks.length} saved task plan${tasks.length === 1 ? '' : 's'}. Progress comes from verified backend execution.` : 'No agent plans yet.';
    for (const task of tasks) {
      const row = document.createElement('article'); row.className = 'memory-item agent-task';
      const content = document.createElement('div'); content.className = 'agent-task-content';
      const title = document.createElement('strong'); title.textContent = task.objective;
      const state = document.createElement('span'); state.textContent = `Status: ${task.status} · risk: ${task.plan_risk} · complexity: ${task.plan_complexity}`;
      const steps = document.createElement('ol');
      for (const step of task.execution_plan) {
        const item = document.createElement('li');
        const stepState = task.step_statuses?.[step.step_id] || 'pending';
        const proof = task.step_verification?.[step.step_id]?.evidence || [];
        item.textContent = `${step.description} — ${stepState}${proof.length ? ` · ${proof.join(', ')}` : ''}${step.dependencies?.length ? ` (after ${step.dependencies.join(', ')})` : ''}`;
        steps.append(item);
      }
      const logs = document.createElement('small');
      logs.textContent = (task.execution_log || []).slice(-6).map(event =>
        `${event.step_id || 'task'}: ${event.state || 'event'} · ${event.duration_ms ?? 0} ms · ${event.attempts ?? 0} attempt(s)${event.error_type ? ` · ${event.error_type}` : ''}`
      ).join(' | ') || 'No execution log yet.';
      content.append(title, state, steps, logs);
      const actions = document.createElement('div'); actions.className = 'agent-task-actions';
      if (['pending', 'waiting_for_approval', 'partially_completed'].includes(task.status)) {
        const run = document.createElement('button'); run.type = 'button'; run.textContent = task.status === 'waiting_for_approval' ? 'Review and continue' : 'Run task';
        run.addEventListener('click', () => runAgentTask(task.task_id)); actions.append(run);
      }
      if (['failed', 'partially_completed'].includes(task.status)) {
        const replan = document.createElement('button'); replan.type = 'button'; replan.textContent = 'Replan safely';
        replan.addEventListener('click', () => replanAgentTask(task.task_id)); actions.append(replan);
      }
      if (['planning', 'executing', 'verifying'].includes(task.status)) {
        const cancel = document.createElement('button'); cancel.type = 'button'; cancel.textContent = 'Cancel';
        cancel.addEventListener('click', () => cancelAgentTask(task.task_id)); actions.append(cancel);
      }
      row.append(content, actions); list.append(row);
    }
  } catch (error) { status.textContent = error.message; }
}

async function runAgentTask(taskId) {
  const status = $('#agent-status'); status.textContent = 'Checking permissions and starting…';
  try {
    let response = await fetch(`/tasks/${encodeURIComponent(taskId)}/execute`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
    let result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Could not execute this plan.');
    if (result.status === 'waiting_for_approval') {
      const approvalResponse = await fetch(`/tasks/${encodeURIComponent(taskId)}/approvals`);
      const approvals = await approvalResponse.json();
      if (!approvalResponse.ok) throw new Error(approvals.detail || 'Could not load approval requests.');
      for (const approval of approvals.approvals || []) {
        const detail = `${approval.description}\nTool: ${approval.tool_name}\nPermission: ${approval.permission}\nArguments: ${JSON.stringify(approval.arguments, null, 2)}\nExpected: ${approval.expected_output}\n\nApprove this exact action?`;
        if (!window.confirm(detail)) { status.textContent = 'Approval declined. The task is paused.'; await loadAgentTasks(); return; }
        const approved = await fetch(`/tasks/${encodeURIComponent(taskId)}/approve`, {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({step_id: approval.step_id, approval_digest: approval.approval_digest}),
        });
        const body = await approved.json();
        if (!approved.ok) throw new Error(body.detail || 'Approval was rejected.');
      }
      response = await fetch(`/tasks/${encodeURIComponent(taskId)}/execute`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
      result = await response.json();
      if (!response.ok) throw new Error(result.detail || 'Could not continue this task.');
    }
    const output = JSON.stringify(result.results || []).slice(0, 1000);
    status.textContent = `Execution result: ${result.status}. Verified output is shown as untrusted tool data: ${output}`;
    await loadAgentTasks();
  } catch (error) { status.textContent = error.message; }
}

async function cancelAgentTask(taskId) {
  const status = $('#agent-status'); status.textContent = 'Requesting cancellation…';
  try {
    const response = await fetch(`/tasks/${encodeURIComponent(taskId)}/cancel`, {method: 'POST'});
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Could not cancel this task.');
    status.textContent = `Task status: ${result.status}.`;
    await loadAgentTasks();
  } catch (error) { status.textContent = error.message; }
}

async function replanAgentTask(taskId) {
  const status = $('#agent-status'); status.textContent = 'Checking whether failed work can be safely replanned…';
  try {
    const response = await fetch(`/tasks/${encodeURIComponent(taskId)}/replan`, {method: 'POST'});
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Could not safely replan this task.');
    status.textContent = 'New plan saved. Review it before running.';
    await loadAgentTasks();
  } catch (error) { status.textContent = error.message; }
}

setInterval(() => {
  if ($('#reminder-dialog').open && document.visibilityState === 'visible') loadAgentTasks();
}, 2500);

async function checkCaretakerNudges() {
  if (document.visibilityState !== 'visible') return;
  try {
    const healthResponse = await fetch('/health');
    if (healthResponse.ok) {
      const currentHealth = await healthResponse.json();
      const webLearning = currentHealth.web_learning;
      if (webLearning?.threshold_reached
          && webLearning.training_prompted !== true
          && localStorage.getItem('diya-web-training-review-prompted') !== 'yes') {
        const indexedMB = (webLearning.indexed_unique_text_bytes / 1_000_000).toFixed(1);
        pushMessage('assistant', `Diya has indexed ${indexedMB} MB of unique web text for retrieval, reaching the 250 MB review point. This has not changed the model. Fine-tuning directly on raw web pages is not enabled; reviewed examples and evaluation are needed to protect answer quality. Would you like to prepare a reviewed training dataset? No training will start without your approval.`);
        localStorage.setItem('diya-web-training-review-prompted', 'yes');
      }
    }
    const response = await fetch('/caretaker/nudges');
    if (!response.ok) return;
    const data = await response.json();
    for (const nudge of data.nudges || []) pushMessage('assistant', `${nudge.message}\n\n${nudge.reason}`);
    if (data.nudges?.length && $('#reminder-dialog').open) await loadReminders();
  } catch { /* Reminder checks must not interrupt chat when the local service is unavailable. */ }
}

function renderRecent(items) {
  const list = $('#recent-conversations'); list.replaceChildren();
  const mobileList = $('#mobile-recent-conversations'); mobileList.replaceChildren();
  for (const item of items) {
    const button = document.createElement('button'); button.className = 'recent-chat';
    button.textContent = item.title || 'New conversation'; button.title = item.title || '';
    if (item.id === activeConversation) button.classList.add('selected');
    button.addEventListener('click', () => openConversation(item.id)); list.append(button);
    const mobileButton = document.createElement('button'); mobileButton.className = 'recent-chat';
    mobileButton.textContent = item.title || 'New conversation'; mobileButton.title = item.title || '';
    if (item.id === activeConversation) mobileButton.classList.add('selected');
    mobileButton.addEventListener('click', () => {
      setMobileNav(false);
      void openConversation(item.id);
    });
    mobileList.append(mobileButton);
  }
}

async function refreshConversations() {
  if (!health?.mongo_ready) return;
  try { const response = await fetch('/conversations'); const data = await response.json(); renderRecent(data.conversations || []); }
  catch { setStatus('MongoDB connection lost', 'Restart MongoDB to save conversations', 'error'); }
}

async function startConversation() {
  if (health?.mongo_ready) {
    const response = await fetch('/conversations', {method: 'POST'});
    if (!response.ok) throw new Error('Could not start a conversation in MongoDB.');
    const item = await response.json(); activeConversation = item.id;
  } else activeConversation = `local-${Date.now()}`;
  clearChat(); await refreshConversations(); questionBox.focus();
}

async function ensureActiveConversation() {
  if (activeConversation) return;
  if (health?.mongo_ready) {
    const response = await fetch('/conversations', {method: 'POST'});
    if (!response.ok) throw new Error('Could not start a conversation in MongoDB.');
    const item = await response.json(); activeConversation = item.id;
    await refreshConversations();
  } else activeConversation = `local-${Date.now()}`;
}

async function openConversation(id) {
  stopVoiceCapture();
  if (!health?.mongo_ready) return;
  const response = await fetch(`/conversations/${encodeURIComponent(id)}`);
  if (!response.ok) return;
  const data = await response.json(); activeConversation = data.id; conversationBox.replaceChildren();
  messages = data.messages || []; welcome.hidden = messages.length > 0;
  for (const item of messages) renderMessage(item);
  renderRecent((await (await fetch('/conversations')).json()).conversations || []);
}

function updatePickedFile() {
  $('#attachment-row').hidden = !pickedFile;
  $('#file-chip').textContent = pickedFile ? `${pickedFile.name} · ${Math.max(1, Math.round(pickedFile.size / 1024))} KB` : '';
  $('#index-file').disabled = !pickedFile;
}

async function sendFile(file) {
  stopVoiceCapture();
  cancelActiveReply();
  $('#send-button').disabled = true;
  try {
    await ensureActiveConversation();
    pushMessage('user', `Please read this file: ${file.name}`);
    showTyping();
    const data = new FormData(); data.append('file', file);
    if (health?.mongo_ready && activeConversation) data.append('conversation_id', activeConversation);
    const response = await fetch('/read-file', {method: 'POST', body: data});
    const result = await response.json(); $('#typing-row')?.remove();
    if (!response.ok) throw new Error(result.detail || 'Diya could not read this file.');
    const answer = result.summary || 'The file was read, but no summary was returned.';
    const item = {role: 'assistant', content: answer, sources: result.sources || [], created_at: new Date().toISOString()};
    messages.push(item); renderMessage(item); storeLocal();
    if (health?.mongo_ready) await refreshConversations();
  } catch (error) {
    $('#typing-row')?.remove(); const row = document.createElement('div'); row.className = 'error-banner'; row.textContent = error.message; conversationBox.append(row); scrollBottom();
  } finally { $('#send-button').disabled = false; }
}

async function sendQuestion(question) {
  stopVoiceCapture();
  cancelActiveReply();
  const controller = new AbortController();
  const requestId = requestGuard.start(controller);
  $('#send-button').disabled = true;
  try {
    await ensureActiveConversation();
    const history = recentHistoryPayload();
    pushMessage('user', question); showTyping();
    const useVoice = $('#voice-toggle').checked;
    const endpoint = useVoice ? '/query/voice/stream' : '/query/stream';
    const payload = {question, deep_think: $('#thinking-toggle').checked, history};
    if (health?.mongo_ready && activeConversation) payload.conversation_id = activeConversation;
    const requestStartedAt = performance.now();
    const response = await fetch(endpoint, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload), signal: controller.signal});
    if (!response.ok) {
      $('#typing-row')?.remove();
      const result = await response.json();
      throw new Error(result.detail || 'Diya could not answer.');
    }
    if (useVoice) {
      $('#send-button').disabled = false;
      const item = {role: 'assistant', content: '', sources: [], created_at: new Date().toISOString()};
      messages.push(item); renderMessage(item);
      await consumeVoiceStream(response, item, conversationBox.lastElementChild, controller.signal, requestStartedAt);
    } else {
      const item = {role: 'assistant', content: '', sources: [], created_at: new Date().toISOString()};
      messages.push(item); renderMessage(item);
      await consumeTextStream(response, item, conversationBox.lastElementChild, controller.signal);
    }
    if (health?.mongo_ready) await refreshConversations();
  } catch (error) {
    $('#typing-row')?.remove();
    if (error.name !== 'AbortError' && requestGuard.isCurrent(requestId)) {
      controller.abort();
      const row = document.createElement('div'); row.className = 'error-banner'; row.textContent = error.message; conversationBox.append(row); scrollBottom();
    }
  } finally {
    if (requestGuard.finish(requestId)) {
      $('#send-button').disabled = false; questionBox.focus();
    }
  }
}

form.addEventListener('submit', async (event) => {
  event.preventDefault(); const text = questionBox.value.trim();
  if (pickedFile) { const file = pickedFile; pickedFile = null; updatePickedFile(); questionBox.value = ''; await sendFile(file); return; }
  if (!text) return; questionBox.value = ''; questionBox.style.height = 'auto'; await sendQuestion(text);
});
$('#mic-button').addEventListener('click', () => {
  if (voiceCapture || liveVoice) stopVoiceCapture();
  else void startVoiceCapture();
});
$('#hands-free-toggle').addEventListener('change', sendLiveMode);
$('#wake-toggle').addEventListener('change', sendLiveMode);
questionBox.addEventListener('input', () => { questionBox.style.height = 'auto'; questionBox.style.height = `${Math.min(questionBox.scrollHeight, 180)}px`; });
questionBox.addEventListener('keydown', (event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); form.requestSubmit(); } });
$('#new-chat').addEventListener('click', () => { stopVoiceCapture(); cancelActiveReply(); startConversation().catch(error => setStatus(error.message, 'Check MongoDB and try again', 'error')); });
$('#attach-button').addEventListener('click', () => fileInput.click());
fileInput.addEventListener('change', () => { pickedFile = fileInput.files?.[0] || null; updatePickedFile(); fileInput.value = ''; questionBox.focus(); });
$('#remove-file').addEventListener('click', () => { pickedFile = null; updatePickedFile(); });
$('#index-file').addEventListener('click', async () => {
  if (!pickedFile) return;
  const file = pickedFile; const button = $('#index-file'); button.disabled = true; button.textContent = 'Indexing…';
  try {
    const data = new FormData(); data.append('file', file);
    const response = await fetch('/knowledge', {method: 'POST', body: data}); const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Could not add this file to the knowledge base.');
    pickedFile = null; updatePickedFile();
    pushMessage('assistant', `${result.message} Diya can use it in future answers.`);
    await loadHealth();
  } catch (error) {
    const row = document.createElement('div'); row.className = 'error-banner'; row.textContent = error.message; conversationBox.append(row); scrollBottom();
  } finally { button.textContent = 'Add to knowledge'; button.disabled = !pickedFile; }
});
document.querySelectorAll('[data-prompt]').forEach(button => button.addEventListener('click', () => { questionBox.value = button.dataset.prompt; questionBox.focus(); }));
document.querySelector('[data-action="upload"]').addEventListener('click', () => fileInput.click());
document.querySelectorAll('[data-copy-prompt]').forEach(button => button.addEventListener('click', async () => {
  const status = $('#copy-status');
  try {
    await navigator.clipboard.writeText(button.dataset.copyPrompt);
    status.textContent = `${button.closest('.idea-card').querySelector('h3').textContent} prompt copied. Paste it into AppDeploy.`;
    button.querySelector('span').textContent = 'Copied';
    window.setTimeout(() => { button.querySelector('span').textContent = 'Copy AppDeploy prompt'; }, 1800);
  } catch {
    const temporary = document.createElement('textarea');
    temporary.value = button.dataset.copyPrompt;
    temporary.setAttribute('readonly', '');
    temporary.style.position = 'fixed'; temporary.style.opacity = '0';
    document.body.append(temporary); temporary.select();
    const copied = document.execCommand('copy'); temporary.remove();
    status.textContent = copied ? 'Prompt copied. Paste it into AppDeploy.' : 'Could not access the clipboard. Try again from a secure browser page.';
    if (copied) {
      button.querySelector('span').textContent = 'Copied';
      window.setTimeout(() => { button.querySelector('span').textContent = 'Copy AppDeploy prompt'; }, 1800);
    }
  }
}));
const mainPanel = $('.main-panel');
mainPanel.addEventListener('dragover', event => { event.preventDefault(); mainPanel.classList.add('dragging'); });
mainPanel.addEventListener('dragleave', event => { if (!mainPanel.contains(event.relatedTarget)) mainPanel.classList.remove('dragging'); });
mainPanel.addEventListener('drop', event => { event.preventDefault(); mainPanel.classList.remove('dragging'); const file = event.dataTransfer.files?.[0]; if (file) { pickedFile = file; updatePickedFile(); } });

$('#about-button').addEventListener('click', async () => {
  try {
    const data = await (await fetch('/about')).json(); $('#about-description').textContent = data.description;
    const facts = $('#about-facts'); facts.replaceChildren();
    for (const [value, label] of [[data.model, 'Language model'], [health?.indexed_chunks || 0, 'Knowledge pieces'], [data.memory_items, 'Saved memories']]) {
      const item = document.createElement('div'); item.className = 'fact'; item.innerHTML = `<strong>${escapeHtml(value)}</strong><span>${escapeHtml(label)}</span>`; facts.append(item);
    }
    $('#info-dialog').showModal();
  } catch { setStatus('Could not load assistant details', 'Refresh and try again', 'error'); }
});
document.querySelectorAll('[data-close]').forEach(button => button.addEventListener('click', () => $(`#${button.dataset.close}`).close()));
for (const dialog of document.querySelectorAll('dialog')) dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });

async function loadMemories() {
  const response = await fetch('/memory'); const data = await response.json(); const list = $('#memory-list'); list.replaceChildren();
  if (!data.memories?.length) { const empty = document.createElement('div'); empty.className = 'memory-empty'; empty.textContent = 'Nothing saved yet. Tell Diya “Remember that…” or add a fact below.'; list.append(empty); return; }
  for (const item of data.memories) {
    const row = document.createElement('div'); row.className = 'memory-item'; const text = document.createElement('span'); text.textContent = item.text;
    const edit = document.createElement('button'); edit.type = 'button'; edit.textContent = 'Edit'; edit.addEventListener('click', async () => {
      const updated = window.prompt('Edit this saved memory', item.text);
      if (updated === null || updated.trim() === item.text) return;
      try {
        const response = await fetch(`/memory/${encodeURIComponent(item.id)}`, {method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:updated,kind:item.kind})});
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Could not update this memory.');
        await loadMemories();
      } catch (error) { setStatus('Could not update saved memory', error.message, 'error'); }
    });
    const remove = document.createElement('button'); remove.type = 'button'; remove.textContent = 'Forget'; remove.addEventListener('click', async () => { await fetch(`/memory/${encodeURIComponent(item.id)}`, {method:'DELETE'}); await loadMemories(); }); row.append(text, remove); list.append(row);
    row.insertBefore(edit, remove);
  }
}
$('#show-memories').addEventListener('click', async () => { try { await loadMemories(); $('#memory-dialog').showModal(); } catch { setStatus('Could not load saved memories', 'Check the local API', 'error'); } });

async function loadKnowledge() {
  const response = await fetch('/knowledge'); const data = await response.json();
  if (!response.ok) throw new Error(data.detail || 'Could not load the knowledge base.');
  const list = $('#knowledge-list'); list.replaceChildren();
  $('#knowledge-status').textContent = `${data.files.length} saved file${data.files.length === 1 ? '' : 's'} · ${data.indexed_chunks} indexed knowledge pieces`;
  if (!data.files.length) { const empty = document.createElement('div'); empty.className = 'memory-empty'; empty.textContent = 'No documents added yet. Choose a file above to start your local knowledge base.'; list.append(empty); return; }
  for (const file of data.files) {
    const row = document.createElement('div'); row.className = 'memory-item';
    const text = document.createElement('span'); text.textContent = `${file.name} · ${Math.max(1, Math.round(file.size / 1024))} KB`;
    const remove = document.createElement('button'); remove.type = 'button'; remove.textContent = 'Remove';
    remove.addEventListener('click', async () => {
      remove.disabled = true;
      try { const result = await fetch(`/knowledge/${encodeURIComponent(file.name)}`, {method: 'DELETE'}); const body = await result.json(); if (!result.ok) throw new Error(body.detail || 'Could not remove this file.'); await loadKnowledge(); await loadHealth(); }
      catch (error) { remove.disabled = false; $('#knowledge-status').textContent = error.message; }
    });
    row.append(text, remove); list.append(row);
  }
}
$('#show-knowledge').addEventListener('click', async () => {
  $('#knowledge-dialog').showModal(); $('#knowledge-status').textContent = 'Loading your local files…';
  try { await loadKnowledge(); } catch (error) { $('#knowledge-status').textContent = error.message; }
});
const openReminders = async () => {
  $('#reminder-dialog').showModal(); await Promise.all([loadReminders(), loadAgentTasks()]);
};
$('#show-reminders').addEventListener('click', openReminders);
$('#show-reminders-mobile').addEventListener('click', openReminders);
$('#reminder-refresh').addEventListener('click', loadReminders);
$('#agent-refresh').addEventListener('click', loadAgentTasks);
$('#agent-form').addEventListener('submit', async event => {
  event.preventDefault();
  const objective = $('#agent-objective').value.trim();
  const scope = $('#agent-scope').value.trim();
  const status = $('#agent-status'); const button = event.currentTarget.querySelector('button[type="submit"]');
  button.disabled = true; status.textContent = 'Creating a validated plan…';
  try {
    const response = await fetch('/tasks/plan', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({objective, scope, max_steps: 10})});
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Could not plan this task.');
    $('#agent-objective').value = ''; status.textContent = 'Plan saved. Review its steps before running.';
    await loadAgentTasks();
  } catch (error) { status.textContent = error.message; }
  finally { button.disabled = false; }
});
$('#reminder-form').addEventListener('submit', async event => {
  event.preventDefault();
  const objective = $('#reminder-objective').value.trim();
  const localTime = $('#reminder-at').value;
  const button = $('#reminder-save'); button.disabled = true;
  try {
    const response = await fetch('/tasks', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({objective, scope: 'User-created reminder; no external action is authorized.', remind_at: new Date(localTime).toISOString()}),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Could not save this reminder.');
    $('#reminder-objective').value = ''; $('#reminder-at').value = '';
    await loadReminders();
  } catch (error) { $('#reminder-status').textContent = error.message; }
  finally { button.disabled = false; }
});
$('#knowledge-form').addEventListener('submit', async event => {
  event.preventDefault(); const input = $('#knowledge-file'); const file = input.files?.[0]; if (!file) return;
  const button = $('#knowledge-add'); button.disabled = true; button.textContent = 'Indexing…'; $('#knowledge-status').textContent = `Adding ${file.name}…`;
  try {
    const form = new FormData(); form.append('file', file);
    const response = await fetch('/knowledge', {method: 'POST', body: form}); const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Could not add this file.');
    input.value = ''; await loadKnowledge(); await loadHealth();
  } catch (error) { $('#knowledge-status').textContent = error.message; }
  finally { button.disabled = false; button.textContent = 'Index file'; }
});

async function loadAdminOverview() {
  const status = $('#admin-status'); const overview = $('#admin-overview');
  status.textContent = 'Loading Diya status…'; overview.replaceChildren();
  try {
    const response = await fetch('/admin/overview');
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not load admin status.');
    $('#admin-owner').textContent = data.owner;
    const entries = [
      ['Model', data.model],
      ['Knowledge pieces', data.indexed_chunks],
      ['Saved memories', data.memories],
      ['Conversations', data.conversations],
      ['Storage', data.storage],
      ['Voice output', data.voice_output],
      ['Voice input', data.voice_input],
    ];
    for (const [label, value] of entries) {
      const item = document.createElement('div'); item.className = 'admin-item';
      const name = document.createElement('span'); name.textContent = label;
      const detail = document.createElement('strong'); detail.textContent = value ?? 'Unavailable';
      item.append(name, detail); overview.append(item);
    }
    status.textContent = 'Diya is running locally. Only the signed-in admin can access these controls.';
  } catch (error) { status.textContent = error.message; }
}
$('#show-admin').addEventListener('click', async () => {
  $('#admin-dialog').showModal(); await loadAdminOverview();
});
$('#admin-refresh').addEventListener('click', loadAdminOverview);
$('#admin-audio-check').addEventListener('click', async event => {
  const button = event.currentTarget;
  const status = $('#admin-audio-status');
  if (voiceCapture) { status.textContent = 'Stop local listening before running this check.'; return; }
  if (activeAudios.size) { status.textContent = 'Wait for current audio playback to finish before running this check.'; return; }
  button.disabled = true;
  status.textContent = 'Allow microphone access and speak briefly during the local signal check. A short tone will play.';
  try {
    const result = await DiyaAudioDiagnostics.runLocalAudioCheck();
    status.textContent = `Microphone: ${result.microphone}. Speaker: ${result.speaker}.`;
  } catch (error) {
    status.textContent = `Audio check failed: ${error.message || 'unexpected browser audio error'}`;
  } finally { button.disabled = false; }
});
$('#admin-memories').addEventListener('click', async () => {
  $('#admin-dialog').close();
  try { await loadMemories(); $('#memory-dialog').showModal(); }
  catch { setStatus('Could not load saved memories', 'Check the local API', 'error'); }
});
$('#memory-form').addEventListener('submit', async event => {
  event.preventDefault(); const input = $('#memory-text');
  try { const response = await fetch('/memory', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:input.value,kind:'fact'})}); const data = await response.json(); if (!response.ok) throw new Error(data.detail || 'Could not save this memory.'); input.value = ''; await loadMemories(); }
  catch (error) { const note = document.createElement('p'); note.className = 'error-banner'; note.textContent = error.message; $('#memory-list').prepend(note); }
});

async function boot() {
  await loadHealth();
  if (health?.mongo_ready) {
    try {
      const response = await fetch('/conversations'); const data = await response.json(); renderRecent(data.conversations || []);
      // Show the welcome on every app entry. Previous conversations remain in
      // Recent Conversations and a fresh one is created on the first message.
      activeConversation = null; messages = []; conversationBox.replaceChildren(); welcome.hidden = false;
      if (!data.conversations?.length) await startConversation();
    } catch { setStatus('MongoDB unavailable', 'Chats will not be saved until it reconnects', 'error'); }
  } else {
    try {
      const saved = JSON.parse(localStorage.getItem(STORE_KEY) || 'null');
      if (saved?.messages?.length) {
        activeConversation = saved.id; messages = saved.messages;
        for (const item of messages) renderMessage(item);
        // Keep the welcome visible on app entry without discarding the local chat.
        welcome.hidden = false; $('.conversation').scrollTop = 0;
      }
    }
    catch { /* Ignore corrupt or blocked browser storage. */ }
  }
}
boot();
checkCaretakerNudges();
window.setInterval(checkCaretakerNudges, 30000);
document.addEventListener('visibilitychange', checkCaretakerNudges);
