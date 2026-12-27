"""Build the isolated zipapp from the modules already installed on the development PC."""
from base64 import urlsafe_b64encode
from hashlib import sha256
from importlib.metadata import distribution
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent


def bundle():
    buf = BytesIO()
    with ZipFile(buf, "w") as archive:
        def add(name, data):
            archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)

        add("__main__.py", b"from gateway import main\nmain()\n")
        for script in ("gateway.py", "players.py", "media.py", "zones.py", "radio.py", "artwork.py"):
            add(script, (HERE / script).read_bytes().replace(b"\r\n", b"\n"))
        for name, version in (("wsproto", "1.3.2"), ("h11", "0.16.0")):
            dist = distribution(name)
            if dist.version != version:
                raise ValueError(f"{name} {version} required")
            for f in sorted(dist.files):
                entry = str(f).replace("\\", "/")
                if entry.startswith(f"{name}/") and entry.endswith(".py") and "/tests/" not in entry:
                    target = entry
                elif ".dist-info/licenses/LICENSE" in entry:
                    target = f"licenses/{name}-{version}.txt"
                else:
                    continue
                data = f.read_binary()
                digest = urlsafe_b64encode(sha256(data).digest()).decode().rstrip("=")
                if not f.hash or f.hash.mode != "sha256" or f.hash.value != digest:
                    raise ValueError(f"Package verification failed for {entry}")
                add(target, data)
            for filename in (f"{name}/__init__.py", f"licenses/{name}-{version}.txt"):
                archive.getinfo(filename)
    return buf.getvalue()


if __name__ == "__main__":
    data = bundle()
    (HERE / "gateway.pyz").write_bytes(data)
    print(f"{len(data)} bytes, SHA-256 {sha256(data).hexdigest()}")
