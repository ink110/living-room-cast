// 使用真实的扩展 worker 和模拟时钟。无浏览器、网络、电视或本机进程。
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const extension = 'hmgbeocpmccioljppjpblplaepnpjfeo';
const movie = { id: 17, url: 'https://example.invalid/movie' };
const getURL = (file) => 'chrome-extension://' + extension + '/' + file;
const flush = () => new Promise((resolve) => setImmediate(resolve));

function event() {
  const listeners = [];
  return {
    addListener: (listener) => listeners.push(listener),
    emit(...args) {
      assert.equal(listeners.length, 1);
      return listeners[0](...args);
    },
  };
}

function clock() {
  let now = 0;
  const timers = new Map();
  return {
    setTimeout(fn, delay) {
      const id = Symbol();
      timers.set(id, { fn, due: now + delay });
      return id;
    },
    clearTimeout: (id) => timers.delete(id),
    async advance(ms) {
      const end = now + ms;
      while (true) {
        const next = [...timers].sort((a, b) => a[1].due - b[1].due)[0];
        if (!next || next[1].due > end) break;
        timers.delete(next[0]);
        now = next[1].due;
        await next[1].fn();
        await flush();
      }
      now = end;
    },
    get pending() { return timers.size; },
  };
}

async function start(localAudio = true) {
  const timer = clock();
  const state = { timer, sent: [], studio: [], screen: [], options: 0 };
  const port = {
    onMessage: event(),
    onDisconnect: event(),
    postMessage: (message) => state.sent.push(structuredClone(message)),
    disconnect: () => { state.disconnected = true; },
  };
  const chrome = {
    action: {
      onClicked: event(),
      setTitle() {},
      setBadgeBackgroundColor() {},
      setBadgeText: ({ text }) => { state.badge = text; },
    },
    storage: {
      local: { get: async () => ({ localAudio, offset: 75 }) },
      session: { set: ({ status }) => { state.status = structuredClone(status); } },
      onChanged: event(),
    },
    scripting: {
      async executeScript({ target, args, func }) {
        assert.equal(target.tabId, movie.id);
        assert.equal(typeof func, 'function');
        state.screen.push(args[0]);
        return [{ result: 'fullscreen' }];
      },
    },
    tabs: { onUpdated: event(), onRemoved: event(), onReplaced: event() },
    runtime: {
      id: extension,
      getURL,
      getContexts: async () => [],
      onMessage: event(),
      connectNative(name) {
        assert.equal(name, 'local.ink.livingroomcast');
        return port;
      },
      async sendMessage(message) {
        assert.equal(message.target, 'studio');
        state.studio.push(structuredClone(message));
        return { ok: true };
      },
      async openOptionsPage() { state.options++; },
    },
    offscreen: {
      async createDocument(options) { state.document = structuredClone(options); },
      async closeDocument() { state.document = null; },
    },
    tabCapture: {
      async getMediaStreamId({ targetTabId }) {
        assert.equal(targetTabId, movie.id);
        assert.equal(state.document.url, 'studio.html');
        return 'mock-stream';
      },
    },
  };
  const context = vm.createContext({
    chrome,
    crypto: { randomUUID: () => 'test-token' },
    setTimeout: timer.setTimeout,
    clearTimeout: timer.clearTimeout,
    importScripts(file) {
      assert.equal(file, 'player.js');
      run(file);
    },
  });
  function run(file) {
    const source = fs.readFileSync(path.join(__dirname, '../chrome', file), 'utf8');
    vm.runInContext(source, context, { filename: file });
  }
  run('worker.js');
  state.toggle = () => chrome.action.onClicked.emit(movie);
  state.host = (message) => port.onMessage.emit(message);
  state.chunk = (seq) => {
    const replies = [];
    const keepOpen = chrome.runtime.onMessage.emit(
      { target: 'worker', type: 'chunk', token: 'test-token', seq, data: 'AQID' },
      { id: extension, url: getURL('studio.html') },
      (reply) => replies.push(structuredClone(reply)),
    );
    assert.equal(keepOpen, true, '异步回执前应保留 Chrome 消息通道');
    assert.deepEqual(state.sent.at(-1), { type: 'chunk', seq, data: 'AQID' });
    assert.deepEqual(replies, []);
    return replies;
  };
  await state.toggle();
  assert.equal(state.status.name, 'waiting');
  assert.deepEqual(state.sent, [{ type: 'start', localAudio }]);
  assert.deepEqual(state.screen, ['enter']);
  state.host({ type: 'ready', name: '模拟电视' });
  await flush();
  assert.equal(state.status.name, 'buffering');
  assert.ok(state.document.reasons.includes('USER_MEDIA'));
  assert.deepEqual(state.studio.map((m) => m.type), ['open', 'record']);
  assert.equal(state.studio[0].streamId, 'mock-stream');
  assert.equal(state.studio[0].offset, 75);
  assert.equal(state.studio[0].localAudio, localAudio);
  assert.equal(state.studio[0].token, state.studio[1].token);
  return state;
}

