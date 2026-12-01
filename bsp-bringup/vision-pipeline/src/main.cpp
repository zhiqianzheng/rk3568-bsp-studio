#include "mp4_muxer.hpp"
#include "ring_buffer.hpp"
#include "rknn_yolov8.hpp"
#include "stream_server.hpp"

#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <iomanip>
#include <iostream>
#include <linux/dma-buf.h>
#include <linux/videodev2.h>
#include <mutex>
#include <poll.h>
#include <sstream>
#include <string>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <thread>
#include <unistd.h>
#include <vector>

#include "rga/im2d.hpp"
#include "rga/rga.h"
#include "rockchip/rk_mpi.h"
#include "rockchip/rk_venc_cfg.h"

// Linux DMA-BUF Heap ioctl (avoid toolchain kernel-header mismatch)
struct rk_dma_heap_allocation_data {
    uint64_t len;
    uint32_t fd;
    uint32_t fd_flags;
    uint64_t heap_flags;
};
#define RK_DMA_HEAP_IOCTL_ALLOC _IOWR('H', 0x0, struct rk_dma_heap_allocation_data)

using Clock = std::chrono::steady_clock;

static std::atomic<bool> g_stop{false};
static void on_signal(int) { g_stop = true; }

static int xioctl(int fd, unsigned long req, void* arg) {
    int r;
    do {
        r = ioctl(fd, req, arg);
    } while (r < 0 && errno == EINTR);
    return r;
}

static uint64_t now_us() {
    return static_cast<uint64_t>(
        std::chrono::duration_cast<std::chrono::microseconds>(Clock::now().time_since_epoch()).count());
}

struct DmaHeapBuf {
    int fd = -1;
    void* ptr = nullptr;
    size_t size = 0;

    bool alloc(size_t bytes) {
        size = (bytes + 4095) & ~size_t(4095);
        const char* heaps[] = {"/dev/dma_heap/reserved", "/dev/dma_heap/system-uncached", "/dev/dma_heap/system"};
        for (const char* path : heaps) {
            int hfd = open(path, O_RDWR | O_CLOEXEC);
            if (hfd < 0) continue;
            rk_dma_heap_allocation_data data{};
            data.len = size;
            data.fd_flags = O_RDWR | O_CLOEXEC;
            int ret = ioctl(hfd, RK_DMA_HEAP_IOCTL_ALLOC, &data);
            close(hfd);
            if (ret == 0) {
                fd = static_cast<int>(data.fd);
                ptr = mmap(nullptr, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
                if (ptr != MAP_FAILED) {
                    return true;
                }
                close(fd);
                fd = -1;
                ptr = nullptr;
            }
        }
        return false;
    }

    void sync_cpu_start() const {
        if (fd < 0) return;
        dma_buf_sync s{DMA_BUF_SYNC_START | DMA_BUF_SYNC_READ};
        ioctl(fd, DMA_BUF_IOCTL_SYNC, &s);
    }

    void sync_cpu_end() const {
        if (fd < 0) return;
        dma_buf_sync s{DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ};
        ioctl(fd, DMA_BUF_IOCTL_SYNC, &s);
    }

    void release() {
        if (ptr && ptr != MAP_FAILED) { munmap(ptr, size); ptr = nullptr; }
        if (fd >= 0) { close(fd); fd = -1; }
        size = 0;
    }

    ~DmaHeapBuf() { release(); }
};

// Double-buffered POSIX shared memory for zero-pipe Qt preview.
struct ShmPreviewHeader {
    uint32_t magic;       // 0x524B5650 ("RKVP")
    uint32_t width;
    uint32_t height;
    uint32_t stride;      // width * 4 (BGRA8888)
    uint32_t frame_bytes; // stride * height
    std::atomic<uint32_t> active_slot; // 0 or 1
    std::atomic<uint64_t> seq;
    uint64_t pts_us;
};

static constexpr uint32_t kShmMagic = 0x524B5650u;
static constexpr uint32_t kShmHeaderSize = 4096;

struct ExposureCtrl {
    int fd = -1;
    v4l2_queryctrl exp{};
    v4l2_queryctrl gain{};

    void open_subdev(const std::string& path) {
        if (path.empty()) return;
        fd = open(path.c_str(), O_RDWR | O_CLOEXEC);
        exp.id = V4L2_CID_EXPOSURE;
        gain.id = V4L2_CID_ANALOGUE_GAIN;
        if (fd >= 0 &&
            xioctl(fd, VIDIOC_QUERYCTRL, &exp) == 0 &&
            xioctl(fd, VIDIOC_QUERYCTRL, &gain) == 0) {
            return;
        }
        if (fd >= 0) close(fd);
        fd = -1;
    }

    void update(uint32_t w, uint32_t h, uint32_t stride, const uint8_t* y_plane) {
        if (fd < 0 || !y_plane) return;
        uint32_t hist[256] = {0};
        uint32_t count = 0;
        uint32_t step = w > 1280 ? 32 : 16;
        for (uint32_t y = 0; y < h; y += step) {
            for (uint32_t x = 0; x < w; x += step) {
                hist[y_plane[static_cast<size_t>(y) * stride + x]]++;
                count++;
            }
        }
        uint32_t cum = 0, luma = 0;
        while (luma < 255 && (cum += hist[luma]) < count * 85 / 100) luma++;
        if (luma >= 112 && luma <= 144) return;

        v4l2_control ce{V4L2_CID_EXPOSURE, 0};
        v4l2_control cg{V4L2_CID_ANALOGUE_GAIN, 0};
        if (xioctl(fd, VIDIOC_G_CTRL, &ce) < 0 || xioctl(fd, VIDIOC_G_CTRL, &cg) < 0) return;

        double factor = std::max(0.67, std::min(1.6, 128.0 / std::max<double>(luma, 1.0)));
        double sens = ce.value * static_cast<double>(cg.value) * factor;
        int next_e = static_cast<int>(std::max<double>(exp.minimum, std::min<double>(exp.maximum, sens / gain.minimum)));
        int next_g = static_cast<int>(std::max<double>(gain.minimum, std::min<double>(gain.maximum, sens / next_e)));

        if (next_g != cg.value) {
            v4l2_control setg{V4L2_CID_ANALOGUE_GAIN, next_g};
            xioctl(fd, VIDIOC_S_CTRL, &setg);
        }
        if (next_e != ce.value) {
            v4l2_control sete{V4L2_CID_EXPOSURE, next_e};
            xioctl(fd, VIDIOC_S_CTRL, &sete);
        }
    }

    ~ExposureCtrl() {
        if (fd >= 0) close(fd);
    }
};

class MppH264Encoder {
public:
    ~MppH264Encoder() { release(); }

