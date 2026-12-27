import unittest
import asyncio
import time
from types import SimpleNamespace as NS
from unittest.mock import patch, MagicMock, AsyncMock
import bian_gateway
from bian_gateway import Voice, speech_parts
from bian_providers import Unavailable
import test_bian_runtime as rt
import test_bian_names as names


class DeviceChat(unittest.IsolatedAsyncioTestCase):
    async def test_scope_and_routing(self):
        voice = NS(g=NS(registry=True), valid=lambda: True, ws=NS(closed=False),
                   history=[], stages={}, block_shared=False)
        voice.g.active = voice
        with patch("bian_gateway.UnixConnector"), patch("bian_gateway.ClientSession") as factory:
            client = MagicMock()
            factory.return_value.__aenter__.return_value = client
            response = NS(status=200, json=AsyncMock(return_value={"reply": "测试"}))
            client.post.return_value.__aenter__.return_value = response
            turn = NS(budget_denied=0)
            for prompt, name, count in [("讲个故事", "qwen", 0), ("再讲一个", "qwen", 1),
                                         ("深度思考这道题", "ag", 0)]:
                self.assertEqual(await Voice.model_reply(voice, prompt, turn), "测试")
                data = client.post.call_args.kwargs["json"]
                self.assertEqual((data["provider"], len(data["history"])), (name, count))
            response.status = 429
            with self.assertRaises(Unavailable):
                await Voice.model_reply(voice, "再来", turn)
            self.assertEqual(turn.budget_denied, 1)
            voice.valid = lambda: False
            with self.assertRaises(Unavailable):
                await Voice.model_reply(voice, "拒绝", turn)
            self.assertEqual(client.post.call_count, 4)

    async def test_pending_speech_is_cancelled_with_answer(self):
        phrase = "这时，小船轻轻靠了岸。小兔把背包放在树下。"
        parts = speech_parts(phrase)
        self.assertEqual(len(parts), 2)
        self.assertEqual("".join(parts), phrase)
        started = asyncio.Event()
        closed = asyncio.Event()

        async def synth(text, turn):
            if text == parts[0]:
                return b"pcm"
            started.set()
            try:
                await asyncio.Future()
            finally:
                closed.set()

        async def say(*a, **kw):
            await asyncio.Future()

        voice = NS(stages={}, g=NS(providers=NS(synthesize=synth)), say=say)
        task = asyncio.create_task(Voice.speak_answer(voice, phrase, NS()))
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(closed.is_set())


