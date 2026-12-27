"""Exercise both public Loxone routes with private settings and no audio hardware."""
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import unittest

WWW = Path(__file__).resolve().parents[1] / 'rootfs/var/www'
RUN = r'''
parse_str($argv[1], $_GET);
http_response_code(200);
register_shutdown_function(function() {echo "\nHTTP ".http_response_code();});
require $argv[2];
'''


@unittest.skipUnless(shutil.which('php'), 'requires php-cli')
class VirtualOutputs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = t = Path(tmp.name)
        for card, mode in [('01', '1'), ('05', '2'), ('07', '2'), ('10', '0')]:
            (t / f'dev{card}.txt').write_text(mode + '\n')
            if card != '07':
                (t / ('sndc' + card)).mkdir()
        self.log = t / 'calls'
        self.log.touch()
        player = t / 'dispatch'
        player.write_text('#!/bin/sh\necho "$*" >> ' + str(self.log) +
                          '\n[ ! -f ' + str(t / 'error') + ' ]\n')
        player.chmod(0o700)
        for f in ('InnoControl/api/helper.php', 'InnoControl/api/mpdvol.php',
                  'InnoControl/phpcontrol/linein.php', 'InnoControl/phpcontrol/mpdvol.php',
                  'phpcontrol/linein.php', 'phpcontrol/mpdvol.php'):
            path = t / f
            path.parent.mkdir(exist_ok=True, parents=True)
            data = (WWW / f).read_text().replace('/opt/innotune/settings/settings_player/', str(t) + '/')
            data = data.replace('/proc/asound/', str(t) + '/').replace('/opt/innotune/settings/', str(t) + '/')
            path.write_text(data.replace('sudo -n /var/www/sudoscript.sh ', str(player) + ' '))
        self.presets = t / 'mpdvolplay.txt'
        self.presets.write_text(('tone\n' + '0\n' * 11) * 2)

    def call(self, endpoint, query, expected, code=200):
        self.log.write_text('')
        p = sp.run(['php', '-r', RUN, query, self.root / endpoint], check=True,
                   timeout=3, capture_output=True, text=True)
        self.assertEqual(p.stderr, '')
        self.assertTrue(p.stdout.endswith('HTTP ' + str(code)), p.stdout)
        self.assertEqual(self.log.read_text().splitlines(), expected)

    def line(self, query, expected, code=200):
        self.call('InnoControl/api/helper.php', 'setlinein&' + query, expected, code)
        for base in ('InnoControl/', ''):
            self.call(base + 'phpcontrol/linein.php', query, expected, code)

    def test_normal(self):
        self.line('card_out=01&volume=0', ['set_vol 01 LineIn 0'])
        self.line('card_out=1&card_in=5&volume=10', ['set_vol 01 LineIn 10', 'set_linein 01 05 1'])
        self.line('card_out=01&card_in=01', ['set_linein 01 01 1'])
        self.line('card_out=01', ['set_linein 01'])

    def test_split(self):
        self.line('card_out=05&volume=100', ['set_vol 05 LineIn 100'])
        for side in ['li', 're']:
            self.line('card_out=05&card_in=01&volume=12.5&mode=' + side,
                      [f'set_vol 05 LineIn{side} 12.5', f'set_linein 05 01 2 {side}'])
            self.line('card_out=05' + side + '&volume=30', [f'set_vol 05 LineIn{side} 30'])
            self.line('card_out=05' + side, ['set_linein 05' + side])

    def test_unavailable_or_invalid(self):
        for q in ['07&volume=10', '10&volume=10', '05&card_in=07&volume=50']:
            self.line('card_out=' + q, [], 503)
        for q in ['05&volume=101', '01&mode=li&volume=10', '01&volume=', '05li&mode=re',
                  '01&volume[]=1', '00', '05&card_in=11', '05&mode=bad']:
            self.line('card_out=' + q, [], 400)

    def test_backend_error(self):
        (self.root / 'error').touch()
        self.line('card_out=01&card_in=05&volume=10', ['set_vol 01 LineIn 10'], 503)
        self.line('card_out=01', ['set_linein 01'], 503)

    def test_legacy_mpd(self):
        for base in ('InnoControl/', ''):
            url = base + 'phpcontrol/mpdvol.php'
            self.call(url, 'playlist_id=2&vol_play01=10&vol_play05=0/25&vol_sqair=7&play=1', ['mpdvolplay 2'])
            self.assertEqual(self.presets.read_text().splitlines()[13:19], ['7', '10', '0', '0', '0', '0/25'])
            self.call(url, 'playlist_id=2&vol_play01=0&play=', [])
            self.assertEqual(self.presets.read_text().splitlines()[14], '0')
            self.call(url, 'stop=1&repeat=1', ['mpdstop', 'mpdrepeat'])
            self.call(url, 'playlist_id=2&vol_play10=102&play=1', [], 400)


if __name__ == '__main__':
    unittest.main()