    bool init(uint32_t width, uint32_t height, uint32_t hor_stride, uint32_t ver_stride,
              int fps = 30, int bps_target = 2000000) {
        w_ = width;
        h_ = height;
        hstride_ = hor_stride;
        vstride_ = ver_stride;

        if (mpp_create(&ctx_, &mpi_) != MPP_OK) {
            std::fprintf(stderr, "MPP: mpp_create failed\n");
            return false;
        }
        if (mpp_init(ctx_, MPP_CTX_ENC, MPP_VIDEO_CodingAVC) != MPP_OK) {
            std::fprintf(stderr, "MPP: mpp_init AVC failed\n");
            return false;
        }
        if (mpp_enc_cfg_init(&cfg_) != MPP_OK) return false;
        if (mpi_->control(ctx_, MPP_ENC_GET_CFG, cfg_) != MPP_OK) return false;

        mpp_enc_cfg_set_s32(cfg_, "prep:width", static_cast<int>(width));
        mpp_enc_cfg_set_s32(cfg_, "prep:height", static_cast<int>(height));
        mpp_enc_cfg_set_s32(cfg_, "prep:hor_stride", static_cast<int>(hor_stride));
        mpp_enc_cfg_set_s32(cfg_, "prep:ver_stride", static_cast<int>(ver_stride));
        mpp_enc_cfg_set_s32(cfg_, "prep:format", MPP_FMT_YUV420SP);

        mpp_enc_cfg_set_s32(cfg_, "rc:mode", MPP_ENC_RC_MODE_VBR);
        mpp_enc_cfg_set_s32(cfg_, "rc:fps_in_flex", 0);
        mpp_enc_cfg_set_s32(cfg_, "rc:fps_in_num", fps);
        mpp_enc_cfg_set_s32(cfg_, "rc:fps_in_denorm", 1);
        mpp_enc_cfg_set_s32(cfg_, "rc:fps_out_flex", 0);
        mpp_enc_cfg_set_s32(cfg_, "rc:fps_out_num", fps);
        mpp_enc_cfg_set_s32(cfg_, "rc:fps_out_denorm", 1);
        mpp_enc_cfg_set_s32(cfg_, "rc:gop", fps);
        mpp_enc_cfg_set_s32(cfg_, "rc:bps_target", bps_target);
        mpp_enc_cfg_set_s32(cfg_, "rc:bps_max", bps_target * 3 / 2);
        mpp_enc_cfg_set_s32(cfg_, "rc:bps_min", bps_target / 4);
        mpp_enc_cfg_set_s32(cfg_, "rc:qp_init", 26);
        mpp_enc_cfg_set_s32(cfg_, "rc:qp_min", 14);
        mpp_enc_cfg_set_s32(cfg_, "rc:qp_max", 42);

        mpp_enc_cfg_set_s32(cfg_, "codec:type", MPP_VIDEO_CodingAVC);
        mpp_enc_cfg_set_s32(cfg_, "h264:profile", 100); // High profile
        mpp_enc_cfg_set_s32(cfg_, "h264:level", 31);    // Level 3.1
        mpp_enc_cfg_set_s32(cfg_, "h264:cabac_en", 1);
        mpp_enc_cfg_set_s32(cfg_, "h264:cabac_idc", 0);
        mpp_enc_cfg_set_s32(cfg_, "h264:trans8x8", 1);

        if (mpi_->control(ctx_, MPP_ENC_SET_CFG, cfg_) != MPP_OK) {
            std::fprintf(stderr, "MPP: MPP_ENC_SET_CFG failed\n");
            return false;
        }
        MppEncHeaderMode hdr_mode = MPP_ENC_HEADER_MODE_EACH_IDR;
        mpi_->control(ctx_, MPP_ENC_SET_HEADER_MODE, &hdr_mode);

        if (mpp_buffer_group_get_internal(&pkt_grp_, MPP_BUFFER_TYPE_DRM) != MPP_OK) {
            if (mpp_buffer_group_get_internal(&pkt_grp_, MPP_BUFFER_TYPE_ION) != MPP_OK) {
                std::fprintf(stderr, "MPP: mpp_buffer_group_get_internal failed\n");
                return false;
            }
        }
        size_t pkt_sz = static_cast<size_t>(hor_stride) * ver_stride * 3 / 2;
        if (mpp_buffer_get(pkt_grp_, &pkt_buf_, pkt_sz) != MPP_OK) return false;

        std::fprintf(stderr, "MPP H.264 encoder ready: %ux%u (stride %ux%u), %d bps, GOP %d\n",
                     width, height, hor_stride, ver_stride, bps_target, fps);
        return true;
    }

    MppBuffer import_dmabuf(int fd, size_t size) {
        MppBufferInfo info{};
        info.type = MPP_BUFFER_TYPE_EXT_DMA;
        info.fd = fd;
        info.size = size;
        MppBuffer buf = nullptr;
        if (mpp_buffer_import_with_tag(nullptr, &info, &buf, "vision", __func__) != MPP_OK) {
            return nullptr;
        }
        return buf;
    }

    void request_idr() { want_idr_ = true; }

    bool encode_dmabuf(MppBuffer in_buf, uint64_t pts_us,
                       std::vector<uint8_t>& out_annexb, bool& is_idr) {
        out_annexb.clear();
        is_idr = false;
        if (!ctx_ || !in_buf) return false;

        if (want_idr_.exchange(false)) {
            mpi_->control(ctx_, MPP_ENC_SET_IDR_FRAME, nullptr);
        }

        MppFrame frame = nullptr;
        if (mpp_frame_init(&frame) != MPP_OK) return false;
        mpp_frame_set_width(frame, w_);
        mpp_frame_set_height(frame, h_);
        mpp_frame_set_hor_stride(frame, hstride_);
        mpp_frame_set_ver_stride(frame, vstride_);
        mpp_frame_set_fmt(frame, MPP_FMT_YUV420SP);
        mpp_frame_set_pts(frame, static_cast<RK_S64>(pts_us));
        mpp_frame_set_buffer(frame, in_buf);

        MppPacket pkt = nullptr;
        mpp_packet_init_with_buffer(&pkt, pkt_buf_);
        mpp_packet_set_length(pkt, 0);

        MppMeta meta = mpp_frame_get_meta(frame);
        mpp_meta_set_packet(meta, KEY_OUTPUT_PACKET, pkt);

        MPP_RET ret = mpi_->encode_put_frame(ctx_, frame);
        mpp_frame_deinit(&frame);
        if (ret != MPP_OK) {
            mpp_packet_deinit(&pkt);
            return false;
        }

        MppPacket out_pkt = nullptr;
        ret = mpi_->encode_get_packet(ctx_, &out_pkt);
        if (ret != MPP_OK || !out_pkt) {
            mpp_packet_deinit(&pkt);
            return false;
        }

        const uint8_t* ptr = static_cast<const uint8_t*>(mpp_packet_get_pos(out_pkt));
        size_t len = mpp_packet_get_length(out_pkt);
        MppMeta pmeta = mpp_packet_get_meta(out_pkt);
        RK_S32 intra = 0;
        if (pmeta) mpp_meta_get_s32(pmeta, KEY_OUTPUT_INTRA, &intra);
        is_idr = (intra != 0);
        if (ptr && len > 0) {
            out_annexb.assign(ptr, ptr + len);
        }
        mpp_packet_deinit(&out_pkt);
        return !out_annexb.empty();
    }

