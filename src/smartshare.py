"""仅在选定已配对的电视并发起投屏时，按需打开小米自带的无线投屏。"""

import json
import os
import re
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path

import renderer

PROFILE = Path.home() / "Library/Application Support/LivingRoomCast/receiver.json"
PACKAGE = "com.xiaomi.mitv.smartshare"
MISMATCH = "电视身份与配对记录不符，未发送画面。请确认电视的网络地址。"
UNAVAILABLE = "没有连上已配对的小米电视。请检查电视是否开机、网络地址是否变化。"


def _request(ip, path):
    url = renderer._check(f"http://{ip}:6095/{path}", ip)
    with renderer.P.open(url, timeout=1.5) as response:
        result = json.loads(response.read(262144))
    if not isinstance(result, dict) or result.get("status") != 0:
        raise ValueError("电视没有接受遥控请求。")
    data = result.get("data")
    return data if isinstance(data, dict) else {}


def _identity(ip, name):
    # 先联系电视，再查这一个地址的本机邻居记录。避免地址被重新分配后打开别人的应用。
    try:
        info = _request(ip, "request?action=isalive")
        entry = subprocess.run(
            ["/usr/sbin/arp", "-n", ip],
            capture_output=True,
            timeout=1,
            check=True,
            text=True,
        ).stdout
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError(UNAVAILABLE) from None
    match = re.search(r"\bat ((?:[0-9a-fA-F]{1,2}:){5}[0-9a-fA-F]{1,2})\s", entry)
    if not match or info.get("ip") != f"{ip}:6095" or info.get("devicename") != name:
        raise ValueError(MISMATCH)
    return ":".join(part.zfill(2).lower() for part in match[1].split(":"))


def _require_app(ip):
    apps = _request(ip, "controller?action=getinstalledapp&count=999&changeIcon=1")
    items = apps.get("AppInfo")
    if not isinstance(items, list) or not any(
        isinstance(app, dict) and app.get("PackageName") == PACKAGE for app in items
    ):
        raise ValueError("未找到小米自带的「无线投屏」。")


@dataclass(frozen=True)
class PairedTV:
    ip: str
    name: str
    key: str
    mac: str
    host: str

    def verify(self):
        if _identity(self.ip, self.name) != self.mac:
            raise ValueError(MISMATCH)

    def probe(self):
        try:
            tv = renderer.Renderer(self.ip, self.host)
        except OSError as exc:
            if isinstance(getattr(exc, "reason", exc), ConnectionRefusedError):
                return None
            raise ValueError(
                "电视接收器没有响应，未切换电视画面。请稍后重试。"
            ) from None
        except (ValueError, ET.ParseError):
            raise ValueError(MISMATCH) from None
        if tv.key != self.key:
            raise ValueError(MISMATCH)
        return tv

    def activate(self):
        self.verify()
        tv = self.probe()
        if tv:
            return tv
        try:
            _require_app(self.ip)
            _request(
                self.ip,
                f"controller?action=startapp&type=packagename&packagename={PACKAGE}",
            )
        except (ValueError, OSError):
            raise ValueError(
                "电视未能打开「无线投屏」。请从电视的「我的应用」打开后重试。"
            ) from None
        # 部分小米电视在首页会回收接收器。启动成功的应答早于 DLNA 上线约 7 秒。
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            time.sleep(0.4)
            tv = self.probe()
            if tv:
                return tv
        # 端口可能换了。只接受同一台已配对设备的最新广播。
        for tv in renderer.discover():
            if tv.key == self.key:
                return tv
        raise ValueError(
            "已请求打开「无线投屏」，但电视接收器还未就绪。请查看电视提示后重试。"
        )


def pair(ip):
    """用户明确配对时记录当下已运行的内置接收器，绝不自动绑定其他设备。"""
    if not renderer.private_ip(ip):
        raise ValueError("需要电视的局域网 IPv4 地址。")
    try:
        tv = renderer.Renderer(ip)
    except (OSError, ValueError, ET.ParseError):
        # 接收器端口可能变化。只核对指定地址主动公布的小米接收器。
        tv = None
        try:
            for addr, location in renderer._locations():
                if addr != ip or not location.endswith("/description.xml"):
                    continue
                try:
                    tv = renderer.Renderer(ip, location)
                    break
                except (OSError, ValueError, ET.ParseError):
                    continue
        except OSError:
            pass
        if tv is None:
            raise ValueError("没有在指定地址找到小米接收器。") from None
    mac = _identity(ip, tv.name)
    _require_app(ip)
    record = PairedTV(ip, tv.name, tv.key, mac, tv.host)
    PROFILE.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=PROFILE.parent, delete=False) as fp:
        tmp = Path(fp.name)
        try:
            fp.write(json.dumps(asdict(record), ensure_ascii=False).encode())
            fp.close()
            tmp.replace(PROFILE)
        finally:
            tmp.unlink(missing_ok=True)
    return record


def _profile():
    if os.getenv("CAST_TV_IP", "").strip():
        return None
    try:
        tv = PairedTV(**json.loads(PROFILE.read_bytes()))
        if (
            not isinstance(tv.ip, str)
            or not renderer.private_ip(tv.ip)
            or not isinstance(tv.host, str)
            or not isinstance(tv.name, str)
            or not tv.name
            or not re.fullmatch(r"[0-9a-f]{64}", tv.key)
            or not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", tv.mac)
        ):
            raise ValueError()
        renderer._check(tv.host, tv.ip)
        return tv
    except FileNotFoundError:
        return None
    except (TypeError, OSError, ValueError):
        raise ValueError("电视配对记录无法读取。请重新配对。") from None


def discover():
    paired = _profile()
    devices = renderer.discover()
    if not paired:
        return devices
    if any(t.ip == paired.ip and t.key != paired.key for t in devices):
        raise ValueError(MISMATCH)
    # 状态查询只核验身份，永远不启动应用。在线的同名接收器也要匹配网卡。
    paired.verify()
    if any(t.key == paired.key for t in devices):
        return devices
    return [paired, *devices]


def resolve(tv, kodi=False):
    if isinstance(tv, PairedTV):
        if kodi:
            raise ValueError("请先取消勾选 Kodi，用电视自带的「无线投屏」连接。")
        tv = tv.activate()
    return renderer.resolve(tv, kodi=kodi)


if __name__ == "__main__":
    import argparse

    args = argparse.ArgumentParser(
        description="在小米电视打开「无线投屏」后绑定该电视。"
    )
    args.add_argument("--pair", required=True, metavar="IP")
    try:
        print("已配对", pair(args.parse_args().pair).name)
    except (OSError, ValueError, ET.ParseError) as exc:
        args.error(f"配对失败，请确认电视已打开「无线投屏」。{exc}")
