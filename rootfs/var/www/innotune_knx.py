#!/usr/bin/python3 -I
"""Read InnoTune's KNX connection settings and configure the local knxd driver."""
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile


ROOT = Path('/')
DEFAULT_GROUP = '224.0.23.12'
DEFAULT_PORT = 3671
SETTINGS = 'opt/innotune/settings/knx.txt'
CONFIG = 'etc/knxd.conf'
PENDING = 'etc/.innotune-knx-save-pending'
ADDRESS = re.compile(r'([0-9]{1,2})\.([0-9]{1,2})\.([0-9]{1,3})')
INTERFACE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,14}')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def settings(data):
    require(isinstance(data, dict) and
            not set(data) - {'type', 'address', 'gateway', 'multicast', 'port', 'interface', 'nat'},
            'Ungültige KNX-Einstellungen.')
    mode, addr = data.get('type'), data.get('address')
    require(isinstance(mode, str) and mode in ('1', '2', '3'), 'Bitte eine KNX-Verbindungsart wählen.')
    match = ADDRESS.fullmatch(addr) if isinstance(addr, str) else None
    require(match and all(int(part) <= limit for part, limit in zip(match.groups(), (15, 15, 255))),
            'KNX-Adresse im Format Bereich.Linie.Gerät eingeben (0–15, 0–15, 0–255).')
    result = {'type': mode, 'address': '.'.join(str(int(part)) for part in match.groups()),
              'gateway': '', 'multicast': DEFAULT_GROUP, 'port': DEFAULT_PORT, 'interface': '', 'nat': False}
    if mode == '1':
        return result
    port = data.get('port', DEFAULT_PORT)
    if isinstance(port, str) and re.fullmatch(r'[0-9]{1,5}', port):
        port = int(port)
    require(type(port) is int and 1 <= port <= 65535, 'Der UDP-Port muss zwischen 1 und 65535 liegen.')
    result['port'] = port
    routing = mode == '2'
    key = 'multicast' if routing else 'gateway'
    value = data.get(key, result[key])
    try:
        ip = ipaddress.IPv4Address(value) if isinstance(value, str) else None
    except ipaddress.AddressValueError:
        ip = None
    if routing:
        require(ip and ip.is_multicast, 'Routing benötigt eine IPv4-Multicastadresse (224.0.0.0 bis 239.255.255.255).')
        iface = data.get('interface', '')
        require(isinstance(iface, str) and (iface == '' or INTERFACE.fullmatch(iface)),
                'Ungültige Netzwerkschnittstelle.')
        result['interface'] = iface
    else:
        require(ip and not ip.is_multicast and not ip.is_unspecified and int(ip) != 0xffffffff,
                'Bitte die IPv4-Adresse der KNX-IP-Schnittstelle eingeben.')
        result['nat'] = data.get('nat', False)
        require(isinstance(result['nat'], bool), 'Ungültige NAT-Einstellung.')
    result[key] = str(ip)
    return result


def decode_settings(data):
    fields = data.decode('ascii').strip().split(';')
    require(len(fields) in (2, 5), 'Ungültiges KNX-Dateiformat.')
    mode, address = fields[:2]
    decoded = {'type': '2' if mode == '0' else mode, 'address': address}
    if len(fields) == 5:
        endpoint, decoded['port'], option = fields[2:]
        require(mode in ('2', '3'), 'Unbekannte KNX-IP-Einstellungen.')
        if mode == '2':
            decoded.update(multicast=endpoint, interface=option)
        else:
            require(option in ('0', '1'), 'Ungültige KNX-IP-Tunneloption.')
            decoded.update(gateway=endpoint, nat=option == '1')
    return settings(decoded)


def encode_settings(config):
    values = [config['type'], config['address']]
    if config['type'] == '2' and (config['multicast'], config['port'], config['interface']) != (DEFAULT_GROUP, DEFAULT_PORT, ''):
        values.extend([config['multicast'], str(config['port']), config['interface']])
    if config['type'] == '3':
        values.extend([config['gateway'], str(config['port']), '1' if config['nat'] else '0'])
    return (';'.join(values) + '\n').encode('ascii')


