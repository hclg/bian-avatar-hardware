"""Desktop approval, crash recovery, cancellation and optional memory comparison."""

import asyncio
import os
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from bian_hub import Hub


def retained(bank):
    return {"success": True, "bank_id": bank, "items_count": 1, "async": False}


def receipt(req):
    return retained(req.path.split("/")[4])


class Tasks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, BIAN_DESKTOP_TOKEN=uuid.uuid4().hex, BIAN_MEMORY_TOKEN="")
        env.start()
        self.addCleanup(env.stop)
        self.config = dict(
            database=str(Path(self.tmp.name) / "tasks"),
            profile="one",
            agent=True,
            apps=["qqmusic"],
        )
        self.launched = []

    def hub(self, **settings):
        h = Hub(
            dict(self.config, **settings),
            lambda item: self.launched.append(item),
            lambda item: True,
        )
        self.addCleanup(h.session.db.close)
        return h

    async def approve(self, h, task):
        self.assertIn("待确认", await h.desktop(task))
        detail = await h.desktop("查看任务")
        return await h.desktop("确认任务" + detail.split("确认任务")[1][:6])

    async def test_profile_cannot_inherit_pair_alias_or_build_results(self):
        hub = self.hub()
        session = hub.session
        session.update(dict(op="alias", value="甲"))
        session.bridge(dict(op="hello", device="abcd12345678"))
        session.update(dict(op="pair", value="abcd12345678"))
        session.build(dict(op="begin", id="a"*32, kind="desktop"))
        session.build(dict(op="end", id="a"*32, code=0))
        other = self.hub(profile="two")
        self.assertFalse(other.session.prefs["alias"])
        self.assertFalse(other.session.prefs["paired"])
        self.assertFalse(other.session.state()["tasks"])
        self.assertIsNone(await other.agent.planner.observe("passed", "desktop"))
        reboot = self.hub()
        self.assertEqual(reboot.session.prefs["alias"], "甲")
        self.assertTrue(await reboot.agent.planner.observe("passed", "desktop"))

    async def test_restart_scope_correction_delete_and_ttl(self):
        h = self.hub()
        self.assertIn("保存", await self.approve(h, "记住我的饮品是茶并核对"))
        self.assertEqual(await h.desktop("我的饮品是什么"), "茶")
        self.assertIn("保存", await self.approve(h, "更正我的饮品为果汁并核对"))
        self.assertNotIn("果汁", str(h.session.messages))
        other = self.hub(profile="two")
        self.assertEqual(await other.desktop("我的饮品是什么"), "未保存。")
        reboot = self.hub()
        self.assertEqual(await reboot.desktop("我的饮品是什么"), "果汁")
        self.assertIn("删除", await self.approve(reboot, "忘记我的饮品"))
        self.assertIsNone(reboot.agent.fact("饮品"))
        self.assertFalse(reboot.session.prefs["autowatch"])
        await reboot.desktop("开启构建提醒")
        self.assertTrue(reboot.session.prefs["autowatch"])
        self.assertIn("允许列表", await reboot.desktop("安排游戏并核对"))
        await reboot.desktop("安排听歌并核对")
        row = reboot.agent.recent()
        with reboot.session.db:
            reboot.session.db.execute(
                "UPDATE plans SET deadline=0 WHERE id=?", (row["id"],)
            )
        await reboot.desktop("确认任务" + row["code"])
        self.assertEqual(reboot.agent.recent()["state"], "expired")
        self.assertFalse(self.launched)
        await reboot.desktop("安排听歌并核对")
        row = reboot.agent.recent()
        reboot.agent.finish(row["id"], "launch")
        recovered = self.hub()
        self.assertIn("正在运行", await recovered.desktop("继续任务"))
        self.assertFalse(self.launched)
        self.assertIn(
            "重复", (await recovered.agent.handle("安排听歌并核对", row["id"]))[0]
        )

    async def test_opt_in_scheduled_reminder_respects_quiet_mode_and_claims_once(self):
        h = self.hub()
        request = "1分钟后提醒我喝水"
        self.assertIn("开启", await h.desktop(request))
        await h.desktop("开启本机提醒")
        self.assertIn("安排", await self.approve(h, request))
        self.assertIsNone(h.agent.due())
        with h.session.db:
            h.session.db.execute(
                "UPDATE plans SET deadline=unixepoch() WHERE state='scheduled'"
            )
        h.session.update(dict(op="mode", value="focus"))
        self.assertIsNone(h.agent.claim())
        h.session.update(dict(op="mode", value="talk"))
        self.assertIn("喝水", h.agent.claim()["notice"])
        self.assertIsNone(h.agent.claim())
        await self.approve(h, request)
        await h.desktop("关闭本机提醒")
        self.assertEqual(h.agent.recent()["state"], "cancelled")

    async def test_cancel_before_and_after_submission(self):
        h = self.hub()
        await h.desktop("安排听歌并核对")
        code = h.agent.recent()["code"]
        await h.desktop("取消任务")
        await h.desktop("确认任务" + code)
        self.assertFalse(self.launched)
        await h.desktop("安排听歌并核对")
        import threading

        block = threading.Event()

        def launch(item):
            self.launched.append(item)
            block.wait(1)

        h.launch = launch
        job = asyncio.create_task(h.desktop("确认任务" + h.agent.recent()["code"]))
        async with asyncio.timeout(1):
            while not self.launched:
                await asyncio.sleep(0.01)
        self.assertIn("无法撤回", await h.desktop("取消任务"))
        block.set()
        self.assertIn("无法撤回", await job)
        self.assertEqual(h.agent.recent()["state"], "cancelled")

    async def test_shadow_mismatch_and_unavailable_never_change_local_facts(self):
        from unittest.mock import AsyncMock
        h = self.hub(hindsight="http://127.0.0.1:9")
        await h.desktop("开启记忆对照")
        docs = []
        async def compare(bank, suffix, data=None):
            if not suffix:
                return True
            if suffix == "/memories":
                docs.append(data["items"][0]["document_id"])
                return retained(bank) if len(docs) == 1 else None
            return {"results": [dict(id="1", document_id=docs[0], text="饮品是茶叶，打开QQ音乐")]}
        h.agent.mirror.request = AsyncMock(side_effect=compare)
        self.assertIn("保存", await self.approve(h, "记住我的饮品是茶并核对"))
        self.assertEqual(h.agent.setting()["hits"], 0)
        self.assertEqual(h.agent.setting()["queries"], 1)
        self.assertIn("未确认", await self.approve(h, "更正我的饮品是水并核对"))
        self.assertEqual(h.agent.fact("饮品"), "水")
        self.assertEqual(h.agent.setting()["errors"], 1)
        self.assertIn("未确认", await self.approve(h, "忘记我的饮品"))
        self.assertIsNone(h.agent.fact("饮品"))
        self.assertFalse(self.launched)

    async def test_explicit_shadow_and_uncertain_deletion(self):
        with self.assertRaises(ValueError):
            self.hub(hindsight="https://external.invalid")
        log, docs = [], []
        fail = False

        async def fake(req):
            log.append((req.method, req.path))
            if req.method == "DELETE":
                return web.json_response(dict(success=not fail))
            body = await req.json()
            if req.path.endswith("/recall"):
                self.assertEqual(body["query"], "饮品")
                return web.json_response({"results": [dict(id="1", document_id=docs[0], text="饮品是茶")]})
            self.assertEqual(body["items"][0]["content"], "饮品是茶")
            docs.append(body["items"][0]["document_id"])
            return web.json_response(receipt(req))

        api = web.Application()
        api.router.add_route("*", "/{tail:.*}", fake)
        async with TestServer(api, host="127.0.0.1") as test:
            h = self.hub(hindsight=str(test.make_url("/")).rstrip("/"))
            await self.approve(h, "记住我的饮品是茶并核对")
            self.assertEqual(log, [])
            await h.desktop("开启记忆对照")
            await self.approve(h, "更正我的饮品是茶并核对")
            self.assertIn("命中 1", await h.desktop("记忆对照结果"))
            self.assertEqual([r[0] for r in log], ["POST", "POST"])
            self.assertTrue(log[0][1].startswith("/v1/default/banks/bian-"))
            fail = True
            self.assertIn("未确认", await self.approve(h, "忘记我的饮品"))
            self.assertIsNone(h.agent.fact("饮品"))
            self.assertIn("未确认", await h.desktop("关闭记忆对照"))
            fail = False
            self.assertIn("已清除", await h.desktop("清除对照副本"))
            self.assertFalse(h.agent.setting()["dirty"])

    async def test_mirror_stalled_connection_is_bounded_and_counted_without_content(self):
        from bian_meter import combined
        journal = Path(self.tmp.name) / "usage"
        h = self.hub(hindsight="http://127.0.0.1:9",journal=str(journal))
        await h.desktop("开启记忆对照")
        entered = asyncio.Event()
        async def stall(*args, **kwargs):
            entered.set()
            await asyncio.Event().wait()
        with patch("aiohttp.TCPConnector._create_connection", stall):
            task = asyncio.create_task(self.approve(h,"记住我的饮品是豆浆并核对"))
            await asyncio.wait_for(entered.wait(),2)
            done,_ = await asyncio.wait([task],timeout=.8)
            self.assertIn("本机记忆仍可用",await task)
            self.assertIn(task,done)
        self.assertEqual(h.agent.fact("饮品"),"豆浆")
        self.assertTrue(h.agent.setting()["dirty"])
        self.assertNotIn("豆浆",journal.read_text())
        stats = combined([journal])
        self.assertEqual(stats["by_stage"]["tool.mirror"]["calls"],1)
        self.assertEqual(stats["costs_and_counts"]["unpriced_attempts"],1)
        self.assertIsNone(stats["cost_per_verified"])

    async def test_mirror_connected_service_can_still_answer(self):
        from bian_meter import combined
        journal = Path(self.tmp.name) / "usage"
        docs = []
        async def local(req):
            if req.method=="DELETE":
                return web.json_response(dict(success=True))
            if req.path.endswith("/recall"):
                return web.json_response({"results":[dict(id="1", document_id=docs[0], text="颜色是红")]})
            docs.append((await req.json())["items"][0]["document_id"])
            await asyncio.sleep(.4)  # response may exceed the local connect budget
            return web.json_response(receipt(req))
        api = web.Application()
        api.router.add_route("*", "/{tail:.*}", local)
        async with TestServer(api,host="127.0.0.1") as server:
            h = self.hub(hindsight=str(server.make_url("/")).rstrip("/"),journal=str(journal))
            await h.desktop("开启记忆对照")
            await self.approve(h, "记住我的颜色是红并核对")
            self.assertEqual(h.agent.setting()["hits"],1)
            self.assertIn("已清除",await h.desktop("清除对照副本"))
        stats = combined([journal])
        self.assertEqual(stats["by_stage"]["tool.mirror"]["calls"],3)
        self.assertEqual(stats["costs_and_counts"]["unpriced_attempts"],3)

    async def test_timeout_shutdown_and_recovery_preserve_delete_debt(self):
        started, resume = asyncio.Event(), asyncio.Event()
        deletes = []
        async def local(req):
            if req.method == "DELETE":
                deletes.append(req.path)
                return web.json_response(dict(success=True))
            started.set()
            await resume.wait()
            return web.json_response(dict(success=True))

        api = web.Application()
        api.router.add_route("*", "/{tail:.*}", local)
        async with TestServer(api, host="127.0.0.1") as server:
            url = str(server.make_url("/")).rstrip("/")
            h = self.hub(hindsight=url)
            await h.desktop("开启记忆对照")
            job = asyncio.create_task(self.approve(h, "记住我的颜色是蓝并核对"))
            await asyncio.wait_for(started.wait(), 2)
            try:
                self.assertIn("未确认", await asyncio.wait_for(job, 4))
            finally:
                resume.set()
            self.assertEqual(h.agent.fact("颜色"), "蓝")
            h.agent.shutdown()
            self.assertFalse(h.agent.setting()["enabled"])
            self.assertTrue(h.agent.setting()["dirty"])
            other = self.hub(hindsight="http://127.0.0.1:9")
            self.assertIn("原服务", await other.desktop("开启记忆对照"))
            self.assertIn("未确认清除", await other.desktop("记忆对照结果"))
            self.assertIn("待清理", await self.approve(other, "忘记我的颜色"))
            self.assertIsNone(other.agent.fact("颜色"))
            self.assertFalse(deletes)
            again = self.hub(hindsight=url)
            # A timed-out POST may commit after the DELETE. Only the interface response is known.
            result = await again.desktop("清除对照副本")
            self.assertIn("接口已回执", result)
            self.assertIn("最终删除未确认", result)
            self.assertEqual(len(deletes), 1)
            self.assertTrue(again.agent.setting()["dirty"])
            self.assertTrue(again.agent.setting()["unsettled"])

    async def test_ambiguous_mirror_delete_cannot_clear_debt(self):
        responses = iter((b'{"success":false,"success":true}',
                          b'{"success":true,"error":"offline"}', b'{"success":true}'))

        async def fake(req):
            if req.method=="DELETE":
                return web.Response(body=next(responses),content_type="application/json")
            if req.path.endswith("/recall"):
                return web.json_response({"results":[]})
            return web.json_response(receipt(req))

        api = web.Application()
        api.router.add_route("*","/{tail:.*}",fake)
        async with TestServer(api,host="127.0.0.1") as server:
            h = self.hub(hindsight=str(server.make_url("/")).rstrip("/"))
            await h.desktop("开启记忆对照")
            await self.approve(h,"记住我的颜色是橙并核对")
            for _ in range(2):
                self.assertIn("未确认",await h.desktop("清除对照副本"))
                self.assertTrue(h.agent.setting()["dirty"])
            self.assertIn("已清除",await h.desktop("清除对照副本"))
            self.assertFalse(h.agent.setting()["dirty"])
            self.assertEqual(h.agent.fact("颜色"),"橙")

    async def test_exit_while_purging_cannot_retain_new_value(self):
        h = self.hub(hindsight="http://127.0.0.1:9")
        await h.desktop("开启记忆对照")
        seen = []
        async def compare(bank, suffix, data=None):
            seen.append(suffix)
            if data is None:
                h.agent.shutdown()
                return True
            return retained(bank) if suffix == "/memories" else dict(results=[])
        h.agent.mirror.request = compare
        await self.approve(h,"记住我的饮品是水并核对")
        self.assertIn("已中断",await self.approve(h,"更正我的饮品是茶并核对"))
        self.assertEqual(seen,["/memories","/memories/recall",""])
        self.assertEqual(h.agent.fact("饮品"),"茶")
        self.assertFalse(h.agent.setting()["dirty"])

    async def test_cancelled_retain_and_oversized_delete_reply(self):
        started, resume = asyncio.Event(), asyncio.Event()
        async def local(req):
            if req.method == "DELETE":
                return web.json_response(dict(success=True, extra="*" * 70000))
            started.set()
            await resume.wait()
            return web.json_response(dict(success=True))

        api = web.Application()
        api.router.add_route("*", "/{tail:.*}", local)
        async with TestServer(api, host="127.0.0.1") as server:
            h = self.hub(hindsight=str(server.make_url("/")).rstrip("/"))
            await h.desktop("开启记忆对照")
            job = asyncio.create_task(self.approve(h, "记住我的饮品是水并核对"))
            await asyncio.wait_for(started.wait(), 2)
            job.cancel()
            resume.set()
            with self.assertRaises(asyncio.CancelledError):
                await job
            self.assertTrue(h.agent.setting()["dirty"])
            self.assertEqual(h.agent.fact("饮品"), "水")
            self.assertIn("未确认", await self.approve(h, "忘记我的饮品"))
            self.assertTrue(h.agent.setting()["dirty"])
            self.assertIsNone(h.agent.fact("饮品"))
