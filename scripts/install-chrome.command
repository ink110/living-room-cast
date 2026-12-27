#!/bin/sh
# 支持从 Finder 双击或在终端执行。安装程序不启动浏览器。
set -eu
umask 077
cd "$(dirname "$0")"
# 下载包的入口在顶层，源码的入口在 scripts 目录。
if [ -d "./组件" ]; then
    cd "./组件"
elif [ "${PWD##*/}" = scripts ]; then
    cd ..
else
    echo '请完整解压安装包后再运行，保留安装程序旁的「组件」文件夹。' >&2
    exit 1
fi
for python in /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
    if [ -x "$python" ]; then
        break
    fi
done
if ! "$python" -I -B -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
    echo '请先安装 Python 3.9 或更新版本。' >&2
    exit 1
fi

exec "$python" -I -B - "$@" <<'PY'
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

HOST = "local.ink.livingroomcast"
ID = "hmgbeocpmccioljppjpblplaepnpjfeo"
HOME = Path.home()
APP = HOME / "Applications/客厅投屏助手"
STATE = APP / ".install.json"
REGISTER = (HOME / "Library/Application Support/Google/Chrome/NativeMessagingHosts"
            / (HOST + ".json"))
ENTRY = "服务/start.sh"
SERVICES = ("native_host", "main", "renderer", "smartshare", "encoder_params", "stream", "kodi_stream")
FILES = ["服务/" + name + ".py" for name in SERVICES]
LAUNCHER = b'''#!/bin/sh
set -eu
cd "$(dirname "$0")"
for python in /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
    if [ -x "$python" ]; then
        exec "$python" -E -s -B -u native_host.py "$@"
    fi
done
exit 1
'''


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


REGISTRATION = encode({
    "name": HOST,
    "description": "客厅投屏助手",
    "path": str(APP / ENTRY),
    "type": "stdio",
    "allowed_origins": [f"chrome-extension://{ID}/"],
})


def load_package():
    files = {ENTRY: LAUNCHER}
    for name in FILES:
        src = Path("src") / Path(name).name
        if src.is_symlink() or not src.is_file():
            raise ValueError(f"安装包缺少 {src}，请完整解压后再试。")
        files[name] = src.read_bytes()
    for src in Path("chrome").rglob("*"):
        rel = src.relative_to("chrome")
        if any(p.startswith(".") or p == "_metadata" for p in rel.parts):
            continue
        if src.is_symlink():
            raise ValueError(f"扩展包中包含符号链接，已停止安装。{src}")
        if src.is_file():
            files["扩展/" + str(rel)] = src.read_bytes()
    return files


