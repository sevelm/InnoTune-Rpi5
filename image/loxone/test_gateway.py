import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.parse import quote

from wsproto import WSConnection, ConnectionType, events
from wsproto.connection import Connection

from gateway import Music, Discovery, Server, HELLO
from players import Profiles, Players, Unavailable, event_player

LEFT = "02:00:00:00:05:01"
RIGHT = "02:00:00:00:05:02"
MAIN = "02:00:00:00:01:00"


class Layout(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "settings_player").mkdir()
        (self.root / "mapping.txt").write_text("sndc05;usb\nsndc01;usb\nsndc03;usb\n")
        self.profile("01", "1")
        self.profile("02", "1")
        self.profile("03", "0")
        self.profile("05", "2")
        self.path = self.root / "zones.json"
        self.cfg = Profiles(self.root, self.path)

    def profile(self, amp, mode, mac=MAIN):
        p = self.root / "settings_player" / f"dev{amp}.txt"
        p.write_text(f"{mode}\nRaum {amp}\nLinks\nRechts\n{mac}\n{LEFT}\n{RIGHT}\n", encoding="utf-8")

    def test_only_mapped_enabled_and_split(self):
        zones = self.cfg.read()
        self.assertEqual([(z["id"], z["profile"], z["player"]) for z in zones],
                         [(1, "dev01", MAIN), (2, "dev05-L", LEFT), (3, "dev05-R", RIGHT)])

    def test_reassignments_persist_and_do_not_renumber(self):
        self.cfg.read()
        self.profile("01", "0")
        self.profile("03", "1", "02:00:00:00:03:00")
        self.assertEqual([z["id"] for z in self.cfg.read()], [2, 3, 4])
        self.profile("01", "1")
        self.assertEqual([z["id"] for z in Profiles(self.root, self.path).read()], [1, 2, 3, 4])
        self.profile("05", "0")
        self.assertEqual([z["id"] for z in self.cfg.read()], [1, 4])

    def test_duplicate_ids_rejected_and_registry_intact(self):
        self.cfg.read()
        original = self.path.read_bytes()
        self.profile("03", "1")
        with self.assertRaises(ValueError):
            self.cfg.read()
        self.assertEqual(self.path.read_bytes(), original)


class LMS:
    def __init__(self):
        self.writes = []
        self.levels = {LEFT: 15, RIGHT: 35}
        self.offline = set()
        self.modes = {LEFT: "stop", RIGHT: "stop"}

    def __call__(self, player, args):
        if args[0] == "players":
            return {"players_loop": [{"playerid": key, "connected": int(key not in self.offline),
                                      "model": "squeezelite"} for key in self.levels]}
        if args[:2] == ["favorites", "items"]:
            return {"loop_loop": [{"id": "fd.0", "isaudio": 0, "name": "Folder"},
                                  {"id": "fd.1", "isaudio": 1, "name": "Radio", "url": "https://live.test/radio"}]}
        if args[0] == "status":
            if player in self.offline:
                return {"player_connected": 0, "mode": "stop"}
            return {"player_connected": 1, "mode": self.modes[player], "power": 1,
                    "mixer volume": self.levels[player], "playlist_tracks": 1, "time": 0,
                    "playlist_loop": [{"title": "Büro", "artist": "Test", "url": "https://live.test/radio"}]}
        self.writes.append((player, args))
        if args[:2] == ["mixer", "volume"]:
            offset = self.levels[player] if args[-1][0] in "+-" else 0
            self.levels[player] = min(100, max(0, offset + int(args[-1])))
        if args[0] in ("play", "pause", "stop"):
            self.modes[player] = args[0]
        return {}


