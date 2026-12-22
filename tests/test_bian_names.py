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

    async def start(self, paired=True):
        await self.add_hub()
        self.device = Device()
        self.sock = await self.connect(mcp=True)
        for _ in range(2):
            msg = await self.sock.receive_json(timeout=2)
            await self.sock.send_json(self.device.reply(msg))
        await self.g.active.discovery
        if paired:
            await self.pair()

    async def read(self, text="彼岸系统状态"):
        await self.text(self.sock, text)
        request = await self.sock.receive_json(timeout=2)
        return self.device.reply(request)

    async def result(self, expected):
        text = await self.answer(self.sock)
        await self.g.active.task
        event = json.loads(self.journal.read_text().splitlines()[-1])
        self.assertEqual(event["status"], expected)
        self.assertNotIn("hidden-test", text+self.journal.read_text())
        if expected == "unavailable":
            self.assertFalse(any(c.isdigit() for c in text))
        return text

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
