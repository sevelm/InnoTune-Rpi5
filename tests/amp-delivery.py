"""Use a disposable rack for the PHP action, USB reset and first device scan."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1] / 'rootfs'
WWW = ROOT / 'var/www'
spec = importlib.util.spec_from_file_location('scan', ROOT / 'usr/local/lib/innotune/show_soundcard.py')
scan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scan)


class Delivery(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.settings = self.root / 'opt/innotune/settings'
        for directory in ('etc/udev/rules.d', 'run/lock', 'sys/class/sound', 'opt/innotune/settings/settings_player'):
            (self.root / directory).mkdir(parents=True)
        self.profiles = [self.settings / f'settings_player/dev{i:02}.txt' for i in range(1, 11)]
        for i, path in enumerate(self.profiles):
            path.write_bytes((['2', '1', '12', '0'][i % 4] + f'\nRoom {i}\n' + '\n' * 12).encode())
        self.targets = [self.settings / name for name in ('mapping.txt', 'mapping_current.txt', 'usb_dev.txt')]
        for directory in (self.settings, self.root / 'etc/udev/rules.d'):
            self.targets.extend(directory / name for name in ('80-usb-audio-id.rules', '90-usb-audio-log-remove.rules'))
        self.targets.append(self.root / 'etc/asound.conf')
        for path in self.targets:
            path.write_text('old rack')
        self.script = self.root / 'reset.sh'
        text = (WWW / 'reset_udevrule.sh').read_text()
        for prefix in ('/opt/', '/etc/', '/run/', '/sys/', '/var/www/'):
            text = text.replace(prefix, str(self.root) + prefix)
        self.script.write_text(text)
        self.script.chmod(0o755)
        self.before = self.contents()

    def contents(self):
        return {p: p.read_bytes() for p in self.profiles + self.targets if p.exists()}

    def reset(self, *args, **kwargs):
        return subprocess.run([self.script, *args], cwd=self.root, timeout=5, capture_output=True, **kwargs)

    def test_delivery_twice_then_two_new_cards(self):
        for _ in range(2):
            result = self.reset('--delivery')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(any(p.exists() for p in self.targets))
            for i, path in enumerate(self.profiles):
                self.assertEqual(path.read_bytes(), (b'1' if i == 0 else b'0') + self.before[path][self.before[path].index(b'\n'):])
        cards = {'/devices/usb1/1-2/sound/card': 'USB', '/devices/usb1/1-1/sound/card': 'USB_1'}
        with patch.object(scan, 'SETTINGS', self.settings), patch.object(scan, 'discover_cards', return_value=cards):
            scan.main(['0'])
        self.assertEqual((self.settings / 'usb_dev.txt').read_text().splitlines(), ['1', '1'] + [''] * 8)
        self.assertEqual(list(scan.read_mapping(self.settings / 'mapping_current.txt').values()), [1, 2])
        self.assertFalse((self.settings / 'mapping.txt').exists())

    def test_missing_profile_keeps_the_rack_intact(self):
        self.profiles[-1].unlink()
        del self.before[self.profiles[-1]]
        self.assertNotEqual(self.reset('--delivery').returncode, 0)
        self.assertEqual(self.contents(), self.before)

    def test_rollback_after_partial_removal(self):
        fail = self.root / 'mv'
        fail.write_text('#!/bin/bash\nfor arg in "$@"; do [[ $arg == */etc/asound.conf ]] && exit 1; done\nexec /bin/mv "$@"\n')
        fail.chmod(0o755)
        result = self.reset('--delivery', env={'PATH': str(self.root) + ':/usr/bin:/bin'})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.contents(), self.before)
        self.assertFalse(list(self.settings.glob('.amp-delivery.*')))

    def test_original_usb_reset_keeps_connected_zones(self):
        stub = self.root / 'var/www/show_soundcard.sh'
        stub.parent.mkdir(parents=True)
        stub.write_text("#!/bin/sh\necho '1;1;;;;;;;;'\n")
        stub.chmod(0o755)
        result = self.reset()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([p.read_text().splitlines()[0] for p in self.profiles], ['2', '1'] + ['0'] * 8)

    @unittest.skipUnless(shutil.which('php-cgi'), 'requires PHP CGI')
    def test_only_confirmed_authenticated_json_post_runs_reset(self):
        api = self.root / 'api.php'
        php = (WWW / 'InnoControl/api/amp_delivery.php').read_text()
        call = '/usr/bin/sudo -n /var/www/sudoscript.sh amp_delivery'
        self.assertEqual(php.count(call), 1)
        api.write_text(php.replace(call, str(self.script) + ' --delivery'))
        (self.root / 'sess_fixture').write_text('logged_in|b:1;')

        def request(method='POST', cookie='PHPSESSID=fixture', body=b'{"confirm":true}', mime='application/json'):
            env = dict(os.environ, REDIRECT_STATUS='200', REQUEST_METHOD=method,
                       SCRIPT_FILENAME=str(api), HTTP_COOKIE=cookie, CONTENT_TYPE=mime, CONTENT_LENGTH=str(len(body)))
            response = subprocess.check_output(['php-cgi', '-d', 'cgi.force_redirect=0', '-d',
                'session.save_path=' + str(self.root), '-d', 'session.name=PHPSESSID'], input=body, env=env)
            return json.loads(response.split(b'\r\n\r\n', 1)[1])['ok']

        self.assertFalse(request(method='GET'))
        self.assertFalse(request(cookie=''))
        self.assertFalse(request(body=b'{"confirm":false}'))
        self.assertFalse(request(mime='text/plain'))
        self.assertEqual(self.contents(), self.before)
        self.assertTrue(request())
        self.assertFalse(any(p.exists() for p in self.targets))


if __name__ == '__main__':
    unittest.main()
