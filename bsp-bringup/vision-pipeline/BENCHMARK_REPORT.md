# RK3568 零拷贝硬件视觉管线改造与实板对比报告

- **测试平台**：野火 LubanCat 2N（RK3568，4×Cortex-A55 + RGA2 + MPP VPU + RKNN NPU）
- **内核与系统**：Linux `6.1.172-first-kernel` aarch64 + Debian 12 ARM64 + Qt Quick 1024×600
- **摄像头与模型**：OV8858（MIPI CSI0 + RKISP）+ `yolov8n-rk3568-int8.rknn`
- **录像存储介质**：TF/SD 卡（`/dev/mmcblk1p1` → `/mnt/vision-sd/rk3568-clips/`）

---

## 一、底层 BSP 与架构改造内容

### 1. 硬件加速引擎 Bring-up（从“未启用”到全链路打通）
- **设备树使能**：修改 `rockchip-components/kernel/arch/arm64/boot/dts/rockchip/rk3568-company-dsi0-csi0-edge-ai.dts`，启用 `&rk_rga`、`&mpp_srv`、`&rkvenc`/`&rkvenc_mmu`、`&vepu`/`&vepu_mmu`、`&vdpu`/`&vdpu_mmu`、`&rkvdec`/`&rkvdec_mmu`，编译新 DTB 并写入 eMMC `/rk3568-qt/board.dtb`（原 DTB 已保留为 `board.dtb.bak`）。
- **定位并解决内置 RGA 驱动延迟探测失败**：实板启动日志定位到内置 `rga_drv_init` 在 `5.39s` 时先于 `RK3568_PD_RGA` 电源域（依赖 `i2c0/rk809` 延迟探测）执行，导致 `rga_iommu_bind` 失败并卸载驱动。针对当前内核版本编译了可加载模块 `rk_rga_mod.ko`（`vermagic: 6.1.172-first-kernel SMP mod_unload aarch64`），系统就绪后动态加载，成功探测 `rga2 fdeb0000.rk_rga`（`hw_version: 3.2.63318`）并生成 `/dev/rga` 与 `/dev/mpp_service`。

### 2. 数据流重构（对比旧版 CPU/磁盘/管道方案）
- **旧版架构**：`camera-frames`（V4L2 3264×2448 NV12 → CPU 缩放/色彩转换 → stdout 管道写 640×480 BGRA）→ `main.py`（Python 读管道 → `QImage` → 每帧在 Qt 主线程编码 JPEG 写 `/tmp/rk-ai-*/camera.jpg`）→ `rknn_yolov8_demo --stream`（读磁盘 JPEG → CPU 解码 + CPU letterbox + 拷贝进 RKNN）。
- **新版 C++ 零拷贝硬件管线（`bsp-bringup/vision-pipeline/rk_vision_pipeline`）**：
  ```text
  OV8858 + RKISP (/dev/video0, VIDIOC_S_FMT 硬件缩放直出 1280×960 NV12, VIDIOC_EXPBUF 导出 4×DMA-BUF fd)
     ├─▶ [零拷贝] RGA2 (improcess) ─▶ RKNN 双缓冲 DRM-GEM DMA-BUF fd (640×640 RGB888 letterbox) ─▶ 异步 NPU 推理线程 (rknn_set_io_mem)
     ├─▶ [零拷贝] MPP rkvenc (MPP_BUFFER_TYPE_EXT_DMA) ─▶ 1280×960 H.264 High@L3.1 硬件编码
     │      ├─▶ 30 秒内存 H.264 环形缓冲 ─▶ 触发/AI 联动后台 ISO BMFF MP4 封装落盘 SD 卡
     │      ├─▶ 内置 RTSP 服务器 (TCP/UDP RFC 2326 + RFC 6184 H.264 RTP, 端口 8554)
     │      └─▶ 内置 HTTP fMP4 (MSE) 浏览器实时流与 Web 控制台 (端口 8555)
     └─▶ RGA2 (NV12 → 640×480 BGRA8888 CMA DMA-BUF) ─▶ 双缓冲共享内存 (/dev/shm/rk_vision_preview) ─▶ Qt VisionShmPreview
  ```

### 3. Qt 启动器同步集成
- 在「视觉与 AI」分类下新增独立入口与交互页面 **「硬件视觉管线」**（`Home.qml`、`main.py`、`vision_pipeline.py`、`VisionPipelinePanel.qml`）：
  - 进入自动启动、返回自动停止并释放摄像头；
  - 实时显示预览画面、中文目标检测框、采集/NPU/RGA2/MPP 毫秒级遥测、30 秒环形缓冲状态、SD 卡录像列表及 RTSP/Web 客户端数；
  - 支持一键触发「前 10 秒 + 后 5 秒」H.264 MP4 取证录像落盘 SD 卡，以及「AI 检测自动触发」开关。

