"""Expose the launcher's live, read-only measurements to board chat."""
from datetime import datetime

from PyQt5.QtCore import QTimer


class BoardReader:
    def __init__(self, info, sensors, ports, display, bluetooth, weather):
        self.info = info
        self.sensors = sensors
        self.ports = ports
        self.display = display
        self.bluetooth = bluetooth
        self.weather = weather

    def read(self, group, done):
        s = self.sensors
        if group in ("environment", "peripherals", "all"):
            s.ambient.refresh()
        if group in ("peripherals", "all"):
            s.color.refresh()
            s.fingerprint.run("probe")
            s.printer.detect()

        def collect():
            try:
                data = {"板端时间": datetime.now().astimezone().isoformat(timespec="seconds")}
                if group in ("system", "all"):
                    self.info.refresh()
                    data["系统"] = self.info.groups
                    data["天气设置城市"] = self.weather.place.get("name")
                if group in ("environment", "peripherals", "all"):
                    data["DHT11环境温湿度"] = ({"状态": "采样尚未完成"} if s.ambient.pending else
                                           dict(s.ambient.state, 单位="temperature °C, humidity %RH"))
                if group in ("peripherals", "all"):
                    bt = self.bluetooth.state
                    data["外设"] = {
                        "颜色与舵机": s.color.state, "超声波(cm)": s.ultrasonic.state,
                        "惯性传感器(g,°/s,°C)": s.motion.state, "霍尔": s.hall.state,
                        "北斗": s.gnss.state, "指纹": s.fingerprint.state,
                        "NFC": {"固件": s.nfc.firmware, "签到记录数": len(s.nfc.history)},
                        "灯带": s.rgb.state, "打印接口": s.printer.state["labels"],
                        "摄像头、手柄、SATA": self.ports.overview(),
                        "音频": [s.audio.output, s.audio.volume],
                        "背光(当前/最大)": [self.display.brightness, self.display.maxBrightness],
                        "网络": s.network.lines,
                        "蓝牙": {"开启": bt["powered"], "已连接": [d["name"] for d in bt["devices"] if d["connected"]]},
                    }
                done(data, True)
            except Exception as exc:
                done({"读取异常": type(exc).__name__}, False)

        # 给异步采样留出时间，Qt 事件循环继续处理屏幕和音频。
        delay = 1500 if group in ("peripherals", "all") else 300 if group == "environment" else 0
        QTimer.singleShot(delay, collect)