class DeviceVoiceTurnReliability(unittest.IsolatedAsyncioTestCase):
    client, connect, add_hub = rt.Offline.client, rt.Offline.connect, rt.Offline.add_hub
    pair, post = rt.Offline.pair, rt.Offline.post

    async def asyncSetUp(self):
        await rt.Offline.asyncSetUp(self)
        await names.Status.start(self)
        self.now = 1000.0
        clock = self.enterContext(patch.object(bian_gateway, "time", wraps=time))
        clock.monotonic.side_effect = lambda: self.now
        self.peer = self.g.active
        self.peer.uplink = "button-half-v1"
        self.g.cfg["device_models"] = True
        self.g.cfg["share_context"] = False
        self.g.cfg["asr"] = {"engine": "vosk"}
        self.g.providers.read_only = False
        self.g.providers.guard = None
        self.replies = []

        async def fake_model(text, turn):
            return f"收到：{text}"

        async def fake_say(text, turn, **kw):
            self.peer.replies += 1
            self.replies.append(text)

        self.peer.model_reply = fake_model
        self.peer.say = fake_say

    async def open_wake(self):
        before = self.peer.listens
        await self.sock.send_json(dict(type="listen", state="detect"))
        async with asyncio.timeout(2):
            while self.peer.listens == before:
                await asyncio.sleep(0.01)

    async def test_trailing_noise_does_not_cancel_inflight_vosk_segment(self):
        await self.open_wake()
        started = asyncio.Event()
        release = asyncio.Event()
        seg2_cancelled = False

        async def finish1():
            started.set()
            await release.wait()
            return "给我说个故事"

        async def finish2():
            return ""

        def cancel2():
            nonlocal seg2_cancelled
            seg2_cancelled = True

        rec1 = NS(finish=finish1, greeting=False, readback="", brake=False, cancel=lambda: None)
        rec2 = NS(finish=finish2, greeting=False, readback="", brake=False, cancel=cancel2)
        self.peer.speech_onset = self.now + 2
        await self.peer.submit(audio=bytes(3200), recognition=rec1)
        await asyncio.wait_for(started.wait(), 1)
        # Trailing room-noise segment arrives while segment 1 is still in Vosk.
        self.now += 3
        self.peer.speech_onset = self.now
        await self.peer.submit(audio=bytes(3200), recognition=rec2)
        self.assertEqual(len(self.peer.pending_segments), 1)
        release.set()
        await self.peer.task
        self.assertTrue(seg2_cancelled)
        self.assertFalse(self.peer.pending_segments)
        self.assertEqual(self.peer.stages.get("cancelled", 0), 0)
        self.assertEqual(self.peer.stages.get("expired", 0), 0)
        self.assertEqual(self.peer.stages.get("accepted", 0), 1)
        self.assertEqual(self.replies, ["收到：给我说个故事"])

    async def test_queued_valid_segment_runs_after_early_empty_segment(self):
        await self.open_wake()
        started = asyncio.Event()
        release = asyncio.Event()

        async def finish1():
            started.set()
            await release.wait()
            return ""

        async def finish2():
            return "今天天气怎么样"

        rec1 = NS(finish=finish1, greeting=False, readback="", brake=False, cancel=lambda: None)
        rec2 = NS(finish=finish2, greeting=False, readback="", brake=False, cancel=lambda: None)
        self.peer.speech_onset = self.now + 1
        await self.peer.submit(audio=bytes(3200), recognition=rec1)
        await asyncio.wait_for(started.wait(), 1)
        self.now += 2
        self.peer.speech_onset = self.now
        await self.peer.submit(audio=bytes(3200), recognition=rec2)
        t1 = self.peer.task
        release.set()
        await t1
        # Segment 2 should have been drained automatically after empty segment 1.
        self.assertIsNot(self.peer.task, t1)
        await self.peer.task
        self.assertEqual(self.peer.stages.get("cancelled", 0), 0)
        self.assertEqual(self.peer.stages.get("expired", 0), 0)
        self.assertEqual(self.peer.stages.get("empty", 0), 1)
        self.assertEqual(self.peer.stages.get("accepted", 0), 1)
        self.assertEqual(self.replies, ["收到：今天天气怎么样"])

    async def test_wake_window_accepts_ten_second_pause_and_caps_renewal(self):
        await self.open_wake()
        self.assertEqual(self.peer.wake_until, 1020.0)
        self.assertEqual(self.peer.wake_cap, 1030.0)
        # Pause 10 seconds after wake cue before speaking.
        self.now += 10.0
        self.peer.speech_onset = self.now

        async def finish():
            self.now += 1.5
            return "你能听见我说话吗"

        rec = NS(finish=finish, greeting=False, readback="", brake=False, cancel=lambda: None)
        await self.peer.submit(audio=bytes(3200), recognition=rec)
        await self.peer.task
        self.assertEqual(self.peer.stages.get("cancelled", 0), 0)
        self.assertEqual(self.peer.stages.get("expired", 0), 0)
        self.assertEqual(self.peer.stages.get("accepted", 0), 1)
        self.assertEqual(self.replies, ["收到：你能听见我说话吗"])

    async def test_voiced_frames_renew_wake_window_up_to_thirty_second_cap(self):
        from bian_media import Codec, frame
        await self.open_wake()
        dev = Codec(rt.OPUS, self.peer.codec.duration, device=True)
        self.addCleanup(dev.close)
        voiced = (bytes.fromhex("001f") * 30 + bytes.fromhex("00e1") * 30) * 96
        packets = [frame(self.peer.version, p) for p in dev.encode(voiced)]
        # User starts speaking 15 seconds after wake cue.
        self.now += 15.0
        for p in packets[:3]:
            self.peer.receive_audio(p, self.peer.segment)
        self.assertGreaterEqual(self.peer.segment.voice_ms, 120)
        self.assertEqual(self.peer.wake_until, 1025.0)
        # Even at t=26s, renewal never exceeds the 30-second hardware cap.
        self.now = 1024.5
        self.peer.receive_audio(packets[3], self.peer.segment)
        self.assertEqual(self.peer.wake_until, 1030.0)
        self.peer.segment.clear()

    async def test_explicit_rewake_or_abort_cancels_queued_and_active_turns(self):
        await self.open_wake()
        started = asyncio.Event()
        seg2_cancelled = False

        async def finish1():
            started.set()
            await asyncio.Future()

        def cancel2():
            nonlocal seg2_cancelled
            seg2_cancelled = True

        rec1 = NS(finish=finish1, greeting=False, readback="", brake=False, cancel=lambda: None)
        rec2 = NS(finish=AsyncMock(return_value="第二句"), greeting=False, readback="", brake=False, cancel=cancel2)
        await self.peer.submit(audio=bytes(3200), recognition=rec1)
        await asyncio.wait_for(started.wait(), 1)
        t1 = self.peer.task
        await self.peer.submit(audio=bytes(3200), recognition=rec2)
        self.assertEqual(len(self.peer.pending_segments), 1)
        await self.open_wake()
        await asyncio.gather(t1, return_exceptions=True)
        self.assertTrue(seg2_cancelled)
        self.assertFalse(self.peer.pending_segments)
        self.assertEqual(self.peer.stages.get("cancelled", 0), 1)

    async def test_keepalive_heartbeat_pong_and_numeric_event_log(self):
        import io, json
        self.assertEqual(bian_gateway.WS_HEARTBEAT, 10)
        stats = dict(type="voice_stats", detector=1, local_frames=10, wakes=1, starts=1,
                     captured=10, read_failed=0, encoded=1, sent=1, dropped=0, reconnects=0,
                     firmware="5.0.12", slot=0x20000, valid=1)
        await self.sock.send_json(stats)
        pong = await self.sock.receive_json(timeout=2)
        self.assertEqual(pong["type"], "pong")
        self.assertEqual(pong["session_id"], self.peer.session)
        # Verify numeric/reason-only event logger strips private text and credentials.
        buf = io.StringIO()
        with patch.object(bian_gateway.sys, "stderr", buf):
            bian_gateway.log_event("ws_disconnect", code=1006, reason="timeout",
                                   text="secret-speech", token="secret-tok",
                                   device="aa:bb:cc", stages={"accepted": 1, "raw": "drop"},
                                   board={"wakes": 3, "elf": "abcd", "firmware": "5.0.12"})
        line = buf.getvalue().strip()
        self.assertTrue(line.startswith("bian_event "))
        payload = json.loads(line[len("bian_event "):])
        self.assertEqual(payload["event"], "ws_disconnect")
        self.assertEqual(payload["code"], 1006)
        self.assertEqual(payload["reason"], "timeout")
        self.assertEqual(payload["stages"], {"accepted": 1})
        self.assertEqual(payload["board"], {"wakes": 3, "firmware": "5.0.12"})
        for forbidden in ("secret-speech", "secret-tok", "aa:bb:cc", "abcd", "drop"):
            self.assertNotIn(forbidden, line)
