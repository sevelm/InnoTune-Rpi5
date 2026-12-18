"""Exercise LMS notifications with a fake KNX sender and temporary user settings."""
from pathlib import Path
import subprocess
import tempfile
import unittest


CALLBACK = Path(__file__).resolve().parents[1] / 'rootfs/var/www/knxcallback.sh'
MAC = '00:00:00:00:00:01'
OTHER = 'ab:cd:00:00:00:02'


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.script = self.tmp / 'callback'
        self.addresses = self.tmp / 'addresses'
        self.calls = self.tmp / 'calls'
        self.calls.touch()
        self.script.write_text(CALLBACK.read_text().replace('/opt/innotune/settings/knxcallbacks',
                                                            str(self.addresses)))
        stub = self.tmp / 'knxtool'
        stub.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALLS"\n'
                        'if [ -e "$FAIL_ONCE" ]; then rm "$FAIL_ONCE"; exit 1; fi\n')
        stub.chmod(0o755)
        # A missing or non-executable stub must never reach the physical bus.
        for tool in ('timeout', 'rm'):
            (self.tmp / tool).symlink_to('/usr/bin/' + tool)
        self.env = dict(PATH=temp.name, CALLS=str(self.calls), FAIL_ONCE=str(self.tmp / 'fail-once'))

    def run_events(self, rows, events):
        self.addresses.write_text('\n'.join(rows) + '\n')
        self.calls.write_text('')
        feed = ''.join(line + '\r\n' for line in events)
        result = subprocess.run(['/bin/bash', str(self.script)], input=feed, text=True,
                                capture_output=True, env=self.env, check=True, timeout=15)
        self.stderr = result.stderr
        return self.calls.read_text().splitlines()

    def test_independent_status_and_volume_groups(self):
        events = ['play', 'playlist open track', 'playlist stop', 'playlist pause 1',
                  'playlist pause 0', 'prefset server volume 50', 'mixer volume 50']
        feed = ['listen 1'] + [MAC.replace(':', '%3A') + ' ' + event for event in events]
        feed += [OTHER + ' play']
        status = ['on local: 1/1/1', 'off local: 1/1/1', 'on local: 1/1/1']
        volume = ['write local: 1/1/2 7f']
        for addresses, expected in [('1/1/1|', status), ('|1/1/2', volume),
                                    ('1/1/1|1/1/2', status + volume), ('null|', []),
                                    ('|null', []), ('|', []), ('99/1/0|1/1/300', [])]:
            with self.subTest(addresses=addresses):
                self.assertEqual(self.run_events([f'{MAC}|{addresses}'], feed), expected)
                self.assertEqual(self.stderr, '')

    def test_relative_mixer_notifications_never_become_absolute_levels(self):
        events = ['mixer volume 0', 'mixer volume +4', 'mixer volume -6', 'mixer volume %2B4',
                  'mixer volume ?', 'mixer volume %3F', 'prefset server volume 4',
                  'mixer volume 04', 'mixer volume 08', 'mixer volume 50.5',
                  'prefset server volume 101', 'mixer volume 100.1', 'mixer volume 100']
        calls = self.run_events([MAC + '||1/1/2'], [MAC + ' ' + event for event in events])
        self.assertEqual(calls, ['write local: 1/1/2 ' + v for v in ['00', '0a', '14', '80', 'ff']])

    def test_shared_group_and_explicit_playback_transitions(self):
        other = OTHER.upper().replace(':', '%3a')
        events = [MAC + ' play', other + ' play', MAC + ' play', MAC + ' pause 1',
                  MAC + ' pause 0', MAC + ' stop', MAC + ' pause', MAC + ' playlist pause']
        calls = self.run_events([MAC + '|1/1/199|1/1/199', OTHER + '|1/1/199|'], events)
        self.assertEqual(calls, [s + ' local: 1/1/199' for s in ['on', 'on', 'on', 'off', 'on', 'off']])

    def test_retries_duplicate_if_first_send_failed(self):
        (self.tmp / 'fail-once').touch()
        calls = self.run_events([MAC + '||1/2047'], [MAC + ' mixer volume 0'] * 2)
        self.assertEqual(calls, ['write local: 1/2047 00'] * 2)
        self.assertIn('feedback failed', self.stderr)


if __name__ == '__main__':
    unittest.main()
