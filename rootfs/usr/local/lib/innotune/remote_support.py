#!/usr/bin/python3 -I
"""InnoControl's opt-in support. No actions are run by the update itself."""
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import stat
import subprocess as sp
import sys
import tempfile

ROOT = Path('/etc/innotune-support')
UNITS = Path('/etc/systemd/system')
BOARD = Path('/proc/device-tree/serial-number')
MANAGER = 'innotune-fernwartung.service'
LOCAL = 'innotune-support-sshd.service'
WAIT = 'innotune-fernwartung-anfrage.service'
SERVER = 'ocpp.innocharge.at'
LINK = 'innotune-link'
CONSENT = 'admin-v1'
# Only the public fingerprint is shipped. The relay cannot substitute a technician key.
SUPPORT_PIN = 'f4f1b4c47f4c30a83b8239e8e57bd933b202b5091ee1aa4cf9ed77811b87b59a'
PREVIOUS_UNIT = '012da1fe0ff22f5bb220efefebf704a3796f778b4eb8b0cd8bd5aa1cf9ab4f01'
PREVIOUS_DAEMON = 'fe3dac31bd297c69fc3d69858aed0f9827599b507c04d3c9d04f88d16f9bd801'
ISSUE = Path('/run/innotune-support-problem')
ENV = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C', 'HOME': '/'}

# The request survives a closed web page. No SSH listener or tunnel while waiting.
REQUEST_UNIT = """[Unit]
Description=InnoTune Fernwartung - auf Freigabe warten
After=network.target
StartLimitIntervalSec=0
ConditionPathExists=/etc/innotune-support/pending

[Service]
Type=simple
ExecStart=/usr/bin/python3 -I -B /usr/local/lib/innotune/remote_support.py poll
Restart=on-failure
RestartSec=12
TimeoutStartSec=50
TimeoutStopSec=5
UMask=0077
PrivateTmp=yes
ProtectHome=yes

[Install]
WantedBy=multi-user.target
"""

LINK_UNIT = r"""[Unit]
Description=InnoTune Fernwartung - Verbindung zum Support
Requires=innotune-support-sshd.service
After=network.target innotune-support-sshd.service
StartLimitIntervalSec=0

[Service]
Type=forking
User=innotune-link
Group=innotune-link
LoadCredential=link:/etc/innotune-support/link
ExecCondition=/usr/bin/sha256sum --status -c /etc/innotune-support/board.sha256
ExecStart=/usr/bin/ssh -F /dev/null -4 -fNT -i %d/link \
    -o BatchMode=yes -o IdentitiesOnly=yes -o ForwardAgent=no \
    -o UserKnownHostsFile=/etc/innotune-support/relay.known_hosts \
    -o GlobalKnownHostsFile=/dev/null -o StrictHostKeyChecking=yes -o UpdateHostKeys=no \
    -o HostKeyAlgorithms=ssh-ed25519 -o ExitOnForwardFailure=yes \
    -o ServerAliveInterval=20 -o ServerAliveCountMax=3 -o ConnectTimeout=10 \
    -R 127.0.0.1:@PORT@:127.0.0.1:22118 @USER@@ocpp.innocharge.at
Restart=always
RestartSec=20
TimeoutStartSec=30
TimeoutStopSec=5
KillMode=control-group
NoNewPrivileges=yes
PrivateTmp=yes
ProtectHome=yes
ProtectSystem=strict
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_INET AF_UNIX

[Install]
WantedBy=multi-user.target
"""

LOCAL_UNIT = """[Unit]
Description=InnoTune Fernwartung - freigegebener Administratorzugang
PartOf=innotune-fernwartung.service
StopWhenUnneeded=yes
After=ssh.service
ConditionPathExists=/etc/innotune-support/admin.pub

[Service]
ExecCondition=/usr/bin/sha256sum --status -c /etc/innotune-support/board.sha256
ExecStartPre=/usr/bin/test -d /run/sshd
ExecStartPre=/usr/sbin/sshd -t -f /etc/innotune-support/sshd.conf
ExecStart=/usr/sbin/sshd -D -e -f /etc/innotune-support/sshd.conf
KillMode=control-group
TimeoutStopSec=5s
Restart=on-failure
RestartSec=5
"""

