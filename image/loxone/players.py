"""Read InnoTune zone profiles and communicate with the existing local LMS."""
import asyncio
import http.client
import json
from pathlib import Path
import re
from time import monotonic
from urllib.parse import unquote

MAC = re.compile(r"(?:[a-f0-9]{2}:){5}[a-f0-9]{2}")
EVENTS = {"mixer", "playlist", "play", "pause", "stop", "power", "client", "newmetadata",
          "newsong", "sync", "time", "prefset", "playerpref", "name", "displaynotify"}


class Unavailable(Exception):
    pass


def rpc(player, args):
    conn = http.client.HTTPConnection("127.0.0.1", 9000, timeout=6)
    try:
        body = json.dumps({"method": "slim.request", "id": 1, "params": [player, args]})
        conn.request("POST", "/jsonrpc.js", body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise Unavailable()
        message = json.loads(response.read(524288))
        if message.get("error") or not isinstance(message.get("result"), dict):
            raise Unavailable()
        return message["result"]
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise Unavailable() from exc
    finally:
        conn.close()


def configured(settings):
    """The USB assignment, active mode and Squeezelite outputs form the local zone list."""
    mapped = sorted(set(re.findall(r"^sndc(0[1-9]|10);",
                                  (settings / "mapping.txt").read_text(), re.M)))
    found = {}
    for amp in mapped:
        path = settings / "settings_player" / f"dev{amp}.txt"
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing profile for InnoAmp {amp}")
        lines = [s.strip() for s in path.read_text(encoding="utf-8", errors="replace").splitlines()]
        channels = {"0": [], "1": [(4, "")], "2": [(5, "-L"), (6, "-R")]}
        if not lines or lines[0] not in channels or (lines[0] != "0" and len(lines) < 7):
            raise ValueError(f"Incomplete profile for InnoAmp {amp}")
        for index, suffix in channels[lines[0]]:
            key = path.stem + suffix
            mac = lines[index].lower()
            if not mac:
                continue
            if not MAC.fullmatch(mac) or mac in found:
                raise ValueError(f"Invalid or duplicate player in {key}")
            name = lines[index - 3] or f"InnoAmp {amp}{suffix}"
            found[mac] = dict(profile=key, player=mac, name=name[:100])
    return found


def assign(found, registry):
    """Reserve old IDs, even if a zone is temporarily removed or the list is reordered."""
    ids = registry.copy()
    for mac in found:
        if mac not in ids:
            ids[mac] = max(ids.values(), default=0) + 1
    zones = sorted((dict(entry, id=ids[mac]) for mac, entry in found.items()), key=lambda z: z["id"])
    return zones, ids


class Profiles:
    def __init__(self, settings, path):
        self.settings = settings
        self.path = path
        self.ids = json.loads(path.read_text()) if path.exists() else {}
        if (not isinstance(self.ids, dict) or len(set(self.ids.values())) != len(self.ids)
                or not all(MAC.fullmatch(m) and type(i) is int and i > 0 for m, i in self.ids.items())):
            raise ValueError("Invalid zone registry")

    def read(self, stable=None):
        zones, ids = assign(configured(self.settings) if stable is None else stable, self.ids)
        if ids != self.ids:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(ids, indent=2) + "\n")
            tmp.replace(self.path)
            self.ids = ids
        return zones


def number(value):
    try:
        return int(float(value))
    except (ValueError, TypeError, OverflowError):
        return 0


def state(zone_id, data):
    track = (data.get("playlist_loop") or [{}])[0]
    mode = data.get("mode", "stop")
    title = track.get("title") or data.get("current_title") or ""
    return dict(playerid=zone_id, players=[{"playerid": zone_id}],
                album=track.get("album", ""), artist=track.get("artist", ""),
                title=title, station=data.get("current_title", ""), coverurl="",
                audiotype=2, audiopath=str(track.get("id", "")),
                duration=max(0, number(data.get("duration"))), time=max(0, number(data.get("time"))),
                mode=mode if mode in ("play", "pause") else "stop",
                power="on" if number(data.get("power")) else "off",
                volume=min(100, max(0, number(data.get("mixer volume")))),
                plrepeat={1: 3, 2: 1}.get(number(data.get("playlist repeat")), 0),
                plshuffle=number(data.get("playlist shuffle")))


def event_player(line):
    parts = line.decode("ascii", "ignore").split()
    if len(parts) < 2 or parts[1] not in EVENTS:
        return None
    if len(parts) > 2 and unquote(parts[-1]) == "?":
        return None
    return unquote(parts[0]).lower()


