"""Verify that backup takes current mixer values without changing the source machine."""
import importlib.util
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile


spec = importlib.util.spec_from_file_location('backup', Path(__file__).resolve().parents[1]
                                            / 'rootfs/var/www/innotune_backup.py')
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)


class LevelExportTest(unittest.TestCase):
    def test_reads_percentages_from_one_card_query(self):
        response = b"""Simple mixer control 'mpd_01',0
  Playback channels: Front Left - Front Right
  Front Left: 0 [0%] [-51.00dB]
  Front Right: 25 [10%] [-45.9dB]
Simple mixer control 'LineIn_01',0
  Mono: Playback 255 [100%]
Simple mixer control 'airplay_01',1
  Front Left: 90 [35%]
"""
        with patch.object(backup.subprocess, 'run', return_value=subprocess.CompletedProcess(
                [], 0, stdout=response)) as run:
            self.assertEqual(backup.read_mixer_levels(Path('/'), 'sndc01'),
                             {'mpd_01': 0, 'LineIn_01': 100})
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], ['/usr/bin/amixer', '-c', 'sndc01', 'scontents'])

    def test_archive_uses_pending_live_then_cached_values(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            settings = root / 'opt/innotune/settings'
            profiles = settings / 'settings_player'
            profiles.mkdir(parents=True)
            status = settings / 'status_vol_equal'
            status.mkdir()
            (root / 'var/lib/mpd/playlists').mkdir(parents=True)
            (settings / 'mpdvolplay.txt').write_bytes(b'')
            for zone, mode in [('01', '1'), ('02', '2'), ('03', '1'), ('04', '0')]:
                (profiles / ('dev' + zone + '.txt')).write_text(mode + '\n')
                if zone != '03':
                    card = root / ('proc/asound/sndc' + zone)
                    card.mkdir(parents=True)
                    (card / 'id').write_text('sndc' + zone)
            cache = b'10\n60\n\n70\n\n'
            (status / 'dev01.txt').write_bytes(cache)
            (status / 'dev03.txt').write_bytes(cache)
            (status / 'dev04.txt').write_bytes(cache)
            snapshot = io.BytesIO()
            readings = [{'mpd_01': 15, 'airplay_01': 0, 'LineIn_01': 80},
                        {'mpdli_02': 25, 'mpdre_02': 65}]
            with patch.object(backup, 'read_mixer_levels', side_effect=readings) as read, \
                    patch.object(backup, 'read_pending_volumes', return_value={'01': {'mpd': 20}}):
                backup.export_backup(root, snapshot)
            self.assertEqual([c.args[1] for c in read.call_args_list], ['sndc01', 'sndc02'])
            with zipfile.ZipFile(snapshot) as z:
                self.assertEqual(z.read('status_vol_equal/dev01.txt'), b'20\n60\n0\n80\n\n')
                self.assertEqual(z.read('status_vol_equal/dev02.txt'), b'25\n\n\n\n\n')
                self.assertEqual(z.read('status_vol_equal/dev03.txt'), cache)
                self.assertEqual(z.read('status_vol_equal/dev04.txt'), cache)
            self.assertEqual((status / 'dev01.txt').read_bytes(), cache)
            self.assertFalse((status / 'dev02.txt').exists())


if __name__ == '__main__':
    unittest.main()