    void release() {
        if (pkt_buf_) { mpp_buffer_put(pkt_buf_); pkt_buf_ = nullptr; }
        if (pkt_grp_) { mpp_buffer_group_put(pkt_grp_); pkt_grp_ = nullptr; }
        if (cfg_) { mpp_enc_cfg_deinit(cfg_); cfg_ = nullptr; }
        if (ctx_) { mpp_destroy(ctx_); ctx_ = nullptr; mpi_ = nullptr; }
    }

private:
    MppCtx ctx_ = nullptr;
    MppApi* mpi_ = nullptr;
    MppEncCfg cfg_ = nullptr;
    MppBufferGroup pkt_grp_ = nullptr;
    MppBuffer pkt_buf_ = nullptr;
    uint32_t w_ = 0, h_ = 0, hstride_ = 0, vstride_ = 0;
    std::atomic<bool> want_idr_{false};
};

static std::string prepare_sd_clip_dir(const std::string& requested_dir, bool& on_sd) {
    on_sd = false;
    if (!requested_dir.empty()) {
        mkdir(requested_dir.c_str(), 0755);
        return requested_dir;
    }
    FILE* mf = std::fopen("/proc/mounts", "r");
    if (mf) {
        char dev[128], mnt[256], fstype[64], opts[256];
        while (std::fscanf(mf, "%127s %255s %63s %255s %*d %*d\n", dev, mnt, fstype, opts) == 4) {
            if (std::strcmp(dev, "/dev/mmcblk1p1") == 0) {
                std::fclose(mf);
                mount(nullptr, mnt, nullptr, MS_REMOUNT, nullptr);
                std::string dir = std::string(mnt) + "/rk3568-clips";
                mkdir(dir.c_str(), 0755);
                on_sd = true;
                return dir;
            }
        }
        std::fclose(mf);
    }
    struct stat st{};
    if (stat("/dev/mmcblk1p1", &st) == 0) {
        mkdir("/mnt/vision-sd", 0755);
        if (mount("/dev/mmcblk1p1", "/mnt/vision-sd", "vfat", MS_NODEV | MS_NOSUID | MS_NOEXEC, nullptr) == 0) {
            std::string dir = "/mnt/vision-sd/rk3568-clips";
            mkdir(dir.c_str(), 0755);
            on_sd = true;
            return dir;
        }
    }
    std::string fb = "/opt/edge-ai/clips";
    mkdir(fb.c_str(), 0755);
    return fb;
}

static std::vector<std::string> list_clips(const std::string& dir) {
    std::vector<std::string> out;
    DIR* d = opendir(dir.c_str());
    if (!d) return out;
    while (auto* ent = readdir(d)) {
        std::string name = ent->d_name;
        if (name.size() > 4 && name.substr(name.size() - 4) == ".mp4") {
            out.push_back(name);
        }
    }
    closedir(d);
    std::sort(out.rbegin(), out.rend());
    return out;
}

static std::string json_escape(const std::string& s) {
    std::string out;
    out.reserve(s.size() + 4);
    for (char c : s) {
        if (c == '"' || c == '\\') out.push_back('\\');
        if (static_cast<unsigned char>(c) >= 0x20) out.push_back(c);
    }
    return out;
}

static std::string find_video_device(std::string& subdev_out) {
    std::string video_dev = "/dev/video0";
    for (int i = 0; i < 16; ++i) {
        std::string p = "/sys/class/video4linux/video" + std::to_string(i) + "/name";
        std::ifstream f(p);
        std::string name;
        if (std::getline(f, name) && name == "rkisp_mainpath") {
            video_dev = "/dev/video" + std::to_string(i);
            break;
        }
    }
    subdev_out.clear();
    for (int i = 0; i < 16; ++i) {
        std::string p = "/sys/class/video4linux/v4l-subdev" + std::to_string(i) + "/name";
        std::ifstream f(p);
        std::string name;
        if (std::getline(f, name)) {
            std::string low = name;
            for (char& c : low) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
            if (low.find("ov8858") != std::string::npos) {
                subdev_out = "/dev/v4l-subdev" + std::to_string(i);
                break;
            }
        }
    }
    return video_dev;
}

int main(int argc, char** argv) {
    std::signal(SIGINT, on_signal);
    std::signal(SIGTERM, on_signal);
    std::signal(SIGPIPE, SIG_IGN);
    std::setvbuf(stdout, nullptr, _IOLBF, 0);
    if (FILE* logf = std::fopen("/tmp/rk_vision.log", "w")) {
        dup2(fileno(logf), STDERR_FILENO);
        std::fclose(logf);
        std::setvbuf(stderr, nullptr, _IOLBF, 0);
    }

    std::string model_path = "/opt/edge-ai/yolov8/model/yolov8n-rk3568-int8.rknn";
    std::string labels_path = "/opt/edge-ai/yolov8/model/coco_80_labels_list.txt";
    std::string shm_path = "/dev/shm/rk_vision_preview";
    std::string clip_dir_arg;
    double benchmark_sec = 0.0;
    int rtsp_port = 8554;
    int http_port = 8555;
    bool enable_stream = true;
    bool auto_trigger_init = false;
    bool npu_init = true;
    float conf_thresh = 0.30f;
    std::string mode_init = "pipeline";
    double vp_x = 0.3262, vp_y = 0.1400, vp_w = 0.6563, vp_h = 0.8400;

    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--model" && i + 1 < argc) model_path = argv[++i];
        else if (a == "--labels" && i + 1 < argc) labels_path = argv[++i];
        else if (a == "--shm" && i + 1 < argc) shm_path = argv[++i];
        else if (a == "--clips" && i + 1 < argc) clip_dir_arg = argv[++i];
        else if (a == "--benchmark" && i + 1 < argc) benchmark_sec = std::atof(argv[++i]);
        else if (a == "--rtsp-port" && i + 1 < argc) rtsp_port = std::atoi(argv[++i]);
        else if (a == "--http-port" && i + 1 < argc) http_port = std::atoi(argv[++i]);
        else if (a == "--no-stream") enable_stream = false;
        else if (a == "--no-npu") npu_init = false;
        else if (a == "--auto-trigger") auto_trigger_init = true;
        else if (a == "--mode" && i + 1 < argc) mode_init = argv[++i];
        else if (a == "--viewport" && i + 1 < argc) {
            std::sscanf(argv[++i], "%lf,%lf,%lf,%lf", &vp_x, &vp_y, &vp_w, &vp_h);
        }
        else if (a == "--conf" && i + 1 < argc) conf_thresh = static_cast<float>(std::atof(argv[++i]));
    }

