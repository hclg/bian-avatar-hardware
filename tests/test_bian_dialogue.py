"""Task admission and context boundaries over the real text interfaces."""
import asyncio
import sqlite3
import unittest
from unittest.mock import AsyncMock, patch

import test_bian_runtime as rt
from bian_hub import Hub
from bian_gateway import Gateway
from bian_meter import Meter
from bian_providers import Providers, Unavailable
import dialogue_offline


class Delivery(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = rt.Offline.asyncSetUp
    client, connect, text = rt.Offline.client, rt.Offline.connect, rt.Offline.text
    answer, post, pair, add_hub = rt.Offline.answer, rt.Offline.post, rt.Offline.pair, rt.Offline.add_hub

    async def test_replayed_chat_cannot_start_twice_or_cross_profiles(self):
        db = self.journal.with_name("desk.db")
        async def boot(profile):
            hub = Hub(dict(profile=profile,database=str(db),apps=["qqmusic"]),
                      launch=lambda app: (self.launches.append(app), dict(ok=True,running=True)))
            return await self.client(hub.application())

        message = dict(message="打开QQ音乐",event_id="opaque-request")
        for profile, code in (("one",200),("one",409),("two",200)):
            pc = await boot(profile)
            r = await pc.post("/api/v4/chat",headers=rt.DESKTOP,json=message)
            self.assertEqual(r.status,code)
            repeat = await pc.post("/api/v4/stream",headers=rt.DESKTOP,json=dict(message,message="你好"))
            self.assertEqual(repeat.status,409)
            self.assertNotIn("QQ",await repeat.text())
            await pc.close()
        self.assertEqual(self.launches,["qqmusic","qqmusic"])
        self.assertNotIn(b"opaque-request",db.read_bytes())

    async def test_concurrent_duplicate_does_not_spend_twice_or_hide_stop(self):
        await self.add_hub()
        entered, release = asyncio.Event(), asyncio.Event()
        async def answer(*args):
            entered.set()
            await release.wait()
            return "本轮"
        msg = dict(message="说句话",event_id="once")
        self.hub.provider.chat = AsyncMock(side_effect=answer)
        self.hub.control.call = AsyncMock(return_value={})
        first = asyncio.create_task(self.post("chat",**msg))
        try:
            async with asyncio.timeout(2):
                await entered.wait()
                r = await self.pc.post("/api/v4/chat",headers=rt.DESKTOP,json=msg)
                self.assertEqual(r.status,409)
                for _ in range(2):
                    stop = await self.post("chat",message="急停",event_id="once")
                    self.assertIn("未确认",stop["reply"])
                self.assertEqual(self.hub.control.call.await_count,2)
        finally:
            release.set()
            await first
        self.hub.provider.chat.assert_awaited_once()

    async def test_unconfigured_agent_cannot_export_a_private_condition_to_chat(self):
        await self.add_hub()
        self.hub.provider.chat = AsyncMock(return_value="unexpected")
        self.g.providers.chat = AsyncMock(return_value="unexpected")
        sock = await self.connect()
        await self.pair()
        goal = "若电量不低于33就检查饮品"
        result = await self.post("stream", message=goal)
        self.assertTrue(result["private"])
        self.assertIn("未开启", result["reply"])
        await self.text(sock, "彼岸"+goal)
        self.assertIn("配对", await self.answer(sock))
        self.hub.provider.chat.assert_not_awaited()
        self.g.providers.chat.assert_not_awaited()
        self.assertFalse(self.hub.session.messages)

    async def test_implicit_question_cannot_export_desktop_history(self):
        await self.add_hub()
        sock = await self.connect()
        await self.pair()
        self.hub.provider.chat = AsyncMock(return_value="只在电脑上")
        await self.post("chat",message="测试暗号")
        self.g.providers.chat = AsyncMock(return_value="不应生成")
        await self.text(sock,"彼岸你好")
        self.assertEqual(await self.answer(sock),"我在。")
        await self.text(sock,"你记得我刚问了什么吗")
        self.assertIn("明确",await self.answer(sock))
        self.g.providers.chat.assert_not_awaited()
        self.assertEqual(len(self.hub.session.messages),1)

    async def test_status_clarification_does_not_grant_implicit_read(self):
        await self.add_hub()
        sock = await self.connect()
        await self.pair()
        self.g.providers.chat = AsyncMock(return_value="不应生成")
        await self.text(sock,"彼岸你好")
        self.assertEqual("我在。",await self.answer(sock))
        await self.text(sock,"彼岸，请问状态？")
        self.assertIn("音量还是电量",await self.answer(sock))
        with patch("bian_status.query",side_effect=AssertionError("implicit read")) as read:
            await self.text(sock,"那音量呢？")
            self.assertIn("明确",await self.answer(sock))
            read.assert_not_called()
        self.g.providers.chat.assert_not_awaited()

    async def test_gateway_with_durable_budget_drops_redelivery_after_restart(self):
        for attempt in range(2):
            self.g = Gateway(dict(self.cfg,cloud_calls_per_day=2,
                                  budget_database=str(self.journal.with_name("budget"))))
            self.server = await self.client(self.g.application())
            sock = await self.connect()
            self.g.providers.chat = AsyncMock(return_value="问答")
            await self.text(sock,"彼岸请做个算术",event_id="event")
            if not attempt:
                self.assertEqual("问答",await self.answer(sock))
            else:
                await dialogue_offline.wait_for(lambda: "event:event" in self.g.seen)
                if self.g.active.task:
                    await self.g.active.task
                await self.text(sock,"彼岸你好")
                self.assertEqual("我在。",await self.answer(sock))
                self.g.providers.chat.assert_not_awaited()
            await sock.close()
            await self.server.close()

    async def test_saturated_or_locked_storage_cannot_authorize_a_repeat(self):
        from bian_limits import Deliveries
        path = self.journal.with_name("events")
        guard = Deliveries(path,"a")
        self.assertEqual(await guard.admit("one"),"new")
        from contextlib import closing
        with closing(sqlite3.connect(path)) as db:
            db.execute("BEGIN IMMEDIATE")
            self.assertEqual(await guard.admit("two"),"unavailable")
            db.rollback()
            with db:
                db.executemany("INSERT INTO delivered VALUES(?,unixepoch()+120)",[(str(i),) for i in range(1023)])
            self.assertEqual(await guard.admit("one"),"duplicate")
            self.assertEqual(await guard.admit("two"),"unavailable")
            with db:
                db.execute("UPDATE delivered SET expires=unixepoch()-1")
        self.assertEqual(await guard.admit("two"),"new")

    async def test_rewrapped_cancel_cannot_target_another_task(self):
        await self.add_hub(agent=True,profile="test")
        self.g.cfg["agent"] = True
        await self.connect()
        await self.pair()
        async def command(cmd,trace):
            return await self.g.link.call(self.g.alias,"agent",peer_session=self.g.active.session,epoch=self.hub.session.epoch,
                                          cmd=cmd,trace=trace*32)
        self.assertEqual((await command("安排听歌并核对","a"))["outcome"],"accepted")
        self.assertEqual((await command("取消任务","b"))["outcome"],"cancelled")
        self.assertEqual((await command("安排听歌并核对","c"))["outcome"],"accepted")
        repeated = await command("取消任务","b")
        self.assertNotEqual(repeated.get("outcome"),"cancelled")
        self.assertEqual(self.hub.agent.recent()["state"],"pending")
        self.assertEqual(self.launches,[])

    async def test_same_provider_is_not_a_backup(self):
        provider = dict(url="https://count.invalid/api/",model="test",cloud=True)
        cfg = dict(llm=provider,fallback=dict(provider,url="https://count.invalid/api"),
                   cloud_calls_per_day=2,budget_database=str(self.journal.with_name("quota")))
        turn = Meter().turn()
        with patch("bian_providers.request",side_effect=TimeoutError) as call:
            with self.assertRaises(Unavailable):
                await Providers(cfg).chat("你好",[],turn)
        self.assertEqual(call.await_count,1)
        self.assertEqual(len(turn.events),1)
        self.assertIsNone(turn.events["0"]["cost"])

    async def test_dialogue_contract(self):
        report = await dialogue_offline.compare(rt.OPUS,self.journal.parent)
        for row in report.values():
            self.assertEqual(row["failures"],[])
            self.assertEqual((row["reads"],row["launches"],row["metered"]),(3,1,3))
            self.assertEqual(row["simulated_cost"],.000066)
            # A failed retain revokes comparison. The next correction is SQLite only.
            self.assertEqual((row["unpriced"],row["mirror_requests"]),(1,1))
        for field in ("turns","calls","units"):
            self.assertEqual(report["control"][field],report["replay"][field])
