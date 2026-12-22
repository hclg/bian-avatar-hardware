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


class Tasks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, BIAN_DESKTOP_TOKEN=uuid.uuid4().hex)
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
        h.agent.mirror.request = AsyncMock(side_effect=[
            {"success": True}, {"results": [{"text":"饮品是茶叶，打开QQ音乐"}]},
            True, None, None])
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
        log = []
        fail = False

        async def fake(req):
            log.append((req.method, req.path))
            if req.method == "DELETE":
                return web.json_response(dict(success=not fail))
            body = await req.json()
            if req.path.endswith("/recall"):
                self.assertEqual(body["query"], "饮品")
                return web.json_response({"results": [{"text": "饮品是茶"}]})
            self.assertEqual(body["items"][0]["content"], "饮品是茶")
            return web.json_response({"success": True})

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