    // 1. Storage (SD card preferred)
    bool sd_mounted = false;
    std::string clip_dir = prepare_sd_clip_dir(clip_dir_arg, sd_mounted);
    std::fprintf(stderr, "Storage: clip_dir=%s (sd_card=%d)\n", clip_dir.c_str(), sd_mounted ? 1 : 0);

    // 2. Open V4L2 camera (rkisp_mainpath NV12) + ask RKISP hardware scaler for 1280x960 (4:3 HD)
    std::string subdev;
    std::string video_dev = find_video_device(subdev);
    int vfd = open(video_dev.c_str(), O_RDWR | O_NONBLOCK);
    if (vfd < 0) {
        std::perror("open video");
        return 1;
    }
    v4l2_format fmt{};
    fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
    if (xioctl(vfd, VIDIOC_G_FMT, &fmt) < 0) {
        std::perror("VIDIOC_G_FMT");
        return 1;
    }
    // Use RKISP built-in hardware scaler to output 1280x960 NV12 directly (zero-init so driver computes stride!)
    v4l2_format want{};
    want.type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
    want.fmt.pix_mp.width = 1280;
    want.fmt.pix_mp.height = 960;
    want.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_NV12;
    want.fmt.pix_mp.num_planes = 1;
    if (xioctl(vfd, VIDIOC_S_FMT, &want) == 0 &&
        want.fmt.pix_mp.pixelformat == V4L2_PIX_FMT_NV12 &&
        want.fmt.pix_mp.width <= 1920 && want.fmt.pix_mp.height <= 1080) {
        fmt = want;
    }
    const uint32_t cam_w = fmt.fmt.pix_mp.width;
    const uint32_t cam_h = fmt.fmt.pix_mp.height;
    const uint32_t cam_stride = fmt.fmt.pix_mp.plane_fmt[0].bytesperline;
    std::fprintf(stderr, "V4L2: %s %ux%u stride=%u fourcc=%.4s\n",
                 video_dev.c_str(), cam_w, cam_h, cam_stride,
                 reinterpret_cast<const char*>(&fmt.fmt.pix_mp.pixelformat));

    ExposureCtrl ae;
    ae.open_subdev(subdev);

    constexpr int kBufCount = 4;
    v4l2_requestbuffers req{};
    req.count = kBufCount;
    req.type = fmt.type;
    req.memory = V4L2_MEMORY_MMAP;
    if (xioctl(vfd, VIDIOC_REQBUFS, &req) < 0 || req.count < 2) {
        std::perror("VIDIOC_REQBUFS");
        return 1;
    }
    const int nbuf = static_cast<int>(req.count);

    struct CamBuf {
        void* ptr = nullptr;
        size_t len = 0;
        int dmabuf_fd = -1;
        rga_buffer_handle_t rga_handle = 0;
        MppBuffer mpp_buf = nullptr;
    };
    std::vector<CamBuf> cambufs(nbuf);

    for (int i = 0; i < nbuf; ++i) {
        v4l2_plane planes[VIDEO_MAX_PLANES]{};
        v4l2_buffer buf{};
        buf.type = fmt.type;
        buf.memory = V4L2_MEMORY_MMAP;
        buf.index = static_cast<uint32_t>(i);
        buf.length = VIDEO_MAX_PLANES;
        buf.m.planes = planes;
        if (xioctl(vfd, VIDIOC_QUERYBUF, &buf) < 0) {
            std::perror("VIDIOC_QUERYBUF");
            return 1;
        }
        cambufs[i].len = planes[0].length;
        cambufs[i].ptr = mmap(nullptr, planes[0].length, PROT_READ | PROT_WRITE,
                              MAP_SHARED, vfd, planes[0].m.mem_offset);
        if (cambufs[i].ptr == MAP_FAILED) {
            std::perror("mmap v4l2");
            return 1;
        }
        v4l2_exportbuffer expbuf{};
        expbuf.type = fmt.type;
        expbuf.index = static_cast<uint32_t>(i);
        expbuf.plane = 0;
        expbuf.flags = O_RDWR | O_CLOEXEC;
        if (xioctl(vfd, VIDIOC_EXPBUF, &expbuf) < 0) {
            std::perror("VIDIOC_EXPBUF");
            return 1;
        }
        cambufs[i].dmabuf_fd = expbuf.fd;
        if (xioctl(vfd, VIDIOC_QBUF, &buf) < 0) {
            std::perror("VIDIOC_QBUF");
            return 1;
        }
    }

    // 3. Init zero-copy RKNN YOLOv8n
    vision::RknnYolov8ZeroCopy rknn;
    if (!rknn.init(model_path, labels_path)) {
        std::fprintf(stderr, "Failed to init RKNN model\n");
        return 1;
    }
    vision::LetterboxInfo lb = vision::LetterboxInfo::compute(
        static_cast<int>(cam_w), static_cast<int>(cam_h),
        rknn.model_width(), rknn.model_height());

    // 4. Init SHM preview + CMA DMA-BUF for RGA2 BGRA output (guaranteed contiguous for RK3568 RGA2!)
    const uint32_t prev_w = 640;
    const uint32_t prev_h = 480;
    const uint32_t prev_stride = prev_w * 4;
    const uint32_t prev_bytes = prev_stride * prev_h;
    const size_t shm_size = kShmHeaderSize + static_cast<size_t>(prev_bytes) * 2;

    mkdir("/dev/shm", 01777);
    int shm_fd = open(shm_path.c_str(), O_CREAT | O_RDWR | O_CLOEXEC, 0644);
    if (shm_fd < 0 || ftruncate(shm_fd, static_cast<off_t>(shm_size)) < 0) {
        std::perror("shm preview");
        return 1;
    }
    void* shm_base = mmap(nullptr, shm_size, PROT_READ | PROT_WRITE, MAP_SHARED, shm_fd, 0);
    if (shm_base == MAP_FAILED) {
        std::perror("mmap shm");
        return 1;
    }
    auto* shm_hdr = static_cast<ShmPreviewHeader*>(shm_base);
    shm_hdr->magic = kShmMagic;
    shm_hdr->width = prev_w;
    shm_hdr->height = prev_h;
    shm_hdr->stride = prev_stride;
    shm_hdr->frame_bytes = prev_bytes;
    shm_hdr->active_slot.store(0);
    shm_hdr->seq.store(0);
    shm_hdr->pts_us = 0;

