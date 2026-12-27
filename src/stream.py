import collections
import contextlib
import http.client
import http.server
import os
import re
import secrets
import socket
import subprocess
import threading
import time
import xml.etree.ElementTree as ET

from encoder_params import encoder
from renderer import TVServer, local_ip

now = time.monotonic


def spawn(fn):
    threading.Thread(target=fn, daemon=True).start()


class StreamHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.serve(False)

    def do_GET(self):
        self.serve(True)

    def serve(self, body):
        s = self.server.stream
        if self.path != s.path or s.closed:
            return self.send_error(404)
        self.connection.settimeout(10)
        self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.send_response(200)
        for k, v in [
            ("Content-Type", "video/MP2T"),
            ("Content-Disposition", 'inline; filename="screen.ts"'),
            ("Connection", "close"),
            ("Cache-Control", "no-store"),
            ("Accept-Ranges", "none"),
            ("transferMode.dlna.org", "Streaming"),
            (
                "contentFeatures.dlna.org",
                "DLNA.ORG_OP=00;DLNA.ORG_CI=0;DLNA.ORG_FLAGS=01700000000000000000000000000000",
            ),
        ]:
            self.send_header(k, v)
        self.end_headers()
        if not body:
            return
        try:
            with s.sending:
                # 已发送内容在成功写入后才出队。慢读可反压，不能跳过编码后的字节。
                target = now()
                last = 0
                s.delivered = 0
                while not s.closed:
                    with s.ready:
                        if not s.buf:
                            s.starved += 1
                        s.ready.wait_for(lambda: s.closed or s.buf, 3)
                        if s.closed:
                            return
                        if not s.buf:
                            continue
                        data = s.buf[0]
                    delay = target - now()
                    if delay > 0:
                        time.sleep(delay)
                    if s.closed:
                        return
                    self.wfile.write(data)
                    t = now()
                    if last:
                        s.gap = max(s.gap, t - last)
                    # 恒定码率的 TS。只累计写成功的包，重连不把已发送的时长清零。
                    # 以当前包的起点反推发送起点，持续背压会让这个值后移。
                    s.transfer_origin = t - s.transferred / s.rate
                    s.transferred += len(data)
                    last = s.last_read = t
                    s.delivered += len(data)
                    # 极短的调度误差可追回。长时间阻塞后不把积压的数据一次性灌给电视。
                    target = max(target + len(data) / s.rate, t - 0.025)
                    with s.ready:
                        if s.closed:
                            return
                        s.buf.popleft()
                        s.bytes -= len(data)
                        s.ready.notify_all()
        except OSError:
            pass


