const base = "/rk3568/vision/";
const v = document.getElementById("v");
const ov = document.getElementById("ov");
const ctx = ov.getContext("2d");
const info = document.getElementById("info");
const statsEl = document.getElementById("stats");
const clipsEl = document.getElementById("clips");
const trigMsg = document.getElementById("trigmsg");

let streamCtrl = null;
let streaming = false;
let lastActive = false;

function drawBoxes(dets) {
    const w = ov.clientWidth || 640;
    const h = ov.clientHeight || 480;
    if (ov.width !== w || ov.height !== h) { ov.width = w; ov.height = h; }
    ctx.clearRect(0, 0, w, h);
    ctx.lineWidth = 2;
    ctx.font = "14px system-ui, sans-serif";
    for (const d of (dets || [])) {
        const x = d.x * w, y = d.y * h, bw = d.w * w, bh = d.h * h;
        ctx.strokeStyle = "#4bf2be";
        ctx.strokeRect(x, y, bw, bh);
        const lbl = `${d.label || ""} ${Math.round((d.score || 0) * 100)}%`;
        const tw = ctx.measureText(lbl).width + 10;
        const ty = Math.max(0, y - 22);
        ctx.fillStyle = "rgba(14, 38, 32, 0.85)";
        ctx.fillRect(x, ty, tw, 20);
        ctx.fillStyle = "#f0fff9";
        ctx.fillText(lbl, x + 5, ty + 15);
    }
}

function stopMSE() {
    if (streamCtrl) { streamCtrl.abort(); streamCtrl = null; }
    streaming = false;
    v.removeAttribute("src");
    v.load();
}

async function startMSE() {
    if (streaming) return;
    const MS = window.ManagedMediaSource || window.MediaSource;
    if (!MS) {
        info.textContent = "当前浏览器不支持 MSE / ManagedMediaSource";
        return;
    }
    streaming = true;
    streamCtrl = new AbortController();
    const { signal } = streamCtrl;
    if (window.ManagedMediaSource) v.disableRemotePlayback = true;
    const ms = new MS();
    const url = URL.createObjectURL(ms);
    v.src = url;
    ms.addEventListener("sourceopen", async () => {
        try {
            const sb = ms.addSourceBuffer('video/mp4; codecs="avc1.64001f"');
            const queue = [];
            let busy = false;
            const pump = () => {
                if (busy || !queue.length || sb.updating) return;
                busy = true;
                try { sb.appendBuffer(queue.shift()); } catch (_) { busy = false; }
            };
            sb.addEventListener("updateend", () => {
                busy = false;
                if (v.buffered.length) {
                    const end = v.buffered.end(v.buffered.length - 1);
                    if (end - v.currentTime > 0.35) v.currentTime = end - 0.06;
                    if (end - v.buffered.start(0) > 15 && !sb.updating) {
                        try { sb.remove(0, end - 5); } catch (_) {}
                    }
                }
                pump();
            });
            const resp = await fetch(base + "stream.mp4", { cache: "no-store", signal });
            if (resp.status === 401) { location.href = "/rk3568/"; return; }
            if (!resp.ok || !resp.body) throw new Error("stream unavailable");
            info.textContent = "已连接 RK3568 MPP 硬件 H.264 低延迟公网流";
            const reader = resp.body.getReader();
            while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                if (queue.length > 24) queue.splice(0, queue.length - 8);
                queue.push(value);
                pump();
            }
        } catch (_) {
            if (!signal.aborted) info.textContent = "视频流中断，等待管线重新就绪…";
        } finally {
            URL.revokeObjectURL(url);
            streaming = false;
        }
    }, { once: true });
}

document.getElementById("trigBtn").onclick = async () => {
    try {
        const r = await fetch(base + "trigger", { method: "POST", cache: "no-store" });
        trigMsg.textContent = r.ok
            ? "已触发：前 10s + 后 5s 将封装为 MP4 写入 SD 卡"
            : "触发失败（管线未运行或正在录制后段）";
    } catch (_) {
        trigMsg.textContent = "请求失败";
    }
};

async function poll() {
    try {
        const r = await fetch(base + "status.json", { cache: "no-store" });
        if (r.status === 401) { location.href = "/rk3568/"; return; }
        const s = await r.json();
        if (!s.active) {
            if (lastActive) stopMSE();
            lastActive = false;
            drawBoxes([]);
            info.textContent = "硬件视觉管线未启动：请先在远程桌面打开「摄像头」「AI 模型」或「硬件视觉管线」";
            statsEl.textContent = "状态: 空闲";
            return;
        }
        lastActive = true;
        if (!streaming) startMSE();
        drawBoxes(s.detections);
        const npuLine = s.npu_enabled
            ? `${s.npu_ms.toFixed(1)} ms (${s.npu_fps.toFixed(1)} FPS)`
            : "关闭（纯硬件视频模式）";
        statsEl.textContent =
            `模式: ${s.mode || "pipeline"} · 采集: ${s.cap_fps.toFixed(1)} FPS (${s.width}×${s.height})\n` +
            `NPU 推理: ${npuLine}\n` +
            `RGA2: 预处理 ${s.rga_npu_ms.toFixed(2)} ms | 预览 ${s.rga_prev_ms.toFixed(2)} ms\n` +
            `MPP H.264: ${s.mpp_ms.toFixed(2)} ms (${Math.round(s.bitrate_kbps)} kbps)\n` +
            `30s 环形缓冲: ${s.ring_sec.toFixed(1)} s (${(s.ring_bytes / 1048576).toFixed(2)} MB)\n` +
            `存储: ${s.sd_card ? "SD 卡" : "eMMC"} · 已存 ${(s.clips || []).length} 段\n` +
            `检测目标: ${(s.detections || []).map(d => `${d.label} ${Math.round(d.score * 100)}%`).join(", ") || "无"}`;
        if (s.clips && s.clips.length) {
            clipsEl.innerHTML = "";
            for (const c of s.clips.slice(0, 10)) {
                const row = document.createElement("div");
                const a = document.createElement("a");
                a.href = base + "clips/" + encodeURIComponent(c);
                a.target = "_blank";
                a.rel = "noopener";
                a.textContent = c;
                row.appendChild(a);
                clipsEl.appendChild(row);
            }
        }
    } catch (_) {}
}
setInterval(poll, 450);
poll();