def render_config(config, current):
    config = settings(config)
    if config['type'] == '1':
        driver = '-c -f9 -DTRS -b usb'
    elif config['type'] == '2':
        driver = '-f9 -b ip:'
        if config['multicast'] != DEFAULT_GROUP or config['port'] != DEFAULT_PORT or config['interface']:
            driver += '{}:{}'.format(config['multicast'], config['port'])
            if config['interface']:
                driver += ':' + config['interface']
    else:
        driver = '-f9 -B single -b {}:{}:{}'.format('iptn' if config['nat'] else 'ipt', config['gateway'], config['port'])
    line = 'KNXD_OPTS="-e {} -E 1.1.245:5 {}"'.format(config['address'], driver).encode('ascii')
    updated, count = re.subn(br'^KNXD_OPTS=[^\r\n]*', line, current, flags=re.MULTILINE)
    require(count == 1, 'KNXD-Konfigurationszeile fehlt oder ist mehrdeutig.')
    return updated


def read_regular(path, limit=65536):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_size <= limit, 'Ungültige KNX-Datei.')
        data = stream.read(limit + 1)
        require(len(data) <= limit, 'KNX-Datei zu groß.')
        return data, info


def replace(path, data, info):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            owner = info if info is not None else path.parent.stat()
            os.fchown(stream.fileno(), owner.st_uid, owner.st_gid)
            os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode) if info is not None else 0o664)
            os.fsync(stream.fileno())
            stream.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    sync_directory(path.parent)


def sync_directory(path):
    directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def interfaces(root):
    return sorted(p.name for p in (root / 'sys/class/net').iterdir() if p.name != 'lo' and INTERFACE.fullmatch(p.name))


