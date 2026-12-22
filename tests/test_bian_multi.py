"""Closed protocol, admission, race, revocation and session tests. No acoustic scores."""
import asyncio
import json
import unittest
from unittest.mock import Mock,patch

import test_bian_workers as base
import test_bian_runtime as rt
from bian_worker import SpeechUnavailable
from bian_multi import Multi,Decoder
from bian_providers import Providers
from multi_probe import KINDS,call,exercise
from worker_probe import fixture,worker,until


class Protocol(unittest.IsolatedAsyncioTestCase):
    def test_dialogue_diagnostics_only_expose_group_counts(self):
        from multi_eval import dialogue_stages
        row = dict(goal="status",playback_frames=1,listening_frames=12,barge_frames=1,
                   events=1,status="unavailable",intent="chat",exact=True,raw_address_ok=True,
                   reads=1,packets=2,ok=False,reply="private",speaker="private")
        silent = dict(row,events=0,reads=0,packets=0,exact=False,raw_address_ok=False,status="no_segment")
        del silent["intent"]
        data = dialogue_stages([row,silent])
        self.assertEqual(data["status"],dict(n=2,during_playback=2,listening_frames=24,
            barge_frames=2,absent=1,routed=1,exact=1,addressed=1,unavailable=1,queried=1,
            with_audio=1,wrong_audio=1,correct=0))
        self.assertTrue(all(type(v) is int for group in data.values() for v in group.values()))
        self.assertNotIn("private",json.dumps(data))

    def test_no_early_keyword_or_cross_role_result(self):
        for kind in KINDS:
            lane = Decoder(kind,{},2)
            for result in ([2,"stop"],[1,"move"],[1,1],[1,{}],[1,"stop","extra"]):
                with self.assertRaises(ValueError):
                    lane.decode_reply(json.dumps(result),1)
            if kind!="stream":
                with self.assertRaises(ValueError):
                    lane.decode_reply("[1,\"stop\"]",1,early=True)
        stream = Decoder("stream",{},1)
        self.assertEqual(stream.decode_reply('[1,"pause"]',1,early=True),"pause")
        with self.assertRaises(ValueError):
            stream.decode_reply('[1,"pause"]',1)
        gate = Decoder("names",{},1)
        with self.assertRaises(ValueError):
            gate.decode_reply("[1,\"彼岸\"]",1)
        cross = Decoder("open_zh",{},1)
        with self.assertRaises(ValueError):
            cross.decode_reply('[1,["stop","unsafe"]]',1)

    def test_profile_requires_all_materials_and_explicit_opt_in(self):
        self.assertEqual(Providers({}).workers,{})
        asr = dict(engine="paraformer-small",acoustic_v2=True,process_isolation=True,stop_guard=True)
        for extra in ({"url":"https://invalid"},{"model":"/absent"},{"cloud":True},
                      {"process_isolation":1},{"binary":"untrusted"}):
            with self.assertRaises((ValueError,KeyError)):
                Providers(dict(asr=asr|extra,tts=dict(engine="espeak-ng")))

    async def test_disabled_healthy_is_reported_before_a_target(self):
        import io
        import multi_probe
        from contextlib import redirect_stderr
        output = io.StringIO()
        with patch.object(multi_probe, "fixture", side_effect=lambda m: fixture("fail" if m=="stop" else m)), \
                redirect_stderr(output), self.assertRaises((AssertionError, SpeechUnavailable, RuntimeError)):
            await multi_probe.probe()
        row = json.loads(output.getvalue())
        self.assertEqual((row["stage"], row["lane"]), ("peer_startup", "peer"))
        self.assertEqual(row["peer"]["state"], "disabled")
        self.assertEqual((row["peer_cleanup"]["starts"], row["peer_cleanup"]["reaped"]), (3, 3))
        self.assertNotIn("target", row)

    async def test_failed_probe_exposes_stage_without_private_inputs_or_retry(self):
        import io
        from contextlib import redirect_stderr
        peer = Decoder("natural",{"credential":"private"},1)  # deliberately never started
        output = io.StringIO()
        with redirect_stderr(output), self.assertRaises(SpeechUnavailable):
            await exercise("stream","hang",peer)
        row = json.loads(output.getvalue())
        self.assertEqual((row["lane"],row["mode"],row["stage"]),("stream","hang","competition"))
        self.assertEqual((row["target"]["starts"],row["peer"]["rejected"]),(1,1))
        self.assertEqual(row["cleanup"]["starts"],row["cleanup"]["reaped"])
        self.assertEqual(row["cleanup"]["state"],"closed")
        self.assertNotIn("private",output.getvalue())

    async def test_worker_exit_and_saturation_keep_independent_lane_alive(self):
        healthy = Decoder("ctc_offline",{},1)
        with patch.object(worker,"command",return_value=fixture("stop")):
            self.addAsyncCleanup(healthy.close)
            healthy.start()
            await asyncio.wait_for(healthy.started.wait(),3)
            for kind,mode in (("stream","exit"),("open_zh","abort"),("names","wrong"),
                              ("keyword","memory"),("residual","fail")):
                with self.subTest(kind=kind,mode=mode):
                    evidence = await exercise(kind,mode,healthy)
                    self.assertEqual(evidence["reaped"],evidence["starts"])
        self.assertEqual(healthy.starts,1)

    async def test_confirmed_composed_stop_skips_all_ordinary_passes(self):
        from bian_spot import Buffered
        from addressee_detector import spoken_cue,direct_stop
        try:
            import numpy
        except ImportError:
            self.skipTest("optional speech wheels")
        text = "劳驾把底盘停稳吧"
        self.assertFalse(direct_stop(text))
        self.assertEqual(spoken_cue(text),"stop")
        model = Mock(online=True,composed=True)
        buffered = Buffered(model)
        buffered.feed(bytes(1920))
        buffered.view = Mock(return_value=text)
        self.assertEqual(buffered.finish(),text)
        model.greeting.assert_not_called()
        buffered.view.assert_called_once()
        with patch("bian_multi.Paraformer.validate",return_value=("test","test")), \
                patch.object(base.worker.Lane,"infer",return_value=(text,False,False,"")) as call:
            parent = Multi(dict(composed_cues=True),dict(engine="espeak-ng",binary="test",data="test"),1)
            self.assertEqual((await parent.infer([bytes(1920)]))[0],text)
            call.assert_awaited_once()

    async def test_complete_keyword_required(self):
        lane = Decoder("keyword",{},1)
        with patch.object(worker,"command",return_value=fixture("early")):
            self.addAsyncCleanup(lane.close)
            lane.start()
            await asyncio.wait_for(lane.started.wait(),3)
            with self.assertRaises(SpeechUnavailable):
                await call(lane)
            self.assertEqual(lane.error,"protocol")


