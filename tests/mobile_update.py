#!/usr/bin/env python3
"""Exercise the Linux directory swap against an isolated, synthetic install."""
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

lib = Path(__file__).resolve().parents[1] / 'rootfs/usr/local/lib/innotune'
spec = importlib.util.spec_from_file_location('update_mobile', lib / 'update-mobile.py')
mobile = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mobile)
A, B = 'a' * 40, 'b' * 40


class MobileUpdate(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root = Path(work.name)
        self.live = root / 'server/HTML/m'
        self.state = root / 'state'
        self.live.mkdir(parents=True)
        self.index = self.live / 'index.html'
        self.seed(self.live, 'old')
        self.original = mobile.fingerprint(self.live)
        self.patch_compat = patch.object(mobile, 'prepare', lambda stage: (stage / 'compat').touch())
        self.patch_compat.start()
        self.addCleanup(self.patch_compat.stop)

    def init(self):
        return mobile.transaction('initialize', A, self.original, self.live, self.state)

    def apply(self, **options):
        return mobile.transaction('apply', B, '', self.live, self.state, **options)

    @staticmethod
    def seed(stage, content):
        (stage / 'index.html').write_text(content + '<script src="mf7.js?v=1&amp;innotune=1"></script>')
        (stage / 'mf7.js').write_text('script ' + content)

    def current_body(self):
        return (self.live / (self.live / mobile.POINTER).read_text()).read_text()

    def test_baseline_and_atomic_update(self):
        self.assertEqual(self.init()['state'], 'updated')
        self.assertEqual(self.init()['state'], 'current')
        self.assertEqual(mobile.installed(self.live)['commit'], A)
        self.assertEqual((self.state / 'installed.json').resolve(), self.live / mobile.MARKER)
        old = (self.live / mobile.POINTER).read_text()
        with patch.object(mobile, 'fetch_snapshot', lambda _, stage: self.seed(stage, 'new')):
            phases = []
            self.assertEqual(self.apply(report=phases.append)['state'], 'updated')
            self.assertEqual(phases, ['download', 'verify', 'install'])
        self.assertEqual(self.index.read_bytes(), mobile.WRAPPER)
        self.assertEqual((self.live / 'index.html.de').read_bytes(), mobile.WRAPPER)
        self.assertTrue(self.current_body().startswith('new'))
        self.assertTrue((self.live / old).read_text().startswith('old'))
        self.assertNotEqual(self.current_body().split('mf7.js')[1], (self.live / old).read_text().split('mf7.js')[1])
        self.assertEqual(mobile.installed(self.live)['commit'], B)

    def test_existing_install_migrates_once(self):
        self.state.mkdir()
        (self.state / 'installed.json').symlink_to(self.live / mobile.MARKER)
        (self.live / mobile.MARKER).write_text(json.dumps({'commit': A, 'tree': self.original}))
        with patch.object(mobile, 'fetch_snapshot', side_effect=lambda _, stage: self.seed(stage, 'from source')) as fetch:
            self.assertEqual(self.init()['state'], 'updated')
            self.assertEqual(fetch.call_args.args[0], A)
        self.assertEqual(self.init()['state'], 'current')
        self.assertEqual(mobile.installed(self.live)['layout'], 3)

    def test_apply_refreshes_layout_two_at_the_same_commit(self):
        self.init()
        marker = self.live / mobile.MARKER
        record = mobile.installed(self.live)
        marker.write_text(json.dumps(dict(record, layout=2)))
        old_entry = (self.live / mobile.POINTER).read_text()
        with patch.object(mobile, 'fetch_snapshot', side_effect=lambda _, stage: self.seed(stage, 'from source')) as fetch:
            self.assertEqual(mobile.transaction('apply', A, '', self.live, self.state)['state'], 'updated')
            self.assertEqual(mobile.transaction('apply', A, '', self.live, self.state)['state'], 'current')
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(fetch.call_args.args[0], A)
        self.assertEqual(mobile.installed(self.live)['layout'], 3)
        self.assertTrue(self.current_body().startswith('from source'))
        self.assertTrue((self.live / old_entry).read_text().startswith('old'))

    def test_localized_upstream_rejected(self):
        self.init()
        def candidate(_, stage):
            self.seed(stage, 'update')
            (stage / 'index.html.fr').write_text('custom')
        with patch.object(mobile, 'fetch_snapshot', candidate):
            with self.assertRaises(ValueError):
                self.apply()
        self.assertTrue(self.current_body().startswith('old'))

    def test_unknown_or_modified_state(self):
        self.index.write_text('locally edited')
        with self.assertRaises(ValueError):
            self.init()
        self.seed(self.live, 'old')
        self.init()
        self.index.write_text('local edit after installation')
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(mobile.installed(self.live)['commit'], A)
        self.assertEqual(self.index.read_text(), 'local edit after installation')

    def test_failed_download_keeps_skin(self):
        self.init()
        with patch.object(mobile, 'fetch_snapshot', side_effect=TimeoutError()):
            with self.assertRaises(TimeoutError):
                self.apply()
        self.assertTrue(self.current_body().startswith('old'))
        self.assertEqual(mobile.installed(self.live)['commit'], A)

    def test_adapter_or_late_local_edit_preserves_live_files(self):
        self.init()
        def candidate(_, stage):
            self.seed(stage, 'new')
        with patch.object(mobile, 'fetch_snapshot', candidate):
            with patch.object(mobile, 'prepare', side_effect=ValueError('unsupported new layout')):
                with self.assertRaises(ValueError):
                    self.apply()
            self.assertTrue(self.current_body().startswith('old'))
            with patch.object(mobile, 'prepare', lambda _: self.index.write_text('late local edit')):
                with self.assertRaises(ValueError):
                    self.apply()
        self.assertEqual(self.index.read_text(), 'late local edit')
        self.assertEqual(mobile.installed(self.live)['commit'], A)

    def test_unpack_only_regular_skin_files(self):
        prefix = 'InnoPlayMobile-' + B + '/'
        def archive(link=False):
            raw = io.BytesIO()
            with tarfile.open(fileobj=raw, mode='w') as tar:
                for name in ('README.md', 'm/index.html', 'm/mf7.js'):
                    entry = tarfile.TarInfo(prefix + name)
                    entry.size = 2
                    tar.addfile(entry, io.BytesIO(b'ok'))
                if link:
                    entry = tarfile.TarInfo(prefix + 'm/invalid')
                    entry.type = tarfile.SYMTYPE
                    entry.linkname = 'index.html'
                    tar.addfile(entry)
            raw.seek(0)
            return raw
        stage = self.live.parent / 'temp'
        stage.mkdir()
        mobile.unpack(archive(), B, stage)
        self.assertEqual({p.name for p in stage.iterdir()}, {'index.html', 'mf7.js'})
        stage = self.live.parent / 'temp2'
        stage.mkdir()
        with self.assertRaises(ValueError):
            mobile.unpack(archive(True), B, stage)


if __name__ == '__main__':
    unittest.main()
