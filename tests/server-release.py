#!/usr/bin/env python3
"""Exercise a complete release build and installation on an isolated Debian root."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
src = importlib.util.spec_from_file_location("build", ROOT / "tools/build-server-release.py")
builder = importlib.util.module_from_spec(src)
src.loader.exec_module(builder)
up = builder.update


class ServerRelease(unittest.TestCase):
    def test_only_confirmed_asset(self):
        release = {"draft": False, "prerelease": False, "tag_name": "v1.2.3", "assets": [{
            "name": "innotune-rpi5_1.2.3_arm64.deb", "state": "uploaded", "size": 28,
            "digest": "sha256:" + "5" * 64}]}
        with patch.object(up, "api", return_value=release):
            with self.assertRaises(ValueError):
                up.release_asset("1.2.2")
            self.assertEqual(up.release_asset("1.2.3")[0], "available")
            release["assets"][0].pop("digest")
            self.assertEqual(up.release_asset("1.2.3")[0], "unavailable")

    @unittest.skipUnless(sys.platform == "linux", "Debian-Werkzeuge erforderlich")
    def test_debian(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source, out, isolated = (root / s for s in ("src", "out", "isolated"))
            for d in (source, out, isolated):
                d.mkdir()
            def git(*args):
                return subprocess.check_output(["git", "-C", str(source), *args], stderr=subprocess.DEVNULL)
            git("init", "--quiet")
            git("config", "user.name", "InnoTune Test")
            git("config", "user.email", "test@example.invalid")
            program = source / "rootfs/var/www/test-update.sh"
            program.parent.mkdir(parents=True)
            program.write_text("original\n")
            program.chmod(0o755)
            git("add", "rootfs")
            git("commit", "-qm", "base")
            base = git("rev-parse", "HEAD").decode().strip()
            program.write_text("release\n")
            git("add", "rootfs")
            git("commit", "-qm", "release")
            git("tag", "v0.2.0")
            with patch.object(builder, "ROOT", source):
                builder.build(base, "0.2.0", out)
            deb, = out.glob("*.deb")
            package, _ = up.package_files(deb, "--ctrl-tarfile", control=True)
            self.assertIn(b"Version: 0.2.0", package)
            manifest, hashes = up.package_files(deb, "--fsys-tarfile")
            name = "var/www/test-update.sh"
            self.assertEqual(json.loads(manifest), {name: [hashlib.sha256(b"original\n").hexdigest()]})
            self.assertEqual(hashes, {name: hashlib.sha256(b"release\n").hexdigest()})
            for invalid in ("etc/passwd", "opt/innotune/settings/test.sh", "var/www/../root", "var/www/InnoControl/log/secret", "root/.ssh/id"):
                self.assertFalse(up.product_file(invalid))
            if os.getuid() == 0:
                rootdb = isolated / "var/lib/dpkg"
                (rootdb / "info").mkdir(parents=True)
                (rootdb / "status").touch()
                before = isolated / name
                before.parent.mkdir(parents=True)
                before.write_text("custom configuration\n")
                query = ["dpkg-query", "--admindir=" + str(rootdb), "-L", up.PACKAGE]
                with self.assertRaisesRegex(ValueError, "Lokale Abweichung"):
                    up.validate(deb, "0.2.0", root=isolated, package_listing=query)
                before.write_text("original\n")
                up.validate(deb, "0.2.0", root=isolated, package_listing=query)
                subprocess.run(["dpkg", "--root=" + str(isolated), "--no-triggers", "--force-architecture",
                                "--install", str(deb)], check=True)
                self.assertEqual((isolated / name).read_bytes(), program.read_bytes())
                up.validate(deb, "0.2.0", root=isolated, package_listing=query)


if __name__ == "__main__":
    unittest.main()
