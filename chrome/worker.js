'use strict';
importScripts('player.js');

const host = 'local.ink.livingroomcast';
const studio = chrome.runtime.getURL('studio.html');
const optionsPage = chrome.runtime.getURL('settings.html');
const stage = (s, name, note = '') => {
  if (s && s !== live) return;
  status = { name, note, target: s?.target || '', localAudio: s?.localAudio, sync: s?.sync };
  const [title, text, color] = {
    idle: ['投到小米电视', '', '#36584a'],
    waiting: ['正在连接小米电视 · 再点一次取消', '…', '#4a6858'],
    buffering: ['正在缓冲 · 再点一次停止', '…', '#4a6858'],
    playing: ['正在投屏 · 再点一次停止', 'ON', '#13744b'],
    error: [note, '!', '#bb4024'],
  }[name];
  chrome.action.setTitle({ title: '客厅投屏 · ' + title });
  chrome.action.setBadgeBackgroundColor({ color });
  chrome.action.setBadgeText({ text });
  chrome.storage.session.set({ status });
};
let live;
let status = { name: 'idle' };
const toStudio = (s, type, details = {}) =>
  chrome.runtime.sendMessage({
    target: 'studio',
    token: s.token,
    type,
    ...details,
  });
const screen = (s, mode) =>
  chrome.scripting.executeScript({
    target: { tabId: s.id },
    func: cinema,
    args: [mode, s.token],
    injectImmediately: true,
  });

async function end(s, message = '') {
  if (live !== s || s.ending) return;
  s.ending = true;
  clearTimeout(s.timer);
  s.ack?.({ stop: true });
  try {
    s.port?.postMessage({ type: 'stop' });
  } catch (_) {}
  // 给后台留出结束 FFmpeg、核对并停止本次电视会话的时间。
  if (s.port)
    setTimeout(() => {
      try {
        s.port.disconnect();
      } catch (_) {}
    }, 6500);
  await Promise.allSettled([screen(s, 'leave'), toStudio(s, 'close')]);
  await chrome.offscreen.closeDocument().catch(() => {});
  if (live !== s) return;
  live = null;
  stage(null, message ? 'error' : 'idle', message);
  if (message) chrome.runtime.openOptionsPage().catch(() => {});
}

function bridge(s) {
  const port = (s.port = chrome.runtime.connectNative(host));
  port.onDisconnect.addListener(() => {
    const error = chrome.runtime.lastError?.message;
    if (s.ending || live !== s) return;
    end(s, error ? '连接不到 Mac 上的投屏助手。请运行配套安装程序后重试。' : '投屏连接已结束。');
  });
  port.onMessage.addListener((msg) => {
    if (live !== s || s.ending) return;
    if (msg.type === 'error') return end(s, msg.message || '连接失败，请检查电视。');
    if (msg.type === 'ready' && !s.target) {
      s.target = msg.name;
      stage(s, 'buffering');
      toStudio(s, 'record')
        .then((r) => {
          if (!r?.ok) end(s, r?.error || '电影采集失败，请重新投屏。');
        })
        .catch(() => end(s, '采集页面未启动，请重试。'));
    } else if (msg.type === 'ack' && s.ack && msg.seq === s.seq) {
      const ack = s.ack;
      s.ack = null;
      if (msg.phase === 'playing' && status.name !== 'playing') {
        clearTimeout(s.timer);
        stage(s, 'playing');
      }
      ack({ phase: msg.phase, startEpochMs: msg.startEpochMs });
    } else if (msg.type === 'stopped') end(s);
  });
  port.postMessage({ type: 'start', localAudio: s.localAudio });
}

async function click(tab) {
  if (live) return end(live);
  if (!tab?.id || !/^https?:\/\//i.test(tab.url || '') || tab.incognito) {
    stage(null, 'error', '请在普通 Chrome 窗口播放电影，回到电影所在的网页再点击小电视。');
    return chrome.runtime.openOptionsPage();
  }
  const s = (live = { id: tab.id, token: crypto.randomUUID(), seq: -1 });
  s.timer = setTimeout(() => end(s, '电视没有开始播放，请检查电视和 Mac 的网络后重试。'), 32000);
  // 直接在扩展点击事件里请求当前页的全屏。页面脚本不接触投屏端口或音视频。
  const fit = screen(s, 'enter');
  stage(s, 'waiting');
  try {
    const [result] = await fit;
    if (live !== s || s.ending) return;
    if (!['fullscreen', 'fit'].includes(result?.result)) {
      return end(s, '没找到正在播放的电影。请先播放影片，嵌入式播放器可先点网页全屏。');
    }
    const prefs = await chrome.storage.local.get({ localAudio: true, offset: 0 });
    if (live !== s || s.ending) return;
    s.localAudio = prefs.localAudio !== false;
    if ((await chrome.runtime.getContexts({ contextTypes: ['OFFSCREEN_DOCUMENT'] })).length)
      await chrome.offscreen.closeDocument();
    await chrome.offscreen.createDocument({
      url: 'studio.html',
      reasons: s.localAudio ? ['USER_MEDIA', 'AUDIO_PLAYBACK'] : ['USER_MEDIA'],
      justification: '仅在你发起投屏后传输电影标签页，并按电视播放进度在 Mac 音箱播放声音。',
    });
    if (live !== s || s.ending) return;
    const streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: s.id });
    if (live !== s || s.ending) return;
    const ready = await toStudio(s, 'open', {
      streamId,
      localAudio: s.localAudio,
      offset: prefs.offset,
    });
    if (live !== s || s.ending) return;
    if (!ready?.ok) return end(s, ready?.error || '没有拿到标签页的画面和声音。');
    bridge(s);
  } catch (_) {
    end(s, '当前标签页无法采集。请先结束原有共享，再回到电影网页重试。');
  }
}
chrome.action.onClicked.addListener(click);
chrome.tabs.onRemoved.addListener((id) => {
  if (live?.id === id) end(live);
});
chrome.tabs.onReplaced.addListener((_, id) => {
  if (live?.id === id) end(live);
});
chrome.tabs.onUpdated.addListener((id, change) => {
  if (live?.id === id && change.status === 'loading') end(live);
});
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === 'local' && changes.offset && live?.localAudio) {
    toStudio(live, 'offset', { value: changes.offset.newValue }).catch(() => {});
  }
});
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (sender.id !== chrome.runtime.id || msg.target !== 'worker') return;
  if (sender.url === optionsPage && msg.type === 'stop') {
    if (live) end(live);
    reply({ ok: true });
    return;
  }
  if (sender.url !== studio) return;
  const s = live;
  if (!s || s.ending || s.token !== msg.token) {
    reply({ stop: true });
    return;
  }
  if (msg.type === 'chunk' && !s.ack && s.port && msg.seq === s.seq + 1) {
    s.seq = msg.seq;
    s.ack = reply;
    try {
      s.port.postMessage({ type: 'chunk', seq: s.seq, data: msg.data });
    } catch (_) {
      end(s, '投屏数据没有送达，请重新连接。');
    }
    return true;
  }
  if (msg.type === 'sync') {
    s.sync = msg.sync;
    stage(s, status.name);
  } else if (msg.type === 'ended') end(s, msg.error || '');
  reply({ ok: true });
});
