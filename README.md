<p align="center"><img src="docs/app-icon.png" width="104" alt="客厅投屏的小电视图标"></p>
<h1 align="center">客厅投屏</h1>
<p align="center">在 Mac 的 Chrome 里点一下，把电影投到小米电视。声音可以留在 Mac 连接的音箱上。</p>
<p align="center">
  <a href="https://github.com/ink110/living-room-cast/releases/latest/download/LivingRoomCast-Chrome.zip"><b>下载一键投屏版</b></a> ·
  <a href="https://github.com/ink110/living-room-cast/releases/latest/download/LivingRoomCast-macOS.zip">下载独立窗口版</a> ·
  <a href="https://github.com/ink110/living-room-cast/releases/latest">版本与校验</a>
</p>

在电影页按 **⌥ Option + ⇧ Shift + P** 或点工具栏的小电视图标，播放器会尝试自动全屏。再按一次停止投屏。默认用小米电视自带的 DLNA 播放器，手机和电视都不用安装软件。

**v1.1.1**　电视停在小米首页时搜不到设备？兼容机型只需[配对一次](#从小米首页投屏)，以后点投屏就能自动打开电视的「无线投屏」，不用先开 Kodi。

<p align="center">
  <img src="docs/one-click.png" width="480" alt="一键投屏的声音设置，正在投到小米电视，选择 Mac 当前音箱并开启自动同步">
  <br><sub>Chrome 扩展的声音设置 · 使用模拟播放状态展示</sub>
</p>

## 选一个版本

| 想怎么用 | 下载 |
| --- | --- |
| 电影页一键投屏，自动全屏，用 Mac 音箱或电视出声 | [一键投屏版](https://github.com/ink110/living-room-cast/releases/latest/download/LivingRoomCast-Chrome.zip) · Chrome 扩展和 Mac 助手 |
| 手动选电视、独立电影窗口、1080p 或 Kodi，由电视出声 | [独立窗口版](https://github.com/ink110/living-room-cast/releases/latest/download/LivingRoomCast-macOS.zip) · Mac 应用 |

两个版本可以共存。Mac 和小米电视需接入同一个可信的家庭网络，电视可以插网线。Mac 需要 Google Chrome、Python 3.9 或更高版本，以及带 libx264 和 AAC 编码器的 FFmpeg。压缩包不含这些依赖。已装 [Homebrew](https://brew.sh/) 的用户可在终端运行 `brew install python ffmpeg`。

## 一键投屏

### 首次安装

1. 下载并完整解压 [LivingRoomCast-Chrome.zip](https://github.com/ink110/living-room-cast/releases/latest/download/LivingRoomCast-Chrome.zip)。双击 **安装一键投屏.command**，保留旁边的「组件」文件夹，等终端显示「本机助手已就绪」。
2. 在 Chrome 116 或更高版本的地址栏输入 `chrome://extensions`。打开右上角「开发者模式」，点左上角 **加载未打包的扩展程序**。部分版本的按钮叫「加载已解压的扩展程序」。
3. 在文件选择窗口按 **⌘ ⇧ G**，粘贴 `~/Applications/客厅投屏助手/扩展`，回车后选择这个文件夹。
4. 点 Chrome 工具栏的拼图图标，固定「客厅投屏」。安装完成后请保留助手目录。扩展通过本地文件加载，未在 Chrome 应用商店上架。

### 日常看电影

打开电视，在普通 Chrome 窗口播放允许共享的影片，点小电视图标或按 **⌥ ⇧ P**。等待几秒，图标出现 **ON** 表示已确认开播。如果网站限制自动全屏，扩展会尝试让视频铺满标签页。部分嵌入式播放器需要先点网页里的全屏按钮。

右键小电视图标，打开「选项」选择声音输出。**Mac 当前音箱**跟随系统输出设备，电视只显示画面。选「电视」后，下一次投屏由电视播放声音和画面。可在投屏时微调口型，点「恢复自动同步」清除手动偏移。

> [!IMPORTANT]
> 一键版共享启动投屏时的整个标签页，页内弹窗和页面变化也可能上屏。查看敏感内容前先停止投屏。关闭或刷新该标签页会结束投屏。

### 从小米首页投屏

如果已经能在电视首页直接投屏，可以跳过配对。部分小米电视回到首页后会关闭内置接收器。两种 Mac 版本共用一份可选的配对记录，适用于支持小米局域网遥控和内置「无线投屏」的机型。

1. 在电视的「网络信息」里记下 IPv4 地址，再打开「我的应用 → 无线投屏」，等十几秒。
2. 在 Mac 的「终端」里执行下方对应版本的命令，把示例地址 `192.168.1.100` 换成电视的地址。两种版本任选一条。
3. 看到「已配对」和正确的电视名后，按遥控器主页键回到小米首页。播放电影并发起投屏，等待十几秒。电视需要保持开机。

**一键投屏版**（安装助手后）

```sh
python3 -E -s -B "$HOME/Applications/客厅投屏助手/服务/smartshare.py" --pair 192.168.1.100
```

**独立窗口版**（已放入「应用程序」）

```sh
python3 -E -s -B "/Applications/客厅投屏.app/Contents/Resources/smartshare.py" --pair 192.168.1.100
```

查看连接状态不会切换电视画面。发起投屏时，若接收器已关闭，助手会请求电视打开「无线投屏」，这可能会切走电视上正在看的内容。配对不会安装电视应用或修改电视系统。

每台 Mac 可配对一台电视。已配对的电视离线或身份不符时，两个版本都会暂停连接，以免画面发给其他设备。经常在多台电视之间切换时，建议跳过配对，用独立窗口版手动选择。

在一台 MiTV OS 1.3.126 电视上，用本地测试片段从首页启动，约 8 秒找到内置接收器，约 11 秒确认播放。接收器已运行时约 5 秒确认播放。不同机型和网络下的耗时会有差异。

**更换电视或取消配对**　电视改名、更换网卡或 IP 地址变化后请重新配对。若要恢复普通自动发现，在访达按 **⌘ ⇧ G**，输入 `~/Library/Application Support/LivingRoomCast/`，移走 `receiver.json`。文件只保存在本机，含电视名、局域网地址、网卡地址和接收器标识，升级和卸载助手时会保留。请勿将它贴到公开反馈中。

### 为什么每次都要校准声音

部分小米电视在播放直播流时始终返回零进度。一键版会观察电视何时从缓冲转到播放，结合实际发送的画面时长估算延迟，再由 Chrome 扣除音频设备延迟。能提供有效进度的电视还会定期校准。电视的播放状态不能精确反映面板显示时刻。详见[音画同步测试记录](docs/audio-sync.md)。

**更新与卸载**　升级前停止投屏，运行新包的安装程序，然后在 `chrome://extensions` 重新加载「客厅投屏」。回退和卸载命令见[安装说明](docs/chrome.txt)。已有 v1.0.x 独立窗口版的用户可以直接加装一键版。

## 独立窗口版

解压 [LivingRoomCast-macOS.zip](https://github.com/ink110/living-room-cast/releases/latest/download/LivingRoomCast-macOS.zip)，将「客厅投屏」拖进「应用程序」。支持 macOS 12 及以上版本的 Apple 芯片和 Intel Mac。应用使用本地临时签名，未使用 Apple Developer ID 签名，也未经 Apple 公证。也可以从源码运行。

![独立窗口版已找到电视，默认勾选独立窗口画面和流畅优先](docs/ready.png)

1. 把电影标签页拖出，单独放在一个 Chrome 窗口。双击「客厅投屏」，有多台兼容电视时选择目标。
2. 点「选择电影标签页」，选中电影，勾选「共享标签页音频」后点分享。
3. 回到控制页，点「选择电影窗口」，在「窗口」里选同一个电影窗口。按 macOS 的提示确认，再把电影播放器切到全屏。
4. 保留控制页。换片前点「停止投屏」，再选择下一部。共享窗口里的其他内容也会显示在电视上，请只保留电影这一页。

<details>
<summary>查看投屏界面和画面采集对比</summary>

![投屏中，控制页显示当前画质和停止按钮](docs/live.png)

两张独立窗口版截图均使用实际界面和模拟设备状态，不含电影画面或真实设备地址。

在一次约 181 秒的全屏播放中，两种采集方式的结果如下。

| Chrome 画面来源 | 超过 90 毫秒的采集间隔 | 最长间隔 |
| --- | ---: | ---: |
| 单个标签页 | 13 次 | 253.0 毫秒 |
| 独立电影窗口 | 0 次 | 72.5 毫秒 |

独立窗口版默认用窗口画面，声音只取电影标签页。如果系统让窗口停止更新，支持相应接口的 Chrome 会暂用所选标签页画面，窗口恢复后自动切回。切换通过了模拟测试。单次测量不能代表所有网站、网络和设备。

</details>

**从旧版升级**　先结束投屏，关闭旧控制页，再替换「应用程序」里的旧版。v1.0.0 若在访达提示「没有响应」，可等约 3 分钟让旧服务退出。[历史版本](https://github.com/ink110/living-room-cast/releases)仍可下载。

## 小米电视适配和常见问题

已经用 Mac mini 和小米电视实测。支持厂商为 `Xiaomi`、型号为 `Xiaomi MediaRenderer` 或 `hyperDLNA` 的接收器。普通自动发现支持电视改名和网络地址变化。未验证全系列和不同地区的固件。

- **找不到电视**　确认电视已开机、路由器允许设备互访、Mac 已允许本地网络访问。若发现多台小米电视，请使用独立窗口版选择。
- **画面偶尔卡顿**　检查原片是否流畅。可改用独立窗口版，保持电影窗口可见，保留「流畅优先」。默认输出为 720p、60 帧，原片不会被插帧。独立窗口版取消「流畅优先」后可选 1080p。
- **没有声音**　一键版检查扩展选项和 Mac 系统输出设备。独立窗口版重新选择电影标签页时勾选「共享标签页音频」。
- **黑屏或影片不允许共享**　请使用平台提供的播放方式。项目不获取视频源地址、会员凭证或解密密钥。
- **需要 Kodi**　参见[手机与电视安装包、二维码和 Kodi 配置](docs/android.md)，在独立窗口版的「更多选项」中启用。若 Kodi 退回电视首页，可切回内置播放器。

## 从源码运行

```sh
git clone https://github.com/ink110/living-room-cast.git
cd living-room-cast

# 一键版安装后，按上文步骤加载扩展
./scripts/install-chrome.command

# 或者启动独立窗口版
python3 -B src/main.py
```

路由器过滤组播时，独立窗口版可指定电视的 IPv4 地址。请把示例地址换成电视「网络信息」里显示的地址。该选项使用小米接收器的 49152 端口，指定后会跳过配对和自动唤起。

```sh
CAST_TV_IP=192.168.1.100 python3 -B src/main.py
```

```sh
# 离线测试，不会操作电视。JavaScript 测试需安装 Node.js
python3 -IB -m unittest discover -s tests
node --test tests/*.test.cjs

# 在装有 Xcode Command Line Tools 的 Mac 上构建全部发布包和校验清单
./scripts/package-release.sh
```

### 传输与隐私

一键版只在你主动操作时申请当前标签页的采集权限，通过 Chrome 本机通信接口把数据交给 Mac 助手。安装程序在当前用户目录写入扩展、助手和 Chrome 的本机通信注册文件。独立窗口版的控制页只监听本机回环地址。

两个版本均在 Mac 上用 FFmpeg 编码，电视通过局域网拉取媒体。媒体服务只接受选中电视的 IP，播放前会再次核对设备。停止时只请求停止本次投屏。局域网 HTTP 传输未经加密，请只在可信网络使用。助手不会把电影上传到外部服务器，也不会保存电影文件。播放网站仍会照常联网。可选 APK 下载工具会访问应用分发站点。

### 许可

原创代码使用 [MIT 许可](LICENSE)。Figtree 字体遵循 [SIL Open Font License 1.1](src/OFL.txt)。项目名称和小电视图标用于产品识别。Chrome、FFmpeg、小米电视助手和 Kodi 由各自的发布方提供，未打包在 Mac 应用中。本项目与小米、Google 和 Kodi 基金会无隶属或背书关系。
