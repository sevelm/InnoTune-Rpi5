#!/usr/bin/python3 -I
"""Install the approved InnoPlayMobile snapshot on the local Raspberry Pi."""
import ctypes
import errno
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request

# Isolated Python deliberately ignores PYTHONPATH and the invoking user's directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mobile_compat import prepare


LIVE = Path('/usr/share/squeezeboxserver/HTML/m')
STATE = Path('/var/lib/innotune/mobile-update')
MARKER = '.innotune-mobile.json'
LAYOUT = 3
BRANCH = 'https://api.github.com/repos/sevelm/InnoPlayMobile/git/ref/heads/master'
ARCHIVE = 'https://codeload.github.com/sevelm/InnoPlayMobile/tar.gz/'
OID = re.compile(r'[0-9a-f]{40}')
TREE = re.compile(r'[0-9a-f]{64}')
ENTRY = re.compile(r'innotune-[0-9a-f]{64}\.html')
POINTER = 'innotune-entry.txt'
WRAPPER = b'[% entry = INSERT "innotune-entry.txt"; PROCESS $entry %]'
MIB = 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError('Unerwartete Weiterleitung beim Mobile-Download.')


def bounded_copy(source, destination, limit, deadline=None):
    size = 0
    while True:
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError('Zeitlimit beim Mobile-Download.')
        block = source.read(64 * 1024)
        if not block:
            break
        size += len(block)
        if size > limit:
            raise ValueError('Das Mobile-Archiv überschreitet die Größenbegrenzung.')
        destination.write(block)


def download(url, output, limit):
    req = urllib.request.Request(url, headers={'User-Agent': 'InnoTune-Rpi5-Mobile'})
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=12) as result:
        bounded_copy(result, output, limit, time.monotonic() + 65)
    output.seek(0)


def check_head(commit):
    with tempfile.TemporaryFile() as document:
        download(BRANCH, document, MIB)
        ref = json.load(document)
        if (ref.get('ref') != 'refs/heads/master' or ref['object'].get('type') != 'commit'
                or ref['object'].get('sha') != commit):
            raise ValueError('Die freigegebene Mobile-Version hat sich geändert. Bitte erneut prüfen.')


def unpack(archive, commit, stage):
    top = 'InnoPlayMobile-' + commit
    count = 0
    content_size = 0
    with tarfile.open(fileobj=archive, mode='r:') as tar:
        for item in tar:
            count += 1
            parts = PurePosixPath(item.name).parts
            if count > 10000 or not parts or parts[0] != top or '..' in parts or '\\' in item.name:
                raise ValueError('Ungültiger Pfad im Mobile-Archiv.')
            if len(parts) < 3 or parts[1] != 'm':
                continue
            rel = parts[2:]
            if (MARKER in rel or '.git' in rel or item.sparse is not None
                    or item.type not in (tarfile.DIRTYPE, tarfile.REGTYPE, tarfile.AREGTYPE)):
                raise ValueError('Unzulässiger Dateityp im Mobile-Archiv.')
            target = stage.joinpath(*rel)
            if item.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                content_size += item.size
                if item.size < 0 or content_size > 96 * MIB:
                    raise ValueError('Ungültige Dateigröße im Mobile-Archiv.')
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(item) as src, target.open('xb') as dst:
                    shutil.copyfileobj(src, dst)
    if not (stage / 'index.html').is_file() or not (stage / 'mf7.js').is_file():
        raise ValueError('Das Archiv enthält keinen vollständigen InnoPlayMobile-Skin.')


def fetch_snapshot(commit, stage):
    check_head(commit)
    with tempfile.TemporaryFile() as packed, tempfile.TemporaryFile() as archive:
        download(ARCHIVE + commit, packed, 32 * MIB)
        with gzip.GzipFile(fileobj=packed) as source:
            bounded_copy(source, archive, 96 * MIB)
        archive.seek(0)
        unpack(archive, commit, stage)


def fingerprint(root):
    digest = hashlib.sha256()
    paths = sorted(root.rglob('*'), key=lambda p: p.relative_to(root).as_posix().encode())
    for path in paths:
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError('Die installierte Oberfläche enthält einen unerwarteten Dateityp.')
        if path.is_dir() or path == root / MARKER:
            continue
        digest.update(path.relative_to(root).as_posix().encode() + b'\0')
        with path.open('rb') as f:
            digest.update(hashlib.file_digest(f, 'sha256').digest())
    return digest.hexdigest()


def exchange(first, second):
    # Both names remain usable throughout. If this FS lacks RENAME_EXCHANGE, do nothing.
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    if rename(-100, os.fsencode(first), -100, os.fsencode(second), 2) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def installed(live):
    marker = live / MARKER
    if not marker.exists() or marker.is_symlink():
        raise ValueError('Der installierte Stand von InnoPlayMobile wurde noch nicht erfasst.')
    record = json.loads(marker.read_text())
    if not OID.fullmatch(record['commit']) or not TREE.fullmatch(record['tree']):
        raise ValueError('Ungültiger installierter Mobile-Stand.')
    return record


