"""只访问本机模拟控制器，不唤醒或操作真实电视。"""

import http.client
import io
import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import main
import renderer
import stream
from encoder_params import encoder


def device(
    name="电影室",
    maker="Xiaomi",
    model="Xiaomi MediaRenderer",
    uid="one",
    path="/control",
):
    return io.BytesIO(
        f"""
        <root xmlns="urn:schemas-upnp-org:device-1-0"><device>
        <deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType>
        <friendlyName>{name}</friendlyName><manufacturer>{maker}</manufacturer>
        <modelName>{model}</modelName><UDN>{uid}</UDN>
        <serviceList><service>
        <serviceType>urn:schemas-upnp-org:service:AVTransport:1</serviceType>
        <controlURL>{path}</controlURL>
        </service></serviceList></device></root>""".encode()
    )


class Discovery(unittest.TestCase):
    ip = "10.20.30.40"

    @patch.object(renderer.P, "open")
    def test_model_not_room_name(self, get):
        get.return_value = device()
        tv = renderer.Renderer(self.ip)
        self.assertEqual(tv.name, "电影室")
        get.return_value = device(uid="replacement")
        with self.assertRaises(ValueError):
            renderer.resolve(tv)

    @patch.object(renderer.P, "open")
    def test_hyperdlna_receiver(self, get):
        path = "/smartshare/render/avt_control"
        get.side_effect = [
            device(model="hyperDLNA", path=path),
            device(model="hyperDLNA", path=path),
        ]
        tv = renderer.Renderer(self.ip)
        self.assertFalse(tv.is_kodi)
        self.assertEqual(tv.url, f"http://{self.ip}:49152{path}")
        self.assertEqual(renderer.resolve(tv).key, tv.key)

    @patch.object(renderer.P, "open")
    def test_wrong_brand_or_control_address(self, get):
        for reply in (
            device(maker="Other"),
            device(model="hyperDLNA", maker="Other"),
            device(model="hyperDLNA", path="http://10.20.30.99/other"),
            device(model="Speaker"),
            device(path="http://example.com/control"),
        ):
            get.return_value = reply
            with self.assertRaises(ValueError):
                renderer.Renderer(self.ip)

    @patch.object(renderer.P, "open")
    def test_only_kodi_on_same_device(self, get):
        get.side_effect = [
            device(),
            device(),
            device(name="Kodi", maker="XBMC", model="Kodi"),
        ]
        original = renderer.Renderer(self.ip)
        with patch.object(
            renderer,
            "_locations",
            return_value=[
                ("10.20.30.41", "http://10.20.30.41/other.xml"),
                (self.ip, "http://10.20.30.40/kodi.xml"),
            ],
        ):
            kodi = renderer.resolve(original, kodi=True)
        self.assertTrue(kodi.is_kodi)
        self.assertEqual(kodi.ip, self.ip)
        self.assertEqual(get.call_count, 3)

    def test_private_override_only(self):
        for invalid in ("127.0.0.1", "example.org", "8.8.8.8", "169.254.1.1"):
            with (
                patch.dict(os.environ, CAST_TV_IP=invalid),
                self.assertRaises(ValueError),
            ):
                renderer.discover()

    @patch.object(renderer.P, "open")
    def test_stop_only_own_movie(self, get):
        get.return_value = device()
        tv = renderer.Renderer(self.ip)
        tv._owned = "my-session"
        self.assertFalse(tv.stop_own("other-session"))
        self.assertEqual(get.call_count, 1)

    def test_cfr_profiles(self):
        for small, w, rate in [(True, 1280, 4800), (False, 1920, 7800)]:
            speed, args = encoder(small)
            self.assertEqual(rate * 125, speed)
            self.assertIn(f"scale={w}:", args[args.index("-vf") + 1])
            self.assertEqual(args[args.index("-r:v") + 1], "60")
            self.assertIn("libx264", args)
            self.assertIn("aac", args)


