"""Periodically synchronize the board wall clock and its boot RTC from NTP."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from itertools import combinations
import os
from pathlib import Path
import socket
import struct
import subprocess
import time
from threading import Thread
from zoneinfo import ZoneInfo

from PyQt5.QtCore import QObject, QTimer, pyqtProperty, pyqtSignal, pyqtSlot

PEERS = ('ntp.aliyun.com', 'ntp.tencent.com', 'time.cloudflare.com')
BEIJING = ZoneInfo('Asia/Shanghai')
RTC = Path('/sys/class/rtc/rtc0')


def timestamp(raw):
    seconds, fraction = struct.unpack('!II', raw)
    # Unfold the NTP era covering this board's production lifetime (2020–2156).
    if seconds < 3786825600:
        seconds += 2**32
    return seconds - 2208988800 + fraction / 2**32


def sample(peer):
    nonce = os.urandom(8)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(3)
        sock.connect((peer, 123))
        sent = time.monotonic()
        sock.send(b'\x23' + bytes(39) + nonce)
        data = sock.recv(512)
        received = time.monotonic()
    if (len(data) < 48 or data[0] >> 6 == 3 or data[0] & 7 != 4 or
            (data[0] >> 3) & 7 not in (3,4) or not 1 <= data[1] <= 15 or
            data[24:32] != nonce or not any(data[32:40]) or not any(data[40:48])):
        raise ValueError('无有效授时')
    rx, tx = timestamp(data[32:40]), timestamp(data[40:48])
    delay = received - sent - (tx-rx)
    if tx < rx or not -0.01 <= delay <= 2:
        raise ValueError('往返时延异常')
    return peer, tx + max(0,delay)/2 - received


def synchronize():
    with ThreadPoolExecutor(max_workers=len(PEERS)) as pool:
        futures = [pool.submit(sample, p) for p in PEERS]
        samples = []
        for future in futures:
            try:
                samples.append(future.result())
            except (OSError, ValueError):
                pass
    pairs = list(combinations(samples, 2))
    if not pairs:
        raise OSError('可用 NTP 源不足，请检查网络和 UDP 123')
    first, second = min(pairs,key=lambda pair: abs(pair[0][1]-pair[1][1]))
    if abs(first[1]-second[1]) > 1:
        raise ValueError('授时源结果不一致')
    target = time.monotonic() + (first[1]+second[1])/2
    if abs(target-time.time()) > 0.1:
        time.clock_settime(time.CLOCK_REALTIME, target)
    if abs(time.time()-target) > 1:
        raise OSError('系统时间回读失败')
    detail = first[0]+' / '+second[0]+' · '+datetime.now(BEIJING).strftime('%Y-%m-%d %H:%M:%S')
    try:
        subprocess.run(['/sbin/hwclock','--systohc','--utc','--noadjfile','--rtc','/dev/rtc0'],
                       check=True,capture_output=True,timeout=8)
        if abs(int((RTC/'since_epoch').read_text())-time.time()) > 2:
            raise ValueError('写入后回读偏差过大')
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return False, detail+' · 系统已校准，RTC 写入失败：'+str(error)
    return True, detail+' · RTC 已写入并回读'


class NetworkTime(QObject):
    changed = pyqtSignal()
    finished = pyqtSignal(bool,str)

    def __init__(self, parent):
        super().__init__(parent)
        self.working = False
        self.message = '等待首次联网校时'
        self.finished.connect(self.done)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.sync)
        self.timer.start(4000)

    @pyqtProperty(str,notify=changed)
    def status(self):
        return self.message

    @pyqtProperty(bool,notify=changed)
    def busy(self):
        return self.working

    @pyqtSlot(result=str)
    def current(self):
        return datetime.now(BEIJING).strftime('%Y-%m-%d  %H:%M:%S')

    @pyqtSlot()
    def sync(self):
        if self.working:
            return
        self.timer.stop()
        self.message = '正在查询 NTP…'
        self.working = True
        self.changed.emit()
        def work():
            try:
                ok, detail = synchronize()
            except (ValueError,OSError) as error:
                ok, detail = False, str(error)
            self.finished.emit(ok, detail)
        Thread(target=work,daemon=True).start()

    @pyqtSlot(bool,str)
    def done(self,ok,detail):
        self.working = False
        self.message = detail if ok else detail+' · 30 秒后重试'
        self.timer.start(6*3600000 if ok else 30000)
        self.changed.emit()
