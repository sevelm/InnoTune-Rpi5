"""Local zone groups, physical line inputs and single-zone events."""
import asyncio
import hashlib
import secrets
from time import monotonic
from contextlib import AsyncExitStack
import http.client
from pathlib import Path
import re
from urllib.parse import urlencode

from players import Unavailable, number


def channels(zone):
    match = re.fullmatch(r"dev(0[1-9]|10)(?:-([LR]))?", zone.get("profile", ""))
    if not match:
        raise Unavailable()
    return match[1], {None: "", "L": "li", "R": "re"}[match[2]]


def devices():
    audio = Path("/etc/asound.conf")
    if not audio.is_file():
        return set()
    dsnoop = set(re.findall(r"(?m)^\s*pcm\.dsnoop(0[1-9]|10)\s*\{", audio.read_text()))
    cards = set()
    for path in Path("/proc/asound").glob("card*/id"):
        name = path.read_text().strip()
        if name.startswith("sndc") and name[4:] in dsnoop and any(path.parent.glob("pcm*c")):
            cards.add(name[4:])
    return cards


def line_status(card, side):
    f = Path("/opt/innotune/settings/status_line-in") / f"line-in{side}{card}.txt"
    if not f.is_file():
        return None
    data = f.read_text().splitlines()
    if len(data) >= 3 and number(data[0]) > 1 and re.fullmatch(r"0[1-9]|10", data[2]):
        return data[2], data[0]
    return None


def line_change(card, side, source):
    args = {"card_out": card + side} if not source else {
        "card_out": card, "card_in": source, "mode": side}
    conn = http.client.HTTPConnection("127.0.0.1", 80, timeout=6)
    try:
        conn.request("GET", "/api/helper.php?setlinein&" + urlencode(args))
        res = conn.getresponse()
        res.read(4096)
        if res.status != 200:
            raise Unavailable()
    except (OSError, http.client.HTTPException) as exc:
        raise Unavailable() from exc
    finally:
        conn.close()


