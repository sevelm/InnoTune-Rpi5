"""Opt-in state transitions only. No shell, systemd, accounts, or network."""
import base64
import hashlib
import json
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
        self.config = dict(user='it00-link',port=22242,relay=key(4),support=key(3))
        self.post = Mock(return_value=(202,None))
        home = base/'home'
        home.mkdir()
        self.accounts = Mock(return_value=SimpleNamespace(pw_uid=home.stat().st_uid))
        mocks = patch.multiple(client, ROOT=self.root, UNITS=self.units, BOARD=self.board,
                               SUPPORT_PIN=hashlib.sha256(base64.b64decode(key(3))).hexdigest(),
                               post=self.post, system=self.system, run=Mock(),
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
        self.assertFalse((self.root/'admin.pub').exists())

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
        self.assertIn('127.0.0.1:22242:127.0.0.1:22118 it00-link@', (self.units/client.MANAGER).read_text())
        self.assertIn('from="127.0.0.1",restrict,pty ssh-ed25519 '+key(3), (self.root/'admin.pub').read_text())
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
        self.assertFalse((self.root/'admin.pub').exists())
        self.assertEqual(self.active,set())
        self.assertEqual(client.perform('enable','Anlage 2'),0)
        self.assertEqual(self.active, {client.MANAGER})
        self.assertTrue((self.root/'admin.pub').exists())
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

    def test_pilot_cannot_gain_admin_rights(self):
        self.root.mkdir()
        for name in (client.LOCAL, client.MANAGER):
            (self.units/name).write_text('existing')
        (self.root/'label.token').write_text('c'*64)
        (self.root/'label.txt').write_text('B')
        self.post.return_value = (204,None)
        with self.assertRaises(client.Refused):
            client.perform('enable','B')
        self.accounts.assert_not_called()
        self.assertEqual(self.generated,[])
        self.assertEqual(self.active,set())
        self.assertEqual((self.units/client.MANAGER).read_text(),'existing')
        self.assertFalse((self.root/'admin.pub').exists())

    def test_legacy_request_no_automatic_upgrade(self):
        self.waiting()
        pending = self.root/'pending'
        old = json.loads(pending.read_bytes())
        del old['consent']
        pending.write_text(json.dumps(old))
        self.post.reset_mock()
        self.post.return_value = (200, self.config)
        with self.assertRaises(client.Refused) as exc:
            client.perform('poll', None)
        self.assertEqual(exc.exception.reason,'consent')
        self.post.assert_not_called()
        self.assertFalse((self.root/'admin.pub').exists())
        self.assertEqual(self.active, {client.WAIT})

    def test_approved_key_must_match_local_pin(self):
        self.waiting()
        self.post.return_value = (200, dict(self.config, support=key(8)))
        with self.assertRaises(client.Refused) as exc:
            client.perform('poll', None)
        self.assertEqual(exc.exception.reason, 'operator')
        self.assertFalse((self.root/'admin.pub').exists())
        self.accounts.assert_not_called()

    def test_first_start_failure_revokes_key(self):
        self.waiting()
        self.post.return_value = (200, self.config)
        with patch.object(client,'start',side_effect=client.Refused('systemd')):
            with self.assertRaises(client.Refused):
                client.perform('poll', None)
        self.assertFalse((self.root/'admin.pub').exists())

    def test_admin_only_separate_loopback_ssh(self):
        for line in ['ListenAddress 127.0.0.1','AllowUsers root@127.0.0.1','Port 22118',
                     'PermitRootLogin prohibit-password','PasswordAuthentication no',
                     'AuthenticationMethods publickey','DisableForwarding yes',
                     'AuthorizedKeysFile /etc/innotune-support/admin.pub']:
            self.assertIn(line, client.DAEMON.splitlines())
        self.assertIn('ConditionPathExists=/etc/innotune-support/admin.pub',client.LOCAL_UNIT)
        self.assertIn('KillMode=control-group', client.LOCAL_UNIT)
        self.assertIn('NoNewPrivileges=yes',client.LINK_UNIT)
        self.assertEqual(client.LINK,'innotune-link')

    def test_upgrade_exact_old_files_only_after_reconnecting(self):
        self.waiting()
        self.post.return_value = (200,self.config)
        daemon = self.root/'sshd.conf'
        unit = self.units/client.LOCAL
        daemon.write_bytes(b'old')
        unit.write_bytes(b'custom')
        with patch.multiple(client,PREVIOUS_DAEMON=hashlib.sha256(b'old').hexdigest(),
                            PREVIOUS_UNIT=hashlib.sha256(b'unit').hexdigest()):
            with self.assertRaises(client.Refused):
                client.perform('poll',None)
            self.assertEqual(daemon.read_bytes(),b'old')
            self.assertFalse((self.root/'admin.pub').exists())
            unit.write_bytes(b'unit')
            self.active.add(client.MANAGER)
            with self.assertRaises(client.Refused):
                client.perform('poll',None)
            self.active.remove(client.MANAGER)
            self.assertEqual(client.perform('poll',None),0)
            self.assertEqual(daemon.read_text(encoding='utf-8'),client.DAEMON)
            self.assertEqual(unit.read_text(encoding='utf-8'),client.LOCAL_UNIT)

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
