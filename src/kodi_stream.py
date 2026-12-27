"""给已验证的 Kodi 接收器提供内存中的 HLS 滑动窗口。"""

import collections
import http.server
import re

from stream import Cast as BaseCast
from stream import now


class Segmenter:
    """FFmpeg 的单节目 TS，视频 PID 0x100，按含有随机访问标识的 PES 起点分段。"""

    def __init__(self, emit):
        self.emit = emit
        self.offset = 0
        self.buf = bytearray()
        self.pat = None
        self.start = None

    def push(self, block):
        self.buf.extend(block)
        n = len(self.buf) // 188 * 188
        block = self.buf
        i = self.offset
        trim = 0
        while i < n:
            k = i
            i += 188
            if block[k] != 0x47:
                raise ValueError("TS 未对齐")
            if not block[k + 1] & 0x40:
                continue
            pid = ((block[k + 1] & 31) << 8) + block[k + 2]
            if pid == 0:
                self.pat = k
            elif (
                pid == 256
                and self.pat is not None
                and (block[k + 3] & 0x30) == 0x30
                and block[k + 4]
                and block[k + 5] & 0x40
            ):
                j = k + 5 + block[k + 4]
                if (
                    j + 14 > k + 188
                    or block[j : j + 3] != b"\0\0\1"
                    or not block[j + 7] & 128
                ):
                    continue
                a, b, c, d, e = block[j + 9 : j + 14]
                pts = (
                    ((a & 14) << 29)
                    | (b << 22)
                    | ((c & 254) << 14)
                    | (d << 7)
                    | (e >> 1)
                )
                if self.start is not None:
                    duration = ((pts - self.start) % (1 << 33)) / 90000
                    self.emit(bytes(block[trim : self.pat]), duration)
                trim = self.pat
                self.pat = None
                self.start = pts
        if trim:
            del block[:trim]
            if self.pat is not None:
                self.pat -= trim
        self.offset = n - trim
        if len(block) > 8 * 1024 * 1024:
            raise ValueError("TS 无关键帧")


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.serve(False)

    def do_GET(self):
        self.serve(True)

    def serve(self, body):
        s = self.server.stream
        self.connection.settimeout(8)
        if s.closed or not self.path.startswith(s.prefix):
            return self.send_error(404)
        leaf = self.path[len(s.prefix) :]
        with s.ready:
            segments = tuple(s.window)
        if not segments:
            return self.send_error(503)
        if leaf == "live.m3u8":
            lines = [
                "#EXTM3U",
                "#EXT-X-VERSION:3",
                "#EXT-X-TARGETDURATION:1",
                "#EXT-X-MEDIA-SEQUENCE:" + str(segments[0][0]),
                "#EXT-X-INDEPENDENT-SEGMENTS",
            ]
            for idx, duration, _ in segments:
                lines.extend([f"#EXTINF:{duration:.6f},", f"{idx}.ts"])
            data = ("\n".join(lines) + "\n").encode()
            mime = "application/vnd.apple.mpegurl"
        else:
            data = next(
                (part for i, _, part in segments if leaf == str(i) + ".ts"), None
            )
            if data is None:
                return self.send_error(404)
            mime = "video/mp2t"
        a, b = 0, len(data) - 1
        rg = self.headers.get("Range", "")
        if rg:
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", rg)
            if not m or not any(m.groups()):
                return self.send_error(416)
            if m[1]:
                a = int(m[1])
                if m[2]:
                    b = min(b, int(m[2]))
            else:
                a = max(0, len(data) - int(m[2]))
            if a > b:
                return self.send_error(416)
        try:
            self.send_response(206 if rg else 200)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(b - a + 1))
            if rg:
                self.send_header("Content-Range", f"bytes {a}-{b}/{len(data)}")
            self.end_headers()
            if body:
                self.wfile.write(data[a : b + 1])
                if leaf.endswith(".ts"):
                    with s.ready:
                        t = now()
                        if s.last_read:
                            s.gap = max(s.gap, t - s.last_read)
                        s.last_read = t
                        s.delivered += b - a + 1
        except OSError:
            pass


class _HLS:
    def __init__(self, tv):
        self.inner = tv

    def __getattr__(self, attr):
        return getattr(self.inner, attr)

    def play(self, url):
        self.inner.play(url, mime="application/vnd.apple.mpegurl")


class Cast(BaseCast):
    def __init__(self, tv, small=False):
        if not tv.is_kodi:
            raise ValueError("仅支持已验证的 Kodi 设备")
        self.window = collections.deque(maxlen=12)
        super().__init__(_HLS(tv), small)

    def emit(self, data, duration):
        if not 0.5 <= duration < 1.5:
            raise ValueError("分片时长异常")
        with self.ready:
            if self.closed:
                return
            self.window.append((self.cursor, duration, data))
            self.cursor += 1
            if not self.first_data:
                self.first_data = now()
            self.bytes = sum(len(x[2]) for x in self.window) if self.cursor >= 4 else 0

    def pipe(self):
        self.prefix = self.path.rsplit("/", 1)[0] + "/"
        self.path = self.prefix + "live.m3u8"
        self.url = self.url.rsplit("/", 1)[0] + "/live.m3u8"
        self.server.RequestHandlerClass = Handler
        segmenter = Segmenter(self.emit)
        try:
            while not self.closed:
                data = self.proc.stdout.read(self.packet)
                if not data:
                    break
                segmenter.push(data)
        except (ValueError, OSError):
            pass
        if not self.closed:
            self.close("视频分片中断，请重新投屏。")

    def close(self, error=""):
        super().close(error)
        with self.ready:
            self.window.clear()
