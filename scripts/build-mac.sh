#!/bin/sh
# 在本机组装应用。只包括列出的代码与图标，忽略测试录屏、配置和缓存。
set -eu
cd "$(dirname "$0")/.."
mkdir -p dist
temp=$(mktemp -d "$PWD/dist/package.XXXXXXXX")
trap 'rm -rf "$temp"' EXIT
app="$temp/客厅投屏.app"
contents="$app/Contents"
mkdir -p "$contents/MacOS" "$contents/Resources"
cp macos/Info.plist "$contents"
cp macos/LivingRoom "$contents/MacOS/"
chmod 755 "$contents/MacOS/LivingRoom"
cp macos/Cast.icns LICENSE "$contents/Resources/"
for file in main.py encoder_params.py renderer.py stream.py kodi_stream.py index.html capture.js guard.js video-diag.js logo.svg font.css cast.css OFL.txt; do
  cp "src/$file" "$contents/Resources/"
done
plutil -lint "$contents/Info.plist"
name=LivingRoomCast-macOS.zip
(cd "$temp" && python3 -I -B -m zipfile -c "$name" "客厅投屏.app")
mv "$temp/$name" "dist/$name"
echo "已生成 dist/$name"
