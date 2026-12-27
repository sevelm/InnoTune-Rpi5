"""Exercise source levels with disposable mixer controls and no sound hardware."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


WWW = Path(__file__).resolve().parents[1] / 'rootfs/var/www'


class Levels(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        for directory in ('settings_player', 'status_vol_equal', 'controls'):
            (self.root / directory).mkdir()
        self.status = self.root / 'status_vol_equal/dev08.txt'
        self.mode = self.root / 'settings_player/dev08.txt'
        self.mode.write_text('1\n')
        self.log = self.root / 'stores'
        self.log.touch()
        for script in ('show_vol_equal.sh', 'set_vol.sh'):
            text = (WWW / script).read_text().replace('/var/www/', './')
            text = text.replace('/opt/innotune/settings', '.').replace('/run/innotune-volume.lock', 'lock')
            self.executable(script, text.replace('/proc/asound/', './mock-asound/'))
        self.executable('amixer', """#!/bin/bash
if [[ $1 == -q ]]; then shift; fi
[[ $1 == -c && $2 == "${CARD:-sndc08}" ]] || exit 1
case "$3" in
    scontents)
        for f in controls/*; do
            echo "Simple mixer control '${f#controls/}',0"
            echo "  Front Left: 0 [0%]"
            echo "  Front Right: 255 [$(<"$f")%] [0.00dB]"
        done ;;
    set)
        [[ -f controls/$4 && $FAIL != "$4" ]] || exit 1
        echo "${5%?}" > "controls/$4" ;;
    *) exit 1 ;;
esac
""")
        self.executable('alsactl', """#!/bin/bash
[[ $1 == store ]] || exit 1
mkdir saving || exit 1
sleep .02
echo store >> stores
rmdir saving
""")
        self.controls('')

    def executable(self, name, text):
        f = self.root / name
        f.write_text(text)
        f.chmod(0o755)

    def controls(self, side):
        for i, player in enumerate(('mpd', 'squeeze', 'airplay', 'LineIn', 'MuteIfMPD')):
            (self.root / 'controls' / f'{player}{side}_08').write_text(str(100 - i * 10))

    def cmd(self, script, *args, **env):
        return subprocess.check_output(['./' + script, '08', *args], cwd=self.root, text=True,
                                       env={'PATH': str(self.root) + ':/usr/bin:/bin', **env}).strip()

    def test_reads_have_no_side_effects(self):
        for card in ('sndc08', '8'):
            self.assertEqual(self.cmd('show_vol_equal.sh', 'all', CARD=card), '100;90;80;70')
        self.assertEqual(self.cmd('show_vol_equal.sh', 'linein'), '70')
        self.assertFalse(self.status.exists())
        self.assertEqual(self.log.read_text(), '')

    def test_change_then_duplicate_and_transient_mute(self):
        self.cmd('set_vol.sh', 'squeeze', '30')
        self.assertEqual(self.status.read_text(), '100\n30\n80\n70\n\n')
        self.cmd('set_vol.sh', 'squeeze', '30')
        self.cmd('set_vol.sh', 'MuteIfMPD', '100')
        self.assertEqual(self.log.read_text(), 'store\n')

    def test_split_pair_and_mute(self):
        self.mode.write_text('2\n')
        for f in (self.root / 'controls').iterdir():
            f.unlink()
        self.controls('li')
        self.controls('re')
        self.cmd('set_vol.sh', 'LineIn', '20')
        self.assertEqual(self.cmd('show_vol_equal.sh', 'all'), '100;90;80;20')
        self.assertEqual((self.root / 'controls/LineInre_08').read_text().strip(), '20')
        self.cmd('set_vol.sh', 'mute', '0')
        self.assertEqual(self.cmd('show_vol_equal.sh', 'all'), '0;0;0;0')
        self.assertEqual(self.log.read_text(), 'store\n' * 2)

    def test_failed_write_does_not_save(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.cmd('set_vol.sh', 'mpd', '30', FAIL='mpd_08')
        self.assertEqual(self.log.read_text(), '')
        self.assertFalse(self.status.exists())

    def test_split_only_requested_side_even_with_old_stereo_controls(self):
        self.mode.write_text('2\n')
        self.controls('li')
        self.controls('re')
        self.cmd('set_vol.sh', 'LineInli', '0')
        self.cmd('set_vol.sh', 'LineInre', '33')
        for side, expected in [('', '70'), ('li', '0'), ('re', '33')]:
            self.assertEqual((self.root / f'controls/LineIn{side}_08').read_text().strip(), expected)

    def test_unplugged_named_card_cannot_redirect_to_numeric_card(self):
        (self.root / 'mock-asound/sndc03').mkdir(parents=True)
        with self.assertRaises(subprocess.CalledProcessError):
            self.cmd('set_vol.sh', 'LineIn', '55', CARD='8')
        self.assertFalse(self.status.exists())

    def test_parallel_saves_are_serialized(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda p: self.cmd('set_vol.sh', p, '10'), ['mpd', 'squeeze', 'airplay', 'LineIn']))
        self.assertEqual(self.status.read_text(), '10\n' * 4 + '\n')
        self.assertEqual(self.log.read_text(), 'store\n' * 4)


if __name__ == '__main__':
    unittest.main()
