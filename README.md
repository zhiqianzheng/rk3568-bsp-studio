# RK3568 BSP 开发 · LubanCat 2N

在野火 LubanCat 2N 上，从 U-Boot、Linux 6.1 和板级设备树开始，做出一台能触屏操作、能联网、能接传感器、也能在板端跑视觉推理的 Linux 设备。当前系统从 eMMC 启动，运行 1024 × 600 的 Qt Quick 桌面 v17。除了触屏，也可以用红外遥控器选择图标、操作页面上的按钮，并听到当前选项的中文名称。

![开发板上的 Qt 主界面](docs/screenshots/home.jpg)

**[外设型号与接线总图](docs/wiring/README.md)** · **[直接打开高清接线图](docs/wiring/项目接线图.png)** · **[板级调试复盘](docs/面试案例)**

## 从上电到应用

| 开发阶段 | 做过的工作 |
|---|---|
| 1 · 启动和存储 | 从参考 SDK 和 Rockchip 公开组件建立交叉构建环境，配置 U-Boot、串口控制台和板级启动参数，验证内核、DTB 和 BusyBox 根文件系统。把板端启动链和 Qt 系统迁到 eMMC，保留 SD 扩展存储。 |
| 2 · 网络、显示和摄像头 | 调试以太网 PHY、链路协商与实际收发，区分 Link Up 和 ARP 可用性。点亮 EK79007 DSI 屏，校正 GT911 触摸方向；接入 OV8858、CSI 和 ISP，处理预览偏色、亮部紫块与显示比例。 |
| 3 · 无线和设备管理 | 配置 Mini PCIe 供电、复位与引脚复用，适配 RTL8852BE 的 Wi-Fi 和蓝牙。Qt 提供 Wi-Fi 连接、热点、网络测试、蓝牙扫描配对、连接状态和设备信息。板端支持 SSH。 |
| 4 · 外设和交互 | 将颜色、温湿度、六轴、霍尔、超声波、NFC、连续旋转舵机和 RGB 灯带接入 Qt。HX1838 接收板支持学习 17 个遥控按键。PN532 刷卡自动上报，可做签到和播报。DP-628 已通过 UART9 打出清晰的文字小票。指纹、北斗、SATA 和手柄也有对应入口，各模块的实测范围见接线复核表。 |
| 5 · 边缘 AI | YOLOv8n 在 RK3568 NPU 上进行目标检测，Qt 展示检测框、中文类别及置信度。手势识别有 HaGRID NPU 路径和 MediaPipe CPU 路径；语音识别使用流式中英双语 Zipformer，支持同一句内混说。另有 AI 生图、壁纸图库和打印入口。 |
| 6 · 音视频与桌面 | 增加触屏中文拼音、时间天气、桌面与开机壁纸、终端、FC 与触屏游戏。落雪音乐和哔哩哔哩从 SD 卡启动，落雪启动中即可返回首页，SD 卡加载和播放会在后台继续。再次打开会回到同一窗口，顶栏音符菜单和任务管理器均可退出落雪。板载扬声器、耳机和蓝牙音箱可切换，共用顶栏音量控制。[红外遥控与菜单播报](#红外遥控与菜单播报) |
| 7 · 语音、远程和系统控制 | Codex 聊天支持持续监听、暂停、文字记录、语音回复和重播；录放硬件统一使用 44.1 kHz，识别输入转换为 16 kHz。手机和电脑浏览器均可通过公网查看板端实时画面、监测外设状态并远程操作 Qt。[查看公网远程管理演示](#公网远程管理)右上角任务管理器可结束应用，电源菜单提供关机、重启和挂起到内存。 |
| 8 · Qt 应用 OTA 升级 | 在「系统工具」检查并安装 Qt 应用更新。板端验证发布签名和文件摘要后重启桌面。若新版启动失败，会自动恢复上一版，也可在页面手动回退。[查看实机演示](#qt-应用-ota) |
| 9 · 启动速度优化 | 提前显示开机壁纸，将网络探测移到后台，按需加载 Qt 工作台，并把 U-Boot 倒计时从 3 秒缩至 1 秒。实板热启动中，电脑收到 Qt 首页首帧从早期的 20.2–20.3 秒缩短到 16.16–16.48 秒，约快 4 秒。[查看优化过程与计时口径](#启动优化全过程) |

### 红外遥控与菜单播报

使用黑色 HX1838 三针接收板，断电后将 `+` 接 J14 物理 17 脚（3.3 V），`−` 接 30 脚（GND），`S` 接 31 脚。手持遥控器自带发射端，套件里单独的透明发射管可留空。在「外设与环境 → 红外遥控」选择屏幕上的键名，点「学习此键」，再对准接收板短按对应键。板上会保存绑定，升级到 v17 后可继续使用。[接线图、供电说明与学习步骤](docs/wiring/接线复核说明.md#hx1838-红外遥控)

| 遥控键 | 桌面 v17 的操作 |
| --- | --- |
| ↑ ↓ ← → | 在首页、分类和功能页上移动金色选中框。打开「图标播报」后，每次移动都会打断上一项的名称，立即读出新选中的图标、按钮或列表项。 |
| OK | 打开选中的图标或操作选中的控件，播报「确认」。例如在「舵机」页选择「点动正转」后短按 OK，舵机转动约 0.3 秒。选「按住正转」后按住 OK 持续转动，松开即停。 |
| `#` | 播报「退出」。先关闭当前弹窗、软键盘或嵌入应用的光标模式，再按可逐级返回。 |
| `0` | 回到主菜单的第一个图标。 |
| `*` | 打开任务管理器。 |

「桌面遥控」和「图标播报」可在红外遥控页分别开关。开启播报后，只有 OK 和 `#` 报按键动作。方向键、数字键和星号省去键名播报，移动到菜单边缘后继续按同一方向也不会重读。

### 启动优化全过程

下表记录了 LubanCat 2N 各阶段的启动耗时。最后一组使用 eMMC 上的 Debian 和 Qt 桌面 v9，U-Boot 等待 1 秒。三次热启动中，**6.65–6.79 秒显示壁纸，16.16–16.48 秒在电脑上看到首页，16.58–16.93 秒已确认能点开应用**。

| 阶段 | Qt 报告就绪 | 电脑收到首页首帧 | 从启动到点开电阻选型台 |
|---|---:|---:|---:|
| 早期两次复位记录 | 第二次 19.9 秒 | **20.2 / 20.3 秒** | 未测 |
| OTA v8，网络操作移出界面线程，U-Boot 等待 3 秒 | 18.60 秒 | 19.01–19.03 秒 | 19.32–19.35 秒 |
| OTA v9，工作台按需创建，U-Boot 等待 3 秒 | 17.82 秒 | 18.28–18.29 秒 | 18.66 秒 |
| OTA v9，U-Boot 等待 1 秒 | **15.68–15.99 秒** | **16.16–16.48 秒** | **16.58–16.93 秒** |

早期两次记录从系统复位起算，v8 起统一从串口第一条 DDR 日志起算。各列均为累计耗时。首帧包含画面传回电脑的时间，最后一列还包含发送点击和收到新页面的时间。早期与 v9 最后一组的首帧差约 4 秒，属于跨版本近似比较。该组三次测试包括一次 Qt 电源菜单重启和两次 U-Boot 控制台复位，物理断电冷启动尚未单独计时。

**1. 建立基线，提前显示壁纸。** 最早一次从 TF 卡加载内核和 Debian Qt 文件系统，BusyBox 根文件系统在 eMMC。后来将启动链和 Qt 系统迁至 eMMC。早期两次测试分别在 20.2、20.3 秒收到首页，在 22.8、23.5 秒取得 Wi-Fi IP。为缩短黑屏时间，在 Linux 接管 MIPI 屏、挂载 Qt 文件系统后直接把启动壁纸写入帧缓冲。该阶段一次复测中，壁纸从 12.7 秒提前到 8.6 秒，当时版本的首页为 16.2 秒。后续桌面增加了应用，以下各项改动分别与同时期版本对照。

**2. 让刚出现的首页能响应点击。** Wi-Fi 取得 IP 时，远程服务曾在 Qt 主线程反查主机名，实板一次查询耗时 10.02 秒，期间点击事件积压。v8 将网络状态探测、局域网服务启动和二维码生成移到后台。两次重启中都能在 DHCP 完成前点开电阻选型台。10.02 秒是一次阻塞的耗时，不能直接计入每次开机的提速。

**3. 缩短完整 Qt 桌面的加载时间。** 串口分段计时显示，加载 Home.qml 用了约 3.20 秒，三次遍历 Qt 对象树合计约 0.54 秒。v9 将安装找平验收、电阻选型台和工序节拍台改为首次打开时创建，并直接引用摄像头、播放器及游戏对象。在相同的 3 秒引导等待下，Qt 就绪从 18.60 秒降至 17.82 秒。返回工作台后仍保留计算结果，实板也检查了外设总览数据和 NFC 后台监听。

**4. 验证十秒目标。** 在独立实验中，首次点应用时同步创建键盘，让这次点击耗时升至 0.93 秒。改为异步加载后，首次点击耗时约 0.31 秒，从启动到页面打开为 17.95 秒。另一个仅保留首页和电阻选型台的原型，两次在 12.80–12.92 秒显示首页，13.22–13.32 秒完成分压计算和帧缓冲画面校验。两项实验都保留了 3 秒引导等待。发布版继续提供完整桌面，十秒内可操作的目标仍未达到。

**5. 将 eMMC 的 U-Boot 等待缩至 1 秒。** 旧引导曾停在维护提示符，手动执行 `boot` 后正常进入 Qt。新版要求在 1 秒窗口内收到完整的 `rkstop` 才中断自动启动。串口使用 1500000 波特率、8N1，无需回车。实板分别验证了正常启动、发送 Ctrl+C 和错拼字符串后继续启动，以及发送完整字符串后进入维护控制台。更新前备份整个 8 MiB 引导分区，写入后逐字节校验主副本和分区其余内容，第二份引导副本保留原版。

使用相同的 v9 桌面，缩短倒计时后，U-Boot 打印 `Starting kernel` 从 4.79 秒提前到 2.79–2.84 秒，壁纸从 8.62–8.70 秒提前到 6.65–6.79 秒。三次重启均进入 Qt，并在应用中验证了分压计算输出 3.002 V。

「系统工具 → 日期与时间」提供联网校时，北京时间用于显示，校准后尝试写入硬件时钟。

### 工作间环境值守

在「外设与环境 → 环境值守」查看监测面板。板子开机后每 30 秒从 DHT11 采样一次，返回首页后继续记录。面板显示最近 24 小时的温湿度范围、趋势以及成功和总采样数，支持导出带本地时间的 CSV。记录保存在 eMMC 的 `/opt/edge-ai/environment-watch/`，保留 30 天采样和 90 天已结束事件。

值班时可选「工作间」或「干燥柜观察」。这是两个可切换的观察范围。连续三次超限或读取失败后生成事件；回到恢复范围连续两次才结案。首页提示持续异常，交接班可逐条确认已阅。超过 90 秒没有采样会单列记录中断，让交接人知道哪些时段缺少数据。

![值守面板实机画面，包含温湿度、采样统计和方案变更记录](docs/screenshots/environment-watch.jpg)

### 板端截图

点击截图可查看原图。Codex 和终端的截图使用开发板上的 Qt 组件在独立会话中渲染。AI 生图截图来自正在运行的板端桌面。

| 外设与环境 | OV8858 实拍 · YOLOv8n 板端 NPU 实时检测 |
|---|---|
| ![外设菜单](docs/screenshots/peripherals.jpg) | ![实时摄像头画面中的人物与键盘检测](docs/screenshots/ai.jpg) |
| 落雪音乐 · 正在播放《慌啥子嘛（赵本山版）》 | 星际突围 · 触屏街机实录 |
| ![落雪音乐播放《慌啥子嘛（赵本山版）》](docs/screenshots/music.jpg) | ![拖动飞船穿过弹幕，自动开火击破敌机](docs/screenshots/games.gif) |
| 任务管理器 | 电源操作 |
| ![任务管理器](docs/screenshots/tasks.jpg) | ![电源菜单](docs/screenshots/power.jpg) |

### Codex 对话与板端终端

板端 Codex、AI 生图听写及「AI 模型 → 语音识别」共用中英双语识别。重新部署时取 [sherpa-onnx 官方模型包](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-streaming-zipformer-small-bilingual-zh-en-2023-02-16.tar.bz2) 根目录的 INT8 encoder、普通 decoder、INT8 joiner 和 tokens.txt，依次存为 `encoder.onnx`、`decoder.onnx`、`joiner.onnx`、`tokens.txt`。板端目录为 `/opt/edge-ai/mandarin-tts/zh-en/`，该目录的 `runtime/` 使用 Debian ARM64 Python 3.11 对应的 sherpa-onnx 与 sherpa-onnx-core 1.12.26、NumPy 1.26.4。电脑加速服务使用相同模型，放在 `~/.local/share/rk3568-voice/models/zh-en/`。

| Codex 语音页 · 中文问答 | Qt 终端 · 查看内核、Debian 版本和当前用户 |
|---|---|
| ![Codex 解释 RK3568 的 CPU 和 NPU 分工](docs/screenshots/codex.png) | ![板端终端实际执行 uname、cat 和 whoami](docs/screenshots/terminal.png) |

点击任意页面顶栏的麦克风即可打开 Codex。点「后台继续」，或从 Codex 主页返回桌面，保留当前会话和监听状态。点「结束对话」会停止监听并退出会话进程。

| 语音模式 | Codex 正在朗读时 | 说完如何发送 |
|---|---|---|
| 免提 | 轻点耳机线控键，松开后接着说 | 停顿后自动发送 |
| 耳麦线控 | 轻点耳机线控键，松开后接着说 | 再点一次线控键 |

免提会检测连续人声。等待回复和朗读期间会暂停接收免提输入，播完后自动恢复。板端已用模拟按键事件验证两种模式的打断和松键处理。

语音和文字共用同一对话入口。问“现在温湿度多少”，Codex 会向 Qt 请求 DHT11 实测值。也可以查询内存、内核、网络和外设状态，或联网查询天气及近期新闻。

在同一页说“把灯带设成蓝色”“舵机反转两秒”或“换一张桌面壁纸”，会调用触屏界面使用的外设控制器。也支持后台落雪点歌。其他系统和驱动操作可由 Codex 提出 Linux 命令，从板屏的「Codex 管理员语音」或顶栏麦克风开启会话后，命令以 root 执行，退出码和输出会交回对话。返回首页后授权随会话保留；关闭管理员模式、结束会话或重启会清除授权。

### AI 生图

从首页打开「AI 生图」，可以输入文字、按住「按住描述」说出想画的内容，或直接点「随机生成」。下图是实机点击「随机生成」后的结果。程序使用独立配置的 `gpt-image-2.5` 生成「雨后的小巷，电影摄影，蓝紫色暮光」，右侧显示预览。已在壁纸库中读回这张 1024 × 600 的 JPEG，可从系统设置将它设为桌面或开机壁纸。

![实机随机生成的雨后小巷，页面显示已加入壁纸库](docs/screenshots/image-studio-live.jpg)

点击预览旁的「打印此图」可将当前图片发送到 DP-628。实测生成的《熊猫抱竹》能出纸，但纸面仍偏淡、局部缺失，待更换电源后用同一张图复测。

生图服务地址、模型和密钥由板上的 `/home/boardterm/.config/rk-image-studio/provider.json` 单独配置。程序会先检查壁纸库能否写入，再发送生成请求。页面会提示配置读取失败、服务返回的 HTTP 状态码、图片数据异常或存储错误，方便定位失败环节。

## 公网远程管理

开发板与开发电脑保持在线、管理链路连通时，可以在外地用手机或电脑管理板子。打开板端「系统工具 → 远程控制」，取得公网地址和访问码。在浏览器中打开该地址并输入访问码，即可看到当前 Qt 画面。手机可通过 5G 访问，电脑也可从其他网络接入。公网 HTTPS 请求经开发电脑的 Tailscale Funnel 转发到板子。

点击「外设总览」可监测传感器读数，顶栏可查看网络连接和 IP 地址。用手机触摸或电脑鼠标点击即可操作板端界面。终端与 Codex 管理员语音页面仅在板端显示。

| 电脑浏览器访问 Qt 桌面 | 手机通过 5G 访问同一块板子 |
| --- | --- |
| [![电脑浏览器已连接，画面显示 Qt 首页与网络状态](docs/screenshots/remote-desktop-browser.png)](docs/screenshots/remote-desktop-browser.png) | <a href="docs/screenshots/remote-mobile-5g.jpg"><img src="docs/screenshots/remote-mobile-5g.jpg" width="250" alt="手机浏览器已连接，顶部状态栏显示 5G"></a> |

## Qt 应用 OTA

在 **系统工具 → 应用 OTA 升级** 点击「检查更新」。开发电脑提供签名升级包，板子验证签名和文件摘要后即可安装。点击「安装并重启桌面」前请先保存当前操作。需要撤销时，在同一页点击「恢复上一版」。

| 系统工具中的 OTA 入口 | 板端检查更新结果 |
| --- | --- |
| ![系统工具页中的应用 OTA 升级图标](docs/screenshots/ota-entry.jpg) | ![Qt 桌面应用版本 3，显示当前已是最新版本，并提供恢复上一版按钮](docs/screenshots/ota-status.jpg) |

真机已完成版本 1 → 2、回退到 1，再逐版升级到 3。本功能更新 Qt 启动器顶层的 Python 和 QML 文件。新版桌面启动失败或 60 秒内未就绪会自动恢复上一版。故障测试覆盖坏签名、文件损坏、新版进程启动失败和模拟中断恢复。[OTA 使用说明](bsp-bringup/qt-launcher/OTA.md)

板上现已运行 v17。从 v16 升级时，先将按钮语音包 `control-voice.zip` 安装到板上的 `/opt/qt-launcher/`，再安装签名更新。制作新镜像时还需装入图标、外设和刷卡的语音资源。[v17 按钮语音包](bsp-bringup/qt-launcher/OTA.md#桌面-v17-的页面操作) · [基础播报资源](bsp-bringup/qt-launcher/OTA.md#桌面-v15-的播报资源)

## 首页外设总览

点击首页「外设总览」即可同时查看 18 项传感器、执行器和接口状态。有实时数据或连接的外设优先显示，其次是可用的控制接口，暂无数据的设备排在末尾。短暂超时会立即更新状态，持续 5 秒才调整顺序。上下滑动可查看全部卡片。

![板端实时录屏：颜色、六轴与霍尔读数持续刷新，RGB 灯带设为绿色](docs/screenshots/overview.gif)

[查看 1024 × 600 静态原图](docs/screenshots/overview.jpg)。录制时灯带设为绿色，控制值为 R=0、G=255、B=0，亮度 12%。上方状态栏显示 Wi-Fi 名称、网络接口与 IP 地址、音量入口和板端时间。

## 外设验收与示例图

点击图片可查看原图。物理脚号、供电和信号方向见[型号与接线表](docs/wiring/README.md)。

| | |
|---|---|
| **AS608 光学指纹**<br>![AS608 光学指纹](docs/screenshots/hardware/as608.jpg)<br>UART3 录入成功，模块报告已录入 2 个模板，容量 300 个。 | **PN532 NFC**<br>![PN532 NFC](docs/screenshots/hardware/nfc.jpg)<br>刷卡自动签到，页面显示当天状态与三条带时间的签到记录。 |
| **TCS34725 颜色**<br>![TCS34725 颜色](docs/screenshots/hardware/color.png)<br>历史实测的红、绿、蓝通道原始计数。 | **DHT11 温湿度**<br>![DHT11 温湿度](docs/screenshots/hardware/dht11.jpg)<br>采样时为 24.4 °C、43% RH。 |
| **六轴惯性模块 MPU-6500**<br>![六轴惯性模块 MPU-6500](docs/screenshots/hardware/imu.jpg)<br>从地址 0x68，显示三轴加速度、角速度和芯片温度。 | **HC-SR04 超声波**<br>![HC-SR04 超声波](docs/screenshots/hardware/ultra.jpg)<br>本次画面中的实测距离为 12.2 cm。 |
| **3144E 霍尔开关**<br>![3144E 霍尔开关](docs/screenshots/hardware/hall.jpg)<br>D0 使用 3.3 V 上拉后，实板静置 4 分钟计数为 0。用耳机盒磁吸处触发后，Qt 记录到 5 个脉冲。 | **360° 连续旋转舵机**<br>![舵机控制页，遥控选中框停在「点动反转」](docs/screenshots/hardware/servo.jpg)<br>方向键选择正反转、停止或持续转动。点动约 0.3 秒，持续转动时松开 OK 即停。 |
| **HJ-RGB 三线灯带**<br>![HJ-RGB 三线灯带](docs/screenshots/hardware/strip.jpg)<br>10 颗灯珠，支持颜色校准、末珠测试和动态灯效。 | **4014 腔体扬声器**<br>![4014 腔体扬声器](docs/screenshots/hardware/speaker.jpg)<br>从 J16 输出，可在 Qt 播放或停止测试音。 |
| **EK79007 屏幕与 GT911 触控**<br>![EK79007 屏幕与 GT911 触控](docs/screenshots/hardware/display.jpg)<br>1024 × 600 触屏桌面的亮度调节页。 | **OV8858 摄像头**<br>![OV8858 摄像头](docs/screenshots/hardware/camera.jpg)<br>从 MIPI CSI 实时预览中裁取的一帧局部。 |
| **RTL8852BE · Wi-Fi**<br>![RTL8852BE · Wi-Fi](docs/screenshots/hardware/wifi.jpg)<br>附近网络与当前连接显示同一热点，HTTPS 公网测试通过。 | **RTL8852BE · 蓝牙**<br>![RTL8852BE · 蓝牙](docs/screenshots/hardware/bt.jpg)<br>扫描附近设备时，Douyin 音箱显示「已连接」。 |

PN532 读卡成功、AS608 指纹匹配成功时，当前 Qt 页面会显示一秒绿色对勾，并用普通话播报。已登记卡片可复用本机缓存的姓名播报，新卡和指纹使用预录短句。重复刷卡会提示当天已签到。

### 扩展接口页面

| | |
|---|---|
| **AT6668B 北斗**<br>![AT6668B 北斗](docs/screenshots/hardware/gnss.jpg)<br>UART8 接收 NMEA，页面提供卫星数和定位字段。 | **DP-628 热敏打印机**<br>![Qt 显示 UART9 已检测到纸张，打印机已确认测试小票完成](docs/screenshots/hardware/printer.jpg)<br>实机通过 TTL 串口检测纸张、打印测试小票并收到完成回执，纸面文字清晰。 |
| **2.4 GHz USB 手柄**<br>![2.4 GHz USB 手柄](docs/screenshots/hardware/gamepad.jpg)<br>查看 USB 接收器及手柄输入。 | **SATA SSD**<br>![SATA SSD](docs/screenshots/hardware/sata.jpg)<br>显示 SATA 链路及硬盘接入状态。 |

按接线图给打印机独立供电，J14 的 21 脚接打印机 TTL RX，24 脚接 TTL TX，6 脚接公共地。打开「外设与环境 → 热敏打印机」，选择 TTL UART9、9600 波特。页面显示「有纸」后，点「打印测试小票」或「打印系统信息」。[查看五针 TTL 接线图与引脚说明](docs/wiring/接线复核说明.md#dp-628-五针-ttl-接线)

## 系统和源码

启动路径为 **BootROM → Rockchip loader → U-Boot → Linux + DTB → 外层根文件系统的 qt-init → Debian 12 ARM64 → Qt Quick**。PID 1 挂载 eMMC 上的 Debian ext4 镜像，再为 Qt 建立独立挂载命名空间。桌面使用 Linux framebuffer；需要 X11 的桌面应用通过独立会话嵌入 Qt。

| 目录 | 内容 |
|---|---|
| [bsp](bsp) 与 [configs](configs) | 相对固定上游版本的 U-Boot、Linux 源码覆盖层，板级设备树、PHY、ISP、IIO、rtw89 和构建配置 |
| [qt-launcher](bsp-bringup/qt-launcher) | QML 页面、Python 控制器、板端启动和音频脚本、硬件看门狗、中文输入资源和游戏 |
| [edge-ai](bsp-bringup/edge-ai) | 采集、模型转换与推理入口，RKNN Model Zoo 的项目修改 |
| [qt-remote-web](bsp-bringup/qt-remote-web) | 浏览器界面、鉴权网关、画面与触摸事件传输 |
| [board-test/tools](bsp-bringup/board-test/tools) | 帧缓冲测试图、V4L2 采集校验和曝光调试工具 |
| [外设文档](docs/wiring) | 模块型号、物理脚号、电平转换、接线图及绘图源码 |

## 还原源码与构建

在装有 Git、curl、tar、sha256sum 和 AArch64 交叉工具链的 Linux 主机执行。脚本校验归档，将项目变更叠加到对应的上游版本。默认写入新建的 `work/`；也支持通过 `ARCHIVE_DIR` 指定已有的三个源码归档。

```sh
./scripts/prepare-sources.sh
export ARCH=arm64 CROSS_COMPILE=aarch64-none-linux-gnu-
mkdir -p work/kernel-out
cp configs/linux.config work/kernel-out/.config
make -C work/kernel O="$PWD/work/kernel-out" olddefconfig
make -C work/kernel O="$PWD/work/kernel-out" -j"$(nproc)" Image rockchip/rk3568-company-dsi0-csi0-edge-ai.dtb
make -C work/u-boot rk3568_company_bringup_defconfig
```

板端 AI 示例基于 `airockchip/rknn_model_zoo` 的提交 `837db8e992815ff8647eadb709f07067f4bc3a71`，在该版本应用 [Model Zoo 补丁](bsp-bringup/edge-ai/model-zoo.patch)。Qt 运行环境需要 Debian ARM64、PyQt5/Qt Quick、QMLTermWidget、音频工具及各应用对应的板端运行库。通常把启动器放在 `/opt/qt-launcher`，AI 工具与模型放在 `/opt/edge-ai`。各组件启动顺序见 [qt-init](bsp-bringup/qt-launcher/qt-init) 和 [start.sh](bsp-bringup/qt-launcher/start.sh)。

此仓库发布项目代码与配置。完整可烧录镜像、SD 卡应用安装包、模型权重和单机账户数据需另行准备。云端对话和生图分别读取自己的凭据；使用者需配置自己的服务。项目保留各上游组件的许可文件及源码声明。
