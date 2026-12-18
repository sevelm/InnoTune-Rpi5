#!/usr/bin/env python3
"""Verify the Pi updater against a local Git repository and a disposable filesystem."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


path = Path(__file__).resolve().parents[1] / 'rootfs/usr/local/lib/innotune/update-server.py'
spec = importlib.util.spec_from_file_location('server_update', path)
up = importlib.util.module_from_spec(spec)
spec.loader.exec_module(up)
A, B = 'V.2026.12.10-001', 'V.2026.12.10-002'


class Versions(unittest.TestCase):
    def test_numeric(self):
        self.assertLess(up.version_order('V.2026.12.10-009'), up.version_order('V.2026.12.10-10'))
        self.assertLess(up.version_order('V.2026.01.31-009'), up.version_order('V.2026.02.01-001'))
        self.assertEqual(up.version_order('V.2024.02.29-1'), up.version_order('V.2024.02.29-001'))
        for invalid in ('V.2026.02.29-001', 'V.2026.31.12-001', 'v0.2.0'):
            with self.assertRaises(ValueError):
                up.version_order(invalid)


@unittest.skipUnless(sys.platform == 'linux', 'Debian filesystem and Git required')
class ServerUpdate(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.source = Path(work.name) / 'source'
        self.root = Path(work.name) / 'pi'
        self.source.mkdir()
        self.folder = 'var/www/InnoControl/scripts'
        self.program = self.folder + '/player.js'
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'user.name', 'test')
        self.file(self.source, 'rootfs/' + self.program, 'original')
        self.file(self.source, 'version.txt', A + '\n')
        self.base = dict(commit=self.commit(), version=A)
        self.file(self.root, self.program, 'original').chmod(0o755)
        self.file(self.root, up.VERSION, A + '\n')
        self.file(self.root, up.RECORD, json.dumps(self.base) + '\n')
        self.file(self.source, 'rootfs/' + self.program, 'released')
        self.file(self.source, 'version.txt', B + '\n')
        self.target = dict(commit=self.commit(), version=B)

    def git(self, *args):
        return subprocess.check_output(['git', '-C', self.source, *args]).decode().strip()

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-qm', 'change')
        return self.git('rev-parse', 'HEAD')

    @staticmethod
    def file(root, name, content):
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return p

    def update(self, record=None, **options):
        return up.run(record or self.target, self.root, str(self.source), **options)

    def test_released_tree_only_and_retry(self):
        self.file(self.source, 'rootfs/' + self.program, 'new work in progress')
        self.commit()
        phases = []
        self.assertEqual(self.update(report=phases.append)['state'], 'updated')
        self.assertEqual(phases, ['download', 'verify', 'install'])
        p = self.root / self.program
        self.assertEqual((p.read_text(), p.stat().st_mode & 0o777), ('released', 0o755))
        phases.clear()
        self.assertEqual(self.update(report=phases.append)['state'], 'current')
        self.assertEqual(phases, [])
        self.assertEqual((self.root / up.VERSION).read_text().strip(), B)

    def test_stale_offer(self):
        self.file(self.source, 'version.txt', 'V.2026.12.10-003\n')
        self.commit()
        with self.assertRaisesRegex(ValueError, 'geändert'):
            self.update()
        self.assertEqual(json.loads((self.root / up.RECORD).read_text()), self.base)

    def test_local_changes_and_unmanaged_path(self):
        self.file(self.root, self.program, 'private')
        with self.assertRaisesRegex(ValueError, 'Lokale Änderung'):
            self.update()
        self.assertEqual((self.root / self.program).read_text(), 'private')
        self.file(self.root, self.program, 'original')
        self.file(self.source, 'rootfs/opt/innotune/settings/test.sh', 'site settings')
        self.file(self.source, 'version.txt', 'V.2026.12.10-003\n')
        with self.assertRaisesRegex(ValueError, 'Migration'):
            self.update(dict(commit=self.commit(), version='V.2026.12.10-003'))

    def test_image_changes_stop_before_program_or_version_writes(self):
        image_file = 'etc/systemd/system/innotune-watchdog.timer'
        self.file(self.source, 'rootfs/' + image_file, '[Timer]\nOnBootSec=90s\n')
        self.file(self.source, 'version.txt', 'V.2026.12.10-003\n')
        with self.assertRaisesRegex(ValueError, 'Migration'):
            self.update(dict(commit=self.commit(), version='V.2026.12.10-003'))
        self.assertFalse((self.root / image_file).exists())
        self.assertEqual((self.root / self.program).read_text(), 'original')
        self.assertEqual((self.root / up.VERSION).read_text().strip(), A)
        self.assertEqual(json.loads((self.root / up.RECORD).read_text()), self.base)
        self.assertFalse((self.root / up.STATE / 'rollback.json').exists())

    def test_add_remove_and_execute_mode(self):
        self.update()
        (self.source / 'rootfs' / self.program).unlink()
        self.file(self.source, 'rootfs/var/www/new.sh', 'script').chmod(0o755)
        self.file(self.source, 'version.txt', 'V.2026.12.10-003\n')
        self.update(dict(commit=self.commit(), version='V.2026.12.10-003'))
        self.assertFalse((self.root / self.program).exists())
        self.assertTrue(os.access(self.root / 'var/www/new.sh', os.X_OK))

    def test_reject_symlink(self):
        live = self.root / self.program
        alt = self.file(self.root, 'outside', 'original')
        live.unlink()
        live.symlink_to(alt)
        with self.assertRaisesRegex(ValueError, 'Verknüpfung'):
            self.update()
        self.assertEqual(alt.read_text(), 'original')

    def test_rollback_and_recovery(self):
        original = up.replace
        record = self.root / up.RECORD
        def fail(path, *args):
            if path == record:
                raise OSError('disk error')
            original(path, *args)
        with patch.object(up, 'replace', fail), self.assertRaises(OSError):
            self.update()
        self.assertEqual((self.root / self.program).read_text(), 'original')
        self.assertEqual((self.root / up.VERSION).read_text().strip(), A)
        def interrupted(path, *args):
            if path == record:
                raise KeyboardInterrupt
            original(path, *args)
        with patch.object(up, 'replace', interrupted), self.assertRaises(KeyboardInterrupt):
            self.update()
        self.assertEqual(self.update()['state'], 'updated')
        self.assertEqual(json.loads(record.read_text()), self.target)


if __name__ == '__main__':
    unittest.main()
