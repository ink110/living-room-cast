#!/bin/sh
# 分别打包一键投屏、独立窗口应用、可选 APK 下载工具。
set -eu
cd "$(dirname "$0")/.."
./scripts/build-mac.sh
python3 -I -B - <<'PY'
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from hashlib import sha256
import json
import plistlib

dist = Path('dist')
version = plistlib.loads(Path('macos/Info.plist').read_bytes())['CFBundleShortVersionString']
if json.loads(Path('chrome/manifest.json').read_bytes())['version'] != version:
    raise SystemExit('Mac 应用和扩展版本不一致')

one_click = dist / 'LivingRoomCast-Chrome.zip'
base = 'LivingRoomCast-Chrome/'
with ZipFile(one_click, 'w', compression=ZIP_DEFLATED) as archive:
    archive.write('scripts/install-chrome.command', base + '安装一键投屏.command')
    archive.write('docs/chrome.txt', base + '使用说明.txt')
    archive.write('LICENSE', base + 'LICENSE')
    for name in ('manifest.json', 'worker.js', 'icon.png', 'player.js', 'studio.html',
                 'studio.js', 'settings.html', 'settings.css', 'settings.js'):
        archive.write('chrome/' + name, base + '组件/chrome/' + name)
    for name in ('native_host', 'main', 'renderer', 'smartshare', 'encoder_params', 'stream', 'kodi_stream'):
        archive.write('src/' + name + '.py', base + '组件/src/' + name + '.py')
tools = dist / 'Android-Downloads.zip'
with ZipFile(tools, 'w', compression=ZIP_DEFLATED) as archive:
    for file in ['scripts/download-apks.command', 'docs/android.md', 'docs/phone-qr.png', 'docs/tv-qr.png', 'LICENSE']:
        archive.write(file, 'Android-Downloads/' + Path(file).name)
packages = [one_click, dist / 'LivingRoomCast-macOS.zip', tools]
(dist / 'SHA256SUMS.txt').write_text(''.join(
    f'{sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in packages
), encoding='utf-8')
PY
