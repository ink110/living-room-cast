"""标准流、接收器和编码器均在内存中模拟，不启动浏览器或访问电视。"""

import io
import json
import os
import struct
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import main
import native_host as host

START = {"type": "start"}
CHUNK = {"type": "chunk", "seq": 0, "data": "GkXfow=="}
STOP = {"type": "stop"}


def frame(msg):
    payload = json.dumps(msg).encode()
    return struct.pack("=I", len(payload)) + payload


class SplitPipe(io.BytesIO):
    def read(self, n=-1):
        return super().read(min(3, n))

    def write(self, data):
        return super().write(data[:3])


class NativeHost(unittest.TestCase):
    def replace(self, obj, key, value):
        context = patch.object(obj, key, value)
        self.addCleanup(context.stop)
        return context.start()

    def setUp(self):
        self.tv = SimpleNamespace(
            key="test",
            name="测试电视",
            ip="10.20.30.40",
            is_kodi=False,
            state=Mock(return_value="STOPPED"),
            position=Mock(),
        )
        self.replace(main, "ffmpeg", "mock")
        self.discover = self.replace(main, "discover", Mock(return_value=[self.tv]))
        self.resolve = self.replace(main, "resolve", Mock(return_value=self.tv))
        self.create = self.replace(main, "Cast", Mock())
        self.cast = self.create.return_value
        self.cast.id = "one"
        self.cast.tv = self.tv
        self.cast.transfer_origin = None
        self.cast.phase = "buffering"
        self.cast.error = ""
        self.cast.closed = False
        self.spawn = self.replace(host, "spawn", Mock())
        self.replace(host.signal, "alarm", Mock())

    def exchange(self, *messages, origin=host.ORIGIN, tail=b""):
        src = SplitPipe(b"".join(map(frame, messages)) + tail)
        dst = SplitPipe()
        with patch.dict(os.environ, CAST_METRICS="1"):
            host.run(origin, src, dst)
            self.assertNotIn("CAST_METRICS", os.environ)
        data = dst.getvalue()
        replies = []
        while data:
            size = struct.unpack("=I", data[:4])[0]
            self.assertGreater(size, 0)
            self.assertGreaterEqual(len(data), size + 4)
            replies.append(json.loads(data[4 : 4 + size].decode("utf-8")))
            data = data[4 + size :]
        return replies

    def test_session(self):
        def advance(data):
            if data == b"abc":
                self.cast.phase = "playing"

        self.cast.push.side_effect = advance
        self.assertEqual(
            self.exchange(START, CHUNK, dict(CHUNK, seq=1, data="YWJj"), STOP),
            [
                {"type": "ready", "name": self.tv.name},
                {"type": "ack", "seq": 0, "phase": "buffering"},
                {"type": "ack", "seq": 1, "phase": "playing"},
                {"type": "stopped"},
            ],
        )
        self.resolve.assert_called_once_with(self.tv, kodi=False)
        self.create.assert_called_once_with(self.tv, small=True)
        self.assertEqual(
            self.cast.push.call_args_list, [call(b"\x1aE\xdf\xa3"), call(b"abc")]
        )
        self.cast.close.assert_called_once_with()
        self.spawn.assert_not_called()

    def test_exact_origin_before_discovery(self):
        for origin in ("", host.ORIGIN[:-1], host.ORIGIN + "x", "https://example.org/"):
            self.assertEqual(self.exchange(START, origin=origin)[0]["type"], "error")
        self.discover.assert_not_called()

    def test_device_count(self):
        self.discover.return_value = []
        self.assertIn("未找到", self.exchange(START)[0]["message"])
        other = SimpleNamespace(key="other", name="另一台", ip="10.20.30.41")
        self.discover.return_value = [self.tv, other]
        self.assertIn("多台", self.exchange(START)[0]["message"])
        self.resolve.assert_not_called()

    def test_existing_transport(self):
        for state in ("PLAYING", " PAUSED_PLAYBACK ", "TRANSITIONING"):
            self.tv.state.return_value = state
            self.assertIn("已有投屏", self.exchange(START)[0]["message"])
        self.create.assert_not_called()
        self.cast.close.assert_not_called()

    def test_unsupported_transport_query_and_eof(self):
        self.tv.state.side_effect = RuntimeError()
        self.assertEqual(self.exchange(START)[-1], {"type": "stopped"})
        self.cast.close.assert_called_once_with()

    def test_invalid_frame_closes(self):
        for tail in (
            b"\0",
            struct.pack("=I", 0),
            struct.pack("=I", host.MAX_MESSAGE + 1),
            struct.pack("=I", 1),
            struct.pack("=I", 1) + b"\xff",
            frame(CHUNK)[:-1],
            frame(None),
            frame([]),
            frame({"type": "unknown"}),
        ):
            with self.subTest(tail=tail):
                self.assertEqual(self.exchange(START, tail=tail)[-1]["type"], "error")
                self.cast.close.assert_called_once_with()
                self.cast.reset_mock()

    def test_protocol_and_chunk_validation(self):
        self.assertEqual(self.exchange(CHUNK)[0]["type"], "error")
        for msg in (
            START,
            dict(CHUNK, seq=1),
            dict(CHUNK, seq=False),
            dict(CHUNK, data="!"),
            dict(CHUNK, data=""),
        ):
            self.assertEqual(self.exchange(START, msg)[-1]["type"], "error")
        self.cast.push.assert_not_called()
        self.assertEqual(self.exchange(START, CHUNK, CHUNK)[-1]["type"], "error")
        self.cast.push.assert_called_once()

    def test_encoder_error_never_acks(self):
        self.cast.push.side_effect = BrokenPipeError()
        self.assertEqual(self.exchange(START, CHUNK)[1]["type"], "error")
        self.cast.close.assert_called_once_with()

    def test_broken_output_and_timeout(self):
        dst = Mock()
        dst.write.side_effect = BrokenPipeError()
        host.run(host.ORIGIN, io.BytesIO(frame(START)), dst)
        self.cast.close.assert_called_once_with()
        self.cast.push.side_effect = host.timed_out
        self.assertIn("超时", self.exchange(START, CHUNK)[-1]["message"])
        self.assertEqual(self.cast.close.call_count, 2)

    def test_only_explicit_local_audio_enables_clock(self):
        self.exchange(dict(START, localAudio=1), CHUNK)
        self.spawn.assert_not_called()

        def sync(clock, cast):
            self.assertIs(cast, self.cast)
            clock.anchor = (1700000000.04, None)

        self.spawn.side_effect = lambda fn: fn()
        with patch.object(host.PlaybackClock, "watch", sync):
            reply = self.exchange(dict(START, localAudio=True), CHUNK)
        self.assertEqual(reply[1]["startEpochMs"], 1700000000040)
        self.spawn.assert_called_once()


