"""Test the MPD API with a private preset file and a player stub (no audio)."""
import concurrent.futures
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


API = Path(__file__).resolve().parents[1] / 'rootfs/var/www/InnoControl/api/mpdvol.php'
PRESETS = '/opt/innotune/settings/mpdvolplay.txt'
BLOCK1 = ['Gong', '0', '30', '30', '30', '30', '30/30', '30', '0/0', '0/0', '0', 'NaN']
BLOCK2 = ['Vorwarnung', '0', '50', '0', '0', '0', 'undefined/undefined', '0', '0/0', '0/0', '0', '20/35']
RUN = r'''
parse_str($argv[1], $_GET);
http_response_code(200);
register_shutdown_function(function() {echo "\nHTTP ".http_response_code();});
require $argv[2];
'''


@unittest.skipUnless(shutil.which('php'), 'requires php-cli')
class MpdVolume(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        self.file = home / 'mpdvolplay.txt'
        self.file.write_text('\n'.join(BLOCK1 + BLOCK2) + '\n')
        self.log = home / 'calls'
        self.api = home / 'mpdvol.php'
        source = API.read_text(encoding='utf-8')
        self.assertIn(PRESETS, source)
        self.assertIn('sudo -n /var/www/sudoscript.sh ', source)
        stub = home / 'player'
        stub.write_text('#!/bin/sh\nprintf "%s " "$*" >> "' + str(self.log) +
                        '"\nsed -n "15p" "' + str(self.file) + '" >> "' + str(self.log) + '"\n')
        stub.chmod(0o700)
        self.api.write_text(source.replace(PRESETS, str(self.file))
                            .replace('sudo -n /var/www/sudoscript.sh ', str(stub) + ' '), encoding='utf-8')

    def request(self, query, status=200):
        result = subprocess.run(['php', '-r', RUN, query, str(self.api)], timeout=4,
                                check=True, capture_output=True, text=True)
        self.assertEqual(result.stderr, '')
        self.assertTrue(result.stdout.endswith('HTTP ' + str(status)), result.stdout)
        return result.stdout

    def test_exact_request_saves_before_play(self):
        inode = self.file.stat().st_ino
        self.request('id=2&v01=10&play=1')
        expected = BLOCK1 + BLOCK2
        expected[14] = '10'
        self.assertEqual(self.file.read_text(), '\n'.join(expected) + '\n')
        self.assertEqual(self.file.stat().st_ino, inode)
        self.assertEqual(self.log.read_text(), 'mpdvolplay 2 10\n')

    def test_no_play_and_boundaries(self):
        self.request('id=02&vb=50&v01=0&v02=100')
        self.assertEqual(self.file.read_text().splitlines()[12:16], ['Vorwarnung','50','0','100'])
        self.assertFalse(self.log.exists())

    def test_split_last_output_no_final_newline(self):
        self.file.write_bytes('\r\n'.join(BLOCK1 + BLOCK2).encode())
        self.request('id=2&lr10&vr10=4&lr02&v02=50&vr02=0')
        expected = BLOCK1 + BLOCK2
        expected[15] = '50/0'
        expected[-1] = '20/4'
        self.assertEqual(self.file.read_bytes(), '\r\n'.join(expected).encode())

    def test_invalid_is_not_applied_or_played(self):
        old = self.file.read_bytes()
        for query in ('id=3', 'id=0', 'id=1.5', 'id=2&v01=-5', 'id=2&v01=10&v03=101',
                      'id=2&v01[]=5', 'id=2&title=x%0Ay', 'id=2&vb=bad'):
            self.request(query + '&play=1', 400)
        self.assertEqual(self.file.read_bytes(), old)
        self.assertFalse(self.log.exists())

    def test_unavailable_never_plays(self):
        self.file.unlink()
        self.request('id=2&v01=10&play=1', 503)
        self.assertFalse(self.log.exists())

    def test_other_commands(self):
        old = self.file.read_bytes()
        for query in ('id=2&play=1', 'repeat=1', 'stop=1'):
            self.request(query)
        self.assertEqual(self.log.read_text().splitlines(), ['mpdvolplay 2 50', 'mpdrepeat 50', 'mpdstop 50'])
        self.assertEqual(self.file.read_bytes(), old)

    def test_concurrent_distinct_outputs(self):
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            list(pool.map(self.request, ['id=2&v%02d=%d' % (i, i) for i in range(1,11)]))
        self.assertEqual(self.file.read_text().splitlines()[14:24], [str(i) for i in range(1,11)])


if __name__ == '__main__':
    unittest.main()
