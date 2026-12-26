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

    async def test_slow_cancel_cleanup_cannot_starve_a_confirmed_stop(self):
        sock = await self.setup_car()
        voice = self.g.active
        before = len(self.ops)
        entered, waiting, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def slow():
            entered.set()
            try:
                await asyncio.sleep(10)
            finally:
                waiting.set()
                await release.wait()

        job = voice.task = asyncio.create_task(slow())
        await entered.wait()
        try:
            await sock.send_json(dict(type="abort"))
            await asyncio.wait_for(waiting.wait(),1)
            status = await asyncio.wait_for(asyncio.shield(voice.emergency()),1)
            self.assertEqual(status[1],"accepted")
            self.assertEqual(self.ops[before:],["stop"])
        finally:
            release.set()
            await asyncio.gather(job,return_exceptions=True)

    async def test_abort_with_manual_lease_revokes_before_any_late_detection(self):
        sock = await self.setup_car()
        peer = self.g.active
        old = await self.prepare()
        entered, release = threading.Event(), threading.Event()

        def delayed(_):
            entered.set()
            release.wait(3)
            return "stop"

        self.g.providers.guard = Mock(detect=delayed)
        job = peer.scan(bytes(1920))
        try:
            self.assertTrue(await asyncio.to_thread(entered.wait,1))
            before = len(self.ops)
            capture = peer.capture_id
            await sock.send_json(dict(type="abort"))
            async with asyncio.timeout(1):
                while peer.capture_id == capture or peer.stops:
                    await asyncio.sleep(.005)
            self.assertIsNone(peer.control.ticket)
            self.assertEqual(self.ops[before:],["stop"])
            self.assertEqual(peer.control.events[-1]["phase"],"confirmed")
            self.assertFalse(peer.brake_requests or peer.brake_acks)
            self.assertEqual(peer.uplink_summary()['abort_revocations'],1)
            self.assertFalse(await self.pulse(old))
            new = await self.prepare()
            count = len(self.ops)
        finally:
            release.set()
            await asyncio.gather(job,return_exceptions=True)
        self.assertEqual(self.ops[count:],[])
        self.assertEqual(peer.control.ticket[0],new)
        self.assertFalse(self.count)

    async def test_abort_never_duplicates_an_issued_stop_or_promotes_a_missing_receipt(self):
        sock = await self.setup_car()
        peer = self.g.active
        await self.prepare()
        prior = len(self.ops)
        with patch.object(peer.control,"receive") as withheld:
            stopped = peer.emergency()
            async with asyncio.timeout(1):
                while not withheld.called:
                    await asyncio.sleep(.005)
            await sock.send_json(dict(type="abort"))
            await asyncio.wait_for(asyncio.shield(stopped),1)
        self.assertEqual(self.ops[prior:],["stop"])
        self.assertEqual(peer.control.events[-1]["phase"],"timeout")
        self.assertEqual((peer.brake_requests,peer.brake_acks,peer.abort_revocations),(1,0,0))
        self.assertIsNone(peer.control.ticket)
        self.assertFalse(self.count)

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
        old.first = 1
        new = peer.monitor = Mock()
        peer.barge.push(b"\x00\x10"*960)
        await old.signal("silence","mute")
        self.assertFalse(peer.playing)
        self.assertIs(peer.monitor,new)
        new.job.cancel.assert_not_called()
        self.assertEqual(peer.barge.voice_ms,60)
        self.assertFalse(peer.brake_requests or peer.brake_acks)
        peer.monitor = None

    async def test_compromised_transport_is_unknown_and_not_retried(self):
        await self.setup_car()
        voice = self.g.active
        await self.prepare()
        before = len(self.ops)
        attempts = []
        async def congested(kind,**fields):
            attempts.append((kind,fields.get("op")))
            await asyncio.sleep(10)
        with patch.object(voice,"send",congested):
            reply,status = await asyncio.wait_for(voice.emergency(),1)
        self.assertEqual(attempts,[("manual","stop")])
        self.assertEqual(self.ops[before:],[])
        self.assertEqual((voice.brake_requests,voice.brake_acks),(1,0))
        self.assertEqual(status,"failed")
        self.assertIn("未确认",reply)
        self.assertIsNone(voice.control.ticket)
        self.assertEqual(voice.control.events[-1]["phase"],"timeout")

    async def test_timing_opt_in_no_identifiers_and_unknown_is_not_ack(self):
        from bian_phase import origin
        self.assertNotIn("voice_timing",self.g.cfg)
        self.g.cfg["voice_timing"] = True
        await self.setup_car()
        peer = self.g.active
        token = origin.set(23)
        try:
            await peer.emergency()
        finally:
            origin.reset(token)
        path = "/bian/uplink"
        self.assertEqual((await self.server.get(path)).status,401)
        async with self.server.get(path,headers={"Authorization":"Bearer "+rt.ENV["BIAN_LINK_TOKEN"]}) as resp:
            self.assertEqual(resp.status,200)
            self.assertEqual(resp.headers["Cache-Control"],"no-store")
            report = await resp.json()
        self.assertNotIn(peer.session,str(report))
        rows = [v for v in report["timing"]["events"] if v[2]==23]
        self.assertEqual([v[1] for v in rows],["stop_request","stop_send","stop_sent","ack_ok"])
        self.assertEqual(rows,sorted(rows,key=lambda v:v[0]))

    def test_timeline_never_accepts_payloads_and_bounds_memory(self):
        from bian_phase import Timeline
        t = Timeline()
        t.add("invented payload",0)
        t.add("rx","input")
        t.add("decoded",0,"private")
        self.assertFalse(t.events)
        for index in range(8200):
            t.add("rx",index)
        self.assertEqual(t.report()["dropped"],8)
        self.assertEqual(len(t.report()["events"]),8192)

    def test_playback_view_cannot_enable_a_legacy_or_cloud_provider(self):
        from bian_providers import Providers
        for cfg in (dict(engine="vosk"),dict(url="https://unused.invalid",cloud=True)):
            with self.assertRaisesRegex(ValueError,"read-only"):
                Providers(dict(asr=dict(cfg,barge_primary=True)))

    async def test_slow_model_cannot_delay_or_repeat_an_independent_stop(self):
        # Artificial detector verdicts exercise scheduling only, never speech quality.
        await self.setup_car()
        voice = self.g.active
        await self.prepare()
        before = len(self.ops)
        entered,release = threading.Event(),threading.Event()

        def slow(_):
            entered.set()
            release.wait(3)
            return "stop"

        def fast(_):
            if not entered.wait(1):
                raise RuntimeError("missing competing decoder")
            return "stop"

        from bian_phase import Timeline
        voice.rx_frames = 17
        voice.trace = Timeline()
        self.g.providers.guard = Mock(detect=fast)
        self.g.providers.recognizer = Mock(competitors={},manual_pause=False,open_zh=None)
        task = Monitor(voice)
        task.first = 1
        try:
            with patch.object(task,"natural",slow):
                cue,brake = await asyncio.wait_for(task.finish(bytes(16000)),1)
                self.assertEqual(cue,"stop")
                self.assertEqual((await brake)[1],"accepted")
                self.assertEqual(self.ops[before:],["stop"])
                self.assertFalse(voice.control.ticket)
                self.assertIs(task.stop("other"),brake)
                triggers = [(s,f,n) for _,s,f,n in voice.trace.report()["events"] if s.startswith("via_")]
                self.assertEqual(triggers,[("via_spectral",1,17)])
        finally:
            release.set()
        self.assertEqual((voice.brake_requests,voice.brake_acks),(1,1))

    def test_aggregate_reports_only_observed_intervals_and_no_physical_claim(self):
        from bian_phase import Timeline,aggregate
        t = Timeline()
        t.events.extend([(5,"onset",2,2),(10005,"stop_request",2,3),(12005,"ack_ok",2,4),
                         (14005,"overlap",5,5),(16005,"stop_request",5,6),(270005,"ack_unknown",5,7)])
        value = aggregate(t.report())
        self.assertEqual(value["unconfirmed"],1)
        self.assertEqual(value["ms"]["request_to_ack"],dict(n=1,p50=2,p95=2,worst=2))
        self.assertEqual(value["ms"]["voice_to_ack"]["n"],1)
        self.assertFalse(value["physical_stop_verified"])
        for bad in (dict(dropped=1),dict(events=[[4,"text",2,3]]),
                    dict(events=[[1,"ack_ok",1,1]]),dict(events=[[1,"stop_request",1,1]]*2)):
            with self.assertRaises(ValueError):
                aggregate(dict(t.report(),**bad))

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
