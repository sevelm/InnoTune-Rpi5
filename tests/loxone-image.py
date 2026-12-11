#!/usr/bin/env python3
"""Exercise the Intercom PHP endpoint against a local test Lyrion server."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Thread
import unittest
from urllib.parse import parse_qs, urlsplit


WEB = Path(__file__).resolve().parents[1] / 'rootfs/var/www/InnoControl'
PLAYER = '00:00:00:00:00:01'


class Lyrion(BaseHTTPRequestHandler):
    def reply(self, body, mime, status=200):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if (self.path != '/jsonrpc.js' or payload['method'] != 'slim.request'
                or payload['params'][0] != PLAYER or payload['params'][1][0] != 'status'):
            self.send_error(400)
            return
        result = {'player_connected': self.server.connected, 'mode': self.server.mode,
                  'playlist_loop': [{'title': 'Grüße aus dem Büro', 'artist': 'Testband'}]}
        self.reply(json.dumps({'id': payload.get('id'), 'result': result}).encode(), 'application/json')

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == '/provider/cover.jpg':
            self.reply(self.server.cover, self.server.mime)
            return
        if url.path != '/music/current/cover.jpg' or parse_qs(url.query) != {'player': [PLAYER]}:
            self.send_error(404)
            return
        if self.server.cover_status == 301:
            self.send_response(301)
            self.send_header('Location', '/provider/cover.jpg')
            self.end_headers()
            return
        self.reply(self.server.cover, self.server.mime, self.server.cover_status)

    def log_message(self, *args):
        pass


@unittest.skipUnless(shutil.which('php') and shutil.which('php-cgi'), 'requires PHP CLI and CGI with GD')
class IntercomImage(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root = Path(work.name)
        (root / 'api').mkdir()
        (root / 'images').mkdir()
        for f in ('api/font.ttf', 'images/loxart.jpeg', 'images/loxbackground.jpeg'):
            shutil.copyfile(WEB / f, root / f)
        self.fallback = (root / 'images/loxart.jpeg').read_bytes()
        self.server = HTTPServer(('127.0.0.1', 0), Lyrion)
        thread = Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.server.connected = 1
        self.server.mode = 'play'
        self.server.cover_status = 200
        self.server.cover = b''
        self.server.mime = 'image/jpeg'
        self.script = root / 'api/lox.php'
        source = (WEB / 'api/lox.php').read_text(encoding='utf-8')
        self.assertEqual(source.count('http://127.0.0.1:9000'), 1)
        self.script.write_text(source.replace('http://127.0.0.1:9000',
                               f'http://127.0.0.1:{self.server.server_port}'), encoding='utf-8')

    def image(self, suffix=''):
        env = dict(os.environ, REDIRECT_STATUS='200', REQUEST_METHOD='GET',
                   QUERY_STRING=f'player={PLAYER}{suffix}', SCRIPT_FILENAME=str(self.script),
                   SCRIPT_NAME='/api/lox.php', SERVER_PROTOCOL='HTTP/1.1')
        p = subprocess.run(['php-cgi', '-d', 'cgi.force_redirect=0', '-d', 'display_errors=1'],
                           env=env, cwd=self.script.parent.parent, capture_output=True, check=True, timeout=10)
        headers, body = p.stdout.split(b'\r\n\r\n', 1)
        self.assertRegex(headers.lower(), rb'(?m)^content-type: image/jpeg\r?$')
        self.assertNotRegex(headers.lower(), rb'(?m)^status: [45]')
        self.assertTrue(body.startswith(b'\xff\xd8\xff') and body.endswith(b'\xff\xd9'))
        decode = 'if (!imagecreatefromstring(stream_get_contents(STDIN))) exit(1);'
        subprocess.run(['php', '-r', decode], input=body, check=True, timeout=5)
        return body

    def test_jpeg_and_png_on_repeated_refresh(self):
        for encoder, suffix in [('jpeg', ''), ('png', '&refreshCnt=1')]:
            with self.subTest(encoder=encoder):
                make = ('$im=imagecreatetruecolor(32,32); imagefill($im,0,0,0x20dd44);'
                        f'image{encoder}($im);')
                self.server.cover = subprocess.check_output(['php', '-r', make], timeout=5)
                self.server.mime = 'image/' + encoder
                self.server.cover_status = 301 if encoder == 'jpeg' else 200
                self.server.mode = 'play'
                playing = self.image(suffix)
                self.assertNotEqual(playing, self.fallback)
                self.server.mode = 'pause'
                self.assertNotEqual(self.image(suffix), playing)

    def test_offline_missing_and_unreadable_covers(self):
        for connected, status in [(0, 200), (1, 404), (1, 200)]:
            with self.subTest(connected=connected, cover_status=status):
                self.server.connected = connected
                self.server.cover_status = status
                self.server.cover = b'No cover'
                self.assertEqual(self.image('&refreshCnt=10001'), self.fallback)


if __name__ == '__main__':
    unittest.main()