test('匹配当前分片的 playing 回执取消启动超时，长时间播放后仍能继续传输', async () => {
  const s = await start();
  const replies = s.chunk(0);
  s.host({ type: 'ack', seq: 9, phase: 'playing' });
  assert.deepEqual(replies, []);
  assert.equal(s.status.name, 'buffering');
  await s.timer.advance(31999);
  s.host({ type: 'ack', seq: 0, phase: 'playing', startEpochMs: 1234 });
  assert.deepEqual(replies, [{ phase: 'playing', startEpochMs: 1234 }]);
  assert.equal(s.status.name, 'playing');
  assert.equal(s.badge, 'ON');
  assert.equal(s.timer.pending, 0);
  await s.timer.advance(2 * 60 * 60 * 1000);
  assert.equal(s.status.name, 'playing');
  assert.equal(s.options, 0);
  assert.ok(!s.sent.some((m) => m.type === 'stop'));
  const next = s.chunk(1);
  s.host({ type: 'ack', seq: 1, phase: 'playing', startEpochMs: 1234 });
  assert.equal(next[0].phase, 'playing');
  await s.toggle();
  assert.equal(s.status.name, 'idle');
});

test('始终收到 buffering 回执时，仍在启动后第 32 秒停止并显示错误', async () => {
  const s = await start(false);
  for (let seq = 0; seq < 4; ++seq) {
    await s.timer.advance(seq === 3 ? 7999 : 8000);
    const replies = s.chunk(seq);
    s.host({ type: 'ack', seq, phase: 'buffering' });
    assert.equal(replies[0].phase, 'buffering');
    assert.equal(s.status.name, 'buffering');
  }
  assert.equal(s.options, 0);
  await s.timer.advance(1);
  assert.equal(s.status.name, 'error');
  assert.match(s.status.note, /电视没有开始播放/);
  assert.equal(s.badge, '!');
  assert.equal(s.options, 1);
  assert.deepEqual(s.sent.at(-1), { type: 'stop' });
  assert.equal(s.studio.at(-1).type, 'close');
  assert.equal(s.document, null);
  assert.deepEqual(s.screen, ['enter', 'leave']);
  await s.timer.advance(6500);
  assert.equal(s.disconnected, true);
});

test('再次点击会释放等待中的回执，延迟到达的 playing 不应恢复已停止的会话', async () => {
  const s = await start();
  const replies = s.chunk(0);
  await s.toggle();
  assert.deepEqual(replies, [{ stop: true }]);
  s.host({ type: 'ack', seq: 0, phase: 'playing' });
  await s.timer.advance(60000);
  assert.equal(s.status.name, 'idle');
  assert.equal(s.options, 0);
  assert.equal(s.badge, '');
  assert.equal(s.document, null);
  assert.equal(s.sent.filter((m) => m.type === 'stop').length, 1);
  assert.deepEqual(s.screen, ['enter', 'leave']);
});
