"""Local Mandarin announcements for recognition, desktop navigation and board status."""
from collections import deque, OrderedDict
import hashlib
import json
import re
from pathlib import Path
import os
import signal
import shutil
import tempfile
import time
import sys
import zipfile

from PyQt5.QtCore import QObject, QProcess, QTimer, pyqtProperty, pyqtSignal, pyqtSlot

from board_info import read
import sensor_speech
import speech_onset


def cpu_ticks():
    ticks = list(map(int, read("/proc/stat").splitlines()[0].split()[1:9]))
    return sum(ticks), sum(ticks[3:5])


FEEDBACK_AUDIO = Path(__file__).with_name("recognition-audio")
READ_CARD = "已经读到卡片。"
NEW_CARD = "发现一张新卡，请到签到簿登记姓名。"
RECORDED = {READ_CARD: "card.wav", "指纹识别成功。": "fingerprint.wav", NEW_CARD: "unknown.wav"}
IR_ACTIONS = {"OK": "确认", "#": "退出"}
NAVIGATION_SPEECH = ("infrared", "focus")


class Announcements(QObject):
    successNotice = pyqtSignal(str, str)
    changed = pyqtSignal()

    def __init__(self, ambient, color, motion, hall, gnss, ultrasonic, fingerprint,
                 nfc, rgb, printer, audio, network, current_page, parent):
        super().__init__(parent)
        self.ambient, self.color, self.motion, self.hall = ambient, color, motion, hall
        self.gnss, self.ultrasonic, self.fingerprint = gnss, ultrasonic, fingerprint
        self.nfc, self.rgb, self.printer = nfc, rgb, printer
        self.audio, self.network, self.current_page = audio, network, current_page
        self.status_text = ""
        self.collecting = False
        self.temporary = []
        self.queue = deque()
        self.temp = tempfile.TemporaryDirectory(prefix="board-announcer-")
        self.wave = str(Path(self.temp.name) / "speech.wav")
        self.use_onset = speech_onset.LEXICON.is_file()
        self.synthesizing = None
        self.ready = OrderedDict()
        self.control_bank = None
        try:
            self.control_bank = zipfile.ZipFile(Path(__file__).with_name("control-voice.zip"))
        except (OSError, zipfile.BadZipFile):
            pass
        self.tts = QProcess(self)
        self.player = QProcess(self)
        self.play_serial = 0
        self.tts.readyReadStandardOutput.connect(self.on_wave)
        self.tts.readyReadStandardError.connect(self.tts.readAllStandardError)
        self.player.readyReadStandardError.connect(self.player.readAllStandardError)
        self.player.readyReadStandardOutput.connect(self.on_played)
        self.player.finished.connect(self.player_exited)
        self.player.errorOccurred.connect(self.process_error)
        self.tts.errorOccurred.connect(self.process_error)
        self.tts.finished.connect(self.engine_exited)
        self.deadline = QTimer(self, singleShot=True, interval=90000)
        self.deadline.timeout.connect(lambda: self.fail("语音处理超时"))
        self.stage = ""
        self.current_kind = ""
        self.current_phrase = ""
        self.sensor_timer = QTimer(self, singleShot=True, interval=3200)
        self.sensor_timer.timeout.connect(self.describe_sensors)
        self.system_timer = QTimer(self, singleShot=True, interval=600)
        self.system_timer.timeout.connect(self.describe_system)

    @pyqtProperty(str, notify=changed)
    def status(self):
        return self.status_text

    @pyqtProperty(bool, notify=changed)
    def active(self):
        return bool(self.stage or self.collecting or self.queue or self.system_timer.isActive())

    def show(self, text):
        self.status_text = text
        self.changed.emit()

    def submit(self, kind, phrases):
        jobs = [(kind, phrase) for phrase in phrases if phrase]
        if not jobs:
            return
        if kind == "card" or kind in NAVIGATION_SPEECH:
            ahead = ("card",) if kind == "card" else ("card", *NAVIGATION_SPEECH)
            pos = next((i for i, (key, _) in enumerate(self.queue) if key not in ahead), len(self.queue))
            for item in reversed(jobs):
                self.queue.insert(pos, item)
        else:
            self.queue = deque(item for item in self.queue if item[0] != kind)
            self.queue.extend(jobs)
        self.next_phrase()

    def card_file(self, job):
        phrase = ("pinyin-onset-v1\0" if self.use_onset else "") + job[1]
        return Path(__file__).with_name(".recognition-cache") / (hashlib.sha256(phrase.encode()).hexdigest() + ".wav")

    def recorded(self, job):
        if job[0] == "card":
            path = FEEDBACK_AUDIO / RECORDED[job[1]] if job[1] in RECORDED else self.card_file(job)
        elif job[0] == "infrared":
            path = FEEDBACK_AUDIO / f"ir-{job[1]}.wav"
        elif job[0] == "focus":
            title = job[1]
            if Path(title).name == title and len(title.encode()) < 200:
                path = FEEDBACK_AUDIO / f"focus-{title}.wav"
                if path.is_file():
                    return str(path)
            if self.control_bank is None or title not in self.control_bank.NameToInfo:
                return None
            path = Path(self.temp.name) / (hashlib.sha256(title.encode()).hexdigest() + ".wav")
            if not path.exists():
                path.write_bytes(self.control_bank.read(title))
        else:
            return None
        return str(path) if path.is_file() else None

    def prepare(self):
        if self.synthesizing is not None:
            return
        for kind, phrase in self.queue:
            if kind == "focus" or (kind, phrase) in self.ready or self.recorded((kind, phrase)):
                continue
            if kind == "sensors" and sensor_speech.available(phrase):
                continue
            self.synthesizing = (kind, phrase)
            text = sensor_speech.spoken(phrase) if kind == "sensors" else phrase
            if self.use_onset:
                text = speech_onset.mark_sentences(text)
            if self.tts.state() == QProcess.NotRunning:
                args = [self.wave, str(speech_onset.LEXICON)] if self.use_onset else [self.wave]
                self.tts.start("/opt/edge-ai/mandarin-tts/bin/mandarin-tts", args)
            self.tts.write(text.replace("\0", "").encode() + b"\0")
            break

    def next_phrase(self):
        self.prepare()
        if self.stage == "playback" or not self.queue:
            return
        job = self.queue[0]
        if job[0] != "focus" and job not in self.ready and not self.recorded(job) and (job[0] != "sensors" or not sensor_speech.available(job[1])):
            # 动态数值正在合成，先播独立的设备状态，避免空等。
            job = next((item for item in self.queue if job[0] == "sensors" and item[0] == "sensors"
                        and item[1].startswith(("灯带", "摄像头", "已发现打印", "未发现打印"))
                        and sensor_speech.available(item[1])), None)
            if job is None:
                self.stage = "synthesis"
                self.show("正在准备语音")
                self.deadline.start()
                return
        self.queue.remove(job)
        self.current_kind, self.current_phrase = job
        phrase = self.current_phrase
        if job in self.ready:
            path = self.ready[job]
            self.ready.move_to_end(job)
        elif self.recorded(job):
            path = self.recorded(job)
        elif job[0] == "focus":
            path = None
        else:
            path = str(Path(self.temp.name) / "sensor.wav")
            sensor_speech.render(phrase, path)
        self.play(path)
        self.show("正在播报")
        self.prepare()

    def on_wave(self):
        while self.tts.canReadLine():
            result = bytes(self.tts.readLine()).strip()
            job = self.synthesizing
            if job is None:
                continue
            if result != b"done":
                self.fail("普通话合成失败")
                return
            digest = hashlib.sha256(repr(job).encode()).hexdigest()
            path = str(Path(self.temp.name) / (digest + ".wav"))
            os.replace(self.wave, path)
            if job[0] == "card" and job[1] not in RECORDED:
                dest = self.card_file(job)
                try:
                    dest.parent.mkdir(mode=0o700, exist_ok=True)
                    with tempfile.NamedTemporaryFile(dir=dest.parent) as tmp:
                        with open(path, "rb") as src:
                            shutil.copyfileobj(src, tmp)
                        tmp.flush()
                        # 同一文件系统原子发布，读者只会看到完整音频。
                        if not dest.exists():
                            os.link(tmp.name, dest)
                    for old in sorted(dest.parent.glob("*.wav"), key=lambda f: f.stat().st_mtime, reverse=True)[64:]:
                        old.unlink(missing_ok=True)
                except OSError:
                    pass  # 缓存目录不可写时仍使用本次会话的音频。
            self.ready[job] = path
            if len(self.ready) > 48:
                _, oldest = self.ready.popitem(last=False)
                Path(oldest).unlink(missing_ok=True)
            self.synthesizing = None
            self.next_phrase()

    def play(self, path):
        self.stage = "playback"
        if self.player.state() == QProcess.NotRunning:
            self.player.start(sys.executable, [str(Path(__file__).with_name("announcement_player.py"))])
        text = None if path else self.current_phrase
        self.player_command(path or str(Path(self.temp.name) / "focus.wav"), text)
        self.deadline.start()

    def player_command(self, path, text=None):
        self.play_serial += 1
        self.player.write(json.dumps([self.play_serial, path, text]).encode() + b"\n")

    def player_exited(self, *_):
        if self.stage == "playback":
            self.fail("音频输出失败")

    def on_played(self):
        while self.player.canReadLine():
            done = bytes(self.player.readLine()).strip()
            if self.stage == "playback" and done == str(self.play_serial).encode():
                self.deadline.stop()
                self.stage = ""
                if not self.queue:
                    self.show("播报完成")
                self.next_phrase()

    def engine_exited(self, *_):
        if self.synthesizing is not None:
            self.fail("普通话引擎已退出")

    def process_error(self, error):
        if error == QProcess.FailedToStart:
            self.fail("语音引擎或播放器启动失败")

    def fail(self, reason):
        self.shutdown()
        self.show(reason)

    def release_sensors(self):
        for device, page in self.temporary:
            if self.current_page() not in (page, 23, 31):
                device.set_active(False)
        self.temporary.clear()
        self.collecting = False

    @pyqtSlot()
    def stop(self):
        self.shutdown()
        self.show("已停止播报")

    def shutdown(self):
        self.sensor_timer.stop()
        self.system_timer.stop()
        self.release_sensors()
        self.deadline.stop()
        self.stage = ""
        self.queue.clear()
        self.synthesizing = None
        self.stop_player()
        if self.tts.state() != QProcess.NotRunning:
            self.tts.kill()
            self.tts.waitForFinished(1000)

    def stop_player(self):
        if self.player.state() != QProcess.NotRunning:
            if self.player.processId() > 0:
                try:
                    os.killpg(self.player.processId(), signal.SIGKILL)
                except ProcessLookupError:
                    pass
            self.player.kill()
            self.player.waitForFinished(1000)

    def recognition(self, title, detail, phrases):
        self.successNotice.emit(title, detail)
        if self.stage == "playback" and self.current_kind in ("sensors", "system"):
            # 识别优先，随后从被打断的短句继续播报。
            self.queue.appendleft((self.current_kind, self.current_phrase))
            self.stage = ""
            self.deadline.stop()
            self.stop_player()
        self.submit("card", phrases)

    def fingerprint_matched(self, slot):
        self.recognition("指纹识别成功", f"模板 ID {slot}", ["指纹识别成功。"])

    @pyqtSlot(str)
    def infrared_key(self, key):
        phrase = IR_ACTIONS.get(key)
        if phrase:
            self.discard_navigation(("focus",))
            self.submit("infrared", [phrase])

    @pyqtSlot(str)
    @pyqtSlot(str, bool)
    def desktop_focus(self, title, moving=True):
        if not title:
            return
        kinds = NAVIGATION_SPEECH if moving else ("focus",)
        self.discard_navigation(kinds)
        self.submit("focus", [title])

    def discard_navigation(self, kinds):
        self.queue = deque(job for job in self.queue if job[0] not in kinds)
        if self.stage == "playback" and self.current_kind in kinds:
            self.stage = ""
            self.deadline.stop()
            if self.player.state() != QProcess.NotRunning:
                self.player_command(None)

    @pyqtSlot()
    def stop_infrared(self):
        self.queue = deque(job for job in self.queue if job[0] not in NAVIGATION_SPEECH)
        if self.stage == "playback" and self.current_kind in NAVIGATION_SPEECH:
            self.stage = ""
            self.stop_player()
        elif self.stage != "synthesis":
            return
        self.stage = ""
        self.deadline.stop()
        if self.queue:
            self.next_phrase()
        else:
            self.show("图标播报已关闭")

    @pyqtSlot(str)
    def card(self, message):
        if message.startswith("发现新卡 "):
            self.recognition("已读取新卡", "请登记姓名", [NEW_CARD])
        elif message.endswith(("签到成功", "今天已签到")):
            name = message.rsplit(" · ", 1)[0]
            fresh = message.endswith("签到成功")
            speech = name + ("，签到成功。" if fresh else "，今天已经签过到了。")
            phrases = [speech] if ("card", speech) in self.ready or self.recorded(("card", speech)) else [READ_CARD, speech]
            self.recognition("刷卡成功", name + (" · 签到成功" if fresh else " · 今天已签到"), phrases)
        else:
            self.submit("card", ["这次签到没有保存，请查看屏幕上的提示。"])

    @pyqtSlot()
    def system(self):
        self.before = cpu_ticks()
        self.system_timer.start()
        self.show("正在采集系统状态")

    def describe_system(self):
        total, idle = cpu_ticks()
        span = total - self.before[0]
        cpu = round(100 * (1 - (idle - self.before[1]) / span)) if span else 0
        minutes = int(float(read("/proc/uptime").split()[0])) // 60
        mem = {k: int(v.split()[0]) for line in read("/proc/meminfo").splitlines()
               for k, v in [line.split(":", 1)]}
        disk = shutil.disk_usage("/")
        lines = self.network.lines
        wifi = any("Wi-Fi" in line and "切换" not in line and "正在" not in line for line in lines)
        wired = any("有线" in line for line in lines)
        net = ("无线和有线网络都已连接" if wifi and wired else "当前使用无线网络" if wifi
               else "有线接口已连接" if wired else "当前没有网络连接")
        if any("AP" in line for line in lines):
            net = "开发板正在提供无线热点" + ("，有线接口也已连接" if wired else "")
        report = [f"现在是{time.strftime('%H点%M分')}。系统已运行{minutes // 60}小时{minutes % 60}分钟。",
                  f"处理器当前使用率约百分之{cpu}，可用内存约{mem['MemAvailable'] / 1048576:.1f}吉字节。",
                  f"系统分区还剩{disk.free // 1048576}兆字节。" + ("空间偏紧。" if disk.free < disk.total * .1 else ""),
                  net + "。"]
        for zone in Path("/sys/class/thermal").glob("thermal_zone*"):
            value = read(zone / "temp")
            if "cpu" in read(zone / "type").lower() and value.lstrip("-").isdigit():
                report.insert(2, f"处理器温度约{int(value)/1000:.0f}度。")
                break
        self.submit("system", report)

    @pyqtSlot()
    def sensors(self):
        if self.collecting or (self.stage and self.current_kind == "sensors") or any(
                kind == "sensors" for kind, _ in self.queue):
            return
        self.collecting = True
        self.submit("sensors", [sensor_speech.INTRO[0 if self.nfc.firmware else 1]])
        self.ambient.refresh()
        self.color.refresh()
        self.fingerprint.run("probe")
        self.printer.detect()
        self.temporary = []
        for device, page, active in ((self.gnss, 12, self.gnss.timer.isActive()),
                                     (self.hall, 13, self.hall.fd is not None),
                                     (self.motion, 21, self.motion.active)):
            if not active:
                device.set_active(True)
                self.temporary.append((device, page))
        self.sensor_timer.start()

    def describe_sensors(self):
        report, missing = [], []
        env = self.ambient.state["values"]
        if env and not self.ambient.pending:
            report.append(f"气温是{env['temperature']:g}摄氏度，相对湿度是百分之{env['humidity']:g}。")
        else:
            missing.append("温湿度")
        sample = self.color.state["sample"]
        if sample and not self.color.color_pending:
            red, green, blue = (sample[k] for k in ("red", "green", "blue"))
            channels = sorted(zip((red, green, blue), ("红", "绿", "蓝")), reverse=True)
            if not channels[0][0]:
                description = "当前没有测到明显的光"
            elif channels[0][0] > channels[1][0] * 1.15:
                description = f"{channels[0][1]}光分量最高"
            else:
                description = "最强的两个颜色分量很接近"
            report.append(f"颜色传感器检测到{description}，总光强读数为{sample['clear']}。")
        else:
            missing.append("颜色")
        motion = self.motion.state
        if motion.get("accel"):
            g = sum(x*x for x in motion["accel"]) ** .5
            spin = sum(x*x for x in motion["gyro"]) ** .5
            report.append(f"加速度约为{g:.2f}倍标准重力，角速度约为每秒{spin:.0f}度。")
        else:
            missing.append("六轴")
        hall = self.hall.state
        if hall["level"] >= 0:
            report.append(("霍尔输入现在为低电平" if not hall["level"] else "霍尔输入现在为高电平")
                          + (f"，折算转速约每分钟{hall['rpm']:.0f}转。" if hall["rpm"] else "，采样期间没有测出转速。"))
        else:
            missing.append("霍尔")
        gps = self.gnss.state
        if gps.get("fix") and gps.get("latitude") is not None:
            report.append(f"北斗已经定位，纬度{gps['latitude']:.3f}，经度{gps['longitude']:.3f}。")
        elif self.gnss.last_update and time.monotonic() - self.gnss.last_update < 4:
            report.append(f"北斗正在搜星，本次报文有{gps.get('satellites', 0)}颗卫星参与定位。")
        else:
            missing.append("北斗")
        stamp, distance = self.ultrasonic.recent
        if distance is not None and time.monotonic() - stamp < 30:
            report.append(f"最近一次超声波测距是{distance:g}厘米。")
        else:
            missing.append("超声波")
        if not self.fingerprint.busy and self.fingerprint.count >= 0:
            report.append(f"指纹库里有{self.fingerprint.count}枚指纹。")
        else:
            missing.append("指纹")
        if missing:
            report.append("这次没有有效读数的项目是，" + "、".join(missing) + "。")
        lamp = self.rgb.effect or ("常亮" if any(self.rgb.color) else "关灯")
        report.extend([f"灯带当前指令为{lamp}，舵机" + ("正在驱动。" if self.color.servo_on else "已停止驱动。"),
                       ("已发现打印接口。" if self.printer.devices else "未发现打印接口。")
                       + f"音频输出为{self.audio.output}，音量百分之{self.audio.volume}。"])
        camera = Path("/sys/bus/i2c/devices/1-0036/driver").is_symlink()
        gamepad = any(Path("/sys/class/input").glob("js*"))
        sata = any("ata" in part and part[3:].isdigit() for disk in Path("/sys/class/block").glob("sd*")
                   for part in disk.resolve().parts)
        report.append(("摄像头驱动已就绪。" if camera else "摄像头驱动未就绪。")
                      + ("系统识别到了游戏手柄。" if gamepad else "目前没有识别到游戏手柄。")
                      + ("已识别到板载硬盘接口上的硬盘。" if sata else "目前没有识别到板载硬盘接口上的硬盘。"))
        self.release_sensors()
        for message in report:
            clauses = re.split("[，。]", message) if sensor_speech.numeric(message) else [message]
            self.queue.extend(("sensors", clause if clause.endswith("。") else clause + "。")
                              for clause in clauses if clause)
        self.next_phrase()
