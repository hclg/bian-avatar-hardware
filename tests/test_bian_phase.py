"""Transport and scheduling faults only. No scores are derived from these test doubles."""
import asyncio
import hashlib
from pathlib import Path
import threading
import unittest
from unittest.mock import Mock, patch

import test_bian_runtime as rt
import test_bian_manual as manual
from bian_acoustic import Monitor


class Phase(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = rt.Offline.asyncSetUp
    client = rt.Offline.client
    add_hub = rt.Offline.add_hub
    setup_car = manual.Manual.setup_car
    setUpClass = classmethod(manual.Manual.setUpClass.__func__)
    prepare = manual.Manual.prepare
    pulse = manual.Manual.pulse
    pair = rt.Offline.pair
    post = rt.Offline.post

    async def test_blocked_tts_stop_does_not_block_ack_reader(self):
        sock = await self.setup_car()
        voice = self.g.active
        ticket = await self.prepare()
        before = len(self.ops)
        waiting, release = asyncio.Event(), asyncio.Event()
        original = voice.send

        async def send(kind, **fields):
            if kind=="tts" and fields["state"]=="stop":
                waiting.set()
                await release.wait()
            return await original(kind,**fields)

        with patch.object(voice,"send",send):
            voice.task = asyncio.create_task(asyncio.sleep(10))
            voice.playing = True
            try:
                await sock.send_json(dict(type="abort"))
                await asyncio.wait_for(waiting.wait(),1)
                # Another completed stop arrives while the TTS writer is stalled.
                result = await asyncio.wait_for(asyncio.shield(voice.emergency()),1)
                self.assertEqual(self.ops[before:].count("stop"),1)
                self.assertEqual(result[1],"accepted")
                self.assertEqual(voice.brake_acks,1)
                self.assertIsNone(voice.control.ticket)
            finally:
                release.set()
        self.assertFalse(await self.pulse(ticket))
        self.assertEqual(self.count,0)

    async def test_delayed_guard_from_retired_listen_cannot_touch_new_ticket(self):
        sock = await self.setup_car()
        peer = self.g.active
        entered, release = threading.Event(), threading.Event()

        def delayed(_):
            entered.set()
            release.wait(3)
            return "stop"

        self.g.providers.guard = Mock(detect=delayed)
        job = peer.scan(bytes(16000))
        try:
            self.assertTrue(await asyncio.to_thread(entered.wait,1))
            await sock.send_json(dict(type="abort"))
            await sock.send_json(dict(type="listen",state="start",mode="manual"))
            async with asyncio.timeout(1):
                while not peer.manual:
                    await asyncio.sleep(.005)
            key = await self.prepare()
            before = len(self.ops)
        finally:
            release.set()
        await asyncio.gather(job,return_exceptions=True)
        await asyncio.gather(*peer.stops)
        self.assertNotIn("stop",self.ops[before:])
        self.assertEqual(peer.control.ticket[0],key)
        self.assertEqual(self.count,0)

    async def test_late_playback_cancel_does_not_discard_new_segment(self):
        await self.setup_car()
        peer = self.g.active
        peer.task = asyncio.create_task(asyncio.sleep(30))
        peer.playing = True
        old = Monitor.__new__(Monitor)
        old.voice, old.playback, old.brake = peer,peer.task,None
        old.capture_id = peer.capture_id
        new = peer.monitor = Mock()
        peer.barge.push(b"\x00\x10"*960)
        await old.signal("silence","mute")
        self.assertFalse(peer.playing)
        self.assertIs(peer.monitor,new)
        new.job.cancel.assert_not_called()
        self.assertEqual(peer.barge.voice_ms,60)
        self.assertFalse(peer.brake_requests or peer.brake_acks)
        peer.monitor = None

    def test_new_flow_frozen(self):
        import phase_cases,flow_cases,acoustic_cases as a, speech_cases,uplink_cases
        import name_cases,short_cases,composition_cases,detection_cases,factor_cases
        from addressee_detector import compact
        voices = {*a.DEV_IDS,*a.TEST_IDS,*uplink_cases.SPEAKERS,*flow_cases.VOICES}
        previous = [*speech_cases.GROUPS.values(),a.DEV,a.TEST,uplink_cases.HELD,*flow_cases.FLOWS]
        for bank in (name_cases,short_cases,composition_cases,detection_cases,factor_cases):
            voices.update(bank.VOICES)
            previous.extend(bank.DIALOGS)
        held = {compact(x.text) for flow in phase_cases.FLOWS for x in flow}
        self.assertFalse(voices.intersection(phase_cases.VOICES))
        self.assertFalse(held & {compact(x.text) for group in previous for x in group})
        self.assertEqual(hashlib.sha256(Path(phase_cases.__file__).read_bytes().replace(b"\r\n",b"\n")).hexdigest(),
                         "21c164553999d5d31dc10104264b0daca778fe4637efc786117c9ec088a37027")
