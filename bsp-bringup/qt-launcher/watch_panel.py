import csv
import os
import sqlite3
import time
from datetime import datetime
from PyQt5.QtCore import QObject, pyqtProperty, pyqtSignal, pyqtSlot
from watch_log import DB, DAY, PROFILES


def stamp(t):
    return datetime.fromtimestamp(t).strftime("%m-%d %H:%M") if t else ""


class WatchPanel(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.data = {}
        self.message = ""

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return self.data

    def connect(self):
        return sqlite3.connect(DB.as_uri()+"?mode=rw", uri=True, timeout=0.4)

    @pyqtSlot()
    def refresh(self):
        try:
            with self.connect() as db:
                now = int(time.time())
                t, temp, rh = db.execute("SELECT * FROM samples WHERE t<=? ORDER BY t DESC LIMIT 1",(now,)).fetchone() or (0,None,None)
                name = db.execute("SELECT profile FROM settings").fetchone()[0]
                low, high, dry, wet = PROFILES[name]
                n, total, t0, t1, h0, h1 = db.execute(
                    "SELECT count(temp),count(*),min(temp),max(temp),min(rh),max(rh) FROM samples WHERE t BETWEEN ? AND ?",
                    (now-DAY,now)).fetchone()
                rows = db.execute("SELECT id,kind,start,stop,detail,ack,reason FROM incidents "
                                  "ORDER BY (stop IS NULL) DESC, id DESC LIMIT 100")
                events = [dict(key=i, kind=k, timing=stamp(a)+" 至 "+(stamp(b) or "现在"),
                               note=d, status=r or "持续中", ack=bool(ack)) for i,k,a,b,d,ack,r in rows]
                active = db.execute("SELECT count(*) FROM incidents WHERE stop IS NULL").fetchone()[0]
                buckets = db.execute("SELECT t/900,avg(temp),avg(rh) FROM samples WHERE t BETWEEN ? AND ? GROUP BY t/900",
                                     (now-DAY,now))
                self.data = dict(profile=name, limits=f"{low}–{high} °C　{dry}–{wet} %RH",
                                 status="记录器未更新" if now-t>75 else "本次读取失败" if temp is None else "采集中",
                                 temp="—" if temp is None or now-t>75 else f"{temp:.1f} °C",
                                 rh="—" if rh is None or now-t>75 else f"{rh:.0f} %RH",
                                 last=stamp(t), active=active, events=events, samples=f"{n} / {total}",
                                 ranges=f"{t0:.1f}–{t1:.1f} °C　{h0:.0f}–{h1:.0f} %RH" if n else "暂无有效采样",
                                 trend=[dict(x=b-now//900+96,temp=a,rh=h) for b,a,h in buckets if a is not None],
                                 message=self.message)
        except (sqlite3.Error,OSError) as err:
            self.data = dict(status="记录库暂不可用",message=str(err),events=[],trend=[])
        self.changed.emit()

    @pyqtSlot(str)
    def profile(self, name):
        if name not in PROFILES:
            return
        try:
            with self.connect() as db:
                old=db.execute("SELECT profile FROM settings").fetchone()[0]
                if old != name:
                    now=int(time.time())
                    db.execute("UPDATE incidents SET stop=?,reason='已切换方案' WHERE stop IS NULL AND kind!='传感器离线'",(now,))
                    db.execute("UPDATE settings SET profile=?", (name,))
                    db.execute("INSERT INTO incidents(kind,start,stop,detail,reason,ack) VALUES(?,?,?,?,?,?)",
                               ("方案变更",now,now,old+" → "+name,"已应用",now))
            self.message = ""
        except sqlite3.Error as err:
            self.message=str(err)
        self.refresh()

    @pyqtSlot(int)
    def acknowledge(self, key):
        try:
            with self.connect() as db:
                db.execute("UPDATE incidents SET ack=? WHERE id=? AND ack IS NULL", (int(time.time()),key))
            self.message = "已记入交班记录"
        except sqlite3.Error as err:
            self.message=str(err)
        self.refresh()

    @pyqtSlot()
    def export(self):
        dest=DB.parent/"最近24小时.csv"
        tmp=dest.with_suffix(".tmp")
        try:
            with self.connect() as db, tmp.open("w", encoding="utf-8-sig",newline="") as out:
                writer=csv.writer(out)
                writer.writerow(["本地时间","温度 °C","湿度 %RH","采集状态"])
                now = int(time.time())
                for t,a,h in db.execute("SELECT * FROM samples WHERE t BETWEEN ? AND ? ORDER BY t",(now-DAY,now)):
                    writer.writerow([datetime.fromtimestamp(t).isoformat(),a,h,"正常" if a is not None else "读取失败"])
            os.replace(tmp,dest)
            self.message="已导出 "+str(dest)
        except (OSError,sqlite3.Error) as err:
            self.message=str(err)
        self.refresh()