    uint8_t* prev_slot_ptr[2] = {
        static_cast<uint8_t*>(shm_base) + kShmHeaderSize,
        static_cast<uint8_t*>(shm_base) + kShmHeaderSize + prev_bytes
    };

    DmaHeapBuf prev_cma;
    if (!prev_cma.alloc(prev_bytes)) {
        std::fprintf(stderr, "DMA-HEAP: failed to allocate CMA preview buffer\n");
        return 1;
    }

    // If camera stays >1080p (e.g. 3264x2448), allocate a 1280x960 NV12 CMA buffer for RGA2->MPP
    const bool need_enc_scale = (cam_w > 1920 || cam_h > 1080);
    const uint32_t enc_w = need_enc_scale ? 1280 : cam_w;
    const uint32_t enc_h = need_enc_scale ? 960 : cam_h;
    const uint32_t enc_stride = need_enc_scale ? 1280 : cam_stride;
    DmaHeapBuf enc_cma;
    rga_buffer_handle_t enc_cma_rga = 0;
    MppBuffer enc_cma_mpp = nullptr;

    bool rga_ok = true;
    for (int i = 0; i < nbuf; ++i) {
        im_handle_param_t p{};
        p.width = cam_stride;
        p.height = cam_h;
        p.format = RK_FORMAT_YCbCr_420_SP;
        cambufs[i].rga_handle = importbuffer_fd(cambufs[i].dmabuf_fd, &p);
        if (!cambufs[i].rga_handle) {
            std::fprintf(stderr, "RGA: importbuffer_fd v4l2[%d] fd=%d failed\n", i, cambufs[i].dmabuf_fd);
            rga_ok = false;
        }
    }

    rga_buffer_handle_t rknn_rga_handles[2] = {0, 0};
    for (int s = 0; s < 2; ++s) {
        im_handle_param_t p{};
        p.width = static_cast<uint32_t>(rknn.model_width());
        p.height = static_cast<uint32_t>(rknn.model_height());
        p.format = RK_FORMAT_RGB_888;
        rknn_rga_handles[s] = importbuffer_fd(rknn.input_dmabuf_fd(s), &p);
        if (!rknn_rga_handles[s]) {
            std::fprintf(stderr, "RGA: importbuffer_fd rknn[%d] fd=%d failed\n", s, rknn.input_dmabuf_fd(s));
            rga_ok = false;
        }
    }

    rga_buffer_handle_t prev_cma_rga = 0;
    {
        im_handle_param_t p{};
        p.width = prev_w;
        p.height = prev_h;
        p.format = RK_FORMAT_BGRA_8888;
        prev_cma_rga = importbuffer_fd(prev_cma.fd, &p);
        if (!prev_cma_rga) {
            std::fprintf(stderr, "RGA: importbuffer_fd prev_cma fd=%d failed\n", prev_cma.fd);
            rga_ok = false;
        }
    }

    if (need_enc_scale) {
        if (!enc_cma.alloc(static_cast<size_t>(enc_stride) * enc_h * 3 / 2)) {
            std::fprintf(stderr, "DMA-HEAP: failed to alloc enc_cma\n");
            return 1;
        }
        im_handle_param_t p{};
        p.width = enc_stride;
        p.height = enc_h;
        p.format = RK_FORMAT_YCbCr_420_SP;
        enc_cma_rga = importbuffer_fd(enc_cma.fd, &p);
        if (!enc_cma_rga) {
            std::fprintf(stderr, "RGA: importbuffer_fd enc_cma failed\n");
            rga_ok = false;
        }
    }

    if (!rga_ok) {
        std::fprintf(stderr, "RGA2 initialization failed! Check /dev/rga.\n");
        return 1;
    }
    std::fprintf(stderr, "RGA2 DMA-BUF handles ready: V4L2(%d) -> RKNN(2 DRM-GEM) + Preview(CMA fd=%d) + Enc(%ux%u)\n",
                 nbuf, prev_cma.fd, enc_w, enc_h);

    // 5. Init MPP Hardware H.264 encoder (ZERO-COPY DMA-BUF!)
    MppH264Encoder mpp;
    if (!mpp.init(enc_w, enc_h, enc_stride, enc_h, 30, 2000000)) {
        std::fprintf(stderr, "MPP H.264 encoder init failed!\n");
        return 1;
    }
    if (need_enc_scale) {
        enc_cma_mpp = mpp.import_dmabuf(enc_cma.fd, enc_cma.size);
        if (!enc_cma_mpp) {
            std::fprintf(stderr, "MPP: import_dmabuf enc_cma failed\n");
            return 1;
        }
    } else {
        for (int i = 0; i < nbuf; ++i) {
            cambufs[i].mpp_buf = mpp.import_dmabuf(cambufs[i].dmabuf_fd, cambufs[i].len);
            if (!cambufs[i].mpp_buf) {
                std::fprintf(stderr, "MPP: import_dmabuf v4l2[%d] failed\n", i);
                return 1;
            }
        }
    }

    // 6. Init 30-second H.264 Ring Buffer + RTSP/HTTP-fMP4 Stream Server
    vision::H264RingBuffer ring(30.0);
    ring.set_video_params(static_cast<uint16_t>(enc_w), static_cast<uint16_t>(enc_h), clip_dir);

    std::mutex stdout_mu;
    auto emit_json = [&](const std::string& line) {
        std::lock_guard<std::mutex> lk(stdout_mu);
        std::fwrite(line.data(), 1, line.size(), stdout);
        std::fputc('\n', stdout);
        std::fflush(stdout);
    };

    ring.set_clip_callback([&](const vision::ClipResult& r) {
        std::ostringstream os;
        os << "{\"event\":\"clip\",\"ok\":" << (r.ok ? "true" : "false")
           << ",\"file\":\"" << json_escape(r.filename) << "\""
           << ",\"path\":\"" << json_escape(r.full_path) << "\""
           << ",\"reason\":\"" << json_escape(r.reason) << "\""
           << ",\"frames\":" << r.frame_count
           << ",\"bytes\":" << r.file_bytes
           << ",\"duration_sec\":" << std::fixed << std::setprecision(2) << r.duration_sec
           << ",\"write_ms\":" << std::fixed << std::setprecision(1) << r.write_ms << "}";
        emit_json(os.str());
    });

    std::mutex state_mu;
    std::vector<vision::Detection> latest_dets;
    std::atomic<bool> auto_trigger{auto_trigger_init};
    std::atomic<bool> npu_enabled{npu_init};
    std::string active_mode = mode_init;
    double active_vp[4] = {vp_x, vp_y, vp_w, vp_h};
    uint64_t last_auto_trigger_us = 0;

