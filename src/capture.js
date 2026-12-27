(() => {
  'use strict';
  const el = (id) => document.getElementById(id);
  const action = el('action'),
    status = el('status'),
    message = el('message'),
    stats = el('stats');
  function quality() {
    return el('compact').checked ? '720p · 60 帧输出' : '1080p · 60 帧输出';
  }
  const mime = 'video/webm;codecs=vp8,opus';
  const avc = 'video/webm;codecs=h264,opus';
  const target = el('targets');
  let previousList = '',
    selected = '';
  function devices(list) {
    const signature = JSON.stringify(list);
    if (signature === previousList) return;
    previousList = signature;
    const keep = list.some((d) => d.key === selected);
    const requireChoice = (!!selected && !keep) || list.length !== 1;
    selected = keep ? selected : requireChoice ? '' : list[0].key;
    target.replaceChildren(
      new Option('请选择电视', ''),
      ...list.map((d) => new Option(d.name + ' · ' + d.ip, d.key)),
    );
    target.hidden = !list.length || (list.length === 1 && !requireChoice);
    target.value = selected;
    el('heading').textContent = list.find((d) => d.key === selected)?.name || '小米电视';
  }
  target.addEventListener('change', () => {
    selected = target.value;
    const d = JSON.parse(previousList).find((d) => d.key === selected);
    el('heading').textContent = d?.name || '小米电视';
    if (mode === 'start') action.disabled = !d;
  });
  const separate = el('separate'),
    cancel = el('cancel'),
    guard = el('guard'),
    kodi = el('kodi');
  const canGuard = !!(
    window.guardCapture &&
    window.MediaStreamTrackProcessor &&
    window.MediaStreamTrackGenerator &&
    window.VideoFrame &&
    window.OffscreenCanvas
  );
  if (!canGuard) guard.checked = false;
  let diagnostics = false;
  function lockChoices() {
    target.disabled = !!active;
    separate.disabled = el('compact').disabled = kodi.disabled = !!active;
    guard.disabled = !!active || !separate.checked || !canGuard;
  }
  function health(c, sample) {
    const [ms, frames, pairs, over, max] = sample.split(',').map(Number);
    if (!pairs || ms < 1000 || c.ending) return;
    const target = el('health');
    target.hidden = false;
    const result =
      '最近 ' +
      Math.round(ms / 1000) +
      ' 秒 · 采集约 ' +
      Math.round((1000 * frames) / ms) +
      ' 帧/秒 · 最长间隔 ' +
      Math.round(max / 1000) +
      ' 毫秒';
    const tip = c.backup
      ? '窗口画面暂时停更，正在使用电影标签页。'
      : max > 120000
        ? c.dual
          ? '如在播放，请保持电影窗口全屏且可见。'
          : '如在播放，建议改用独立窗口。'
        : '';
    target.textContent = tip ? result + '。' + tip : result;
  }
  function explain() {
    lockChoices();
    el('surface').textContent = separate.checked ? '电影窗口画面' : 'Chrome 标签页';
    el('notice').textContent = separate.checked
      ? '所选窗口内的全部内容都会投到电视。只留电影这一页，关闭投屏页即停止。'
      : '只共享选中的标签页。画面和音频在本机处理，关闭本页即停止传输。';
    if (mode === 'start' && !localError) message.textContent = tip();
  }
  separate.addEventListener('change', explain);
  const tip = () =>
    separate.checked
      ? '先把电影标签页拖到新窗口。选择电影标签页并勾选音频，再选同一个电影窗口。'
      : '选择正在播放电影的 Chrome 标签页，勾选「共享标签页音频」。';
  let active = null,
    timer,
    epoch = 0,
    hidden = false,
    localError = '';
  let mode = 'check';

  el('compact').addEventListener('change', () => {
    stats.textContent = quality();
  });
  const available =
    navigator.mediaDevices?.getDisplayMedia &&
    window.MediaRecorder &&
    MediaRecorder.isTypeSupported(mime);

  function show(state, title, hint, button, next, info = quality()) {
    document.body.dataset.state = state;
    for (const [node, value] of [
      [status, title],
      [message, hint],
      [action, button],
      [stats, info],
    ]) {
      if (node.textContent !== value) node.textContent = value;
    }
    mode = next;
    lockChoices();
    cancel.hidden = next !== 'window';
    action.disabled = next === 'wait' || (next === 'start' && !selected);
  }

  async function request(path, method = 'GET', body = null, timeout = 6500, headers = {}) {
    const controller = new AbortController();
    const limit = setTimeout(() => controller.abort(), timeout);
    try {
      const r = await fetch(path, {
        method,
        body,
        headers,
        signal: controller.signal,
        cache: 'no-store',
      });
      if (r.status === 204) return null;
      const result = await r.json();
      if (!r.ok) throw Object.assign(new Error(), { hint: result.error });
      return result;
    } finally {
      clearTimeout(limit);
    }
  }

  function schedule(ms) {
    clearTimeout(timer);
    if (!hidden) timer = setTimeout(check, ms);
  }

  async function check(refresh = false) {
    if (hidden || (active && !active.rec)) return;
    if (!available) {
      show('error', '请使用 Google Chrome', '请在 Mac 上用 Chrome 打开此页面。', '暂不可用', 'wait');
      return;
    }
    const id = ++epoch,
      c = active;
    try {
      const d = await (refresh ? request('refresh', 'POST') : request('status'));
      if (id !== epoch || hidden) return;
      diagnostics = !!d.diagnostics;
      if (!c && !d.session) devices(d.devices);
      if (d.session) el('heading').textContent = d.name + (d.kodi ? ' · Kodi' : '');
      if (c) {
        if (d.phase === 'error' || c.session !== d.session) {
          return finish(c, d.error || '投屏已断开，请重新选择电影标签页。');
        }

        const size = quality() + (c.rec.mimeType.includes('vp8') ? ' · VP8' : ' · H.264');
        const measured = d.fps > 0 ? ' · ' + Math.round(d.fps) + ' 帧/秒' : '';
        const live = d.phase === 'playing';
        show(
          live ? 'live' : 'working',
          live ? '正在投屏' : '电视正在缓冲',
          live
            ? c.dual
              ? '请在电影窗口全屏播放，保持窗口可见。保留此页面，换片前先停止投屏。'
              : '回到电影标签页全屏播放。观看时请保留此页面。'
            : '电视需要几秒钟载入画面，请保留此页面。',
          '停止投屏',
          'stop',
          size + measured,
        );
      } else if (d.session) {
        show(
          'working',
          '已有标签页在投屏',
          '请回到原来的投屏页面停止共享，再选择其他影片。',
          '检查状态',
          'check',
        );
      } else if (!d.ready) {
        show(
          'error',
          '未连接到电视',
          d.error || '请打开电视，确认电视和 Mac 在同一局域网。',
          '重新连接',
          'check',
        );
      } else {
        const standby = d.devices.some((t) => t.key === selected && t.standby);
        show(
          localError ? 'error' : 'ready',
          localError ? '请重新选择' : standby ? '已找到电视' : '电视已就绪',
          localError || tip(),
          '选择电影标签页',
          'start',
        );
      }
    } catch (_) {
      if (id !== epoch || hidden) return;
      if (c) return finish(c, '本机投屏服务已断开，请重新打开投屏工具。');
      show('error', '无法连接投屏工具', '请在 Mac 上重新打开投屏工具。', '重新连接', 'check');
    }
    schedule(active ? 2000 : 8000);
  }

  function endPicking(c) {
    if (!c.picker) return;
    clearInterval(c.pickerTimer);
    navigator.sendBeacon('picked/' + c.picker);
    c.picker = null;
  }

  function release(c) {
    endPicking(c);
    c.timing?.stop();
    c.tabTiming?.stop();
    c.guard?.stop();
    clearTimeout(c.waitTimer);
    if (c.rec && c.rec.state !== 'inactive') c.rec.stop();
    for (const source of [c.tab, c.window]) source?.getTracks().forEach((t) => t.stop());
    c.queue.length = 0;
  }

  async function finish(c, reason = '') {
    if (!c || active !== c || c.ending) return;
    c.ending = true;
    ++epoch;
    clearTimeout(timer);
    release(c);
    localError = reason;
    if (c.session) {
      show('working', '正在停止投屏', '已停止共享画面和声音。', '正在停止…', 'wait');
      try {
        await request('stop/' + c.session, 'POST', null, 4500);
      } catch (_) {
        navigator.sendBeacon('stop/' + c.session);
      }
    }
    if (active !== c) return;
    active = null;
    previousList = '';
    el('health').hidden = true;
    explain();
    show(
      reason ? 'error' : 'ready',
      reason ? '请重新选择' : '电视已就绪',
      reason || tip(),
      '选择电影标签页',
      'start',
    );
    schedule(1800);
  }

  // WebM 分片共用一个文件头，必须按事件顺序送入同一个解码器。
  async function drain(c) {
    if (c.busy) return;
    c.busy = true;
    try {
      while (active === c && !c.ending && c.queue.length) {
        const chunk = c.queue.shift();
        const headers = {};
        for (const [label, probe] of [
          ['Video', c.timing],
          ['Tab', c.tabTiming],
        ]) {
          const stats = probe?.take();
          if (stats && label === 'Video') health(c, stats);
          if (stats && diagnostics) headers['X-' + label + '-Timing'] = stats;
        }
        await request('push/' + c.session, 'POST', chunk, 9000, headers);
        c.pending -= chunk.size;
      }
    } catch (e) {
      finish(c, e.hint || '画面传输中断，请重新投屏。');
    } finally {
      c.busy = false;
    }
  }

  async function start() {
    if (active || hidden) return;
    clearTimeout(timer);
    ++epoch;
    localError = '';
    const c = (active = {
      target: selected,
      dual: separate.checked,
      queue: [],
      pending: 0,
      busy: false,
      ending: false,
    });
    // 选择电影时避免 Finder 重开控制页抢走焦点。不要等待网络，保留点击授权。
    c.picker = crypto.randomUUID();
    const picking = () => navigator.sendBeacon('picking/' + c.picker);
    picking();
    c.pickerTimer = setInterval(picking, 45000);
    show('working', '等待选择标签页', tip(), '正在选择…', 'wait');
    try {
      // 在点击事件中直接请求共享，用户选择前不启动电视端播放。
      const ctrl = c.dual && window.CaptureController ? new CaptureController() : null;
      if (ctrl) {
        try {
          ctrl.setFocusBehavior('focus-capturing-application');
        } catch (_) {}
      }
      c.tab = c.stream = await navigator.mediaDevices.getDisplayMedia({
        ...(ctrl ? { controller: ctrl } : {}),
        video: {
          displaySurface: 'browser',
          frameRate: { ideal: 60, max: 60 },
          width: { max: el('compact').checked ? 1280 : 1920 },
          height: { max: el('compact').checked ? 720 : 1080 },
        },
        audio: { suppressLocalAudioPlayback: true },
        systemAudio: 'exclude',
        selfBrowserSurface: 'exclude',
        monitorTypeSurfaces: 'exclude',
        surfaceSwitching: 'exclude',
      });
      if (active !== c || c.ending) return release(c);
      c.video = c.stream.getVideoTracks()[0];
      if (c.video?.getSettings().displaySurface !== 'browser')
        return finish(c, '请切到「Chrome 标签页」，选择电影所在的那一页。');
      if (!c.stream.getAudioTracks().some((t) => t.readyState === 'live'))
        return finish(c, '未共享声音，请勾选「共享标签页音频」再试。');
      for (const t of c.stream.getTracks())
        t.addEventListener('ended', () => finish(c), { once: true });
      c.video.contentHint = 'motion';
      try {
        const w = el('compact').checked ? 1280 : 1920,
          h = el('compact').checked ? 720 : 1080;
        await c.video.applyConstraints({
          width: { max: w },
          height: { max: h },
          frameRate: { min: 60, ideal: 60, max: 60 },
        });
      } catch (_) {}
      if (active !== c || c.ending) return release(c);
      if (c.dual) {
        show(
          'ready',
          '标签页声音已就绪',
          '接下来选「窗口」里的电影窗口。不要选投屏页。窗口中出现的其他内容也会显示在电视上。',
          '选择电影窗口',
          'window',
        );
        c.waitTimer = setTimeout(() => finish(c, '已取消等待，请重新选择。'), 120000);
        return;
      }
      await connect(c);
    } catch (e) {
      if (e.name === 'NotAllowedError' || e.name === 'AbortError') return finish(c);
      finish(c, '请切到客厅投屏页面，再选择电影标签页。');
    }
  }

  async function selectWindow(c) {
    if (!c || !c.dual || c.ending) return;
    clearTimeout(c.waitTimer);
    show('working', '选择窗口', '选择单独播放电影的 Chrome 窗口。', '正在选择…', 'wait');
    try {
      const w = el('compact').checked ? 1280 : 1920,
        h = el('compact').checked ? 720 : 1080;
      c.window = await navigator.mediaDevices.getDisplayMedia({
        video: {
          displaySurface: 'window',
          cursor: 'never',
          width: { max: w },
          height: { max: h },
          frameRate: { ideal: 60, max: 60 },
        },
        audio: false,
        systemAudio: 'exclude',
        selfBrowserSurface: 'exclude',
        monitorTypeSurfaces: 'exclude',
        surfaceSwitching: 'exclude',
      });
      if (active !== c || c.ending) return release(c);
      const win = c.window.getVideoTracks()[0];
      if (win?.getSettings().displaySurface !== 'window')
        return finish(c, '请在「窗口」中选择电影窗口。');
      win.addEventListener('ended', () => finish(c), { once: true });
      win.contentHint = 'motion';
      try {
        await win.applyConstraints({ frameRate: { ideal: 60, max: 60 }, cursor: 'never' });
      } catch (_) {}
      if (active !== c || c.ending) return release(c);
      if (diagnostics) c.tabTiming = window.captureTiming?.(c.video);
      if (guard.checked && canGuard) {
        c.guard = window.guardCapture(
          win,
          c.video,
          (useTab) => {
            if (c.ending || c !== active) return;
            c.backup = useTab;
            el('surface').textContent = useTab ? '电影标签页画面' : '电影窗口画面';
          },
          () => finish(c, '窗口采集已中断。请在「更多选项」中取消自动切回，再重新投屏。'),
        );
      }
      c.video = c.guard?.track || win;
      c.video.contentHint = 'motion';
      c.stream = new MediaStream([c.video, c.tab.getAudioTracks()[0]]);
      await connect(c);
    } catch (e) {
      return finish(c, '没有共享窗口。可取消勾选独立窗口，再使用标签页投屏。');
    }
  }
  async function connect(c) {
    try {
      c.timing = window.captureTiming?.(c.video);
      show(
        'working',
        '正在连接电视',
        '请保持电影标签页打开。自动打开电视的「无线投屏」可能需要十几秒。',
        '连接中…',
        'wait',
      );
      const data = await request(el('compact').checked ? 'small' : 'start', 'POST', null, 26000, {
        'X-Receiver': kodi.checked ? 'kodi' : 'native',
        'X-Target': c.target,
      });
      if (!data.session) return finish(c, '未能开始投屏，请重试。');
      c.session = encodeURIComponent(data.session);
      endPicking(c);
      if (active !== c || c.ending) return navigator.sendBeacon('stop/' + c.session);
      const settings = {
        videoBitsPerSecond: el('compact').checked ? 6200000 : 12000000,
        audioBitsPerSecond: 160000,
      };
      try {
        c.rec = new MediaRecorder(c.stream, {
          mimeType: MediaRecorder.isTypeSupported(avc) ? avc : mime,
          ...settings,
        });
      } catch (_) {
        c.rec = new MediaRecorder(c.stream, { mimeType: mime, ...settings });
      }
      c.rec.ondataavailable = (e) => {
        if (!e.data.size || active !== c || c.ending) return;
        c.queue.push(e.data);
        c.pending += e.data.size;
        if (c.pending > 20 * 1024 * 1024 || c.queue.length > 80) {
          return finish(c, '传输积压过多，已停止共享。请重新投屏。');
        }
        drain(c);
      };
      c.rec.onerror = () => finish(c, 'Chrome 无法传输这个标签页，请检查影片能否共享。');
      c.rec.onstop = () => finish(c);
      c.rec.start(100);
      show('working', '电视正在缓冲', '请保留此页面，几秒后电视会显示画面。', '停止投屏', 'stop');
      schedule(1400);
    } catch (e) {
      if (e.name === 'NotAllowedError' || (e.name === 'AbortError' && !c.stream)) return finish(c);
      if (e.name === 'InvalidStateError') return finish(c, '请先切回客厅投屏窗口，再重新选择。');
      finish(
        c,
        e.hint ||
          (c.stream
            ? '连接未成功，请检查电视后重试。'
            : '未能共享画面，请在 Chrome 中重新选择电影标签页。'),
      );
    }
  }

  action.addEventListener('click', () => {
    if (mode === 'window') return selectWindow(active);
    if (mode === 'stop') return finish(active);
    if (mode === 'start') return start();
    if (mode === 'check') {
      show('working', '正在查找电视', '请确保电视已开机。', '连接中…', 'wait');
      check(true);
    }
  });
  cancel.addEventListener('click', () => finish(active));
  explain();
  window.addEventListener('pagehide', () => {
    hidden = true;
    ++epoch;
    clearTimeout(timer);
    const c = active;
    active = null;
    if (c) {
      c.ending = true;
      release(c);
      if (c.session) navigator.sendBeacon('stop/' + c.session);
    }
  });
  window.addEventListener('pageshow', () => {
    if (hidden) {
      hidden = false;
      check();
    }
  });
  show('working', '正在查找电视', '请确保电视已开机。', '连接中…', 'wait');
  check();
})();
