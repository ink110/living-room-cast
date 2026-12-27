#!/bin/sh
# 可双击运行。只下载、核对文件，不安装，也不连接手机或电视。
set -eu
if ! /usr/bin/python3 -I -B -c 'import ssl' 2>/dev/null; then
    echo '需要 macOS 的 Python 3。可安装 Apple 命令行工具，或在下面的页面手动下载。' >&2
    echo 'https://sj.qq.com/appdetail/com.xiaomi.mitv.phone.tvassistant' >&2
    echo 'https://kodi.tv/download/android/' >&2
    exit 1
fi

exec /usr/bin/python3 -I -B - "$@" <<'PY'
import hashlib
import http.client
import os
from pathlib import Path
import ssl
import sys
import tempfile
from urllib import error, parse, request

PHONE = "https://sj.qq.com/appdetail/com.xiaomi.mitv.phone.tvassistant"
TV = "https://kodi.tv/download/android/"
KODI = "releases/android/arm/kodi-21.3-Omega-armeabi-v7a.apk"
PACKAGES = (
    ("手机", "小米电视助手-2.7.6.apk", 14274163,
     "377b6f7cba8c8f9bcda712d36bbbcbfa4c868bff94ba8484b8afb1490684f92d",
     PHONE, ["https://imtt2.dd.qq.com/sjy.00009/sjy.00004/16891/apk/7EE0A8FABE091014009DA45C9508F8F0.apk"]),
    ("电视", "kodi-21.3-Omega-armeabi-v7a.apk", 67832726,
     "12d75e895649f68f217e42c2d881a94fd3177d7b9a7937825852aed545520cc8",
     TV, ["https://mirrors.kodi.tv/" + KODI,
          "https://mirror.accum.se/mirror/xbmc.org/" + KODI]),
)


class HTTPSOnly(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if parse.urlsplit(newurl).scheme != "https":
            raise ValueError("已拒绝不安全的下载跳转")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(client, url, referrer, temp, size, expected):
    req = request.Request(url, headers={"Referer": referrer, "User-Agent": "Mozilla/5.0"})
    digest = hashlib.sha256()
    next_report = 10
    with client.open(req, timeout=30) as response:
        if response.status != 200 or response.headers.get_content_type() == "text/html":
            raise ValueError("下载站没有返回完整安装包")
        while chunk := response.read(256 * 1024):
            if temp.tell() + len(chunk) > size:
                raise ValueError("下载内容超出预期大小")
            digest.update(chunk)
            temp.write(chunk)
            if temp.tell() * 100 >= next_report * size:
                print(f"已下载 {next_report}%", flush=True)
                next_report += 10
    if temp.tell() != size or digest.hexdigest() != expected:
        raise ValueError("文件大小或 SHA-256 校验失败，已丢弃下载内容")


def save(client, target, size, expected, referrer, urls):
    if target.is_symlink() or target.exists():
        if not target.is_symlink() and target.is_file() and target.stat().st_size == size:
            digest = hashlib.sha256()
            with target.open("rb") as existing:
                for chunk in iter(lambda: existing.read(256 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() == expected:
                print("已有文件通过 SHA-256 校验，跳过下载。")
                return
        raise ValueError("同名文件或链接已存在，未覆盖。请移走它或换一个保存目录。")
    for index, url in enumerate(urls):
        # 在同一卷内先校验临时文件。硬链接只在目标不存在时创建，防止并发覆盖。
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".inkcast-") as temp:
            try:
                download(client, url, referrer, temp, size, expected)
            except (OSError, http.client.HTTPException, ValueError) as exc:
                if isinstance(exc, error.HTTPError):
                    reason = f"下载站返回 HTTP {exc.code}"
                elif isinstance(exc, ValueError):
                    reason = str(exc)
                else:
                    reason = "下载中断，请检查网络、证书和可用空间"
                if index + 1 == len(urls):
                    raise ValueError(reason) from exc
                print(f"{reason}。正在尝试官方备用镜像…", flush=True)
                continue
            temp.flush()
            os.link(temp.name, target)
            print("下载完成，SHA-256 校验通过。")
            return


def main(args):
    folder = Path.home() / "Downloads" / "客厅投屏-安装包"
    if len(args) == 2 and args[0] == "--output" and args[1]:
        folder = Path(args[1]).expanduser().absolute()
    elif args:
        print("用法：download-apks.command [--output 保存目录]")
        return 0 if args in (["-h"], ["--help"]) else 2
    folder.mkdir(parents=True, exist_ok=True)
    print(f"保存目录  {folder}\n仅下载安装包，不会自动安装。", flush=True)
    client = request.build_opener(
        request.ProxyHandler(request.getproxies_environment()), HTTPSOnly(),
        request.HTTPSHandler(context=ssl.create_default_context(cafile="/etc/ssl/cert.pem")))
    failed = False
    for device, name, size, expected, referrer, urls in PACKAGES:
        print(f"\n{device}端  {name}（{size / 1048576:.1f} MiB）", flush=True)
        try:
            save(client, folder / name, size, expected, referrer, urls)
        except (ValueError, OSError) as exc:
            failed = True
            reason = (str(exc) if isinstance(exc, ValueError)
                      else "无法保存。请检查目录权限、磁盘空间或同名文件。")
            print(f"未保存{device}端安装包。{reason}\n可手动下载  {referrer}", file=sys.stderr)
    return int(failed)


try:
    sys.exit(main(sys.argv[1:]))
except KeyboardInterrupt:
    sys.exit("已取消下载。")
except OSError:
    sys.exit(f"无法创建保存目录或加载系统证书。可手动下载\n{PHONE}\n{TV}")
PY
