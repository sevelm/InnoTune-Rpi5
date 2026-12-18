#!/usr/bin/python3 -I
"""List KNX USB interfaces and explicitly grant knxd access to one attached model."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


USB = Path('/sys/bus/usb/devices')
LOCAL_RULES = Path('/etc/udev/rules.d')
DISTRO_RULES = Path('/usr/lib/udev/rules.d/60-knxd.rules')
HEX_ID = re.compile(r'[0-9a-f]{4}')
PORT = re.compile(r'[0-9]+-[0-9]+(?:\.[0-9]+)*')
ID_RULE = re.compile(r'ATTR\{id(Vendor|Product)\}\s*==\s*"([0-9A-Fa-f]{4})"')
MANUAL = '92-innotune-knx-'


def text_attr(path):
    return path.read_text(encoding='utf-8', errors='replace').strip()


def clean_name(value):
    # USB strings may contain control characters, including line breaks.
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in value).split())[:120]


def models():
    catalog = {}
    distro_override = LOCAL_RULES / DISTRO_RULES.name
    files = [distro_override if distro_override.exists() else DISTRO_RULES,
             LOCAL_RULES / '70-knxd.rules', *sorted(LOCAL_RULES.glob(MANUAL + '*.rules'))]
    for path in files:
        if not path.is_file():
            continue
        label = ''
        for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
            line = line.strip()
            if line.startswith('#'):
                label = clean_name(line[1:])
                continue
            attrs = dict(ID_RULE.findall(line))
            if 'Vendor' in attrs and 'Product' in attrs:
                key = (attrs['Vendor'].lower(), attrs['Product'].lower())
                catalog.setdefault(key, label or ':'.join(key))
            label = ''
    return catalog


def knx_descriptor(data):
    # KNX USB HID declares Usage Page FFA0, Usage 01, Application Collection.
    # Inspect the structured items so these bytes inside an unrelated item cannot match.
    offset = 0
    page = 0
    pages = []
    usages = []
    depth = 0
    matched = False
    while offset < len(data):
        prefix = data[offset]
        offset += 1
        if prefix == 0xfe:
            if offset + 2 > len(data):
                return False
            offset += 2 + data[offset]
            if offset > len(data):
                return False
            continue
        size = (0, 1, 2, 4)[prefix & 3]
        if offset + size > len(data):
            return False
        value = int.from_bytes(data[offset:offset + size], 'little')
        offset += size
        tag = prefix & 0xfc
        if tag == 0x04:  # Usage Page
            page = value
        elif tag == 0xa4:  # Global Push
            pages.append(page)
        elif tag == 0xb4:  # Global Pop
            if not pages:
                return False
            page = pages.pop()
        elif tag == 0x08:  # Usage, optionally with its own 16-bit usage page
            usages.append(value if size == 4 else (page << 16) | value)
        elif prefix & 0x0c == 0:  # Main item consumes local usages
            if tag == 0xa0:
                if depth == 0 and value == 1 and usages == [0xffa00001]:
                    matched = True
                depth += 1
            elif tag == 0xc0:
                depth -= 1
                if depth < 0:
                    return False
            usages.clear()
    return matched and depth == 0 and not pages


def knx_hid(port):
    for report in port.glob(port.name + ':*/*/report_descriptor'):
        try:
            with report.open('rb') as handle:
                data = handle.read(4097)
            if len(data) <= 4096 and knx_descriptor(data):
                return True
        except OSError:
            continue
    return False


def interfaces(catalog):
    import pwd
    account = pwd.getpwnam('knxd')
    groups = os.getgrouplist(account.pw_name, account.pw_gid)
    devices = []
    for port in sorted(USB.iterdir()):
        if not PORT.fullmatch(port.name):
            continue
        try:
            key = (text_attr(port / 'idVendor').lower(), text_attr(port / 'idProduct').lower())
            if not all(HEX_ID.fullmatch(n) for n in key) or (key not in catalog and not knx_hid(port)):
                continue
            node = '/dev/bus/usb/{:03}/{:03}'.format(int(text_attr(port / 'busnum')),
                                                      int(text_attr(port / 'devnum')))
            access = subprocess.run(['/usr/bin/test', '-r', node, '-a', '-w', node],
                                    user=account.pw_uid, group=account.pw_gid, extra_groups=groups,
                                    check=False).returncode == 0
            name = catalog.get(key)
            if not name:
                # USB product labels are often generic; include the manufacturer for a new model.
                labels = [text_attr(port / field) for field in ('manufacturer', 'product') if (port / field).exists()]
                name = clean_name(' '.join(labels)) or ':'.join(key)
            devices.append(dict(vendor=key[0], product=key[1], name=name,
                                port=port.name, known=key in catalog, allowed=access))
        except FileNotFoundError:
            continue  # unplugged while reading sysfs
    return devices


def inventory():
    catalog = models()
    return {'models': [dict(vendor=v, product=p, name=name) for (v, p), name in sorted(catalog.items())],
            'devices': interfaces(catalog)}


def save_rule(vendor, product, name):
    path = LOCAL_RULES / f'{MANUAL}{vendor}-{product}.rules'
    if path.exists():
        return
    rule = (f'# {clean_name(name)}\n'
            f'SUBSYSTEM=="usb", ENV{{DEVTYPE}}=="usb_device", ATTR{{idVendor}}=="{vendor}", '
            f'ATTR{{idProduct}}=="{product}", OWNER="knxd", MODE="0600"\n')
    with tempfile.NamedTemporaryFile(dir=LOCAL_RULES, mode='w', encoding='utf-8', delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(rule)
            out.flush()
            os.fchmod(out.fileno(), 0o644)
            os.fsync(out.fileno())
            out.close()
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def grant(vendor, product):
    import fcntl
    if not HEX_ID.fullmatch(vendor) or not HEX_ID.fullmatch(product):
        raise ValueError('Ungültige USB-Kennung.')
    lock = os.open(LOCAL_RULES, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        catalog = models()
        matches = [d for d in interfaces(catalog) if (d['vendor'], d['product']) == (vendor, product)]
        if not matches:
            raise ValueError('Keine passende KNX-USB-Schnittstelle angeschlossen.')
        if (vendor, product) in catalog and all(d['allowed'] for d in matches):
            return inventory()
        if (vendor, product) not in catalog:
            save_rule(vendor, product, matches[0]['name'])
            os.fsync(lock)
        subprocess.run(['/usr/bin/udevadm', 'control', '--reload-rules'], check=True, timeout=15,
                       stdout=subprocess.DEVNULL)
        subprocess.run(['/usr/bin/udevadm', 'trigger', '--settle', '--action=add',
                        '--subsystem-match=usb', f'--attr-match=idVendor={vendor}',
                        f'--attr-match=idProduct={product}'], check=True, timeout=20,
                       stdout=subprocess.DEVNULL)
        result = inventory()
        updated = [d for d in result['devices'] if (d['vendor'], d['product']) == (vendor, product)]
        if not updated or not all(d['allowed'] for d in updated):
            raise ValueError('KNX-USB-Schnittstelle getrennt oder weiterhin ohne Lese-/Schreibzugriff.')
        return result
    finally:
        os.close(lock)


if __name__ == '__main__':
    try:
        if sys.argv[1:] == ['list']:
            result = inventory()
        elif len(sys.argv) == 4 and sys.argv[1] == 'grant':
            result = grant(sys.argv[2], sys.argv[3])
        else:
            raise ValueError('Ungültiger Aufruf.')
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({'error': str(error)}))
        sys.exit(1)
    print(json.dumps(result))
