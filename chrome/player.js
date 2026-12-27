// 此函数仅在用户点击扩展时注入当前页。所有临时样式由该次会话持有。
async function cinema(mode, token) {
  const key = '__livingRoomMovie';
  const existing = globalThis[key];
  if (mode === 'leave') {
    if (existing?.token === token) await existing.restore();
    return;
  }
  if (existing) await existing.restore();
  const size = (el) => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return s.visibility === 'hidden' ||
      s.display === 'none' ||
      Number(s.opacity) === 0 ||
      r.right <= 0 ||
      r.bottom <= 0 ||
      r.left >= innerWidth ||
      r.top >= innerHeight ||
      r.width < 170 ||
      r.height < 90
      ? 0
      : r.width * r.height;
  };
  const state = { token };
  globalThis[key] = state;
  const cleanup = [];
  state.restore = async () => {
    if (globalThis[key] !== state) return;
    delete globalThis[key];
    for (const fn of cleanup.reverse()) fn();
    if (state.full && document.fullscreenElement === state.full) {
      await document.exitFullscreen().catch(() => {});
    }
  };
  if (document.fullscreenElement) return 'fullscreen';
  // 优先选择正在播放的大视频，保留播放器上的字幕和进度控制。
  const list = [...document.querySelectorAll('video')].filter((v) => size(v) && v.readyState >= 1);
  list.sort((a, b) => Number(a.paused) - Number(b.paused) || size(b) - size(a));
  const video = list[0];
  let box = video;
  if (video) {
    for (let p = video.parentElement; p && p !== document.body; p = p.parentElement) {
      const ratio = size(p) / size(video);
      if (ratio < 0.94 || ratio > 1.13 || p.querySelectorAll('video').length !== 1) break;
      box = p;
      if (
        p.matches(
          '.dplayer,.video-js,.xgplayer,.artplayer-app,.bpx-player-container,.html5-video-player,[role=application]',
        )
      )
        break;
    }
  } else {
    // 跨站播放器只放大嵌入框，不读取其中的网页内容。
    const frames = [...document.querySelectorAll('iframe')].filter(
      (f) => size(f) >= 320 * 170 && (f.allowFullscreen || /fullscreen/i.test(f.allow || '')),
    );
    box = frames.sort((a, b) => size(b) - size(a))[0];
  }
  if (!box) {
    await state.restore();
    return 'missing';
  }
  const style = (el, property, value) => {
    const old = el.style.getPropertyValue(property);
    const priority = el.style.getPropertyPriority(property);
    el.style.setProperty(property, value, 'important');
    cleanup.push(() => {
      if (el.style.getPropertyValue(property) !== value) return;
      if (old) el.style.setProperty(property, old, priority);
      else el.style.removeProperty(property);
    });
  };
  const fit = (el) => {
    for (const prop of ['width', 'height']) {
      style(el, prop, '100%');
      style(el, 'max-' + prop, 'none');
    }
  };
  let full = false;
  try {
    await box.requestFullscreen({ navigationUI: 'hide' });
    full = document.fullscreenElement === box;
  } catch (_) {}
  if (state !== globalThis[key]) {
    if (full) await document.exitFullscreen().catch(() => {});
    return 'cancelled';
  }
  if (full) state.full = box;
  else {
    // 未获网页全屏授权时仍让电影铺满标签页，投屏内容不含浏览器工具栏。
    for (let p = box.parentElement; p; p = p.parentElement) {
      const css = getComputedStyle(p);
      for (const prop of ['transform', 'filter', 'perspective', 'contain']) {
        if (css.getPropertyValue(prop) !== 'none') style(p, prop, 'none');
      }
    }
    style(box, 'position', 'fixed');
    style(box, 'inset', '0px');
    style(box, 'z-index', '2147483647');
    style(document.documentElement, 'overflow', 'hidden');
  }
  style(box, 'background-color', 'rgb(0, 0, 0)');
  fit(box);
  if (video) {
    if (box !== video) fit(video);
    style(video, 'object-fit', 'contain');
  }
  return full ? 'fullscreen' : 'fit';
}