class Integration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.lms = LMS()
        self.players = Players([dict(id=1, player=LEFT, name="Büro"),
                                dict(id=2, player=RIGHT, name="Raum 2")], self.lms)
        self.music = Music("127.0.0.1/24", MAIN, "innotune", self.players)
        self.handle = self.music.handle

    async def test_discovery_only_for_local_exact_search(self):
        d = Discovery(self.music)
        t = Mock()
        d.connection_made(t)
        for data, ip in [(b"", "127.0.0.4"), (b"\x00", "192.168.10.17"), (b"\x00"*2, "127.0.0.1")]:
            d.datagram_received(data, (ip, 7071))
        t.sendto.assert_not_called()
        for _ in range(2):
            d.datagram_received(b"\0", ("127.0.0.3", 7071))
        t.sendto.assert_called_once_with(self.music.announcement(), ("127.0.0.3", 7071))
        self.assertIn(b"SubType:0", self.music.announcement())
        self.assertIn(b"MAC:020000000100", self.music.announcement())

    async def test_read_only(self):
        data = await self.handle("/audio/cfg/all")
        self.assertEqual(list(data), ["configall_result", "command"])
        self.assertEqual([z["name"] for z in data["configall_result"][0]["players"]], ["Büro", "Raum 2"])
        for path in ("cfg/mac", "cfg/scanstatus", "cfg/getplayersdetails", "cfg/getkey",
                     "cfg/getsyncedplayers", "1/status", "2/getqueue/0/50"):
            response = await self.handle("audio/" + path)
            self.assertTrue(next(iter(response)).endswith("_result"))
        self.assertEqual(self.lms.writes, [])

    async def test_controls_routed_to_right_zone_only(self):
        for command in ("play", "pause", "resume", "volume/10", "volume/%2B5", "volume/-2",
                        "queueminus", "queueplus", "stop"):
            url = "audio/2/" + command
            data = await self.handle(url)
            self.assertEqual(data["command"], url)
            self.assertEqual([z["playerid"] for z in data["getplayersdetails_result"]], [2])
        self.assertEqual(self.lms.levels, {LEFT: 15, RIGHT: 13})
        self.assertEqual(self.lms.writes[1], (RIGHT, ["pause", "1"]))
        self.assertTrue(all(player == RIGHT for player, _ in self.lms.writes))
        self.assertEqual(len(self.lms.writes), 9)

    async def test_no_arbitrary_actions_or_offline_replay(self):
        await self.players.refresh_all(0)
        self.lms.offline.add(LEFT)
        for command in ("1/play", "2/volume/101", "cfg/restart", "0/play", "3/on", "cfg/resetplayers",
                        "1/playlist/clear", "2/favoriteplay/fbad.1", "2/volume/10%0Aplay",
                        "2/playurl/http://example.invalid", "2/play/everywhere", "2/alarm/90"):
            self.assertIn("audio_error", await self.handle("audio/" + command))
        self.lms.offline.clear()
        await self.players.refresh_all(0)
        self.assertEqual(self.lms.writes, [])

    async def test_automatic_reload_and_reconnect(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "settings_player").mkdir()
            (root / "mapping.txt").write_text("sndc05;usb\nsndc01;usb\n")
            dev = root / "settings_player/dev05.txt"
            dev.write_text(f"2\nAmp\nL\nR\n\n{LEFT}\n{RIGHT}\n")
            single = root / "settings_player/dev01.txt"
            single.write_text("0\n")
            profiles = Profiles(root, root / "ids.json")
            p = Players(profiles.read(), self.lms)
            task = asyncio.create_task(p.reload(profiles, .01))
            try:
                self.lms.offline.add(LEFT)
                self.lms.levels[MAIN] = 9
                self.lms.modes[MAIN] = "stop"
                single.write_text(f"1\nAdditional\n\n\n{MAIN}\n\n\n")
                async with asyncio.timeout(2):
                    while p.online != {2, 3}:
                        await asyncio.sleep(.01)
                self.assertEqual(list(p.zones), [1, 2, 3])
                self.lms.offline.clear()
                await p.refresh_all(0)
                self.assertEqual(p.online, {1, 2, 3})
                self.assertEqual(p.zones[1]["player"], LEFT)
                dev.write_text("0\n")
                async with asyncio.timeout(2):
                    while list(p.zones) != [3]:
                        await asyncio.sleep(.01)
                self.assertEqual(self.lms.writes, [])
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def test_favorites_only_from_lms(self):
        items = (await self.handle("audio/cfg/getroomfavs/2/0/8"))["getroomfavs_result"][0]["items"]
        self.assertEqual([x["name"] for x in items], ["Radio"])
        await self.handle("audio/2/roomfav/play/1")
        self.assertEqual(self.lms.writes, [(RIGHT, ["favorites", "playlist", "play", "item_id:fd.1"])])

    async def test_feedback_no_writeback(self):
        emitted = []
        self.players.publish = emitted.append
        mac = quote(LEFT).encode()
        self.assertEqual(event_player(mac + b" mixer volume 4"), LEFT)
        self.assertIsNone(event_player(mac + b" mixer volume %3F"))
        self.assertIsNone(event_player(mac + b" status - 1"))
        await self.players.refresh_all(0)
        emitted.clear()
        self.lms.levels[LEFT] = 4
        task = asyncio.create_task(self.players.update_events())
        try:
            self.players.changed(1)
            self.players.changed(1)
            await asyncio.sleep(.35)
            self.assertEqual(len(emitted), 1)
            self.assertEqual(emitted[0]["audio_event"][0]["volume"], 4)
            self.assertEqual(self.lms.writes, [])
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_browser_on_miniserver_can_read_covers_only(self):
        server = Server(self.music)
        img = b"/cover/" + b"a"*24
        headers = [(b"host", b"127.0.0.1:7091"), (b"sec-fetch-site", b"cross-site")]
        local = [(b"referer", b"http://127.0.0.222/")]
        self.assertTrue(server.allowed(Mock(target=img, headers=headers + local), False))
        self.assertFalse(server.allowed(Mock(target=img, headers=headers), False))
        self.assertFalse(server.allowed(Mock(target=b"/audio/1/play", headers=headers + local), False))
        self.assertFalse(server.allowed(Mock(target=img, headers=headers + local + [(b"upgrade", b"websocket")]), False))
        self.assertFalse(server.allowed(Mock(target=img, headers=headers + [(b"referer", b"http://192.168.9.9/")]), False))

    async def test_web_cover_blob_read_is_limited_to_lan_artwork(self):
        server = Server(self.music)
        tcp = await asyncio.start_server(server.client, "127.0.0.1", 0)
        port = tcp.sockets[0].getsockname()[1]
        img = b"/cover/" + b"a"*24
        site = b"http://127.0.0.222"

        async def read(path, origin):
            r, w = await asyncio.open_connection("127.0.0.1", port)
            try:
                w.write(b"GET " + path + b" HTTP/1.1\r\nHost: 127.0.0.1:7091\r\n"
                        b"Sec-Fetch-Site: cross-site\r\nReferer: " + site + b"/\r\n"
                        + (b"Origin: " + origin + b"\r\n" if origin else b"") + b"\r\n")
                return await r.read()
            finally:
                w.close()
                await w.wait_closed()

        async with tcp, asyncio.timeout(5):
            with patch.object(self.music.catalog.art, "get", return_value=(b"image/jpeg", b"test")) as get:
                plain = await read(img, None)
                self.assertIn(b"Vary: Origin\r\n", plain)
                self.assertNotIn(b"Access-Control-Allow-Origin:", plain)
                data = await read(img, site)
                self.assertIn(b"Access-Control-Allow-Origin: " + site + b"\r\n", data)
                self.assertIn(b"Vary: Origin\r\n", data)
                self.assertTrue(data.endswith(b"\r\n\r\ntest"))
                self.assertEqual(await read(img, b"https://example.invalid"), b"")
                self.assertEqual(await read(b"/audio/1/play", site), b"")
                self.assertEqual(get.await_count, 2)

    async def test_classic_miniserver_origin_must_match_remote_address(self):
        server = Server(self.music)
        tcp = await asyncio.start_server(server.client, "127.0.0.1", 0)
        port = tcp.sockets[0].getsockname()[1]
        # The Miniserver sends its bare IPv4 address, not a URL, as Origin.
        upgrade = (b"GET / HTTP/1.1\r\nHost: 127.0.0.1:7091\r\nUpgrade: WebSocket\r\n"
                   b"Connection: keep-alive, Upgrade\r\nSec-WebSocket-Version: 13\r\n"
                   b"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                   b"Sec-WebSocket-Protocol: remotecontrol\r\n")
        async def send(request):
            r, w = await asyncio.open_connection("127.0.0.1", port)
            try:
                w.write(request + b"\r\n\r\n")
                return await r.readline()
            finally:
                w.close()
                await w.wait_closed()
        async with tcp, asyncio.timeout(5):
            for origin in (b"127.0.0.2", b"127.0.0.1.example.org", b"null",
                           b"127.0.0.1\r\nSec-Fetch-Site: cross-site",
                           b"127.0.0.1\r\nReferer: https://example.invalid/"):
                self.assertEqual(await send(upgrade + b"Origin: " + origin), b"")
            self.assertEqual(await send(b"GET /audio/1/play HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                                        b"Origin: 127.0.0.1"), b"")
            self.assertTrue((await send(upgrade + b"Origin: 127.0.0.1")).startswith(b"HTTP/1.1 101 "))
            self.assertEqual(self.lms.writes, [])

    async def test_miniserver_startup_frames_and_standard_client_isolation(self):
        server = Server(self.music)
        tcp = await asyncio.start_server(server.client, "127.0.0.1", 0)
        port = tcp.sockets[0].getsockname()[1]
        async with tcp, asyncio.timeout(6):
            for legacy, masked in ((True, False), (True, True), (False, False)):
                with self.subTest(legacy=legacy, masked=masked):
                    r, w = await asyncio.open_connection("127.0.0.1", port)
                    try:
                        client = WSConnection(ConnectionType.CLIENT)
                        extra = [(b"Origin", b"127.0.0.1")] if legacy else []
                        w.write(client.send(events.Request(host="127.0.0.1", target="/",
                                                           subprotocols=["remotecontrol"], extra_headers=extra)))
                        async def messages():
                            text = ""
                            while block := await r.read(4096):
                                client.receive_data(block)
                                for ev in client.events():
                                    if isinstance(ev, events.TextMessage):
                                        text += ev.data
                                        if ev.message_finished:
                                            yield text
                                            text = ""
                                    elif isinstance(ev, (events.Pong, events.CloseConnection)):
                                        yield ev
                        messages_in = messages()
                        self.assertEqual(await anext(messages_in), HELLO)
                        # The classic Miniserver sends unmasked frames immediately after the greeting.
                        sender = client if masked else Connection(ConnectionType.SERVER)
                        cmds = ("iamaminiserver/127.0.0.1", "miniserverport/80", "all")
                        seq = b"".join(sender.send(events.TextMessage(data="audio/cfg/" + cmd)) for cmd in cmds)
                        w.write(seq[:1])
                        await asyncio.sleep(.01)
                        w.write(seq[1:])
                        for k in ("audio_event", "audio_sync_event", "roomfav_event"):
                            self.assertIn(k, json.loads(await anext(messages_in)))
                        if not legacy:
                            self.assertEqual((await anext(messages_in)).code, 1002)
                            continue
                        for cmd, key in zip(cmds, ("iamamusicserver", "miniserverport", "configall")):
                            reply = json.loads(await anext(messages_in))
                            self.assertEqual(reply["command"], "audio/cfg/" + cmd)
                            self.assertIn(key + "_result", reply)
                        self.assertEqual(len(reply["configall_result"][0]["players"]), 2)
                        for cmd in ("getsyncedplayers", "getplayersdetails", "getroomfavs/1/0/8",
                                    "getroomfavs/2/0/8", "iamaminiserverdone", "mac", "getmonitorstatus"):
                            path = "audio/cfg/" + cmd
                            w.write(sender.send(events.TextMessage(data=path)))
                            reply = json.loads(await anext(messages_in))
                            self.assertEqual(reply["command"], path)
                            key = "iamamusicserver" if cmd == "iamaminiserverdone" else cmd.split("/")[0]
                            self.assertIn(key + "_result", reply)
                        self.assertIsNone(reply["getmonitorstatus_result"])
                        w.write(sender.send(events.Ping(payload=b"ok")))
                        self.assertEqual(await anext(messages_in), events.Pong(payload=b"ok"))
                        w.write(sender.send(events.CloseConnection(code=1000)))
                        self.assertEqual((await anext(messages_in)).code, 1000)
                    finally:
                        w.close()
                        await w.wait_closed()
            self.assertEqual(self.lms.writes, [])

    async def test_local_socket_http_and_ws(self):
        server = Server(self.music)
        tcp = await asyncio.start_server(server.client, "127.0.0.1", 0)
        port = tcp.sockets[0].getsockname()[1]
        async with tcp, asyncio.timeout(5):
            r, w = await asyncio.open_connection("127.0.0.1", port)
            w.write(b"GET /audio/cfg/all HTTP/1.1\r\nHost: 127.0.0.1:7091\r\n\r\n")
            body = (await r.read()).split(b"\r\n\r\n")[1]
            self.assertIn("configall_result", json.loads(body))
            w.close()
            r, w = await asyncio.open_connection("127.0.0.1", port)
            w.write(b"GET /audio/1/play HTTP/1.1\r\nHost: 127.0.0.1\r\nOrigin: https://example.invalid\r\n\r\n")
            self.assertEqual(await r.read(), b"")
            w.close()
            client = WSConnection(ConnectionType.CLIENT)
            r, w = await asyncio.open_connection("127.0.0.1", port)
            w.write(client.send(events.Request(host="127.0.0.1", target="/", subprotocols=["remotecontrol"])))
            frames = []
            async def receive(n):
                while len(frames) < n:
                    data = await r.read(4096)
                    self.assertTrue(data)
                    client.receive_data(data)
                    frames.extend(x.data for x in client.events() if isinstance(x, events.TextMessage))
            await receive(4)
            self.assertEqual(frames[0], HELLO)
            self.assertEqual(len(json.loads(frames[1])["audio_event"]), 2)
            w.write(client.send(events.TextMessage(data="audio/cfg/mac")))
            await receive(5)
            self.assertEqual(json.loads(frames[4])["mac_result"][0]["macaddress"], MAIN)
            self.assertEqual(self.lms.writes, [])
            self.lms.levels[RIGHT] = 27
            await self.players.refresh(2)
            await receive(6)
            self.assertEqual(json.loads(frames[5])["audio_event"][0]["volume"], 27)
            w.write(client.send(events.CloseConnection(code=1000)))
            await w.drain()
            w.close()
            await w.wait_closed()
