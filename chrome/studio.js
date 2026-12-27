'use strict';

const notify = (s, type, body = {}) =>
  chrome.runtime.sendMessage({ target: 'worker', token: s.token, type, ...body });
let current;

function closeStudio(s, reason) {
  if (s !== current) return;
  current = null;
  if (s.rec && s.rec.state !== 'inactive') s.rec.stop();
  for (const t of s.source?.getTracks() || []) t.stop();
  for (const t of s.silent?.stream.getTracks() || []) t.stop();
  s.ctx?.close().catch(() => {});
  if (reason !== undefined) notify(s, 'ended', { error: reason }).catch(() => {});
}

const clamp = (x, min, max) => Math.max(min, Math.min(max, Number(x) || 0));
function adjust(s, ack, manual = false) {
  if (!s.ctx || !s.started) return;
  const time = s.ctx.currentTime;
  const elapsed = Date.now() - s.started;
  const origin = ack?.startEpochMs - s.started;
  if (Number.isFinite(origin) && origin > 0 && origin <= elapsed + 250 && origin < 19000)
    s.estimate = origin;
  // 老助手可能不提供开播时刻。首次确认要求已发送一秒数据，加上轮询、
  // 分片回执，通常比电视切到播放晚约 0.4 秒。只在首次确认时估计一次。
  if (!s.estimate && s.fallback == null) {
    if (ack?.phase !== 'playing') return;
    s.fallback = Math.max(0, elapsed - 400);
  }
  const output = 1000 * ((s.ctx.outputLatency || 0) + (s.ctx.baseLatency || 0));
  const value = clamp((s.estimate ?? s.fallback) - output + s.offset, 0, 19000);
  if (s.audible && (!manual && Math.abs(value - s.applied) < 80 || value === s.applied)) {
    if (!s.measured && s.estimate) {
      s.measured = true;
      notify(s, 'sync', { sync: { measured: true, delay: Math.round(s.applied) } }).catch(() => {});
    }
    return;
  }
  const delay = s.delay.delayTime;
  const gain = s.level.gain;
  // 在调整瞬间短暂淡出，避免直接改变播放速度造成走音。
  gain.cancelScheduledValues(time);
  gain.setValueAtTime(s.audible ? 1 : 0, time);
  gain.linearRampToValueAtTime(0, time + 0.018);
  delay.cancelScheduledValues(time);
  delay.setValueAtTime(value / 1000, time + 0.02);
  gain.setValueAtTime(0, time + 0.035);
  gain.linearRampToValueAtTime(1, time + 0.065);
  s.applied = value;
  s.audible = true;
  s.measured = !!s.estimate;
  notify(s, 'sync', { sync: { measured: s.measured, delay: Math.round(value) } }).catch(() => {});
}

async function acquire(s, msg) {
  const shared = { chromeMediaSource: 'tab', chromeMediaSourceId: msg.streamId };
  const src = await navigator.mediaDevices.getUserMedia({
    audio: { mandatory: { ...shared } },
    video: {
      mandatory: { ...shared, maxWidth: 1280, maxHeight: 720, maxFrameRate: 60, minFrameRate: 30 },
    },
  });
  if (s !== current) {
    src.getTracks().forEach((t) => t.stop());
    throw Error();
  }
  s.source = src;
  const video = src.getVideoTracks()[0];
  const audio = src.getAudioTracks()[0];
  if (!video || !audio) throw Error();
  for (const t of src.getTracks())
    t.addEventListener('ended', () => closeStudio(s, ''), { once: true });
  video.contentHint = 'motion';
  if (!msg.localAudio) {
    s.media = src;
    return;
  }
  const ctx = (s.ctx = new AudioContext({ sampleRate: 48000, latencyHint: 'interactive' }));
  s.offset = clamp(msg.offset, -3000, 3000);
  s.input = ctx.createMediaStreamSource(src);
  s.delay = ctx.createDelay(20);
  s.level = ctx.createGain();
  s.level.gain.value = 0;
  // 电视解码器仍需要一条音轨。只给它数字静音，实际声音只送往 Mac 默认输出。
  s.silent = ctx.createMediaStreamDestination();
  const zero = ctx.createGain();
  zero.gain.value = 0;
  s.input.connect(zero).connect(s.silent);
  s.media = new MediaStream([video, s.silent.stream.getAudioTracks()[0]]);
  await ctx.resume();
  if (ctx.state !== 'running') throw Error();
}

async function sendChunk(s, blob) {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  if (current !== s) return;
  let raw = '';
  for (let i = 0; i < bytes.length; i += 32768)
    raw += String.fromCharCode(...bytes.subarray(i, i + 32768));
  const ack = await notify(s, 'chunk', { seq: s.seq++, data: btoa(raw) });
  if (s !== current) return;
  if (!ack?.phase || ack.stop) return closeStudio(s, '');
  adjust(s, ack);
}

function record(s) {
  const mimeType = ['video/webm;codecs=h264,opus', 'video/webm;codecs=vp8,opus'].find((m) =>
    MediaRecorder.isTypeSupported(m),
  );
  if (!mimeType || s.rec) throw Error();
  const rec = (s.rec = new MediaRecorder(s.media, {
    mimeType,
    videoBitsPerSecond: 6200000,
    audioBitsPerSecond: 128000,
  }));
  let pending = Promise.resolve();
  rec.ondataavailable = ({ data }) => {
    if (!data.size || s !== current) return;
    s.bytes += data.size;
    if (s.bytes > 12 * 1024 * 1024 || data.size > 5 * 1024 * 1024 || ++s.queued > 60) {
      return closeStudio(s, '传输积压，已停止共享。请确认电视在线后重试。');
    }
    pending = pending
      .then(() => sendChunk(s, data))
      .catch(() => closeStudio(s, '音画传输中断，请重新投屏。'))
      .finally(() => {
        s.bytes -= data.size;
        s.queued--;
      });
  };
  rec.onerror = () => closeStudio(s, 'Chrome 编码中断，请重新投屏。');
  rec.onstop = () => closeStudio(s, '');
  s.started = Date.now();
  if (s.ctx) s.input.connect(s.delay).connect(s.level).connect(s.ctx.destination);
  rec.start(120);
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (sender.id !== chrome.runtime.id || msg.target !== 'studio') return;
  const s = current;
  if (msg.type === 'open' && !s) {
    const next = (current = { token: msg.token, seq: 0, bytes: 0, queued: 0 });
    acquire(next, msg)
      .then(() => reply({ ok: true }))
      .catch(() => {
        closeStudio(next);
        reply({ error: '无法取得当前页的音画。请结束其他共享，确认视频可以播放。' });
      });
    return true;
  }
  if (!s || s.token !== msg.token) {
    reply({ ok: false });
    return;
  }
  try {
    if (msg.type === 'close') closeStudio(s);
    if (msg.type === 'record') record(s);
    if (msg.type === 'offset') {
      s.offset = clamp(msg.value, -3000, 3000);
      adjust(s, null, true);
    }
    reply({ ok: true });
  } catch (_) {
    closeStudio(s);
    reply({ error: '音画采集没有启动。请停止其他共享后再试。' });
  }
});
