# RK3568 Qt 应用 OTA

## 在开发板上使用

打开 **系统工具 → 应用 OTA 升级**。点击 **检查更新**，看到目标版本后点 **安装并重启桌面**。先保存正在进行的操作。安装会关闭当前 Qt 会话并重启桌面，通常无需重启整块板。进入升级页可看到当前版本，**恢复上一版** 可撤销最近一次升级。若落后多个增量版本，每次安装完成后再次检查。

## 在开发电脑发布版本

开发电脑通过管理地址 172.27.64.1:8792 提供文件。检查更新时保持电脑开机，管理链路连通。服务由用户级 systemd 管理，可用 `systemctl --user status rk3568-ota` 查看。发布前在本目录编辑并验证要更新的文件。例如，在当前发布版本为 3 时执行：

```sh
./ota-publish 3 4 Home.qml
```

第一个数字是基础版本，第二个是递增的新版本，其后列出本次改动的所有应用文件。支持启动器顶层的 Python 和 QML 文件，可新增文件。将有关联的后端和页面放在同一个包中。当前发布工具只管理这个应用目录，暂不分发内核、DTB、整套 rootfs、子目录资源、系统依赖或升级器自身。

服务目录是 `~/.local/share/rk3568-ota/releases/`，每版的文件和各基础版本的签名清单都要保留。开发电脑私钥在 `~/.config/rk3568-ota/signing.pem`，应单独备份。设备持有对应公钥 `ota-public.pem`。重新部署开发机服务时安装本目录的 `rk3568-ota.service` 到用户 systemd 目录并启用，恢复发布目录和原私钥。新制根文件系统需同时安装启动脚本、OTA 后端、Qt 入口、公钥、源地址文件和与该源码匹配的 `ota-baseline`。板子需要 Python 3、PyQt5 和 openssl。

## 桌面 v15 的播报资源

制作系统镜像或给另一块板升级时，将本目录的 `recognition-audio/`、`sensor-voice.zip` 与 Qt 程序一同安装到 `/opt/qt-launcher/`。将本版 `mandarin-tts.c` 编译得到的 ARM64 程序安装到 `/opt/edge-ai/mandarin-tts/bin/mandarin-tts`。它接受可选的第二个参数指定发音词典。

在系统镜像的暂存目录生成 `announcement-lexicon.txt`，与 `bin/` 同级。下面的命令在启动器源码目录执行，`TTS_DIR` 指向镜像内的 `opt/edge-ai/mandarin-tts`。打包时一并更新该目录的 `SHA256SUMS`。

```sh
python3 speech_onset.py "$TTS_DIR/vits-piper-zh_CN-xiao_ya-medium-int8/lexicon.txt" "$TTS_DIR/announcement-lexicon.txt"
```

补充词典用四个无声音素给每句语音留出起音时间。Qt 会重新合成旧版缓存中的姓名提示，签到数据继续沿用。开发机可以用 `tools/build_sensor_voice.py` 重新生成外设语音库，用 `tools/build_feedback_voice.py` 重新生成遥控和刷卡等固定提示。

在 LubanCat 2N 的 v15 桌面上，现场试听确认「播报系统」的「现在是」和遥控按键的「数字一」都能从首字听清。另用测试姓名在板上验证了 NFC 首次合成和再次调用缓存的播报路径。

## 桌面 v16 的图标播报

给 v15 的板子升级时，先把 `recognition-audio/focus-*.wav` 和 `recognition-audio/ir-退出.wav` 安装到板上的 `/opt/qt-launcher/recognition-audio/`。随后的签名更新包含 `Home.qml`、`DesktopMenu.qml`、`InfraredPanel.qml` 和 `announcements.py`。保留既有的「确认」录音。新增桌面图标时，`tools/build_feedback_voice.py` 会从 `Home.qml` 读取标题生成对应录音。

## 桌面 v17 的页面操作

将 `control-voice.zip` 放到板上的 `/opt/qt-launcher/`，随后安装 v17 签名更新。语音包提供常用菜单和按钮的普通话录音。板上的 `espeak-ng` 即时朗读新出现的设备名称等动态文字。开发机上可以运行 `python3 tools/build_feedback_voice.py MODEL_DIR control-voice.zip --controls` 重新生成按钮语音包。

Qt 页面通过 `remoteLabel` 声明可选控件。普通按钮沿用 `tapped()`，按住类控件实现 `remoteBegin()` 和 `remoteEnd(cancelled)`。方向键按屏幕位置移动金框，OK 操作选中的按钮。播放器在新的焦点到来时清空旧声音，冷启动和连续播报继续使用扬声器起音保护。

## 失败恢复

板端先验证 RSA/SHA-256 清单签名和目标，再校验全部文件 SHA-256。下载失败时继续运行当前桌面。切换前备份涉及的文件并写入恢复标记，状态保存在 eMMC 的 `/var/lib/rk3568-qt-ota/`。新版须加载主窗口并在 Qt 事件循环中发出启动确认。如果试运行退出、60 秒内无确认，或下次启动发现未完成的试运行，启动器恢复上版文件。启动确认只覆盖桌面就绪，各业务功能仍需在发布前验证。每次仅保留一份回退备份。

故障测试可在本目录运行 `python3 -m unittest -v test_ota_recovery`，使用临时目录模拟坏签名、内容损坏、程序启动异常和未完成的升级恢复。
