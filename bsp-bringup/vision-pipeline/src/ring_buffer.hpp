#pragma once

#include "mp4_muxer.hpp"

#include <atomic>
#include <chrono>
#include <ctime>
#include <deque>
#include <functional>
#include <mutex>
#include <string>
#include <sys/stat.h>
#include <thread>
#include <vector>

namespace vision {

struct ClipResult {
    std::string filename;
    std::string full_path;
    std::string reason;
    size_t frame_count = 0;
    size_t file_bytes = 0;
    double duration_sec = 0.0;
    double write_ms = 0.0;
    bool ok = false;
};

class H264RingBuffer {
public:
    explicit H264RingBuffer(double max_seconds = 30.0)
        : max_duration_us_(static_cast<uint64_t>(max_seconds * 1e6)) {}

    void set_video_params(uint16_t width, uint16_t height, const std::string& clip_dir) {
        std::lock_guard<std::mutex> lk(mu_);
        width_ = width;
        height_ = height;
        clip_dir_ = clip_dir;
    }

    void set_clip_callback(std::function<void(const ClipResult&)> cb) {
        std::lock_guard<std::mutex> lk(mu_);
        on_clip_ = std::move(cb);
    }

    void push(const uint8_t* annexb_data, size_t len, uint64_t pts_us, bool is_idr) {
        auto nals = parse_annexb(annexb_data, len);
        std::vector<uint8_t> new_sps, new_pps;
        for (const auto& n : nals) {
            if (n.type == 7) new_sps.assign(n.data, n.data + n.size);
            if (n.type == 8) new_pps.assign(n.data, n.data + n.size);
        }

        std::vector<H264AccessUnit> to_dump;
        std::string dump_reason;
        std::vector<uint8_t> dump_sps, dump_pps;
        uint16_t dump_w = 0, dump_h = 0;
        std::string dump_dir;
        std::function<void(const ClipResult&)> cb;

        {
            std::lock_guard<std::mutex> lk(mu_);
            if (!new_sps.empty()) sps_ = std::move(new_sps);
            if (!new_pps.empty()) pps_ = std::move(new_pps);

            H264AccessUnit au;
            au.annexb.assign(annexb_data, annexb_data + len);
            au.pts_us = pts_us;
            au.is_idr = is_idr;
            total_bytes_ += au.annexb.size();
            ring_.push_back(std::move(au));

            // Keep ring bounded to max_duration_us_ while keeping an IDR near the head.
            while (ring_.size() > 60 &&
                   ring_.back().pts_us > ring_.front().pts_us + max_duration_us_) {
                total_bytes_ -= ring_.front().annexb.size();
                ring_.pop_front();
            }

            if (pending_active_ && pts_us >= pending_end_pts_us_) {
                pending_active_ = false;
                for (const auto& f : ring_) {
                    if (f.pts_us >= pending_start_pts_us_ && f.pts_us <= pending_end_pts_us_) {
                        to_dump.push_back(f);
                    }
                }
                dump_reason = pending_reason_;
                dump_sps = sps_;
                dump_pps = pps_;
                dump_w = width_;
                dump_h = height_;
                dump_dir = clip_dir_;
                cb = on_clip_;
            }
        }

        if (!to_dump.empty()) {
            launch_writer(std::move(to_dump), dump_reason, dump_w, dump_h,
                          std::move(dump_sps), std::move(dump_pps), dump_dir, std::move(cb));
        }
    }

    // Trigger evidence capture: pre_sec before now + post_sec after now.
    // If post_sec <= 0, dumps immediately in background thread.
    bool trigger(const std::string& reason, double pre_sec = 10.0, double post_sec = 5.0) {
        std::vector<H264AccessUnit> to_dump;
        std::vector<uint8_t> dump_sps, dump_pps;
        uint16_t dump_w = 0, dump_h = 0;
        std::string dump_dir;
        std::function<void(const ClipResult&)> cb;

        {
            std::lock_guard<std::mutex> lk(mu_);
            if (ring_.empty() || pending_active_) return false;
            uint64_t now_pts = ring_.back().pts_us;
            uint64_t pre_us = static_cast<uint64_t>(pre_sec * 1e6);
            uint64_t start_pts = now_pts > pre_us ? now_pts - pre_us : 0;

            if (post_sec > 0.05) {
                pending_active_ = true;
                pending_reason_ = reason;
                pending_start_pts_us_ = start_pts;
                pending_end_pts_us_ = now_pts + static_cast<uint64_t>(post_sec * 1e6);
                return true;
            }
            for (const auto& f : ring_) {
                if (f.pts_us >= start_pts) to_dump.push_back(f);
            }
            dump_sps = sps_;
            dump_pps = pps_;
            dump_w = width_;
            dump_h = height_;
            dump_dir = clip_dir_;
            cb = on_clip_;
        }

        if (to_dump.empty()) return false;
        launch_writer(std::move(to_dump), reason, dump_w, dump_h,
                      std::move(dump_sps), std::move(dump_pps), dump_dir, std::move(cb));
        return true;
    }

