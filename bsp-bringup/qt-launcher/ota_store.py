"""Signed incremental Qt application releases. The bootloader and user data are outside this store."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.request

APP = Path(__file__).resolve().parent
STATE = Path('/var/lib/rk3568-qt-ota')
CHANNEL = APP / 'ota-channel'
KEY = APP / 'ota-public.pem'
MAX_FILE = 4 * 1024 * 1024
TARGET = 'lubancat2n-qt-v1'


def valid_name(name):
    return (re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*\.(py|qml)', name)
            and not name.startswith('ota_'))


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
    try:
        temp.write_bytes(data)
        temp.chmod((path.stat().st_mode & 0o777) if path.exists() else 0o644)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def record(path, value):
    write(path, json.dumps(value).encode())
    os.sync()


def state():
    path = STATE / 'status'
    if path.exists():
        return json.loads(path.read_bytes())
    baseline = APP / 'ota-baseline'
    return {'version': int(baseline.read_text()) if baseline.exists() else 1, 'message': '初始版本'}


def fetch(url, limit):
    with urllib.request.urlopen(url, timeout=12) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('文件超过大小限制')
    return data


def latest():
    url = CHANNEL.read_text().strip().rstrip('/')
    if not url.startswith(('http://', 'https://')):
        raise ValueError('升级源地址无效')
    manifest = verified_manifest(url + '/latest.json')
    current = state()['version']
    if current < manifest['base']:
        manifest = verified_manifest(f'{url}/from-{current}.json')
    return url, manifest


def verified_manifest(location):
    envelope = json.loads(fetch(location, 65536))
    payload, signature = [base64.b64decode(envelope[k], validate=True) for k in ('manifest', 'signature')]
    with tempfile.NamedTemporaryFile() as sig:
        sig.write(signature)
        sig.flush()
        subprocess.run(['openssl', 'dgst', '-sha256', '-verify', str(KEY), '-signature', sig.name],
                       input=payload, check=True, capture_output=True)
    manifest = json.loads(payload)
    base, version, files = (manifest[k] for k in ('base', 'version', 'files'))
    if (manifest['target'] != TARGET or type(base) is not int or type(version) is not int
            or not 1 <= base < version or not isinstance(files, dict) or not 1 <= len(files) <= 100):
        raise ValueError('升级清单不适用于本机')
    for name, digest in files.items():
        if not valid_name(name) or not re.fullmatch('[0-9a-f]{64}', digest):
            raise ValueError('升级清单文件无效')
    return manifest


def stage(expected):
    url, manifest = latest()
    if manifest['version'] != expected or manifest['base'] != state()['version']:
        raise ValueError('版本已变化，请重新检查')
    STATE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=STATE) as tmp:
        tmp = Path(tmp)
        total = 0
        for name, digest in manifest['files'].items():
            data = fetch(f"{url}/{expected}/{name}", MAX_FILE)
            total += len(data)
            if total > 32 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != digest:
                raise ValueError('升级文件校验失败')
            (tmp / name).write_bytes(data)
        (tmp / 'manifest').write_text(json.dumps(manifest))
        path = STATE / 'next'
        shutil.rmtree(path, ignore_errors=True)
        tmp.rename(path)
    record(STATE / 'action', 'install')


def clear_bytecode(name):
    if name.endswith('.py'):
        for cache in (APP / '__pycache__').glob(Path(name).stem + '.*.pyc'):
            cache.unlink(missing_ok=True)


def restore():
    backup = STATE / 'backup'
    info = json.loads((backup / 'info').read_bytes())
    for name in info['names']:
        src = backup / name
        if src.exists():
            write(APP / name, src.read_bytes())
        else:
            (APP / name).unlink(missing_ok=True)
        clear_bytecode(name)
    record(STATE / 'status', {'version': info['version'], 'message': '已恢复上一版'})
    finish()


def finish():
    # Clear the request before the recovery journal to prevent replay after power loss.
    (STATE / 'action').unlink(missing_ok=True)
    os.sync()
    (STATE / 'trial').unlink(missing_ok=True)
    os.sync()


def prepare():
    STATE.mkdir(parents=True, exist_ok=True)
    if (STATE / 'trial').exists():
        restore()
        return False
    action = STATE / 'action'
    if not action.exists():
        return False
    if json.loads(action.read_bytes()) == 'rollback':
        restore()
        return False
    source = STATE / 'next'
    manifest = json.loads((source / 'manifest').read_bytes())
    names = list(manifest['files'])
    current = state()['version']
    if manifest['base'] != current:
        raise ValueError('基础版本不匹配')
    for name in names:
        if not valid_name(name) or hashlib.sha256((source / name).read_bytes()).hexdigest() != manifest['files'][name]:
            raise ValueError('暂存文件校验失败')
    needed = sum((APP / n).stat().st_size for n in names if (APP / n).exists())
    needed += sum((source / n).stat().st_size for n in names) + 16 * 1024 * 1024
    if shutil.disk_usage(STATE).free < needed:
        raise ValueError('空间不足，无法保留上一版')
    backup = STATE / 'backup'
    with tempfile.TemporaryDirectory(dir=STATE) as tmp:
        tmp = Path(tmp)
        for name in names:
            if (APP / name).exists():
                shutil.copyfile(APP / name, tmp / name)
        (tmp / 'info').write_text(json.dumps({'version': current, 'names': names}))
        shutil.rmtree(backup, ignore_errors=True)
        tmp.rename(backup)
    record(STATE / 'trial', manifest['version'])
    for name in names:
        write(APP / name, (source / name).read_bytes())
        clear_bytecode(name)
    os.sync()
    return True


def can_restore():
    info = STATE / 'backup/info'
    return info.exists() and json.loads(info.read_bytes())['version'] < state()['version']
