"""Local timing and pressure invariants. No command recognition scores use these fakes."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import test_bian_runtime as rt
import test_bian_manual as manual
from bian_acoustic import Monitor


class Pressure(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = rt.Offline.asyncSetUp
    client = rt.Offline.client
    add_hub = rt.Offline.add_hub
    setup_car = manual.Manual.setup_car
    setUpClass = classmethod(manual.Manual.setUpClass.__func__)
    prepare = manual.Manual.prepare
    pulse = manual.Manual.pulse
    pair = rt.Offline.pair
    post = rt.Offline.post

    async def test_delay_before_dispatch_cannot_restart_ack_clock(self):
        await self.setup_car()
        key = await self.prepare()
        peer = self.g.active
        t = 1.
        peer.control.clock = lambda: t
        before = len(self.ops)
        job = peer.emergency()
        self.assertIsNone(peer.control.ticket)
        t += .251  # already overdue when the write task gets its first timeslice
        reply, status = await job
        self.assertEqual(self.ops[before:], ["stop"])
        self.assertEqual((status, peer.brake_acks), ("failed", 0))
        self.assertIn("未确认", reply)
        self.assertFalse(await self.pulse(key))
        self.assertEqual(self.count, 0)

    async def test_buffered_audio_cannot_drain_before_ready_brake(self):
        # WS receive() may complete synchronously for a whole backlog.
        from bian_gateway import Voice
        class Buffered:
            closed = False
            sent_at = None

            async def receive(self, timeout):
                if peer.rx_frames == 40:
                    return SimpleNamespace(type=rt.WSMsgType.CLOSE)
                return SimpleNamespace(type=rt.WSMsgType.BINARY, data=b"")

            async def send_json(self, data):
                self.sent_at = peer.rx_frames
                peer.control.receive(dict(data, ok=True, left=0, right=0))

        ws = Buffered()
        peer = self.g.active = Voice(self.g,ws,1)
        peer.control.negotiate("stop-v1")
        peer.listening = True
        jobs = []
        def receive(*_):
            if not jobs:
                jobs.append(peer.emergency())
            return b"", False
        peer.receive_audio = receive
        try:
            await peer.read()
            await asyncio.gather(*jobs)
            self.assertEqual(ws.sent_at, 1)
            self.assertEqual(peer.brake_acks, 1)
        finally:
            self.g.active = None
            await peer.close()

    async def test_saturated_normal_executor_cannot_queue_stop_decoder(self):
        await self.setup_car()
        voice = self.g.active
        await self.prepare()
        self.g.providers.guard = Mock(detect=lambda _: None)
        self.g.providers.recognizer = Mock(competitors={}, manual_pause=False, open_zh=None)
        loop = asyncio.get_running_loop()
        loop.set_default_executor(ThreadPoolExecutor(max_workers=1))
        release = threading.Event()
        started = asyncio.Event()
        def busy():
            loop.call_soon_threadsafe(started.set)
            release.wait(3)
        blocker = loop.run_in_executor(None,busy)
        await started.wait()
        monitor = Monitor(voice)
        monitor.first = 1
        monitor.natural = lambda _: "stop"
        try:
            job = monitor.finish(bytes(16000))
            done, _ = await asyncio.wait({job},timeout=.5)
            self.assertTrue(done, "stop queued behind normal inference")
            cue, brake = job.result()
            self.assertEqual((cue, (await brake)[1]), ("stop","accepted"))
            self.assertFalse(blocker.done())
            self.assertEqual(voice.brake_acks,1)
            self.assertIsNone(voice.control.ticket)
        finally:
            release.set()
            await blocker