def validate(files, *, rollback=False):
    manifest = json.loads(files["扩展/manifest.json"])
    key = base64.b64decode(manifest["key"], validate=True)
    extension_id = hashlib.sha256(key).hexdigest()[:32].translate(
        str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
    if extension_id != ID or "nativeMessaging" not in manifest["permissions"]:
        raise ValueError("扩展标识或通信权限不匹配，已停止安装。")
    required = [manifest["background"]["service_worker"], "player.js",
                "studio.html", "studio.js", "settings.js", "settings.css"]
    required.extend(manifest.get("icons", {}).values())
    if "options_ui" in manifest:
        required.append(manifest["options_ui"]["page"])
    for name in required:
        if not files.get("扩展/" + name):
            raise ValueError(f"缺少扩展文件 {name}，请重新解压完整安装包。")
    required_host = FILES + [ENTRY]
    # 首次升级前的快照可能还没有 smartshare。新安装和升级仍必须提供完整模块。
    if rollback and "服务/smartshare.py" not in files:
        required_host.remove("服务/smartshare.py")
    if any(not files.get(f) for f in required_host):
        raise ValueError("本机程序文件不完整。")


def destination(name):
    path = Path(name)
    if not (name in FILES or name == ENTRY or
            (name.startswith("扩展/") and ".." not in path.parts and str(path) == name)):
        raise ValueError("安装记录中的文件路径无效。")
    return APP / path


def existing(path):
    # 不沿用户目录内的符号链接写入。卸载也采用同一检查。
    for item in (path, *path.parents):
        if item == HOME:
            break
        if item.is_symlink():
            raise ValueError(f"发现符号链接，未改动。{item}")
    return path.read_bytes() if path.exists() else None


def write(path, data):
    if data is None:
        path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.close()
            if path == APP / ENTRY:
                tmp.chmod(0o700)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def apply(changes):
    done = []
    try:
        for path, old, new in changes:
            if old == new and not (path == APP / ENTRY and new and not os.access(path, os.X_OK)):
                continue
            if existing(path) != old:
                raise ValueError(f"安装期间文件发生变化，已暂停。{path}")
            write(path, new)
            done.append((path, old))
    except BaseException:
        for path, old in reversed(done):
            write(path, old)
        raise
    # 只清理已移除文件留下的空目录，保留任何用户新增的文件。
    dirs = {d for p, _, data in changes if data is None and p != REGISTER
            for d in p.parents if d == APP or APP in d.parents}
    for directory in sorted(dirs, key=lambda d: len(d.parts), reverse=True):
        try:
            directory.rmdir()
        except OSError:
            pass


def main(args):
    if args not in ([], ["--uninstall"], ["--rollback"]):
        print("用法：安装一键投屏.command [--uninstall | --rollback]")
        return 0 if args in (["--help"], ["-h"]) else 2
    uninstall = args == ["--uninstall"]
    original = existing(STATE)
    if original is None and uninstall:
        print("本机没有本项目的安装记录，无需卸载。")
        return 0
    state = json.loads(original) if original is not None else {
        "host": HOST, "files": {}, "previous": {}}
    if state["host"] != HOST:
        raise ValueError("目录属于其他程序，未改动。")
    registered = existing(REGISTER)
    if registered is not None and (original is None or registered != REGISTRATION):
        raise ValueError(f"已有其他或修改过的本机程序注册文件，未覆盖。{REGISTER}")
    if uninstall:
        files = {}
    elif args:
        if not state["previous"]:
            raise ValueError("没有可恢复的上一个版本。")
        files = {n: base64.b64decode(v, validate=True) for n, v in state["previous"].items()}
    else:
        files = load_package()
    if not uninstall:
        validate(files, rollback=args == ["--rollback"])

    changes, previous = [], {}
    for name in sorted(set(state["files"]) | set(files)):
        path = destination(name)
        old = existing(path)
        if old is not None:
            if hashlib.sha256(old).hexdigest() != state["files"].get(name):
                if uninstall:
                    print(f"已保留改动过的文件  {path}")
                    continue
                raise ValueError(f"同名文件已有其他内容，请先移走再试。{path}")
            previous[name] = base64.b64encode(old).decode()
        changes.append((path, old, files.get(name)))
    if uninstall:
        apply([(REGISTER, registered, None), *changes, (STATE, original, None)])
        print("已移除本机程序和扩展文件。Chrome 中已加载的扩展请在 chrome://extensions 移除。")
        return 0

    hashes = {n: hashlib.sha256(v).hexdigest() for n, v in files.items()}
    # 仅保留一次完整升级前的快照，重复安装同一版本不会冲掉快照。
    if hashes == state["files"] or len(previous) != len(state["files"]):
        previous = state["previous"]
    updated = encode({"host": HOST, "files": hashes, "previous": previous})
    apply([*changes, (STATE, original, updated), (REGISTER, registered, REGISTRATION)])
    print("本机助手已就绪。请在 Chrome 打开 chrome://extensions")
    print("初次使用请启用开发者模式，点「加载未打包的扩展程序」，选择下方文件夹。")
    print(APP / "扩展")
    print("如果已加载，请点击扩展卡片上的「重新加载」。")
    return 0


try:
    sys.exit(main(sys.argv[1:]))
except (KeyError, TypeError, AttributeError, json.JSONDecodeError):
    sys.exit("扩展文件或安装记录不完整，请检查安装包和安装目录。")
except ValueError as exc:
    sys.exit(str(exc))
except OSError as exc:
    sys.exit(f"无法读写文件，请检查磁盘空间和访问权限。{exc.filename or ''}")
PY
