"""Synthetic counts and reservations. Never use a configured endpoint or an existing journal."""
import asyncio
import json
from pathlib import Path
import secrets
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import bian_meter
from bian_meter import Meter, combined, summarize
from bian_providers import Providers, Unavailable


class Accounts(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.log = self.dir / "usage"
        self.db = self.dir / "budget"
        self.rates = dict(seconds=.05, characters=.01, input=2, cached=.5, output=4)
        self.config = dict(cloud_calls_per_day=4, budget_database=str(self.db), timeout=.18,
                           prices=self.rates, journal=str(self.log))
        self.cloud = dict(cloud=True, model="count", url="https://counter.invalid/v1")

    def test_zero_rate_zero_usage_and_local_are_separate_from_unpriced(self):
        self.assertIsNone(summarize([])["recorded_cost"])
        for prices, usage, expected in (({}, 0, None), ({}, 3, None),
                                        (dict(input=0, cached=0, output=0), 3, 0),
                                        (self.rates, 0, 0)):
            with self.subTest(prices=prices, usage=usage):
                t = Meter(self.log, prices, role="hub").turn()
                t.tokens(t.attempt("llm"), dict(prompt_tokens=usage, completion_tokens=usage,
                                              prompt_tokens_details={"cached_tokens":0}))
                t.finish("replied")
                stats = summarize([self.log.read_text().splitlines()[-1]])
                self.assertEqual(stats["recorded_cost"], expected)
                self.assertEqual(stats["costs_and_counts"].get("unpriced_attempts", 0),
                                 int(expected is None))
        local = Meter(self.log, role="hub").turn()
        local.record(local.attempt("tool", "local"), "local", calls=1)
        local.finish("verified")
        stats = summarize([self.log.read_text().splitlines()[-1]])
        self.assertEqual(stats["recorded_cost"], 0)
        self.assertEqual(stats["budget"]["logged"], 0)
        self.assertEqual(stats["by_stage"]["tool.local"]["local"], 1)

    def test_inconsistent_usage_is_not_a_price(self):
        for usage in (dict(prompt_tokens=6, completion_tokens=4, total_tokens=11),
                      dict(prompt_tokens=6, completion_tokens=4, prompt_tokens_details={"cached_tokens":7})):
            with self.subTest(usage=usage):
                turn = Meter(prices=self.rates).turn()
                key = turn.attempt("llm")
                turn.tokens(key, dict(prompt_tokens=3, completion_tokens=1))
                turn.tokens(key, usage)
                self.assertIsNone(turn.events[key]["cost"])
                self.assertEqual(turn.events[key]["source"], "missing")

    def test_duplicates_in_two_reports_keep_distinct_attempts(self):
        t = Meter(self.log, self.rates).turn()
        for _ in range(2):
            t.tokens(t.attempt("llm"), dict(prompt_tokens=12, completion_tokens=3,
                                           prompt_tokens_details={"cached_tokens":2}))
        t.finish("verified")
        a = json.loads(self.log.read_bytes())
        b = dict(a, turn=secrets.token_hex(16), role="hub", at=0,
                 attempts={"4":dict(a["attempts"]["1"], ms=111, start=120)})
        result = summarize(map(json.dumps, (a,b,a)))
        self.assertEqual(result["costs_and_counts"]["llm_attempts"], 2)
        self.assertEqual(result["costs_and_counts"]["duplicate_attempts"], 1)
        self.assertEqual(result["costs_and_counts"]["duplicate_lines"], 1)
        self.assertEqual(result["units"], dict(input=20, cached=4, output=6))
        self.assertAlmostEqual(result["recorded_cost"], .000066)
        self.assertEqual(result["outcomes"]["verified"], 1)
        b["attempts"]["4"]["cost"] = 40
        result = summarize(map(json.dumps, (a,b)))
        self.assertEqual(result["costs_and_counts"]["conflicting_attempts"], 1)
        self.assertIsNone(result["recorded_cost"])
        self.assertIsNone(result["cost_per_verified"])

    def test_bad_json_or_partial_usage_cannot_price_a_journal(self):
        turn = Meter(self.log, self.rates).turn()
        turn.tokens(turn.attempt("llm"), dict(prompt_tokens=2, completion_tokens=4))
        turn.finish("verified")
        line = self.log.read_text().strip()
        for bad in [line.replace('"input": 2','"input": 90, "input": 2'),
                    line.replace('"cached": 0, ',''), line.replace('"output": 4','"output": 1.5')]:
            self.assertNotEqual(line, bad)
            self.assertEqual(summarize([bad])["costs_and_counts"].get("invalid_lines"), 1)

    async def test_transport_refused_is_not_a_priced_synthesis(self):
        sock = self.enterContext(socket.socket())
        sock.bind(("127.0.0.1", 0))
        cfg = dict(self.config,tts=dict(self.cloud, voice="test", double_han=True))
        p = Providers(cfg)
        with patch("bian_providers.endpoint",return_value=f"http://127.0.0.1:{sock.getsockname()[1]}"):
            turn = Meter(self.log,self.rates).turn()
            with self.assertRaises((TimeoutError, OSError)):
                await p.synthesize("光A",turn)
            turn.finish("failed")
        self.assertIsNone(turn.events["0"]["cost"])
        s = combined([self.log])
        self.assertEqual(s["by_stage"]["tts.primary"]["not_sent"],1)
        self.assertEqual(s["by_stage"]["tts.primary"]["characters"],3)
        self.assertIsNone(s["recorded_cost"])
        self.assertEqual(s["costs_and_counts"]["unpriced_attempts"],1)

    async def test_report_detects_a_committed_credit_without_a_journal_line(self):
        p = Providers(dict(self.config, llm=self.cloud))
        self.assertTrue(p.budget.reserve())  # committed before cancellation or writer failure
        with patch("bian_providers.request", side_effect=TimeoutError) as call:
            t = Meter(self.log).turn()
            with self.assertRaises(Unavailable):
                await p.chat("计数", [], t)
            t.finish("unavailable")
        call.assert_awaited_once()
        snap = bian_meter.budget_snapshot(self.db)
        s = combined([self.log], budgets=[snap])
        self.assertEqual(s["budget"]["reserved"],2)
        self.assertEqual(s["budget"]["matched"],1)
        self.assertEqual(s["budget"]["without_record"],1)
        self.assertIsNone(s["recorded_cost"])
        self.assertNotIn("计数", self.log.read_text())
        self.assertNotIn(snap["ledger"], json.dumps(s))

    async def test_same_day_store_swap_cannot_issue_another_credit(self):
        p = Providers(dict(self.config, llm=self.cloud))
        self.assertTrue(p.budget.reserve())
        self.db.rename(self.dir / "old")
        other = Providers(dict(self.config,llm=self.cloud))
        self.assertTrue(other.budget.reserve())
        self.assertFalse(p.budget.reserve())

    def test_shared_turn_reference_is_not_a_shared_request(self):
        a = Meter(self.log, self.rates, role="gateway").turn()
        b = Meter(self.log, self.rates, role="hub").turn()
        b.id = a.id
        for t in [a,b]:
            t.tokens(t.attempt("llm"), dict(prompt_tokens=2, completion_tokens=1))
            t.finish("replied")
        rows = self.log.read_text().splitlines()
        report = summarize(rows)
        self.assertEqual(report["costs_and_counts"]["llm_attempts"], 2)
        self.assertAlmostEqual(report["recorded_cost"], .000016)
        echo = dict(json.loads(rows[0]), role="hub", at=0)
        for lines in ([rows[0], json.dumps(echo)], [json.dumps(echo), rows[0]]):
            copy = summarize(lines)
            self.assertEqual(copy["costs_and_counts"]["llm_attempts"],1)
            self.assertEqual(copy["by_role"]["gateway"]["known_cost"], .000008)
            self.assertEqual(copy["recorded_cost"], .000008)

    async def test_pending_reservation_cannot_block_controls_or_local_greeting(self):
        import os
        import threading
        from unittest.mock import AsyncMock
        from bian_hub import Hub
        with patch.dict(os.environ, {"BIAN_DESKTOP_TOKEN":secrets.token_hex(24)}, clear=True):
            hub = Hub(dict(self.config, database=":memory:", llm=self.cloud))
        self.addCleanup(hub.session.db.close)
        hub.control.call = AsyncMock(return_value={})
        entered, release = threading.Event(), threading.Event()
        def held(receipt=None):
            entered.set()
            release.wait(3)
            return False
        with patch.object(hub.provider.budget, "reserve", held), patch("bian_providers.request") as request:
            query = asyncio.create_task(hub.desktop("做个小计算"))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait,1))
                for command in ("急停", "撤销运动授权"):
                    result = await asyncio.wait_for(hub.desktop(command), .5)
                    self.assertIn("未确认", result)
                self.assertEqual(hub.control.call.await_count, 2)
                self.assertFalse(query.done())
                greeting = await asyncio.wait_for(hub.desktop("你好"), .5)
            finally:
                release.set()
                result = await query
        request.assert_not_awaited()
        self.assertEqual(greeting, "我在。")
        self.assertIn("额度", result)
        self.assertEqual(combined([self.log])["costs_and_counts"]["budget_denied"], 1)

    async def test_rejected_limit_is_not_a_configuration_error(self):
        import os
        from bian_hub import Hub
        with patch.dict(os.environ, {"BIAN_DESKTOP_TOKEN":secrets.token_hex(24)}, clear=True):
            hub = Hub(dict(self.config,database=":memory:",llm=self.cloud,cloud_calls_per_day=1))
        self.addCleanup(hub.session.db.close)
        self.assertTrue(hub.provider.budget.reserve())
        with patch("bian_providers.request") as request:
            self.assertIn("额度", await hub.desktop("计算一下"))
            self.assertEqual(await hub.desktop("你好"), "我在。")
            request.assert_not_awaited()

    async def transport(self, handler):
        app = web.Application()
        app.router.add_post("/{tail:.*}", handler)
        server = await self.enterAsyncContext(TestServer(app, host="127.0.0.1"))
        self.enterContext(patch("bian_providers.endpoint",
                                return_value=str(server.make_url("/")).rstrip("/")))

    async def test_one_turn_matches_four_credits_and_three_unit_types(self):
        from bian_media import wav
        paths = []

        async def counted(req):
            paths.append(req.path)
            if req.path.endswith("transcriptions"):
                await req.read()
                return web.json_response({"text": "测试"})
            payload = await req.json()
            if req.path.endswith("speech"):
                return web.Response(body=wav(bytes(3200)))
            if payload["model"] == "count":
                return web.Response(status=503)
            return web.json_response(dict(choices=[dict(message=dict(content="好"))],
                                          usage=dict(prompt_tokens=6, completion_tokens=4,
                                                     total_tokens=10, prompt_tokens_details={"cached_tokens":2})))

        await self.transport(counted)
        p = Providers(dict(self.config, llm=self.cloud, fallback=dict(self.cloud, model="second"),
                           asr=self.cloud, tts=dict(self.cloud, voice="fixture", double_han=True)))
        prices = dict(self.rates, fallback_input=3, fallback_cached=.5, fallback_output=5)
        t = Meter(self.log, prices, role="gateway").turn()
        self.assertEqual((await p.transcribe(bytes(3200),t))[0], "测试")
        self.assertEqual(await p.chat("测试",[],t), "好")
        await p.synthesize("好A",t)
        t.finish("replied")
        self.assertEqual(paths, ["/audio/transcriptions", "/chat/completions",
                                 "/chat/completions", "/audio/speech"])
        snap = bian_meter.budget_snapshot(self.db)
        result = combined([self.log,self.log], budgets=[snap,snap])
        self.assertEqual(result["budget"]["matched"], 4)
        self.assertEqual(result["units"], dict(seconds=.1, input=4,cached=2,output=4,characters=3))
        self.assertEqual(result["by_stage"]["llm.primary"]["response"],1)
        self.assertEqual(result["by_stage"]["llm.fallback"]["complete"],1)
        self.assertAlmostEqual(result["costs_and_counts"]["known_cost"], .035033)
        self.assertIsNone(result["recorded_cost"])
        self.assertEqual(result["costs_and_counts"]["unpriced_attempts"], 1)
        self.assertEqual(result["costs_and_counts"]["fallbacks"], 1)

    async def test_last_credit_survives_concurrent_calls_timeout_and_restart(self):
        calls = []
        release = asyncio.Event()
        async def stall(req):
            await req.read()
            calls.append(req.path)
            await release.wait()
            return web.json_response({})
        await self.transport(stall)
        cfg = dict(self.config, cloud_calls_per_day=1, llm=self.cloud)
        meter = Meter(self.log, self.rates, role="hub")
        async def worker():
            turn = meter.turn()
            with self.assertRaises(Unavailable):
                await Providers(cfg).chat("测试", [], turn)
            turn.finish("unavailable")
        try:
            await asyncio.gather(*(worker() for _ in range(8)))
            await worker()  # fresh provider, same durable ledger
        finally:
            release.set()
        self.assertEqual(calls, ["/chat/completions"])
        snap = bian_meter.budget_snapshot(self.db)
        s = combined([self.log],budgets=[snap])
        self.assertEqual(s["budget"]["reserved"],1)
        self.assertEqual(s["budget"]["matched"],1)
        self.assertEqual(s["by_role"]["hub"]["budget_denied"],8)
        self.assertEqual(s["by_stage"]["llm.primary"]["sending"],1)
        self.assertEqual(s["costs_and_counts"]["unpriced_attempts"],1)
        self.assertIsNone(s["recorded_cost"])

    async def test_conflicting_or_incomplete_counter_set_is_never_a_total(self):
        def record(ticket):
            t = Meter(self.log,self.rates,role="gateway").turn()
            key = t.attempt("llm",budget=ticket)
            t.tokens(key, dict(prompt_tokens=10,completion_tokens=2))
            t.finish("verified")
        p = Providers(self.config)
        ticket = {}
        self.assertTrue(await p.budget.admit(ticket))
        record(ticket)
        snap = bian_meter.budget_snapshot(self.db)
        self.assertAlmostEqual(combined([self.log],budgets=[snap])["recorded_cost"], .000028)
        other = dict(snap,ledger=secrets.token_hex(16))
        wrong = combined([self.log],budgets=[other])
        self.assertEqual(wrong["budget"]["without_record"],1)
        self.assertEqual(wrong["budget"]["without_reservation"],1)
        self.assertIsNone(wrong["recorded_cost"])
        with self.assertRaises(ValueError):
            combined([self.log],budgets=[snap,dict(snap,days={ticket["day"]:2})])
        record(ticket)
        s = combined([self.log],budgets=[snap])
        self.assertEqual(s["budget"]["conflicts"],1)
        self.assertEqual(s["costs_and_counts"]["llm_attempts"],2)
        self.assertIsNone(s["recorded_cost"])
        self.assertIsNone(s["cost_per_verified"])

    async def test_cli_offline_export_with_independent_days_and_missing_file(self):
        import os

        async def cli(*args, role="gateway", success=True):
            # The delivery suite supplies its two isolated installs, as for SplitRuntime.
            kit = os.getenv("BIAN_TEST_" + role.upper() + "_PACKAGE")
            entry, python = Path(bian_meter.__file__), Path(sys.executable)
            if kit:
                entry = Path(kit) / "server/bian_meter.py"
                python = Path(kit) / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            proc = await asyncio.create_subprocess_exec(
                python, "-I", "-B", entry, *args,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, err = await proc.communicate()
            if not success:
                self.assertNotEqual(proc.returncode, 0)
                self.assertFalse(out)
                return
            self.assertEqual(proc.returncode, 0, err)
            return json.loads(out)
        files, snapshots = [], []
        for role, day in (("gateway", "2025-01-01"), ("hub", "2025-01-02")):
            db, path, snap = (self.dir/(role+ext) for ext in (".db", ".jsonl", ".json"))
            with patch("bian_limits.datetime") as clock:
                clock.now.return_value.date.return_value.isoformat.return_value = day
                ticket = {}
                self.assertTrue(Providers(dict(self.config,budget_database=str(db))).budget.reserve(ticket))
            t = Meter(path,self.rates,role=role).turn()
            t.tokens(t.attempt("llm",budget=ticket), dict(prompt_tokens=10,completion_tokens=2))
            t.finish("verified")
            data = await cli("--snapshot", db, role=role)
            self.assertEqual(data["days"], {day:1})
            self.assertEqual(set(data), {"ledger","days"})
            snap.write_text(json.dumps(data))
            files.append(path)
            snapshots.extend(("--budget",snap))
        result = await cli(*files,*snapshots)
        self.assertEqual(result["budget"]["matched"],2)
        self.assertEqual(result["budget"]["ledgers"],2)
        self.assertEqual(await cli(*files,*snapshots,role="hub"), result)
        self.assertAlmostEqual(result["recorded_cost"], .000056)
        self.assertNotIn(ticket["ledger"], json.dumps(result))
        self.assertNotIn("request_id", json.dumps(result))
        await cli("--snapshot",self.dir/"missing",success=False)
        await cli(*files,"--budget",self.dir/"missing",success=False)
        self.assertFalse((self.dir/"missing").exists())

    async def test_optional_mirror_never_draws_cloud_credit(self):
        from bian_hub import Hub
        import os
        sock = self.enterContext(socket.socket())
        sock.bind(("127.0.0.1",0))
        with patch.dict(os.environ,{"BIAN_DESKTOP_TOKEN":secrets.token_hex(24)},clear=True):
            h = Hub(dict(self.config,agent=True,profile="trial",database=str(self.dir/"pc.db"),
                         llm=self.cloud,hindsight=f"http://127.0.0.1:{sock.getsockname()[1]}"))
        self.addCleanup(h.session.db.close)
        with patch("bian_providers.request") as model:
            await h.desktop("开启记忆对照")
            await h.desktop("记住我的颜色是黄并核对")
            code = (await h.desktop("查看任务")).split("确认任务")[1][:6]
            self.assertIn("未确认", await h.desktop("确认任务"+code))
            self.assertEqual(await h.desktop("我的颜色是什么"),"黄")
            h.agent.shutdown()
            model.assert_not_awaited()
        s = combined([self.log])
        self.assertEqual(s["by_stage"]["tool.mirror"]["not_sent"],1)
        self.assertEqual(s["budget"]["logged"],0)
        self.assertFalse(self.db.exists())
        self.assertIsNone(s["recorded_cost"])
