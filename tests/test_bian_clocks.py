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
        self.assertEqual(peer.control.events[-1]["phase"],"late")
        # An overdue write returns unknown immediately. Observe the peer
        # separately, including the late receipt, without changing the deadline.
        async with asyncio.timeout(1):
            while peer.control.events[-1]["phase"]!="orphan":
                await asyncio.sleep(.005)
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

    async def test_conflicting_bridge_receipt_does_not_confirm_revoke(self):
        await self.setup_car()
        control = self.g.active.control
        from unittest.mock import AsyncMock, patch
        for reply in (dict(ok=False,revoked=True),dict(revoked=1),
                      dict(revoked=True,ok=True,outcome="unknown")):
            with patch.object(control,"handle",AsyncMock(return_value=reply)):
                self.assertFalse((await self.post("revoke"))["revoked"])

    async def test_no_hub_timing_default_and_reconnect_starts_empty(self):
        await self.setup_car()
        url = "/api/v4/timing"
        self.assertIsNone(self.hub.timing)
        self.assertEqual((await self.pc.get(url,headers=rt.DESKTOP)).status,404)
        self.hub.timed = True
        old = await self.prepare()
        await self.g.link.socket.close()
        async with asyncio.timeout(6):
            while not self.hub.timing or not self.g.link.socket or self.g.link.socket.closed:
                await asyncio.sleep(.02)
        self.assertFalse(await self.pulse(old))
        self.assertEqual(self.count,0)
        self.assertEqual(self.hub.timing.report()["control"]["n"],0)


class Reports(unittest.TestCase):
    def test_only_local_read_only_asr_accepts_isolation(self):
        from bian_providers import Providers
        for config in (dict(engine="vosk"),dict(url="https://unused.invalid",cloud=True)):
            with self.assertRaisesRegex(ValueError,"read-only"):
                Providers(dict(asr=dict(config,isolated_stop=True)))

    def test_bad_flags_refused(self):
        from bian_runtime import check
        from bian_hub import Hub
        with self.assertRaises(ValueError):
            check(dict(role="gateway", hub_timing=True))
        with self.assertRaises(ValueError):
            Hub.validate(dict(hub_timing="true"))

    def test_hub_snapshot_schema_and_no_unknown_echo(self):
        from bian_phase import HubProbe,hub_report
        probe = HubProbe()
        probe.dispatch.extend([.9,.6,5])
        data = probe.report()
        self.assertEqual(hub_report(data)["ms"]["dispatch"]["p50"],.9)
        for bad in (dict(id="forbidden"),dict(control=dict(n=1,p50=0,p95=-2,worst=0)),
                    dict(physical_stop_verified=True),dict(loop=dict(n=0,text="private"))):
            with self.assertRaises(ValueError):
                hub_report(dict(data,**bad))

    def test_missing_origin_is_unknown_and_bad_intervals_not_accepted(self):
        from bian_phase import Timeline,aggregate
        t = Timeline()
        t.add("stop_request",2,0)
        t.add("ack_ok",3,0)
        t.cpu(1,200)
        t.depth = 2
        summary = aggregate(t.report())
        self.assertEqual(summary["unconfirmed"],1)
        self.assertEqual(summary["max_pending"],2)
        self.assertEqual(summary["ms"]["natural_cpu"]["worst"],.2)
        for bad in (dict(events=[[2,"rx",0,1],[1,"rx",0,2]]),dict(compute=[[2,False]]),
                    dict(loop=dict(n=1,p50=3,p95=2,worst=8))):
            with self.assertRaises(ValueError):
                aggregate(dict(t.report(),**bad))
