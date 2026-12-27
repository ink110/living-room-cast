<p align="center"><img src="docs/app-icon.png" width="126" alt="客厅投屏的小电视图标"></p>
<h1 align="center">客厅投屏</h1>
<p align="center">在 Mac 上打开电影，在小米电视上全屏看。</p>
<p align="center">
  <a href="https://github.com/ink110/living-room-cast/releases/latest/download/LivingRoomCast-macOS.zip"><b>下载 Mac 版</b></a> ·
  <a href="docs/android.md">手机和电视安装包</a> ·
  <a href="https://github.com/ink110/living-room-cast/releases/latest">版本与校验</a>
</p>

![客厅投屏已找到电视，默认勾选独立窗口画面和流畅优先](docs/ready.png)

客厅投屏把 Chrome 电影窗口的画面和电影标签页的声音合在一起，通过家里的局域网发给小米电视。Mac 上可以照常拖进度、切字幕和暂停。电视端优先用内置 DLNA，**平时不用拿手机，也不用打开 Kodi**。

## 开始看电影

### 1 · 准备 Mac 和电视

- 打开小米电视，停在首页。Mac 和电视连接同一个路由器即可，电视可以插网线。
- Mac 需要 [Google Chrome](https://www.google.com/chrome/)、Python 3.9 或更高版本、带 libx264 和 AAC 编码器的 [FFmpeg](https://formulae.brew.sh/formula/ffmpeg)。安装包不含这些依赖。已装 [Homebrew](https://brew.sh/) 的用户可以在终端运行 `brew install python ffmpeg`。
- 下载 [LivingRoomCast-macOS.zip](https://github.com/ink110/living-room-cast/releases/latest/download/LivingRoomCast-macOS.zip)，解压后将「客厅投屏」拖进「应用程序」。安装包适用于 macOS 12 及以上的 Apple 芯片和 Intel Mac。应用使用本地临时签名，未使用 Apple Developer ID 签名，也未经 Apple 公证。若系统阻止启动，可按文末说明从源码运行。

**从 v1.0.0 升级**　先结束投屏，关闭旧的投屏控制页。若访达仍提示「没有响应」，等约 3 分钟让旧服务退出，再用新版替换「应用程序」里的旧版。手机和电视无需重新安装。

### 2 · 先选声音，再选画面

1. 用 Chrome 打开有权播放、允许屏幕共享的电影，把电影标签页拖出，单独放在一个窗口。
2. 打开「客厅投屏」，等到「电视已就绪」。有多台电视时，先选择希望播放的那一台。
3. 点 **选择电影标签页**，选中电影，勾选「共享标签页音频」，点击分享。
4. 回到投屏页，点 **选择电影窗口**。在「窗口」里选同一部电影所在的 Chrome 窗口。如果 macOS 继续提示选择窗口，点电影窗口确认。
5. 在电影播放器里点全屏。保留投屏页，等电视缓冲几秒。换片前点「停止投屏」，再选择下一部。

> [!IMPORTANT]
> 电影窗口里出现的其他内容也会显示在电视上。请只保留电影这一页，不要选择整个屏幕或投屏控制页。观看时尽量让电影窗口保持可见。

![投屏中，控制页显示当前画质和停止按钮](docs/live.png)

<sub>两张截图均使用实际界面和模拟设备状态，不含电影画面或真实设备地址。</sub>

## 为什么要选两次

调试时遇到的现象是声音连续，画面偶尔停一下，接着跳到下一个镜头。对同一段约 181 秒的全屏播放并行采样，两种来源有明显差异。

| Chrome 画面来源 | 超过 90 毫秒的采集间隔 | 最长间隔 |
| --- | ---: | ---: |
| 单个标签页 | 13 次 | 253.0 毫秒 |
| 独立电影窗口 | 0 次 | 72.5 毫秒 |

所以默认用窗口画面，声音只取电影标签页。如果系统让窗口停止更新，支持相应媒体接口的 Chrome 会暂用所选标签页画面，窗口恢复后自动切回。该切换已通过模拟测试。单次实测只反映画面采集间隔，不能代表所有网站、网络和电视的表现。

| 使用情形 | 建议设置 |
| --- | --- |
| 日常看电影 | 保留默认的 720p、60 帧输出和电视内置播放器 |
| 网络和解码能力充足，想要更高清 | 停止投屏，取消「流畅优先」，再以 1080p 投屏 |
| 只愿意共享一个标签页 | 取消「独立窗口画面 + 标签页声音」，只选择一次 |
| 内置播放器无法播放 | 参考 [Kodi 可选安装指南](docs/android.md)，在「更多选项」中改用 Kodi |

60 帧是输出节奏。24 帧片源仍保留原始运动节奏，不做运动插帧。缓冲会带来几秒延迟，适合看电影。

## 小米电视适配

已用 Mac mini 和一台在局域网中报告为 **Xiaomi MediaRenderer** 的小米电视实测。只识别厂商为 `Xiaomi` 且型号为 `Xiaomi MediaRenderer` 的 UPnP 播放器。电视可以改名，网络地址也可以变化。未验证全系列和不同地区的固件。

- **重新打开控制页**　空闲时双击「客厅投屏」，会在 Chrome 打开控制页，复用仍在运行的服务。正在选择电影或投屏时，请回到原来的「客厅投屏」标签页操作，避免打断电影。
- **找不到电视**　先确认电视已开机，路由器允许设备互访，Mac 已允许本地网络访问。点击「重新连接」。如果路由器过滤组播，可从源码指定电视的局域网 IPv4，见下方示例。
- **没有声音**　停止后重新选择电影标签页，检查「共享标签页音频」是否勾选。
- **画面突然停住**　先看 Mac 上原片是否也卡。把电影窗口移回前台、退出最小化，保留 720p。可在投屏页查看最近约 5 秒的采集间隔。
- **黑屏或平台不允许共享**　请使用片方或平台提供的播放方式。本项目不获取视频源地址、会员凭证或解密密钥。
- **Kodi 退回电视首页**　取消「改用 Kodi」，直接使用自带播放器。Kodi 仅作为备选。

## 从源码运行

```sh
git clone https://github.com/ink110/living-room-cast.git
cd living-room-cast
python3 -B src/main.py
```

需要固定地址时，将下面的示例地址换成电视「网络信息」里的 IPv4 地址。此选项使用小米接收器的 49152 端口。

```sh
CAST_TV_IP=192.168.1.100 python3 -B src/main.py
```

```sh
# 离线测试，不会操作电视
python3 -B -m unittest discover -s tests -v
# 在装有 Xcode Command Line Tools 的 Mac 上生成 dist/LivingRoomCast-macOS.zip
./scripts/build-mac.sh
```

### 传输与隐私

Chrome 采集 → 本机 Python 控制页 → FFmpeg 编码 H.264 和 AAC → 电视拉取 MPEG-TS。Kodi 备选模式用内存中的 HLS 分片。控制页只监听本机回环地址，媒体服务只接受选中电视的 IP。播放前会再次核对设备，停止时只请求停止本次投屏。家庭网络中的 HTTP 媒体传输未经加密，请只在可信局域网使用。

控制页不会把电影上传到外部服务器，也不会保存电影文件。播放网站仍会照常联网。可选 APK 下载工具会访问应用分发站点。

### 许可

原创代码使用 [MIT 许可](LICENSE)。Figtree 字体遵循 [SIL Open Font License 1.1](src/OFL.txt)。项目名称和小电视图标用于产品识别。Chrome、FFmpeg、小米电视助手和 Kodi 由各自的发布方提供，未打包在 Mac 应用中。本项目与小米、Google 和 Kodi 基金会无隶属或背书关系。
