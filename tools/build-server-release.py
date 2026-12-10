#!/usr/bin/env python3
"""Build a data-only Pi update from tagged Git trees on Debian."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
module = importlib.util.spec_from_file_location("innotune_update", ROOT / "rootfs/usr/local/lib/innotune/update-server.py")
update = importlib.util.module_from_spec(module)
module.loader.exec_module(update)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def programs(ref):
    result = {}
    for row in git("ls-tree", "-r", "-z", ref, "--", "rootfs/").split(b"\0"):
        if not row:
            continue
        meta, name = row.decode().split("\t", 1)
        name = name.removeprefix("rootfs/")
        if update.product_file(name):
            mode, kind, oid = meta.split()
            update.require(kind == "blob" and mode in ("100644", "100755"), f"Reguläre Datei erwartet: {name}")
            result[name] = (mode, oid)
    return result


def build(baseline, version, out):
    update.require(re.fullmatch(update.SEMVER, version), "Versionsformat X.Y.Z erforderlich")
    target = "v" + version
    subprocess.run(["git", "-C", str(ROOT), "merge-base", "--is-ancestor", baseline, target], check=True)
    tags = git("tag", "--merged", target).decode().splitlines()
    versions = sorted([s for s in tags if re.fullmatch("v" + update.SEMVER, s)],
                      key=lambda tag: tuple(map(int, tag[1:].split("."))))
    update.require(versions and versions[-1] == target, "Ziel muss der höchste erreichbare stabile Tag sein")
    refs = [baseline] + versions
    states = [programs(ref) for ref in refs]
    changed = {name for state in states for name in state if any(s.get(name) != state[name] for s in states)}
    update.require(all(name in states[-1] for name in changed), "Entfernte Programmdateien benötigen eine geprüfte Migration")
    dest = out / f"{update.PACKAGE}_{version}_arm64.deb"
    update.require(out.is_dir() and not dest.exists(), "Ausgabe fehlt oder Paket schon vorhanden")
    with tempfile.TemporaryDirectory(dir=out) as work:
        tree = Path(work) / "pkg"
        tree.mkdir(mode=0o755)
        history = {}
        for name in sorted(changed):
            mode, oid = states[-1][name]
            dst = tree / name
            dst.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            dst.write_bytes(git("cat-file", "blob", oid))
            dst.chmod(int(mode[-3:], 8))
            prior = {s[name][1] if name in s else None for s in states[:-1]}
            history[name] = [hashlib.sha256(git("cat-file", "blob", item)).hexdigest() if item else None
                             for item in sorted(prior, key=lambda x: x or "")]
        manifest = tree / update.MANIFEST
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps(history, sort_keys=True) + "\n")
        control = tree / "DEBIAN/control"
        control.parent.mkdir()
        control.write_text(f"Package: {update.PACKAGE}\nVersion: {version}\nArchitecture: arm64\n"
                           "Maintainer: InnoTune <office@innotune.at>\nDescription: InnoTune Raspberry Pi 5 application update\n")
        deb = Path(work) / "release.deb"
        subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(tree), str(deb)], check=True)
        update.package_files(deb, "--ctrl-tarfile", control=True)
        metadata, actual = update.package_files(deb, "--fsys-tarfile")
        update.require(set(actual) == set(json.loads(metadata)), "Paketinhalt stimmt nicht mit Manifest überein")
        deb.rename(dest)
    print(dest)


if __name__ == "__main__":
    os.umask(0o022)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", help="Commit des erstmals mit diesem Updater ausgelieferten 0.1.0-Standes")
    parser.add_argument("version", help="X.Y.Z, muss als lokaler Tag vX.Y.Z existieren")
    parser.add_argument("outdir", type=Path)
    args = parser.parse_args()
    build(args.baseline, args.version, args.outdir.resolve())
