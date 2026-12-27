(() => {
  'use strict';
  // take() 在调用时结算满 5 秒的窗口，返回
  // windowMs,frames,ptsPairs,ptsOver90,ptsMaxUs,arrivalPairs,arrivalOver90,arrivalMaxUs
  // pairs=0 代表尚无可比较的相邻帧。时间差一律用整数微秒，严格大于 90 ms 才计数。
  window.captureTiming = function captureTiming(track) {
    const disabled = { take: () => '', stop() {} };
    const valid = (n) => Number.isSafeInteger(n) && n >= 0;
    function clock() {
      try {
        const ms = performance.now();
        const us = Math.round(ms * 1000);
        if (Number.isFinite(ms) && ms >= 0 && valid(us)) return us;
      } catch (_) {}
      return null;
    }
    const sample = () => ({ previous: null, pairs: 0, over: 0, max: 0 });
    const pts = sample(),
      arrivals = sample();
    function add(stat, us) {
      const previous = stat.previous;
      stat.previous = valid(us) ? us : null;
      if (previous === null || stat.previous === null || us < previous) return;
      const delta = us - previous;
      ++stat.pairs;
      if (delta > 90000) ++stat.over;
      if (delta > stat.max) stat.max = delta;
    }
    let reader,
      frames = 0,
      stopped = false,
      start = clock();
    if (
      start === null ||
      !track ||
      track.kind !== 'video' ||
      track.readyState === 'ended' ||
      typeof window.MediaStreamTrackProcessor !== 'function'
    )
      return disabled;
    try {
      const proc = new window.MediaStreamTrackProcessor({ track, maxBufferSize: 8 });
      reader = proc.readable.getReader();
    } catch (_) {
      return disabled;
    }

    function stop() {
      if (stopped) return;
      stopped = true;
      // 只结束统计读端，原视频轨道继续供 MediaRecorder 使用。
      try {
        Promise.resolve(reader.cancel()).catch(() => {});
      } catch (_) {}
    }
    async function read() {
      try {
        while (!stopped) {
          const { done, value } = await reader.read();
          if (done) break;
          const at = clock();
          let timestamp = null;
          try {
            timestamp = value.timestamp;
          } catch (_) {
          } finally {
            if (value) value.close();
          }
          if (stopped) break;
          ++frames;
          add(pts, timestamp);
          add(arrivals, at);
        }
      } catch (_) {
        stop();
      } finally {
        stopped = true;
        try {
          reader.releaseLock();
        } catch (_) {}
      }
    }
    function take() {
      if (stopped) return '';
      const end = clock();
      if (end === null || end - start < 5000000) return '';
      const result = [
        Math.round((end - start) / 1000),
        frames,
        pts.pairs,
        pts.over,
        pts.max,
        arrivals.pairs,
        arrivals.over,
        arrivals.max,
      ].join(',');
      start = end;
      frames = 0;
      // 保留上一帧时间，跨窗口的间隔归入收到后一帧的窗口。
      pts.pairs = pts.over = pts.max = arrivals.pairs = arrivals.over = arrivals.max = 0;
      return result;
    }
    read();
    return { take, stop };
  };
})();
