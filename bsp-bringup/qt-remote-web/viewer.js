const base = "/rk3568/";
const element = (id) => document.getElementById(id);
const screen = element("screen");
const hwVideo = element("hwVideo");
const hwOverlay = element("hwOverlay");
const hwCtx = hwOverlay.getContext("2d");
const client = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("");
const touchViewer = matchMedia("(pointer: coarse)").matches && navigator.maxTouchPoints > 0;
const MediaSourceCtor = window.ManagedMediaSource || window.MediaSource || null;

let loggedIn = false;
let frameReady = false;
let image = "";
let pointer = null;
let wheel = null;
let wheelPending = false;
let serial = Promise.resolve();
let feed = null;
let frameTimer;
let frameEtag = "";
let fastFramesUntil = 0;
let inputFramePending = false;
let retryStreamAt = 0;
let retryStreamDelay = 10000;

// Hardware H.264 MSE overlay state for Camera / YOLO / Hardware Vision Pipeline pages
let visionActive = false;
let visionStreaming = false;
let visionStreamCtrl = null;
let visionPollTimer = null;
let visionStatusText = "";

function stopVisionOverlay() {
    visionActive = false;
    visionStatusText = "";
    if (visionStreamCtrl) {
        visionStreamCtrl.abort();
        visionStreamCtrl = null;
    }
    visionStreaming = false;
    hwVideo.hidden = true;
    hwOverlay.hidden = true;
    hwVideo.removeAttribute("src");
    hwVideo.load();
    hwCtx.clearRect(0, 0, hwOverlay.width, hwOverlay.height);
}

function positionVisionOverlay(vp) {
    if (!vp || !(vp.w > 0) || !(vp.h > 0)) return;
    const style = (el) => {
        el.style.left = (vp.x * 100).toFixed(3) + "%";
        el.style.top = (vp.y * 100).toFixed(3) + "%";
        el.style.width = (vp.w * 100).toFixed(3) + "%";
        el.style.height = (vp.h * 100).toFixed(3) + "%";
    };
    style(hwVideo);
    style(hwOverlay);
    hwVideo.hidden = false;
    hwOverlay.hidden = false;
}

function drawVisionBoxes(dets) {
    const w = Math.max(1, Math.round(hwOverlay.clientWidth));
    const h = Math.max(1, Math.round(hwOverlay.clientHeight));
    if (hwOverlay.width !== w || hwOverlay.height !== h) {
        hwOverlay.width = w;
        hwOverlay.height = h;
    }
    hwCtx.clearRect(0, 0, w, h);
    if (!dets || !dets.length) return;
    hwCtx.lineWidth = 2;
    hwCtx.font = "14px system-ui, sans-serif";
    for (const d of dets) {
        const x = d.x * w, y = d.y * h, bw = d.w * w, bh = d.h * h;
        hwCtx.strokeStyle = "#4bf2be";
        hwCtx.strokeRect(x, y, bw, bh);
        const lbl = `${d.label || ""} ${Math.round((d.score || 0) * 100)}%`;
        const tw = hwCtx.measureText(lbl).width + 10;
        const ty = Math.max(0, y - 22);
        hwCtx.fillStyle = "rgba(14, 38, 32, 0.85)";
        hwCtx.fillRect(x, ty, tw, 20);
        hwCtx.fillStyle = "#f0fff9";
        hwCtx.fillText(lbl, x + 5, ty + 15);
    }
}

