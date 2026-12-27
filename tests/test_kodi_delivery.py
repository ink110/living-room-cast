"""用内存 HTTP 请求测试 Kodi 的分片交付量和开播判断，不连接电视。"""

import io
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from kodi_stream import Cast, Handler


class KodiDelivery(unittest.TestCase):
    def setUp(self):
        s = self.cast = Cast.__new__(Cast)  # 避开 FFmpeg、网络和后台线程。
        s.prefix = "/test/"
        s.ready = threading.Condition()
        s.window = [(3, 1.0, b"abcdefgh"), (4, 1.0, b"ijklmnop")]
        s.closed, s.sent, s.phase = False, True, "buffering"
        s.delivered = s.last_read = s.gap = 0
        s.rate = 10
        s.tv = Mock()
        s.tv.state.return_value = "PLAYING"

    def request(self, method, leaf, status=200, byte_range=None):
        header = f"Range: bytes={byte_range}\r\n" if byte_range else ""
        raw = f"{method} /test/{leaf} HTTP/1.0\r\n{header}\r\n"
        reply = io.BytesIO()
        sock = Mock()
        sock.makefile.return_value = io.BytesIO(raw.encode())
        sock.sendall.side_effect = reply.write
        Handler(sock, ("127.0.0.1", 0), SimpleNamespace(stream=self.cast))
        headers, body = reply.getvalue().split(b"\r\n\r\n", 1)
        self.assertEqual(int(headers.split()[1]), status)
        return body

    def test_probes_and_playlist_do_not_count(self):
        self.assertEqual(self.request("HEAD", "3.ts"), b"")
        self.assertIn(b"3.ts", self.request("GET", "live.m3u8"))
        self.request("GET", "3.ts", 416, "90-")
        self.request("GET", "2.ts", 404)
        s = self.cast
        self.assertEqual((s.delivered, s.last_read, s.gap), (0, 0, 0))
        s.check_playback()
        self.assertEqual(s.phase, "buffering")
        s.tv.state.assert_not_called()

    def test_range_and_full_segment_confirm_playback(self):
        s = self.cast
        with patch("kodi_stream.now", return_value=100):
            self.assertEqual(self.request("GET", "3.ts", 206, "2-3"), b"cd")
        self.assertEqual((s.delivered, s.last_read), (2, 100))
        with patch("stream.now", return_value=100.5):
            s.check_playback()
            self.assertEqual(s.phase, "buffering")
            with patch("kodi_stream.now", return_value=100.5):
                self.assertEqual(self.request("GET", "4.ts"), b"ijklmnop")
            self.assertEqual((s.delivered, s.last_read, s.gap), (10, 100.5, 0.5))
            s.tv.state.return_value = "TRANSITIONING"
            s.check_playback()
            self.assertEqual(s.phase, "buffering")
            s.tv.state.return_value = "PLAYING"
            s.check_playback()
            self.assertEqual(s.phase, "playing")


if __name__ == "__main__":
    unittest.main()
