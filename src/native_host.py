"""Chrome Native Messaging 入口。每个端口独占一个 Hub，不打开网页控制服务。"""

import base64
import binascii
import collections
import json
import os
import re
import signal
import statistics
import struct
import sys
import threading
import time
import xml.etree.ElementTree as ET

from main import Hub
from stream import spawn

ORIGIN = "chrome-extension://hmgbeocpmccioljppjpblplaepnpjfeo/"
LENGTH = struct.Struct("=I")
MAX_MESSAGE = 8 * 1024 * 1024


class HostError(Exception):
    pass


def read_exact(src, size):
    data = bytearray()
    while len(data) < size:
        part = src.read(size - len(data))
        if not part:
            if data:
                raise HostError("投屏消息不完整。")
            return None
        data.extend(part)
    return data


def receive(src):
    header = read_exact(src, LENGTH.size)
    if header is None:
        return None
    size = LENGTH.unpack(header)[0]
    if not 0 < size <= MAX_MESSAGE:
        raise HostError("投屏消息长度超出限制。")
    data = read_exact(src, size)
    if data is None:
        raise HostError("投屏消息不完整。")
    try:
        msg = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise HostError("无法读取投屏消息。") from None
    if not isinstance(msg, dict):
        raise HostError("投屏消息格式不正确。")
    return msg


def send(dst, **message):
    data = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode()
    frame = LENGTH.pack(len(data)) + data
    signal.alarm(5)
    try:
        while frame:
            n = dst.write(frame)
            if not n:
                raise BrokenPipeError()
            frame = frame[n:]
        dst.flush()
    finally:
        signal.alarm(0)


def start(hub):
    status = hub.status()
    if not status["ready"]:
        raise HostError(status["error"] or "未找到小米电视，请检查电视和 Wi-Fi。")
    if len(hub.devices) != 1:
        raise HostError("发现多台小米电视，请用客厅投屏应用选择。")
    tv = next(iter(hub.devices.values()))
    # 查询的是 DLNA 接收器。部分机型不支持查询，仍可正常接收投屏。
    try:
        state = tv.state()
    except (OSError, RuntimeError, ValueError, ET.ParseError):
        state = None
    if (state or "").strip().upper() in ("PLAYING", "PAUSED_PLAYBACK"):
        raise HostError("电视已有投屏，请先结束原来的投屏。")
    try:
        hub.start(small=True, kodi=False, target=tv.key)
    except ValueError as exc:
        raise HostError(str(exc)) from None
    return tv.name


def push(cast, msg, seq):
    if type(msg.get("seq")) is not int or msg["seq"] != seq:
        raise HostError("视频片段顺序错误，请重新投屏。")
    data = msg.get("data")
    if not isinstance(data, str) or not data:
        raise HostError("没有收到视频数据。")
    try:
        chunk = base64.b64decode(data, validate=True)
        if not chunk:
            raise ValueError
    except (ValueError, binascii.Error):
        raise HostError("视频片段格式不正确。") from None
    if not cast.closed:
        try:
            cast.push(chunk)
        except (OSError, ValueError):
            raise HostError(cast.error or "视频传输中断，请重新投屏。") from None
    phase = cast.phase
    if cast.closed or phase not in ("buffering", "playing"):
        raise HostError(cast.error or "投屏已结束。")
    return phase


