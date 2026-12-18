"""Run KNX command dispatch against a local LMS/HTTP double, without a KNX interface."""
import os
from pathlib import Path
import shutil
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
import unittest


LISTENER = Path(__file__).resolve().parents[1] / 'rootfs/var/www/knxlistener.sh'
BASH = os.environ.get('BASH_EXECUTABLE') or shutil.which('bash') or 'bash'
STEREO = '00:00:00:00:00:06'
LEFT = '00:00:00:00:01:05'
RIGHT = '00:00:00:00:02:05'


def telegram(address, value='01', operation='Write'):
    return f'{operation} from 3.5.7 to {address}: {value}\n'


class LMSConnection(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(2)
        incoming = self.rfile.readline()
        if not incoming:
            return
        command = incoming.decode().rstrip('\r\n')
        root = self.server.fixture
        with (root / 'calls').open('a') as log:
            print(command, file=log)
        mac, _, args = command.partition(' ')
        encoded = mac.replace(':', '%3A')
        modefile = root / ('mode-' + mac.replace(':', '-'))
        if args == 'mode ?':
            mode = modefile.read_text().strip() if modefile.exists() else 'stop'
            reply = f'{encoded} mode {mode}'
        elif args.startswith('playlist play '):
            # Real LMS resolves playlist play asynchronously. An early exit closes the session.
            self.request.settimeout(.075)
            try:
                early = self.rfile.read1(128)
            except (TimeoutError, socket.timeout):
                early = None
            if early is not None:
                (root / 'early-close').write_bytes(early)
                return
            if (root / 'failed').exists():
                return
            if (root / 'silent').exists():
                self.request.settimeout(7)
                self.request.recv(1)
                return
            if (root / 'other-player').exists():
                encoded = '00%3A00%3A00%3A00%3A00%3A99'
            if (root / 'rejected').exists():
                reply = 'exit'
            else:
                reply = f'{encoded} {args}'
                modefile.write_text('play')
        else:
            if args == 'power 0':
                modefile.write_text('stop')
            reply = f'{encoded} {args}'
        self.wfile.write((reply + '\r\n').encode())


class ListenerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / 'settings').mkdir()
        (self.root / 'bin').mkdir()
        server = socketserver.TCPServer(('127.0.0.1', 0), LMSConnection)
        server.fixture = self.root
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .025}, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        script = LISTENER.read_text(encoding='utf-8')
        for original, fixture in {
            '/dev/tcp/127.0.0.1/9090': f'/dev/tcp/127.0.0.1/{server.server_address[1]}',
            '/opt/innotune/settings': './settings',
            '/var/www/InnoControl/api/voltrigger.sh': './bin/voltrigger',
            '/var/www/knxhexconverter.sh': './bin/hexconverter',
            '/var/log/knxlistener': './knx.log',
            '/run/innotune-knx-last-telegram': './marker',
        }.items():
            script = script.replace(original, fixture)
        self.assertNotIn('/dev/tcp/127.0.0.1/9090', script)
        self.write('listener', script)
        self.mock('systemctl', 'true\n')
        self.mock('curl', 'IFS="|"\nprintf "%s\\n" "$*" >> curlcalls\n')
        self.mock('hexconverter', '[[ "$1" == 0102 ]] && echo 13\n')
        self.mock('voltrigger', r'''trap 'echo "$1 $2 stop" >> ramps; exit 0' TERM
echo "$1 $2 start" >> ramps
for ((i=0;i<100;i++)); do sleep .05; done
echo "$1 $2 expired" >> ramps
''')
        self.write('settings/knxcmd.txt', f'''13/5/40|0|http://wrong|http://wrong|false|1|0
3/5/40|2|1|{STEREO}|6|0
3/5/41|2|2|{STEREO}|6|0
3/5/42|2|1|{LEFT}|5|1
3/5/43|2|2|{LEFT}|5|1
3/5/44|2|1|{RIGHT}|5|2
3/5/45|2|2|{RIGHT}|5|2
4/0/1|0|{STEREO} play|{STEREO} stop|true|6|0
4/0/3|0|{STEREO} display 80%25|{STEREO} pause 1|false|6|0
4/0/4|0|http://example.test/1%20a|http://example.test/2|false|6|0
4/0/5|1|{STEREO} mixer volume <v>
''')
        self.write('settings/knxradios.txt', '|1|First|http://test/one\n'
                   '|3|Two & Tea|https://test/with%20escapes?a=1&b=2\n|7|Last|https://test/three')
        self.write('settings/knxcurrentradio05.txt', '3')
        for tool in ('date', 'grep', 'sleep'):
            (self.root / 'bin' / tool).symlink_to('/usr/bin/' + tool)
        self.launch = [BASH, '-c', 'export PATH=./bin; exec "$1" listener', '_', BASH]

    def write(self, name, data):
        (self.root / name).write_bytes(data.encode('utf-8'))

    def mock(self, name, body):
        self.write('bin/' + name, '#!/bin/bash\n' + body)
        (self.root / 'bin' / name).chmod(0o755)

    def lines(self, name):
        path = self.root / name
        return path.read_text().splitlines() if path.exists() else []

    def dispatch(self, events):
        result = subprocess.run(self.launch, cwd=self.root, input=events.encode(), capture_output=True,
                                timeout=15, check=True)
        self.assertEqual(result.stderr, b'')

    def wait_lines(self, filename, count):
        deadline = time.monotonic() + 4
        while len(self.lines(filename)) < count and time.monotonic() < deadline:
            time.sleep(.025)
        actual = self.lines(filename)
        self.assertEqual(len(actual), count, actual)
        return actual

    def test_stereo_radio_ignores_response_read_and_malformed_data(self):
        self.dispatch(telegram('3/5/40', operation='Response') + 'Read from 3.5.7 to 3/5/40\n'
                      + telegram('3/5/40', 'GG') + telegram('3/5/40') * 2 + telegram('3/5/40', '00'))
        self.assertEqual(self.lines('calls'), [
            f'{STEREO} mode ?', f'{STEREO} playlist play http://test/one', f'{STEREO} mode ?',
            f'{STEREO} playlist play https://test/with%2520escapes?a=1&b=2', f'{STEREO} power 0'])
        self.assertFalse((self.root / 'early-close').exists())
        self.assertEqual(self.lines('settings/knxcurrentradio060.txt'), ['3'])
        self.assertEqual(self.wait_lines('curlcalls', 1), ['--get|--data-urlencode|text=Two & Tea|--data|'
                         'speed=-3&vol_06=30&vol_all=0&vol_back=0&noqueue|http://localhost/api/tts.php'])

    def test_split_players_inherit_legacy_selection_and_wrap_independently(self):
        self.dispatch(telegram('3/5/42') * 2 + telegram('3/5/44'))
        self.assertEqual(self.lines('settings/knxcurrentradio051.txt'), ['7'])
        self.assertEqual(self.lines('settings/knxcurrentradio052.txt'), ['3'])
        self.assertEqual(self.lines('settings/knxcurrentradio05.txt'), ['3'])
        self.dispatch(telegram('3/5/42') + telegram('3/5/44'))
        self.assertEqual(self.lines('settings/knxcurrentradio051.txt'), ['1'])
        self.assertEqual(self.lines('settings/knxcurrentradio052.txt'), ['7'])
        tts = self.wait_lines('curlcalls', 3)
        self.assertTrue(any('&vol_05=30/0&' in call for call in tts))
        self.assertTrue(any('&vol_05=0/30&' in call for call in tts))

    def test_custom_commands_and_both_transport_arguments(self):
        self.dispatch(telegram('4/0/1') + telegram('4/0/3') + telegram('4/0/3', '00')
                      + telegram('4/0/4') + telegram('4/0/4', '00') + telegram('4/0/5', '01 02'))
        self.assertEqual(self.lines('calls'), [f'{STEREO} mode ?', f'{STEREO} playlist play http://test/one',
                         f'{STEREO} display 80%25', f'{STEREO} pause 1', f'{STEREO} mixer volume 13'])
        tts_and_http = self.wait_lines('curlcalls', 3)
        self.assertEqual(sorted(x for x in tts_and_http if x.startswith('--|')),
                         ['--|http://example.test/1%20a', '--|http://example.test/2'])
        self.assertTrue(any('&vol_06=30&' in call for call in tts_and_http))

    def test_no_saved_station_change_on_connection_failure_or_wrong_echo(self):
        self.write('mode-' + STEREO.replace(':', '-'), 'play')
        self.write('settings/knxcurrentradio060.txt', '1')
        for failure in ('failed', 'rejected', 'other-player'):
            with self.subTest(failure=failure):
                self.write(failure, '')
                self.dispatch(telegram('3/5/40'))
                self.assertEqual(self.lines('settings/knxcurrentradio060.txt'), ['1'])
                self.assertEqual(self.lines('curlcalls'), [])
                (self.root / failure).unlink()

    def test_missing_async_reply_times_out_and_next_command_is_processed(self):
        self.write('silent', '')
        started = time.monotonic()
        self.dispatch(telegram('3/5/40') + telegram('3/5/40', '00'))
        self.assertLess(time.monotonic() - started, 7)
        self.assertEqual(self.lines('calls')[-1], f'{STEREO} power 0')
        self.assertFalse((self.root / 'settings/knxcurrentradio060.txt').exists())

    def test_partial_dimming_and_both_stop_codes(self):
        values = ['02', '03', '04', '05', '06', '07', '0A', '0B', '0C', '0D', '0E', '0F',
                  '08', '00', '10', 'FF']
        self.dispatch(''.join(telegram('3/5/43', value) for value in values))
        steps = ['-50', '-25', '-13', '-6', '-3', '-2', '+50', '+25', '+13', '+6', '+3', '+2']
        self.assertEqual(self.lines('calls'), [f'{LEFT} mixer volume {step}' for step in steps])
        self.assertEqual(self.lines('ramps'), [])

    def test_held_ramps_stop_on_release_direction_change_partial_step_and_eof(self):
        with subprocess.Popen(self.launch, cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as listener:
            try:
                for value, count in [('09', 1), ('08', 2), ('01', 3), ('09', 5), ('02', 6),
                                     ('01', 7), ('00', 8), ('09', 9)]:
                    listener.stdin.write(telegram('3/5/43', value).encode())
                    listener.stdin.flush()
                    self.wait_lines('ramps', count)
                _, errors = listener.communicate(timeout=10)
                self.assertEqual(errors, b'')
                self.assertEqual(listener.returncode, 0)
            finally:
                if listener.poll() is None:
                    listener.kill()
                    listener.communicate()
        expected = ['u start', 'u stop', 'd start', 'd stop', 'u start', 'u stop',
                    'd start', 'd stop', 'u start', 'u stop']
        self.assertEqual(self.lines('ramps'), [LEFT + ' ' + ramp for ramp in expected])


if __name__ == '__main__':
    unittest.main()