---

## 二、实板同条件 10 秒对比数据

两次测量均在同一块实板运行 Qt 桌面、通过 `/proc/stat` 与 `/proc/<pid>/stat` 连续采样 10 秒获得：

| 对比维度 | 旧版架构（Python + `camera-frames` + `rknn_yolov8_demo`） | 新版架构（C++ 零拷贝 RGA2 + RKNN + MPP H.264） | 优化幅度 |
| --- | --- | --- | --- |
| **整机 4 核 CPU 总占用** | **47.9%** | **19.2%** | **降低 59.9%**（绝对降 28.7%） |
| **后端采集/预处理/AI/硬编 CPU（单核=100%）** | `camera-frames` 46.2% + `rknn_yolov8_demo` 47.0% = **93.2%** | `rk_vision_pipeline` 全部合计 **16.6%** | **降低 82.2%**（5.6× 降载） |
| **Qt `main.py` 主进程 CPU（单核=100%）** | **91.8%** | **52.7%** | **降低 42.6%** |
| **管线 + Qt 进程合计 CPU（单核=100%）** | **185.0%** | **69.3%** | **降低 62.5%**（2.67× 降载） |
| **总内存 RSS（Qt + 后端进程）** | 149.6 + 24.1 + 1.5 = **175.2 MB** | 147.1 + 38.7（含 4.3 MB 30s 缓冲 + MPP/RGA）= **185.8 MB** | 仅增 **+10.6 MB**（换取 HD 硬编+30s 缓冲+双推流） |
| **单帧 AI 端到端延迟** | **117–119 ms**（含主线程 JPEG 编解码 + CPU letterbox） | **37.83 ms** 推理 + **2.72 ms** RGA2 = **40.55 ms**（实测 36.7–39.2 ms） | **延迟降低 65.6%**（提速 2.91×） |
| **实测 AI 检测帧率** | **~6–7 FPS**（受 118 ms + 80 ms 定时轮询限制） | **14.99 FPS**（与 OV8858 15 FPS 1:1 零丢帧同步；NPU 上限 ~26 FPS） | **吞吐提升 >2.1×** |
| **采集与编码分辨率** | 640×480（CPU 缩放） | **1280×960 HD**（ISP 硬件缩放 + RGA2 预览） | **4× 像素量** |
| **1280×960 H.264 硬件编码（MPP `rkvenc`）** | 不支持 | **15.00 FPS，平均 8.04 ms/帧，1210 kbps** | **新增核心能力** |
| **30 秒内存环形缓冲 + SD 卡 MP4 取证** | 不支持 | **满 30.0 s（451 帧，仅 4.32 MB RAM）；2.0 MB 14s HD MP4 44 ms 写完** | **新增核心能力** |
| **低延迟网络实时流（RTSP / 浏览器 MSE）** | 不支持（远程桌面 ≤12 FPS JPEG 截屏） | **RTSP `:8554` + HTTP fMP4 `:8555` 原生 1280×960 H.264** | **新增核心能力** |

---

## 三、实机功能与码流验证结果

1. **SD 卡取证录像（`clip_20261202_051617_manual.mp4`）**：
   - 在 Qt 页面点击「触发取证录像」，自动截取前 10s + 后 5s 写入 SD 卡 `/mnt/vision-sd/rk3568-clips/`，封装落盘仅耗时 **44 ms**，文件大小 **2,055,095 B（2.0 MB）**。
   - 经主机 `ffprobe` 校验：`mov,mp4`，`h264 (High)`，`1280×960`，`209 frames`，`13.93 s`，`15.00 fps`，`1.18 Mbps`，结构完整可直接播放。
2. **RTSP 实时流（`rtsp://172.27.64.2:8554/live`）**：
   - 经主机 `ffprobe -rtsp_transport tcp` 校验：`h264`，`1280×960`，`yuv420p`，握手与拉流正常。
3. **浏览器 HTTP fMP4 (MSE) 实时流（`http://172.27.64.2:8555/stream.mp4` & Web 控制台 `http://172.27.64.2:8555/`）**：
   - 经主机拉取 3 秒流并 `ffprobe` 校验：`mov,mp4`，`h264`，`1280×960`，`yuv420p`，`2.999 s`（424 KB），零错误。
4. **Qt 页面生命周期验证**：
   - 进入「视觉与 AI → 硬件视觉管线」自动加载 `rk_rga_mod.ko` 并启动零拷贝管线；点击「返回分类」自动退出进程并释放 `/dev/video0`，实板验证无残留进程。
