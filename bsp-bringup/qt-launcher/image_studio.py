"""Independent image generator and local Mandarin dictation for the Qt launcher."""
import base64
import binascii
import errno
from datetime import datetime
import json
from pathlib import Path
import random
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from PyQt5.QtCore import QObject, QProcess, Qt, QUrl, pyqtProperty, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QImage

from codex_voice import CodexVoice

CONFIG = Path("/home/boardterm/.config/rk-image-studio/provider.json")
GALLERY = Path("/opt/edge-ai/image-wallpapers")


class StudioError(Exception):
    pass


def make_wallpaper(prompt, directory):
    try:
        config = json.loads(CONFIG.read_text())
        if not all(isinstance(config.get(k), str) and config[k] for k in ("base", "model", "key")):
            raise ValueError()
    except (AttributeError, OSError, ValueError) as exc:
        raise StudioError("无法读取生图专用的服务地址、模型或密钥") from exc
    # 先确认壁纸库可写，避免接口生成成功后才发现图片无法落盘。
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryFile(dir=directory):
        pass
    request = Request(config["base"] + "/images/generations",
                      data=json.dumps(dict(model=config["model"], size="1536x1024",
                                           prompt=prompt + "。横向壁纸构图，主要内容置于中央，适合 1024×600 屏幕。")).encode(),
                      headers={"Content-Type": "application/json", "Authorization": "Bearer " + config["key"],
                               "x-openai-actor-authorization": "local-image-extension"})
    with urlopen(request, timeout=240) as response:
        try:
            result = json.loads(response.read(40 * 1024 * 1024))
            raw = base64.b64decode(result["data"][0]["b64_json"], validate=True)
        except (KeyError, IndexError, TypeError, ValueError, binascii.Error) as exc:
            raise StudioError("生图服务返回了无法解析的图片数据") from exc
    image = QImage.fromData(raw)
    if image.isNull():
        raise StudioError("服务返回的图片无法读取")
    image = image.scaled(1024, 600, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    image = image.copy((image.width()-1024)//2, (image.height()-600)//2, 1024, 600)
    name = "AI-" + datetime.now().strftime("%m%d-%H%M%S-") + uuid4().hex[:5]
    path = directory / (name + ".jpg")
    pending = path.with_suffix(".part")
    try:
        if not image.save(str(pending), "JPEG", 92):
            raise StudioError("壁纸库写入失败，请检查可用空间和权限")
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
    return path


class ImageDictation(CodexVoice):
    recognized = pyqtSignal(str)

    def submit(self, text):
        self.move("idle", "语音已转成文字")
        self.recognized.emit(text)

    @pyqtSlot(bool)
    def set_active(self, active):
        if active:
            self.warm_decoder()
        else:
            self.stop_audio()
            self.decoder.kill()


class ImageStudio(QObject):
    changed = pyqtSignal()

    def __init__(self, wallpapers, parent=None):
        super().__init__(parent)
        self.wallpapers = wallpapers
        self.note = ""
        self.prompt = ""
        self.busy = False
        self.path = next(iter(sorted(GALLERY.glob("*.jpg"), key=lambda p:p.stat().st_mtime, reverse=True)), None)
        self.proc = QProcess(self)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.failed_start)

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return dict(status=self.note, busy=self.busy, prompt=self.prompt,
                    image=QUrl.fromLocalFile(str(self.path)).toString() if self.path else "")

    @pyqtSlot(str, bool)
    def generate(self, prompt, surprise):
        if self.busy:
            return
        if surprise:
            subject = random.choice(["云海间的山城", "深海水母", "停在花上的蜂鸟", "星光下的天文台", "雨后的小巷", "沙丘中的绿洲"])
            style = random.choice(["水彩插画", "电影摄影", "剪纸艺术", "版画", "细腻油画"])
            light = random.choice(["温暖金色光影", "蓝紫色暮光", "柔和晨光", "青绿色调"])
            prompt = f"{subject}，{style}，{light}"
        self.prompt = prompt.strip()[:1600]
        if not self.prompt:
            return
        self.busy = True
        self.note = "正在生成，可离开本页…"
        self.changed.emit()
        self.proc.start("/usr/bin/python3", [str(Path(__file__).resolve())])
        self.proc.write(self.prompt.encode())
        self.proc.closeWriteChannel()

    def failed_start(self, error):
        if error == QProcess.FailedToStart:
            self.busy = False
            self.note = "无法启动生图程序"
            self.changed.emit()

    def finished(self, code, _status):
        self.busy = False
        try:
            result = json.loads(bytes(self.proc.readAllStandardOutput()))
            if code or "path" not in result:
                raise ValueError(result.get("error", "生图失败"))
            self.path = Path(result["path"])
            self.wallpapers.refresh_gallery()
            self.note = "已加入壁纸库，可设为桌面或开机壁纸"
        except (ValueError, OSError) as exc:
            self.note = str(exc) if isinstance(exc, ValueError) and not isinstance(exc,json.JSONDecodeError) else "生成中断，请重试"
        self.changed.emit()

    def shutdown(self):
        if self.proc.state() != QProcess.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(1500)


if __name__ == "__main__":
    try:
        path = make_wallpaper(sys.stdin.buffer.read(10000).decode(), GALLERY)
        print(json.dumps(dict(path=str(path))))
    except Exception as exc:
        if isinstance(exc, HTTPError):
            reason = f"生图服务返回 HTTP {exc.code}"
        elif isinstance(exc, (URLError, TimeoutError)):
            reason = "无法连接生图服务或请求超时"
        elif isinstance(exc, PermissionError):
            reason = "壁纸库没有写入权限"
        elif isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
            reason = "壁纸库空间已满"
        elif isinstance(exc, StudioError):
            reason = str(exc)
        else:
            reason = "图片生成失败，请重试"
        print(json.dumps(dict(error=reason)))
        sys.exit(1)
