#!/usr/bin/python3
"""Publish a per-board InnoPlay identifier, even after cloning an SD card."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile


def board_id(serial: bytes) -> str:
    value = serial.strip(b'\x00\r\n ').lower()
    if not re.fullmatch(b'[0-9a-f]{8,32}', value) or not int(value, 16):
        raise ValueError('Missing Pi serial number')
    return sha256(b'innotune:innoplay:v1:' + value).hexdigest()[:24]


def publish(path: Path, data: str):
    """No SD writes on a normal boot. Avahi never reads an incomplete file."""
    content = data.encode('utf-8')
    if path.is_file() and not path.is_symlink() and path.read_bytes() == content:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.innoplay-', delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(content)
            tmp.flush()
            os.fchmod(tmp.fileno(), 0o644)
            os.fsync(tmp.fileno())
            tmp.close()
            os.replace(name, path)
        finally:
            name.unlink(missing_ok=True)


def prepare(root: Path):
    identity = root / 'var/www/InnoControl/innoplay.json'
    service = root / 'etc/avahi/services/innotune.service'
    try:
        key = board_id((root / 'sys/firmware/devicetree/base/serial-number').read_bytes())
        publish(identity, json.dumps({'product': 'InnoPlay', 'id': key}) + '\n')
        publish(service, f"""<?xml version="1.0" standalone="no"?>
<!DOCTYPE service-group SYSTEM "avahi-service.dtd">
<service-group>
  <name>InnoTune {key[-6:].upper()}</name>
  <service>
    <type>_innotune._tcp</type>
    <port>9000</port>
    <txt-record>path=/m/</txt-record>
    <txt-record>id={key}</txt-record>
  </service>
</service-group>
""")
    except (OSError, ValueError):
        # A copied SD must never advertise a different board's identity.
        for path in (service, identity):
            if path.is_file() and not path.is_symlink():
                path.unlink(missing_ok=True)
        raise


if __name__ == '__main__':
    prepare(Path('/'))
