"""Local Loxone classic Music Server adapter for InnoTune."""
import argparse
import asyncio
from ipaddress import IPv4Address, IPv4Interface
import json
from pathlib import Path
import re
import socket
from time import monotonic
from urllib.parse import unquote, urlsplit

import h11
from wsproto import WSConnection, ConnectionType, events
from wsproto.connection import Connection
from wsproto.utilities import ProtocolError

from players import Players, Profiles, Unavailable, number
from media import Catalog, page
from radio import ROOT, SERVICES
from zones import Zones

VERSION = "2.3.9.2"
HELLO = f"LWSS V {VERSION} | ~API:1.6~"
UDP_PORT, TCP_PORT = 7070, 7091
SIMPLE = {
    "play": ["play"], "resume": ["play"], "pause": ["pause", "1"], "stop": ["stop"],
    "on": ["power", "1"], "off": ["power", "0"],
    "queueplus": ["playlist", "index", "+1"], "queueminus": ["playlist", "index", "-1"],
}


def folder_size(match, web):
    # The classic web loader passes its service descriptor as a progress
    # callback and stalls on partial replies. Return the bounded directory
    # in one message for its first 50-item request. Preserve explicit paging.
    size = int(match[4])
    if web and int(match[3]) == 0 and size == 50:
        return None
    return min(50, size) if size > 0 else 50


def result(url, key, data):
    return {key + "_result": data, "command": url}


def error(url, code):
    return {"audio_error": [{"message": code}], "command": url}


def translate(command):
    if command in SIMPLE:
        return SIMPLE[command]
    if match := re.fullmatch(r"volume/([+-]?[0-9]{1,3})", command):
        level = match[1]
        if abs(int(level)) <= 100:
            return ["mixer", "volume", level]
    if match := re.fullmatch(r"position/([0-9]{1,6})", command):
        return ["time", match[1]]
    if match := re.fullmatch(r"shuffle/([012])", command):
        return ["playlist", "shuffle", match[1]]
    if match := re.fullmatch(r"repeat/([013])", command):
        return ["playlist", "repeat", {"0": "0", "1": "2", "3": "1"}[match[1]]]
    return None