    std::atomic<double> m_cap_fps{0.0};
    std::atomic<double> m_npu_fps{0.0};
    std::atomic<double> m_npu_ms{0.0};
    std::atomic<double> m_rga_npu_ms{0.0};
    std::atomic<double> m_rga_prev_ms{0.0};
    std::atomic<double> m_mpp_ms{0.0};
    std::atomic<double> m_bitrate_kbps{0.0};

    std::atomic<uint64_t> total_cap_frames{0};
    std::atomic<uint64_t> total_npu_frames{0};
    std::atomic<uint64_t> total_mpp_frames{0};
    std::atomic<uint64_t> total_mpp_bytes{0};
    std::atomic<double> sum_rga_npu_ms{0.0};
    std::atomic<double> sum_rga_prev_ms{0.0};
    std::atomic<double> sum_npu_ms{0.0};
    std::atomic<double> sum_mpp_ms{0.0};

    vision::StreamServer stream_srv(rtsp_port, http_port);
    auto build_status_json = [&]() -> std::string {
        auto rs = ring.stats();
        auto clips = list_clips(clip_dir);
        std::vector<vision::Detection> dets;
        std::string cur_mode;
        double cur_vp[4];
        {
            std::lock_guard<std::mutex> lk(state_mu);
            dets = latest_dets;
            cur_mode = active_mode;
            std::memcpy(cur_vp, active_vp, sizeof(cur_vp));
        }
        std::ostringstream os;
        os << std::fixed;
        os << "{\"event\":\"status\",\"active\":true"
           << ",\"mode\":\"" << json_escape(cur_mode) << "\""
           << ",\"npu_enabled\":" << (npu_enabled.load() ? "true" : "false")
           << ",\"viewport\":{\"x\":" << std::setprecision(4) << cur_vp[0]
           << ",\"y\":" << cur_vp[1] << ",\"w\":" << cur_vp[2] << ",\"h\":" << cur_vp[3] << "}"
           << ",\"width\":" << enc_w << ",\"height\":" << enc_h
           << ",\"cap_fps\":" << std::setprecision(1) << m_cap_fps.load()
           << ",\"npu_fps\":" << std::setprecision(1) << m_npu_fps.load()
           << ",\"npu_ms\":" << std::setprecision(2) << m_npu_ms.load()
           << ",\"rga_npu_ms\":" << std::setprecision(2) << m_rga_npu_ms.load()
           << ",\"rga_prev_ms\":" << std::setprecision(2) << m_rga_prev_ms.load()
           << ",\"mpp_ms\":" << std::setprecision(2) << m_mpp_ms.load()
           << ",\"bitrate_kbps\":" << std::setprecision(0) << m_bitrate_kbps.load()
           << ",\"ring_sec\":" << std::setprecision(1) << rs.duration_sec
           << ",\"ring_frames\":" << rs.frames
           << ",\"ring_bytes\":" << rs.bytes
           << ",\"recording_post\":" << (rs.recording_post ? "true" : "false")
           << ",\"clips_saved\":" << rs.clips_saved
           << ",\"last_clip\":\"" << json_escape(rs.last_clip) << "\""
           << ",\"sd_card\":" << (sd_mounted ? "true" : "false")
           << ",\"clip_dir\":\"" << json_escape(clip_dir) << "\""
           << ",\"auto_trigger\":" << (auto_trigger.load() ? "true" : "false")
           << ",\"rtsp_port\":" << rtsp_port
           << ",\"http_port\":" << http_port
           << ",\"rtsp_clients\":" << stream_srv.rtsp_client_count()
           << ",\"http_clients\":" << stream_srv.http_client_count()
           << ",\"detections\":[";
        for (size_t i = 0; i < dets.size(); ++i) {
            if (i) os << ',';
            os << "{\"label\":\"" << json_escape(dets[i].label) << "\""
               << ",\"score\":" << std::setprecision(3) << dets[i].score
               << ",\"x\":" << std::setprecision(4) << dets[i].x
               << ",\"y\":" << std::setprecision(4) << dets[i].y
               << ",\"w\":" << std::setprecision(4) << dets[i].w
               << ",\"h\":" << std::setprecision(4) << dets[i].h << "}";
        }
        os << "],\"clips\":[";
        for (size_t i = 0; i < clips.size() && i < 12; ++i) {
            if (i) os << ',';
            os << "\"" << json_escape(clips[i]) << "\"";
        }
        os << "]}";
        return os.str();
    };

    stream_srv.set_callbacks(
        build_status_json,
        [&](const std::string& reason) { return ring.trigger(reason, 10.0, 5.0); },
        [&]() { mpp.request_idr(); },
        clip_dir,
        static_cast<uint16_t>(enc_w), static_cast<uint16_t>(enc_h));
    if (enable_stream) {
        stream_srv.start();
        std::fprintf(stderr, "Streaming ready: rtsp://0.0.0.0:%d/live  http://0.0.0.0:%d/\n",
                     rtsp_port, http_port);
    }

    // 7. Async NPU inference worker thread
    std::mutex npu_mu;
    std::condition_variable npu_cv;
    bool slot_ready[2] = {false, false};
    int next_write_slot = 0;

    std::thread npu_thread([&]() {
        uint64_t win_frames = 0;
        auto win_t0 = Clock::now();
        while (!g_stop) {
            int run_slot = -1;
            {
                std::unique_lock<std::mutex> lk(npu_mu);
                npu_cv.wait_for(lk, std::chrono::milliseconds(100), [&]() {
                    return g_stop.load() || slot_ready[0] || slot_ready[1];
                });
                if (g_stop) break;
                if (slot_ready[0]) run_slot = 0;
                else if (slot_ready[1]) run_slot = 1;
                else continue;
            }

            auto t0 = Clock::now();
            std::vector<vision::Detection> dets;
            bool ok = rknn.infer_slot(run_slot, lb, conf_thresh, 0.45f, dets);
            double ms = std::chrono::duration<double, std::milli>(Clock::now() - t0).count();

            {
                std::lock_guard<std::mutex> lk(npu_mu);
                slot_ready[run_slot] = false;
            }

            if (ok) {
                total_npu_frames++;
                double prev_sum = sum_npu_ms.load();
                while (!sum_npu_ms.compare_exchange_weak(prev_sum, prev_sum + ms)) {}
                m_npu_ms.store(ms);
                win_frames++;

                auto now_t = Clock::now();
                double dt = std::chrono::duration<double>(now_t - win_t0).count();
                if (dt >= 0.5) {
                    m_npu_fps.store(win_frames / dt);
                    win_frames = 0;
                    win_t0 = now_t;
                }

                bool has_target = !dets.empty();
                {
                    std::lock_guard<std::mutex> lk(state_mu);
                    latest_dets = std::move(dets);
                }

                if (has_target && auto_trigger.load()) {
                    uint64_t ts = now_us();
                    if (ts > last_auto_trigger_us + 20000000ULL) {
                        last_auto_trigger_us = ts;
                        ring.trigger("ai_detect", 10.0, 5.0);
                    }
                }
            }
        }
    });