async function startVisionStream() {
    if (visionStreaming || !MediaSourceCtor) return;
    visionStreaming = true;
    visionStreamCtrl = new AbortController();
    const { signal } = visionStreamCtrl;
    if (window.ManagedMediaSource) hwVideo.disableRemotePlayback = true;
    const ms = new MediaSourceCtor();
    const url = URL.createObjectURL(ms);
    hwVideo.src = url;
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
                if (hwVideo.buffered.length) {
                    const end = hwVideo.buffered.end(hwVideo.buffered.length - 1);
                    if (end - hwVideo.currentTime > 0.35) hwVideo.currentTime = end - 0.06;
                    if (end - hwVideo.buffered.start(0) > 15 && !sb.updating) {
                        try { sb.remove(0, end - 5); } catch (_) {}
                    }
                }
                pump();
            });
            const resp = await fetch(base + "vision/stream.mp4", { cache: "no-store", signal });
            if (!resp.ok || !resp.body) throw new Error("vision stream unavailable");
            const reader = resp.body.getReader();
            while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                if (queue.length > 24) queue.splice(0, queue.length - 8);
                queue.push(value);
                pump();
            }
        } catch (_) {
            // Gracefully fall back or retry on next status poll
        } finally {
            URL.revokeObjectURL(url);
            visionStreaming = false;
        }
    }, { once: true });
}

async function pollVisionStatus() {
    if (!loggedIn || document.hidden) return;
    let nextDelay = 850;
    try {
        const resp = await fetch(base + "vision/status.json", { cache: "no-store" });
        if (resp.status === 401) { show(false); return; }
        if (resp.ok) {
            const s = await resp.json();
            if (s.active && s.viewport && MediaSourceCtor) {
                const wasActive = visionActive;
                visionActive = true;
                if (!wasActive) feed?.abort();
                positionVisionOverlay(s.viewport);
                drawVisionBoxes(s.detections);
                if (!visionStreaming) startVisionStream();
                const npuPart = s.npu_enabled ? ` · NPU ${s.npu_ms.toFixed(1)} ms` : "";
                visionStatusText = `H.264 硬编直出 · ${s.cap_fps.toFixed(1)} FPS (${s.width}×${s.height})${npuPart}`;
                element("status").textContent = visionStatusText;
                nextDelay = 260;
            } else if (visionActive) {
                stopVisionOverlay();
                if (frameReady) element("status").textContent = "画面已连接";
            }
        }
    } catch (_) {
        if (visionActive) stopVisionOverlay();
    } finally {
        clearTimeout(visionPollTimer);
        if (loggedIn && !document.hidden) {
            visionPollTimer = setTimeout(pollVisionStatus, nextDelay);
        }
    }
}

function show(enabled) {
    loggedIn = enabled;
    element("login").hidden = enabled;
    element("desktop").hidden = !enabled;
    if (!enabled) {
        feed?.abort();
        clearTimeout(frameTimer);
        clearTimeout(visionPollTimer);
        stopVisionOverlay();
        frameEtag = "";
        inputFramePending = false;
        retryStreamAt = 0;
        retryStreamDelay = 10000;
        frameReady = false;
        if (image) URL.revokeObjectURL(image);
        image = "";
        screen.removeAttribute("src");
    } else {
        pollVisionStatus();
    }
    updateFrame();
}

function post(resource, body, mime) {
    return fetch(base + resource, {method: "POST", body, headers: {"Content-Type": mime}, cache: "no-store"});
}

element("login").onsubmit = async (event) => {
    event.preventDefault();
    const field = element("password");
    try {
        const response = await post("login", new URLSearchParams({password: field.value}),
                                    "application/x-www-form-urlencoded");
        if (response.ok) {
            field.value = "";
            show(true);
        } else {
            element("loginStatus").textContent = response.status === 429 ? "尝试次数过多，请稍后再试" : "访问码不正确";
        }
    } catch (_) { element("loginStatus").textContent = "连接入口失败，请重试"; }
};
element("logout").onclick = async () => { await post("logout", "", "text/plain"); show(false); };
element("expand").hidden = !element("desktop").requestFullscreen;
element("expand").onclick = () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else element("desktop").requestFullscreen();
};
fetch(base + "session", {cache: "no-store"}).then(response => show(response.ok), () => show(false));

