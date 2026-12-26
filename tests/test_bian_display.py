"""In-memory V3 display tests. No microphone, real socket or physical action."""
from array import array
import asyncio
import hashlib
import importlib.util
import json
from pathlib import Path
import random
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch


def module(name):
    path = Path(__file__).resolve().parents[1] / "server" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


display = module("bian_display")
utils = module("textUtils")
abort = module("abortHandle")


class MotionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.conn = NS(stop_event=NS(is_set=lambda: False), session_id="sample",
                       device_id="test", need_bind=False, conn_from_mqtt_gateway=False,
                       logger=Mock(), client_abort=False, websocket=NS(send=AsyncMock()),
                       sentence_id="s", clear_queues=Mock(), clearSpeakStatus=Mock())

    def test_capability(self):
        record = {"profile": display.PROFILE, "device": hashlib.sha256(b"test").hexdigest()[:12]}
        marker = Mock()
        marker.read_text.return_value = json.dumps(record)
        self.assertTrue(display.enabled("TEST", marker))
        self.assertFalse(display.enabled("other", marker))
        marker.read_text.return_value = "invalid"
        self.assertFalse(display.enabled("test", marker))

    async def test_paired_only(self):
        with patch.object(display, "enabled", return_value=True):
            await display.discover(self.conn, Mock(return_value={"paired": False}))
            self.assertFalse(hasattr(self.conn, "_bian_display"))
            self.conn.need_bind = True
            await display.discover(self.conn, Mock(return_value={"paired": True}))
            self.assertFalse(hasattr(self.conn, "_bian_display"))
            self.conn.need_bind = False
            await display.discover(self.conn, Mock(return_value={"paired": True}))
            self.assertEqual(self.conn._bian_display.mode, "greeting")
            self.conn.stop_event.is_set = lambda: True
            await self.conn._bian_display.task

    async def test_only_read_paired_speaker_volume(self):
        self.conn.mcp_client = NS(is_ready=AsyncMock(return_value=True), has_tool=lambda _: True,
                                  name_mapping={"vol": "self.audio_speaker.set_volume",
                                                "status": "self.get_device_status"})
        tool = AsyncMock(return_value='{"audio_speaker":{"volume":37}}')
        with patch.dict(sys.modules, {"core.providers.tools.device_mcp.mcp_handler": NS(call_mcp_tool=tool)}):
            self.assertIsNone(await display.speaker_level(self.conn))
            tool.assert_not_awaited()
            self.conn._bian_display = display.Display(self.conn)
            self.assertEqual(await display.speaker_level(self.conn), 37)
            tool.assert_awaited_once_with(self.conn, self.conn.mcp_client, "status", {}, timeout=2)
            for value in (True, "20", -1, 101, None):
                tool.return_value = {"audio_speaker": {"volume": value}}
                self.assertIsNone(await display.speaker_level(self.conn))
            tool.side_effect = TimeoutError()
            self.assertIsNone(await display.speaker_level(self.conn))
            del self.conn.mcp_client.name_mapping["status"]
            tool.reset_mock()
            self.assertIsNone(await display.speaker_level(self.conn))
            tool.assert_not_awaited()

    def test_timing_and_rest_threshold(self):
        meter = display.Envelope()
        def pcm(level):
            return array("h", [level] * 960).tobytes()
        self.assertEqual(meter.measure(pcm(0)), "mouth_rest")
        self.assertEqual(meter.measure(pcm(400)), "mouth_round")
        self.assertEqual(meter.measure(pcm(3200)), "mouth_wide")
        self.assertEqual(meter.measure(pcm(0)), "mouth_wide")
        self.assertEqual(meter.measure(pcm(0)), "mouth_rest")
        d = display.Display(self.conn)
        d.mode = "talk"
        d.audio_sid = "s"
        d.next_due = d.last_packet = 1
        d.frames.extend([(1, "mouth_wide"), (1.06, "mouth_round")])
        self.assertEqual(d.desired(1.04), "mouth_wide")
        self.assertEqual(d.desired(1.14), "mouth_round")
        self.assertEqual(d.desired(1.35), "mouth_rest")
        self.conn.sentence_id = "replacement"
        self.assertEqual(d.desired(1.36), "neutral")
        d.feed(b"stale", "s")
        self.assertEqual(d.packets, 0)

    async def test_reactions_and_abort(self):
        d = self.conn._bian_display = display.Display(self.conn)
        d.start()
        await utils.get_emotion(self.conn, "😍")
        self.assertEqual(d.desired(d.since + 1), "thinking")
        d.finish()
        for seconds, expected in [(0, "loving"), (2, "listening"), (8, "relaxed"), (16, "neutral")]:
            self.assertEqual(d.desired(d.since + seconds), expected)
        await abort.handleAbortMessage(self.conn)
        self.assertEqual(d.desired(d.since), "neutral")
        self.assertFalse(d.frames)
        await asyncio.wait_for(d.task, 1)

    async def test_failure_isolated(self):
        d = self.conn._bian_display = display.Display(self.conn)
        self.conn.websocket.send.side_effect = OSError("test")
        d.start()
        await d.task
        self.assertIsNone(self.conn._bian_display)

    async def test_opus_transport(self):
        try:
            import opuslib_next as opus
        except ImportError:
            self.skipTest("available on the WSL voice host")
        # Inject only the immediate transport dependencies, never load a user profile.
        with patch.dict(sys.modules, {
            "core.utils": NS(textUtils=utils), "core.utils.util": NS(audio_to_data=AsyncMock()),
            "core.providers.tts.dto.dto": NS(SentenceType=Mock()),
            "core.utils.audioRateController": NS(AudioRateController=Mock())}):
            transport = module("sendAudioHandle")
        conn = self.conn
        conn.config = {}
        conn.calling = False
        conn.close_after_chat = False
        conn.clearSpeakStatus = Mock()
        d = conn._bian_display = display.Display(conn)
        flow = {"sentence_id": "s"}
        encoder = opus.Encoder(16000, 1, opus.APPLICATION_VOIP)
        rng = random.Random(123)
        await transport.send_tts_message(conn, "start")
        packets = []
        for i, amp in enumerate([650]*6 + [11000]*7 + [0]*9 + [2400]*6):
            pcm = array("h", [rng.randint(-amp, amp) for _ in range(960)])
            packet = encoder.encode(pcm.tobytes(), 960)
            packets.append(packet)
            await transport._do_send_audio(conn, packet, flow)
            if i >= 4:
                await asyncio.sleep(0.06)
        await asyncio.sleep(0.45)
        self.assertFalse(d.fallback)
        self.assertEqual(d.levels, set(display.MOUTHS))
        self.assertLessEqual(d.emitted, 15)
        await transport.send_tts_message(conn, "stop")
        await asyncio.sleep(0.21)
        sent = [call.args[0] for call in conn.websocket.send.await_args_list]
        self.assertEqual([item for item in sent if isinstance(item, bytes)], packets)
        cues = [json.loads(s) for s in sent if isinstance(s, str)]
        self.assertTrue(all(m["type"] in ("llm", "tts") for m in cues))
        self.assertTrue(all(m.get("emotion") in display.ALLOWED for m in cues if m["type"] == "llm"))
        self.assertEqual(cues[-1]["emotion"], "nodding")
        conn.stop_event.is_set = lambda: True
        await d.task


if __name__ == "__main__":
    unittest.main()
