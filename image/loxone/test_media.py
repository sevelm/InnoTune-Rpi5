from pathlib import Path
from tempfile import TemporaryDirectory
import asyncio
import unittest
from unittest.mock import patch

from gateway import Music, pack
from players import Players
from test_gateway import LMS, MAIN, LEFT, RIGHT


class Server(LMS):
    def __init__(self):
        super().__init__()
        self.synced = False
        self.track = {"url": "http://live.test/2", "title": "Jetzt", "remote": 1}
        self.count = 1
        self.added = None
        self.index = 0

    def __call__(self, player, args):
        if args[:2] == ["favorites", "items"]:
            items = [dict(id="fa." + str(i), name="Radio " + str(i), isaudio=1,
                          url=f"http://live.test/{i}", image=f"/imageproxy/https%3A%2F%2Flogo.test%2F{i}.png/image.png")
                     for i in [1, 2, 3]]
            items.append(dict(id="fa.4", name="Gong", isaudio=1, url="file:///gong.wav"))
            return {"loop_loop": items}
        if args[0] == "status":
            data = super().__call__(player, args)
            if self.synced:
                data.update(sync_master=LEFT, sync_slaves=RIGHT)
            pos = self.index if args[1] == "-" else args[1]
            row = self.added if pos == 1 and self.added else self.track
            data.update(playlist_tracks=self.count, playlist_cur_index=self.index,
                        playlist_loop=[dict(row, **{"playlist index": pos})])
            return data
        if args[0] == "sync":
            self.synced = args[1] != "-"
        if args[:2] == ["playlists", "tracks"]:
            return {"playlisttracks_loop": [dict(title="Gong", url="file:///media/Soundfiles/Klang.mp3"),
                                            dict(title="Radio 2", url="http://live.test/2"),
                                            dict(title="Ansage", url="http://127.0.0.1:7091/speech/test")]}
        if args[0] == "playlists":
            return {"playlists_loop": [{"id": 13, "playlist": "Musik"}]}
        if args[0] in ("search", "radionet"):
            if "item_id:4" in args:
                return {"loop_loop": [dict(id="4.3", name="Austria (526)", hasitems=1)]}
            return {"loop_loop": [dict(name="Radio Ö3", id="1.0", url="https://radio.test/oe3", isaudio=1),
                                  dict(name="Radio 2", id="1.1", url="http://live.test/2", isaudio=1),
                                  dict(name="Pod", url="http://opml.radiotime.com/Tune.ashx?id=t23", isaudio=1),
                                  dict(name="Privat", url="file:///media/Soundfiles/Klang.mp3", isaudio=1)]}
        if args[0] == "musicfolder":
            return {"folder_loop": [dict(type="folder", filename="Lokal", id=11),
                                    dict(type="track", title="Musik", id=41),
                                    dict(type="folder", id=5, url="file:///media/Soundfiles/tts")], "count": 3}
        if args[0] == "songinfo":
            return {"songinfo_loop": [{"id": 41}, {"url": "file:///media/Beispiel.mp3"}]}
        if args[0] == "titles":
            return {"titles_loop": [dict(id=41, title="Titel"),
                                    dict(id=45, title="Privat", url="file:///media/Soundfiles/tts/Text.mp3")]}
        if args[:2] == ["playlist", "add"]:
            self.added = {"url": args[2], "title": "Gong"}
            self.count += 1
        if args[:2] == ["playlist", "delete"]:
            self.added = None
            self.count -= 1
        if args[:2] == ["playlist", "index"] and self.added:
            self.index = int(args[2])
            if len(args) == 3:
                self.modes[player] = "play"
        return super().__call__(player, args)


