#!/usr/bin/env python3
"""Exercise settings and MPD backup against two disposable InnoTune filesystems."""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile


HELPER = Path(__file__).resolve().parents[1] / 'rootfs/var/www/innotune_backup.py'
SPEC = importlib.util.spec_from_file_location('innotune_backup', str(HELPER))
backup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(backup)

SETTINGS = 'opt/innotune/settings/'
PLAYLISTS = 'var/lib/mpd/playlists/'
MUSIC = 'media/'
ARCHIVE = '.innotune-backup/'
TRACK = 'Soundfiles/Toene/Tür Gong.mp3'
STREAM = 'https://radio.example.invalid/live'
INVALID = (ValueError, OSError, zipfile.BadZipFile)
DEVICE_LEVELS = {
    'status_vol_equal/dev01.txt': b'20\n30\n40\n50\n',
    'status_vol_equal/dev10.txt': b'10\n0\n40\n15\n',
    'settings_player/eq/equal01.bin': b'\x00\x01\xff',
    'voiceoutput/voiceoutputvol.txt': b'10\n' * 11,
}


def write(root, name, data):
    dest = root / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode('utf-8')
    dest.write_bytes(data)
    return dest


def preset(name, background, zones):
    return '\n'.join([name, str(background)] + zones) + '\n'


def contents(root):
    return {str(p.relative_to(root)): p.read_bytes()
            for p in root.rglob('*') if p.is_file()}


