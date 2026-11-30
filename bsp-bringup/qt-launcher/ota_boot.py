"""Preserve qt-init's power exit codes while supervising OTA trial starts."""
import os
import signal
import subprocess
import sys
import time

import ota_store as store


def run():
    while True:
        try:
            trial = store.prepare()
        except Exception as error:
            if (store.STATE / 'trial').exists():
                store.restore()
            else:
                (store.STATE / 'action').unlink(missing_ok=True)
            store.record(store.STATE / 'status', dict(store.state(), message=f'升级失败：{error}'))
            trial = False
        ready = store.STATE / 'ready'
        ready.unlink(missing_ok=True)
        env = dict(os.environ)
        if trial:
            env['QT_OTA_READY'] = str(ready)
        child = subprocess.Popen([sys.executable, str(store.APP / 'main.py'), *sys.argv[1:]], env=env)
        # Handle TERM outside Popen.wait(): a nested wait on the same child can deadlock.
        stopping = False

        def shutdown(*_):
            nonlocal stopping
            stopping = True

        signal.signal(signal.SIGTERM, shutdown)
        if trial:
            deadline = time.monotonic() + 60
            while not stopping and child.poll() is None and not ready.exists() and time.monotonic() < deadline:
                time.sleep(.2)
            if not stopping:
                if child.poll() is not None or not ready.exists():
                    if child.poll() is None:
                        child.kill()
                        child.wait()
                    store.restore()
                    continue
                version = int((store.STATE / 'trial').read_text())
                store.record(store.STATE / 'status', {'version': version, 'message': '新版桌面已启动'})
                store.finish()
        while not stopping:
            try:
                result = child.wait(timeout=.5)
                break
            except subprocess.TimeoutExpired:
                continue
        if stopping:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            return 0
        if result != 42:
            return result


if __name__ == '__main__':
    sys.exit(run())
