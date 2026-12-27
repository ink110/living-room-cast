'use strict';
const el = (id) => document.getElementById(id);
let active = false,
  mac = true,
  currentSound;
function output() {
  const ms = Number(el('delay').value);
  el('value').value = (ms > 0 ? '+' : '') + ms + ' 毫秒';
}
function preference() {
  el('tune').hidden = !(mac || (active && currentSound));
  el('saved').textContent =
    active && currentSound !== mac ? '已保存，下次投屏时切换声音输出。' : '';
}
function show(status = { name: 'idle' }) {
  const { name, note, target, localAudio, sync } = status;
  active = ['waiting', 'buffering', 'playing'].includes(name);
  currentSound = localAudio;
  el('stop').hidden = !active;
  el('state').dataset.error = name === 'error';
  el('status').textContent = {
    idle: '等待投屏',
    waiting: '正在连接电视',
    buffering: '电视正在缓冲',
    playing: '正在投到' + (target || '小米电视'),
    error: '这次投屏未完成',
  }[name];
  el('note').textContent =
    note ||
    (active
      ? localAudio === false
        ? '声音由电视播放。'
        : sync
          ? '声音由 Mac 播放，' +
            (sync.measured ? '已根据电视反馈自动调整延迟。' : '已按本次开播时间估算延迟。')
          : '正在校准 Mac 音箱与电视画面。'
      : '也可以在电影页按 ⌥ ⇧ P 。');
  preference();
}
document.querySelectorAll('input[name=sound]').forEach(
  (r) =>
    (r.onchange = () => {
      mac = r.value === 'mac';
      chrome.storage.local.set({ localAudio: mac });
      preference();
    }),
);
el('delay').oninput = () => {
  output();
  chrome.storage.local.set({ offset: Number(el('delay').value) });
};
el('reset').onclick = () => {
  el('delay').value = 0;
  el('delay').oninput();
};
el('stop').onclick = () => chrome.runtime.sendMessage({ target: 'worker', type: 'stop' });
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === 'session' && changes.status) show(changes.status.newValue);
});
chrome.storage.local.get({ offset: 0, localAudio: true }).then(async (p) => {
  mac = p.localAudio;
  document.querySelector('input[value="' + (mac ? 'mac' : 'tv') + '"]').checked = true;
  el('delay').value = p.offset;
  output();
  show((await chrome.storage.session.get('status')).status);
});
