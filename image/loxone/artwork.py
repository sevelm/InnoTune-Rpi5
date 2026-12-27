"""Short LAN cover URLs for clients which decode the LMS imageproxy path."""
import asyncio
from collections import OrderedDict
from hashlib import sha256
import http.client
import re
from time import monotonic
from urllib.parse import unquote, urlsplit

MAX_IMAGE = 1024 * 1024
MAX_BYTES = 5 * MAX_IMAGE


def proxy_path(value):
    # Only existing image references from LMS. A client can only send a digest.
    path = str(value or "").lstrip("/")
    if len(path) > 1600 or not re.fullmatch(r"imageproxy/[A-Za-z0-9._%~!()+,=-]+/image\.(?:jpg|jpeg|png|webp|gif)", path, re.I):
        return ""
    source = unquote(path.split("/")[1])
    try:
        parts = urlsplit(source)
        if parts.scheme not in ("https", "http") or not parts.hostname or parts.username:
            return ""
    except ValueError:
        return ""
    if any(ord(x) < 32 for x in source):
        return ""
    # Unscaled RadioNet images often return a redirect to the original
    # site. Request the scaled file so LMS returns the picture itself.
    ext = "png" if path.lower().endswith(".png") else "jpg"
    return "/" + path.rsplit("/", 1)[0] + "/image_300x300." + ext


def fetch(path):
    conn = http.client.HTTPConnection("127.0.0.1", 9000, timeout=3)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        if response.status != 200:
            return
        data = response.read(MAX_IMAGE + 1)
        if not 64 <= len(data) <= MAX_IMAGE:
            return
        for magic, mime in ((b"\xff\xd8\xff", b"image/jpeg"), (b"\x89PNG\r\n\x1a\n", b"image/png"),
                            (b"GIF8", b"image/gif")):
            if data.startswith(magic):
                return mime, data
        if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            return b"image/webp", data
    except (OSError, ValueError, http.client.HTTPException):
        return
    finally:
        conn.close()


class Artwork:
    def __init__(self, host):
        self.base = f"http://{host}:7091/cover/"
        self.paths = OrderedDict()
        self.images = OrderedDict()
        self.size = 0
        self.limit = asyncio.Semaphore(3)
        self.pending = {}

    def url(self, *sources):
        paths = tuple(dict.fromkeys(filter(None, map(proxy_path, sources))))
        if not paths:
            return ""
        # Version the URLs so old no-Vary responses cannot mask the CORS variant.
        key = sha256(("v2\n" + "\n".join(paths)).encode()).hexdigest()[:24]
        self.paths[key] = paths
        self.paths.move_to_end(key)
        if len(self.paths) > 4096:
            self.paths.popitem(last=False)
        return self.base + key

    async def _load(self, path):
        async with self.limit:
            result = await asyncio.to_thread(fetch, path)
        length = len(result[1]) if result else 0
        self.images[path] = (monotonic() + (900 if result else 30), result, length)
        self.size += length
        while self.size > MAX_BYTES or len(self.images) > 128:
            self.size -= self.images.popitem(last=False)[1][2]
        return result

    async def get(self, key):
        for path in self.paths.get(key, ()):
            if path in self.images:
                expiry, result, length = self.images.pop(path)
                if expiry > monotonic():
                    self.images[path] = expiry, result, length
                    if result:
                        return result
                    continue
                self.size -= length
            if path not in self.pending:
                task = self.pending[path] = asyncio.create_task(self._load(path))
                task.add_done_callback(lambda _, name=path: self.pending.pop(name, None))
            result = await asyncio.shield(self.pending[path])
            if result:
                return result
