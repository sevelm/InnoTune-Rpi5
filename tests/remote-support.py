"""Opt-in state transitions only. No shell, systemd, accounts, or network."""
import base64
import importlib.util
import socket
import ssl
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('remote_support', REPO/'rootfs/usr/local/lib/innotune/remote_support.py')
client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client)


def key(i):
    return base64.b64encode(b'\0\0\0\x0bssh-ed25519\0\0\0\x20' + bytes([i])*32).decode()


class Device(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root = base/'config'
        self.units = base/'units'
        self.units.mkdir()
        self.board = base/'serial'
        self.board.write_bytes(b'1000000012345678\0')
        self.active = set()
        self.calls = []
        self.generated = []
        self.config = dict(user='it42-link',port=22142,relay=key(3),support=key(4))
        self.post = Mock(return_value=(202,None))
        home = base/'home'
        home.mkdir()
        self.accounts = Mock(return_value=SimpleNamespace(pw_uid=home.stat().st_uid))
        mocks = patch.multiple(client, ROOT=self.root, UNITS=self.units, BOARD=self.board,
                               HOME=str(home), post=self.post, system=self.system, run=Mock(),
                               account=self.accounts, safe=Mock(), put=self.put, public=self.public)
        mocks.start()
        self.addCleanup(mocks.stop)

    def put(self, path, text, mode=0o600, *, fixed=False):
        if path.exists():
            if path.read_text(encoding='utf-8') == text:
                return False
            if fixed:
                raise client.Refused('conflict')
        path.write_text(text, encoding='utf-8')
        return True

    def public(self, name):
        path = self.root/name
        if not path.exists():
            self.generated.append(name)
            path.write_text(key(1 if name == 'link' else 2))
        return path.read_text()

    def system(self, *args, check=True):
        self.calls.append(args)
        verb, name = args[0], args[-1]
        if verb in ('enable','start'):
            self.active.add(name)
        elif verb in ('disable','stop'):
            self.active.discard(name)
        on = name in self.active
        return SimpleNamespace(stdout='enabled' if on else 'disabled',returncode=0 if on or
                               verb not in ('is-enabled','is-active') else 1)

    def waiting(self):
        self.assertEqual(client.perform('enable','Raum 1'),0)
        self.assertEqual(self.active, {client.WAIT})
        self.assertTrue((self.root/'pending').is_file())
        self.assertEqual(self.accounts.call_count,0)
        self.assertFalse((self.units/client.MANAGER).exists())
        self.assertFalse((self.units/client.LOCAL).exists())

    def test_wait_approve_repeat_disable_reenable(self):
        self.waiting()
        code = (self.root/'code.txt').read_text()
        self.assertRegex(code, r'^[0-9]{8}$')
        first = self.post.call_args.args
        self.waiting()
        self.assertEqual((self.root/'code.txt').read_text(), code)
        self.assertEqual(self.post.call_args.args, first)
        self.assertEqual(sum(row[0]=='enable' and row[-1]==client.WAIT for row in self.calls),1)
        self.assertEqual(client.perform('poll',None),75)
        self.assertEqual(self.active, {client.WAIT})
        self.post.return_value = (200, self.config)
        self.assertEqual(client.perform('poll',None),0)
        self.assertEqual(self.active, {client.MANAGER})
        self.assertFalse((self.root/'pending').exists())
        self.assertFalse((self.root/'code.txt').exists())
        self.assertIn('127.0.0.1:22142:127.0.0.1:22118 it42-link@', (self.units/client.MANAGER).read_text())
        self.assertIn('127.0.0.1', (self.root/'sshd.conf').read_text(encoding='utf-8'))
        contents = {p.name:p.read_bytes() for p in self.units.iterdir()}
        self.assertEqual(len(contents),3)
        self.assertEqual(client.perform('poll',None),0)
        self.assertEqual(client.perform('enable','Raum 1'),0)
        self.assertEqual(client.perform('rename','Anlage 2'),0)
        self.assertEqual(sum(row[0]=='enable' and row[-1]==client.MANAGER for row in self.calls),1)
        self.post.reset_mock()
        self.assertEqual(client.perform('disable',None),0)
        self.post.assert_not_called()
        self.assertEqual(self.active,set())
        self.assertEqual(client.perform('enable','Anlage 2'),0)
        self.assertEqual(self.active, {client.MANAGER})
        self.assertEqual(self.generated,['host','link'])
        self.assertEqual(contents,{p.name:p.read_bytes() for p in self.units.iterdir()})
        self.assertEqual(self.post.call_args.args[1],first[1])

    def test_cancel_during_outage(self):
        self.waiting()
        self.post.side_effect = TimeoutError()
        self.assertEqual(client.perform('disable', None),0)
        self.assertFalse((self.root/'code.txt').exists())
        self.assertEqual(self.active, set())
        self.assertFalse((self.root/'pending').exists())
        self.assertEqual(client.perform('poll',None),0)
        self.assertFalse((self.units/client.LOCAL).exists())

    def test_reject_copied_sd_and_invalid_config(self):
        self.waiting()
        self.board.write_bytes(b'1000000012345679\0')
        with self.assertRaises(client.Refused):
            client.perform('poll',None)
        with self.assertRaises(client.Refused):
            client.perform('enable','Raum 1')
        for change in (dict(user='it0-link\nExecStart=anything'),dict(port=22),dict(support='bad')):
            with self.assertRaises(client.Refused):
                client.setup(dict(self.config,**change))
        self.accounts.assert_not_called()

    def test_reuse_manually_provisioned_device(self):
        self.root.mkdir()
        for name in (client.LOCAL, client.MANAGER):
            (self.units/name).write_text('existing')
        (self.root/'label.token').write_text('c'*64)
        (self.root/'label.txt').write_text('B')
        self.post.return_value = (204,None)
        with patch.object(Path,'lstat',return_value=SimpleNamespace(st_mode=0o100660,st_uid=0)):
            self.assertEqual(client.perform('enable','B'),0)
        self.accounts.assert_not_called()
        self.assertEqual(self.generated,[])
        self.assertEqual(self.active,{client.MANAGER})
        self.assertEqual((self.units/client.MANAGER).read_text(),'existing')

    def test_no_start_for_invalid_action_or_failed_request(self):
        for action,label in [('rename','A'),('enable',''),('enable','<script>'),('shell','A')]:
            with self.assertRaises(client.Refused):
                client.perform(action,label)
        self.post.side_effect=client.Refused('network')
        with self.assertRaises(client.Refused):
            client.perform('enable','Office')
        self.assertFalse(list(self.units.iterdir()))
        self.assertFalse(self.active)


class Diagnostics(unittest.TestCase):
    def test_journal_is_never_passed_through(self):
        examples = {'Host key verification failed.': 'hostkey',
                    'Permission denied (publickey).': 'ssh_auth',
                    'remote port forwarding failed for listen port 22142': 'forward',
                    'Could not resolve hostname': 'dns', 'Connection timed out':'ssh_timeout',
                    'bind to port 22118 failed':'local_ssh','Broken pipe':'ssh_closed',
                    'Unknown condition':'tunnel'}
        for line, reason in examples.items():
            self.assertEqual(client.tunnel_reason('sample user and secret ' + line), reason)

    def test_network_errors_are_distinct(self):
        for err, expected in [(socket.gaierror(),'dns'),(TimeoutError(),'timeout'),
                              (ssl.SSLCertVerificationError(),'tls'),(ConnectionRefusedError(),'network')]:
            with patch.object(client.http.client,'HTTPSConnection') as conn:
                conn.return_value.request.side_effect = err
                with self.assertRaises(client.Refused) as exc:
                    client.post({},'a'*64)
                self.assertEqual(exc.exception.reason,expected)
                conn.return_value.close.assert_called_once()

    def test_registration_responses(self):
        for http_code, expected in [(403,'board'),(409,'label'),(410,'expired'),(503,'relay'),(404,'answer')]:
            with patch.object(client.http.client,'HTTPSConnection') as conn:
                res = conn.return_value.getresponse.return_value
                res.status, res.read.return_value = http_code,b'untrusted private log'
                with self.assertRaises(client.Refused) as exc:
                    client.post({},'a'*64)
                self.assertEqual(exc.exception.reason,expected)


if __name__ == '__main__':
    unittest.main()
