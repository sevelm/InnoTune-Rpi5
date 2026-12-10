#!/usr/bin/python3 -I
"""Install the confirmed version.txt revision of the InnoTune Pi software."""
import base64
import datetime
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tempfile


SOURCE = 'https://github.com/sevelm/InnoTune-Rpi5.git'
MAIN = 'refs/heads/main'
VERSION = 'var/www/version.txt'
STATE = 'var/lib/innotune/server-update'
RECORD = STATE + '/installed.json'
OID = re.compile(r'[0-9a-f]{40}')
LIMIT = 64 * 1024 * 1024
WEB_DIRS = {'api', 'css', 'directives', 'images', 'js', 'lang', 'phpcontrol', 'phpmpd', 'scripts', 'subpages'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def version_order(value):
    match = re.fullmatch(r'V\.([0-9]{4})\.([0-9]{2})\.([0-9]{2})-([0-9]{1,9})', value)
    require(match, 'Versionsformat V.JJJJ.MM.TT-NNN erforderlich')
    year, month, day, revision = map(int, match.groups())
    return datetime.date(year, month, day), revision


def parse_record(data):
    record = json.loads(data)
    require(isinstance(record, dict) and set(record) == {'commit', 'version'} and
            isinstance(record['commit'], str) and OID.fullmatch(record['commit']), 'Ungültiger Commit')
    version_order(record['version'])
    return record


def product_file(name):
    path = PurePosixPath(name)
    if not path.parts or path.as_posix() != name or path.is_absolute() or not all(
        re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", part) for part in path.parts
    ):
        return False
    if path.parent.as_posix() == "usr/local/lib/innotune":
        return path.suffix == ".py"
    if path.parent.as_posix() == "var/www":
        return path.suffix in (".sh", ".py")
    if name.startswith("var/www/InnoControl/"):
        rel = path.parts[3:]
        return (len(rel) == 1 and rel[0] in ("index.php", "login.php", "php-compat.php", "LICENSE")) or (
            len(rel) > 1 and rel[0] in WEB_DIRS and "InnoTune" not in rel)
    if path.parent.as_posix() == "var/www/phpcontrol":
        return path.suffix == ".php"
    return (path.parent.as_posix() == "var/www/create_asound" and path.name.endswith("_XXX.conf")) or (
        name == "var/www/create_linein/csound_lineinXXX.csd")


def git(cache, *args):
    env = {'PATH': '/usr/bin:/bin', 'HOME': '/nonexistent', 'GIT_TERMINAL_PROMPT': '0',
           'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null', 'LC_ALL': 'C'}
    return subprocess.check_output(['/usr/bin/git', '-c', 'core.hooksPath=/dev/null', '-c',
                                    'fetch.fsckObjects=true', '-C', cache, *args],
                                   env=env, timeout=100, stderr=subprocess.PIPE)


def blob(cache, oid, maximum):
    require(int(git(cache, 'cat-file', '-s', oid)) <= maximum, 'Updateinhalt zu groß')
    data = git(cache, 'cat-file', 'blob', oid)
    require(oid == blob_id(data), 'Git-Prüfsumme stimmt nicht')
    return data


def blob_id(data):
    return hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()


def check_path(root, path):
    require(path.is_relative_to(root) and path == path.resolve(), f'Verknüpfung am Ziel {path}')
    for parent in path.parents:
        if parent.exists():
            info = parent.stat()
            require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and
                    info.st_mode & 0o022 == 0, f'Unsicheres Programmverzeichnis: {parent}')
        if parent == root:
            break
    if path.exists():
        info = path.stat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid() and info.st_mode & 0o7022 == 0,
                f'Unsichere Programmdatei: {path}')