class PlaybackClock(unittest.TestCase):
    def test_boundaries_and_periodic_refresh(self):
        clock = host.PlaybackClock()
        cast = SimpleNamespace(
            closed=False,
            sent=False,
            last_read=0,
            tv=Mock(),
            phase="playing",
            transfer_origin=0.0,
        )
        cast.tv.state.return_value = "PLAYING"
        cast.tv.model = "Xiaomi MediaRenderer"
        epoch = 1700000000
        clock.wall_offset = epoch
        t = 0.1
        refreshes = []

        def wait(delay):
            nonlocal t
            if delay == 0.1:
                if cast.sent:
                    cast.last_read = 1
                cast.sent = True
            elif delay == 12:
                refreshes.append(len(clock.samples))
                if len(refreshes) == 2:
                    return True
            else:
                self.assertEqual(delay, 0.09)
            t += delay
            return False

        def position():
            self.assertTrue(cast.sent and cast.last_read)
            return f"00:00:{int(t):02d}", None

        cast.tv.position.side_effect = position
        clock.done.wait = wait
        with patch.object(host.time, "monotonic", lambda: t):
            clock.watch(cast)
        self.assertEqual(refreshes, [2, 2])
        self.assertLessEqual(abs(clock.estimate(cast) - epoch * 1000), 45)

    def test_zero_live_clock_follows_two_different_start_times(self):
        for origin in (1.8, 3.25):
            with self.subTest(origin=origin):
                self.check_zero_clock(origin)

    def check_zero_clock(self, origin):
        clock = host.PlaybackClock()
        clock.wall_offset = 1700000000
        cast = SimpleNamespace(
            closed=False,
            phase="buffering",
            tv=Mock(),
            transfer_origin=origin,
            sent=True,
            last_read=origin,
        )
        cast.tv.model = "hyperDLNA"
        cast.tv.position.return_value = ("00:00:00", "00:00:00")
        t = origin

        def wait(delay):
            nonlocal t
            t += delay
            return delay == 30

        cast.tv.state.side_effect = lambda: (
            "TRANSITIONING" if t < origin + 0.72 else "PLAYING"
        )
        clock.done.wait = wait
        with patch.object(host.time, "monotonic", lambda: t):
            clock.watch(cast)
        expected = round((clock.wall_offset + origin + 0.72) * 1000)
        self.assertLess(abs(clock.estimate(cast) - expected), 40)
        self.assertLess(cast.tv.position.call_count, 30)

    def test_unconfirmed_playback_does_not_start_sound(self):
        cast = SimpleNamespace(
            closed=False, phase="buffering", tv=Mock(), transfer_origin=1.8
        )
        cast.tv.state.side_effect = [OSError(), "STOPPED", "TRANSITIONING"]
        clock = host.PlaybackClock()
        clock.done.wait = Mock(side_effect=[False, False, True])
        clock.observe_start(cast)
        self.assertIsNone(clock.estimate(cast))

    def test_transfer_spikes_and_persistent_backpressure(self):
        cast = SimpleNamespace(transfer_origin=100)
        clock = host.PlaybackClock()
        clock.anchor = (100.72, 100)
        for shift in [0, 0, 0, 0, 0.65, 0, 0, 0, 0, 0, 0.4, 0.4]:
            cast.transfer_origin = 100 + shift
            self.assertEqual(clock.estimate(cast), 100720)
        self.assertEqual(clock.estimate(cast), 101120)
        # 新的有效进度已包含上一次排队延迟，不能重复补偿。
        clock.boundary(cast, 101.22)
        clock.boundary(cast, 101.24)
        self.assertEqual(clock.estimate(cast), 101230)
        clock.samples.clear()
        clock.boundary(cast, 105.01)
        clock.boundary(cast, 101.26)
        self.assertEqual(clock.estimate(cast), 101230)

    def test_disconnect_invalid_or_skipped_reading(self):
        clock = host.PlaybackClock()
        cast = SimpleNamespace(closed=False, tv=Mock())
        cast.tv.position.side_effect = [
            ("00:00:01", None),
            ("00:00:03", None),
            ("NOT_IMPLEMENTED", None),
            OSError(),
        ]
        clock.done.wait = Mock(return_value=False)
        clock.sample(cast, 3)
        self.assertIsNone(clock.estimate(cast))


if __name__ == "__main__":
    unittest.main()