class Cast:
    def __init__(self, tv, small=False):
        self.tv = tv
        self.rate, args = encoder(small)
        self.packet = 188 * round(self.rate / (188 * 60))
        self.id = secrets.token_hex(16)
        self.path = "/" + secrets.token_hex(20) + "/screen.ts"
        self.mac = local_ip(tv.ip)
        self.server = TVServer((self.mac, 0), StreamHandler)
        self.server.allowed = tv.ip
        self.server.stream = self
        self.url = "http://" + self.mac + ":" + str(self.server.server_port) + self.path
        self.ready = threading.Condition()
        self.handle = threading.Lock()
        self.sending = threading.Lock()
        self.last_input = self.started = now()
        self.last_read = self.first_data = self.cursor = self.bytes = self.fps = 0
        self.delivered = 0
        self.transferred = 0
        self.transfer_origin = None
        self.gap = self.ingap = self.starved = 0
        self.closed = self.sent = False
        self.stats = {}
        self.source = ""
        self.prev_pts = None
        self.worst_frame = self.missed = self.fcount = 0
        self.error = ""
        self.phase = "buffering"
        self.buf = collections.deque()
        try:
            self.proc = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=65536,
            )
        except Exception:
            self.server.server_close()
            raise
        spawn(self.server.serve_forever)
        spawn(self.pipe)
        spawn(self.progress)
        spawn(self.monitor)

    def push(self, b):
        if self.closed:
            raise OSError()
        t = now()
        if self.first_data:
            self.ingap = max(self.ingap, t - self.last_input)
        self.last_input = t
        with self.handle:
            self.proc.stdin.write(b)
            self.proc.stdin.flush()

    def pipe(self):
        try:
            while not self.closed:
                data = self.proc.stdout.read(self.packet)
                if not data:
                    break
                with self.ready:
                    self.ready.wait_for(
                        lambda: self.closed or self.bytes < self.rate * 12
                    )
                    if self.closed:
                        return
                    self.buf.append(data)
                    self.bytes += len(data)
                    self.cursor += 1
                    if not self.first_data:
                        self.first_data = now()
                    self.ready.notify_all()
        except (OSError, ValueError):
            pass
        if not self.closed:
            self.close("编码中断，请重新选择电影标签页。")

    def progress(self):
        try:
            for line in self.proc.stderr:
                if b"Video: " in line and not self.source:
                    self.source = (
                        line.split(b"Video: ")[-1]
                        .split(b" ")[0]
                        .decode(errors="replace")[:12]
                    )
                if b"pts_time:" in line and b"showinfo" in line:
                    result = re.search(rb"pts_time:\s*([0-9.]+)", line)
                    if result:
                        stamp = float(result.group(1))
                        self.fcount += 1
                        if self.prev_pts is not None:
                            gap = stamp - self.prev_pts
                            if gap > 0.090:
                                self.missed += 1
                            self.worst_frame = max(gap, self.worst_frame)
                        self.prev_pts = stamp
                    continue
                key, _, v = line.strip().partition(b"=")
                if (
                    key in (b"frame", b"dup_frames", b"drop_frames", b"out_time_us")
                    and v.isdigit()
                ):
                    self.stats[key.decode()] = int(v)
        except (OSError, ValueError):
            pass

    def check_playback(self):
        # 小米 hyperDLNA 在直播 TS 时会一直返回 00:00:00。进度只用于
        # 校准声音。确认开播需要播放器报告 PLAYING 且该连接已接收至少
        # 一秒的恒定码率数据，避免将 HEAD 或短暂探测当作播放。
        def receiving():
            return (
                self.sent
                and not self.closed
                and self.delivered >= self.rate
                and now() - self.last_read < 1.5
            )

        if self.phase != "buffering" or not receiving():
            return
        with contextlib.suppress(OSError, RuntimeError, ValueError, ET.ParseError):
            state = (self.tv.state() or "").strip().upper()
            if state == "PLAYING" and receiving():
                self.phase = "playing"

    def monitor(self):
        try:
            nextlog = now() + 4
            while not self.closed:
                if now() - self.last_input > 15:
                    return self.close("已停止接收画面，请重新投屏。")
                if not self.sent:
                    if self.bytes >= self.rate * 1.65:
                        self.tv.play(self.url)
                        self.sent = True
                        if self.closed:
                            self.stop_own()
                            return
                    elif now() - self.started > 20:
                        return self.close("没有收到足够的画面，请先播放视频。")
                if self.sent:
                    if now() - (self.last_read or self.first_data) > 18:
                        return self.close("电视已停止接收，请检查电视是否开机。")
                    self.check_playback()
                if os.environ.get("CAST_METRICS") and now() >= nextlog:
                    print(
                        "buffer_s",
                        round(self.bytes / self.rate, 2),
                        "max_send_gap_ms",
                        round(self.gap * 1000),
                        "max_input_gap_ms",
                        round(self.ingap * 1000),
                        "starved",
                        self.starved,
                        "encoder",
                        self.stats,
                        "input",
                        self.source,
                        "count",
                        self.fcount,
                        "max_frame_gap_ms",
                        round(self.worst_frame * 1000),
                        "over90",
                        self.missed,
                        flush=True,
                    )
                    self.worst_frame = self.missed = self.fcount = 0
                    nextlog = now() + 5
                    self.gap = self.ingap = 0
                time.sleep(0.2 if self.phase != "playing" else 0.8)
        except (
            OSError,
            RuntimeError,
            ValueError,
            ET.ParseError,
            http.client.HTTPException,
        ):
            self.close("暂时连不上电视，请确保电视已开机。")
        except Exception:
            self.close("播放监测异常，已停止本次投屏。")
            raise

    def stop_own(self):
        with contextlib.suppress(Exception):
            self.tv.stop_own(self.url)

    def close(self, error=""):
        with self.ready:
            if self.closed:
                return
            self.closed = True
            self.phase = "error" if error else "idle"
            self.error = error
            self.buf.clear()
            self.ready.notify_all()
        with contextlib.suppress(Exception):
            self.proc.terminate()
            try:
                self.proc.wait(timeout=1.2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=1)
        for f in [self.proc.stdin, self.proc.stdout, self.proc.stderr]:
            with contextlib.suppress(Exception):
                f.close()
        if self.sent:
            self.stop_own()
        self.server.shutdown()
        self.server.server_close()
