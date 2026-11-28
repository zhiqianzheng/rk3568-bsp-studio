from pathlib import Path
from PyQt5.QtCore import QObject, Qt, QUrl, pyqtProperty, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QImage, QImageReader
from PyQt5.QtWidgets import QFileDialog

DIR = Path(__file__).resolve().parent / "wallpapers"


class Wallpapers(QObject):
    changed = pyqtSignal()
    galleryChanged = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.note = ""
        self.refresh_gallery()

    def refresh_gallery(self):
        presets = list(sorted(Path("/opt/edge-ai/image-wallpapers").glob("*.jpg"), key=lambda p:p.stat().st_mtime, reverse=True))
        presets += [DIR / "蓝花.jpg", DIR / "樱树.jpg"]
        presets.extend(sorted(DIR.with_name("wallpaper-gallery").glob("*.jpg")))
        self.presets = {p.stem: p for p in presets if p.is_file()}

        self.galleryChanged.emit()

    @pyqtProperty("QVariantList", notify=galleryChanged)
    def gallery(self):
        return [{"name": name, "url": QUrl.fromLocalFile(str(path)).toString()}
                for name, path in self.presets.items()]

    @pyqtProperty(str, notify=changed)
    def desktop(self):
        p = DIR / "desktop.jpg"
        return QUrl.fromLocalFile(str(p)).toString() + "?v=" + str(p.stat().st_mtime_ns) if p.exists() else ""

    @pyqtProperty(str, notify=changed)
    def status(self):
        return self.note

    @pyqtSlot(bool, str)
    def apply(self, boot, choice):
        file = DIR / ("boot.bgra" if boot else "desktop.jpg")
        try:
            if choice == "默认":
                file.unlink(missing_ok=True)
            else:
                path = str(self.presets.get(choice, ""))
                if choice == "选择图片":
                    path, _ = QFileDialog.getOpenFileName(None, "选择壁纸", "/home/boardterm", "图片 (*.jpg *.jpeg *.png *.bmp)")
                    if not path:
                        return
                reader = QImageReader(path)
                reader.setAutoTransform(True)
                image = reader.read()
                if image.isNull():
                    raise ValueError("无法读取图片")
                image = image.scaled(1024, 600, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                image = image.copy((image.width()-1024)//2, (image.height()-600)//2, 1024, 600)
                pending = file.with_suffix(".tmp")
                if boot:
                    image = image.convertToFormat(QImage.Format_RGB32)
                    pending.write_bytes(image.constBits().asstring(image.sizeInBytes()))
                elif not image.save(str(pending), "JPEG", 90):
                    raise ValueError("无法保存图片")
                pending.replace(file)
            self.note = "开机画面已保存，下次启动生效" if boot else "桌面背景已更新"
        except (ValueError, OSError) as error:
            self.note = str(error)
        self.changed.emit()
