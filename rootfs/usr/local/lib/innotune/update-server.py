#!/usr/bin/python3 -I
"""Install one explicitly confirmed, content-verified InnoTune release on the Pi."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request


PACKAGE = "innotune-rpi5"
REPO = "sevelm/InnoTune-Rpi5"
API = f"https://api.github.com/repos/{REPO}/releases"
VERSION = Path("/var/www/version.txt")
MANIFEST = "usr/share/innotune-rpi5/files.json"
SEMVER = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
MAX_SIZE = 64 * 1024 * 1024
WEB_DIRS = {"api", "css", "directives", "images", "js", "lang", "phpcontrol", "phpmpd", "scripts", "subpages"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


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


def response(url):
    request = urllib.request.Request(url, headers={"User-Agent": "InnoTune-RPi5", "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(request, timeout=15)


def api(suffix):
    with response(API + suffix) as stream:
        raw = stream.read(1024 * 1024 + 1)
    require(len(raw) <= 1024 * 1024, "GitHub-Antwort zu groß")
    return json.loads(raw)


def release_asset(wanted):
    try:
        release = api("/latest")
    except urllib.error.HTTPError as error:
        if error.code == 404 and isinstance(api("?per_page=1"), list):
            return "none", None
        raise
    tag = release.get("tag_name")
    require(isinstance(tag, str) and re.fullmatch("v?" + SEMVER, tag) and
            release.get("draft") is False and release.get("prerelease") is False, "Ungültige Freigabe")
    require(tag.removeprefix("v") == wanted, "Die Freigabe hat sich geändert. Bitte erneut prüfen.")
    name = f"{PACKAGE}_{wanted}_arm64.deb"
    matches = [a for a in release["assets"] if a.get("name") == name]
    if len(matches) != 1:
        return "unavailable", None
    asset = matches[0]
    size, digest = asset.get("size"), asset.get("digest")
    if (asset.get("state") != "uploaded" or not isinstance(size, int) or not 0 < size <= MAX_SIZE
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest or "")):
        return "unavailable", None
    return "available", (f"https://github.com/{REPO}/releases/download/{tag}/{name}", size, digest[7:])


def download(asset, dest):
    url, size, expected = asset
    total, checksum = 0, hashlib.sha256()
    with response(url) as stream, dest.open("xb") as out:
        while chunk := stream.read(128 * 1024):
            total += len(chunk)
            require(total <= size, "Download zu groß")
            checksum.update(chunk)
            out.write(chunk)
    require(total == size and checksum.hexdigest() == expected, "Paket-Prüfsumme stimmt nicht")


def package_files(deb, flag, control=False):
    seen, extracted, metadata = set(), {}, b""
    total = 0
    with subprocess.Popen(["dpkg-deb", flag, str(deb)], stdout=subprocess.PIPE) as proc:
        try:
            with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
                for entry in archive:
                    name = entry.name.removeprefix("./")
                    require(name not in seen and len(seen) < 10000, "Wiederholter oder zu großer Paketinhalt")
                    seen.add(name)
                    if name in ("", ".") and entry.isdir():
                        continue
                    p = PurePosixPath(name)
                    require(not p.is_absolute() and ".." not in p.parts and p.as_posix() == name,
                            "Unzulässiger Paketpfad")
                    require(entry.uid == 0 and entry.gid == 0 and entry.mode & 0o7022 == 0, "Ungültige Dateirechte")
                    if entry.isdir():
                        require(not control and (product_file(name + "/example.py") or name in (
                            "var", "var/www", "var/www/InnoControl", "var/www/phpcontrol", "var/www/create_asound", "var/www/create_linein",
                            "usr", "usr/local", "usr/local/lib", "usr/share", "usr/share/innotune-rpi5")),
                            "Unzulässiges Paketverzeichnis")
                        continue
                    require(entry.isreg(), "Paket enthält eine Verknüpfung oder Gerätedatei")
                    total += entry.size
                    require(total <= (96 * 1024 if control else 128 * 1024 * 1024), "Paketinhalt zu groß")
                    require((name == "control") if control else (product_file(name) or name == MANIFEST),
                            "Paket enthält unerwartete Dateien")
                    source = archive.extractfile(entry)
                    if control or name == MANIFEST:
                        require(entry.size < 1024 * 1024, "Paketbeschreibung zu groß")
                        metadata = source.read()
                    else:
                        extracted[name] = hashlib.file_digest(source, "sha256").hexdigest()
            require(proc.wait() == 0, "Debian-Paket unlesbar")
        finally:
            if proc.poll() is None:
                proc.kill()
    return metadata, extracted


def file_hash(path):
    if not path.exists():
        return None
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def validate(deb, wanted, *, root=Path("/"), package_listing=None):
    control, _ = package_files(deb, "--ctrl-tarfile", control=True)
    fields = dict(line.split(": ", 1) for line in control.decode().splitlines() if line)
    require(set(fields) == {"Package", "Architecture", "Version", "Maintainer", "Description"} and
            (fields["Package"], fields["Architecture"], fields["Version"]) == (PACKAGE, "arm64", wanted),
            "Paketname, Architektur oder Version stimmen nicht")
    data, files = package_files(deb, "--fsys-tarfile")
    previous = json.loads(data)
    require(isinstance(previous, dict) and set(previous) == set(files), "Unvollständige Dateiliste")
    for name, new_hash in files.items():
        path = root / name
        require(path.resolve() == path, "Am Ziel liegt eine unerwartete Verknüpfung")
        for directory in path.parents:
            if directory.exists():
                info = directory.stat()
                require(info.st_uid == 0 and info.st_mode & 0o022 == 0, "Programmverzeichnis ist beschreibbar")
            if directory == root:
                break
        require(isinstance(previous[name], list), "Ungültige Referenz-Prüfsummen")
        require(file_hash(path) in [new_hash, *previous[name]], f"Lokale Abweichung: /{name}")
    if package_listing is None:
        package_listing = ["dpkg-query", "-L", PACKAGE]
    own = subprocess.run(package_listing, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    if own.returncode == 0:
        for name in own.stdout.splitlines():
            path = root / name.lstrip("/")
            if path.is_file() or path.is_symlink():
                require(name.lstrip("/") in {*files, MANIFEST}, "Das Paket würde eine frühere Programmdatei entfernen")


def run(wanted):
    import fcntl
    require(re.fullmatch(SEMVER, wanted), "Ungültige Zielversion")
    require(subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip() == "arm64", "ARM64 erforderlich")
    with open("/run/innotune-server-update.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        local = VERSION.read_text().strip().removeprefix("v")
        require(re.fullmatch(SEMVER, local), "Unbekannte installierte Version")
        if tuple(map(int, local.split("."))) >= tuple(map(int, wanted.split("."))):
            return {"state": "current", "version": local}
        state, asset = release_asset(wanted)
        if state != "available":
            return {"state": state, "version": local}
        with tempfile.TemporaryDirectory(prefix="innotune-release-") as work:
            deb = Path(work) / "innotune.deb"
            download(asset, deb)
            validate(deb, wanted)
            subprocess.run(["dpkg", "--no-triggers", "--refuse-downgrade", "--install", str(deb)],
                           stdout=sys.stderr, check=True)
        with tempfile.NamedTemporaryFile(dir=VERSION.parent, delete=False) as out:
            tmp = Path(out.name)
            try:
                out.write((wanted + "\n").encode())
                out.flush()
                os.fchmod(out.fileno(), 0o644)
                os.fsync(out.fileno())
                out.close()
                tmp.replace(VERSION)
            finally:
                tmp.unlink(missing_ok=True)
        return {"state": "updated", "version": wanted}


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 1, "Keine Argumente erlaubt")
        print(json.dumps(run(sys.stdin.read(48).strip())))
    except Exception as error:
        print(str(error), file=sys.stderr)
        print('{"state":"error"}')
        sys.exit(1)
