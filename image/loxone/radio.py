"""Browse the existing Lyrion radio directories through a connected player."""
import asyncio
from collections import OrderedDict
from hashlib import sha256
import re
from time import monotonic
from urllib.parse import parse_qs, unquote, urlsplit

from players import Unavailable, number


def short_id(value):
    return sha256(value.encode()).hexdigest()[:16]


def external(url):
    if not isinstance(url, str) or not url or len(url) > 2048 or any(ord(x) < 32 for x in url):
        return False
    try:
        parts = urlsplit(url)
        path = unquote(parts.path).lower()
        return (parts.scheme in ("http", "https", "mms", "icy") and bool(parts.hostname)
                and parts.username is None and "/soundfiles/" not in path
                and not path.startswith(("/speech/", "/media/soundfiles/")))
    except ValueError:
        return False


def is_radio(row):
    if not external(row.get("url")) or number(row.get("duration")):
        return False
    parts = urlsplit(row["url"])
    if parts.hostname == "opml.radiotime.com":
        # TuneIn also returns podcast episodes, adverts and other audio.
        return bool(re.fullmatch(r"s\d+", parse_qs(parts.query).get("id", [""])[0]))
    return True


def station_key(row):
    parts = urlsplit(row["url"])
    if parts.hostname == "opml.radiotime.com":
        return "tunein:" + parse_qs(parts.query).get("id", [""])[0]
    return row["url"]


def normalized(text):
    return re.sub(r"\W+", "", text.casefold().replace("ö", "oe").replace("ä", "ae").replace("ü", "ue"))


def station_name(row):
    return str(row.get("name", "")).split(" (", 1)[0].strip()


def canonical_name(row):
    name = normalized(station_name(row)).removeprefix("orf")
    return re.sub(r"^(?:hitradio|radio)(?=oe[13]$|fm4$)", "", name)


def distinct(rows):
    seen = set()
    for row in rows:
        key = station_key(row)
        name = canonical_name(row)
        if key in seen or name in seen:
            continue
        seen.update((key, name))
        yield row


ROOT = {"local": ("Lokale Sender", "1"), "countries": ("Länder", "4"), "genres": ("Musikrichtungen", "2")}
# The classic web client treats every getradios entry as a folder.
SERVICES = {"local": "local", "world": "countries", "music": "genres"}
COUNTRIES = {"Austria": "Österreich", "Germany": "Deutschland", "Switzerland": "Schweiz",
             "Italy": "Italien", "France": "Frankreich", "United Kingdom": "Großbritannien",
             "United States": "USA", "Netherlands": "Niederlande", "Spain": "Spanien",
             "Czech Republic": "Tschechien", "Slovenia": "Slowenien", "Hungary": "Ungarn"}


class Radio:
    def __init__(self, players):
        self.p = players
        self.branches = {}
        self.entries = OrderedDict()
        self.pages = OrderedDict()
        self.inflight = {}
        self.limit = asyncio.Semaphore(2)

    def remember(self, row):
        key = "r" + short_id(station_key(row))
        self.entries[key] = row
        self.entries.move_to_end(key)
        if len(self.entries) > 3000:
            self.entries.popitem(last=False)
        return key

    async def _query(self, args):
        # LMS requires a real player even for read-only directory queries.
        zone = next((self.p.zones[i] for i in sorted(self.p.online) if i in self.p.zones), None)
        if not zone:
            await self.p.refresh_all(2)
            zone = next((self.p.zones[i] for i in sorted(self.p.online) if i in self.p.zones), None)
        if not zone:
            raise Unavailable()
        async with self.limit:
            result = await self.p.call(zone["player"], list(args))
        if "loop_loop" not in result and number(result.get("count")) != 0:
            raise Unavailable()
        rows = [r for r in result.get("loop_loop", []) if isinstance(r, dict)]
        self.pages[args] = (monotonic() + (300 if rows else 15), rows)
        while len(self.pages) > 24:
            self.pages.popitem(last=False)
        return rows

    async def query(self, *args):
        expiry, rows = self.pages.get(args, (0, []))
        if monotonic() < expiry:
            self.pages.move_to_end(args)
            return rows
        if args not in self.inflight:
            task = self.inflight[args] = asyncio.create_task(self._query(args))
            task.add_done_callback(lambda t: self._done(args, t))
        try:
            return await asyncio.wait_for(asyncio.shield(self.inflight[args]), 4)
        except (TimeoutError, Unavailable):
            return rows

    def _done(self, args, task):
        self.inflight.pop(args, None)
        if not task.cancelled():
            task.exception()

    async def folder(self, key):
        if key in ROOT:
            folder = ROOT[key][1]
        elif re.fullmatch(r"b[0-9a-f]{16}", key):
            # Re-resolve the name instead of trusting a stale numeric plugin index.
            parent = None
            for name in ("countries", "genres"):
                if key in self._folders(name):
                    parent = name
                    break
            if not parent:
                raise Unavailable()
            await self.folder(parent)
            folder = self._folders(parent).get(key)
            if not folder:
                raise Unavailable()
        else:
            raise Unavailable()
        rows = await self.query("radionet", "items", 0, 200, "want_url:1", "item_id:" + folder)
        if key in ("countries", "genres"):
            folders = {}
            display = []
            for row in rows:
                if not number(row.get("hasitems")) or not re.fullmatch(folder + r"\.\d+", str(row.get("id"))):
                    continue
                title = re.sub(r"\s*\(\d+\)$", "", str(row.get("name", ""))).strip()
                if not title:
                    continue
                token = "b" + short_id(key + ":" + title)
                folders[token] = row["id"]
                display.append((token, COUNTRIES.get(title, title) if key == "countries" else title, None))
            self._folders(key).clear()
            self._folders(key).update(folders)
            if key == "countries":
                priority = {"Österreich": 0, "Deutschland": 1, "Schweiz": 2}
                display.sort(key=lambda t: (priority.get(t[1], 3), t[1].casefold()))
            return display
        return [(self.remember(row), row["name"], row) for row in rows
                if row.get("name") and number(row.get("isaudio")) and is_radio(row)]

    def _folders(self, key):
        return self.branches.setdefault(key, {})

    async def search(self, text):
        if len(text.strip()) < 2:
            return []
        rn, tunein = await asyncio.gather(
            self.query("radionet", "items", 0, 50, "want_url:1", "item_id:0", "search:" + text),
            self.query("search", "items", 0, 80, "want_url:1",
                       "search:" + re.sub(r"(?i)\bö3\b", "OE3", text)))
        candidates = [r for r in rn + tunein if number(r.get("isaudio")) and is_radio(r) and r.get("name")]
        needle = normalized(text)
        def rank(row):
            name = canonical_name(row)
            return (name != needle, not name.startswith(needle), needle not in name)
        # TuneIn can return unrelated results that match only a number,
        # for example a station containing "1" for "BBC Radio 1".
        words = [normalized(word) for word in text.split()]
        def matches(row):
            name = normalized(row["name"])
            if re.fullmatch(r"oe[13]|fm4", needle):
                return re.search(needle + r"(?!\d)", name) is not None
            return needle in name or all(word in name for word in words)
        return sorted(filter(matches, candidates), key=rank)
