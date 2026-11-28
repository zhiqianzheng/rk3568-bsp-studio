"""桌面任务和电源操作。任务只接收启动器持有的应用实例。"""
import os
import pwd
import signal
from pathlib import Path

from PyQt5.QtCore import QObject, QCoreApplication, pyqtSlot


def terminal_job(entry, account):
    # 只列普通终端用户带控制终端的命令。会话主 shell 由终端本身管理。
    try:
        if entry.stat().st_uid != account:
            return None
        name, _, tail = (entry / "stat").read_text().rpartition(")")
        fields = tail.split()
        pid = int(entry.name)
        if int(fields[4]) == 0 or pid == int(fields[3]) or fields[0] == "Z":
            return None
        return dict(page=-2, pid=pid, name=name.split("(", 1)[1], birth=fields[19])
    except (OSError, ValueError, IndexError):
        return None


class DesktopControls(QObject):
    def __init__(self, music, voice, ai, studio, announcements, parent):
        super().__init__(parent)
        self.tasks = {
            26: (music.process.processId, music.stop),
            23: (voice.codex.processId, voice.close_session),
            5: (ai.process.processId, ai.cancel),
            28: (studio.proc.processId, studio.shutdown),
            31: (lambda: -1 if announcements.active else 0, announcements.stop),
        }
        self.account = pwd.getpwnam("boardterm").pw_uid
        self.power_pending = False

    def add_player(self, page, player):
        self.tasks[page] = (lambda: player.process.pid if player.running else 0, player.stop)

    @pyqtSlot(result="QVariantList")
    def running(self):
        rows = []
        for page, (get_pid, _) in self.tasks.items():
            pid = get_pid()
            if pid:
                rows.append(dict(page=page, pid=pid))
        for entry in Path("/proc").glob("[0-9]*"):
            job = terminal_job(entry, self.account)
            if job:
                rows.append(job)
        return rows

    @pyqtSlot(int, int, str)
    def stop(self, page, pid, birth):
        if page == -2 and pid > 1:
            try:
                handle = os.pidfd_open(pid)
                try:
                    job = terminal_job(Path("/proc") / str(pid), self.account)
                    if job and job["birth"] == birth:
                        signal.pidfd_send_signal(handle, signal.SIGKILL)
                finally:
                    os.close(handle)
            except ProcessLookupError:
                pass
            return
        task = self.tasks.get(page)
        if task and task[0]() == pid:
            task[1]()

    @pyqtSlot(str, result=str)
    def power(self, action):
        if self.power_pending:
            return "电源操作正在进行"
        if action in ("off", "reboot"):
            self.power_pending = True
            QCoreApplication.exit(40 if action == "off" else 41)
            return ""
        if action == "sleep":
            try:
                state = Path("/sys/power/state")
                if "mem" not in state.read_text().split():
                    return "内核未提供挂起到内存"
                os.sync()
                state.write_text("mem\n")
            except OSError as exc:
                return "休眠失败：" + str(exc)
        return ""