    // 8. Stdin command listener
    std::thread stdin_thread([&]() {
        if (benchmark_sec > 0.0) return;
        std::string line;
        while (!g_stop && std::getline(std::cin, line)) {
            if (line == "QUIT") {
                g_stop = true;
                break;
            } else if (line.rfind("TRIGGER_NOW", 0) == 0) {
                std::string reason = line.size() > 12 ? line.substr(12) : "manual";
                ring.trigger(reason, 15.0, 0.0);
            } else if (line.rfind("TRIGGER", 0) == 0) {
                std::string reason = line.size() > 8 ? line.substr(8) : "manual";
                ring.trigger(reason, 10.0, 5.0);
            } else if (line == "AUTO_TRIGGER 1") {
                auto_trigger = true;
            } else if (line == "AUTO_TRIGGER 0") {
                auto_trigger = false;
            } else if (line == "SET_NPU 1") {
                npu_enabled = true;
            } else if (line == "SET_NPU 0") {
                npu_enabled = false;
                std::lock_guard<std::mutex> lk(state_mu);
                latest_dets.clear();
            } else if (line.rfind("VIEWPORT ", 0) == 0) {
                double x = 0, y = 0, w = 0, h = 0;
                char mbuf[32] = "pipeline";
                if (std::sscanf(line.c_str() + 9, "%lf %lf %lf %lf %31s", &x, &y, &w, &h, mbuf) >= 4) {
                    std::lock_guard<std::mutex> lk(state_mu);
                    active_vp[0] = x; active_vp[1] = y; active_vp[2] = w; active_vp[3] = h;
                    active_mode = mbuf;
                }
            } else if (line == "FORCE_IDR") {
                mpp.request_idr();
            }
        }
    });

    // 9. Start V4L2 capture stream
    if (xioctl(vfd, VIDIOC_STREAMON, &fmt.type) < 0) {
        std::perror("VIDIOC_STREAMON");
        g_stop = true;
    }

    emit_json("{\"event\":\"ready\",\"shm\":\"" + shm_path + "\"}");

    auto bench_start = Clock::now();
    auto win_t0 = bench_start;
    auto last_emit = bench_start;
    uint64_t win_cap = 0;
    uint64_t win_h264_bytes = 0;
    uint32_t prev_write_slot = 0;
    std::vector<uint8_t> h264_pkt;

    while (!g_stop) {
        if (benchmark_sec > 0.0) {
            double elapsed = std::chrono::duration<double>(Clock::now() - bench_start).count();
            if (elapsed >= benchmark_sec) break;
        }

        pollfd pfd{vfd, POLLIN, 0};
        int pr = poll(&pfd, 1, 500);
        if (pr <= 0) continue;

        v4l2_plane planes[VIDEO_MAX_PLANES]{};
        v4l2_buffer buf{};
        buf.type = fmt.type;
        buf.memory = V4L2_MEMORY_MMAP;
        buf.length = VIDEO_MAX_PLANES;
        buf.m.planes = planes;
        if (xioctl(vfd, VIDIOC_DQBUF, &buf) < 0) continue;

        int idx = static_cast<int>(buf.index);
        uint64_t pts = now_us();
        uint64_t fnum = total_cap_frames.fetch_add(1);
        win_cap++;

        if ((fnum % 5) == 2 && ae.fd >= 0) {
            ae.update(cam_w, cam_h, cam_stride,
                      static_cast<const uint8_t*>(cambufs[idx].ptr) + planes[0].data_offset);
        }

        rga_buffer_t src_rga = wrapbuffer_handle(
            cambufs[idx].rga_handle,
            static_cast<int>(cam_w), static_cast<int>(cam_h),
            RK_FORMAT_YCbCr_420_SP,
            static_cast<int>(cam_stride), static_cast<int>(cam_h));

        // Branch A: RGA2 hardware NV12 -> BGRA8888 (640x480) into CMA DMA-BUF, publish to double-buffered SHM
        {
            auto t0 = Clock::now();
            rga_buffer_t dst_prev = wrapbuffer_handle(
                prev_cma_rga,
                static_cast<int>(prev_w), static_cast<int>(prev_h),
                RK_FORMAT_BGRA_8888);
            rga_buffer_t pat{};
            im_rect srect{0, 0, static_cast<int>(cam_w), static_cast<int>(cam_h)};
            im_rect drect{0, 0, static_cast<int>(prev_w), static_cast<int>(prev_h)};
            im_rect prect{};
            IM_STATUS st = improcess(src_rga, dst_prev, pat, srect, drect, prect, IM_SYNC);
            if (st == IM_STATUS_SUCCESS) {
                prev_cma.sync_cpu_start();
                prev_write_slot ^= 1;
                std::memcpy(prev_slot_ptr[prev_write_slot], prev_cma.ptr, prev_bytes);
                prev_cma.sync_cpu_end();
                shm_hdr->pts_us = pts;
                shm_hdr->active_slot.store(prev_write_slot, std::memory_order_release);
                shm_hdr->seq.fetch_add(1, std::memory_order_release);
                double ms = std::chrono::duration<double, std::milli>(Clock::now() - t0).count();
                m_rga_prev_ms.store(ms);
                double ps = sum_rga_prev_ms.load();
                while (!sum_rga_prev_ms.compare_exchange_weak(ps, ps + ms)) {}
            } else if (fnum < 3) {
                std::fprintf(stderr, "RGA prev failed: %s\n", imStrError(st));
            }
        }

        // Branch B: RGA2 hardware NV12 -> RGB888 letterbox directly into RKNN DRM-GEM DMA-BUF fd (ZERO-COPY!)
        if (npu_enabled.load()) {
            int target_slot = -1;
            {
                std::lock_guard<std::mutex> lk(npu_mu);
                if (!slot_ready[next_write_slot]) {
                    target_slot = next_write_slot;
                }
            }
            if (target_slot >= 0) {
                auto t0 = Clock::now();
                rga_buffer_t dst_npu = wrapbuffer_handle(
                    rknn_rga_handles[target_slot],
                    rknn.model_width(), rknn.model_height(),
                    RK_FORMAT_RGB_888);
                rga_buffer_t pat{};
                im_rect srect{0, 0, static_cast<int>(cam_w), static_cast<int>(cam_h)};
                im_rect drect{lb.x_pad, lb.y_pad, lb.scaled_w, lb.scaled_h};
                im_rect prect{};
                IM_STATUS st = improcess(src_rga, dst_npu, pat, srect, drect, prect, IM_SYNC);
                double ms = std::chrono::duration<double, std::milli>(Clock::now() - t0).count();
                if (st == IM_STATUS_SUCCESS) {
                    m_rga_npu_ms.store(ms);
                    double ps = sum_rga_npu_ms.load();
                    while (!sum_rga_npu_ms.compare_exchange_weak(ps, ps + ms)) {}
                    {
                        std::lock_guard<std::mutex> lk(npu_mu);
                        slot_ready[target_slot] = true;
                        next_write_slot = target_slot ^ 1;
                    }
                    npu_cv.notify_one();
                } else if (fnum < 3) {
                    std::fprintf(stderr, "RGA npu failed: %s\n", imStrError(st));
                }
            }
        }

        // Branch C: MPP Hardware H.264 Encoding directly from DMA-BUF fd (ZERO-COPY!)
        {
            auto t0 = Clock::now();
            MppBuffer enc_in = cambufs[idx].mpp_buf;
            bool enc_ready = true;
            if (need_enc_scale) {
                rga_buffer_t dst_enc = wrapbuffer_handle(
                    enc_cma_rga,
                    static_cast<int>(enc_w), static_cast<int>(enc_h),
                    RK_FORMAT_YCbCr_420_SP,
                    static_cast<int>(enc_stride), static_cast<int>(enc_h));
                IM_STATUS st = imresize(src_rga, dst_enc);
                enc_ready = (st == IM_STATUS_SUCCESS);
                enc_in = enc_cma_mpp;
            }
            bool is_idr = false;
            if (enc_ready && mpp.encode_dmabuf(enc_in, pts, h264_pkt, is_idr)) {
                double ms = std::chrono::duration<double, std::milli>(Clock::now() - t0).count();
                total_mpp_frames++;
                total_mpp_bytes += h264_pkt.size();
                win_h264_bytes += h264_pkt.size();
                m_mpp_ms.store(ms);
                double ps = sum_mpp_ms.load();
                while (!sum_mpp_ms.compare_exchange_weak(ps, ps + ms)) {}

                ring.push(h264_pkt.data(), h264_pkt.size(), pts, is_idr);
                if (enable_stream) {
                    stream_srv.push_h264(h264_pkt.data(), h264_pkt.size(), pts, is_idr);
                }
            }
        }

        xioctl(vfd, VIDIOC_QBUF, &buf);

        auto now_t = Clock::now();
        double wdt = std::chrono::duration<double>(now_t - win_t0).count();
        if (wdt >= 0.5) {
            m_cap_fps.store(win_cap / wdt);
            m_bitrate_kbps.store((win_h264_bytes * 8.0 / 1000.0) / wdt);
            win_cap = 0;
            win_h264_bytes = 0;
            win_t0 = now_t;
        }
        if (benchmark_sec <= 0.0 &&
            std::chrono::duration<double>(now_t - last_emit).count() >= 0.12) {
            emit_json(build_status_json());
            last_emit = now_t;
        }
    }