class Simulated(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = rt.Offline.asyncSetUp
    client,connect,post = rt.Offline.client,rt.Offline.connect,rt.Offline.post
    add_hub,pair = rt.Offline.add_hub,rt.Offline.pair
    setUpClass = classmethod(base.manual.Manual.setUpClass.__func__)
    setup_car = base.manual.Manual.setup_car
    prepare,pulse = base.manual.Manual.prepare,base.manual.Manual.pulse
    send_segment = base.GatewayRecovery.send_segment

    async def start(self,**modes):
        try:
            import numpy
        except ImportError:
            self.skipTest("optional speech wheels")
        asr = dict(engine="paraformer-small",acoustic_v2=True,stop_guard=True,process_isolation=True,
                   named_queries=True,timed_stops=True,ctc_offline="test",ctc_stream="test",open_zh="test")
        tts = dict(engine="espeak-ng",binary="test",data="test")
        self.g.cfg.update(asr=asr,tts=tts,text_input=False,require_voice=True)
        # Synthetic helpers only. Validate model availability independently in the offline test.
        with patch.object(base.worker,"command",return_value=fixture("ok")), \
                patch("bian_multi.checked"),patch("bian_multi.Paraformer.validate",return_value=("test","test")):
            providers = Providers(dict(asr=asr,tts=tts))
        self.g.providers = providers
        providers.synthesize = Mock(side_effect=AssertionError("unexpected reply"))
        self.pool = providers.workers
        self.assertEqual(set(self.pool),set(KINDS))
        self.assertIsInstance(providers.recognizer,Multi)
        self.commands = patch.object(worker,"command",return_value=fixture("test-"+json.dumps(modes)))
        self.commands.start()
        self.addCleanup(self.commands.stop)
        await self.g.start_workers(None)
        await asyncio.wait_for(asyncio.gather(*(w.started.wait() for w in self.pool.values())),5)
        self.assertTrue(all(w.available for w in self.pool.values()))
        self.commands.stop()
        self.replacement = patch.object(worker,"command",return_value=fixture("ok"))
        self.replacement.start()
        self.addCleanup(self.replacement.stop)

    async def test_stream_hang_does_not_gate_stop_or_late_ack(self):
        await self.start(stream="hang",asr="hang",natural="stop",ctc_offline="stop")
        sock = await self.setup_car()
        voice = self.g.active
        key = await self.prepare()
        before = len(self.ops)
        late = []
        seen = []
        original = voice.emergency
        def observed():
            seen.append((self.pool["stream"].state,self.pool["asr"].state))
            return original()
        with patch.object(voice.control,"receive",side_effect=late.append), \
                patch.object(voice,"emergency",observed):
            await self.send_segment(sock)
            await until(lambda:voice.control.events[-1]["phase"]=="timeout")
        self.assertEqual(seen,[("busy","busy")])
        self.assertEqual((voice.brake_requests,voice.brake_acks),(1,0))
        self.assertEqual(len(late),1)
        voice.control.receive(late[0])
        self.assertIsNone(voice.control.ticket)
        self.assertEqual(voice.brake_acks,0)
        self.assertEqual(self.ops[before:],["stop"])
        self.assertFalse(await self.pulse(key))
        self.assertFalse(self.count or self.launches or self.tts)
        await until(lambda:self.pool["asr"].starts==2 and self.pool["asr"].state=="ready")
        self.assertEqual((voice.brake_requests,voice.brake_acks,self.count),(1,0,0))

    async def test_confirmed_brake_during_fault_reuses_pending_revocation(self):
        await self.start()
        await self.setup_car()
        voice = self.g.active
        await self.prepare()
        pending = []
        before = len(self.ops)
        with patch.object(voice.control,"receive",side_effect=pending.append):
            self.g.speech_fault()
            await until(lambda:len(pending)==1)
            self.assertIsNone(voice.control.ticket)
            result = await voice.emergency()
        self.assertEqual(self.ops[before:],["stop"])
        self.assertEqual(result[1],"failed")
        self.assertEqual(voice.brake_acks,0)
        voice.control.receive(pending[0])
        self.assertEqual(voice.brake_acks,0)
        self.assertEqual((await voice.emergency())[1],"accepted")
        self.assertEqual(self.ops[before:],["stop","stop"])

    async def long_segment(self,primary):
        await self.start(asr=primary)
        # Optional keyword search normally expires independently. The short
        # endpoint competitors must fail closed even without the extra gate.
        self.g.providers.recognizer.keywords = None
        sock = await self.setup_car()
        voice = self.g.active
        await sock.send_json(dict(type="listen",state="start",mode="manual"))
        codec = rt.Codec(rt.OPUS,60,device=True)
        try:
            for packet in codec.encode((bytes.fromhex("001f")*30+bytes.fromhex("00e1")*30)*960):
                await sock.send_bytes(packet)
            await sock.send_json(dict(type="listen",state="stop"))
        finally:
            codec.close()
        await until(lambda:voice.task is not None)
        await voice.task
        self.assertEqual(self.pool["asr"].requests,1)
        self.assertEqual(self.pool["spectral"].requests,0)
        return voice

    async def test_long_stop_survives_incomplete_competitors(self):
        # Silence synthesized feedback in this test, not the stop or receipt.
        from unittest.mock import AsyncMock
        from bian_gateway import Voice
        with patch.object(Voice,"say",new_callable=AsyncMock):
            voice = await self.long_segment("stop")
        self.assertEqual((voice.brake_requests,voice.brake_acks),(1,1))

    async def test_overlong_turn_without_optional_keywords_cannot_bypass_checks(self):
        voice = await self.long_segment("ok")
        self.g.providers.synthesize.assert_not_called()
        self.assertEqual(voice.read_until,0)

    async def test_unavailable_competitor_cannot_silently_validate_a_greeting(self):
        await self.start(ctc_stream="exit")
        sock = await self.setup_car()
        voice = self.g.active
        await self.send_segment(sock)
        await until(lambda:self.pool["ctc_stream"].failures==1)
        await voice.task
        await self.g.meter.drain()
        self.assertEqual(json.loads(self.journal.read_text().splitlines()[-1])["status"],"unavailable")
        self.assertEqual((voice.read_until,voice.brake_requests),(0,0))
        self.g.providers.synthesize.assert_not_called()
        self.assertFalse(self.count or self.launches or self.tts)

    async def test_reconnect_retires_each_decoder_and_its_session(self):
        from bian_acoustic import Monitor
        from bian_status import resolve_name
        await self.start(**dict.fromkeys(KINDS,"hang"))

        async def replace(kinds):
            lanes = [self.pool[k] for k in kinds]
            previous = self.g.active
            await until(lambda:all(w.state=="busy" and w.offer.done() for w in lanes))
            socket = await self.connect()
            await until(lambda:all(w.state=="ready" and w.starts==2 for w in lanes))
            self.assertIsNot(previous,self.g.active)
            self.assertFalse(previous.brake_requests or self.g.active.brake_requests)
            for w in lanes:
                self.assertEqual((w.discarded,w.failures,w.reaped),(1,1,1),w.kind)
            return socket

        first = await self.connect()
        await self.send_segment(first)
        # One Opus segment occupies every applicable endpoint plus both live lanes.
        second = await replace(set(KINDS)-{"names","residual","wake"})
        await self.send_segment(second)
        await replace(["wake"])
        # Exercise the two conditional owners without a real speaker or playback.
        voice = self.g.active
        voice.task = asyncio.create_task(resolve_name(self.pool["names"],"闭岸你好",bytes(3200)))
        await replace(["names"])
        voice = self.g.active
        with patch.object(voice.reference,"residual",side_effect=lambda pcm:(pcm,"echo_mixed")):
            monitor = Monitor(voice,playback=object())
            monitor.finish(bytes(3200))
            await replace(["residual"])
        self.assertTrue(all(w.starts==2 for w in self.pool.values()))
        self.assertFalse(self.launches)
        self.g.providers.synthesize.assert_not_called()

    async def test_abort_and_replacement_drop_late_monitor_and_wake(self):
        await self.start(natural="late",wake="hang")
        first = await self.connect()
        previous = self.g.active
        await self.send_segment(first)
        await until(lambda:self.pool["natural"].state==self.pool["wake"].state=="busy")
        await first.send_json(dict(type="abort"))
        await self.connect()
        await until(lambda:all(self.pool[k].starts==2 and self.pool[k].state=="ready"
                               for k in ("natural","wake")))
        self.assertIsNot(previous,self.g.active)
        self.assertEqual((previous.brake_requests,self.g.active.brake_requests),(0,0))
        self.assertFalse(self.launches)
        self.g.providers.synthesize.assert_not_called()
        self.assertEqual(self.pool["natural"].discarded,1)
        self.assertEqual(self.pool["wake"].discarded,1)


class Enrollment(unittest.TestCase):
    def test_bank_requires_local_advanced_profile_and_matching_digest(self):
        for changes in (dict(guard_bank="/absent"),dict(guard_digest="0"*64),
                        dict(guard_bank="relative",guard_digest="0"*64),
                        dict(guard_bank="/absent",guard_digest="0"*64)):
            with self.assertRaisesRegex(ValueError,"pinned local"):
                Providers(dict(asr=dict(engine="vosk",**changes)))

    def test_complete_reference_features_and_input_binding(self):
        import tempfile
        from pathlib import Path
        from hashlib import sha256
        from bian_spot import Guard,BANDS,features,pack_guard,guard_inputs,guard_bank
        try:
            import numpy as np
        except ImportError:
            self.skipTest("optional speech wheels")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root/"test"
            data = root/"espeak-ng-data"
            data.mkdir()
            binary.write_bytes(b"never executed")
            (data/"table").write_bytes(b"stable")
            cfg = dict(binary=str(binary),data=tmp)
            model = Guard.__new__(Guard)
            ref = features(np.random.default_rng(99).integers(-3000,3000,3200,dtype=np.int16).tobytes())
            self.assertEqual(ref.shape[1],BANDS)
            model.refs = [(key,ref) for key,*_ in Guard.plans(True,("cmn+m3","cmn+f4"))]
            model.playback_refs = [(key,ref) for key,*_ in Guard.plans(True,("cmn",))]
            pinned = guard_inputs(cfg)
            raw = pack_guard(model,pinned)
            path = root/"voice.bank"
            path.write_bytes(raw)
            digest = sha256(raw).hexdigest()
            output = guard_bank(cfg,path,digest)
            self.assertEqual(pack_guard(output,pinned),raw)
            with self.assertRaises(ValueError):
                guard_bank(cfg,path,"1"*64)
            for bad in (raw[:-1],raw+b"x",raw[:32]+b"\xff"+raw[33:],raw[:33]+bytes(2)+raw[35:]):
                path.write_bytes(bad)
                with self.assertRaises(ValueError):
                    guard_bank(cfg,path,sha256(bad).hexdigest())
            path.write_bytes(raw)
            (data/"table").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                guard_bank(cfg,path,digest)
