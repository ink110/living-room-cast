import hashlib
import http.server
import ipaddress
import os
import re
import socket
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse
from xml.sax.saxutils import escape


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


P = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
PRIVATE_NETS = tuple(
    ipaddress.ip_network(n) for n in ("192.168.0.0/16", "172.16.0.0/12", "10.0.0.0/8")
)


def private_ip(value):
    try:
        ip = ipaddress.IPv4Address(value)
    except ValueError:
        return False
    return any(ip in net for net in PRIVATE_NETS)


def _check(url, ip):
    # 不接受域名、凭据、重定向、IPv4 简写和 URL 控制字符。
    if (
        str(ipaddress.IPv4Address(ip)) != ip
        or not url
        or "\\" in url
        or any(ord(c) < 33 or ord(c) == 127 for c in url)
    ):
        raise ValueError("无效的局域网地址")
    u = urlparse(url)
    if (
        u.scheme != "http"
        or u.hostname != ip
        or u.fragment
        or u.port == 0
        or not re.fullmatch(re.escape(ip) + r"(?::[0-9]{1,5})?", u.netloc)
    ):
        raise ValueError("地址与设备不匹配")
    return url


def _field(el, tag):
    return (el.findtext("{*}" + tag) or "").strip()


def _kodi(name, model, maker):
    brand = lambda value: bool(re.search(r"\b(?:kodi|xbmc)\b", value, re.I))
    # 允许用户自定义 Kodi 的友好名，但仅有友好名不足以通过核验。
    return (brand(maker) and (brand(model) or brand(name))) or (
        brand(model) and brand(name)
    )


class Renderer:
    def __init__(self, tv, location=None):
        self._load(tv, location or "http://" + tv + ":49152/description.xml", None)

    @classmethod
    def _from_kodi(cls, original, location):
        if not isinstance(original, cls) or original.is_kodi:
            raise ValueError("请先验证小米电视")
        obj = cls.__new__(cls)
        obj._load(original.ip, location, original)
        return obj

    def _load(self, tv, location, original):
        loc = _check(location, tv)
        r = ET.fromstring(P.open(loc, timeout=1.4).read(131072))
        base = _check(_field(r, "URLBase") or loc, tv)
        for device in r.iter():
            if device.tag.split("}")[-1] != "device":
                continue
            if not re.fullmatch(
                r"urn:schemas-upnp-org:device:MediaRenderer:\d+",
                _field(device, "deviceType"),
            ):
                continue
            name = _field(device, "friendlyName")
            maker = _field(device, "manufacturer")
            model = _field(device, "modelName")
            if original is None:
                if (
                    not name
                    or maker.casefold() != "xiaomi"
                    or model.casefold() not in ("xiaomi mediarenderer", "hyperdlna")
                ):
                    continue
            elif tv != original.ip or not _kodi(name, model, maker):
                continue
            for el in device.findall("{*}serviceList/{*}service"):
                st = _field(el, "serviceType")
                if not re.fullmatch(
                    r"urn:schemas-upnp-org:service:AVTransport:\d+", st
                ):
                    continue
                path = _field(el, "controlURL")
                if (
                    not path
                    or path.startswith("///")
                    or "\\" in path
                    or any(ord(c) < 33 for c in path)
                ):
                    continue
                url = _check(urljoin(base, path), tv)
                self.ip, self.host, self.service, self.url = tv, loc, st, url
                self.is_kodi = original is not None
                self.original = original
                # 地址、设备标识或名称改变后，必须由控制页重新确认目标。
                identity = (tv, _field(device, "UDN"), name)
                self.key = hashlib.sha256(repr(identity).encode()).hexdigest()
                self.model = model
                self.name = (name or "Kodi") if self.is_kodi else name
                self._owned = None
                return
        raise ValueError("电视名称或接收器不符")

    def call(self, method, **kw):
        if method == "Stop":
            if kw or not self._owns_transport():
                raise ValueError("当前影片不属于此次投屏")
        _check(self.url, self.ip)
        params = "<InstanceID>0</InstanceID>" + "".join(
            "<" + k + ">" + escape(str(v)) + "</" + k + ">" for k, v in kw.items()
        )
        data = (
            '<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><u:'
            + method
            + ' xmlns:u="'
            + self.service
            + '">'
            + params
            + "</u:"
            + method
            + "></s:Body></s:Envelope>"
        ).encode()
        req = urllib.request.Request(
            self.url,
            data=data,
            headers={
                "Content-Type": 'text/xml; charset="utf-8"',
                "SOAPACTION": '"' + self.service + "#" + method + '"',
            },
        )
        try:
            return ET.fromstring(P.open(req, timeout=4).read(262144))
        except urllib.error.HTTPError as e:
            raise RuntimeError(
                method + ": " + e.read(512).decode(errors="replace")
            ) from e

    def state(self):
        return self.call("GetTransportInfo").findtext(".//{*}CurrentTransportState")

    def position(self):
        r = self.call("GetPositionInfo")
        return r.findtext(".//{*}RelTime"), r.findtext(".//{*}TrackDuration")

    def play(self, url, mime="video/MP2T", name="无线投屏"):
        # 控制请求只指向已验证的电视，媒体请求只指向这台 Mac。
        _check(url, local_ip(self.ip))
        if self.is_kodi:
            # 避免旧的发现结果在应用切换、地址复用后仍被用于播放。
            original = Renderer(self.ip, self.original.host)
            if original.key != self.original.key:
                raise ValueError("电视已变更")
            self._load(self.ip, self.host, original)

        meta = (
            '<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/"><item id="0" parentID="-1" restricted="1"><dc:title>'
            + escape(name)
            + '</dc:title><upnp:class>object.item.videoItem</upnp:class><res protocolInfo="http-get:*:'
            + mime
            + ':*">'
            + escape(url)
            + "</res></item></DIDL-Lite>"
        )
        self.call("SetAVTransportURI", CurrentURI=url, CurrentURIMetaData=meta)
        self._owned = url
        # Kodi starts playback directly in OnSetAVTransportURI.
        if not self.is_kodi:
            self.call("Play", Speed="1")

    def _owns_transport(self):
        if not self._owned:
            return False
        current = self.call("GetMediaInfo").findtext(".//{*}CurrentURI")
        if self.is_kodi and current in (None, "", "NOT_IMPLEMENTED"):
            current = self.call("GetPositionInfo").findtext(".//{*}TrackURI")
        return current == self._owned

    def stop_own(self, url=None):
        if not self._owned or (url is not None and url != self._owned):
            return False
        try:
            self.call("Stop")
        except (OSError, RuntimeError, ValueError, ET.ParseError):
            return False
        self._owned = None
        return True