class Media(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.lms = Server()
        self.p = Players([dict(id=1, player=LEFT, name="Büro", profile="dev05-L"),
                          dict(id=2, player=RIGHT, name="Raum 2", profile="dev05-R")], self.lms)
        self.m = Music("127.0.0.1/24", MAIN, "innotune", self.p)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = self.m.catalog.mpd = self.m.catalog.root = Path(tmp.name).resolve()
        self.m.zones.speech.root = self.root
        (self.root / "Klang.mp3").write_bytes(b"test" * 50)
        (self.root / "Gong.m3u").write_text("Klang.mp3\n")
        (self.root / "Bad.m3u").write_text("../test.mp3\n")
        await self.p.refresh_all(0)

    async def send(self, command, key="getplayersdetails"):
        result = await self.m.handle("audio/" + command)
        self.assertIn(key + "_result", result, command)
        return result[key + "_result"]

    async def denied(self, path):
        self.assertIn("audio_error", await self.m.handle("audio/" + path))

    async def test_radio_favorite_changes_use_only_known_stations(self):
        stored = []
        writes = []
        def favorites(player, args):
            if args[:2] == ["favorites", "items"]:
                return {"loop_loop": list(stored)}
            if args[0] != "favorites":
                return self.lms(player, args)
            writes.append(args)
            if args[1] == "add":
                stored.append(dict(isaudio=1, name=args[3][6:], url=args[2][4:], id="fac.5"))
            if args[1] == "delete":
                stored[:] = [r for r in stored if r["url"] != args[2][4:]]
            return {}
        self.p.request = favorites
        emitted = []
        self.p.publish = emitted.append
        row = dict(name="Pop (Wien / AT)", url="https://radio.test/pop")
        key = self.m.catalog.radio.remember(row)
        url = "audio/cfg/favorites/addpath/Pop%20(Wien%20%2F%20AT)/" + key
        for reply in await asyncio.gather(self.m.handle(url), self.m.handle(url)):
            self.assertEqual(reply, {"command": url, "favorites_result": []})
        self.assertEqual(writes, [["favorites", "add", "url:https://radio.test/pop", "title:Pop (Wien / AT)"]])
        self.assertTrue(any("favoriteschanged_event" in v for v in emitted))
        token = (await self.send("cfg/getfavorites/0/50", "getfavorites"))[0]["items"][0]["id"]
        await self.send("cfg/favorites/delete/" + token, "favorites")
        self.assertFalse(stored)
        await self.denied("cfg/favorites/delete/" + token)
        await self.denied("cfg/favorites/addpath/Bad/file:///media/Gong.mp3")
        await self.denied("cfg/favorites/addpath/Bad/r0000000000000000")
        self.assertEqual(len(writes), 2)

    async def test_current_radio_can_be_saved_after_restart_and_matching_favorite_is_not_duplicated(self):
        track = dict(url="https://radio.test/fm4", remote_title="FM4 (Wien, Österreich / Pop)")
        self.lms.track = track
        await self.p.refresh(1)
        key = self.p.states[1]["audiopath"]
        self.assertNotIn(key, self.m.catalog.radio.entries)
        self.assertEqual(self.m.catalog._station_for_save(key)["url"], track["url"])
        def duplicate(player, args):
            if args[:2] == ["favorites", "items"]:
                return {"loop_loop": [dict(id="ab.1", name="Radio FM4 (Wien)",
                                           url="https://opml.radiotime.com/Tune.ashx?id=s123", isaudio=1)]}
            return self.lms(player, args)
        self.p.request = duplicate
        await self.send("cfg/favorites/addpath/FM4%20(Wien%20%2F%20AT)/" + key, "favorites")
        self.assertEqual(self.lms.writes, [])
        self.lms.track = dict(url="file:///media/Soundfiles/Klang.mp3")
        await self.p.refresh(1)
        await self.denied("cfg/favorites/addpath/FM4/" + key)
        self.assertEqual(self.lms.writes, [])

    async def test_skip_radio_in_both_directions_skips_gong(self):
        await self.send("1/queueplus")
        self.assertEqual(self.lms.writes[-1][1][-1], "item_id:fa.3")
        self.lms.track["url"] = "http://live.test/3"
        await self.send("1/queueplus")
        self.assertEqual(self.lms.writes[-1][1][-1], "item_id:fa.1")
        self.lms.track["url"] = "http://live.test/1"
        await self.send("1/queueminus")
        self.assertEqual(self.lms.writes[-1][1][-1], "item_id:fa.3")
        self.lms.count = 2
        await self.send("1/queueplus")
        self.assertEqual(self.lms.writes[-1], (LEFT, ["playlist", "index", "+1"]))
        await self.send("1/queue/2")
        self.assertEqual(self.lms.writes[-1], (LEFT, ["playlist", "index", "1"]))
        await self.denied("1/queue/3")

    async def test_skip_during_tunein_intro(self):
        def intro(player, args):
            output = self.lms(player, args)
            if args[0] == "status":
                output.update(current_title="Radio 1", duration=16.99)
            return output
        self.p.request = intro
        self.lms.track["url"] = "https://cdn.test/short-intro.mp3"
        await self.send("1/queueminus")
        self.assertEqual(self.lms.writes[-1][1][-1], "item_id:fa.3")
        self.lms.count = 2
        await self.send("1/queueplus")
        self.assertEqual(self.lms.writes[-1][1], ["playlist", "index", "+1"])

    async def test_cover_and_favorite_identity(self):
        result = await self.send("cfg/getfavorites/0/50", "getfavorites")
        self.assertEqual(result[0]["totalitems"], 3)
        self.assertNotIn("live.test", pack(result))
        await self.p.refresh(1)
        self.assertEqual(self.p.states[1]["coverurl"], result[0]["items"][1]["coverurl"])
        self.assertRegex(self.p.states[1]["coverurl"], r"^http://127\.0\.0\.1:7091/cover/[a-f0-9]{24}$")
        await self.denied("1/roomfav/play/4")
        await self.send("1/favoriteplay/" + result[0]["items"][2]["id"])
        self.assertEqual(self.lms.writes[-1][1][-1], "item_id:fa.3")

    async def test_radio_redirect_keeps_station_logo_until_another_source_is_selected(self):
        source = dict(name="Radiosender", url="https://radio.test/live",
                      image="/imageproxy/https%3A%2F%2Flogo.test%2Fx.png/image.png")
        self.m.catalog.chosen[1] = source, source["url"]
        self.lms.track.update(url="https://cdn.test/redirect", remote_title=source["name"], title="Musiktitel")
        await self.p.refresh(1)
        first = self.p.states[1]
        self.assertEqual((first["station"], first["title"]), ("Radiosender", "Musiktitel"))
        self.assertEqual(first["coverurl"], self.m.catalog.art.url(source["image"]))
        self.lms.track.update(url="https://cdn.test/next", remote_title="Anderer Sender")
        await self.p.refresh(1)
        self.assertEqual(self.p.states[1]["station"], "Anderer Sender")
        self.assertFalse(self.p.states[1]["coverurl"])
        self.assertNotIn(1, self.m.catalog.chosen)

    async def test_lms_folder_id_rotates_on_every_request(self):
        data = (await self.send("cfg/getfavorites/0/50", "getfavorites"))[0]["items"]
        def renewed(player, args):
            output = self.lms(player, args)
            for entry in output.get("loop_loop", []):
                entry["id"] = entry["id"].replace("fa.", "cf08.")
            return output
        self.p.request = renewed
        await self.send("1/favoriteplay/" + data[2]["id"])
        self.assertEqual(self.lms.writes[-1][1][-1], "item_id:cf08.3")

    async def test_browse_and_search(self):
        data = (await self.send("cfg/getmediafolder/0/0/50", "getmediafolder"))[0]
        self.assertEqual([x["id"] for x in data["items"]], ["local", "countries", "genres"])
        self.assertEqual(data["totalitems"], 3)
        page = (await self.send("cfg/getmediafolder/countries/0/20", "getmediafolder"))[0]
        self.assertEqual(page["items"][0]["name"], "Österreich")
        folder = page["items"][0]["id"]
        page = (await self.send(f"cfg/getmediafolder/{folder}/0/1", "getmediafolder"))[0]
        self.assertEqual(page["totalitems"], 2)
        token = page["items"][0]["id"]
        search = await self.send("cfg/globalsearch/local:track%235,station%235/Radio", "globalsearch")
        self.assertFalse(search["track"]["items"])
        self.assertNotIn("Privat", pack(search))
        self.assertNotIn("Pod", pack(search))
        self.assertEqual(len(search["station"]["items"]), 4)
        self.assertEqual(search["station"]["items"][-1]["audiopath"], token)
        self.assertNotIn("radio.test", pack(search))
        await self.send(f"2/library/play/{token}/parentpath/{folder}/1")
        self.assertEqual(self.lms.writes, [(RIGHT, ["playlist", "play", "https://radio.test/oe3", "Radio Ö3"])])
        for bad in ("2/playurl/file:///x", "2/library/play/t41", "2/library/play/d11", "2/library/play/t42",
                    "1/playlist/play/m0000000000000000", "2/queueinsert/http://example.invalid",
                    "2/queueadd/../x", "2/queue/0", "2/playurl/r1234", "cfg/getmediafolder/d11/0/50"):
            await self.denied(bad)
        self.assertEqual(len(self.lms.writes), 1)

    async def test_playlists_resolved_at_playback(self):
        result = (await self.send("cfg/getplaylists2/lms/noUser/0/0/50", "getplaylists2"))[0]
        self.assertEqual([x["name"] for x in result["items"]], ["Musik"])
        tracks = (await self.send("cfg/getplaylists2/lms/noUser/p13/0/50", "getplaylists2"))[0]
        self.assertEqual([x["name"] for x in tracks["items"]], ["Radio 2"])
        await self.send("1/playurl/" + tracks["items"][0]["id"])
        await self.send("2/playlist/play/p13")
        self.assertEqual(self.lms.writes, [(i, ["playlist", "play", "http://live.test/2", "Radio 2"])
                                           for i in [LEFT, RIGHT]])
        await self.denied("1/playlist/play/p14")
        await self.denied("1/playlist/play/mabc")
        self.assertNotIn("Gong", pack(await self.send("cfg/getplaylists/0/20", "getplaylists")))

    async def test_no_local_audio_in_status_or_queue(self):
        for url in ("file:///media/Soundfiles/Klang.mp3", "http://127.0.0.1:7091/speech/test"):
            self.lms.track = dict(url=url, artist="Private", title="Klang", album="Gong")
            await self.p.refresh(1)
            status = pack(self.p.states[1])
            self.assertNotIn("Private", status)
            self.assertNotIn("Klang", status)
            self.assertNotIn("Gong", status)
            self.assertFalse((await self.send("1/getqueue/0/20", "getqueue"))[0]["items"])
            await self.denied("1/queue/1")
        self.assertFalse(self.lms.writes)

    async def test_artwork_preferred_and_falls_back_to_station(self):
        favs = (await self.send("cfg/getfavorites/0/50", "getfavorites"))[0]["items"]
        self.lms.track.update(artwork_url="/imageproxy/https%3A%2F%2Fcover.test%2Fx.jpg/image.jpg")
        await self.p.refresh(1)
        url = self.p.states[1]["coverurl"]
        self.assertNotEqual(url, favs[1]["coverurl"])
        self.assertEqual(self.p.states[1]["audiotype"], 1)
        art = self.m.catalog.art
        key = url.rsplit("/", 1)[1]
        with patch("artwork.fetch", side_effect=[None, (b"image/jpeg", b"picture")]) as get:
            self.assertEqual(await art.get(key), (b"image/jpeg", b"picture"))
            self.assertEqual(await art.get(key), (b"image/jpeg", b"picture"))
            self.assertEqual(get.call_count, 2)
            self.assertIn("cover.test", get.call_args_list[0].args[0])
            self.assertIn("logo.test", get.call_args_list[1].args[0])
            self.assertTrue(get.call_args_list[1].args[0].endswith("/image_300x300.png"))
            self.assertFalse(await art.get("abcdef"))
            self.assertFalse(art.url("https://example.test/1.jpg", "/../index.html", "/speech/private"))

    async def test_search_drops_unrelated_stations(self):
        hits = await self.send("cfg/globalsearch/local:station%235/%C3%963", "globalsearch")
        self.assertEqual([x["name"] for x in hits["station"]["items"]], ["Radio Ö3"])

    async def test_radio_service_directories(self):
        services = await self.send("cfg/getradios", "getradios")
        self.assertEqual([s["cmd"] for s in services], ["local", "world", "music"])
        self.assertTrue(all(s["type"] == 1 for s in services))
        page = (await self.send("cfg/getservicefolder/world/noUser/countries/0/20", "getservicefolder"))[0]
        self.assertEqual(page["id"], "countries")
        country = page["items"][0]
        self.assertEqual(country["name"], "Österreich")
        folder = country["id"]
        rows = (await self.send(f"cfg/getservicefolder/world/noUser/{folder}/0/20", "getservicefolder"))[0]
        token = rows["items"][0]["id"]
        self.assertEqual(rows["id"], folder)
        await self.send(f"1/serviceplay/world/noUser/{token}/parentpath/{folder}/0")
        self.assertEqual(self.lms.writes[-1], (LEFT, ["playlist", "play", "https://radio.test/oe3", "Radio Ö3"]))
        await self.denied("1/serviceplay/world/noUser/ttsgong")
        await self.denied("cfg/getservicefolder/random/noUser/0/0/20")

    async def test_web_radio_completes_first_request_without_progress_callback(self):
        folders = [(f"b{k:016x}", f"Land {k}", None) for k in range(170)]
        with patch.object(self.m.catalog.radio, "folder", return_value=folders):
            for path in ("getservicefolder/world/noUser/countries", "getservicefolder/music/noUser/genres",
                         "getmediafolder/countries"):
                key = path.split("/")[0] + "_result"
                cmd = "audio/cfg/" + path
                replies = [a async for a in self.m.responses(cmd + "/0/50", web=True)]
                self.assertEqual(len(replies), 1)
                page = replies[0][key][0]
                self.assertEqual(page["id"], path.split("/")[-1])
                self.assertEqual((page["start"], page["totalitems"]), (0, 170))
                self.assertEqual([x["id"] for x in page["items"]], [x[0] for x in folders])
                first = (await self.m.handle(cmd + "/0/50"))[key][0]
                self.assertEqual(first["items"], page["items"][:50])
                more = (await self.m.handle(cmd + "/50/50", web=True))[key][0]
                self.assertEqual(more["items"], page["items"][50:100])

    async def test_radio_search_has_both_loxone_panes(self):
        sources = await self.send("cfg/globalsearch/describe", "globalsearch")
        spec = "|".join(k + ":" + "#5,".join(groups) + "#5" for k, groups in sources.items())
        cmd = "audio/cfg/globalsearch/" + spec + "/%C3%963"
        answers = [a async for a in self.m.responses(cmd)]
        self.assertEqual([a["type"] for a in answers], ["local", "tunein"])
        self.assertEqual(answers[0]["globalsearch_result"]["station"], answers[1]["globalsearch_result"]["station"])
        self.assertEqual(answers[1]["globalsearch_result"]["station"]["items"][0]["name"], "Radio Ö3")
        self.assertNotIn("playlist", answers[1]["globalsearch_result"])
        self.assertEqual(len([v async for v in self.m.responses("audio/1/status")]), 1)

    async def test_radio_failure_preserves_favorites(self):
        from players import Unavailable
        def request(player, args):
            if args[0] in ("search", "radionet"):
                raise Unavailable()
            return self.lms(player, args)
        self.p.request = request
        data = await self.send("cfg/globalsearch/local:station#5/Radio%202", "globalsearch")
        self.assertEqual([r["name"] for r in data["station"]["items"]], ["Radio 2"])
        await self.send("1/playurl/" + data["station"]["items"][0]["audiopath"])
        self.assertEqual(self.lms.writes[-1][1][-1], "item_id:fa.2")

    async def test_groups_and_offline(self):
        for command in ["1/sync/2/3", "1/sync/2/2", "1/sync/1", "1/sync/2/off"]:
            await self.denied(command)
        self.lms.offline.add(RIGHT)
        await self.denied("1/sync/2")
        self.lms.offline.clear()
        self.assertEqual(self.lms.writes, [])
        await self.send("1/sync/2")
        self.assertEqual(self.lms.writes[-1], (LEFT, ["sync", RIGHT]))
        data = await self.send("cfg/getsyncedplayers", "getsyncedplayers")
        self.assertEqual([v["playerid"] for v in data[0]["players"]], [1, 2])
        await self.denied("1/bell/5")
        await self.send("1/unsync")
        self.assertEqual(self.lms.writes[-1], (RIGHT, ["sync", "-"]))
        self.assertFalse(await self.send("cfg/getsyncedplayers", "getsyncedplayers"))

    async def test_linein_split_isolation(self):
        routes = {}
        def connect(card, channel, source):
            routes[card, channel] = (source, "188") if source else None
        with patch("zones.devices", return_value={"05"}), patch("zones.line_change", connect), \
                patch("zones.line_status", lambda card, channel: routes.get((card, channel))):
            self.assertEqual(len(await self.send("cfg/getinputs", "getinputs")), 1)
            await self.denied("1/linein02")
            await self.send("1/linein05")
            self.assertEqual(self.p.states[1]["audiotype"], 6)
            self.assertEqual(routes, {("05", "li"): ("05", "188")})
            await self.send("1/pause")
            self.assertIsNone(routes["05", "li"])
            routes["05", "re"] = ("01", "433")
            await self.denied("2/linein/05")
            self.assertEqual(self.lms.writes, [])

    async def test_announcement_and_restore(self):
        self.lms.modes[LEFT] = "play"
        await self.send("1/bell/5")
        self.assertEqual(self.lms.levels[LEFT], 5)
        await self.send("1/off")
        self.assertEqual(self.lms.levels[LEFT], 15)
        self.assertEqual(self.lms.modes[LEFT], "play")
        await self.denied("1/tts/uncached/10")
        (self.root / "DE-DEtest0.mp3").write_bytes(b"audio" * 80)
        await self.send("1/tts/test/7")
        await self.send("1/stop")
        self.assertEqual(self.lms.levels, {LEFT: 15, RIGHT: 35})
        self.assertTrue(all(k == LEFT for k, _ in self.lms.writes))
        self.assertFalse(self.m.zones.events)
        self.assertEqual(self.lms.count, 1)
        self.assertEqual(self.lms.index, 0)

    async def test_announcement_end_of_queue(self):
        self.lms.modes[LEFT] = "play"
        await self.send("1/bell/6")
        await asyncio.sleep(.31)
        self.lms.modes[LEFT] = "stop"
        self.lms.index = 0
        await asyncio.wait_for(self.m.zones.events[1], 2)
        self.assertEqual(self.lms.modes[LEFT], "play")
        self.assertEqual(self.lms.count, 1)
        self.assertEqual(self.lms.levels[LEFT], 15)

    async def test_speech_uncached_requires_miniserver_and_never_uses_client_urls(self):
        speech = self.m.zones.speech
        with patch.object(speech, "synthesize", return_value=b"ID3" + b"x" * 128) as mock:
            await self.denied("1/tts/Beispiel/11")
            await self.denied("1/tts/../path/11")
            mock.assert_not_called()
            uri = await speech.uri("Beispiel", True)
            self.assertTrue(uri.startswith("http://127.0.0.1:7091/speech/"))
            self.assertNotIn("Beispiel", uri)
            self.assertEqual(len(speech.files), 1)
            speech.release(uri)
            self.assertFalse(speech.files)
