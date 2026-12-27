import http.server
import json
import os
import pathlib
import secrets
import select
import signal
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

from encoder_params import ffmpeg
from kodi_stream import Cast as KodiCast
from smartshare import PairedTV, discover, resolve
from stream import Cast, now, spawn

ROOT = pathlib.Path(__file__).resolve().parent


class Hub:
    def __init__(self):
        self.current = None
        self.devices = {}
        self.lock = threading.RLock()
        self.epoch = self.last = now()
        self.last_find = -100
        self.error = ""
        self.pickers = {}

    def picking(self, key, active):
        # 选择标签页和窗口时尚未创建投屏会话。页面意外关闭时自动过期。
        with self.lock:
            if active:
                self.pickers[key] = now() + 150
            else:
                self.pickers.pop(key, None)

    def can_reopen(self):
        with self.lock:
            self.pickers = {k: t for k, t in self.pickers.items() if t > now()}
            if self.pickers or (self.current and not self.current.closed):
                return False
            self.last = now()
            return True

    def status(self):
        with self.lock:
            c = self.current
            if c and c.closed:
                self.current = None
                self.error = c.error
                c = None
            if not c and now() - self.last_find >= 14:
                try:
                    self.devices = {tv.key: tv for tv in discover()}
                except ValueError as e:
                    self.error = str(e)
                    self.devices = {}
                self.last_find = now()
            devices = [
                dict(key=k, name=tv.name, ip=tv.ip, standby=isinstance(tv, PairedTV))
                for k, tv in self.devices.items()
            ]
            tv = c.tv if c else None
            if tv and tv.is_kodi:
                tv = tv.original
            error = self.error
            if not ffmpeg:
                error = "请在 Mac 上安装支持 libx264 的 FFmpeg，再重新打开客厅投屏。"
            elif not devices and not error:
                error = "未找到小米电视。请开机，确认 Mac 与电视连接同一路由器。"
            return dict(
                session=c.id if c else "",
                ready=bool((devices or c) and ffmpeg),
                devices=devices,
                name=tv.name if tv else "",
                kodi=bool(c and c.tv.is_kodi),
                error=error,
                phase=c.phase if c else "error" if self.error else "idle",
                diagnostics=bool(os.environ.get("CAST_METRICS")),
            )

    def start(self, small=False, kodi=False, target="", *, require_idle=False):
        with self.lock:
            if self.current and not self.current.closed:
                raise ValueError("已有标签页在投屏。")
            if not ffmpeg:
                raise ValueError("未找到 FFmpeg。")
            self.last_find = -100
            if target not in self.devices:
                raise ValueError("未找到选中的小米电视，请重新选择。")
            selected = self.devices[target]
            tv = resolve(selected, kodi=kodi)
            if require_idle or isinstance(selected, PairedTV):
                # 唤起后再核对状态，避免抢占别人刚开始的投屏。
                try:
                    state = (tv.state() or "").strip().upper()
                except (OSError, RuntimeError, ValueError, ET.ParseError):
                    if isinstance(selected, PairedTV):
                        raise ValueError("电视接收器暂时没有响应，请稍后重试。") from None
                    state = ""
                if state in ("PLAYING", "PAUSED_PLAYBACK", "TRANSITIONING"):
                    raise ValueError("电视已有投屏，请先结束原来的投屏。")
            self.error = ""
            self.current = (KodiCast if tv.is_kodi else Cast)(tv, small=small)
            return self.current.id

    def end(self, session=None):
        with self.lock:
            c = self.current
            if c and (not session or session == c.id):
                self.current = None
                c.close()
                self.error = ""


