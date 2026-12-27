#!/usr/bin/env python3
"""Offline TTS integration test. Isolated MPD, null audio, dummy mixers and local HTTP/CLI."""
import http.server
import pathlib
import socket
import socketserver
import subprocess as sp
import tempfile
import threading
import time
import urllib.parse
import unittest

Path = pathlib.Path
here = Path(__file__).resolve().parent
src = here.parent / "rootfs/var/www"
if not (src / "src/ttsvolplay.c").exists():
    src = here


class Speech(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = urllib.parse.parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode())
        self.server.requests.append(data)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.server.audio)


class Player(socketserver.StreamRequestHandler):
    def handle(self):
        query = self.rfile.readline()
        self.wfile.write(query if query.startswith(b'00:00:00:00:00:04 ') else query.replace(b'?', b'30'))


def start(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


def wait_for(predicate, seconds=5):
    end = time.monotonic() + seconds
    while not predicate():
        if time.monotonic() >= end:
            raise TimeoutError('test player did not reach expected state')
        time.sleep(0.03)


class Announcements(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = d = Path(tmp.name)
        cls.cache = d / 'Soundfiles/tts'
        cls.cache.mkdir(parents=True)
        for name, length in [('short', 0.45), ('long', 3), ('wav', 0.3)]:
            sp.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=stereo',
                    '-t', str(length), '-f', 'wav' if name == 'wav' else 'mp3',
                    cls.cache / f'DE-DE{name}0.mp3'], check=True)
        cls.short = (cls.cache / 'DE-DEshort0.mp3').read_bytes()
        cls.config = d / 'voiceoutputvol.txt'
        (d / 'voicersskey.txt').write_text('local-test')
        cls.http = http.server.HTTPServer(('127.0.0.1', 0), Speech)
        cli = socketserver.TCPServer(('127.0.0.1', 0), Player)
        for server in [cls.http, cli]:
            cls.addClassCleanup(server.server_close)
            cls.addClassCleanup(server.shutdown)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            cls.port = sock.getsockname()[1]

        web = src if src == here else src / 'InnoControl/api'
        native = src if src == here else src / 'src'
        php = (web / 'tts.php').read_text()
        php = (php.replace('/opt/innotune/settings/voiceoutput/', str(d) + '/')
                  .replace('/media/Soundfiles/tts/', str(cls.cache) + '/')
                  .replace('/run/innotune-php/', str(d) + '/')
                  .replace('sudo -n /var/www/sudoscript.sh ', str(d / 'dispatch') + ' ')
                  .replace('https://api.voicerss.org/', f'http://127.0.0.1:{start(cls.http)}/')
                  .replace('127.0.0.1:9090', f'127.0.0.1:{start(cli)}'))
        assert '/var/www/' not in php and 'voicerss.org' not in php and 'sudo ' not in php
        (d / 'tts.php').write_text(php)
        (d / 'run.php').write_text('<?php parse_str($argv[1], $_GET); require "tts.php";')
        (d / 'dispatch').write_text(
            '#!/bin/sh\ncase "$1" in\ntts_master) echo 60;;\nttsvolplay) shift\n'
            'echo "$@" >> calls\nexec ./ttsvolplay "$@";;\n*) exit 1;;\nesac\n')
        (d / 'dispatch').chmod(0o700)
        c = (native / 'ttsvolplay.c').read_text()
        c = c.replace('"/run/innotune-tts"', '"local"').replace('#define MPD_PORT 6600', f'#define MPD_PORT {cls.port}')
        c = c.replace('/opt/innotune/settings/voiceoutput/', str(d)+'/')
        # Exercise channel calculations, fades and restoration without opening ALSA cards.
        c = c[:c.index('static snd_ctl_t *card_for')] + """
static snd_ctl_t *card_for(int i) { return i == 0 ? (snd_ctl_t *)1 : NULL; }
static bool capture(snd_ctl_t *card, const char *base, const char *side, int i, int target, bool duck) {
    if (*side) return false;
    Control *c = &controls[count++];
    c->channels = 2; c->max = 255; c->saved[0] = 217; c->saved[1] = 194;
    c->duck = duck; c->target = target;
    return snd_ctl_elem_value_malloc(&c->value) == 0;
}
static int fake_write(snd_ctl_t *card, snd_ctl_elem_value_t *v) {
    FILE *f = fopen("mix", "a");
    fprintf(f, "%ld %ld\\n", snd_ctl_elem_value_get_integer(v, 0), snd_ctl_elem_value_get_integer(v, 1));
    fclose(f);
    return 0;
}
#define snd_ctl_elem_write fake_write
#define snd_ctl_elem_read(card, v) 0
""" + c[c.index('static int master'): ]
        assert 'snd_ctl_open' not in c and '6600' not in c and '/run/' not in c
        (d / 'test.c').write_text(c)
        sp.run(['cc', '-O2', 'test.c', '-o', 'ttsvolplay', '-lmpdclient', '-lasound'], cwd=d, check=True)
        conf = d / 'mpd.conf'
        conf.write_text(f'''music_directory "{d}"
db_file "{d}/db"
log_file "{d}/mpd.log"
log_level "verbose"
bind_to_address "127.0.0.1"
port "{cls.port}"
audio_output {{
    type "null"
    name "silent test"
    sync "yes"
}}
''')
        daemon = sp.Popen(['mpd', '--no-daemon', conf], cwd=d, stderr=sp.DEVNULL)
        cls.addClassCleanup(daemon.wait, 4)
        cls.addClassCleanup(daemon.terminate)
        wait_for(lambda: (d / 'db').is_file() or daemon.poll() is not None)
        assert daemon.poll() is None, (d / 'mpd.log').read_text()[-500:]
        cls.mpc('--wait', 'update')

    @classmethod
    def mpc(cls, *args):
        return sp.check_output(['mpc', '-h', '127.0.0.1', '-p', str(cls.port), *args], text=True)

    def setUp(self):
        self.http.requests = []
        self.http.audio = self.short
        self.config.write_text('20\n40\nNaN\n' + '0\n' * 8)
        for name in ['calls', 'mix']:
            (self.root / name).write_text('')
        self.mpc('clear')
        self.mpc('repeat', 'off')

    def request(self, text='short', **kw):
        return sp.Popen(['php', 'run.php', urllib.parse.urlencode(dict(text=text, **kw))],
                        cwd=self.root, stdout=sp.PIPE, stderr=sp.STDOUT, text=True)

    def result(self, proc, expected='beendet'):
        out = proc.communicate(timeout=9)[0]
        self.assertEqual(proc.returncode, 0, out)
        self.assertIn(expected, out)
        self.assertNotIn('Warning', out)
        self.assertNotIn('local-test', out)

    def playing(self, name):
        return name in self.mpc('-f', '%file%', 'current')

    def test_existing(self):
        stamp = self.config.stat().st_mtime_ns
        offset = (self.root / 'mpd.log').stat().st_size
        self.result(self.request(vol_01=40))
        self.result(self.request('wav'))
        self.assertEqual(self.config.stat().st_mtime_ns, stamp)
        self.assertFalse(self.http.requests)
        log = (self.root / 'mpd.log').read_bytes()[offset:]
        self.assertNotIn(b'command "update ', log)
        self.assertNotIn(b'command "rescan ', log)
        self.assertEqual((self.root / 'mix').read_text().splitlines()[-1], '217 194')

    def test_cached_no_key_no_index(self):
        key = self.root / 'voicersskey.txt'
        key.unlink()
        (self.cache / 'DE-DEreadable0.mp3').write_bytes(self.short)
        try:
            self.result(self.request('readable'))
            self.assertFalse(self.http.requests)
        finally:
            key.write_text('local-test')

    def test_new(self):
        self.result(self.request('Tür auf', speed=-3, vol_all=0, vol_01='squeeze/0', vol_10='squeeze'))
        self.assertEqual(self.http.requests[0]['src'], ['Tür auf'])
        self.assertEqual(self.http.requests[0]['r'], ['-3'])
        self.assertEqual((self.cache / 'DE-DETuer_auf-3.mp3').read_bytes(), self.short)
        self.assertEqual(self.config.read_text().splitlines(), ['20', '40/0'] + ['0'] * 8 + ['40'])
        self.result(self.request('Tür auf', speed=-3, vol_01='squeeze', vol_02='0/squeeze'))
        self.assertEqual(self.config.read_text().splitlines()[1:3], ['30', '0/40'])
        self.assertEqual(len(self.http.requests), 1)

    def test_individual_levels_and_split_override_all(self):
        self.result(self.request(vol_back=10, vol_all=0, vol_01=10, vol_05='0/27', vol_10='8/0'))
        self.assertEqual(self.config.read_text().splitlines(),
                         ['10', '10', '0', '0', '0', '0/27', '0', '0', '0', '0', '8/0'])
        self.assertIn('10,10,0,0,0,0/27,0,0,0,0,8/0', (self.root / 'calls').read_text())
        self.assertEqual((self.root / 'mix').read_text().splitlines()[-1], '217 194')

    def test_invalid(self):
        for kw in [dict(vol_all=101), dict(vol_back=-1), dict(vol_02='squeeze', mac_02='bad')]:
            self.result(self.request('reject', **kw), 'Laut' if 'mac_02' not in kw else 'Adresse')
        self.assertFalse(self.http.requests)
        self.assertFalse((self.root / 'calls').read_text())

    def test_squeeze_offline(self):
        self.result(self.request(vol_all='squeeze', vol_02=0))
        self.assertEqual(self.config.read_text().splitlines()[1:6], ['30', '0', '30', '0', '30'])

    def test_broken(self):
        path = self.cache / 'DE-DEbroken0.mp3'
        path.write_bytes(b'ID3' + b'X'*1000)
        self.http.audio = b'<html>' + b'x'*1024
        self.result(self.request('broken'), 'ungültig')
        self.assertEqual(path.read_bytes(), b'ID3' + b'X'*1000)
        self.assertFalse((self.root / 'calls').read_text())
        self.http.audio = self.short
        self.result(self.request('broken'))
        self.assertEqual(path.read_bytes(), self.short)
        self.assertFalse(list(self.cache.glob('.speech-*')))

    def test_repeat(self):
        self.mpc('add', 'Soundfiles/tts/DE-DElong0.mp3')
        self.mpc('repeat', 'on')
        self.mpc('play')
        self.result(self.request())
        self.assertIn('repeat: on', self.mpc('status'))
        self.assertTrue(self.playing('long'))
        self.assertNotIn('short', self.mpc('-f', '%file%', 'playlist'))

    def test_user_paused(self):
        self.mpc('add', 'Soundfiles/tts/DE-DElong0.mp3')
        self.mpc('play')
        self.mpc('pause')
        self.result(self.request())
        self.assertIn('[paused]', self.mpc('status'))
        self.assertTrue(self.playing('long'))

    def test_file_name_and_clock(self):
        self.result(self.request('Zone A/B'))
        self.assertTrue(list(self.cache.glob('tts-*.mp3')))
        self.assertEqual(self.http.requests[0]['src'], ['Zone A/B'])
        self.result(self.request('', time=1))
        self.assertRegex(self.http.requests[1]['src'][0], r'^Es ist[0-9]{2}Uhr')

    def test_concurrent_new_recording(self):
        a = self.request('concurrent')
        b = self.request('concurrent')
        self.result(a)
        self.result(b)
        self.assertEqual(len(self.http.requests), 1)

    def test_missing_mpd_track(self):
        p = sp.run(['./ttsvolplay', 'DE-DEnomedia0'], cwd=self.root, timeout=7)
        self.assertEqual(p.returncode, 1)
        self.assertFalse((self.root / 'mix').read_text())

    def test_queue(self):
        a = self.request(vol_01=23)
        wait_for(lambda: self.playing('short'))
        b = self.request(vol_01=35)
        self.result(a)
        self.result(b)
        calls = (self.root / 'calls').read_text().splitlines()
        self.assertEqual(len(calls), 2)
        self.assertIn('20,23,', calls[0])
        self.assertIn('20,35,', calls[1])

    def test_urgent(self):
        a = self.request('long')
        wait_for(lambda: self.playing('long'))
        start = time.monotonic()
        self.result(self.request('short', noqueue=''), 'angefordert')
        self.result(a)
        wait_for(lambda: self.playing('short'))
        self.assertLess(time.monotonic()-start, 2.5)
        wait_for(lambda: not self.playing('short'))
        wait_for(lambda: (self.root / 'mix').read_text().splitlines()[-1] == '217 194')

    def test_termination(self):
        p = sp.Popen(['./ttsvolplay', 'DE-DElong0'], cwd=self.root)
        wait_for(lambda: self.playing('long'))
        p.terminate()
        self.assertEqual(p.wait(timeout=2), 0)
        self.assertFalse(self.playing('long'))
        self.assertEqual((self.root / 'mix').read_text().splitlines()[-1], '217 194')


if __name__ == '__main__':
    unittest.main(verbosity=2)