class PlaybackClock:
    """只为 Mac 音箱估计开播时间，按电视反馈和实际传输节奏校准。"""

    def __init__(self):
        self.done = threading.Event()
        self.samples = collections.deque(maxlen=2)
        self.transfer = collections.deque(maxlen=5)
        self.anchor = None
        self.wall_offset = time.time() - time.monotonic()

    def estimate(self, cast):
        anchor = self.anchor
        if anchor is None:
            return None
        epoch, baseline = anchor
        # 对最近几次回执取中位数。一次写阻塞、系统调度抖动不应打断声音。
        if cast.transfer_origin is not None and baseline is not None:
            self.transfer.append(cast.transfer_origin)
            if len(self.transfer) == self.transfer.maxlen:
                epoch += statistics.median(self.transfer) - baseline
        return round(epoch * 1000)

    def observe_start(self, cast):
        # 小米 hyperDLNA 播放直播 TS 时进度恒为零，但它会在收到首批
        # 画面后切换到 PLAYING。测量这次切换，不用发出 Play 命令的时间。
        previous = None
        deadline = time.monotonic() + 6
        while (
            not cast.closed and not self.done.is_set() and time.monotonic() < deadline
        ):
            before = time.monotonic()
            try:
                state = (cast.tv.state() or "").strip().upper()
            except (OSError, RuntimeError, ValueError, ET.ParseError):
                state = ""
            after = time.monotonic()
            stamp = (before + after) / 2
            if state == "PLAYING" or cast.phase == "playing":
                origin = cast.transfer_origin
                if origin is None:
                    return
                if (
                    previous is not None
                    and 0 < stamp - previous <= 0.3
                    and after - before < 0.2
                ):
                    stamp = (previous + stamp) / 2
                elif getattr(cast.tv, "model", "").casefold() == "hyperdlna":
                    # 错过状态切换时，以首包至开播的实测间隔估算。
                    stamp = origin + 0.72
                self.anchor = (self.wall_offset + stamp, origin)
                return
            if state == "TRANSITIONING" and after - before < 0.2:
                previous = stamp
            if self.done.wait(0.075):
                return

    def watch(self, cast):
        while not cast.closed and not (cast.sent and cast.last_read > 0):
            if self.done.wait(0.1):
                return
        self.observe_start(cast)
        # 不支持进度的电视只短暂尝试，避免持续查询。
        while not cast.closed and not self.done.is_set():
            self.sample(cast, 2)
            if self.done.wait(12 if self.samples else 30):
                return

    def boundary(self, cast, epoch):
        # 进度恢复后须连续验证两次，忽略一次跳秒和重置。旧读数不参与下一轮。
        self.samples.append(epoch)
        if len(self.samples) >= 2 and abs(self.samples[-1] - self.samples[-2]) < 0.12:
            self.anchor = (statistics.median(self.samples), cast.transfer_origin)

    def sample(self, cast, count):
        deadline = time.monotonic() + count + 2
        self.samples.clear()
        prev = None
        invalid = 0
        while (
            not cast.closed and not self.done.is_set() and time.monotonic() < deadline
        ):
            before = time.monotonic()
            try:
                pos = cast.tv.position()[0]
            except (OSError, RuntimeError, ValueError, ET.ParseError):
                return
            after = time.monotonic()
            if not pos or not re.fullmatch(r"[0-9]{1,3}:[0-5][0-9]:[0-5][0-9]", pos):
                # 部分接收器在首帧之前短暂返回空进度。
                prev = None
                invalid += 1
                if invalid >= 5 or self.done.wait(0.25):
                    return
                continue
            invalid = 0
            h, m, s = map(int, pos.split(":"))
            seconds = h * 3600 + m * 60 + s
            if seconds == 0 and after >= deadline - 2:
                return
            stamp = (before + after) / 2
            if not 0 <= after - before <= 0.25:
                prev = None
            else:
                if prev and seconds == prev[0] + 1 and 0 < stamp - prev[1] <= 0.4:
                    self.boundary(
                        cast, self.wall_offset + (stamp + prev[1]) / 2 - seconds
                    )
                    count -= 1
                    if not count:
                        return
                prev = seconds, stamp
            if self.done.wait(0.09):
                return


def session(hub, src, dst, clock):
    seq = 0
    while True:
        # 一整条消息共用时限，残缺的头部和正文都不能无限占住编码器。
        signal.alarm(15)
        msg = receive(src)
        if msg is None or msg.get("type") == "stop":
            return
        signal.alarm(15)
        if msg.get("type") == "start" and hub.current is None:
            send(dst, type="ready", name=start(hub))
            if msg.get("localAudio") is True:
                spawn(lambda cast=hub.current: clock.watch(cast))
        elif msg.get("type") == "chunk" and hub.current is not None:
            phase = push(hub.current, msg, seq)
            ack = {"type": "ack", "seq": seq, "phase": phase}
            epoch_ms = clock.estimate(hub.current)
            if epoch_ms is not None:
                ack["startEpochMs"] = epoch_ms
            send(dst, **ack)
            seq += 1
        else:
            raise HostError("投屏指令或顺序错误。")


def run(origin, src, dst):
    os.environ.pop("CAST_METRICS", None)
    try:
        if origin != ORIGIN:
            raise HostError("请通过客厅投屏扩展启动。")
        hub = Hub()
        clock = PlaybackClock()
        try:
            session(hub, src, dst, clock)
        finally:
            signal.alarm(0)
            clock.done.set()
            hub.end()
        reply = {"type": "stopped"}
    except HostError as exc:
        reply = {"type": "error", "message": str(exc)}
    except Exception:  # noqa: BLE001 — 原生端口只向扩展暴露可读错误。
        reply = {"type": "error", "message": "投屏连接中断，请检查电视后重试。"}
    try:
        send(dst, **reply)
    except (OSError, HostError):
        pass  # Chrome 可能已经关闭扩展端口。


def timed_out(*_):
    raise HostError("投屏连接超时，请重新投屏。")


def terminate(*_):
    raise SystemExit()


if __name__ == "__main__":
    signal.signal(signal.SIGALRM, timed_out)
    signal.signal(signal.SIGTERM, terminate)
    run(sys.argv[1] if len(sys.argv) > 1 else "", sys.stdin.buffer, sys.stdout.buffer)
