#!/usr/bin/python3
"""Use the installed native ALSA plugin, strictly inside a temporary directory."""

import importlib.util
import mmap
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest


path = Path(__file__).resolve().parents[1] / 'rootfs/usr/local/lib/innotune/equalizer.py'
spec = importlib.util.spec_from_file_location('innotune_eq', path)
eq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eq)


class EqualizerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.neutral = eq.defaults()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.player = Path(tmp.name)
        self.directory = self.player / 'eq'
        self.directory.mkdir()
        for zone, mode in [('01', '1'), ('02', '2'), ('03', '0'), ('10', '1')]:
            (self.player / f'dev{zone}.txt').write_text(mode + '\nExample\n')

    def profile(self, zone):
        return self.directory / f'equal{zone}.bin'

    def legacy(self):
        length, *metadata = eq.EXPECTED
        return struct.pack('<4I2i', length - 16, *metadata) + self.neutral[eq.HEADER.size:]

    def test_check_is_read_only_missing_legacy_or_corrupt(self):
        self.profile('01').write_bytes(self.legacy())
        self.profile('02').write_bytes(self.neutral)
        self.assertEqual(eq.status(self.player), {'invalid': ['01', '10']})
        self.assertFalse(self.profile('10').exists())
        self.assertEqual(self.profile('01').read_bytes(), self.legacy())
        for change in [(0, struct.pack('<Q', 824)), (112, struct.pack('<i', 99)),
                       (eq.GAINS[8], struct.pack('<f', float('nan')))]:
            copy = bytearray(self.neutral)
            offset, value = change
            copy[offset:offset+len(value)] = value
            self.profile('02').write_bytes(copy)
            self.assertIn('02', eq.status(self.player)['invalid'])

    def test_repair_legacy_and_missing_but_only_requested_zone(self):
        self.profile('01').write_bytes(self.legacy())
        self.profile('02').write_bytes(self.legacy())
        with self.profile('01').open('rb') as old:
            self.assertEqual(eq.reset('01', self.player), {'ok': True})
            self.assertNotEqual(os.fstat(old.fileno()).st_ino, self.profile('01').stat().st_ino)
            self.assertEqual(old.read(), self.legacy())
        self.assertEqual(self.profile('01').read_bytes(), self.neutral)
        self.assertEqual(self.profile('02').read_bytes(), self.legacy())
        self.assertEqual(eq.reset('10', self.player), {'ok': True})
        self.assertEqual(eq.status(self.player), {'invalid': ['02']})

    def test_current_mappings_see_reset(self):
        data = bytearray(self.neutral)
        for pos in eq.GAINS:
            struct.pack_into('<2f', data, pos, -18.0, 12.0)
        p = self.profile('02')
        p.write_bytes(data)
        with p.open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as live:
            self.assertEqual(eq.reset('02', self.player), {'ok': True})
            self.assertEqual(live[:], self.neutral)
            self.assertEqual(p.stat().st_ino, os.fstat(f.fileno()).st_ino)

    def test_pcm_opens_after_repair(self):
        p = self.profile('01')
        p.write_bytes(self.legacy())
        config = self.player / 'asound.conf'
        config.write_text('pcm.sink { type null }\n'
                          f'pcm.eq {{ type equal controls "{p}" slave.pcm "sink" }}\n'
                          'pcm.player { type plug slave.pcm "eq" }\n')
        command = ['/usr/bin/aplay', '-q', '-D', 'player', '-t', 'raw',
                   '-f', 'S16_LE', '-r', '44100', '-c', '2']
        options = dict(input=bytes(17640), capture_output=True, timeout=5,
                       env={'LC_ALL': 'C', 'ALSA_CONFIG_PATH': str(config)})
        broken = subprocess.run(command, **options)
        self.assertNotEqual(broken.returncode, 0)
        self.assertIn(b'wrong length', broken.stderr)
        self.assertEqual(eq.reset('01', self.player), {'ok': True})
        fixed = subprocess.run(command, **options)
        self.assertEqual(fixed.returncode, 0, fixed.stderr)

    def test_reject_inactive_links_and_invalid_zone_names(self):
        other = self.player / 'another-file'
        other.write_bytes(self.neutral)
        p = self.profile('01')
        p.symlink_to(other)
        self.assertIn('01', eq.status(self.player)['invalid'])
        with self.assertRaises(OSError):
            eq.reset('01', self.player)
        p.unlink()
        os.link(other, p)
        with self.assertRaises(ValueError):
            eq.reset('01', self.player)
        for zone in ('00', '11', '../01', '1', '03'):
            with self.assertRaises(ValueError):
                eq.reset(zone, self.player)
        self.assertEqual(other.read_bytes(), self.neutral)
        self.assertFalse(self.profile('03').exists())


if __name__ == '__main__':
    unittest.main()