class Music:
    def __init__(self, address, mac, hostname, players):
        self.address = IPv4Interface(address)
        self.mac = mac.lower()
        self.hostname = hostname
        self.players = players
        self.catalog = Catalog(players, self.address.ip)
        self.zones = Zones(players, self.catalog)
        self.slots = self.catalog.slots
        self.commands = {}

    def trusted(self, ip):
        return IPv4Address(ip) in self.address.network

    def announcement(self):
        serial = self.mac.replace(":", "").upper()
        return (f"LoxMedia IP:{self.address.ip} MAC:{serial} Product:InnoTune "
                f"Version:{VERSION} SubType:0 Hostname:{self.hostname} Paired:false").encode("ascii")

    def config(self):
        players = []
        for i, zone in self.players.zones.items():
            players.append(dict(playerid=i, players=[{"playerid": i}], name=zone["name"],
                                enabled=True, clienttype=0, internalname=f"zone-{i}",
                                default_volume=self.players.states[i]["volume"], max_volume=100,
                                upnpmode=0, upnppredelay=0))
        return dict(macaddress=self.mac, ip=str(self.address.ip), hostname=self.hostname,
                    mask=str(self.address.netmask), language="de", master=True, airplay=False,
                    dns="", gateway="", ntp="", lastconfig="", usetrigger=False, errortts=False,
                    upnplicences=0, maxplayers=max(self.players.zones, default=0), players=players)

    async def browse(self, url, key, zone, start, length):
        if zone is not None and zone not in self.players.zones:
            return error(url, "unknown zone")
        size = min(50, length) if length > 0 else 50
        if key == "getqueue":
            return result(url, key, await self.catalog.queue(zone, start, size))
        rows = await self.catalog.favorites()
        items = [self.catalog.favorite_item(k, row, zone is not None)
                 for k, row in enumerate(rows[:8] if zone else rows)]
        return result(url, key, page(items, start, size, zone))

    async def cfg(self, url, command, web=False):
        p = self.players
        if command in ("getplayersdetails", "all"):
            await p.refresh_all(1)
            if command == "all":
                return result(url, "configall", [self.config()])
            return result(url, command, p.details())
        if command == "mac":
            return result(url, command, [{"macaddress": self.mac}])
        if command == "ping":
            return result(url, "ping", [{"ping": "pong"}])
        if command == "scanstatus":
            return result(url, command, [{"scanning": 0}])
        if command == "getmonitorstatus":
            # This adapter has no Loxone hardware monitor to report.
            return result(url, command, None)
        if command == "getkey":
            return result(url, command, [{"pubkey": ""}])
        if command in {"getmaster", "getpairedmaster", "getservices", "getavailableservices"}:
            return result(url, command, [])
        if re.fullmatch(r"iamaminiserver(?:done)?(?:/[a-zA-Z0-9:._/-]+)?", command):
            return result(url, "iamamusicserver", {"iamamusicserver": "i love miniservers!"})
        if match := re.fullmatch(r"miniserverport/([0-9]{1,5})", command):
            if 0 < int(match[1]) <= 65535:
                # Status is sent on the existing socket. Never connect back to a supplied port.
                return result(url, "miniserverport", None)
            return error(url, "invalid port")
        if match := re.fullmatch(r"getroomfavs/([1-9]\d{0,3})/(\d{1,5})/(\d{1,3})", command):
            return await self.browse(url, "getroomfavs", *map(int, match.groups()))
        if match := re.fullmatch(r"getfavorites/(\d{1,5})/(\d{1,3})", command):
            return await self.browse(url, "getfavorites", None, *map(int, match.groups()))
        # Loxone URL-encodes the displayed label, which can include a slash.
        # The server-side radio identifier selects both the name and the URL.
        if m := re.fullmatch(r"favorites/(?:addpath|addid|addexternalid/(?:local|world|music|radio))"
                             r"/[^\x00-\x1f]{1,256}/([rf][0-9a-f]{16})", command):
            await self.catalog.change_favorite(m[1])
            return result(url, "favorites", [])
        if m := re.fullmatch(r"favorites/delete/(f[0-9a-f]{16})", command):
            await self.catalog.change_favorite(m[1], remove=True)
            return result(url, "favorites", [])
        if command == "getinputs":
            return result(url, command, await self.zones.inputs())
        if m := re.fullmatch(r"getplaylists/(\d{1,5})/(\d{1,3}|-1)", command):
            size = int(m[2])
            return result(url, "getplaylists", page(await self.catalog.playlists(), int(m[1]),
                                                     min(size, 50) if size > 0 else 50))
        if command == "getsyncedplayers":
            return result(url, command, await self.zones.groups())
        if command == "getradios":
            return result(url, command, [dict(cmd=cmd, name=ROOT[root][0], id=root, root=root, type=1)
                                         for cmd, root in SERVICES.items()])
        if m := re.fullmatch(r"getservicefolder/(local|world|music|radio)/no[Uu]ser/"
                             r"([\w.-]{0,40})/(\d{1,6})/(\d{1,4}|-1)", command):
            root = SERVICES.get(m[1], "0") if m[2] in ("", "0", "start", "-1") else m[2]
            rows = await self.catalog.tracks(root, int(m[3]), folder_size(m, web), False)
            rows[0]["id"] = int(m[2]) if m[2] in ("0", "-1") else m[2]
            return result(url, "getservicefolder", rows)
        if m := re.fullmatch(r"unsyncmulti/(\d{1,4}(?:[/,]\d{1,4}){0,19})", command):
            await self.zones.group([int(k) for k in re.split("[/,]", m[1])], False)
            return result(url, "unsyncmulti", [])
        if m := re.fullmatch(r"(getmediafolder|getplaylists2/lms/[\w.-]*|searchdetails/library/no[Uu]ser)"
                             r"/([\w.-]{0,40})/(\d{1,6})/(\d{1,4}|-1)", command):
            name = m[1].split("/")[0]
            rows = await self.catalog.tracks(m[2], int(m[3]), folder_size(m, web),
                                             name == "getplaylists2")
            return result(url, name, rows)
        if command == "globalsearch/describe":
            return result(url, "globalsearch", {"local": ["station", "playlist"], "tunein": ["station"]})
        if m := re.fullmatch(r"globalsearch/((?:local|tunein):[\w#,]{1,120}"
                             r"(?:\|(?:local|tunein):[\w#,]{1,120})?)/([^/\x00-\x1f]{1,150})", command):
            sections = dict(pair.split(":", 1) for pair in m[1].split("|"))
            groups = await self.catalog.search(",".join(sections.values()), m[2])
            return dict(result(url, "globalsearch", groups), type="local" if "local" in sections else "tunein",
                        unique=1)
        return error(url, "unsupported")

    async def route(self, i, command, can_generate):
        p, zones, catalog = self.players, self.zones, self.catalog
        if m := re.fullmatch(r"(?:bell|tts/([^/]+))/([0-9]{1,3})", command):
            await zones.announce(i, int(m[2]), m[1], can_generate)
            return
        if m := re.fullmatch(r"sync/(\d{1,4}(?:[/,]\d{1,4}){0,18})", command):
            await zones.group([i] + [int(k) for k in re.split("[/,]", m[1])], True)
            return
        if command == "unsync":
            await zones.group([i], False)
            return
        if m := re.fullmatch(r"linein/?(0?[1-9]|10)", command):
            await zones.line(i, m[1].zfill(2))
            return
        if i in zones.events:
            if command in ("stop", "off"):
                await zones.cancel_event(i)
                return
            raise Unavailable()
        action, slot, source = translate(command), 0, None
        if command in ("queueplus", "queueminus") or command.startswith(("roomfav/", "favoriteplay/")):
            selected, slot = await catalog.favorite_action(i, command)
            action = selected or action
            if not selected and command in ("queueplus", "queueminus"):
                data = p.raw[i]
                total = number(data.get("playlist_tracks"))
                if total:
                    index = number(data.get("playlist_cur_index"))
                    step = 1 if command == "queueplus" else -1
                    target = (index + step) % total
                    if not await catalog.can_play(i, target):
                        raise Unavailable()
        elif m := re.fullmatch(r"queue/(?:play/q?)?([1-9]\d{0,5})", command):
            await p.refresh(i)
            if (int(m[1]) <= number(p.raw[i].get("playlist_tracks"))
                    and await catalog.can_play(i, int(m[1]) - 1)):
                action = ["playlist", "index", str(int(m[1]) - 1)]
        elif m := re.fullmatch(r"(library/play|playlist/play|playurl|"
                               r"serviceplay(?:add|insert|insertandplay)?/(?:local|world|music|radio)/no[Uu]ser|"
                               r"queueandplay|queueadd|queueinsert|"
                               r"addurl|inserturl|insertandplayurl)/([a-z0-9.]{1,82})"
                               r"(?:/(?:parentid|parentpath)/[\w.-]{1,50}(?:/\d{1,6})?)?(?:/noshuffle)?",
                               command):
            op = {"queueadd": "add", "queueinsert": "insert", "addurl": "add",
                  "inserturl": "insert", "serviceplayadd": "add",
                  "serviceplayinsert": "insert"}.get(m[1].split("/")[0], "load")
            if m[2].startswith("f") and op == "load":
                action, slot = await catalog.favorite_action(i, "favoriteplay/" + m[2])
            else:
                action = await catalog.resolve(m[2], op)
                if op == "load":
                    source = catalog.radio.entries.get(m[2])
        if not action:
            return False
        if i in zones.owned:
            if command.startswith(("volume/", "shuffle/", "repeat/", "position/")):
                raise Unavailable()
            await zones.line(i)
            if command in ("stop", "off", "pause"):
                return
        if slot:
            source = catalog.favs[slot - 1]
        await p.control(i, action)
        if source:
            catalog.chosen[i] = source, None
            catalog.set_slot(i, slot if slot <= 8 else 0)
            await p.refresh(i)
        elif command in {"stop", "off", "queueplus", "queueminus"} or command.startswith(
                ("library/", "playlist/", "playurl/", "queue/")):
            catalog.chosen.pop(i, None)
            catalog.set_slot(i, 0)
        return True

    async def responses(self, request, can_generate=False, web=False):
        answer = await self.handle(request, can_generate, web)
        yield answer
        # Loxone has separate result panes. Fill the default library pane
        # and the internet radio pane from one shared directory request.
        if answer.get("type") == "local" and "station" in answer.get("globalsearch_result", {}):
            stations = answer["globalsearch_result"]["station"]
            yield dict(result(answer["command"], "globalsearch", {"station": stations}), type="tunein", unique=1)

    async def handle(self, request, can_generate=False, web=False):
        url = request.strip().partition("?")[0]
        if len(url) > 2048:
            return error("", "request too long")
        path = unquote(url).strip("/")
        p = self.players
        try:
            if path.startswith("audio/cfg/"):
                return await self.cfg(url, path[len("audio/cfg/"):], web)
            match = re.fullmatch(r"audio/([1-9][0-9]{0,3})/(.+)", path)
            if not match or int(match[1]) not in p.zones:
                return error(url, "unknown zone or command")
            i, command = int(match[1]), match[2]
            if command in ("status", "identifysource"):
                await p.refresh(i, .25)
                return result(url, command, [x for x in p.details() if x["playerid"] == i])
            if command == "getmysyncedplayers":
                return result(url, command, await self.zones.groups(i))
            if m := re.fullmatch(r"getqueue/(\d{1,5})/(\d{1,3}|-1)", command):
                return await self.browse(url, "getqueue", i, *map(int, m.groups()))
            async with self.commands.setdefault(i, asyncio.Lock()):
                if await self.route(i, command, can_generate) is False:
                    return error(url, "unsupported")
            # Match the pending command exactly. The regular audio_event pushes
            # the change to other listeners. No full resync of all 12 zones.
            if "/tts/" in path:
                return result("", "getplayersdetails", [])
            return result(url, "getplayersdetails", [x for x in p.details() if x["playerid"] == i])
        except (Unavailable, KeyError, ValueError, OSError):
            return error(url if "/tts/" not in path else "", "zone or source unavailable")