class LivePlayback(unittest.TestCase):
    def setUp(self):
        c = self.cast = stream.Cast.__new__(stream.Cast)
        c.phase = "buffering"
        c.sent, c.closed = True, False
        c.rate = c.delivered = 600000
        c.last_read = stream.now()
        c.tv = Mock()
        c.tv.state.return_value = "PLAYING"
        c.tv.position.return_value = ("00:00:00", "00:00:00")

    def test_live_stream_does_not_require_a_clock(self):
        c = self.cast
        c.check_playback()
        self.assertEqual(c.phase, "playing")
        c.tv.position.assert_not_called()
        c.check_playback()
        c.tv.state.assert_called_once()

    def test_no_playing_on_probe_or_stale_connection(self):
        c = self.cast
        for field, value in [
            ("sent", False),
            ("closed", True),
            ("delivered", 0),
            ("delivered", c.rate - 1),
            ("last_read", stream.now() - 2),
        ]:
            with self.subTest(field=field), patch.object(c, field, value):
                c.check_playback()
                self.assertEqual(c.phase, "buffering")
        c.tv.state.assert_not_called()

    def test_wait_for_transport_and_retry_on_temporary_error(self):
        c = self.cast
        c.tv.state.side_effect = [
            OSError(),
            "STOPPED",
            "TRANSITIONING",
            "PAUSED_PLAYBACK",
            " PLAYING ",
        ]
        for _ in range(4):
            c.check_playback()
            self.assertEqual(c.phase, "buffering")
        c.check_playback()
        self.assertEqual(c.phase, "playing")


class Controller(unittest.TestCase):
    def setUp(self):
        self.hub = main.Hub()
        self.s = main.launch(self.hub)
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
        self.addCleanup(self.hub.end)

    def call(self, method, path, origin=None, **headers):
        from contextlib import closing

        with closing(
            http.client.HTTPConnection("127.0.0.1", self.s.server_port, timeout=4)
        ) as conn:
            conn.request(
                method,
                self.s.prefix + path,
                headers={"Origin": origin or "http://" + self.s.host, **headers},
            )
            response = conn.getresponse()
            return response.status, response.read()

    def test_brand_and_origin(self):
        self.assertIn(b"logo.svg", self.call("GET", "")[1])
        self.assertIn(b"<svg", self.call("GET", "logo.svg")[1])
        self.assertEqual(403, self.call("POST", "start", "https://example.org")[0])
        self.assertEqual(404, self.call("GET", "../LICENSE")[0])

    @patch.object(main.subprocess, "run")
    def test_reopen_reuses_service_until_launcher_exits(self, run):
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        with os.fdopen(writer, "wb") as pipe:
            pipe.write(b"REOPEN\nREOPEN\n")
        main.serve(self.s, reader)
        self.assertEqual(run.call_count, 2)
        for call in run.call_args_list:
            self.assertEqual(call.args[0][-1], self.s.url)

    def test_picker_blocks_reopen_until_cancel_or_expiry(self):
        self.assertEqual(
            403, self.call("POST", "picking/one", "https://example.org")[0]
        )
        self.assertTrue(self.hub.can_reopen())
        for key in ("one", "two"):
            self.assertEqual(204, self.call("POST", "picking/" + key)[0])
        self.assertFalse(self.hub.can_reopen())
        self.assertEqual(204, self.call("POST", "picked/one")[0])
        self.assertFalse(self.hub.can_reopen())
        self.assertEqual(204, self.call("POST", "picked/two")[0])
        self.assertTrue(self.hub.can_reopen())
        self.hub.picking("lost", True)
        with patch.object(main, "now", return_value=main.now() + 151):
            self.assertTrue(self.hub.can_reopen())

    @patch.object(main.subprocess, "run")
    def test_browser_launch_error_is_reported(self, run):
        run.side_effect = FileNotFoundError()
        with self.assertRaises(SystemExit) as failure:
            main.open_control(self.s, False)
        self.assertEqual(failure.exception.code, 2)

    @patch.object(main, "ffmpeg", "mock-ffmpeg")
    def test_explicit_target_and_stop(self):
        tv = SimpleNamespace(key="A", name="电影室", ip="10.20.30.40", is_kodi=False)
        with (
            patch.object(main, "discover", return_value=[tv]),
            patch.object(main, "resolve", return_value=tv),
            patch.object(main, "Cast") as cast,
        ):
            self.assertTrue(json.loads(self.call("GET", "status")[1])["ready"])
            self.assertEqual(409, self.call("POST", "small", **{"X-Target": "B"})[0])
            cast.assert_not_called()
            cast.return_value.id = "demo"
            cast.return_value.closed = False
            self.assertEqual(200, self.call("POST", "small", **{"X-Target": "A"})[0])
            cast.assert_called_once_with(tv, small=True)
            self.assertFalse(self.hub.can_reopen())
            self.assertEqual(409, self.call("POST", "start", **{"X-Target": "A"})[0])
            self.call("POST", "stop/other")
            cast.return_value.close.assert_not_called()
            self.assertEqual(204, self.call("POST", "stop/demo")[0])
            cast.return_value.close.assert_called_once()
            self.assertTrue(self.hub.can_reopen())


if __name__ == "__main__":
    unittest.main()
