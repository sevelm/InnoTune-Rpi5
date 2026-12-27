"""Run the volume ramp and its HTTP entry point without contacting a player."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
API = ROOT / 'rootfs/var/www/InnoControl/api'
PLAYER = '00:00:00:00:00:06'
RECEIVER = """#!/usr/bin/env python3
import os, sys
from pathlib import Path
assert sys.argv[1:] == ['-w', '2', '127.0.0.1', '9090']
line, end = sys.stdin.read().splitlines()
mac, mixer, volume, value = line.split()
assert (mac, mixer, volume, end) == ('00:00:00:00:00:06', 'mixer', 'volume', 'exit')
with Path(os.environ['COMMANDS']).open('a') as log:
    print(value, file=log)
if value == '?':
    value = os.environ['START']
elif 'APPLIED' in os.environ:
    value = os.environ['APPLIED']
if value:
    print(mac.replace(':', '%3A'), mixer, volume, value)
"""


class RampTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.log = self.directory / 'commands'
        for name, body in [('nc', RECEIVER), ('sleep', '#!/bin/sh\nexit 0\n')]:
            path = self.directory / name
            path.write_text(body)
            path.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.directory) + os.pathsep + os.environ['PATH'],
                        COMMANDS=str(self.log))

    def ramp(self, start, direction, applied=None):
        self.log.write_text('')
        env = dict(self.env, START=start)
        if applied is not None:
            env['APPLIED'] = applied
        run = subprocess.run(['bash', str(API / 'voltrigger.sh'), PLAYER, direction],
                             env=env, timeout=4)
        return run.returncode, self.log.read_text().splitlines()

    def test_endpoints(self):
        self.assertEqual(self.ramp('96', 'u'), (0, ['?', '99', '100']))
        self.assertEqual(self.ramp('2', 'd'), (0, ['?', '0']))
        self.assertEqual(self.ramp('100', 'u'), (0, ['?']))

    def test_unavailable_or_limited_player(self):
        for value in ('', '?', 'error', '101'):
            self.assertEqual(self.ramp(value, 'u'), (1, ['?']))
        self.assertEqual(self.ramp('45', 'u', ''), (1, ['?', '48']))
        self.assertEqual(self.ramp('45', 'u', '45'), (0, ['?', '48']))

    @unittest.skipUnless(shutil.which('php'), 'requires php-cli')
    def test_http_trigger_stop_and_reset(self):
        api = self.directory / 'voltrigger.php'
        settings = self.directory / 'settings'
        settings.mkdir()
        api.write_text((API / api.name).read_text()
                       .replace('/run/innotune-php/', str(self.directory) + '/')
                       .replace('/opt/innotune/settings/', str(settings) + '/'))
        worker = self.directory / 'voltrigger.sh'
        worker.write_text('#!/bin/bash\n/bin/sleep 3\n')
        worker.chmod(0o755)
        state = self.directory / 'voltriggerstate_Test_Zone.txt'
        def request(mode):
            payload = json.dumps(dict(mode=mode, name='Test Zone', mac=PLAYER))
            subprocess.run(['php', '-r', '$_GET=json_decode($argv[1],true); require $argv[2];',
                            '--', payload, str(api)], capture_output=True, check=True, timeout=3)
        try:
            for expected in ('u', 'd'):
                request('trigger')
                direction, pid = state.read_text().splitlines()
                self.assertEqual(direction, expected)
                self.assertTrue(pid.isdecimal())
                request('stop')
                self.assertEqual(state.read_text(), expected + '\n')
            request('reset')
            self.assertEqual(state.read_text(), 'd\n')
            self.assertEqual(list(settings.iterdir()), [])
            state.unlink()
            legacy = settings / state.name
            legacy.write_text('u\n12345678')
            request('trigger')
            self.assertEqual(state.read_text().splitlines()[0], 'd')
            request('stop')
            request('trigger')
            self.assertEqual(state.read_text().splitlines()[0], 'u')
            request('stop')
            self.assertEqual(legacy.read_text(), 'u\n12345678')
        finally:
            request('reset')


if __name__ == '__main__':
    unittest.main()
