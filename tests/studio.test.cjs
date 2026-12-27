'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function studio() {
  const changes = [];
  const runtime = {
    onMessage: { addListener() {} },
    sendMessage: async msg => changes.push(msg.sync),
  };
  const clock = {now: 104500};
  const context = vm.createContext({chrome: { runtime }, Date: { now: () => clock.now }});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../chrome/studio.js'),'utf8'),context);
  const param = () => ({
    cancelScheduledValues() {},
    setValueAtTime(value) { this.value = value; },
    linearRampToValueAtTime(value) { this.value = value; },
  });
  const s = {
    started: 100000,
    ctx: {currentTime: 4.5, baseLatency:0.01, outputLatency:0.19},
    offset: 0, level: {gain:param()}, delay:{delayTime:param()},
  };
  return { s, adjust:context.adjust, changes, clock };
}

test('直播进度为零时，开播回执允许音箱按估算延迟输出', () => {
  const {s,adjust,changes,clock} = studio();
  clock.now = 103000;
  adjust(s,{phase:'buffering'});
  assert.equal(changes.length,0);
  adjust(s,{phase:'playing'});
  assert.equal(s.level.gain.value,1);
  assert.equal(s.delay.delayTime.value,2.4);
  assert.equal(changes[0].measured,false);
  clock.now += 30000;
  adjust(s,{phase:'playing'});
  assert.equal(changes.length,1);
  s.offset = -250;
  adjust(s,null,true);
  assert.equal(s.delay.delayTime.value,2.15);
  adjust(s,{phase:'playing',startEpochMs:103650});
  assert.equal(s.delay.delayTime.value,3.2);
  assert.equal(changes.at(-1).measured,true);
});

test('电视先快后慢开播，每次按本次计时，只扣一次音箱与系统的延迟', () => {
  for (const start of [2530, 3970]) {
    const {s,adjust,changes} = studio();
    s.ctx.outputLatency = 10156 / 44100;
    s.ctx.baseLatency = 512 / 44100;
    const ack = {phase:'playing', startEpochMs:s.started + start};
    adjust(s,ack);
    const expected = start - (10156 + 512) / 44.1;
    assert.ok(Math.abs(s.applied - expected) < 0.01);
    for (const drift of [-25, 45, 18, 0])
      adjust(s, {...ack, startEpochMs: ack.startEpochMs + drift});
    assert.equal(changes.length,1);
    adjust(s, {...ack, startEpochMs: ack.startEpochMs + 300});
    assert.equal(changes.length,2);
    assert.ok(Math.abs(s.applied - expected - 300) < 0.01);
    s.offset = 100;
    adjust(s,null,true);
    adjust(s,null,true);
    assert.equal(changes.length,3);
    assert.ok(Math.abs(s.applied - expected - 400) < 0.01);
  }
});

test('长时间缓冲或错误时间戳不会单独触发出声', () => {
  const {s,adjust,changes,clock} = studio();
  clock.now += 5000;
  for (const startEpochMs of [0, NaN, undefined, clock.now + 4000]) {
    adjust(s,{phase:'buffering',startEpochMs});
  }
  adjust(s,null,true);
  assert.equal(changes.length,0);
});

test('电视出声模式没有本机延迟支路', () => {
  const {s,adjust,changes} = studio();
  delete s.ctx;
  adjust(s,{phase:'playing'});
  assert.equal(changes.length,0);
});

test('模拟两小时回执，短抖动不切音，积压和输出设备变化各校准一次', () => {
  const {s,adjust,changes,clock} = studio();
  for (let i=0; i<60000; i++) {
    clock.now += 120;
    s.ctx.currentTime += 0.12;
    if (i === 40000) s.ctx.outputLatency = 0.04;
    const shift = i < 20000 ? 0 : 360;
    const jitter = (i % 3 - 1) * 12;
    adjust(s,{phase:'playing',startEpochMs:s.started + 2740 + shift + jitter});
    const outputMs = (s.ctx.outputLatency + s.ctx.baseLatency) * 1000;
    assert.ok(Math.abs(s.applied + outputMs - 2740 - shift) <= 12.01);
  }
  assert.equal(changes.length,3);
});
