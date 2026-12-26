"""Worker failures are never counted as speech recognition successes."""
import asyncio
import json
import os
import struct
import time
import unittest
from unittest.mock import patch

import test_bian_runtime as rt
import test_bian_manual as manual
from worker_probe import fixture,until
import bian_worker as worker
from bian_providers import Providers


class Workers(unittest.IsolatedAsyncioTestCase):
    async def lane(self,mode):
        w = worker.Lane({},.35)
        w.backoff = .01
        cmd = patch.object(worker,"command",side_effect=lambda:fixture(mode if w.starts==1 else "ok"))
        cmd.start()
        self.addCleanup(cmd.stop)
        self.addAsyncCleanup(w.close)
        w.start()
        await asyncio.wait_for(w.started.wait(),3)
        return w

    async def test_exit_wrong_sequence_and_output_overflow_are_not_replayed(self):
        for mode in ("exit","wrong","oversize"):
            with self.subTest(mode=mode):
                w = await self.lane(mode)
                original = w.proc
                with self.assertRaises(worker.SpeechUnavailable):
                    await w.infer([bytes(40000)])
                await until(lambda:w.state=="ready")
                self.assertEqual((w.starts,w.requests,w.reaped),(2,1,1))
                self.assertIsNotNone(original.returncode)
                self.assertTrue((await w.infer([bytes(8)]))[0])
                await w.close()

    async def test_deadline_survives_stalled_event_loop(self):
        w = await self.lane("delay")
        w.timeout = .09
        job = asyncio.create_task(w.infer([bytes(48000)]))
        await until(lambda:w.state=="busy")
        time.sleep(.11)  # Only this test event loop.
        with self.assertRaises(worker.SpeechUnavailable):
            await job
        self.assertEqual(w.error,"timeout")

    async def test_no_queue_cancel_hung_native_and_reset(self):
        w = await self.lane("hang")
        original = w.proc
        job = asyncio.create_task(w.infer([bytes(480000)]))
        await until(lambda:w.state=="busy")
        batch = await asyncio.gather(*(w.infer([bytes(8)]) for _ in range(32)),return_exceptions=True)
        self.assertTrue(all(isinstance(e,worker.SpeechUnavailable) for e in batch))
        job.cancel()
        await asyncio.gather(job,return_exceptions=True)
        await until(lambda:w.starts==2 and w.state=="ready")
        self.assertIsNotNone(original.returncode)
        self.assertEqual((w.requests,w.refused,w.discarded,w.error),(1,32,1,"cancel"))
        self.assertTrue(await w.infer([bytes(960)]))
        with self.assertRaises(ValueError):
            await w.infer([bytes(480002)])
        await w.close()
        self.assertEqual(w.starts,w.reaped)

    async def test_stream_consumes_before_endpoint_and_discards_aborted_state(self):
        from bian_speech import PendingSpeech
        w = await self.lane("ok")
        w.streaming = True
        first = PendingSpeech(w)
        first.feed(bytes(1920))
        await until(lambda:w.state=="busy" and first.frames.empty())
        self.assertFalse(first.worker.done())
        first.cancel()
        await asyncio.gather(first.worker,return_exceptions=True)
        await until(lambda:w.state=="ready")
        self.assertEqual((w.discarded,w.starts),(1,1))
        second = PendingSpeech(w)
        second.feed(bytes(1920))
        self.assertEqual(await second.finish(),"done")
        self.assertEqual(w.requests,2)

    async def test_stream_frame_order_and_timeout_fail_before_final(self):
        from bian_speech import PendingSpeech
        for mode in ("wrong","hang"):
            with self.subTest(mode=mode):
                w = await self.lane(mode)
                w.streaming = True
                stream = PendingSpeech(w)
                stream.feed(bytes(1920))
                with self.assertRaises(worker.SpeechUnavailable):
                    await asyncio.wait_for(asyncio.shield(stream.worker),2)
                self.assertEqual(w.error,"timeout" if mode=="hang" else "protocol")
                await until(lambda:w.state=="ready")
                self.assertEqual((w.reaped,w.starts,w.requests),(1,2,1))
                await w.close()

    async def test_exit_between_frames_does_not_wait_for_more_audio(self):
        from bian_speech import PendingSpeech
        w = await self.lane("ok")
        w.streaming = True
        waiting = asyncio.Event()
        class Frames(asyncio.Queue):
            async def get(self):
                if self.empty():
                    waiting.set()
                return await super().get()
        stream = PendingSpeech(w)
        stream.frames = Frames()
        stream.feed(bytes(1920))
        await asyncio.wait_for(waiting.wait(),1)
        # Simulate a child dying while both source and decoder await the next packet.
        original = w.proc
        original.kill()
        with self.assertRaises(worker.SpeechUnavailable):
            await asyncio.wait_for(asyncio.shield(stream.worker),1)
        await until(lambda:w.state=="ready")
        self.assertEqual((w.error,w.requests,w.reaped),("exit",1,1))
        self.assertIsNotNone(original.returncode)

    @unittest.skipUnless(os.name=="posix","Linux gateway process groups")
    async def test_shutdown_during_synthetic_enrollment(self):
        import psutil
        lane = worker.Lane({},2,guard=True)
        self.addAsyncCleanup(lane.close)
        with patch.object(worker,"command",return_value=fixture("enroll")):
            lane.start()
            await until(lambda:lane.proc and psutil.Process(lane.proc.pid).children(),1)
            child, = psutil.Process(lane.proc.pid).children()
            await lane.close()
            await until(lambda:not child.is_running() or child.status()==psutil.STATUS_ZOMBIE,.5)
            self.assertEqual((lane.starts,lane.reaped),(1,1))

    async def test_close_while_native_busy_has_no_orphan(self):
        w = await self.lane("hang")
        call = asyncio.create_task(w.infer([bytes(960)]))
        await until(lambda:w.state=="busy")
        await asyncio.wait_for(w.close(),2)
        with self.assertRaises(worker.SpeechUnavailable):
            await call
        self.assertEqual((w.proc,w.starts,w.reaped),(None,1,1))

    async def test_no_unchecked_worker_or_online_fallback(self):
        self.assertFalse(Providers({}).workers)
        tts = dict(engine="espeak-ng")
        for options in (dict(engine="vosk",process_isolation="yes"),
                        dict(engine="other",process_isolation=True),
                        dict(engine="paraformer-small",process_isolation=True,acoustic_v2=True),
                        dict(engine="paraformer-small",process_isolation=True,url="https://invalid"),
                        dict(engine="vosk",process_isolation=True,binary="/none")):
            with self.assertRaises(ValueError):
                Providers(dict(asr=options,tts=tts))
        with self.assertRaisesRegex(ValueError,"local speech"):
            Providers(dict(asr=dict(engine="vosk",process_isolation=True),tts=tts,llm=dict(cloud=True)))
        self.assertNotIn("BIAN_ROVER_TOKEN",worker.environment())
        for value in ([False,"stop"],[1,"move"],[1,"stop",True]):
            with self.assertRaises(ValueError):
                worker.answer(json.dumps(value),1,True)


