"""Check independent KNX feedback addresses without talking to Lyrion or a bus."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


CALLBACK = Path(__file__).resolve().parents[1] / 'rootfs/var/www/knxcallback.sh'


class FeedbackTest(unittest.TestCase):
    def test_feedback_addresses(self):
        events = ['play', 'playlist open track', 'playlist stop', 'playlist pause 1',
                  'playlist pause 0', 'prefset server volume 50']
        player = '00%3A00%3A00%3A00%3A00%3A01'
        feed = ''.join(f'{player} {event}\n' for event in events)
        feed += '00%3A00%3A00%3A00%3A00%3A02 play\n'
        status = ['on ip: 1/1/1', 'on ip: 1/1/1', 'off ip: 1/1/1',
                  'off ip: 1/1/1', 'on ip: 1/1/1']
        volume = ['write ip: 1/1/2 7f']
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            script = CALLBACK.read_text().replace('/opt/innotune/settings/knxcallbacks',
                                                  str(tmp / 'addresses'))
            script = script.replace('/var/log/knxcallback', str(tmp / 'log'))
            (tmp / 'callback').write_text(script)
            sender = tmp / 'knxtool'
            sender.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALLS"\n')
            sender.chmod(0o755)
            calls = tmp / 'calls'
            env = dict(os.environ, PATH=directory + ':' + os.environ['PATH'], CALLS=str(calls))
            for addresses, expected in [('1/1/1|', status), ('|1/1/2', volume),
                                        ('1/1/1|1/1/2', status + volume), ('|', [])]:
                with self.subTest(addresses=addresses):
                    (tmp / 'addresses').write_text(f'00:00:00:00:00:01|{addresses}\n')
                    calls.write_text('')
                    subprocess.run(['bash', str(tmp / 'callback')], input=feed, text=True,
                                   env=env, check=True, timeout=10)
                    self.assertEqual(calls.read_text().splitlines(), expected)


if __name__ == '__main__':
    unittest.main()