class TVServer(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def verify_request(self, request, client_address):
        return self.allowed == client_address[0]


def local_ip(tv):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect((tv, 1900))
        return s.getsockname()[0]


def _locations():
    # 先收完广播，再验证设备，避免 HTTP 请求导致丢失后到的广播。
    seen = set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        request = b'M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 1\r\nST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n'
        s.sendto(request, ("239.255.255.250", 1900))
        end = time.monotonic() + 1.8
        while time.monotonic() < end and len(seen) < 48:
            s.settimeout(max(0.05, end - time.monotonic()))
            try:
                data, (ip, port) = s.recvfrom(8192)
            except socket.timeout:
                break
            addr = ipaddress.IPv4Address(ip)
            if not private_ip(addr):
                continue
            for line in data.decode("latin1").splitlines():
                key, _, loc = line.partition(":")
                if key.lower() != "location":
                    continue
                try:
                    loc = _check(loc.strip(), ip)
                except ValueError:
                    continue
                if (ip, loc) not in seen:
                    seen.add((ip, loc))
                    yield ip, loc


def discover():
    """发现小米原生接收器。只处理局域网声明的接收器。"""
    fixed = os.getenv("CAST_TV_IP", "").strip()
    if fixed:
        if not private_ip(fixed):
            raise ValueError("CAST_TV_IP 需要填写电视的局域网 IPv4 地址。")
        try:
            return [Renderer(fixed)]
        except (OSError, ValueError, ET.ParseError):
            return []
    try:
        locations = list(_locations())
    except OSError:
        return []
    results = {}
    for ip, loc in locations:
        if ip in results or not urlparse(loc).path.endswith("/description.xml"):
            continue
        try:
            results[ip] = Renderer(ip, loc)
        except (OSError, ValueError, ET.ParseError):
            continue
    return sorted(results.values(), key=lambda tv: (tv.name, tv.ip))


def resolve(tv, kodi=False):
    """播放前核对设备。仅在用户选择 Kodi 时查找同一台电视上的 Kodi。"""
    try:
        current = Renderer(tv.ip, tv.host)
        if current.key != tv.key:
            raise ValueError("电视已改变")
    except (OSError, ValueError, ET.ParseError):
        raise ValueError("电视已断开或发生变化，请重新连接。") from None
    if not kodi:
        return current
    try:
        for ip, uri in _locations():
            if ip != current.ip or uri == current.host:
                continue
            try:
                return Renderer._from_kodi(current, uri)
            except (OSError, ValueError, ET.ParseError):
                pass
    except OSError:
        pass
    raise ValueError("未找到同一台电视上的 Kodi。请检查 UPnP 设置，或取消勾选 Kodi。")