class GatewayRecovery(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = rt.Offline.asyncSetUp
    client = rt.Offline.client
    add_hub = rt.Offline.add_hub
    setup_car = manual.Manual.setup_car
    setUpClass = classmethod(manual.Manual.setUpClass.__func__)
    prepare = manual.Manual.prepare
    pulse = manual.Manual.pulse
    pair = rt.Offline.pair
    post = rt.Offline.post
    connect = rt.Offline.connect

    async def install(self,mode,timeout=2,guard=False):
        self.g.cfg.update(asr={"engine":"paraformer-small"},tts={"engine":"espeak-ng"},
                          text_input=False,require_voice=True)
        w = worker.Lane({},timeout,guard=guard)
        w.backoff = .03
        w.startup = 1
        key = "guard" if guard else "asr"
        self.g.providers.workers[key] = w
        setattr(self.g.providers,"guard" if guard else "recognizer",w)
        self.g.providers.read_only = True
        with patch.object(worker,"command",return_value=fixture(mode)):
            await self.g.start_workers(None)
            await asyncio.wait_for(w.started.wait(),5)
        return w

    async def send_segment(self,sock):
        await sock.send_json(dict(type="listen",state="start",mode="manual"))
        codec = rt.Codec(rt.OPUS,60,device=True)
        try:
            pcm = b"".join(struct.pack("<h",(n%60-30)*400) for n in range(5760))
            for packet in codec.encode(pcm):
                await sock.send_bytes(packet)
            await sock.send_json(dict(type="listen",state="stop"))
        finally:
            codec.close()

    async def test_startup_failures_disable_speech_not_control(self):
        w = await self.install("fail")
        self.assertEqual(w.state,"disabled")
        self.assertEqual(w.starts,w.reaped)
        self.assertEqual(w.starts,3)
        self.assertEqual((await self.server.get("/ready")).status,503)
        health = await (await self.server.get("/health")).json()
        self.assertFalse(health["ready"])
        self.assertNotIn(rt.ENV["BIAN_ROVER_TOKEN"],json.dumps(health))
        await self.setup_car()
        key = await self.prepare()
        self.assertTrue((await self.post("manual",op="stop"))["ok"])
        self.assertFalse(await self.pulse(key))
        self.assertEqual(self.count,0)

    async def test_crash_revokes_before_restart_without_old_ticket_or_resend(self):
        w = await self.install("exit")
        await self.setup_car()
        key = await self.prepare()
        before = len(self.ops)
        with patch.object(worker,"command",return_value=fixture("ok")):
            with self.assertRaises(worker.SpeechUnavailable):
                await w.infer([bytes(960)])
            self.assertIsNone(self.g.active.control.ticket)
            await until(lambda:w.state=="ready" and not self.g.active.stops)
        self.assertEqual(self.ops[before:],["stop"])
        self.assertFalse(await self.pulse(key))
        fresh = await self.prepare()
        self.assertTrue(await self.pulse(fresh))
        self.assertFalse(await self.pulse(fresh))
        self.assertEqual((w.requests,self.count),(1,1))

    async def test_local_revoke_and_board_tick_dont_wait_for_hung_asr(self):
        w = await self.install("hang")
        await self.setup_car()
        key = await self.prepare()
        call = asyncio.create_task(w.infer([bytes(960)]))
        try:
            await until(lambda:w.state=="busy")
            proc = w.proc
            self.assertTrue((await self.post("revoke"))["revoked"])
            self.assertFalse(await self.pulse(key))
            # Host driver checks a nonzero simulated pulse, then the exact 100 ms
            # deadline, replay, fault, reboot and disconnect against manual.h.
            board = await asyncio.create_subprocess_exec(self.binary)
            self.assertEqual(await asyncio.wait_for(board.wait(),1),0)
            self.assertEqual(self.count,0)
            self.assertEqual(w.state,"busy")
            self.assertIsNone(proc.returncode)
        finally:
            call.cancel()
            await asyncio.gather(call,return_exceptions=True)

    async def test_stalled_asr_guard_wins_once_and_lost_ack_is_unknown(self):
        w = await self.install("hang")
        guard = await self.install("ok",guard=True)
        sock = await self.setup_car()
        voice = self.g.active
        key = await self.prepare()
        before = len(self.ops)
        late = []
        with patch.object(voice.control,"receive",side_effect=late.append):
            await self.send_segment(sock)
            await until(lambda:voice.control.events[-1]["phase"]=="timeout")
        self.assertEqual(w.state,"busy")
        self.assertEqual((guard.requests,voice.brake_requests,voice.brake_acks),(1,1,0))
        self.assertEqual(len(late),1)
        voice.control.receive(late[0])
        self.assertEqual(self.ops[before:],["stop"])
        self.assertEqual(voice.brake_acks,0)
        self.assertFalse(await self.pulse(key))
        self.assertFalse(self.count or self.launches)
        with patch.object(worker,"command",return_value=fixture("ok")):
            await until(lambda:w.starts==2 and w.state=="ready")
        self.assertEqual((w.requests,voice.brake_requests,voice.brake_acks),(1,1,0))
        self.assertFalse(self.tts)

    async def test_abort_releases_hung_guard_without_waiting_for_inference(self):
        guard = await self.install("hang",guard=True)
        first = await self.connect()
        voice = self.g.active
        # Only the completed segment detector is stalled. The reading loop is live.
        pending = voice.scan(bytes(1920))
        await until(lambda:guard.state=="busy")
        with patch.object(worker,"command",return_value=fixture("ok")):
            await first.send_json(dict(type="abort"))
            await until(lambda:guard.starts==2 and guard.state=="ready",1)
        self.assertTrue(pending.cancelled())
        self.assertEqual((guard.reaped,guard.discarded,guard.error),(1,1,"cancel"))
        self.assertFalse(voice.brake_requests or self.launches or voice.playing)
        self.assertEqual(await guard.infer([bytes(1920)]),"stop")

    async def test_old_output_is_not_an_event_on_replacement_connection(self):
        w = await self.install("delay")
        first = await self.connect()
        old = self.g.active
        arrived,release = asyncio.Event(),asyncio.Event()
        exchange = w._exchange
        async def held(*args):
            value = await exchange(*args)
            arrived.set()
            await release.wait()
            return value
        with patch("bian_gateway.route",side_effect=AssertionError("stale text")) as route, \
                patch.object(w,"_exchange",held), patch.object(worker,"command",return_value=fixture("ok")):
            await self.send_segment(first)
            await asyncio.wait_for(arrived.wait(),1)
            await first.send_json(dict(type="abort"))
            await until(lambda:w.state=="draining")
            await self.connect()
            release.set()
            await until(lambda:w.state=="ready")
            route.assert_not_called()
        self.assertEqual(w.discarded,1)
        self.assertIsNot(old,self.g.active)
        self.assertEqual(old.brake_requests+self.g.active.brake_requests,0)
        self.assertFalse(self.launches)
