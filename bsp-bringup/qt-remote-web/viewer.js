const base = "/rk3568/";
const element = (id) => document.getElementById(id);
const screen = element("screen");
const client = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("");
const touchViewer = matchMedia("(pointer: coarse)").matches && navigator.maxTouchPoints > 0;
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

function show(enabled) {
    loggedIn = enabled;
    element("login").hidden = enabled;
    element("desktop").hidden = !enabled;
    if (!enabled) {
        feed?.abort();
        clearTimeout(frameTimer);
        frameEtag = "";
        inputFramePending = false;
        retryStreamAt = 0;
        retryStreamDelay = 10000;
        frameReady = false;
        if (image) URL.revokeObjectURL(image);
        image = "";
        screen.removeAttribute("src");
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
    element("status").textContent = "画面已连接";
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
        if (!touchViewer && performance.now() >= retryStreamAt) {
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
        // Short responses also work when a phone or network buffers a long-lived stream.
        const headers = frameEtag ? {"If-None-Match": frameEtag} : {};
        const timeout = setTimeout(() => controller.abort(), 3200);
        try {
            const response = await fetch(base + "frame", {cache: "no-store", signal, headers});
            if (response.status === 401) { show(false); return; }
            if (response.status === 304) {
                frameReady = true;
                element("status").textContent = "画面已连接";
            } else {
                if (!response.ok) throw Error("Frame unavailable");
                const image = await response.blob();
                frameEtag = response.headers.get("ETag") || "";
                displayFrame(image);
            }
        } finally {
            clearTimeout(timeout);
        }
        delay = touchViewer ? (performance.now() < fastFramesUntil ? 85 : 300) : 65;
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
    if (!touchViewer || (event !== "up" && event !== "move" && event !== "wheel")) return;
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
    } else updateFrame();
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
