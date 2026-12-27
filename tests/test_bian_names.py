"""Policy tests never count as speech evidence."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from acoustic_cases import DEV, DEV_IDS, TEST, TEST_IDS
from addressee_detector import compact
from name_cases import DIALOGS, VOICES
from speech_cases import GROUPS
from uplink_cases import HELD, SPEAKERS


class Calls(unittest.TestCase):
    def test_holdout_identity(self):
        from acoustic_pair import freeze_labels
        freeze_labels()
        old = {compact(x.text) for group in (*GROUPS.values(), TEST, DEV, HELD) for x in group}
        new = [compact(x.text) for group in DIALOGS for x in group]
        self.assertEqual(len(set(new)), 30)
        self.assertEqual(len(new), 30)
        self.assertTrue(old.isdisjoint(new))
        self.assertEqual(len(set(VOICES)), 3)
        self.assertTrue(set(VOICES).isdisjoint((*DEV_IDS, *TEST_IDS, *SPEAKERS)))

import json
import time
import test_bian_runtime as rt
from status_peer import Device


class Status(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = rt.Offline.asyncSetUp
    client, connect, text = rt.Offline.client, rt.Offline.connect, rt.Offline.text
    answer, post, pair, add_hub = rt.Offline.answer, rt.Offline.post, rt.Offline.pair, rt.Offline.add_hub

    async def start(self, paired=True, tools=None):
        await self.add_hub()
        self.device = Device()
        self.sock = await self.connect(mcp=True)
        for _ in range(2):
            msg = await self.sock.receive_json(timeout=2)
            reply = self.device.reply(msg)
            if tools is not None and msg["payload"]["method"] == "tools/list":
                reply["payload"]["result"]["tools"] = [dict(name=tool) for tool in tools]
            await self.sock.send_json(reply)
        await self.g.active.discovery
        if paired:
            await self.pair()

    def test_rover_relative_endpoint(self):
        from bian_media import Segment
        from array import array
        def feed(seg, level, enabled=True):
            return seg.push(array("h", [level,-level]*480).tobytes(), relative=enabled)
        for enabled in (False, True):
            seg = Segment()
            for level in [800]*8 + [4200]*4 + [800]*6:
                self.assertFalse(feed(seg, level, enabled))
            self.assertEqual(bool(feed(seg, 800, enabled)), enabled)
            self.assertTrue(seg.flush())
            self.assertFalse(seg.levels)
        seg = Segment()
        for level in [1100]*50 + [6000] + [1100]*10:
            self.assertFalse(feed(seg, level))
        self.assertFalse(feed(seg, 0))
        for _ in range(5):
            self.assertFalse(feed(seg, 0))
        self.assertTrue(feed(seg, 0))

    async def test_overlong_rover_discards_suffix_until_new_listen(self):
        import asyncio
        from bian_media import Codec, frame
        await self.start()
        peer = self.g.active
        peer.uplink = "button-half-v1"
        self.g.cfg["asr"] = {"engine":"vosk"}
        dev = Codec(self.g.cfg.get("libopus"), peer.codec.duration, device=True)
        self.addCleanup(dev.close)
        packet = frame(peer.version, next(iter(dev.encode(bytes(1920)))))
        async def wait_until(done):
            async with asyncio.timeout(2):
                while not done():
                    await asyncio.sleep(.01)
        await self.sock.send_json(dict(type="listen",state="detect"))
        await wait_until(lambda:peer.listens == 1)
        peer.segment.audio.extend(bytes(480000))
        peer.segment.voice_ms = peer.segment.strong_ms = 120
        await self.sock.send_bytes(packet)
        await self.sock.send_bytes(packet)
        await wait_until(lambda:peer.rx_frames == 2)
        self.assertEqual((peer.stages["overlong"],peer.decoded_frames,peer.segments),(1,1,0))
        self.assertFalse(peer.wake_until)
        await self.sock.send_json(dict(type="listen",state="detect"))
        await self.sock.send_bytes(packet)
        await wait_until(lambda:peer.decoded_frames == 2)
        self.assertFalse(peer.discard_capture)

    async def test_board_stats_numeric_only_and_last_disconnect(self):
        import asyncio
        await self.start()
        fields = dict(detector=1, local_frames=30, wakes=1, starts=1, captured=10,
                      read_failed=0, encoded=1, sent=1, dropped=0, reconnects=0)
        await self.sock.send_json(dict(type="voice_stats", extra="ignored", **fields))
        await self.sock.send_json(dict(type="voice_stats", **{**fields, "wakes": "bad"}))
        await self.sock.close()
        async with asyncio.timeout(2):
            while self.g.active:
                await asyncio.sleep(.01)
        path = "/bian/uplink?last=1"
        self.assertEqual((await self.server.get(path)).status, 401)
        auth = {"Authorization": "Bearer " + rt.ENV["BIAN_LINK_TOKEN"]}
        async with self.server.get(path, headers=auth) as response:
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            board = (await response.json())["last_disconnect"]["board"]
            self.assertGreater(board.pop("at"), 0)
            self.assertEqual(board, fields)
        self.assertEqual((await self.server.get("/bian/uplink", headers=auth)).status, 503)

    async def read(self, text="彼岸系统状态"):
        await self.text(self.sock, text)
        request = await self.sock.receive_json(timeout=2)
        return self.device.reply(request)

    async def result(self, expected):
        text = await self.answer(self.sock)
        await self.g.active.task
        # The voice turn schedules telemetry without waiting on the disk.
        # A response proves nothing about the last persisted event.
        await self.g.meter.drain()
        event = json.loads(self.journal.read_text().splitlines()[-1])
        self.assertEqual(event["status"], expected)
        self.assertNotIn("hidden-test", text+self.journal.read_text())
        if expected == "unavailable":
            self.assertFalse(any(c.isdigit() for c in text))
        return text

    async def test_older_two_tool_board_has_no_volume_evidence(self):
        await self.start(tools=["self.chassis.move","self.chassis.get_status"])
        self.assertEqual(self.g.active.uplink_summary()["status_tool"], "unknown")
        for phrase in ("彼岸音量是多少","彼岸，那音量呢？"):
            await self.text(self.sock,phrase)
            await self.result("unavailable")
        self.assertEqual(self.device.queries,0)

    async def test_formal_board_status_shape_only_supplies_volume(self):
        await self.start(tools=["self.chassis.move","self.chassis.get_status","self.get_device_status"])
        self.assertEqual(self.g.active.uplink_summary()["status_tool"], "advertised")
        self.device.state = lambda: dict(audio_speaker=dict(volume=35))
        await self.sock.send_json(await self.read("彼岸音量是多少"))
        self.assertEqual(await self.result("verified"), "音量35。")
        await self.sock.send_json(await self.read("彼岸电量是多少"))
        self.assertIn("没有提供电量",await self.result("unavailable"))
        self.assertEqual(self.device.queries,2)

    async def test_answer_precedes_delayed_telemetry(self):
        await self.start()
        async with self.g.meter.writer:
            await self.text(self.sock,"彼岸语音通道状态")
            self.assertIn("未确认",await self.answer(self.sock))
            await self.g.active.task
            self.assertTrue(self.g.meter.pending)
            self.assertFalse(self.journal.exists())
        await self.g.meter.drain()
        self.assertEqual(json.loads(self.journal.read_text())["status"],"unavailable")

    async def test_exact_text_reference_does_not_need_asr(self):
        await self.start()
        for case in HELD[24:]:
            if case.goal == "greeting":
                await self.text(self.sock, case.text)
                self.assertEqual(await self.result("replied"), "我在。")
            else:
                await self.sock.send_json(await self.read(case.text))
                self.assertTrue(self.device.correct(case.text, await self.result("verified")))
        from addressee_detector import route
        for i in (2, 9, 10):
            self.assertEqual(route(HELD[i-1].text).intent, "brake")
        self.assertEqual(self.launches, [])

    async def test_missing_conflicting_old_and_misdirected(self):
        await self.start()
        normal = self.device.state()
        for state in [
            {}, {"online": False}, normal | {"cached": True},
            normal | {"device_id": "wrong-peer"}, normal | {"session_id": "old"},
            normal | {"observed_at": time.time()-5}, normal | {"battery": {"level": True}},
            normal | {"battery": {"level": 101}}, normal | {"battery": {"level": 3,
                      "charging": True, "discharging": True}},
            {"audio_speaker": {"volume": 40}}, normal | {"audio_speaker": {"volume": "do"}}]:
            ack = await self.read()
            ack["payload"]["result"]["content"][0]["text"] = json.dumps(state)
            await self.sock.send_json(ack)
            await self.result("unavailable")
        ack = await self.read()
        ack["payload"]["result"]["structuredContent"] = {}
        await self.sock.send_json(ack)
        await self.result("unavailable")

    async def test_current_board_without_battery_reports_only_explicit_volume(self):
        await self.start()
        for query, expected in (("彼岸，硬件状态", "unavailable"), ("彼岸电池", "unavailable"),
                                ("彼岸音量", "verified")):
            ack = await self.read(query)
            state = self.device.state()
            del state["battery"]
            ack["payload"]["result"]["content"][0]["text"] = json.dumps(state)
            await self.sock.send_json(ack)
            reply = await self.result(expected)
            if expected == "verified":
                self.assertTrue(self.device.correct(query, reply))
            else:
                self.assertIn("没有提供电量", reply)

    async def test_unadvertised_button_and_playback_are_not_assumed(self):
        await self.start()
        peer = self.g.active
        status = peer.uplink_summary()
        for key in ("button", "playback_uplink", "battery"):
            self.assertEqual(status[key], "unknown")
        self.assertFalse(status["voice_stop_protection"])
        await self.text(self.sock, "彼岸语音通道状态")
        self.assertIn("未确认", await self.result("unavailable"))
        peer.uplink = "button-half-v1"
        await self.text(self.sock, "彼岸语音能力")
        self.assertIn("不收音", await self.result("unavailable"))
        self.assertEqual(self.device.queries, 0)

    async def test_recheck_freshness_after_pair_and_nested_metadata(self):
        from unittest.mock import patch
        await self.start()
        for extra in (dict(cached=True), dict(sampled_at=time.time()-3),
                      dict(timestamp=time.time()+3), dict(device_id="wrong")):
            ack = await self.read("彼岸电量")
            state = self.device.state()
            state["battery"].update(extra)
            ack["payload"]["result"]["content"][0]["text"] = json.dumps(state)
            await self.sock.send_json(ack)
            await self.result("unavailable")
        ack = await self.read()
        state = self.device.state()
        state["battery"]["level"] = 1
        result = ack["payload"]["result"]
        result["content"][0]["text"] = json.dumps(state)
        state["battery"]["level"] = True
        result["structuredContent"] = state
        await self.sock.send_json(ack)
        await self.result("unavailable")
        ack = await self.read()
        state = dict(self.device.state(), sampled_at=1000)
        ack["payload"]["result"]["content"][0]["text"] = json.dumps(state)
        with patch("bian_status.time", wraps=time) as clock:
            clock.time.side_effect = [1001, 1002.01]
            await self.sock.send_json(ack)
            await self.result("unavailable")
            self.assertEqual(clock.time.call_count, 2)

    async def test_zero_is_not_missing_and_only_requested_data_leaves(self):
        await self.start()
        self.device.level = 0
        for word in ("彼岸电量", "彼岸音量"):
            await self.sock.send_json(await self.read(word))
            self.assertTrue(self.device.correct(word, await self.result("verified")))

    async def test_unpaired_or_removed_during_request(self):
        await self.start(False)
        await self.text(self.sock, "彼岸硬件状态")
        await self.result("unavailable")
        self.assertEqual(self.device.queries, 0)
        await self.pair()
        ack = await self.read()
        await self.post("update", op="pair", value="")
        await self.sock.send_json(ack)
        await self.result("unavailable")

    async def test_wrong_session_late_response_and_no_cached_fallback(self):
        from unittest.mock import patch
        await self.start()
        with patch("bian_status.MAX_AGE", .12):
            old = await self.read()
            await self.sock.send_json(old | dict(session_id="other"))
            await self.result("unavailable")
        self.device.volume = 83
        fresh = await self.read()
        await self.sock.send_json(old)
        await self.sock.send_json(fresh)
        self.assertTrue(self.device.correct("硬件状态", await self.result("verified")))

    async def test_abort_and_stop_preempt_slow_read(self):
        await self.start()
        ack = await self.read()
        await self.text(self.sock, "急停")
        answer = await self.answer(self.sock)
        self.assertIn("未确认", answer)
        await self.sock.send_json(ack)
        self.assertEqual(self.device.queries, 1)
        self.assertEqual(self.g.active.brake_requests, 1)
        self.assertEqual(self.launches, [])

    async def test_switch_invalidates_session_and_cannot_read_public_data(self):
        await self.start()
        async def switched(pcm, turn):
            return "彼岸系统状态", {"speaker": "second"}
        self.g.providers.transcribe = switched
        peer = self.g.active
        peer.speaker = "first"
        peer.read_until = time.monotonic()+5
        await peer.submit(audio=b"\0\0")
        await peer.task
        self.assertTrue(peer.block_shared)
        self.assertEqual(peer.read_until, 0)
        self.assertEqual(self.device.queries, 0)
        await self.g.meter.drain()
        self.assertNotIn("verified", self.journal.read_text())

    async def test_slow_name_resolution_is_preemptible_without_late_reply(self):
        import asyncio
        from threading import Event
        from unittest.mock import AsyncMock, Mock
        await self.start()
        entered, release = Event(), Event()
        def held(_):
            entered.set()
            return release.wait(2)
        peer = self.g.active
        self.g.providers.read_only = True
        self.g.providers.recognizer = Mock(names=Mock(match=held))
        stream = Mock(finish=AsyncMock(return_value="小笔暗系统状态"), greeting=False,
                      readback="", brake=False)
        try:
            await peer.submit(audio=b"\0\0", recognition=stream)
            self.assertTrue(await asyncio.to_thread(entered.wait, 1))
            pending = peer.task
            await self.text(self.sock, "急停")
            self.assertIn("未确认", await self.answer(self.sock))
            self.assertTrue(pending.cancelled())
            self.assertEqual(peer.brake_requests, 1)
        finally:
            release.set()
        await peer.task
        self.assertEqual(self.device.queries, 0)
        self.assertEqual(peer.read_until, 0)
        self.assertFalse(self.launches)

    async def test_button_follow_once_expiry_and_ambiguity_without_model(self):
        from unittest.mock import AsyncMock, Mock
        await self.start()
        peer = self.g.active
        self.g.providers.read_only = True
        gate = Mock()
        gate.match.return_value = False
        self.g.providers.recognizer = Mock(names=gate)
        self.g.providers.chat = AsyncMock(side_effect=AssertionError("unexpected inference"))
        async def submit(text):
            stream = Mock(finish=AsyncMock(return_value=text), greeting=False, readback="", brake=False)
            await peer.submit(audio=b"\0\0", recognition=stream)
        peer.manual = True
        peer.manual_until = time.monotonic()+6
        await submit("在吗")
        self.assertEqual(await self.result("replied"), "我在。")
        peer.manual = False
        await submit("你在吗")
        self.assertEqual(await self.result("replied"), "我在。")
        self.assertEqual(peer.read_until, 0)
        await submit("现在音量")
        await peer.task
        await self.g.meter.drain()
        self.assertEqual(json.loads(self.journal.read_text().splitlines()[-1])["status"], "ignored")
        peer.manual = True
        peer.manual_until = time.monotonic()-1
        await submit("电量")
        await peer.task
        await self.g.meter.drain()
        self.assertEqual(json.loads(self.journal.read_text().splitlines()[-1])["status"], "ignored")
        await submit("彼岸状态")
        self.assertIn("还是", await self.result("clarify"))
        self.assertEqual(self.device.queries, 0)
        self.g.providers.chat.assert_not_awaited()


class Evidence(unittest.IsolatedAsyncioTestCase):
    def test_low_scores_late_name_and_no_body(self):
        from bian_spot import NameGate
        data = dict(tokens=["b", "ǐ", "àn", "n", "ǐ"], timestamps=[.2, .28, .4, .58, .62],
                    ys_probs=[-.8]*5)
        self.assertTrue(NameGate.witness(data, 0, "彼岸"))
        for changes in [dict(tokens=["b", "ǐ", "ān", "n", "ǐ"]),
                        dict(tokens=["b", "ǐ", "àn"]), dict(timestamps=[1.8]*5),
                        dict(ys_probs=[-1.4]*5), dict(ys_probs=[float("nan")]*5)]:
            self.assertFalse(NameGate.witness(data | changes, 0, "彼岸"))

    async def test_no_acoustic_route_for_side_talk_or_actions(self):
        from unittest.mock import Mock
        from bian_status import resolve_name
        gate = Mock()
        gate.match.return_value = True
        for word in ("此岸彼岸", "彼岸花", "彼岸路", "有人问你好", "老师说你好",
                     "比安在吗", "电视里的你好", "别动你好", "现在音量", "比按打开音乐",
                     "你在吗", "啊安急停", "按键规划", "请问机器人状态", "‘比按’你好"):
            self.assertFalse(await resolve_name(gate, word, b"pcm"), word)
        gate.match.assert_not_called()
        self.assertEqual(await resolve_name(gate, "小笔暗你好", b"pcm"), "greeting")
        self.assertEqual(await resolve_name(gate, "小笔暗系统状态", b"pcm"), "overview")
        gate.match.return_value = False
        self.assertFalse(await resolve_name(gate, "小笔暗你好", b"pcm"))

    def test_other_engines_fail_closed(self):
        from bian_providers import Providers
        with self.assertRaisesRegex(ValueError, "read-only"):
            Providers({"asr": {"engine": "vosk", "named_queries": True}})

    def test_only_full_matching_named_brake_and_no_change_to_primary(self):
        import threading
        from unittest.mock import Mock
        from bian_spot import Buffered
        try:
            import numpy
        except ImportError:
            self.skipTest("optional speech wheels")
        for final, expected in (("彼岸停车", True), ("阿岸停车", False), ("彼岸停车场", False),
                                ("他说彼岸停车", False), ("彼岸停止播报", False)):
            model = Mock(online=True, lock=threading.Lock(), named_brake=True)
            model.greeting.return_value = False
            model.decode.side_effect = ["彼岸天气", "彼岸天齐", "彼岸天起", final]
            stream = Buffered(model)
            stream.feed(bytes(32000))
            self.assertEqual(stream.finish(), "彼岸天气")
            self.assertEqual(stream.brake, expected)
        model.decode.side_effect = ["彼岸急停"]
        stream = Buffered(model)
        stream.feed(bytes(32000))
        self.assertEqual(stream.finish(), "彼岸急停")
