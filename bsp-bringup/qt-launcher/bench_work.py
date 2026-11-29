"""Workshop inspection records, loaded voltage dividers and production cycle logs."""
import csv
import math
import os
import tempfile
from pathlib import Path
import sqlite3
from datetime import datetime

from PyQt5.QtCore import QObject, pyqtSignal, pyqtSlot

E24 = (10,11,12,13,15,16,18,20,22,24,27,30,33,36,39,43,47,51,56,62,68,75,82,91)
PARTS = [v*10**p for p in range(1,5) for v in E24] + [1000000]


def divider(vin, target, load_k, budget_ma):
    if not (0 < target < vin <= 48 and 0 <= load_k <= 100000 and 0 < budget_ma <= 20):
        raise ValueError('输入须为 0–48 V，目标须低于输入，电流上限须为 0–20 mA。')
    load = load_k*1000
    def output(top, bottom):
        lower = bottom*load/(bottom+load) if load else bottom
        return vin*lower/(top+lower)
    candidates = []
    for top in PARTS:
        for bottom in PARTS:
            voltage = output(top,bottom)
            if (vin-output(top*.99,bottom*.99))/(top*.99)*1000 > budget_ma:
                continue
            current = (vin-voltage)/top*1000
            low, high = output(top*1.01,bottom*.99), output(top*.99,bottom*1.01)
            candidates.append((max(abs(target-low),abs(high-target)), current, top, bottom, voltage, low, high))
    if not candidates:
        raise ValueError('电流上限太低，请增大上限或提高负载阻抗。')
    error, current, top, bottom, voltage, low, high = min(candidates)
    return (f'上臂 {top/1000:g} kΩ     下臂 {bottom/1000:g} kΩ\n'
            f'带载输出 {voltage:.3f} V     输入电流 {current:.3f} mA\n'
            f'1% 电阻输出范围 {low:.3f}–{high:.3f} V     最大偏差 {error/target*100:.2f}%')


