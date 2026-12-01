#pragma once

#include "mp4_muxer.hpp"

#include <arpa/inet.h>
#include <atomic>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <dirent.h>
#include <fcntl.h>
#include <functional>
#include <memory>
#include <mutex>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sstream>
#include <string>
#include <sys/socket.h>
#include <sys/stat.h>
#include <thread>
#include <unistd.h>
#include <vector>

namespace vision {

inline std::string base64_encode(const uint8_t* data, size_t len) {
    static const char tbl[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    std::string out;
    out.reserve(((len + 2) / 3) * 4);
    for (size_t i = 0; i < len; i += 3) {
        uint32_t v = static_cast<uint32_t>(data[i]) << 16;
        if (i + 1 < len) v |= static_cast<uint32_t>(data[i + 1]) << 8;
        if (i + 2 < len) v |= static_cast<uint32_t>(data[i + 2]);
        out.push_back(tbl[(v >> 18) & 63]);
        out.push_back(tbl[(v >> 12) & 63]);
        out.push_back(i + 1 < len ? tbl[(v >> 6) & 63] : '=');
        out.push_back(i + 2 < len ? tbl[v & 63] : '=');
    }
    return out;
}

inline bool send_all(int fd, const void* buf, size_t len) {
    const auto* p = static_cast<const uint8_t*>(buf);
    while (len > 0) {
        ssize_t n = send(fd, p, len, MSG_NOSIGNAL);
        if (n <= 0) {
            if (n < 0 && errno == EINTR) continue;
            return false;
        }
        p += n;
        len -= static_cast<size_t>(n);
    }
    return true;
}

class StreamServer {
public:
    StreamServer(int rtsp_port = 8554, int http_port = 8555)
        : rtsp_port_(rtsp_port), http_port_(http_port) {}

    ~StreamServer() { stop(); }

    void set_callbacks(std::function<std::string()> status_cb,
                       std::function<bool(const std::string&)> trigger_cb,
                       std::function<void()> force_idr_cb,
                       const std::string& clip_dir,
                       uint16_t width, uint16_t height) {
        status_cb_ = std::move(status_cb);
        trigger_cb_ = std::move(trigger_cb);
        force_idr_cb_ = std::move(force_idr_cb);
        clip_dir_ = clip_dir;
        width_ = width;
        height_ = height;
    }

    bool start() {
        running_ = true;
        rtsp_listen_fd_ = create_listen_socket(rtsp_port_);
        http_listen_fd_ = create_listen_socket(http_port_);
        if (rtsp_listen_fd_ >= 0) {
            rtsp_thread_ = std::thread(&StreamServer::rtsp_accept_loop, this);
        }
        if (http_listen_fd_ >= 0) {
            http_thread_ = std::thread(&StreamServer::http_accept_loop, this);
        }
        return rtsp_listen_fd_ >= 0 || http_listen_fd_ >= 0;
    }

    void stop() {
        running_ = false;
        if (rtsp_listen_fd_ >= 0) { shutdown(rtsp_listen_fd_, SHUT_RDWR); close(rtsp_listen_fd_); rtsp_listen_fd_ = -1; }
        if (http_listen_fd_ >= 0) { shutdown(http_listen_fd_, SHUT_RDWR); close(http_listen_fd_); http_listen_fd_ = -1; }
        {
            std::lock_guard<std::mutex> lk(clients_mu_);
            for (auto& c : rtsp_clients_) { shutdown(c->fd, SHUT_RDWR); close(c->fd); }
            rtsp_clients_.clear();
            for (auto& c : http_clients_) { shutdown(c->fd, SHUT_RDWR); close(c->fd); }
            http_clients_.clear();
        }
        if (rtsp_thread_.joinable()) rtsp_thread_.join();
        if (http_thread_.joinable()) http_thread_.join();
    }

    // Push a newly encoded Annex-B H.264 access unit to all active RTSP & HTTP-fMP4 clients.
    void push_h264(const uint8_t* annexb, size_t len, uint64_t pts_us, bool is_idr) {
        auto nals = parse_annexb(annexb, len);
        {
            std::lock_guard<std::mutex> lk(param_mu_);
            for (const auto& n : nals) {
                if (n.type == 7) sps_.assign(n.data, n.data + n.size);
                if (n.type == 8) pps_.assign(n.data, n.data + n.size);
            }
        }

        std::lock_guard<std::mutex> lk(clients_mu_);
        if (rtsp_clients_.empty() && http_clients_.empty()) return;

        // 1. Fan-out to RTSP clients (RFC 6184 H.264 RTP)
        if (!rtsp_clients_.empty()) {
            uint32_t rtp_ts = static_cast<uint32_t>((pts_us * 90) / 1000);
            for (auto it = rtsp_clients_.begin(); it != rtsp_clients_.end();) {
                auto& c = *it;
                if (!c->playing) { ++it; continue; }
                if (!c->got_idr) {
                    if (!is_idr) { ++it; continue; }
                    c->got_idr = true;
                }
                bool ok = send_nals_rtp(*c, nals, rtp_ts);
                if (!ok) {
                    close(c->fd);
                    if (c->udp_fd >= 0) close(c->udp_fd);
                    it = rtsp_clients_.erase(it);
                } else {
                    ++it;
                }
            }
        }

        // 2. Fan-out to HTTP fragmented-MP4 (MSE) clients
        if (!http_clients_.empty()) {
            std::vector<uint8_t> avcc = annexb_to_avcc_sample(annexb, len, false);
            if (!avcc.empty()) {
                std::vector<uint8_t> sps, pps;
                {
                    std::lock_guard<std::mutex> plk(param_mu_);
                    sps = sps_;
                    pps = pps_;
                }
                for (auto it = http_clients_.begin(); it != http_clients_.end();) {
                    auto& c = *it;
                    bool ok = true;
                    if (!c->sent_init) {
                        if (!is_idr || sps.empty() || pps.empty()) { ++it; continue; }
                        auto init_seg = build_fmp4_init(width_, height_, sps, pps);
                        ok = send_chunk(c->fd, init_seg.data(), init_seg.size());
                        c->sent_init = true;
                        c->base_pts_us = pts_us;
                        c->last_pts_us = pts_us;
                        c->seq = 1;
                    }
                    if (ok) {
                        uint64_t rel_us = pts_us >= c->base_pts_us ? (pts_us - c->base_pts_us) : 0;
                        uint64_t dt_us = pts_us > c->last_pts_us ? (pts_us - c->last_pts_us) : 33333;
                        if (dt_us < 10000 || dt_us > 500000) dt_us = 33333;
                        c->last_pts_us = pts_us;
                        uint64_t decode_90k = (rel_us * 90) / 1000;
                        uint32_t dur_90k = static_cast<uint32_t>((dt_us * 90) / 1000);
                        auto seg = build_fmp4_frame_segment(c->seq++, decode_90k, dur_90k, is_idr, avcc);
                        ok = send_chunk(c->fd, seg.data(), seg.size());
                    }
                    if (!ok) {
                        close(c->fd);
                        it = http_clients_.erase(it);
                    } else {
                        ++it;
                    }
                }
            }
        }
    }

    int rtsp_client_count() const {
        std::lock_guard<std::mutex> lk(clients_mu_);
        return static_cast<int>(rtsp_clients_.size());
    }

    int http_client_count() const {
        std::lock_guard<std::mutex> lk(clients_mu_);
        return static_cast<int>(http_clients_.size());
    }

private:
    struct RtspClient {
        int fd = -1;
        int udp_fd = -1;
        bool use_tcp = true;
        uint8_t tcp_chan = 0;
        sockaddr_in udp_addr{};
        uint16_t seq = 1;
        uint32_t ssrc = 0x35680001;
        bool playing = false;
        bool got_idr = false;
    };

    struct HttpStreamClient {
        int fd = -1;
        bool sent_init = false;
        uint32_t seq = 1;
        uint64_t base_pts_us = 0;
        uint64_t last_pts_us = 0;
    };

    static int create_listen_socket(int port) {
        int fd = socket(AF_INET, SOCK_STREAM, 0);
        if (fd < 0) return -1;
        int on = 1;
        setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &on, sizeof(on));
        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_addr.s_addr = INADDR_ANY;
        addr.sin_port = htons(static_cast<uint16_t>(port));
        if (bind(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) < 0 ||
            listen(fd, 8) < 0) {
            close(fd);
            return -1;
        }
        return fd;
    }

    static void set_socket_timeouts(int fd, int send_ms = 250, int recv_ms = 2000) {
        timeval stv{send_ms / 1000, (send_ms % 1000) * 1000};
        timeval rtv{recv_ms / 1000, (recv_ms % 1000) * 1000};
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &stv, sizeof(stv));
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &rtv, sizeof(rtv));
        int on = 1;
        setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &on, sizeof(on));
    }

    static bool send_chunk(int fd, const uint8_t* data, size_t len) {
        char hdr[32];
        int n = std::snprintf(hdr, sizeof(hdr), "%zx\r\n", len);
        return send_all(fd, hdr, static_cast<size_t>(n)) &&
               send_all(fd, data, len) &&
               send_all(fd, "\r\n", 2);
    }

    static bool send_rtp_packet(RtspClient& c, const uint8_t* payload, size_t len, uint32_t ts, bool marker) {
        uint8_t pkt[1500];
        if (12 + len > sizeof(pkt)) return false;
        pkt[0] = 0x80; // V=2
        pkt[1] = static_cast<uint8_t>((marker ? 0x80 : 0x00) | 96); // PT=96 (H264)
        uint16_t s = c.seq++;
        pkt[2] = (s >> 8) & 0xFF;
        pkt[3] = s & 0xFF;
        pkt[4] = (ts >> 24) & 0xFF;
        pkt[5] = (ts >> 16) & 0xFF;
        pkt[6] = (ts >> 8) & 0xFF;
        pkt[7] = ts & 0xFF;
        pkt[8] = (c.ssrc >> 24) & 0xFF;
        pkt[9] = (c.ssrc >> 16) & 0xFF;
        pkt[10] = (c.ssrc >> 8) & 0xFF;
        pkt[11] = c.ssrc & 0xFF;
        std::memcpy(pkt + 12, payload, len);
        size_t total = 12 + len;

        if (c.use_tcp) {
            uint8_t hdr[4] = {'$', c.tcp_chan, static_cast<uint8_t>((total >> 8) & 0xFF),
                              static_cast<uint8_t>(total & 0xFF)};
            return send_all(c.fd, hdr, 4) && send_all(c.fd, pkt, total);
        }
        ssize_t n = sendto(c.udp_fd, pkt, total, MSG_NOSIGNAL,
                           reinterpret_cast<sockaddr*>(&c.udp_addr), sizeof(c.udp_addr));
        return n == static_cast<ssize_t>(total);
    }

    static bool send_nals_rtp(RtspClient& c, const std::vector<NalUnit>& nals, uint32_t ts) {
        constexpr size_t MAX_PAYLOAD = 1380;
        for (size_t idx = 0; idx < nals.size(); ++idx) {
            const auto& n = nals[idx];
            bool last_nal = (idx + 1 == nals.size());
            if (n.size <= MAX_PAYLOAD) {
                if (!send_rtp_packet(c, n.data, n.size, ts, last_nal)) return false;
            } else {
                // RFC 6184 FU-A fragmentation
                uint8_t nal_hdr = n.data[0];
                uint8_t fu_ind = (nal_hdr & 0xE0) | 28;
                uint8_t nal_type = nal_hdr & 0x1F;
                size_t offset = 1;
                size_t rem = n.size - 1;
                uint8_t fu_buf[MAX_PAYLOAD];
                bool first = true;
                while (rem > 0) {
                    size_t chunk = std::min(rem, MAX_PAYLOAD - 2);
                    bool last = (chunk == rem);
                    fu_buf[0] = fu_ind;
                    fu_buf[1] = nal_type | (first ? 0x80 : 0x00) | (last ? 0x40 : 0x00);
                    std::memcpy(fu_buf + 2, n.data + offset, chunk);
                    if (!send_rtp_packet(c, fu_buf, chunk + 2, ts, last_nal && last)) return false;
                    offset += chunk;
                    rem -= chunk;
                    first = false;
                }
            }
        }
        return true;
    }

    void rtsp_accept_loop() {
        while (running_) {
            sockaddr_in peer{};
            socklen_t plen = sizeof(peer);
            int cfd = accept(rtsp_listen_fd_, reinterpret_cast<sockaddr*>(&peer), &plen);
            if (cfd < 0) {
                if (!running_) break;
                continue;
            }
            set_socket_timeouts(cfd, 300, 3000);
            std::thread(&StreamServer::handle_rtsp_handshake, this, cfd, peer).detach();
        }
    }

    void handle_rtsp_handshake(int cfd, sockaddr_in peer) {
        auto client = std::make_shared<RtspClient>();
        client->fd = cfd;
        char buf[4096];
        std::string req;
        bool registered = false;

        while (running_) {
            ssize_t n = recv(cfd, buf, sizeof(buf) - 1, 0);
            if (n <= 0) break;
            buf[n] = '\0';
            req.append(buf, static_cast<size_t>(n));

            size_t end_pos;
            while ((end_pos = req.find("\r\n\r\n")) != std::string::npos) {
                std::string msg = req.substr(0, end_pos + 4);
                req.erase(0, end_pos + 4);

                std::istringstream iss(msg);
                std::string method, url, ver;
                iss >> method >> url >> ver;

                std::string cseq = "1";
                std::string transport;
                std::string line;
                while (std::getline(iss, line)) {
                    if (!line.empty() && line.back() == '\r') line.pop_back();
                    if (line.rfind("CSeq:", 0) == 0) cseq = line.substr(5);
                    if (line.rfind("Transport:", 0) == 0) transport = line.substr(10);
                }
                while (!cseq.empty() && cseq.front() == ' ') cseq.erase(0, 1);

                std::ostringstream resp;
                if (method == "OPTIONS") {
                    resp << "RTSP/1.0 200 OK\r\nCSeq: " << cseq
                         << "\r\nPublic: OPTIONS, DESCRIBE, SETUP, PLAY, TEARDOWN\r\n\r\n";
                    if (!send_all(cfd, resp.str().data(), resp.str().size())) goto done;
                } else if (method == "DESCRIBE") {
                    std::vector<uint8_t> sps, pps;
                    {
                        std::lock_guard<std::mutex> plk(param_mu_);
                        sps = sps_;
                        pps = pps_;
                    }
                    std::ostringstream sdp;
                    sdp << "v=0\r\n"
                        << "o=- 0 0 IN IP4 0.0.0.0\r\n"
                        << "s=RK3568 Zero-Copy Hardware H264\r\n"
                        << "t=0 0\r\n"
                        << "m=video 0 RTP/AVP 96\r\n"
                        << "c=IN IP4 0.0.0.0\r\n"
                        << "a=rtpmap:96 H264/90000\r\n"
                        << "a=fmtp:96 packetization-mode=1";
                    if (!sps.empty() && !pps.empty()) {
                        sdp << ";sprop-parameter-sets="
                            << base64_encode(sps.data(), sps.size()) << ","
                            << base64_encode(pps.data(), pps.size());
                    }
                    sdp << "\r\na=control:track0\r\n";
                    std::string sdp_str = sdp.str();
                    resp << "RTSP/1.0 200 OK\r\nCSeq: " << cseq
                         << "\r\nContent-Type: application/sdp\r\nContent-Length: "
                         << sdp_str.size() << "\r\n\r\n" << sdp_str;
                    if (!send_all(cfd, resp.str().data(), resp.str().size())) goto done;
                } else if (method == "SETUP") {
                    if (transport.find("TCP") != std::string::npos) {
                        client->use_tcp = true;
                        client->tcp_chan = 0;
                        resp << "RTSP/1.0 200 OK\r\nCSeq: " << cseq
                             << "\r\nTransport: RTP/AVP/TCP;unicast;interleaved=0-1"
                             << "\r\nSession: 35680001\r\n\r\n";
                    } else {
                        client->use_tcp = false;
                        int cport = 50000;
                        auto cp = transport.find("client_port=");
                        if (cp != std::string::npos) cport = std::atoi(transport.c_str() + cp + 12);
                        client->udp_fd = socket(AF_INET, SOCK_DGRAM, 0);
                        client->udp_addr = peer;
                        client->udp_addr.sin_port = htons(static_cast<uint16_t>(cport));
                        resp << "RTSP/1.0 200 OK\r\nCSeq: " << cseq
                             << "\r\nTransport: RTP/AVP;unicast;client_port=" << cport << "-" << (cport + 1)
                             << ";server_port=56000-56001\r\nSession: 35680001\r\n\r\n";
                    }
                    if (!send_all(cfd, resp.str().data(), resp.str().size())) goto done;
                } else if (method == "PLAY") {
                    resp << "RTSP/1.0 200 OK\r\nCSeq: " << cseq
                         << "\r\nRange: npt=0.000-\r\nSession: 35680001\r\n\r\n";
                    if (!send_all(cfd, resp.str().data(), resp.str().size())) goto done;
                    client->playing = true;
                    {
                        std::lock_guard<std::mutex> lk(clients_mu_);
                        rtsp_clients_.push_back(client);
                        registered = true;
                    }
                    if (force_idr_cb_) force_idr_cb_();
                    // Keep connection owned by rtsp_clients_ now.
                    return;
                } else if (method == "TEARDOWN") {
                    resp << "RTSP/1.0 200 OK\r\nCSeq: " << cseq << "\r\nSession: 35680001\r\n\r\n";
                    send_all(cfd, resp.str().data(), resp.str().size());
                    goto done;
                } else {
                    resp << "RTSP/1.0 200 OK\r\nCSeq: " << cseq << "\r\n\r\n";
                    if (!send_all(cfd, resp.str().data(), resp.str().size())) goto done;
                }
            }
        }
    done:
        if (!registered) {
            if (client->udp_fd >= 0) close(client->udp_fd);
            close(cfd);
        }
    }

    void http_accept_loop() {
        while (running_) {
            sockaddr_in peer{};
            socklen_t plen = sizeof(peer);
            int cfd = accept(http_listen_fd_, reinterpret_cast<sockaddr*>(&peer), &plen);
            if (cfd < 0) {
                if (!running_) break;
                continue;
            }
            set_socket_timeouts(cfd, 300, 2000);
            std::thread(&StreamServer::handle_http, this, cfd).detach();
        }
    }

    static std::string web_player_html() {
        return R"HTML(<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RK3568 零拷贝硬件视觉管线</title>
<style>
body{margin:0;background:#0d1720;color:#eaf2f8;font-family:system-ui,sans-serif;padding:16px}
.wrap{max-width:1060px;margin:0 auto}
.top{display:flex;flex-wrap:wrap;align-items:center;gap:12px;margin-bottom:12px}
h2{margin:0 auto 0 0;font-weight:600;color:#7ee0d4;font-size:20px}
.grid{display:grid;grid-template-columns:2fr 1fr;gap:14px}
@media(max-width:760px){.grid{grid-template-columns:1fr}}
.card{background:#162533;border:1px solid #2b4257;border-radius:10px;padding:12px}
.stage{position:relative;width:100%;background:#000;border-radius:8px;overflow:hidden}
video{width:100%;display:block;background:#000}
canvas{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
button,a.btn{background:#23756a;color:#fff;border:none;border-radius:7px;padding:9px 14px;font-size:14px;cursor:pointer;text-decoration:none;display:inline-block;text-align:center}
button:hover,a.btn:hover{background:#2c9284}
.full{width:100%;box-sizing:border-box;margin-top:8px}
pre{font-size:13px;line-height:1.5;white-space:pre-wrap;color:#b8d7e8;margin:6px 0}
a{color:#7ee0d4}
</style></head><body><div class="wrap">
<div class="top"><h2>RK3568 零拷贝硬件视觉管线 · H.264 实时流</h2><a class="btn" href="../">返回远程桌面</a></div>
<div class="grid">
  <div class="card">
    <div class="stage"><video id="v" autoplay muted playsinline controls></video><canvas id="ov"></canvas></div>
    <div id="info" style="font-size:13px;color:#8eb7cc;margin-top:8px">正在连接 MPP H.264 fMP4 实时流…</div>
  </div>
  <div class="card">
    <div style="font-weight:600">实时遥测与检测</div>
    <pre id="stats">loading...</pre>
    <button id="trigBtn" class="full">触发取证录像 (存 SD 卡 MP4)</button>
    <div id="trigmsg" style="font-size:12px;color:#7ee0d4;margin-top:6px"></div>
    <div style="font-weight:600;margin-top:12px">SD 卡取证录像</div>
    <div id="clips" style="font-size:13px;margin-top:6px"></div>
  </div>
</div></div>
<script>
const v=document.getElementById('v'), ov=document.getElementById('ov'), ctx=ov.getContext('2d');
async function startMSE(){
  const MS=window.ManagedMediaSource||window.MediaSource;
  if(!MS){document.getElementById('info').textContent='当前浏览器不支持 MSE/ManagedMediaSource';return;}
  if(window.ManagedMediaSource) v.disableRemotePlayback=true;
  const ms=new MS(); v.src=URL.createObjectURL(ms);
  ms.addEventListener('sourceopen', async ()=>{
    const mime='video/mp4; codecs="avc1.64001f"';
    const sb=ms.addSourceBuffer(mime);
    const q=[]; let busy=false;
    const pump=()=>{if(busy||!q.length||sb.updating)return; busy=true; try{sb.appendBuffer(q.shift());}catch(e){busy=false;}};
    sb.addEventListener('updateend',()=>{
      busy=false;
      if(v.buffered.length){const end=v.buffered.end(v.buffered.length-1); if(end-v.currentTime>0.45)v.currentTime=end-0.08;}
      pump();
    });
    const resp=await fetch('./stream.mp4',{cache:'no-store'});
    if(!resp.ok){document.getElementById('info').textContent='管线未启动：请先在远程桌面打开摄像头、AI 模型或硬件视觉管线';return;}
    const reader=resp.body.getReader();
    document.getElementById('info').textContent='已连接 RK3568 MPP 硬件 H.264 低延迟实时流';
    while(true){const {done,value}=await reader.read(); if(done)break; q.push(value); pump();}
  });
}
startMSE();
document.getElementById('trigBtn').onclick=async ()=>{
  const r=await fetch('./trigger',{method:'POST'});
  document.getElementById('trigmsg').textContent=r.ok?'已触发：前10s+后5s 将写入 SD 卡 MP4':'触发失败或正在录制后段';
};
function drawBoxes(dets){
  const w=ov.clientWidth||640, h=ov.clientHeight||480;
  if(ov.width!==w||ov.height!==h){ov.width=w;ov.height=h;}
  ctx.clearRect(0,0,w,h);
  ctx.lineWidth=2; ctx.font='14px system-ui,sans-serif';
  for(const d of (dets||[])){
    const x=d.x*w, y=d.y*h, bw=d.w*w, bh=d.h*h;
    ctx.strokeStyle='#4bf2be'; ctx.strokeRect(x,y,bw,bh);
    const lbl=(d.label||'')+' '+Math.round((d.score||0)*100)+'%';
    const tw=ctx.measureText(lbl).width+10;
    ctx.fillStyle='rgba(14,38,32,0.85)'; ctx.fillRect(x,Math.max(0,y-20),tw,20);
    ctx.fillStyle='#f0fff9'; ctx.fillText(lbl,x+5,Math.max(15,y-5));
  }
}
async function poll(){
  try{
    const r=await fetch('./status.json',{cache:'no-store'});
    if(!r.ok){document.getElementById('stats').textContent='硬件视觉管线当前未运行\n请在远程桌面打开「摄像头」「AI 模型」或「硬件视觉管线」';drawBoxes([]);return;}
    const s=await r.json();
    if(s.active===false){document.getElementById('stats').textContent='硬件视觉管线当前未运行';drawBoxes([]);return;}
    drawBoxes(s.detections);
    document.getElementById('stats').textContent=
      `模式: ${s.mode||'pipeline'} | 采集: ${s.cap_fps.toFixed(1)} FPS (${s.width}x${s.height})\n`+
      `NPU 推理: ${s.npu_enabled?(s.npu_ms.toFixed(1)+' ms ('+s.npu_fps.toFixed(1)+' FPS)'):'关闭(纯视频)'}\n`+
      `RGA2: 预处理 ${s.rga_npu_ms.toFixed(2)} ms | 预览 ${s.rga_prev_ms.toFixed(2)} ms\n`+
      `MPP H.264: ${s.mpp_ms.toFixed(2)} ms (${s.bitrate_kbps.toFixed(0)} kbps)\n`+
      `环形缓冲: ${s.ring_sec.toFixed(1)} s (${(s.ring_bytes/1048576).toFixed(2)} MB)\n`+
      `目标: ${(s.detections||[]).map(d=>d.label+' '+Math.round(d.score*100)+'%').join(', ')||'无'}`;
    if(s.clips){
      document.getElementById('clips').innerHTML=s.clips.slice(0,8).map(c=>`<div><a href="./clips/${encodeURIComponent(c)}" target="_blank">${c}</a></div>`).join('')||'暂无录像';
    }
  }catch(e){}
}
setInterval(poll, 400); poll();
</script></body></html>)HTML";
    }

    void handle_http(int cfd) {
        char buf[4096];
        ssize_t n = recv(cfd, buf, sizeof(buf) - 1, 0);
        if (n <= 0) { close(cfd); return; }
        buf[n] = '\0';
        std::istringstream iss(buf);
        std::string method, path;
        iss >> method >> path;

        auto reply_text = [&](int code, const char* mime, const std::string& body) {
            std::ostringstream os;
            os << "HTTP/1.1 " << code << (code == 200 ? " OK" : " Error")
               << "\r\nContent-Type: " << mime
               << "\r\nContent-Length: " << body.size()
               << "\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n" << body;
            send_all(cfd, os.str().data(), os.str().size());
            close(cfd);
        };

        if (method == "GET" && (path == "/" || path == "/index.html")) {
            reply_text(200, "text/html; charset=utf-8", web_player_html());
            return;
        }
        if (method == "GET" && path == "/status.json") {
            std::string js = status_cb_ ? status_cb_() : "{}";
            reply_text(200, "application/json", js);
            return;
        }
        if (method == "POST" && path == "/trigger") {
            bool ok = trigger_cb_ ? trigger_cb_("web") : false;
            reply_text(ok ? 200 : 409, "application/json", ok ? "{\"ok\":true}" : "{\"ok\":false}");
            return;
        }
        if (method == "GET" && path == "/stream.mp4") {
            const char* hdr =
                "HTTP/1.1 200 OK\r\n"
                "Content-Type: video/mp4\r\n"
                "Cache-Control: no-store\r\n"
                "Transfer-Encoding: chunked\r\n"
                "Connection: close\r\n\r\n";
            if (!send_all(cfd, hdr, std::strlen(hdr))) { close(cfd); return; }
            auto c = std::make_shared<HttpStreamClient>();
            c->fd = cfd;
            {
                std::lock_guard<std::mutex> lk(clients_mu_);
                http_clients_.push_back(c);
            }
            if (force_idr_cb_) force_idr_cb_();
            return;
        }
        if (method == "GET" && path.rfind("/clips/", 0) == 0) {
            std::string name = path.substr(7);
            if (name.find('/') != std::string::npos || name.find("..") != std::string::npos) {
                reply_text(400, "text/plain", "bad name");
                return;
            }
            std::string full = clip_dir_ + "/" + name;
            FILE* fp = std::fopen(full.c_str(), "rb");
            if (!fp) { reply_text(404, "text/plain", "not found"); return; }
            struct stat st{};
            fstat(fileno(fp), &st);
            std::ostringstream os;
            os << "HTTP/1.1 200 OK\r\nContent-Type: video/mp4\r\nContent-Length: "
               << st.st_size << "\r\nConnection: close\r\n\r\n";
            if (send_all(cfd, os.str().data(), os.str().size())) {
                uint8_t fbuf[16384];
                size_t r;
                while ((r = std::fread(fbuf, 1, sizeof(fbuf), fp)) > 0) {
                    if (!send_all(cfd, fbuf, r)) break;
                }
            }
            std::fclose(fp);
            close(cfd);
            return;
        }
        reply_text(404, "text/plain", "not found");
    }

    int rtsp_port_;
    int http_port_;
    int rtsp_listen_fd_ = -1;
    int http_listen_fd_ = -1;
    uint16_t width_ = 640;
    uint16_t height_ = 480;
    std::string clip_dir_ = "/tmp";
    std::atomic<bool> running_{false};
    std::thread rtsp_thread_;
    std::thread http_thread_;

    mutable std::mutex param_mu_;
    std::vector<uint8_t> sps_;
    std::vector<uint8_t> pps_;

    mutable std::mutex clients_mu_;
    std::vector<std::shared_ptr<RtspClient>> rtsp_clients_;
    std::vector<std::shared_ptr<HttpStreamClient>> http_clients_;

    std::function<std::string()> status_cb_;
    std::function<bool(const std::string&)> trigger_cb_;
    std::function<void()> force_idr_cb_;
};

} // namespace vision