    g_stop = true;
    npu_cv.notify_all();
    if (npu_thread.joinable()) npu_thread.join();
    stream_srv.stop();

    if (benchmark_sec > 0.0) {
        double elapsed = std::chrono::duration<double>(Clock::now() - bench_start).count();
        uint64_t cf = total_cap_frames.load();
        uint64_t nf = total_npu_frames.load();
        uint64_t mf = total_mpp_frames.load();
        uint64_t mb = total_mpp_bytes.load();
        auto rs = ring.stats();
        std::printf(
            "BENCHMARK_SUMMARY elapsed=%.2fs cap_frames=%llu cap_fps=%.2f "
            "npu_frames=%llu npu_fps=%.2f avg_npu_ms=%.2f "
            "avg_rga_npu_ms=%.2f avg_rga_prev_ms=%.2f "
            "mpp_frames=%llu mpp_fps=%.2f avg_mpp_ms=%.2f mpp_kbps=%.1f "
            "ring_sec=%.2f ring_bytes=%zu\n",
            elapsed,
            static_cast<unsigned long long>(cf), cf / std::max(elapsed, 0.001),
            static_cast<unsigned long long>(nf), nf / std::max(elapsed, 0.001),
            nf ? sum_npu_ms.load() / nf : 0.0,
            nf ? sum_rga_npu_ms.load() / nf : 0.0,
            cf ? sum_rga_prev_ms.load() / cf : 0.0,
            static_cast<unsigned long long>(mf), mf / std::max(elapsed, 0.001),
            mf ? sum_mpp_ms.load() / mf : 0.0,
            (mb * 8.0 / 1000.0) / std::max(elapsed, 0.001),
            rs.duration_sec, rs.bytes);

        std::atomic<bool> dump_done{false};
        vision::ClipResult dump_res;
        ring.set_clip_callback([&](const vision::ClipResult& r) {
            dump_res = r;
            dump_done = true;
        });
        if (ring.trigger("bench", 10.0, 0.0)) {
            for (int w = 0; w < 50 && !dump_done; ++w) usleep(100000);
            if (dump_done) {
                std::printf("BENCHMARK_CLIP ok=%d path=%s frames=%zu bytes=%zu dur=%.2fs write_ms=%.1f sd=%d\n",
                            dump_res.ok ? 1 : 0, dump_res.full_path.c_str(), dump_res.frame_count,
                            dump_res.file_bytes, dump_res.duration_sec, dump_res.write_ms, sd_mounted ? 1 : 0);
            }
        }
    }

    xioctl(vfd, VIDIOC_STREAMOFF, &fmt.type);
    if (prev_cma_rga) releasebuffer_handle(prev_cma_rga);
    if (enc_cma_rga) releasebuffer_handle(enc_cma_rga);
    if (enc_cma_mpp) mpp_buffer_put(enc_cma_mpp);
    for (int s = 0; s < 2; ++s) {
        if (rknn_rga_handles[s]) releasebuffer_handle(rknn_rga_handles[s]);
    }
    for (int i = 0; i < nbuf; ++i) {
        if (cambufs[i].rga_handle) releasebuffer_handle(cambufs[i].rga_handle);
        if (cambufs[i].mpp_buf) mpp_buffer_put(cambufs[i].mpp_buf);
        if (cambufs[i].dmabuf_fd >= 0) close(cambufs[i].dmabuf_fd);
        if (cambufs[i].ptr && cambufs[i].ptr != MAP_FAILED) munmap(cambufs[i].ptr, cambufs[i].len);
    }
    close(vfd);
    munmap(shm_base, shm_size);
    close(shm_fd);
    if (stdin_thread.joinable()) stdin_thread.detach();
    return 0;
}