class SettingsBackup(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.old = Path(work.name) / 'tinker'
        self.new = Path(work.name) / 'pi'
        for root, model in ((self.old, 'ASUS Tinker Board'),
                            (self.new, 'Raspberry Pi 5 Model B')):
            for d in (SETTINGS, PLAYLISTS, MUSIC, 'etc/udev/rules.d', 'run', 'tmp',
                      'var/lib/innotune'):
                (root / d).mkdir(parents=True, exist_ok=True)
            write(root, 'proc/device-tree/model', model + '\0')
            write(root, 'etc/mpd.conf', 'music_directory "/media"\n'
                  'playlist_directory "/var/lib/mpd/playlists"\n')

        self.presets = preset('Gong', 90, [str(i * 5) for i in range(1, 11)])
        self.presets += preset('Gong2', 35, ['22;33'] + ['0'] * 9)
        self.presets = self.presets.encode('utf-8')
        write(self.old, SETTINGS + 'mpdvolplay.txt', self.presets)
        write(self.old, SETTINGS + 'knxcmd.txt', '1/0/1|fixture\n')
        write(self.old, SETTINGS + 'settings_player/dev01.txt', '1\nFixture Zone\n')
        self.gong = ('#EXTM3U\r\n#EXTINF:1,Gong\r\n' + TRACK + '\r\n' + TRACK +
                     '\r\n').encode('utf-8')
        write(self.old, PLAYLISTS + 'Gong.m3u', self.gong)
        write(self.old, PLAYLISTS + 'Gong2.m3u', TRACK + '\n')
        write(self.old, PLAYLISTS + 'Radio ohne Slot.m3u', STREAM + '\n')
        write(self.old, MUSIC + TRACK, b'Fixture sound data')
        self.target_preset = write(self.new, SETTINGS + 'mpdvolplay.txt',
                                   preset('Vorher', 0, ['0'] * 10))
        write(self.new, MUSIC + 'Soundfiles/other.mp3', b'Unrelated local track')

    def archive(self):
        out = io.BytesIO()
        backup.export_backup(self.old, out)
        out.seek(0)
        return out

    def test_retired_diagnostics_are_not_exported(self):
        for name in ('lmswa.txt', 'logports', 'logitechmediaserver.txt'):
            write(self.old, SETTINGS + name, '1')
        with zipfile.ZipFile(self.archive()) as archive:
            self.assertNotIn('logports', archive.namelist())
            self.assertNotIn('lmswa.txt', archive.namelist())
            self.assertEqual(archive.read('logitechmediaserver.txt'), b'1')

    def test_round_trip(self):
        archive = self.archive()
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(z.read('mpdvolplay.txt'), self.presets)
            self.assertEqual(z.namelist().count(ARCHIVE + 'media/' + TRACK), 1)
        archive.seek(0)
        backup.restore_backup(self.new, archive)
        for name in (SETTINGS + 'mpdvolplay.txt', SETTINGS + 'knxcmd.txt',
                     SETTINGS + 'settings_player/dev01.txt', PLAYLISTS + 'Gong.m3u',
                     PLAYLISTS + 'Gong2.m3u', PLAYLISTS + 'Radio ohne Slot.m3u',
                     MUSIC + TRACK):
            self.assertEqual((self.new / name).read_bytes(), (self.old / name).read_bytes(), name)
        self.assertEqual((self.new / (MUSIC + 'Soundfiles/other.mp3')).read_bytes(),
                         b'Unrelated local track')
        archive.seek(0)
        backup.restore_backup(self.new, archive)
        self.assertEqual(self.target_preset.read_bytes(), self.presets)

    def test_export_is_fresh(self):
        removed = ARCHIVE + 'playlists/Radio ohne Slot.m3u'
        with zipfile.ZipFile(self.archive()) as first:
            self.assertIn(removed, first.namelist())
        (self.old / (PLAYLISTS + 'Radio ohne Slot.m3u')).unlink()
        with zipfile.ZipFile(self.archive()) as second:
            self.assertNotIn(removed, second.namelist())

    def test_knx_radio_positions_round_trip_by_zone_and_channel(self):
        valid = ('', '05', '050', '051', '052', '102')
        invalid = ('053', '111', '00x', '0521')
        for index, suffix in enumerate(valid + invalid):
            write(self.old, SETTINGS + 'knxcurrentradio' + suffix + '.txt', str(index + 1))
        archive = self.archive()
        with zipfile.ZipFile(archive) as files:
            positions = {name for name in files.namelist() if name.startswith('knxcurrentradio')}
            self.assertEqual(positions, {'knxcurrentradio' + suffix + '.txt' for suffix in valid})
        archive.seek(0)
        backup.restore_backup(self.new, archive)
        for index, suffix in enumerate(valid):
            path = self.new / SETTINGS / ('knxcurrentradio' + suffix + '.txt')
            self.assertEqual(path.read_text(), str(index + 1))

    def test_export_omits_device_levels_and_keeps_playlist_levels(self):
        for name, value in DEVICE_LEVELS.items():
            write(self.old, SETTINGS + name, value)
        with zipfile.ZipFile(self.archive()) as archive:
            manifest = json.loads(archive.read(backup.MANIFEST).decode('utf-8'))
            self.assertTrue(DEVICE_LEVELS.keys().isdisjoint(archive.namelist()))
            self.assertTrue(DEVICE_LEVELS.keys().isdisjoint(manifest['files']))
            self.assertEqual(archive.read('mpdvolplay.txt'), self.presets)

    def legacy_levels_archive(self, with_manifest, corrupt=False):
        out = io.BytesIO()
        members = dict(DEVICE_LEVELS)
        members.update({'lmswa.txt': b'1', 'logports': b'1'})
        members['mpdvolplay.txt'] = self.presets
        members['settings_player/dev01.txt'] = b'1\nFixture Zone\n'
        with zipfile.ZipFile(out, 'w') as archive:
            for name, value in members.items():
                archive.writestr(name, value)
            if with_manifest:
                files = {name: hashlib.sha256(value).hexdigest() for name, value in members.items()}
                if corrupt:
                    files['settings_player/eq/equal01.bin'] = '0' * 64
                archive.writestr(backup.MANIFEST, json.dumps({'version': 2, 'files': files}))
        out.seek(0)
        return out

    def test_old_backups_restore_playlist_and_zone_but_leave_device_levels_local(self):
        for name in DEVICE_LEVELS:
            if name != 'status_vol_equal/dev10.txt':
                write(self.new, SETTINGS + name, b'local')
        for with_manifest in (False, True):
            with self.subTest(with_manifest=with_manifest):
                write(self.new, SETTINGS + 'mpdvolplay.txt', b'old')
                backup.restore_backup(self.new, self.legacy_levels_archive(with_manifest))
                self.assertEqual(self.target_preset.read_bytes(), self.presets)
                self.assertEqual((self.new / SETTINGS / 'settings_player/dev01.txt').read_bytes(),
                                 b'1\nFixture Zone\n')
                for retired in ('lmswa.txt', 'logports'):
                    self.assertFalse((self.new / SETTINGS / retired).exists())
                for name in DEVICE_LEVELS:
                    dest = self.new / SETTINGS / name
                    if name == 'status_vol_equal/dev10.txt':
                        self.assertFalse(dest.exists())
                    else:
                        self.assertEqual(dest.read_bytes(), b'local')
                self.assertFalse((self.new / 'var/lib/innotune/restore-volumes.json').exists())

    def test_ignored_levels_are_still_verified_before_restoring(self):
        self.assert_rejected_unchanged(self.legacy_levels_archive(with_manifest=True, corrupt=True))

    def test_media_larger_than_original_upload_limit(self):
        sound = os.urandom(600 * 1024)
        write(self.old, MUSIC + TRACK, sound)
        archive = self.archive()
        self.assertGreater(len(archive.getvalue()), 512000)
        backup.restore_backup(self.new, archive)
        self.assertEqual((self.new / (MUSIC + TRACK)).read_bytes(), sound)

    def test_reference_already_missing_on_source(self):
        (self.old / (MUSIC + TRACK)).unlink()
        archive = self.archive()
        with zipfile.ZipFile(archive) as z:
            self.assertNotIn(ARCHIVE + 'media/' + TRACK, z.namelist())
            manifest = json.loads(z.read(ARCHIVE + 'manifest.json').decode('utf-8'))
            self.assertGreater(manifest['missing_references'], 0)
            self.assertGreater(manifest['external_references'], 0)
            self.assertEqual({(item['playlist'], item['path']) for item in manifest['missing_tracks']},
                             {('Gong.m3u', TRACK), ('Gong2.m3u', TRACK)})
        archive.seek(0)
        backup.restore_backup(self.new, archive)
        self.assertEqual((self.new / (PLAYLISTS + 'Gong.m3u')).read_bytes(), self.gong)
        self.assertFalse((self.new / (MUSIC + TRACK)).exists())

    def test_new_backup_removes_old_playlists_not_old_music(self):
        extra_list = write(self.new, PLAYLISTS + 'Veraltet.m3u',
                           'Soundfiles/other.mp3\n')
        backup.restore_backup(self.new, self.archive())
        self.assertFalse(extra_list.exists())
        self.assertTrue((self.new / (MUSIC + 'Soundfiles/other.mp3')).is_file())

    def test_tinker_to_pi_keeps_usb_rules_and_applies_knx_settings(self):
        (self.old / 'proc/device-tree/model').unlink()
        write(self.old, 'proc/device-tree/compatible', b'rockchip,rk3288-miniarm\x00rockchip,rk3288\x00')
        self.assertEqual(backup.model(self.old), 'ASUS Tinker Board')
        usb_names = ('80-usb-audio-id.rules', '90-usb-audio-log-remove.rules')
        # A settings-only Tinker archive cannot supply any port assignments.
        for root, mapping in ((self.old, 'Tinker'), (self.new, 'Pi')):
            if root == self.new:
                write(root, SETTINGS + 'mapping.txt', mapping)
            for name in usb_names:
                write(root, SETTINGS + name, mapping)
                write(root, 'etc/udev/rules.d/' + name, mapping)
        write(self.old, SETTINGS + 'knx.txt', '1;1.1.1\n')
        write(self.new, SETTINGS + 'knx.txt', '0;1.1.7\n')
        active = write(self.new, 'etc/knxd.conf',
                       '# fixture\nKNXD_OPTS="-e 1.1.7 -b ip:"\n')
        backup.restore_backup(self.new, self.archive())
        self.assertIn(b'-e 1.1.1 ', active.read_bytes())
        self.assertIn(b'-b usb', active.read_bytes())
        self.assertEqual((self.new / (SETTINGS + 'mapping.txt')).read_bytes(), b'Pi')
        for name in usb_names:
            for folder in (SETTINGS, 'etc/udev/rules.d/'):
                self.assertEqual((self.new / (folder + name)).read_bytes(), b'Pi')

    def test_restore_knx_ip_parameters_and_historical_routing(self):
        source = write(self.old, SETTINGS + 'knx.txt', '')
        active = write(self.new, 'etc/knxd.conf', '# fixture\nKNXD_OPTS="-b usb"\n')
        for saved, args in (
                ('3;1.1.201;192.168.3.22;4000;0', b'-b ipt:192.168.3.22:4000'),
                ('3;1.1.201;192.168.3.22;3671;1', b'-b iptn:192.168.3.22:3671'),
                ('2;1.1.201;239.9.9.9;4000;eth0', b'-b ip:239.9.9.9:4000:eth0'),
                ('0;1.1.201', b'-b ip:"'),
                ('2;1.1.201', b'-b ip:"')):
            with self.subTest(saved=saved):
                source.write_text(saved + '\n', encoding='ascii')
                backup.restore_backup(self.new, self.archive())
                self.assertEqual((self.new / (SETTINGS + 'knx.txt')).read_bytes(), source.read_bytes())
                self.assertIn(b'-e 1.1.201 ', active.read_bytes())
                self.assertIn(args, active.read_bytes())

    def test_invalid_knx_endpoint_does_not_apply_partial_settings(self):
        write(self.old, SETTINGS + 'knx.txt', '3;1.1.201;bad.endpoint;3671;0\n')
        write(self.new, 'etc/knxd.conf', 'KNXD_OPTS="-b usb"\n')
        before = contents(self.new)
        with self.assertRaises(ValueError):
            backup.restore_backup(self.new, self.archive())
        self.assertEqual(contents(self.new), before)

    @staticmethod
    def usb_path(ports, old=False):
        prefix = '/devices/platform/ff540000.usb' if old else '/devices/platform/axi/pci/xhci-hcd.0'
        devices = ['1-' + '.'.join(ports[:i]) for i in range(1, len(ports) + 1)]
        return prefix + '/usb1/' + '/'.join(devices + [devices[-1] + ':1.0', 'sound/card'])

    def test_tinker_ports_stay_with_saved_zones_including_empty_sockets(self):
        ports = ['1', '3.1', '4.1', '3.2.1', '3.3.1', '3.4.1', '4.2.1', '4.3.1', '4.4.1']
        present = {1, 2, 3, 5, 6, 9}
        old_lines, live, expected = [], [], []
        for n, tail in enumerate(ports, 1):
            old_path = self.usb_path(['1', '1'] + tail.split('.'), old=True)
            new_path = self.usb_path(['1'] + tail.split('.'))
            old_lines.append('sndc{:02};{}\n'.format(n, old_path))
            expected.append('sndc{:02};{}\n'.format(n, new_path))
            if n in present:
                live.append(new_path)
        write(self.old, SETTINGS + 'mapping.txt', ''.join(old_lines))
        write(self.old, SETTINGS + 'mapping_current.txt', ''.join(old_lines[n-1] for n in sorted(present)))
        archive = self.archive()
        with patch.object(backup, 'usb_snapshot', return_value=(sorted(live), None)):
            result = backup.restore_backup(self.new, archive, {})
        self.assertEqual(result['state'], 'applied')
        self.assertEqual(result['assigned'], ['01','02','03','05','06','09'])
        self.assertEqual(result['reserved'], ['04','07','08'])
        self.assertEqual(set((self.new / (SETTINGS + 'mapping.txt')).read_text().splitlines()),
                         {line.strip() for line in expected})
        self.assertEqual(set((self.new / (SETTINGS + 'mapping_current.txt')).read_text().splitlines()),
                         {expected[n-1].strip() for n in present})
        rules = '80-usb-audio-id.rules'
        self.assertEqual((self.new / 'etc/udev/rules.d' / rules).read_bytes(),
                         (self.new / (SETTINGS + rules)).read_bytes())
        self.assertNotIn(b'ff540000', (self.new / (SETTINGS + rules)).read_bytes())
        self.assertEqual(self.target_preset.read_bytes(), self.presets)

    def test_manual_usb_stale_choice_and_defer_are_read_only(self):
        # Two original ports shared one external hub. Neither is uniquely
        # identifiable from a single newly present device on another branch.
        old1, old2 = [self.usb_path(['1','1',n], old=True) for n in ('2','3')]
        saved = 'sndc01;{}\nsndc02;{}\n'.format(old1, old2)
        write(self.old, SETTINGS + 'mapping.txt', saved)
        write(self.old, SETTINGS + 'mapping_current.txt', saved)
        write(self.old, SETTINGS + 'settings_player/dev02.txt', '1\nFixture Two\n')
        live = [self.usb_path(['4','4','1'])]
        archive = self.archive()
        before = contents(self.new)
        with patch.object(backup, 'usb_snapshot', return_value=(live, None)):
            first = backup.restore_backup(self.new, archive, {})
            self.assertEqual(first['state'], 'needs_mapping')
            self.assertEqual(first['zones']['02'], 'Fixture Two')
            self.assertEqual(first['ports'][0]['id'], 'P1')
            stale = backup.restore_backup(self.new, archive, {'token': '0'*64, 'choices': {'P1':'01'}})
            self.assertEqual(stale['state'], 'needs_mapping')
            self.assertTrue(stale['stale'])
            with self.assertRaises(ValueError):
                backup.restore_backup(self.new, archive, {'token': first['token'], 'choices': {'P1':'09'}})
            later = backup.restore_backup(self.new, archive, {'token': first['token'],
                                                               'choices': {'action':'later'}})
            self.assertEqual(later['state'], 'deferred')
            self.assertEqual(contents(self.new), before)
            approved = {'token': first['token'], 'choices': {'P1':'02'}}
            final = backup.restore_backup(self.new, archive, approved)
        self.assertEqual(final['state'], 'applied')
        self.assertIn('sndc02;' + live[0], (self.new / (SETTINGS + 'mapping_current.txt')).read_text())

    def test_usb_topology_changed_before_commit(self):
        old1 = self.usb_path(['1','1','2'], old=True)
        live = [self.usb_path(['1','2'])]
        saved = 'sndc01;' + old1 + '\n'
        write(self.old, SETTINGS + 'mapping.txt', saved)
        write(self.old, SETTINGS + 'mapping_current.txt', saved)
        archive = self.archive()
        before = contents(self.new)
        with patch.object(backup, 'usb_snapshot', side_effect=[(live, None), ([], None)]):
            with self.assertRaisesRegex(ValueError, 'USB'):
                backup.restore_backup(self.new, archive, {})
        self.assertEqual(contents(self.new), before)

    def test_extra_amp_can_use_only_a_confirmed_free_zone(self):
        known, extra = [self.usb_path(['1',n]) for n in ('2','4')]
        saved = 'sndc01;' + known + '\n'
        write(self.old, SETTINGS + 'mapping.txt', saved)
        write(self.old, SETTINGS + 'mapping_current.txt', saved)
        write(self.old, SETTINGS + 'settings_player/dev02.txt', '1\nAnderer Raum\n')
        write(self.old, SETTINGS + 'settings_player/dev03.txt', '0\n')
        write(self.new, SETTINGS + 'settings_player/dev04.txt', '1\nLokaler Raum\n')
        archive = self.archive()
        with patch.object(backup, 'usb_snapshot', return_value=(sorted([known, extra]), None)):
            before = contents(self.new)
            plan = backup.restore_backup(self.new, archive, {})
            self.assertEqual(plan['state'], 'needs_mapping')
            self.assertEqual(len(plan['ports']), 1)
            z = plan['ports'][0]
            self.assertEqual(z['id'], 'P2')
            self.assertFalse(any(v in z['zones'] for v in ['01','02','04']))
            self.assertIn('03', z['zones'])
            self.assertEqual(plan['zones']['03'], 'Frei (deaktiviert)')
            self.assertEqual(contents(self.new), before)
            with self.assertRaises(ValueError):
                backup.restore_backup(self.new, archive, {'token': plan['token'], 'choices': {'P2': '04'}})
            done = backup.restore_backup(self.new, archive, {'token': plan['token'], 'choices': {'P2': '03'}})
        self.assertEqual(done['assigned'], ['01','03'])
        self.assertEqual((self.new / (SETTINGS + 'mapping.txt')).read_text(), saved + 'sndc03;' + extra + '\n')
        self.assertEqual((self.new / (SETTINGS + 'settings_player/dev03.txt')).read_bytes(), b'0\n')

    def test_legacy_settings_only(self):
        write(self.new, PLAYLISTS + 'Nur auf Pi.m3u', TRACK + '\n')
        legacy = io.BytesIO()
        with zipfile.ZipFile(legacy, 'w') as z:
            z.writestr('mpdvolplay.txt', self.presets)
            z.writestr('knxcmd.txt', '1/0/2|fixture\n')
            z.writestr('knx_vol_probe.txt', '456\n')
        legacy.seek(0)
        backup.restore_backup(self.new, legacy)
        self.assertEqual(self.target_preset.read_bytes(), self.presets)
        self.assertTrue((self.new / (PLAYLISTS + 'Nur auf Pi.m3u')).is_file())
        self.assertFalse((self.new / (SETTINGS + 'knx_vol_probe.txt')).exists())

    def assert_rejected_unchanged(self, archive):
        before = {d: contents(self.new / d) for d in (SETTINGS, PLAYLISTS, MUSIC)}
        archive.seek(0)
        with self.assertRaises(INVALID):
            backup.restore_backup(self.new, archive)
        self.assertEqual(before, {d: contents(self.new / d) for d in before})

    def test_incomplete_or_corrupt_archive_leaves_target_unchanged(self):
        valid = self.archive()
        incomplete = io.BytesIO()
        with zipfile.ZipFile(valid) as src, zipfile.ZipFile(incomplete, 'w') as dst:
            for name in src.namelist():
                if name != ARCHIVE + 'media/' + TRACK:
                    dst.writestr(src.getinfo(name), src.read(name))
        self.assert_rejected_unchanged(incomplete)
        self.assert_rejected_unchanged(io.BytesIO(valid.getvalue()[:-40]))

    def test_duplicate_legacy_names_rejected(self):
        duplicate = io.BytesIO()
        with zipfile.ZipFile(duplicate, 'w') as z:
            z.writestr('mpdvolplay.txt', self.presets)
            z.writestr('./mpdvolplay.txt', self.presets)
        self.assert_rejected_unchanged(duplicate)

    def test_ambiguous_path_rejected(self):
        sample = io.BytesIO()
        with zipfile.ZipFile(sample, 'w') as z:
            z.writestr('mpdvolplay.txt', self.presets)
            z.writestr('settings_player//dev01.txt', b'fixture')
        self.assert_rejected_unchanged(sample)

    def test_symlink_entry_rejected(self):
        sample = io.BytesIO()
        with zipfile.ZipFile(sample, 'w') as z:
            z.writestr('mpdvolplay.txt', self.presets)
            info = zipfile.ZipInfo('link-to-preset')
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(info, 'mpdvolplay.txt')
        self.assert_rejected_unchanged(sample)

    def test_late_write_failure_rolls_back(self):
        archive = self.archive()
        before = {d: contents(self.new / d) for d in (SETTINGS, PLAYLISTS, MUSIC)}
        real_replace = os.replace
        applied = []

        def fail_second_install(src, dst):
            target = Path(dst)
            targets = [self.new / d for d in (SETTINGS, PLAYLISTS, MUSIC)]
            if target.name in ('mpdvolplay.txt', 'knxcmd.txt', 'dev01.txt', 'Gong.m3u',
                               'Gong2.m3u', 'Radio ohne Slot.m3u', 'Tür Gong.mp3'):
                if any(base in target.parents for base in targets):
                    applied.append(target)
                    if len(applied) == 2:
                        raise OSError('simulated installation failure')
            return real_replace(src, dst)

        with patch.object(backup.os, 'replace', fail_second_install):
            with self.assertRaises(INVALID):
                backup.restore_backup(self.new, archive)
        self.assertGreaterEqual(len(applied), 2)
        self.assertEqual(before, {d: contents(self.new / d) for d in before})


if __name__ == '__main__':
    unittest.main()
