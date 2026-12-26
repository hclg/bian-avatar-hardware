"""Opt-in mirror failures, with synthetic facts and an ephemeral loopback server only."""
import asyncio
import json
from pathlib import Path
import unittest

from aiohttp import web
from aiohttp.test_utils import TestServer

import test_bian_agent as agent_tests
from bian_meter import combined


class MirrorReceipt(unittest.IsolatedAsyncioTestCase):
    setUp = agent_tests.Tasks.setUp
    hub = agent_tests.Tasks.hub
    approve = agent_tests.Tasks.approve

    async def asyncSetUp(self):
        self.log = []
        self.paused = asyncio.Event()
        self.resume = asyncio.Event()
        self.block = None
        self.ret = self.delete = self.results = None

        async def local(request):
            bank = request.match_info["bank"]
            op = "delete" if request.method == "DELETE" else (
                "recall" if request.path.endswith("/recall") else "retain")
            self.log.append((op, bank))
            if op == "retain":
                self.doc = (await request.json())["items"][0]["document_id"]
            if self.block == op:
                self.paused.set()
                await self.resume.wait()
            if op == "delete":
                if self.delete == "drop":
                    request.transport.close()
                    return web.Response()
                return web.json_response(self.delete or dict(success=True, deleted_count=1))
            if op == "recall":
                row = dict(text="饮品是水", id="test", document_id=self.doc)
                return web.json_response(dict(results=self.results or [row]))
            result = dict(success=True, bank_id=bank, items_count=1, usage={
                "input_tokens": 11, "output_tokens": 3, "total_tokens": 14})
            result["async"] = False
            result.update(self.ret or {})
            return web.json_response(result)

        api = web.Application()
        api.router.add_route("*", "/v1/default/banks/{bank}{tail:.*}", local)
        server = await self.enterAsyncContext(TestServer(api, host="127.0.0.1"))
        self.addCleanup(self.resume.set)
        self.url = str(server.make_url("/")).rstrip("/")
        self.journal = Path(self.tmp.name) / "journal"
        self.h = self.hub(hindsight=self.url, journal=str(self.journal))
        if "Authorization" in self.h.agent.mirror.headers:
            self.fail("loopback tests inherited an ambient credential")
        self.assertIn("已开启", await self.h.desktop("开启记忆对照"))

    async def pending(self, op, task="记住我的饮品是水并核对"):
        self.block = op
        job = asyncio.create_task(self.approve(self.h, task))
        await asyncio.wait_for(self.paused.wait(), 2)
        return job

    async def test_close_takes_priority_and_delayed_retain_does_not_recall(self):
        job = await self.pending("retain")
        try:
            close = await self.h.desktop("关闭记忆对照")
            enabled = self.h.agent.setting()["enabled"]
            read = await self.h.desktop("我的饮品是什么")
        finally:
            self.resume.set()
            await job
        self.assertIn("未确认", close)
        self.assertFalse(enabled)
        self.assertEqual(read, "水")
        self.assertEqual([op for op, _ in self.log], ["retain"])
        self.assertTrue(self.h.agent.setting()["dirty"])
        self.assertIn("已清除", await self.h.desktop("清除对照副本"))
        self.assertEqual(len(self.log), 2)

    async def test_late_recall_after_session_change_is_not_evidence(self):
        job = await self.pending("recall")
        self.h.session.update(dict(op="clear"))
        self.h.agent.expire(all_pending=True)
        self.resume.set()
        await job
        self.assertFalse(self.h.agent.setting()["enabled"])
        self.assertEqual(self.h.agent.setting()["hits"], 0)
        self.assertIn("未保存", await self.h.desktop("我的颜色是什么"))
        self.assertNotIn("饮品", self.journal.read_text())
        self.assertFalse(self.h.session.messages)

    async def test_wrong_bank_async_or_wrong_count_never_triggers_recall(self):
        for n, patch in enumerate([dict(bank_id="unrelated"), {"async": True},
                                    dict(items_count=True), dict(items_count=2),
                                    dict(operation_id="pending")]):
            with self.subTest(n=n):
                self.log.clear()
                self.ret = patch
                h = self.hub(profile=f"trial{n}", hindsight=self.url)
                await h.desktop("开启记忆对照")
                self.assertIn("未确认", await self.approve(h, "记住我的饮品是水并核对"))
                self.assertEqual([op for op, _ in self.log], ["retain"])
                self.assertFalse(h.agent.setting()["enabled"])
                self.assertTrue(h.agent.setting()["dirty"])
                self.assertEqual(h.agent.fact("饮品"), "水")

    async def test_delete_cannot_retry_behind_meter_or_clear_on_conflict(self):
        await self.approve(self.h, "记住我的饮品是水并核对")
        self.delete = "drop"
        reply = await self.approve(self.h, "忘记我的饮品")
        self.assertIn("未确认", reply)
        self.assertIsNone(self.h.agent.fact("饮品"))
        self.assertEqual(len(self.log), 3)
        for bad in [dict(deleted_count=True), dict(deleted_count=-1),
                    dict(message="Bank 'other' and all associated data deleted successfully"),
                    dict(status="pending")]:
            self.delete = dict(success=True, **bad)
            self.assertIn("未确认", await self.h.desktop("清除对照副本"))
            self.assertTrue(self.h.agent.setting()["dirty"])
        self.delete = None
        self.assertIn("已清除", await self.h.desktop("清除对照副本"))
        totals = combined([self.journal])
        self.assertEqual(totals["by_stage"]["tool.mirror"]["calls"], len(self.log))
        self.assertIsNone(totals["cost_per_verified"])

    async def test_out_of_order_and_duplicate_results_do_not_score(self):
        await self.approve(self.h, "记住我的饮品是水并核对")
        old = dict(text="饮品是水", id="old", document_id=self.doc)
        for results in ([old], [old, old], [{"text": "饮品是水"}]):
            self.results = results
            await self.approve(self.h, "更正我的饮品是水并核对")
            self.assertEqual(self.h.agent.setting()["hits"], 1)
            self.assertNotEqual(self.doc, old["document_id"])
        self.assertEqual(len({bank for op, bank in self.log if op == "retain"}), 4)

    async def test_forgotten_before_delete_response_revoke_blocks_replacement(self):
        await self.approve(self.h, "记住我的饮品是水并核对")
        job = await self.pending("delete", "忘记我的饮品")
        try:
            read = await self.h.desktop("我的饮品是什么")
            revoke = await self.h.desktop("关闭记忆对照")
        finally:
            self.resume.set()
            await job
        self.assertEqual(read, "未保存。")
        self.assertIn("未确认", revoke)
        self.assertFalse(self.h.agent.setting()["enabled"])
        self.assertEqual(len(self.log), 3)
        await self.approve(self.h, "记住我的饮品是茶并核对")
        self.assertEqual(len(self.log), 3)

    async def test_usage_is_separate_unpriced_and_anonymous(self):
        await self.approve(self.h, "记住我的饮品是水并核对")
        summary = combined([self.journal])
        mirror = summary["by_stage"]["tool.mirror"]
        self.assertEqual(mirror["reported_input_tokens"], 11)
        self.assertEqual(mirror["reported_output_tokens"], 3)
        self.assertEqual(mirror["usage_reports"], 1)
        self.assertEqual(mirror["unpriced"], 2)
        self.assertIsNone(summary["cost_per_verified"])
        self.assertNotIn(self.doc, self.journal.read_text())
        self.assertNotIn("水", json.dumps(summary, ensure_ascii=False))

    async def test_confirm_forget_while_recall_pending_invalidates_old_result(self):
        job = await self.pending("recall")
        try:
            reply = await self.approve(self.h, "忘记我的饮品")
            self.assertIn("本机已删除", reply)
            self.assertIn("未确认", reply)
            self.assertIsNone(self.h.agent.fact("饮品"))
        finally:
            self.resume.set()
            old_result = await job
        self.assertNotIn("本机已保存", old_result)
        self.assertIn("已变更", old_result)
        self.assertEqual(self.h.agent.setting()["hits"], 0)
        self.assertFalse(self.h.agent.setting()["enabled"])
        self.assertEqual(len(self.log), 2)
        self.assertFalse(self.launched)

    async def test_uncertain_write_survives_delete_ack_and_new_hub(self):
        self.ret = {"async": True}
        await self.approve(self.h, "记住我的饮品是水并核对")
        h = self.hub(hindsight=self.url)
        self.assertIn("未确认", await h.desktop("清除对照副本"))
        self.assertIn("迟到", await h.desktop("记忆对照结果"))
        self.assertNotIn("已开启", await h.desktop("开启记忆对照"))
        await self.approve(h, "更正我的饮品是茶并核对")
        self.assertEqual([op for op, _ in self.log], ["retain", "delete"])
        self.assertEqual(h.agent.fact("饮品"), "茶")

    async def test_legacy_debt_migration_never_assumes_a_synchronous_retain(self):
        import sqlite3
        path = str(Path(self.tmp.name) / "legacy")
        db = sqlite3.connect(path)
        try:
            db.execute("CREATE TABLE mirror_state(who TEXT PRIMARY KEY,namespace TEXT,origin TEXT,"
                       "enabled INTEGER,dirty INTEGER,queries INTEGER,hits INTEGER,errors INTEGER)")
            db.execute("INSERT INTO mirror_state VALUES(?,?,?,1,1,7,2,1)",
                       ("one", "bian-" + "a"*32, self.url))
            db.commit()
        finally:
            db.close()
        h = self.hub(database=path, hindsight=self.url)
        status = await h.desktop("记忆对照结果")
        self.assertIn("对照 7 次", status)
        self.assertIn("迟到", status)
        self.assertFalse(h.agent.setting()["enabled"])
        self.assertNotIn("已开启", await h.desktop("开启记忆对照"))
        self.assertFalse(self.log)

    async def test_bad_usage_never_joins_journal_or_sets_a_price(self):
        for usage in ({"input_tokens": True}, {"input_tokens": 1, "extra": "private"},
                      {"input_tokens": 10, "cached_tokens": 11},
                      {"input_tokens": 10, "output_tokens": 2, "total_tokens": 11}):
            self.ret = {"usage": usage}
            await self.approve(self.h, "记住我的饮品是水并核对")
        self.assertNotIn("private", self.journal.read_text())
        summary = combined([self.journal])
        self.assertNotIn("usage_reports", summary["by_stage"]["tool.mirror"])
        self.assertEqual(summary["by_stage"]["tool.mirror"]["unpriced"], 11)
        self.assertIsNone(summary["cost_per_verified"])
