#!/usr/bin/python3
"""Check and reset the native stereo Eq10 controls used by InnoTune on Pi 5."""

import fcntl
import grp
import json
import os
from pathlib import Path
import re
import secrets
import stat
import struct
import subprocess
import sys
import tempfile
from contextlib import contextmanager, ExitStack


PLAYER = Path('/opt/innotune/settings/settings_player')
ZONES = tuple(f'{i:02}' for i in range(1, 11))
# alsaequal's ARM64 LADSPA_Control followed by ten 72-byte band records
# and the plugin's trailing storage for two channels.
HEADER = struct.Struct('<4Q2i')
EXPECTED = (840, 1773, 2, 10, 10, 11)
DIRENT = os.O_DIRECTORY | os.O_NOFOLLOW
GAINS = tuple(HEADER.size + band * 72 + 4 for band in range(10))


def valid(data):
    if len(data) != EXPECTED[0] or HEADER.unpack_from(data) != EXPECTED:
        return False
    for band in range(10):
        offset = HEADER.size + band * 72
        index, left, right = struct.unpack_from('<i2f', data, offset)
        kind, = struct.unpack_from('<i', data, offset + 68)
        if index != band or kind != 0 or not all(-48 <= v <= 24 for v in (left, right)):
            return False
    return True


@contextmanager
def opened(name, flags, *, parent=None, mode=0o600):
    fd = os.open(name, flags, mode, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def directory(path):
    # Several settings directories are writable by the web UI. Pin each real
    # directory so a link or rename cannot redirect a privileged reset.
    with ExitStack() as stack:
        fd = stack.enter_context(opened('/', DIRENT))
        for component in path.relative_to('/').parts:
            fd = stack.enter_context(opened(component, DIRENT, parent=fd))
        yield fd


def active(player_fd, zone):
    try:
        with opened('dev' + zone + '.txt', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                    parent=player_fd) as fd:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError('Ungültiges Zonenprofil.')
            return os.read(fd, 16).split(b'\n', 1)[0].strip() in (b'1', b'2')
    except FileNotFoundError:
        return False


def read_profile(fd):
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('Ungültiger Equalizer-Dateityp.')
    return os.pread(fd, EXPECTED[0] + 1, 0)


def status(player=PLAYER):
    invalid = []
    with directory(player) as player_fd, ExitStack() as stack:
        try:
            eq = stack.enter_context(opened('eq', DIRENT, parent=player_fd))
        except FileNotFoundError:
            eq = None
        for zone in ZONES:
            if not active(player_fd, zone):
                continue
            if eq is not None:
                try:
                    with opened(f'equal{zone}.bin', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                parent=eq) as fd:
                        if valid(read_profile(fd)):
                            continue
                except (OSError, ValueError):
                    pass
            invalid.append(zone)
    return {'invalid': invalid}


def defaults():
    # Ask the installed plugin for neutral controls without touching any PCM
    # device or reading the live ALSA configuration.
    with tempfile.TemporaryDirectory() as work:
        profile = Path(work) / 'eq.bin'
        config = Path(work) / 'asound.conf'
        config.write_text(f'ctl.innotune {{ type equal controls "{profile}" }}\n', encoding='ascii')
        result = subprocess.run(['/usr/bin/amixer', '-D', 'innotune', 'scontents'],
                                env={'ALSA_CONFIG_PATH': str(config), 'LC_ALL': 'C'},
                                capture_output=True, check=True, timeout=5)
        levels = re.findall(rb'^\s*Front (?:Left|Right): Playback \d+ \[(\d+)%\]$',
                            result.stdout, re.MULTILINE)
        data = profile.read_bytes()
        if levels != [b'66'] * 20 or not valid(data):
            raise ValueError('ALSA konnte die zehn neutralen Stereo-Bänder nicht bestätigen.')
        return data


def publish(eq, name, data):
    temp = '.innotune-eq-' + secrets.token_hex(12)
    with opened(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, parent=eq) as fd:
        try:
            if os.write(fd, data) != len(data):
                raise OSError('Unvollständiges Equalizer-Profil.')
            os.fchown(fd, -1, grp.getgrnam('audio').gr_gid)
            os.fchmod(fd, 0o664)
            os.fsync(fd)
            os.replace(temp, name, src_dir_fd=eq, dst_dir_fd=eq)
            os.fsync(eq)
        finally:
            try:
                os.unlink(temp, dir_fd=eq)
            except FileNotFoundError:
                pass


def reset(zone, player=PLAYER):
    if zone not in ZONES:
        raise ValueError('Ungültige Zone.')
    name = f'equal{zone}.bin'
    with directory(player) as player_fd:
        if not active(player_fd, zone):
            raise ValueError('Die Zone ist deaktiviert.')
        neutral = defaults()
        try:
            os.mkdir('eq', 0o755, dir_fd=player_fd)
        except FileExistsError:
            pass
        with opened('eq', DIRENT, parent=player_fd) as eq:
            fcntl.flock(eq, fcntl.LOCK_EX)
            native = False
            try:
                with opened(name, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, parent=eq) as fd:
                    native = valid(read_profile(fd))
                    if native:
                        # The running PCM plugins mmap this inode. Change just
                        # their left/right gains without replacing that mapping.
                        for pos in GAINS:
                            if os.pwrite(fd, neutral[pos:pos+8], pos) != 8:
                                raise OSError('Equalizer-Werte unvollständig geschrieben.')
                        os.fsync(fd)
            except FileNotFoundError:
                pass
            if not native:
                publish(eq, name, neutral)
            with opened(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, parent=eq) as fd:
                actual = read_profile(fd)
            if not valid(actual) or any(
                    actual[pos:pos+8] != neutral[pos:pos+8]
                    for pos in GAINS):
                raise ValueError('Die zurückgelesenen Equalizer-Werte stimmen nicht überein.')
    return {'ok': True}


def main(args):
    try:
        if args == ['status']:
            result = status()
        elif len(args) == 2 and args[0] == 'reset':
            result = reset(args[1])
        else:
            raise ValueError('Ungültiger Equalizer-Befehl.')
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(json.dumps({'ok': False, 'error': str(exc)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
