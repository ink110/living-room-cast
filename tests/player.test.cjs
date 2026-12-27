'use strict';
// 只模拟外层页面。跨域播放器的文档和窗口一经访问就让测试失败。
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { test } = require('node:test');
const vm = require('node:vm');
const script = readFileSync(require.resolve('../chrome/player.js'), 'utf8');

function style() {
  const props = new Map();
  return {
    getPropertyValue: (key) => props.get(key)?.value || '',
    getPropertyPriority: (key) => props.get(key)?.priority || '',
    setProperty: (key, value, priority = '') => props.set(key, { value, priority }),
    removeProperty: (key) => props.delete(key),
  };
}

function page(fullscreen = false) {
  const elements = [];
  const root = { style: style() };
  const body = { style: style(), parentElement: root };
  const document = {
    body,
    documentElement: root,
    fullscreenElement: null,
    querySelectorAll: (tag) => elements.filter((el) => el.tag === tag),
    async exitFullscreen() { this.fullscreenElement = null; },
  };
  const context = vm.createContext({
    document, innerWidth: 2048, innerHeight: 836,
    getComputedStyle: (el) => ({
      visibility: 'visible', opacity: 1, display: 'block',
      getPropertyValue: (key) => el.style.getPropertyValue(key) || 'none',
    }),
  });
  const cinema = vm.runInContext(script + '\ncinema', context);
  function add(tag, width, height, opts = {}) {
    const { left = 0, top = 0 } = opts;
    const el = {
      tag, parentElement: body, style: style(), readyState: 4, paused: false,
      src: 'https://player.example.invalid/embed', allow: '', allowFullscreen: false,
      getAttribute(key) { return this[key] ?? null; },
      hasAttribute(key) { return this[key] != null; },
      getBoundingClientRect: () => ({left, top, width, height, right: left + width, bottom: top + height}),
      get contentDocument() { throw Error('读取了跨域文档'); },
      get contentWindow() { throw Error('读取了跨域窗口'); },
      async requestFullscreen() {
        if (!fullscreen) throw Error('没有全屏授权');
        document.fullscreenElement = this;
      },
      ...opts,
    };
    elements.push(el);
    return el;
  }
  return { add, document, enter: () => cinema('enter', 'one'), leave: (key = 'one') => cinema('leave', key) };
}

test('全屏请求失败后按网页大小铺满播放器，结束后恢复原样', async () => {
  const p = page();
  const movie = p.add('iframe', 960, 540, { allowFullscreen: true });
  movie.style.setProperty('width', '960px', 'important');
  p.document.body.style.setProperty('transform', 'translateZ(0)');
  assert.equal(await p.enter(), 'fit');
  assert.equal(movie.style.getPropertyValue('width'), '100%');
  assert.equal(p.document.body.style.getPropertyValue('transform'), 'none');
  await p.leave('another');
  assert.equal(movie.style.getPropertyValue('position'), 'fixed');
  await p.leave();
  assert.equal(movie.style.getPropertyValue('width'), '960px');
  assert.equal(movie.style.getPropertyPriority('width'), 'important');
  assert.equal(movie.style.getPropertyValue('position'), '');
  assert.equal(p.document.body.style.getPropertyValue('transform'), 'translateZ(0)');
  assert.equal(p.document.documentElement.style.getPropertyValue('overflow'), '');
});

test('电影页有两个已加载的视频时，只全屏可见的主视频，即使暂时处于暂停状态', async () => {
  const p = page(true);
  p.add('video', 0, 0);
  const movie = p.add('video', 2048, 836, { paused: true });
  assert.equal(await p.enter(), 'fullscreen');
  assert.equal(p.document.fullscreenElement, movie);
  await p.leave();
  assert.equal(p.document.fullscreenElement, null);
  assert.equal(movie.paused, true);
});

test('空页和未获全屏授权的网页嵌入框不能直接当作视频', async () => {
  const p = page();
  assert.equal(await p.enter(), 'missing');
  p.add('iframe', 1920, 800);
  assert.equal(await p.enter(), 'missing');
  assert.equal(p.document.documentElement.style.getPropertyValue('overflow'), '');
});

test('保留普通视频优先与显式授权的较小播放器', async () => {
  const p = page(true);
  const video = p.add('video', 800, 450);
  p.add('iframe', 960, 540);
  assert.equal(await p.enter(), 'fullscreen');
  assert.equal(p.document.fullscreenElement, video);
  assert.equal(video.style.getPropertyValue('object-fit'), 'contain');
  await p.leave();
  assert.equal(video.style.getPropertyValue('object-fit'), '');
  const q = page(true);
  const player = q.add('iframe', 640, 360, { allow: 'autoplay; fullscreen' });
  assert.equal(await q.enter(), 'fullscreen');
  assert.equal(q.document.fullscreenElement, player);
});