def prepare_entry(stage, previous):
    """Keep LMS's cached entry stable while changing the rendered content on every update."""
    for path in stage.iterdir():
        if path.name.startswith('index.html.') or path.name == POINTER or ENTRY.fullmatch(path.name):
            raise ValueError('Der Skin enthält eine eigene Sprach- oder Einstiegsdatei. Bitte prüfen.')
    index = stage / 'index.html'
    script_hash = hashlib.sha256((stage / 'mf7.js').read_bytes()).hexdigest().encode()
    html, count = re.subn(rb'(mf7\.js\?v=[\w.-]+&amp;innotune=)1(?=")', rb'\g<1>' + script_hash,
                          index.read_bytes())
    if count != 1:
        raise ValueError('Die Versionskennung von mf7.js fehlt oder ist nicht eindeutig.')
    entry = 'innotune-' + hashlib.sha256(html).hexdigest() + '.html'
    (stage / entry).write_bytes(html)
    if previous is not None:
        old = (previous / POINTER).read_text('ascii')
        if not ENTRY.fullmatch(old):
            raise ValueError('Die vorhandene Mobile-Einstiegsdatei ist ungültig.')
        if old != entry:
            # A request may have read the previous pointer just before the atomic directory swap.
            shutil.copyfile(previous / old, stage / old)
    (stage / POINTER).write_bytes(entry.encode())
    index.write_bytes(WRAPPER)
    (stage / 'index.html.de').write_bytes(WRAPPER)


def transaction(mode, commit, expected, live, state, report=lambda phase: None):
    if not OID.fullmatch(commit) or (mode == 'initialize' and not TREE.fullmatch(expected)):
        raise ValueError('Ungültiger Mobile-Versionsstand.')
    if not live.is_dir() or live.is_symlink() or state.is_symlink():
        raise ValueError('Unerwartetes Installationsverzeichnis.')
    state.mkdir(parents=True, exist_ok=True)
    with (state / 'update.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        marker = live / MARKER
        pointer = state / 'installed.json'
        if pointer.is_symlink():
            if pointer.readlink() != marker:
                raise ValueError('Ungültiger Verweis auf den Mobile-Stand.')
        elif mode == 'initialize' and not pointer.exists():
            pointer.symlink_to(marker)
        else:
            raise ValueError('Die Mobile-Versionsdatei fehlt oder wurde verändert.')

        before = fingerprint(live)
        previous = None
        if mode == 'apply' or marker.exists():
            local = installed(live)
            if local['tree'] != before:
                raise ValueError('Der installierte Skin wurde lokal geändert. Update angehalten.')
            layout = local.get('layout', 1)
            if type(layout) is not int or layout not in (1, 2, LAYOUT):
                raise ValueError('Unbekannter Installationsstand des mobilen Skins.')
            if layout >= 2:
                previous = live
            if local['commit'] == commit and layout == LAYOUT:
                return {'state': 'current', 'commit': commit}
            if mode == 'initialize' and local['commit'] != commit:
                raise ValueError('Der Skin wurde bereits mit einer anderen Version initialisiert.')
        elif expected != before:
            raise ValueError('Der vorhandene Skin entspricht nicht der geprüften Ausgangsversion.')

        # Outside the published HTML tree, on the same filesystem as the live skin.
        with tempfile.TemporaryDirectory(prefix='.innotune-mobile-', dir=live.parent.parent) as temp:
            stage = Path(temp) / 'm'
            if mode == 'initialize' and not marker.exists():
                shutil.copytree(live, stage, symlinks=True)
            else:
                stage.mkdir()
                report('download')
                fetch_snapshot(commit, stage)
            report('verify')
            prepare(stage)
            prepare_entry(stage, previous)
            after = fingerprint(stage)
            (stage / MARKER).write_text(json.dumps({'commit': commit, 'tree': after, 'layout': LAYOUT}) + '\n')
            # Detect any edit made during the network request or while preparing the skin.
            if fingerprint(live) != before:
                raise ValueError('InnoPlayMobile wurde während des Updates geändert.')
            report('install')
            exchange(stage, live)
        return {'state': 'updated', 'commit': commit}


def main(args):
    os.umask(0o022)
    if args == ['apply']:
        commit = sys.stdin.buffer.read(42)
        if not re.fullmatch(rb'[0-9a-f]{40}\n?', commit):
            raise ValueError('Bitte zuerst die aktuelle Version prüfen.')
        return transaction('apply', commit.decode().strip(), '', LIVE, STATE,
                           report=lambda phase: print('INNOTUNE_PHASE', phase, file=sys.stderr, flush=True))
    if len(args) == 3 and args[0] == 'initialize':
        return transaction('initialize', args[1], args[2], LIVE, STATE)
    raise ValueError('Ungültiger Aufruf.')


if __name__ == '__main__':
    try:
        print(json.dumps(main(sys.argv[1:])))
    except Exception as exc:
        text = str(exc) if isinstance(exc, ValueError) else 'InnoPlayMobile konnte nicht aktualisiert werden.'
        if isinstance(exc, OSError) and exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
            text = 'Ein Mobile-Update läuft bereits.'
        print(json.dumps({'state': 'error', 'message': text}))
        sys.exit(1)