def apply(root, new=None):
    pending = root / PENDING
    if new is None and not pending.exists():
        return
    record_path, daemon_path = root / SETTINGS, root / CONFIG
    record, record_info = read_regular(record_path)
    daemon, daemon_info = read_regular(daemon_path)
    if new is None:
        config, encoded = decode_settings(record), record
    else:
        config = settings(new)
        require(not config['interface'] or config['interface'] in interfaces(root),
                'Die gewählte Netzwerkschnittstelle ist auf diesem Gerät nicht vorhanden.')
        encoded = encode_settings(config)
    updated = render_config(config, daemon)
    if updated == daemon and encoded == record and not pending.exists():
        return config
    # While the two files are committed, a marker allows recovery at next startup.
    # Ordinary starts leave existing daemon options and the SD card untouched.
    if not pending.exists():
        os.close(os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
        sync_directory(pending.parent)
    if updated != daemon:
        replace(daemon_path, updated, daemon_info)
    try:
        if encoded != record:
            replace(record_path, encoded, record_info)
    except OSError:
        # A retry or a boot regenerates knxd.conf from the committed settings record.
        if updated != daemon and read_regular(record_path)[0] == record:
            replace(daemon_path, daemon, daemon_info)
        raise
    pending.unlink()
    sync_directory(pending.parent)
    return config


def view(root):
    return {'settings': decode_settings(read_regular(root / SETTINGS)[0]), 'interfaces': interfaces(root),
            'running': (root / 'opt/innotune/settings/knxrun.txt').read_text().strip() == '1'}


def command_rows(lines, args):
    if args == [b'clean']:
        return [line for line in lines if not line.startswith(b'|')]
    require(len(args) in (2, 3) and args[0] in (b'0', b'1'), 'Ungültiger KNX-Befehlsaufruf.')
    address = args[1].partition(b'|')[0]
    require(re.fullmatch(rb'[0-9]{1,3}/[0-9]{1,3}/[0-9]{1,3}', address), 'Ungültige Gruppenadresse.')
    kept = [line for line in lines if line.partition(b'|')[0] != address]
    if args[0] == b'1':
        require(len(args) == 3 and args[2].startswith(address + b'|'), 'Gruppenadresse stimmt nicht überein.')
        kept.append(args[2])
    return kept


def radio_rows(lines, args):
    require(len(args) in (2, 3) and args[0] in (b'0', b'1', b'2'), 'Ungültiger KNX-Senderaufruf.')
    rows = [line.split(b'|', 2) for line in lines]
    records = [(index, fields[1], fields[2]) for index, fields in enumerate(rows)
               if len(fields) == 3 and fields[0] == b'' and fields[1].isdigit()]
    if args[0] == b'2':
        require(len(args) == 2 and b'|' in args[1], 'Name und Adresse des Senders fehlen.')
        number = max((int(key) for _, key, _ in records), default=0) + 1
        return lines + [b'|%d|' % number + args[1]]
    number = args[1].split(b'|', 2)[1] if args[1].startswith(b'|') else args[1]
    require(number.isdigit(), 'Ungültige Sendernummer.')
    positions = [index for index, key, _ in records if key == number]
    if args[0] == b'1':
        require(len(positions) == 1 and len(args) == 3 and args[2].startswith(b'|' + number + b'|'),
                'Sendernummer fehlt oder ist nicht eindeutig.')
        lines[positions[0]] = args[2]
        return lines
    if not positions:
        return lines
    # Keep the original payload, including URL query strings, while renumbering surviving stations.
    remaining = 0
    for index, key, payload in records:
        if key == number:
            lines[index] = None
        else:
            remaining += 1
            lines[index] = b'|%d|' % remaining + payload
    return [line for line in lines if line is not None]


def edit_list(root, kind, args):
    require(kind in ('commands', 'radios'), 'Unbekannte KNX-Liste.')
    directory = (root / SETTINGS).parent
    path = directory / ('knxcmd.txt' if kind == 'commands' else 'knxradios.txt')
    limit = 8 * 1024 * 1024
    try:
        data, info = read_regular(path, limit)
    except FileNotFoundError:
        data, info = b'', None
    if kind == 'radios' and args == ['reset']:
        updated, _ = read_regular(directory / 'knxdefaultradios.txt', limit)
    else:
        require(all('\r' not in arg and '\n' not in arg for arg in args), 'Unerlaubter Zeilenumbruch.')
        encoded = [os.fsencode(arg) for arg in args]
        lines = data.split(b'\n')
        if lines[-1] == b'':
            lines.pop()
        edited = command_rows(lines, encoded) if kind == 'commands' else radio_rows(lines, encoded)
        updated = b''.join(line + b'\n' for line in edited)
    require(len(updated) <= limit, 'KNX-Datei zu groß.')
    if updated != data:
        replace(path, updated, info)


def command(args):
    import fcntl
    if args == ['get']:
        return view(ROOT)
    if args == ['sync'] and not (ROOT / PENDING).exists():
        return None
    # Share the lock already used for settings export and restore.
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open('/run/lock/innotune-settings-backup.lock', flags, 0o600), 'r+b') as lock:
        info = os.fstat(lock.fileno())
        require(info.st_uid == 0 and stat.S_ISREG(info.st_mode), 'Ungültige KNX-Sperrdatei.')
        editing_list = args[:1] in (['commands'], ['radios'])
        fcntl.flock(lock, fcntl.LOCK_EX if args == ['sync'] or editing_list else fcntl.LOCK_EX | fcntl.LOCK_NB)
        if editing_list:
            edit_list(ROOT, args[0], args[1:])
            return None
        if args == ['save']:
            data = sys.stdin.buffer.read(2049)
            require(len(data) <= 2048, 'KNX-Eingabe zu lang.')
            apply(ROOT, json.loads(data))
        elif args == ['sync']:
            apply(ROOT)
            return None
        elif len(args) == 3 and args[0] == 'legacy' and args[1] in ('0', '1', '2'):
            apply(ROOT, {'type': '2' if args[1] == '0' else args[1], 'address': args[2]})
            return None
        else:
            raise ValueError('Unbekannter KNX-Aufruf.')
        return view(ROOT)


if __name__ == '__main__':
    try:
        result = command(sys.argv[1:])
        if result is not None:
            print(json.dumps(result))
    except BlockingIOError:
        print(json.dumps({'error': 'Einstellungen werden gerade gespeichert oder gesichert. Bitte erneut versuchen.'}))
        sys.exit(1)
    except ValueError as error:
        print(json.dumps({'error': str(error)}))
        sys.exit(2)
    except OSError:
        print(json.dumps({'error': 'Die KNX-Einstellungen konnten nicht gelesen oder gespeichert werden.'}))
        sys.exit(1)