class Players:
    def __init__(self, zones, request=rpc):
        self.zones = {z["id"]: z for z in zones}
        self.by_mac = {z["player"]: z["id"] for z in zones}
        if (len(zones) != len(self.zones) or len(self.by_mac) != len(zones)
                or not all(MAC.fullmatch(mac) for mac in self.by_mac)):
            raise ValueError("Invalid zone configuration")
        self.request = request
        self.limit = asyncio.Semaphore(3)
        self.locks = {i: asyncio.Lock() for i in self.zones}
        self.states = {i: state(i, {}) for i in self.zones}
        self.raw = {}
        self.decorate = lambda i, current, data: current
        self.online = set()
        self.updated = {}
        self.dirty = set()
        self.wake = asyncio.Event()
        self.publish = lambda message: None

    async def reload(self, profiles, interval=4):
        # Wait for two matching samples, so a save in InnoControl may finish.
        last = None
        while True:
            await asyncio.sleep(interval)
            try:
                current = configured(profiles.settings)
                if current != last:
                    last = current
                    continue
                zones = profiles.read(current)
            except (OSError, ValueError):
                last = None
                continue
            if zones == list(self.zones.values()):
                continue
            new = {z["id"]: z for z in zones}
            self.by_mac = {z["player"]: z["id"] for z in zones}
            self.states = {i: self.states.get(i, state(i, {})) for i in new}
            self.raw = {i: self.raw[i] for i in new if i in self.raw}
            self.locks = {i: self.locks.get(i, asyncio.Lock()) for i in new}
            self.online.intersection_update(new)
            self.dirty.intersection_update(new)
            self.zones = new
            await self.refresh_all(0)
            self.publish({"audio_event": self.details()})

    async def call(self, player, args):
        async with self.limit:
            return await asyncio.to_thread(self.request, player, args)

    async def _read(self, i):
        try:
            data = await self.call(self.zones[i]["player"], ["status", "-", 1, "tags:altudKJxjRN"])
            if i not in self.zones:
                return
            if not number(data.get("player_connected")) or "mode" not in data:
                raise Unavailable()
            self.online.add(i)
        except Unavailable:
            if i not in self.zones:
                return
            self.online.discard(i)
            data = {}
        previous = self.states[i]
        old_queue = self.raw.get(i, {}).get("playlist_timestamp")
        # Keep source URLs private. Loxone gets display metadata and opaque IDs only.
        self.raw[i] = data
        self.states[i] = current = self.decorate(i, state(i, data), data)
        self.updated[i] = monotonic()
        if old_queue is not None and data.get("playlist_timestamp") != old_queue:
            self.publish({"audio_queue_event": [{"playerid": i}]})
        if current != previous:
            self.publish({"audio_event": [current]})
            if previous["players"] != current["players"]:
                self.publish({"audio_sync_event": [{"players": [v["playerid"] for v in current["players"]]}]})

    async def refresh(self, i, age=0):
        if i not in self.zones:
            return
        async with self.locks[i]:
            if i in self.zones and monotonic() - self.updated.get(i, -1e9) >= age:
                await self._read(i)

    async def refresh_all(self, age):
        await asyncio.gather(*(self.refresh(i, age) for i in self.zones))

    def details(self):
        result = []
        for i, current in self.states.items():
            copy = current.copy()
            if copy["mode"] == "play":
                copy["time"] += int(monotonic() - self.updated[i])
            result.append(copy)
        return result

    async def check(self, ids, *, read_state=True):
        # A stale cache or an inactive zone must never trigger playback on reconnect.
        expected = {i: self.zones[i] for i in ids}
        listing = await self.call("", ["players", 0, 100])
        active = {row.get("playerid", "").lower() for row in listing.get("players_loop", [])
                  if number(row.get("connected")) and row.get("model") == "squeezelite"}
        if any(z["player"] not in active or self.zones.get(i) != z for i, z in expected.items()):
            raise Unavailable()
        if read_state:
            await asyncio.gather(*(self._read(i) for i in ids))
        if any(i not in self.online or self.zones.get(i) != z for i, z in expected.items()):
            raise Unavailable()

    async def control(self, i, command):
        async with self.locks[i]:
            # Keep the live connected-player check, but don't push the old
            # volume to clients just before the new mixer value.
            await self.check([i], read_state=i not in self.online or command[:2] != ["mixer", "volume"])
            player = self.zones[i]["player"]
            actions = command if isinstance(command[0], list) else [command]
            for action in actions:
                if self.by_mac.get(player) != i:
                    raise Unavailable()
                await self.call(player, action)
            if i not in self.zones:
                return
            await self._read(i)
            if i in self.zones:
                self.changed(i)

    def changed(self, i):
        self.dirty.add(i)
        self.wake.set()

    async def update_events(self):
        while True:
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=60)
                await asyncio.sleep(.025)
                pending, self.dirty = self.dirty, set()
                self.wake.clear()
                await asyncio.gather(*(self.refresh(i) for i in pending))
            except TimeoutError:
                await self.refresh_all(45)

    async def listen(self):
        delay = 1
        while True:
            writer = None
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection("127.0.0.1", 9090), 4)
                writer.write(b"listen 1\n")
                await writer.drain()
                if (await asyncio.wait_for(reader.readline(), 4)).strip() != b"listen 1":
                    raise ConnectionError()
                delay = 1
                await self.refresh_all(0)
                while line := await reader.readline():
                    i = self.by_mac.get(event_player(line))
                    if i:
                        self.changed(i)
            except (OSError, ValueError):
                pass
            finally:
                if writer:
                    writer.close()
            await asyncio.sleep(delay)
            delay = min(30, delay * 2)
