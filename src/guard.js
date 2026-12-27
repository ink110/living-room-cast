(() => {
  'use strict';
  // 主画面单独来自电影窗口，备用画面只取自用户已选的同一电影标签页。
  // 不依赖后台标签页可能被节流的定时器。按帧到达时钟判断窗口是否停更。
  window.guardCapture = function guardCapture(win, tab, onChange, onFatal) {
    const Processor = window.MediaStreamTrackProcessor,
      Generator = window.MediaStreamTrackGenerator;
    if (!Processor || !Generator || !window.VideoFrame || !window.OffscreenCanvas) return null;
    let output,
      writer,
      closed = false,
      busy = false;
    const inputs = [];
    function stop() {
      if (closed) return;
      closed = true;
      for (const reader of inputs) {
        try {
          reader.cancel().catch(() => {});
        } catch (_) {}
      }
      try {
        writer?.abort().catch(() => {});
      } catch (_) {}
      try {
        output?.stop();
      } catch (_) {}
    }
    try {
      output = new Generator({ kind: 'video' });
      writer = output.writable.getWriter();
      for (const track of [win, tab]) {
        inputs.push(new Processor({ track, maxBufferSize: 2 }).readable.getReader());
      }
    } catch (_) {
      stop();
      return null;
    }
    let started = performance.now(),
      lastWin = null,
      consecutive = 0,
      recovering = 0;
    let backup = false,
      lastOut = null,
      startUs = null,
      canvas,
      context;
    function select(isTab, now) {
      if (isTab) {
        if (!backup && now - (lastWin ?? started) > 78) {
          backup = true;
          consecutive = 0;
          onChange(true);
        }
        return backup;
      }
      const interval = lastWin === null ? Infinity : now - lastWin;
      lastWin = now;
      if (backup) {
        if (!consecutive || interval > 85) {
          consecutive = 1;
          recovering = now;
        } else ++consecutive;
        if (consecutive >= 10 && now - recovering >= 450) {
          backup = false;
          onChange(false);
        }
      }
      return !backup;
    }
    function failed() {
      if (!closed) {
        stop();
        onFatal();
      }
    }
    async function send(frame, now) {
      // 两个来源的时间戳基准可能不同。统一到首帧时钟，不改变音轨。
      const us = Math.round(now * 1000);
      if (startUs === null) startUs = frame.timestamp - us;
      // 首帧可能来自备用轨。主轨迟到或重置时间戳时也保持同一时钟。
      const rebuild = backup || Math.abs(frame.timestamp - us - startUs) > 180000;
      const pts = rebuild ? us + startUs : frame.timestamp;
      if (busy || (lastOut !== null && pts - lastOut < 5500)) return;
      lastOut = pts;
      busy = true;
      let next;
      try {
        // Chrome 会让从另一个轨道克隆的帧继承原采集时钟。
        // 备用或时钟重置时才重建画面，正常窗口直接传递原帧。
        if (rebuild) {
          const w = frame.displayWidth,
            h = frame.displayHeight;
          if (!context || canvas.width !== w || canvas.height !== h) {
            canvas = new OffscreenCanvas(w, h);
            context = canvas.getContext('2d', { alpha: false, desynchronized: true });
          }
          context.drawImage(frame, 0, 0, w, h);
          next = new VideoFrame(canvas, { timestamp: pts, alpha: 'discard' });
        } else next = frame.clone();
        await writer.write(next);
      } catch (_) {
        failed();
      } finally {
        next?.close();
        busy = false;
      }
    }
    async function read(reader, isTab) {
      try {
        while (!closed) {
          const { done, value } = await reader.read();
          if (done) {
            failed();
            break;
          }
          try {
            const t = performance.now();
            if (!closed && select(isTab, t)) send(value, t);
          } finally {
            value.close();
          }
        }
      } catch (_) {
        failed();
      } finally {
        try {
          reader.releaseLock();
        } catch (_) {}
      }
    }
    read(inputs[0], false);
    read(inputs[1], true);
    return { track: output, stop };
  };
})();
