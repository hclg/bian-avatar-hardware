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

    async def test_confirmed_stop_and_timeout_bypass_both_saturated_workers(self):
        # The detector verdict is injected. All revocation, WS and C++ lease work is real.
        from unittest.mock import patch
        await self.setup_car()
        peer = self.g.active
        started = threading.Barrier(3)
        release = threading.Event()
        def stalled():
            started.wait(3)
            release.wait(4)
        workers = [asyncio.create_task(self.g.stop_work(stalled)) for _ in range(2)]
        try:
            await asyncio.to_thread(started.wait,3)
            for drop in (False,True):
                key = await self.prepare()
                self.assertTrue(self.g.stop_slots.locked())
                before = len(self.ops)
                receive = peer.control.receive
                stale = []
                def reply(msg):
                    if drop:
                        stale.append(msg)
                    else:
                        receive(msg)
                with patch.object(peer.control,"receive",reply):
                    job = peer.emergency()
                    self.assertIsNone(peer.control.ticket)
                    text,status = await asyncio.wait_for(asyncio.shield(job),1)
                    self.assertEqual(status,"failed" if drop else "accepted")
                if drop:
                    self.assertIn("未确认",text)
                    self.assertEqual(len(stale),1)
                    receive(stale[0])
                self.assertEqual(self.ops[before:],["stop"])
                self.assertFalse(await self.pulse(key))
                self.assertEqual(peer.brake_acks,1)
                self.assertFalse(any(job.done() for job in workers))
        finally:
            release.set()
            await asyncio.gather(*workers)
        self.assertEqual(self.count,0)
        fresh = await self.prepare()
        self.assertTrue(await self.pulse(fresh))
        self.assertFalse(await self.pulse(fresh))
        self.assertEqual(self.count,1)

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
                result = await self.post("revoke")
                self.assertFalse(result["revoked"])
                self.assertFalse(result["ok"])
                self.assertFalse(result["physical_stop_verified"])
                self.assertEqual(result["outcome"],"unknown")
                self.assertIn("未确认",await self.hub.desktop("撤销运动授权"))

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

    def test_join_by_packet_and_sequence_not_local_timestamp(self):
        import clock_compare as c
        from bian_phase import HubProbe
        sample = dict(gateway=dict(rx_offset=[40000.,40000.,40000.],control=[[1,2],[2,3]]),
                      layout="split",frames=3,source=dict(skew=[1.,2.,1.]),device_skew=[20.,21.,20.],
                      device=dict(events=[[1,2,.5],[2,3,.4]]),hub=HubProbe().report(),rows=[
                          dict(stages=[["stop_send",1,2,5517.]]),
                          dict(stages=[["stop_send",3,3,1300.]])])
        self.assertEqual(c.match(sample),{1:[1,2,2,.5],3:[2,3,3,.4]})
        for bad in (dict(device=dict(events=[[1,2,.5],[1,3,.4]])),dict(device_skew=[]),
                    dict(rows=[dict(stages=[["stop_send",1,2,2.],["stop_send",3,2,3.]])] )):
            with self.assertRaises(ValueError):
                c.match(dict(sample,**bad))

    def test_reporter_cli_rejects_invalid_input_without_echo(self):
        import sys,subprocess,json
        from pathlib import Path
        from bian_phase import HubProbe
        script = Path(__file__).resolve().parents[1]/"server"/"bian_phase.py"
        args = [sys.executable,"-I",script,"--hub"]
        valid = HubProbe().report()
        value = subprocess.run(args,input=json.dumps(valid),capture_output=True,text=True,check=True)
        self.assertFalse(json.loads(value.stdout)["physical_stop_verified"])
        for snapshot in (dict(valid,token="private"),dict(valid,dispatch=dict(n="private"))):
            proc = subprocess.run(args,input=json.dumps(snapshot),capture_output=True,text=True)
            self.assertNotEqual(proc.returncode,0)
            self.assertNotIn("private",proc.stdout+proc.stderr)
