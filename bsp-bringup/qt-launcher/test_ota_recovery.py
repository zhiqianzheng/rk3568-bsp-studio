"""Exercise OTA failure paths in disposable directories, without changing the live Qt app."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import ota_boot
import ota_store as store


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for key in ('APP', 'STATE'):
            path = self.root / key
            path.mkdir()
            change = patch.object(store, key, path)
            change.start()
            self.addCleanup(change.stop)
        self.original = b'raise SystemExit(41)\n'
        (store.APP / 'main.py').write_bytes(self.original)

    def stage_fixture(self, corrupt=False):
        data = b'raise RuntimeError("trial failure")\n'
        import hashlib
        item = dict(base=1, version=2, files={'main.py': hashlib.sha256(data).hexdigest()})
        with patch.object(store, 'latest', return_value=('http://fixture', item)), \
             patch.object(store, 'fetch', return_value=data + (b'!' if corrupt else b'')):
            store.stage(2)

    def test_corrupt_download(self):
        with self.assertRaises(ValueError):
            self.stage_fixture(True)
        self.assertFalse((store.STATE / 'action').exists())
        self.assertEqual((store.APP / 'main.py').read_bytes(), self.original)

    def test_bad_signature(self):
        import base64
        envelope = json.dumps({k: base64.b64encode(v).decode() for k,v in
                               [('manifest', b'{}'), ('signature', b'invalid')]}).encode()
        key = self.root / 'key'
        pub = self.root / 'pub'
        subprocess.run(['openssl', 'genrsa', '-out', str(key), '2048'], check=True, capture_output=True)
        subprocess.run(['openssl', 'pkey', '-in', str(key), '-pubout', '-out', str(pub)], check=True)
        with patch.object(store, 'KEY', pub), patch.object(store, 'fetch', return_value=envelope):
            with self.assertRaises(subprocess.CalledProcessError):
                store.verified_manifest('http://fixture')
        self.assertFalse((store.STATE / 'action').exists())

    def test_failed_start_relaunches_original(self):
        self.stage_fixture()
        self.assertEqual(ota_boot.run(), 41)
        self.verify_restored()

    def test_interrupted_trial(self):
        self.stage_fixture()
        self.assertTrue(store.prepare())
        self.assertFalse(store.prepare())
        self.verify_restored()

    def verify_restored(self):
        self.assertEqual((store.APP / 'main.py').read_bytes(), self.original)
        self.assertEqual(store.state()['version'], 1)
        self.assertFalse((store.STATE / 'trial').exists())
        self.assertFalse((store.STATE / 'action').exists())


if __name__ == '__main__':
    unittest.main()
