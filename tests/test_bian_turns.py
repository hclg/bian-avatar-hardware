"""Controlled clock/protocol evidence only. Never count these doubles as ASR results."""
import asyncio
import json
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock,Mock,patch

import test_bian_runtime as rt
import test_bian_names as names
import bian_gateway
from worker_probe import until


class Turns(unittest.IsolatedAsyncioTestCase):
    client,connect,add_hub = rt.Offline.client,rt.Offline.connect,rt.Offline.add_hub
    pair,post = rt.Offline.pair,rt.Offline.post
    async def asyncSetUp(self):
        await rt.Offline.asyncSetUp(self)
        await names.Status.start(self)
        self.now = 100.
        clock = self.enterContext(patch.object(bian_gateway,"time",wraps=time))
        clock.monotonic.side_effect = lambda:self.now
        peer = self.peer = self.g.active
        self.g.providers.read_only = True
        self.g.providers.recognizer = SimpleNamespace(names=Mock(match=lambda _:False),composed=True)
        self.g.providers.chat = AsyncMock(side_effect=AssertionError("no model"))
        self.g.cfg["text_input"] = False
        self.sent,self.reads = [],[]
        async def reply(text,turn,**kw):
            self.sent.append(text)
        async def telemetry(method,**params):
            self.reads.append((method,params.get("name")))
            return dict(content=[dict(type="text",text=json.dumps(self.device.state()))])
        peer.say,peer.rpc = reply,telemetry

    async def word(self,text,delay=0,readback="",wait=True):
        async def finish():
            self.now += delay
            return text
        stream = SimpleNamespace(finish=finish,greeting=False,readback=readback,brake=False,
                                 cancel=lambda:None)
        await self.peer.submit(audio=bytes(3200),recognition=stream)
        if wait:
            await self.peer.task

    async def test_empty_rover_segment_does_not_spend_or_renew_wake(self):
        self.g.cfg["asr"] = {"engine":"vosk"}
        self.peer.uplink = "button-half-v1"
        self.peer.wake_until = self.now + 6
        await self.word("", delay=1)
        self.assertEqual(self.peer.wake_until, self.now + 5)
        self.assertFalse(self.sent)
        await self.word("你好", delay=1)
        self.assertEqual(self.sent, ["我在。"])
        self.assertEqual(self.peer.wake_until, 0)
        self.peer.wake_until = self.now + 6
        await self.word("", delay=7)
        self.assertEqual(self.peer.wake_until, 0)

    async def call(self):
        await self.word("彼岸，您好")
        self.assertEqual(self.sent[-1],"我在。")
        self.assertEqual(self.peer.read_until,self.now+6)

    async def test_window_begins_after_playback_once_and_keeps_deadline(self):
        reply = self.peer.say
        async def slow(*a,**kw):
            self.now += 3
            await reply(*a,**kw)
        self.peer.say = slow
        await self.call()
        self.assertEqual(self.peer.read_until,109)
        self.now = 108.999
        await self.word("请问现在电量是多少")
        self.assertTrue(self.device.correct("电量",self.sent[-1]))
        await self.word("请问当前音量是多大")
        self.assertEqual(len(self.reads),1)
        self.assertEqual(self.peer.read_until,0)

    async def test_clock_edge_and_recognition_delay_never_extend_six_seconds(self):
        for delay in (1.,1.001,4.):
            await self.call()
            self.now += 5
            await self.word("请问当前音量是多大",delay=delay)
            self.assertFalse(self.reads)

    async def test_ordinary_scan_cannot_spend_an_expired_follow_up(self):
        await self.call()
        self.now += 5
        async def scan():
            await asyncio.sleep(0)  # advance only after route() has consumed the transcript
            self.now += 1.001
            return None,None
        with patch.object(self.peer,"scan",side_effect=lambda *a,**kw:asyncio.create_task(scan())):
            await self.word("请问现在电量是多少")
        self.assertFalse(self.reads)

    async def test_missing_call_aside_and_homophone_do_not_seed_a_read(self):
        for misheard in ("笔岸好像在吗","姐姐说彼岸你好","此岸彼岸","彼岸花开了","比安你好"):
            await self.word(misheard)
            await self.word("请问当前音量是多大")
            self.assertFalse(self.reads or self.sent)
        await self.call()
        await self.word("哥哥去问问音量")
        await self.word("电量")
        self.assertFalse(self.reads)

    async def test_replacing_speaker_alias_or_session_fences_a_follow_up(self):
        for obj,key in ((self.peer,"speaker"),(self.g,"alias"),(self.peer,"session")):
            before = getattr(obj,key)
            await self.call()
            try:
                setattr(obj,key,"changed")
                await self.word("音量")
                self.assertFalse(self.reads,key)
            finally:
                setattr(obj,key,before)

    async def test_hub_clear_does_not_transfer_the_old_dialogue(self):
        await self.call()
        epoch = self.hub.session.epoch
        self.hub.session.update(dict(op="clear"))
        self.assertNotEqual(epoch,self.hub.session.epoch)
        await self.word("请问当前音量是多大")
        self.assertFalse(self.reads)
        self.assertEqual(self.sent,["我在。"])

    async def test_read_does_not_renew_or_unlock_actions(self):
        for phrase in ("前进","打开QQ音乐","规划打开应用","同事说打开音乐"):
            await self.call()
            await self.word(phrase)
            self.assertEqual(self.peer.read_until,0)
        self.g.providers.chat.assert_not_called()
        self.assertFalse(self.launches or self.reads or self.peer.control.ticket)

    async def test_queued_greeting_cannot_reopen_after_stop_or_worker_fault(self):
        for action in (self.g.speech_fault,self.peer.emergency):
            entered,release = asyncio.Event(),asyncio.Event()
            async def held(*a,**kw):
                entered.set()
                await release.wait()
            self.peer.say = held
            await self.word("彼岸你好",wait=False)
            await asyncio.wait_for(entered.wait(),1)
            job = action()
            release.set()
            await self.peer.task
            if job:
                await job
            self.assertEqual(self.peer.read_until,0)

    async def test_replacement_connection_has_no_context(self):
        await self.call()
        old = self.peer
        await self.connect()
        await until(lambda:self.g.active is not old)
        self.assertFalse(self.g.active.read_until or self.g.active.control.ticket)

    async def test_older_reading_is_not_a_valid_answer(self):
        state = self.device.state()
        state["battery"]["timestamp"] = time.time()-3
        self.device.state = lambda:state
        await self.call()
        await self.word("请问现在电量是多少")
        self.assertEqual(len(self.reads),1)
        self.assertIn("没有核实",self.sent[-1])
        self.assertFalse(self.peer.read_until)

    async def test_overlap_stays_stop_only_and_burns_the_next_read(self):
        # A gesture that begins before the end cannot be reclassified from its
        # suffix. Real 60 ms Opus packets through an authenticated loopback WS.
        peer = self.peer
        entered,release = asyncio.Event(),asyncio.Event()
        async def held(*a,**kw):
            peer.playing = True
            entered.set()
            await release.wait()
            peer.playing = False
        self.g.providers.guard = Mock(detect=lambda pcm:None)
        peer.say = held
        peer.listening = True
        codec = rt.Codec(rt.OPUS,60,device=True)
        self.addCleanup(codec.close)
        voiced = (bytes.fromhex("001f")*30+bytes.fromhex("00e1")*30)*96
        packets = list(codec.encode(voiced+bytes(1920*10)))
        await self.word("彼岸你好",wait=False)
        await asyncio.wait_for(entered.wait(),1)
        for packet in packets[:3]:
            await self.sock.send_bytes(packet)
        await until(lambda:peer.rx_frames==3)
        self.assertEqual(peer.barge.first_voiced_frame,1)
        self.now += .18
        release.set()
        await peer.task
        for packet in packets[3:]:
            await self.sock.send_bytes(packet)
        await until(lambda:peer.rx_frames==len(packets) and not peer.scans)
        self.assertEqual((peer.playback_frames,peer.decoded_frames,peer.segments),(3,len(packets),0))
        self.assertEqual(peer.barge.voice_ms,0)
        self.assertFalse(peer.brake_requests)
        await self.word("请问当前音量是多大")
        self.assertFalse(self.reads)

    async def test_expiry_or_replacement_while_pairing_or_reading(self):
        await self.call()
        original = self.peer.sync_hub
        async def late():
            data = await original()
            self.now += 6
            return data
        with patch.object(self.peer,"sync_hub",late):
            await self.word("音量")
        self.assertFalse(self.reads)
        await self.call()
        rpc = self.peer.rpc
        async def replaced(*args,**kw):
            data = await rpc(*args,**kw)
            self.hub.session.update(dict(op="clear"))
            return data
        with patch.object(self.peer,"rpc",replaced):
            await self.word("电量")
        self.assertEqual(len(self.reads),1)
        self.assertEqual(self.sent,["我在。"]*2)
        self.assertFalse(self.peer.read_until)

    async def test_bystander_or_quote_cannot_borrow_an_alternative(self):
        for comment in ("同事说问一下","电视正在播放","不要查","彼岸花开了"):
            await self.call()
            await self.word(comment,readback="机器人状态")
            self.assertFalse(self.reads or self.peer.read_until)

    async def test_synthesis_cannot_outlive_the_sample_or_hub_epoch(self):
        peer = self.peer
        ordinary = peer.say
        send = AsyncMock()
        state = self.device.state
        for fault in ("delay","sample","clear"):
            self.device.state = state
            if fault == "sample":
                older = state()
                older["audio_speaker"]["timestamp"] = time.time() - 1.5
                self.device.state = lambda:older
            peer.say = ordinary
            await self.call()
            peer.say = bian_gateway.Voice.say.__get__(peer)
            self.g.cfg["tts"] = dict(engine="espeak-ng")
            async def delayed(*args):
                if fault == "delay":
                    self.now += 2.1  # still within the six-second window
                elif fault == "sample":
                    self.now += .8  # the provider supplied an already aged reading
                else:
                    self.hub.session.update(dict(op="clear"))
                return b"\x01\x01"*1440
            self.g.providers.synthesize = delayed
            with patch.object(peer,"send",send),self.assertRaises(asyncio.CancelledError):
                await self.word("音量")
            send.assert_not_awaited()
            self.assertFalse(peer.playing or peer.read_until)

    async def test_delayed_read_synthesis_cannot_split_the_next_live_turn(self):
        await self.call()
        peer = self.peer
        peer.say = bian_gateway.Voice.say.__get__(peer)
        self.g.cfg["tts"] = dict(engine="espeak-ng")
        async def delayed(*args):
            peer.segment.push(bytes.fromhex("0020")*960)
            return b"\x01\x01"*1440
        self.g.providers.synthesize = delayed
        with self.assertRaises(asyncio.CancelledError):
            await self.word("电量")
        self.assertEqual(len(self.reads),1)
        self.assertTrue(peer.segment.voice_ms)
        self.assertFalse(peer.playing or peer.read_until)

    async def test_abort_then_late_audio_cannot_reuse_a_read(self):
        await self.call()
        capture = self.peer.capture_id
        await self.sock.send_json(dict(type="abort"))
        await until(lambda:self.peer.capture_id!=capture)
        await self.word("电量")
        self.assertFalse(self.reads or self.peer.read_until)

    async def test_failed_or_cancelled_asr_consumes_the_only_chance(self):
        await self.call()
        started = asyncio.Event()
        async def held():
            started.set()
            await asyncio.Future()
        await self.peer.submit(audio=bytes(3200),recognition=SimpleNamespace(finish=held,cancel=lambda:None))
        await asyncio.wait_for(started.wait(),1)
        await self.word("电量")
        self.assertFalse(self.reads or self.peer.read_until)

    async def test_raw_text_diagnostic_only(self):
        # The old literal first greeting is not in the local contact grammar.
        # Separately evaluated two-source acoustic evidence may still reply.
        import flow_cases
        a,b,c,d = flow_cases.FLOWS[0]
        await self.word(a.text)
        self.assertFalse(self.peer.read_until)
        await self.word(b.text)
        self.assertFalse(self.reads)
        await self.word(c.text)
        self.assertTrue(self.peer.read_until)
        await self.word(d.text)
        self.assertEqual(len(self.reads),1)
        self.assertTrue(self.device.correct(d.text,self.sent[-1]))

    async def test_expired_button_does_not_get_a_read_without_the_optional_gate(self):
        self.g.providers.recognizer.names = None
        self.peer.manual = True
        self.peer.manual_until = self.now + 6
        await self.word("电量",delay=6)
        self.assertFalse(self.reads or self.sent)

    async def test_unpaired_greeting_works_but_cannot_seed_later_pair(self):
        with patch.object(self.peer,"sync_hub",AsyncMock(return_value={})):
            await self.word("彼岸你好")
        self.assertEqual(self.sent,["我在。"])
        self.assertFalse(self.peer.read_until)
        await self.word("音量")
        self.assertFalse(self.reads)

    async def test_fixed_packet_clock_moves_end_without_moving_six_second_budget(self):
        # 488 ms of nonzero samples and 301 ms of zero padding. Packet clock only.
        self.peer.say = bian_gateway.Voice.say.__get__(self.peer)
        self.g.providers.synthesize = AsyncMock(return_value=b"\x01\x00"*(488*24)+bytes(301*48))
        async def tick(duration):
            self.assertGreaterEqual(duration, 0)
            waits.append(duration)
            self.now += duration
        for compact,uplink,packets in ((False,"unknown",14),(True,"unknown",10),
                                      (True,"button-half-v1",14)):
            self.g.cfg["tts"] = dict(engine="espeak-ng",compact_tail=compact)
            self.peer.uplink = uplink
            begin = self.now
            waits = []
            with patch.object(bian_gateway,"asyncio",wraps=asyncio) as loop:
                loop.sleep = tick
                await self.word("彼岸你好")
            rover = uplink == "button-half-v1"
            self.assertAlmostEqual(self.now-begin,.06*(packets + int(rover)))
            if rover:
                self.assertEqual(waits[:3], [.06, 0, 0])
                self.assertAlmostEqual(waits[-1], .12)
            else:
                self.assertEqual(waits, [.06] * packets)
            self.assertAlmostEqual(self.peer.read_until,self.now+6)
            self.assertFalse(self.peer.playing)

    async def test_optional_clock_summary_has_no_transcript_or_peer_identity(self):
        from bian_phase import Timeline,aggregate,origin
        peer = self.peer
        self.assertIsNone(peer.trace)
        peer.trace = Timeline()
        del peer.rpc  # use the real JSON-RPC path for the successful read
        async def timed(first,phrase):
            token = origin.set(first)
            try:
                peer.rx_frames = first + 20
                await self.word(phrase)
            finally:
                origin.reset(token)
        await timed(1,"音量")
        await timed(30,"彼岸你好")
        self.now += 6
        await timed(60,"音量")
        await timed(90,"彼岸你好")
        reply = asyncio.create_task(timed(120,"音量"))
        await self.sock.send_json(self.device.reply(await self.sock.receive_json(timeout=1)))
        await reply
        report = aggregate(peer.trace.report())
        counts = report["counts"]
        self.assertEqual(counts["read_open"],2)
        for stage in ("read_sent","read_verified","read_unbound","read_expired","read_follow"):
            self.assertEqual(counts[stage],1)
        self.assertEqual(report["ms"]["read_response"]["n"],1)
        self.assertEqual(report["ms"]["read_playback"]["n"],1)
        for secret in (peer.session,self.g.device,self.g.alias,"彼岸","音量"):
            self.assertNotIn(secret,json.dumps(report,ensure_ascii=False))
        self.assertFalse(report["physical_stop_verified"])

    async def test_stop_supersedes_hung_ordinary_pairing(self):
        entered,release = asyncio.Event(),asyncio.Event()
        async def stuck():
            entered.set()
            await release.wait()
            return dict(ok=True,paired=True,epoch="stub")
        self.peer.sync_hub = stuck
        await self.word("彼岸你好",wait=False)
        try:
            await asyncio.wait_for(entered.wait(),1)
            await asyncio.wait_for(self.peer.emergency(),1)
            self.assertFalse(self.peer.read_until or self.peer.brake_acks)
            self.assertEqual(self.peer.brake_requests,1)
        finally:
            release.set()
            await self.peer.task
        self.assertFalse(self.sent or self.peer.read_until)


