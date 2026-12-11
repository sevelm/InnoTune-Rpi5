#!/usr/bin/env python3
"""Run the real backup PHP endpoints with a fresh CGI session and disposable boards."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from urllib.parse import unquote
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'rootfs/var/www/InnoControl/scripts'
HELPER = ROOT / 'rootfs/var/www/innotune_backup.py'
PHP = os.environ.get('INNOTUNE_TEST_PHP_CGI') or shutil.which('php-cgi')
TRACK = 'Soundfiles/Toene/fixture.mp3'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


@unittest.skipUnless(PHP, 'php-cgi required')
class BackupHTTP(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name).resolve()
        self.session = uuid.uuid4().hex
        self.client = self.work / 'sessions'
        self.client.mkdir(mode=0o700)
        write(self.client / ('sess_' + self.session), b'logged_in|b:1;')
        self.old = self.work / 'source'
        self.new = self.work / 'target'
        self.preset = ('Gong\n90\n' + '20\n' * 10).encode('ascii')
        for root, model in ((self.old, 'ASUS Tinker Board'), (self.new, 'Raspberry Pi 5 Model B')):
            for d in ('media', 'opt/innotune/settings', 'var/lib/mpd/playlists',
                      'etc/udev/rules.d', 'run', 'tmp', 'var/lib/innotune'):
                (root / d).mkdir(parents=True, exist_ok=True)
            write(root / 'proc/device-tree/model', model.encode())
            write(root / 'etc/mpd.conf', b'music_directory "/media"\n'
                  b'playlist_directory "/var/lib/mpd/playlists"\n')
            write(root / 'opt/innotune/settings/mpdvolplay.txt', self.preset)
        write(self.old / 'var/lib/mpd/playlists/Gong.m3u', (TRACK + '\n').encode())
        self.target = self.new / 'opt/innotune/settings/mpdvolplay.txt'
        write(self.target, b'initial target')
        self.shim = self.work / 'fixed-test-action.py'
        # Fixed test paths are embedded in the shim. No HTTP parameter can choose a root.
        self.shim.write_text(
            '#!' + sys.executable + '\n'
            'import importlib.util, json, sys\n'
            'from pathlib import Path\n'
            's = importlib.util.spec_from_file_location("backup", ' + repr(str(HELPER)) + ')\n'
            'b = importlib.util.module_from_spec(s)\ns.loader.exec_module(b)\n'
            'if sys.argv[1:] == ["store_settings"]:\n'
            '    b.export_backup(Path(' + repr(str(self.old)) + '), sys.stdout.buffer)\n'
            'elif len(sys.argv) == 3 and sys.argv[1] == "restore_settings":\n'
            '    ports = Path(' + repr(str(self.work / 'ports.json')) + ')\n'
            '    if ports.exists(): b.usb_snapshot = lambda root: (json.loads(ports.read_text()), None)\n'
            '    result = b.restore_backup(Path(' + repr(str(self.new)) + '), sys.stdin.buffer, b.restore_decision(sys.argv[2]))\n'
            '    print(json.dumps(result))\n'
            'else:\n    raise SystemExit(2)\n')
        for script in ('upload.php', 'download.php'):
            code = (SCRIPTS / script).read_text(encoding='utf-8')
            fixed = '/usr/bin/sudo -n /var/www/sudoscript.sh '
            self.assertEqual(code.count(fixed), 1)
            for path in (sys.executable, str(self.shim)):
                self.assertTrue(all(c.isalnum() or c in '/_.-' for c in path))
            code = code.replace(fixed, sys.executable + ' -I ' + str(self.shim) + ' ')
            self.assertNotIn('/var/www/sudoscript.sh store_settings', code)
            self.assertNotIn('/var/www/sudoscript.sh restore_settings', code)
            (self.work / script).write_text(code, encoding='utf-8')

    def request(self, script, query, data=None, mime='', logged=True, large_multipart=False, headers=None):
        limit = '20M' if large_multipart else '8M'
        args = [PHP, '-d', 'cgi.force_redirect=0', '-d', 'display_errors=0',
                '-d', 'disable_functions=exec,shell_exec,system,passthru,popen',
                '-d', 'log_errors=1', '-d', 'error_log=/dev/stderr',
                '-d', 'session.name=PHPSESSID', '-d', 'session.save_handler=files',
                '-d', 'session.serialize_handler=php', '-d', 'session.gc_probability=0',
                '-d', 'session.save_path=' + str(self.client),
                '-d', 'upload_tmp_dir=' + str(self.work), '-d', 'post_max_size=' + limit,
                '-d', 'upload_max_filesize=' + limit]
        env = dict(os.environ, REDIRECT_STATUS='200', REQUEST_METHOD='POST' if data is not None else 'GET',
                   GATEWAY_INTERFACE='CGI/1.1', SERVER_PROTOCOL='HTTP/1.1',
                   DOCUMENT_ROOT=str(self.work), SCRIPT_FILENAME=str(self.work / script),
                   SCRIPT_NAME='/' + script, QUERY_STRING=query, SERVER_ADDR='127.0.0.1',
                   TMPDIR=str(self.work), HTTP_COOKIE='PHPSESSID=' + self.session if logged else '')
        if headers:
            env.update(headers)
        if data is not None:
            env.update(CONTENT_TYPE=mime, CONTENT_LENGTH=str(len(data)))
        proc = subprocess.Popen(args, cwd=str(self.work), env=env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        response, errors = proc.communicate(data)
        self.assertEqual(proc.returncode, 0, errors.decode('utf-8', 'replace'))
        header, separator, body = response.partition(b'\r\n\r\n')
        self.assertTrue(separator, 'Missing CGI response headers')
        headers = {}
        for line in header.decode('latin1').splitlines():
            key, value = line.split(':', 1)
            headers[key.lower()] = value.strip()
        status = int(headers.get('status', '200 OK').split()[0])
        return status, headers, body

    def test_export_and_both_upload_transports(self):
        audio = os.urandom(8 * 1024 * 1024 + 128)
        write(self.old / 'media' / TRACK, audio)
        status, headers, archive = self.request('download.php', 'file=settings')
        self.assertEqual(status, 200)
        self.assertEqual(headers['content-type'], 'application/zip')
        self.assertEqual(headers['content-disposition'], 'attachment; filename="settings.zip"')
        self.assertEqual(int(headers['content-length']), len(archive))
        self.assertGreater(len(archive), 8 * 1024 * 1024)
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.read('mpdvolplay.txt'), self.preset)

        # The raw browser request must work even when multipart/form-data is limited to 8 MiB.
        status, _, text = self.request('upload.php', 'settings_upload', archive, 'application/zip')
        self.assertEqual(status, 200, text)
        self.assertIn(b'wiederhergestellt', text)
        self.assertEqual(self.target.read_bytes(), self.preset)
        self.assertEqual(digest((self.new / 'media' / TRACK).read_bytes()), digest(audio))
        self.assertEqual((self.new / 'var/lib/mpd/playlists/Gong.m3u').read_bytes(),
                         (TRACK + '\n').encode())

        write(self.target, b'reset fixture')
        (self.new / 'media' / TRACK).unlink()
        boundary = 'innotune-' + uuid.uuid4().hex
        multipart = ('--' + boundary + '\r\nContent-Disposition: form-data; name="settings_upload"'
                     '\r\n\r\nWiederherstellen\r\n--' + boundary +
                     '\r\nContent-Disposition: form-data; name="userfile"; filename="settings.zip"'
                     '\r\nContent-Type: application/zip\r\n\r\n').encode()
        multipart += archive + ('\r\n--' + boundary + '--\r\n').encode()
        status, hdr, _ = self.request('upload.php', 'settings_upload', multipart,
                                      'multipart/form-data; boundary=' + boundary, large_multipart=True)
        self.assertEqual(status, 303)
        self.assertIn('wiederhergestellt', unquote(hdr['location']))
        self.assertEqual(self.target.read_bytes(), self.preset)
        self.assertEqual(digest((self.new / 'media' / TRACK).read_bytes()), digest(audio))

    def test_browser_json_and_invalid_choice_header(self):
        write(self.old / 'media' / TRACK, b'fixture')
        _, _, archive = self.request('download.php', 'file=settings')
        headers = {'HTTP_ACCEPT': 'application/json', 'HTTP_X_INNOTUNE_MAPPING': 'invalid json'}
        status, _, text = self.request('upload.php', 'settings_upload', archive, 'application/zip', headers=headers)
        self.assertEqual(status, 400, text)
        self.assertIn('USB-Zuordnung', json.loads(text)['message'])
        self.assertEqual(self.target.read_bytes(), b'initial target')
        del headers['HTTP_X_INNOTUNE_MAPPING']
        status, response, text = self.request('upload.php', 'settings_upload', archive, 'application/zip', headers=headers)
        self.assertEqual(status, 200, text)
        self.assertTrue(response['content-type'].startswith('application/json'))
        self.assertIn('wiederhergestellt', json.loads(text)['message'])
        self.assertEqual(self.target.read_bytes(), self.preset)

    def test_browser_pauses_for_usb_choice_and_reuses_uploaded_file(self):
        prefix = '/devices/platform/ff540000.usb/usb1/1-1'
        ports = ['sndc01;' + prefix + '/1-1.2/1-1.2:1.0/sound/card',
                 'sndc04;' + prefix + '/1-1.3/1-1.3:1.0/sound/card']
        settings = self.old / 'opt/innotune/settings'
        for name in ('mapping.txt', 'mapping_current.txt'):
            write(settings / name, ('\n'.join(ports) + '\n').encode())
        write(settings / 'settings_player/dev01.txt', b'1\nRoom A\n')
        write(settings / 'settings_player/dev04.txt', b'1\nRoom B\n')
        write(self.old / 'media' / TRACK, b'fixture')
        new_port = '/devices/platform/axi/usb2/2-4/2-4.7/2-4.7:1.0/sound/card'
        write(self.work / 'ports.json', json.dumps([new_port]).encode())
        _, _, archive = self.request('download.php', 'file=settings')
        headers = {'HTTP_ACCEPT': 'application/json'}
        status, _, text = self.request('upload.php', 'settings_upload', archive, 'application/zip', headers=headers)
        self.assertEqual(status, 200, text)
        plan = json.loads(text)
        self.assertEqual(plan['state'], 'needs_mapping')
        self.assertEqual(len(plan['ports']), 1)
        self.assertEqual(self.target.read_bytes(), b'initial target')
        port = plan['ports'][0]
        self.assertIn('04', port['zones'])
        headers['HTTP_X_INNOTUNE_MAPPING'] = json.dumps({'token': plan['token'], 'choices': {port['id']: '04'}})
        status, _, text = self.request('upload.php', 'settings_upload', archive, 'application/zip', headers=headers)
        self.assertEqual(status, 200, text)
        self.assertIn('1 von 1 Amp zugeordnet (04)', json.loads(text)['message'])
        self.assertEqual(self.target.read_bytes(), self.preset)
        current = (self.new / 'opt/innotune/settings/mapping_current.txt').read_text()
        self.assertIn('sndc04;' + new_port, current)

    def test_denied_and_invalid_requests_preserve_target(self):
        status, _, _ = self.request('download.php', 'file=settings', logged=False)
        self.assertEqual(status, 403)
        for logged, expected in ((False, 403), (True, 422)):
            status, _, msg = self.request('upload.php', 'settings_upload',
                                          b'not a ZIP file', 'application/zip', logged)
            self.assertEqual(status, expected)
            self.assertNotIn(b'wiederhergestellt', msg)
            self.assertEqual(self.target.read_bytes(), b'initial target')


if __name__ == '__main__':
    unittest.main()
