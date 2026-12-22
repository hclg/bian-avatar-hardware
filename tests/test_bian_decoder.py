"""Scheduling tests use explicit barriers, never production devices or speech labels."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import importlib.util
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"server"))
from bian_spot import Buffered
from bian_phase import Timeline


class Isolation(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("numpy"),"optional speech wheels")
    def test_wake_analysis_does_not_hold_the_asr_session(self):
        entered, release = threading.Event(), threading.Event()

        def greeting(*args,**kwargs):
            entered.set()
            release.wait(3)
            return False

        model = SimpleNamespace(lock=threading.Lock(),greeting=greeting,online=True,
                                named_brake=False,decode=lambda *args:"今天")
        turn = Buffered(model)
        turn.feed(bytes(32000))
        with ThreadPoolExecutor(max_workers=1) as pool:
            work = pool.submit(turn.finish)
            try:
                self.assertTrue(entered.wait(1))
                acquired = model.lock.acquire(False)
                if acquired:
                    model.lock.release()
                self.assertTrue(acquired,"unrelated wake analysis owns the ASR session")
            finally:
                release.set()
            self.assertEqual(work.result(),"今天")

    @unittest.skipUnless(importlib.util.find_spec("numpy"),"optional speech wheels")
    def test_cancelled_native_finish_skips_later_views(self):
        from bian_speech import PendingSpeech
        entered, release = threading.Event(), threading.Event()
        calls = []
        def decode(*_):
            calls.append(1)
            entered.set()
            release.wait(3)
            return "明天"
        model = SimpleNamespace(lock=threading.Lock(),greeting=lambda *a:False,online=True,
                                named_brake=False,decode=decode)
        model.stream = lambda: Buffered(model)
        async def trial():
            speech = PendingSpeech(model)
            speech.feed(bytes(32000))
            task = asyncio.create_task(speech.finish())
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait,1))
                speech.cancel()
                await asyncio.gather(task,return_exceptions=True)
            finally:
                release.set()
        asyncio.run(trial())  # drains default executor, even on cancellation
        self.assertEqual(len(calls),1)


class NativeQueue(unittest.TestCase):
    def test_single_writer_priority_and_measured_owner(self):
        from bian_decoder import Gate
        from bian_phase import aggregate
        from unittest.mock import patch
        gate = Gate()
        trace = Timeline()
        running = threading.Lock()
        order = []
        barrier = threading.Barrier(2)
        waiting = [threading.Event(),threading.Event()]
        wait = gate.changed.wait
        def observed_wait(*args):
            waiting[int(bool(gate.priority))].set()
            return wait(*args)
        def work(stage,first,urgent):
            with gate.hold(stage,trace,first,urgent=urgent):
                self.assertTrue(running.acquire(False))
                order.append(first)
                running.release()
        def owner():
            with gate.hold("primary",trace,10):
                self.assertTrue(running.acquire(False))
                barrier.wait(2)
                barrier.wait(2)
                running.release()

        with patch.object(gate.changed,"wait",observed_wait), ThreadPoolExecutor(max_workers=3) as pool:
            active = pool.submit(owner)
            barrier.wait(2)
            ordinary = pool.submit(work,"alternate",10,False)
            self.assertTrue(waiting[0].wait(1))
            urgent = pool.submit(work,"natural",12,True)
            self.assertTrue(waiting[1].wait(1))
            with gate.hold("weak",blocking=False) as claimed:
                self.assertFalse(claimed)
            barrier.wait(2)
            for task in (active,urgent,ordinary):
                task.result(2)
        self.assertEqual(order,[12,10])
        sample, = [s for s in trace.report()["locks"] if s[1]=="natural"]
        self.assertEqual(sample[:6],("shared","natural",12,"primary",10,1))
        self.assertGreater(sample[7],0)
        self.assertLessEqual(sample[7],sample[6])
        self.assertEqual(aggregate(trace.report())["decoder_ms"]["shared/natural/primary"]["wait"]["n"],1)
        self.assertIsNone(gate.active)

    def test_separate_sessions_and_failure_release(self):
        from bian_decoder import Gate
        trace = Timeline()
        primary, other = Gate(),Gate("isolated")
        with self.assertRaises(ArithmeticError):
            with primary.hold("alternate",trace,3):
                with other.hold("natural",trace,4,urgent=True,blocking=False) as ok:
                    self.assertTrue(ok)
                raise ArithmeticError()
        with primary.hold("natural",trace,5,urgent=True,blocking=False) as ok:
            self.assertTrue(ok)
        self.assertTrue(all(row[3]=="free" for row in trace.report()["locks"]))

    def test_trace_limits_and_no_private_payload(self):
        from bian_phase import aggregate
        t = Timeline()
        row = ("shared","natural",10,"primary",10,0,10,5,20,5,1,0)
        t.decoder(("secret",*row[1:]))
        self.assertEqual(t.report()["locks"],[])
        for _ in range(2050):
            t.decoder(row)
        self.assertEqual(t.report()["lock_dropped"],2)
        with self.assertRaises(ValueError):
            aggregate(t.report())
        with self.assertRaises(ValueError):
            aggregate(dict(t.report(),lock_dropped=0,locks=[(*row[:7],12,*row[8:])]))

    def test_cross_connection_never_reuses_owner_frame(self):
        from bian_decoder import Gate
        from unittest.mock import patch
        gate = Gate()
        old,new = Timeline(),Timeline()
        waiting = threading.Event()
        wait = gate.changed.wait
        def observed_wait(*args):
            waiting.set()
            return wait(*args)
        def resume():
            with gate.hold("natural",new,1,urgent=True):
                pass
        with ThreadPoolExecutor(max_workers=1) as pool, patch.object(gate.changed,"wait",observed_wait):
            with gate.hold("primary",old,900):
                job = pool.submit(resume)
                self.assertTrue(waiting.wait(1))
            job.result(1)
        self.assertEqual(new.report()["locks"][0][3:5],("primary",0))


class NativeBacklog(unittest.IsolatedAsyncioTestCase):
    async def test_cancellation_does_not_release_unfinished_native_workers(self):
        from bian_gateway import Gateway
        g = Gateway.__new__(Gateway)
        g.stop_workers = None
        g.stop_slots = asyncio.BoundedSemaphore(2)
        started = threading.Barrier(3)
        release = threading.Event()
        calls = []
        def blocked():
            started.wait(2)
            release.wait(3)
        jobs = [asyncio.create_task(g.stop_work(blocked)) for _ in range(2)]
        try:
            await asyncio.to_thread(started.wait,2)
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs,return_exceptions=True)
            self.assertTrue(g.stop_slots.locked())
            backlog = [asyncio.create_task(g.stop_work(calls.append,i)) for i in range(20)]
            await asyncio.sleep(0)
            for job in backlog:
                job.cancel()
            await asyncio.gather(*backlog,return_exceptions=True)
        finally:
            release.set()
            await asyncio.wait_for(g.stop_work(calls.append,21),1)
            await g.close_stop_workers(None)
        self.assertEqual(calls,[21])

class Compare(unittest.TestCase):
    def test_secondary_segment_cannot_disappear_or_claim_another_lock(self):
        import clock_compare as c
        stages = [[s,k,k+2,t] for k,d in [(17,.12),(7,2300)] for s,t in
                  [("natural_wait",20),("natural_enter",20+d),("natural_done",40+d)]]
        held = ["shared","natural",7,"pressure",7,0,2300000,2299000,3,1,1,0]
        free = ["shared","natural",17,"free",0,0,80,0,1,1,0,0]
        record = dict(gateway=dict(locks=[held,free]),frames=28,
                      rows=[dict(index=2,flow=1,sid=76,stages=stages)])
        rows = list(c.waits("after-busy",1,record))
        self.assertEqual([(x["frame"],x["lock_ms"],x["prior"]) for x in rows],
                         [(17,.12,"free"),(7,2300,"pressure")])
        for locks in ([free],[held,held],[held,free,free]):
            with self.assertRaises(ValueError):
                list(c.waits("after-busy",1,dict(record,gateway=dict(locks=locks))))
        with self.assertRaises(ValueError):
            list(c.waits("separate-busy",1,record))

class RetiredWaiters(unittest.IsolatedAsyncioTestCase):
    @unittest.skipUnless(importlib.util.find_spec("numpy"),"optional speech wheels")
    async def test_two_retired_monitors_do_not_starve_new_connection(self):
        from bian_gateway import Gateway
        from bian_acoustic import Monitor
        from bian_decoder import Gate
        from unittest.mock import patch

        # Real two-worker stop pool. Only the owner and decode verdict are synthetic.
        g = Gateway.__new__(Gateway)
        g.stop_workers = None
        g.stop_slots = asyncio.BoundedSemaphore(2)
        gate = Gate()
        queued = threading.Event()
        wait = gate.changed.wait
        def observe_wait(*args,**kwargs):
            if len(gate.priority)==2:
                queued.set()
            return wait(*args,**kwargs)
        model = SimpleNamespace(stop_decoder=None,manual_pause=False,competitors={},
                                lock=gate,decode=Mock(return_value=""))
        g.providers = SimpleNamespace(recognizer=model,guard=SimpleNamespace(detect=lambda pcm:None))
        old = g.active = SimpleNamespace(capture_id=1,trace=None,manual=False,g=g,scans=set(),
                                         ws=SimpleNamespace(closed=False))
        monitors = [Monitor(old),Monitor(old)]
        try:
            with patch.object(gate.changed,"wait",observe_wait), gate.hold("primary"):
                pending = [m.finish(bytes(16000)) for m in monitors]
                self.assertTrue(await asyncio.to_thread(queued.wait,2))
                old.capture_id += 1
                old.ws.closed = True
                g.active = object()
                for job in pending:
                    job.cancel()
                await asyncio.gather(*pending,return_exceptions=True)
                # New connection needs its own detector while the old owner is still blocked.
                self.assertEqual(await asyncio.wait_for(g.stop_work(lambda:42),.5),42)
                self.assertFalse(gate.priority)
        finally:
            await g.close_stop_workers(None)
        model.decode.assert_not_called()

    @unittest.skipUnless(importlib.util.find_spec("numpy"),"optional speech wheels")
    async def test_cancelled_ordinary_waiter_releases_executor_before_owner(self):
        from bian_decoder import Gate
        from unittest.mock import patch
        gate = Gate()
        entered = threading.Event()
        wait = gate.changed.wait
        def queued(*a,**kw):
            entered.set()
            return wait(*a,**kw)
        model = SimpleNamespace(lock=gate,decode=Mock(return_value=""))
        turn = Buffered(model)
        turn.feed(bytes(8000))
        with patch.object(gate.changed,"wait",queued), gate.hold("primary"):
            work = asyncio.create_task(asyncio.to_thread(turn.finish))
            self.assertTrue(await asyncio.to_thread(entered.wait,2))
            turn.cancelled.set()
            self.assertEqual(await asyncio.wait_for(work,.5),"")
        model.decode.assert_not_called()
