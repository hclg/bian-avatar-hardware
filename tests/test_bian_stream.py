"""Deterministic provider contracts. No cloud, binaries or models."""

from contextlib import closing
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from addressee_detector import decide
from bian_media import wav
from bian_meter import Meter
from bian_providers import Providers, Unavailable


class Streaming(unittest.IsolatedAsyncioTestCase):
    async def test_sse_sentences_and_tokens(self):
        async def answer(req):
            self.assertTrue((await req.json())["stream"])
            resp = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
            await resp.prepare(req)
            for part in ("第", "一句。", "第二句"):
                await resp.write(
                    (
                        "data: "
                        + json.dumps(dict(choices=[dict(delta=dict(content=part))]))
                        + "\n\n"
                    ).encode()
                )
            await resp.write(
                b'data: {"choices":[],"usage":{"prompt_tokens":4,"completion_tokens":6}}\n\ndata: [DONE]\n\n'
            )
            return resp

        app = web.Application()
        app.router.add_post("/chat/completions", answer)
        async with TestClient(TestServer(app, host="127.0.0.1")) as client:
            provider = Providers(
                dict(llm=dict(url=str(client.make_url("/")), stream=True, model="fake"))
            )
            say = AsyncMock()
            turn = Meter().turn()
            self.assertEqual(
                await provider.chat("你好", [], turn, say), "第一句。第二句"
            )
            self.assertEqual(
                [c.args[0] for c in say.await_args_list], ["第一句。", "第二句"]
            )
            self.assertEqual(turn.events["0"]["units"]["output"], 6)

    async def test_budget_survives_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg = dict(
                cloud_calls_per_day=1,
                budget_database=str(Path(directory) / "quota"),
                llm=dict(url="https://unused.invalid", model="test", cloud=True),
            )
            with patch("bian_providers.request", side_effect=TimeoutError()) as call:
                for _ in range(2):
                    with self.assertRaises(Unavailable):
                        await Providers(cfg).chat("测试", [], Meter().turn())
                self.assertEqual(call.await_count, 1)

    def test_cloud_quota_rejects_volatile_database_or_reset(self):
        from bian_limits import DailyLimit
        import sqlite3
        for path in (":memory:", "file::memory:?cache=shared", " ", True, "bad\x00name"):
            with self.assertRaises(ValueError):
                DailyLimit(dict(cloud_calls_per_day=1,budget_database=path))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"limit.db"
            budget = DailyLimit(dict(cloud_calls_per_day=2,budget_database=path))
            self.assertTrue(budget.reserve())
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("UPDATE usage_days SET calls=0")
            self.assertFalse(budget.reserve())
            path.unlink()
            self.assertFalse(budget.reserve())
            self.assertFalse(path.exists())

    def test_independent_quota_clients_share_a_durable_ceiling(self):
        from concurrent.futures import ThreadPoolExecutor
        from bian_limits import DailyLimit
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"requests.sqlite"
            cfg = dict(cloud_calls_per_day=3,budget_database=path)
            clients = [DailyLimit(cfg) for _ in range(12)]
            with ThreadPoolExecutor(max_workers=4) as pool:
                count = sum(pool.map(lambda client: client.reserve(), clients))
            # Busy storage may deny an attempt. It cannot grant a fourth call.
            self.assertGreater(count,0)
            self.assertLessEqual(count,3)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT sum(calls) FROM usage_days").fetchone(),(count,))
            self.assertEqual(count+sum(DailyLimit(cfg).reserve() for _ in range(4)),3)
            self.assertFalse(DailyLimit(cfg).reserve())
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("UPDATE usage_days SET calls=-1")
            self.assertFalse(DailyLimit(cfg).reserve())

    async def test_fallback_shares_last_credit_on_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            cloud = dict(url="https://unused.invalid",model="fixture",cloud=True)
            cfg = dict(cloud_calls_per_day=1,budget_database=str(Path(tmp)/"counter"),
                       llm=cloud,fallback=cloud)
            with patch("bian_providers.request",side_effect=TimeoutError) as call:
                with self.assertRaises(Unavailable):
                    await Providers(cfg).chat("测试",[],Meter().turn())
                self.assertEqual(call.await_count,1)

    async def test_mandarin_input(self):
        with patch("bian_providers.run", return_value=wav(bytes(1600))) as run:
            provider = Providers(
                dict(tts=dict(engine="espeak-ng", binary="/fixture/espeak-ng"))
            )
            self.assertTrue(await provider.synthesize("彼岸", Meter().turn()))
            self.assertIn("cmn", run.await_args.args[0])
            self.assertEqual(run.await_args.args[1], "彼岸\n".encode())

    def test_named_flower_and_example(self):
        for value in ("彼岸花开了", "彼岸花怎么种", "他说彼岸先停一下"):
            self.assertEqual(decide(value, age=2).address, "NO")
        self.assertEqual(decide("彼岸，能举例吗").intent, "chat")
        self.assertEqual(decide("彼岸，举例说明如何前进").address, "NO")
        self.assertEqual(decide("嗯", age=1).address, "NO")

