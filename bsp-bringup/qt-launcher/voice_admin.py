"""Run board commands with local one-command or voice-session authorization."""
import os
import signal

from PyQt5.QtCore import QObject, QProcess, QTimer, pyqtProperty, pyqtSignal, pyqtSlot


class LocalCommand(QObject):
    changed = pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        self.session_enabled = False
        self.command = ""
        self.reason = ""
        self.reply = None
        self.output = bytearray()
        self.proc = QProcess(self)
        self.proc.setWorkingDirectory("/home/boardterm")
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.drain)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.error)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.cancel)

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return dict(command=self.command, reason=self.reason, sessionEnabled=self.session_enabled,
                    running=self.proc.state() != QProcess.NotRunning)

    @pyqtSlot(bool)
    def set_session_enabled(self, enabled):
        self.session_enabled = enabled
        if not enabled:
            self.cancel()
        elif self.reply and self.proc.state() == QProcess.NotRunning:
            self.approve()
        else:
            self.changed.emit()

    def request(self, args, reply):
        command, reason = args.get("command"), args.get("reason")
        if self.reply or self.proc.state()!=QProcess.NotRunning:
            reply("上一条命令尚未结束", False)
            return
        if not all(isinstance(v,str) and v.strip() and "\0" not in v for v in (command,reason)) or len(command)>4096:
            reply("无效的命令或说明", False)
            return
        self.command, self.reason, self.reply = command, reason, reply
        self.output.clear()
        if self.session_enabled:
            self.approve()
            return
        self.timer.start(45000)
        self.changed.emit()

    @pyqtSlot()
    def approve(self):
        if not self.reply or self.proc.state()!=QProcess.NotRunning:
            return
        self.proc.start("/usr/bin/setsid", ["/bin/sh", "-c", self.command])
        self.proc.closeWriteChannel()
        self.timer.start(35000)
        self.changed.emit()

    def drain(self):
        self.output.extend(bytes(self.proc.readAllStandardOutput()))
        del self.output[:-12000]

    def complete(self, result, ok):
        self.timer.stop()
        callback, self.reply = self.reply, None
        self.command = self.reason = ""
        self.changed.emit()
        if callback:
            callback(result, ok)

    @pyqtSlot()
    def cancel(self):
        if self.proc.state()!=QProcess.NotRunning:
            pid = int(self.proc.processId())
            if pid > 0:
                try:
                    os.killpg(pid, signal.SIGKILL)
                except ProcessLookupError:
                    self.proc.kill()
        self.complete("命令已取消或超时", False)

    def finished(self, code, status):
        self.drain()
        self.complete({"exit": code, "output": self.output.decode(errors="replace")},
                      status==QProcess.NormalExit and code==0)

    def error(self, code):
        if code==QProcess.FailedToStart:
            self.complete(self.proc.errorString(), False)
