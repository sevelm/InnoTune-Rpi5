#!/usr/bin/python3 -I
"""Stream group telegrams to one InnoControl viewer without sending KNX data."""
import ctypes
import errno
import json
import os
from pathlib import Path
import re
import selectors
import signal
import socket
import subprocess
import sys
import time


COMMANDS = Path('/opt/innotune/settings/knxcmd.txt')
FRAME = re.compile(r'(Read|Write|Response|Unknown APDU) from ([0-9]+\.[0-9]+\.[0-9]+) '
                   r'to ([0-9]+/[0-9]+/[0-9]+)(?::\s*((?:[0-9a-fA-F]{2}\s*)+))?')
TOOL = ['/usr/bin/stdbuf', '-oL', '/usr/bin/knxtool', 'groupsocketlisten', 'local:']


def volume_addresses(path):
    with path.open('r', encoding='utf-8', errors='replace') as source:
        # Command fields can contain credentials. Only the group address is kept.
        return {fields[0] for line in source if (fields := line.rstrip().split('|', 3))[1:3] == ['2', '2']}


def telegram(line, volume_groups):
    match = FRAME.fullmatch(line.strip())
    if not match:
        return None
    operation, source, destination, payload = match.groups()
    raw = ' '.join((payload or '').upper().split())
    meaning = ''
    if destination in volume_groups and operation in ('Write', 'Response') and len(raw) == 2:
        value = int(raw, 16)
        if value in (0, 8):
            meaning = 'Stopp'
        elif 1 <= value <= 7:
            meaning = 'Leiser'
        elif 9 <= value <= 15:
            meaning = 'Lauter'
    return {'type': 'telegram', 'time': time.time_ns() // 1_000_000, 'source': source,
            'destination': destination, 'operation': operation, 'raw': raw, 'meaning': meaning}


def emit(event):
    print(json.dumps(event, ensure_ascii=True), flush=True)


def take_slot():
    # Abstract sockets are released by the kernel on exit; no lockfiles or cleanup jobs.
    slot = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    for index in range(2):
        try:
            slot.bind(f'\0innotune-knx-monitor-{os.getuid()}-{index}')
            return slot
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                slot.close()
                raise
    slot.close()
    raise ValueError('Zwei Busmonitore sind bereits geöffnet. Bitte später erneut starten.')


def stop_with_parent(expected_parent):
    # Linux PR_SET_PDEATHSIG covers both web-worker exit and abrupt helper termination.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(1, signal.SIGTERM, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), 'KNX-Monitor konnte nicht an die Sitzung gebunden werden.')
    if os.getppid() != expected_parent or expected_parent == 1:
        os._exit(0)


def collect(process, groups):
    pending = b''
    next_beat = time.monotonic() + 1
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        emit({'type': 'ready'})
        while True:
            if selector.select(max(0, next_beat - time.monotonic())):
                data = os.read(process.stdout.fileno(), 8192)
                if not data:
                    raise ValueError('Die Verbindung zum KNX-Dienst wurde beendet.')
                lines = (pending + data).split(b'\n')
                pending = lines.pop()
                if len(pending) > 16384:
                    raise ValueError('Der KNX-Dienst hat eine ungültige Zeile geliefert.')
                for line in lines:
                    event = telegram(line.decode('ascii', errors='replace'), groups)
                    if event:
                        emit(event)
            if time.monotonic() >= next_beat:
                emit({'type': 'heartbeat'})
                next_beat = time.monotonic() + 1


def run():
    stop_with_parent(os.getppid())
    with take_slot():
        check = subprocess.run(['/usr/bin/systemctl', 'is-active', '--quiet', 'knxd.service'], timeout=3)
        if check.returncode:
            raise ValueError('Der KNX-Dienst ist nicht aktiv.')
        groups = volume_addresses(COMMANDS) if COMMANDS.exists() else set()
        parent = os.getpid()
        process = subprocess.Popen(TOOL, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, preexec_fn=lambda: stop_with_parent(parent))
        try:
            collect(process, groups)
        finally:
            process.stdout.close()
            process.terminate()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == '__main__':
    try:
        try:
            run()
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            if isinstance(error, BrokenPipeError):
                raise
            emit({'type': 'error', 'message': str(error) if isinstance(error, ValueError)
                  else 'Der KNX-Busmonitor konnte nicht gestartet werden.'})
            sys.exit(1)
    except BrokenPipeError:
        # Avoid an additional flush onto the disconnected PHP worker during interpreter exit.
        os._exit(0)
