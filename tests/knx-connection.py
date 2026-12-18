"""Verify KNX settings compatibility and safe recovery without connecting to a bus."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / 'rootfs/var/www/innotune_knx.py'
spec = importlib.util.spec_from_file_location('innotune_knx', SOURCE)
knx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(knx)
ORIGINAL = b'# unchanged\r\nKNXD_OPTS="old"\r\n# end\n'


class ConfigTests(unittest.TestCase):
    def test_command_editor_matches_only_the_complete_group_field(self):
        neighbours = [b'2/3/15|2|bad', b'2/3/16|2|audio', b'12/3/1|0|2/3/1']
        original = b'2/3/1|0|old'
        updated = b'2/3/1|0|new'
        saved = knx.command_rows([original] + neighbours, [b'1', b'2/3/1', updated])
        self.assertEqual(saved, neighbours + [updated])
        for key in (b'2/3/1', updated):
            self.assertEqual(knx.command_rows(saved, [b'0', key]), neighbours)
        self.assertEqual(knx.command_rows([b'|0|empty'] + neighbours, [b'clean']), neighbours)
        with self.assertRaises(ValueError):
            knx.command_rows(saved, [b'0', b''])

    def test_radio_editor_preserves_other_stations_and_url_bytes(self):
        stations = [b'|%d|station-%d|https://radio.invalid/%d' % (i, i, i)
                    for i in range(1, 12)]
        updated = b'|10|Radio & [Live]|https://radio.invalid/a%20b?x=3&y=$5'
        edited = knx.radio_rows(stations.copy(), [b'1', b'10', updated])
        self.assertEqual(edited, stations[:9] + [updated] + stations[10:])
        for key in (b'1', stations[0]):
            removed = knx.radio_rows(edited.copy(), [b'0', key])
            self.assertEqual(len(removed), 10)
            self.assertEqual(removed[0], b'|1|station-2|https://radio.invalid/2')
            self.assertEqual(removed[8], updated.replace(b'|10|', b'|9|', 1))
            self.assertEqual(removed[-1], b'|10|station-11|https://radio.invalid/11')
        added = knx.radio_rows(edited, [b'2', b'New|https://radio.invalid/live'])
        self.assertEqual(added, edited + [b'|12|New|https://radio.invalid/live'])

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux file ownership and directory fsync')
    def test_edit_list_stages_and_replaces_exactly_one_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            directory = (root / knx.SETTINGS).parent
            directory.mkdir(parents=True)
            filename = directory / 'knxcmd.txt'
            knx.edit_list(root, 'commands', ['1', '2/3/1', '2/3/1|0|first'])
            filename.chmod(0o640)
            with filename.open('rb') as previous:
                knx.edit_list(root, 'commands', ['1', '2/3/1', '2/3/1|0|second'])
                self.assertEqual(previous.read(), b'2/3/1|0|first\n')
            self.assertEqual(filename.read_bytes(), b'2/3/1|0|second\n')
            self.assertEqual(filename.stat().st_mode & 0o777, 0o640)
            with self.assertRaises(ValueError):
                knx.edit_list(root, 'commands', ['1', '2/3/1', '2/3/1|0|bad\nline'])
            self.assertEqual(filename.read_bytes(), b'2/3/1|0|second\n')
            default = b'|1|Radio|https://radio.invalid/'
            (directory / 'knxdefaultradios.txt').write_bytes(default)
            knx.edit_list(root, 'radios', ['reset'])
            self.assertEqual((directory / 'knxradios.txt').read_bytes(), default)

    def test_driver_options_and_round_trip(self):
        examples = [
            (b'1;1.1.200', '-c -f9 -DTRS -b usb'),
            (b'0;1.1.200', '-f9 -b ip:'),
            (b'2;1.1.200', '-f9 -b ip:'),
            (b'2;1.1.200;239.1.2.3;4000;eth0', '-f9 -b ip:239.1.2.3:4000:eth0'),
            (b'3;1.1.200;10.0.0.8;3671;0', '-f9 -B single -b ipt:10.0.0.8:3671'),
            (b'3;1.1.200;10.0.0.8;4000;1', '-f9 -B single -b iptn:10.0.0.8:4000')]
        for data, driver in examples:
            with self.subTest(data=data):
                settings = knx.decode_settings(data)
                self.assertEqual(knx.decode_settings(knx.encode_settings(settings)), settings)
                self.assertEqual(knx.render_config(settings, ORIGINAL),
                                 ORIGINAL.replace(b'"old"', ('"-e 1.1.200 -E 1.1.245:5 ' + driver + '"').encode()))

    def test_rejects_bad_options_and_does_not_guess_at_daemon_config(self):
        bad = (b'3;1.1.255', b'2;16.1.1', b'1;1.1.256', b'2;1.1.1;192.168.1.7;3671;eth0',
               b'3;1.1.1;239.0.0.7;3671;1', b'3;1.1.1;0.0.0.0;3671;1', b'3;1.1.1;1.2.3.4;0;0',
               b'3;1.1.1;1.2.3.4;65536;0', b'3;1.1.1;1.2.3.4;3671;2', b'2;1.1.1;239.0.0.1;3671;eth0:0')
        for value in bad:
            with self.subTest(value=value), self.assertRaises(ValueError):
                knx.decode_settings(value)
        settings = knx.decode_settings(b'1;1.1.1')
        for value in (b'# no setting\n', ORIGINAL + ORIGINAL):
            with self.assertRaises(ValueError):
                knx.render_config(settings, value)

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux file ownership and directory fsync')
    def test_repeated_save_and_interrupted_save(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ('etc', 'opt/innotune/settings', 'sys/class/net/eth0'):
                (root / name).mkdir(parents=True)
            record, daemon, pending = (root / name for name in (knx.SETTINGS, knx.CONFIG, knx.PENDING))
            record.write_bytes(b'1;1.1.200\n')
            daemon.write_bytes(ORIGINAL)
            (record.parent / 'knxrun.txt').write_text('0')
            tunnel = knx.decode_settings(b'3;1.1.200;10.0.0.8;3671;1')
            knx.apply(root, tunnel)
            self.assertEqual(knx.view(root), dict(settings=tunnel, interfaces=['eth0'], running=False))
            self.assertEqual(knx.render_config(tunnel, ORIGINAL), daemon.read_bytes())
            before = (record.stat().st_ino, daemon.stat().st_ino)
            knx.apply(root, tunnel)
            self.assertEqual((record.stat().st_ino, daemon.stat().st_ino), before)
            with self.assertRaises(ValueError):
                knx.apply(root, knx.decode_settings(b'2;1.1.1;239.0.0.1;3671;absent'))
            replace = knx.replace
            def fail_record(path, data, info):
                if path == record:
                    raise OSError('fixture')
                return replace(path, data, info)
            with patch.object(knx, 'replace', side_effect=fail_record):
                with self.assertRaises(OSError):
                    knx.apply(root, knx.decode_settings(b'1;1.1.200'))
            self.assertEqual(knx.decode_settings(record.read_bytes()), tunnel)
            self.assertEqual(daemon.read_bytes(), knx.render_config(tunnel, ORIGINAL))
            daemon.write_bytes(ORIGINAL)
            self.assertTrue(pending.exists())
            knx.apply(root)
            self.assertEqual(daemon.read_bytes(), knx.render_config(tunnel, ORIGINAL))
            self.assertFalse(pending.exists())
            daemon.write_bytes(ORIGINAL)  # Existing installations may have custom knxd options.
            knx.apply(root)
            self.assertEqual(daemon.read_bytes(), ORIGINAL)


if __name__ == '__main__':
    unittest.main()