class Zones:
    def __init__(self, p, catalog):
        self.p = p
        self.catalog = catalog
        self.speech = Speech(catalog.base.rsplit(":", 1)[0] + ":7091")
        self.owned = {}
        self.events = {}
        self.cancel = {}
        self.group_lock = asyncio.Lock()
        self.p.decorate = self.decorate

    def members(self, i):
        data = self.p.raw.get(i, {})
        master = data.get("sync_master", "").lower()
        if not master:
            return [i]
        return [self.p.by_mac.get(mac) for mac in dict.fromkeys(
            [master] + [v for v in data.get("sync_slaves", "").lower().split(",") if v])]

    def decorate(self, i, current, data):
        self.catalog.decorate(i, current, data)
        current["players"] = [{"playerid": j} for j in self.members(i) if j is not None]
        if i in self.owned:
            card, side, source, pid = self.owned[i]
            if (not data or (card, side) != channels(self.p.zones[i])
                    or line_status(card, side) != (source, pid)):
                self.owned.pop(i)
            else:
                current.update(title=f"InnoAmp {source}", artist="", album="", station="Line In",
                               audiopath="linein" + source, audiotype=6, coverurl="",
                               power="on", mode="play", duration=0, time=0)
        return current

    async def inputs(self):
        names = {}
        for z in self.p.zones.values():
            if z.get("profile"):
                names.setdefault(channels(z)[0], []).append(z["name"])
        available = await asyncio.to_thread(devices)
        return [dict(id=card, name=f"InnoAmp {card} · " + " / ".join(names[card]),
                     enabled=True, icontype=0, type=6, cmd="linein", audiopath="linein" + card)
                for card in sorted(names.keys() & available)]

    async def line(self, i, source=None):
        p = self.p
        if source and source not in {v["id"] for v in await self.inputs()}:
            raise Unavailable()
        async with p.locks[i]:
            if source:
                await p.check([i])
                if len(self.members(i)) != 1 or i in self.events:
                    raise Unavailable()
            card, side = channels(p.zones[i])
            status = line_status(card, side)
            owned = self.owned.get(i)
            if status and (not owned or owned != (card, side, *status)):
                raise Unavailable()
            if source and status and source == status[0]:
                return
            if source or status:
                await asyncio.to_thread(line_change, card, side, source)
                await asyncio.sleep(.2)
                now = line_status(card, side)
                if source:
                    if not now or now[0] != source:
                        raise Unavailable()
                    self.owned[i] = (card, side, *now)
                elif now:
                    raise Unavailable()
                else:
                    self.owned.pop(i, None)
                await p._read(i)

    async def groups(self, i=None):
        await self.p.refresh_all(.5)
        out = []
        for j in self.p.zones:
            ids = self.members(j)
            if len(ids) > 1 and j == ids[0] and None not in ids and (i is None or i in ids):
                out.append({"players": [{"playerid": k, "name": self.p.zones[k]["name"]} for k in ids]})
        return out

    async def group(self, ids, join):
        p = self.p
        if not ids or len(ids) != len(set(ids)) or not set(ids) <= p.zones.keys():
            raise Unavailable()
        async with self.group_lock, AsyncExitStack() as stack:
            await asyncio.gather(*(p.refresh(k) for k in ids))
            affected = set(ids)
            for k in ids:
                affected.update(self.members(k))
            if None in affected or affected & (self.owned.keys() | self.events.keys()):
                raise Unavailable()
            for k in sorted(affected):
                await stack.enter_async_context(p.locks[k])
            await p.check(sorted(affected))
            master = ids[0]
            current = self.members(master)
            if any(not set(self.members(k)) <= affected for k in ids):
                raise Unavailable()
            if join:
                if current[0] != master or any(self.members(k) not in ([k], current) for k in ids[1:]):
                    raise Unavailable()
                actions = [(master, p.zones[k]["player"]) for k in ids[1:] if k not in current]
            else:
                # A master unlinks its group, a member unlinks just itself.
                detach = []
                for k in ids:
                    group = self.members(k)
                    detach.extend(group[1:] if group[0] == k else [k])
                actions = [(k, "-") for k in dict.fromkeys(detach)]
            applied = []
            try:
                for k, target in actions:
                    await p.call(p.zones[k]["player"], ["sync", target])
                    applied.append(target)
            except Unavailable:
                if join:
                    for member in applied:
                        await p.call(member, ["sync", "-"])
                raise
            finally:
                await asyncio.gather(*(p._read(k) for k in affected if k in p.zones))
            if join and not set(ids) <= set(self.members(master)):
                raise Unavailable()
            if not join and any(len(self.members(k)) > 1 for k in ids):
                raise Unavailable()

    async def cancel_event(self, i):
        if i not in self.events:
            return False
        self.cancel[i].set()
        await asyncio.shield(self.events[i])
        return True

    async def announce(self, i, volume, text, can_generate):
        if volume == 0:
            await self.cancel_event(i)
            return
        if not 1 <= volume <= 100 or i in self.events or i in self.owned:
            raise Unavailable()
        async with self.p.locks[i]:
            await self.p.check([i])
            if (len(self.members(i)) != 1 or i in self.owned or i in self.events
                    or number(self.p.raw[i].get("playlist shuffle"))):
                raise Unavailable()
            if text is None:
                uri = await asyncio.to_thread(self.catalog.gong)
            else:
                uri = await self.speech.uri(text, can_generate)
            try:
                await self.p.check([i])
                player = self.p.zones[i]["player"]
                before = self.p.states[i].copy()
                if (len(self.members(i)) != 1 or i not in self.p.online
                        or number(self.p.raw[i].get("playlist shuffle"))):
                    raise Unavailable()
            except (KeyError, Unavailable):
                self.speech.release(uri)
                raise
            self.cancel[i] = asyncio.Event()
            ready = asyncio.get_running_loop().create_future()
            self.events[i] = asyncio.create_task(self._preview(i, player, uri, volume, before, ready))
            await asyncio.shield(ready)

    async def _preview(self, i, player, uri, volume, before, ready):
        # LMS "playlist preview" needs a writable playlist directory. Instead use
        # a single temporary queue entry and check its identity before removing it.
        p = self.p
        base = p.raw[i]
        total = number(base.get("playlist_tracks"))
        index = number(base.get("playlist_cur_index"))
        repeat = number(base.get("playlist repeat"))
        original = (base.get("playlist_loop") or [{}])[0].get("url")
        appended = False

        async def send(*args):
            if p.by_mac.get(player) != i:
                raise Unavailable()
            return await p.call(player, list(args))

        async def read(position):
            for attempt in range(3):
                try:
                    data = await send("status", position, 1, "tags:tu")
                    if not number(data.get("player_connected")) or data.get("sync_master"):
                        raise Unavailable()
                    return data
                except Unavailable:
                    if attempt == 2:
                        raise
                    await asyncio.sleep(.2)

        def at(data, pos, url):
            track = (data.get("playlist_loop") or [{}])[0]
            return (number(data.get("playlist_tracks")) == total + 1 and
                    number(track.get("playlist index")) == pos and track.get("url") == url)

        try:
            if before["power"] != "on":
                await send("power", "1", "1")
            if before["mode"] != "stop":
                await send("stop")
            if repeat:
                await send("playlist", "repeat", "0")
            await send("mixer", "volume", str(volume))
            await send("playlist", "add", uri)
            for _ in range(15):
                if at(await read(total), total, uri):
                    appended = True
                    break
                await asyncio.sleep(.1)
            if not appended:
                raise Unavailable()
            await send("playlist", "index", str(total))
            ready.set_result(True)
            playing = False
            for tick in range(240):
                try:
                    await asyncio.wait_for(self.cancel[i].wait(), .25)
                    break
                except TimeoutError:
                    pass
                data = await read("-")
                if data.get("mode") == "play" and at(data, total, uri):
                    playing = True
                elif playing or tick >= 8:
                    break
        except (Unavailable, KeyError):
            if not ready.done():
                ready.set_exception(Unavailable())
        finally:
            try:
                status = await read(total)
                own = at(status, total, uri)
                resume = (own and (status.get("mode") == "stop" or
                          number(status.get("playlist_cur_index")) == total))
                if resume and total:
                    resume = at(await read(index), index, original)
                if resume:
                    await send("stop")
                    if total:
                        await send("playlist", "index", str(index), "0", "1")
                if own and at(await read(total), total, uri):
                    await send("playlist", "delete", str(total))
                if number(status.get("mixer volume")) == volume:
                    await send("mixer", "volume", str(before["volume"]))
                if repeat and not number(status.get("playlist repeat")):
                    await send("playlist", "repeat", str(repeat))
                if resume or (not appended and number(status.get("playlist_tracks")) == total):
                    if before["power"] == "off":
                        await send("power", "0")
                    elif total and before["mode"] in ("play", "pause"):
                        await send("play")
                        if before["duration"] and before["time"]:
                            await send("time", str(before["time"]))
                        if before["mode"] == "pause":
                            await send("pause", "1")
                p.changed(i)
            except Unavailable:
                # Never replay a command later if the player went away.
                pass
            finally:
                self.speech.release(uri)
                self.events.pop(i, None)
                self.cancel.pop(i, None)
                if not ready.done():
                    ready.set_exception(Unavailable())

