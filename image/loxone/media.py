"""Radio and saved Lyrion playlists for the classic Loxone music block."""
import asyncio
from pathlib import Path
import re
from urllib.parse import unquote

from artwork import Artwork, proxy_path
from players import Unavailable, number
from radio import ROOT, Radio, canonical_name, distinct, external, is_radio, normalized, short_id, station_key


def label(value):
    s = str(value or "")[:256]
    if re.match(r"^(?:\w+://|/)", s):
        return ""
    return "".join(ch for ch in s if ch >= " " and ch not in "<>")


def item(index, key, name, kind, cover="", **fields):
    # The classic client uses one-based positions but zero-based page offsets.
    name = label(name) or "Radio"
    return dict(type=kind, slot=index + 1, qindex=index + 1, audiopath=key, id=key,
                uniqueId=key, name=name, title=name, coverurl=cover, thumbnail=cover, **fields)


def page(items, start, size, key=None, total=None):
    if total is None:
        total = len(items)
        items = items[start:None if size is None else start + size]
    data = dict(start=start, totalitems=total, items=items)
    if key is not None:
        data["id"] = key
    return [data]


def favorite_id(row):
    # LMS regenerates the first part of its item_id on EVERY browse.
    return "f" + short_id(row["url"])


class Catalog:
    def __init__(self, players, host):
        self.p = players
        self.base = f"http://{host}:9000"
        self.art = Artwork(host)
        self.radio = Radio(players)
        self.mpd = Path("/var/lib/mpd/playlists")
        self.root = Path("/media")
        self.slots = {}
        self.chosen = {}
        self.favs = []
        self.favorite_lock = asyncio.Lock()

    def gong(self):
        # The private central player is only needed for the doorbell command.
        path = self.mpd / "Gong.m3u"
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= 65536:
            root = self.root.resolve()
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                audio = (root / line).resolve()
                if (audio.is_relative_to(root) and audio.is_file() and
                        audio.suffix.lower() in {".mp3", ".flac", ".wav", ".m4a", ".ogg", ".aac", ".opus"}):
                    return audio.as_uri()
                break
        raise Unavailable()

    async def _read_favorites(self):
        raw = await self.p.call("", ["favorites", "items", 0, 100, "want_url:1"])
        self.favs = [r for r in raw.get("loop_loop", []) if number(r.get("isaudio")) and is_radio(r)
                     and re.fullmatch(r"[a-fA-F0-9.]{1,80}", str(r.get("id", "")))]
        return raw

    async def favorites(self):
        async with self.favorite_lock:
            await self._read_favorites()
            return self.favs

    def _station_for_save(self, token):
        # A running stream can outlive the browse cache or an adapter restart.
        station = self.radio.entries.get(token)
        if station and is_radio(station):
            return station
        for i, current in self.p.states.items():
            if current.get("audiopath") != token or i not in self.p.online:
                continue
            track = (self.p.raw[i].get("playlist_loop") or [{}])[0]
            if is_radio(track) and token == "r" + short_id(station_key(track)):
                return dict(url=track["url"], name=current.get("station"))
        raise Unavailable()

    async def change_favorite(self, token, remove=False):
        # Only LMS radio URLs resolved locally. Never accept a URL, item index,
        # or filesystem path from a client. Keep all other LMS entries intact.
        async with self.favorite_lock:
            raw = await self._read_favorites()
            matches = [r for r in self.favs if favorite_id(r) == token]
            if remove:
                if len(matches) != 1 or "?sessionid" in matches[0]["url"].lower():
                    raise Unavailable()
                await self.p.call("", ["favorites", "delete", "url:" + matches[0]["url"]])
                await self._read_favorites()
                if any(favorite_id(r) == token for r in self.favs):
                    raise Unavailable()
            else:
                if matches:
                    return
                station = self._station_for_save(token)
                name = label(station.get("name")).strip()
                if not name or len(raw.get("loop_loop", [])) >= 100:
                    raise Unavailable()
                # The same station can be a TuneIn favorite and a RadioNet
                # stream. Use the same identity as the combined radio search.
                identity = canonical_name(station)
                if any(station_key(r) == station_key(station)
                       or (identity and canonical_name(r) == identity) for r in self.favs):
                    return
                args = ["favorites", "add", "url:" + station["url"], "title:" + name]
                icon = proxy_path(station.get("image"))
                if icon:
                    args.append("icon:" + unquote(icon.split("/")[2]))
                await self.p.call("", args)
                await self._read_favorites()
                if not any(station_key(r) == station_key(station) for r in self.favs):
                    raise Unavailable()
            self.p.publish({"favoriteschanged_event": []})
            self.p.publish({"roomfavchanged_event": [{"playerid": i} for i in self.p.zones]})
            for i in self.p.online:
                self.p.changed(i)

    def favorite_item(self, k, row, zone=False):
        return item(k, favorite_id(row), row.get("name"), 4 if zone else 5,
                    self.art.url(row.get("image")), plus=True)

    def source(self, i, data):
        track = (data.get("playlist_loop") or [{}])[0]
        uri = track.get("url")
        if not external(uri):
            return 0, None
        # LMS tag N carries the station even when current_title changes
        # to artist and song or the CDN redirects to a different stream.
        name = track.get("remote_title") or data.get("current_title")
        for k, row in enumerate(self.favs, 1):
            if uri == row.get("url") or (name and row.get("name") == name):
                return k, row
        # A TuneIn favorite may resolve to a different stream URL. Bind only
        # to the result of that selection, never to the next InnoPlay source.
        if i in self.chosen:
            row, seen = self.chosen[i]
            if seen is None or (name and row.get("name") == name):
                self.chosen[i] = row, uri
                seen = uri
            if seen == uri:
                pos = next((k for k, fav in enumerate(self.favs, 1)
                            if station_key(fav) == station_key(row)), 0)
                return pos, row
            self.chosen.pop(i, None)
        return 0, None

    def set_slot(self, i, slot):
        if self.slots.get(i, 0) != slot:
            self.slots[i] = slot
            self.p.publish({"roomfav_event": [{"playerid": i, "playing slot": slot}]})

    def decorate(self, i, current, data):
        row = (data.get("playlist_loop") or [{}])[0]
        slot, station = self.source(i, data)
        self.set_slot(i, slot if current["mode"] != "stop" and slot <= 8 else 0)
        current.update(name=self.p.zones[i]["name"], qindex=number(data.get("playlist_cur_index")) + 1)
        if not row:
            return
        if not external(row.get("url")):
            current.update(title="", artist="", album="", station="", audiopath="", coverurl="")
            return
        station = station or {}
        title = label(row.get("title"))
        station_name = (label(station.get("name")) or label(row.get("remote_title"))
                        or label(data.get("current_title")) or "Webradio")
        key = favorite_id(station) if slot else "r" + short_id(station_key(station or row))
        art = self.art.url(row.get("artwork_url"), (data.get("remoteMeta") or {}).get("artwork_url"),
                           station.get("image"), row.get("image"))
        current.update(audiopath=key, audiotype=1, type=2, station=station_name,
                       title=title or station_name, artist=label(row.get("artist")),
                       album=label(row.get("album")), coverurl=art)

    async def favorite_action(self, i, command):
        rows = await self.favorites()
        if command in ("queueplus", "queueminus", "roomfav/plus"):
            await self.p.refresh(i)
            data = self.p.raw[i]
            track = (data.get("playlist_loop") or [{}])[0]
            at, selected = self.source(i, data)
            # TuneIn can start a known station with a short, timed intro.
            # The intro belongs to that station, not to a multi-track queue.
            if command != "roomfav/plus" and (number(data.get("playlist_tracks")) != 1
                    or (not selected and (number(data.get("duration")) or not is_radio(track)))):
                return None, 0
            count = min(len(rows), 8) if command == "roomfav/plus" else len(rows)
            if not count:
                return None, 0
            step = -1 if command == "queueminus" else 1
            if 1 <= at <= count:
                slot = (at - 1 + step) % count + 1
            else:
                slot = 1 if step == 1 else count
        elif m := re.fullmatch(r"roomfav/play/([1-8])", command):
            slot = int(m[1])
        else:
            slot = next((k for k, row in enumerate(rows, 1)
                         if command == "favoriteplay/" + favorite_id(row)), 0)
        if not 1 <= slot <= len(rows):
            return None, 0
        return ["favorites", "playlist", "play", "item_id:" + str(rows[slot - 1]["id"])], slot

    async def can_play(self, i, index):
        data = await self.p.call(self.p.zones[i]["player"], ["status", index, 1, "tags:u"])
        row = (data.get("playlist_loop") or [{}])[0]
        return external(row.get("url"))

    async def queue(self, i, start, size):
        data = await self.p.call(self.p.zones[i]["player"], ["status", start, size, "tags:altudjKJxRN"])
        out = []
        for k, row in enumerate(data.get("playlist_loop", []), start):
            if not external(row.get("url")):
                continue
            active = number(data.get("playlist_cur_index")) == k
            state = self.p.states[i] if active else {}
            name = state.get("title") or label(row.get("title")) or "Webradio"
            art = state.get("coverurl") or self.art.url(row.get("artwork_url"))
            out.append(item(k, f"q{k+1}", name, 2, art, unique_id=f"q{k+1}", audiotype=1,
                            artist=label(row.get("artist")), album=label(row.get("album")),
                            station=state.get("station") or label(row.get("remote_title")) or name,
                            duration=number(row.get("duration"))))
        count = number(data.get("playlist_tracks"))
        if len(out) != len(data.get("playlist_loop", [])):
            count = start + len(out)
        result = page(out, start, size, i, count)
        result[0].update(playerid=i, queue=out, shuffle=number(data.get("playlist shuffle")))
        return result

    async def saved(self):
        data = await self.p.call("", ["playlists", 0, 200])
        return {f"p{number(r['id'])}": r.get("playlist") or r.get("title")
                for r in data.get("playlists_loop", []) if number(r.get("id")) > 0
                and not (r.get("playlist") or r.get("title") or "tempplaylist_").startswith("tempplaylist_")}

    async def playlist_entries(self, token):
        if token not in await self.saved():
            raise Unavailable()
        data = await self.p.call("", ["playlists", "tracks", 0, 200, "playlist_id:" + token[1:], "tags:tuadl"])
        # A saved LMS list can also reference local chimes or speech. Never
        # hand the unfiltered playlist id to LMS for a mixed list.
        return [r for r in data.get("playlisttracks_loop", []) if external(r.get("url"))]

    async def playlists(self):
        rows = await self.saved()
        return [item(k, key, name, 7) for k, (key, name) in enumerate(rows.items())]

    async def tracks(self, key, start, size, playlists):
        root = key in ("0", "-1", "", "root", "nouser", "noUser")
        ident = int(key) if key in ("0", "-1") else key
        if playlists:
            if root:
                rows = await self.playlists()
            else:
                entries = await self.playlist_entries(key)
                rows = [item(k, f"{key}.{short_id(r['url'])}", r.get("title"), 2,
                             self.art.url(r.get("artwork_url"))) for k, r in enumerate(entries)]
        elif root:
            rows = [item(k, name, title, 1) for k, (name, (title, _)) in enumerate(ROOT.items())]
        else:
            entries = await self.radio.folder(key)
            rows = [item(k, token, name, 2 if row else 1, self.art.url(row.get("image")) if row else "")
                    for k, (token, name, row) in enumerate(entries)]
        return page(rows, start, size, ident)

    async def resolve(self, token, op):
        if token in self.radio.entries:
            row = self.radio.entries[token]
            return ["playlist", "play" if op == "load" else op, row["url"], label(row.get("name"))]
        if m := re.fullmatch(r"(p[1-9]\d{0,8})(?:\.([a-f0-9]{16}))?", token):
            rows = await self.playlist_entries(m[1])
            if m[2]:
                rows = [r for r in rows if short_id(r["url"]) == m[2]][:1]
            if rows:
                if op == "insert":
                    rows.reverse()
                first = "play" if op == "load" else op
                return [["playlist", first if k == 0 else "insert" if op == "insert" else "add",
                         r["url"], label(r.get("title"))] for k, r in enumerate(rows)]
        if token.startswith("f"):
            for row in await self.favorites():
                if token == favorite_id(row):
                    return ["favorites", "playlist", "play" if op == "load" else op, "item_id:" + str(row["id"])]
        raise Unavailable()

    async def search(self, spec, text):
        groups = {}
        for key, limit in re.findall(r"(station|playlist|track)(?:#(\d{1,3}))?", spec):
            if key in groups:
                continue
            n = min(int(limit or 20), 50)
            if key == "station":
                query = normalized(text)
                fav = [row for row in await self.favorites() if query in normalized(row.get("name", ""))]
                hits = list(distinct(fav + await self.radio.search(text)))
                rows = [item(k, favorite_id(row) if row in fav else self.radio.remember(row),
                             row.get("name"), 2, self.art.url(row.get("image")))
                        for k, row in enumerate(hits[:n])]
            elif key == "playlist":
                rows = [row for row in await self.playlists() if text.casefold() in row["name"].casefold()]
            else:
                rows = []
            groups[key] = {"caption": {"station": "Internetradio", "playlist": "Playlists", "track": "Titel"}[key],
                           "items": rows[:n]}
        return groups