function displayFrame(jpeg) {
    const previous = image;
    image = URL.createObjectURL(jpeg);
    screen.src = image;
    if (previous) URL.revokeObjectURL(previous);
    frameReady = true;
    element("status").textContent = visionActive && visionStatusText ? visionStatusText : "画面已连接";
}

async function streamFrames(signal) {
    const stream = new AbortController();
    const cancel = () => stream.abort();
    signal.addEventListener("abort", cancel, {once: true});
    let timer = setTimeout(cancel, 3500);
    let reader;
    try {
        const response = await fetch(base + "stream", {cache: "no-store", signal: stream.signal});
        if (response.status === 401) { show(false); return; }
        if (!response.ok || !response.body) throw Error("Stream unavailable");
        reader = response.body.getReader();
        await receiveFrames(reader, () => {
            clearTimeout(timer);
            timer = setTimeout(cancel, 3500);
        });
    } finally {
        clearTimeout(timer);
        signal.removeEventListener("abort", cancel);
        await reader?.cancel().catch(() => {});
    }
}

async function receiveFrames(reader, received) {
    let chunk = new Uint8Array();
    let offset = 0;
    async function readBytes(size) {
        const result = new Uint8Array(size);
        let filled = 0;
        while (filled < size) {
            if (offset === chunk.length) {
                const {value, done} = await reader.read();
                if (done) {
                    if (!filled && size === 4) return null;
                    throw Error("Interrupted frame");
                }
                received();
                chunk = value;
                offset = 0;
            }
            const count = Math.min(size - filled, chunk.length - offset);
            result.set(chunk.subarray(offset, offset + count), filled);
            filled += count;
            offset += count;
        }
        return result;
    }
    for (let header; (header = await readBytes(4));) {
        const size = new DataView(header.buffer).getUint32(0);
        if (size > 512000) throw Error("Invalid frame");
        if (size) displayFrame(new Blob([await readBytes(size)], {type: "image/jpeg"}));
    }
}

async function updateFrame() {
    if (feed || !loggedIn || document.hidden) return;
    const controller = new AbortController();
    const {signal} = controller;
    feed = controller;
    inputFramePending = false;
    let delay = 0;
    try {
        // When hardware H.264 video overlay is active, throttle background JPEG refreshes to save CPU/bandwidth.
        if (!touchViewer && !visionActive && performance.now() >= retryStreamAt) {
            try {
                frameEtag = "";
                await streamFrames(signal);
                if (!signal.aborted) retryStreamDelay = 10000;
                return;
            } catch (_) {
                if (signal.aborted) return;
                retryStreamAt = performance.now() + retryStreamDelay;
                retryStreamDelay = Math.min(60000, 2 * retryStreamDelay);
            }
        }
        const headers = frameEtag ? {"If-None-Match": frameEtag} : {};
        const timeout = setTimeout(() => controller.abort(), 3200);
        try {
            const response = await fetch(base + "frame", {cache: "no-store", signal, headers});
            if (response.status === 401) { show(false); return; }
            if (response.status === 304) {
                frameReady = true;
                element("status").textContent = visionActive && visionStatusText ? visionStatusText : "画面已连接";
            } else {
                if (!response.ok) throw Error("Frame unavailable");
                const image = await response.blob();
                frameEtag = response.headers.get("ETag") || "";
                displayFrame(image);
            }
        } finally {
            clearTimeout(timeout);
        }
        if (visionActive) {
            delay = performance.now() < fastFramesUntil ? 120 : 450;
        } else {
            delay = touchViewer ? (performance.now() < fastFramesUntil ? 85 : 300) : 65;
        }
    } catch (_) {
        if (!signal.aborted) {
            frameReady = false;
            element("status").textContent = "正在重连开发板…";
            delay = 850;
        }
    } finally {
        feed = null;
        scheduleFrame(inputFramePending ? 0 : delay);
    }
}