class Speech:
    """Reuse InnoTune's German recordings; only the configured Miniserver may request new speech."""
    def __init__(self, base):
        self.base = base
        self.files = {}
        self.last = -100
        self.root = Path("/media/Soundfiles/tts")

    def cached(self, text):
        name = "DE-DE" + text.translate(str.maketrans({
            " ": "_", "ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"
        })) + "0"
        if len(name.encode()) > 245:
            name = "tts-" + hashlib.sha256(("de-de\0" + "0\0" + text).encode()).hexdigest()
        file = self.root / (name + ".mp3")
        if file.is_file() and not file.is_symlink() and file.stat().st_size >= 100:
            return file.as_uri()
        return None

    @staticmethod
    def synthesize(text):
        # Same fixed destination and format as InnoControl. No redirect, key in POST body only.
        key = Path("/opt/innotune/settings/voiceoutput/voicersskey.txt").read_text().strip()
        if not key:
            raise Unavailable()
        conn = http.client.HTTPSConnection("api.voicerss.org", timeout=10)
        try:
            body = urlencode(dict(key=key, hl="de-de", src=text, r=0, f="44khz_16bit_stereo", c="mp3"))
            conn.request("POST", "/", body, {"Content-Type": "application/x-www-form-urlencoded"})
            response = conn.getresponse()
            audio = response.read(4000001)
            if (response.status != 200 or not 100 <= len(audio) <= 4000000
                    or not (audio.startswith(b"ID3") or (audio[0] == 255 and audio[1] & 224 == 224))):
                raise Unavailable()
            return audio
        except (OSError, http.client.HTTPException) as exc:
            raise Unavailable() from exc
        finally:
            conn.close()

    async def uri(self, text, can_generate):
        if not text.strip() or len(text) > 400 or any(ord(v) < 32 or v in "/\\" for v in text):
            raise Unavailable()
        local = await asyncio.to_thread(self.cached, text)
        if local:
            return local
        if not can_generate or monotonic() - self.last < 2 or len(self.files) >= 3:
            raise Unavailable()
        self.last = monotonic()
        blob = await asyncio.to_thread(self.synthesize, text)
        path = "/speech/" + secrets.token_hex(16) + ".mp3"
        self.files[path] = blob
        return self.base + path

    def release(self, uri):
        if uri.startswith(self.base):
            self.files.pop(uri[len(self.base):], None)
