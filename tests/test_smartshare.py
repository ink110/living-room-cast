"""配对、发现、按需唤醒全程离线。电视、SSDP、ARP 与时间均为模拟。"""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import renderer
import smartshare as ss

IP = "10.20.30.40"
NAME = "测试电视"
HOST = f"http://{IP}:49152/description.xml"
OTHER = f"http://{IP}:49156/description.xml"
MAC = "02:0d:23:04:05:ab"


class SmartShare(unittest.TestCase):
    def patched(self, context):
        self.addCleanup(context.stop)
        return context.start()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.profile = Path(tmp.name) / "配对" / "receiver.json"
        self.patched(patch.object(ss, "PROFILE", self.profile))
        self.patched(patch.dict(os.environ, CAST_TV_IP=""))
        self.patched(
            patch.object(renderer.socket, "socket", side_effect=AssertionError("禁止联网"))
        )
        self.locations = self.patched(
            patch.object(renderer, "_locations", return_value=[])
        )
        self.http = self.patched(patch.object(renderer.P, "open", side_effect=self.respond))
        self.arp = self.patched(patch.object(ss.subprocess, "run"))
        self.arp.return_value.stdout = f"? ({IP}) at 2:D:23:4:5:AB on en0\n"
        self.now = 0
        clock = SimpleNamespace(monotonic=lambda: self.now, sleep=self.advance)
        self.patched(patch.object(ss, "time", clock))
        self.identity = {"ip": f"{IP}:6095", "devicename": NAME}
        self.apps = [{"PackageName": ss.PACKAGE}]
        self.uid = "uuid:mock-device"
        self.port_error = None
        self.ready_at = None
        self.launch_status = 0
        self.starts = 0

    def advance(self, seconds):
        self.now += seconds
        self.assertLess(self.now, 16, "唤醒轮询未按时结束")

    def respond(self, url, timeout):
        self.assertGreater(timeout, 0)
        parsed = urlsplit(url)
        self.assertEqual(parsed.hostname, IP)
        if parsed.path == "/description.xml":
            if url == HOST and self.port_error and (
                self.ready_at is None or self.now < self.ready_at
            ):
                raise self.port_error
            return io.BytesIO(f"""<root><device>
                <deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType>
                <friendlyName>{NAME}</friendlyName><manufacturer>Xiaomi</manufacturer>
                <modelName>hyperDLNA</modelName><UDN>{self.uid}</UDN>
                <serviceList><service>
                <serviceType>urn:schemas-upnp-org:service:AVTransport:1</serviceType>
                <controlURL>/control</controlURL></service></serviceList>
                </device></root>""".encode())
        self.assertEqual(parsed.port, 6095)
        args = parse_qs(parsed.query)
        action = args.get("action", [None])[0]
        status = 0
        if action == "isalive":
            data = self.identity
        elif action == "getinstalledapp":
            data = {"AppInfo": self.apps}
        elif action == "startapp":
            self.starts += 1
            self.assertEqual(parsed.path, "/controller")
            self.assertEqual(args["type"], ["packagename"])
            self.assertEqual(args["packagename"], ["com.xiaomi.mitv.smartshare"])
            status = self.launch_status
            data = {}
        else:
            self.fail("意外请求")
        return io.BytesIO(json.dumps({"status": status, "data": data}).encode())

    def test_pair_only_after_verifying_name_mac_and_package(self):
        paired = ss.pair(IP)
        self.assertEqual(
            (paired.ip, paired.mac, paired.name, paired.host), (IP, MAC, NAME, HOST)
        )
        self.assertEqual(ss._profile(), paired)
        self.assertEqual(self.profile.stat().st_mode & 0o077, 0)
        self.assertEqual(self.arp.call_args.args[0], ["/usr/sbin/arp", "-n", IP])
        previous = self.profile.read_bytes()
        self.apps = [{"PackageName": ss.PACKAGE + ".other"}]
        with self.assertRaises(ValueError):
            ss.pair(IP)
        self.assertEqual(previous, self.profile.read_bytes())
        self.assertEqual(self.starts, 0)

    def test_unpaired_and_invalid_addresses_never_launch(self):
        self.assertEqual(ss.discover(), [])
        for ip in ("127.0.0.1", "8.8.8.8", "example.org", "10.0.0.1:6095"):
            with self.subTest(ip=ip), self.assertRaises(ValueError):
                ss.pair(ip)
        self.assertFalse(self.profile.exists())
        self.http.assert_not_called()
        self.arp.assert_not_called()

    def test_pair_advertised_port_on_requested_address_only(self):
        self.port_error = ConnectionRefusedError()
        self.locations.return_value = [
            ("10.20.30.99", "http://10.20.30.99:49156/description.xml"),
        ]
        with self.assertRaisesRegex(ValueError, "指定地址"):
            ss.pair(IP)
        self.assertFalse(self.profile.exists())
        self.locations.return_value.append((IP, OTHER))
        self.assertEqual(ss.pair(IP).host, OTHER)
        self.assertEqual(ss._profile().host, OTHER)
        self.assertEqual(self.starts, 0)

    def test_corrupt_or_cross_device_profile_fails_before_discovery(self):
        ss.pair(IP)
        data = json.loads(self.profile.read_bytes())
        self.http.reset_mock()
        data["host"] = "http://10.20.30.99/description.xml"
        for value in (b"{", json.dumps(data).encode()):
            self.profile.write_bytes(value)
            with self.assertRaises(ValueError):
                ss.discover()
        self.http.assert_not_called()
        self.locations.assert_not_called()
        self.assertEqual(self.starts, 0)

    def test_status_offline_receiver_is_read_only_and_kodi_never_triggers_wake(self):
        paired = ss.pair(IP)
        self.port_error = ConnectionRefusedError()
        self.http.reset_mock()
        for _ in range(3):
            self.assertEqual(ss.discover(), [paired])
        self.assertTrue(
            all("startapp" not in c.args[0] for c in self.http.call_args_list)
        )
        with self.assertRaises(ValueError):
            ss.resolve(paired, kodi=True)
        self.assertEqual(self.starts, 0)

    def test_fixed_address_bypasses_auto_wake(self):
        ss.pair(IP)
        self.arp.reset_mock()
        with patch.dict(os.environ, CAST_TV_IP=IP):
            self.port_error = ConnectionRefusedError()
            self.assertEqual(ss.discover(), [])
            self.port_error = None
            (online,) = ss.discover()
            self.assertIsInstance(online, renderer.Renderer)
        self.arp.assert_not_called()
        self.assertEqual(self.starts, 0)

    def test_online_or_already_restarted_no_duplicate_launch(self):
        paired = ss.pair(IP)
        self.locations.return_value = [(IP, HOST)]
        (online,) = ss.discover()
        self.assertIsInstance(online, renderer.Renderer)
        for target in (online, paired):
            self.assertEqual(ss.resolve(target).key, paired.key)
        self.assertEqual(self.starts, 0)

    def test_reused_address_or_replaced_receiver(self):
        paired = ss.pair(IP)
        self.uid = "uuid:replacement"
        self.locations.return_value = [(IP, HOST)]
        for operation in (ss.discover, paired.activate):
            with self.assertRaisesRegex(ValueError, "身份"):
                operation()
        self.locations.return_value = []
        self.port_error = ConnectionRefusedError()
        self.arp.return_value.stdout = f"? ({IP}) at 02:d:23:4:5:ac on en0\n"
        for operation in (ss.discover, paired.activate):
            with self.assertRaisesRegex(ValueError, "身份"):
                operation()
        self.assertEqual(self.starts, 0)

    def test_same_name_and_udn_different_online_hardware(self):
        ss.pair(IP)
        self.locations.return_value = [(IP, HOST)]
        self.arp.return_value.stdout = f"? ({IP}) at 02:d:23:4:5:ac on en0\n"
        with self.assertRaisesRegex(ValueError, "身份"):
            ss.discover()
        self.assertEqual(self.starts, 0)

    def test_failed_identity_and_missing_service_do_not_launch(self):
        paired = ss.pair(IP)
        self.port_error = ConnectionRefusedError()
        for changes in ({"devicename": "另一台电视"}, {"ip": "10.20.30.44:6095"}):
            with patch.dict(self.identity, changes), self.assertRaises(ValueError):
                paired.activate()
        self.arp.side_effect = subprocess.TimeoutExpired("mock", 1)
        with self.assertRaises(ValueError):
            paired.activate()
        self.arp.side_effect = None
        self.apps = []
        with self.assertRaises(ValueError):
            paired.activate()
        self.assertEqual(self.starts, 0)

    def test_only_explicit_connection_refusal_permits_launch(self):
        paired = ss.pair(IP)
        for failure in (ConnectionRefusedError(), URLError(ConnectionRefusedError())):
            with self.subTest(failure=repr(failure)):
                self.port_error = failure
                self.ready_at = self.now + 1.2
                before = self.starts
                self.assertEqual(ss.resolve(paired).key, paired.key)
                self.assertGreaterEqual(self.now, self.ready_at)
                self.assertEqual(ss.resolve(paired).key, paired.key)
                self.assertEqual(self.starts, before + 1)

    def test_uncertain_probe_never_triggers_launch(self):
        paired = ss.pair(IP)
        for failure in (
            HTTPError(HOST, 403, "forbidden", {}, None),
            TimeoutError(),
            URLError(TimeoutError()),
            ConnectionResetError(),
        ):
            with self.subTest(failure=repr(failure)):
                self.port_error = failure
                self.now = 0
                with self.assertRaises(ValueError):
                    paired.activate()
                self.assertEqual(self.starts, 0)
                self.assertEqual(self.now, 0)

    def test_rejected_launch_not_repeated(self):
        paired = ss.pair(IP)
        self.port_error = ConnectionRefusedError()
        self.launch_status = 1
        with self.assertRaises(ValueError):
            paired.activate()
        self.assertEqual(self.now, 0)
        self.assertEqual(self.starts, 1)

    def test_timeout_does_not_bind_replacement(self):
        paired = ss.pair(IP)
        self.port_error = ConnectionRefusedError()
        self.uid = "uuid:replacement"
        self.locations.return_value = [(IP, OTHER)]
        with self.assertRaises(ValueError):
            ss.resolve(paired)
        self.assertGreaterEqual(self.now, 12)
        self.assertEqual(self.starts, 1)
        self.assertEqual(ss._profile(), paired)

    def test_new_port_accepted_only_for_same_receiver(self):
        paired = ss.pair(IP)
        self.port_error = ConnectionRefusedError()
        self.locations.return_value = [(IP, OTHER)]
        tv = ss.resolve(paired)
        self.assertEqual((tv.key, tv.host), (paired.key, OTHER))
        self.assertEqual(self.starts, 1)


if __name__ == "__main__":
    unittest.main()