class Workshop(QObject):
    changed = pyqtSignal()

    def __init__(self, directory=Path('/home/boardterm/工作台记录')):
        super().__init__()
        self.directory = directory

    def connect_db(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.directory/'workshop.sqlite')
        db.row_factory = sqlite3.Row
        db.execute('CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY,kind TEXT,stamp TEXT,note TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS batches(id INTEGER PRIMARY KEY,station TEXT,target INTEGER,closed INTEGER DEFAULT 0)')
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS current_batch ON batches(closed) WHERE closed=0')
        db.execute('CREATE TABLE IF NOT EXISTS pieces(id INTEGER PRIMARY KEY,batch INTEGER,seconds REAL,stamp TEXT)')
        db.execute('CREATE INDEX IF NOT EXISTS pieces_batch ON pieces(batch,id)')
        return db

    @pyqtSlot(str,str,result=str)
    def save(self,kind,note):
        try:
            with self.connect_db() as db:
                db.execute('INSERT INTO records(kind,stamp,note) VALUES (?,?,?)',
                           (kind,datetime.now().strftime('%Y-%m-%d %H:%M:%S'),note))
            self.changed.emit()
            return '已保存'
        except (OSError,sqlite3.Error) as e:
            return f'保存失败：{e}'

    @pyqtSlot(str,result='QVariantList')
    def history(self,kind):
        try:
            with self.connect_db() as db:
                return [row[0]+'   '+row[1] for row in db.execute(
                    'SELECT stamp,note FROM records WHERE kind=? ORDER BY id DESC LIMIT 100',(kind,))]
        except (OSError,sqlite3.Error) as e:
            return [f'无法读取记录：{e}']

    @pyqtSlot(str,result=str)
    def exportCsv(self,kind):
        names = {'cycle':'工序明细','align':'安装验收','divider':'分压方案'}
        if kind not in names:
            return '未知记录类型'
        tmp = None
        try:
            with self.connect_db() as db:
                if kind == 'cycle':
                    rows = db.execute("""
                        SELECT b.id,b.station,b.target,CASE b.closed WHEN 1 THEN '已归档' ELSE '进行中' END,
                               p.stamp,p.seconds,CASE WHEN p.seconds IS NULL THEN '' WHEN p.seconds>b.target THEN '超时' ELSE '达标' END
                        FROM batches b LEFT JOIN pieces p ON p.batch=b.id ORDER BY b.id,p.id""")
                    header = ['批次','工序','目标秒数','批次状态','完工时间','用时（秒）','判定']
                else:
                    rows = db.execute('SELECT stamp,note FROM records WHERE kind=? ORDER BY id',(kind,))
                    header = ['记录时间','内容']
                dest = self.directory/(names[kind]+'.csv')
                with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8-sig',newline='',
                                                 dir=self.directory,delete=False) as out:
                    tmp = Path(out.name)
                    writer = csv.writer(out)
                    writer.writerow(header)
                    for row in rows:
                        writer.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v for v in row])
                tmp.chmod(0o644)
                os.replace(tmp,dest)
            return '已导出至 '+str(dest)
        except (OSError,sqlite3.Error) as e:
            return f'导出失败：{e}'
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)

    @pyqtSlot(float,float,float,float,result=str)
    def design(self,vin,target,load,current):
        try:
            return divider(vin,target,load,current)
        except ValueError as e:
            return str(e)

    @pyqtSlot(result='QVariantMap')
    def batch(self):
        try:
            with self.connect_db() as db:
                row = db.execute('SELECT * FROM batches WHERE closed=0').fetchone()
                if not row:
                    return {}
                count, mean, over = db.execute(
                    'SELECT count(*),avg(seconds),sum(seconds>?) FROM pieces WHERE batch=?',
                    (row['target'],row['id'])).fetchone()
                times = [r[0] for r in db.execute(
                    'SELECT seconds FROM pieces WHERE batch=? ORDER BY id DESC LIMIT 100',(row['id'],))]
                return dict(row, count=count, mean=mean or 0, over=over or 0, times=times)
        except (sqlite3.Error,OSError) as e:
            return dict(error=str(e))

    @pyqtSlot(str,int,result=str)
    def startBatch(self,station,target):
        try:
            if not station.strip() or not 1 <= target <= 86400:
                return '请输入工序名称和 1–86400 秒的目标节拍'
            with self.connect_db() as db:
                db.execute('INSERT INTO batches(station,target) VALUES (?,?)',(station[:48],target))
            self.changed.emit()
            return ''
        except (sqlite3.Error,OSError) as e:
            return str(e)

    @pyqtSlot(int,float,result=str)
    def piece(self,batch_id,seconds):
        try:
            if not math.isfinite(seconds) or seconds <= 0:
                return '用时无效'
            with self.connect_db() as db:
                cur = db.execute('INSERT INTO pieces(batch,seconds,stamp) SELECT id,?,? FROM batches WHERE id=? AND closed=0',
                                 (seconds,datetime.now().isoformat(timespec='seconds'),batch_id))
                if cur.rowcount != 1:
                    return '该批次已结束'
            self.changed.emit()
            return ''
        except (sqlite3.Error,OSError) as e:
            return str(e)

    @pyqtSlot(int,result=str)
    def finishBatch(self,batch_id):
        try:
            with self.connect_db() as db:
                row = db.execute('SELECT * FROM batches WHERE id=? AND closed=0',(batch_id,)).fetchone()
                if row is None:
                    return '该批次已结束'
                count,avg,peak,over = db.execute('SELECT count(*),avg(seconds),max(seconds),sum(seconds>?) FROM pieces WHERE batch=?',
                                                 (row['target'],batch_id)).fetchone()
                note = (f"#{batch_id} {row['station']} · {count} 件 · 目标 {row['target']} s · "
                        f"平均 {avg or 0:.1f} s · 最慢 {peak or 0:.1f} s · 超时 {over or 0} 件")
                db.execute('UPDATE batches SET closed=1 WHERE id=?',(batch_id,))
                db.execute("INSERT INTO records(kind,stamp,note) VALUES ('cycle',?,?)",
                           (datetime.now().strftime('%Y-%m-%d %H:%M:%S'),note))
            self.changed.emit()
            return ''
        except (sqlite3.Error,OSError) as e:
            return str(e)
