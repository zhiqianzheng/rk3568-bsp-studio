from threading import Thread
from PyQt5.QtCore import QObject, QCoreApplication, pyqtProperty, pyqtSignal, pyqtSlot
import ota_store as store


class OtaPanel(QObject):
    changed = pyqtSignal()
    completed = pyqtSignal(str, int, bool)

    def __init__(self):
        super().__init__()
        self.snapshot = store.state()
        self.message = self.snapshot['message']
        self.pending = 0
        self.working = False
        self.completed.connect(self.done)

    @pyqtProperty(str, notify=changed)
    def status(self):
        return self.message

    @pyqtProperty(int, notify=changed)
    def version(self):
        return self.snapshot['version']

    @pyqtProperty(bool, notify=changed)
    def busy(self):
        return self.working

    @pyqtProperty(int, notify=changed)
    def available(self):
        return self.pending

    @pyqtProperty(bool, notify=changed)
    def rollbackAvailable(self):
        return store.can_restore()

    @pyqtSlot()
    def refresh(self):
        current = store.state()
        if current != self.snapshot and not self.working:
            self.snapshot = current
            self.message = current['message']
            self.changed.emit()

    @pyqtSlot(str)
    def request(self, action):
        if self.working or action not in ('check', 'install', 'rollback'):
            return
        self.refresh()
        if (store.STATE / 'trial').exists():
            self.message = '正在验证新版桌面，请稍后再试'
            self.changed.emit()
            return
        expected = self.pending
        self.working = True
        self.message = '正在检查签名版本…' if action == 'check' else '正在准备切换版本…'
        self.changed.emit()

        def work():
            try:
                if action == 'check':
                    _, item = store.latest()
                    version = item['version']
                    if version <= self.version:
                        self.completed.emit('当前已是最新版本', 0, False)
                    elif item['base'] != self.version:
                        self.completed.emit(f"此包需要先安装版本 {item['base']}", 0, False)
                    else:
                        self.completed.emit(f'可升级至版本 {version}', version, False)
                else:
                    if action == 'install':
                        store.stage(expected)
                    elif store.can_restore():
                        store.record(store.STATE / 'action', 'rollback')
                    else:
                        raise ValueError('没有可恢复的版本')
                    self.completed.emit('正在重启桌面…', 0, True)
            except Exception as error:
                self.completed.emit(f'操作失败：{error}', 0, False)

        Thread(target=work, daemon=True).start()

    @pyqtSlot(str, int, bool)
    def done(self, message, pending, restart):
        self.message, self.pending, self.working = message, pending, restart
        self.changed.emit()
        if restart:
            QCoreApplication.exit(42)