class Discovery(asyncio.DatagramProtocol):
    def __init__(self, music):
        self.music = music
        self.last = {}

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        if data != b"\x00" or not self.music.trusted(addr[0]) or addr[1] < 1024:
            return
        now = monotonic()
        if now - self.last.get(addr[0], -10) >= 1:
            self.last[addr[0]] = now
            self.transport.sendto(self.music.announcement(), addr)


def pack(message):
    return json.dumps(message, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class Server:
    def __init__(self, music, tts_peer=None):
        self.tts_peer = tts_peer
        self.music = music
        self.clients = {}
        self.count = 0
        self.music.players.publish = self.publish

    def publish(self, message):
        frame = events.TextMessage(data=pack(message))
        for writer, ws in list(self.clients.items()):
            try:
                if writer.transport.get_write_buffer_size() > 131072:
                    writer.close()
                else:
                    writer.write(ws.send(frame))
            except (OSError, ProtocolError):
                writer.close()

    def allowed(self, req, classic):
        headers = dict(req.headers)
        host = headers.get(b"host", b"").split(b":")[0].decode("ascii").lower()
        if host not in {str(self.music.address.ip), self.music.hostname, self.music.hostname + ".local"}:
            return False
        if headers.get(b"sec-fetch-site") == b"cross-site":
            # The web UI and the gateway have different LAN addresses. Allow
            # only registered artwork paths, never commands or socket upgrades.
            if (not re.fullmatch(rb"/cover/[a-f0-9]{24}", req.target)
                    or b"upgrade" in headers or not (b"referer" in headers or b"origin" in headers)):
                return False
        for key in (b"origin", b"referer"):
            if key in headers:
                value = headers[key].decode("ascii")
                if key == b"origin" and classic:
                    continue
                site = urlsplit(value).hostname
                if site not in (host, self.music.hostname, self.music.hostname + ".local"):
                    if not site or not self.music.trusted(site):
                        return False
        return True

    async def websocket(self, req, reader, writer, classic):
        ws = WSConnection(ConnectionType.SERVER)
        ws.initiate_upgrade_connection(list(req.headers), req.target)
        offer = next(iter(ws.events()), None)
        if not isinstance(offer, events.Request):
            return
        if offer.subprotocols and "remotecontrol" not in offer.subprotocols:
            return
        proto = "remotecontrol" if offer.subprotocols else None
        writer.write(ws.send(events.AcceptConnection(subprotocol=proto)))
        writer.write(ws.send(events.TextMessage(data=HELLO)))
        await asyncio.wait_for(writer.drain(), 5)
        p = self.music.players
        await p.refresh_all(1)
        for initial in ({"audio_event": p.details()},
                        {"audio_sync_event": [{"players": self.music.zones.members(i)} for i in p.zones]},
                        {"roomfav_event": [{"playerid": i, "playing slot": self.music.slots.get(i, 0)}
                                           for i in p.zones]}):
            writer.write(ws.send(events.TextMessage(data=pack(initial))))
        self.clients[writer] = ws
        text = ""
        incoming = ws
        if classic:
            # This Miniserver can send unmasked frames. Use wsproto's unmasked
            # receiver only for this stream, keeping all server replies on ws.
            first = await asyncio.wait_for(reader.readexactly(2), 10)
            if not (first[1] & 0x80):
                incoming = Connection(ConnectionType.CLIENT)
            incoming.receive_data(first)
        while True:
            await asyncio.wait_for(writer.drain(), 5)
            for ev in incoming.events():
                if isinstance(ev, events.Ping):
                    writer.write(ws.send(ev.response()))
                elif isinstance(ev, events.CloseConnection):
                    writer.write(ws.send(ev.response()))
                    return
                elif isinstance(ev, events.BytesMessage):
                    writer.write(ws.send(events.CloseConnection(code=1003)))
                    return
                elif isinstance(ev, events.TextMessage):
                    text += ev.data
                    if len(text) > 2048:
                        writer.write(ws.send(events.CloseConnection(code=1009)))
                        return
                    if ev.message_finished:
                        can_generate = classic and writer.get_extra_info("peername")[0] == self.tts_peer
                        async for answer in self.music.responses(text, can_generate, web=not classic):
                            writer.write(ws.send(events.TextMessage(data=pack(answer))))
                        await asyncio.wait_for(writer.drain(), 5)
                        text = ""
            data = await reader.read(4096)
            if not data:
                return
            incoming.receive_data(data)

    async def client(self, reader, writer):
        self.count += 1
        try:
            peer = writer.get_extra_info("peername")[0]
            if self.count > 16 or not self.music.trusted(peer):
                return
            header = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
            http = h11.Connection(h11.SERVER)
            http.receive_data(header)
            req = http.next_event()
            if not isinstance(req, h11.Request) or req.method not in (b"GET", b"HEAD"):
                return
            headers = dict(req.headers)
            upgrade = headers.get(b"upgrade", b"").lower() == b"websocket"
            # The Miniserver sends its bare IP as Origin on the control connection.
            classic = (upgrade and req.target == b"/" and headers.get(b"origin") == peer.encode("ascii")
                       and headers.get(b"sec-websocket-protocol") == b"remotecontrol")
            if not self.allowed(req, classic):
                return
            target = req.target.decode("ascii")
            if re.fullmatch(r"/cover/[a-f0-9]{24}", target):
                image = await self.music.catalog.art.get(target[7:])
                if not image:
                    writer.write(http.send(h11.Response(status_code=404, headers=[(b"Content-Length", b"0")])))
                    writer.write(http.send(h11.EndOfMessage()))
                    await writer.drain()
                    return
                mime, body = image
            elif target.startswith("/speech/"):
                if peer != str(self.music.address.ip):
                    return
                body = self.music.zones.speech.files.get(target)
                if not body:
                    return
                mime = b"audio/mpeg"
            elif req.method != b"GET":
                return
            elif upgrade:
                await self.websocket(req, reader, writer, classic)
                return
            else:
                answer = await self.music.handle(target, peer == self.tts_peer)
                body = pack(answer).encode()
                mime = b"application/json; charset=utf-8"
            origin = headers.get(b"origin")
            headers = [(b"Content-Type", mime),
                       (b"Content-Length", str(len(body)).encode()),
                       (b"Cache-Control", b"private, max-age=120" if mime.startswith(b"image/") else b"no-store"),
                       (b"X-Content-Type-Options", b"nosniff"), (b"Connection", b"close")]
            if mime.startswith(b"image/"):
                # Loxone loads an SVG image and then requests the same bytes via
                # XHR. A cached no-Origin response must not satisfy the XHR.
                headers.append((b"Vary", b"Origin"))
                if origin:
                    headers.append((b"Access-Control-Allow-Origin", origin))
            writer.write(http.send(h11.Response(status_code=200, headers=headers)))
            if req.method == b"GET":
                writer.write(http.send(h11.Data(data=body)))
            writer.write(http.send(h11.EndOfMessage()))
            await asyncio.wait_for(writer.drain(), 5)
        except (ValueError, OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError,
                h11.ProtocolError, ProtocolError):
            pass
        finally:
            self.clients.pop(writer, None)
            self.count -= 1
            writer.close()


async def serve(address, directory, tts_peer=None):
    profiles = Profiles(Path("/opt/innotune/settings"), directory / "zones.json")
    players = Players(profiles.read())
    mac = Path("/sys/class/net/eth0/address").read_text().strip()
    music = Music(address, mac, socket.gethostname().split(".")[0].lower(), players)
    if not music.address.ip.is_private or music.address.network.prefixlen < 24:
        raise ValueError("A local IPv4 network is required")
    server = Server(music, tts_peer)
    try:
        await music.catalog.favorites()
    except Unavailable:
        pass  # The player service can still be starting at boot.
    tcp = await asyncio.start_server(server.client, str(music.address.ip), TCP_PORT, limit=16384)
    loop = asyncio.get_running_loop()
    udp, _ = await loop.create_datagram_endpoint(lambda: Discovery(music), local_addr=("0.0.0.0", UDP_PORT))
    try:
        async with tcp:
            await asyncio.gather(players.listen(), players.update_events(), players.reload(profiles),
                                 tcp.serve_forever())
    finally:
        udp.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address", required=True, help="Local InnoTune IPv4 address with prefix")
    parser.add_argument("--state", default="/var/lib/innotune-loxone", type=Path)
    parser.add_argument("--tts-peer", help="Single trusted Miniserver IPv4 for external speech synthesis")
    args = parser.parse_args()
    asyncio.run(serve(args.address, args.state, args.tts_peer))


if __name__ == "__main__":
    main()