    struct Stats {
        size_t frames = 0;
        size_t bytes = 0;
        double duration_sec = 0.0;
        bool recording_post = false;
        int clips_saved = 0;
        std::string last_clip;
    };

    Stats stats() const {
        std::lock_guard<std::mutex> lk(mu_);
        Stats s;
        s.frames = ring_.size();
        s.bytes = total_bytes_;
        if (ring_.size() >= 2 && ring_.back().pts_us > ring_.front().pts_us) {
            s.duration_sec = (ring_.back().pts_us - ring_.front().pts_us) / 1e6;
        }
        s.recording_post = pending_active_;
        s.clips_saved = clips_saved_;
        s.last_clip = last_clip_;
        return s;
    }

    bool get_sps_pps(std::vector<uint8_t>& sps, std::vector<uint8_t>& pps) const {
        std::lock_guard<std::mutex> lk(mu_);
        if (sps_.empty() || pps_.empty()) return false;
        sps = sps_;
        pps = pps_;
        return true;
    }

private:
    void launch_writer(std::vector<H264AccessUnit> frames, std::string reason,
                       uint16_t w, uint16_t h,
                       std::vector<uint8_t> sps, std::vector<uint8_t> pps,
                       std::string dir, std::function<void(const ClipResult&)> cb) {
        std::thread([this, frames = std::move(frames), reason = std::move(reason),
                     w, h, sps = std::move(sps), pps = std::move(pps),
                     dir = std::move(dir), cb = std::move(cb)]() {
            auto t0 = std::chrono::steady_clock::now();
            mkdir(dir.c_str(), 0755);

            std::time_t now = std::time(nullptr);
            std::tm tm_now{};
            localtime_r(&now, &tm_now);
            char ts[32];
            std::strftime(ts, sizeof(ts), "%Y%m%d_%H%M%S", &tm_now);

            std::string safe_reason;
            for (char c : reason) {
                if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                    (c >= '0' && c <= '9') || c == '_' || c == '-') {
                    safe_reason.push_back(c);
                }
            }
            if (safe_reason.empty()) safe_reason = "event";

            ClipResult res;
            res.reason = reason;
            res.filename = std::string("clip_") + ts + "_" + safe_reason + ".mp4";
            res.full_path = dir + "/" + res.filename;
            res.frame_count = frames.size();
            if (frames.size() >= 2 && frames.back().pts_us > frames.front().pts_us) {
                res.duration_sec = (frames.back().pts_us - frames.front().pts_us) / 1e6;
            }

            std::string tmp_path = res.full_path + ".tmp";
            res.ok = write_mp4_file(tmp_path, w, h, sps, pps, frames);
            if (res.ok) {
                std::rename(tmp_path.c_str(), res.full_path.c_str());
                struct stat st{};
                if (stat(res.full_path.c_str(), &st) == 0) {
                    res.file_bytes = static_cast<size_t>(st.st_size);
                }
            }
            auto t1 = std::chrono::steady_clock::now();
            res.write_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();

            if (res.ok) {
                std::lock_guard<std::mutex> lk(mu_);
                clips_saved_++;
                last_clip_ = res.filename;
            }
            if (cb) cb(res);
        }).detach();
    }

    uint64_t max_duration_us_;
    mutable std::mutex mu_;
    std::deque<H264AccessUnit> ring_;
    size_t total_bytes_ = 0;
    std::vector<uint8_t> sps_;
    std::vector<uint8_t> pps_;
    uint16_t width_ = 640;
    uint16_t height_ = 480;
    std::string clip_dir_ = "/tmp";
    bool pending_active_ = false;
    std::string pending_reason_;
    uint64_t pending_start_pts_us_ = 0;
    uint64_t pending_end_pts_us_ = 0;
    int clips_saved_ = 0;
    std::string last_clip_;
    std::function<void(const ClipResult&)> on_clip_;
};

} // namespace vision
