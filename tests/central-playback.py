"""Isolated real MPD with null playback. No live ALSA or HTTP dependencies."""
from pathlib import Path
import shutil
import socket
import subprocess as sp
import tempfile
import time
import unittest
import wave

SRC = Path(__file__).resolve().parents[1] / 'image/central-player/mpdvolplay.c'


def wait_for(predicate, seconds=4):
    stop = time.monotonic() + seconds
    while not predicate():
        if time.monotonic() >= stop:
            raise TimeoutError('Timed out waiting for MPD')
        time.sleep(.025)


class Central(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = d = Path(tmp.name)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            cls.port = sock.getsockname()[1]
        text = SRC.read_text()
        text = text[:text.index('// Keep one handle')] + r'''
static bool setup(void) {
    FILE *f = fopen("levels", "w");
    fprintf(f, "%d %d %d %d", background, levels[0][0], levels[4][1], levels[4][2]);
    fclose(f);
    return true;
}
static void fade(bool down) {
    FILE *f = fopen("fade", "a");
    fprintf(f, "%s\n", down ? "down" : "restored");
    fclose(f);
}
static void close_mixers(void) {}
''' + text[text.index('static bool playlist_exists'):]
        text = text.replace('/opt/innotune/settings/mpdvolplay.txt', 'presets').replace(
            '/run/innotune-mpdvolplay.lock', 'lock').replace('#define PORT 6600', f'#define PORT {cls.port}')
        assert '/proc/asound' not in text and '6600' not in text
        (d / 'test.c').write_text(text)
        sp.run(['cc', '-O2', '-Wall', '-Werror', 'test.c', '-o', 'test', '-lmpdclient'], cwd=d, check=True)
        with wave.open(str(d/'silent.wav'), 'wb') as audio:
            audio.setparams((2, 2, 44100, 0, 'NONE', ''))
            audio.writeframes(bytes(44100*4*3))
        (d / 'tone.m3u').write_text('silent.wav\n')
        (d / 'mpd.conf').write_text(f'''music_directory "{d}"
playlist_directory "{d}"
db_file "{d}/db"
log_file "{d}/log"
bind_to_address "127.0.0.1"
port "{cls.port}"
audio_output {{
    type "null"
    name "silent test"
    sync "yes"
}}
''')
        player = sp.Popen(['mpd', '--no-daemon', d / 'mpd.conf'], cwd=d, stderr=sp.DEVNULL)
        cls.addClassCleanup(player.wait, 4)
        cls.addClassCleanup(player.terminate)
        wait_for(lambda: (d/'db').is_file())
        cls.mpc('--wait', 'update')

    @classmethod
    def mpc(cls, *args):
        return sp.check_output(['mpc', '-h', '127.0.0.1', '-p', str(cls.port), *args], text=True)

    def setUp(self):
        self.mpc('clear')
        self.presets = self.root / 'presets'
        self.presets.write_text(('tone\n25\n10\n0\n0\n0\n0/27\n' + '0\n'*5) * 2)
        self.fade = self.root / 'fade'
        self.fade.write_text('')

    def request(self, number, rc):
        p = sp.run(['./test', str(number)], cwd=self.root, timeout=1.8, capture_output=True)
        self.assertEqual(p.returncode, rc, p.stderr)

    def test_return_after_start_and_restore_at_end(self):
        self.request(2, 0)
        self.assertEqual((self.root/'levels').read_text(), '25 10 0 27')
        self.assertIn('[playing]', self.mpc('status'))
        self.assertEqual(self.fade.read_text(), 'down\n')
        wait_for(lambda: self.fade.read_text() == 'down\nrestored\n', 5)

    def test_stop_restores_background(self):
        self.request(1, 0)
        self.mpc('stop')
        wait_for(lambda: self.fade.read_text() == 'down\nrestored\n', 1)

    def test_bad_playlist_preserves_queue(self):
        self.mpc('add', 'silent.wav')
        self.presets.write_text(self.presets.read_text().replace('tone', 'missing'))
        self.request(2, 1)
        self.request(3, 1)
        self.request(-1, 2)
        self.assertEqual(self.fade.read_text(), '')
        self.assertIn('silent.wav', self.mpc('-f', '%file%', 'playlist'))


if __name__ == '__main__':
    unittest.main()