def sync_dir(directory):
    handle = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def replace(path, data, mode=0o644, gid=None):
    if data is None:
        path.unlink(missing_ok=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            try:
                out.write(data)
                out.flush()
                if gid is not None:
                    os.fchown(out.fileno(), -1, gid)
                os.fchmod(out.fileno(), mode)
                os.fsync(out.fileno())
                out.close()
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
    if path.parent.exists():
        sync_dir(path.parent)


def difference(cache, base, target, root):
    raw = git(cache, 'diff-tree', '-r', '-z', '--raw', '--no-abbrev', '--no-renames',
              base, target, '--', 'rootfs/').split(b'\0')
    changes = {}
    available = LIMIT
    for header, filename in zip(raw[0:-1:2], raw[1::2]):
        oldmode, newmode, oldoid, newoid, status = header.decode('ascii').lstrip(':').split()
        name = filename.decode().removeprefix('rootfs/')
        require(product_file(name) and status in ('A', 'D', 'M') and
                {oldmode, newmode} <= {'000000', '100755', '100644'},
                f'Diese Datei benötigt eine gesonderte Migration: {name}')
        path = root / name
        check_path(root, path)
        before = None
        if path.exists():
            require(path.stat().st_size <= available, 'Lokaler Programmstand zu groß')
            before = path.read_bytes()
            available -= len(before)
        actual = blob_id(before) if before is not None else '0' * 40
        require(actual == oldoid, f'Lokale Änderung erkannt: /{name}')
        after = None if status == 'D' else blob(cache, newoid, available)
        available -= len(after) if after is not None else 0
        mode = (path.stat().st_mode & 0o777) if oldmode == newmode else (int(newmode, 8) & 0o777)
        changes[name] = (after, mode, oldoid)
    return changes


def revert(root, journal):
    for entry in reversed(json.loads(journal.read_text())):
        name, encoded, mode, gid, new_oid = entry
        require(product_file(name) or name in (VERSION, RECORD), 'Ungültiger Rücksetzpfad')
        path = root / name
        check_path(root, path)
        before = None if encoded is None else base64.b64decode(encoded, validate=True)
        current = path.read_bytes() if path.exists() else None
        if current == before and (current is None or stat.S_IMODE(path.stat().st_mode) == mode):
            continue
        require((blob_id(current) if current is not None else None) == new_oid,
                f'Zwischenzeitliche Änderung: /{name}')
        replace(path, before, mode, gid)
    replace(journal, None)


def install(root, state, changes):
    # Persist all originals before the first replacement, including both version markers.
    journal = state / 'rollback.json'
    entries = []
    for name, (after, mode, expected) in changes.items():
        path = root / name
        check_path(root, path)
        old, rights, gid = None, 0o644, None
        if path.exists():
            content = path.read_bytes()
            require(blob_id(content) == expected, f'Datei parallel geändert: /{name}')
            old = base64.b64encode(content).decode()
            info = path.stat()
            rights, gid = stat.S_IMODE(info.st_mode), info.st_gid
        else:
            require(expected == '0' * 40, f'Datei parallel entfernt: /{name}')
        entries.append([name, old, rights, gid, blob_id(after) if after is not None else None])
    replace(journal, json.dumps(entries).encode(), 0o600)
    try:
        for name, old, _, gid, _ in entries:
            path = root / name
            check_path(root, path)
            before = base64.b64decode(old) if old is not None else None
            require((path.read_bytes() if path.exists() else None) == before, f'Datei parallel geändert: /{name}')
            after, mode, _ = changes[name]
            replace(path, after, mode, gid)
        replace(journal, None)
    except Exception:
        if journal.exists():
            revert(root, journal)
        raise


def run(wanted, root=Path('/'), source=SOURCE, report=lambda phase: None):
    import fcntl
    state = root / STATE
    version = root / VERSION
    record = root / RECORD
    check_path(root, record)
    check_path(root, version)
    with (state / 'update.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        journal = state / 'rollback.json'
        if journal.exists():
            check_path(root, journal)
            revert(root, journal)
        local = parse_record(record.read_text())
        require(version.read_text().rstrip('\n') == local['version'], 'Lokale Versionsdateien widersprechen sich')
        if wanted == local:
            return {'state': 'current', 'version': local['version']}
        require(version_order(wanted['version']) > version_order(local['version']), 'Zielversion ist nicht neuer')
        cache = state / 'repository.git'
        check_path(root, cache / 'config')
        if not (cache / 'config').exists():
            git(state, 'init', '--bare', str(cache))
        report('download')
        git(cache, 'fetch', '--no-tags', '--no-recurse-submodules', source, f'+{MAIN}:{MAIN}')
        report('verify')
        commit = wanted['commit']
        require(git(cache, 'log', '-1', '--format=%H', MAIN, '--', 'version.txt').decode().strip() == commit,
                'Der freigegebene Stand hat sich geändert. Bitte erneut prüfen.')
        git(cache, 'merge-base', '--is-ancestor', local['commit'], commit)
        for entry in (local, wanted):
            oid = git(cache, 'rev-parse', entry['commit'] + ':version.txt').decode().strip()
            marker = blob(cache, oid, 128).decode('ascii')
            require(re.fullmatch(re.escape(entry['version']) + r'(?:\r?\n)?', marker),
                    'Die angegebene Version stimmt nicht mit version.txt überein')
        changes = difference(cache, local['commit'], commit, root)
        changes[VERSION] = ((wanted['version'] + '\n').encode(), 0o644, blob_id(version.read_bytes()))
        changes[RECORD] = ((json.dumps(wanted) + '\n').encode(), 0o644, blob_id(record.read_bytes()))
        report('install')
        install(root, state, changes)
        return {'state': 'updated', 'version': wanted['version'], 'commit': commit}


if __name__ == '__main__':
    try:
        require(len(sys.argv) == 1, 'Keine Argumente erlaubt')
        os.umask(0o022)
        wanted = parse_record(sys.stdin.buffer.read(256))
        result = run(wanted, report=lambda phase: print('INNOTUNE_PHASE', phase, file=sys.stderr, flush=True))
        print(json.dumps(result))
    except Exception as error:
        print(str(error), file=sys.stderr)
        print('{"state":"error"}')
        sys.exit(1)