class PacketTail(unittest.TestCase):
    def test_opus_prefix_unchanged_and_never_cut_quiet_nonzero_samples(self):
        for duration in (10,20,40,60):
            size = duration*48
            pcm = b"\x01\x00"*47+bytes(24000)+b"\x00\x01"+bytes(14400)
            result = bian_gateway.compact_tail(pcm,duration)
            self.assertEqual(pcm[:len(result)],result)
            self.assertEqual(len(result)%size,0)
            self.assertFalse(any(pcm[len(result)-2880:]))
            self.assertLess(len(result),len(pcm))
            first,other = rt.Codec(rt.OPUS,duration),rt.Codec(rt.OPUS,duration)
            self.addCleanup(first.close)
            self.addCleanup(other.close)
            self.assertEqual(list(first.encode(result)),list(other.encode(pcm))[:len(result)//size])
            for protected in (bytes(9000),pcm+b"\x01\x00",b"",pcm[:40]):
                self.assertEqual(bian_gateway.compact_tail(protected,duration),protected)

    def test_tail_option_requires_the_local_experiment(self):
        for value in (True,1,"false"):
            with self.assertRaisesRegex(ValueError,"compact_tail"):
                rt.Providers(dict(tts=dict(compact_tail=value)))


class FrozenInputs(unittest.TestCase):
    def test_contrast_is_disjoint_from_original_dialogues(self):
        import multi_eval
        import turn_audit
        import flow_cases
        from addressee_detector import compact
        multi_eval.assert_source()
        cases,sid,_ = turn_audit.fresh()
        self.assertNotIn(sid,flow_cases.VOICES)
        old = {compact(x.text) for flow in flow_cases.FLOWS for x in flow}
        contrast = {compact(x.text) for flow in cases.FLOWS for x in flow}
        self.assertEqual(len(contrast),15)
        self.assertTrue(old.isdisjoint(contrast))
