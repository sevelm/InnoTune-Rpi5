"""Run the optional playlist monitor controls with a simulated service manager and CLI."""
from pathlib import Path
import subprocess
import tempfile
import unittest


WWW = Path(__file__).resolve().parents[1] / 'rootfs/var/www'


class PlaylistMonitorTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        # Real tools must never be fallback candidates, even on a noexec mount.
        for tool in ('cat', 'date', 'head', 'rm', 'touch'):
            (self.directory / tool).symlink_to('/usr/bin/' + tool)

    def write(self, name, content):
        path = self.directory / name
        path.write_text(content, encoding='utf-8', newline='\n')
        path.chmod(0o755)
        return path

    def bash(self, script, *args, feed=''):
        return subprocess.run(['/bin/bash', script, *args], env={'PATH': '.', 'LC_ALL': 'C'},
                              cwd=self.directory, input=feed.encode(), capture_output=True, timeout=10)

    def test_unavailable_stubs_never_fall_back_to_system_tools(self):
        self.write('probe', 'uname -s\n')
        (self.directory / 'uname').touch(mode=0o600)
        self.assertIn(self.bash('probe').returncode, (126, 127))

    def test_boot_sync_repeat_start_stop_and_failed_start(self):
        self.assertIn('/var/www/sudoscript.sh lmswa sync', (WWW / 'set_player.sh').read_text())
        self.write('control', (WWW / 'sudoscript.sh').read_text()
                   .replace('/run/innotune-playlist-monitor.lock', 'lock')
                   .replace('/opt/innotune/settings/lmswa.txt', 'settings'))
        self.write('flock', '#!/bin/sh\nexit 0\n')
        self.write('killall', '#!/bin/sh\nexit 1\n')
        self.write('systemctl', '''#!/bin/sh
case "$1" in
    is-active) test -f active ;;
    show) if test -f active; then echo loaded; else echo not-found; fi ;;
    stop) echo stop >> calls; rm -f active ;;
    *) exit 2 ;;
esac
''')
        self.write('systemd-run', '''#!/bin/sh
echo "$*" >> calls
test ! -f fail || exit 1
touch active
''')
        settings = self.directory / 'settings'
        calls = self.directory / 'calls'

        def action(state, success=True):
            outcome = self.bash('control', 'lmswa', state)
            self.assertEqual(outcome.returncode == 0, success, outcome.stderr)

        action('sync')
        self.assertFalse(settings.exists())
        self.assertFalse(calls.exists())
        action('1')
        action('1')
        action('sync')
        self.assertEqual(settings.read_text(), '1')
        launches = calls.read_text().splitlines()
        self.assertEqual(len(launches), 1)
        self.assertIn('--unit=innotune-playlist-monitor.service', launches[0].split())
        self.assertTrue(launches[0].endswith('innotune_knx_events.py --playlist-monitor'))
        action('0')
        action('0')
        action('sync')
        self.assertEqual(calls.read_text().splitlines(), launches + ['stop'])
        self.assertEqual(settings.read_text(), '0')
        (self.directory / 'fail').touch()
        action('1', success=False)
        self.assertEqual(settings.read_text(), '0')

    def test_only_historic_urls_trigger_clear_and_log_is_preserved(self):
        self.write('parser', (WWW / 'lmslistener.sh').read_text()
                   .replace('/var/www/InnoControl/log/lmswa.log', 'events')
                   .replace('127.0.0.1 9090', 'test.invalid 1'))
        self.write('nc', '#!/bin/sh\ncat >> commands\n')
        mac = '02%3AFE%3AFA%3ACC%3A12%3A34'
        other = 'http%3A%2F%2Fexample.test%2Flive'
        historic = 'http%3A%2F%2Fstream.radiocorp.nl%2Fweb11_mp3'
        second = 'http%3A%2F%2F19993.live.streamtheworld.com%2FWEB11_MP3_SC%3F'
        messages = [f'{mac} mixer volume 30', f'{mac} playlist play {other}',
                    f'{mac} playlist open {historic}', f'{mac} playlist insert {second}']
        result = self.bash('parser', feed='\r\n'.join(messages) + '\r\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.directory / 'commands').read_text().splitlines(),
                         ['02:FE:FA:CC:12:34 playlist clear', 'exit'] * 2)
        lines = (self.directory / 'events').read_text().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn('playlist play http://example.test/live', lines[0])


if __name__ == '__main__':
    unittest.main()
