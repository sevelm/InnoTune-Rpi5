"""Network settings and diagnostics without modifying a host or using the network."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

WWW = Path(__file__).resolve().parents[1] / 'rootfs/var/www'
sys.path.insert(0, str(WWW))
import network_check as check
if sys.platform == 'linux':
    import innotune_network as net


def reply(output, status=0):
    return subprocess.CompletedProcess([], status, stdout=output)


class Measurement(unittest.TestCase):
    def test_partial_loss_and_timing(self):
        data = '10 packets transmitted, 3 received, +1 errors, 70% packet loss, time 5770ms\n'
        data += 'rtt min/avg/max/mdev = 0.399/0.416/0.457/0.028 ms'
        with patch.object(check, 'run', return_value=reply(data, 1)) as stub:
            result = check.ping('192.0.2.1')
        self.assertEqual(result, dict(state='loss', target='192.0.2.1', sent=10,
                                     received=3, loss=70, avg=0.42))
        args, timeout = stub.call_args.args
        self.assertEqual(args[-1], '192.0.2.1')
        self.assertIn('-n', args)
        self.assertEqual(args[args.index('-c') + 1], '10')
        self.assertNotIn('-w', args)
        self.assertLessEqual(timeout, 7)

    def test_unavailable_is_distinct_from_no_replies(self):
        with patch.object(check, 'run', return_value=reply('10 packets transmitted, 0 received', 1)):
            self.assertEqual(check.ping(check.INTERNET)['loss'], 100)
        with patch.object(check, 'run', return_value=reply('not a summary', 2)):
            self.assertEqual(check.ping(check.INTERNET)['state'], 'error')
        with patch.object(check, 'run', side_effect=FileNotFoundError):
            self.assertEqual(check.resolve()['state'], 'error')
            self.assertEqual(check.ping(check.INTERNET)['state'], 'error')
        with patch.object(check, 'run', side_effect=subprocess.TimeoutExpired([], 2)):
            self.assertEqual(check.resolve()['state'], 'timeout')
            self.assertEqual(check.ping(check.INTERNET)['state'], 'timeout')

    def test_only_active_route_and_fixed_targets(self):
        def fake(args, timeout):
            if args[0].endswith('/ip'):
                return reply('[{"dev":"wlan0","gateway":"192.0.2.1"}]')
            if args[0].endswith('/getent'):
                self.assertEqual(args[-1], check.HOST)
                return reply('', 2)
            self.assertIn(args[-1], ('192.0.2.1', check.INTERNET))
            return reply('10 packets transmitted, 10 received')
        with patch.object(check, 'run', side_effect=fake):
            output = check.measure()
        self.assertEqual(output['interface'], 'wlan0')
        self.assertEqual(output['router']['target'], '192.0.2.1')
        self.assertEqual(output['internet']['loss'], 0)
        self.assertEqual(output['dns']['state'], 'failed')
        with patch.object(check, 'run', return_value=reply('[]')) as stub:
            self.assertEqual(check.route(), ('', ''))
            self.assertEqual(check.ping('')['state'], 'no_gateway')
            stub.assert_called_once()


@unittest.skipUnless(sys.platform == 'linux', 'Pi network helper uses fcntl')
class DnsSettings(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(net, 'settings', self.root))
        (self.root / 'wlan.txt').write_text('0\n')
        (self.root / 'sys/class/net/eth0').mkdir(parents=True)
        (self.root / 'sys/class/net/eth0/address').write_text('02:00:00:00:00:01\n')
        self.enterContext(patch.object(net, 'Path', lambda path: self.root / str(path).lstrip('/')))
        self.enterContext(patch.object(net, 'device_ip', return_value=('192.0.2.17', '255.255.255.0')))
        self.enterContext(patch.object(net, 'ethernet_connection', return_value='test'))
        self.enterContext(patch.object(net.subprocess, 'check_output', return_value='[]'))
        self.file = self.root / 'network.txt'

    def show(self, raw):
        buf = StringIO()
        with patch.object(net, 'nm', side_effect=['manual', raw]), redirect_stdout(buf):
            net.show('json')
        return json.loads(buf.getvalue())

    def test_show_save_reload(self):
        for raw, expected in [
                ('', ['', '']), ('192.0.2.1', ['192.0.2.1', '']),
                ('192.0.2.1 | 8.8.8.8', ['192.0.2.1', '8.8.8.8']),
                ('192.0.2.1\n8.8.8.8', ['192.0.2.1', '8.8.8.8'])]:
            with self.subTest(raw=raw):
                result = self.show(raw)
                self.assertEqual([result['dns1'], result['dns2']], expected)
                self.assertEqual(self.file.read_text().splitlines()[5:7], expected)
                with patch.object(net, 'nm') as nm, patch.object(net.subprocess, 'run'), redirect_stdout(StringIO()):
                    net.apply()
                saved = nm.call_args.args[-1]
                self.assertEqual(saved, ' '.join(expected).strip())
                self.assertEqual(self.show(' | '.join(saved.split())), result)

    def test_failed_or_repeated_read_does_not_replace_snapshot(self):
        self.show('192.0.2.1')
        with patch.object(Path, 'write_text', side_effect=AssertionError):
            self.show('192.0.2.1')
            with self.assertRaises(RuntimeError):
                self.show(RuntimeError('NetworkManager offline'))


if __name__ == '__main__':
    unittest.main()
