# 小米电视助手和 Kodi

**电视能直接投屏就可以跳过这一步。** 默认由电视自带的 DLNA 播放器接收，手机只在需要给电视安装 Kodi 时用一次。

| 安卓手机 | 小米电视 |
| --- | --- |
| <img src="phone-qr.png" width="164" alt="扫码打开 360 手机助手的小米电视助手下载页"> | <img src="tv-qr.png" width="164" alt="扫码下载 Kodi 官方 ARMv7 安装包"> |
| **小米电视助手 2.7.6** · [360 手机助手](https://m.app.so.com/detail/index?id=2600047) · [腾讯应用宝](https://sj.qq.com/appdetail/com.xiaomi.mitv.phone.tvassistant) | **Kodi 21.3 Omega** · [官方 ARMv7 APK](https://mirrors.kodi.tv/releases/android/arm/kodi-21.3-Omega-armeabi-v7a.apk) · [官方校验页](https://mirrors.kodi.tv/releases/android/arm/kodi-21.3-Omega-armeabi-v7a.apk?mirrorlist=) |
| 装到兼容安卓 APK 的手机上，用来把文件传给电视。 | 在手机上下载后传给电视，安装在电视上。 |

手机二维码打开应用详情页，可选择普通下载。商店更新后可能提供不同版本。电视二维码对应实测的 32 位 ARMv7 包，不能保证适配所有机型。需要其他架构或更新版本请查看 [Kodi 官方 Android 下载页](https://kodi.tv/download/android/)。

## 在 Mac 上一次下载两个原版 APK

从 [GitHub Release](https://github.com/ink110/living-room-cast/releases/latest/download/Android-Downloads.zip) 下载并解压，双击 `download-apks.command`。脚本需要 macOS 的 `/usr/bin/python3` 和系统证书。它通过 HTTPS 从应用宝和 Kodi 镜像下载、核对文件大小和 SHA-256，保存到「下载」中的「客厅投屏-安装包」，不会自动安装。也可从仓库根目录运行下面的命令。

```sh
./scripts/download-apks.command
```

若下载站点更换地址，使用上面的商店或官方入口。请勿把错误网页改名成 APK。按 [Kodi 发行政策](https://kodi.wiki/view/Official:Distribution_Policy) 优先链接官方安装包。仓库及 Release 中只提供下载工具、入口和校验值，两个应用均由各自的发布方提供。

## 没有 U 盘时怎么装到电视上

1. 手机与小米电视接入同一局域网。在安卓手机安装「小米电视助手」，打开并选择电视，按电视提示确认连接。
2. 将 Kodi APK 下载或传到手机上。打开小米电视助手，找「应用管理」或「安装本地应用」之类的入口。不同版本的名称可能不同。
3. 选刚才的 Kodi APK，发送到电视，在电视上确认安装。若系统限制此功能，可查阅 [Kodi 的 Android 安装说明](https://kodi.wiki/view/HOW-TO:Install_Kodi_for_Android)。
4. 在电视上打开 Kodi，进入 **设置 → Services → UPnP / DLNA**。打开 **Enable UPnP support** 和 **Allow remote control via UPnP**。按返回键回到 Kodi 首页，并保持 Kodi 打开。无需共享媒体库。[官方选项说明](https://kodi.wiki/view/Settings/Services/UPnP_DLNA)
5. 在 Mac 上打开「客厅投屏」，展开「更多选项」，勾选「改用 Kodi」。接着选择电影标签页和独立窗口。只连接同一台小米电视上的 Kodi。

## 版本核对

手机端的包名为 `com.xiaomi.mitv.phone.tvassistant`。以下指纹只对应这两份测试过的文件。用其他版本时请按发布方公布的信息核对。

| 安装包 | 字节数 | SHA-256 |
| --- | ---: | --- |
| 小米电视助手 2.7.6 | 14,274,163 | `377b6f7cba8c8f9bcda712d36bbbcbfa4c868bff94ba8484b8afb1490684f92d` |
| Kodi 21.3 ARMv7 | 67,832,726 | `12d75e895649f68f217e42c2d881a94fd3177d7b9a7937825852aed545520cc8` |