class OfflinePriority(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_budget_does_not_block_loop_or_issue_request(self):
        import asyncio
        import threading
        loop = threading.get_ident()
        entered, release, done = (threading.Event() for _ in range(3))
        threads = []
        def reserve(receipt=None):
            threads.append(threading.get_ident())
            entered.set()
            if threads[-1]!=loop:
                release.wait(3)
            done.set()
            return True
        with tempfile.TemporaryDirectory() as d:
            p = Providers(dict(llm=dict(url="https://unused.invalid",model="fixture",cloud=True),
                               cloud_calls_per_day=1,budget_database=str(Path(d)/"q")))
            with patch.object(p.budget,"reserve",reserve), patch("bian_providers.request",side_effect=TimeoutError) as request:
                job = asyncio.create_task(p.chat("测试",[],Meter().turn()))
                try:
                    self.assertTrue(await asyncio.to_thread(entered.wait,1))
                    self.assertNotIn(loop,threads)
                    job.cancel()
                    await asyncio.gather(job,return_exceptions=True)
                    queued = [asyncio.create_task(p.chat("测试",[],Meter().turn())) for _ in range(5)]
                    await asyncio.sleep(0)
                    for task in queued:
                        task.cancel()
                    await asyncio.gather(*queued,return_exceptions=True)
                finally:
                    release.set()
                    await asyncio.gather(job,return_exceptions=True)
                self.assertTrue(await asyncio.to_thread(done.wait,1))
                self.assertEqual(len(threads),1)
                request.assert_not_awaited()

    async def test_journal_writer_runs_outside_hub_event_loop(self):
        from bian_hub import Hub
        import os, threading, uuid
        with patch.dict(os.environ,BIAN_DESKTOP_TOKEN=uuid.uuid4().hex):
            hub = Hub(dict(database=":memory:",journal="disabled-by-test"))
        self.addCleanup(hub.session.db.close)
        ids = []
        with patch.object(hub.meter,"write",lambda event: ids.append(threading.get_ident())):
            self.assertEqual(await hub.desktop("你好"),"我在。")
        self.assertEqual(len(ids),1)
        self.assertNotIn(threading.get_ident(),ids)

    async def test_bounded_voice_logging_with_stalled_disk(self):
        import asyncio, threading
        meter = Meter("disabled-by-test")
        release = threading.Event()
        active = threading.Event()
        written = []
        def blocked(event):
            active.set()
            release.wait(2)
            written.append(event["turn"])
        with patch.object(meter,"write",blocked):
            try:
                for _ in range(67):
                    meter.turn().defer("ignored")
                self.assertTrue(await asyncio.to_thread(active.wait,1))
                self.assertEqual((len(meter.pending),meter.errors),(64,3))
            finally:
                release.set()
                await meter.drain()
        self.assertEqual(len(set(written)),64)
        self.assertFalse(meter.pending)

    async def test_volatile_observers_keep_turn_context_without_disk(self):
        import asyncio
        from contextvars import ContextVar
        owner = ContextVar("owner",default=0)
        seen = []
        meter = Meter()
        with patch.object(meter,"write",lambda event: seen.append((owner.get(),event["status"]))):
            for i in [1,2]:
                token = owner.set(i)
                try:
                    meter.turn().defer("ignored")
                    await meter.turn().finish_async("accepted")
                finally:
                    owner.reset(token)
            await asyncio.sleep(0)
        self.assertEqual(seen,[(1,"ignored"),(1,"accepted"),(2,"ignored"),(2,"accepted")])
        self.assertFalse(meter.pending)