class Control(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, payload=None, code=200, mime="application/json; charset=utf-8"):
        if code == 204:
            data = b""
        elif isinstance(payload, bytes):
            data = payload
        else:
            data = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self' data:; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        if data:
            self.wfile.write(data)

    def route(self, post=False):
        if self.headers.get("Host") != self.server.host or not self.path.startswith(
            self.server.prefix
        ):
            return None
        if post and self.headers.get("Origin") != "http://" + self.server.host:
            return None
        self.server.hub.last = now()
        return self.path[len(self.server.prefix) :]

    def do_GET(self):
        path = self.route()
        if path == "status":
            return self.out(self.server.hub.status())
        files = {
            "": "text/html",
            "logo.svg": "image/svg+xml",
            "cast.css": "text/css",
            "font.css": "text/css",
            "video-diag.js": "application/javascript",
            "guard.js": "application/javascript",
            "capture.js": "application/javascript",
        }
        if path not in files:
            return self.out({}, 404)
        self.out(
            (ROOT / (path or "index.html")).read_bytes(),
            mime=files[path] + "; charset=utf-8",
        )

    def do_POST(self):
        path = self.route(True)
        if path is None:
            return self.out({}, 403)
        hub = self.server.hub
        try:
            if path == "refresh":
                with hub.lock:
                    hub.last_find = -100
                return self.out(hub.status())
            if path in ("start", "small"):
                return self.out(
                    dict(
                        session=hub.start(
                            path == "small",
                            self.headers.get("X-Receiver") == "kodi",
                            self.headers.get("X-Target", ""),
                        )
                    )
                )
            method, _, session = path.partition("/")
            if method in ("picking", "picked") and 0 < len(session) <= 64:
                hub.picking(session, method == "picking")
                return self.out(code=204)
            if method == "stop" and session:
                hub.end(session)
                return self.out(code=204)
            c = hub.current
            if method != "push" or c is None or session != c.id or c.closed:
                return self.out(dict(error=hub.error or "投屏已结束。"), 409)
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 16 * 1024 * 1024:
                return self.out(dict(error="音视频片段过大。"), 413)
            self.connection.settimeout(9)
            b = self.rfile.read(n)
            if len(b) != n:
                return self.out({}, 400)
            if os.environ.get("CAST_METRICS"):
                for field in ("Video", "Tab"):
                    raw = self.headers.get("X-" + field + "-Timing", "")
                    fields = raw.split(",")
                    if len(fields) == 8 and all(
                        1 <= len(x) <= 12 and x.isascii() and x.isdigit()
                        for x in fields
                    ):
                        print("capture", field, raw, time.strftime("%T"), flush=True)
            c.push(b)
            self.out(code=204)
        except ValueError as e:
            self.out(dict(error=str(e)), 409)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            self.out(dict(error="连接中断，请在电视首页重试。"), 503)


def launch(hub):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Control)
    server.hub = hub
    server.host = "127.0.0.1:" + str(server.server_port)
    server.prefix = "/" + secrets.token_urlsafe(24) + "/"
    server.url = "http://" + server.host + server.prefix
    spawn(server.serve_forever)
    return server


def open_control(server, link_only):
    if link_only:
        print(server.url, flush=True)
        return
    try:
        subprocess.run(
            ["/usr/bin/open", "-a", "Google Chrome", server.url], check=True, timeout=12
        )
    except (OSError, subprocess.SubprocessError):
        raise SystemExit(2)


def serve(server, launcher_fd=None, link_only=False):
    h = server.hub
    open_control(server, link_only)
    while True:
        if launcher_fd is None:
            time.sleep(4)
        elif select.select([launcher_fd], [], [], 4)[0]:
            # 唯一消息为 REOPEN。合并连续点击，管道关闭表示启动器已退出。
            commands = os.read(launcher_fd, 4096)
            if not commands:
                return
            if b"REOPEN\n" in commands and h.can_reopen():
                open_control(server, link_only)
        if now() - h.last > (900 if h.last == h.epoch else 180) and (
            not h.current or h.current.closed
        ):
            return


if __name__ == "__main__":
    h = Hub()
    server = launch(h)

    def quitnow(*a):
        raise SystemExit()

    signal.signal(signal.SIGTERM, quitnow)
    try:
        serve(
            server,
            sys.stdin.fileno() if "--launcher" in sys.argv else None,
            "--link" in sys.argv,
        )
    finally:
        server.shutdown()
        server.server_close()
        h.end()
