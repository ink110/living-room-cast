#!/bin/sh
# 构建独立的 Mac 应用、可选 APK 下载工具和公开包校验文件。
set -eu
cd "$(dirname "$0")/.."
./scripts/build-mac.sh
python3 -I -B - <<'PY'
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from hashlib import sha256

dist = Path('dist')
tools = dist / 'Android-Downloads.zip'
with ZipFile(tools, 'w', compression=ZIP_DEFLATED) as archive:
    for file in ['scripts/download-apks.command', 'docs/android.md', 'docs/phone-qr.png', 'docs/tv-qr.png', 'LICENSE']:
        archive.write(file, 'Android-Downloads/' + Path(file).name)
packages = [dist / 'LivingRoomCast-macOS.zip', tools]
(dist / 'SHA256SUMS.txt').write_text(''.join(
    f'{sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in packages
), encoding='utf-8')
PY