DAEMON = """# Separater SSH-Eingang. Der SSH-Dienst im lokalen Netz bleibt unverändert.
AddressFamily inet
ListenAddress 127.0.0.1
Port 22118
HostKey /etc/innotune-support/host
PidFile none
AuthorizedKeysFile /etc/innotune-support/admin.pub
AllowUsers root@127.0.0.1
PermitRootLogin prohibit-password
StrictModes yes
PubkeyAuthentication yes
DisableForwarding yes
PasswordAuthentication no
KbdInteractiveAuthentication no
AuthenticationMethods publickey
UsePAM no
PermitUserRC no
AllowAgentForwarding no
AllowStreamLocalForwarding no
AllowTcpForwarding no
PermitOpen none
PermitListen none
GatewayPorts no
PermitTunnel no
X11Forwarding no
LoginGraceTime 20
MaxAuthTries 3
ClientAliveInterval 30
ClientAliveCountMax 3
LogLevel VERBOSE
Subsystem sftp internal-sftp
"""


class Refused(Exception):
    def __init__(self, reason):
        self.reason = reason


def run(*args, check=True):
    try:
        return sp.run(args, check=check, timeout=16, env=ENV, stdin=sp.DEVNULL,
                      stdout=sp.PIPE, stderr=sp.PIPE, text=True, errors='replace')
    except FileNotFoundError:
        raise Refused('missing_tool') from None
    except sp.CalledProcessError:
        raise Refused({'/usr/bin/systemctl':'systemd', '/usr/sbin/sshd':'local_ssh',
                       '/usr/sbin/useradd':'account', '/usr/bin/ssh-keygen':'keys',
                       '/usr/bin/sha256sum':'board'}.get(args[0],'setup')) from None


def system(*args, check=True):
    return run('/usr/bin/systemctl', *args, check=check)


def tunnel_reason(log):
    # Never forward journal text, usernames, IPs, key fingerprints or labels.
    text = log.lower()
    for reason, markers in (
        ('hostkey', ('host key verification failed','host identification has changed','no ed25519 host key')),
        ('ssh_auth', ('permission denied (publickey','no such identity','load key ','unprotected private key')),
        ('forward', ('remote port forwarding failed','remote forward failure','cannot listen to port')),
        ('dns', ('could not resolve hostname','temporary failure in name resolution')),
        ('ssh_timeout', ('connection timed out','connection refused','network is unreachable','no route to host')),
        ('local_ssh', ('failed to start innotune-support-sshd', 'bind to port 22118', 'missing privilege separation')),
        ('ssh_closed', ('connection closed','connection reset','broken pipe','not responding')),
    ):
        if any(marker in text for marker in markers):
            return reason
    return 'tunnel'


def diagnose():
    if not (UNITS / MANAGER).is_file():
        return 'setup'
    if (ROOT / 'board.sha256').is_file() and run('/usr/bin/sha256sum','--status','-c',
                                                str(ROOT/'board.sha256'), check=False).returncode:
        return 'board'
    if system('is-failed','--quiet',LOCAL,check=False).returncode == 0:
        return 'local_ssh'
    lines = run('/usr/bin/journalctl','--no-pager','-b','-q','--since=-2min','-n','16','-o','cat',
                '-u',MANAGER,'-u',LOCAL,check=False).stdout
    # The last attempt is the one relevant for troubleshooting.
    for line in reversed(lines.splitlines()):
        issue = tunnel_reason(line)
        if issue != 'tunnel':
            return issue
    return 'tunnel'


def safe(path, directory=False):
    st = path.lstat()
    if (st.st_uid != 0 or st.st_mode & 0o022 or not
            (stat.S_ISDIR if directory else stat.S_ISREG)(st.st_mode)):
        raise Refused('conflict')


def put(path, data, mode=0o600, *, fixed=False):
    raw = data.encode('utf-8')
    if path.exists() or path.is_symlink():
        safe(path)
        if path.read_bytes() == raw and stat.S_IMODE(path.stat().st_mode) == mode:
            return False
        if fixed:
            raise Refused('conflict')
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        try:
            f.write(raw)
            f.flush()
            os.fchmod(f.fileno(), mode)
            os.fsync(f.fileno())
            f.close()
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)
    return True


