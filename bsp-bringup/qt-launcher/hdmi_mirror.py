"""Mirror the RK3568's 1024×600 LinuxFB panel on the active HDMI plane."""

import fcntl
import os
from pathlib import Path
import re
import struct


class HdmiMirror:
    connector_status = Path("/sys/class/drm/card0-HDMI-A-1/status")
    drm_state = Path("/sys/kernel/debug/dri/0/state")
    # Linux arm64 DRM_IOCTL_MODE_SETPLANE for a 48-byte drm_mode_set_plane.
    set_plane = 0xC03064B7
    panel_width = 1024
    panel_height = 600

    def __init__(self):
        self.fd = None
        self.last_error = None

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def update(self):
        try:
            connected = self.connector_status.read_text().strip() == "connected"
        except OSError:
            connected = False
        if not connected:
            self.close()
            self.last_error = None
            return
        if self.fd is not None:
            return

        try:
            self.configure()
        except OSError as error:
            self.close()
            if str(error) != self.last_error:
                print(f"HDMI mirror: {error}", flush=True)
                self.last_error = str(error)

    def configure(self):
        state = self.drm_state.read_text()
        blocks = re.split(r"^(plane|crtc|connector)\[(\d+)\]: ([^\n]+)\n",
                          state, flags=re.MULTILINE)
        objects = list(zip(blocks[1::4], blocks[2::4], blocks[3::4], blocks[4::4]))
        hdmi = next((body for kind, _, name, body in objects
                     if kind == "connector" and name == "HDMI-A-1"), "")
        crtc_name = self.property(hdmi, "crtc")
        crtc = next(((int(identifier), body) for kind, identifier, name, body in objects
                     if kind == "crtc" and name == crtc_name), None)
        if crtc is None:
            return
        mode = re.search(r'mode: "[^"]+": \d+ \d+ (\d+) \d+ \d+ \d+ (\d+)', crtc[1])
        if mode is None:
            return

        panel = next((body for kind, _, name, body in objects
                      if kind == "connector" and name.startswith("DSI-")), "")
        panel_crtc = self.property(panel, "crtc")
        if panel_crtc in ("", "(null)"):
            return
        panel_fb = next((self.property(body, "fb") for kind, _, _, body in objects
                         if kind == "plane" and self.property(body, "crtc") == panel_crtc
                         and self.property(body, "fb") not in ("", "0")), "")
        plane = next((int(identifier) for kind, identifier, _, body in objects
                      if kind == "plane" and self.property(body, "crtc") == crtc_name
                      and self.property(body, "fb") == panel_fb), None)
        if plane is None or not panel_fb:
            return

        width, height = map(int, mode.groups())
        scaled_width = min(width, height * self.panel_width // self.panel_height) & ~1
        scaled_height = min(height, width * self.panel_height // self.panel_width) & ~1
        x, y = (width - scaled_width) // 2, (height - scaled_height) // 2
        request = struct.pack(
            "=IIIIiiIIIIII", plane, crtc[0], int(panel_fb), 0,
            x, y, scaled_width, scaled_height, 0, 0,
            self.panel_height << 16, self.panel_width << 16,
        )
        self.fd = os.open("/dev/dri/card0", os.O_RDWR | os.O_CLOEXEC)
        fcntl.ioctl(self.fd, self.set_plane, request)
        self.last_error = None
        print(f"HDMI mirror: {width}x{height}, viewport "
              f"{scaled_width}x{scaled_height}+{x}+{y}", flush=True)

    @staticmethod
    def property(body, name):
        value = re.search(r"^[ \t]+" + name + r"=([^\n]+)$", body, re.MULTILINE)
        return value[1].strip() if value else ""
