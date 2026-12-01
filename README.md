# RK3568 BSP Studio · LubanCat 2N

基于 **野火 LubanCat 2N（RK3568，V3R0）** 从零搭建的嵌入式 Linux BSP 与触屏智能终端系统。项目完整打通 **BootROM → U-Boot → Linux 6.1 + 设备树 → BusyBox 外层引导 → Debian 12 ARM64 → 1024 × 600 Qt Quick 桌面** 全栈链路，并集成 **C++ 零拷贝硬件视觉管线（V4L2 DMA-BUF → RGA2 → RKNN + MPP H.264）、18 路硬件外设、中英双语流式语音助手、红外遥控与语音播报、公网远程桌面管理及签名应用 OTA 回退**。

[零拷贝视觉管线](#1-c-零拷贝硬件视觉管线v4l2-dma-buf--rga2--rknn--mpp-h264) · [功能演示](#核心功能展示) · [硬件与接线](#硬件适配与外设清单) · [启动优化](#启动速度优化) · [调试复盘](#工程调试复盘) · [架构与构建](#系统架构与源码构建) · [高清接线总图](docs/wiring/项目接线图.png)

![LubanCat 2N 上的 1024 × 600 Qt Quick 触屏桌面首页](docs/screenshots/home.jpg)

---

## 核心特性一览

| 维度 | 核心能力 |
| --- | --- |
| **底层 BSP 与启动链** | 从公开组件构建 U-Boot、Linux 6.1 与板级设备树（已使能 RGA2、MPP VPU `rkvenc`/`vepu`/`vdpu`/`rkvdec` 与 RKNPU）；eMMC 启动，支持 `rkstop` 1 秒串口恢复与帧缓冲提前亮壁纸，实板热启动首页首帧 **16.16–16.48 秒**。 |
| **零拷贝硬件视觉与 AI** | 自研 C++ 零拷贝视觉管线（`V4L2 DMA-BUF → RGA2 → RKNN + MPP H.264`）：1280×960 实时检测 **15.0 FPS / 37.8 ms**，整机 CPU 从 **47.9% 降至 19.2%**，自带 **30 秒内存 H.264 环形缓冲 → SD 卡 MP4 取证**、**RTSP `:8554`** 与 **浏览器 MSE `:8555`** 直播流；另支持 HaGRID/MediaPipe 手势与 AI 生图。 |
| **18 路外设与环境值守** | 首页「外设总览」同屏刷新 18 项外设状态；涵盖温湿度、颜色、六轴、霍尔、超声波、指纹、NFC、舵机、RGB 灯带、热敏打印、扬声器、Wi-Fi/蓝牙等，内置 24 小时环境值守与异常交班记录。 |
| **多模态交互** | 支持触屏拼音、**HX1838 红外遥控 17 键学习 + 即时中文播报**，以及 **Codex 中英双语流式语音助手**（支持查传感器、控外设、后台点歌与板端授权 root 命令执行）。 |
| **公网远程与签名 OTA** | 手机 5G / 电脑浏览器通过公网 HTTPS 远程查看画面、监测外设与触控操作；Qt 应用支持 **RSA/SHA-256 签名 OTA 升级**，启动失败或 60 秒未就绪自动回退上一版。 |
| **桌面应用与工作台** | 内置本地终端、落雪音乐、哔哩哔哩（SD 卡异步启动与 X11 嵌入）、触屏/FC 游戏，以及安装找平验收、电阻选型台、工序节拍台等工作台工具。 |

---

## 核心功能展示

> 以下保留主要功能的实机画面与录屏（点击图片可查看原图）；各单模块外设子页面及逐针实测详情见 [外设型号与接线表](docs/wiring/README.md) 和 [接线复核说明](docs/wiring/接线复核说明.md)。

### 1. C++ 零拷贝硬件视觉管线（V4L2 DMA-BUF → RGA2 → RKNN + MPP H.264）

针对旧版 Python/管道/磁盘 JPEG 路径 CPU 占用高、单帧延迟 118 ms 且无法同时录流的问题，在设备树启用 RK3568 片上 **RGA2 2D 引擎** 与 **MPP VPU 硬编解码器**（并解决内置 RGA 驱动因 `RK3568_PD_RGA` 延迟探测导致的初始化竞态），在 [bsp-bringup/vision-pipeline/](bsp-bringup/vision-pipeline) 用 C++ 实现了多路分发的零拷贝硬件视觉管线，并在 Qt「视觉与 AI → 硬件视觉管线」提供独立控制与实时遥测页面：

```text
OV8858 + RKISP (1280×960 NV12, VIDIOC_EXPBUF 导出 4×DMA-BUF fd)
   ├─▶ [零拷贝] RGA2 (improcess) ─▶ RKNN 双缓冲 DRM-GEM DMA-BUF fd ─▶ 异步 YOLOv8n NPU 推理 (rknn_set_io_mem)
   ├─▶ [零拷贝] MPP rkvenc (EXT_DMA) ─▶ 1280×960 H.264 High@L3.1 硬件编码
   │      ├─▶ 30 秒内存 H.264 环形缓冲 ─▶ 手动/AI 自动触发 ─▶ 自研 ISO BMFF MP4 封装写 SD 卡
   │      ├─▶ 内置 RTSP 服务器 (TCP/UDP RFC 6184 H.264 RTP, :8554)
   │      └─▶ 内置 HTTP fMP4 (MSE) 浏览器实时流与 Web 控制台 (:8555)
   └─▶ RGA2 (NV12 → 640×480 BGRA8888 CMA) ─▶ 双缓冲共享内存 (/dev/shm) ─▶ Qt VisionShmPreview
```

![Qt 硬件视觉管线实机运行画面：1280×960 15.0 FPS、NPU 39.0 ms、RGA2 2.69 ms、MPP H.264 8.04 ms，并完成 SD 卡 2.0 MB MP4 存盘（写入 44 ms）](docs/screenshots/vision-pipeline.jpg)

#### 实板同条件 10 秒改造前后对比（完整记录见 [BENCHMARK_REPORT.md](bsp-bringup/vision-pipeline/BENCHMARK_REPORT.md)）

| 对比指标 | 改造前（Python + `camera-frames` + `rknn_yolov8_demo`） | 改造后（C++ V4L2 DMA-BUF → RGA2 → RKNN + MPP H.264） | 实测变化 |
| --- | --- | --- | --- |
| **整机 4 核 CPU 占用** | **47.9%** | **19.2%** | **降低 59.9%**（绝对降 28.7%） |
| **后端采集/预处理/AI/硬编 CPU**（单核=100%） | **93.2%**（46.2% + 47.0%） | **16.6%**（单进程全包） | **降低 82.2%（5.6× 降载）** |
| **Qt `main.py` 主进程 CPU**（单核=100%） | **91.8%** | **52.7%** | **降低 42.6%** |
| **AI 单帧端到端延迟** | **117–119 ms** | **37.83 ms** 推理 + **2.72 ms** RGA2 = **40.55 ms** | **延迟降低 65.6%（快 2.91×）** |
| **实测 AI 检测帧率 / 分辨率** | ~6–7 FPS @ 640×480 | **14.99 FPS @ 1280×960 HD**（与相机 1:1 零丢帧） | **吞吐 >2.1×、像素量 4×** |
| **MPP H.264 硬编 / 环形缓冲 / 推流** | 无 | **8.04 ms/帧（1.21 Mbps）· 30s 缓冲（4.3 MB）· 44 ms 写 SD 卡 MP4 · RTSP `:8554` / MSE `:8555`** | **新增工业级闭环能力** |

> 经主机 `ffprobe` 实测校验：SD 卡取证录像 `clip_20261202_051617_manual.mp4` 为标准 `mp4 / h264 High / 1280×960 / 209 帧 / 13.93 s / 15.00 fps`；内网 `rtsp://172.27.64.2:8554/live`、局域网/公网 HTTPS `/rk3568/vision/stream.mp4` 均通过实时拉流校验。目前 **「摄像头」**（关闭 NPU 时整机 4 核 CPU 仅 **9.6%**）、**「AI 模型 → Object detection 实时摄像头」**（NPU 37.2 ms / 15.0 FPS）与 **「硬件视觉管线」** 三大页面均已统一接入本零拷贝管线。

---

### 2. 边缘视觉推理与板端 AI 生图

- **NPU 目标检测**：接通 OV8858 MIPI CSI 与 ISP（校正预览偏色、亮部紫块与画面比例），在 RK3568 NPU 上运行 YOLOv8n 实时推理，界面同步输出检测框、中文类别、置信度与推理耗时。同入口还集成 HaGRID（NPU）与 MediaPipe（CPU）手势识别。
- **AI 生图工作台**：支持触屏输入、按住语音听写或「随机生成」（独立配置 `gpt-image-2.5`），生成的 1024 × 600 JPEG 自动进入壁纸库，可直接设为桌面/开机壁纸或发送至热敏打印机。

| OV8858 实拍 · YOLOv8n 板端 NPU 实时检测 | 板端 AI 生图 · 实机随机生成并写入壁纸库 |
| --- | --- |
| [![YOLOv8n 在 RK3568 NPU 上实时检测人物、键盘与遥控器](docs/screenshots/ai.jpg)](docs/screenshots/ai.jpg) | [![板端 AI 生图实机生成雨后小巷并加入壁纸库](docs/screenshots/image-studio-live.jpg)](docs/screenshots/image-studio-live.jpg) |

---

### 3. 18 路外设总览与工作间环境值守

- **首页外设总览**：同屏聚合 18 项传感器、执行器与接口状态。有实时数据或在线的设备自动排前，控制类接口次之，离线项置后；状态即时刷新，顺序变更带 5 秒防抖。
- **工作间环境值守**：开机后每 30 秒后台采样 DHT11，展示 24 小时温湿度范围、趋势及有效采样率；支持在「工作间」与「干燥柜观察」间切换方案，连续 3 次超限/失败触发事件、连续 2 次恢复结案，采样中断超过 90 秒单列标记，支持交接班确认与带本地时间的 CSV 导出（数据留存 eMMC，采样保留 30 天、已结案事件保留 90 天）。

![板端实录：外设总览实时刷新颜色、六轴、霍尔等传感器读数与 RGB 灯带状态](docs/screenshots/overview.gif)

*[查看 1024 × 600 静态总览原图](docs/screenshots/overview.jpg)*

![工作间环境值守实机画面：温湿度、采样统计、方案切换与交班记录](docs/screenshots/environment-watch.jpg)

---

### 4. Codex 中英语音助手、红外遥控与本地终端

- **Codex 语音对话**：板端语音识别、AI 生图听写与语音测试页共用流式中英双语 **Zipformer**（44.1 kHz 录放，16 kHz 送识别），支持同一句内中英混说、免提/耳麦线控打断朗读与后台保持会话。可直接语音查询 DHT11/网络/内核状态、控制灯带/舵机/壁纸、后台点歌；通过板屏「Codex 管理员语音」或顶栏麦克风授权后，还可执行 root 级系统诊断命令（退出会话或重启自动清除授权）。
- **板端本地终端**：内嵌 QMLTermWidget 运行 Debian 12 ARM64 Shell，配触屏快捷键与中文拼音软键盘。

| Codex 语音对话 · 中文问答与外设控制 | Qt 板端本地终端 · Linux 6.1 & Debian 12 |
| --- | --- |
| [![Codex 语音页实机界面](docs/screenshots/codex.png)](docs/screenshots/codex.png) | [![Qt 终端执行 uname、cat 与 whoami](docs/screenshots/terminal.png)](docs/screenshots/terminal.png) |

<details>
<summary><b>查看 HX1838 红外遥控与菜单语音播报键位说明（支持 17 键学习）</b></summary>

黑色 HX1838 三针接收板接 J14 物理脚：`+` → 17 脚（3.3 V）、`−` → 30 脚（GND）、`S` → 31 脚（详见 [HX1838 接线与学习说明](docs/wiring/接线复核说明.md#hx1838-红外遥控)）。在「外设与环境 → 红外遥控」学习按键后，可在不触屏的情况下盲操全桌面：

| 遥控键 | 桌面 v17 操作 |
| --- | --- |
| `↑ ↓ ← →` | 在首页、分类和功能页间移动金色选中框；开启「图标播报」时立即打断旧播报并读出当前选项名称，触边不重读。 |
| `OK` | 打开图标或触发控件，播报「确认」。例如舵机页支持短按点动（约 0.3 秒）与按住持续转动、松开即停。 |
| `#` | 播报「退出」；优先关闭弹窗、软键盘或嵌入应用的光标模式，再按逐级返回。 |
| `0` / `*` | `0` 回到主菜单首项；`*` 打开任务管理器。 |

</details>

---

### 5. 公网远程桌面管理（电脑浏览器 & 手机 5G）

开发板与开发机在线时，公网 HTTPS 请求经开发机 **Tailscale Funnel** 转发到板端远程网关。在板端「系统工具 → 远程控制」查看公网地址和访问码后，异地电脑浏览器或手机 5G 均可实时浏览 Qt 画面、查看外设总览并进行触控/点击操作（支持板端画面翻转而远程保持正向；终端与 Codex 管理员语音仅限板端本地显示）。

远程管理界面现已打通 **MPP H.264 公网低延迟推流**：在公网桌面内打开「摄像头」「AI 模型（YOLOv8n 实时）」或「硬件视觉管线」时，浏览器自动在预览区域精确叠加 **MPP 硬件 H.264（MSE / iOS ManagedMediaSource）实时视频流与检测框**（点击事件透传至 Qt，同时自动降低背景截屏频次节省带宽）；也可通过顶栏「H.264 实时流」进入独立的鉴权公网推流页 `/rk3568/vision/`，直接观看 1280×960 H.264 直播、远程触发 SD 卡取证录像并下载 MP4。

| 电脑浏览器公网管理 Qt 桌面 | 手机 5G 浏览器远程访问同一块板卡 |
| --- | --- |
| [![电脑浏览器远程连接板端 Qt 首页](docs/screenshots/remote-desktop-browser.png)](docs/screenshots/remote-desktop-browser.png) | <a href="docs/screenshots/remote-mobile-5g.jpg"><img src="docs/screenshots/remote-mobile-5g.jpg" width="240" alt="手机 5G 远程连接板端 Qt 桌面"></a> |

---

### 6. 签名应用 OTA 升级、音频媒体与触屏游戏

- **Qt 应用 OTA 升级**：在「系统工具 → 应用 OTA 升级」检查并安装来自开发机的签名更新包。板端校验 RSA/SHA-256 清单签名与全部文件摘要后备份并重启桌面；若新版启动异常或 60 秒内未报告就绪，自动恢复上一版，也支持手动一键回退（详见 [OTA 使用与恢复机制](bsp-bringup/qt-launcher/OTA.md)）。
- **媒体与游戏**：落雪音乐与哔哩哔哩从 SD 卡以独立 X11 会话嵌入桌面，支持后台加载与持续播放，板载扬声器、耳机与蓝牙音箱共享顶栏音量；内置自研触屏街机「星际突围」与 FC 游戏库。

![Qt 应用 OTA 升级与回退状态页](docs/screenshots/ota-status.jpg)

| 落雪音乐 · SD 卡嵌入运行与多音频路由 | 星际突围 · 触屏弹幕街机实录 |
| --- | --- |
| [![落雪音乐在板端 Qt 桌面播放](docs/screenshots/music.jpg)](docs/screenshots/music.jpg) | [![触屏拖动飞船穿越弹幕并自动射击](docs/screenshots/games.gif)](docs/screenshots/games.gif) |

---

## 硬件适配与外设清单

> 接线统一按板载 **J14 40Pin 排针物理脚号** 核对；5 V 外设信号（如 HC-SR04 Echo、3144E D0）须经电平转换至 3.3 V 再进板，独立电源须与开发板共地。
> 详细引脚表与电路复核见：**[外设型号与接线表](docs/wiring/README.md)** · **[高清接线总图](docs/wiring/项目接线图.png)** · **[逐针接线复核说明](docs/wiring/接线复核说明.md)**

| 类别 | 硬件型号 | 板端接口 | 适配与实测状态 |
| --- | --- | --- | --- |
| **显示与触控** | EK79007 7 寸屏 + GT911 触控 | MIPI DSI0 + I²C | 已实板验证：1024 × 600，校正画面偏移与触摸方向，支持亮度调节与一键翻转。 |
| **摄像头** | OV8858 | MIPI CSI0 + ISP | 已实板验证：实时预览与 YOLOv8n NPU 推理。 |
| **无线与有线** | RTL8852BE / 千兆以太网 | J19 Mini PCIe (PCIe + USB) / RGMII | 已实板验证：Wi-Fi 连接/热点/HTTPS、蓝牙音箱音频路由、U-Boot TFTP 与 SSH。 |
| **环境与运动传感** | DHT11 / TCS34725 / MPU-6500 / 3144E / HC-SR04 | J14 GPIO / I²C3 / I²C5 | 已实板验证：温湿度持续值守、RGB 通道采样、六轴（`0x68` / `WHO_AM_I=0x70`）、霍尔 3.3 V 上拉防抖与超声波测距。 |
| **生物与刷卡识别** | AS608 光学指纹 / PN532 NFC | UART3 / UART7 | 已实板验证：指纹录入与匹配、NFC 自动监听签到、一秒全局绿色对勾与普通话姓名播报。 |
| **执行器与交互** | 连续旋转舵机 / HJ-RGB 10 珠灯带 / HX1838 红外 / 4014 扬声器 | PWM10 / SPI3 MOSI / J14-31 / J16 SPK | 已实板验证：舵机点动与长按、灯带校准与动态灯效、红外 17 键学习导航、扬声器/耳机/蓝牙切换。 |
| **热敏打印** | DP-628（58 mm） | UART9 (TTL 9600 8N1) | 测试小票查纸与文字出纸清晰；系统信息长行与 AI 图片在独立 5 V / 3 A 电源下待复测（[TTL 接线说明](docs/wiring/接线复核说明.md#dp-628-五针-ttl-接线)）。 |
| **扩展接口** | AT6668B 北斗 / 2.4 GHz USB 手柄 / 铭瑄 120 GB SATA SSD | UART8 / USB Host / SATA + J4 | 驱动、Qt 页面及模拟/总线校验已就绪；室外搜星、双实物手柄双打与接盘冷启动待实物验收。 |

---

## 启动速度优化

将启动链与 Debian Qt 系统从早期 TF 卡迁移至 **eMMC** 后，针对黑屏等待、主线程阻塞、QML 初始化与 U-Boot 倒计时进行了多轮量化优化。

| 优化阶段 | Qt 报告就绪 | 电脑收到首页首帧 | 点开电阻选型台确认 |
| --- | ---: | ---: | ---: |
| 早期两次复位基线 | 19.9 s（第二次） | 20.2 / 20.3 s | 未测 |
| OTA v8：网络探测与远程服务移出主线程（U-Boot 3 s） | 18.60 s | 19.01–19.03 s | 19.32–19.35 s |
| OTA v9：工作台按需创建、消除对象树重复遍历（U-Boot 3 s） | 17.82 s | 18.28–18.29 s | 18.66 s |
| **OTA v9 + U-Boot 1 s（`rkstop` 串口恢复）** | **15.68–15.99 s** | **16.16–16.48 s** | **16.58–16.93 s** |

- **关键改动**：
  1. **提前亮开机壁纸**：Linux 接管 MIPI 屏并挂载 Qt 文件系统后直接写帧缓冲，实板热启动 **6.65–6.79 秒**即可看到开机壁纸。
  2. **消除首页点击卡顿**：将曾耗时 10.02 s 的主机名反查、网络状态探测及二维码生成移至后台，DHCP 完成前即可点击应用。
  3. **按需加载与精简启动**：安装找平验收、电阻选型台、工序节拍台改为首次打开时创建；U-Boot 等待从 3 s 缩至 1 s，需在 1 秒窗口内通过串口（1500000 8N1）输入完整 `rkstop` 才进入控制台，误触 Ctrl+C 不中断启动。
- **计时说明**：v8 起统一以串口首条 DDR 日志为起点累计计时；最后一组覆盖 1 次 Qt 重启与 2 次 U-Boot 复位，均验证了电阻分压计算输出 `3.002 V`。独立精简原型（仅保留首页与电阻选型台，含 3 s 引导等待）可达 12.80–12.92 s，完整桌面暂未达到 10 秒目标。

---

## 工程调试复盘

项目 Bring-up 过程中遇到的典型底层疑难问题均保留了完整排查链路与验证数据：

1. **[U-Boot 以太网链路 Up 但 ARP 超时](docs/面试案例/01-U-Boot以太网链路Up但ARP超时.md)** — 区分 PHY Link Up 与 RGMII 实际收发；修正 RGMII RX 延时与 VCCIO4 1.8 V 后，TFTP 下载 1,124,905 字节与主机 CRC32 同为 `2249455d`。
2. **[MIPI-DSI 屏幕偏移与触摸坐标调试](docs/面试案例/02-MIPI-DSI屏幕偏移与触摸坐标调试.md)** — 定位 EK79007 DSI0 显示偏移、时序参数及 GT911 触摸轴向映射。
3. **[RK3568 耳机无声与蓝牙音频路由调试](docs/面试案例/03-RK3568耳机无声与蓝牙音频路由调试.md)** — 打通板载扬声器、耳机与蓝牙音箱切换及统一音量控制。
4. **[六轴模块从 I²C 无应答到识别 MPU-6500](docs/面试案例/04-RK3568六轴模块从I2C无应答到识别MPU6500.md)** — 从硬件排查 I²C5 无应答，到读取 `0x68` / `WHO_AM_I = 0x70` 确认芯片实为 MPU-6500。

---

## 系统架构与源码构建

### 启动路径

```text
BootROM ──▶ Rockchip Loader ──▶ U-Boot (1s rkstop) ──▶ Linux 6.1 + DTB
                                                             │
     Qt Quick 桌面 (framebuffer + 独立 X11 嵌入) ◀── Debian 12 ARM64 ◀── qt-init (PID 1)
```

外层 BusyBox 根文件系统的 [qt-init](bsp-bringup/qt-launcher/qt-init) 作为 PID 1，负责尽早将壁纸写入帧缓冲、挂载 eMMC 上的 Debian ext4 镜像，并在独立挂载命名空间中经 [start.sh](bsp-bringup/qt-launcher/start.sh) 启动桌面。

### 仓库目录

| 目录 | 说明 |
| --- | --- |
| [bsp/](bsp) · [configs/](configs) | 相对固定上游提交的 Linux 6.1 / U-Boot 源码覆盖层（设备树、PHY、ISP、IIO、rtw89）及内核、U-Boot、BusyBox 配置 |
| [bsp-bringup/qt-launcher/](bsp-bringup/qt-launcher) | Qt Quick 桌面 QML 页面、Python 外设/AI/语音/硬件视觉管线控制器、看门狗、OTA 升级器、中文输入、红外遥控与游戏 |
| [bsp-bringup/vision-pipeline/](bsp-bringup/vision-pipeline) | C++ 零拷贝硬件视觉管线（V4L2 DMA-BUF + RGA2 + RKNN + MPP H.264 + 30s 环形缓冲 MP4 封装 + RTSP/HTTP-fMP4 服务器）与 [实板对比报告](bsp-bringup/vision-pipeline/BENCHMARK_REPORT.md) |
| [bsp-bringup/edge-ai/](bsp-bringup/edge-ai) | 图像采集、RKNN 模型转换与推理脚本，及 `rknn_model_zoo` 补丁 |
| [bsp-bringup/qt-remote-web/](bsp-bringup/qt-remote-web) | 公网远程管理浏览器端界面、鉴权网关、帧传输与触控事件转发 |
| [bsp-bringup/board-test/tools/](bsp-bringup/board-test/tools) | 帧缓冲测试图、V4L2 采集校验与摄像头曝光调试工具 |
| [docs/wiring/](docs/wiring) · [docs/面试案例/](docs/面试案例) | 外设清单、高清接线图及绘图脚本、逐针复核记录与 4 篇底层调试复盘 |
| [scripts/](scripts) | 上游源码拉取、SHA-256 校验与板级覆盖还原脚本 |

### 还原源码与交叉编译

在装有 `git`、`curl`、`tar`、`sha256sum`、`make`、本机 GCC、`bison`、`flex`、`bc`、OpenSSL 开发库及 AArch64 交叉工具链（示例为 `aarch64-none-linux-gnu-`）的 Linux 主机上执行。`prepare-sources.sh` 会拉取 [bsp/SOURCES.md](bsp/SOURCES.md) 中锁定的上游 `kernel`、`u-boot`、`rkbin` 归档，校验 SHA-256 后叠加板级改动至 `work/`（已有归档可通过 `ARCHIVE_DIR` 指定缓存目录）：

```sh
./scripts/prepare-sources.sh
export CROSS_COMPILE=aarch64-none-linux-gnu-

# 1. 编译 Linux 6.1 内核与板级设备树
mkdir -p work/kernel-out
cp configs/linux.config work/kernel-out/.config
make -C work/kernel ARCH=arm64 O="$PWD/work/kernel-out" olddefconfig
make -C work/kernel ARCH=arm64 O="$PWD/work/kernel-out" -j"$(nproc)" \
    Image rockchip/rk3568-company-dsi0-csi0-edge-ai.dtb

# 2. 编译 U-Boot
make -C work/u-boot ARCH=arm rk3568_company_bringup_defconfig
make -C work/u-boot ARCH=arm -j"$(nproc)" u-boot.bin
```

构建产物：`work/kernel-out/arch/arm64/boot/Image`、`work/kernel-out/arch/arm64/boot/dts/rockchip/rk3568-company-dsi0-csi0-edge-ai.dtb`、`work/u-boot/u-boot.bin`。

### 运行环境与模型部署说明

本仓库发布项目源码、配置与文档；完整可烧录镜像、SD 卡第三方应用包、模型权重与个人凭据需按需准备：

- **板端目录约定**：Qt 启动器部署在 `/opt/qt-launcher/`（依赖 Debian ARM64、PyQt5/Qt Quick、QMLTermWidget 及音频工具），边缘 AI 工具与模型部署在 `/opt/edge-ai/`。语音播报资源与 OTA 升级部署见 [OTA.md](bsp-bringup/qt-launcher/OTA.md)。
- **视觉模型补丁**：基于 `airockchip/rknn_model_zoo` 提交 `837db8e992815ff8647eadb709f07067f4bc3a71`，应用 [bsp-bringup/edge-ai/model-zoo.patch](bsp-bringup/edge-ai/model-zoo.patch)。
- **中英双语流式语音模型**：从 [sherpa-onnx 官方模型包](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-streaming-zipformer-small-bilingual-zh-en-2023-02-16.tar.bz2) 提取 INT8 encoder、普通 decoder、INT8 joiner 与 `tokens.txt`，依次存为 `encoder.onnx`、`decoder.onnx`、`joiner.onnx`、`tokens.txt`，放入板端 `/opt/edge-ai/mandarin-tts/zh-en/`（同目录 `runtime/` 使用 Debian ARM64 Python 3.11 对应的 `sherpa-onnx` / `sherpa-onnx-core` 1.12.26 与 `NumPy` 1.26.4；电脑加速服务放 `~/.local/share/rk3568-voice/models/zh-en/`）。
- **云端凭据**：AI 生图通过 `/home/boardterm/.config/rk-image-studio/provider.json` 独立配置地址、模型与密钥；Codex 对话服务使用独立凭据。
- **许可说明**：项目保留各上游组件对应的开源许可文件及源码声明，上游基线版本见 [bsp/SOURCES.md](bsp/SOURCES.md)。