def board_id():
    data = BOARD.read_bytes()
    serial = data.strip(b'\x00\r\n ')
    if not re.fullmatch(b'[a-fA-F0-9]{8,32}', serial) or int(serial, 16) == 0:
        raise Refused('board')
    return hashlib.sha256(data).hexdigest()


def key_ok(value):
    return (isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9+/]{68}', value)
            and base64.b64decode(value, validate=True).startswith(b'\0\0\0\x0bssh-ed25519\0\0\0\x20'))


def check_code(secret, data):
    token = hashlib.sha256(secret.encode('ascii')).hexdigest()
    raw = hashlib.sha256((token + data['nonce'] + data['host'] + data['link']).encode('ascii')).digest()
    return '%08d' % (int.from_bytes(raw[:4], 'big') % 100000000)


def public(name):
    key = ROOT / name
    if not key.exists() and not key.is_symlink():
        if (ROOT / 'ready').exists() or (ROOT / 'pending').exists() or key.with_suffix('.pub').exists():
            raise Refused('conflict')
        run('/usr/bin/ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'InnoTune', '-f', str(key))
    safe(key)
    if key.stat().st_mode & 0o077:
        raise Refused('conflict')
    pub = key.with_suffix('.pub')
    if not pub.exists():
        put(pub, run('/usr/bin/ssh-keygen', '-y', '-f', str(key)).stdout, 0o644)
    safe(pub)
    parts = pub.read_text('ascii').split()
    if len(parts) < 2 or parts[0] != 'ssh-ed25519' or not key_ok(parts[1]):
        raise Refused('conflict')
    return parts[1]


def provision_identity():
    board = board_id()
    if not ROOT.exists():
        ROOT.mkdir(mode=0o755)
        ROOT.chmod(0o755)
    safe(ROOT, True)
    if not (ROOT / 'owner').exists() and (any(ROOT.iterdir()) or
            any((UNITS / name).exists() for name in (MANAGER, LOCAL, WAIT))):
        raise Refused('conflict')
    put(ROOT / 'owner', 'InnoTune v1\n', fixed=True)
    if (ROOT / 'board.sha256').exists() and (ROOT / 'board.sha256').read_text('ascii').split()[:1] != [board]:
        raise Refused('board')
    put(ROOT / 'board.sha256', board + '  ' + str(BOARD) + '\n', 0o644, fixed=True)
    if not (ROOT / 'device.token').exists():
        if (ROOT / 'ready').exists() or (ROOT / 'pending').exists():
            raise Refused('conflict')
        put(ROOT / 'device.token', secrets.token_hex(32))
    safe(ROOT / 'device.token')
    return dict(board=board, host=public('host'), link=public('link'))


def post(data, token):
    if not re.fullmatch(r'[0-9a-f]{64}', token):
        raise Refused('conflict')
    conn = http.client.HTTPSConnection(SERVER, timeout=5)
    try:
        conn.request('POST', '/innotune/register', body=json.dumps(data).encode('ascii'),
                     headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
        result = conn.getresponse()
        raw = result.read(1025)
        if result.status == 409:
            raise Refused('label')
        if result.status == 403:
            raise Refused('board')
        if result.status == 410:
            raise Refused('expired')
        if result.status in (202, 204):
            return result.status, None
        if result.status >= 500 or result.status == 429:
            raise Refused('relay')
        if result.status != 200 or len(raw) > 1024:
            raise Refused('answer')
        return 200, json.loads(raw)
    except socket.gaierror:
        raise Refused('dns') from None
    except ssl.SSLError:
        raise Refused('tls') from None
    except TimeoutError:
        raise Refused('timeout') from None
    except ValueError:
        raise Refused('answer') from None
    except (OSError, http.client.HTTPException):
        raise Refused('network') from None
    finally:
        conn.close()


def account(name, home, shell):
    import pwd
    import grp
    try:
        user = pwd.getpwnam(name)
    except KeyError:
        run('/usr/sbin/useradd', '--system', '--user-group', '--no-create-home', '--password', '*',
            '--comment', 'InnoTune support', '--home-dir', home, '--shell', shell, name)
        user = pwd.getpwnam(name)
    if (user.pw_uid == 0 or user.pw_gid == 0 or user.pw_dir != home or user.pw_shell != shell or
            user.pw_gecos != 'InnoTune support' or grp.getgrgid(user.pw_gid).gr_name != name or
            set(os.getgrouplist(name, user.pw_gid)) != {user.pw_gid}):
        raise Refused('conflict')
    return user


def setup(config):
    if (not isinstance(config, dict) or not key_ok(config.get('relay')) or not key_ok(config.get('support'))
            or type(config.get('port')) is not int or not 22200 <= config['port'] <= 22999 or
            config.get('user') != 'it00-link'):
        raise Refused('conflict')
    if hashlib.sha256(base64.b64decode(config['support'])).hexdigest() != SUPPORT_PIN:
        raise Refused('operator')
    link = LINK_UNIT.replace('@PORT@', str(config['port'])).replace('@USER@', config['user'])
    fixed = {ROOT / 'relay.known_hosts': SERVER + ' ssh-ed25519 ' + config['relay'] + '\n',
             ROOT / 'support.pub': 'ssh-ed25519 ' + config['support'] + '\n',
             ROOT / 'sshd.conf': DAEMON, UNITS / LOCAL: LOCAL_UNIT, UNITS / MANAGER: link}
    # Upgrade only the exact, inactive v1 service definitions on renewed consent.
    previous = {ROOT / 'sshd.conf': PREVIOUS_DAEMON, UNITS / LOCAL: PREVIOUS_UNIT}
    migrate = set()
    for path, data in fixed.items():
        if path.exists() or path.is_symlink():
            safe(path)
            if path.read_text('utf-8') != data:
                if (path not in previous or hashlib.sha256(path.read_bytes()).hexdigest() != previous[path]
                        or enabled(MANAGER) or system('is-active', '--quiet', LOCAL, check=False).returncode == 0):
                    raise Refused('conflict')
                migrate.add(path)
    ready = ROOT / 'ready'
    account(LINK, '/nonexistent', '/usr/sbin/nologin')
    if ready.is_file() and ready.read_text('ascii') == CONSENT and not migrate and all(p.exists() for p in fixed):
        return
    for path, data in fixed.items():
        put(path, data, 0o644, fixed=path not in migrate)
    if not Path('/run/sshd').exists():
        run('/usr/bin/install', '-d', '-m', '0755', '/run/sshd')
    run('/usr/sbin/sshd', '-t', '-f', str(ROOT / 'sshd.conf'))
    system('daemon-reload')
    put(ready, CONSENT, 0o644)


def enabled(name):
    return system('is-enabled', name, check=False).stdout.strip() == 'enabled'


def start():
    if enabled(MANAGER):
        if system('is-active', '--quiet', MANAGER, check=False).returncode:
            system('start', '--no-block', MANAGER)
    else:
        system('enable', '--now', '--no-block', MANAGER)



def pending_clear():
    (ROOT / 'pending').unlink(missing_ok=True)
    (ROOT / 'code.txt').unlink(missing_ok=True)
    if (UNITS / WAIT).exists() and enabled(WAIT):
        system('disable', WAIT)


def disable():
    # Stop access locally even with no internet. Pending requests also lapse
    # at the relay when the periodic exchange stops.
    # Revoke the dedicated login key before stopping existing sessions, even offline.
    (ROOT / 'admin.pub').unlink(missing_ok=True)
    pending = ROOT / 'pending'
    saved = pending.read_bytes() if pending.is_file() else None
    pending.unlink(missing_ok=True)
    (ROOT / 'code.txt').unlink(missing_ok=True)
    errors = []
    for service in (MANAGER, WAIT):
        if (UNITS / service).exists():
            if system('disable', '--now', service, check=False).returncode:
                errors.append(service)
    if (UNITS / LOCAL).exists():
        system('stop', LOCAL)
    if errors:
        raise Refused('setup')
    (ROOT / 'error').unlink(missing_ok=True)
    if saved:
        try:
            data = json.loads(saved)
            data.pop('consent', None)
            post(dict(data, op='cancel'), (ROOT / 'device.token').read_text('ascii'))
        except (ValueError, OSError, http.client.HTTPException, Refused):
            pass


def perform(action, name):
    if action == 'disable':
        disable()
        return 0
    pending = ROOT / 'pending'
    if action == 'poll':
        if not pending.is_file():
            return 0
        data = json.loads(pending.read_bytes())
        if data.pop('consent', None) != CONSENT:
            raise Refused('consent')
        if data['board'] != board_id():
            raise Refused('board')
        if any(public(k) != data[k] for k in ('host', 'link')):
            raise Refused('keys')
        name = data['label']
    else:
        if action not in ('enable', 'rename') or not isinstance(name, str) or not re.fullmatch(
                r'[A-Za-z0-9ÄÖÜäöüß][A-Za-z0-9ÄÖÜäöüß ._-]{0,47}', name):
            raise Refused('invalid')
        name = ' '.join(name.split())
        if action == 'rename' and not enabled(MANAGER):
            raise Refused('conflict')
        if (ROOT / 'label.token').exists():
            raise Refused('conflict')
        if action == 'rename' and not (ROOT / 'admin.pub').is_file():
            raise Refused('consent')
        data = provision_identity()
        nonce = json.loads(pending.read_bytes())['nonce'] if pending.is_file() else secrets.token_hex(32)
        data.update(label=name, nonce=nonce)
    secret = (ROOT / 'device.token').read_text('ascii')
    code, config = post(dict(data, op='poll' if action == 'poll' else 'request'), secret)
    if code == 202:
        if action == 'poll':
            return 75
        if action != 'enable' or (ROOT / 'ready').exists():
            raise Refused('conflict')
        changed = put(UNITS / WAIT, REQUEST_UNIT, 0o644, fixed=True)
        put(ROOT / 'label.txt', name, 0o644)
        put(ROOT / 'code.txt', check_code(secret, data), 0o644)
        put(pending, json.dumps(dict(data, consent=CONSENT)))
        (ROOT / 'error').unlink(missing_ok=True)
        try:
            if changed or not enabled(WAIT):
                system('daemon-reload')
                system('enable', '--now', '--no-block', WAIT)
            elif system('is-active', '--quiet', WAIT, check=False).returncode:
                system('start', '--no-block', WAIT)
        except (OSError, Refused, sp.SubprocessError):
            pending.unlink(missing_ok=True)
            (ROOT / 'code.txt').unlink(missing_ok=True)
            raise
        return 0
    if code != 200:
        raise Refused('network')
    setup(config)
    put(ROOT / 'label.txt', name, 0o644)
    if action != 'rename':
        grant = ROOT / 'admin.pub'
        key = 'from="127.0.0.1",restrict,pty ssh-ed25519 ' + config['support'] + '\n'
        created = put(grant, key, 0o600, fixed=True)
        try:
            start()
        except Exception:
            if created:
                grant.unlink(missing_ok=True)
            raise
    pending_clear()
    (ROOT / 'error').unlink(missing_ok=True)
    return 0


def main():
    import fcntl
    import time
    os.umask(0o077)
    action = sys.argv[1] if len(sys.argv) == 2 else ''
    if action == 'diagnose' and os.geteuid() == 0:
        try:
            print(diagnose())
        except (OSError, Refused, sp.SubprocessError):
            print('tunnel')
        return 0
    if action not in ('poll', 'enable', 'disable', 'rename') or os.geteuid() != 0:
        return 2
    while True:
        result = locked_action(action, fcntl)
        if action != 'poll' or result != 75:
            return result
        time.sleep(12)


def locked_action(action, fcntl):
    with open('/run/innotune-support.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            data = json.loads(sys.stdin.buffer.read(512)) if action in ('enable','rename') else {}
            if not isinstance(data, dict) or (action == 'enable' and data.get('consent') != CONSENT):
                raise Refused('invalid')
            result = perform(action, data.get('label'))
            ISSUE.unlink(missing_ok=True)
            return result
        except (OSError, http.client.HTTPException, Refused, ValueError, KeyError, TypeError, sp.SubprocessError) as exc:
            reason = exc.reason if isinstance(exc, Refused) else (
                'network' if isinstance(exc, (ConnectionError, TimeoutError, http.client.HTTPException)) else 'setup')
            if action != 'poll':
                print(reason)
                return 1
            if reason in ('network', 'dns', 'tls', 'timeout', 'relay'):
                put(ISSUE, reason, 0o644)
                return 75
            put(ROOT / 'error', reason, 0o644)
            pending_clear()
            return 0


if __name__ == '__main__':
    sys.exit(main())
