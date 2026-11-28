"""Workshop environment recorder. Times are stored as Unix seconds."""
import fcntl
import os
import sqlite3
import sys
import time
from pathlib import Path

STORE = Path("/opt/edge-ai/environment-watch")
DB = STORE / "watch.sqlite"
INTERVAL = 30
DAY = 86400
# Operator profiles, not material specifications.
PROFILES = {"工作间": (15, 32, 25, 70), "干燥柜观察": (10, 35, 15, 55)}
LIMITS = {"温度偏低": (0, -1), "温度偏高": (1, 1), "湿度偏低": (2, -1), "湿度偏高": (3, 1)}
OFFLINE = "传感器离线"


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS samples(t INTEGER PRIMARY KEY, temp REAL, rh REAL);
        CREATE TABLE IF NOT EXISTS incidents(
            id INTEGER PRIMARY KEY, kind TEXT, start INTEGER, stop INTEGER,
            detail TEXT, ack INTEGER, reason TEXT);
        CREATE UNIQUE INDEX IF NOT EXISTS open_kind ON incidents(kind) WHERE stop IS NULL;
        CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id=1), profile TEXT);
        INSERT OR IGNORE INTO settings VALUES(1,'工作间');
    """)


def read_sensor():
    device = next(Path("/sys/bus/platform/devices/ambient-sensor").glob("iio:device*"), None)
    if device:
        try:
            t, rh = [int((device / name).read_text()) / 1000 for name in
                     ("in_temp_input", "in_humidityrelative_input")]
            if -20 <= t <= 80 and 0 <= rh <= 100:
                return t, rh
        except (OSError, ValueError):
            pass
    return None, None


class Recorder:
    def __init__(self):
        self.pending = {}
        self.profile = None

    def consider(self, db, kind, signal, now, detail):
        active = db.execute("SELECT id FROM incidents WHERE kind=? AND stop IS NULL", (kind,)).fetchone()
        if signal is None or bool(active) == signal:
            self.pending.pop(kind, None)
            return
        count, first = self.pending.get(kind, (0, now))
        self.pending[kind] = (count + 1, first)
        if count + 1 < (3 if signal else 2):
            return
        if signal:
            db.execute("INSERT INTO incidents(kind,start,detail) VALUES(?,?,?)", (kind, first, detail))
        else:
            db.execute("UPDATE incidents SET stop=?,reason='已恢复' WHERE id=?", (now, active[0]))
        self.pending.pop(kind, None)

    def sample(self, db, now, t, rh):
        with db:
            db.execute("BEGIN IMMEDIATE")
            prev = db.execute("SELECT max(t) FROM samples WHERE t<=?", (now,)).fetchone()[0]
            if prev is not None and now <= prev:
                self.pending.clear()
                return
            if prev and now-prev > INTERVAL*3:
                db.execute("UPDATE incidents SET stop=?,reason='采集中断' WHERE stop IS NULL", (prev,))
                db.execute("INSERT INTO incidents(kind,start,stop,detail,reason) VALUES(?,?,?,?,?)",
                           ("记录中断", prev, now, "这段时间没有采样", "采集已继续"))
                self.pending.clear()
            name = db.execute("SELECT profile FROM settings WHERE id=1").fetchone()[0]
            if self.profile != name:
                self.pending.clear()
                self.profile = name
            db.execute("INSERT INTO samples VALUES(?,?,?)", (now, t, rh))
            self.consider(db, OFFLINE, t is None, now, "连续三次未读到有效数据")
            for kind, (i, sign) in LIMITS.items():
                val = t if i < 2 else rh
                lim = PROFILES[name][i]
                unit = "°C" if i < 2 else "%RH"
                active = db.execute("SELECT 1 FROM incidents WHERE kind=? AND stop IS NULL", (kind,)).fetchone()
                delta = (val-lim)*sign if val is not None else None
                # An open alarm clears only after returning inside the limit by this margin.
                signal = None if delta is None else (delta > -(1 if i<2 else 3) if active else delta > 0)
                self.consider(db, kind, signal, now, f"{name} · 限值 {lim} {unit} · 触发值 {val} {unit}")
            db.execute("DELETE FROM samples WHERE t<?", (now-30*DAY,))
            db.execute("DELETE FROM incidents WHERE stop<?", (now-90*DAY,))


def run():
    if not os.path.ismount(STORE.parent):
        raise OSError("数据卷未挂载")
    STORE.mkdir(exist_ok=True)
    with (STORE / "recorder.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with sqlite3.connect(DB) as db:
            initialize(db)
            recorder = Recorder()
            while True:
                recorder.sample(db, int(time.time()), *read_sensor())
                time.sleep(INTERVAL)


if __name__ == "__main__":
    while True:
        try:
            run()
        except BlockingIOError:
            break
        except (OSError, sqlite3.Error) as err:
            print("环境记录仪:", err, file=sys.stderr, flush=True)
            time.sleep(INTERVAL)