function scheduleFrame(delay) {
    clearTimeout(frameTimer);
    if (loggedIn && !document.hidden) frameTimer = setTimeout(updateFrame, delay);
}

function refreshAfterInput(event) {
    if ((!touchViewer && !visionActive) || (event !== "up" && event !== "move" && event !== "wheel")) return;
    fastFramesUntil = performance.now() + 850;
    if (event === "move") return;
    inputFramePending = true;
    if (!feed) scheduleFrame(0);
    else if (event === "up") feed.abort();
}
document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
        release(null, "cancel");
        feed?.abort();
        clearTimeout(visionPollTimer);
        stopVisionOverlay();
    } else {
        updateFrame();
        if (loggedIn) pollVisionStatus();
    }
});

function queuePointer(event, position) {
    serial = serial.catch(() => {}).then(async () => {
        const response = await post("pointer", JSON.stringify({event, ...position, viewer: client}),
                                    "application/json");
        if (response.status === 401) show(false);
        else if (response.ok) refreshAfterInput(event);
    });
    return serial;
}
function position(event) {
    const bounds = screen.getBoundingClientRect();
    const clamp = (value) => Math.max(0, Math.min(1, value));
    return {x: clamp((event.clientX - bounds.left) / bounds.width),
            y: clamp((event.clientY - bounds.top) / bounds.height)};
}
screen.onpointerdown = (event) => {
    if (!frameReady || pointer || event.button !== 0) return;
    screen.setPointerCapture(event.pointerId);
    pointer = {id: event.pointerId, position: position(event), recent: false};
    queuePointer("down", pointer.position);
};
screen.onpointermove = (event) => {
    if (pointer?.id !== event.pointerId) return;
    pointer.position = position(event);
    pointer.recent = true;
    sendMotion();
};
function release(event, kind) {
    if (!pointer || (event && pointer.id !== event.pointerId)) return;
    if (kind === "up" && pointer.recent) queuePointer("move", pointer.position);
    queuePointer(kind, event && kind === "up" ? position(event) : pointer.position);
    pointer = null;
}
screen.onpointerup = (event) => release(event, "up");
screen.onpointercancel = screen.onlostpointercapture = (event) => release(event, "cancel");
window.addEventListener("blur", () => release(null, "cancel"));
function sendMotion(keepAlive = false) {
    const active = pointer;
    if (!active || active.pending || (!active.recent && !keepAlive)) return;
    active.pending = true;
    const kind = active.recent ? "move" : "hold";
    active.recent = false;
    queuePointer(kind, active.position).catch(() => {}).finally(() => {
        active.pending = false;
        if (pointer === active) sendMotion();
    });
}
setInterval(() => sendMotion(true), 220);

function sendWheel() {
    if (!wheel || wheelPending) return;
    const pending = wheel;
    wheel = null;
    if (!frameReady || document.hidden || pointer || (!pending.dx && !pending.dy)) return;
    wheelPending = true;
    queuePointer("wheel", pending).catch(() => {}).finally(() => {
        wheelPending = false;
        if (wheel) requestAnimationFrame(sendWheel);
    });
}

screen.addEventListener("wheel", (event) => {
    if (!frameReady || event.ctrlKey) return;
    event.preventDefault();
    if (pointer) return;
    const scale = event.deltaMode === 1 ? 18 : event.deltaMode === 2 ? screen.clientHeight : 1;
    const limit = value => Math.round(Math.max(-2048, Math.min(2048, value)));
    const height = screen.getBoundingClientRect().height;
    const pixels = (delta) => delta * scale * (screen.naturalHeight || 600) / height;
    const dx = limit((wheel?.dx || 0) + pixels(event.deltaX));
    const dy = limit((wheel?.dy || 0) + pixels(event.deltaY));
    const schedule = !wheel && !wheelPending;
    wheel = {...position(event), dx, dy};
    if (schedule) requestAnimationFrame(sendWheel);
}, {passive: false});
